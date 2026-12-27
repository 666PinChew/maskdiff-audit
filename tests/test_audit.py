from copy import deepcopy

import numpy as np
import pytest

from maskdiff.analysis import Batch, analyze, choose, compare, summarize
from maskdiff.inputs import ConfigError, Invalid, Object, read_names, suggestion
from maskdiff.sample import sample


def metric(src, dst, minimum=4):
    return compare(
        *(
            summarize([Object(mask, {}) for mask in group], src[0].shape, minimum)
            for group in (src, dst)
        )
    )


def test_gold_and_reverse():
    m = np.ones((25, 40), bool)
    old = m.copy()
    old[7:17, 10:30] = False
    f, r = metric([old], [m]), metric([m], [old])
    assert (f["inter"], f["union"], f["added"], f["lost"]) == (800, 1000, 200, 0)
    assert (r["inter"], r["union"], r["added"], r["lost"]) == (800, 1000, 0, 200)
    assert (f["added_in_void"], f["void_remaining_px"], f["delta_box"]) == (200, 0, [10, 7, 30, 17])


def test_hole_opening_and_hidden_holes():
    m = np.ones((9, 9), bool)
    center = m.copy()
    center[2:7, 2:7] = False
    split = center.copy()
    split[:2, 4] = False
    f = metric([center], [split])
    assert f["added_in_void"] == 0 and f["lost"] == 2 and f["void_remaining_px"] == 25
    assert "holes" in f["signals"] and "hole_coverage" not in f["signals"]
    g = metric([center, ~center], [m, ~center])
    assert g["added_in_void"] == 0 and g["union"] == g["inter"] == 81
    assert g["left"]["holes"] == 1 and g["right"]["holes"] == 0
    assert g["overlap_changed_px"] == 25 and g["excluded_edges"] > 0


def test_tiny_hole_threshold():
    m = np.ones((10, 10), bool)
    old = m.copy()
    old[1, 1] = False
    old[4:6, 4:6] = False
    s = metric([old], [m])["left"]
    assert (s["holes"], s["hole_area"], s["large_holes"], s["small_hole_area"]) == (2, 5, 1, 1)
    assert metric([old], [m], 5)["left"]["small_hole_area"] == 5


def test_interface_shift_and_zero_padding():
    x = np.indices((10, 10))[1]
    f = metric([x < 5, x >= 5], [x >= 7, x < 7])
    assert f["inter"] == f["union"] == 100
    assert (f["area_l1"], f["edge_changes"], f["edge_box"]) == (40, 20, [4, 0, 8, 10])
    assert metric([x[:1] < 2, x[:1] >= 2], [x[:1] >= 2])["area_l1"] == 2


def test_overlap_order_and_regroup():
    y, x = np.indices((10, 10))
    a, b = x < 8, y < 8
    f = metric([a, b], [b, a])
    assert f["signals"] == [] and f["excluded_edges"] > 0
    fg = ((y < 2) | (y >= 8)) & ((x < 2) | (x >= 8))
    g = metric([fg & (y < 2), fg & (y >= 8)], [fg & (x < 2), fg & (x >= 8)])
    assert g["signals"] == ["composition"] and g["area_l1"] == 0


def test_demo():
    data, files, cfg = sample()
    res = analyze(data, files, cfg)
    assert res.code == 0
    m = res.metrics
    assert m["totals"] == dict(compared=10, changed=6, invalid=0, excluded=0, empty=0, total=10)
    groups = {i["path"].split("/")[-1]: i["groups"][0] for i in m["images"]}
    for g in groups.values():
        assert g["union"] == g["left"]["area"] + g["right"]["area"] - g["inter"]
        assert g["lost"] == g["left"]["area"] - g["inter"]
        assert g["added"] == g["right"]["area"] - g["inter"]
    assert "multipart_hint" in groups["bracket_019.png"]["signals"]
    assert groups["tab_021.png"]["lost"] == 1
    assert groups["joint_018.png"]["edge_changes"] == 512
    assert groups["seal_020.png"]["lost"] == groups["seal_020.png"]["added"] > 0
    assert groups["washer.png"]["added_in_void"] == 200
    assert m == analyze(data, files[::-1], cfg).metrics
    assert analyze(data, files, cfg, limit=0).metrics["previews"] == []
    assert len(analyze(data, files, cfg, limit=1).metrics["previews"]) == 1


def minimal():
    data, files, cfg = sample()
    data["images"] = data["images"][:1]
    data["annotations"] = data["annotations"][:1]
    return data, files[:1], cfg


def image(args):
    return analyze(*args).metrics["images"][0]


