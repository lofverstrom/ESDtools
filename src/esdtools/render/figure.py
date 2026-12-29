"""
figure.py

The whole figure: build_figure puts the map, the layers, the land and
ocean fills, the overlays, titles, axis titles and colorbars together, and
centers the map in the room left over.

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

from collections import OrderedDict

import math
import re
import threading
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from esdtools.core import map_bridge as mb
from esdtools.core import perf
from esdtools.core import timeline
from esdtools.core.unit_text import shown as shown_units
from esdtools.render.defaults import (
    bare_state, cbar_geometry, key_bands, options_for, OVERLAY_ZORDER, POINTS_PER_PIXEL,
    _text_kw, text_part, title_gap, title_side_gap, ylabel_rotation,
)
from esdtools.render.layer_data import LayerData
from esdtools.render.levels import fill_units
from esdtools.render.grids import view_box, view_subset
from esdtools.render.recording import _REC, _rec
from esdtools.render.colorbars import (
    _Bar, _bar_for, _cbar_scale, cbar_text_room, _place_colorbars,
)
from esdtools.render.fields import _draw_contour, _draw_field, draw_order
from esdtools.render.vectors import _draw_vector


def overlay_colors(state: Dict[str, Any], opts: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """{'land': color or None, 'ocean': ...}: the fills drawn over the data."""
    _pj, cg = mb.load()
    ov = options_for(opts)["overlay"]
    out: Dict[str, Optional[str]] = {}
    for which in ("land", "ocean"):
        # The Map tab's land and ocean colors, unless the options name one.
        color = ov.get(f"{which}_color") or cg.fill_color(state["content"], which)
        out[which] = color if ov.get(which) and color and color != "none" else None
    return out


def _draw_overlay(ax, state: Dict[str, Any], opts: Dict[str, Any]):
    colors = overlay_colors(state, opts)
    if not any(colors.values()):
        return
    import cartopy.feature as cfeature

    scale = state["content"].get("scale", "110m")
    features = {"land": cfeature.LAND, "ocean": cfeature.OCEAN}
    for which, color in colors.items():
        if color:
            ax.add_feature(features[which].with_scale(scale), facecolor=color,
                           edgecolor="none", zorder=OVERLAY_ZORDER)
            _rec({"call": "overlay", "which": which, "color": color, "scale": scale,
                  "zorder": OVERLAY_ZORDER})


# ---------------------------------------------------------------------------
# Overlays tab: markers, text, arrows and shapes (see overlays.py)
# ---------------------------------------------------------------------------
def _draw_annotations(ax, opts: Dict[str, Any]) -> None:
    from esdtools.render import overlays as ov
    items = ov.normalize_all(opts.get("annotations"))
    if not items:
        return
    ov.draw_all(ax, items)
    _rec({"call": "annotations", "items": items})


#: Points of extra room on the map's right, so a gridline label at its right
#: end is never cut by the figure's edge (on screen and in saved figures).
RIGHT_AIR = 4.0


def _center_map(ax, room: Dict[str, float]) -> None:
    """Move the map (at its drawn size, after its aspect is applied) to the
    middle of the figure, both ways, as far as the room its titles, labels
    and colorbars need allows. A map narrower (or shorter) than the space
    kept for it would otherwise sit in the middle of that space, which is
    off-center whenever one side needs more room than the other."""
    pos = ax.get_position()
    w, h = pos.width, pos.height

    def place(size, now, lo, hi):
        want = (1.0 - size) / 2.0
        if lo > hi + 1e-9:
            return now                         # no slack: leave it
        return min(max(want, lo), hi)

    lo_x = room["left"]
    hi_x = 1.0 - room["right"] - room["a_v"] * w - room["t_v"] - w
    lo_y = room["below"] + room["a_h"] * h + room["t_h"]
    hi_y = 1.0 - room["above"] - h
    x0 = place(w, pos.x0, lo_x, hi_x)
    y0 = place(h, pos.y0, lo_y, hi_y)
    if abs(x0 - pos.x0) > 1e-6 or abs(y0 - pos.y0) > 1e-6:
        ax.set_position([x0, y0, w, h])
        ax.apply_aspect()


def build_figure(state: Dict[str, Any], layers: Sequence[LayerData],
                 width_px: int, height_px: int, dpi: float = 100.0,
                 opts: Optional[Dict[str, Any]] = None, fast: int = 0,
                 skip: Optional[set] = None, parts: Optional[Dict[str, Any]] = None,
                 into=None, bars_out: Optional[list] = None):
    """A Figure with the map and every layer (see _build_figure), its text
    checked: a title or label whose LaTeX matplotlib can't read is shown as
    typed instead of stopping the whole figure (text_notes() says which).

    `into`: a matplotlib SubFigure to draw into instead of a new Figure (a
    panel of a multi-panel figure, composer.py); width_px x height_px at
    `dpi` is then that panel's size. Everything is laid out in its own
    coordinates, so a panel is the figure exactly as it would be alone.

    `bars_out`: a list that gets the layers' colorbars (colorbars._Bar, with
    their mappables) instead of their being placed, and no room is kept for
    them: a multi-panel figure draws one shared colorbar of its own."""
    layers = draw_order(layers)                # ("On top", "At the bottom")
    fig = _build_figure(state, layers, width_px, height_px, dpi, opts, fast, skip, parts,
                        into, bars_out)
    guard_text(fig)
    return fig


# ---------------------------------------------------------------------------
# Text with LaTeX that doesn't parse
# ---------------------------------------------------------------------------
_TEXT = threading.local()
_MATH_OK: Dict[str, str] = {}          # text -> "" (fine) or why not


def _math_problem(t) -> str:
    """"" when the text's $...$ parts parse, else matplotlib's reason."""
    raw = t.get_text()
    if raw in _MATH_OK:
        return _MATH_OK[raw]
    why = ""
    try:
        # Line by line, as matplotlib draws them (a line break inside the
        # LaTeX parser is a missing glyph: "Font 'default' does not have a
        # glyph for '\n'").
        for line in raw.split("\n"):
            s, ismath = t._preprocess_math(line)
            if ismath is True:
                from matplotlib.mathtext import MathTextParser
                MathTextParser("path").parse(s, 72, t.get_fontproperties())
    except Exception as exc:                  # noqa: BLE001 - that's the answer
        lines = [ln.strip() for ln in str(exc).splitlines() if ln.strip()]
        why = lines[-1] if lines else type(exc).__name__
        why = re.sub(r"^ParseFatalException:\s*", "", why)
        why = re.sub(r",?\s*found .*$", "", why)
    if len(_MATH_OK) > 500:
        _MATH_OK.clear()
    _MATH_OK[raw] = why
    return why


def guard_text(fig) -> List[str]:
    """Every text in `fig` with a typed \\n broken there (core/text_breaks.py);
    and every one whose LaTeX can't be read shown literally (its dollar
    signs escaped), so the rest of the figure still draws. Returns,
    and keeps for text_notes(), one note per such text."""
    from matplotlib.text import Text
    from esdtools.core.text_breaks import breaks
    notes = []
    for t in fig.findobj(Text):
        raw = t.get_text()
        # A typed \n: a new line (core/text_breaks.py), $...$ left alone.
        broken = breaks(raw)
        if broken is not raw and broken != raw:
            t.set_text(broken)
            raw = broken
        if not isinstance(raw, str) or "$" not in raw:
            continue
        why = _math_problem(t)
        if why:
            t.set_text(re.sub(r"(?<!\\)\$", r"\\$", raw))
            notes.append(f"Couldn't read the LaTeX in “{raw}” ({why}): shown as typed.")
    _TEXT.notes = notes
    return notes


def safe_text(raw: str) -> str:
    """`raw`, or with its dollar signs escaped when its LaTeX doesn't parse
    (for exported scripts, so they draw as the app did)."""
    if not isinstance(raw, str) or "$" not in raw:
        return raw
    from matplotlib.text import Text
    if _math_problem(Text(text=raw)):
        return re.sub(r"(?<!\\)\$", r"\\$", raw)
    return raw


def text_notes() -> List[str]:
    """What guard_text found in the last figure built on this thread."""
    return list(getattr(_TEXT, "notes", []) or [])


def _build_figure(state: Dict[str, Any], layers: Sequence[LayerData],
                  width_px: int, height_px: int, dpi: float = 100.0,
                  opts: Optional[Dict[str, Any]] = None, fast: int = 0,
                  skip: Optional[set] = None, parts: Optional[Dict[str, Any]] = None,
                  into=None, bars_out: Optional[list] = None):
    """A Figure with the map and every layer. Raises on failure.

    `opts` are the figure options (DEFAULT_OPTIONS). `fast` > 0 is a quick
    preview while the map is being dragged: lighter map features, and no
    contour labels.

    For render_view's layered drawing: layers whose place in `layers` is in
    `skip` are left out (their colorbars only keep their room), and `parts`,
    a dict, is filled with which artists belong to the map and to each layer.
    """
    skip = skip or set()
    if layers and any(getattr(d, "view", "map") != "map" for d in layers):
        from esdtools.render import section_render
        return section_render.build_figure(state, layers, width_px, height_px, dpi, opts,
                                           into=into, bars_out=bars_out)
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    pj, cg = mb.load()
    import cartopy.crs as ccrs

    opts = options_for(opts)
    state = cg.normalize(state)
    drawn_state = state if opts["show_map"] else bare_state(state)
    crs = pj.build_cached(state["projection"], state["params"])   # (made once per thread)
    pal = cg.palette(state["content"])
    # The background round the map, if one was chosen (Map tab › Shape, frame
    # & labels; maps/codegen.edge_spec).
    edge_spec = getattr(cg, "edge_spec", None)
    chosen = edge_spec(state["content"]).get("figure_color") if edge_spec else None
    if chosen:
        pal = dict(pal, figure=chosen)
    text = pal["label"]

    if into is not None:                       # a panel of a bigger figure (composer.py)
        fig = into
        fig.set_facecolor(pal["figure"])
    else:
        fig = Figure(figsize=(width_px / dpi, height_px / dpi), dpi=dpi,
                     facecolor=pal["figure"])
        FigureCanvasAgg(fig)

    # Leave room around the map: for the title, the gridline labels, the
    # axis titles and the colorbars. Estimated in points (text sizes are in
    # points), then turned into fractions of the figure. The colorbars and
    # axis titles are placed against the map's drawn outline afterwards.
    W_pt, H_pt = width_px / dpi * 72.0, height_px / dpi * 72.0
    pads = _margins(drawn_state, opts, cg)
    pads["key_top"], pads["key_bottom"] = key_bands(layers)
    # Room only for the colorbars that will be drawn: exactly the layers
    # _bar_for gives one (not a layer in One color, nor one with its shading
    # off, whose colorbar switch may still be on). The layered drawing's
    # layout key (layered._geometry_key) asks the same question, so the two
    # always agree.
    wants = [] if bars_out is not None else [
        d for d in layers if d.kind in ("filled", "gridded") and _bar_for(d, None) is not None]
    horiz = [d for d in wants if d.settings.get("cbar_orientation", "horizontal") != "vertical"]
    vert = [d for d in wants if d.settings.get("cbar_orientation") == "vertical"]
    left = (6 + pads["left"] + pads["ylabel"]) / W_pt
    # (RIGHT_AIR: a little more on the right, where the last gridline label
    # and the figure's edge meet; the map is centred again below.)
    right = 1.0 - (6 + RIGHT_AIR + pads["right"]) / W_pt
    top = 1.0 - (pads["title"] + pads["top"]) / H_pt
    bottom = (6 + pads["bottom"] + pads["key_bottom"] + pads["xlabel"]) / H_pt
    # Colorbars: their bar and pad are fractions of the map, their text is in
    # points. With the map M = top - bottom tall, the bars need a*M + t below
    # it, so bottom = base + a*(top - bottom) + t, i.e. (base + a*top + t)/(1 + a).
    # What must stay free around the map's drawn outline, as fractions of
    # the figure: fixed text room plus (colorbars) a share of the map's size.
    room = {"left": left, "right": 1.0 - right, "below": bottom, "above": 1.0 - top,
            "a_h": 0.0, "t_h": 0.0, "a_v": 0.0, "t_v": 0.0}
    if horiz:
        # (A negative pad pulls the bar over the map: never less than no room.)
        a = sum(_cbar_scale(d) * max(0.0, sum(cbar_geometry(d.settings)[1:])) for d in horiz)
        t = sum(cbar_text_room(d.settings, "horizontal", d.label) for d in horiz) / H_pt
        bottom = (bottom + a * top + t) / (1.0 + a)
        room["a_h"], room["t_h"] = a, t
    if vert:
        a = sum(_cbar_scale(d) * max(0.0, cbar_geometry(d.settings)[0]
                                      + cbar_geometry(d.settings)[2])
                for d in vert)
        t = sum(cbar_text_room(d.settings, "vertical", d.label) for d in vert) / W_pt
        right = (right + a * left - t) / (1.0 + a)
        room["a_v"], room["t_v"] = a, t
    else:
        # Gridline labels, a y-axis label and so on can need more room on one
        # side than the other, which leaves the map itself off-center in the
        # window even though nothing asked for that. Re-center it (keeping
        # its width) whenever nothing to its right — a vertical colorbar —
        # is meant to sit off to one side on purpose.
        bias = (left + right) / 2.0 - 0.5
        left, right = left - bias, right - bias
    # Reference arrows above or below the map: a band of fixed height (see
    # key_bands), so where exactly the arrow sits never moves the map.
    # It shares the titles' room (it is drawn over them), taking more only
    # when it is taller.
    top -= max(0.0, pads["key_top"] - pads["title"]) / H_pt
    room["above"] = 1.0 - top
    bottom, right = min(bottom, 0.6), max(right, left + 0.3)
    top = max(top, bottom + 0.2)
    ax = fig.add_axes([left, bottom, right - left, top - bottom], projection=crs)

    # Only what is on screen, only as fine as the screen shows (see view_subset).
    if layers and (opts["thin"] or opts["stride"] > 1):
        box = view_box(state, crs) if opts["thin"] else None
        density = POINTS_PER_PIXEL * opts["detail_scale"] * (0.5 if fast else 1.0)
        big = 10 ** 9
        max_cols = int(width_px * (right - left) * density) if opts["thin"] else big
        max_rows = int(height_px * (top - bottom) * density) if opts["thin"] else big
        with perf.step("build: crop and thin"):
            layers = [d if i in skip else view_subset(d, box, max_cols, max_rows, opts["stride"])
                      for i, d in enumerate(layers)]

    with perf.step("build: map features"):
        namespace = cg.exec_namespace(state)
        namespace["ax"] = ax
        lines = cg.body_lines(drawn_state, crs, "ax", fast)
        exec(_compiled("\n".join(lines)), namespace)  # noqa: S102

    # Drawing data can make Cartopy rescale the view; keep the map's framing.
    xlim, ylim = ax.get_xlim(), ax.get_ylim()
    tr = ccrs.PlateCarree()
    # The map's drawn height, for placing reference arrows in their bands.
    try:
        ax.apply_aspect()
        _center_map(ax, room)
        axes_h = ax.get_position().height * H_pt
    except Exception:                          # noqa: BLE001 - presets fall back
        axes_h = 0.0
    fig._cp_key = {"top": pads["top"], "bottom": pads["bottom"], "axes_h": axes_h}
    children = _children_of(ax)
    n_map = len(children)
    perf.time_draws(children, "draw: map")
    layer_parts: Dict[int, list] = {}
    slots: Dict[int, int] = {}
    bars: List[_Bar] = []
    for pos, d in enumerate(layers):
        slots[pos] = len(_children_of(ax))
        if pos in skip:
            # Drawn before and reused: only its colorbar's room is kept.
            bar = _bar_for(d, None) if d.kind in ("filled", "gridded") else None
            if bar is not None:
                bar.owner = pos
                bars.append(bar)
            continue
        with perf.step(f"build: {_layer_title(d)}"):
            if d.kind in ("filled", "gridded"):
                bar = _draw_field(ax, d, tr)
                if bar is not None:
                    bar.owner = pos
                    bars.append(bar)
            elif d.kind == "contour":
                _draw_contour(ax, d, tr, labels=not fast)
            elif d.kind == "vector":
                _draw_vector(ax, d, tr, text, correct=bool(opts.get("vector_correct", True)))
        layer_parts[pos] = _children_of(ax)[slots[pos]:]
        perf.time_draws(layer_parts[pos], f"draw: {_layer_title(d)}")
    n_before_overlay = len(_children_of(ax))
    if opts["show_map"]:
        _draw_overlay(ax, state, opts)
    regions = opts.get("regions") or {}
    if regions.get("show", "none") != "none" and opts.get("show_overlays", True):
        # The standard regions (Overlays › Standard regions: AR6, CMIP7).
        from esdtools.render import region_outlines
        with perf.step("build: standard regions"):
            region_outlines.draw(ax, regions, halo=pal.get("background", "#FFFFFF"))
    if opts.get("annotations") and opts.get("show_overlays", True):
        with perf.step("build: overlays"):
            _draw_annotations(ax, opts)
    # The legend (the layers' Legend labels; render/legend.py), as one of the
    # axes' own artists so it goes with the map part.
    from esdtools.render import legend as lg
    leg = lg.draw_legend(ax, layers, opts, text_color=text,
                         face=pal.get("background", "#FFFFFF"),
                         edge=pal.get("outline", "#C9D2DE"))
    if leg is not None:
        ax.legend_ = None
        ax.add_artist(leg)
        # (Marked: layered drawing keeps it as a part of its own, so a change
        # to the legend redraws the legend alone: render/layered.py.)
        leg._cp_legend = True
        # Not clipped to the map: add_artist clips to the axes, and matplotlib
        # leaves an artist clipped there out when it measures the tight box
        # (Save figure's tight margins), so a legend outside the map was cut.
        leg.set_clip_on(False)
        _rec({"call": "legend", "entries": lg.record(layers, opts),
              "legend": lg.settings(opts), "text": text,
              "face": pal.get("background", "#FFFFFF"),
              "edge": pal.get("outline", "#C9D2DE")})
    perf.time_draws(_children_of(ax)[n_before_overlay:], "draw: map")
    ax.set_xlim(xlim)
    ax.set_ylim(ylim)

    # Up to three titles, as matplotlib's set_title(loc=...), clear of any
    # gridline labels along the top.
    titles = opts.get("titles") or {}
    # Snug over the map: its gridline labels along the top (if any), then the
    # chosen gap. A reference arrow above the map has no say: it is drawn
    # over the titles (see _draw_vector).
    title_pad = pads["top"] + title_gap(titles)
    from matplotlib.transforms import ScaledTranslation
    for loc in ("left", "center", "right"):
        if titles.get(loc):
            part = text_part(titles, loc, text)
            # y=1.0 pins the titles to the map's top edge, `pad` points above
            # it: matplotlib and Cartopy would otherwise move them up again
            # on their own (past the gridline labels, which `pad` already
            # clears), stacking both and leaving them far above the map.
            kw = dict(loc=loc, y=1.0, pad=title_pad + part["dy"], **_text_kw(part))
            # {date}, {step}, ... from the frame shown (see timeline.fill)
            words = timeline.fill(titles[loc], _frame_words(opts, layers))
            t = ax.set_title(words, **kw)
            dx = part["dx"] + title_side_gap(titles, loc)
            if dx:
                t.set_transform(t.get_transform() + ScaledTranslation(
                    dx / 72.0, 0.0, fig.dpi_scale_trans))
            _rec({"call": "title", "text": words, "kw": kw, "dx": dx})

    if bars_out is not None:                   # handed back, not placed (see build_figure)
        bars_out.extend(bars)
        bars = []
    with perf.step("build: colorbars, axis titles"):
        _place_extras(fig, ax, bars, pal, opts, pads, W_pt, H_pt,
                      units=shown_units(next((d.units for d in layers if d.units), "")))
    # A small map in a corner (Overlays › Map inset), once the map's place is settled.
    from esdtools.render import insets
    if insets.is_on(opts) and opts["show_map"]:
        def draw_layer(ax2, d, tr2):
            if d.kind in ("filled", "gridded"):
                _draw_field(ax2, d, tr2)
            elif d.kind == "contour":
                _draw_contour(ax2, d, tr2, labels=False)
            elif d.kind == "vector":
                _draw_vector(ax2, d, tr2, text, correct=bool(opts.get("vector_correct", True)))
        with perf.step("build: inset"):
            try:
                insets.draw(fig, ax, drawn_state, layers, opts, crs, draw_layer)
            except Exception:                  # noqa: BLE001 - the inset, never the figure
                pass
    caxes = {bar.owner: bar.cax for bar in bars if bar.cax is not None}
    for bar in bars:
        if bar.cax is not None:
            perf.time_draws([bar.cax], "draw: colorbars")
    if parts is not None:
        parts.update(map=children[:n_map] + _children_of(ax)[n_before_overlay:],
                     layers=layer_parts, slots=slots, caxes=caxes, n_map=n_map,
                     layer_data=list(layers))
    _rec({"call": "figure", "size": (width_px / dpi, height_px / dpi),
          "facecolor": pal["figure"], "ax_rect": [float(v) for v in ax.get_position().bounds],
          "xlim": tuple(map(float, xlim)), "ylim": tuple(map(float, ylim)),
          "state": drawn_state, "font_family": opts.get("font_family") or "",
          "vector_correct": bool(opts.get("vector_correct", True))})
    return fig


#: The map's code, compiled, by its text (the newest few): the same map is
#: drawn again and again (every time step, every restyle of a layer).
_CODE: "OrderedDict[str, Any]" = OrderedDict()
_CODE_KEEP = 16


_CODE_LOCK = threading.Lock()


def _compiled(source: str):
    with _CODE_LOCK:
        code = _CODE.get(source)
        if code is not None:
            _CODE.move_to_end(source)
            return code
    code = compile(source, "<map>", "exec")
    with _CODE_LOCK:
        _CODE[source] = code
        while len(_CODE) > _CODE_KEEP:
            _CODE.popitem(last=False)
    return code


def _frame_words(opts: Dict[str, Any], layers: Sequence["LayerData"]) -> Dict[str, str]:
    """What the title words stand for: the frame's (when stepping), else
    the first layer's current time."""
    words = dict(opts.get("frame") or {})
    if not words.get("date"):
        # The first layer's own date (its step's, or the span it averages);
        # not the first of its notes, which may be a region or a component.
        first = next((d for d in layers if getattr(d, "date", "")), None)
        if first is not None:
            words.update(timeline.span_words(first.date))
            words["var"] = words.get("var") or first.name
        elif layers and not words.get("var"):
            words["var"] = layers[0].name
    if not words.get("long_name"):
        # The variable's long name from its metadata (else its name).
        words["long_name"] = next((str(getattr(d, "long_name", "") or "") for d in layers
                                   if getattr(d, "long_name", "")), "") or words.get("var", "")
    if "unit" not in words:
        words["unit"] = words["units"] = shown_units(next((d.units for d in layers if d.units),
                                                          ""))
    words.update(opts.get("series_words") or {})    # a series member's (core/series.py)
    return words


