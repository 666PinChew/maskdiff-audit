"""center-evenodd-v1. No float arithmetic on the polygon-to-pixel path."""

from __future__ import annotations

import math
import re
from decimal import Decimal, InvalidOperation
from fractions import Fraction
from typing import Any

import numpy as np
from pycocotools import mask as coco_mask
from scipy import ndimage as ndi

MAX_PIXELS = 16_777_216
MAX_VERTICES = 100_000
MAX_CROSSINGS = 8_000_000
TOLERANCE = Fraction(1, 1_000_000)
RASTER = "center-evenodd-v1"


class Invalid(ValueError):
    """A localized, machine-readable data issue."""


def number(token: Any) -> Fraction:
    if isinstance(token, bool) or not isinstance(token, (int, str, Decimal)):
        raise Invalid("bad_number")
    if len(str(token)) > 60:
        raise Invalid("number_limit")
    if isinstance(token, str) and not re.fullmatch(
        r"[+-]?(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE][+-]?[0-9]+)?", token
    ):
        if token.lower().lstrip("+-") in ("inf", "infinity", "nan"):
            raise Invalid("non_finite")
        raise Invalid("bad_number")
    try:
        d = Decimal(token)
    except (InvalidOperation, ValueError) as exc:
        raise Invalid("bad_number") from exc
    if not d.is_finite():
        raise Invalid("non_finite")
    exponent = d.as_tuple().exponent
    if not isinstance(exponent, int) or abs(exponent) > 24 or abs(d.adjusted()) > 24:
        raise Invalid("number_limit")
    return Fraction(d)


def check_shape(h: int, w: int) -> None:
    if type(h) is not int or type(w) is not int or min(h, w) <= 0:
        raise Invalid("invalid_dimensions")
    if h * w > MAX_PIXELS or max(h, w) > 65536:
        raise Invalid("image_limit")


def path_note(points: list[tuple[int, int]]) -> str | None:
    """Bounded segment test for review notes. Never used as a fill or validity rule."""
    points = [p for i, p in enumerate(points) if p != points[i - 1]]
    if len(set(points)) != len(points):
        return "repeated_vertex"

    def orient(p, q, r):
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    spans = []
    for i, a in enumerate(points):
        b = points[i - 1]
        spans.append((min(a[0], b[0]), max(a[0], b[0]), min(a[1], b[1]), max(a[1], b[1]), i))
    spans.sort()
    budget = 50000
    for k, (_, end, low, high, i) in enumerate(spans):
        a, b = points[i - 1], points[i]
        for j in range(k + 1, len(spans)):
            start, _, bottom, top, idx = spans[j]
            if start > end:
                break
            budget -= 1
            if budget < 0:
                return "intersection_check_limited"
            if bottom > high or top < low or abs(i - idx) in (1, len(points) - 1):
                continue
            c, d = points[idx - 1], points[idx]
            if orient(a, b, c) * orient(a, b, d) <= 0 and orient(c, d, a) * orient(c, d, b) <= 0:
                return "non_simple"
    return None


