"""
draw.py

Drawing, the worker-thread half: render / render_view (to an image,
layered when a cache is given) and save (to a file), and reading back the
vector layers' arrow scale once drawn.

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import perf
from esdtools.render.fields import draw_order
from esdtools.render.layer_data import LayerData
from esdtools.render.vectors import _VECTOR_CAPTURE
from esdtools.render.figure import build_figure, _font_context, _view_of
from esdtools.render.layered import LayerCache, _LayeredUnsafe, _render_layered


#: Formats written as pixels (the rest are vector).
RASTER_FORMATS = ("png", "jpg", "jpeg", "tif", "tiff", "webp", "")


def is_raster(fmt: str) -> bool:
    """A picture format (PNG, JPEG ...) rather than a vector one (PDF, SVG)."""
    return str(fmt or "").lower().lstrip(".") in RASTER_FORMATS


def save_geometry(screen_in: Tuple[float, float], width_in: float, dpi: float,
                  fmt: str) -> Tuple[float, float, float]:
    """(figure width, height in inches, dpi) for saving the figure exactly as
    it is on screen.

    Text, lines and margins are sized in points, so a figure drawn at another
    size in inches than the screen's has everything smaller (or bigger)
    relative to it: a 10-inch figure saved from an 8-inch window had its text
    at 80%. So the figure is always drawn at the screen's size in inches, and
    the size asked for comes from the resolution instead: a picture (PNG,
    JPEG) is written at the dpi that makes it `width_in` * `dpi` pixels wide;
    a vector file (PDF, SVG) is the on-screen figure itself, which scales to
    any size (its text and lines with it)."""
    sw, sh = screen_in
    if str(fmt).lower() in RASTER_FORMATS:
        return sw, sh, float(dpi) * float(width_in) / max(sw, 1e-6)
    return sw, sh, float(dpi)


def capture_vector_scale(state: Dict[str, Any], layers: Sequence["LayerData"],
                         width_px: int, height_px: int, dpi: float,
                         opts: Optional[Dict[str, Any]]) -> Dict[int, Dict[str, float]]:
    """Draw one reference figure and read back each vector layer's actual
    (auto or not) arrow scale and reference-arrow value, once drawn.

    matplotlib only settles a quiver's autoscale when the figure is actually
    drawn (fig.canvas.draw()), so this renders a real figure — the same way
    the Plot page's own preview does — rather than trying to compute the
    scale by hand.
    """
    sink: Dict[int, Dict[str, Any]] = {}
    _VECTOR_CAPTURE.sink = sink
    try:
        render(state, layers, width_px, height_px, dpi, opts)
    finally:
        _VECTOR_CAPTURE.sink = None
    return vector_scales_from(sink)


def vector_scales_from(sink: Dict[int, Dict[str, Any]]) -> Dict[int, Dict[str, float]]:
    """{layer index: {"arrow_scale", "key_value"}} from what _draw_vector
    noted while a figure was drawn (see capture_vector_scale). A layer with
    no arrow to show gives no scale (matplotlib picked none)."""
    out = {}
    for index, info in sink.items():
        q = info.get("q")
        scale = None if info.get("empty") else getattr(q, "scale", None)
        entry = {}
        if scale:
            entry["arrow_scale"] = float(scale)
        if info.get("key_value") is not None:
            entry["key_value"] = float(info["key_value"])
        if entry:
            out[index] = entry
    return out


def render(state: Dict[str, Any], layers: Sequence[LayerData],
           width_px: int, height_px: int, dpi: float = 100.0,
           opts: Optional[Dict[str, Any]] = None) -> np.ndarray:
    """The figure as an (h, w, 4) uint8 RGBA array."""
    return render_view(state, layers, width_px, height_px, dpi, opts)[0]


def render_view(state: Dict[str, Any], layers: Sequence[LayerData],
                width_px: int, height_px: int, dpi: float = 100.0,
                opts: Optional[Dict[str, Any]] = None, fast: int = 0,
                cache: Optional["LayerCache"] = None):
    """(rgba, axes, limits) for the interactive map.

    `axes` is the map's rectangle in image pixels (left, top, width, height),
    and `limits` its (x0, x1, y0, y1) in the projection's coordinates: what
    the canvas needs to turn a cursor position into a place on the map.

    With a `cache` (a LayerCache the caller keeps), full drawings are made
    in layers (see LayerCache) so that restyling one layer redraws only it.
    """
    what = "preview" if fast else "full"
    # "On top" / "At the bottom": each layer's place, before the layers are
    # keyed for reuse (a layer moved is drawn again).
    layers = draw_order(layers)
    with perf.job(f"draw {what}  {width_px}x{height_px} px"), _font_context(opts):
        failed = None
        section = any(getattr(d, "view", "map") != "map" for d in layers)
        from esdtools.render import legend as _lg
        # (The legend is a part of its own there, redrawn whenever it or any
        # layer changes: render/layered._legend_key.)
        if cache is not None and not fast and cache.enabled and not section:
            try:
                return _render_layered(state, layers, width_px, height_px, dpi, opts, cache)
            except Exception as exc:              # noqa: BLE001 - drawn in one go instead
                failed = exc
                cache.reset()
        fig = build_figure(state, layers, width_px, height_px, dpi, opts, fast)
        with perf.step("draw: total"):
            fig.canvas.draw()
        rgba = np.asarray(fig.canvas.buffer_rgba()).copy()
        sink = getattr(_lg.CAPTURE, "sink", None)
        if sink is not None:
            sink["corner"] = _lg.placed_corner(fig)      # (the Legend card's X and Y)
        if failed is not None:
            # Drawing in one go worked, so it was the parts: stop making them.
            if not isinstance(failed, _LayeredUnsafe):
                import traceback
                traceback.print_exception(type(failed), failed, failed.__traceback__)
            cache.disable(str(failed))
            perf.note(f"layered drawing off: {failed}")
        return (rgba,) + _view_of(fig, rgba.shape[0])


#: Tight margins: this much (inches) is left around everything drawn.
TIGHT_PAD_IN = 0.06

#: What Save figure writes: the whole figure, the figure without its
#: colorbars, or only the colorbars.
SAVE_PARTS = {"all": "Whole figure", "map": "Without colorbars", "colorbar": "Colorbars only"}


def colorbar_axes(fig) -> list:
    """The figure's colorbar axes (colorbars.py marks them)."""
    return [a for a in fig.axes if getattr(a, "_cp_colorbar", False)]


