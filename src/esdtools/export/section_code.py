"""
section_code.py

A Section, Hovmöller or line plot as a plain Python script (or notebook):
xarray reads each layer's variable and reduces it to the plot's axes (one
step, one level, or a mean over the steps or the cells, as Load Data and
Pre-process › Averages say), matplotlib draws it with the layer's colormap,
levels and colorbar, and the Figure tab's titles, axis labels, log axes,
ranges and which way the vertical axis runs.

It is the simple script's counterpart for these plots: close to the plot,
not an exact copy. What it can't write (most Pre-process steps, points and
regions picked on the map, paths) is said in a comment where it would go;
Export › Python script, using ESD tools draws the exact plot.

Means are plain means here (Plot Studio weighs time steps by their length
and latitudes by their area: the comment says so).

    text = section_code.script(specs, shown, opts, store, app_version)
    cells = section_code.cells(specs, shown, opts, store, app_version)
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from esdtools.core import data_model as dm
from esdtools.core import preprocess as P
from esdtools.core import slicing
from esdtools.export.literals import doc_words, one_line
from esdtools.core.text_breaks import breaks

#: What a layer's kind is drawn with.
DRAW = {"filled": "contourf", "gridded": "pcolormesh", "contour": "contour"}


def _num(v: float) -> str:
    v = float(v)
    return repr(round(v, 6)) if abs(v - round(v)) > 1e-9 else str(int(round(v)))


def _levels_lit(levels) -> str:
    vals = [float(x) for x in np.asarray(levels, float).ravel() if np.isfinite(x)]
    return "np.array([" + ", ".join(_num(v) for v in vals) + "])"


def _cmap_lines(s: Dict[str, Any], name: str = "cmap") -> List[str]:
    """The layer's colormap: a matplotlib name, or its colors listed."""
    spec, rev = s.get("cmap"), bool(s.get("reverse"))
    if isinstance(spec, str) and spec:
        try:
            import matplotlib
            matplotlib.colormaps[spec]
            return [f"    {name} = plt.get_cmap({(spec + '_r' if rev else spec)!r})"]
        except Exception:                      # noqa: BLE001 - its colors then
            pass
    from esdtools.render import levels as LV
    from matplotlib.colors import to_hex
    cm = LV.make_cmap(spec, rev)
    colors = [to_hex(cm(x)) for x in np.linspace(0, 1, 32)]
    rows = [", ".join(repr(c) for c in colors[i:i + 6]) for i in range(0, 32, 6)]
    return ([f"    {name} = mcolors.LinearSegmentedColormap.from_list('colormap', ["]
            + [f"        {r}," for r in rows] + ["    ])"])


def _reduce_lines(spec: dm.LayerSpec, var: dm.VarInfo, info, notes: List[str]) -> List[str]:
    """xarray lines that reduce `da` to the plot's axes."""
    ds = info.dataset
    p = P.settings(spec.processing)
    keep = [d for d in spec.axis_dims(var) if d]
    L: List[str] = []
    where = dict(spec.where or {})
    mode = where.get("mode", "pick")
    horiz = [d for d in (var.y_dim, var.x_dim) if d]
    for dim in [str(d) for d in ds[spec.variable].dims]:
        if dim in keep:
            continue
        if dim in horiz and mode in ("point", "region", "path"):
            continue
        if dim == var.time_dim and p.get("time_mean", "none") != "none":
            idx, what = slicing.time_steps(spec, var, info, p)
            if idx:
                L.append(f"    # The time mean over {one_line(what)} (Plot Studio weighs each "
                         "step by its length)")
                L.append(f"    da = da.isel({{{dim!r}: {list(map(int, idx))!r}}}).mean({dim!r})"
                         if len(idx) < len(ds[dim]) else f"    da = da.mean({dim!r})")
            continue
        if dim == var.x_dim and p.get("zonal_mean") and var.grid == "regular":
            L.append(f"    da = da.mean({dim!r})   # the zonal mean")
            continue
        pick = slicing.pick_for(spec, var, dim)
        n = int(ds.sizes[dim])
        how = pick.get("how", "one")
        if how == "one":
            i = min(max(int(pick.get("index", 0)), 0), n - 1)
            L.append(f"    da = da.isel({{{dim!r}: {i}}})")
        else:
            a, b = (0, n - 1) if how == "all" else (
                min(max(int(pick.get("start", 0)), 0), n - 1),
                min(max(int(pick.get("stop", n - 1)), 0), n - 1))
            a, b = min(a, b), max(a, b)
            weigh = (" (Plot Studio weighs each step by its length)" if dim == var.time_dim
                     else " (Plot Studio weighs latitudes by their area)"
                     if dim == var.y_dim else " (Plot Studio weighs cells by their width)")
            sel = "" if (a, b) == (0, n - 1) else f".isel({{{dim!r}: slice({a}, {b + 1})}})"
            L.append(f"    da = da{sel}.mean({dim!r})   # the mean over {one_line(dim)}{weigh}")
    if mode == "point" and where.get("lat") is not None and where.get("lon") is not None:
        lat_n, lon_n = var.lat_name or var.y_dim, var.lon_name or var.x_dim
        if lat_n in horiz and lon_n in horiz:
            L.append(f"    da = da.sel({{{lat_n!r}: {_num(where['lat'])}, "
                     f"{lon_n!r}: {_num(where['lon'])}}}, method='nearest')   # the point")
        else:
            notes.append("the point picked on the map (not a regular grid): its nearest cell "
                         "isn't written here")
    elif mode in ("region", "path"):
        notes.append("the region or path chosen on the map isn't written here")
    steps = [k for k in ("anomaly", "region_on", "mask_below", "mask_above", "detrend",
                         "smooth") if p.get(k) not in (None, False, "none", "", 0)]
    if steps:
        notes.append("Pre-process steps (" + ", ".join(steps) + ") aren't written here")
    return L