def polygon(
    tokens: list,
    shape: tuple[int, int],
    *,
    normalized: bool = False,
    clips: list | None = None,
    notes: list | None = None,
) -> np.ndarray:
    """Rasterize one path. Crossings map to the first pixel center at or to their right."""
    h, w = shape
    check_shape(h, w)
    if not isinstance(tokens, list) or len(tokens) < 6 or len(tokens) % 2:
        raise Invalid("degenerate")
    if len(tokens) > 2 * MAX_VERTICES:
        raise Invalid("vertex_limit")
    coords = []
    for i, raw in enumerate(tokens):
        v = number(raw)
        size = w if i % 2 == 0 else h
        if normalized:
            if not 0 <= v <= 1:
                if not -TOLERANCE <= v <= 1 + TOLERANCE:
                    raise Invalid("coordinate_outside")
                if clips is not None:
                    clips.append({"index": i, "value": str(raw)[:60]})
                v = Fraction(0 if v < 0 else 1)
            v *= size
        elif v < 0 or v > size:
            raise Invalid("coordinate_outside")
        coords.append(v)
    ps = list(zip(coords[::2], coords[1::2], strict=True))
    a, b = ps[0], next((p for p in ps if p != ps[0]), ps[0])
    if not any((x - a[0]) * (b[1] - a[1]) != (y - a[1]) * (b[0] - a[0]) for x, y in ps):
        raise Invalid("degenerate")
    # Exact integer grid with an even denominator for half-pixel samples.
    scale = math.lcm(2, *(c.denominator for c in coords))
    points = [
        (x.numerator * (scale // x.denominator), y.numerator * (scale // y.denominator))
        for x, y in ps
    ]
    if notes is not None and (note := path_note(points)):
        notes.append(note)
    out = np.zeros(shape, dtype=bool)
    rows: dict[int, list[int]] = {}
    remaining = MAX_CROSSINGS
    half = scale // 2
    x0, y0 = points[-1]
    for x1, y1 in points:
        if y0 != y1:
            x_lo, t, x_hi, u = (x0, y0, x1, y1) if y0 < y1 else (x1, y1, x0, y0)
            start = (t + half - 1) // scale
            stop = (u + half - 1) // scale
            remaining -= stop - start
            if remaining < 0:
                raise Invalid("path_complexity")
            den = (u - t) * scale
            step = (x_hi - x_lo) * scale
            k = (x_lo - half) * (u - t) + (start * scale + half - t) * (x_hi - x_lo)
            for row in range(start, stop):
                rows.setdefault(row, []).append(-(-k // den))
                k += step
        x0, y0 = x1, y1
    for row, xs in rows.items():
        if len(xs) % 2:
            raise Invalid("odd_crossings")
        xs.sort()
        for left, right in zip(xs[::2], xs[1::2], strict=True):
            out[row, left:right] = True
    if not out.any():
        raise Invalid("empty_raster")
    return out


def _runs(s: str):
    """Validate compressed COCO counts before passing data to native code."""
    n = 0
    last = [0, 0]
    shift = 0
    v = 0
    for c in s:
        t = ord(c) - 48
        if not 0 <= t < 64 or shift > 30:
            raise Invalid("invalid_rle")
        v |= (t & 31) << shift
        shift += 5
        if t & 32:
            continue
        if t & 16:
            v -= 1 << shift
        if n >= 3:
            v += last[n % 2]
        last[n % 2] = v
        yield v
        n += 1
        v = shift = 0
    if shift:
        raise Invalid("invalid_rle")


def decode_rle(obj: dict, shape: tuple[int, int]) -> np.ndarray:
    h, w = shape
    check_shape(h, w)
    if obj.get("size") != [h, w] or any(type(k) is not int for k in obj["size"]):
        raise Invalid("rle_dimensions")
    counts = obj.get("counts")
    if not isinstance(counts, (list, str)) or not counts:
        raise Invalid("invalid_rle")
    full = 0
    for i, k in enumerate(_runs(counts) if isinstance(counts, str) else counts):
        if type(k) is not int or k < 0 or k + full > h * w or i > h * w:
            raise Invalid("invalid_rle")
        full += k
    if full != h * w:
        raise Invalid("invalid_rle")
    if isinstance(counts, str):
        encoded = {"size": [h, w], "counts": counts.encode("ascii")}
    else:
        encoded = coco_mask.frPyObjects({"size": [h, w], "counts": counts}, h, w)
    decoded = coco_mask.decode(encoded).astype(bool)
    if not decoded.any():
        raise Invalid("empty_raster")
    return decoded


def bbox(m: np.ndarray) -> list[int] | None:
    cols = np.flatnonzero(m.any(axis=0))
    if not len(cols):
        return None
    rows = np.flatnonzero(m.any(axis=1))
    return [int(cols[0]), int(rows[0]), int(cols[-1]) + 1, int(rows[-1]) + 1]


def holes(mask: np.ndarray) -> tuple[np.ndarray, list[int]]:
    """Four-connected exterior, eight-connected foreground. Work on a padded ROI."""
    box = bbox(mask)
    result = np.zeros_like(mask)
    if not box:
        return result, []
    x, y, r, b = box
    if mask[y:b, x:r].all():
        return result, []
    bg = ~np.pad(mask[y:b, x:r], 1)
    labels, n = ndi.label(bg, structure=ndi.generate_binary_structure(2, 1))
    if n == 1:
        return result, []
    inside = labels[1:-1, 1:-1]
    result[y:b, x:r] = (inside != 0) & (inside != labels[0, 0])
    # First component is the exterior because the padded top-left is background.
    return result, sorted(np.bincount(labels.ravel())[2:].tolist())


def edge_diff(a: np.ndarray, b: np.ndarray) -> tuple[int, int, np.ndarray]:
    """Owner codes: 0 background, positive unique instance, -1 ambiguous overlap."""
    changed = np.zeros_like(a, dtype=bool)
    total = excluded = 0
    for av, bv, dst in ((a, b, changed), (a.T, b.T, changed.T)):
        x, y = av[:, :-1], av[:, 1:]
        u, v = bv[:, :-1], bv[:, 1:]
        ambiguous = (x < 0) | (y < 0) | (u < 0) | (v < 0)
        excluded += int(np.count_nonzero(ambiguous))
        delta = (((x > 0) & (y > 0) & (x != y)) ^ ((u > 0) & (v > 0) & (u != v))) & ~ambiguous
        total += int(np.count_nonzero(delta))
        dst[:, :-1] |= delta
        dst[:, 1:] |= delta
    return total, excluded, changed
