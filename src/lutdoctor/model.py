"""The in-memory LUT, and the maths for looking colours up in it."""

from __future__ import annotations

from dataclasses import dataclass, field

RGB = tuple[float, float, float]

BLACK: RGB = (0.0, 0.0, 0.0)
WHITE: RGB = (1.0, 1.0, 1.0)


class LutError(Exception):
    """Something is wrong that the user needs to know about, in plain words."""


@dataclass
class Issue:
    """One problem found in a LUT file."""

    level: str  # "error", "warning" or "info"
    code: str  # short stable name for scripts, e.g. "wrong-row-count"
    message: str
    line: int | None = None


def _position(value: float, lo: float, hi: float, size: int) -> tuple[int, float]:
    """Turn an input value into (grid index, fraction towards the next one).

    Values outside the input range are clamped to its ends.
    """
    x = (value - lo) / (hi - lo) * (size - 1)
    if not x > 0:
        return 0, 0.0
    if x >= size - 1:
        return size - 2, 1.0
    i = int(x)
    return i, x - i


@dataclass
class Table1D:
    """A 1D LUT: one curve per channel."""

    rows: list[RGB]
    lo: RGB = BLACK
    hi: RGB = WHITE

    @property
    def size(self) -> int:
        return len(self.rows)

    def apply(self, rgb: RGB) -> RGB:
        out = []
        for c in range(3):
            i, f = _position(rgb[c], self.lo[c], self.hi[c], self.size)
            a, b = self.rows[i][c], self.rows[i + 1][c]
            out.append(a + (b - a) * f)
        return (out[0], out[1], out[2])


@dataclass
class Table3D:
    """A 3D LUT. Rows are always stored red-fastest, whatever the file used."""

    size: int
    rows: list[RGB]
    lo: RGB = BLACK
    hi: RGB = WHITE

    def apply(self, rgb: RGB) -> RGB:
        """Look up a colour with tetrahedral interpolation.

        Each grid cell is split into six tetrahedra. Unlike trilinear
        interpolation this never pulls colour into a clean grey axis.
        """
        n = self.size
        r, fr = _position(rgb[0], self.lo[0], self.hi[0], n)
        g, fg = _position(rgb[1], self.lo[1], self.hi[1], n)
        b, fb = _position(rgb[2], self.lo[2], self.hi[2], n)
        # Walk from the low corner to the high corner, taking the axis with
        # the largest fraction first.
        (f1, s1), (f2, s2), (f3, s3) = sorted(
            ((fr, 1), (fg, n), (fb, n * n)), reverse=True
        )
        i = r + n * (g + n * b)
        p0 = self.rows[i]
        p1 = self.rows[i + s1]
        p2 = self.rows[i + s1 + s2]
        p3 = self.rows[i + s1 + s2 + s3]
        w0, w1, w2 = 1 - f1, f1 - f2, f2 - f3
        return (
            w0 * p0[0] + w1 * p1[0] + w2 * p2[0] + f3 * p3[0],
            w0 * p0[1] + w1 * p1[1] + w2 * p2[1] + f3 * p3[1],
            w0 * p0[2] + w1 * p1[2] + w2 * p2[2] + f3 * p3[2],
        )


@dataclass
class Lut:
    """A whole LUT file: a 1D table, a 3D table, or a 1D shaper then a 3D."""

    table1d: Table1D | None = None
    table3d: Table3D | None = None
    title: str = ""
    comments: list[str] = field(default_factory=list)
    # How the file spelled its input range: "domain" (Adobe/Iridas
    # DOMAIN_MIN/MAX) or "input_range" (Resolve LUT_xD_INPUT_RANGE).
    range_style: str = "domain"

    @property
    def kind(self) -> str:
        if self.table1d and self.table3d:
            return "1D shaper + 3D"
        return "3D" if self.table3d else "1D"

    @property
    def input_range(self) -> tuple[RGB, RGB]:
        """The input range of whichever table the picture meets first."""
        first = self.table1d or self.table3d
        assert first is not None
        return first.lo, first.hi

    def apply(self, rgb: RGB) -> RGB:
        if self.table1d:
            rgb = self.table1d.apply(rgb)
        if self.table3d:
            rgb = self.table3d.apply(rgb)
        return rgb


def grid(size: int, lo: RGB = BLACK, hi: RGB = WHITE) -> list[RGB]:
    """Every input colour of a 3D LUT, red changing fastest."""
    axes = [
        [lo[c] + (hi[c] - lo[c]) * i / (size - 1) for i in range(size)]
        for c in range(3)
    ]
    return [(r, g, b) for b in axes[2] for g in axes[1] for r in axes[0]]
