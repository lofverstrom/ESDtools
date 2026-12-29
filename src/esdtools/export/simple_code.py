"""
simple_code.py

Export > "Python script, simple": a short, plain script, for learning. It
reads the data and draws the plot with xarray, matplotlib and Cartopy, step
by step, with the usual calls (contourf, pcolormesh, contour, quiver,
colorbar, set_title) and a comment before each step. No Qt.

It is close to the plot on the Plot page, not an exact copy:

  * the map: its projection, view, land and ocean colors, coastlines,
    borders, lakes and rivers in their colors and widths, the gridlines in
    their color, width, pattern and places (their labels round the edge, in
    their size, color and weight), the frame's color and width, in
    Cartopy's plain calls (no labels inside the map or placed by hand, no
    relief images, cities, country colors or night shading);
  * the Overlays tab's markers, text, arrows and lines, the land or ocean
    drawn over the data, the axis titles and the legend (the shapes are
    left out);
  * each layer: drawn with the levels and colors Plot Studio used
    (levels as np.linspace when evenly spaced; a long colormap as the few
    colors it goes through), but with Cartopy's own drawing of curved and
    irregular grids, which may show seams or gaps that Plot Studio's
    own triangle meshes avoid;
  * the map, its colorbars and titles where Plot Studio put them and as
    it styled them, in plain matplotlib calls: the axes' and the colorbar's
    places on the figure (fig.add_axes), the colorbar's label, numbers, tick
    marks, words for ticks and outline; the titles' size, weight, color and
    gap; the gridline numbers' size; see-through layers; the arrows' heads
    and outlines and the reference arrow's label; the contour labels' size,
    color and decimals; barbs' and streamlines' widths, colors and sizes.
    Left out: hatching and minor ticks on the colorbar.

For an exact copy, Export > Python script, advanced (export_code.py). The
data are read exactly as there (the same readers, export_code.layer_loader,
with their pre-processing), so the numbers drawn are the same.

Borrowed: what is drawn is read from one recorded build of the figure
(render/figure.record_figure, as export_code does); the map's projection is
written by Projection Studio's projections.projection_expr. The arrows'
east/north to longitude/latitude step follows Plot Studio's
render/vectors.earth_to_map_components (Cartopy's convention for vectors
given with transform=PlateCarree():
https://scitools.org.uk/cartopy/docs/latest/reference/generated/cartopy.mpl.geoaxes.GeoAxes.html#cartopy.mpl.geoaxes.GeoAxes.quiver).
"""
from __future__ import annotations

import datetime
from typing import Any, Dict, List

import numpy as np

from esdtools.core import data_model as dm
from esdtools.core import map_bridge as mb
from esdtools.export import export_code as X
from esdtools.render import map_render as mr

#: Arrows: the keyword arguments of the recorded call kept in the simple script.
_QUIVER_KEYS = ("regrid_shape", "color", "scale", "width")
#: (And headwidth, headlength, an outline, pivot, angles, alpha: see _quiver_kw.)
_BARBS_KEYS = ("regrid_shape", "color", "length", "linewidth", "flagcolor")
#: A long colormap is written as the colors it goes through within this (0..1).
_CMAP_TOL = 4.0 / 255.0


def _alpha(r: Dict[str, Any]) -> str:
    """", alpha=0.8" for a see-through layer ("" when it is opaque)."""
    a = r.get("alpha")
    return f", alpha={X._num(a)}" if a is not None and float(a) < 1.0 else ""


def _forced(d) -> str:
    """", zorder=2.62" for a layer set On top or At the bottom (the Plot
    page's Drawing order), "" otherwise: matplotlib's own order is the
    plot's then."""
    s = getattr(d, "settings", None) or {}
    if (s.get("draw_order") or "auto") == "auto" or s.get("_zorder") is None:
        return ""
    return f", zorder={X._num(s['_zorder'])}"


def _quiver_kw(kw: Dict[str, Any]) -> Dict[str, Any]:
    """The recorded arrows' settings worth writing: matplotlib's own names,
    the defaults left out (an outline only when the arrows have one)."""
    out = {k: kw[k] for k in _QUIVER_KEYS if kw.get(k) is not None}
    for k, default in (("headwidth", 3.0), ("headlength", 5.0), ("headaxislength", 4.5),
                       ("pivot", "tail"), ("angles", "uv")):
        if kw.get(k) is not None and kw[k] != default:
            out[k] = kw[k]
    if kw.get("edgecolor") not in (None, "none") and float(kw.get("linewidth") or 0) > 0:
        out["edgecolor"], out["linewidth"] = kw["edgecolor"], kw["linewidth"]
    if kw.get("alpha") is not None and float(kw["alpha"]) < 1.0:
        out["alpha"] = kw["alpha"]
    return out