def _children_of(ax) -> list:
    """The artists added to the axes, in the order they were added."""
    kids = getattr(ax, "_children", None)
    if kids is None:                          # matplotlib before 3.5
        kids = [a for a in ax.get_children()
                if a not in (ax.patch, ax.title, ax._left_title, ax._right_title)
                and a not in ax.spines.values()]
    return list(kids)


def _layer_title(d: LayerData) -> str:
    return f"layer {d.index + 1} {d.name} ({d.kind})"


#: The most points a layer is drawn with to record a figure for a script
#: (record_stride): the script reads every point itself, so the recording
#: only needs the levels, colors and places, which don't depend on them.
RECORD_POINTS = 400_000


def record_stride(layers: Sequence[LayerData], most: int = RECORD_POINTS) -> int:
    """Every how-many-th point (along each axis) the figure is recorded with,
    so that no layer has more than `most` points. Thinned over the whole
    field (never cropped), so the layers still wrap round the globe exactly
    when the whole field does (view_subset); the levels come from the whole
    field anyway (levels.field_levels, contour_levels), as does the
    reference arrow's value."""
    biggest = 0
    for d in layers:
        for name in ("z", "u"):
            a = getattr(d, name, None)
            if a is not None:
                biggest = max(biggest, int(np.size(a)))
    if biggest <= most:
        return 1
    return int(math.ceil(math.sqrt(biggest / most)))


