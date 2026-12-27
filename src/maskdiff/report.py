"""Self-contained report bundle. No source paths are served by the Web API."""

from __future__ import annotations

import base64
import copy
import csv
import io
import struct
import zlib
from importlib.resources import files

import numpy as np
from jinja2 import Environment, StrictUndefined

from .analysis import Audit, rank, summarize
from .geometry import bbox, edge_diff
from .inputs import canonical, parse_image

ASSETS = files("maskdiff").joinpath("assets")
ENV = Environment(autoescape=True, undefined=StrictUndefined)


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def template(name: str, **kw) -> str:
    def asset(item):
        return ASSETS.joinpath(item).read_text(encoding="utf-8")

    return ENV.from_string(asset(name + ".html")).render(
        css=asset("style.css"), js=asset(name + ".js"), viewer_license=asset("license.txt"), **kw
    )


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def png(arr: np.ndarray) -> str:
    """Encode only our four internal palette indices. No external image parser."""
    h, w = arr.shape
    if not h or not w or arr.dtype != np.uint8 or arr.max() > 3:
        raise ValueError("Expected a nonempty 2-bit palette")
    # Each row starts with the PNG filter byte 0. Pad the last group of four.
    rows = np.zeros((h, 1 + (w + 3) // 4), np.uint8)
    for pos in range(4):
        cols = arr[:, pos::4]
        rows[:, 1 : 1 + cols.shape[1]] |= cols << (6 - 2 * pos)
    header = struct.pack(">IIBBBBB", w, h, 2, 3, 0, 0, 0)
    palette = bytes([0, 0, 0, 44, 101, 115, 253, 122, 86, 106, 179, 255])
    return b64(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"PLTE", palette)
        + _chunk(b"tRNS", b"\x00")
        + _chunk(b"IDAT", zlib.compress(rows.tobytes(), 9))
        + _chunk(b"IEND", b"")
    )


def _runs(edges: np.ndarray, vertical: bool, cap: int = 6000) -> str | None:
    ends = np.diff(np.pad(edges.astype(np.int8), ((0, 0), (1, 1))), axis=1)
    y, x = np.where(ends == 1)
    if len(y) > cap:
        return None
    stop = np.where(ends == -1)[1]
    if vertical:
        return "".join(f"M{j} {i}V{k}" for j, i, k in zip(y, x, stop, strict=True))
    return "".join(f"M{i} {j}H{k}" for j, i, k in zip(y, x, stop, strict=True))


def outlines(objects, box):
    x, y, r, b = box
    h = np.zeros((b - y + 1, r - x), bool)
    v = np.zeros((b - y, r - x + 1), bool)
    for ob in objects:
        a = ob.mask
        m = a[y:b, x:r]
        h[1:-1] |= m[:-1] ^ m[1:]
        v[:, 1:-1] |= m[:, :-1] ^ m[:, 1:]
        h[0] |= m[0] ^ (a[y - 1, x:r] if y else False)
        h[-1] |= m[-1] ^ (a[b, x:r] if b < a.shape[0] else False)
        v[:, 0] |= m[:, 0] ^ (a[y:b, x - 1] if x else False)
        v[:, -1] |= m[:, -1] ^ (a[y:b, r] if r < a.shape[1] else False)
    hp, vp = _runs(h, False), _runs(v.T, True)
    if hp is not None and vp is not None:
        return {"path": hp + vp}
    # A high-frequency contour can dwarf the full report. Retain pixel edges.
    return {"bitmap": png((h[:-1] | h[1:] | v[:, :-1] | v[:, 1:]).astype(np.uint8) * 2)}


def windows(delta: np.ndarray, fg: np.ndarray):
    # Fixed local tiles for widely separated changes. No downsampling.
    h, w = fg.shape
    x, y, r, b = bbox(delta) or bbox(fg) or [0, 0, w, h]
    if max(r - x, b - y) <= 704:
        pad = max(8, min(32, max(r - x, b - y) // 8))
        yield [max(0, x - pad), max(0, y - pad), min(w, r + pad), min(h, b + pad)]
        return
    active = delta if delta.any() else fg
    candidates = []
    for yy in range(y, b, 384):
        for xx in range(x, r, 384):
            pixels = int(active[yy : yy + 384, xx : xx + 384].sum())
            if pixels:
                candidates.append((-pixels, yy, xx))
    for _, yy, xx in sorted(candidates)[:3]:
        yield [xx, yy, min(xx + 384, w), min(yy + 384, h)]


def preview(audit: Audit, info: dict) -> dict:
    im = audit.images[info["path"]]
    left, right, _ = parse_image(im, audit.reverse)
    row = min(info["groups"], key=rank)
    cid = int(row["class_id"])
    threshold = audit.metrics["settings"]["hole_threshold_px"]
    a, b = (summarize(groups[cid], im.shape, threshold) for groups in (left, right))
    src, dst = a.foreground, b.foreground
    _, _, internal = edge_diff(a.owner, b.owner)
    delta = (src ^ dst) | internal | (a.coverage != b.coverage)
    tiles = []
    shown = 0
    for box in windows(delta, src | dst):
        x, y, r, end = box
        old = src[y:end, x:r]
        new = dst[y:end, x:r]
        colors = (old | new).astype(np.uint8)
        colors[old & ~new] = 3
        colors[new & ~old] = 2
        shown += int(delta[y:end, x:r].sum())
        tiles.append(
            {
                "box": box,
                "diff": png(colors),
                "original": png(old.astype(np.uint8)),
                "export": png(new.astype(np.uint8)),
                "before": outlines(left[cid], box),
                "after": outlines(right[cid], box),
            }
        )
    return {"class_id": str(cid), "tiles": tiles, "omitted_px": int(delta.sum()) - shown}


def _safe_cell(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def csv_bytes(data: dict) -> bytes:
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    keys = [
        "inter",
        "union",
        "added",
        "lost",
        "added_in_void",
        "count_delta",
        "area_l1",
        "edge_changes",
        "excluded_edges",
        "overlap_changed_px",
    ]
    stats = [
        "instances",
        "area",
        "holes",
        "hole_area",
        "large_holes",
        "large_hole_area",
        "small_holes",
        "small_hole_area",
        "overlap_px",
    ]
    writer.writerow(
        ["image", "status", "reason", "class_id", "signals", "notes", *keys]
        + [side + "_" + key for side in ("left", "right") for key in stats]
    )
    for im in data["images"]:
        prefix = [_safe_cell(im["path"]), im["status"], im.get("reason") or ""]
        if not im["groups"]:
            writer.writerow(prefix + [""] * (len(keys) + 3 + 2 * len(stats)))
        for row in im["groups"]:
            writer.writerow(
                [
                    *prefix,
                    row["class_id"],
                    "|".join(row["signals"]),
                    "|".join(row["notes"]),
                    *(row[k] for k in keys),
                    *(row[s][key] for s in ("left", "right") for key in stats),
                ]
            )
    for path in data["extra_labels"]:
        writer.writerow(
            [_safe_cell(path), "invalid", "unmatched_label"]
            + [""] * (len(keys) + 3 + 2 * len(stats))
        )
    return out.getvalue().encode("utf-8")


def public_view(metrics: dict, with_shapes: bool) -> tuple[dict, dict]:
    """Build a fresh allowlisted result. Do not embed original fields in shared files."""
    keep = [
        "schema",
        "raster",
        "metric_version",
        "diagnostic_version",
        "sampling_version",
        "settings",
        "totals",
        "incomplete",
        "unpreviewed_signals",
    ]
    safe = {key: copy.deepcopy(metrics[key]) for key in keep}
    ids = {k: str(i + 1) for i, k in enumerate(sorted(metrics["mapping"]["map"], key=int))}
    safe.update(
        shared=True,
        images=[],
        extra_labels=[f"Extra {i + 1}" for i in range(len(metrics["extra_labels"]))],
        ignored=[],
        mapping={"source_names": {v: "Class " + v for v in ids.values()}},
    )
    batch = copy.deepcopy(metrics["batch"])
    for row in batch["mapping_hints"] + batch["intersections"]:
        for k in ("from", "to", "source", "target"):
            if k in row:
                row[k] = ids[row[k]]
    safe["batch"] = batch
    lookup = {}
    for i, im in enumerate(metrics["images"]):
        alias = f"Sample {i + 1:04d}"
        lookup[im["path"]] = alias
        entry = {
            "path": alias,
            "status": im["status"],
            "reason": (im.get("reason") or "").split("@")[0],
            "groups": [],
        }
        for k in ("height", "width", "coverage_pair"):
            if k in im:
                entry[k] = im[k]
        for g in im["groups"]:
            public = {
                k: g[k]
                for k in (
                    "inter",
                    "union",
                    "added",
                    "lost",
                    "added_in_void",
                    "count_delta",
                    "area_l1",
                    "edge_changes",
                    "excluded_edges",
                    "overlap_changed_px",
                    "signals",
                    "notes",
                    "source_void_px",
                    "void_remaining_px",
                )
            }
            public["class_id"] = ids[g["class_id"]]
            for s in ("left", "right"):
                public[s] = {k: v for k, v in g[s].items() if k != "refs"}
            entry["groups"].append(public)
        safe["images"].append(entry)
    safe["previews"] = [lookup[p] for p in metrics["previews"]] if with_shapes else []
    if not with_shapes:
        safe["settings"]["previews"] = 0
        safe["unpreviewed_signals"] = sorted(
            {s for im in safe["images"] for g in im["groups"] for s in g["signals"]}
        )
    return safe, ids


def bundle(
    job: Audit, shared: bool = False, shapes: bool = True, *, demo: bool = False
) -> dict[str, bytes]:
    original = job.metrics
    if shared:
        data, ids = public_view(original, shapes)
    else:
        data = original
    index = {v["path"]: v for v in original["images"]}
    layers = []
    for name in original["previews"][: len(data["previews"])]:
        layer = preview(job, index[name])
        if shared:
            layer["class_id"] = ids[layer["class_id"]]
        layers.append(layer)
    metrics = canonical(data)
    csv_data = csv_bytes(data)
    html = template(
        "report",
        metrics=b64(metrics),
        csv=b64(csv_data),
        layers=b64(canonical(layers)),
        demo=demo and not shared and len(layers) == len(data["images"]),
    )
    return {"metrics.json": metrics, "metrics.csv": csv_data, "report.html": html.encode("utf-8")}
