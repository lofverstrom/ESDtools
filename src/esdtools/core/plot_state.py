"""
plot_state.py

Saving and opening a whole plot (a ".pstudio" file): the layers with their
data, timesteps, pre-processing and styles, the map (Projection Studio's view
state) and the figure options (titles, axis titles, fills, detail). No Qt.

It is plain JSON, so it can be read, edited, diffed or kept with a paper's
scripts. Data files are stored by their full path and by their path relative
to the .pstudio file, so a folder of data plus its .pstudio can be moved (or sent
to someone) as a whole.
"""
from __future__ import annotations

import base64
import datetime
import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from esdtools.core import data_model as dm

#: The name of the plot-state block in an exported script (export_code writes it).
STATE_NAME = "ESDTOOLS_STATE"


# ---------------------------------------------------------------------------
# Plots saved inside exported Python scripts
# ---------------------------------------------------------------------------
def state_from_script(text: str) -> Optional[Dict[str, Any]]:
    """The plot state embedded in an exported script, or None."""
    m = re.search(STATE_NAME + r'\s*=\s*r"""(.*?)"""', text, re.S)
    if m:
        return json.loads(m.group(1))
    m = re.search(STATE_NAME + r'_B64\s*=\s*"([A-Za-z0-9+/=\s]*)"', text, re.S)
    if m:
        return json.loads(base64.b64decode("".join(m.group(1).split())).decode("utf-8"))
    return None


def _compact_json(doc: Dict[str, Any]) -> str:
    """JSON with one line per top-level key: a few long lines rather than
    hundreds of short ones (the settings are for Load…, not for reading)."""
    if not isinstance(doc, dict) or not doc:
        return json.dumps(doc, default=str, ensure_ascii=False)
    items = [f"{json.dumps(str(k))}: {json.dumps(v, default=str, ensure_ascii=False)}"
             for k, v in doc.items()]
    return "{\n " + ",\n ".join(items) + "\n}"


def state_block(doc: Dict[str, Any]) -> List[str]:
    """The lines that carry a plot state in an exported script (at its end)."""
    text = _compact_json(doc)
    if '"""' in text or text.endswith("\\"):
        b64 = base64.b64encode(text.encode("utf-8")).decode("ascii")
        chunks = [b64[i:i + 76] for i in range(0, len(b64), 76)]
        return [f"{STATE_NAME}_B64 = (" + "\n    ".join(f'"{c}"' for c in chunks) + ")"]
    return [f'{STATE_NAME} = r"""{text}"""']

FORMAT = "ESD tools plot"
VERSION = 1
EXTENSION = "pstudio"
#: Plot files it opens.
EXTENSIONS = ("pstudio",)


def is_plot_file(path: str) -> bool:
    """A saved plot (.pstudio), by its name."""
    return str(path).lower().endswith(tuple("." + e for e in EXTENSIONS))


def is_plot_script(path: str) -> bool:
    """An advanced script exported from Plot Studio: a .py carrying the plot
    (its state block), which opens like a saved plot."""
    if not str(path).lower().endswith(".py") or not os.path.isfile(path):
        return False
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return state_from_script(fh.read()) is not None
    except (OSError, ValueError):
        return False


def opens_as_plot(path: str) -> bool:
    """What `main.py PATH`, a drop on the window and Load open as a plot: a
    saved plot, or any Python script or notebook (one exported by ESD tools
    carries its plot; any other is read for the plot it makes, never run:
    core/script_import.py)."""
    return is_plot_file(path) or str(path).lower().endswith((".py", ".ipynb"))
#: The kinds of plot file, for the Plot file menu: key -> (menu words, filter, extension).
KINDS = {
    # The simple script as a notebook, a cell per step (export/notebook_code.py).
    "ipynb": ("Jupyter notebook (.ipynb)", "Jupyter notebook (*.ipynb)", "ipynb"),
    # Short and plain, for learning (export/simple_code.py): close to the plot.
    "py_simple": ("Python script, simple (.py)", "Python script (*.py)", "py"),
    # A faithful copy, which Load… can open again (export/export_code.py).
    "py": ("Python script, advanced (.py)", "Python script (*.py)", "py"),
    # The same plot as a few calls to ESD tools itself (export/esd_code.py).
    "py_esd": ("Python script, using ESD tools (.py)", "Python script (*.py)", "py"),
    "ipynb_esd": ("Jupyter notebook, using ESD tools (.ipynb)", "Jupyter notebook (*.ipynb)",
                  "ipynb"),
    "pstudio": ("Plot Studio plot (.pstudio)", "Plot Studio plot (*.pstudio)", "pstudio"),
}