def record_figure(state: Dict[str, Any], layers: Sequence[LayerData], width_px: int,
                  height_px: int, dpi: float = 100.0,
                  opts: Optional[Dict[str, Any]] = None,
                  bars_out: Optional[list] = None) -> List[Dict[str, Any]]:
    """Build the figure once and return what was drawn, call by call, with the
    exact levels, colormaps, norms and positions (export_code.py writes the
    Python from this). `bars_out`: as build_figure's (a panel under a shared
    colorbar: its colorbars handed back, not placed).

    The figure is built, not rendered: everything the log holds is decided
    while it is built (levels, colors, colorbar and title positions), so the
    pixels (coastlines, gridline labels, every contour projected onto the
    map) would be drawn only to be thrown away. The arrows' automatic scale,
    which matplotlib settles only when drawing, isn't written into a script
    (it settles the same way when the script draws)."""
    log: List[Dict[str, Any]] = []
    _REC.log = log
    try:
        with _font_context(opts), perf.step("script: build the figure to record it"):
            build_figure(state, layers, width_px, height_px, dpi, opts, bars_out=bars_out)
    finally:
        _REC.log = None
    return log


def title_texts(opts: Optional[Dict[str, Any]]) -> List[str]:
    titles = options_for(opts)["titles"]
    return [titles[k] for k in ("left", "center", "right") if titles.get(k)]


