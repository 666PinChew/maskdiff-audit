"""Release and first-use contracts shared by the CLI and local app."""

import json
from pathlib import Path

import pytest

from maskdiff import cli
from maskdiff.geometry import Invalid, number
from maskdiff.inputs import ConfigError, loads
from maskdiff.report import ASSETS
from maskdiff.sample import sample
from maskdiff.web import handle

ROOT = Path(__file__).resolve().parents[1]


def test_repeated_demo_and_license(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    opened = []
    monkeypatch.setattr(cli.webbrowser, "open", lambda url: opened.append(url) or False)
    for name in ["maskdiff-output", "maskdiff-output-2"]:
        assert cli.main(["demo", "--open"]) == 0
        assert "Browser unavailable" in capsys.readouterr().err
        dest = tmp_path / name
        assert opened[-1] == (dest / "report.html").as_uri()
        assert (dest / "metrics.json").read_bytes() == (
            ROOT / "examples/demo/metrics.json"
        ).read_bytes()
        html = (dest / "report.html").read_text(encoding="utf8")
        assert "Guided sample tour" in html
        license_text = (ROOT / "LICENSE").read_text(encoding="utf8").strip()
        assert license_text == ASSETS.joinpath("license.txt").read_text(encoding="utf8").strip()
        assert license_text in html
        assert '<meta charset="utf-8"' in html[:1024]
    assert cli.main(["demo", "--out", "maskdiff-output"]) == 1


def test_shared_demo_excludes_guided_sample():
    from maskdiff.analysis import analyze
    from maskdiff.report import bundle

    result = bundle(analyze(*sample()), shared=True, demo=True)
    assert b"Guided sample tour" not in result["report.html"]
    assert b"flange_017.png" not in result["report.html"]
    assert b"MIT License" in result["report.html"]


def test_preflight_checks_paths_without_label_bodies():
    data, files, mapping = sample()
    paths = [p for p, _ in files] + ["classes.txt", "labels.cache"]
    obj = {"coco": json.dumps(data), "paths": paths, "saved": json.dumps(mapping)}

    def preflight():
        return json.loads(handle(bytearray(json.dumps(obj).encode()), "suggest").body)

    draft = preflight()
    assert draft["match"] == dict(total=10, matched=10, extra=0, expected=None, problem=None)
    assert draft["confirmed"] is False
    obj["paths"] = paths + [paths[0]]
    assert preflight()["match"]["problem"] == "path_conflict"
    obj["paths"] = ["wrong/" + p for p in paths]
    warning = preflight()["match"]
    assert warning["expected"] in paths and warning["extra"] == 10 and not warning["matched"]
    obj["paths"] = [False]
    with pytest.raises(Invalid):
        preflight()
    obj.pop("paths")
    obj["saved"] = '{"map":{}, "map":{}}'
    with pytest.raises(Invalid, match="duplicate_json_key"):
        preflight()
    obj["saved"] = json.dumps(mapping | {"source_names": {}})
    with pytest.raises(ConfigError, match="Class names changed"):
        preflight()
    obj["saved"] = json.dumps(mapping | {"target_names": {"10e2": "part"}})
    with pytest.raises(ConfigError, match="mapping.json"):
        preflight()


def test_strict_numbers():
    with pytest.raises(Invalid, match="non_finite_json"):
        loads('{"xy":Infinity}')
    with pytest.raises(Invalid, match="bad_number"):
        number("0.00_2")
    assert number(".4e1") == 4
