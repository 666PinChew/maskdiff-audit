import base64
import csv
import io
import json
import re
import subprocess
import sys

import pytest
from fastapi.testclient import TestClient

from maskdiff.analysis import analyze
from maskdiff.inputs import canonical
from maskdiff.report import bundle
from maskdiff.sample import materialize, sample
from maskdiff.web import TOKEN, app


def cli(*args):
    return subprocess.run(
        [sys.executable, "-m", "maskdiff", *args], capture_output=True, timeout=60
    )


def extract(html, ident):
    result = re.search(b'id="' + ident.encode() + b'-data">([A-Za-z0-9+/=]+)</script>', html)
    assert result
    return base64.b64decode(result[1], validate=True)


def test_process_exit_codes(tmp_path):
    inputs = tmp_path / "in"
    materialize(inputs)
    out = tmp_path / "out"
    args = [
        "compare",
        "--coco",
        inputs / "coco.json",
        "--labels",
        inputs / "labels",
        "--mapping",
        inputs / "mapping.json",
        "--out",
        out,
    ]
    assert cli("--help").returncode == 0
    wrong = cli("compare", "--fake")
    assert wrong.returncode == 1 and wrong.stderr
    draft = tmp_path / "draft.json"
    assert cli("suggest", "--coco", inputs / "coco.json", "--out", draft).returncode == 0
    assert json.loads(draft.read_bytes())["confirmed"] is False
    assert cli(*args, "--mapping", draft).returncode == 1
    assert not out.exists()
    ok = cli(*args)
    assert ok.returncode == 0 and b"6 changed" in ok.stdout
    assert cli(*args).returncode == 1
    assert (out / "metrics.json").read_bytes() == canonical(analyze(*sample()).metrics)
    (inputs / "labels/bench/washer.txt").write_bytes(b"1 1 1")
    partial = tmp_path / "partial"
    assert cli(*args, "--out", partial).returncode == 2
    assert (partial / "report.html").is_file()
    assert cli(*args, "--out", inputs / "coco.json/child").returncode == 3


@pytest.fixture
def client():
    with TestClient(app, base_url="http://127.0.0.1") as http:
        http.headers.update({"X-MaskDiff": TOKEN})
        yield http


def payload():
    data, files, cfg = sample()
    return dict(coco=canonical(data).decode(), total=len(files), files=files, mapping=cfg)


def test_web(client):
    assert TOKEN in client.get("/").text
    assert client.get("/demo").status_code == 200
    req = payload()
    proposal = client.post("/api/suggest", json={"coco": req["coco"]}).json()
    assert not proposal["confirmed"]
    assert client.post("/api/compare", json=dict(req, total=11)).status_code == 422
    assert client.post("/api/compare", json=dict(req, mapping=proposal)).status_code == 422
    res = client.post("/api/compare", json=req)
    assert res.status_code == 200 and res.headers["x-audit-code"] == "0"
    expected = bundle(analyze(*sample()))
    for key, ext in [("metrics", "json"), ("csv", "csv")]:
        assert extract(res.content, key) == expected["metrics." + ext]
    req["files"].pop()
    req["total"] -= 1
    assert client.post("/api/compare", json=req).headers["x-audit-code"] == "2"
    for headers in [{"X-MaskDiff": ""}, {"Sec-Fetch-Site": "cross-site"}]:
        assert client.post("/api/compare", json=req, headers=headers).status_code == 403
    assert client.get("/", headers={"host": "example.org"}).status_code == 400


def test_import_1001(client):
    data, files, cfg = sample()
    data["images"] = []
    data["annotations"] = []
    files = []
    for i in range(1001):
        key = f"工件/{i}/sample"
        data["images"].append(dict(id=i, width=8, height=8, file_name=key + ".png"))
        data["annotations"].append(
            dict(id=i, image_id=i, category_id=7, segmentation=[[0, 0, 8, 0, 8, 8, 0, 8]])
        )
        files.append((key + ".txt", "0 0 0 1 0 1 1 0 1"))
    req = dict(coco=canonical(data).decode(), files=files, total=1001, mapping=cfg, limit=1)
    res = client.post("/api/compare", json=req)
    assert res.status_code == 200
    expected = analyze(data, files, cfg, limit=1)
    assert expected.metrics["totals"]["compared"] == 1001
    assert extract(res.content, "metrics") == canonical(expected.metrics)


def test_safe_exports():
    data, files, cfg = sample()
    secret = "InternalRun_54321"
    data["images"][0]["file_name"] = "=" + secret + ".png"
    files[0] = ("=" + secret + ".txt", files[0][1])
    data["annotations"][0]["id"] = 99999999999999999999
    cfg["source_names"]["7"] = data["categories"][0]["name"] = "</script><script>alert(4)</script>"
    job = analyze(data, files, cfg)
    raw = bundle(job)
    assert b"<script>alert(4)" not in raw["report.html"]
    assert b"'=Internal" in raw["metrics.csv"]
    rows = list(csv.reader(io.StringIO(raw["metrics.csv"].decode())))
    assert len(set(map(len, rows))) == 1
    for shapes in [True, False]:
        shared = bundle(job, shared=True, shapes=shapes)
        html = shared["report.html"]
        layers = extract(html, "layer")
        assert bool(json.loads(layers)) == shapes
        assert extract(html, "metrics") == shared["metrics.json"]
        for part in [*shared.values(), layers, extract(html, "csv")]:
            for token in [
                secret.encode(),
                b"alert(4)",
                b"99999999999999999999",
                b"line-01/",
                b'"refs"',
                b'"image_id"',
            ]:
                assert token not in part
    assert job.metrics["images"][0]["path"] == "=" + secret + ".png"


def test_deterministic_preview():
    data, files, cfg = sample()
    data["images"].reverse()
    data["annotations"].reverse()
    assert canonical(analyze(data, files, cfg).metrics) == canonical(analyze(*sample()).metrics)
    assert not json.loads(extract(bundle(analyze(*sample(), limit=0))["report.html"], "layer"))


def test_aborted_upload_releases_lock():
    import asyncio

    from starlette.requests import Request

    from maskdiff.web import audit, busy

    async def disconnect():
        return {"type": "http.disconnect"}

    req = Request(
        {"type": "http", "headers": [(b"x-maskdiff", TOKEN.encode())]}, receive=disconnect
    )
    assert asyncio.run(audit("compare", req)).status_code == 400
    assert not busy.locked()
