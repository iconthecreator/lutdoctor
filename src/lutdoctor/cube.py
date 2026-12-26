"""Read and write .cube files.

Two dialects share this extension:

* Adobe/Iridas: a 1D *or* a 3D table, input range given by DOMAIN_MIN and
  DOMAIN_MAX (three numbers each).
* DaVinci Resolve: a 1D table, a 3D table, or both (the 1D "shaper" rows come
  first), input range given by LUT_1D_INPUT_RANGE / LUT_3D_INPUT_RANGE (two
  numbers each).

In both, 3D rows are stored with red changing fastest.
"""

from __future__ import annotations

import math
import re

from .model import BLACK, WHITE, RGB, Issue, Lut, LutError, Table1D, Table3D

MAX_1D, MAX_3D = 65536, 256  # the usual limits for .cube

_SIZES = ("LUT_1D_SIZE", "LUT_3D_SIZE")
_RANGES = ("LUT_1D_INPUT_RANGE", "LUT_3D_INPUT_RANGE")
_DOMAINS = ("DOMAIN_MIN", "DOMAIN_MAX")
_COMMA_NUMBER = re.compile(r"^[+-]?\d+(,\d+)?(e[+-]?\d+)?$", re.IGNORECASE)
_WINDOWS_NAN = re.compile(r"^[+-]?(1\.#\w+|nan\(\w*\))$", re.IGNORECASE)


def _number(text: str) -> float:
    if _WINDOWS_NAN.match(text):  # e.g. "-1.#IND", written by some old tools
        return math.nan
    if "_" in text:  # Python accepts 1_000; no LUT reader does
        raise ValueError(text)
    return float(text)


def _has_comma_decimals(line: str) -> bool:
    """Is this a colour row or input range line written with 0,5 for 0.5?

    Whole numbers may be mixed in ("0,5 0 1"), but every value has to make sense.
    """
    if "," not in line:
        return False
    parts = line.split()
    want = 3
    if parts[0].upper() in _RANGES + _DOMAINS:
        want = 2 if parts[0].upper() in _RANGES else 3
        parts = parts[1:]
    return len(parts) == want and all(map(_COMMA_NUMBER.match, parts))


def fix_comma_decimals(text: str) -> tuple[str, int]:
    """Turn 0,5 into 0.5 in colour rows and input range lines.

    Returns the new text and how many lines changed.
    """
    lines = text.splitlines(keepends=True)
    fixed = 0
    for i, line in enumerate(lines):
        if _has_comma_decimals(line):
            lines[i] = line.replace(",", ".")
            fixed += 1
    return "".join(lines), fixed


def _shorten(text: str) -> str:
    text = text.strip()
    return text if len(text) <= 50 else text[:47] + "..."


class _Repeats:
    """Collects issues that can hit thousands of lines, and reports each once."""

    def __init__(self) -> None:
        self.found: dict[str, list] = {}

    def add(self, code: str, message: str, line: int, level: str = "error") -> None:
        if code in self.found:
            self.found[code][3] += 1
        else:
            self.found[code] = [level, message, line, 0]

    def issues(self) -> list[Issue]:
        out = []
        for code, (level, message, line, more) in self.found.items():
            if more:
                message += f" ({more} more line{'s' * (more > 1)} with this problem.)"
            out.append(Issue(level, code, message, line))
        return out


