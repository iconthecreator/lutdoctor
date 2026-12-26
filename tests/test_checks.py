"""Every problem lutdoctor can report, each with a LUT that has it."""

import pytest
from helpers import biggest_gap, look, make_1d, make_3d, make_shaper_3d

from lutdoctor import Lut, Table3D, check, save
from lutdoctor.checks import fix_channel_order, run_checks
from lutdoctor.cube import format_cube, parse_cube
from lutdoctor.threedl import _swap_order, parse_3dl

GOOD = format_cube(make_3d(3))


def codes(issues, level=None):
    return [i.code for i in issues if level in (None, i.level)]


@pytest.mark.parametrize("lut", [
    make_3d(17), make_3d(33, look), make_1d(1024, lambda v: v**0.45),
    make_3d(33, lambda rgb: tuple(min(1.0, 1.6 * v) for v in rgb)),  # clips
], ids=["identity", "look", "gamma", "clipped"])
def test_good_luts_have_no_issues(lut):
    assert run_checks(lut) == []


@pytest.mark.parametrize("code, text", [
    ("wrong-row-count", GOOD + "0 0 0\n"),
    ("wrong-row-count", GOOD.rsplit("\n", 2)[0]),
    ("missing-size", GOOD.replace("LUT_3D_SIZE 3\n", "")),
    ("bad-size", GOOD.replace("SIZE 3", "SIZE three")),
    ("bad-size", GOOD.replace("SIZE 3", "SIZE 1")),
    ("bad-size", GOOD.replace("SIZE 3", "SIZE 9999")),
    ("not-a-number", GOOD.replace("0.5000000000", "nan", 1)),
    ("not-a-number", GOOD.replace("0.5000000000", "inf", 1)),
    ("not-a-number", GOOD.replace("0.5000000000", "-1.#IND", 1)),
    ("malformed-line", GOOD + "0.1 0.2\n"),
    ("malformed-line", GOOD + "0.1 0.2 oops\n"),
    ("comma-decimals", GOOD + "0,1 0,2 0,3\n"),
    ("header-after-data", GOOD + "LUT_1D_INPUT_RANGE 0 1\n"),
    ("duplicate-setting", "LUT_3D_SIZE 3\n" + GOOD),
    ("bad-input-range", "DOMAIN_MIN 1 1 1\nDOMAIN_MAX 0 0 0\n" + GOOD),
    ("bad-input-range", "DOMAIN_MIN 0\n" + GOOD),
])
def test_broken_cube_files(code, text):
    lut, issues = parse_cube(text)
    assert lut is None
    assert code in codes(issues, "error")


@pytest.mark.parametrize("level, code, text", [
    ("warning", "comment-in-data", GOOD + "# hello\n"),
    ("warning", "mixed-dialects",
     "DOMAIN_MIN 0 0 0\nLUT_3D_INPUT_RANGE 0 1\n" + GOOD),
    ("info", "unknown-keyword", "BMD_TITLE x\n" + GOOD),
])
def test_odd_but_usable_cube_files(level, code, text):
    lut, issues = parse_cube(text)
    assert lut is not None
    assert (level, code) in [(i.level, i.code) for i in issues]


def test_messages_are_specific():
    _, [wrong_size] = parse_cube(GOOD.replace("SIZE 3", "SIZE 4"))
    assert "should be 64" in wrong_size.message
    assert "matches a 3-point LUT" in wrong_size.message
    _, issues = parse_cube(GOOD + "bad 1 2\n0 x 0\n0 y 0\n0 z 0\n")
    [malformed] = [i for i in issues if i.code == "malformed-line"]
    assert malformed.line == len(GOOD.splitlines()) + 2
    assert "2 more lines" in malformed.message


