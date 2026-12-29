"""
canvas.py

A map workspace's map (the Plot page's, Projection Studio's): the map's own
interactive canvas (ui/maps/map_canvas.py) and its floating "map tools",
drawing the whole figure (map, data layers, colorbars, titles, overlays)
instead of the bare map.

Everything interactive comes from ui/maps/map_canvas.py, unchanged:

* drag to rotate (or pan, on projections that can't rotate), Shift-drag or
  right-drag to pan, scroll to zoom around the cursor, Ctrl/Cmd-drag or the
  box tool to zoom to a rectangle, double-click to center, arrow keys, + / -
  and 0;
* instant previews: while the view moves, the last image is moved and scaled,
  and a full drawing replaces it once the view settles;
* the floating tools at the top right (zoom in, zoom out, box zoom, reset
  view, save figure, and the fold-away arrow);
* the cursor readouts at the bottom left: latitude and longitude, on
  -180..180 and on 0..360.

What changes is the drawing: a worker thread calls map_render.render_view,
so the image holds the data layers too, and reports where the map sits in it.
One readout is added, on the same row as the latitude and longitude: the
value of the top visible layer under the cursor, with its grid index.
"""
from __future__ import annotations

import copy
import math
import threading
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QLabel

from esdtools.core import settings as prefs
from esdtools.render import map_render
from esdtools.render import overlays as ov
from esdtools.ui import studio as studio_ui

_classes: Dict[str, type] = {}


def _fmt_value(v: float) -> str:
    if not np.isfinite(v):
        return "missing"
    return f"{v:.4g}"


