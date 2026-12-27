"""Loopback form. An upload lasts one request and never resolves client filenames on disk."""

from __future__ import annotations

import secrets
import threading
from functools import lru_cache

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse
from starlette.concurrency import run_in_threadpool
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import ClientDisconnect

from .analysis import analyze
from .geometry import Invalid
from .inputs import (
    MAX_FILE,
    MAX_FILES,
    MAX_INPUT,
    ConfigError,
    label_key,
    loads,
    prepare,
    read_names,
    suggestion,
    valid_targets,
)
from .report import bundle, template
from .sample import sample

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])
TOKEN = secrets.token_urlsafe()
busy = threading.Lock()
HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
}


@app.get("/")
def home():
    return HTMLResponse(template("home", token=TOKEN), headers=HEADERS)


@lru_cache(maxsize=1)
def demo_report():
    return bundle(analyze(*sample()), demo=True)["report.html"]


@app.get("/demo")
def demo():
    return HTMLResponse(demo_report(), headers=HEADERS)


def handle(body: bytearray, action: str):
    obj = loads(bytes(body))
    if not isinstance(obj, dict) or not isinstance(obj.get("coco"), str):
        raise Invalid("missing_coco")
    if not isinstance(obj.get("yaml", ""), str) or len(obj["coco"].encode()) > MAX_FILE:
        raise Invalid("invalid_input_size")
    data = loads(obj["coco"].removeprefix("\ufeff"))
    names = read_names(obj.get("yaml"))
    if action == "suggest":
        draft = suggestion(data, names)
        saved = obj.get("saved")
        if saved:
            if not isinstance(saved, str):
                raise ConfigError("Invalid mapping file")
            previous = loads(saved)
            if (
                not isinstance(previous, dict)
                or previous.get("source_names") != draft["source_names"]
                or (names and previous.get("target_names") != names)
            ):
                raise ConfigError(
                    "Class names changed. Remove the saved mapping and review the new indices."
                )
            indices = previous.get("map")
            targets = previous.get("target_names", {})
            if (
                not isinstance(indices, dict)
                or not valid_targets(targets)
                or set(indices) != set(draft["map"])
                or any(
                    v is not None and (type(v) is not int or not 0 <= v < 10**9)
                    for v in indices.values()
                )
            ):
                raise ConfigError("Check mapping.json. Each source class needs a YOLO index.")
            draft.update(map=indices, target_names=targets)
        paths = obj.get("paths")
        if paths is not None:
            if not isinstance(paths, list) or len(paths) > MAX_FILES:
                raise Invalid("invalid_manifest")
            images, extra, _ = prepare(data, [(p, "") for p in paths])
            missing = [im for im in images if im.label is None]
            draft["match"] = {
                "total": len(images),
                "matched": len(images) - len(missing),
                "extra": len(extra),
                "expected": label_key(missing[0].path) if missing else None,
                "problem": missing[0].problem if missing else None,
            }
        return JSONResponse(draft, headers=HEADERS)
    files = obj.get("files")
    if not isinstance(files, list) or len(files) > MAX_FILES:
        raise Invalid("invalid_manifest")
    for pair in files:
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not all(isinstance(k, str) for k in pair)
        ):
            raise Invalid("invalid_file")
        if len(pair[1].encode()) > MAX_FILE:
            raise Invalid("file_limit")
    if type(obj.get("total")) is not int or len(files) != obj["total"]:
        raise Invalid("incomplete_upload")
    limit = obj.get("limit", 20)
    threshold = obj.get("threshold", 4)
    if type(limit) is not int or type(threshold) is not int:
        raise ConfigError("Invalid threshold or limit")
    mapping = obj.get("mapping")
    if not isinstance(mapping, dict):
        raise ConfigError("Missing mapping")
    if type(obj.get("shared", False)) is not bool:
        raise ConfigError("Invalid share setting")
    job = analyze(data, files, mapping, names=names, limit=limit, threshold=threshold)
    report = bundle(job, shared=obj.get("shared") is True)
    return HTMLResponse(report["report.html"], headers={**HEADERS, "X-Audit-Code": str(job.code)})


@app.post("/api/{action}")
async def audit(action: str, request: Request):
    if action not in {"suggest", "compare"}:
        return JSONResponse({"error": "Unknown action"}, 404)
    if (
        request.headers.get("x-maskdiff") != TOKEN
        or request.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        return JSONResponse({"error": "Reload the local form"}, 403)
    if not busy.acquire(blocking=False):
        return JSONResponse({"error": "Another audit is running"}, 409)
    try:
        body = bytearray()
        async for chunk in request.stream():
            if len(body) + len(chunk) > MAX_INPUT:
                return JSONResponse({"error": "Upload over 256 MiB. Use a smaller batch."}, 413)
            body.extend(chunk)
        return await run_in_threadpool(handle, body, action)
    except ClientDisconnect:
        return JSONResponse({"error": "Incomplete upload"}, 400)
    except UnicodeError:
        return JSONResponse({"error": "Invalid UTF-8"}, 422)
    except (ConfigError, Invalid) as exc:
        return JSONResponse({"error": str(exc)}, 422)
    finally:
        busy.release()
