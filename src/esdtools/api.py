"""
api.py

ESD tools from a script or a notebook, in a few calls: the plot drawn by the
same code as Plot Studio's Plot page, so it is the same plot.

    import esdtools as ESD

    m = ESD.map("Robinson", content={"style": "light", "background": "fill"})
    t = ESD.layer("atm_sample.nc", "tas", plot="filled", time=3,
                  processing={"unit_to": "degC"}, settings={"cmap": "RdBu_r"})
    fig = ESD.plot(m, [t], options={"titles": {"left": "Surface temperature"}})
    fig.savefig("figure.png", dpi=300)
    ESD.show()

Each call takes only what differs from Plot Studio's defaults:

    map(projection, params, zoom, ox, oy, region, content)
        the Plot page's map (its Map tab): a projection (a key or a name,
        python main.py --list-projections lists them), its parameters
        (central_longitude ...), the view (zoom, ox, oy as Projection
        Studio keeps them), and the map's content (style, background,
        coastlines, gridlines ...: maps/codegen.DEFAULT_CONTENT)
    layer(file, variable, plot, v=, style=, time=, level=, settings=,
          processing=, ...)
        a layer, as Load Data, Pre-process and its tab set it up (a
        data_model.LayerSpec): its settings are the layer tab's
        (render/defaults.DEFAULTS), its processing the Pre-process steps
        (core/preprocess.py); any other LayerSpec field by its own name
    plot(map, layers, options, width, height, held=, held_vectors=)
        the figure (a matplotlib Figure): the layers read, pre-processed and
        drawn on the map as on the Plot page, with its figure options
        (titles, colorbars, legend, overlays ...: render/defaults
        DEFAULT_OPTIONS). `held`: color ranges held on the Plot page
        ({layer index: [low, high]}), `held_vectors` its arrow scales
    show()
        matplotlib's plt.show()

Nothing heavy is imported until a call needs it. Export › "Python script,
using ESD tools" writes a plot as these calls (export/esd_code.py).

Borrowed: the panel path of the multi-panel figure (render/composer.py:
panel_layers, then build_figure into a SubFigure), which draws a saved plot
exactly as the Plot page does; matplotlib's Figure.subfigures
(https://matplotlib.org/stable/gallery/subplots_axes_and_figures/subfigures.html),
so the figure is pyplot's own and plt.show() shows it.
"""
from __future__ import annotations

import copy
import warnings
from typing import Any, Dict, Optional, Sequence

__all__ = ["map", "layer", "plot", "show"]

#: The files the layers read, kept open between calls (one per script).
_STORE = None


def _store():
    global _STORE
    if _STORE is None:
        from esdtools.core import data_model as dm
        _STORE = dm.DatasetStore()
    return _STORE


