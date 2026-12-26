"""
scaled.py

A matplotlib SubFigure drawn smaller (or bigger) as a whole, like a picture:
everything in points in it (text, line widths, dashes, markers, tick
lengths, label and title pads, colorbar room) is multiplied by one scale.
No Qt.

Why: the Plot page draws a figure at the window's size in inches, and text,
lines and gaps are sized in points. A panel of a multi-panel figure is
smaller than that window, so drawn as it is, its text would be as big in
points, and so much bigger relative to the panel, than on the Plot page
(and the gridline labels' gaps wider). A ScaledSubFigure with scale =
panel width / window width shows the panel exactly as the Plot page does,
only smaller, in PNG, PDF and SVG alike (render/composer.py).

How (three parts, all needed):

  * While the panel is being built, its `dpi` is its parent's times the
    scale, and so is its `dpi_scale_trans` (points -> pixels): the panel is
    laid out as a figure of (its size / scale) inches, the Plot page's size.
  * While it is drawn, the whole figure's dpi number is the scale times
    itself too (matplotlib reads the top figure's dpi for annotation
    offsets, marker and scatter sizes, axis label pads...); only the number:
    the figure's transforms, and so where the panel sits, stay as they are.
  * Sizes in points that the *renderer* turns into pixels (font sizes, line
    widths, dashes, marker sizes) are multiplied by the scale on their way
    to it: the SubFigure draws through _ScaledRenderer, which passes every
    call on to the real renderer (Agg, PDF, SVG, PS) with those sizes scaled.

Borrowed: the SubFigure's own drawing and its registration with its parent
are matplotlib's (lib/matplotlib/figure.py: SubFigure.draw,
FigureBase.add_subfigure, which add_scaled_subfigure repeats), and the
wrapping renderer follows matplotlib's PathEffectRenderer
(lib/matplotlib/patheffects.py), which wraps a renderer the same way, passing
on what it doesn't change:
  https://github.com/matplotlib/matplotlib/blob/main/lib/matplotlib/figure.py
  https://github.com/matplotlib/matplotlib/blob/main/lib/matplotlib/patheffects.py
  https://matplotlib.org/stable/api/backend_bases_api.html (the renderer's
  methods: draw_path, draw_markers, draw_path_collection, draw_text, ...)
"""
from __future__ import annotations

from typing import Any


class _ScaledRenderer:
    """A renderer that draws through another, with every size in points
    (text, line widths, dashes, marker sizes) multiplied by `scale`."""

    def __init__(self, renderer, scale: float, root=None):
        self._renderer = renderer
        self._scale = float(scale)
        self._root = root               # the top Figure (see start_rasterizing)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._renderer, name)

    # -- sizes ------------------------------------------------------------------------
    def points_to_pixels(self, points):
        return self._renderer.points_to_pixels(points) * self._scale

    def _prop(self, prop):
        p = prop.copy()
        p.set_size(prop.get_size_in_points() * self._scale)
        return p

    def _gc(self, gc):
        s = self._scale
        out = self._renderer.new_gc()
        out.copy_properties(gc)
        out.set_linewidth(gc.get_linewidth() * s)
        offset, dashes = gc.get_dashes()
        if dashes is not None:
            out.set_dashes((offset or 0.0) * s, [d * s for d in dashes])
        if hasattr(gc, "get_hatch_linewidth") and hasattr(out, "set_hatch_linewidth"):
            out.set_hatch_linewidth(gc.get_hatch_linewidth() * s)
        return out

    # -- rasterized parts of a PDF or SVG ----------------------------------------------
    # MixedModeRenderer sets the figure's dpi (to the raster's, then back) when an
    # artist is rasterized: the scale is put back on the number afterwards.
    def _rescale_root(self):
        if self._root is not None:
            self._root._dpi = self._root._dpi * self._scale

    def start_rasterizing(self):
        self._renderer.start_rasterizing()
        self._rescale_root()

    def stop_rasterizing(self):
        self._renderer.stop_rasterizing()
        self._rescale_root()

    # -- drawing ----------------------------------------------------------------------
    def draw_path(self, gc, path, transform, rgbFace=None):
        g = self._gc(gc)
        try:
            self._renderer.draw_path(g, path, transform, rgbFace)
        finally:
            g.restore()

    def draw_markers(self, gc, marker_path, marker_trans, path, trans, rgbFace=None):
        g = self._gc(gc)
        try:
            self._renderer.draw_markers(g, marker_path, marker_trans, path, trans, rgbFace)
        finally:
            g.restore()

    def draw_path_collection(self, gc, master_transform, paths, all_transforms, offsets,
                             offset_trans, facecolors, edgecolors, linewidths, linestyles,
                             antialiaseds, urls, offset_position, **kwargs):
        s = self._scale
        widths = [w * s for w in linewidths] if linewidths is not None else linewidths
        styles = []
        for style in linestyles if linestyles is not None else []:
            offset, dashes = style
            styles.append(((offset or 0.0) * s, None if dashes is None else
                           [d * s for d in dashes]))
        g = self._gc(gc)
        try:
            self._renderer.draw_path_collection(
                g, master_transform, paths, all_transforms, offsets, offset_trans,
                facecolors, edgecolors, widths, styles if linestyles is not None else linestyles,
                antialiaseds, urls, offset_position, **kwargs)
        finally:
            g.restore()

    def draw_quad_mesh(self, gc, *args, **kwargs):
        g = self._gc(gc)
        try:
            self._renderer.draw_quad_mesh(g, *args, **kwargs)
        finally:
            g.restore()

    def draw_gouraud_triangles(self, gc, *args, **kwargs):
        g = self._gc(gc)
        try:
            self._renderer.draw_gouraud_triangles(g, *args, **kwargs)
        finally:
            g.restore()

    def draw_text(self, gc, x, y, s, prop, angle, ismath=False, mtext=None):
        g = self._gc(gc)
        try:
            self._renderer.draw_text(g, x, y, s, self._prop(prop), angle, ismath=ismath,
                                     mtext=mtext)
        finally:
            g.restore()

    def draw_tex(self, gc, x, y, s, prop, angle, *, mtext=None):
        self._renderer.draw_tex(gc, x, y, s, self._prop(prop), angle, mtext=mtext)

    def get_text_width_height_descent(self, s, prop, ismath):
        return self._renderer.get_text_width_height_descent(s, self._prop(prop), ismath)


