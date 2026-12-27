"""Summarize saved reports against the independent pixel oracle. No source records in output."""

import argparse
import json
from collections import Counter
from pathlib import Path


def outcome(truth, assigned):
    return ("T" if truth == assigned else "F") + ("P" if assigned else "N")


def score(folder, tool, run):
    metrics = json.loads((folder / f"{run}-{tool}" / "metrics.json").read_bytes())
    ref = json.loads((folder / f"{tool}-reference.json").read_bytes())
    if set(ref) != {im["path"] for im in metrics["images"]} or len(ref) != len(metrics["images"]):
        raise ValueError("Reference manifest mismatch")
    images = Counter()
    groups = Counter()
    status = Counter()
    details = Counter()
    errors = Counter()
    for im in metrics["images"]:
        item = ref[im["path"]]
        expected = item.get("groups", {})
        if im["status"] != "compared":
            key = im["reason"].split("@")[0]
            status[key] += 1
            if item["status"] == "ok" and expected:
                errors["reference_scoreable_skipped"] += 1
            elif (
                item["status"] != "ok"
                and key
                not in {
                    "missing": {"unconfirmed_negative", "missing_label"},
                    "non_polygon": {"bbox_or_two_points", "degenerate"},
                    "empty_raster": {"empty_raster"},
                }[item["status"]]
            ):
                errors["reason"] += 1
            continue
        if set(expected) != {g["class_id"] for g in im["groups"]} or not expected:
            raise ValueError("Unexpected class list")
        positive = any(g["changed"] for g in expected.values())
        flagged = any(g["signals"] for g in im["groups"])
        images[outcome(positive, flagged)] += 1
        if not flagged and any(g.get("notes") for g in im["groups"]):
            details["notes_only_images"] += 1
        for g in im["groups"]:
            truth = expected[g["class_id"]]
            groups[outcome(truth["changed"], bool(g["signals"]))] += 1
            for name, val in truth.items():
                if name == "changed":
                    continue
                if name.startswith(("left_", "right_")):
                    side, metric = name.split("_", 1)
                    actual = g[side][metric]
                else:
                    actual = g[name]
                if actual != val:
                    errors[name] += 1
            for signal, expected_value in [
                ("count", bool(truth["count_delta"])),
                ("coverage", bool(truth["added"] + truth["lost"])),
                ("hole_coverage", bool(truth["added_in_void"])),
            ]:
                if (signal in g["signals"]) != expected_value:
                    errors["signal_" + signal] += 1
            details["one_pixel"] += int(truth["added"] + truth["lost"] == 1)
            details["iou_below_095"] += int(truth["inter"] * 20 < truth["union"] * 19)
            details["new_hole_pixels"] += truth["added_in_void"]
            details["hole_coverage_groups"] += int(truth["added_in_void"] > 0)
    if images["TP"] + images["FP"] != metrics["totals"]["changed"]:
        raise ValueError("Incorrect report summary")
    for table in (images, groups):
        for code in ("TP", "FP", "TN", "FN"):
            table.setdefault(code, 0)
    return {
        "images": images,
        "groups": groups,
        "not_scored": status,
        "details": details,
        "errors": errors,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(".local/real"))
    parser.add_argument("--run", default="rc1")
    parser.add_argument("--primary-only", action="store_true")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--strict", action="store_true")
    args = parser.parse_args()
    names = ["coco", "taco", "penn"]
    if not args.primary_only:
        names += ["coco-holdout", "taco-holdout"]
    results = {}
    for name in names:
        for tool in ("sv", "ultra"):
            results[name + "/" + tool] = score(args.root / name, tool, args.run)
    totals = {
        key: sum((item[key] for item in results.values()), Counter())
        for key in ("images", "groups", "errors", "details", "not_scored")
    }
    for key in ("images", "groups"):
        for code in ("TP", "FP", "TN", "FN"):
            totals[key].setdefault(code, 0)
    report = {"totals": totals, "by_dataset_and_exporter": results}
    print(json.dumps(totals, indent=2))
    if args.out:
        args.out.write_text(
            json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf8", newline="\n"
        )
    if args.strict and (
        totals["errors"] or any(totals[k][v] for k in ("images", "groups") for v in ("FP", "FN"))
    ):
        raise SystemExit("Regression against reference data")


if __name__ == "__main__":
    main()
