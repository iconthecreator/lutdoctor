"""LUTs made from maths, so the project never has to ship anyone's real LUT."""

from lutdoctor import Lut, Table1D, Table3D, grid


def look(rgb):
    """A smooth made-up grade: gamma, plus a little colour mixing."""
    r, g, b = (max(v, 0.0) ** 0.8 for v in rgb)
    return (0.9 * r + 0.1 * g, 0.05 * r + 0.9 * g + 0.05 * b, 0.15 * g + 0.85 * b)


def make_3d(size=17, func=lambda rgb: rgb, lo=0.0, hi=1.0, **extra):
    lo, hi = (lo,) * 3, (hi,) * 3
    rows = [func(rgb) for rgb in grid(size, lo, hi)]
    return Lut(table3d=Table3D(size, rows, lo, hi), **extra)


def make_1d(size=1024, func=lambda v: v, lo=0.0, hi=1.0, **extra):
    rows = [(func(lo + (hi - lo) * i / (size - 1)),) * 3 for i in range(size)]
    return Lut(table1d=Table1D(rows, (lo,) * 3, (hi,) * 3), **extra)


def make_shaper_3d(size=17):
    """Square-root shaper, then a 3D LUT that squares it back: overall identity."""
    return Lut(
        table1d=make_1d(1024, lambda v: v**0.5).table1d,
        table3d=make_3d(size, lambda rgb: tuple(v**2 for v in rgb)).table3d,
        range_style="input_range",
    )


def biggest_gap(rows_a, rows_b):
    assert len(rows_a) == len(rows_b)
    return max(abs(x - y) for a, b in zip(rows_a, rows_b) for x, y in zip(a, b))
