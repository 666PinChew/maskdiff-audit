"""Count-based, order-invariant instance and batch observations."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

import numpy as np

from .geometry import RASTER, Invalid, bbox, edge_diff, holes
from .inputs import ConfigError, Image, Object, parse_image, prepare, validate_map


@dataclass
class Side:
    foreground: np.ndarray
    owner: np.ndarray
    coverage: np.ndarray
    void: np.ndarray
    composition: Counter
    stats: dict


def signed_storage(n: int):
    """Store every code from -1 through n without wrapping on crowded images."""
    return np.int8 if n <= 127 else np.int16 if n <= 32767 else np.int32


def summarize(group: list[Object], shape: tuple[int, int], threshold: int) -> Side:
    owners = np.zeros(shape, signed_storage(len(group)))
    counts = np.zeros_like(owners)
    void = np.zeros(shape, bool)
    areas = []
    refs = []
    sizes = []
    composition: Counter[bytes] = Counter()
    for i, ob in enumerate(group, 1):
        mask = ob.mask
        owners[mask] = i
        counts += mask
        h, s = holes(mask)
        void |= h
        areas.append(int(mask.sum()))
        refs.append(dict(ob.ref, area=areas[-1], holes=len(s), hole_area=sum(s), box=bbox(mask)))
        sizes += s
        composition[ob.packed()] += 1
    owners[counts > 1] = -1
    fg = counts > 0
    large = [s for s in sizes if s >= threshold]
    stats = {
        "instances": len(group),
        "areas": sorted(areas),
        "area": int(fg.sum()),
        "holes": len(sizes),
        "hole_area": sum(sizes),
        "large_holes": len(large),
        "large_hole_area": sum(large),
        "small_holes": len(sizes) - len(large),
        "small_hole_area": sum(sizes) - sum(large),
        "overlap_px": int((counts > 1).sum()),
        "refs": refs,
    }
    return Side(fg, owners, counts, void, composition, stats)


def compare(a: Side, b: Side) -> dict[str, Any]:
    inter = int(np.count_nonzero(a.foreground & b.foreground))
    left, right = a.stats, b.stats
    lost = left["area"] - inter
    added = right["area"] - inter
    into = int(np.count_nonzero(a.void & b.foreground & ~a.foreground))
    edges, excluded, changed = edge_diff(a.owner, b.owner)
    n = max(left["instances"], right["instances"])

    def padded(seq):
        return [0] * (n - len(seq)) + seq

    l1 = sum(abs(x - y) for x, y in zip(padded(left["areas"]), padded(right["areas"]), strict=True))
    count = right["instances"] - left["instances"]
    multi = sum(ob.get("parts", 1) - 1 for ob in left["refs"])
    overlap_change = int(
        np.count_nonzero((a.coverage != b.coverage) & ((a.coverage > 1) | (b.coverage > 1)))
    )
    delta = (a.foreground ^ b.foreground) | changed | (a.coverage != b.coverage)
    events = {
        "count": count != 0,
        "multipart_hint": count > 0 and count == multi,
        "hole_coverage": into > 0,
        "holes": (left["holes"], left["hole_area"], left["large_holes"], left["large_hole_area"])
        != (right["holes"], right["hole_area"], right["large_holes"], right["large_hole_area"]),
        "boundary": edges > 0,
        "overlap": overlap_change > 0,
        "coverage": bool(added + lost),
        "composition": a.composition != b.composition
        and not (edges or added or lost or count or overlap_change),
    }
    notes = {
        "metadata": any(o.get("warnings") for o in left["refs"]),
        "path_review": any(o.get("path_notes") for side in (left, right) for o in side["refs"]),
        "clipped": any(o.get("clipped") for o in right["refs"]),
    }
    return {
        "left": left,
        "right": right,
        "inter": inter,
        "union": inter + added + lost,
        "added": added,
        "lost": lost,
        "count_delta": count,
        "area_l1": l1,
        "edge_changes": edges,
        "excluded_edges": excluded,
        "edge_box": bbox(changed),
        "overlap_changed_px": overlap_change,
        "delta_box": bbox(delta),
        "source_void_px": int(a.void.sum()),
        "added_in_void": into,
        "void_remaining_px": int(np.count_nonzero(a.void & ~b.foreground)),
        "signals": sorted(k for k, v in events.items() if v),
        "notes": sorted(k for k, v in notes.items() if v),
    }


def _accumulate(classes, mask, idx):
    conflict = mask & (classes != 0)
    classes[mask] = idx
    classes[conflict] = -1


class Batch:
    """Per-image votes avoid letting a single large image dictate a mapping."""

    def __init__(self, cids):
        self.ids = sorted(cids)
        self.n = len(self.ids) + 1
        self.matrix: Counter[tuple[int, int]] = Counter()
        self.support: Counter[tuple[int, int]] = Counter()
        self.votes: Counter[tuple[int, int]] = Counter()
        self.eligible: Counter[int] = Counter()
        self.ratios = []
        self.excluded = 0

    def observe(self, src, dst):
        # Bound the temporary 64-bit pair codes, then vote once per image.
        pairs: Counter[int] = Counter()
        size = 262144
        flat_a, flat_b = src.ravel(), dst.ravel()
        for start in range(0, src.size, size):
            old = flat_a[start : start + size]
            new = flat_b[start : start + size]
            ok = (old > 0) & (new > 0)
            self.excluded += int(np.count_nonzero((old < 0) | (new < 0)))
            codes, values = np.unique(
                old[ok].astype(np.int64) * self.n + new[ok], return_counts=True
            )
            pairs.update(dict(zip(codes.tolist(), values.tolist(), strict=True)))
        rows: dict[int, dict[int, int]] = defaultdict(dict)
        for code, v in pairs.items():
            i, j = divmod(int(code), self.n)
            a, b = self.ids[i - 1], self.ids[j - 1]
            rows[a][b] = int(v)
            self.matrix[a, b] += int(v)
            self.support[a, b] += 1
        for src_id, row in rows.items():
            total = sum(row.values())
            if total >= 100:
                self.eligible[src_id] += 1
                for target, v in row.items():
                    if target != src_id and 5 * v >= 4 * total:
                        self.votes[src_id, target] += 1
        a, b = int(np.count_nonzero(src)), int(np.count_nonzero(dst))
        if a and b:
            self.ratios.append((b, a))

    def finish(self):
        hints = []
        for (x, y), v in sorted(self.votes.items()):
            n = self.eligible[x]
            if n >= 3 and v * 5 >= 4 * n:
                hints.append({"from": str(x), "to": str(y), "votes": v, "eligible": n})
        n = len(self.ratios)
        ratios = sorted(self.ratios, key=lambda p: Fraction(*p))
        high = sum(b * 400 > a * 441 for b, a in ratios)
        low = sum(b * 400 < a * 361 for b, a in ratios)
        direction = None
        if n >= 10 and 5 * max(high, low) >= 4 * n:
            direction = "larger" if high > low else "smaller"
        return {
            "mapping_hints": hints,
            "intersections": [
                {"source": str(x), "target": str(y), "pixels": v, "images": self.support[x, y]}
                for (x, y), v in sorted(self.matrix.items())
            ],
            "excluded_overlap_px": self.excluded,
            "scale": {
                "eligible": n,
                "larger": high,
                "smaller": low,
                "direction": direction,
                "median_pairs": ratios[(n - 1) // 2 : n // 2 + 1] if n else [],
            },
        }


def _one(im: Image, reverse: dict, batch: Batch, threshold: int) -> dict:
    base: dict[str, Any] = {"path": im.path, "image_id": str(im.raw["id"]), "groups": []}
    try:
        left, right, crowds = parse_image(im, reverse)
    except Invalid as exc:
        return dict(base, status="invalid", reason=str(exc))
    base.update(width=im.shape[1], height=im.shape[0], crowds=crowds)
    if not left and not right:
        if crowds:
            return dict(base, status="excluded", reason="crowd_only")
        if im.label is None:
            return dict(base, status="invalid", reason="unconfirmed_negative")
        return dict(base, status="empty", reason="empty_both")
    if im.label is None:
        return dict(base, status="invalid", reason="missing_label")
    if crowds and not left:
        return dict(base, status="excluded", reason="crowd_only")
    src = np.zeros(im.shape, signed_storage(len(batch.ids)))
    dst = np.zeros_like(src)
    for cid in sorted(set(left) | set(right)):
        source = summarize(left[cid], im.shape, threshold)
        target = summarize(right[cid], im.shape, threshold)
        row = compare(source, target)
        idx = batch.ids.index(cid) + 1
        _accumulate(src, source.foreground, idx)
        _accumulate(dst, target.foreground, idx)
        row["class_id"] = str(cid)
        base["groups"].append(row)
        del source, target
    if not crowds:
        batch.observe(src, dst)
        original, export = bbox(src), bbox(dst)
        if original and export:

            def axes(box):
                x, y, r, b = box
                return [r - x, b - y, x + r, y + b]

            base["extent_delta"] = [
                d - s for s, d in zip(axes(original), axes(export), strict=True)
            ]
    base.update(
        status="compared",
        reason="empty_output" if not im.label.strip() else "crowd_excluded" if crowds else None,
        coverage_pair=[int(np.count_nonzero(dst)), int(np.count_nonzero(src))],
    )
    return base


def rank(g: dict):
    return (
        not bool(g["signals"]),
        Fraction(g["inter"], g["union"]) if g["union"] else Fraction(2),
        -abs(g["added"] - g["lost"]),
        int(g["class_id"]),
    )


def choose(images: list, limit: int) -> list[str]:
    eligible = [im for im in images if im["groups"]]

    def key(im):
        k = min(rank(g) for g in im["groups"])
        return (*k[:-1], im["path"], k[-1])

    eligible.sort(key=key)
    paths = [im["path"] for im in eligible]
    types = {im["path"]: {s for g in im["groups"] for s in g["signals"]} for im in eligible}
    pending = set().union(*types.values())
    representatives = {next(p for p in paths if s in types[p]) for s in pending}
    # The largest hole loss can have an excellent IoU on a large object. Reserve
    # an extra preview when every signal is represented and budget remains.
    if "hole_coverage" in pending and len(representatives) < limit:
        most_affected = max(eligible, key=lambda im: sum(g["added_in_void"] for g in im["groups"]))
        representatives.add(most_affected["path"])
    if len(representatives) > limit:
        representatives = set()
        while pending and len(representatives) < limit:
            best = max(paths, key=lambda p: len(types[p] & pending))
            representatives.add(best)
            pending -= types[best]
    for path in paths:
        if len(representatives) >= limit:
            break
        representatives.add(path)
    return [p for p in paths if p in representatives]


@dataclass
class Audit:
    metrics: dict
    images: dict[str, Image]
    reverse: dict

    @property
    def code(self) -> int:
        return 2 if self.metrics["incomplete"] else 0


def analyze(
    data: dict,
    files: list[tuple[str, str]],
    mapping: dict,
    *,
    names: dict | None = None,
    limit: int = 20,
    threshold: int = 4,
) -> Audit:
    if not 0 <= limit <= 50 or not 1 <= threshold <= 10**8:
        raise ConfigError("Preview limit must be 0..50 and minimum hole size 1..100000000")
    reverse = validate_map(data, mapping, names)
    mapping = {
        k: mapping[k] for k in ("confirmed", "source_names", "map", "target_names") if k in mapping
    }
    manifest, extras, ignored = prepare(data, files)
    batch = Batch(reverse.values())
    images = [_one(im, reverse, batch, threshold) for im in manifest]
    stats = Counter(im["status"] for im in images)
    changed = sum(any(g["signals"] for g in im["groups"]) for im in images)
    previews = choose(images, limit)
    shown = set(previews)

    def signals_in(images):
        return {s for im in images for g in im["groups"] for s in g["signals"]}

    missing = signals_in(images) - signals_in(im for im in images if im["path"] in shown)
    metrics = {
        "schema": "maskdiff/2",
        "raster": RASTER,
        "metric_version": 1,
        "diagnostic_version": 2,
        "sampling_version": 2,
        "mapping": mapping,
        "settings": {
            "previews": limit,
            "hole_threshold_px": threshold,
            "tolerance": [1, 1000000],
            "class_min_pixels": 100,
            "class_min_images": 3,
            "class_fraction": [4, 5],
            "vote_fraction": [4, 5],
            "scale_min_images": 10,
            "scale_bounds": [[19, 20], [21, 20]],
        },
        "totals": {k: stats[k] for k in ("compared", "invalid", "empty", "excluded")}
        | {"changed": changed, "total": len(images)},
        "incomplete": bool(extras or stats["invalid"] or not stats["compared"]),
        "extra_labels": extras,
        "ignored": ignored,
        "images": images,
        "batch": batch.finish(),
        "previews": previews,
        "unpreviewed_signals": sorted(missing),
    }
    return Audit(metrics, {im.path: im for im in manifest}, reverse)