def parse_cube(text: str) -> tuple[Lut | None, list[Issue]]:
    """Read .cube text. Returns the LUT (None if unusable) and any issues."""
    issues: list[Issue] = []
    repeats = _Repeats()
    sizes: dict[str, int] = {}
    ranges: dict[str, tuple[float, ...]] = {}
    rows: list[RGB] = []
    title = ""
    comments: list[str] = []
    size_is_bad = False

    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            comments.append(line[1:].strip())
            if rows:
                repeats.add(
                    "comment-in-data",
                    "There is a comment in the middle of the colour rows. Resolve's "
                    "rules say comments belong at the top of the file.",
                    number,
                    "warning",
                )
            continue

        parts = line.split()
        key = parts[0].upper()

        if _has_comma_decimals(line):
            repeats.add(
                "comma-decimals",
                f'"{_shorten(line)}" uses commas as decimal points. LUT files need '
                "full stops (0.5, not 0,5).", number)
            continue

        if key[0].isalpha() and key not in ("NAN", "INF", "INFINITY") and not (
            _WINDOWS_NAN.match(key)
        ):
            if key in _SIZES + _RANGES + _DOMAINS + ("TITLE",) and rows:
                issues.append(Issue(
                    "error", "header-after-data",
                    f"{key} appears after the colour rows have started. All settings "
                    "must come before the first row of numbers.", number))
            if key in sizes or key in ranges:
                issues.append(Issue(
                    "error", "duplicate-setting",
                    f"{key} is given more than once. Keep only the correct one.",
                    number))
            if key == "TITLE":
                title = line[5:].strip().strip('"')
            elif key in _SIZES:
                biggest = MAX_1D if key == "LUT_1D_SIZE" else MAX_3D
                try:
                    if len(parts) != 2:
                        raise ValueError
                    size = int(parts[1])
                except ValueError:
                    size = 0
                if 2 <= size <= biggest:
                    sizes[key] = size
                else:
                    size_is_bad = True
                    issues.append(Issue(
                        "error", "bad-size",
                        f'"{_shorten(line)}" is not a usable size. It should be '
                        f"{key} and one whole number from 2 to {biggest}.", number))
            elif key in _RANGES + _DOMAINS:
                want = 2 if key in _RANGES else 3
                try:
                    values = tuple(_number(p) for p in parts[1:])
                    if len(values) != want or not all(map(math.isfinite, values)):
                        raise ValueError
                    ranges[key] = values
                except ValueError:
                    issues.append(Issue(
                        "error", "bad-input-range",
                        f'"{_shorten(line)}" should be {key} followed by {want} '
                        "ordinary numbers.", number))
            else:
                repeats.add(
                    "unknown-keyword",
                    f'"{_shorten(parts[0])}" is not a setting this tool knows. Most '
                    "apps skip such lines, but a strict one may reject the file.",
                    number, "info")
            continue

        try:
            values = tuple(_number(p) for p in parts)
        except ValueError:
            repeats.add(
                "malformed-line",
                f'"{_shorten(line)}" is not a colour row. Each row should be '
                "three numbers separated by spaces.", number)
            continue
        if len(values) != 3:
            repeats.add(
                "malformed-line",
                f'"{_shorten(line)}" has {len(values)} number'
                f"{'s' * (len(values) != 1)}. Each row needs exactly three: red, "
                "green and blue.", number)
            continue
        if not all(map(math.isfinite, values)):
            repeats.add(
                "not-a-number",
                f'"{_shorten(line)}" contains NaN or infinity, which is not a real '
                "colour. It can show up as black or flashing pixels.", number)
        rows.append(values)  # type: ignore[arg-type]

    issues += repeats.issues()
    if not sizes and not size_is_bad:
        hint = _cube_root(len(rows))
        issues.append(Issue(
            "error", "missing-size",
            "The file never says how big the LUT is. It needs a line such as "
            f'"LUT_3D_SIZE {hint or 33}" above the colour rows.'
            + (f" ({len(rows)} rows were found, which fits a {hint}-point 3D LUT.)"
               if hint else "")))
    if sizes and not size_is_bad:
        issues += _check_row_count(sizes, len(rows), repeats)

    lo1, hi1, lo3, hi3, range_issues = _input_ranges(sizes, ranges)
    issues += range_issues
    if any(i.level == "error" for i in issues):
        return None, issues

    n1 = sizes.get("LUT_1D_SIZE", 0)
    n3 = sizes.get("LUT_3D_SIZE", 0)
    return Lut(
        table1d=Table1D(rows[:n1], lo1, hi1) if n1 else None,
        table3d=Table3D(n3, rows[n1:], lo3, hi3) if n3 else None,
        title=title,
        comments=comments,
        range_style="input_range" if any(k in ranges for k in _RANGES) else "domain",
    ), issues


def _cube_root(count: int) -> int | None:
    size = round(count ** (1 / 3))
    return size if size >= 2 and size**3 == count else None