def colorbar_lines(bar: Dict[str, Any]) -> List[str]:
    """A recorded colorbar (render/colorbars.py) in plain matplotlib calls:
    where it is and how big, its label and numbers (size, weight, color), the
    tick marks, words for ticks, and its outline."""
    L = []
    w = L.append
    rect = [round(float(v), 4) for v in bar.get("rect") or []]
    w("    # The colorbar where Plot Studio put it: [left, bottom, width, height]")
    if len(rect) == 4:
        w(f"    cax = fig.add_axes({rect})")
        w(f"    cb = fig.colorbar(shading, cax=cax, orientation={bar['orientation']!r}, "
          f"extend={bar.get('extend', 'neither')!r})")
    else:
        w(f"    cb = fig.colorbar(shading, ax=ax, orientation={bar['orientation']!r}, "
          "shrink=0.8, pad=0.08)")
    marks = bar.get("marks") or {}
    words = marks.get("labels") or []
    if words:
        w(f"    cb.set_ticks({[float(v) for v, _t in words]!r}, "
          f"labels={[str(t) for _v, t in words]!r})")
    elif bar.get("ticks") is not None:
        w(f"    cb.set_ticks({[float(t) for t in bar['ticks']]!r})")
    if bar.get("label"):
        lk = bar.get("label_kw") or {}
        args = f"fontsize={X._num(lk.get('fontsize', 12.0))}"
        for k in ("fontweight", "fontstyle"):
            if lk.get(k) not in (None, "normal"):
                args += f", {k}={lk[k]!r}"
        if bar.get("color"):
            args += f", color={bar['color']!r}"
        w(f"    cb.set_label({X._safe(bar['label'])!r}, {args})")
    tick = f"labelsize={X._num(bar.get('tick_size', 10.0))}"
    if bar.get("tick_color"):
        tick += f", labelcolor={bar['tick_color']!r}"
    if marks:
        tick += (f", direction={marks.get('dir', 'out')!r}, "
                 f"length={X._num(marks.get('length', 3.5))}, "
                 f"width={X._num(marks.get('width', 0.8))}")
        if bar.get("mark_color"):
            tick += f", color={bar['mark_color']!r}"
        if marks.get("rotation"):
            tick += f", labelrotation={X._num(marks['rotation'])}"
    w(f"    cb.ax.tick_params({tick})")
    if marks.get("minor", "off") == "off":
        w("    cb.minorticks_off()")
    tk = bar.get("tick_kw") or {}
    if any(tk.get(k) not in (None, "normal", "") for k in ("fontweight", "fontstyle",
                                                         "fontfamily")):
        w("    for number in cb.ax.get_xticklabels() + cb.ax.get_yticklabels():")
        for k in ("fontweight", "fontstyle", "fontfamily"):
            if tk.get(k) not in (None, "normal", ""):
                w(f"        number.set_{k}({tk[k]!r})")
    if bar.get("outline"):
        w(f"    cb.outline.set_edgecolor({bar['outline']!r})")
    return L


def _levels(values) -> str:
    return X._arr(values)


def _cmap(r: Dict[str, Any], d) -> List[str]:
    """Lines that make `cmap` (a name, a list of colors, or bands)."""
    from matplotlib.colors import ListedColormap
    from esdtools.export.script_tidy import colormap_code

    cmap = r["cmap"]
    spec = d.settings.get("cmap")
    rev = bool(d.settings.get("reverse"))
    if d.settings.get("one_color"):
        color = d.settings["one_color"]
        return [f"    cmap = mcolors.ListedColormap([{color!r}])   # one color for every value"]
    if isinstance(cmap, ListedColormap) and (cmap.name == "from_list"
                                             or getattr(cmap, "_cp_boxes", False)):
        colors = [X._hex(c)[:7] for c in cmap.colors]
        return [f"    cmap = mcolors.ListedColormap({colors!r}){X.end_colors_code(d.settings)}"
                "   # one color per band"]
    ends = X.end_colors_code(d.settings)       # the colorbar's end flags, if chosen
    if isinstance(spec, dict) and spec.get("colors"):
        code = colormap_code(spec.get("name") or "custom", list(spec["colors"]),
                             tol=_CMAP_TOL, n_colors=256)
        return [f"    cmap = {code}" + (".reversed()" if rev else "") + ends]
    name = spec if isinstance(spec, str) else "viridis"
    name = name + ('_r' if rev and not name.endswith('_r') else '')
    if ends:
        return [f"    cmap = plt.get_cmap({name!r}){ends}   # its own end colors"]
    return [f"    cmap = {name!r}"]


def _norm(norm, levels_known: bool) -> str:
    """A norm worth writing (not the plain one contourf makes from the levels)."""
    name = type(norm).__name__
    if name == "Normalize" and levels_known:
        return ""
    if name in ("LogNorm", "SymLogNorm", "PowerNorm", "TwoSlopeNorm", "BoundaryNorm"):
        return X._norm_code(norm)
    if name == "Normalize":
        return f"mcolors.Normalize(vmin={X._num(norm.vmin)}, vmax={X._num(norm.vmax)})"
    return ""                                  # (a special norm: the plain one is close)


# ---------------------------------------------------------------------------
# The map
# ---------------------------------------------------------------------------
def _coord(v: float) -> str:
    """A map coordinate, written plainly: whole numbers for metres, a few
    decimals for degrees (a Plate Carree map's coordinates)."""
    v = float(v)
    return f"{round(v):d}" if abs(v) >= 1000 else f"{round(v, 4):g}"
