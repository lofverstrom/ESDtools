"""
esd_code.py

Export › "Python script, using ESD tools" (and its notebook): the plot as a
few calls to ESD tools itself (esdtools/api.py), so the script is short and
the plot exactly the Plot page's:

    import esdtools as ESD
    m = ESD.map("Robinson", content={...})
    tas = ESD.layer("atm_sample.nc", "tas", time=3, settings={...})
    fig = ESD.plot(m, [tas], options={...}, width=10.0, height=6.5)

Where the advanced script (export_code.py) writes out every function the
plot goes through, this one calls them: it needs ESD tools to run (pip
install, or the folder it was saved from: ESDTOOLS_SRC). Each call says
only what differs from Plot Studio's defaults (the map's content from
maps/codegen.DEFAULT_CONTENT, the figure's options from
render/defaults.DEFAULT_OPTIONS, a layer's fields from data_model.LayerSpec;
a layer's settings and processing are kept that way already). The plot's
settings are kept at the end (ESDTOOLS_STATE), so Load… opens it again.

Made from the Plot page's panel snapshot (render/composer.make_panel), as a
panel of the multi-panel figure: the layers, the map, the figure options,
the color ranges and arrow scales held, and the size on screen.

Borrowed: pprint.pformat for the values, as Climate Analysis's code export
(tools/analysis/code_export.py) writes its settings.
"""
from __future__ import annotations

import copy
import datetime
import json
import keyword
import os
import re
from typing import Any, Dict, List, Sequence

from esdtools.core import data_model as dm
from esdtools.core.plot_state import state_block
from esdtools.export.literals import literal, plain
from esdtools.export.literals import one_line  # noqa: E402

#: Layer fields never written: the app's own bookkeeping, or written otherwise.
_SKIP = {"auto_named", "path", "variable", "plot_type", "time_blend", "file_from", "uid",
         "sync_time", "name"}
#: layer()'s short names (esdtools/api.py).
_SHORT = {"v_variable": "v", "vector_style": "style", "time_index": "time",
          "level_index": "level"}


def _literal(value: Any, indent: int) -> str:
    return literal(value, indent, width=92)


#: changed(): nothing differs.
SAME = object()


def changed(value: Any, default: Any) -> Any:
    """What of `value` differs from `default`: dictionaries compared key by
    key (only the keys that differ kept), anything else whole. SAME when
    nothing does."""
    if isinstance(value, dict) and isinstance(default, dict):
        out = {}
        for key, v in value.items():
            d = changed(v, default[key]) if key in default else v
            if d is not SAME:
                out[key] = d
        return out or SAME
    return SAME if value == default else value


def _call(name: str, args: List[str], kwargs: Dict[str, Any], indent: int = 0) -> List[str]:
    """`name(args, key=value, ...)`: on one line when it fits, else the
    positional arguments on the first line and a keyword a line under them."""
    head = f"{name}("
    first = head + ", ".join(args)
    parts = [f"{k}={_literal(v, indent + len(head) + len(k) + 1)}" for k, v in kwargs.items()]
    one = head + ", ".join(list(args) + parts) + ")"
    if len(one) + indent <= 92 and "\n" not in one:
        return [" " * indent + one]
    pad = " " * (indent + len(head))
    if not args:
        first, parts = head + parts[0], parts[1:]
    text = " " * indent + first + ("," if parts else ")")
    for i, p in enumerate(parts):
        text += "\n" + pad + p + ("," if i < len(parts) - 1 else ")")
    return text.split("\n")


def _name(spec: dm.LayerSpec, taken: set) -> str:
    """A Python name for a layer: its variable's (tas), or layer_2."""
    base = re.sub(r"\W+", "_", spec.variable or "").strip("_").lower()
    if not base or base[0].isdigit() or keyword.iskeyword(base) or base in (
            "fig", "m", "ESD", "plt", "os", "sys"):
        base = "layer"
    name, n = base, 2
    while name in taken:
        name, n = f"{base}_{n}", n + 1
    taken.add(name)
    return name


def map_call(state: Dict[str, Any], indent: int = 0) -> List[str]:
    """ESD.map(...) for the map's state: what differs from a new map."""
    from esdtools.core import map_bridge as mb
    pj, cg = mb.load()
    state = cg.normalize(copy.deepcopy(state))
    content = state["content"]
    content["style"] = cg.resolve_style(content.get("style", "auto"))   # ("auto": as now)
    base = cg.normalize(mb.with_projection(mb.default_state(), state["projection"]))
    kw: Dict[str, Any] = {}
    params = changed(state.get("params") or {}, base.get("params") or {})
    if params is not SAME:
        kw["params"] = params
    for key, default in (("zoom", 1.0), ("ox", 0.0), ("oy", 0.0), ("region", None),
                         ("name", "")):
        if state.get(key, default) != default:
            kw[key] = state[key]
    diff = changed(content, base["content"])
    if diff is not SAME:
        kw["content"] = diff
    return _call("ESD.map", [repr(state["projection"])], kw, indent)


