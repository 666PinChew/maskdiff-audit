"""Independent pixel and instance oracle for the pinned field study.

No MaskDiff import. Use vertical parity toggles and a symbolic right/down tie
break, instead of sorting intersections and painting horizontal spans.
"""

import argparse
import json
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path

import cv2
import numpy as np
from pycocotools import mask as cm


def bitmap(tokens, h, w, unit):
    values = [
        Decimal(v) * (w if i % 2 == 0 else h) if unit else Decimal(v) for i, v in enumerate(tokens)
    ]
    scale = 10 ** max([1] + [-v.as_tuple().exponent for v in values])
    points = [
        (int(x * scale), int(y * scale)) for x, y in zip(values[::2], values[1::2], strict=True)
    ]
    # A center on an edge is sampled at (x + .5 + eps, y + .5 + eps²).
    # At a positive slope the crossing therefore lies strictly below the center.
    changes = np.zeros((w, h + 1), np.uint8)
    half = scale // 2
    for (x, y), (r, b) in zip(points, points[1:] + points[:1], strict=True):
        if x == r:
            continue
        if r < x:
            x, r, y, b = r, x, b, y
        dx, dy = r - x, b - y
        for col in range(max(0, (x - half) // scale), min(w, r // scale + 1)):
            sample = scale * col + half
            if x <= sample < r:
                numerator = y * dx + dy * (sample - x) - half * dx
                den = dx * scale
                row = numerator // den + 1 if dy > 0 else -(-numerator // den)
                changes[col, min(h, max(0, row))] ^= 1
    np.bitwise_xor.accumulate(changes, axis=1, out=changes)
    return np.ascontiguousarray(changes[:, :h].T).view(bool)


def decode(s, h, w):
    if isinstance(s, dict):
        encoded = cm.frPyObjects(s, h, w) if isinstance(s["counts"], list) else s
        return cm.decode(encoded).astype(bool)
    out = np.zeros((h, w), bool)
    for part in s:
        out |= bitmap(part, h, w, False)
    return out


def holes(a):
    # Different labeling backend from the library. Mark exterior using all four borders.
    out = np.zeros(a.shape, bool)
    x, y, w, h = cv2.boundingRect(a.view(np.uint8))
    if not w or not h:
        return out, []
    roi = np.ascontiguousarray(~a[y : y + h, x : x + w], np.uint8)
    n, ids, stats, _ = cv2.connectedComponentsWithStats(roi, connectivity=4)
    keep = np.ones(n, bool)
    keep[0] = False
    keep[ids[0, :]] = keep[ids[-1, :]] = False
    keep[ids[:, 0]] = keep[ids[:, -1]] = False
    out[y : y + h, x : x + w] = keep[ids]
    return out, sorted(stats[keep, cv2.CC_STAT_AREA].tolist())


def compare(left, right, h, w):
    def side(masks):
        fg = np.zeros((h, w), bool)
        void = np.zeros_like(fg)
        sizes = []
        identities = Counter()
        for m in masks:
            fg |= m
            holes_mask, areas = holes(m)
            void |= holes_mask
            sizes += areas
            identities[np.packbits(m, bitorder="little").tobytes()] += 1
        return fg, void, sizes, identities

    a, void, holes_a, original = side(left)
    b, _, holes_b, export = side(right)
    return dict(
        inter=int((a & b).sum()),
        union=int((a | b).sum()),
        added=int((~a & b).sum()),
        lost=int((a & ~b).sum()),
        count_delta=len(right) - len(left),
        added_in_void=int((void & ~a & b).sum()),
        left_holes=len(holes_a),
        right_holes=len(holes_b),
        left_hole_area=sum(holes_a),
        right_hole_area=sum(holes_b),
        changed=original != export,
    )


def evaluate(folder, tool):
    data = json.loads((folder / "source.json").read_bytes(), parse_float=Decimal)
    mapping = json.loads((folder / "map.json").read_bytes())["map"]
    reverse = {v: int(k) for k, v in mapping.items()}
    rows = defaultdict(list)
    for a in data["annotations"]:
        if not a["iscrowd"]:
            rows[a["image_id"]].append(a)
    result = {}
    for im in data["images"]:
        key = im["file_name"]
        path = folder / tool / Path(key).with_suffix(".txt")
        if not path.exists():
            result[key] = {"status": "missing"}
            continue
        src, dst = defaultdict(list), defaultdict(list)
        for a in rows[im["id"]]:
            src[a["category_id"]].append(a["segmentation"])
        for line in path.read_text(encoding="utf8").splitlines():
            if line.strip():
                idx, *tokens = line.split()
                dst[reverse[int(idx)]].append(tokens)
        h, w = im["height"], im["width"]
        entry = {"status": "ok", "groups": {}}
        for cat in sorted(set(src) | set(dst)):
            if any(len(t) < 6 or len(t) % 2 for t in dst[cat]):
                entry = {"status": "non_polygon"}
                break
            left = [decode(s, h, w) for s in src[cat]]
            right = [bitmap(tokens, h, w, True) for tokens in dst[cat]]
            if any(not m.any() for m in left + right):
                entry = {"status": "empty_raster"}
                break
            entry["groups"][str(cat)] = compare(left, right, h, w)
            del left, right
        result[key] = entry
    (folder / (tool + "-reference.json")).write_text(
        json.dumps(result, sort_keys=True), encoding="utf8"
    )
    print(folder.name, tool, Counter(r["status"] for r in result.values()), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("tool", choices=["sv", "ultra"])
    parser.add_argument("--root", type=Path, default=Path(".local/real"))
    parser.add_argument("--datasets", nargs="+", default=["coco", "penn", "taco"])
    args = parser.parse_args()
    for key in args.datasets:
        evaluate(args.root / key, args.tool)