def _map_lines(state: Dict[str, Any], fig_rec: Dict[str, Any], pj, cg) -> List[str]:
    c = state.get("content") or {}
    try:
        proj = pj.projection_expr(state["projection"], state.get("params") or {})
    except Exception:                          # noqa: BLE001 - an unknown projection
        proj = "ccrs.PlateCarree()"
    rect = fig_rec.get("ax_rect")
    if rect:
        # The map where Plot Studio put it on the figure: [left, bottom, width,
        # height] as fractions of the figure.
        L = [f"    ax = fig.add_axes({[round(float(v), 4) for v in rect]}, "
             f"projection={proj})"]
    else:
        L = [f"    ax = plt.axes(projection={proj})"]
    zoom, ox, oy = (float(state.get(k, d)) for k, d in (("zoom", 1.0), ("ox", 0.0), ("oy", 0.0)))
    default = abs(zoom - 1.0) < 1e-6 and abs(ox) < 1e-9 and abs(oy) < 1e-9
    xlim, ylim = fig_rec.get("xlim"), fig_rec.get("ylim")
    if default or not xlim or not ylim:
        L.append("    ax.set_global()")
    else:
        # The view exactly as on the Plot page: its edges in the map's own
        # coordinates (a longitude/latitude box can't say a zoomed view on a
        # globe, nor one with a pole in it, so it isn't used).
        L += ["    # The view: its edges in the map's own coordinates (for most maps, metres",
              "    # from the map's centre), as zoomed on the Plot page",
              f"    ax.set_xlim({_coord(xlim[0])}, {_coord(xlim[1])})",
              f"    ax.set_ylim({_coord(ylim[0])}, {_coord(ylim[1])})"]
    pal = {"land": "#F1EDE4", "ocean": "#D7E7F3"}
    try:
        pal = cg.palette(c)
        scale = cg.line_scale(c)
    except Exception:                          # noqa: BLE001 - a map state from elsewhere
        scale = "110m"

    def style(feature: str):
        try:
            return cg.line_style(c, feature)
        except Exception:                      # noqa: BLE001
            return ("#555555" if feature == "gridlines" else "#2F2F2F"), 0.6
    background = c.get("background", "fill")
    if background == "fill":
        try:
            land, ocean = cg.fill_color(c, "land"), cg.fill_color(c, "ocean")
        except Exception:                      # noqa: BLE001
            land, ocean = pal.get("land", "#F1EDE4"), pal.get("ocean", "#D7E7F3")
        for name, color in (("OCEAN", ocean), ("LAND", land)):
            if color and str(color).lower() != "none":
                L.append(f"    ax.add_feature(cfeature.{name}, facecolor={color!r}, zorder=0)")
    elif background == "relief":
        L.append("    ax.stock_img()   # a picture of the Earth's relief")
    for key, feature in (("coastlines", None), ("borders", "BORDERS"), ("lakes", "LAKES"),
                         ("rivers", "RIVERS")):
        if not c.get(key, key == "coastlines"):
            continue
        color, width = style(key)
        if feature is None:
            L.append(f"    ax.coastlines(resolution={scale!r}, color={color!r}, "
                     f"linewidth={width:g})")
        else:
            face = ""
            if feature == "LAKES":
                try:
                    face = cg.lake_face(c)              # (the ocean's color, or none)
                except Exception:                      # noqa: BLE001
                    face = "none"
            L.append(f"    ax.add_feature(cfeature.{feature}.with_scale({scale!r}), "
                     f"edgecolor={color!r}, linewidth={width:g}"
                     + (f", facecolor={face!r}" if feature == "LAKES" else "") + ")")
    if c.get("gridlines", True):
        L += _gridline_lines(c, pal, style, cg)
    L += _frame_lines(c, pal, cg)
    try:
        marked = cg.marked_on(c)
    except Exception:                          # noqa: BLE001 - a map state from elsewhere
        marked = []
    for line in marked:                        # lines of interest (the Arctic Circle...)
        L += ["    " + text for text in cg.marked_line_code(line, "ax")]
    return L


def _gridline_lines(c: Dict[str, Any], pal, style, cg) -> List[str]:
    """The gridlines as on the Plot page: their color, width, pattern and
    see-through-ness, where they go (chosen by hand or Cartopy's), on top of
    the data or not; their labels' sides, size, color and weight."""
    color, width = style("gridlines")
    try:
        spec = cg.line_spec(c, "gridlines")
        grid = cg.grid_spec(c)
        alpha = cg.GRID_ALPHA[cg.resolve_style(c.get("style", "light"))] \
            if not spec.get("color") else 1
    except Exception:                          # noqa: BLE001 - a map state from elsewhere
        spec, grid, alpha = {"style": "--"}, {"mode": "auto", "top": False}, 0.4
    labels = bool(c.get("labels", True))
    try:
        ls = cg.label_spec(c) if labels else {}
    except Exception:                          # noqa: BLE001 - matplotlib's own then
        ls = {}
    edges = labels and ls.get("place", "edges") == "edges"
    L = ["    # Gridlines" + (" and their labels" if edges else "")]
    extra = ", zorder=5" if grid.get("top") else ""
    L.append(f"    gl = ax.gridlines(draw_labels={edges}, color={color!r}, "
             f"linewidth={width:g}, linestyle={spec.get('style', '--')!r}, "
             f"alpha={X._num(alpha)}{extra})")
    if grid.get("mode") == "manual":
        L.append(f"    gl.xlocator = mticker.FixedLocator({[float(v) for v in grid['lons']]!r})")
        L.append(f"    gl.ylocator = mticker.FixedLocator({[float(v) for v in grid['lats']]!r})")
    if edges:
        sides = ls.get("sides") or {}
        for side in ("top", "right", "bottom", "left"):
            if sides.get(side, True) is False:
                L.append(f"    gl.{side}_labels = False")
        look = {"size": ls.get("size"), "color": ls.get("color") or pal.get("label")}
        if ls.get("weight") not in (None, "normal"):
            look["weight"] = ls["weight"]
        look = {k: v for k, v in look.items() if v}
        if look:
            L.append(f"    gl.xlabel_style = gl.ylabel_style = {look!r}   # the labels' look")
    elif labels:
        L.append("    # (The labels inside the map, on lines or placed by hand are left out:")
        L.append("    # Export > Python script, advanced, draws them.)")
    return L