def _layer_reader(k: int, spec: dm.LayerSpec, store: dm.DatasetStore,
                  d, needs: set) -> List[str]:
    """def load_layer_<k>(): its data on the plot's axes (and the values along them)."""
    from esdtools.export.export_code import _open_line
    info = store.open(spec.path)
    var = info.variables[spec.variable]
    p = P.settings(spec.processing)
    scale, offset, label, _problem = P.unit_map(var.units, p)
    notes: List[str] = []
    L = [f"def load_layer_{k}():",
         f'    """{doc_words(spec.name)}: {doc_words(spec.variable)} on the plot\'s axes."""',
         f"    ds = {_open_line(spec.path)}",
         f"    da = ds[{spec.variable!r}]"]
    L += _reduce_lines(spec, var, info, notes)
    dims = [d_ for d_ in spec.axis_dims(var) if d_]
    if scale != 1.0 or offset != 0.0:
        L.append(f"    da = da * {_num(scale)} + {_num(offset)}   # in {one_line(label)} "
                 "(Pre-process › Units)")
    for n in notes:
        L.append(f"    # Note: {one_line(n)}")
    if len(dims) == 2:
        y, x = dims
        L += [f"    da = da.transpose({y!r}, {x!r})",
              f"    x = axis_values(da, {x!r})",
              f"    y = axis_values(da, {y!r})",
              "    return x, y, np.asarray(da.values, dtype=float)"]
    else:
        x = dims[0]
        L += [f"    x = axis_values(da, {x!r})",
              "    return x, np.asarray(da.values, dtype=float)"]
    needs.add("axis_values")
    return L


AXIS_HELPER = [
    "def axis_values(da, dim):",
    '    """The values along `dim` as numbers matplotlib can draw (model',
    '    calendars\' dates as decimal years)."""',
    "    v = da[dim].values if dim in da.coords else np.arange(da.sizes[dim])",
    "    if v.dtype == object and len(v) and hasattr(v[0], 'year'):",
    "        return np.array([t.year + (t.month - 1) / 12 + (t.day - 1) / 365 for t in v])",
    "    return v",
]


