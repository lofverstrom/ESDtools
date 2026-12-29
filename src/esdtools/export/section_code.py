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
    elif mode == "region" and var.grid == "regular" and var.y_dim in horiz \
            and var.x_dim in horiz and not any(d in keep for d in horiz):
        L += _region_lines(var, where)
    elif mode in ("region", "path"):
        notes.append("the region or path chosen on the map isn't written here")
    steps = [k for k in ("anomaly", "region_on", "mask_below", "mask_above", "detrend",
                         "smooth") if p.get(k) not in (None, False, "none", "", 0)]
    if steps:
        notes.append("Pre-process steps (" + ", ".join(steps) + ") aren't written here")
    return L


def _region_lines(var: dm.VarInfo, where: Dict[str, Any]) -> List[str]:
    """The area-weighted mean over a box on a regular grid, as Plot Studio
    takes it (core/slicing._over_region): latitudes between the two,
    longitudes going east from lon0 to lon1 (across the date line too), each
    cell weighed by its area (its latitude band's, times its longitude width)."""
    la0, la1 = sorted((float(where.get("lat0", -90.0)), float(where.get("lat1", 90.0))))
    lo0, lo1 = float(where.get("lon0", -180.0)), float(where.get("lon1", 180.0))
    span = (lo1 - lo0) % 360.0
    if span == 0.0 and lo1 != lo0:
        span = 360.0
    y, x = var.y_dim, var.x_dim
    shift = f"lo + {_num(-lo0)}" if lo0 < 0 else f"lo - {_num(lo0)}" if lo0 else "lo"
    lon_test = (f"(({shift}) % 360.0) <= {_num(span)} + 1e-9"
                if abs(lo1 - lo0) < 360 else "np.ones(lo.size, bool)")
    return [
        f"    # The area-weighted mean over the region: latitudes {_num(la0)} to "
        f"{_num(la1)}, longitudes",
        f"    # going east from {_num(lo0)} to {_num(lo1)}; each cell weighed by "
        "its area on the sphere.",
        f"    la, lo = ds[{y!r}].values.astype(float), ds[{x!r}].values.astype(float)",
        "    def cell_widths(v):",
        "        edges = np.concatenate([[v[0] - (v[1] - v[0]) / 2], (v[1:] + v[:-1]) / 2,",
        "                                [v[-1] + (v[-1] - v[-2]) / 2]])",
        "        return np.abs(np.diff(edges)), edges",
        f"    rows = np.flatnonzero((la >= {_num(la0)}) & (la <= {_num(la1)}))",
        f"    cols = np.flatnonzero({lon_test})",
        "    # Each row's band of the sphere: sin(north edge) - sin(south edge).",
        "    _w, edges = cell_widths(la)",
        "    wy = np.abs(np.diff(np.sin(np.deg2rad(np.clip(edges, -90.0, 90.0)))))",
        "    wx = cell_widths(lo)[0]",
        "    weights = np.outer(wy[rows], wx[cols])",
        *(_shape_lines(where.get("shapes") or [])),
        f"    weights = xr.DataArray(weights, dims=({y!r}, {x!r}))",
        f"    da = da.isel({{{y!r}: rows, {x!r}: cols}}).weighted(weights).mean(({y!r}, {x!r}))",
    ]


def _shape_lines(shapes) -> List[str]:
    """A standard region (core/ref_regions.py): only the cells in its polygon count."""
    if not shapes:
        return []
    from esdtools.core import ref_regions as RR
    return (["    # Only the cells inside the region's own outline count:",
             "    LON, LAT = np.meshgrid(lo[cols], la[rows])"]
            + RR.code_lines(shapes)
            + ["    weights = np.where(inside, weights, 0.0)"])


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
    '    calendars\' dates as decimal years, in their own calendar)."""',
    "    v = da[dim].values if dim in da.coords else np.arange(da.sizes[dim])",
    "    if v.dtype == object and len(v) and hasattr(v[0], 'year'):",
    "        return da[dim].dt.decimal_year.values",
    "    return v",
]


