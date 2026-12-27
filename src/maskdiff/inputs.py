"""Input snapshots, explicit category maps and lossless coordinate parsing."""

from __future__ import annotations

import json
import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path, PurePosixPath
from typing import Any

import numpy as np
import yaml

from .geometry import Invalid, bbox, check_shape, decode_rle, number, polygon

MAX_INPUT = 256 * 1024 * 1024
MAX_FILE = 64 * 1024 * 1024
MAX_FILES = 50000
INSTANCE_BYTES = 128 * 1024 * 1024


class ConfigError(ValueError):
    """Invalid invocation or missing mapping consent."""


def _unique(items):
    result = {}
    for k, v in items:
        if k in result:
            raise Invalid("duplicate_json_key")
        result[k] = v
    return result


def _bad_constant(token: str):
    raise Invalid("non_finite_json")


def loads(raw: str | bytes):
    try:
        return json.loads(
            raw, parse_float=Decimal, object_pairs_hook=_unique, parse_constant=_bad_constant
        )
    except Invalid:
        raise
    except (ValueError, UnicodeError, RecursionError, ArithmeticError) as exc:
        raise Invalid("bad_json") from exc


def canonical(value) -> bytes:
    return (
        json.dumps(
            value, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
        )
        + "\n"
    ).encode()


def normalize(name: str) -> str:
    if (
        not isinstance(name, str)
        or not name
        or len(name) > 4096
        or any(ord(c) < 32 or 0xD800 <= ord(c) <= 0xDFFF for c in name)
    ):
        raise Invalid("invalid_path")
    name = unicodedata.normalize("NFC", name.replace("\\", "/"))
    if name.startswith("/") or ":" in name or ".." in name.split("/") or name.endswith("/"):
        raise Invalid("unsafe_path")
    p = PurePosixPath(name)
    if not p.name:
        raise Invalid("invalid_path")
    return p.as_posix()


def label_key(path: str) -> str:
    return PurePosixPath(path).with_suffix(".txt").as_posix()


def textfile(path: Path, limit: int = MAX_FILE) -> str:
    if path.stat().st_size > limit:
        raise Invalid("file_limit")
    try:
        return path.read_text(encoding="utf-8-sig")
    except UnicodeError as exc:
        raise Invalid("invalid_utf8") from exc


def labels_on_disk(folder: Path) -> list[tuple[str, str]]:
    if not folder.is_dir():
        raise ConfigError("Labels must be a directory")
    if folder.is_symlink():
        raise Invalid("symlink_in_labels")
    root = folder.resolve()
    files: list[tuple[str, str]] = []
    size = 0
    for entry in folder.rglob("*"):
        if entry.is_symlink():
            raise Invalid("symlink_in_labels")
        if entry.is_file() and (
            entry.suffix.lower() == ".txt" or entry.name.lower() == "labels.cache"
        ):
            if not entry.resolve().is_relative_to(root):
                raise Invalid("outside_label_root")
            name = entry.relative_to(folder).as_posix()
            ignored = entry.name.lower() in {"labels.cache", "classes.txt"}
            size += 0 if ignored else entry.stat().st_size
            if size > MAX_INPUT or len(files) >= MAX_FILES:
                raise Invalid("dataset_limit")
            files.append((name, "" if ignored else textfile(entry)))
    return files


def _index(data: dict, key: str) -> dict:
    rows = data.get(key)
    if not isinstance(rows, list):
        raise Invalid("missing_" + key)
    result = {}
    for obj in rows:
        if not isinstance(obj, dict) or type(obj.get("id")) is not int:
            raise Invalid("invalid_" + key + "_id")
        if obj["id"] in result:
            raise Invalid("duplicate_" + key + "_id")
        result[obj["id"]] = obj
    return result


def categories(data: dict) -> dict[str, str]:
    if not isinstance(data, dict):
        raise Invalid("invalid_coco")
    cats = _index(data, "categories")
    if not cats or any(
        not isinstance(c.get("name"), str)
        or not c["name"].strip()
        or any(ord(ch) < 32 or 0xD800 <= ord(ch) <= 0xDFFF for ch in c["name"])
        for c in cats.values()
    ):
        raise Invalid("invalid_categories")
    return {str(k): unicodedata.normalize("NFC", v["name"]) for k, v in sorted(cats.items())}


def valid_targets(items):
    return (
        isinstance(items, dict)
        and all(
            re.fullmatch("0|[1-9][0-9]{0,8}", str(k))
            and type(v) is str
            and v.strip()
            and not any(ord(ch) < 32 or 0xD800 <= ord(ch) <= 0xDFFF for ch in v)
            for k, v in items.items()
        )
        and len({str(k) for k in items}) == len(items)
    )


