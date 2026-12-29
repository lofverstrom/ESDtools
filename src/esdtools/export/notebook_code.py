"""
notebook_code.py

Export > "Jupyter notebook": the simple script (export/simple_code.py) as a
notebook, one cell per step, each with a short explanation, in the order the
app has them:

    Load         each layer's file read, and the step on the map taken
    Pre-process  each step that is on, a cell each (Averages, Units, Mask,
                 Anomaly ...), with the words the Pre-process page uses
    Plot         the map, then each layer drawn, then the titles

so the code can be learned at the pace the app was. The figure is shown
after the map cell and again after each layer is drawn. No Qt.

The code is the simple script's (the same readers, export_code.layer_parts,
and drawing, simple_code.sections), split into cells and written at the top
level (no functions to call) so each cell can be run and changed on its own.
Each layer's data is kept as layer_1, layer_2 ... for the drawing cells.

The file is a plain nbformat 4 document (JSON), written without nbformat:
https://nbformat.readthedocs.io/en/latest/format_description.html
"""
from __future__ import annotations

import datetime
import json
import os
from typing import Any, Dict, List

from esdtools.core import data_model as dm
from esdtools.core import map_bridge as mb
from esdtools.export import export_code as X
from esdtools.export import simple_code as SC
from esdtools.render import map_render as mr
from esdtools.export.literals import one_line  # noqa: E402

#: The Pre-process page's cards, by key, as the page names them.
CARDS = {"averages": "Averages", "units": "Units", "mask": "Mask", "anomaly": "Anomaly",
         "calendar": "Calendar", "dims": "Dimension units"}

#: What each part of the drawing does, in a sentence.
KIND_WORDS = {
    "map": "A figure with a map: its projection, the view, land and ocean, coastlines "
           "and the other lines, the gridlines and the frame, as on the Plot page's map.",
    "filled": "Shaded with `contourf`: each color fills the values between two levels, "
              "with a colorbar.",
    "gridded": "Grid cells colored with `pcolormesh`: each cell gets the color of its "
               "value, with a colorbar.",
    "contour": "Contour lines with `contour`: a line along each level.",
    "quiver": "Arrows with `quiver`: each arrow points the way the flow goes, its length "
              "the speed.",
    "barbs": "Wind barbs with `barbs`.",
    "streamplot": "Streamlines with `streamplot`: lines that follow the flow.",
    "missing": "Where there is no data, the map is this color (drawn under the data).",
    "outline": "A line along the outer edge of the data.",
    "titles": "The titles above the map.",
    "overlay": "The land or the ocean in one color, over the data (Plot page › Map content).",
    "annotations": "The Overlays tab's markers, text, arrows and lines, placed by longitude "
                   "and latitude.",
    "regions": "The standard regions (the IPCC AR6 reference regions, Iturbide et al. 2020; "
               "or the CMIP7 domains): their outlines and acronyms.",
    "axis_titles": "The axis titles, with `fig.text`, where Plot Studio put them.",
    "legend": "The legend, made from the layers' Legend labels.",
}

_CELL = "#@@cell@@"


def _dedent(lines: List[str]) -> List[str]:
    """Lines written for inside a function, at the top level."""
    return [line[4:] if line.startswith("    ") else line.lstrip() if not line.strip()
            else line for line in lines]


def _trim(lines: List[str]) -> List[str]:
    while lines and not lines[0].strip():
        lines = lines[1:]
    while lines and not lines[-1].strip():
        lines = lines[:-1]
    return lines


def _md(text: str) -> Dict[str, Any]:
    return {"cell_type": "markdown", "metadata": {}, "source": _source(text)}


def _code(lines: List[str]) -> Dict[str, Any]:
    return {"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [],
            "source": _source("\n".join(lines))}


def _source(text: str) -> List[str]:
    rows = text.split("\n")
    return [r + "\n" for r in rows[:-1]] + ([rows[-1]] if rows[-1] else [])


def _layer_md(k: int, spec: dm.LayerSpec, store) -> str:
    info = store.open(spec.path)
    var = info.variables[spec.variable]
    what = f"`{spec.variable}`"
    if spec.plot_type == "vector" and spec.v_variable:
        what += f" and `{spec.v_variable}`"
    about = ", ".join(x for x in (getattr(var, "long_name", "") or "",
                                   var.units or "no units") if x)
    return (f"## Layer {k}: {one_line(spec.name)}\n\n"
            f"**Load**: {what} ({about}) from the file "
            f"`{os.path.basename(str(spec.path))}`. Opening the file reads only its "
            "description; the numbers are read when they are used.")


