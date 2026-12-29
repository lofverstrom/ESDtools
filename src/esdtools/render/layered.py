"""
layered.py

Layered drawing: the map and each layer drawn as images of their own
(LayerCache), so restyling one layer redraws only that one.

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import threading as _threading
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import perf
from esdtools.render.defaults import key_bands, options_for
from esdtools.render.layer_data import LayerData
from esdtools.render.colorbars import _bar_for
from esdtools.core import timeline
from esdtools.render.figure import (
    build_figure, _children_of, _frame_words, _layer_title, _view_of,
)


# ---------------------------------------------------------------------------
# Layered drawing: restyle one layer, redraw only that layer
# ---------------------------------------------------------------------------
#: The alternating frame's lines (maps/codegen.FRAME_GID).
FRAME_GID = "alternating-frame"


class _LayeredUnsafe(RuntimeError):
    """Something drawn doesn't split cleanly into layers; draw in one go."""


class LayerCache:
    """Pictures of the parts of the last full drawing, to reuse.

    The figure is drawn in parts, bottom to top: the background; each run of
    map features between two data layers (fills, coastlines, gridlines...);
    each data layer; each colorbar. The parts are stacked into one picture
    (an image drawn on a transparent background and laid over another looks
    exactly as if both were drawn together). When one layer's style changes,
    only that layer is built and drawn again; the map and the other layers
    come from here.

    A new view, size, title or colorbar layout moves everything, so that
    drawing is made in one go (the quickest) and the parts are made from the
    next change on. Only the parts of the latest drawing are kept.
    """

    def __init__(self):
        self.enabled = True
        self.why_off = ""
        self.geometry: Optional[str] = None
        self.images: Dict[Any, np.ndarray] = {}
        #: Runs of reused parts already stacked into one picture.
        self.stacks: Dict[Any, np.ndarray] = {}
        self.layers: Dict[Any, Dict[str, Any]] = {}
        #: The legend's corner in the drawing its picture comes from.
        self.legend_corner = None
        #: Where the map sat in the drawing the kept pictures come from.
        self.box: Optional[Tuple[float, ...]] = None
        self.lock = _threading.Lock()

    def reset(self, geometry: Optional[str] = None):
        self.geometry = geometry
        self.box = None
        self.images.clear()
        self.stacks.clear()
        self.layers.clear()

    def disable(self, why: str):
        self.enabled = False
        self.why_off = why
        self.reset()


def _geometry_key(state, layers, width_px, height_px, dpi, opts) -> str:
    """Everything that decides where the map and the colorbars sit."""
    import json

    bars = []
    for d in layers:
        # A layer has a colorbar exactly when _bar_for says so (not with One
        # color, nor with its shading off): the layout follows.
        if d.kind in ("filled", "gridded") and _bar_for(d, None) is not None:
            s = d.settings
            bars.append([d.index, d.label, {k: s.get(k) for k in sorted(s)
                                            if k.startswith("cbar_")}])
    # Reference arrows' bands move the map too (a layer's own arrow is part of
    # that layer, but the room kept for it is part of the layout).
    o = options_for(opts)
    # The frame's words ({date}, {step} ...) change with every time step, but
    # only matter through the titles that use them: the titles as they read
    # go in the key instead, so stepping through time keeps the map, its
    # features and the colorbars' places, and redraws only the layers (a
    # title with {date} in it still changes the key, and is drawn again).
    # The legend inside the map is a part of its own (_legend_key): a change
    # to it moves nothing. Outside the map it may take room: then it counts.
    if not str((o.get("legend") or {}).get("loc") or "").startswith("outside"):
        o.pop("legend", None)
    # The alternating frame is a part of its own too (_frame_key): its look
    # moves nothing.
    state = _without_frame(state)
    words = _frame_words(o, layers)
    titles = [timeline.fill(o["titles"].get(k) or "", words)
              for k in ("left", "center", "right")]
    o.pop("frame", None)
    return json.dumps([state, o, titles, width_px, height_px, dpi, bars,
                       key_bands(layers)], sort_keys=True, default=str)


#: A layer's settings that are only the legend's words: not part of the
#: layer's own drawing (the legend's part has them: _legend_key).
LEGEND_ONLY = ("legend_label", "hl_legend_label")


def _layer_key(d: LayerData):
    """What a layer's drawing depends on (with the geometry): its data (the
    arrays themselves) and its settings (but its words in the legend)."""
    import json

    arrays = (d.z, d.u, d.v, d.lon, d.lat)
    own = {k: v for k, v in d.settings.items() if k not in LEGEND_ONLY}
    return (d.index, d.kind, d.vector_style, tuple(id(a) for a in arrays),
            json.dumps(own, sort_keys=True, default=str)), arrays