def menu_groups():
    """The Export menu's kinds, in groups with a divider between: the plot
    file; then the Python scripts and the Jupyter notebooks (each simple, then
    using ESD tools). The advanced script ("py") only with
    PLOTSTUDIO_ADVANCED_SCRIPT=1 (set aside for 1.0.0: core/features.py)."""
    from esdtools.core import features
    scripts = ["py_simple", "py_esd", "ipynb", "ipynb_esd"]
    if features.advanced_script_enabled():
        scripts.insert(1, "py")
    return (("pstudio",), tuple(scripts))


#: What each kind is, for the Export menu's tooltips.
KIND_TIPS = {
    "pstudio": "The plot's settings, to open again in Plot Studio",
    "py_simple": "A short, plain Python script that draws the plot step by step, for "
                 "learning: close to the plot, not an exact copy (it can't be opened "
                 "again in Plot Studio)",
    "ipynb": "The simple script as a Jupyter notebook: a cell for each step (reading "
             "each layer, each Pre-process step, the map, each layer drawn), each with a "
             "short explanation, to run one at a time",
    "py": "A Python script that draws an exact copy of the plot; it carries the "
          "plot's settings at its end, so Load… can open it again",
    "py_esd": "A short Python script that draws the exact plot by calling ESD tools "
              "(import esdtools as ESD: the map, each layer, the figure, each with only "
              "what differs from the defaults). It needs ESD tools to run; Load… can open "
              "it again",
    "ipynb_esd": "The script using ESD tools as a Jupyter notebook: a cell for the map, "
                 "one for each layer, one for the figure",
}
PLOT_FILTER = "Plot Studio plot (*.pstudio)"
OPEN_PLOT_FILTER = PLOT_FILTER
SCRIPT_FILTER = "Python script (*.py)"
#: Opening: either kind.
FILE_FILTER = ("Plot Studio plots and scripts (*.pstudio *.py *.ipynb);;"
               f"{OPEN_PLOT_FILTER};;Python scripts and notebooks (*.py *.ipynb);;"
               "JSON (*.json);;All files (*)")


class StateError(Exception):
    """The file isn't a Plot Studio plot (the message says why)."""


def _relative(path: str, base_dir: str) -> str:
    if not path or "://" in path:
        return ""
    try:
        return os.path.relpath(path, base_dir)
    except ValueError:                        # another drive on Windows
        return ""


def make(layers: List[dm.LayerSpec], map_state: Dict[str, Any], figure: Dict[str, Any],
         path: str, app_version: str = "",
         tools: Optional[Dict[str, Any]] = None, private: bool = False) -> Dict[str, Any]:
    """The document to write to `path`. `tools` is what registered tools keep
    with a plot, by tool (see tools/registry.py: save / restore). `private`
    (Settings › Paths in saved files: Private): the data's paths in the home
    folder kept as "~/..." (the user's name and the folders above it not
    written; core/private_paths.py), beside the path relative to the plot."""
    from esdtools.core import private_paths as PP
    base = os.path.dirname(os.path.abspath(path))
    out_layers = []
    for spec in layers:
        d = spec.to_dict()
        d["rel_path"] = _relative(spec.path, base)
        if private:
            d["path"] = PP.stored(spec.path, base)
        mask_file = (spec.processing or {}).get("mask_file")
        if mask_file:
            d["rel_mask_file"] = _relative(mask_file, base)
            if private and isinstance(d.get("processing"), dict):
                d["processing"] = dict(d["processing"],
                                       mask_file=PP.stored(mask_file, base))
        out_layers.append(d)
    return {
        "format": FORMAT,
        "version": VERSION,
        "app_version": app_version,
        "saved": datetime.datetime.now().isoformat(timespec="seconds"),
        "layers": out_layers,
        "map": map_state,
        "figure": figure,
        **({"tools": tools} if tools else {}),
    }