#: Decimal years to and from a time axis (for trends, periods and dates).
YEARS_HELPER = [
    "def as_years(x):",
    '    """A time axis as decimal years (1995.46); other numbers as they are."""',
    "    x = np.asarray(x)",
    "    if np.issubdtype(x.dtype, np.datetime64):",
    "        return xr.DataArray(x, dims='time').dt.decimal_year.values",
    "    return x.astype(float)",
    "",
    "",
    "def from_years(v, like):",
    '    """A decimal year as the axis `like` has it (a date if it has dates)."""',
    "    if np.issubdtype(np.asarray(like).dtype, np.datetime64):",
    "        year = int(np.floor(v))",
    "        start = np.datetime64(f'{year:04d}-01-01')",
    "        days = (np.datetime64(f'{year + 1:04d}-01-01') - start).astype(float)",
    "        return start + np.timedelta64(int(round((v - year) * days * 86400)), 's')",
    "    return v",
]


def _trend_lines(d, target: str) -> List[str]:
    """main()'s lines for a line's trend (its Trend card): fitted on decimal
    years, drawn dashed, its slope in the legend."""
    from esdtools.core import line_extras as LE
    from esdtools.core.unit_text import shown as shown_units
    from esdtools.render.section_render import _value_axis, trend_of
    t = trend_of(d)
    if t is None:
        return []
    s = dict(d.settings or {})
    xa = _value_axis(d)[0]
    time = LE.axis_time(xa)
    span = t.stop - t.start
    scale, per = ((100.0, "per century") if span >= 300 else (10.0, "per decade")
                  if span >= 15 else (1.0, "per year")) if time else (1.0, "per unit")
    units = shown_units(getattr(d, "units", "") or "")
    lo, hi = LE.when(s.get("trend_from", ""), time), LE.when(s.get("trend_to", ""), time, True)
    keep = "np.isfinite(t) & np.isfinite(z)"
    if lo is not None:
        keep += f" & (t >= {_num(lo)})"
    if hi is not None:
        keep += f" & (t <= {_num(hi)})"
    color = s.get("color") or "#1B2638"
    unit = f" {units}" if units else ""
    return ["    # its trend: the least-squares straight line (numpy.polyfit)",
            "    t = as_years(x)",
            f"    keep = {keep}",
            "    slope, intercept = np.polyfit(t[keep], z[keep], 1)",
            "    ends = np.array([t[keep].min(), t[keep].max()])",
            f"    {target}.plot([from_years(v, x) for v in ends], intercept + slope * ends, "
            f"color={color!r}, linestyle='--',",
            f"            label=f'trend: {{slope * {_num(scale)}:+.2f}}{unit} {per}')"]


def _draw_lines(k: int, d, needs: set) -> List[str]:
    """main()'s lines that draw layer k (its data from load_layer_k())."""
    from esdtools.render import levels as LV
    from esdtools.render import map_render as mr
    s = dict(d.settings or {})
    kind = d.kind
    L = ["", f"    # {one_line(d.name)}: {kind}"]
    if getattr(d, "view", "section") == "line":
        from esdtools.render.section_render import on_right_axis
        target = "ax2" if on_right_axis(d) else "ax"
        L.append(f"    x, z = load_layer_{k}()")
        style = {"color": s.get("color") or "#1B2638", "linewidth": float(s.get("linewidth") or 1.6),
                 "linestyle": s.get("linestyle") or "-"}
        extra = ""
        if s.get("marker"):
            extra = f", marker={s['marker']!r}, markersize={_num(s.get('markersize') or 5)}"
        L.append(f"    {target}.plot(x, z, color={style['color']!r}, linewidth="
                 f"{_num(style['linewidth'])}, linestyle={style['linestyle']!r}{extra}, "
                 f"label={one_line(d.name)!r})")
        trend = _trend_lines(d, target)
        if trend:
            needs.add("years")
        return L + trend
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
    from esdtools.render.section_render import on_right_axis
    right = [d for d in shown if on_right_axis(d)]
    if right:
        from esdtools.core.unit_text import shown as shown_units
        y2 = sec.get("y2label") or right[0].label or right[0].name
        y2 = mr.fill_units(y2, shown_units(right[0].units))
        L.append(f"    ax2.set_ylabel({breaks(one_line(y2))!r}, rotation=270, va='bottom')")
    L += _period_lines(sec, xa)
    trends = any((d.settings or {}).get("trend") == "linear" for d in shown)
    if first is not None and first.view == "line" and (len(shown) > 1 or trends):
        if right:
            L += ["    # the legend: the lines of both axes",
                  "    h1, l1 = ax.get_legend_handles_labels()",
                  "    h2, l2 = ax2.get_legend_handles_labels()",
                  "    ax2.legend(h1 + h2, l1 + l2)"]
        else:
            L.append("    ax.legend()")
    return L


