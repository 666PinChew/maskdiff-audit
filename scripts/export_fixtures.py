"""Optional interoperability lab. Run in a separate environment with supervision and labelme2yolo."""

import argparse
import json
import shutil
import subprocess
from pathlib import Path

import supervision as sv
from PIL import Image


def write(path, obj):
    path.write_text(json.dumps(obj, indent=2) + "\n", encoding="utf-8")


def main(root: Path):
    source = root / "source"
    source.mkdir(parents=True, exist_ok=False)
    coco = dict(images=[], annotations=[], categories=[{"id": 7, "name": "part"}])
    # One dataset described two ways, with hand-specified, integer vertices.
    polygons = [
        [[8, 8], [56, 8], [56, 56], [8, 56]],
        [[10, 10], [50, 10], [50, 28], [25, 28], [25, 52], [10, 52]],
        [[6, 14], [54, 10], [43, 51], [11, 53]],
        [[13, 8], [57, 21], [19, 54]],
    ]
    for i, points in enumerate(polygons, 1):
        name = f"part_{i}.png"
        Image.new("RGB", (64, 64), "#223344").save(source / name)
        labelme = dict(
            version="5.6.1",
            flags={},
            imagePath=name,
            imageData=None,
            imageHeight=64,
            imageWidth=64,
            shapes=[
                dict(label="part", points=points, group_id=None, shape_type="polygon", flags={})
            ],
        )
        write(source / f"part_{i}.json", labelme)
        coco["images"].append(dict(id=i, file_name=name, width=64, height=64))
        x, y = zip(*points, strict=True)
        area = (
            abs(
                sum(
                    a * d - c * b
                    for (a, b), (c, d) in zip(points, points[1:] + points[:1], strict=True)
                )
            )
            / 2
        )
        coco["annotations"].append(
            dict(
                id=i,
                image_id=i,
                category_id=7,
                iscrowd=0,
                segmentation=[[v for pt in points for v in pt]],
                area=area,
                bbox=[min(x), min(y), max(x) - min(x), max(y) - min(y)],
            )
        )
    write(root / "coco.json", coco)
    write(
        root / "map.json",
        dict(confirmed=True, map={"7": 0}, source_names={"7": "part"}, target_names={"0": "part"}),
    )
    ds = sv.DetectionDataset.from_coco(
        str(source), str(root / "coco.json"), force_masks=True, mask_rasterizer="pycocotools"
    )
    ds.as_yolo(
        annotations_directory_path=str(root / "supervision"), data_yaml_path=str(root / "data.yaml")
    )
    binary = shutil.which("labelme2yolo")
    if binary is None:
        raise SystemExit("Activate the exporter environment so labelme2yolo is on PATH")
    subprocess.run(
        [
            binary,
            "--json_dir",
            str(source),
            "--output_dir",
            str(root / "labelme"),
            "--val_size",
            "0",
            "--output_format",
            "polygon",
            "--seed",
            "42",
            "--deterministic_labels",
            "part",
        ],
        check=True,
    )
    # This exporter appends a unique suffix. Only our four known fixture IDs are reconciled.
    target = root / "labelme-aligned"
    target.mkdir()
    for i in range(1, len(polygons) + 1):
        (original,) = (root / "labelme" / "labels" / "train").glob(f"part_{i}_*.txt")
        shutil.copyfile(original, target / f"part_{i}.txt")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("folder", type=Path)
    main(cli.parse_args().folder)