def _legend_key(layers, opts) -> str:
    """What the legend's picture depends on: its settings and each layer's
    name, kind and settings (its entry's words, colors, lines)."""
    import json

    o = options_for(opts)
    # (The data too: placed at the "best" spot, it keeps clear of it.)
    return json.dumps([o.get("legend"), o.get("font_family"),
                       [(d.index, d.name, d.kind, d.vector_style, d.settings,
                         [id(a) for a in (d.z, d.u, d.v, d.lon, d.lat)]) for d in layers]],
                      sort_keys=True, default=str)


#: The map's edge settings that are only the alternating frame's look.
FRAME_ONLY = ("frame", "colors", "width", "step")


def _without_frame(state):
    """The map state without the frame's look (for the layout key)."""
    content = (state or {}).get("content") if isinstance(state, dict) else None
    edge = content.get("edge") if isinstance(content, dict) else None
    if not isinstance(edge, dict):
        return state
    out = dict(state)
    out["content"] = dict(content)
    out["content"]["edge"] = {k: v for k, v in edge.items() if k not in FRAME_ONLY}
    return out


def _frame_key(state) -> str:
    """What the alternating frame's picture depends on (with the layout)."""
    import json
    content = (state or {}).get("content") if isinstance(state, dict) else None
    edge = content.get("edge") if isinstance(content, dict) else None
    edge = edge if isinstance(edge, dict) else {}
    return json.dumps({k: edge.get(k) for k in FRAME_ONLY}, sort_keys=True, default=str)


def _tell_corner(corner) -> None:
    """The legend's corner as drawn, for the interactive canvas (legend.CAPTURE)."""
    from esdtools.render import legend as _lg
    sink = getattr(_lg.CAPTURE, "sink", None)
    if sink is not None:
        sink["corner"] = corner


def _render_layered(state, layers, width_px, height_px, dpi, opts, cache: LayerCache):
    layers = list(layers)
    geo = _geometry_key(state, layers, width_px, height_px, dpi, opts)
    with cache.lock:
        def one_pass(why):
            # A new view or layout: everything moves, so one pass is quickest.
            cache.reset(geo)
            perf.note(f"one pass ({why})")
            fig = build_figure(state, layers, width_px, height_px, dpi, opts)
            with perf.step("draw: total"):
                fig.canvas.draw()
            cache.box = _map_box(fig)
            from esdtools.render import legend as _lg
            cache.legend_corner = _lg.placed_corner(fig)
            _tell_corner(cache.legend_corner)
            rgba = np.asarray(fig.canvas.buffer_rgba()).copy()
            return (rgba,) + _view_of(fig, rgba.shape[0])

        if geo != cache.geometry or not layers:
            return one_pass("new view or layout")
        from esdtools.render import insets
        if insets.is_on(opts):
            # An inset is axes of its own, over the map: drawn with it, in one go.
            return one_pass("a map inset")

        keyed = [_layer_key(d) for d in layers]
        keys = [k for k, _arrays in keyed]
        skip = {pos for pos, k in enumerate(keys) if k in cache.layers}
        legend = _legend_key(layers, opts)
        frame = _frame_key(state)
        result = _draw_parts(state, layers, width_px, height_px, dpi, opts, cache, geo,
                             keyed, skip, legend, frame)
        if result is None:
            # The layers stack differently than last time: build them all.
            result = _draw_parts(state, layers, width_px, height_px, dpi, opts, cache, geo,
                                 keyed, set(), legend, frame)
        if result is _MOVED:
            # The map sits elsewhere than in the pictures kept (something the
            # layout key missed): never stack parts of two layouts.
            return one_pass("the map moved")
        return result


#: _draw_parts' answer when the map isn't where the kept pictures have it.
_MOVED = object()


def _map_box(fig) -> Tuple[float, ...]:
    """Where the map's axes sit in the figure (fractions), to the pixel."""
    return tuple(round(v, 4) for v in fig.axes[0].get_position().bounds)