def _period_lines(sec: Dict[str, Any], xa) -> List[str]:
    """The Figure tab's shaded periods and marked dates (core/line_extras)."""
    from esdtools.core import line_extras as LE
    if xa is None:
        return []
    time = LE.axis_time(xa)
    spans = LE.periods(sec.get("periods_text", ""), time)[0]
    dates = LE.marks(sec.get("dates_text", ""), time)[0]
    if not spans and not dates:
        return []
    shade = sec.get("period_color") or "#8A94A6"
    line = sec.get("date_color") or "#5B6472"
    conv = (lambda v: f"from_years({_num(v)}, x)") if time else (lambda v: _num(v))
    L = ["    # shaded periods and marked dates (along the bottom axis)",
         "    xlim = ax.get_xlim()",
         "    along = ax.get_xaxis_transform()   # x in data, y from 0 (bottom) to 1 (top)"]
    for p in spans:
        L.append(f"    ax.axvspan({conv(p.start)}, {conv(p.stop)}, color={shade!r}, "
                 "alpha=0.16, linewidth=0, zorder=0.3)")
        if p.label:
            L.append(f"    ax.text({conv((p.start + p.stop) / 2)}, 0.985, "
                     f"{one_line(p.label)!r}, transform=along, ha='center', va='top', "
                     "fontsize=8)")
    for m in dates:
        L.append(f"    ax.axvline({conv(m.at)}, color={line!r}, linestyle='--', "
                 "linewidth=0.9)")
        if m.label:
            L.append(f"    ax.text({conv(m.at)}, 0.975, {one_line(m.label + ' ')!r}, "
                     "transform=along, rotation=90, ha='right', va='top', fontsize=8)")
    L.append("    ax.set_xlim(xlim)   # (a period outside the data doesn't widen it)")
    return L


def _parts(specs: Sequence[dm.LayerSpec], shown: Sequence[Any], opts: Dict[str, Any],
           store: dm.DatasetStore):
    needs: set = set()
    readers: List[List[str]] = []
    draws: List[List[str]] = []
    for k, d in enumerate(shown, 1):
        spec = specs[d.index]
        readers.append(_layer_reader(k, spec, store, d, needs))
        draw = _draw_lines(k, d, needs)
        if getattr(d, "view", "") == "line" and getattr(d, "err", None) is not None:
            more, lines = _error_parts(k, spec, store, d, needs)
            readers += more
            draw += lines
        draws.append(draw)
    return readers, draws, _figure_lines(shown, opts), needs


