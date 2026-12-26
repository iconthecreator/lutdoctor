"""Connects the web page to the lutdoctor package. Runs inside the browser."""

import colorsys
import json
from dataclasses import asdict
from pathlib import Path

from lutdoctor import Lut, LutError, Table3D, __version__, grid, save
from lutdoctor.checks import fix_channel_order
from lutdoctor.cube import format_cube
from lutdoctor.files import inspect

STEPS = 96
SKIN = [(0.27, 0.17, 0.13), (0.44, 0.29, 0.22), (0.62, 0.43, 0.33),
        (0.76, 0.56, 0.45), (0.87, 0.69, 0.58), (0.95, 0.80, 0.71)]


def _hues(saturation, value):
    return [colorsys.hsv_to_rgb(i / STEPS, saturation, value) for i in range(STEPS)]


CHART = {
    "Black to white": [(i / (STEPS - 1),) * 3 for i in range(STEPS)],
    "Skin": SKIN,
    "Soft colours": _hues(0.4, 0.75),
    "Strong colours": _hues(1.0, 1.0),
}


def _bytes(colours):
    return [[round(255 * min(max(v, 0.0), 1.0)) for v in c] for c in colours]


def report(path):
    """Check one file. Returns JSON text for the page."""
    path = Path(path)
    out = {"version": __version__, "kind": "", "chart": [], "issues": []}
    try:
        lut, issues = inspect(path)
    except LutError as e:
        out.update(status="broken", issues=[
            {"level": "error", "code": "unsupported", "message": str(e), "line": None}])
        return json.dumps(out)
    levels = {i.level for i in issues}
    out["status"] = ("broken" if "error" in levels
                     else "warnings" if "warning" in levels else "ok")
    out["issues"] = [asdict(i) for i in issues]
    if lut is not None:
        size = f"{lut.table3d.size}-point " if lut.table3d else ""
        out["kind"] = f"{size}{lut.kind}"
        out["chart"] = [
            {"name": name, "before": _bytes(colours),
             "after": _bytes(map(lut.apply, colours))}
            for name, colours in CHART.items()]
        if any(i.code == "red-blue-swapped" for i in issues):
            # Always a .cube: .3dl cannot hold every LUT, and dark ones would come
            # back too bright because apps guess its bit depth.
            try:
                out["fixed"] = format_cube(fix_channel_order(lut))
            except LutError:
                pass  # very rare; the page simply shows no button
    return json.dumps(out)


def make_example(path):
    """A warm look saved in the wrong order, a mistake real tools make."""
    def look(rgb):
        r, g, b = rgb
        return (min(1.0, r**0.85 * 0.97 + 0.03), g**0.95 * 0.96, b**1.15 * 0.88)

    rows = [look((b, g, r)) for r, g, b in grid(33)]
    save(Lut(table3d=Table3D(33, rows), title="Example"), path, force=True)
