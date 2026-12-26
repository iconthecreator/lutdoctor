"""Look for problems in a LUT that loaded fine but may still look wrong.

Each check takes a Lut and returns a list of Issues. To add one, write a
function like those below and put it in CHECKS at the bottom. Everything here
is a warning or a note, because a creative LUT may do any of it on purpose.

The thresholds were tuned so that the camera and film LUTs shipped with DaVinci
Resolve, which are known to be good, stay (almost) free of warnings.
"""

from __future__ import annotations

from dataclasses import replace

from .model import BLACK, WHITE, Issue, Lut, Table3D
from .threedl import _swap_order

CHANNELS = ("red", "green", "blue")
JUMP = 0.05  # a step this big (of the LUT's whole range) can be visible...
JUMP_RATIO = 4  # ...if it is also this many times bigger than those beside it
REVERSAL = 0.02
LONE_POINT = 0.05


def _greys(lut: Lut) -> list[list[float]]:
    """What happens to black-to-white: one curve per channel."""
    if lut.table3d:
        n = lut.table3d.size
        rows = [lut.table3d.rows[i * (1 + n + n * n)] for i in range(n)]
    else:
        assert lut.table1d is not None
        rows = lut.table1d.rows
    return [[row[c] for row in rows] for c in range(3)]


def _percent(index: int, count: int) -> str:
    return f"{100 * index / (count - 1):.0f}%"


def check_output_range(lut: Lut) -> list[Issue]:
    table = lut.table3d or lut.table1d
    assert table is not None
    low = min(map(min, table.rows))
    high = max(map(max, table.rows))
    # Ignore tiny rounding overshoots.
    if low >= -0.0001 and high <= 1.0001:
        return []
    outside = sum(1 for r in table.rows if min(r) < -0.0001 or max(r) > 1.0001)
    return [Issue(
        "warning", "values-outside-0-1",
        f"{outside} of {len(table.rows)} rows go outside 0 to 1 (lowest {low:.4g}, "
        f"highest {high:.4g}). That can be intentional, for example for HDR or "
        "linear footage, but many apps will clip those colours.")]


def check_input_range(lut: Lut) -> list[Issue]:
    lo, hi = lut.input_range
    if (lo, hi) == (BLACK, WHITE):
        return []
    text = (f"{lo[0]:g} to {hi[0]:g}" if len(set(lo)) == len(set(hi)) == 1
            else f"{lo} to {hi}")
    return [Issue(
        "warning", "unusual-input-range",
        f"The LUT expects input from {text}, not the usual 0 to 1. That is normal "
        "for linear or HDR footage, but an app that ignores this setting will show "
        "the wrong colours.")]


def check_dialect(lut: Lut) -> list[Issue]:
    if lut.table1d and lut.table3d:
        return [Issue(
            "info", "shaper-and-3d",
            "This file holds a 1D shaper and a 3D LUT together. Resolve reads that, "
            "but the Adobe/Iridas version of .cube allows only one of them. If "
            'another app refuses it, use "lutdoctor convert --bake".')]
    return []


def check_size(lut: Lut) -> list[Issue]:
    if lut.table3d and lut.table3d.size < 17:
        return [Issue(
            "warning", "small-lut",
            f"This is only a {lut.table3d.size}-point 3D LUT. Smooth skies and skin "
            "may show banding. 33 or more is normal for finishing work.")]
    if lut.table1d and not lut.table3d and lut.table1d.size < 256:
        return [Issue(
            "warning", "small-lut",
            f"This 1D LUT has only {lut.table1d.size} points, which is coarse. 1024 "
            "or more is usual.")]
    return []


def check_precision(lut: Lut) -> list[Issue]:
    table = lut.table3d or lut.table1d
    assert table is not None
    values = {v for row in table.rows for v in row}
    # Small clean LUTs can land on 8-bit steps by chance, so want plenty of
    # different values, and more of them than the grid itself has.
    if len(values) < 100 or (lut.table3d and len(values) <= 2 * lut.table3d.size):
        return []
    if all(abs(v * 255 - round(v * 255)) < 0.0003 for v in values):
        return [Issue(
            "warning", "low-precision",
            "Every value sits on an 8-bit step, so the LUT was probably saved from "
            "an 8-bit source. Gradients may show banding.")]
    return []