def _part_md(part: Dict[str, Any], vector: bool) -> str:
    names = "`u`, `v`" if vector else "`z`"
    if part["key"] == "formula":
        made = [line.split("# A formula (Load Data): ", 1)[-1] for line in part["lines"]
                if "# A formula (Load Data): " in line]
        return ("**Formula** (made on the Load page): " + "; ".join(f"`{m}`" for m in made)
                + ". The new variable goes into the dataset `ds`, with its units, and is "
                  "used like the file's own.")
    if part["key"] == "pick":
        return (f"Take the step on the map as an array of numbers ({names}), with the "
                "longitudes `lon` and latitudes `lat` of its points.")
    card = CARDS.get(part.get("card") or "", part.get("card") or "")
    title = part["title"] if part["title"] != card else ""
    head = f"### Pre-process › {card}" + (f": {title}" if title else "")
    return head + ("\n\n" + part["description"] if part.get("description") else "")


def _combine_cells(k: int, spec: dm.LayerSpec, specs, order) -> List[tuple]:
    """A formula of layers: the layers' data as above, worked out."""
    by_uid = {s.uid: s for s in specs}
    refs = X.combine_refs(spec)
    who = ", ".join(f"**{letter}** is {by_uid[uid].name}" for letter, uid in refs.items()
                    if uid in by_uid)
    lines = _dedent(X.combine_lines(spec, specs, order, fetch="layer_{k}"))
    return [("md", f"## Layer {k}: {one_line(spec.name)}\n\n**A formula of layers**: "
                   f"`{spec.combine.get('expr', '')}`, where {who or 'no layer is used'}: "
                   "each layer as it was read and pre-processed above."),
            ("code", lines + [f"layer_{k} = lon, lat, z",
                              "print(z.shape, 'from', np.nanmin(z), 'to', np.nanmax(z))"])]


