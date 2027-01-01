# lutdoctor

Find out what is wrong with a LUT, in plain English, and convert it safely.

For video editors and colourists who work with `.cube` and `.3dl` files.

```
$ lutdoctor check my-look.cube
my-look.cube: BROKEN
  error: There should be 274625 colour rows (65 x 65 x 65) but there are 4998.
         The file may have been cut short while saving or downloading.
```

## Use it in your browser

**[Open the LUT checker](https://iconthecreator.github.io/lutdoctor/)** and drop in a
file. There is nothing to install, and your LUT never leaves your computer.

To convert LUTs, fix commas or check whole folders, install the command-line version
below.

## Install

You need [Python](https://www.python.org/downloads/) 3.10 or newer. Nothing else is
required. Open a terminal and run:

```bash
python3 -m pip install https://github.com/iconthecreator/lutdoctor/archive/refs/heads/main.zip
```

On Windows, use `py` in place of `python3`. If your system refuses with
"externally-managed-environment", install [pipx](https://pipx.pypa.io) and run
`pipx install` with the same address instead. (lutdoctor is not on PyPI yet.)

## Check a LUT

```bash
lutdoctor check my-look.cube
```

Check a whole folder of LUTs, including the folders inside it:

```bash
lutdoctor check "My LUT Pack"
```

Add `--problems-only` to show only files with warnings or errors in text or JSON
(`--json`). The text summary still counts every file.

It reports three kinds of message:

| | Meaning | Examples |
|---|---|---|
| **error** | The file is broken | wrong number of rows, missing size, NaN, unreadable lines, commas as decimal points |
| **warning** | It loads, but look at it | values outside 0-1, unusual input range, sudden jumps, banding risk, damaged points, red and blue swapped |
| **info** | Good to know | shaper and 3D LUT in one file, inverted look |

A warning is not always a fault. Some looks do these things on purpose.

## Convert a LUT

Make a 65-point LUT into a 33-point one (for a camera or monitor, for example):

```bash
lutdoctor convert big.cube small.cube --size 33
```

Change format. The ending of the new file name decides the type:

```bash
lutdoctor convert my-look.cube my-look.3dl
```

Some apps refuse LUTs that hold a 1D "shaper" and a 3D LUT together. Combine them:

```bash
lutdoctor convert from-resolve.cube plain.cube --bake
```

After each conversion lutdoctor reads its own file back and tells you the largest
colour difference from the original. Your original is never changed, and an existing
file is only replaced if you add `--force`.

## Repair a LUT

Some tools write `0,5` instead of `0.5`, which most apps cannot read. Save a corrected copy:

```bash
lutdoctor fix broken.cube fixed.cube
```

If `check` says red and blue are swapped, save a copy with them swapped back:

```bash
lutdoctor fix swapped.cube fixed.cube --swap-red-blue
```

It only happens when you ask, because a few looks swap red and blue on purpose. It warns
if the LUT did not look swapped, and 1D LUTs are refused (they have no order to swap).
The [web page](https://iconthecreator.github.io/lutdoctor/) does the same.

## Use it in scripts

`lutdoctor check --json` prints results a program can read. Add `--strict` to fail on
warnings as well.

| Exit code | Meaning |
|---|---|
| 0 | no errors |
| 1 | at least one LUT is broken (or has warnings, with `--strict`) |
| 2 | the command could not run, for example the file is missing |

Or from Python:

```python
import lutdoctor

for issue in lutdoctor.check("my-look.cube"):
    print(issue.level, issue.code, issue.message)

lut = lutdoctor.load("my-look.cube")
print(lut.apply((0.5, 0.5, 0.5)))              # what mid-grey becomes
lutdoctor.save(lutdoctor.resize(lut, 33), "small.cube")
```

## Good to know

- `.3dl` stores 12-bit whole numbers from 0 to 1 only. HDR or "outside 0-1" values
  are lost, and lutdoctor warns you when that happens.
- `.3dl` files do not say how bright their maximum is, so apps guess. lutdoctor
  refuses to make a `.3dl` so dark that the guess would be wrong.
- Turning a steep 1D curve (such as a log or gamma curve) into a 3D LUT loses detail
  in the shadows. Watch the reported difference, and use a bigger `--size`.
- lutdoctor cannot tell you whether a look is *nice*, or whether it was made for your
  camera. Always try a LUT on real footage.

## Other tools

lutdoctor is deliberately small. For more, see
[OpenColorIO](https://opencolorio.org) (the film industry standard; its
`ociochecklut` and `ociobakelut` commands handle many more formats) and
[colour-science](https://www.colour-science.org) (a large colour library for Python).

## Help out

Found a LUT that gives a confusing answer, or want to tell us how one loaded in your
app? [Open an issue](https://github.com/iconthecreator/lutdoctor/issues/new/choose). New to open source?
[CONTRIBUTING.md](CONTRIBUTING.md) walks you through a first change step by step.

[MIT licence](LICENSE).
