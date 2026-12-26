"""Resize LUTs and convert between formats."""

from __future__ import annotations

import random
from dataclasses import dataclass, replace
from pathlib import Path

from .files import _format_for, load, write_text
from .model import BLACK, WHITE, RGB, Lut, LutError, Table3D, grid

MAX_SIZE = 129  # bigger files are huge and few apps open them
DEFAULT_BAKE_SIZE = 33


def resize(lut: Lut, size: int) -> Lut:
    """Change the size of the 3D table. A 1D shaper, if any, is kept as it is."""
    if lut.table3d is None:
        raise LutError("This is a 1D LUT, so it has no 3D size to change. Add --bake "
                       "to turn it into a 3D LUT.")
    _check_size(size)
    old = lut.table3d
    if size == old.size:
        return lut
    rows = [old.apply(rgb) for rgb in grid(size, old.lo, old.hi)]
    return replace(lut, table3d=Table3D(size, rows, old.lo, old.hi))


def bake(lut: Lut, size: int | None = None,
         input_range: tuple[RGB, RGB] | None = None) -> Lut:
    """Combine everything in the LUT into one plain 3D table."""
    size = size or (lut.table3d.size if lut.table3d else DEFAULT_BAKE_SIZE)
    _check_size(size)
    lo, hi = input_range or lut.input_range
    rows = [lut.apply(rgb) for rgb in grid(size, lo, hi)]
    return replace(lut, table1d=None, table3d=Table3D(size, rows, lo, hi))


def _check_size(size: int) -> None:
    if not 2 <= size <= MAX_SIZE:
        raise LutError(f"The size must be from 2 to {MAX_SIZE}. Common sizes are 17, "
                       "33 and 65.")


@dataclass
class Difference:
    """How far apart two LUTs are, on a 0-1 scale."""

    largest: float
    average: float


def compare(a: Lut, b: Lut, samples: int = 20000) -> Difference:
    """Run the same colours through both LUTs and measure the difference."""
    lo, hi = a.input_range
    rng = random.Random(0)  # fixed, so results are repeatable
    points = [tuple(lo[c] + (hi[c] - lo[c]) * i / 1023 for c in range(3))
              for i in range(1024)]
    points += [tuple(rng.uniform(lo[c], hi[c]) for c in range(3))
               for _ in range(samples)]
    gaps = [abs(x - y) for p in points for x, y in zip(a.apply(p), b.apply(p))]
    return Difference(max(gaps), sum(gaps) / len(gaps))


@dataclass
class Result:
    """What convert() did."""

    lut: Lut
    difference: Difference
    notes: list[str]


def convert(source: str | Path, target: str | Path, size: int | None = None,
            bake_shaper: bool = False, force: bool = False) -> Result:
    """Convert a LUT file. The source file is never changed."""
    source, target = Path(source), Path(target)
    parse, write = _format_for(target)
    if target.exists():
        if source.exists() and target.samefile(source):
            raise LutError("The output is the same file as the input. Choose another "
                           "name; lutdoctor never overwrites the original.")
        if not force:  # say so now, before the slow part
            raise LutError(f"{target} already exists. Choose another name, or add "
                           "--force to replace it.")
    original = lut = load(source)
    notes: list[str] = []

    to_3dl = target.suffix.lower() == ".3dl"
    if to_3dl:
        if lut.table1d or lut.input_range != (BLACK, WHITE):
            notes.append("A .3dl file can only hold a plain 0-1 3D LUT, so everything "
                         "was combined into one.")
            if min(lut.input_range[0]) < 0 or max(lut.input_range[1]) > 1:
                notes.append("WARNING: the original accepts input outside 0-1. That "
                             "part cannot be stored in .3dl and is lost.")
            lut = bake(lut, size, (BLACK, WHITE))
    elif bake_shaper:
        lut = bake(lut, size)
    if size:
        lut = resize(lut, size)

    if to_3dl:
        assert lut.table3d is not None
        rows = lut.table3d.rows
        low, high = min(map(min, rows)), max(map(max, rows))
        if low < -0.0001 or high > 1.0001:
            notes.append("WARNING: .3dl cannot store values outside 0-1, so they were "
                         f"clipped (they ran from {low:.4g} to {high:.4g}).")
        if round(min(high, 1) * 4095) < 2048:
            raise LutError(
                "This LUT is too dark to store safely as .3dl. Apps guess a .3dl "
                "file's bit depth from its brightest value and would show this one "
                "far too bright. Keep it as .cube.")
        if lut.table3d.size not in (17, 33, 65):
            notes.append(f"{lut.table3d.size} points is an unusual size for .3dl. If "
                         "an app refuses it, try --size 17 or --size 33.")

    # Read our own output back before saving, and measure that.
    text = write(lut)
    written, issues = parse(text)
    if written is None:
        raise LutError("The converted LUT did not read back correctly, so nothing was "
                       f"saved: {issues[0].message}")
    if to_3dl and original.input_range != (BLACK, WHITE):
        inside = bake(original, lut.table3d.size, (BLACK, WHITE))  # type: ignore
        difference = compare(inside, written)
        notes.append("The difference shown covers 0-1 input only.")
    else:
        difference = compare(original, written)
    write_text(text, target, force)
    return Result(written, difference, notes)