def _root(fig):
    """The top Figure of a SubFigure (matplotlib 3.10's get_figure(root=True),
    written so it also works with older ones: Plot Studio needs >= 3.6)."""
    root = getattr(fig, "_root_figure", None)
    if root is not None:
        return root
    while getattr(fig, "_parent", None) is not None:
        fig = fig._parent
    return fig


def _scaled_class():
    """ScaledSubFigure, made on first use (matplotlib imported only then)."""
    from matplotlib.figure import SubFigure
    from matplotlib.transforms import Affine2D

    class ScaledSubFigure(SubFigure):
        """A SubFigure whose contents are drawn `scale` times their size in
        points (see the module)."""

        def __init__(self, parent, subplotspec, *, scale: float = 1.0, **kwargs):
            self._cp_scale = float(scale)
            self._cp_drawing = False
            super().__init__(parent, subplotspec, **kwargs)
            # Points -> pixels at the parent's dpi, times the scale.
            self._cp_scale_tr = Affine2D().scale(self._cp_scale)
            self.dpi_scale_trans = self._cp_scale_tr + parent.dpi_scale_trans
            self._cp_renderers: dict = {}

        @property
        def dpi(self):
            # While drawing, the top figure's dpi already carries the scale.
            return self._parent.dpi * (1.0 if self._cp_drawing else self._cp_scale)

        @dpi.setter
        def dpi(self, value):
            self._parent.dpi = value / self._cp_scale

        def set_scale(self, scale: float) -> None:
            """Another scale (the SubFigure's box changed size with it, so
            what is in it, laid out for box / scale, stays as it is)."""
            self._cp_scale = float(scale)
            self._cp_scale_tr.clear().scale(self._cp_scale)
            self.stale = True

        def get_dpi(self):
            return self.dpi

        def _scaled(self, renderer):
            # One wrapper per renderer, kept: text sizes are cached by renderer.
            key = id(renderer)
            got = self._cp_renderers.get(key)
            if got is None or got._renderer is not renderer:
                got = _ScaledRenderer(renderer, self._cp_scale, _root(self))
                self._cp_renderers = {key: got}
            return got

        def _scaled_dpi(self, fn, renderer, *args, **kwargs):
            """fn(the wrapping renderer, ...) with the top figure's dpi number
            times the scale (its transforms untouched), put back after."""
            root = _root(self)
            saved, was = root._dpi, self._cp_drawing
            root._dpi = saved * self._cp_scale
            self._cp_drawing = True
            try:
                return fn(self._scaled(renderer), *args, **kwargs)
            finally:
                root._dpi = saved
                self._cp_drawing = was

        def draw(self, renderer):
            self._scaled_dpi(super().draw, renderer)

        def get_tightbbox(self, renderer=None, *args, **kwargs):
            if renderer is None:
                root = _root(self)
                renderer = (root._get_renderer() if hasattr(root, "_get_renderer")
                            else root.canvas.get_renderer())
            return self._scaled_dpi(super().get_tightbbox, renderer, *args, **kwargs)

    return ScaledSubFigure


_CLASS = None


def add_scaled_subfigure(fig, subplotspec, scale: float, **kwargs):
    """A ScaledSubFigure added to `fig` (FigureBase.add_subfigure's steps,
    with a ScaledSubFigure in place of the SubFigure)."""
    global _CLASS
    if _CLASS is None:
        _CLASS = _scaled_class()
    from matplotlib.figure import _stale_figure_callback
    sf = _CLASS(fig, subplotspec, scale=scale, **kwargs)
    fig.subfigs += [sf]
    sf._remove_method = fig.subfigs.remove
    sf.stale_callback = _stale_figure_callback
    fig.stale = True
    return sf
