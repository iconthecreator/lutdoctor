"""Reading and writing .cube and .3dl files."""

import pytest
from helpers import biggest_gap, look, make_1d, make_3d, make_shaper_3d

from lutdoctor import LutError, load, save
from lutdoctor.cube import format_cube, parse_cube
from lutdoctor.threedl import format_3dl, guess_bits, parse_3dl

# The small sample published by Blackmagic Design: both halves invert.
RESOLVE_SAMPLE = """# shaper and 3D
LUT_1D_SIZE 6
LUT_1D_INPUT_RANGE 0.0 1.0
LUT_3D_SIZE 2
LUT_3D_INPUT_RANGE 0.0 1.0
""" + "\n".join(f"{v} {v} {v}" for v in (1.0, 0.8, 0.6, 0.4, 0.2, 0.0)) + """
1 1 1
0 1 1
1 0 1
0 0 1
1 1 0
0 1 0
1 0 0
0 0 0
"""


def test_cube_rows_are_red_fastest():
    lut, issues = parse_cube(
        "LUT_3D_SIZE 2\n0 0 0\n1 0 0\n0 1 0\n1 1 0\n0 0 1\n1 0 1\n0 1 1\n1 1 1\n")
    assert issues == []
    assert lut.apply((1, 0, 0)) == (1, 0, 0)
    assert lut.apply((0.25, 0.5, 0.75)) == pytest.approx((0.25, 0.5, 0.75))


def test_resolve_shaper_and_3d():
    lut, issues = parse_cube(RESOLVE_SAMPLE)
    assert issues == []
    assert lut.kind == "1D shaper + 3D"
    # Two inversions cancel out.
    assert lut.apply((0.1, 0.5, 0.9)) == pytest.approx((0.1, 0.5, 0.9))


@pytest.mark.parametrize("lut", [
    make_3d(9, look, title="My look", comments=["made by a test"]),
    make_3d(5, look, lo=-0.5, hi=2.0),
    make_3d(5, look, lo=-0.5, hi=2.0, range_style="input_range"),
    make_1d(64, lambda v: v**2, hi=12.0, range_style="input_range"),
    make_shaper_3d(5),
], ids=["3d", "domain", "input-range", "1d", "shaper"])
def test_cube_round_trip(lut):
    again, issues = parse_cube(format_cube(lut))
    assert issues == []
    assert (again.kind, again.input_range) == (lut.kind, lut.input_range)
    for a, b in ((lut.table1d, again.table1d), (lut.table3d, again.table3d)):
        if a:
            assert biggest_gap(a.rows, b.rows) < 1e-9
    assert again.comments[:1] == lut.comments[:1]
    assert again.title == lut.title


def test_3dl_rows_are_blue_fastest():
    # Autodesk's documentation: the third row is the output for (0, 0, 2).
    text = format_3dl(make_3d(17)).splitlines()
    assert text[0].split()[:3] == ["0", "64", "128"] and text[0].endswith("1023")
    assert text[1:4] == ["0 0 0", "0 0 256", "0 0 512"]
    assert text[-1] == "4095 4095 4095"


def test_3dl_round_trip():
    lut = make_3d(17, look)
    again, issues = parse_3dl(format_3dl(lut))
    assert [i.level for i in issues] == ["info"]
    # Half of one 12-bit step is the best a 12-bit file can do.
    assert biggest_gap(lut.table3d.rows, again.table3d.rows) <= 0.5 / 4095 + 1e-9


def test_3dl_mesh_line_sets_bit_depth():
    body = "\n".join(["100 100 100"] * 7 + ["1000 1000 1000"])
    stated, _ = parse_3dl(f"3DMESH\nMesh 1 12\n0 1023 0 1023\n{body}\nLUT8\ngamma 1.0\n")
    guessed, _ = parse_3dl(body)
    assert stated.table3d.rows[-1][0] == pytest.approx(1000 / 4095)
    assert guessed.table3d.rows[-1][0] == pytest.approx(1000 / 1023)


@pytest.mark.parametrize("largest, bits", [
    (255, 8), (511, 8), (512, 10), (1023, 10), (2047, 10), (2048, 12), (4095, 12),
    (8191, 12), (8192, 16), (65535, 16)])
def test_guess_bits(largest, bits):
    assert guess_bits(largest) == bits


def test_save_never_replaces_without_force(tmp_path):
    path = tmp_path / "a.cube"
    path.write_text("precious")
    with pytest.raises(LutError, match="already exists"):
        save(make_3d(2), path)
    assert path.read_text() == "precious"
    save(make_3d(2), path, force=True)
    assert load(path).table3d.size == 2
    assert [p.name for p in tmp_path.iterdir()] == ["a.cube"]  # no leftovers


def test_windows_files_load(tmp_path):
    text = format_cube(make_3d(3)).replace("\n", "\r\n")
    (tmp_path / "bom.cube").write_bytes(b"\xef\xbb\xbf" + text.encode())
    (tmp_path / "wide.CUBE").write_bytes(text.encode("utf-16"))
    assert load(tmp_path / "bom.cube").table3d.size == 3
    assert load(tmp_path / "wide.CUBE").table3d.size == 3
