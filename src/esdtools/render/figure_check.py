"""
figure_check.py

A look at the figure as it will be printed, before it is saved: the things
that most often go wrong in a paper or on a slide, each said in a sentence,
with a fix where there is one. No Qt.

    findings = check(state, layers, opts, (fig_w_in, fig_h_in), print_width_in)

The figure is drawn at the screen's size and scaled to the width it is saved
at (render/draw.save_geometry), so its text prints at `print_width_in /
fig_w_in` of its size in points: a 12 pt title on a 12-inch window, saved
3.5 inches wide for a journal column, prints at 3.5 pt.

What is checked (on the figure built as Save figure builds it):

* text smaller than MIN_PT when printed (titles, the colorbar, gridline
  labels, the legend, axis labels, text on the map). Fix: the width at
  which the smallest is MIN_PT;
* a colorbar without its units (the layer has units, its label doesn't say
  them). Fix: the label with its units;
* a rainbow colormap (jet, rainbow, nipy_spectral ...: their bright bands
  make edges that aren't in the data, and they don't print in grey). Fix:
  viridis, or RdBu_r for data on both sides of zero;
* a colormap red-green readers can't follow (core/cvd.py). Fix: a
  color-blind-safe one of the same kind;
* the legend over the data (a share of the data's points under it). Fix:
  the legend outside, to the right;
* text cut off at the figure's edge, and titles running into each other;
* colors cut off with no arrow on the colorbar to say so (the data runs
  past the levels at an end with no arrow). Fix: arrows at both ends;
* no title (a note: a paper's figure may leave it to the caption);
* a caption edited by hand that no longer names where the data is from or
  how to cite ESD tools (a note). Fix: write the caption again.

checklist(findings) says every check with its outcome, for the window's list.

Each finding: what, in a sentence; where (its kind); and a fix: ("layer",
index, {setting: value}), ("legend", {setting: value}) or ("width", inches),
with the fix's words. ("none" when there is no one-click fix.)
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: The smallest text a printed figure should have (points). Journals ask for
#: 6 to 8 pt at the printed size; 6 is the least most accept.
MIN_PT = 6.0
#: Rainbow colormaps (matplotlib's names, a reversed one too: "_r").
RAINBOWS = ("jet", "rainbow", "gist_rainbow", "nipy_spectral", "gist_ncar", "hsv",
            "gist_stern", "brg", "cmrmap", "gnuplot", "gnuplot2", "prism", "flag")
#: Rainbows made to be read better (even steps in lightness in the middle):
#: a note only, not a warning.
GENTLER_RAINBOWS = ("turbo",)
#: The colormaps offered instead (color-blind safe, even in lightness).
SEQUENTIAL_SAFE = "viridis"
DIVERGING_SAFE = "RdBu_r"
#: Known red-green colormaps and a safe one of the same kind.
RED_GREEN = {"RdYlGn": "RdYlBu", "RdYlGn_r": "RdYlBu_r", "PiYG": "PuOr", "PiYG_r": "PuOr_r",
             "PRGn": "PuOr", "PRGn_r": "PuOr_r", "RdGy": "RdBu", "Spectral": "RdYlBu",
             "Spectral_r": "RdYlBu_r"}
#: The legend is "over the data" when at least this share of the data's
#: points (and at least LEGEND_POINTS of them) are under it.
LEGEND_SHARE = 0.02
LEGEND_POINTS = 5
#: Text sticking out of the figure by more than this (pixels) is cut off.
CUT_PX = 1.5


@dataclass
class Finding:
    key: str                          # "small_text", "units", "rainbow", ...
    text: str                         # what, in a sentence
    severity: str = "warning"         # "warning" or "note"
    fix: Tuple = ("none",)            # see the module
    fix_label: str = ""               # "Save it 7.2 in wide"
    layer: Optional[int] = None       # the layer it is about (index), if one
    details: List[str] = field(default_factory=list)


# ---------------------------------------------------------------------------
# The figure
# ---------------------------------------------------------------------------
def _build(state, layers, opts, size_in, dpi: float = 100.0):
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from esdtools.render.figure import _font_context, build_figure
    w_px, h_px = int(round(size_in[0] * dpi)), int(round(size_in[1] * dpi))
    with _font_context(opts):                  # (as render/draw.save draws it)
        fig = build_figure(state, layers, w_px, h_px, dpi, opts)
        if getattr(fig, "canvas", None) is None or not hasattr(fig.canvas, "get_renderer"):
            FigureCanvasAgg(fig)
        fig.canvas.draw()
    return fig


def roles(fig) -> Dict[int, str]:
    """{id(text): which part of the figure it is}: the colorbar (its numbers
    and label), the titles, the axis numbers and labels, the gridline labels,
    the legend, text on the map. Tick labels don't know their axes in
    matplotlib, so each axes is asked for its own."""
    out: Dict[int, str] = {}

    def put(texts, role):
        for t in texts:
            if t is not None:
                out.setdefault(id(t), role)

    for leg in _legends(fig):
        put(list(leg.get_texts()) + [leg.get_title()], "the legend")
    for ax in fig.axes:
        ticks = list(ax.get_xticklabels(which="both")) + list(ax.get_yticklabels(which="both"))
        labels = [ax.xaxis.label, ax.yaxis.label]
        if getattr(ax, "_cp_colorbar", False):
            put(ticks + labels + [ax.title], "the colorbar")
            continue
        put([getattr(ax, "_left_title", None), ax.title, getattr(ax, "_right_title", None)],
            "the titles")
        put(labels, "the axis labels")
        put(ticks, "the gridline labels" if hasattr(ax, "projection") else "the axis numbers")
        for gl in getattr(ax, "_gridliners", []) or []:
            put([getattr(x, "artist", x) for x in getattr(gl, "label_artists", []) or []],
                "the gridline labels")
            put([getattr(x, "artist", x) for x in getattr(gl, "_labels", []) or []],
                "the gridline labels")
        put([t for t in ax.texts], "the text on the map")
    return out


def _role(t, fig, known: Optional[Dict[int, str]] = None) -> str:
    known = roles(fig) if known is None else known
    if id(t) in known:
        return known[id(t)]
    return "the titles" if getattr(t, "axes", None) is None else "the text on the map"


def _legends(fig):
    from matplotlib.legend import Legend
    out = []
    for ax in fig.axes:
        out += [a for a in ax.get_children() if isinstance(a, Legend)]
    out += [a for a in fig.get_children() if isinstance(a, Legend)]
    return out


def _texts(fig):
    from matplotlib.text import Text
    seen = set()
    out = []
    for t in fig.findobj(Text):
        if id(t) in seen or not t.get_visible() or not str(t.get_text()).strip():
            continue
        seen.add(id(t))
        out.append(t)
    return out


# ---------------------------------------------------------------------------
# The checks
# ---------------------------------------------------------------------------
def _small_text(fig, scale: float, print_width: float) -> List[Finding]:
    small: Dict[str, float] = {}
    known = roles(fig)
    for t in _texts(fig):
        printed = float(t.get_fontsize()) * scale
        if printed < MIN_PT - 1e-6:
            role = _role(t, fig, known)
            small[role] = min(small.get(role, 99.0), printed)
    if not small:
        return []
    smallest = min(small.values())
    wider = print_width * MIN_PT / smallest
    parts = ", ".join(f"{role} ({pt:.1f} pt)" for role, pt in
                      sorted(small.items(), key=lambda kv: kv[1]))
    return [Finding(
        "small_text",
        f"Some text prints smaller than {MIN_PT:g} pt at {print_width:.2f} in wide: {parts}.",
        "warning", ("width", round(wider + 0.05, 1)),
        f"Save it {wider:.1f} in wide",
        details=["Or make that text bigger (Map tab › Titles, a layer's Colorbar, "
                 "Map tab › Gridlines & labels)."])]


def _drawn(t) -> bool:
    """A tick label outside its axis's range is kept by matplotlib but not drawn."""
    ax = None
    for a in (t.figure.axes if t.figure is not None else []):
        if t in a.get_xticklabels(which="both"):
            ax, axis = a, a.xaxis
        elif t in a.get_yticklabels(which="both"):
            ax, axis = a, a.yaxis
        else:
            continue
        lo, hi = sorted(axis.get_view_interval())
        x, y = t.get_position()
        v = x if axis is a.xaxis else y
        return lo - 1e-9 * max(1.0, abs(hi)) <= v <= hi + 1e-9 * max(1.0, abs(hi))
    return ax is None


