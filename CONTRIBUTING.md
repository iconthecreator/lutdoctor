# Contributing

Thank you for helping. You do not need to be an expert programmer.

## Ways to help without code

- **Report a confusing or wrong message.** Say what you expected instead.
- **Report a LUT that lutdoctor gets wrong.** Say which app made it and paste the first
  15 lines. Please do not upload LUTs you bought: their licence usually forbids it.
- **Tell us whether a converted LUT loads in your app**, with the app's name and version.

## Set up

```bash
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
python -m pip install -e ".[test]"
python -m pytest
```

All tests should pass before you start.

## Where things are

| File | What it does |
|---|---|
| `src/lutdoctor/checks.py` | the "does this look wrong?" checks |
| `src/lutdoctor/cube.py`, `threedl.py` | reading and writing each format |
| `src/lutdoctor/convert.py` | resizing and converting |
| `src/lutdoctor/model.py` | the LUT itself and colour lookups |
| `src/lutdoctor/cli.py` | the command you type |
| `index.html`, `web/` | the web page, which runs the same Python code in the browser |
| `tests/` | one test file for each area |

## Try the web page

```bash
python -m http.server 8000
```

Then open <http://localhost:8000>. If you add a new file to `src/lutdoctor`, add its name
to `MODULES` in `web/worker.js` too. A test reminds you.

## Add a check (a good first change)

1. In `checks.py`, write a function that takes a `Lut` and returns a list of `Issue`s.
   `check_size` is a short one to copy.
2. Add its name to `CHECKS` at the bottom of the file.
3. In `tests/test_checks.py`, add a LUT with the problem to `test_suspicious_luts`.
4. Run `python -m pytest`. `test_good_luts_have_no_issues` makes sure good LUTs stay
   quiet. If you can, also run your check on the LUTs that came with your editing app.

## Ideas that need an owner

- Read and write another format, such as `.csp`, `.spi3d` or Hald images. Each format is
  one file with a `parse_` and a `format_` function, added to `FORMATS` in `files.py`.
- `--style adobe|resolve`, to choose how a `.cube` file writes its input range.
- More repairs for the `fix` command, which only handles commas today. Swapping red and
  blue back works on the web page but not yet on the command line.
- Resize and convert on the web page, not only in the command line.
- Messages in other languages.

## Rules

- Never commit someone else's LUT. Tests make their own from maths (`tests/helpers.py`).
- Write messages for an editor, not a programmer: say what is wrong and what to do.
- Do not add dependencies without discussing it first. Easy installing matters here.
- For format rules, link to documentation or a real sample in your pull request.
- Keep each pull request to one change. Draft and unfinished ones are welcome.

Be kind and patient with each other.
