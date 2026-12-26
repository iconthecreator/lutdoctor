"""The web page runs this same package, so check the parts that join them."""

import json
import re
import sys
from pathlib import Path

import pytest
from helpers import look, make_3d

from lutdoctor import save

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "web"))
import bridge  # noqa: E402


def test_page_loads_every_module():
    worker = (ROOT / "web/worker.js").read_text(encoding="utf-8")
    listed = re.findall(r'"(\w+)"', worker.split("const MODULES = [")[1].split("]")[0])
    actual = [p.stem for p in (ROOT / "src/lutdoctor").glob("*.py")]
    assert sorted(listed) == sorted(actual), "update MODULES in web/worker.js"


def test_report_on_a_good_lut(tmp_path):
    save(make_3d(17, look), tmp_path / "a.cube")
    report = json.loads(bridge.report(tmp_path / "a.cube"))
    assert (report["status"], report["kind"]) == ("ok", "17-point 3D")
    for row in report["chart"]:
        assert len(row["before"]) == len(row["after"])
        assert all(0 <= v <= 255 for c in row["after"] for v in c)


@pytest.mark.parametrize("name", ["broken.cube", "photo.png"])
def test_report_on_a_bad_file(tmp_path, name):
    (tmp_path / name).write_text("LUT_3D_SIZE 2\n0 0 0\n")
    report = json.loads(bridge.report(tmp_path / name))
    assert report["status"] == "broken" and report["issues"] and not report["chart"]


def test_example_shows_a_fault(tmp_path):
    bridge.make_example(tmp_path / "a.cube")
    report = json.loads(bridge.report(tmp_path / "a.cube"))
    assert [i["code"] for i in report["issues"]] == ["red-blue-swapped"]


def test_example_offers_a_fix_that_restores_the_look(tmp_path):
    bridge.make_example(tmp_path / "a.cube")
    report = json.loads(bridge.report(tmp_path / "a.cube"))
    fixed = tmp_path / "fixed.cube"
    fixed.write_text(report["fixed"])
    assert json.loads(bridge.report(fixed))["issues"] == []
    assert "fixed" not in json.loads(bridge.report(fixed))