def _cut_off(fig) -> List[Finding]:
    box = fig.bbox
    cut = []
    for t in _texts(fig):
        try:
            bb = t.get_window_extent()
        except Exception:                      # noqa: BLE001
            continue
        if bb.width <= 0:
            continue
        out = max(box.x0 - bb.x0, bb.x1 - box.x1, box.y0 - bb.y0, bb.y1 - box.y1)
        partly_in = bb.x1 > box.x0 and bb.x0 < box.x1 and bb.y1 > box.y0 and bb.y0 < box.y1
        if out > CUT_PX and partly_in and _drawn(t):
            cut.append(str(t.get_text()).strip()[:40])
    if not cut:
        return []
    return [Finding("cut_off", "Text runs off the figure's edge: " +
                    "; ".join(f"“{c}”" for c in cut[:3]) +
                    (f" and {len(cut) - 3} more" if len(cut) > 3 else "") + ".",
                    "warning", details=["Shorten it, or make it smaller."])]


def _titles_meet(fig) -> List[Finding]:
    out = []
    for ax in fig.axes:
        titles = [t for t in (getattr(ax, "_left_title", None), ax.title,
                              getattr(ax, "_right_title", None))
                  if t is not None and t.get_visible() and str(t.get_text()).strip()]
        boxes = [(t, t.get_window_extent()) for t in titles]
        for i, (a, ba) in enumerate(boxes):
            for b, bb in boxes[i + 1:]:
                if ba.overlaps(bb):
                    out.append(Finding("titles_meet",
                                       f"Two titles run into each other: “{a.get_text()[:30]}” "
                                       f"and “{b.get_text()[:30]}”.", "warning",
                                       details=["Shorten one, or make them smaller (Map tab › "
                                                "Titles)."]))
    return out[:1]


