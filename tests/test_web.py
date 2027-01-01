"""The web page runs this same package, so check the parts that join them."""

import json
import re
import sys
from dataclasses import replace
from pathlib import Path

import pytest
from helpers import look, make_3d, make_shaper_3d

from lutdoctor import Table3D, compare, load, save
from lutdoctor.threedl import _swap_order, format_3dl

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


def preview(tmp_path, transform):
    path = tmp_path / "sample.cube"
    save(make_3d(17, transform), path)
    return json.loads(bridge.report(path))["description"]


def test_unchanged_preview(tmp_path):
    assert preview(tmp_path, lambda c: c) == "The preview colours stay the same."


def test_tiny_shift_is_not_exactly_unchanged(tmp_path):
    text = preview(tmp_path, lambda c: tuple(v * 0.99 for v in c))
    assert "barely change" in text


def test_warm_preview(tmp_path):
    text = preview(tmp_path, lambda c: (c[0], c[1], 0.8 * c[2]))
    assert "skin samples look warmer" in text.lower()
    assert "White looks warmer." in text
    assert "Black stays black." in text


def test_dimming_is_not_a_change_of_hue(tmp_path):
    text = preview(tmp_path, lambda c: tuple(v * 0.5 for v in c))
    assert "skin samples look darker" in text.lower()
    assert "cooler" not in text


def test_swapped_preview(tmp_path):
    text = preview(tmp_path, lambda c: c[::-1])
    assert "Red looks blue and blue looks red." in text
    assert "skin samples look cooler" in text.lower()


def test_nearly_black_is_not_a_visible_swap(tmp_path):
    text = preview(tmp_path, lambda c: tuple(v / 255 for v in c[::-1]))
    assert "White looks black." in text
    assert "looks blue" not in text


def test_change_away_from_skin_black_and_white(tmp_path):
    text = preview(tmp_path, lambda c: (0, 1, 0) if c == (0, 0, 1) else c)
    assert "strong colours" in text.lower()
    assert "stay the same" not in text


@pytest.mark.parametrize("name", ["broken.cube", "photo.png"])
def test_report_on_a_bad_file(tmp_path, name):
    (tmp_path / name).write_text("LUT_3D_SIZE 2\n0 0 0\n")
    report = json.loads(bridge.report(tmp_path / name))
    assert report["status"] == "broken" and report["issues"] and not report["chart"]
    assert "description" not in report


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


def wrong_order(lut):
    cube = lut.table3d
    return replace(lut, table3d=Table3D(
        cube.size, _swap_order(cube.rows, cube.size), cube.lo, cube.hi))


def fixed_copy(path):
    """The LUT the page would offer to download, after a round trip to disk."""
    text = json.loads(bridge.report(path))["fixed"]
    target = path.with_name("copy-fixed.cube")
    target.write_text(text, encoding="utf-8")
    return load(target)


def test_uneven_3dl_shaper_can_be_fixed(tmp_path):
    lines = format_3dl(wrong_order(make_3d(17, look))).splitlines()
    lines[0] = " ".join(str(round((i / 16) ** 2 * 1023)) for i in range(17))
    (tmp_path / "a.3dl").write_text("\n".join(lines))
    assert fixed_copy(tmp_path / "a.3dl").kind == "1D shaper + 3D"


def test_dark_3dl_keeps_its_brightness(tmp_path):
    dark = make_3d(17, lambda c: tuple(0.4 * v for v in look(c)))
    (tmp_path / "a.3dl").write_text("Mesh 4 12\n" + format_3dl(wrong_order(dark)))
    assert compare(dark, fixed_copy(tmp_path / "a.3dl")).largest < 0.5 / 4095 + 1e-6


def test_no_fix_offered_when_cube_cannot_store_it(tmp_path):
    lut = wrong_order(make_shaper_3d(17))
    lut.table1d.hi = (1.0, 2.0, 3.0)
    save(replace(lut, table1d=None), tmp_path / "a.cube")
    text = (tmp_path / "a.cube").read_text().splitlines()
    shaper = [f"{v} {v} {v}" for v in (0, 0.5, 1)]
    (tmp_path / "a.cube").write_text("\n".join(
        ["LUT_1D_SIZE 3", "LUT_3D_SIZE 17", "DOMAIN_MAX 1 2 3", *shaper, *text[-17**3:]]))
    report = json.loads(bridge.report(tmp_path / "a.cube"))
    assert "red-blue-swapped" in [i["code"] for i in report["issues"]]
    assert "fixed" not in report