def _draw_lines(k: int, d, needs: set) -> List[str]:
    """main()'s lines that draw layer k (its data from load_layer_k())."""
    from esdtools.render import levels as LV
    from esdtools.render import map_render as mr
    s = dict(d.settings or {})
    kind = d.kind
    L = ["", f"    # {one_line(d.name)}: {kind}"]
    if getattr(d, "view", "section") == "line":
        L.append(f"    x, z = load_layer_{k}()")
        style = {"color": s.get("color") or "#1B2638", "linewidth": float(s.get("linewidth") or 1.6),
                 "linestyle": s.get("linestyle") or "-"}
        extra = ""
        if s.get("marker"):
            extra = f", marker={s['marker']!r}, markersize={_num(s.get('markersize') or 5)}"
        L.append(f"    ax.plot(x, z, color={style['color']!r}, linewidth="
                 f"{_num(style['linewidth'])}, linestyle={style['linestyle']!r}{extra}, "
                 f"label={one_line(d.name)!r})")
        return L
    L.append(f"    x, y, z = load_layer_{k}()")
    z = np.asarray(d.z, float) if d.z is not None else np.array([0.0, 1.0])
    try:
        levels, _ticks = LV.levels_and_ticks(z, s)
    except Exception:                          # noqa: BLE001 - from the data in the script
        levels = None
    lev = _levels_lit(levels) if levels is not None and np.size(levels) >= 2 else "12"
    if kind == "contour":
        color = s.get("color") or "#1B2638"
        L.append(f"    lines = ax.contour(x, y, z, levels={lev}, colors={color!r}, "
                 f"linewidths={_num(s.get('linewidth') or 0.8)})")
        if s.get("labels"):
            L.append(f"    ax.clabel(lines, fontsize={_num(s.get('label_size') or 7)})")
        return L
    L += _cmap_lines(s)
    extend = s.get("extend", "both") if s.get("extend") in ("both", "neither", "min",
                                                              "max") else "both"
    if kind == "gridded":
        L.append(f"    norm = mcolors.BoundaryNorm({lev}, cmap.N, extend={extend!r})"
                 if lev != "12" else "    norm = None")
        L.append("    shading = ax.pcolormesh(x, y, z, cmap=cmap, norm=norm, shading='auto')")
    else:
        L.append(f"    shading = ax.contourf(x, y, z, levels={lev}, cmap=cmap, "
                 f"extend={extend!r})")
    if s.get("colorbar", True):
        label = mr.colorbar_label(d) if hasattr(mr, "colorbar_label") else (d.label or "")
        o = "vertical" if s.get("cbar_orientation") == "vertical" else "horizontal"
        L.append(f"    bar = fig.colorbar(shading, ax=ax, orientation={o!r}, "
                 f"shrink=0.85, pad={'0.03' if o == 'vertical' else '0.12'})")
        if label:
            L.append(f"    bar.set_label({breaks(one_line(label))!r})")
    return L


def _figure_lines(shown: Sequence[Any], opts: Dict[str, Any]) -> List[str]:
    """The axes as the Figure tab sets them: labels, log, ranges, direction, titles."""
    from esdtools.render import map_render as mr
    sec = dict(mr.options_for(opts).get("section") or {})
    first = next((d for d in shown if getattr(d, "xaxis", None) is not None), None)
    L = [""]
    xa = getattr(first, "xaxis", None)
    ya = getattr(first, "yaxis", None)
    xl = sec.get("xlabel") or (xa.label if xa is not None else "")
    yl = sec.get("ylabel") or (ya.label if ya is not None else
                               (first.label if first is not None else ""))
    # The Text row's color (each label's own from its ⚙ window first).
    def _color(group, name):
        c = group.get(f"{name}_color") or group.get("color")
        return f", color={c!r}" if isinstance(c, str) and c else ""
    agroup = dict(sec, color=sec.get("label_color"))
    if xl:
        L.append(f"    ax.set_xlabel({breaks(one_line(xl))!r}{_color(agroup, 'xlabel')})")
    if yl:
        L.append(f"    ax.set_ylabel({breaks(one_line(yl))!r}{_color(agroup, 'ylabel')})")
    if sec.get("x_log"):
        L.append("    ax.set_xscale('log')")
    if sec.get("y_log"):
        L.append("    ax.set_yscale('log')")
    lims = [(sec.get("x_min"), sec.get("x_max"), "set_xlim"),
            (sec.get("y_min"), sec.get("y_max"), "set_ylim")]
    for lo, hi, fn in lims:
        if lo is not None or hi is not None:
            L.append(f"    ax.{fn}({'None' if lo is None else _num(lo)}, "
                     f"{'None' if hi is None else _num(hi)})")
    inv = sec.get("y_invert", "auto")
    down = inv == "yes" or (inv == "auto" and ya is not None and getattr(ya, "down", False))
    if down:
        L.append("    ax.invert_yaxis()   # downwards: depth or pressure")
    if sec.get("grid", "auto") == "on" or (sec.get("grid", "auto") == "auto"
                                            and first is not None and first.view == "line"):
        L.append("    ax.grid(True, alpha=0.3)")
    titles = mr.options_for(opts).get("titles") or {}
    for loc in ("left", "center", "right"):
        t = titles.get(loc)
        if t:
            words = mr.title_texts({"titles": {loc: t}})
            text = words[0] if words else t
            L.append(f"    ax.set_title({breaks(one_line(text))!r}, loc={loc!r}"
                     f"{_color(titles, loc)})")
    if first is not None and first.view == "line" and len(shown) > 1:
        L.append("    ax.legend()")
    return L


