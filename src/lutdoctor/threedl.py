"""Read and write .3dl files (Autodesk Flame / Lustre).

Rules, as documented by Autodesk and implemented by OpenColorIO:

* whole numbers only, no input range and no title;
* one line of more than three numbers is the "shaper": the input positions,
  normally evenly spaced;
* every line of three numbers is a colour row, with BLUE changing fastest
  (the opposite of .cube);
* Lustre files add a "Mesh <input bits> <output bits>" line. Without it the
  reader has to guess the bit depth from the largest number in the file.
"""

from __future__ import annotations

from .cube import _cube_root, _Repeats, _shorten
from .model import Issue, Lut, Table1D, Table3D

SHAPER_BITS = 10
OUTPUT_BITS = 12
_WORDS = ("3DMESH", "MESH", "GAMMA")


def guess_bits(largest: int) -> int:
    """The usual guess: a file may use anything from half to double the range."""
    for bits in (8, 10, 12):
        if largest < 2 ** (bits + 1):
            return bits
    return 16


def _swap_order(rows: list, size: int) -> list:
    """Turn blue-fastest rows into red-fastest ones, or back again."""
    n = size
    return [rows[b + n * (g + n * r)]
            for b in range(n) for g in range(n) for r in range(n)]


def parse_3dl(text: str) -> tuple[Lut | None, list[Issue]]:
    """Read .3dl text. Returns the LUT (None if unusable) and any issues."""
    issues: list[Issue] = []
    repeats = _Repeats()
    shaper: list[int] = []
    rows: list[tuple[int, int, int]] = []
    comments: list[str] = []
    bits = None

    for number, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#"):
            comments.append(line[1:].strip())
            continue
        parts = line.split()
        word = parts[0].upper()
        if word in _WORDS or word.startswith("LUT"):
            if word == "MESH":
                try:
                    bits = int(parts[2])
                    if not 8 <= bits <= 16:
                        raise ValueError
                except (IndexError, ValueError):
                    bits = None
                    issues.append(Issue(
                        "error", "bad-size", f'"{_shorten(line)}" should be Mesh '
                        "followed by the input and output bit depths, e.g. "
                        "Mesh 5 12.", number))
            continue
        try:
            values = [int(p) for p in parts]
        except ValueError:
            repeats.add(
                "malformed-line",
                f'"{_shorten(line)}" is not valid here. A .3dl file holds whole '
                "numbers only.", number)
            continue
        if min(values) < 0:
            repeats.add("malformed-line", f'"{_shorten(line)}" has a negative number, '
                        "which .3dl does not allow.", number)
        elif len(values) == 3:
            rows.append((values[0], values[1], values[2]))
        elif len(values) > 3 and not shaper:
            shaper = values
        else:
            repeats.add("malformed-line", f'"{_shorten(line)}" has {len(values)} '
                        "numbers. Each colour row needs exactly three.", number)

    issues += repeats.issues()
    size = _cube_root(len(rows))
    if size is None:
        issues.append(Issue(
            "error", "wrong-row-count",
            f"There are {len(rows)} colour rows, which does not make a complete cube "
            "(17-point needs 4913, 33-point needs 35937). The file may be cut short."))
    largest = max((max(r) for r in rows), default=0)
    if rows and largest < 128:
        issues.append(Issue(
            "error", "bad-values", f"The largest number is only {largest}. That is too "
            "small for a .3dl file, so this is probably another format renamed."))
    if any(i.level == "error" for i in issues) or size is None:
        return None, issues

    if bits is None:
        bits = guess_bits(largest)
        issues.append(Issue(
            "info", "guessed-bit-depth",
            f"The file does not state its bit depth. {bits}-bit was assumed because "
            f"the largest number is {largest}."))
    scale = 2**bits - 1
    table1d = None
    if shaper:
        top = 2 ** guess_bits(max(shaper)) - 1
        step = top / (len(shaper) - 1)
        # Allow small rounding differences, as OpenColorIO does.
        if any(abs(v - i * step) >= 2 for i, v in enumerate(shaper)):
            table1d = Table1D([(v / top,) * 3 for v in shaper])
            issues.append(Issue(
                "warning", "uneven-shaper",
                "The first line of numbers is not evenly spaced. Apps disagree about "
                "what that means, so this LUT may look different from app to app."))
    return Lut(
        table1d=table1d,
        table3d=Table3D(size, _swap_order(
            [(r / scale, g / scale, b / scale) for r, g, b in rows], size)),
        comments=comments,
    ), issues


def format_3dl(lut: Lut) -> str:
    """Write a plain 0-1 3D LUT as .3dl text (10-bit positions, 12-bit values)."""
    cube = lut.table3d
    if cube is None or lut.table1d is not None:
        raise ValueError("bake the LUT to a plain 3D LUT first")
    n, top, scale = cube.size, 2**SHAPER_BITS - 1, 2**OUTPUT_BITS - 1
    out = [f"# {c}" for c in lut.comments + [lut.title] * bool(lut.title)]
    out.append(" ".join(str(round(i * top / (n - 1))) for i in range(n)))
    for row in _swap_order(cube.rows, n):
        out.append(" ".join(str(round(min(max(v, 0.0), 1.0) * scale)) for v in row))
    return "\n".join(out) + "\n"