def _check_row_count(sizes: dict[str, int], found: int, repeats: _Repeats) -> list[Issue]:
    n1, n3 = sizes.get("LUT_1D_SIZE", 0), sizes.get("LUT_3D_SIZE", 0)
    expected = n1 + n3**3
    if found == expected:
        return []
    if n1 and n3:
        why = f"{n1} for the 1D shaper plus {n3} x {n3} x {n3} for the 3D LUT"
    elif n3:
        why = f"{n3} x {n3} x {n3}"
    else:
        why = "one per point"
    message = f"There should be {expected} colour rows ({why}) but there are {found}."
    real = _cube_root(found - n1) if n3 else None
    if any(c in repeats.found for c in ("malformed-line", "comma-decimals")):
        message += " The unreadable lines were not counted."
    elif real:
        message += (f" That matches a {real}-point LUT, so the LUT_3D_SIZE line may "
                    "simply be wrong.")
    elif found < expected:
        message += " The file may have been cut short while saving or downloading."
    return [Issue("error", "wrong-row-count", message)]


def _input_ranges(sizes, ranges):
    issues: list[Issue] = []
    lo1, hi1, lo3, hi3 = BLACK, WHITE, BLACK, WHITE
    has_domain = any(k in ranges for k in _DOMAINS)
    if has_domain:
        lo = ranges.get("DOMAIN_MIN", BLACK)
        hi = ranges.get("DOMAIN_MAX", WHITE)
        if "LUT_1D_SIZE" in sizes:
            lo1, hi1 = lo, hi
        else:
            lo3, hi3 = lo, hi
        if len(sizes) == 2 or any(k in ranges for k in _RANGES):
            issues.append(Issue(
                "warning", "mixed-dialects",
                "This file mixes Adobe-style DOMAIN lines with Resolve-style "
                "settings. Apps may disagree about what the input range is."))
    if "LUT_1D_INPUT_RANGE" in ranges:
        a, b = ranges["LUT_1D_INPUT_RANGE"]
        lo1, hi1 = (a,) * 3, (b,) * 3
    if "LUT_3D_INPUT_RANGE" in ranges:
        a, b = ranges["LUT_3D_INPUT_RANGE"]
        lo3, hi3 = (a,) * 3, (b,) * 3
    for name, key, lo, hi in (("1D", "LUT_1D_SIZE", lo1, hi1),
                              ("3D", "LUT_3D_SIZE", lo3, hi3)):
        if key in sizes and any(a >= b for a, b in zip(lo, hi)):
            issues.append(Issue(
                "error", "bad-input-range",
                f"The {name} input range is empty or backwards: the minimum must be "
                "smaller than the maximum."))
    return lo1, hi1, lo3, hi3, issues


def _row(rgb: RGB) -> str:
    return " ".join(f"{v:.10f}" for v in rgb)


def format_cube(lut: Lut) -> str:
    """Write a LUT as .cube text."""
    out = [f"# {c}" for c in lut.comments]
    both = lut.table1d is not None and lut.table3d is not None
    if lut.title:
        # Resolve's own rules have no TITLE line, and OpenColorIO refuses one in
        # Resolve-style files, so keep the title as a comment there.
        resolve_style = both or lut.range_style == "input_range"
        out.append(f"# {lut.title}" if resolve_style else f'TITLE "{lut.title}"')
    for name, table in (("1D", lut.table1d), ("3D", lut.table3d)):
        if table is None:
            continue
        out.append(f"LUT_{name}_SIZE {table.size}")
        same = len(set(table.lo)) == 1 and len(set(table.hi)) == 1
        if both or (lut.range_style == "input_range" and same):
            if not same:
                raise LutError(
                    "This LUT has a 1D shaper, a 3D LUT and a different input range "
                    "for each colour. A .cube file cannot store all three together. "
                    "Try --bake.")
            out.append(
                f"LUT_{name}_INPUT_RANGE {table.lo[0]:.10f} {table.hi[0]:.10f}")
        elif (table.lo, table.hi) != (BLACK, WHITE):
            out += [f"DOMAIN_MIN {_row(table.lo)}", f"DOMAIN_MAX {_row(table.hi)}"]
    for table in (lut.table1d, lut.table3d):
        if table is not None:
            out += map(_row, table.rows)
    return "\n".join(out) + "\n"