def layer_call(spec: dm.LayerSpec, refers: bool, indent: int = 0) -> List[str]:
    """ESD.layer(...) for a layer: its file, variable and plot type, and
    the fields that differ from a new layer's (its uid when another layer
    or a formula of layers points at it)."""
    d = spec.to_dict()
    blank = dm.LayerSpec().to_dict()
    from esdtools.core import private_paths as PP
    args = [PP.code(spec.path), repr(spec.variable)]
    kw: Dict[str, Any] = {}
    if spec.plot_type != blank["plot_type"]:
        kw["plot"] = spec.plot_type
    if not spec.auto_named and spec.name:
        kw["name"] = spec.name
    for key, value in d.items():
        if key in _SKIP or value == blank.get(key):
            continue
        if key == "vector_style" and spec.plot_type != "vector":
            continue
        kw[_SHORT.get(key, key)] = value
    if refers:
        kw["uid"] = spec.uid
    # Files the Pre-process steps read (a mask's, an anomaly's reference):
    # written as the layer's own path is (Private paths: relative or ~/...).
    proc = kw.get("processing")
    if isinstance(proc, dict) and PP.active():
        proc = dict(proc)
        for key in ("mask_file", "ref_file"):
            if isinstance(proc.get(key), str) and proc[key]:
                proc[key] = _Code(PP.code(proc[key]))
        kw["processing"] = proc
    return _call("ESD.layer", args, kw, indent)


class _Code(str):
    """Source code written as it is in a settings literal (not quoted)."""

    def __repr__(self) -> str:
        return str(self)


def options_kw(panel: Dict[str, Any]) -> Dict[str, Any]:
    """ESD.plot's keywords besides the map and layers: the figure options
    that differ from the defaults, its size, the ranges held."""
    from esdtools.render.defaults import DEFAULT_OPTIONS
    from esdtools.render import composer
    opts = dict(panel.get("options") or {})
    for key in ("thin", "stride", "detail_scale", "fast"):
        opts.pop(key, None)                      # (the screen's: a script draws every point)
    kw: Dict[str, Any] = {}
    diff = changed(opts, DEFAULT_OPTIONS)
    if diff is not SAME:
        kw["options"] = diff
    w, h = composer.screen_size(panel)
    kw["width"], kw["height"] = round(w, 2), round(h, 2)
    if panel.get("held"):
        kw["held"] = {int(k): list(v) for k, v in panel["held"].items()}
    if panel.get("held_vectors"):
        kw["held_vectors"] = {int(k): dict(v) for k, v in panel["held_vectors"].items()}
    return kw


def _referred(specs: Sequence[dm.LayerSpec]) -> set:
    """The uids another layer names (formulas of layers, masks, references)."""
    out = set()
    for spec in specs:
        text = json.dumps(plain({k: v for k, v in spec.to_dict().items() if k != "uid"}))
        out.update(s.uid for s in specs if s is not spec and s.uid in text)
    return out


def _code_path(path: str) -> str:
    from esdtools.core import private_paths as PP
    return PP.code(path)


def _src_lines() -> List[str]:
    import esdtools
    src = os.path.dirname(os.path.dirname(os.path.abspath(esdtools.__file__)))
    return ["# Where ESD tools was when this was saved: used when it isn't installed",
            f"ESDTOOLS_SRC = {_code_path(src)}",
            "if os.path.isdir(ESDTOOLS_SRC) and ESDTOOLS_SRC not in sys.path:",
            "    sys.path.append(ESDTOOLS_SRC)"]


def parts(panel: Dict[str, Any]) -> Dict[str, Any]:
    """The script's pieces: {"map": lines, "layers": [(spec, lines)],
    "plot": lines, "names": the layers' Python names}."""
    specs = [dm.LayerSpec.from_dict(d) for d in panel.get("layers") or []]
    refer = _referred(specs)
    taken: set = set()
    names = [_name(s, taken) for s in specs]
    layers = []
    for spec, name in zip(specs, names, strict=True):
        call = layer_call(spec, spec.uid in refer, indent=len(name) + 3)
        call[0] = f"{name} = " + call[0].lstrip()
        layers.append((spec, call))
    plot = _call("ESD.plot", ["m", "[" + ", ".join(names) + "]"], options_kw(panel), 6)
    plot[0] = "fig = " + plot[0].lstrip()
    m = map_call(panel.get("map") or {}, 4)
    m[0] = "m = " + m[0].lstrip()
    return {"map": m, "layers": layers, "plot": plot, "names": names}