class NamesLoader(yaml.SafeLoader):
    """Single-document YAML with unique scalar keys and no alias expansion."""

    def compose_node(self, parent, index):
        if self.check_event(yaml.AliasEvent):
            raise ValueError("YAML aliases are unsupported")
        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = super().construct_mapping(node, deep)
        if len(result) != len(node.value):
            raise ValueError("Duplicate YAML key")
        return result


def read_names(raw: str | None) -> dict[str, str]:
    if not raw:
        return {}
    if len(raw) > 1_000_000:
        raise ConfigError("YAML exceeds size limit")
    try:
        obj = yaml.load(raw, Loader=NamesLoader)
        ns = obj["names"]
        items = dict(enumerate(ns)) if isinstance(ns, list) else ns
        if not items or not valid_targets(items):
            raise ValueError
        return {str(k): unicodedata.normalize("NFC", v) for k, v in items.items()}
    except (yaml.YAMLError, ValueError, KeyError, TypeError, RecursionError) as exc:
        raise ConfigError("Invalid data.yaml names") from exc


def suggestion(data: dict, names: dict) -> dict:
    source = categories(data)
    by_name: dict[str, list[int]] = defaultdict(list)
    for index, name in names.items():
        by_name[name].append(int(index))
    mapping = {}
    for i, (key, name) in enumerate(source.items()):
        hits = by_name.get(name, [])
        mapping[key] = hits[0] if len(hits) == 1 else (None if names else i)
    return {"source_names": source, "target_names": names, "map": mapping, "confirmed": False}


def validate_map(data: dict, mapping: dict, names: dict | None = None) -> dict[int, int]:
    cats = categories(data)
    if not isinstance(mapping, dict) or mapping.get("confirmed") is not True:
        raise ConfigError("Review category IDs and set confirmed to true")
    m = mapping.get("map")
    if not isinstance(m, dict) or set(m) != set(cats) or cats != mapping.get("source_names"):
        raise ConfigError("Source categories changed or mapping incomplete")
    targets = mapping.get("target_names", {})
    if not valid_targets(targets) or (names and targets != names):
        raise ConfigError("Target categories changed. Confirm the new mapping")
    if any(
        type(v) is not int or not 0 <= v < 10**9 or (targets and str(v) not in targets)
        for v in m.values()
    ):
        raise ConfigError("Invalid YOLO index in mapping")
    if len(set(m.values())) != len(m):
        raise ConfigError("Each category requires a distinct YOLO index")
    return {v: int(k) for k, v in m.items()}


@dataclass
class Image:
    path: str
    raw: dict
    records: list[dict] = field(default_factory=list)
    label: str | None = None
    problem: str | None = None

    @property
    def shape(self):
        return self.raw.get("height"), self.raw.get("width")


def prepare(data: dict, files: list[tuple[str, str]]) -> tuple[list[Image], list[str], list[str]]:
    images = {}
    labels = {}
    ignored = []
    lkeys = defaultdict(list)
    for name, body in files:
        path = normalize(name)
        if PurePosixPath(path).name.lower() in {"classes.txt", "labels.cache"}:
            ignored.append(path)
            continue
        if path.lower().endswith(".txt"):
            lkeys[path.casefold()].append(path)
            labels[path] = body.removeprefix("\ufeff")
    for key, record in _index(data, "images").items():
        images[key] = Image(normalize(record.get("file_name")), record)
    for item in _index(data, "annotations").values():
        ref = item.get("image_id")
        if type(ref) is not int or ref not in images:
            raise Invalid("unknown_image_reference")
        images[ref].records.append(item)
    many = Counter(label_key(im.path).casefold() for im in images.values())
    used = set()
    for im in images.values():
        im.records.sort(key=lambda a: a["id"])
        key = label_key(im.path)
        matches = lkeys.get(key.casefold(), [])
        used.update(matches)
        if (
            many[key.casefold()] > 1
            or len(matches) > 1
            or PurePosixPath(key).name.lower() == "classes.txt"
        ):
            im.problem = "path_conflict"
        elif matches and matches[0] != key:
            im.problem = "case_mismatch"
        else:
            im.label = labels.get(key)
    return (
        sorted(images.values(), key=lambda v: (v.path, v.raw["id"])),
        sorted(set(labels) - used),
        sorted(ignored),
    )


@dataclass
class Object:
    pixels: np.ndarray | bytes
    ref: dict[str, Any]
    shape: tuple[int, int] | None = None

    def packed(self) -> bytes:
        if isinstance(self.pixels, bytes):
            return self.pixels
        return np.packbits(self.pixels).tobytes()

    def compact(self) -> Object:
        if not isinstance(self.pixels, bytes):
            self.shape = self.pixels.shape
            self.pixels = self.packed()
        return self

    @property
    def mask(self) -> np.ndarray:
        if isinstance(self.pixels, np.ndarray):
            return self.pixels
        assert self.shape is not None
        h, w = self.shape
        return (
            np.unpackbits(np.frombuffer(self.pixels, np.uint8), count=h * w)
            .view(bool)
            .reshape(h, w)
        )