def _frame_lines(c: Dict[str, Any], pal, cg) -> List[str]:
    """The map's plain frame in its color and width (an alternating frame
    is drawn as a plain one here)."""
    try:
        e = cg.edge_spec(c)
    except Exception:                          # noqa: BLE001
        return []
    if e.get("frame") == getattr(cg, "NO_FRAME", "none"):
        return ["    ax.spines['geo'].set_visible(False)   # no frame round the map"]
    color = e.get("outline_color") or pal.get("outline")
    width = e.get("outline_width")
    if not color and not width:
        return []
    L = ["    # The map's frame"]
    if color:
        L.append(f"    ax.spines['geo'].set_edgecolor({color!r})")
    if width:
        L.append(f"    ax.spines['geo'].set_linewidth({X._num(width)})")
    return L


def _annotation_lines(items: List[Dict[str, Any]]) -> List[str]:
    """The Overlays tab's markers, text, arrows and lines in plain calls
    (the shapes: rectangles, ovals, circles, polygons, are left out)."""
    L: List[str] = []
    left = 0
    for it in items:
        if not it.get("visible", True) or it.get("grid"):
            continue
        k, pts = it["kind"], it.get("points") or []
        if k == "marker" and pts:
            x, y = pts[0]
            L.append(f"    ax.plot({X._num(x)}, {X._num(y)}, marker={it.get('marker', 'o')!r}, "
                     f"markersize={X._num(it.get('msize', 9))}, color={it.get('color')!r}, "
                     f"markeredgecolor={it.get('edge')!r}, transform=ccrs.PlateCarree(), "
                     "zorder=7)")
            if it.get("label"):
                L.append(f"    ax.text({X._num(x)}, {X._num(y)}, "
                         f"{'   ' + X._safe(it['label'])!r}, va='center', "
                         f"fontsize={X._num(it.get('label_size', 10))}, "
                         f"color={it.get('label_color')!r}, transform=ccrs.PlateCarree(), "
                         "zorder=7)")
        elif k == "text" and pts:
            x, y = pts[0]
            extra = ", fontweight='bold'" if it.get("bold") else ""
            extra += ", fontstyle='italic'" if it.get("italic") else ""
            if it.get("rotation"):
                extra += f", rotation={X._num(it['rotation'])}"
            L.append(f"    ax.text({X._num(x)}, {X._num(y)}, {X._safe(it.get('text', ''))!r}, "
                     f"fontsize={X._num(it.get('fontsize', 12))}, color={it.get('color')!r}, "
                     f"ha={it.get('align', 'center')!r}, va='center'{extra}, "
                     "transform=ccrs.PlateCarree(), zorder=7)")
        elif k == "arrow" and len(pts) == 2:
            (x0, y0), (x1, y1) = pts
            L.append("    # (annotate in longitude and latitude: Cartopy's way, from its gallery)")
            L.append(f"    ax.annotate('', xy=({X._num(x1)}, {X._num(y1)}), "
                     f"xytext=({X._num(x0)}, {X._num(y0)}), "
                     "xycoords=ccrs.PlateCarree()._as_mpl_transform(ax), "
                     f"arrowprops=dict(arrowstyle='->', color={it.get('color')!r}, "
                     f"linewidth={X._num(it.get('width', 1.5))}), zorder=7)")
        elif k == "line" and len(pts) >= 2:
            xs = "[" + ", ".join(X._num(p[0]) for p in pts) + "]"
            ys = "[" + ", ".join(X._num(p[1]) for p in pts) + "]"
            L.append(f"    ax.plot({xs}, {ys}, "
                     f"color={it.get('edge')!r}, linewidth={X._num(it.get('width', 1.5))}, "
                     f"linestyle={it.get('style', '-')!r}, "
                     f"transform=ccrs.{'Geodetic' if it.get('great_circle') else 'PlateCarree'}(), "
                     "zorder=7)")
        else:
            left += 1
    if L:
        L.insert(0, "    # Overlays: markers, text, arrows and lines (in longitude, latitude)")
    if left:
        L.append(f"    # ({left} shape{'s' if left > 1 else ''} left out: Export > Python script, "
                 "advanced, draws them)")
    return L