def cells(state: Dict[str, Any], specs: List[dm.LayerSpec], shown: List[mr.LayerData],
          opts: Dict[str, Any], store: dm.DatasetStore, width_in: float, height_in: float,
          app_version: str = "") -> List[Dict[str, Any]]:
    """The notebook's cells (see the module)."""
    pj, cg = mb.load()
    fig_rec, calls = SC.record(state, shown, opts, width_in, height_in)
    needs: set = set()
    order = X.plan_loaders(shown, specs)
    layer_cells: List[tuple] = []             # ("md", text) or ("code", lines)
    for index, k in order.items():
        spec = specs[index]
        if spec.combine:
            layer_cells += _combine_cells(k, spec, specs, order)
            continue
        vector = spec.plot_type == "vector"
        layer_cells.append(("md", _layer_md(k, spec, store)))
        for part in X.layer_parts(spec, store, needs):
            if part["key"] != "read":
                layer_cells.append(("md", _part_md(part, vector)))
            layer_cells.append(("code", _dedent(part["lines"])))
        names = "lon, lat, u, v" if vector else "lon, lat, z"
        check = "np.hypot(u, v)" if vector else "z"
        layer_cells.append(("md", "Keep the layer's data for drawing below, and check it: "
                                  "the size of the grid and the range of the values"
                                  + (" (the speed)." if vector else ".")))
        layer_cells.append(("code", [
            f"layer_{k} = {names}",
            f"print({check}.shape, 'from', np.nanmin({check}), 'to', np.nanmax({check}))"]))

    for k, suffix, aux in SC.dot_aux_specs(specs, order):
        what = "sizes the dots" if suffix == "size" else "says which dots are shown"
        layer_cells.append(("md", f"**Layer {k}'s {suffix}**: `{aux.variable}` {what}, read "
                                  "as the layer is (raw, in its file's units)."))
        for part in X.layer_parts(aux, store, needs):
            layer_cells.append(("code", _dedent(part["lines"])))
        layer_cells.append(("code", [f"layer_{k}_{suffix} = lon, lat, z"]))

    plot_cells: List[tuple] = []
    for sec in SC.sections(fig_rec, state, calls, order, needs, pj, cg, fetch="layer_{k}",
                           fetch_each=True):
        lines = _trim(_dedent(sec["lines"]))
        if sec["key"] not in ("missing", "outline") and lines and lines[0].startswith("# "):
            lines = lines[1:]                  # (what the heading above says)
        lines = [line.replace("(see draw_outline below)", "(draw_outline: the helper "
                              "functions at the top)") for line in lines]
        # The figure was shown (and let go by pyplot) after an earlier cell:
        # its own colorbar method, not pyplot's (which would start a new one).
        lines = [line.replace("plt.colorbar(", "fig.colorbar(") for line in lines]
        if sec["key"] != "map":
            lines.append("fig   # the figure so far")
        plot_cells.append(("md", f"### {sec['title']}\n\n"
                                 + KIND_WORDS.get(sec["key"], "").strip()))
        plot_cells.append(("code", lines))
    plot_cells += [("md", "### Save it\n\nTake away the `#` to save the figure as a picture "
                          "(or as a .pdf, for print)."),
                   ("code", ["# fig.savefig('figure.png', dpi=300, bbox_inches='tight')"])]

    helpers = X.loader_helpers(needs)
    if any("open_other(" in ln for kind, item in layer_cells if kind == "code" for ln in item):
        helpers += ["", X._readers_source()]  # (a table, GRIB, NumPy ...: its reader)
    if any(r["call"] == "outline" for r in calls):
        helpers += X.outline_helpers()
    body = [line for kind, item in layer_cells + plot_cells if kind == "code" for line in item]
    imports = SC.import_lines(needs, body, SC.cmap_modules(calls))

    # Unused imports and helpers go (script_tidy, as for the scripts): every
    # code cell together, marked where each begins, then split again.
    codes = [imports, _trim(helpers)] + [item for kind, item in layer_cells + plot_cells
                                         if kind == "code"]
    from esdtools.export.script_tidy import pep8_spacing, prune_unused
    joined = "\n".join(f"{_CELL}\n" + "\n".join(c) for c in codes) + "\n"
    tidied = pep8_spacing(prune_unused(joined)).split(_CELL + "\n")[1:]
    tidied = [_trim(t.split("\n")) for t in tidied]
    imports, helpers, rest = tidied[0], tidied[1], iter(tidied[2:])

    now = datetime.datetime.now()
    title = " · ".join(t for t in mr.title_texts(opts)) or "Plot Studio figure"
    out = [_md(
        f"# {title}\n\n"
        f"Exported from Plot Studio {app_version} on {now:%Y-%m-%d %H:%M}. This notebook "
        "reads the data and draws the plot step by step, in the order of the app: "
        "**Load** (read each layer's data), **Pre-process** (each step that is on, a cell "
        "each), then **Plot** (the map, then each layer, then the titles).\n\n"
        "Run the cells from the top, one at a time (Shift+Enter), and change them to see "
        "what happens. The plot is close to Plot Studio's, not an exact copy (for "
        "that: Export › Python script, advanced)."),
        _md("## The tools\n\n"
            "**numpy** works with arrays of numbers, **xarray** reads NetCDF files, "
            "**matplotlib** draws, and **Cartopy** draws maps."),
        _code(imports)]
    if helpers:
        out += [_md("### Helper functions\n\nCopied from Plot Studio, for the steps "
                    "below. Run this cell; there is no need to read it."),
                _code(helpers)]
    out.append(_md("# Load and Pre-process"))
    for kind, item in layer_cells:
        out.append(_md(item) if kind == "md" else _code(next(rest)))
    out.append(_md("# Plot\n\nThe figure is shown after each cell, so you can see what each "
                   "one adds."))
    for kind, item in plot_cells:
        out.append(_md(item) if kind == "md" else _code(next(rest)))
    return out


def notebook(state: Dict[str, Any], specs: List[dm.LayerSpec], shown: List[mr.LayerData],
             opts: Dict[str, Any], store: dm.DatasetStore, width_in: float, height_in: float,
             app_version: str = "") -> str:
    """The notebook as text (.ipynb: JSON)."""
    doc = {
        "cells": cells(state, specs, shown, opts, store, width_in, height_in, app_version),
        "metadata": {
            "kernelspec": {"display_name": "Python 3", "language": "python",
                           "name": "python3"},
            "language_info": {"name": "python"},
        },
        "nbformat": 4,
        "nbformat_minor": 4,
    }
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
