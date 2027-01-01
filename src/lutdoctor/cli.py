"""The `lutdoctor` command."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import asdict
from pathlib import Path

from . import __version__
from .convert import convert
from .files import FORMATS, check, fix_commas, swap_red_blue
from .model import LutError

OK, PROBLEMS, COULD_NOT_RUN = 0, 1, 2

EXIT_CODES = """exit codes:
  0  no errors (warnings are allowed unless you use --strict)
  1  at least one LUT is broken
  2  the command could not run, for example the file does not exist"""


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="lutdoctor", description="Check and convert LUT files (.cube and .3dl).")
    parser.add_argument("--version", action="version", version=__version__)
    commands = parser.add_subparsers(dest="command", required=True)

    c = commands.add_parser(
        "check", help="look for problems in LUT files", epilog=EXIT_CODES,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    c.add_argument("paths", nargs="+", metavar="FILE",
                   help="LUT files, or folders to search for them")
    c.add_argument("--json", action="store_true", help="print results as JSON")
    c.add_argument("--problems-only", action="store_true",
                   help="show only files with warnings or errors")
    c.add_argument("--strict", action="store_true",
                   help="treat warnings as failures too")

    v = commands.add_parser(
        "convert", help="resize a LUT or change its format",
        description="Resize a LUT or change its format. The new format comes from the "
        "output file's extension. The input file is never changed.")
    v.add_argument("input", help="the LUT to read")
    v.add_argument("output", help="the file to create, ending in .cube or .3dl")
    v.add_argument("--size", type=int, metavar="N",
                   help="new 3D size, for example 33")
    v.add_argument("--bake", action="store_true",
                   help="combine a 1D shaper and 3D LUT into one plain 3D LUT")
    v.add_argument("--force", action="store_true",
                   help="replace the output file if it already exists")

    f = commands.add_parser(
        "fix", help="repair commas used as decimal points in a .cube file",
        description="Write a copy of a .cube file with 0,5 changed to 0.5 in colour "
        "rows and input range lines. Titles and comments are left alone. The input "
        "file is never changed.",
        epilog="The exit code is 1 if the LUT still has other faults.")
    f.add_argument("input", help="the .cube file to read")
    f.add_argument("output", help="the corrected .cube file to create")
    f.add_argument("--swap-red-blue", action="store_true",
                   help="instead, swap red and blue back in a 3D LUT (.cube or .3dl); "
                   "only use it when they really are swapped, as a few looks swap "
                   "them on purpose")
    f.add_argument("--force", action="store_true",
                   help="replace the output file if it already exists")
    return parser


def _find_files(paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for text in paths:
        path = Path(text)
        if path.is_dir():
            found = sorted(p for p in path.rglob("*")
                           if p.suffix.lower() in FORMATS and p.is_file())
            if not found:
                raise LutError(f"No .cube or .3dl files found in {path}.")
            files += found
        else:
            files.append(path)
    return files


def _check(args: argparse.Namespace) -> int:
    results = []
    counts = Counter()
    unreadable = False
    for path in _find_files(args.paths):
        try:
            issues = check(path)
        except LutError as e:
            unreadable = True
            print(f"lutdoctor: {e}", file=sys.stderr)
            continue
        levels = {i.level for i in issues}
        status = ("broken" if "error" in levels
                  else "warnings" if "warning" in levels else "ok")
        counts[status] += 1
        if args.problems_only and status == "ok":
            continue
        if args.json:
            results.append({"file": str(path), "status": status,
                            "issues": [asdict(i) for i in issues]})
        else:
            heading = {"broken": "BROKEN", "warnings": "WORKS, BUT CHECK THIS",
                       "ok": "OK"}[status]
            print(f"{path}: {heading}")
            for i in issues:
                where = f"line {i.line}: " if i.line else ""
                print(f"  {i.level}: {where}{i.message}")
    total = counts.total()
    if args.json:
        print(json.dumps(results, indent=2))
    elif total > 1:
        if not args.problems_only or counts["ok"] < total:
            print()
        print(f"{total} files: {counts['ok']} ok, {counts['warnings']} with "
              f"warnings, {counts['broken']} broken.")
    if unreadable:
        return COULD_NOT_RUN
    bad = ("broken", "warnings") if args.strict else ("broken",)
    return PROBLEMS if any(counts[status] for status in bad) else OK


def _convert(args: argparse.Namespace) -> int:
    result = convert(args.input, args.output, size=args.size,
                     bake_shaper=args.bake, force=args.force)
    lut = result.lut
    size = f"{lut.table3d.size}-point " if lut.table3d else ""
    print(f"Saved {args.output} ({size}{lut.kind} LUT).")
    for note in result.notes:
        print(f"  {note}")
    worst = result.difference.largest
    print(f"  Largest colour difference from the original: {worst:.5f} on a 0-1 scale "
          f"({worst * 1023:.1f} steps out of 1023 in 10-bit video).")
    if worst > 0.02:
        print("  WARNING: that may be visible. Compare the two on real footage, or "
              "use a bigger --size.")
    return OK


def _swap_red_blue(args: argparse.Namespace) -> int:
    if not swap_red_blue(args.input, args.output, force=args.force):
        print("WARNING: this LUT did not look swapped, so the copy may now be wrong. "
              "Keep your original.")
    print(f"Saved {args.output} with red and blue swapped.")
    return OK


def _fix(args: argparse.Namespace) -> int:
    if args.swap_red_blue:
        return _swap_red_blue(args)
    count, errors = fix_commas(args.input, args.output, force=args.force)
    if count:
        print(f"Saved {args.output}: fixed {count} line{'s' * (count != 1)}.")
    else:
        print(f"{args.input} has no commas used as decimal points, so nothing was "
              "saved.")
    if errors:
        print("The LUT still has problems this command cannot fix:")
        for i in errors:
            print(f"  {f'line {i.line}: ' if i.line else ''}{i.message}")
    return PROBLEMS if errors else OK


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        run = {"check": _check, "convert": _convert, "fix": _fix}[args.command]
        return run(args)
    except LutError as e:
        print(f"lutdoctor: {e}", file=sys.stderr)
        return COULD_NOT_RUN


if __name__ == "__main__":
    raise SystemExit(main())
