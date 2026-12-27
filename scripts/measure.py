"""Generate repeatable local workloads. Install psutil in the audit environment."""

import argparse
import base64
import json
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psutil

from maskdiff.inputs import canonical
from maskdiff.sample import sample


def dataset(case):
    data, labels, cfg = sample()
    data["images"] = []
    data["annotations"] = []
    labels = []
    if case == "preview20":
        # Reuse the same ten authored inputs under a second logical root.
        for prefix in ("a", "b"):
            coco, files, _ = sample()
            offset = len(data["images"])
            for im in coco["images"]:
                im.update(id=im["id"] + offset, file_name=prefix + "/" + im["file_name"])
                data["images"].append(im)
            for ann in coco["annotations"]:
                ann.update(id=100 + len(data["annotations"]), image_id=ann["image_id"] + offset)
                data["annotations"].append(ann)
            labels.extend((prefix + "/" + name, body) for name, body in files)
        return data, labels, cfg
    w, h, n = {"tiny": (8, 8, 1001), "large": (4096, 4096, 1), "contour": (2048, 2048, 1)}[case]
    seg = [0, 0, w, 0, w, h, 0, h]
    if case == "contour":
        seg = [0, 0, w, 0, w, h] + [
            v for x in reversed(range(w)) for v in (x, h if x % 2 else h // 2)
        ]
    for idx in range(n):
        name = f"grid/sample_{idx:04d}"
        data["images"].append(dict(id=idx, file_name=name + ".png", width=w, height=h))
        data["annotations"].append(dict(id=idx, image_id=idx, category_id=7, segmentation=[seg]))
        labels.append((name + ".txt", "0 0 0 1 0 1 1 0 1\n"))
    return data, labels, cfg


def benchmark(case, root):
    data, labels, config = dataset(case)
    (root / "coco.json").write_bytes(canonical(data))
    (root / "map.json").write_bytes(canonical(config))
    for key, value in labels:
        path = root / "labels" / key
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(value.encode())
    start = time.perf_counter()
    peak = 0
    with subprocess.Popen(
        [
            sys.executable,
            "-m",
            "maskdiff",
            "compare",
            "--coco",
            "coco.json",
            "--mapping",
            "map.json",
            "--labels",
            "labels",
            "--out",
            "audit",
        ],
        cwd=root,
        stdout=subprocess.DEVNULL,
    ) as proc:
        handle = psutil.Process(proc.pid)
        while proc.poll() is None:
            try:
                # Windows venv executables can launch the actual interpreter as a child.
                processes = [handle, *handle.children(recursive=True)]
                peak = max(peak, sum(p.memory_info().rss for p in processes))
            except psutil.NoSuchProcess:
                break
            time.sleep(0.01)
        if proc.wait():
            raise RuntimeError(f"Audit exited with {proc.returncode}")
    elapsed = time.perf_counter() - start
    report = (root / "audit/report.html").read_bytes()

    def size(key):
        return (root / "audit" / key).stat().st_size

    components = re.findall(
        rb'type="application/octet-stream"[^>]*>([A-Za-z0-9+/=]+)</script>', report
    )
    encoded_layers = components[-1]
    plain = base64.b64decode(encoded_layers)
    contour = sum(len(c) for c in re.findall(rb'"path":"([^"]+)"', plain))
    png = sum(len(c) for c in re.findall(rb'"(?:bitmap|diff|original|export)":"([^"]+)"', plain))
    return dict(
        case=case,
        seconds=round(elapsed, 3),
        peak_rss_mib=round(peak / 1024**2, 1),
        html=len(report),
        json=size("metrics.json"),
        csv=size("metrics.csv"),
        viewer=len(report) - sum(map(len, components)),
        encoded_layers=len(encoded_layers),
        svg_path_chars=contour,
        png_base64_chars=png,
    )


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("cases", nargs="*", default=["tiny", "large", "contour", "preview20"])
    for case in cli.parse_args().cases:
        with tempfile.TemporaryDirectory() as name:
            print(json.dumps(benchmark(case, Path(name))), flush=True)