def _merged(base: Dict[str, Any], changes: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """`base` with `changes` put in, dictionaries within merged the same way."""
    out = copy.deepcopy(base)
    for key, value in (changes or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _merged(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def map(projection: str = "PlateCarree", params: Optional[Dict[str, Any]] = None, *,  # noqa: A001
        zoom: Optional[float] = None, ox: Optional[float] = None,
        oy: Optional[float] = None, region=None,
        content: Optional[Dict[str, Any]] = None, name: str = "") -> Dict[str, Any]:
    """The Plot page's map: Plot Studio's starting map (core/map_bridge
    default_state) on `projection`, with `params`, the view and `content`
    changed where given. `region` (a name from the Map tab's Jump to region:
    "North Atlantic", "Arctic" ...) centers the map on it and zooms so it
    fills the view, as the Map tab does; zoom, ox and oy given too are used
    as given. Returns the map's state (a dict)."""
    from esdtools.core import map_bridge as mb
    pj, cg = mb.load()
    state = mb.default_state()
    key = projection
    if key not in pj.SPEC_BY_KEY:
        named = {label.lower(): k for _cat, k, label in mb.projection_names()}
        key = named.get(str(projection).lower(), "")
        if not key:
            raise ValueError(f"no projection named {projection!r} "
                             "(python main.py --list-projections lists them)")
    state = mb.with_projection(state, key)
    state["params"] = dict(state["params"], **(params or {}))
    if region:
        if mb.find_region(str(region)) is None:
            raise ValueError(f"no region named {region!r} (the Map tab's Jump to region "
                             f"lists them: {', '.join(pj.REGIONS)})")
        state = mb.with_region(state, mb.find_region(str(region)))
    else:
        state.update(zoom=1.0, ox=0.0, oy=0.0, region=None)
    for key, value in (("zoom", zoom), ("ox", ox), ("oy", oy)):
        if value is not None:
            state[key] = float(value)
    state["name"] = name
    state["content"] = _merged(state["content"], content)
    return cg.normalize(state)


#: layer()'s short names for LayerSpec fields.
_SHORT = {"plot": "plot_type", "v": "v_variable", "style": "vector_style",
          "time": "time_index", "level": "level_index"}


def layer(file: str = "", variable: str = "", plot: str = "filled", **more):
    """A layer (data_model.LayerSpec): `file` and `variable` as on Load
    Data, `plot` the plot type ("filled", "gridded", "contour", "vector"),
    and any other field by its name or short name (v, style, time, level)."""
    from esdtools.core import data_model as dm
    values: Dict[str, Any] = {"path": dm.normalize_path(file) if file else "",
                              "variable": variable, "plot_type": plot}
    for key, value in more.items():
        field = _SHORT.get(key, key)
        if field not in dm.LayerSpec.__dataclass_fields__:
            raise TypeError(f"layer() has no setting {key!r}")
        values[field] = copy.deepcopy(value)
    if isinstance(values.get("processing"), dict):
        # A Pre-process key misspelled would do nothing, silently: say so.
        from esdtools.core import preprocess
        known = preprocess.settings(None)
        unknown = [k for k in values["processing"] if k not in known]
        if unknown:
            warnings.warn(f"layer(): no Pre-process setting {', '.join(repr(k) for k in unknown)} "
                          "(core/preprocess.py lists them)", stacklevel=2)
    if "name" in values:
        values.setdefault("auto_named", False)
    else:
        values["name"] = variable or "Layer 1"
    return dm.LayerSpec(**values)


def plot(map: Dict[str, Any], layers: Sequence[Any],  # noqa: A002
         options: Optional[Dict[str, Any]] = None, *, width: float = 10.0,
         height: float = 6.5, held: Optional[Dict[Any, Any]] = None,
         held_vectors: Optional[Dict[Any, Any]] = None, quiet: bool = False):
    """The figure, drawn as on the Plot page (see the module): a matplotlib
    Figure of `width` x `height` inches. Problems reading a layer are warned
    about (and the layer left out); nothing to draw at all raises."""
    import matplotlib.pyplot as plt
    from esdtools.render import composer
    from esdtools.render.draw import _font_context
    from esdtools.render.figure import build_figure

    specs = [s.to_dict() if hasattr(s, "to_dict") else dict(s) for s in layers]
    panel = {"layers": specs, "map": map, "options": options or {},
             "held": {str(k): v for k, v in (held or {}).items()},
             "held_vectors": {str(k): v for k, v in (held_vectors or {}).items()}}
    datas, problems = composer.panel_layers(panel, _store())
    for problem in problems:
        if not quiet:
            warnings.warn(problem, stacklevel=2)
    if not datas:
        raise ValueError("nothing to draw" + (f": {'; '.join(problems)}" if problems else ""))
    fig = plt.figure(figsize=(float(width), float(height)), dpi=100)
    sub = fig.subfigures(1, 1)
    with _font_context(options):
        build_figure(map, datas, int(round(width * 100)), int(round(height * 100)), 100.0,
                     options or {}, into=sub)
    fig.set_facecolor(sub.get_facecolor())
    return fig


def show() -> None:
    """The figures made (matplotlib's plt.show())."""
    import matplotlib.pyplot as plt
    plt.show()