def _draw_parts(state, layers, width_px, height_px, dpi, opts, cache, geo, keyed, skip,
                legend_key: str = "", frame_key: str = ""):
    keys = [k for k, _a in keyed]
    parts: Dict[str, Any] = {}
    fig = build_figure(state, layers, width_px, height_px, dpi, opts, 0, skip, parts)
    ax = fig.axes[0]
    if skip and _map_box(fig) != cache.box:
        return _MOVED
    cache.box = _map_box(fig)
    for pos, arts in parts["layers"].items():
        cache.layers[keys[pos]] = {"zs": [float(a.get_zorder()) for a in arts],
                                   "arrays": keyed[pos][1]}   # held so ids stay unique

    # Everything in the map's axes, in matplotlib's drawing order (by zorder,
    # then as added), with the reused layers standing in where they'd be.
    owner = {id(a): pos for pos, arts in parts["layers"].items() for a in arts}
    children = _children_of(ax)
    child_ids = {id(c) for c in children}
    extra = [a for a in ax.get_children() if a is not ax.patch and id(a) not in child_ids]
    seq = []                  # (zorder, order, group, token, artist or None)
    map_n = 0

    def add_map(a):
        nonlocal map_n
        if getattr(a, "_cp_legend", False):
            # The legend: a part of its own, not counted among the map's, so
            # showing, hiding or changing it leaves the map's parts as kept.
            seq.append((float(a.get_zorder()), len(seq), "legend", ("legend",), a))
            return
        gid = a.get_gid() if hasattr(a, "get_gid") else None
        if gid == FRAME_GID:
            # The alternating frame: the same (maps/codegen.frame_lines).
            seq.append((float(a.get_zorder()), len(seq), "frame", ("frame",), a))
            return
        seq.append((float(a.get_zorder()), len(seq), "map", ("m", map_n), a))
        map_n += 1

    by_slot: Dict[int, List[int]] = {}
    for pos in sorted(skip):
        by_slot.setdefault(parts["slots"][pos], []).append(pos)
    counters: Dict[int, int] = {}
    for i in range(len(children) + 1):
        for pos in by_slot.get(i, []):
            for k, z in enumerate(cache.layers[keys[pos]]["zs"]):
                seq.append((z, len(seq), pos, ("L", layers[pos].index, k), None))
        if i == len(children):
            break
        a = children[i]
        if id(a) in owner:
            pos = owner[id(a)]
            k = counters.get(pos, 0)
            counters[pos] = k + 1
            seq.append((float(a.get_zorder()), len(seq), pos, ("L", layers[pos].index, k), a))
        else:
            add_map(a)
    for a in extra:                           # spines, titles, axis
        add_map(a)
    seq.sort(key=lambda e: (e[0], e[1]))

    # Runs of one group in a row become one part each.
    runs: List[List[tuple]] = []
    for e in seq:
        if runs and runs[-1][0][2] == e[2]:
            runs[-1].append(e)
        else:
            runs.append([e])

    def run_key(run):
        group = run[0][2]
        tokens = tuple(e[3] for e in run)
        if group == "legend":
            return ("legend", legend_key)
        if group == "frame":
            return ("frame", frame_key)
        return ("map", tokens) if group == "map" else ("layer", keys[group], tokens)

    plan = [("base", ("base",), None)]
    for run in runs:
        plan.append(("run", run_key(run), run))
    for pos, d in enumerate(layers):
        if pos in parts["caxes"]:
            plan.append(("cbar", ("cbar", keys[pos]), parts["caxes"][pos]))
        elif pos in skip and d.kind in ("filled", "gridded") and _bar_for(d, None) is not None:
            plan.append(("cbar", ("cbar", keys[pos]), None))
    for kind, key, run in plan:
        if key in cache.images:
            continue
        if kind == "cbar" and run is None or kind == "run" and any(e[4] is None for e in run):
            return None                        # a reused layer is needed as artists

    # Draw what isn't kept, one part at a time, with everything else hidden.
    everything = [a for e in seq if e[4] is not None for a in [e[4]]]
    fig_items = [fig.patch, ax.patch] + list(fig.texts) + list(parts["caxes"].values())
    # Hiding is done by swapping each hidden artist's draw for one that does
    # nothing (not set_visible, which not every artist honours).
    own_draw = {id(a): a.__dict__.get("draw") for a in everything + fig_items}

    def hide(a):
        a.draw = _draw_nothing

    def unhide(a):
        before = own_draw[id(a)]
        if before is None:
            a.__dict__.pop("draw", None)
        else:
            a.draw = before
    n_children = len(_children_of(ax))
    images: List[Tuple[Any, np.ndarray, bool]] = []      # (key, picture, reused)
    reused = 0
    try:
        for kind, key, run in plan:
            if key in cache.images:
                images.append((key, cache.images[key], True))
                reused += 1
                continue
            show = ([fig.patch, ax.patch] + list(fig.texts) if kind == "base"
                    else [run] if kind == "cbar" else [e[4] for e in run])
            for a in everything + fig_items:
                hide(a)
            for a in show:
                unhide(a)
            # (whole passes, overhead included; the "draw:" lines are the artists alone)
            label = ("pass: background" if kind == "base" else "pass: colorbar"
                     if kind == "cbar" else "pass: map features" if run[0][2] == "map"
                     else "pass: legend" if run[0][2] == "legend"
                     else "pass: frame" if run[0][2] == "frame"
                     else f"pass: {_layer_title(layers[run[0][2]])}")
            with perf.step(label):
                fig.canvas.draw()
            if len(_children_of(ax)) != n_children:
                raise _LayeredUnsafe("drawing added artists to the map")
            img = np.asarray(fig.canvas.buffer_rgba()).copy()
            cache.images[key] = img
            if key[0] == "legend":
                from esdtools.render import legend as _lg
                cache.legend_corner = _lg.placed_corner(fig)
            images.append((key, img, False))
    finally:
        for a in everything + fig_items:
            unhide(a)

    # Keep only what this drawing used.
    used = {key for _k, key, _r in plan}
    for key in list(cache.images):
        if key not in used:
            del cache.images[key]
    for key in list(cache.layers):
        if key not in keys:
            del cache.layers[key]
    _tell_corner(getattr(cache, "legend_corner", None) if any(
        k[0] == "legend" for _k, k, _r in plan) else None)
    perf.note(f"layered, {reused} of {len(plan)} parts reused")
    with perf.step("stack the parts"):
        # Parts reused side by side are stacked once and kept that way, so
        # restyling one layer stacks three pictures: below, it, above.
        segments: List[Tuple[Optional[tuple], List[np.ndarray]]] = []
        for key, img, was_reused in images:
            if was_reused and segments and segments[-1][0] is not None:
                segments[-1] = (segments[-1][0] + (key,), segments[-1][1] + [img])
            else:
                segments.append(((key,) if was_reused else None, [img]))
        pictures, stacks_used = [], set()
        for keys_run, imgs in segments:
            if keys_run is None or len(imgs) == 1:
                pictures += imgs
                continue
            stacks_used.add(keys_run)
            if keys_run not in cache.stacks:
                cache.stacks[keys_run] = composite(imgs)
            pictures.append(cache.stacks[keys_run])
        for key in list(cache.stacks):
            if key not in stacks_used:
                del cache.stacks[key]
        rgba = composite(pictures)
    return (rgba,) + _view_of(fig, rgba.shape[0])


