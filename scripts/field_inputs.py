"""Prepare pinned public annotations and run independent exporters in isolated environments."""

import argparse
import hashlib
import io
import json
import os
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image
from pycocotools import mask

FILES = {
    "coco": ("coco.json", "e8c7f7908f1d7278341fae127d0da654f102f11bd7b21d8aeefa635b8c810b6f", 320),
    "taco": ("taco.json", "812c2e3f0d336b437f276597715de2abb08bb8a641599c45f593d233ec66457b", 64),
    "penn": ("penn.zip", "9095a9613c95586f1c7f2a327d454833d16e0f5e17e5f83d35027ffd315b48e2", 170),
}


def write_json(dest, obj):
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(obj, sort_keys=True, separators=(",", ":")), encoding="utf-8")


def pedestrians(path):
    data = {"categories": [{"id": 1, "name": "person"}], "images": [], "annotations": []}
    with ZipFile(path) as z:
        keys = sorted(s for s in z.namelist() if s.endswith("_mask.png") and "/PedMasks/" in s)
        for i, name in enumerate(keys, 1):
            a = np.asarray(Image.open(io.BytesIO(z.read(name))))
            h, w = a.shape
            data["images"].append(
                dict(id=i, file_name=Path(name).name.replace("_mask", ""), width=w, height=h)
            )
            for instance in np.unique(a):
                if instance == 0:
                    continue
                pixels = np.asfortranarray(a == instance, dtype=np.uint8)
                seg = mask.encode(pixels)
                box = mask.toBbox(seg).tolist()
                seg["counts"] = seg["counts"].decode("ascii")
                data["annotations"].append(
                    dict(
                        id=len(data["annotations"]) + 1,
                        image_id=i,
                        category_id=1,
                        iscrowd=0,
                        segmentation=seg,
                        bbox=box,
                        area=int(pixels.sum()),
                    )
                )
    return data


def prepare(root, key, holdout=False):
    filename, sha, n = FILES[key]
    path = root / filename
    if hashlib.sha256(path.read_bytes()).hexdigest() != sha:
        raise ValueError("Unexpected dataset digest: " + filename)
    raw = pedestrians(path) if key == "penn" else json.loads(path.read_bytes())

    def priority(im):
        return hashlib.sha256(f"maskdiff-field-v1/{key}/{im['id']}".encode()).digest()

    offset = n if holdout else 0
    if holdout:
        n = {"coco": 160, "taco": 32}[key]
    images = sorted(raw["images"], key=priority)[offset : offset + n]
    ids = {im["id"] for im in images}
    assert len(ids) == n
    categories = sorted(raw["categories"], key=lambda c: c["id"])
    data = dict(
        images=[{k: im[k] for k in ("file_name", "id", "width", "height")} for im in images],
        categories=categories,
        annotations=[a for a in raw["annotations"] if a["image_id"] in ids],
    )
    mapping = {
        "confirmed": True,
        "source_names": {str(c["id"]): c["name"] for c in categories},
        "map": {str(c["id"]): i for i, c in enumerate(categories)},
        "target_names": {str(i): c["name"] for i, c in enumerate(categories)},
    }
    folder = root / (key + "-holdout" if holdout else key)
    write_json(folder / "source.json", data)
    write_json(folder / "map.json", mapping)
    print(
        key, n, len(data["annotations"]), sum(a["iscrowd"] for a in data["annotations"]), flush=True
    )


def export_sv(folder, data, mapping):
    from supervision.dataset.formats.coco import coco_annotations_to_detections
    from supervision.dataset.formats.yolo import detections_to_yolo_annotations

    all_rows = defaultdict(list)
    for a in data["annotations"]:
        all_rows[a["image_id"]].append(a)
    target = folder / "sv"
    target.mkdir()
    for image in data["images"]:
        w, h = image["width"], image["height"]
        anns = all_rows[image["id"]]
        lines = []
        if anns:
            det = coco_annotations_to_detections(
                anns, (w, h), with_masks=True, mask_rasterizer="pycocotools"
            )
            det.class_id = np.array([mapping[str(int(c))] for c in det.class_id], dtype=np.int32)
            lines = detections_to_yolo_annotations(
                det, (h, w), approximation_percentage=0, ignore_crowd=True, merge_segments=True
            )
        f = target / Path(image["file_name"]).with_suffix(".txt")
        f.parent.mkdir(exist_ok=True, parents=True)
        f.write_text("\n".join(lines), encoding="utf8")
    print(folder, len(list(target.rglob("*.txt"))), flush=True)


def export_ultra(folder, data, mapping):
    from ultralytics.data.converter import convert_coco

    # convert_coco(cls91to80=False) subtracts one. Reindex only its temporary input.
    for a in data["annotations"]:
        a["category_id"] = mapping[str(a["category_id"])] + 1
    for cat in data["categories"]:
        cat["id"] = mapping[str(cat["id"])] + 1
    with tempfile.TemporaryDirectory(dir=folder) as tmp:
        base = Path(tmp)
        write_json(base / "annotations/instances_val.json", data)
        convert_coco(
            labels_dir=str(base / "annotations"),
            save_dir=str(base / "export"),
            use_segments=True,
            cls91to80=False,
        )
        shutil.copytree(base / "export/labels/val", folder / "ultra")
    print(folder, len(list((folder / "ultra").rglob("*.txt"))), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["prepare", "sv", "ultra"])
    parser.add_argument("--root", type=Path, default=Path(".local/real"))
    parser.add_argument("--datasets", nargs="+", choices=list(FILES), default=list(FILES))
    parser.add_argument("--holdout", action="store_true")
    args = parser.parse_args()
    for key in args.datasets:
        if args.holdout and key == "penn":
            continue
        folder = args.root / (key + "-holdout" if args.holdout else key)
        if args.action == "prepare":
            prepare(args.root, key, args.holdout)
        else:
            os.environ["YOLO_CONFIG_DIR"] = str(args.root.resolve() / "yolo_config")
            os.environ["YOLO_OFFLINE"] = "true"
            os.environ["YOLO_AUTOINSTALL"] = "false"
            exporter = export_sv if args.action == "sv" else export_ultra
            exporter(
                folder,
                json.loads((folder / "source.json").read_bytes()),
                json.loads((folder / "map.json").read_bytes())["map"],
            )