def _cmap_name(d) -> str:
    c = d.settings.get("cmap")
    return c if isinstance(c, str) else ""


def _colors(d, n: int = 64) -> Optional[List[str]]:
    try:
        from matplotlib.colors import to_hex

        from esdtools.render.levels import make_cmap
        cm = make_cmap(d.settings.get("cmap"), bool(d.settings.get("reverse")))
        return [to_hex(cm(x)) for x in np.linspace(0, 1, n)]
    except Exception:                          # noqa: BLE001 - not checked then
        return None


def _two_sided(d) -> bool:
    """Data on both sides of zero, more or less evenly (an anomaly)."""
    z = np.asarray(getattr(d, "z", None) if getattr(d, "z", None) is not None else [], float)
    z = z[np.isfinite(z)]
    if z.size == 0:
        return False
    lo, hi = np.percentile(z, [2, 98])
    return lo < 0 < hi and min(-lo, hi) >= 0.25 * max(-lo, hi)


def _colormaps(layers) -> List[Finding]:
    from esdtools.core import cvd
    out = []
    for d in layers:
        if d.kind not in ("filled", "gridded") or d.settings.get("one_color"):
            continue
        name = _cmap_name(d)
        base = name[:-2] if name.endswith("_r") else name
        colors = _colors(d)
        if colors is None:
            continue
        try:
            report = cvd.check_colormap(colors)
        except Exception:                      # noqa: BLE001
            continue
        rainbow = base.lower() in RAINBOWS or report.kind == "rainbow"
        if rainbow:
            safe = DIVERGING_SAFE if _two_sided(d) else SEQUENTIAL_SAFE
            gentle = base.lower() in GENTLER_RAINBOWS
            out.append(Finding(
                "rainbow",
                f"{d.name}: {name} is a rainbow colormap made to be read better than jet, "
                "but it still doesn't print in grey and some color-blind readers can't "
                "follow it." if gentle else
                f"{d.name}: {name or 'its colormap'} is a rainbow colormap: its bright bands "
                "show edges that aren't in the data, it doesn't print in grey, and many "
                "color-blind readers can't follow it.",
                "note" if gentle else "warning",
                ("layer", d.index, {"cmap": safe, "reverse": False}),
                f"Use {safe}", layer=d.index))
            continue
        red_green = [i for i in report.issues if i.vision in ("deutan", "protan",
                                                              "deuteranopia", "protanopia")
                     and i.level == "problem"]
        if base in RED_GREEN or name in RED_GREEN or red_green:
            safe = RED_GREEN.get(name) or RED_GREEN.get(base) or (
                DIVERGING_SAFE if report.kind == "diverging" else SEQUENTIAL_SAFE)
            out.append(Finding(
                "red_green",
                f"{d.name}: readers who can't tell red from green (about 1 man in 12) "
                f"can't follow {name or 'its colormap'}.",
                "warning", ("layer", d.index, {"cmap": safe, "reverse": False}),
                f"Use {safe}", layer=d.index))
    return out