# ---------------------------------------------------------------------------
# The script
# ---------------------------------------------------------------------------
def sections(fig_rec: Dict[str, Any], state: Dict[str, Any], calls: List[Dict[str, Any]],
             order: Dict[int, int], needs: set, pj, cg, fetch: str = "load_layer_{k}()",
             fetch_each: bool = False) -> List[Dict[str, Any]]:
    """The drawing, in parts: the map, then each thing drawn (a layer's
    shading, lines or arrows, missing data, an outline), then the titles;
    each {"key", "title", "layer", "lines"}, the lines indented for main().
    `fetch` is how a layer's data is had ("load_layer_{k}()", or a notebook's
    "layer_{k}"); `fetch_each`: in every part that draws it, not just the first."""
    out: List[Dict[str, Any]] = []
    body: List[str] = []
    w = body.append

    def section(key: str, title: str, layer=None):
        nonlocal body, w
        body = []
        w = body.append
        out.append(dict(key=key, title=title, layer=layer, lines=body))

    section("map", "The map")
    if fig_rec.get("font_family"):
        w(f"    plt.rcParams['font.family'] = {fig_rec['font_family']!r}   # the figure's font")
    w("    # A figure with a map")
    face = str(fig_rec.get("facecolor") or "#ffffff")
    w(f"    fig = plt.figure(figsize=({X._num(round(fig_rec['size'][0], 1))}, "
      f"{X._num(round(fig_rec['size'][1], 1))})"
      + (f", facecolor={face!r}" if face.lower() not in ("#ffffff", "white", "w") else "")
      + ")")
    body += _map_lines(fig_rec.get("state") or state, fig_rec, pj, cg)
    current = 0                                # the layer whose data lon, lat, z are
    step = 0
    for r in calls:
        c = r["call"]
        if c == "missing_under":
            section("missing", "Missing data")
            w("")
            w("    # Missing data (and beyond the grid): the whole map in this color, under")
            w("    # the data")
            w(f"    ax.add_patch(plt.Rectangle((0, 0), 1, 1, transform=ax.transAxes, "
              f"facecolor={r['color']!r}, edgecolor='none', zorder=0.5))")
            continue
        if c == "outline":
            section("outline", "The data's outer edge")
            w("    # A line along the data's outer edge (see draw_outline below)")
            w(f"    draw_outline(ax, lon, lat, z, color={r['color']!r}, "
              f"linewidth={X._num(r['width'])}, cyclic={bool(r['cyclic'])}"
              + (", centers=True)" if r.get("centers") else ")"))
            continue
        if c == "overlay":
            section("overlay", f"The {r['which']} over the data")
            w("")
            w(f"    # The {r['which']} in one color, over the data")
            w(f"    ax.add_feature(cfeature.{'LAND' if r['which'] == 'land' else 'OCEAN'}"
              f".with_scale({r['scale']!r}), facecolor={r['color']!r}, edgecolor='none', "
              f"zorder={X._num(r['zorder'])})")
            continue
        if c == "regions":
            from esdtools.render import region_outlines
            lines = region_outlines.code_lines(r["settings"])
            if lines:
                section("regions", "Standard regions")
                w("")
                body += ["    " + ln for ln in lines]
            continue
        if c == "annotations":
            lines = _annotation_lines(r["items"])
            if lines:
                section("annotations", "Overlays")
                w("")
                body += lines
            continue
        if c not in ("filled", "gridded", "contour", "quiver", "barbs", "streamplot"):
            continue
        d = r["layer"]
        k = order.get(d.index, 0)
        step += 1
        section(c, f"{d.name}: {X.KIND_WORDS.get(c, c)}", d)
        w("")
        w(f"    # {X.one_line(d.name)}: {X.KIND_WORDS.get(c, c)}")
        if k != current or fetch_each:
            current = k
            if c in ("quiver", "barbs", "streamplot"):
                w(f"    lon, lat, u, v = {fetch.format(k=k)}")
            else:
                w(f"    lon, lat, z = {fetch.format(k=k)}")
        if c in ("filled", "gridded"):
            body += _cmap(r, d)
            norm = _norm(r["norm"], c == "filled")
            if c == "filled":
                w(f"    levels = {_levels(r['levels'])}")
                args = f"levels=levels, cmap=cmap, extend={r['extend']!r}" + _alpha(r) + \
                    _forced(d)
                if norm:
                    w(f"    norm = {norm}")
                    args += ", norm=norm"
                if d.grid == "unstructured":
                    w("    xy = ax.projection.transform_points(ccrs.PlateCarree(), lon, lat)")
                    w(f"    shading = ax.tricontourf(xy[:, 0], xy[:, 1], z, {args})")
                else:
                    if r.get("cyclic") and d.grid == "regular":
                        needs.add("cyclic")
                        w("    z, lon = add_cyclic_point(z, coord=lon)   # no gap at 360°")
                    w(f"    shading = ax.contourf(lon, lat, z, {args}, "
                      "transform=ccrs.PlateCarree())")
            else:
                args = "cmap=cmap" + _alpha(r) + _forced(d)
                if norm:
                    w(f"    norm = {norm}")
                    args += ", norm=norm"
                if r.get("dots"):
                    body += _dot_lines(r, d, k, fetch, args)
                    current = -1               # (lon, lat, z are the dots' now)
                elif d.grid == "unstructured":
                    w(f"    shading = ax.scatter(lon, lat, c=z, s=4, {args}, "
                      "transform=ccrs.PlateCarree())")
                else:
                    w(f"    shading = ax.pcolormesh(lon, lat, z, shading='auto', {args}, "
                      "transform=ccrs.PlateCarree())")
            bar = r.get("bar")
            if bar:
                body += colorbar_lines(bar)
        elif c == "contour":
            st = r["style"]
            w(f"    levels = {_levels(r['levels'])}")
            styles = set(st.get("linestyles") or ["-"])
            extra = "" if len(styles) > 1 else f", linestyles={next(iter(styles))!r}"
            alpha = float(st.get("alpha", 1.0) or 1.0)
            extra += f", alpha={X._num(alpha)}" if alpha < 1.0 else ""
            extra += _forced(d)
            w(f"    lines = ax.contour(lon, lat, z, levels=levels, colors={st['colors']!r}, "
              f"linewidths={X._num(st['linewidths'])}{extra}, transform=ccrs.PlateCarree())")
            if len(styles) > 1:
                w("    # (negative values dashed: matplotlib's way for one-color lines)")
            if r.get("labels"):
                lo = r.get("label_opts") or {}
                args = f"fontsize={X._num(lo.get('size', r.get('label_size', 7.0)))}"
                if lo.get("color"):
                    args += f", colors={lo['color']!r}"
                if lo.get("decimals") is not None:
                    args += f", fmt='%.{int(lo['decimals'])}f'"
                if lo.get("inline") is False:
                    args += ", inline=False"
                if int(lo.get("every") or 1) > 1:
                    w(f"    labelled = lines.levels[::{int(lo['every'])}]   # one line in "
                      f"{int(lo['every'])} labelled")
                    args = "labelled, " + args
                w(f"    ax.clabel(lines, {args})")
        else:
            if d.grid == "regular" and np.ndim(d.lon) == 1:
                w("    lon, lat = np.meshgrid(lon, lat)")
            w("    lon = (lon + 180) % 360 - 180   # longitudes from -180 to 180")
            w("    # Cartopy takes arrows as steps in longitude and latitude: an eastward")
            w("    # speed is stretched by 1 / cos(latitude), then the length put back")
            w("    speed = np.hypot(u, v)")
            w("    u = u / np.cos(np.deg2rad(lat))")
            w("    with np.errstate(invalid='ignore'):   # (no warning where there's no wind)")
            w("        stretch = speed / np.hypot(u, v)")
            w("    u, v = u * stretch, v * stretch")
            kw = r.get("kw") or {}
            if c == "quiver":
                keep = _quiver_kw(kw)
                if _forced(d):
                    keep["zorder"] = d.settings["_zorder"]
                w("    arrows = ax.quiver(lon, lat, u, v, transform=ccrs.PlateCarree(),")
                w(f"                       {X._kw(keep)})")
                key = r.get("key")
                if key:
                    kkw = {k_: v_ for k_, v_ in (key.get("kw") or {}).items()
                           if k_ in ("labelpos", "labelcolor", "fontproperties", "color")}
                    w(f"    ax.quiverkey(arrows, {X._num(key['x'])}, {X._num(key['y'])}, "
                      f"{X._num(key['value'])}, {X._safe(key['label'])!r}, "
                      f"coordinates='axes', {X._kw(kkw)})" if kkw else
                      f"    ax.quiverkey(arrows, {X._num(key['x'])}, {X._num(key['y'])}, "
                      f"{X._num(key['value'])}, {X._safe(key['label'])!r}, "
                      "coordinates='axes')")
            elif c == "barbs":
                keep = {k_: kw[k_] for k_ in _BARBS_KEYS if kw.get(k_) is not None}
                if keep.get("flagcolor") == keep.get("color"):
                    keep.pop("flagcolor")
                if kw.get("alpha") is not None and float(kw["alpha"]) < 1.0:
                    keep["alpha"] = kw["alpha"]
                if _forced(d):
                    keep["zorder"] = d.settings["_zorder"]
                w(f"    ax.barbs(lon, lat, u, v, transform=ccrs.PlateCarree(), {X._kw(keep)})")
            else:
                keep = {k_: kw[k_] for k_ in ("color", "density", "linewidth", "arrowsize")
                        if kw.get(k_) is not None}
                if _forced(d):
                    keep["zorder"] = d.settings["_zorder"]
                alpha = float(r.get("alpha", 1.0) or 1.0)
                w(f"    {'flow = ' if alpha < 1 else ''}ax.streamplot(lon, lat, u, v, "
                  f"transform=ccrs.PlateCarree(), {X._kw(keep)})")
                if alpha < 1:
                    w(f"    flow.lines.set_alpha({X._num(alpha)})   # see-through")
                    w(f"    flow.arrows.set_alpha({X._num(alpha)})")
    titles = [r for r in calls if r["call"] == "title"]
    if titles:
        section("titles", "Titles")
        w("")
        w("    # Titles")
        for r in titles:
            kw = r.get("kw") or {}
            args = f"loc={kw.get('loc', 'center')!r}"
            if kw.get("fontsize"):
                args += f", fontsize={X._num(kw['fontsize'])}"
            if kw.get("fontweight") not in (None, "normal"):
                args += f", fontweight={kw['fontweight']!r}"
            if kw.get("color"):
                args += f", color={kw['color']!r}"
            if kw.get("pad") is not None:
                args += f", pad={X._num(round(float(kw['pad']), 1))}"
            w(f"    ax.set_title({X._safe(r['text'])!r}, {args})")
    texts = [r for r in calls if r["call"] == "figtext"]
    if texts:
        section("axis_titles", "Axis titles")
        w("")
        w("    # The axis titles, where Plot Studio put them on the figure")
        for r in texts:
            x, y = r["xy"]
            w(f"    fig.text({X._num(x)}, {X._num(y)}, {X._safe(r['text'])!r}, {X._kw(r['kw'])})")
    for r in calls:
        if r["call"] == "legend":
            from esdtools.render import legend as lg
            section("legend", "Legend")
            w("")
            w("    # The legend: the layers' Legend labels")
            for line in lg.code_lines(r["entries"], r["legend"], r["text"], r["face"],
                                      r["edge"]):
                w("    " + line)
    return out