def _margins(state: Dict[str, Any], opts: Dict[str, Any], cg) -> Dict[str, float]:
    """Room (in points) that text needs around the map, side by side."""
    c = state["content"]
    titles = options_for(opts)["titles"]
    title_h = 6.0
    for loc in ("left", "center", "right"):
        if titles.get(loc):
            part = text_part(titles, loc, "#000000")
            title_h = max(title_h, part["size"] * 1.4 + 4 + title_gap(titles)
                          + max(0.0, part["dy"]))
    out = {"left": 0.0, "right": 0.0, "top": 0.0, "bottom": 0.0,
           "title": title_h, "xlabel": 0.0, "ylabel": 0.0}
    if c.get("gridlines") and c.get("labels"):
        spec = cg.label_spec(c)
        size = float(spec.get("size", 8))
        sides = spec.get("sides") or {}
        # "180°W" and a little air, past the labels' gaps from the map
        # (⚙ Gridlines: pad_lat at the sides, pad_lon at the top and bottom).
        wide = size * 0.62 * 6 + float(spec.get("pad_lat", 6.0)) + 3
        tall = size * 1.35 + float(spec.get("pad_lon", 5.0)) + 1
        # A longitude label at the map's very left or right end (180° on a
        # Plate Carrée map) is centred on that edge: half of it sticks out,
        # so that side needs room for it even without latitude labels.
        half = size * 0.62 * 5 / 2 + 4 if (sides.get("top", True)
                                           or sides.get("bottom", True)) else 0.0
        out["left"] = max(wide if sides.get("left", True) else 0.0, half)
        out["right"] = max(wide if sides.get("right", True) else 0.0, half)
        out["top"] = tall if sides.get("top", True) else 0.0
        out["bottom"] = tall if sides.get("bottom", True) else 0.0
    axes = options_for(opts)["axes"]
    if axes.get("xlabel"):
        part = text_part(_axes_group(axes), "xlabel", "#000000")
        out["xlabel"] = part["size"] * 1.4 + 6 + max(0.0, -part["dy"])
    if axes.get("ylabel"):
        part = text_part(_axes_group(axes), "ylabel", "#000000")
        across = part["size"] * 1.4 + 6
        if ylabel_rotation(axes) == 0:            # written level: as wide as its words
            across = part["size"] * 0.6 * len(str(axes["ylabel"])) + 8
        out["ylabel"] = across + max(0.0, -part["dx"])
    return out