def _error_parts(k: int, spec: dm.LayerSpec, store: dm.DatasetStore, d, needs: set):
    """A line's error bars: the variables giving them read as the line is (as
    the file has them), and drawn: ([readers], main()'s lines)."""
    from esdtools.render.section_render import on_right_axis
    target = "ax2" if on_right_axis(d) else "ax"
    import copy as _copy
    from esdtools.render.section_render import error_style
    s = d.settings or {}
    mode = s.get("err_mode")
    names = [s.get("err_var")] if mode == "pm" else [s.get("err_lo"), s.get("err_hi")]
    tags = ["err"] if mode == "pm" else ["lo", "hi"]
    readers = []
    for name, tag in zip(names, tags, strict=True):
        other = _copy.deepcopy(spec)
        other.variable = name
        other.processing = {}
        lines = _layer_reader(k, other, store, d, needs)
        lines[0] = f"def load_{tag}_{k}():"
        readers.append(lines)
    p = P.settings(spec.processing)
    scale = 1.0
    if P.is_active(spec.processing):
        scale = abs(float(P.unit_map(store.open(spec.path).variables[spec.variable].units,
                                     p)[0] or 1.0))
    st = error_style(s)
    L = ["    # Its error bars (as far from the line as in the file"
         + (f", times {_num(scale)} for its units" if scale != 1.0 else "") + ")"]
    if mode == "pm":
        L += [f"    _x, e = load_err_{k}()",
              f"    lo, hi = z - np.abs(e) * {_num(scale)}, z + np.abs(e) * {_num(scale)}"]
    else:
        L += [f"    _x, z_lo = load_lo_{k}()", f"    _x, z_hi = load_hi_{k}()",
              f"    _x, z_raw = load_line_raw_{k}()",
              f"    lo = z - (z_raw - z_lo) * {_num(scale)}",
              f"    hi = z + (z_hi - z_raw) * {_num(scale)}"]
        raw = _copy.deepcopy(spec)
        raw.processing = {}
        lines = _layer_reader(k, raw, store, d, needs)
        lines[0] = f"def load_line_raw_{k}():"
        readers.append(lines)
    if st["style"] in ("band", "both"):
        L.append(f"    {target}.fill_between(x, lo, hi, color={st['color']!r}, "
                 f"alpha={_num(st['alpha'])}, linewidth=0, zorder=1.5)")
    if st["style"] in ("bars", "both"):
        L.append(f"    {target}.errorbar(x, z, yerr=[z - lo, hi - z], fmt='none', "
                 f"ecolor={st['color']!r}, elinewidth={_num(st['width'])}, "
                 f"capsize={_num(st['caps'])}, capthick={_num(st['width'])}, zorder=1.8)")
    return readers, L


def _twin_lines(shown: Sequence[Any]) -> List[str]:
    """main()'s second axis, when a line is read on the right."""
    from esdtools.render.section_render import on_right_axis
    if any(on_right_axis(d) for d in shown):
        return ["    ax2 = ax.twinx()   # a second axis on the right, sharing x"]
    return []


def _wants_years(lines: Sequence[str]) -> bool:
    return any("as_years(" in ln or "from_years(" in ln for ln in lines)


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
            "layout='constrained')"] + _twin_lines(shown)
    for lines in draws:
        body += lines
    body += fig_lines
    body += ["", "    # fig.savefig('figure.png', dpi=300)   # to save it as a picture",
             "    plt.show()"]
    rest: List[str] = []
    for lines in readers:
        rest += ["", ""] + lines
    rest += ["", ""] + AXIS_HELPER
    if _wants_years(body):
        rest += ["", ""] + YEARS_HELPER
    if any("open_other(" in ln for lines in readers for ln in lines):
        from esdtools.export import export_code as X
        rest += ["", "", X._readers_source()]  # (a table, GRIB, NumPy ...: its reader)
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
            "layout='constrained')"] + [ln[4:] for ln in _twin_lines(shown)]
    for lines in draws:
        main += [ln[4:] if ln.startswith("    ") else ln for ln in lines]
    main += [ln[4:] if ln.startswith("    ") else ln for ln in fig_lines]
    main += ["plt.show()"]
    everything = sum(readers, []) + main + AXIS_HELPER
    helpers = list(AXIS_HELPER)
    if _wants_years(main):
        helpers += ["", ""] + YEARS_HELPER
        everything += YEARS_HELPER
    if any("open_other(" in ln for lines in readers for ln in lines):
        from esdtools.export import export_code as X
        helpers += ["", X._readers_source()]   # (a table, GRIB, NumPy ...: its reader)
    cells = [md("# Plot Studio figure\n\nExported from Plot Studio " + app_version
                + ": each layer's data read with xarray, then drawn with matplotlib."),
             code(_imports(everything + helpers)), code(helpers)]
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