def test_empty_and_missing():
    data, files, cfg = minimal()
    assert image((data, [], cfg))["reason"] == "missing_label"
    blank = [(files[0][0], "")]
    im = image((data, blank, cfg))
    assert im["reason"] == "empty_output" and im["groups"][0]["lost"] == 800
    data["annotations"] = []
    assert image((data, [], cfg))["reason"] == "unconfirmed_negative"
    assert image((data, blank, cfg))["status"] == "empty"
    assert analyze(data, blank, cfg).code == 2
    assert image((data, files, cfg))["groups"][0]["added"] == 1000


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("2 0 0 0 1 1 1", "unknown_yolo_class"),
        ("0 0 0 1 0", "bbox_or_two_points"),
        ("0 0 0 0 0 0 1", "degenerate"),
        ("1 0 0 1 0 1 NaN", "non_finite"),
        ("1 0 0 1 0 1 1.001", "coordinate_outside"),
    ],
)
def test_one_invalid_line_invalidates_entire_image(line, code):
    data, files, cfg = minimal()
    key, body = files[0]
    im = image((data, [(key, body + line)], cfg))
    assert im["reason"] == code + "@line=2" and not im["groups"]


def test_metadata_and_clip():
    data, files, cfg = minimal()
    a = data["annotations"][0]
    a.update(area=4, bbox=[1, 1, 5, 5])
    g = image((data, [(files[0][0], "1 -0.000000 -0.000001 1 0 1.000001 1 0 1")], cfg))["groups"][0]
    assert {"metadata", "clipped"} <= set(g["notes"])
    assert g["left"]["refs"][0]["warnings"] == ["area_disagrees", "bbox_disagrees"]
    assert len(g["right"]["refs"][0]["clipped"]) == 2
    del a["segmentation"]
    assert image((data, files, cfg))["reason"] == "bbox_only@annotation=100"
    del a["bbox"]
    assert image((data, files, cfg))["reason"].startswith("missing_segmentation")


def test_crowd_separate():
    data, files, cfg = minimal()
    a = data["annotations"][0]
    a["iscrowd"] = 1
    assert image((data, files, cfg))["status"] == "excluded"
    data["annotations"].append(dict(a, id=410, iscrowd=0))
    m = analyze(data, files, cfg).metrics
    assert m["images"][0]["groups"][0]["left"]["instances"] == 1
    assert not m["batch"]["intersections"]


def test_paths():
    data, files, cfg = minimal()
    data["images"][0]["file_name"] = "bench\\washer.png"
    assert image((data, files, cfg))["status"] == "compared"
    assert image((data, [("BENCH/washer.txt", "")], cfg))["reason"] == "case_mismatch"
    job = analyze(data, [*files, ("extra.txt", ""), ("labels.cache", ""), ("classes.txt", "")], cfg)
    assert job.code == 2 and job.metrics["extra_labels"] == ["extra.txt"]
    assert job.metrics["ignored"] == ["classes.txt", "labels.cache"]
    data["images"].append(dict(data["images"][0], id=2, file_name="bench/washer.jpg"))
    assert all(i["reason"] == "path_conflict" for i in analyze(data, files, cfg).metrics["images"])
    data["images"][1]["file_name"] = "../bad.png"
    with pytest.raises(Invalid, match="unsafe_path"):
        analyze(data, files, cfg)


@pytest.mark.parametrize("key", ["images", "annotations", "categories"])
def test_duplicate_id(key):
    data, files, cfg = minimal()
    data[key].append(deepcopy(data[key][0]))
    with pytest.raises(Invalid, match="duplicate_" + key):
        analyze(data, files, cfg)


def test_mapping():
    data, files, cfg = minimal()
    ns = read_names("names: [seal, component]\ndownload: echo SKIP")
    draft = suggestion(data, ns)
    assert not draft["confirmed"] and draft["map"] == {"7": 1, "31": 0}
    for invalid in [draft, dict(cfg, map={"7": 1, "31": 1}), dict(cfg, source_names={})]:
        with pytest.raises(ConfigError):
            analyze(data, files, invalid)
    with pytest.raises(ConfigError):
        analyze(data, files, cfg, names=ns)
    with pytest.raises(ConfigError):
        read_names("names: !!python/tuple ['seal']")


def test_batch_votes():
    b = Batch([7, 31])
    a = np.ones((10, 20), np.int32)
    a[:, 10:] = 2
    for _ in range(3):
        b.observe(a, 3 - a)
    assert len(b.finish()["mapping_hints"]) == 2
    b.observe(a, a)
    assert not b.finish()["mapping_hints"]
    b.observe(a, 3 - a)
    assert b.finish()["mapping_hints"][0]["votes"] == 4
    b = Batch([7, 31])
    b.observe(a.repeat(30, axis=1), 3 - a.repeat(30, axis=1))
    for _ in range(4):
        b.observe(a, a)
    assert not b.finish()["mapping_hints"]
    b.observe(a, -a)
    assert b.finish()["excluded_overlap_px"] == 200