def _check_fields(ann: dict, mask: np.ndarray, ref: dict):
    warnings = []
    if "area" in ann:
        try:
            supplied = number(ann["area"])
            ref["declared_area"] = [str(supplied.numerator), str(supplied.denominator)]
            delta = abs(supplied - int(mask.sum()))
            if delta > max(1, int(mask.sum()) // 100):
                warnings.append("area_disagrees")
        except Invalid:
            warnings.append("invalid_area")
    if "bbox" in ann:
        try:
            if not isinstance(ann["bbox"], list):
                raise ValueError
            x, y, w, h = map(number, ann["bbox"])
            actual = bbox(mask)
            if (
                actual is None
                or min(w, h) <= 0
                or any(abs(a - b) > 1 for a, b in zip([x, y, x + w, y + h], actual, strict=True))
            ):
                warnings.append("bbox_disagrees")
        except (ValueError, TypeError):
            warnings.append("invalid_bbox")
    if warnings:
        ref["warnings"] = warnings


def coco_instance(ann: dict, shape: tuple[int, int]) -> Object:
    seg = ann.get("segmentation")
    if not seg:
        raise Invalid("bbox_only" if "bbox" in ann else "missing_segmentation")
    ref: dict[str, Any] = {"id": str(ann["id"])}
    if isinstance(seg, dict):
        mask = decode_rle(seg, shape)
        ref.update(encoding="rle", parts=1)
    elif isinstance(seg, list):
        mask = np.zeros(shape, dtype=bool)
        notes: list[str] = []
        for part in seg:
            if not isinstance(part, list) or any(isinstance(v, str) for v in part):
                raise Invalid("invalid_polygon")
            mask |= polygon(part, shape, notes=notes)
        ref.update(encoding="polygon", parts=len(seg))
        if notes:
            ref["path_notes"] = sorted(set(notes))
    else:
        raise Invalid("invalid_segmentation")
    _check_fields(ann, mask, ref)
    return Object(mask, ref)


def parse_image(im: Image, reverse: dict[int, int]):
    """Strict image-level failure. Never score the surviving subset of a broken image."""
    if im.problem:
        raise Invalid(im.problem)
    check_shape(*im.shape)
    left, right = defaultdict(list), defaultdict(list)
    crowds = []
    known = set(reverse.values())
    lines = (im.label or "").splitlines()
    count = sum(not a.get("iscrowd", 0) for a in im.records) + sum(bool(s.strip()) for s in lines)
    pixels = im.shape[0] * im.shape[1]
    # One exact bit per pixel, rounded up per instance. No change to the memory cap.
    if count * ((pixels + 7) // 8) > INSTANCE_BYTES:
        raise Invalid("instance_memory_limit")
    compact = count * pixels > INSTANCE_BYTES // 2
    for a in im.records:
        cid = a.get("category_id")
        try:
            if type(cid) is not int or cid not in known:
                raise Invalid("unknown_coco_class")
            if type(a.get("iscrowd", 0)) is not int or a.get("iscrowd", 0) not in (0, 1):
                raise Invalid("invalid_iscrowd")
            if a.get("iscrowd", 0):
                crowds.append({"id": str(a["id"]), "class": str(cid)})
                continue
            obj = coco_instance(a, im.shape)
            left[cid].append(obj.compact() if compact else obj)
        except Invalid as exc:
            raise Invalid(str(exc) + "@annotation=" + str(a["id"])) from exc
    for i, line in enumerate(lines, 1):
        parts = line.split()
        if not parts:
            continue
        try:
            if not re.fullmatch("[0-9]{1,9}", parts[0]) or int(parts[0]) not in reverse:
                raise Invalid("unknown_yolo_class")
            if len(parts) == 5:
                raise Invalid("bbox_or_two_points")
            clips: list[dict] = []
            notes: list[str] = []
            mask = polygon(parts[1:], im.shape, normalized=True, clips=clips, notes=notes)
            ref: dict[str, Any] = {"line": i}
            if notes:
                ref["path_notes"] = notes
            if clips:
                ref["clipped"] = clips
            obj = Object(mask, ref)
            right[reverse[int(parts[0])]].append(obj.compact() if compact else obj)
            del mask
        except Invalid as exc:
            raise Invalid(str(exc) + "@line=" + str(i)) from exc
    return left, right, crowds