def _parts(specs: Sequence[dm.LayerSpec], shown: Sequence[Any], opts: Dict[str, Any],
           store: dm.DatasetStore):
    needs: set = set()
    readers: List[List[str]] = []
    draws: List[List[str]] = []
    for k, d in enumerate(shown, 1):
        spec = specs[d.index]
        readers.append(_layer_reader(k, spec, store, d, needs))
        draws.append(_draw_lines(k, d, needs))
    return readers, draws, _figure_lines(shown, opts), needs


def _imports(body: List[str]) -> List[str]:
    out = []
    if any("os.path." in ln for ln in body):
        out.append("import os")
    out += ["import numpy as np", "import xarray as xr", "import matplotlib.pyplot as plt"]
    if any("mcolors." in ln for ln in body):
        out.append("import matplotlib.colors as mcolors")
    return out


def script(specs: Sequence[dm.LayerSpec], shown: Sequence[Any], opts: Dict[str, Any],
           store: dm.DatasetStore, app_version: str = "", width_in: float = 10.0,
           height_in: float = 6.0, state_lines: Optional[List[str]] = None) -> str:
    """The plain script (see the module). `state_lines`: the plot's settings
    block (plot_state.state_block), so Load opens it again."""
    from esdtools.render import map_render as mr
    readers, draws, fig_lines, needs = _parts(specs, shown, opts, store)
    what = {"line": "line plot", "hovmoller": "Hovmöller plot"}.get(
        getattr(shown[0], "view", "section") if shown else "section", "section")
    body = ["def main():",
            f"    fig, ax = plt.subplots(figsize=({_num(width_in)}, {_num(height_in)}), "
            "layout='constrained')"]
    for lines in draws:
        body += lines
    body += fig_lines
    body += ["", "    # fig.savefig('figure.png', dpi=300)   # to save it as a picture",
             "    plt.show()"]
    rest: List[str] = []
    for lines in readers:
        rest += ["", ""] + lines
    rest += ["", ""] + AXIS_HELPER
    title = " · ".join(mr.title_texts(opts)) or "Plot Studio figure"
    now = datetime.datetime.now()
    out = ["#!/usr/bin/env python3", '"""', one_line(title), "",
           f"A {what} exported from Plot Studio {app_version} on {now:%Y-%m-%d %H:%M}.",
           "It reads the data with xarray and draws it with matplotlib: main() first,",
           "then the functions that read each layer's data. It is close to the plot,",
           "not an exact copy (comments say what is left out); Export > Python script,",
           "using ESD tools draws the exact plot.", '"""']
    out += _imports(body + rest) + ["", ""] + body + rest
    out += ["", "", 'if __name__ == "__main__":', "    main()", ""]
    if state_lines:
        out += [""] + list(state_lines) + [""]
    return "\n".join(out)


def notebook(specs: Sequence[dm.LayerSpec], shown: Sequence[Any], opts: Dict[str, Any],
             store: dm.DatasetStore, app_version: str = "", width_in: float = 10.0,
             height_in: float = 6.0) -> str:
    """The same as a Jupyter notebook: the readers, then the figure."""
    import json
    readers, draws, fig_lines, needs = _parts(specs, shown, opts, store)

    def code(lines):
        return {"cell_type": "code", "metadata": {}, "execution_count": None, "outputs": [],
                "source": [ln + "\n" for ln in lines[:-1]] + lines[-1:]}

    def md(text):
        return {"cell_type": "markdown", "metadata": {}, "source": text}

    main = [f"fig, ax = plt.subplots(figsize=({_num(width_in)}, {_num(height_in)}), "
            "layout='constrained')"]
    for lines in draws:
        main += [ln[4:] if ln.startswith("    ") else ln for ln in lines]
    main += [ln[4:] if ln.startswith("    ") else ln for ln in fig_lines]
    main += ["plt.show()"]
    everything = sum(readers, []) + main + AXIS_HELPER
    cells = [md("# Plot Studio figure\n\nExported from Plot Studio " + app_version
                + ": each layer's data read with xarray, then drawn with matplotlib."),
             code(_imports(everything)), code(AXIS_HELPER)]
    for k, lines in enumerate(readers, 1):
        cells.append(md(f"## Layer {k}"))
        cells.append(code(lines + ["", f"layer_{k} = load_layer_{k}()"]))
    cells.append(md("## The figure"))
    cells.append(code(main))
    doc = {"cells": cells, "metadata": {"kernelspec": {"display_name": "Python 3",
                                                        "language": "python",
                                                        "name": "python3"}},
           "nbformat": 4, "nbformat_minor": 4}
    return json.dumps(doc, indent=1, ensure_ascii=False) + "\n"