def import_lines(needs: set, body: List[str], modules: List[str]) -> List[str]:
    """The script's imports: the usual ones, and those `needs` and `body` ask for."""
    out: List[str] = []
    a = out.append
    if "datetime" in needs:
        a("import datetime")
        a("")
    if any("os.path." in ln for ln in body):
        a("import os")                         # (the data's paths: core/private_paths.py)
    a("import numpy as np")
    a("import xarray as xr")
    a("import matplotlib.pyplot as plt")
    a("import matplotlib.colors as mcolors")
    a("import cartopy.crs as ccrs")
    a("import cartopy.feature as cfeature")
    if any("mticker." in line for line in body):
        a("import matplotlib.ticker as mticker")
    if "cyclic" in needs:
        a("from cartopy.util import add_cyclic_point")
    if any("LineString(" in line for line in body):    # marked latitude/longitude lines
        a("from shapely.geometry import LineString")
    if any("patheffects." in line for line in body):   # (the standard regions' acronyms)
        a("import matplotlib.patheffects as patheffects")
    for module in modules:
        a(f"import {module}  # noqa: F401  (adds its colormaps to matplotlib)")
    return out


def record(state: Dict[str, Any], shown: List[mr.LayerData], opts: Dict[str, Any],
           width_in: float, height_in: float):
    """(the figure's record, the calls drawn): one recorded build of the figure
    (render/figure.record_figure), thinned to at most RECORD_POINTS (every
    point would be drawn only to be thrown away; the levels and colors come
    from the whole field)."""
    full_opts = dict(mr.options_for(opts), thin=False, stride=mr.record_stride(shown))
    log = mr.record_figure(state, shown, int(width_in * 100), int(height_in * 100), 100.0,
                           full_opts)
    fig_rec = next(r for r in log if r["call"] == "figure")
    return fig_rec, [r for r in log if r["call"] != "figure"]