def test_scale_votes():
    a = np.ones((20, 20), np.int32)
    small = a.copy()
    small[:6] = 0
    b = Batch([31])
    for _ in range(8):
        b.observe(small, a)
    b.observe(a, a)
    assert b.finish()["scale"]["direction"] is None
    b.observe(a, a)
    assert b.finish()["scale"]["direction"] == "larger"
    b.observe(a, small)
    assert b.finish()["scale"]["direction"] is None


def test_four_polygons_can_form_a_hole_and_order_is_irrelevant():
    data, files, cfg = minimal()

    def rect(x, y, r, b):
        return [x, y, r, y, r, b, x, b]

    data["images"][0].update(width=5, height=5)
    parts = [rect(0, 0, 5, 1), rect(0, 4, 5, 5), rect(0, 1, 1, 4), rect(4, 1, 5, 4)]
    data["annotations"][0]["segmentation"] = parts
    lines = ["1 " + " ".join(str(x / 5) for x in p) for p in parts]

    def audit(order):
        return image((data, [(files[0][0], "\n".join(order))], cfg))["groups"][0]

    first = audit(lines)
    assert first["left"]["hole_area"] == 9 and first["added_in_void"] == 0
    assert first["count_delta"] == 3 and "multipart_hint" in first["signals"]
    assert first["signals"] == audit(reversed(lines))["signals"]
    data["annotations"][0]["segmentation"] = [rect(0, 0, 5, 5), rect(1, 1, 4, 4)]
    assert audit(lines)["left"]["hole_area"] == 0


@pytest.mark.parametrize("n", [127, 128, 255, 256])
def test_owner_width_and_ambiguity(n):
    mask = np.ones((1, 1), bool)
    side = summarize([Object(mask, {})] * n, mask.shape, 4)
    assert side.owner[0, 0] == -1 and int(side.coverage[0, 0]) == n


def test_vote_counts_once_per_image_across_chunks():
    b = Batch([1, 2])
    a = np.ones((1024, 1024), np.int8)
    b.observe(a, a * 2)
    assert b.finish()["intersections"] == [dict(source="1", target="2", pixels=1048576, images=1)]
    assert not b.finish()["mapping_hints"]


@pytest.mark.parametrize("value", ["names: {0: a, 0: b}", "names: [&a animal, *a]"])
def test_duplicate_yaml_keys_and_aliases(value):
    with pytest.raises(ConfigError):
        read_names(value)


def test_same_geometry_keeps_input_notes_out_of_changes():
    data, files, cfg = minimal()
    a = data["annotations"][0]
    a.update(segmentation=[[0, 0, 40, 0, 40, 25, 0, 25]], area=1)
    files = [(files[0][0], "1 -0.000001 0 1 0 1 1 0 1")]
    report = analyze(data, files, cfg).metrics
    g = report["images"][0]["groups"][0]
    assert g["inter"] == g["union"] == 1000
    assert g["signals"] == [] and g["notes"] == ["clipped", "metadata"]
    assert report["totals"]["changed"] == 0
    im = image((data, [(files[0][0], "1 0 0 0.9 0 0.9 1 0 1")], cfg))
    assert im["groups"][0]["signals"] == ["coverage"]
    assert im["groups"][0]["notes"] == ["metadata"]


def test_non_simple_path_note_is_not_a_change():
    data, files, cfg = minimal()
    data["annotations"][0]["segmentation"] = [[0, 0, 40, 25, 0, 25, 40, 0]]
    g = image((data, [(files[0][0], "1 0 0 1 1 0 1 1 0")], cfg))["groups"][0]
    assert g["notes"] == ["path_review"] and not g["signals"]


def test_packed_round_trip_and_cap(monkeypatch):
    from maskdiff.report import bundle

    odd = np.indices((5, 7)).sum(axis=0) % 3 == 0
    item = Object(odd, {})
    item.compact()
    assert len(item.packed()) == 5 and np.array_equal(item.mask, odd)
    args = minimal()
    normal = bundle(analyze(*args))
    monkeypatch.setattr("maskdiff.inputs.INSTANCE_BYTES", 250)
    assert bundle(analyze(*args)) == normal
    monkeypatch.setattr("maskdiff.inputs.INSTANCE_BYTES", 249)
    assert image(args)["reason"] == "instance_memory_limit"


def test_most_hole_pixels_get_preview_after_signal_coverage():
    images = []
    for path, inter, union in [("a", 5, 10), ("b", 9, 10), ("c", 990, 1000)]:
        g = dict(
            inter=inter,
            union=union,
            added=union - inter,
            lost=0,
            signals=["hole_coverage"],
            added_in_void=union - inter,
            class_id="7",
        )
        images.append(dict(path=path, groups=[g]))
    assert choose(images, 1) == ["a"]
    assert choose(images, 2) == ["a", "c"]