def _units(layers) -> List[Finding]:
    from esdtools.core.unit_text import shown as shown_units
    from esdtools.render.levels import fill_units
    out = []
    for d in layers:
        if d.kind not in ("filled", "gridded") or not d.settings.get("colorbar", True):
            continue
        units = shown_units(getattr(d, "units", "") or "")
        if not units or units in ("1", "-", "none", "dimensionless"):
            continue
        typed = str(d.settings.get("cbar_label") or "")
        label = fill_units(typed or d.label or "", units, getattr(d, "variable", ""),
                           getattr(d, "long_name", ""))
        if units in label or "{unit" in typed:
            continue
        what = typed or d.label_name or d.variable
        out.append(Finding(
            "units", f"{d.name}: its colorbar doesn't say the units ({units}).", "warning",
            ("layer", d.index, {"cbar_label": f"{what} ({{unit}})"}),
            f"Label it “{what} ({units})”", layer=d.index))
    return out


def _along(xy: np.ndarray, step: float = 2.0) -> np.ndarray:
    """Points every `step` pixels along a line through `xy` (display)."""
    xy = xy[np.isfinite(xy).all(axis=1)]
    if len(xy) < 2:
        return xy
    out = [xy[:1]]
    for a, b in zip(xy[:-1], xy[1:], strict=True):
        n = int(min(np.hypot(*(b - a)) // step, 2000)) + 1
        t = np.linspace(0, 1, n + 1)[1:, None]
        out.append(a + t * (b - a))
    return np.concatenate(out)


def _map_points(ax, layers) -> List[np.ndarray]:
    """A shaded map's data points (where it has data), projected."""
    pts = []
    for d in layers:
        if getattr(d, "view", "map") != "map" or getattr(d, "z", None) is None:
            continue
        lon, lat = np.asarray(d.lon, float), np.asarray(d.lat, float)
        z = np.asarray(d.z, float)
        if lon.ndim == 1 and lat.ndim == 1 and z.ndim == 2 and z.shape == (lat.size, lon.size):
            lon, lat = np.meshgrid(lon, lat)
        if lon.size != z.size:
            continue
        ok = np.isfinite(z.ravel())
        if not ok.any():
            continue
        step = max(1, int(ok.sum() // 20000))
        lo, la = lon.ravel()[ok][::step], lat.ravel()[ok][::step]
        try:
            import cartopy.crs as ccrs
            xy = ax.projection.transform_points(ccrs.PlateCarree(), lo, la)[:, :2]
        except Exception:                      # noqa: BLE001 - a plain axes
            xy = np.column_stack([lo, la])
        pts.append(ax.transData.transform(xy))
    return pts


def _legend_over(fig, layers) -> List[Finding]:
    """The legend over lines, dots or a map's data, or over a shaded band."""
    from matplotlib.collections import PathCollection, PolyCollection
    legends = [lg for lg in _legends(fig) if not getattr(lg, "_cp_size_key", False)]
    if not legends:
        return []
    leg = legends[0]
    box = leg.get_window_extent()
    ax = leg.axes or (fig.axes[0] if fig.axes else None)
    if ax is None or getattr(ax, "_cp_colorbar", False):
        return []
    found = Finding("legend_over", "", "warning", ("legend", {"loc": "outside right"}),
                    "Put it outside, to the right")

    def inside(xy):
        return (xy[:, 0] >= box.x0) & (xy[:, 0] <= box.x1) & (xy[:, 1] >= box.y0) & \
            (xy[:, 1] <= box.y1)

    # A shaded band (fill_between): the share of the legend's area over it.
    gx, gy = np.meshgrid(np.linspace(box.x0, box.x1, 16), np.linspace(box.y0, box.y1, 8))
    grid = np.column_stack([gx.ravel(), gy.ravel()])
    over = np.zeros(len(grid), bool)
    pts = []
    for coll in ax.collections:
        if not coll.get_visible():
            continue
        if isinstance(coll, PolyCollection):
            tr = coll.get_transform()
            for path in coll.get_paths():
                over |= path.transformed(tr).contains_points(grid)
        elif isinstance(coll, PathCollection):
            off = coll.get_offsets()
            if np.size(off):
                pts.append(coll.get_offset_transform().transform(np.asarray(off, float)))
    if over.mean() >= 0.15:
        found.text = (f"The legend covers a shaded band ({100.0 * over.mean():.0f} % of the "
                      "legend is over it).")
        return [found]
    for line in ax.get_lines():
        if line.get_visible() and line.get_xydata().size:
            xy = line.get_transform().transform(np.asarray(line.get_xydata(), float))
            pts.append(_along(xy) if line.get_linestyle() not in ("None", "", " ") else xy)
    if not pts:
        pts = _map_points(ax, layers)
    pts = [p for p in pts if p.size]
    if not pts:
        return []
    xy = np.concatenate(pts, axis=0)
    xy = xy[np.isfinite(xy).all(axis=1)]
    a = ax.get_window_extent()
    xy = xy[(xy[:, 0] >= a.x0) & (xy[:, 0] <= a.x1) & (xy[:, 1] >= a.y0) & (xy[:, 1] <= a.y1)]
    if len(xy) == 0:
        return []
    n = int(inside(xy).sum())
    if n >= LEGEND_POINTS and n / len(xy) >= LEGEND_SHARE:
        found.text = f"The legend covers some of the data ({100.0 * n / len(xy):.0f} % of it)."
        return [found]
    return []


# ---------------------------------------------------------------------------
def check(state: Dict[str, Any], layers: Sequence[Any], opts: Dict[str, Any],
          size_in: Tuple[float, float], print_width_in: float,
          caption: Optional[str] = None, sources: Sequence[str] = ()) -> List[Finding]:
    """What to look at before saving (see the module), worst first. `caption`:
    the caption as edited by hand ("" or None: written from the plot);
    `sources`: the layers' file names (for the caption's check)."""
    import matplotlib.pyplot as plt
    scale = float(print_width_in) / max(float(size_in[0]), 1e-6)
    fig = _build(state, layers, opts, size_in)
    try:
        found: List[Finding] = []
        for part in (lambda: _small_text(fig, scale, print_width_in), lambda: _cut_off(fig),
                     lambda: _titles_meet(fig), lambda: _units(layers),
                     lambda: _colormaps(layers), lambda: _legend_over(fig, layers),
                     lambda: _clipped(layers), lambda: _no_title(opts),
                     lambda: _caption(caption, sources)):
            try:
                found += part()
            except Exception:                  # noqa: BLE001 - a check never stops saving
                continue
    finally:
        plt.close(fig)
    order = {"warning": 0, "note": 1}
    return sorted(found, key=lambda f: order.get(f.severity, 2))


#: Every check, as the checklist says it (its finding's key: what it found).
CHECKS = (("small_text", "Text big enough when printed"),
          ("cut_off", "Nothing cut off at the edges"),
          ("titles_meet", "Titles clear of each other"),
          ("units", "Colorbars say their units"),
          ("clipped", "Arrows where colors are cut off"),
          ("rainbow", "No rainbow colormaps"),
          ("red_green", "Colors readers with red-green color blindness can tell apart"),
          ("legend_over", "Legend clear of the data"),
          ("no_title", "A title"),
          ("caption", "The caption says where the data is from and how to cite"))


def checklist(findings: Sequence[Finding]) -> List[Tuple[str, str]]:
    """(words, outcome) for every check, in CHECKS' order: "ok", or the worst
    severity it found ("warning" or "note")."""
    worst: Dict[str, str] = {}
    for f in findings:
        if f.key not in worst or f.severity == "warning":
            worst[f.key] = f.severity
    return [(words, worst.get(key, "ok")) for key, words in CHECKS]


def _clipped(layers) -> List[Finding]:
    """Colors cut off at an end of the levels with no arrow there: the
    colorbar says nothing of the values past it."""
    from esdtools.render.levels import finite_minmax, levels_and_ticks
    out = []
    for d in layers:
        if d.kind not in ("filled", "gridded") or not d.settings.get("colorbar", True):
            continue
        z = getattr(d, "z", None)
        if z is None:
            continue
        mm = finite_minmax(z)
        if mm is None:
            continue
        edges, _ticks = levels_and_ticks(z, d.settings)
        if edges is None or len(edges) < 2:
            continue
        extend = str(d.settings.get("extend") or "both")
        span = float(edges[-1] - edges[0]) or 1.0
        under = mm[0] < edges[0] - 1e-9 * span and extend not in ("both", "min")
        over = mm[1] > edges[-1] + 1e-9 * span and extend not in ("both", "max")
        if not (under or over):
            continue
        side = "both ends" if under and over else ("the low end" if under else "the high end")
        out.append(Finding(
            "clipped", f"{d.name}: some values are past {side} of its levels, but the "
                       "colorbar has no arrow there to say so.", "warning",
            ("layer", d.index, {"extend": "both"}), "Arrows at both ends", layer=d.index))
    return out


def _no_title(opts: Dict[str, Any]) -> List[Finding]:
    titles = (opts or {}).get("titles") or {}
    if any(str(titles.get(k) or "").strip() for k in ("left", "center", "right")):
        return []
    return [Finding("no_title", "The figure has no title. Fine for a paper, where the "
                                "caption says what it shows; a slide or a poster usually "
                                "wants one (Map tab › Titles).", "note")]


def _caption(caption: Optional[str], sources: Sequence[str] = ()) -> List[Finding]:
    """A caption edited by hand (None or "": written for you, which says both);
    `sources`: the layers' file names."""
    import os
    text = str(caption or "").strip()
    if not text:
        return []
    from esdtools.core import citation as cp
    missing = []
    files = [os.path.basename(str(f or "")) for f in sources or ()]
    files = [f for f in files if f]
    if files and not any(f in text or os.path.splitext(f)[0] in text for f in files):
        missing.append("where the data is from")
    if cp.CITED not in text:
        missing.append(f"how to cite {cp.CITED}")
    if not missing:
        return []
    return [Finding("caption", "The caption you wrote doesn't say " + " or ".join(missing)
                    + ".", "note", ("caption", ""), "Write the caption again",
                    details=["Writing it again starts from the plot (your own words go); "
                             "or add them yourself in the Map tab's Caption box."])]


def summary(findings: Sequence[Finding]) -> str:
    n = len(findings)
    return "Nothing to look at" if not n else f"{n} thing{'s' if n != 1 else ''} to look at"
