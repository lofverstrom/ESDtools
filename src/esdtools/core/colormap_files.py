"""
colormap_files.py

Reading a colormap saved from Colormap Studio (no Qt), for a layer's
"Load Colormap" button:

* a Colormap Studio project (.json, "Save project"): its colors, name and the
  whole project, so opening Colormap Studio from the layer carries on from it;
* a script Colormap Studio exported (.py, continuous or discrete): the
  `<name>_colors = [...]` list in it;
* a plain list of colors (.txt, .csv, ...): one #RRGGBB per line, or
  separated by commas;
* colors at values (core/color_tables.py): a GMT .cpt, or "value color"
  lines; the values come too ("levels", "levels_how"), as the layer's levels.

read_colormap(path) -> {"name", "colors", "project"} (and, for a project,
"discrete" and "n_levels", as Apply sends them) or raises ColormapFileError.
project_for(name, colors, discrete) -> a Colormap Studio project holding a
colormap that came without one (a script, a list, a .cpt), on the tab that
edits it: Discretize for boxes (32 at most), else Rebalance (the colormap
as an imported one, to move its colors along the bar).
"""
from __future__ import annotations

import ast
import json
import os
import re
from typing import Any, Dict, List

FILE_FILTER = ("Colormaps (*.json *.py *.txt *.csv *.cpt);;Colormap Studio project (*.json);;"
               "Colormap Studio export (*.py);;GMT color palette (*.cpt);;All files (*)")

_HEX = re.compile(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?\b")
_COLORS_LIST = re.compile(r"^\s*([A-Za-z_]\w*)_colors\s*=\s*(\[.*?\])", re.S | re.M)


class ColormapFileError(ValueError):
    pass


def _clean(colors) -> List[str]:
    out = []
    for c in colors or []:
        if isinstance(c, str) and _HEX.fullmatch(c.strip()):
            out.append(c.strip()[:7].upper())
    return out


def _blend(colors: List[str], n: int) -> List[str]:
    """`n` colors blended evenly across `colors` (Colormap Studio's
    interpolate_hex_list: matplotlib's LinearSegmentedColormap.from_list)."""
    from matplotlib.colors import LinearSegmentedColormap, to_hex
    import numpy as np
    cmap = LinearSegmentedColormap.from_list("blend", colors, N=n)
    return [to_hex(c).upper() for c in cmap(np.linspace(0.0, 1.0, n))]


def read_colormap(path: str) -> Dict[str, Any]:
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        raise ColormapFileError(f"Couldn't read the file: {exc}") from exc
    stem = os.path.splitext(os.path.basename(path))[0]
    ext = os.path.splitext(path)[1].lower()

    if ext == ".json" or text.lstrip().startswith("{"):
        try:
            data = json.loads(text)
        except ValueError as exc:
            raise ColormapFileError(f"Not a Colormap Studio project: {exc}") from exc
        if not isinstance(data, dict):
            raise ColormapFileError("Not a Colormap Studio project")
        colors = _clean(data.get("colors"))
        if len(colors) < 2:
            raise ColormapFileError("The project has no colors saved in it (save it again "
                                    "from Colormap Studio)")
        project = data if isinstance(data.get("tabs"), dict) else None
        # What Apply in Colormap Studio sends for this project: the colors
        # blended up to its resolution (the smooth ramp), and its boxes,
        # picked as the Studio picks them (see render/fields.studio_boxes).
        try:
            res = max(2, int(data.get("resolution") or 256))
        except (TypeError, ValueError):
            res = 256
        out = {"name": str(data.get("name") or stem), "colors": _blend(colors, res),
               "project": project}
        try:
            n = int(data.get("n_levels") or 0)
        except (TypeError, ValueError):
            n = 0
        if n >= 2:
            last = len(colors) - 1
            out["discrete"] = [colors[round(i * last / (n - 1))] for i in range(n)]
            out["n_levels"] = n
        return out

    if ext == ".py" or "_colors" in text:
        m = _COLORS_LIST.search(text)
        if m:
            try:
                colors = _clean(ast.literal_eval(m.group(2)))
            except (ValueError, SyntaxError):
                colors = _clean(_HEX.findall(m.group(2)))
            if len(colors) >= 2:
                return {"name": m.group(1), "colors": colors, "project": None}
        if ext == ".py":
            raise ColormapFileError("No list of colors (name_colors = [...]) in this script")

    # Colors at values: a GMT .cpt, or "value color" lines (core/color_tables.py).
    # The values come too, as the layer's levels.
    if ext == ".cpt" or _looks_like_table(text):
        from esdtools.core import color_tables as CT
        try:
            table = CT.parse_table(text)
        except CT.ColorTableError as exc:
            if ext == ".cpt":
                raise ColormapFileError(f"Not a color table: {exc}") from exc
            table = None
        if table is not None:
            out = {"name": stem, "colors": CT.sample(table, 256), "project": None,
                   "levels": list(table.values),
                   "levels_how": "by band" if table.banded else "by value"}
            if table.banded:
                out["discrete"] = list(table.colors)
                out["n_levels"] = len(table.colors)
            return out

    colors = _clean(_HEX.findall(text))
    if len(colors) < 2:
        raise ColormapFileError("Found fewer than two colors (#RRGGBB) in the file")
    return {"name": stem, "colors": colors, "project": None}


def _looks_like_table(text: str) -> bool:
    """Every line that isn't a comment starts with a number (a value)."""
    lines = [ln.split("#")[0].strip() for ln in (text or "").splitlines()]
    lines = [ln for ln in lines if ln and ln[0] not in "BFN" and "=" not in ln]
    return len(lines) >= 2 and all(re.match(r"^[+-]?(?:\d|\.\d)", ln) for ln in lines)


#: The most boxes Colormap Studio's Discretize tab holds (mode_common.BOXES_MAX).
BOXES_MAX = 32
#: How Colormap Studio names an imported colormap (cmap_utils.IMPORTED_PREFIX)
#: and its "All colormaps" category.
IMPORTED_PREFIX = "Imported: "
ALL_CATEGORY = "All colormaps"


def project_for(name: str, colors: List[str], discrete=None) -> Dict[str, Any]:
    """A Colormap Studio project with this colormap on the tab that edits it
    (see the module), so Open colormap studio from the layer shows it there.
    Opened by the Studio as a saved project is (Open)."""
    name = str(name or "loaded")
    colors = _clean(colors)
    boxes = _clean(discrete) if discrete else []
    project: Dict[str, Any] = {"format": "colormap-studio", "version": 4, "name": name,
                               "colors": list(boxes or colors)}
    if 2 <= len(boxes) <= BOXES_MAX or (not boxes and 2 <= len(colors) <= BOXES_MAX):
        project.update(tab="discretize", tabs={"discretize": {"colors": list(boxes or colors)}})
    else:
        label = IMPORTED_PREFIX + name
        project.update(tab="rebalance", imported={label: list(colors)},
                       tabs={"rebalance": {"cmap_name": label, "source_key": "studio",
                                           "category": ALL_CATEGORY, "reversed": False,
                                           "anchors": []}})
    return project
