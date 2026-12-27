"""Inject known edits into isolated real silhouettes and verify the exact expected observations."""

import argparse
import json
from collections import Counter
from pathlib import Path

import cv2
import numpy as np
from field_reference import bitmap
from pycocotools import mask as cm

from maskdiff.analysis import analyze


def encode(a):
    rle = cm.encode(np.asfortranarray(a, np.uint8))
    rle["counts"] = rle["counts"].decode("ascii")
    return rle


def check(folder, tool, n):
    data = json.loads((folder / "source.json").read_bytes())
    # Assign two local class IDs solely for the injected class swap.
    config = dict(
        confirmed=True, source_names={"1": "original", "2": "other"}, map={"1": 0, "2": 1}
    )
    batch = dict(
        categories=[dict(id=1, name="original"), dict(id=2, name="other")],
        images=[],
        annotations=[],
    )
    files = []
    used = 0
    expected = {}
    for im in data["images"]:
        h, w = im["height"], im["width"]
        label = folder / tool / Path(im["file_name"]).with_suffix(".txt")
        if not label.is_file() or h * w > 16777216:
            continue
        for line in label.read_text().splitlines():
            tokens = line.split()[1:]
            if len(tokens) < 6:
                continue
            a = bitmap(tokens, h, w, True)
            core = cv2.erode(
                a.view(np.uint8),
                np.ones((3, 3), np.uint8),
                borderType=cv2.BORDER_CONSTANT,
                borderValue=0,
            )
            if core.any():
                break
        else:
            continue
        used += 1
        y, x = np.unravel_index(core.argmax(), core.shape)
        punctured = a.copy()
        punctured[y, x] = False
        area = int(a.sum())
        original = encode(a)
        line = "0 " + " ".join(tokens)
        for event, target in (
            ("clean", line),
            ("drop", ""),
            ("duplicate", line + "\n" + line),
            ("pixel", line),
            ("swap", "1" + line[1:]),
            ("missing", None),
        ):
            idx = len(batch["images"]) + 1
            name = f"{used}_{event}"
            batch["images"].append(dict(id=idx, width=w, height=h, file_name=name + ".png"))
            ann = dict(
                id=idx,
                image_id=idx,
                category_id=1,
                iscrowd=0,
                segmentation=encode(punctured) if event == "pixel" else original,
            )
            if event == "clean" and used % 2 == 0:
                ann["area"] = area * 2
            batch["annotations"].append(ann)
            if target is not None:
                files.append((name + ".txt", target))
            expected[name + ".png"] = (event, area)
        if used == n:
            break
    if used != n:
        raise ValueError("Insufficient nonempty real contours")
    report = analyze(batch, files, config, limit=0).metrics
    totals = Counter()
    for im in report["images"]:
        event, area = expected[im["path"]]
        if event == "missing":
            ok = im["status"] == "invalid" and im["reason"] == "missing_label" and not im["groups"]
        else:
            if im["status"] != "compared":
                raise AssertionError((event, im.get("reason")))
            g = im["groups"][0]
            ok = {
                "clean": not g["signals"] and g["inter"] == g["union"] == area,
                "drop": g["lost"] == area and g["count_delta"] == -1 and "count" in g["signals"],
                "duplicate": g["inter"] == g["union"] == area
                and g["count_delta"] == 1
                and g["overlap_changed_px"] == area
                and "count" in g["signals"],
                "pixel": g["added_in_void"] == g["added"] == 1
                and g["lost"] == 0
                and "hole_coverage" in g["signals"],
                "swap": len(im["groups"]) == 2
                and g["lost"] == area
                and im["groups"][1]["added"] == area
                and all("coverage" in group["signals"] for group in im["groups"]),
            }[event]
        totals[event if ok else event + "_error"] += 1
    for event in ("clean", "drop", "duplicate", "pixel", "swap", "missing"):
        if totals[event] != n:
            raise AssertionError((folder.name, tool, totals))
    print(folder.name, tool, dict(totals), flush=True)
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(".local/real"))
    parser.add_argument("--n", type=int, default=12)
    parser.add_argument("--tool", choices=["sv", "ultra"], required=True)
    args = parser.parse_args()
    result = {}
    for dataset in ("coco", "penn", "taco"):
        result[dataset] = check(args.root / dataset, args.tool, args.n)
    (args.root / (args.tool + "-controls.json")).write_text(
        json.dumps(result, indent=2), encoding="utf8"
    )