def _layer_comment(spec: dm.LayerSpec) -> str:
    what = {"filled": "filled contours", "gridded": "grid cells", "contour": "contour lines",
            "vector": "vectors"}.get(spec.plot_type, spec.plot_type)
    if spec.combine:
        from esdtools.export.literals import one_line
        return one_line(f"# {spec.name}: a formula of layers ({spec.combine.get('expr', '')}), "
                        f"as {what}")
    from esdtools.export.literals import one_line
    return one_line(f"# {spec.name}: {spec.variable} from {os.path.basename(spec.path)}, "
                    f"as {what}")


def script(panel: Dict[str, Any], doc: Dict[str, Any], app_version: str = "",
           title: str = "") -> str:
    """The script, as text (see the module)."""
    p = parts(panel)
    now = datetime.datetime.now()
    out = ["#!/usr/bin/env python3", '"""', title or "Plot Studio figure", "",
           f"Exported from Plot Studio {app_version} (ESD tools) on {now:%Y-%m-%d %H:%M}.",
           "Draws the plot exactly as Plot Studio does, by calling ESD tools itself",
           "(import esdtools as ESD). Each call says only what differs from Plot Studio's",
           "defaults: the map (the Plot page's Map tab), each layer (Load Data,",
           "Pre-process and the layer's tab) and the figure (titles, colorbars, legend,",
           "overlays). Change a value and run it again; for every function written out",
           "instead, save the plot as Python script, advanced.",
           "",
           "ESDTOOLS_STATE, at the end, is the plot's settings for Plot Studio's Load...;",
           "changes to the code are yours, and are not read back into it.",
           '"""', "import os", "import sys", ""] + _src_lines() + [
           "", "import matplotlib.pyplot as plt  # noqa: E402", "",
           "import esdtools as ESD  # noqa: E402", "", "",
           "def main():",
           "    # The map"] + ["    " + ln for ln in p["map"]]
    for spec, call in p["layers"]:
        out += ["", "    " + _layer_comment(spec)] + ["    " + ln for ln in call]
    out += ["", "    # The figure, drawn as on the Plot page"] + ["    " + ln for ln in p["plot"]]
    out += ["    # fig.savefig('figure.png', dpi=300)   # to save it as a picture",
            "    ESD.show()", "", "",
            'if __name__ == "__main__":', "    main()", "", ""] + state_block(doc) + [""]
    return "\n".join(out)


def notebook(panel: Dict[str, Any], app_version: str = "", title: str = "") -> str:
    """The same as a Jupyter notebook (.ipynb: JSON): a cell for the map,
    one per layer, and one for the figure."""
    from esdtools.export.notebook_code import _code, _md
    p = parts(panel)
    now = datetime.datetime.now()
    cells = [
        _md(f"# {title or 'Plot Studio figure'}\n\nExported from Plot Studio {app_version} "
            f"(ESD tools) on {now:%Y-%m-%d %H:%M}. The plot drawn exactly as Plot Studio "
            "draws it, by calling ESD tools itself: the map, each layer, then the figure. "
            "Each call says only what differs from Plot Studio's defaults; change a value "
            "and run the cells again."),
        _code(["import os", "import sys", ""] + _src_lines() + [
            "", "import matplotlib.pyplot as plt", "", "import esdtools as ESD"]),
        _md("## The map\n\nThe Plot page's map: its projection and what is drawn on it "
            "(the Map tab)."),
        _code(p["map"])]
    for spec, call in p["layers"]:
        cells += [_md(f"## {one_line(spec.name)}\n\n{_layer_comment(spec)[2:]}: its file and variable "
                      "(Load Data), the Pre-process steps (`processing`) and its look "
                      "(`settings`, the layer's tab)."),
                  _code(call)]
    cells += [_md("## The figure\n\nThe layers read, pre-processed and drawn on the map, "
                  "with the titles, colorbars and the rest, as on the Plot page."),
              _code(p["plot"] + ["fig"]),
              _md("### Save it\n\nTake away the `#` to save the figure as a picture."),
              _code(["# fig.savefig('figure.png', dpi=300)"])]
    doc = {"cells": cells,
           "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python",
                                       "name": "python3"},
                        "language_info": {"name": "python"}},
           "nbformat": 4, "nbformat_minor": 4}
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