def write(path: str, doc: Dict[str, Any]) -> None:
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, indent=2, default=_jsonable)
    os.replace(tmp, path)                     # never leave a half-written file behind


def _jsonable(value):
    try:
        import numpy as np
        if isinstance(value, np.generic):
            return value.item()
        if isinstance(value, np.ndarray):
            return value.tolist()
    except ImportError:
        pass
    return str(value)


def read(path: str, tools: Optional[Dict[str, Any]] = None
         ) -> Tuple[List[dm.LayerSpec], Dict[str, Any], Dict[str, Any], List[str]]:
    """(layers, map state, figure options, warnings) from a .pstudio file. A
    `tools` dict, if given, is filled with what tools kept with the plot."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if path.lower().endswith(".ipynb"):
            raise StateError(f"{os.path.basename(path)} is a notebook: it doesn't carry the "
                             "plot's settings. Open the .pstudio, or an advanced script, "
                             "instead")
        if path.lower().endswith(".py"):
            # A script exported by Plot Studio carries the plot in a block at the top.
            doc = state_from_script(text)
            if doc is None:
                if "simple script exported from Plot Studio" in text:
                    raise StateError(f"{os.path.basename(path)} is a simple script: it "
                                     "doesn't carry the plot's settings. Open the .pstudio, "
                                     "or an advanced script, instead")
                raise StateError(f"{os.path.basename(path)} wasn't exported by Plot Studio "
                                 "(it has no ESDTOOLS_STATE block)")
        else:
            doc = json.loads(text)
    except (OSError, ValueError) as exc:
        raise StateError(f"couldn't read {os.path.basename(path)}: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("format") != FORMAT:
        raise StateError(f"{os.path.basename(path)} isn't a Plot Studio plot")
    if int(doc.get("version", 0)) > VERSION:
        raise StateError(f"{os.path.basename(path)} was saved by a newer Plot Studio")
    base = os.path.dirname(os.path.abspath(path))
    warnings: List[str] = []
    layers: List[dm.LayerSpec] = []
    for i, raw in enumerate(doc.get("layers") or []):
        if not isinstance(raw, dict):
            continue
        spec = dm.LayerSpec.from_dict(raw)
        if spec.name.strip() == "Layer":
            # A plot saved after starting from the command line, when the
            # layers' names had lost their numbers: automatic again.
            spec.auto_named = True
        spec.path = _find(spec.path, raw.get("rel_path", ""), base, warnings,
                          f"layer {i + 1} ({spec.name})")
        if isinstance(spec.processing, dict) and spec.processing.get("mask_file"):
            spec.processing["mask_file"] = _find(spec.processing["mask_file"],
                                                 raw.get("rel_mask_file", ""), base, warnings,
                                                 f"the mask of {spec.name}")
        layers.append(spec)
    dm.link_levels_by_uid(layers)              # (files from before: links by name)
    map_state = doc.get("map") if isinstance(doc.get("map"), dict) else {}
    figure = doc.get("figure") if isinstance(doc.get("figure"), dict) else {}
    if tools is not None and isinstance(doc.get("tools"), dict):
        tools.update(doc["tools"])
    return layers, map_state, figure, warnings


def _find(path: str, rel: str, base: str, warnings: List[str], what: str) -> str:
    """The data file: where it was, else relative to the .pstudio, else beside it.
    (A path kept as "~/...": in this computer's home folder.)"""
    if path and "://" not in path and path.startswith("~"):
        path = os.path.expanduser(path)
    elif path and "://" not in path and not os.path.isabs(path):
        path = os.path.normpath(os.path.join(base, path))   # (kept relative to the plot)
    if not path or "://" in path or "*" in path or os.path.exists(path):
        return path
    candidates = []
    if rel:
        candidates.append(os.path.normpath(os.path.join(base, rel)))
    candidates.append(os.path.join(base, os.path.basename(path)))
    for cand in candidates:
        if os.path.exists(cand):
            warnings.append(f"{what}: {os.path.basename(path)} found at {cand}")
            return cand
    warnings.append(f"{what}: {path} wasn't found; choose the file again on Load Data")
    return path