def colorbars_bbox(fig, pad_in: float = 0.06):
    """The box around every colorbar with its ticks and label, in inches
    (for savefig's bbox_inches), or None when the figure has none."""
    from matplotlib.transforms import Bbox
    caxes = colorbar_axes(fig)
    if not caxes:
        return None
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    box = Bbox.union([a.get_tightbbox(renderer) for a in caxes])
    return box.transformed(fig.dpi_scale_trans.inverted()).padded(pad_in)


def save(path: str, state: Dict[str, Any], layers: Sequence[LayerData],
         width_in: float = 10.0, height_in: float = 6.5, dpi: int = 200,
         opts: Optional[Dict[str, Any]] = None, transparent: bool = False,
         fmt: str = "", part: str = "all", tight: bool = False,
         fields_as_image: bool = False) -> None:
    """Write the figure to a file; the format comes from `fmt` or the extension.

    `transparent` clears the paper around the map (as in Projection Studio,
    the map's own background stays unless the Background is None). `part`
    (SAVE_PARTS): "map" draws the figure with no colorbar (the map takes
    their room), "colorbar" writes only the colorbars, cut out of the whole
    figure as drawn (so they are exactly the size they are there). `tight`
    trims the empty margins (matplotlib's bbox_inches="tight", which measures
    every artist: titles, gridline labels, colorbars, reference arrows), so
    nothing drawn outside the map is cut. `fields_as_image` (PDF, SVG): the
    shading of filled and gridded layers embedded as an image at `dpi`, while
    the map, lines, arrows and text stay vectors (matplotlib's per-artist
    rasterization, Artist.set_rasterized:
    https://matplotlib.org/stable/gallery/misc/rasterization_demo.html);
    the file is much smaller and opens faster. Off: everything a vector.
    """
    import dataclasses
    import os

    if part == "map":
        layers = [dataclasses.replace(d, settings=dict(d.settings, colorbar=False))
                  for d in layers]
    with perf.job(f"save {os.path.basename(path)}  {width_in:g}x{height_in:g} in, {dpi} dpi"), \
            _font_context(opts):
        fig = build_figure(state, layers, int(width_in * 100), int(height_in * 100), 100.0, opts)
        face = fig.get_facecolor()
        if transparent and fmt != "jpg":
            fig.patch.set_alpha(0.0)
            ax = fig.axes[0]
            if state.get("content", {}).get("background") == "none":
                ax.patch.set_alpha(0.0)
            face = "none"
        if fields_as_image and not is_raster(fmt or os.path.splitext(path)[1][1:]):
            import warnings
            from esdtools.render.fields import SHADED
            for artist in fig.findobj(lambda a: getattr(a, SHADED, False)):
                # matplotlib warns that a ContourSet's rasterization "will be
                # ignored" (its draw lacks the marker), yet it is rasterized:
                # the filled ContourSet draws through Collection.draw, which has it.
                with warnings.catch_warnings():
                    warnings.filterwarnings("ignore", message="Rasterization of")
                    artist.set_rasterized(True)
        kwargs = {"format": "jpeg" if fmt == "jpg" else fmt} if fmt else {}
        if tight and part != "colorbar":
            kwargs["bbox_inches"] = "tight"
            kwargs["pad_inches"] = TIGHT_PAD_IN
        if part == "colorbar":
            box = colorbars_bbox(fig)
            if box is None:
                raise ValueError("this figure has no colorbar to save")
            kwargs["bbox_inches"] = box
        # The figure's alt text in the file's own description (core/alt_text.py).
        from esdtools.core.alt_text import metadata_for
        meta = metadata_for(fmt or os.path.splitext(path)[1][1:],
                            str((opts or {}).get("alt_text") or ""))
        if meta and part != "colorbar":
            kwargs["metadata"] = meta
        with perf.step("draw and write the file"):
            fig.savefig(path, dpi=dpi, facecolor=face, **kwargs)
