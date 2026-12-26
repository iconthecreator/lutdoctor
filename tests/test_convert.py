"""Resizing, format conversion and file safety."""

import pytest
from helpers import biggest_gap, look, make_1d, make_3d, make_shaper_3d

from lutdoctor import LutError, bake, compare, convert, load, resize, save


def test_65_to_33_is_exact_on_the_grid():
    # Every 33-point grid position also exists at 65 points.
    small = resize(make_3d(65, look), 33)
    assert biggest_gap(small.table3d.rows, make_3d(33, look).table3d.rows) < 1e-12


@pytest.mark.parametrize("old, new", [(33, 17), (33, 32), (17, 33), (33, 65)])
def test_resize_stays_close_to_the_real_curve(old, new):
    resized = resize(make_3d(old, look), new)
    exact = make_3d(new, look)
    assert biggest_gap(resized.table3d.rows, exact.table3d.rows) < 0.02
    assert compare(make_3d(old), resize(make_3d(old), new)).largest < 1e-12


def test_doubling_the_grid_changes_nothing():
    lut = make_3d(17, look)
    assert compare(lut, resize(lut, 33)).largest < 1e-12


def test_resize_keeps_greys_grey():
    lut = make_3d(17, lambda c: (sum(c) / 3 + (c[0] - c[1]) * 0.5, sum(c) / 3, sum(c) / 3))
    for i in range(101):
        r, g, b = resize(lut, 24).apply((i / 100,) * 3)
        assert r == pytest.approx(g, abs=1e-12) and g == pytest.approx(b, abs=1e-12)


def test_resize_keeps_input_range_and_shaper():
    assert resize(make_3d(9, lo=-1, hi=3), 5).input_range == ((-1,) * 3, (3,) * 3)
    lut = make_shaper_3d(33)
    smaller = resize(lut, 17)
    assert smaller.table1d is lut.table1d and smaller.table3d.size == 17


def test_bake_combines_shaper_and_3d():
    lut = make_shaper_3d(65)
    baked = bake(lut, 33)
    assert baked.kind == "3D"
    assert compare(lut, baked).largest < 0.005


def test_cube_to_3dl_and_back(tmp_path):
    a, b, c = (tmp_path / n for n in ("a.cube", "b.3dl", "c.cube"))
    save(make_3d(33, look), a)
    result = convert(a, b)
    assert result.difference.largest <= 0.5 / 4095 + 1e-9
    convert(b, c)
    assert compare(load(a), load(c)).largest <= 0.5 / 4095 + 1e-9


def test_1d_to_3dl_is_baked(tmp_path):
    save(make_1d(1024, lambda v: v**1.2), tmp_path / "a.cube")
    result = convert(tmp_path / "a.cube", tmp_path / "a.3dl")
    assert result.lut.table3d.size == 33
    assert "combined" in result.notes[0]
    assert result.difference.largest < 0.005


def test_3dl_warns_about_what_it_cannot_store(tmp_path):
    save(make_3d(17, lo=0, hi=4), tmp_path / "hdr.cube")
    notes = " ".join(convert(tmp_path / "hdr.cube", tmp_path / "hdr.3dl").notes)
    assert "lost" in notes and "0-1 input only" in notes
    save(make_3d(17, lambda c: tuple(1.5 * v for v in c)), tmp_path / "hot.cube")
    assert "clipped" in " ".join(
        convert(tmp_path / "hot.cube", tmp_path / "hot.3dl").notes)


def test_too_dark_for_3dl_is_refused(tmp_path):
    save(make_3d(17, lambda c: tuple(0.4 * v for v in c)), tmp_path / "dark.cube")
    with pytest.raises(LutError, match="too dark"):
        convert(tmp_path / "dark.cube", tmp_path / "dark.3dl")
    assert not (tmp_path / "dark.3dl").exists()


def test_input_is_never_overwritten(tmp_path):
    path = tmp_path / "a.cube"
    save(make_3d(17), path)
    before = path.read_bytes()
    link = tmp_path / "link.cube"
    link.symlink_to(path)
    for target in (path, link):
        with pytest.raises(LutError, match="same file"):
            convert(path, target, size=9, force=True)
    assert path.read_bytes() == before


def test_existing_output_needs_force(tmp_path):
    save(make_3d(17), tmp_path / "a.cube")
    (tmp_path / "b.cube").write_text("precious")
    with pytest.raises(LutError, match="already exists"):
        convert(tmp_path / "a.cube", tmp_path / "b.cube", size=9)
    assert (tmp_path / "b.cube").read_text() == "precious"
    convert(tmp_path / "a.cube", tmp_path / "b.cube", size=9, force=True)
    assert load(tmp_path / "b.cube").table3d.size == 9


@pytest.mark.parametrize("kwargs, message", [
    ({"size": 1}, "size must be"), ({"size": 500}, "size must be")])
def test_silly_sizes(tmp_path, kwargs, message):
    save(make_3d(5), tmp_path / "a.cube")
    with pytest.raises(LutError, match=message):
        convert(tmp_path / "a.cube", tmp_path / "b.cube", **kwargs)


def test_1d_cannot_be_resized_without_bake(tmp_path):
    save(make_1d(64), tmp_path / "a.cube")
    with pytest.raises(LutError, match="--bake"):
        convert(tmp_path / "a.cube", tmp_path / "b.cube", size=17)


def test_broken_input_is_refused(tmp_path):
    (tmp_path / "a.cube").write_text("LUT_3D_SIZE 2\n0 0 0\n")
    with pytest.raises(LutError, match="is broken"):
        convert(tmp_path / "a.cube", tmp_path / "b.3dl")