def _axes_group(axes: Dict[str, Any]) -> Dict[str, Any]:
    g = dict(axes)
    g["size"] = axes.get("size") or 10.0
    return g


def _place_extras(fig, ax, bars: List[_Bar], pal: Dict[str, str], opts: Dict[str, Any],
                  pads: Dict[str, float], W_pt: float, H_pt: float, units: str = ""):
    """Axis titles and colorbars, against the map's drawn outline."""
    ax.apply_aspect()
    pos = ax.get_position()
    text = pal["label"]
    axes = options_for(opts)["axes"]
    group = _axes_group(axes)
    # under the bottom gridline labels (and a reference arrow's band)
    below = (pads["bottom"] + pads.get("key_bottom", 0.0) + 2) / H_pt
    if axes.get("xlabel"):
        part = text_part(group, "xlabel", text)
        xy = ((pos.x0 + pos.x1) / 2 + part["dx"] / W_pt, pos.y0 - below + part["dy"] / H_pt)
        kw = dict(ha="center", va="top", **_text_kw(part))
        words = fill_units(axes["xlabel"], units)
        fig.text(*xy, words, **kw)
        _rec({"call": "figtext", "xy": xy, "text": words, "kw": kw})
        below += pads["xlabel"] / H_pt
    if axes.get("ylabel"):
        part = text_part(group, "ylabel", text)
        xy = (pos.x0 - (pads["left"] + 2) / W_pt + part["dx"] / W_pt,
              (pos.y0 + pos.y1) / 2 + part["dy"] / H_pt)
        kw = dict(ha="right", va="center", rotation=ylabel_rotation(axes), **_text_kw(part))
        words = fill_units(axes["ylabel"], units)
        fig.text(*xy, words, **kw)
        _rec({"call": "figtext", "xy": xy, "text": words, "kw": kw})
    if bars:
        _place_colorbars(fig, pos, bars, pal, below, (pads["right"] + 2) / W_pt)