@pytest.mark.parametrize("code, text", [
    ("wrong-row-count", "0 0 0\n4095 4095 4095\n"),
    ("malformed-line", "0 0 0.5\n" + "4095 0 0\n" * 8),
    ("malformed-line", "-1 0 0\n" + "4095 0 0\n" * 8),
    ("bad-values", "0 0 1\n" * 8),
    ("bad-size", "3DMESH\nMesh 5\n" + "4095 0 0\n" * 8),
])
def test_broken_3dl_files(code, text):
    lut, issues = parse_3dl(text)
    assert lut is None
    assert code in codes(issues, "error")


def test_uneven_3dl_shaper():
    lut, issues = parse_3dl("0 100 200 1023\n" + "0 0 0\n4095 0 0\n" * 4)
    assert lut.table1d is not None
    assert "uneven-shaper" in codes(issues)


def with_one_bad_row(size=17):
    lut = make_3d(size)
    middle = (size // 3) * (1 + size + size * size) + 1
    lut.table3d.rows[middle] = (0.9, 0.9, 0.9)
    return lut


def blue_fastest(size=17):
    return Lut(table3d=Table3D(size, [(b, g, r) for r, g, b in make_3d(size).table3d.rows]))


def eight_bit(v):
    return round(v**0.7 * 255) / 255


@pytest.mark.parametrize("level, code, lut", [
    ("warning", "values-outside-0-1", make_3d(17, lambda c: tuple(1.5 * v for v in c))),
    ("warning", "unusual-input-range", make_3d(17, lo=-1.0, hi=2.0)),
    ("info", "shaper-and-3d", make_shaper_3d(17)),
    ("warning", "small-lut", make_3d(8)),
    ("warning", "small-lut", make_1d(32)),
    ("warning", "low-precision", make_1d(1024, eight_bit)),
    ("warning", "low-precision",
     make_3d(33, lambda c: tuple(eight_bit(0.8 * v + 0.2 * c[1]) for v in c))),
    ("warning", "sudden-jump",
     make_3d(33, lambda c: tuple(v * 0.7 + (0.3 if v > 0.5 else 0) for v in c))),
    ("warning", "sudden-jump", make_1d(1024, lambda v: round(v * 6) / 6)),
    ("warning", "goes-backwards", make_1d(1024, lambda v: 4 * v * (1 - v) + 0.1 * v)),
    ("info", "inverted", make_3d(17, lambda c: tuple(1 - v for v in c))),
    ("warning", "lone-bad-point", with_one_bad_row()),
    ("warning", "red-blue-swapped", blue_fastest()),
])
def test_suspicious_luts(level, code, lut):
    assert (level, code) in [(i.level, i.code) for i in run_checks(lut)]


def test_fixing_channel_order_restores_the_original(tmp_path):
    original = make_3d(17, look)
    swapped = Lut(table3d=Table3D(17, _swap_order(original.table3d.rows, 17)))
    save(swapped, tmp_path / "a.cube")
    loaded = parse_cube((tmp_path / "a.cube").read_text())[0]
    assert "red-blue-swapped" in codes(run_checks(loaded))
    fixed = fix_channel_order(loaded)
    assert biggest_gap(fixed.table3d.rows, original.table3d.rows) < 1e-5
    assert "red-blue-swapped" not in codes(run_checks(fixed))


def test_damaged_files(tmp_path):
    for name, data, code in [("a.cube", b"", "empty-file"),
                             ("b.cube", b"\x89PNG\0\0", "not-a-lut"),
                             ("c.cube", b"<html>404</html>", "not-a-lut")]:
        (tmp_path / name).write_bytes(data)
        assert codes(check(tmp_path / name)) == [code]


def test_errors_are_listed_first(tmp_path):
    save(make_3d(8, lambda c: tuple(2 * v for v in c)), tmp_path / "a.cube")
    assert set(codes(check(tmp_path / "a.cube"))) == {"small-lut", "values-outside-0-1"}
    (tmp_path / "b.cube").write_text("BMD_TITLE x\n" + GOOD + "oops 1 2\n1 2\n")
    assert [i.level for i in check(tmp_path / "b.cube")][-1] == "info"
