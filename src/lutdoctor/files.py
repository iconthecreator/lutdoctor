"""Opening and saving LUT files safely."""

from __future__ import annotations

import os
from pathlib import Path

from .checks import check_channel_order, fix_channel_order, run_checks
from .cube import fix_comma_decimals, format_cube, parse_cube
from .model import Issue, Lut, LutError
from .threedl import format_3dl, parse_3dl

FORMATS = {".cube": (parse_cube, format_cube), ".3dl": (parse_3dl, format_3dl)}


def _format_for(path: Path):
    try:
        return FORMATS[path.suffix.lower()]
    except KeyError:
        raise LutError(
            f"{path.name}: this file type is not supported. Use one of: "
            f"{', '.join(FORMATS)}.") from None


def _read_text(path: Path) -> str | None:
    try:
        data = path.read_bytes()
    except OSError as e:
        raise LutError(f"Could not open {path}: {e.strerror or e}.") from None
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    if b"\0" in data:
        return None
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:  # accented titles from older Windows tools
        return data.decode("cp1252", "replace")


def read(path: str | Path) -> tuple[Lut | None, list[Issue]]:
    """Parse a file. Returns the LUT (None if broken) and the parsing issues."""
    path = Path(path)
    parse, _ = _format_for(path)
    text = _read_text(path)
    if text is None:
        return None, [Issue("error", "not-a-lut",
                            "This is not a text file, so it cannot be a LUT of this "
                            "type. It may be damaged or renamed.")]
    if not text.strip():
        return None, [Issue("error", "empty-file", "The file is empty.")]
    if text.lstrip()[:1] == "<":
        return None, [Issue("error", "not-a-lut",
                            "This looks like a web page or XML, not a LUT. If you "
                            "downloaded it, the download probably failed.")]
    return parse(text)


def inspect(path: str | Path) -> tuple[Lut | None, list[Issue]]:
    """Read a file and run every check. Returns the LUT and all issues."""
    lut, issues = read(path)
    if lut is not None:
        issues = issues + run_checks(lut)
    order = {"error": 0, "warning": 1, "info": 2}
    return lut, sorted(issues, key=lambda i: order[i.level])


def check(path: str | Path) -> list[Issue]:
    """Run every check on a file. An empty list means no problems at all."""
    return inspect(path)[1]


def load(path: str | Path) -> Lut:
    """Load a LUT, or raise LutError explaining what is wrong with it."""
    lut, issues = read(path)
    if lut is None:
        errors = [i.message for i in issues if i.level == "error"]
        raise LutError(f"{Path(path).name} is broken: {' '.join(errors)}")
    return lut


def save(lut: Lut, path: str | Path, force: bool = False) -> None:
    """Write a LUT. Refuses to replace an existing file unless force is set."""
    path = Path(path)
    _, write = _format_for(path)
    write_text(write(lut), path, force)


def check_target(source: Path, target: Path, force: bool) -> None:
    """Refuse to replace the original, ever, or another file without force."""
    if not target.exists():
        return
    if source.exists() and target.samefile(source):
        raise LutError("The output is the same file as the input. Choose another "
                       "name; lutdoctor never overwrites the original.")
    if not force:
        raise LutError(f"{target} already exists. Choose another name, or add "
                       "--force to replace it.")


def write_text(text: str, path: Path, force: bool) -> None:
    exists = LutError(
        f"{path} already exists. Choose another name, or add --force to replace it.")
    if path.exists() and not force:
        raise exists
    # Write beside the target first, so a failure never leaves half a LUT.
    temp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    try:
        with open(temp, "x", encoding="utf-8", newline="\n") as f:
            f.write(text)
        if force:
            os.replace(temp, path)
        else:
            try:
                os.link(temp, path)  # fails if the file appeared meanwhile
            except FileExistsError:
                raise exists from None
            except OSError:  # some drives cannot make links
                if path.exists():
                    raise exists from None
                os.replace(temp, path)
    except OSError as e:
        raise LutError(f"Could not write {path}: {e.strerror or e}.") from None
    finally:
        temp.unlink(missing_ok=True)


def swap_red_blue(source: str | Path, target: str | Path,
                  force: bool = False) -> bool:
    """Save a copy of a 3D LUT with red and blue swapped back.

    Returns whether the LUT looked swapped in the first place. It is saved either way.
    """
    source, target = Path(source), Path(target)
    _format_for(target)
    check_target(source, target, force)
    lut = load(source)
    if not lut.table3d:
        raise LutError(f"{source.name} has no 3D table, and a 1D LUT has no red/blue "
                       "order to swap.")
    looked_swapped = bool(check_channel_order(lut))
    save(fix_channel_order(lut), target, force)
    return looked_swapped


def fix_commas(source: str | Path, target: str | Path,
               force: bool = False) -> tuple[int, list[Issue]]:
    """Copy a .cube file, changing commas used as decimal points.

    Returns how many lines changed and any errors that are still there. If no line
    needed changing, nothing is saved.
    """
    source, target = Path(source), Path(target)
    for path in (source, target):
        if path.suffix.lower() != ".cube":
            raise LutError(f"{path.name}: fix only works on .cube files.")
    check_target(source, target, force)
    text = _read_text(source)
    if text is None:
        raise LutError(f"{source.name} is not a text file, so it cannot be fixed.")
    fixed, count = fix_comma_decimals(text)
    errors = [i for i in parse_cube(fixed)[1] if i.level == "error"]
    if count:
        write_text(fixed, target, force)
    return count, errors