_FONT_LOCK = __import__("threading").Lock()


class _font_context:
    """The figure font (Settings page) for everything drawn inside the block.

    matplotlib reads its font from global settings, and gridline labels are
    only made while drawing, so the setting has to hold for the whole build
    and draw. A lock keeps a save and a redraw on two threads from trading
    fonts halfway through.
    """

    def __init__(self, opts: Optional[Dict[str, Any]]):
        self.family = (options_for(opts).get("font_family") or "").strip()
        self._ctx = None

    def __enter__(self):
        if not self.family:
            return self
        import matplotlib as mpl
        _FONT_LOCK.acquire()
        generic = self.family in ("sans-serif", "serif", "monospace", "cursive", "fantasy")
        rc = {"font.family": self.family} if generic else {
            "font.family": "sans-serif",
            "font.sans-serif": [self.family] + list(mpl.rcParams["font.sans-serif"])}
        self._ctx = mpl.rc_context(rc)
        self._ctx.__enter__()
        return self

    def __exit__(self, *exc):
        if self._ctx is not None:
            try:
                self._ctx.__exit__(*exc)
            finally:
                _FONT_LOCK.release()
        return False


def _view_of(fig, h_px: int):
    ax = fig.axes[0]
    x0, y0, x1, y1 = ax.bbox.extents
    axes = (float(x0), float(h_px - y1), float(x1 - x0), float(y1 - y0))
    limits = tuple(float(v) for v in (*ax.get_xlim(), *ax.get_ylim()))
    sec = getattr(fig, "_cp_section", None)
    if sec is not None:
        # A Section: its axes' scales too, for the value under the cursor;
        # and each axis' values at evenly spaced places along it (AXIS_SAMPLES),
        # whatever its scale (log, stretched, flipped), so a click is read
        # back as exactly the place on the plot (contour labels by hand).
        limits = limits + (sec["xscale"], sec["yscale"]) + _axis_samples(ax)
    return axes, limits


#: Places along each axis its values are read at (see _view_of).
AXIS_SAMPLES = 257


def _axis_samples(ax) -> tuple:
    """(x values, y values) at AXIS_SAMPLES evenly spaced places from the
    axes' left (bottom) to their right (top), through the axes' own
    transforms. Borrowed: matplotlib's transAxes and transData (the
    transforms tutorial, https://matplotlib.org/stable/users/explain/artists/transforms_tutorial.html)."""
    import numpy as np
    f = np.linspace(0.0, 1.0, AXIS_SAMPLES)
    try:
        inv = ax.transData.inverted()
        xs = inv.transform(ax.transAxes.transform(np.column_stack([f, np.full_like(f, 0.5)])))[:, 0]
        ys = inv.transform(ax.transAxes.transform(np.column_stack([np.full_like(f, 0.5), f])))[:, 1]
        if np.isfinite(xs).all() and np.isfinite(ys).all():
            return (tuple(float(v) for v in xs), tuple(float(v) for v in ys))
    except Exception:                          # noqa: BLE001 - by the limits then
        pass
    return ()