def _draw_nothing(*_args, **_kwargs):
    return None


def composite(images: Sequence[np.ndarray]) -> np.ndarray:
    """Lay RGBA pictures (straight alpha, uint8) over each other, first at the
    bottom. Qt does it when it's there (quick); numpy otherwise."""
    images = [np.ascontiguousarray(im) for im in images]
    if len(images) == 1:
        return images[0].copy()
    try:
        return _composite_qt(images)
    except Exception:                          # noqa: BLE001 - no Qt, or an old one
        pass
    dst = images[0].copy()
    for src in images[1:]:
        _over(dst, src)
    return dst


def _composite_qt(images: Sequence[np.ndarray]) -> np.ndarray:
    from PySide6.QtGui import QImage, QPainter

    h, w = images[0].shape[:2]
    out = QImage(w, h, QImage.Format_RGBA8888_Premultiplied)
    out.fill(0)
    painter = QPainter(out)
    keep = []                                  # the bytes must outlive the painting
    try:
        for im in images:
            keep.append(im)                    # (contiguous: Qt reads it in place)
            painter.drawImage(0, 0, QImage(im.data, w, h, 4 * w, QImage.Format_RGBA8888))
    finally:
        painter.end()
    out = out.convertToFormat(QImage.Format_RGBA8888)
    arr = np.frombuffer(out.constBits(), np.uint8, count=out.sizeInBytes())
    return arr.reshape(h, out.bytesPerLine() // 4, 4)[:, :w].copy()


def _over(dst: np.ndarray, src: np.ndarray) -> None:
    """`src` over `dst`, in place (straight alpha), within the box where
    `src` has anything drawn."""
    a = src[..., 3]
    rows = np.flatnonzero(a.any(axis=1))
    if rows.size == 0:
        return
    cols = np.flatnonzero(a[rows[0]:rows[-1] + 1].any(axis=0))
    box = (slice(rows[0], rows[-1] + 1), slice(cols[0], cols[-1] + 1))
    s, d = src[box], dst[box]
    sa = s[..., 3:4].astype(np.uint16)
    if np.all(d[..., 3] == 255):
        # Onto an opaque picture (the usual case: the figure's background is
        # at the bottom): whole-number arithmetic, quick.
        x = s[..., :3] * sa + d[..., :3] * (255 - sa) + 128      # fits in uint16
        d[..., :3] = ((x + (x >> 8)) >> 8).astype(np.uint8)      # x / 255, rounded
        return
    sf = s.astype(np.float32) / 255.0
    df = d.astype(np.float32) / 255.0
    a_s, a_d = sf[..., 3:4], df[..., 3:4]
    oa = a_s + a_d * (1.0 - a_s)
    rgb = (sf[..., :3] * a_s + df[..., :3] * a_d * (1.0 - a_s)) / np.maximum(oa, 1e-6)
    d[...] = np.clip(np.concatenate([rgb, oa], axis=-1) * 255.0 + 0.5, 0, 255).astype(np.uint8)