def classes() -> Dict[str, type]:
    """PlotCanvas and PlotMapView, built on Projection Studio's classes."""
    if _classes:
        return _classes
    S = studio_ui.studio()
    MC, T, pj = S.MC, S.T, S.pj

    def _friendly_error(exc: BaseException) -> str:
        """A one-line message for a drawing that failed (Projection Studio's wording)."""
        fn = getattr(MC, "_friendly_error", None)
        if fn is None:
            try:
                from esdtools.maps import render_core
                fn = render_core.friendly_error
            except Exception:                      # noqa: BLE001
                fn = None
        if fn is not None:
            try:
                return fn(exc)
            except Exception:                      # noqa: BLE001
                pass
        text = str(exc).strip()
        return (text.splitlines()[0] if text else type(exc).__name__)[:160]

    class LayerRenderWorker(QObject):
        """Like Projection Studio's worker: one thread, newest request only.
        The layers and figure options are captured when a request is made."""

        done = Signal(object)

        def __init__(self, canvas):
            super().__init__(canvas)
            self._canvas = canvas
            #: The parts of the last full drawing, for redrawing only what changed.
            self.cache = map_render.LayerCache()
            self.cache.enabled = bool(prefs.get("layered_redraw"))
            self._cond = threading.Condition()
            self._job: Optional[tuple] = None
            self._stopping = False
            threading.Thread(target=self._run, name="plot-render", daemon=True).start()

        def submit(self, req):
            job = (req, list(self._canvas.layers), copy.deepcopy(self._canvas.options),
                   getattr(self._canvas, "vision", None))
            with self._cond:
                self._job = job
                self._cond.notify()

        def stop(self):
            with self._cond:
                self._stopping = True
                self._job = None
                self._cond.notify()

        def _run(self):
            while True:
                with self._cond:
                    while self._job is None and not self._stopping:
                        self._cond.wait()
                    if self._stopping:
                        return
                    job, self._job = self._job, None
                result = self._render(*job, cache=self.cache)
                if self._stopping:
                    return
                try:
                    self.done.emit(result)
                except RuntimeError:           # the map closed while drawing
                    return

        @staticmethod
        def _render(req, layers, options, vision=None, cache=None):
            t0 = time.perf_counter()
            res = MC.RenderResult(req.seq, req.state, req.level, 0.0)
            try:
                dpr = req.dpr
                # Only as fine as the screen shows (defaults.detail_scale_for).
                from esdtools.render.defaults import detail_scale_for
                options = dict(options or {})
                options["detail_scale"] = detail_scale_for(dpr, bool(options.get("screen_fine")))
                # Each arrow layer's scale as drawn (matplotlib settles it only
                # when drawing): the Plot page holds it while stepping through
                # time when the layer's arrows are locked ("Same length in every
                # step"). Only from full drawings: previews thin the arrows.
                sink: Dict[int, Dict[str, Any]] = {}
                map_render._VECTOR_CAPTURE.sink = sink
                from esdtools.render import legend as _lg
                placed: Dict[str, Any] = {}
                _lg.CAPTURE.sink = placed           # where the legend went (its X, Y)
                try:
                    rgba, axes, limits = map_render.render_view(
                        req.state, layers, max(50, int(req.width * dpr)),
                        max(50, int(req.height * dpr)), 100.0 * dpr, options, fast=req.level,
                        cache=cache)
                finally:
                    map_render._VECTOR_CAPTURE.sink = None
                    _lg.CAPTURE.sink = None
                if not req.level:
                    res.vectors = map_render.vector_scales_from(sink)
                    res.legend_corner = placed.get("corner")
                    res.mean = _map_mean(req.state, layers)
                if vision and vision[0] != "normal":
                    # "Seen as" on the Plot page: the whole figure as a
                    # color-blind reader sees it (the screen only: saved
                    # figures and exports keep the real colors).
                    from esdtools.core import cvd
                    rgba = cvd.simulate(np.asarray(rgba), vision[0], vision[1])
                h, w = rgba.shape[:2]
                # Qt reads the array's own memory (no bytes copy first), and
                # .copy() makes the image its own while the array is alive.
                raw = np.ascontiguousarray(rgba)
                image = QImage(raw.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()
                image.setDevicePixelRatio(dpr)
                res.image = image
                res.axes = tuple(v / dpr for v in axes)
                # A Section's limits come with its axes' scales (linear / log).
                res.limits = tuple(limits[:4])
                res.scales = tuple(limits[4:]) if len(limits) > 4 else ()
                from esdtools.render.figure import text_notes
                res.note = " ".join(text_notes())
            except Exception as exc:              # noqa: BLE001 - shown on the map
                traceback.print_exc()
                res.error = _friendly_error(exc)
            res.seconds = time.perf_counter() - t0
            return res

    _MEAN_CACHE: Dict[str, Any] = {}

    def _map_mean(state, layers):
        """The area-weighted mean of the top layer over the view's region
        (core/area_mean.py), or None. Worked out here, off the window's
        thread: a big field's cell areas take a moment the first time."""
        try:
            from esdtools.core import area_mean
            from esdtools.core import map_bridge as mb
            from esdtools.render.grids import view_box
            pj, _cg = mb.load()
            box = view_box(state, pj.build_cached(state["projection"], state["params"]))
            # The same data over the same view (a layer restyled): the same mean.
            key = (tuple(box) if box else None,) + tuple(
                (id(getattr(getattr(d, "whole", d), "z", None)), d.kind,
                 d.settings.get("sig_show"), d.settings.get("sig_mark"),
                 d.settings.get("visible")) for d in layers)
            if _MEAN_CACHE.get("key") != key:
                # (The arrays held too, so their ids can't be reused meanwhile.)
                _MEAN_CACHE.update(key=key, mean=area_mean.map_mean(layers, box),
                                   refs=[getattr(getattr(d, "whole", d), "z", None)
                                         for d in layers])
            return _MEAN_CACHE["mean"]
        except Exception:                          # noqa: BLE001 - a readout only: none
            return None

    class PlotCanvas(MC.MapCanvas):
        """Projection Studio's canvas, drawing the whole figure.

        For a Section, Hovmöller or line ("static"), the figure isn't a map:
        dragging, zooming and the keys do nothing, and the cursor reports the
        axes' own values (hoveredSection) instead of a latitude/longitude.

        The Overlays tab's items are edited here too (see overlays.py):

        * tools: rectangle, oval, polygon and line are Projection Studio's
          own drawing tools (drag, or click corner by corner); marker and
          text are placed with a click; an arrow or a circle is dragged out
          from its tail or center (or clicked twice);
        * the selected item shows handles: squares for corners and ends
          (drag to move one), small "+" circles on each edge of a line or
          polygon (drag to add a corner there), round handles to resize an
          oval or a circle, and a larger handle in the middle to move the
          whole item. Dragging the item itself also moves it. A right-click
          or Delete removes the selected corner; Delete with no corner
          selected removes the item; Esc lets go of it;
        * a click on an item (without dragging) selects it; a click on the
          empty map lets go of it.

        The canvas never changes the list itself: it reports what happened
        (overlayPlaced, overlayEdited, overlayClicked, overlayDeleteRequested)
        and the page updates the Overlays tab.
        """

        hoveredSection = Signal(object)          # (x, y) in the axes' values, or None
        #: A new item from a click/drag tool: {"kind", "points", "size"} in lon/lat.
        overlayPlaced = Signal(object)
        #: The selected item after a drag, a new corner or a removed one: (index, item).
        overlayEdited = Signal(int, object)
        #: An item was clicked on the map (-1: the empty map, let go).
        overlayClicked = Signal(int)
        #: Delete was pressed with an item (and no corner) selected.
        overlayDeleteRequested = Signal(int)
        #: The Overlays tool now on ("" when none), whichever kind it is.
        overlayToolChanged = Signal(str)
        #: A short note for the map's hint pill ("" for the usual hint).
        overlayNote = Signal(str)
        #: A full drawing is up: each arrow layer's scale and reference
        #: length as drawn, {layer index: {"arrow_scale", "key_value"}}.
        vectorsDrawn = Signal(object)
        #: A full drawing is up: the area-weighted mean of the top layer over
        #: the view (core/area_mean.AreaMean), or None.
        meanDrawn = Signal(object)
        #: "Time series at a point": the map clicked at (lon, lat) while it is on.
        pointPicked = Signal(float, float)
        #: A box dragged out with the time-series tool on: (lon0, lon1, lat0, lat1).
        regionPicked = Signal(object)
        #: That tool switched on or off (Esc here, or the button).
        pointToolChanged = Signal(bool)
        #: The pick tool (contour labels by hand) on or off: clicks come as
        #: pointPicked, as the time-series tool's, but its button stays as it was.
        pickToolChanged = Signal(bool)
        #: Find extremes on a Section or Hovmöller: a box dragged on the plot,
        #: (x0, x1, y0, y1) in the axes' own values (a click: the whole plot).
        sectionBoxDrawn = Signal(object)
        #: That tool switched off (Esc, or a box drawn).
        sectionBoxEnded = Signal()
        #: A full drawing is up: the legend's top-left corner as drawn (the
        #: plot's fractions), or None (no legend). Overlays › Legend's X, Y.
        legendPlaced = Signal(object)

        #: Tools this canvas handles itself; the rest are Projection Studio's.
        OWN_TOOLS = ("marker", "text", "arrow", "circle")
        STUDIO_TOOLS = ("rect", "ellipse", "polygon", "line")
        HANDLE_PX = 9
        #: Logical pixels per point in the drawn figure (100 dpi).
        PX_PER_PT = 100.0 / 72.0

        def __init__(self, parent=None):
            # Projection Studio's canvas starts render processes of its own;
            # this one draws with its own worker, so don't start any.
            saved = MC.render_processes
            MC.render_processes = lambda: 0
            try:
                super().__init__(parent)
            finally:
                MC.render_processes = saved
            self._static = False
            self.layers: List[map_render.LayerData] = []
            self.options: Dict[str, Any] = map_render.options_for(None)
            # Swap Projection Studio's map-only worker for one that draws layers.
            self.worker.stop()
            self.worker = LayerRenderWorker(self)
            self.worker.done.connect(self._on_result, type=Qt.QueuedConnection)
            # The zoom box in the theme's accent (Projection Studio's is violet).
            accent = QColor(T.ACCENT)
            self.band.setStyleSheet(
                f"background: rgba({accent.red()}, {accent.green()}, {accent.blue()}, 45);"
                f" border: 1px solid {T.ACCENT}; border-radius: 3px;")
            # -- Overlays tab ------------------------------------------------
            self._ov_items: List[Dict[str, Any]] = []
            self._ov_sel = -1
            self._ov_node = -1                  # selected corner of a line/polygon
            self._ov_tool = ""                  # one of OWN_TOOLS while placing
            self._ov_anchor: Optional[Tuple[float, float]] = None   # arrow tail / circle center
            self._ov_rubber: Optional[Tuple[float, float]] = None
            self._ov_press: Optional[QPoint] = None
            self._ov_drag: Optional[Dict[str, Any]] = None
            self._ov_preview: Optional[Dict[str, Any]] = None
            self._ov_click: Optional[QPoint] = None
            # -- Time series at a point --------------------------------------
            self._point_tool = False
            self._pick_only = False             # (set_point_tool(pick=True))
            self._pick_note = ""
            self._point_mark: Optional[Tuple[float, float]] = None
            #: The region whose series is shown (lon0, lon1, lat0, lat1), outlined.
            self._region_mark: Optional[Tuple[float, float, float, float]] = None
            #: A box being dragged out with the time-series tool: its press
            #: (screen, lon/lat), the longitude followed so far, and the box.
            self._pt_press = None
            self._pt_box: Optional[Tuple[float, float, float, float]] = None
            #: New lines, polygons and arrows follow great circles.
            self.great_circle_default = False
            self.drawToolChanged.connect(self._on_studio_tool)
            # -- Find extremes on a Section or Hovmöller: a box on the plot --
            self._sec_box = False
            self._sec_press: Optional[QPoint] = None

        def _on_result(self, res):
            vectors = getattr(res, "vectors", None)
            if vectors and not res.error and res.seq >= self._last_seq_done:
                self.vectorsDrawn.emit(dict(vectors))
            if not res.level and not res.error and res.seq >= self._last_seq_done:
                self.meanDrawn.emit(getattr(res, "mean", None))
                self.legendPlaced.emit(getattr(res, "legend_corner", None))
            super()._on_result(res)

        def set_content(self, layers: List[map_render.LayerData], options: Dict[str, Any]):
            """New layers or figure options: draw again at full detail."""
            # Shallow copies: the arrays are never changed in place, and a
            # layer's settings dict is replaced, not edited, when it changes.
            self.layers = [copy.copy(d) for d in layers]
            self.options = copy.deepcopy(options)
            self._submit(full=True, force=True)
            self.update()

        #: ("normal", 1.0), or a kind of color vision (cvd.VISIONS) and its
        #: severity: how the figure is shown on screen.
        vision = ("normal", 1.0)

        def set_vision(self, vision: str, severity: float = 1.0):
            """Show the figure as seen with `vision` (the screen only)."""
            new = (vision or "normal", float(severity))
            if new != self.vision:
                self.vision = new
                self._submit(full=True, force=True)
                self.update()

        def set_static(self, on: bool):
            self._static = bool(on)
            if on:
                self.set_overlay_tool("")
            else:
                self.set_section_box(False)
            self.setCursor(Qt.CrossCursor if on else Qt.OpenHandCursor)

        # -- Find extremes on a Section or Hovmöller ------------------------
        def set_section_box(self, on: bool):
            """Drag a box on the plot (a Section, Hovmöller): its extremes are
            found (sectionBoxDrawn). Esc stops."""
            on = bool(on) and self._static
            was, self._sec_box, self._sec_press = self._sec_box, on, None
            self.band.hide()
            if on:
                self.setFocus(Qt.OtherFocusReason)
            elif was:
                self.sectionBoxEnded.emit()

        def _in_axes(self, pos) -> Optional[QPoint]:
            """`pos` moved onto the plot's axes (None: no plot shown)."""
            s = self._shown
            if s is None or s.image is None or not s.limits:
                return None
            left, top, w, h = s.axes
            if w <= 0 or h <= 0:
                return None
            return QPoint(int(min(max(pos.x(), left), left + w)),
                          int(min(max(pos.y(), top), top + h)))

        def plot_limits(self) -> Optional[Tuple[float, float, float, float]]:
            """The plot's axes as shown: (x0, x1, y0, y1), or None."""
            s = self._shown
            if s is None or s.image is None or not s.limits:
                return None
            x0, x1, y0, y1 = (float(v) for v in s.limits[:4])
            return (x0, x1, y0, y1)

        def _section_box_end(self, pos):
            press, self._sec_press = self._sec_press, None
            self.band.hide()
            end = self._in_axes(pos)
            if press is None or end is None:
                return
            if (end - press).manhattanLength() < self.BOX_DRAG_PX:
                box = self.plot_limits()          # a click: the whole plot
            else:
                a, b = self._section_xy(press), self._section_xy(end)
                if a is None or b is None:
                    return
                box = (a[0], b[0], a[1], b[1])
            self.set_section_box(False)
            if box is not None:
                self.sectionBoxDrawn.emit(tuple(float(v) for v in box))

        def is_static(self) -> bool:
            return self._static

        # ============================================================ Overlays
        def set_overlays(self, items: List[Dict[str, Any]], selected: int):
            """The Overlays tab's items (normalized) and which one is selected."""
            self._ov_items = [copy.deepcopy(it) for it in items]
            if selected != self._ov_sel:
                self._ov_node = -1
            self._ov_sel = selected if 0 <= selected < len(self._ov_items) else -1
            if self._ov_sel < 0 or self._ov_items[self._ov_sel]["kind"] not in ov.NODE_KINDS \
                    or self._ov_node >= len(self._ov_items[self._ov_sel]["points"]):
                self._ov_node = -1
            if self._ov_drag is not None and self._ov_sel < 0:
                self._ov_drag = self._ov_preview = None
            self._note_editing()
            self.update()

        def overlay_tool(self) -> str:
            return self._ov_tool or (self.draw_tool if self.draw_tool in self.STUDIO_TOOLS
                                     else "")

        def overlay_busy(self) -> bool:
            """A tool is on or an item is selected (the hint pill says what to do)."""
            return bool(self.overlay_tool()) or self._ov_sel >= 0

        def set_overlay_tool(self, kind: str):
            """Switch an Overlays tool on (a kind) or off ("")."""
            kind = kind if kind in self.OWN_TOOLS + self.STUDIO_TOOLS else ""
            self._ov_anchor = self._ov_rubber = self._ov_press = None
            if kind in self.STUDIO_TOOLS:
                self._ov_tool = ""
                self.set_draw_tool(kind)          # emits drawToolChanged -> _on_studio_tool
                return
            if self.draw_tool:
                self.set_draw_tool("")
            changed = kind != self._ov_tool
            self._ov_tool = kind
            if kind and self.box_tool:
                self.set_box_tool(False)
            self.setCursor(Qt.CrossCursor if kind or self.box_tool else Qt.OpenHandCursor)
            self.update()
            if changed:
                self.overlayToolChanged.emit(kind)
                self.overlayNote.emit(self._tool_note())

        # -- Time series at a point ---------------------------------------------
        POINT_NOTE = ("Click a point, or drag a box over a region: its time series.    "
                      "Esc  stop")

        def point_tool(self) -> bool:
            return self._point_tool

        def set_point_tool(self, on: bool, pick: bool = False, note: str = ""):
            """Clicks on the map pick a point (pointPicked) while on: the
            time-series tool (its button lit, a drag a box), or with `pick`
            the pick tool for something else (contour labels placed by hand:
            clicks only, no ring, the time-series button left alone; `note`
            under the map)."""
            on = bool(on)
            if on == self._point_tool and (not on or bool(pick) == self._pick_only):
                return
            if on and self._point_tool and bool(pick) != self._pick_only:
                self.set_point_tool(False)      # (the other tool off first)
            was_pick = self._pick_only
            if on:
                self.set_overlay_tool("")
                if self.box_tool:
                    self.set_box_tool(False)
                self._pick_only, self._pick_note = bool(pick), note or ""
            self._point_tool = on
            if not on:
                self._point_mark = None
                self._region_mark = None
                self._pt_press = self._pt_box = None
                self._pick_only, self._pick_note = False, ""
            self.setCursor(Qt.CrossCursor if on else Qt.OpenHandCursor)
            self.overlayNote.emit(self._point_note() if on else "")
            if (pick if on else was_pick):
                self.pickToolChanged.emit(on)
            else:
                self.pointToolChanged.emit(on)
            self.update()

        def _point_note(self) -> str:
            return (self._pick_note or "Click on the map.    Esc  stop") if self._pick_only \
                else self.POINT_NOTE

        def set_point_mark(self, lonlat: Optional[Tuple[float, float]]):
            """The point whose series is shown, ringed on the map (None: none)."""
            self._point_mark = tuple(lonlat) if lonlat is not None else None
            if lonlat is not None:
                self._region_mark = None
            self.update()

        def set_region_mark(self, box: Optional[Tuple[float, float, float, float]]):
            """The region whose series is shown, outlined on the map (None: none)."""
            self._region_mark = tuple(float(v) for v in box) if box is not None else None
            if box is not None:
                self._point_mark = None
            self.update()

        @staticmethod
        def _box_item(box) -> Dict[str, Any]:
            lon0, lon1, lat0, lat1 = box
            return {"kind": "rect", "points": [[lon0, lat0], [lon1, lat1]]}

        def _on_studio_tool(self, kind: str):
            if kind:
                if self._ov_tool:
                    self._ov_tool = ""
                    self._ov_anchor = self._ov_rubber = None
                self.overlayToolChanged.emit(kind)
            elif not self._ov_tool:
                self.overlayToolChanged.emit("")

        def _great(self) -> bool:
            """Projection Studio's drawing preview: follow the default for new lines."""
            return bool(self.great_circle_default)

        def _tool_note(self) -> str:
            t = self._ov_tool
            if t in ("marker", "text"):
                return f"Click the map to place the {t}.    Esc  cancel"
            if t == "arrow":
                return ("Drag from the tail to the head (or click both).    "
                        "Right-drag  pan    Esc  cancel")
            if t == "circle":
                return ("Drag from the center outward (or click the center, then the "
                        "edge).    Esc  cancel")
            return ""

        def _note_editing(self):
            if self._ov_tool or self.draw_tool:
                return
            if self._ov_sel < 0:
                self.overlayNote.emit("")
                return
            k = self._ov_items[self._ov_sel]["kind"]
            if k in ov.NODE_KINDS:
                note = ("Drag ■  move a corner    Click ■ again  round it off / sharp    "
                        "Drag +  add a corner    Right-click ■  remove it    "
                        "Drag ✥  move all    Esc  done")
            elif k in ("ellipse", "circle"):
                note = "Drag ●  resize    Drag ✥ or the shape  move it    Esc  done"
            elif k == "rect":
                note = "Drag a corner  resize    Drag ✥ or the shape  move it    Esc  done"
            elif k == "arrow":
                note = "Drag an end  move it    Drag ✥  move the arrow    Esc  done"
            else:
                note = "Drag it  move it    Delete  remove it    Esc  done"
            self.overlayNote.emit(note)

        def view_center(self) -> Tuple[float, float]:
            """(lon, lat) in the middle of the map, for items added by coordinates."""
            s, crs = self._shown, self._shown_crs
            if s is not None and crs is not None:
                x0, x1, y0, y1 = s.limits[:4]
                ll = pj.lonlat_at(crs, (x0 + x1) / 2, (y0 + y1) / 2)
                if ll is not None:
                    return ll
            return self._view_lon(), 0.0

        # -- geometry on screen ---------------------------------------------
        def _item(self, i: int) -> Optional[Dict[str, Any]]:
            if self._ov_preview is not None and i == self._ov_sel:
                return self._ov_preview
            return self._ov_items[i] if 0 <= i < len(self._ov_items) else None

        def _outline_runs(self, item):
            """An item's outline on screen, as runs of points. The outline in
            lon/lat is kept (hovering asks for every item's on each move)."""
            key = (item["kind"], tuple(tuple(p) for p in item["points"]),
                   tuple(item.get("size") or ()), bool(item.get("great_circle")),
                   tuple(item.get("smooth") or ()))
            cache = self.__dict__.setdefault("_ov_outlines", {})
            if key not in cache:
                try:
                    cache[key] = ov.outline(item)
                except Exception:                   # noqa: BLE001 - nothing to show
                    cache[key] = None
                if len(cache) > 400:
                    cache.pop(next(iter(cache)))
            line = cache[key]
            return self._screen_paths(*line) if line is not None else []

        def _anchor_box(self, item):
            """A rough on-screen box (QRectF) around a marker or a text item."""
            q = self._screen_point(*item["points"][0])
            if q is None:
                return None
            k = self.PX_PER_PT
            if item["kind"] == "marker":
                r = max(8.0, item["msize"] * k / 2 + 4)
                return QRectF(q.x() - r, q.y() - r, 2 * r, 2 * r)
            h = max(8.0, item["fontsize"] * k * 0.75)
            w = max(12.0, len(item["text"] or " ") * item["fontsize"] * k * 0.55 / 2 + 4)
            dx = {"left": w, "right": -w}.get(item["align"], 0.0)
            return QRectF(q.x() - w + dx, q.y() - h, 2 * w, 2 * h)

        def _hit(self, i: int, pos) -> bool:
            item = self._item(i)
            if item is None or not item.get("visible", True):
                return False
            if item["kind"] in ("marker", "text"):
                box = self._anchor_box(item)
                return box is not None and box.contains(QPointF(pos))
            from matplotlib.path import Path
            runs = self._outline_runs(item)
            tol = max(self.EDGE_PX, item.get("width", 1.0) * self.PX_PER_PT / 2 + 3)
            if any(len(run) > 1 and self._near_run(run, pos, tol) for run in runs):
                return True
            if item["kind"] not in ("line", "arrow") and len(runs) == 1 and len(runs[0]) > 2:
                ring = Path([(q.x(), q.y()) for q in runs[0]])
                return bool(ring.contains_point((pos.x(), pos.y())))
            return False

        def _overlay_at(self, pos) -> int:
            """The topmost item under `pos` (the selected one first), or -1."""
            if self._ov_sel >= 0 and self._hit(self._ov_sel, pos):
                return self._ov_sel
            for i in reversed(range(len(self._ov_items))):
                if i != self._ov_sel and self._hit(i, pos):
                    return i
            return -1

        def _handles(self):
            item = self._item(self._ov_sel)
            if item is None or not item.get("visible", True):
                return []
            try:
                return ov.handles(item)
            except Exception:                       # noqa: BLE001
                return []

        def _handle_at(self, pos):
            """(handle id, lon, lat) of the selected item's handle under `pos`."""
            best, best_d = None, float(self.HANDLE_PX)
            # Corners win over "+" handles and the move handle when they overlap.
            rank = {"node": 0, "smooth": 0, "size": 1, "add": 2, "move": 3}
            for hid, lon, lat, look in sorted(self._handles(), key=lambda h: rank[h[3]]):
                q = self._screen_point(lon, lat)
                if q is None:
                    continue
                d = math.hypot(q.x() - pos.x(), q.y() - pos.y())
                if d < best_d - 0.5:
                    best, best_d = (hid, lon, lat), d
            return best

        # -- placing --------------------------------------------------------
        def _place(self, geom: Dict[str, Any]):
            tool = self._ov_tool
            self.set_overlay_tool("")
            self.overlayPlaced.emit(dict(geom, tool=tool))

        def _finish_two_point(self, ll):
            a = self._ov_anchor
            if a is None or ll is None:
                return
            if self._ov_tool == "arrow":
                head = [ov.unwrap(ll[0], a[0]), ll[1]]
                if abs(head[0] - a[0]) < 1e-4 and abs(head[1] - a[1]) < 1e-4:
                    return
                self._place({"kind": "arrow", "points": [list(a), head], "size": []})
            else:
                r = ov.distance_km(a[0], a[1], ll[0], ll[1])
                if r < ov.RADIUS_KM[0]:
                    return
                self._place({"kind": "circle", "points": [list(a)],
                             "size": [round(min(r, ov.RADIUS_KM[1]), 1)]})

        # -- mouse -----------------------------------------------------------
        def mousePressEvent(self, event):
            if self._static:
                if self._sec_box and event.button() == Qt.LeftButton:
                    self._sec_press = self._in_axes(event.position().toPoint())
                    if self._sec_press is not None:
                        self.band.setGeometry(QRect(self._sec_press, self._sec_press))
                elif self._point_tool and event.button() == Qt.LeftButton:
                    # On a plot (a Section, Hovmöller), the point tool picks
                    # the plot's own x, y (contour labels placed by hand).
                    self.setFocus(Qt.MouseFocusReason)
                    self._static_press = event.position().toPoint()
                return
            self.setFocus(Qt.MouseFocusReason)
            pos = event.position().toPoint()
            btn = event.button()
            mods = event.modifiers()
            self._ov_click = None
            if self._ov_tool and btn == Qt.LeftButton:
                ll = self._lonlat(pos)
                if ll is None:
                    self.overlayNote.emit("That's off the map: click on the map.")
                    return
                self._ov_press = pos
                if self._ov_tool in ("arrow", "circle"):
                    if self._ov_anchor is None:
                        self._ov_anchor = (ll[0], ll[1])
                        self._ov_rubber = ll
                    else:
                        self._finish_two_point(ll)
                    self.update()
                return
            plain = not (mods & (Qt.ShiftModifier | Qt.ControlModifier | Qt.MetaModifier))
            if (btn in (Qt.LeftButton, Qt.RightButton) and plain and not self.draw_tool
                    and not self.box_tool and not self._ov_tool and self._ov_sel >= 0):
                hit = self._handle_at(pos)
                item = self._ov_items[self._ov_sel]
                if btn == Qt.RightButton:
                    if hit is not None and hit[0][0] == "pt" and item["kind"] in ov.NODE_KINDS:
                        self._delete_node(hit[0][1])
                        return
                elif hit is not None:
                    self._start_drag(hit[0], (hit[1], hit[2]), pos)
                    return
                elif self._hit(self._ov_sel, pos):
                    ll = self._lonlat(pos)
                    if ll is not None:
                        self._start_drag(("move",), ll, pos)
                        return
            if (self._point_tool and btn == Qt.LeftButton and plain and not self.draw_tool
                    and not self.box_tool and self._ov_sel < 0
                    and self._overlay_at(pos) < 0):
                # The time-series tool: a click picks a point, a drag a box
                # (the map doesn't turn meanwhile).
                ll = self._lonlat(pos)
                # (the pick tool: a click only, no box)
                self._pt_press = (pos, None if self._pick_only else ll,
                                  ll[0] if ll is not None else None)
                self._pt_box = None
                return
            if btn == Qt.LeftButton and plain and not self.draw_tool and not self.box_tool:
                self._ov_click = pos
            super().mousePressEvent(event)

        def _start_drag(self, hid, ll, pos):
            item = copy.deepcopy(self._ov_items[self._ov_sel])
            if hid[0] == "mid":
                item = ov.insert_node(item, hid[1], ll[0], ll[1])
                hid = ("pt", hid[1] + 1)
                self._ov_drag = {"hid": hid, "start": ll, "orig": item, "moved": True}
            else:
                # A click (no drag) on the corner already picked rounds it
                # off, or makes it sharp again.
                again = hid[0] == "pt" and hid[1] == self._ov_node
                self._ov_drag = {"hid": hid, "start": ll, "orig": item, "moved": False,
                                 "again": again}
            self._ov_node = hid[1] if hid[0] == "pt" and item["kind"] in ov.NODE_KINDS else -1
            self._ov_preview = item
            self._ov_press = pos
            self._settle_timer.stop()
            self.setCursor(Qt.ClosedHandCursor)
            self.update()

        def mouseMoveEvent(self, event):
            pos = event.position().toPoint()
            if self._static:
                if self._sec_press is not None:
                    end = self._in_axes(pos)
                    if end is not None:
                        self.band.setGeometry(QRect(self._sec_press, end).normalized())
                        self.band.show()
                self.hoveredSection.emit(self._section_xy(pos))
                return
            if self._pt_press is not None:
                press, start, lon_now = self._pt_press
                ll = self._lonlat(pos)
                if start is not None and ll is not None and \
                        (pos - press).manhattanLength() >= self.BOX_DRAG_PX:
                    # The longitude followed step by step, so a box can cross
                    # the date line (and the map's seam) without flipping.
                    lon = ov.unwrap(ll[0], lon_now)
                    self._pt_press = (press, start, lon)
                    a, b = sorted((start[0], lon))
                    self._pt_box = (a, b, min(start[1], ll[1]), max(start[1], ll[1]))
                    self.update()
                self._hover(pos)
                return
            if self._ov_drag is not None:
                d = self._ov_drag
                if not d["moved"] and (pos - self._ov_press).manhattanLength() < 3:
                    return
                d["moved"] = True
                ll = self._lonlat(pos)
                if ll is not None:
                    # The longitude followed step by step: a drag can go more
                    # than halfway round the globe without flipping the shape.
                    lon = ov.unwrap(ll[0], d.get("lon", d["start"][0]))
                    d["lon"] = lon
                    ll = (lon, ll[1])
                    try:
                        self._ov_preview = ov.drag(d["orig"], d["hid"], d["start"], ll)
                    except Exception:               # noqa: BLE001 - keep the last good one
                        pass
                    self.update()
                self._hover(pos)
                return
            if self._ov_tool:
                if self._ov_anchor is not None:
                    ll = self._lonlat(pos)
                    if ll is not None:
                        self._ov_rubber = ll
                        self.update()
                self._hover(pos)
                return
            super().mouseMoveEvent(event)
            if self._drag_mode is None and not self.draw_tool and not self.box_tool:
                if self._ov_sel >= 0 and self._handle_at(pos) is not None:
                    self.setCursor(Qt.SizeAllCursor)
                elif self._overlay_at(pos) >= 0:
                    self.setCursor(Qt.PointingHandCursor)
                else:
                    self.setCursor(Qt.CrossCursor if self._point_tool else Qt.OpenHandCursor)

        #: How far (pixels) the pointer moves before a press is a drag (a box).
        BOX_DRAG_PX = 6

        def mouseReleaseEvent(self, event):
            pos = event.position().toPoint()
            if self._static:
                if self._sec_press is not None and event.button() == Qt.LeftButton:
                    self._section_box_end(pos)
                    return
                press = getattr(self, "_static_press", None)
                self._static_press = None
                if (self._point_tool and press is not None and event.button() == Qt.LeftButton
                        and (pos - press).manhattanLength() < self.BOX_DRAG_PX):
                    xy = self._section_xy(pos)
                    if xy is None:
                        self.overlayNote.emit("That's off the plot: click on the plot.    "
                                              "Esc  stop")
                        return
                    self.pointPicked.emit(float(xy[0]), float(xy[1]))
                return
            if self._pt_press is not None and event.button() == Qt.LeftButton:
                press, _start, _lon = self._pt_press
                box, self._pt_press, self._pt_box = self._pt_box, None, None
                if box is not None and box[1] - box[0] > 1e-6 and box[3] - box[2] > 1e-6:
                    self.overlayNote.emit(self.POINT_NOTE)
                    self.set_region_mark(box)
                    self.regionPicked.emit(tuple(box))
                    return
                ll = self._lonlat(pos)
                if ll is None:
                    self.overlayNote.emit("That's off the map: click on the map.    "
                                          "Esc  stop")
                    self.update()
                    return
                self.overlayNote.emit(self._point_note())
                if not self._pick_only:
                    self.set_point_mark(ll)
                self.pointPicked.emit(float(ll[0]), float(ll[1]))
                return
            if self._ov_drag is not None:
                d, item = self._ov_drag, self._ov_preview
                self._ov_drag = None
                self._ov_preview = None
                self.setCursor(Qt.OpenHandCursor)
                if d["moved"] and item is not None:
                    fixed = ov.normalize(item, self._ov_sel + 1)
                    if fixed is not None:
                        self._ov_items[self._ov_sel] = fixed
                        self.overlayEdited.emit(self._ov_sel, fixed)
                elif d.get("again") and d["orig"]["kind"] in ov.NODE_KINDS:
                    self._toggle_smooth(d["hid"][1])
                self.update()
                return
            if self._ov_tool and event.button() == Qt.LeftButton:
                press, self._ov_press = self._ov_press, None
                if press is None:
                    return
                ll = self._lonlat(pos)
                far = (pos - press).manhattanLength() >= 6
                if self._ov_tool in ("marker", "text"):
                    if ll is not None and not far:
                        self._place({"kind": self._ov_tool, "points": [list(ll)], "size": []})
                elif self._ov_anchor is not None and far:
                    self._finish_two_point(ll)
                elif self._ov_anchor is not None:
                    what = "head" if self._ov_tool == "arrow" else "edge"
                    self.overlayNote.emit(f"Now click where the {what} goes (or drag).    "
                                          "Esc  cancel")
                return
            click, self._ov_click = self._ov_click, None
            super().mouseReleaseEvent(event)
            if click is not None and event.button() == Qt.LeftButton and \
                    (pos - click).manhattanLength() < 4:
                hit = self._overlay_at(pos)
                if self._point_tool and hit < 0 and self._ov_sel < 0:
                    ll = self._lonlat(pos)
                    if ll is None:
                        self.overlayNote.emit("That's off the map: click on the map.    "
                                              "Esc  stop")
                        return
                    self.overlayNote.emit(self._point_note())
                    if not self._pick_only:
                        self.set_point_mark(ll)
                    self.pointPicked.emit(float(ll[0]), float(ll[1]))
                    return
                if hit >= 0 or self._ov_sel >= 0:
                    self.overlayClicked.emit(hit)

        def mouseDoubleClickEvent(self, event):
            if self._static or self._ov_tool:
                return
            if not self.draw_tool and event.button() == Qt.LeftButton:
                hit = self._overlay_at(event.position().toPoint())
                if hit >= 0:
                    self.overlayClicked.emit(hit)
                    return
            super().mouseDoubleClickEvent(event)

        def keyPressEvent(self, event):
            if self._static:
                if self._sec_box and event.key() == Qt.Key_Escape:
                    self.set_section_box(False)
                    return
                if self._point_tool and event.key() == Qt.Key_Escape:
                    self.set_point_tool(False)
                    return
                event.ignore()
                return
            key = event.key()
            if self._point_tool and key == Qt.Key_Escape and not self._ov_tool:
                if self._pt_press is not None:          # a box being dragged: dropped
                    self._pt_press = self._pt_box = None
                    self.update()
                    return
                self.set_point_tool(False)
                return
            if self._ov_tool:
                if key == Qt.Key_Escape:
                    self.set_overlay_tool("")
                    return
            elif self._ov_drag is not None and key == Qt.Key_Escape:
                self._ov_drag = self._ov_preview = None
                self.setCursor(Qt.OpenHandCursor)
                self.update()
                return
            elif self._ov_sel >= 0 and not self.draw_tool:
                if key == Qt.Key_Escape:
                    self.overlayClicked.emit(-1)
                    return
                if key in (Qt.Key_Backspace, Qt.Key_Delete):
                    if self._ov_node >= 0:
                        self._delete_node(self._ov_node)
                    else:
                        self.overlayDeleteRequested.emit(self._ov_sel)
                    return
            super().keyPressEvent(event)

        def _toggle_smooth(self, i: int):
            item = self._ov_items[self._ov_sel]
            if not ov.can_smooth(item, i):
                self.overlayNote.emit("A line's two ends can't be rounded off: they have "
                                      "only one edge.")
                return
            fixed = ov.normalize(ov.toggle_smooth(item, i), self._ov_sel + 1)
            if fixed is not None:
                self._ov_items[self._ov_sel] = fixed
                self.overlayEdited.emit(self._ov_sel, fixed)

        def _delete_node(self, i: int):
            item = self._ov_items[self._ov_sel]
            out = ov.delete_node(item, i)
            if out is None:
                need = ov.NODE_KINDS.get(item["kind"], 0)
                self.overlayNote.emit(f"A {ov.KIND_NAMES[item['kind']].lower()} needs at "
                                      f"least {need} points.")
                return
            self._ov_node = -1
            fixed = ov.normalize(out, self._ov_sel + 1)
            if fixed is not None:
                self._ov_items[self._ov_sel] = fixed
                self.overlayEdited.emit(self._ov_sel, fixed)
            self.update()

        # -- painting --------------------------------------------------------
        def _paint_drawing(self, p):
            super()._paint_drawing(p)
            p.save()
            p.setRenderHint(QPainter.Antialiasing, True)
            accent = QColor(T.ACCENT)
            # A tool being dragged out: the arrow or circle as it will be drawn.
            if self._ov_tool in ("arrow", "circle") and self._ov_anchor is not None \
                    and self._ov_rubber is not None:
                a, b = self._ov_anchor, self._ov_rubber
                if self._ov_tool == "arrow":
                    draft = {"kind": "arrow", "points": [list(a), [ov.unwrap(b[0], a[0]), b[1]]],
                             "great_circle": self.great_circle_default}
                else:
                    r = max(ov.RADIUS_KM[0], ov.distance_km(a[0], a[1], b[0], b[1]))
                    draft = {"kind": "circle", "points": [list(a)], "size": [r]}
                pen = QPen(accent)
                pen.setWidthF(2.0)
                pen.setStyle(Qt.DashLine)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                self._stroke(p, self._outline_runs(draft))
                self._paint_handle(p, a[0], a[1], "node")
            # The region whose time series is shown (or the box being
            # dragged out): its outline, white under the accent color.
            for box, dashed in ((self._region_mark, False), (self._pt_box, True)):
                if box is None:
                    continue
                runs = self._outline_runs(self._box_item(box))
                p.setBrush(Qt.NoBrush)
                p.setPen(QPen(QColor("#FFFFFF"), 4.0))
                self._stroke(p, runs)
                pen = QPen(accent, 2.0)
                if dashed:
                    pen.setStyle(Qt.DashLine)
                p.setPen(pen)
                self._stroke(p, runs)
            # The point whose time series is shown: a ring, white inside.
            if self._point_mark is not None:
                q = self._screen_point(*self._point_mark)
                if q is not None:
                    p.setPen(QPen(QColor("#FFFFFF"), 4.0))
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(q, 7.0, 7.0)
                    p.setPen(QPen(accent, 2.0))
                    p.drawEllipse(q, 7.0, 7.0)
            item = self._item(self._ov_sel)
            if item is not None and item.get("visible", True):
                pen = QPen(accent)
                pen.setWidthF(1.5)
                pen.setStyle(Qt.DashLine if self._ov_drag else Qt.SolidLine)
                p.setPen(pen)
                p.setBrush(Qt.NoBrush)
                if item["kind"] in ("marker", "text"):
                    box = self._anchor_box(item)
                    if box is not None:
                        p.drawRoundedRect(box, 4, 4)
                else:
                    self._stroke(p, self._outline_runs(item))
                for hid, lon, lat, look in self._handles():
                    sel = hid[0] == "pt" and hid[1] == self._ov_node
                    self._paint_handle(p, lon, lat, look, sel)
            p.restore()

        @staticmethod
        def _stroke(p, runs):
            for run in runs:
                if len(run) < 2:
                    continue
                path = QPainterPath(run[0])
                for q in run[1:]:
                    path.lineTo(q)
                p.drawPath(path)

        def _paint_handle(self, p, lon, lat, look, selected=False):
            q = self._screen_point(lon, lat)
            if q is None:
                return
            accent = QColor(T.ACCENT)
            white = QColor("#FFFFFF")
            if look == "node":
                p.setPen(QPen(white if selected else accent, 1.5))
                p.setBrush(accent if selected else white)
                p.drawRect(QRectF(q.x() - 4.5, q.y() - 4.5, 9.0, 9.0))
            elif look == "smooth":                  # a rounded-off corner: a disc
                p.setPen(QPen(white if selected else accent, 1.5))
                p.setBrush(accent if selected else white)
                p.drawEllipse(q, 5.0, 5.0)
            elif look == "add":
                p.setPen(QPen(accent, 1.2))
                p.setBrush(QColor(255, 255, 255, 200))
                p.drawEllipse(q, 5.0, 5.0)
                p.drawLine(QPointF(q.x() - 2.5, q.y()), QPointF(q.x() + 2.5, q.y()))
                p.drawLine(QPointF(q.x(), q.y() - 2.5), QPointF(q.x(), q.y() + 2.5))
            elif look == "size":
                p.setPen(QPen(white, 1.5))
                p.setBrush(accent)
                p.drawEllipse(q, 5.5, 5.5)
            else:                                   # move: a filled disc with a cross
                p.setPen(QPen(white, 1.5))
                p.setBrush(accent)
                p.drawEllipse(q, 7.5, 7.5)
                p.drawLine(QPointF(q.x() - 4, q.y()), QPointF(q.x() + 4, q.y()))
                p.drawLine(QPointF(q.x(), q.y() - 4), QPointF(q.x(), q.y() + 4))

        def wheelEvent(self, event):
            if self._static:
                event.ignore()                 # the page scrolls instead
                return
            super().wheelEvent(event)

        def leaveEvent(self, event):
            self.hoveredSection.emit(None)
            super().leaveEvent(event)

        def _section_xy(self, pos):
            s = self._shown
            if s is None or s.image is None or not s.limits:
                return None
            left, top, w, h = s.axes
            if not (left <= pos.x() <= left + w and top <= pos.y() <= top + h) or w <= 0 or h <= 0:
                return None
            x0, x1, y0, y1 = s.limits[:4]
            scales = getattr(s, "scales", ()) or ("linear", "linear")
            fx = (pos.x() - left) / w
            fy = 1.0 - (pos.y() - top) / h
            if len(scales) >= 4 and scales[2] and scales[3]:
                # The axes' own values along them (figure._axis_samples): exact
                # for any scale (a stretched axis too).
                f = np.linspace(0.0, 1.0, len(scales[2]))
                g = np.linspace(0.0, 1.0, len(scales[3]))
                return (float(np.interp(fx, f, scales[2])), float(np.interp(fy, g, scales[3])))

            def lerp(a, b, f, scale):
                if scale == "log" and a > 0 and b > 0:
                    return float(np.exp(np.log(a) + f * (np.log(b) - np.log(a))))
                return a + f * (b - a)
            return lerp(x0, x1, fx, scales[0]), lerp(y0, y1, fy, scales[1])

        def is_idle(self) -> bool:
            """Every drawing asked for has come back."""
            return self._last_seq_done >= self._seq

        def set_layered(self, on: bool):
            """Settings' "Redraw only what changed" (see map_render.LayerCache)."""
            cache = self.worker.cache
            with cache.lock:
                cache.enabled = bool(on)
                cache.why_off = ""
                cache.reset()

        def _paint_message(self, p, title, body, foot):
            super()._paint_message(p, "The map can't be drawn", body,
                                   "Change a setting on the right, or switch a layer off.")

    class _DragHandle(QLabel):
        """A small grip at the front of the floating toolbar: press and drag
        to move the whole bar anywhere over the map. It defaults to the top
        right (unchanged); once dragged, the chosen spot is kept (clamped to
        stay on screen) until the toolbar is dragged again."""

        def __init__(self, view):
            super().__init__("⋮⋮", view.stack)      # two stacked dots: a grip
            self._view = view
            self._drag_from = None
            self.setFixedSize(16, 38)
            self.setAlignment(Qt.AlignCenter)
            self.setCursor(Qt.OpenHandCursor)
            self.setStyleSheet(f"QLabel {{ color: {T.FAINT}; font-size: 11px; "
                               f"background: transparent; }}")
            self.setToolTip("Drag to move this toolbar")

        def mousePressEvent(self, event):
            if event.button() == Qt.LeftButton:
                self._drag_from = event.globalPosition().toPoint() - self._view.stack.pos()
                self.setCursor(Qt.ClosedHandCursor)
                event.accept()
                return
            super().mousePressEvent(event)

        def mouseMoveEvent(self, event):
            if self._drag_from is not None:
                pos = event.globalPosition().toPoint() - self._drag_from
                self._view._drag_stack_to(pos)
                event.accept()
                return
            super().mouseMoveEvent(event)

        def mouseReleaseEvent(self, event):
            if self._drag_from is not None:
                self._drag_from = None
                self.setCursor(Qt.OpenHandCursor)
                event.accept()
                return
            super().mouseReleaseEvent(event)

    class PlotMapView(MC.MapView):
        """The map card: tools, readouts, and the value under the cursor."""

        #: The toolbar's Statistics & histogram button.
        statsRequested = Signal()
        swipeRequested = Signal()

        def __init__(self, parent=None):
            self._stack_pos = None     # None = default top-right; else a dragged (x, y)
            self._ov_note = ""
            # The base class builds a canvas of its own (replaced below): don't
            # let it start Projection Studio's render processes on the way.
            saved = MC.render_processes
            MC.render_processes = lambda: 0
            try:
                super().__init__(parent)
            finally:
                MC.render_processes = saved
            self.drag_handle = _DragHandle(self)
            self.stack.layout().insertWidget(0, self.drag_handle)
            # The data's statistics and histogram (a layer's Levels & range card
            # has the same), just left of zoom in.
            from PySide6.QtCore import QSize
            from PySide6.QtGui import QIcon
            from PySide6.QtWidgets import QPushButton
            from esdtools.ui import icons
            self.stats_btn = QPushButton("")
            self.stats_btn.setIcon(QIcon(icons.pixmap("histogram", T.TEXT, 20)))
            self.stats_btn.setIconSize(QSize(20, 20))
            self.stats_btn.setFixedSize(38, 38)
            self.stats_btn.setStyleSheet(T.MAP_BUTTON)
            self.stats_btn.setCursor(Qt.PointingHandCursor)
            self.stats_btn.setFocusPolicy(Qt.NoFocus)
            self.stats_btn.setToolTip("Statistics & histogram of a layer's data (the layer "
                                      "whose tab is open, else the first one with levels)")
            self.stats_btn.clicked.connect(lambda _c=False: self.statsRequested.emit())
            self.stack.layout().insertWidget(1, self.stats_btn)
            self.tools.insert(0, self.stats_btn)
            # Swipe compare (the Plot page's window: plot/swipe_window.py).
            self.swipe_btn = QPushButton("")
            self.swipe_btn.setIcon(QIcon(icons.pixmap("swipe", T.TEXT, 20)))
            self.swipe_btn.setIconSize(QSize(20, 20))
            self.swipe_btn.setFixedSize(38, 38)
            self.swipe_btn.setStyleSheet(T.MAP_BUTTON)
            self.swipe_btn.setCursor(Qt.PointingHandCursor)
            self.swipe_btn.setFocusPolicy(Qt.NoFocus)
            self.swipe_btn.setToolTip("Swipe compare: two versions of the plot (other times, "
                                      "one layer against another) with a line to drag across")
            self.swipe_btn.clicked.connect(lambda _c=False: self.swipeRequested.emit())
            self.stack.layout().insertWidget(1, self.swipe_btn)
            self.tools.insert(0, self.swipe_btn)
            # Time series at a point: on, a click on the map shows that point's
            # record, climatology and anomaly (the Plot page's window).
            self.point_btn = QPushButton("")
            self.point_btn.setIcon(QIcon(icons.pixmap("trend", T.TEXT, 20)))
            self.point_btn.setIconSize(QSize(20, 20))
            self.point_btn.setFixedSize(38, 38)
            self.point_btn.setCheckable(True)
            self.point_btn.setStyleSheet(T.MAP_BUTTON)
            self.point_btn.setCursor(Qt.PointingHandCursor)
            self.point_btn.setFocusPolicy(Qt.NoFocus)
            self.point_btn.setToolTip("Time series: click the map for a point's record, or "
                                      "drag a box for a region's area mean (Esc stops)")
            # (Left of the statistics, which stay next to zoom in.)
            self.stack.layout().insertWidget(1, self.point_btn)
            self.tools.insert(0, self.point_btn)
            # Keep a snapshot (the Plot page's: plot_snapshots.py), after Save figure.
            self.snap_btn = QPushButton("")
            self.snap_btn.setIcon(QIcon(icons.pixmap("camera", T.TEXT, 20)))
            self.snap_btn.setIconSize(QSize(20, 20))
            self.snap_btn.setFixedSize(38, 38)
            self.snap_btn.setStyleSheet(T.MAP_BUTTON)
            self.snap_btn.setCursor(Qt.PointingHandCursor)
            self.snap_btn.setFocusPolicy(Qt.NoFocus)
            self.snap_btn.setToolTip("Keep a snapshot of the plot")
            self.tools.append(self.snap_btn)
            # The row, left to right: what the plot is (keep a snapshot, swipe
            # compare), what its data says (time series, histogram), moving
            # round the map (zoom in and out, box zoom, recenter, reset), and
            # Save figure last, before the arrow that folds the row away.
            row = self.stack.layout()
            order = [self.snap_btn, self.swipe_btn, self.point_btn, self.stats_btn,
                     self.zoom_in_btn, self.zoom_out_btn, self.box_btn, self.center_btn,
                     self.home_btn, self.save_btn]
            for b in order:
                row.removeWidget(b)
            for i, b in enumerate(order, start=1):            # (after the drag handle)
                row.insertWidget(i, b)
            self.tools = list(order)
            self.stack.adjustSize()
            self._place()
            # Replace the map-only canvas the base class made with ours.
            old = self.canvas
            old.shutdown()
            old.hide()
            old.deleteLater()
            self.canvas = PlotCanvas(self)
            self.canvas.hoveredLonLat.connect(self._on_hover)
            self.canvas.hoveredSection.connect(self._on_section_hover)
            self.canvas.busyChanged.connect(self._on_busy)
            # Drawing tools and overlay editing: what to do shows in the hint pill.
            self.canvas.drawToolChanged.connect(self._on_draw_tool)
            self.canvas.drawNote.connect(self._on_draw_note)
            self.canvas.editChanged.connect(self._on_edit)
            self.canvas.overlayNote.connect(self._on_overlay_note)
            self.point_btn.toggled.connect(self.canvas.set_point_tool)
            self.canvas.pointToolChanged.connect(self._on_point_tool)
            self.canvas.lower()
            # The base class wired the box-zoom and reset buttons straight to
            # the canvas it made; point them at this one.
            for signal, slot in ((self.box_btn.toggled, self.canvas.set_box_tool),
                                 (self.home_btn.clicked, self.canvas.reset_view)):
                try:
                    signal.disconnect()
                except (RuntimeError, TypeError):
                    pass
                signal.connect(slot)

            def pill() -> QLabel:
                lab = QLabel(self)
                lab.setStyleSheet(T.MAP_PILL + f"QLabel {{ color: {T.TEXT}; }}")
                lab.setTextFormat(Qt.RichText)
                lab.setAttribute(Qt.WA_TransparentForMouseEvents)
                lab.hide()
                return lab

            self.value_pill = pill()
            self.saving_pill = QLabel(self)
            self.saving_pill.setStyleSheet(
                f"QLabel {{ background: {T.ACCENT}; color: white; border-radius: 12px; "
                f"padding: 6px 14px; font-size: {T.UI_SMALL_FS + 1}px; font-weight: 600; }}")
            self.saving_pill.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.saving_pill.hide()
            # "Seen as …": while the figure is shown as a color-blind reader
            # sees it, so the simulated colors are never taken for the real ones.
            self.vision_pill = QLabel(self)
            self.vision_pill.setStyleSheet(
                f"QLabel {{ background: {getattr(T, 'WARNING', T.ACCENT)}; color: #1B1B22;"
                f" border-radius: 12px; padding: 6px 14px; font-size: {T.UI_SMALL_FS}px;"
                " font-weight: 600; }")
            self.vision_pill.setAttribute(Qt.WA_TransparentForMouseEvents)
            self.vision_pill.hide()
            self._lonlat = None
            self.hint.setText("Drag  rotate    ⇧-drag  pan    Scroll  zoom    "
                              "⌘/Ctrl-drag  zoom to box    Double-click  center")
            self._place()

        # -- hints -------------------------------------------------------------
        def _base_hint(self) -> str:
            canvas = self.canvas
            tool = getattr(canvas, "draw_tool", "")
            if tool:
                return MC.DRAW_HINTS.get(tool, "")
            return getattr(self, "_ov_note", "")

        def _on_point_tool(self, on: bool):
            if self.point_btn.isChecked() != on:
                self.point_btn.blockSignals(True)
                self.point_btn.setChecked(on)
                self.point_btn.blockSignals(False)

        def _on_overlay_note(self, note: str):
            self._ov_note = note
            self.hint.setText(self._base_hint())
            self._place()

        # -- readouts ---------------------------------------------------------
        def _tag(self, text: str) -> str:
            return f'<span style="color:{T.FAINT}">{text}</span>&nbsp;&nbsp;&nbsp;'

        def _on_hover(self, lonlat):
            self._lonlat = lonlat
            super()._on_hover(lonlat)
            self._update_value()

        def _update_value(self):
            if self._lonlat is None:
                self.value_pill.hide()
                self._place()
                return
            lon, lat = self._lonlat
            for d in reversed(self.canvas.layers):       # the top layer first
                try:
                    found = map_render.probe(d, lon, lat)
                except Exception:                        # noqa: BLE001 - a readout only
                    found = None
                if found is None:
                    continue
                value, index = found
                what = d.name + ("  speed" if d.kind == "vector" else "")
                from esdtools.core.unit_text import shown
                units = f" {shown(d.units)}" if shown(d.units) else ""
                where = ", ".join(str(i) for i in index)
                self.value_pill.setText(
                    self._tag(what) + f"<b>{_fmt_value(value)}</b>{units}"
                    f"&nbsp;&nbsp;&nbsp;<span style='color:{T.FAINT}'>[{where}]</span>")
                self.value_pill.setToolTip("")
                self.value_pill.show()
                break
            else:
                self.value_pill.hide()
            self._place()

        def set_static(self, on: bool):
            """A Section, Hovmöller or line: no map tools, no latitude/longitude."""
            self.canvas.set_static(on)
            self._apply_static()

        def set_tools_visible(self, shown: bool):
            super().set_tools_visible(shown)
            self._apply_static()

        def _apply_static(self):
            is_static = getattr(self.canvas, "is_static", None)   # the base's own canvas first
            static = bool(is_static()) if callable(is_static) else False
            for b in (self.zoom_in_btn, self.zoom_out_btn, self.box_btn, self.home_btn):
                b.setVisible(self.tools_visible() and not static)
            # Keep the stack's own width in sync with which buttons are
            # actually showing, or it stays sized for all five and leaves a
            # gap between "save" and the collapse arrow that hid the rest.
            self.stack.adjustSize()
            if static:
                self.coords.hide()
                self.coords360.hide()
            self._place()

        def _on_section_hover(self, xy):
            if xy is None:
                self.value_pill.hide()
                self._place()
                return
            from esdtools.render import section_render
            x, y = xy
            for d in reversed(self.canvas.layers):
                if getattr(d, "view", "map") == "map":
                    continue
                try:
                    found = section_render.probe(d, x, y)
                except Exception:              # noqa: BLE001 - a readout only
                    found = None
                if found is None:
                    continue
                value, index, where = found
                from esdtools.core.unit_text import shown
                units = f" {shown(d.units)}" if shown(d.units) else ""
                self.value_pill.setText(
                    self._tag(d.name) + f"<b>{_fmt_value(value)}</b>{units}"
                    f"&nbsp;&nbsp;&nbsp;<span style='color:{T.FAINT}'>at {where}</span>")
                self.value_pill.show()
                break
            else:
                self.value_pill.hide()
            self._place()

        def set_vision_note(self, text: str):
            """Say how the figure is being shown ("" hides the note)."""
            self.vision_pill.setText(text)
            self.vision_pill.setVisible(bool(text))
            self._place()

        def show_toast(self, text: str, ms: int = 1800):
            """A short message in the middle of the map ("Added to the
            multi-panel figure"), gone by itself after `ms` milliseconds.

            The pattern (a QLabel over the widget, hidden by a single-shot
            QTimer) is borrowed from Qt's QTimer::singleShot documentation:
            https://doc.qt.io/qt-6/qtimer.html#singleShot (this one keeps a
            QTimer so a second message restarts the countdown)."""
            from PySide6.QtCore import QTimer
            if not hasattr(self, "toast"):
                self.toast = QLabel(self)
                self.toast.setStyleSheet(
                    f"QLabel {{ background: {T.ACCENT}; color: white; border-radius: 14px; "
                    f"padding: 12px 22px; font-size: {T.UI_FS + 2}px; font-weight: 600; }}")
                self.toast.setAttribute(Qt.WA_TransparentForMouseEvents)
                self._toast_timer = QTimer(self)
                self._toast_timer.setSingleShot(True)
                self._toast_timer.timeout.connect(self.toast.hide)
            self.toast.setText(text)
            self.toast.adjustSize()
            self.toast.move((self.width() - self.toast.width()) // 2,
                            (self.height() - self.toast.height()) // 2)
            self.toast.show()
            self.toast.raise_()
            self._toast_timer.start(int(ms))

        def set_saving(self, text: str):
            """Show `text` ("Saving map.png…") over the map; "" hides it."""
            self.saving_pill.setText(text)
            self.saving_pill.setVisible(bool(text))
            self._place()

        def _drag_stack_to(self, pos):
            """Move the floating toolbar to `pos` (top-left, view coordinates),
            clamped to stay fully on screen, and remember it as the new spot."""
            pad = self.PAD
            x = max(pad, min(self.width() - self.stack.width() - pad, pos.x()))
            y = max(pad, min(self.height() - self.stack.height() - pad, pos.y()))
            self.stack.move(x, y)
            self.stack.raise_()
            self._stack_pos = (x, y)

        def _place(self):
            super()._place()
            stack_pos = getattr(self, "_stack_pos", None)
            if stack_pos is not None:
                # super()._place() just put the toolbar back at its default
                # top-right spot; put it back where it was dragged to
                # instead, re-clamped in case the view has since resized.
                self._drag_stack_to(QPoint(*stack_pos))
            if hasattr(self, "saving_pill") and self.saving_pill.isVisible():
                self.saving_pill.adjustSize()
                self.saving_pill.move((self.width() - self.saving_pill.width()) // 2, self.PAD)
                self.saving_pill.raise_()
            if hasattr(self, "vision_pill") and self.vision_pill.isVisible():
                self.vision_pill.adjustSize()
                self.vision_pill.move(self.PAD,
                                      self.height() - self.vision_pill.height() - self.PAD)
                self.vision_pill.raise_()
            # No gesture cheat-sheet over the map: it covered the figure (the
            # How to page lists the gestures, and the tool buttons have tips).
            # While an Overlays tool is on or an item is being edited, the
            # pill says what the mouse does instead.
            canvas = getattr(self, "canvas", None)
            busy = bool(getattr(canvas, "draw_tool", "")) or bool(
                getattr(canvas, "overlay_busy", lambda: False)())
            if busy and self.hint.text():
                self.hint.show()
                self.hint.raise_()
            else:
                self.hint.hide()
            if not hasattr(self, "value_pill"):
                return
            # The value sits on the same row as the two latitude / longitude
            # readouts, just to their right.
            if self.value_pill.isVisible():
                gap = 6
                self.value_pill.adjustSize()
                if getattr(self.canvas, "is_static", lambda: False)():
                    x = self.coords.x()           # no lat/lon readouts: in their place
                else:
                    x = self.coords360.x() + self.coords360.width() + gap
                self.value_pill.move(x, self.coords.y())
                self.value_pill.raise_()

    _classes.update(PlotCanvas=PlotCanvas, PlotMapView=PlotMapView,
                    LayerRenderWorker=LayerRenderWorker)
    return _classes


def make_map_view(parent=None):
    """The Plot page's map card (raises RuntimeError without Projection Studio)."""
    return classes()["PlotMapView"](parent)