def check_greys(lut: Lut) -> list[Issue]:
    """Jumps and backwards steps between black and white."""
    issues: list[Issue] = []
    jumps, reversals, inverted = [], [], []
    for name, curve in zip(CHANNELS, _greys(lut)):
        n = len(curve)
        span = max(curve) - min(curve)
        if n < 9 or span <= 0:
            continue
        direction = 1 if curve[-1] >= curve[0] else -1
        if direction < 0:
            inverted.append(name)
        steps = [(b - a) * direction / span for a, b in zip(curve, curve[1:])]
        where = next((i for i in range(1, n - 2)
                      if abs(steps[i]) > JUMP
                      and abs(steps[i]) > JUMP_RATIO * abs(steps[i - 1])
                      and abs(steps[i]) > JUMP_RATIO * abs(steps[i + 1])), None)
        if where is not None:
            jumps.append(f"{name} at {_percent(where, n)}")
        # Compare with the highest point so far, so slow reversals count too.
        peak, worst, at = curve[0] * direction, 0.0, 0
        for i, v in enumerate(curve):
            peak = max(peak, v * direction)
            if (peak - v * direction) / span > worst:
                worst, at = (peak - v * direction) / span, i
        if worst > REVERSAL:
            reversals.append(f"{name} at {_percent(at, n)}")
    if jumps:
        issues.append(Issue(
            "warning", "sudden-jump",
            "Brightness jumps suddenly instead of rising smoothly from black to "
            f"white ({', '.join(jumps)} input). This often shows as a hard edge or "
            "banding in skies and skin."))
    if reversals:
        issues.append(Issue(
            "warning", "goes-backwards",
            "Going from black to white, the output turns back on itself "
            f"({', '.join(reversals)} input). Brighter parts of the picture can come "
            "out darker than they should."))
    if inverted:
        issues.append(Issue(
            "info", "inverted",
            f"The LUT inverts {', '.join(inverted)}, like a film negative."))
    return issues


def check_lone_points(lut: Lut) -> list[Issue]:
    """Find single 3D points that disagree with all their neighbours.

    Hard edges in very saturated colours are normal, even in good camera LUTs.
    So a point only counts if its six neighbours are all close to each other
    and it is well away from every one of them.
    """
    if not lut.table3d or lut.table3d.size < 9:
        return []
    n, rows = lut.table3d.size, lut.table3d.rows
    low, high = min(map(min, rows)), max(map(max, rows))
    limit = LONE_POINT * (high - low)
    if limit <= 0:
        return []
    bad = []
    for c in range(3):
        values = [row[c] for row in rows]
        for b in range(1, n - 1):
            for g in range(1, n - 1):
                start = n * (g + n * b)
                for i in range(start + 1, start + n - 1):
                    v = values[i]
                    by_red = (values[i - 1] + values[i + 1]) / 2
                    if -limit < v - by_red < limit:
                        continue
                    near = (values[i - 1], values[i + 1],
                            values[i - n], values[i + n],
                            values[i - n * n], values[i + n * n])
                    top, bottom = max(near), min(near)
                    miss = max(v - top, bottom - v)
                    if miss > limit and top - bottom < miss:
                        bad.append((miss, i))
    if not bad:
        return []
    i = max(bad)[1]
    count = len({i for _, i in bad})
    spot = ", ".join(_percent(x, n) for x in (i % n, i // n % n, i // (n * n)))
    return [Issue(
        "warning", "lone-bad-point",
        f"{count} colour row{'s' * (count > 1)} stick{'s' * (count == 1)} out from "
        "everything around, which usually means damaged data. The worst affects "
        f"input colours near red/green/blue {spot} and may show as specks or "
        "blotches.")]


def check_channel_order(lut: Lut) -> list[Issue]:
    """Spot a 3D LUT saved blue-fastest, which swaps red and blue."""
    if not lut.table3d:
        return []
    n, rows = lut.table3d.size, lut.table3d.rows
    # How much does red (and blue) output rise along each input axis?
    last, face = n - 1, [i * max(1, (n - 1) // 4) for i in range(5)]
    face = [i for i in face if i < n]

    def rise(channel: int, axis: int) -> float:
        strides = (1, n, n * n)
        s = strides[axis]
        s2, s3 = (x for x in strides if x != s)
        return sum(rows[j * s2 + k * s3 + last * s][channel]
                   - rows[j * s2 + k * s3][channel] for j in face for k in face)

    if rise(0, 2) > 2 * abs(rise(0, 0)) and rise(2, 0) > 2 * abs(rise(2, 2)):
        return [Issue(
            "warning", "red-blue-swapped",
            "Red and blue look swapped: red in gives blue out. The file may have been "
            "written in the wrong order (.cube needs red changing fastest).")]
    return []


def fix_channel_order(lut: Lut) -> Lut:
    """A copy of the LUT with its rows put right, as if saved red-fastest."""
    if not lut.table3d:
        return lut
    cube = lut.table3d
    return replace(lut, table3d=Table3D(
        cube.size, _swap_order(cube.rows, cube.size), cube.lo, cube.hi))


CHECKS = [
    check_output_range,
    check_input_range,
    check_dialect,
    check_size,
    check_precision,
    check_greys,
    check_lone_points,
    check_channel_order,
]


def run_checks(lut: Lut) -> list[Issue]:
    return [issue for check in CHECKS for issue in check(lut)]