def cmap_modules(calls: List[Dict[str, Any]]) -> List[str]:
    """Packages whose colormaps the layers use (cmocean, cmcrameri ...)."""
    return sorted({mr.cmap_package(getattr(r.get("layer"), "settings", {}).get("cmap"))
                   for r in calls if r.get("layer") is not None
                   and isinstance(r["layer"].settings.get("cmap"), str)} - {None})


#: A dots layer's other variables, as the script names their readers.
DOT_AUX = (("dot_size_var", "size"), ("dot_filter_var", "filter"))


def dot_aux_specs(specs: List[dm.LayerSpec], order: Dict[int, int]):
    """[(k, "size" | "filter", spec)]: the variables a dots layer is sized or
    filtered by, each read as the layer is (its step, its level), but raw
    (in its file's units, no Pre-process), as Plot Studio reads them."""
    import copy
    out = []
    for index, k in order.items():
        spec = specs[index]
        s = spec.settings or {}
        if spec.combine or spec.plot_type != "gridded" or s.get("cells") != "dots":
            continue
        for key, suffix in DOT_AUX:
            name = str(s.get(key) or "")
            if not name or name == "@layer":        # (the layer's own values: z)
                continue
            aux = copy.deepcopy(spec)
            aux.variable, aux.processing, aux.settings = name, {}, {}
            aux.name = f"{spec.name}: {name}"
            out.append((k, suffix, aux))
    return out


