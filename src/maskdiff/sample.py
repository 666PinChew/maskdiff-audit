"""Synthetic, redistributable examples. No image or network required."""

from __future__ import annotations

import math

import numpy as np
from pycocotools import mask as cm

from .inputs import canonical


def _rle(mask: np.ndarray):
    enc = cm.encode(np.asfortranarray(mask, dtype=np.uint8))
    return {"size": enc["size"], "counts": enc["counts"].decode("ascii")}


def sample():
    coco = {
        "categories": [{"id": 7, "name": "component"}, {"id": 31, "name": "seal"}],
        "images": [],
        "annotations": [],
    }
    mapping: dict = {
        "confirmed": True,
        "map": {"7": 0, "31": 1},
        "source_names": {"7": "component", "31": "seal"},
        "target_names": {"0": "component", "1": "seal"},
    }
    files = []

    def add(name, old, new, cat=7, w=512, h=384):
        idx = len(coco["images"]) + 1
        coco["images"].append({"file_name": name + ".png", "id": idx, "height": h, "width": w})
        for seg in old:
            coco["annotations"].append(
                {
                    "image_id": idx,
                    "category_id": cat,
                    "id": 100 + len(coco["annotations"]),
                    "segmentation": seg,
                    "iscrowd": 0,
                }
            )
        lines = []
        for path in new:
            parts = [str(mapping["map"][str(cat)])] + [
                f"{v / (w if i % 2 == 0 else h):.12f}" for i, v in enumerate(path)
            ]
            lines.append(" ".join(parts))
        files.append((name + ".txt", "\n".join(lines) + "\n"))

    def rect(x, y, r, b):
        return [x, y, r, y, r, b, x, b]

    def circle(x, y, r):
        return [
            round(v)
            for i in range(128)
            for v in (x + r * math.cos(i * math.pi / 64), y + r * math.sin(i * math.pi / 64))
        ]

    # The 200-pixel reference is a bit pattern, independent of the polygon converter.
    washer = np.ones((25, 40), bool)
    washer[7:17, 10:30] = False
    add("bench/washer", [_rle(washer)], [rect(0, 0, 40, 25)], 31, 40, 25)
    yy, xx = np.ogrid[0.5:384, 0.5:512]
    d = (xx - 256) ** 2 + (yy - 192) ** 2
    gasket = (d <= 158**2) & (d > 85**2)
    for k in range(8):
        x = 256 + 123 * math.cos(k * math.pi / 4)
        y = 192 + 123 * math.sin(k * math.pi / 4)
        gasket &= (xx - x) ** 2 + (yy - y) ** 2 >= 16**2
    add("line-01/flange_017", [_rle(gasket)], [circle(256, 192, 158)])
    add(
        "line-01/joint_018",
        [[rect(60, 64, 252, 320)], [rect(252, 64, 452, 320)]],
        [rect(60, 64, 288, 320), rect(288, 64, 452, 320)],
    )
    pieces = [rect(76, 112, 232, 272), rect(280, 112, 436, 272)]
    add("line-01/bracket_019", [pieces], pieces)
    # A power-of-two canvas keeps the normalized coordinates exact for this translation.
    add("line-02/seal_020", [[circle(256, 256, 144)]], [circle(264, 248, 144)], 31, h=512)
    add(
        "line-02/tab_021",
        [[rect(128, 60, 384, 324)]],
        [[128, 60, 384, 60, 384, 323, 383, 323, 383, 324, 128, 324]],
    )
    for idx in range(4):
        path = rect(80 + idx * 15, 80, 432 - idx * 15, 304)
        add(f"control/part_0{idx + 22}", [[path]], [path])
    return coco, files, mapping


def materialize(dest):
    data, files, mapping = sample()
    dest.mkdir(parents=True, exist_ok=False)
    (dest / "coco.json").write_bytes(canonical(data))
    (dest / "mapping.json").write_bytes(canonical(mapping))
    for name, body in files:
        p = dest / "labels" / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body.encode())