def _dot_lines(r: Dict[str, Any], d, k: int, fetch: str, args: str) -> List[str]:
    """The dots (Grid cells › Dots), as Plot Studio draws them: sized by another
    variable (with a key of sizes), only those a filter lets through, and the
    labels Plot Studio placed (none covering another)."""
    dt = r["dots"]
    L = ["    # A dot of its value's color at each point"]
    if d.grid == "regular":
        L.append("    lon, lat = np.meshgrid(lon, lat)")
    L.append("    lon, lat, z = (np.ravel(a).astype(float) for a in (lon, lat, z))")
    L.append("    keep = np.isfinite(z) & np.isfinite(lon) & np.isfinite(lat)")
    size = dt.get("size")
    if size:
        by = "its own values" if size["var"] == "@layer" else size["var"]
        L += [f"    # Sized by {by}: the dot's area grows with the value, from "
              f"{X._num(size['min'])} pt",
              f"    # across at its lowest ({X._num(size['lo'])}) to "
              f"{X._num(size['max'])} pt at its highest ({X._num(size['hi'])})",
              ("    size_by = z.copy()                  # (the values drawn)"
               if size["var"] == "@layer" else
               f"    _, _, size_by = {fetch.format(k=f'{k}_size')}"),
              "    size_by = np.ravel(size_by).astype(float)",
              "    keep &= np.isfinite(size_by)",
              f"    frac = np.clip((size_by - {X._num(size['lo'])}) / "
              f"({X._num(size['hi'])} - {X._num(size['lo'])}), 0, 1)"
              if size["hi"] > size["lo"] else "    frac = np.full(z.shape, 0.5)",
              f"    sizes = np.sqrt({X._num(size['min'])} ** 2 + frac * "
              f"({X._num(size['max'])} ** 2 - {X._num(size['min'])} ** 2))"]
    else:
        L.append(f"    sizes = np.full(z.shape, {X._num(dt['size'])})")
    flt = dt.get("filter")
    if flt:
        op = "<=" if flt["op"] == "<=" else ">="
        L += [f"    # Only where {flt['var']} {op} {X._num(flt['value'])}",
              f"    _, _, only = {fetch.format(k=f'{k}_filter')}",
              "    with np.errstate(invalid='ignore'):",
              f"        keep &= np.ravel(only).astype(float) {op} {X._num(flt['value'])}"]
    L += ["    big_first = np.argsort(-sizes[keep], kind='stable')   # small dots on top",
          "    lon, lat, z, sizes = (a[keep][big_first] for a in (lon, lat, z, sizes))",
          f"    shading = ax.scatter(lon, lat, c=z, s=sizes ** 2, marker={dt['marker']!r}, "
          f"edgecolors={dt['edge']!r}, linewidths={X._num(dt['width'])}, {args}, "
          "transform=ccrs.PlateCarree())"]
    if size and size.get("key", True):
        from esdtools.render.fields import dot_diameters, nice_sizes, _label_text
        vals = nice_sizes(size["lo"], size["hi"])
        dia = [float(dot_diameters([v], size["lo"], size["hi"], size["min"], size["max"])[0])
               for v in vals]
        rows = ", ".join(f"({_label_text(v)!r}, {X._num(round(x, 2))})"
                         for v, x in zip(vals, dia, strict=True))
        L += ["    # A key of the sizes, in the map's lower left corner",
              "    from matplotlib.lines import Line2D",
              f"    handles = [Line2D([], [], linestyle='none', marker={dt['marker']!r}, "
              "markersize=size, markerfacecolor='#BFC6D1',",
              "                      markeredgecolor='#4B5B73', markeredgewidth=0.8, "
              "label=text)",
              f"               for text, size in [{rows}]]",
              f"    key = ax.legend(handles=handles, title={(size.get('label') or size['var'])!r}, "
              "loc='lower left', fontsize=8,",
              f"                    title_fontsize=8, labelspacing={X._num(round(max(0.6, size['max'] / 28.0), 2))}, "
              "framealpha=0.85)",
              "    ax.add_artist(key)"]
    labels = dt.get("labels")
    if labels and labels.get("items"):
        rows = [f"        ({it['lon']:.4f}, {it['lat']:.4f}, {it['text']!r}, {it['ha']!r}, "
                f"{it['va']!r}, {X._num(round(it['dx'], 1))}, {X._num(round(it['dy'], 1))}),"
                for it in labels["items"]]
        L += ["    # The labels as Plot Studio placed them (beside their dots, none covering "
              "another)",
              "    labels = ["] + rows + [
              "    ]",
              "    for x, y, text, ha, va, dx, dy in labels:",
              "        ax.annotate(text, (x, y), xycoords=ccrs.PlateCarree()._as_mpl_transform(ax),",
              f"                    xytext=(dx, dy), textcoords='offset points', ha=ha, va=va, "
              f"fontsize={X._num(labels['size'])},",
              f"                    color={labels['color']!r})"]
    return L


def script(state: Dict[str, Any], specs: List[dm.LayerSpec], shown: List[mr.LayerData],
           opts: Dict[str, Any], store: dm.DatasetStore, width_in: float, height_in: float,
           app_version: str = "") -> str:
    """The simple script, as text (see the module)."""
    pj, cg = mb.load()
    fig_rec, calls = record(state, shown, opts, width_in, height_in)

    needs: set = set()
    loaders: List[str] = []
    order: Dict[int, int] = {}
    order = X.plan_loaders(shown, specs)
    for index, k in order.items():
        loaders += ["", ""] + X.any_loader(k, specs[index], store, needs, specs, order)
    for k, suffix, aux in dot_aux_specs(specs, order):
        loaders += ["", ""] + X.any_loader(f"{k}_{suffix}", aux, store, needs, specs, order)
    modules = cmap_modules(calls)

    body: List[str] = []
    w = body.append
    w("def main():")
    for sec in sections(fig_rec, state, calls, order, needs, pj, cg):
        body += sec["lines"]
    w("")
    w("    # fig.savefig('figure.png', dpi=300)   # to save it as a picture")
    w("    plt.show()")

    out: List[str] = []
    a = out.append
    now = datetime.datetime.now()
    title = " · ".join(t for t in mr.title_texts(opts)) or "Plot Studio figure"
    a("#!/usr/bin/env python3")
    a('"""')
    a(title)
    a("")
    a(f"A simple script exported from Plot Studio {app_version} on {now:%Y-%m-%d %H:%M}.")
    a("It reads the data and draws the plot with xarray, matplotlib and Cartopy,")
    a("step by step: main() first, then the functions that read each layer's data.")
    a("It is close to the plot in Plot Studio, not an exact copy; for that, use")
    a("Export > Python script, advanced.")
    a('"""')
    out += import_lines(needs, body, modules)
    a("")
    a("")
    out += body
    out += X.loader_helpers(needs)
    if any("open_other(" in ln for ln in loaders):
        out += ["", X._readers_source()]      # (a table, GRIB, NumPy ...: its reader)
    if any(r["call"] == "outline" for r in calls):
        out += X.outline_helpers()
    while loaders and not loaders[0].strip():
        loaders.pop(0)
    out += ["", "", "# --- Reading each layer's data (as Plot Studio does) ---"] + loaders
    out += ["", "", 'if __name__ == "__main__":', "    main()", ""]
    from esdtools.export.script_tidy import pep8_spacing, prune_unused
    return pep8_spacing(prune_unused("\n".join(out)))
