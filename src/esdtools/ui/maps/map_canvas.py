"""
map_canvas.py

The interactive map.

Rendering never happens on the UI thread. Cartopy can take a while to draw a
map, and the very first map downloads Natural Earth data. Instead:

  * full-quality maps are drawn in separate render processes (or on a
    thread while those start), running the exact code the exporter writes;
  * a full-quality map is drawn in layers (background, features, grid and
    labels, coastlines, shapes, cities, outline), several at once, and the
    layers are kept: changing an overlay redraws only its own layer;
  * previews while the map moves are drawn on their own thread by the fast
    raster renderer (quick_render.py), so they never wait for a full map;
  * the canvas widget just paints the most recent image;
  * pan and zoom are previewed instantly by moving/scaling that image, and a
    full-detail render replaces it once the view settles;
  * only the newest request is ever drawn, so dragging never builds a queue.

Gestures
  drag               rotate (change the center longitude / latitude)
  Shift-drag, right- or middle-drag
                     pan the visible window
  scroll             zoom around the cursor
  Ctrl/Cmd-drag, or the box tool
                     zoom to a box
  double-click       center the map on that point
  arrows, + / -, 0   nudge, zoom, reset

Drawing tools (set_draw_tool) replace the left-button gestures while on:
  rect / ellipse     drag out the shape's longitude/latitude box
                     (Shift makes an oval round in degrees)
  polygon, line       click to add points; double-click, Enter or right-click
                     finishes (a polygon also closes on a click on its first
                     corner); Backspace removes the last point; Esc cancels
The shape is previewed in its real projected form and handed to the window
with `shapeDrawn`.

Double-clicking a polygon or line starts corner editing: drag a corner to
move it, double-click an edge to add one, Backspace/Delete removes the
selected one, and Esc, Enter or a double-click off the shape ends it. The
window gets each change through `shapeEdited`. Double-clicking any other
shape emits `shapeActivated`.

The canvas never owns the state. It emits `stateEdited(new_state, commit)`
and the window decides what to do; `commit=False` means "still moving",
`commit=True` means "settled: draw it properly and record an undo step".
"""
from __future__ import annotations

from esdtools.ui.palette import studio_color as _pal  # the theme's colors

import copy
import json
import math
import os
import socket
import threading
import time
import traceback
from collections import OrderedDict
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QObject, QPoint, QPointF, QRect, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QBrush, QColor, QFont, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QWidget

from esdtools.maps import codegen as cg
from esdtools.maps import image_store
from esdtools.maps import projections as pj
from esdtools.maps import relief
from esdtools.maps import render_core
from esdtools.maps import shapes as shp
from esdtools.ui import studio_theme as T

#: A preview slower than this drops to the lightest preview for the rest of the drag.
FAST_BUDGET_S = 0.12
#: Previews are drawn at no more than this device pixel ratio.
PREVIEW_DPR = 1.0
#: How long the view has to sit still before a scroll or key press settles.
SETTLE_MS = 380
#: Wait this long after a resize before redrawing at the new size.
RESIZE_MS = 150
#: Only show the "Drawing..." pill for renders slower than this.
BUSY_DELAY_MS = 350
#: Memory for drawn map layers kept for reuse (PROJSTUDIO_LAYER_CACHE_MB overrides).
LAYER_CACHE_MB = 400


# ---------------------------------------------------------------------------
# Rendering (runs on the worker thread; no widgets touched here)
# ---------------------------------------------------------------------------
@dataclass
class RenderRequest:
    seq: int
    state: Dict[str, Any]
    level: int            # 0 full, 1/2 progressively lighter previews
    width: int            # logical pixels
    height: int
    dpr: float


def recentered_offsets(zoom: float, ox: float, oy: float) -> Tuple[float, float]:
    """(ox, oy) that put the map back in the middle of the plot area.

    Along each axis: when the view is at least as wide as the whole map
    (zoom <= 1), the map is centered; when zoomed in, the view is only
    moved back as far as needed for the map to fill it again (so a zoomed
    region stays where it is unless it was dragged past the map's edge).
    Offsets are fractions of the whole map's width / height (as
    projections.view_limits takes them)."""
    def axis(offset: float) -> float:
        if zoom <= 1.0 + 1e-9:
            return 0.0
        room = 0.5 - 0.5 / zoom                  # how far the center may move
        return max(-room, min(room, offset))
    return axis(ox), axis(oy)


@dataclass
class RenderResult:
    seq: int
    state: Dict[str, Any]
    level: int
    seconds: float
    image: Optional[QImage] = None
    #: True for the first, quick version of a full map: every layer but the
    #: slow background, drawn over a stand-in for it.
    partial: bool = False
    #: Axes rectangle in logical widget coordinates (left, top, width, height).
    axes: Tuple[float, float, float, float] = (0, 0, 1, 1)
    #: Actual axis limits after drawing (x0, x1, y0, y1).
    limits: Tuple[float, float, float, float] = (0, 1, 0, 1)
    error: str = ""
    labels_dropped: bool = False
    #: Something drawn differently than asked (a title's LaTeX that doesn't
    #: parse, shown as typed): said once, not drawn over.
    note: str = ""


def _to_result(res: Dict[str, Any], rgba: Optional[np.ndarray]) -> RenderResult:
    out = RenderResult(res["seq"], res["state"], res["level"], res["seconds"],
                       axes=tuple(res["axes"]), limits=tuple(res["limits"]),
                       error=res["error"], labels_dropped=res["labels_dropped"])
    if rgba is not None:
        h_px, w_px = rgba.shape[:2]
        raw = np.ascontiguousarray(rgba).tobytes()   # kept alive until QImage copies it
        image = QImage(raw, w_px, h_px, 4 * w_px, QImage.Format.Format_RGBA8888).copy()
        del raw
        image.setDevicePixelRatio(res["dpr"])
        out.image = image
    return out


def render(req: RenderRequest) -> RenderResult:
    """Draw a request on this thread."""
    res = render_core.render(_payload(req))
    res["dpr"] = req.dpr
    return _to_result(res, res.pop("rgba"))


def _payload(req: RenderRequest) -> Dict[str, Any]:
    return {"seq": req.seq, "state": req.state, "level": req.level,
            "width": req.width, "height": req.height, "dpr": req.dpr}


def render_processes() -> int:
    """How many render processes to use (0: render on threads only).

    Set PROJSTUDIO_RENDER_PROCESSES to choose; the default is up to three,
    leaving a core for the window.
    """
    env = os.environ.get("PROJSTUDIO_RENDER_PROCESSES", "").strip()
    if env:
        try:
            return max(0, min(8, int(env)))
        except ValueError:
            return 0
    return max(1, min(3, (os.cpu_count() or 2) - 1))


def layer_cache_bytes() -> int:
    env = os.environ.get("PROJSTUDIO_LAYER_CACHE_MB", "").strip()
    try:
        mb = float(env) if env else LAYER_CACHE_MB
    except ValueError:
        mb = LAYER_CACHE_MB
    return int(max(0.0, mb) * 1024 * 1024)


@dataclass
class Layer:
    """One drawn layer of a full-quality map."""
    image: Optional[QImage]                  # premultiplied; None when empty
    offset: Tuple[int, int]                  # device pixels
    axes: Tuple[float, float, float, float]
    limits: Tuple[float, float, float, float]

    @property
    def nbytes(self) -> int:
        return 0 if self.image is None else 4 * self.image.width() * self.image.height()


def _layer_image(rgba: Optional[np.ndarray]) -> Optional[QImage]:
    """A layer as a premultiplied QImage, the kind Qt stacks fastest."""
    if rgba is None or rgba.size == 0:
        return None
    h_px, w_px = rgba.shape[:2]
    raw = np.ascontiguousarray(rgba).tobytes()   # kept alive until Qt converts it
    straight = QImage(raw, w_px, h_px, 4 * w_px, QImage.Format.Format_RGBA8888)
    image = straight.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)
    del straight, raw
    return image


def _compose(layers: List[Layer], dpr: float) -> QImage:
    """Stack layers, bottom first, into one image (on any thread: QPainter on
    a QImage doesn't need the UI thread). The first layer is the full-size
    background."""
    base = layers[0].image
    out = QImage(base.width(), base.height(), QImage.Format.Format_ARGB32_Premultiplied)
    out.fill(0)
    p = QPainter(out)
    for layer in layers:
        if layer.image is not None:
            p.drawImage(QPoint(*layer.offset), layer.image)
    p.end()
    out.setDevicePixelRatio(dpr)
    return out


class LayerCache:
    """Drawn layers by key, least recently used dropped first beyond a budget."""

    def __init__(self, budget: Optional[int] = None):
        self.budget = layer_cache_bytes() if budget is None else budget
        self._items: "OrderedDict[tuple, Layer]" = OrderedDict()
        self._bytes = 0
        self._lock = threading.Lock()
        self.hits = self.misses = 0

    def get(self, key) -> Optional[Layer]:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                self.misses += 1
                return None
            self.hits += 1
            self._items.move_to_end(key)
            return item

    def put(self, key, layer: Layer) -> None:
        with self._lock:
            old = self._items.pop(key, None)
            if old is not None:
                self._bytes -= old.nbytes
            if layer.nbytes > self.budget:
                return
            self._items[key] = layer
            self._bytes += layer.nbytes
            while self._bytes > self.budget and self._items:
                _k, dropped = self._items.popitem(last=False)
                self._bytes -= dropped.nbytes

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._bytes = 0

    def __len__(self) -> int:
        return len(self._items)


class _Lane:
    """Worker threads that each take the newest waiting request.

    Anything submitted while all workers are busy replaces what was waiting,
    so moving the mouse never builds a queue.
    """

    def __init__(self, name: str, workers: int, run, deliver):
        self._cond = threading.Condition()
        self._request = None
        self._stopping = False
        self._run_one, self._deliver = run, deliver
        self._threads = [threading.Thread(target=self._loop, name=f"{name}-{i}", daemon=True)
                         for i in range(workers)]
        for t in self._threads:
            t.start()

    def submit(self, req):
        with self._cond:
            self._request = req
            self._cond.notify()

    def drop(self):
        with self._cond:
            self._request = None

    def stop(self):
        with self._cond:
            self._stopping = True
            self._request = None
            self._cond.notify_all()

    def _loop(self):
        while True:
            with self._cond:
                while self._request is None and not self._stopping:
                    self._cond.wait()
                if self._stopping:
                    return
                req, self._request = self._request, None
            try:
                result = self._run_one(req)
            except Exception:  # noqa: BLE001 - keep the lane alive
                traceback.print_exc()
                continue
            if self._stopping:
                return
            self._deliver(result)


class RenderWorker(QObject):
    """Draws maps away from the UI thread, newest request first.

    Two lanes, so that a slow full-quality map never holds up the previews
    drawn while the mouse moves:

      * previews (levels 1-2) on a thread of this process, with the fast
        raster renderer;
      * full-quality maps (level 0) in separate render processes, which run
        in parallel with the previews and with each other and don't compete
        with the window for Python's interpreter lock. Until the processes
        have started (and if they can't be used), full maps are drawn on a
        thread here instead.

    Full-quality maps are drawn a layer at a time (render_core.layer_plan):
    layers already drawn for the same view come from `self.layers`, the
    missing ones are drawn at the same time in the render processes, and the
    layers are then stacked into one image.

    Plain daemon threads rather than QThreads: if a download is stuck when
    the window closes, the program can still exit.
    """

    done = Signal(object)   # RenderResult, delivered on the UI thread

    def __init__(self, parent=None, processes: Optional[int] = None):
        super().__init__(parent)
        self.layers = LayerCache()
        #: Layers drawn (not reused) by the most recent full-quality map.
        self.last_drawn: List[str] = []
        self._pool = None
        self._pool_ready = False
        self._pool_lock = threading.Lock()
        n = render_processes() if processes is None else processes
        if n:
            self._start_pool(n)
        self._preview = _Lane("map-preview", 1, render, self.done.emit)
        self._full = _Lane("map-render", max(1, n), self._render_full, self.done.emit)

    # -- processes ------------------------------------------------------------
    def _start_pool(self, n: int):
        try:
            import multiprocessing as mp
            from concurrent.futures import ProcessPoolExecutor
            self._pool = ProcessPoolExecutor(
                max_workers=n, mp_context=mp.get_context("spawn"),
                initializer=render_core.process_init,
                initargs=(socket.getdefaulttimeout() or 45.0,))
            _POOLS.add(self._pool)
            warm = [self._pool.submit(render_core.process_warm_up) for _ in range(n)]
            warm[-1].add_done_callback(self._on_warm)
        except Exception:  # noqa: BLE001
            traceback.print_exc()
            self._pool = None

    def _on_warm(self, future):
        ok = not future.cancelled() and future.exception() is None
        with self._pool_lock:
            self._pool_ready = ok and self._pool is not None
        if not ok:
            print("Render processes are unavailable; drawing on threads instead.")
            self._drop_pool()

    def _drop_pool(self):
        with self._pool_lock:
            pool, self._pool, self._pool_ready = self._pool, None, False
        if pool is not None:
            _shutdown_pool(pool)


    def _pool_now(self):
        with self._pool_lock:
            return self._pool if self._pool_ready else None

    def _start_layers(self, req: RenderRequest, names: List[str]):
        """Start drawing layers; returns get(name) -> result dict.

        In the render processes they all start at once and `get` waits for
        one; on a thread they are drawn as `get` asks for them, so the
        cheapest are drawn first.
        """
        payload = _payload(req)
        pool = self._pool_now()
        futures = {}
        if pool is not None and names:
            try:
                given = render_core.prefs()
                futures = {n: pool.submit(render_core.process_render_layer, payload, n, given)
                           for n in names}
            except Exception:  # noqa: BLE001 - a broken pool: carry on without it
                traceback.print_exc()
                print("A render process failed; drawing on threads from now on.")
                self._drop_pool()
                futures = {}
        drawn: Dict[str, Dict[str, Any]] = {}

        def get(name: str) -> Dict[str, Any]:
            if name in drawn:
                return drawn[name]
            res = None
            if name in futures:
                try:
                    res = futures.pop(name).result()
                    res["rgba"] = render_core.from_bytes(res.pop("rgba_bytes"))
                except Exception:  # noqa: BLE001
                    traceback.print_exc()
                    print("A render process failed; drawing on threads from now on.")
                    self._drop_pool()
                    futures.clear()
                    res = None
            if res is None:
                res = render_core.render_layer(payload, name)
            drawn[name] = res
            return res

        return get

    def _render_full(self, req: RenderRequest) -> RenderResult:
        """A full-quality map, reusing the layers already drawn for this view.

        When the background is a slow one (relief, night lights, High-detail
        land), everything else is sent to the window first, drawn over a
        quick stand-in background, and the real background follows.
        """
        t0 = time.perf_counter()
        try:
            plan = render_core.layer_plan(req.state, req.width, req.height, req.dpr)
        except Exception:  # noqa: BLE001 - e.g. parameters the projection refuses
            return self._render_whole(req)
        keys = dict(plan)
        got: Dict[str, Layer] = {}
        missing = []
        for name, key in plan:
            hit = self.layers.get(key)
            if hit is None:
                missing.append(name)
            else:
                got[name] = hit
        state, dropped = req.state, False
        # The slow background goes last, so the rest can be shown without it.
        show_first = ("background" in missing and len(plan) > 1
                      and render_core.slow_background(req.state))
        order = missing
        if show_first:
            order = [n for n in missing if n != "background"] + ["background"]
        get = self._start_layers(req, missing)
        self.last_drawn = list(missing)
        for name in order:
            if show_first and name == "background":
                self._emit_partial(req, plan, got, t0)
            res = get(name)
            if res["error"] or res["rgba"] is None:
                return RenderResult(req.seq, req.state, 0, time.perf_counter() - t0,
                                    error=res["error"] or "The map could not be drawn.")
            layer = Layer(_layer_image(res["rgba"]), tuple(res["offset"]),
                          tuple(res["axes"]), tuple(res["limits"]))
            if name == "background" and layer.image is None:
                return RenderResult(req.seq, req.state, 0, time.perf_counter() - t0,
                                    error="The map could not be drawn.")
            key = keys[name]
            if res["labels_dropped"]:
                state, dropped = res["state"], True
                key = dict(render_core.layer_plan(state, req.width, req.height,
                                                  req.dpr)).get(name, key)
            self.layers.put(key, layer)
            got[name] = layer
        stack = [got[name] for name, _key in plan]
        return RenderResult(req.seq, state, 0, time.perf_counter() - t0,
                            image=_compose(stack, req.dpr), axes=stack[0].axes,
                            limits=stack[0].limits, labels_dropped=dropped)

    def _emit_partial(self, req: RenderRequest, plan, got: Dict[str, Layer], t0: float):
        """Send what is drawn so far, over a quick stand-in background."""
        quick = render_core.background_stand_in(req.state, req.width, req.height, req.dpr)
        if quick is None:
            return
        rgba, axes, limits = quick
        stand_in = Layer(_layer_image(rgba), (0, 0), tuple(axes), tuple(limits))
        stack = [got.get(name, stand_in) for name, _key in plan
                 if name in got or name == "background"]
        if stand_in.image is None or not stack:
            return
        self.done.emit(RenderResult(req.seq, req.state, 0, time.perf_counter() - t0,
                                    image=_compose(stack, req.dpr), axes=stand_in.axes,
                                    limits=stand_in.limits, partial=True))

    def _render_whole(self, req: RenderRequest) -> RenderResult:
        """A full-quality map drawn in one piece (used when it can't be planned)."""
        pool = self._pool_now()
        if pool is not None:
            try:
                res = pool.submit(render_core.process_render, _payload(req),
                                  render_core.prefs()).result()
            except Exception:  # noqa: BLE001 - a broken pool: carry on without it
                traceback.print_exc()
                print("A render process failed; drawing on threads from now on.")
                self._drop_pool()
            else:
                res["dpr"] = req.dpr
                return _to_result(res, render_core.from_bytes(res.pop("rgba_bytes")))
        return render(req)

    # -- requests -------------------------------------------------------------
    def submit(self, req: RenderRequest):
        if req.level == 0:
            self._preview.drop()          # a newer full map makes waiting previews moot
            self._full.submit(req)
        else:
            self._preview.submit(req)

    def stop(self):
        self._preview.stop()
        self._full.stop()
        self._drop_pool()


#: Every render pool started, while it lives (stop_all_pools, at quit).
import weakref as _weakref                           # noqa: E402
_POOLS: "_weakref.WeakSet" = _weakref.WeakSet()


def stop_all_pools() -> int:
    """Stop every render pool still running (the app is quitting): their
    processes must not stay behind. How many were stopped."""
    n = 0
    for pool in list(_POOLS):
        _shutdown_pool(pool)
        n += 1
    return n


def _shutdown_pool(pool) -> None:
    """Stop render processes now, even in the middle of a map (or a download)."""
    try:
        procs = list(getattr(pool, "_processes", {}).values())
        pool.shutdown(wait=False, cancel_futures=True)
        _POOLS.discard(pool)
        for proc in procs:
            if proc.is_alive():
                proc.terminate()
    except Exception:  # noqa: BLE001
        traceback.print_exc()


# ---------------------------------------------------------------------------
# The canvas widget
# ---------------------------------------------------------------------------
def _same_map(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """True when two states differ only in zoom/pan (so an image can be moved)."""
    return (a["projection"] == b["projection"] and a["params"] == b["params"]
            and a["content"] == b["content"])


class MapCanvas(QWidget):
    #: Locked (the Map tab's Lock map): dragging, the wheel, a double-click
    #: and the arrow keys leave the view as it is.
    view_locked = False
    stateEdited = Signal(object, bool)
    hovered = Signal(str)
    #: (lon, lat) under the cursor, or None off the map.
    hoveredLonLat = Signal(object)
    #: Rendering failed with gridline labels and succeeded without them.
    labelsDropped = Signal()
    #: A RenderResult's note (see there), when it changes.
    noteRaised = Signal(str)
    rendered = Signal(float, bool)   # seconds, preview?
    busyChanged = Signal(str)        # "" when idle
    #: A finished drawing: {"kind", "points", "size"} in lon/lat.
    shapeDrawn = Signal(object)
    #: The drawing tool changed: "rect", "ellipse", "polygon" or "".
    drawToolChanged = Signal(str)
    #: A short note for the user while drawing ("" when there is none).
    drawNote = Signal(str)
    #: Corner editing moved a point: (shape index, new points, commit).
    shapeEdited = Signal(int, object, bool)
    #: A shape without corners (rectangle, oval, circle) was double-clicked.
    shapeActivated = Signal(int)
    #: Corner editing started (shape index) or ended (-1).
    editChanged = Signal(int)

    #: How close (pixels) a click must be to a corner or an edge to hit it.
    NODE_PX = 9
    EDGE_PX = 6

    #: Clicking this close (pixels) to the first corner closes a polygon.
    CLOSE_PX = 9

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMinimumSize(320, 240)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)
        self.setAttribute(Qt.WA_OpaquePaintEvent)

        self.state: Dict[str, Any] = cg.default_state()
        self.box_tool = False
        self.draw_tool = ""
        self._draft: Optional[Dict[str, Any]] = None     # rect/ellipse being dragged
        self._draw_start: Optional[Tuple[float, float]] = None
        self._nodes: List[Tuple[float, float]] = []      # polygon corners so far
        self._rubber: Optional[Tuple[float, float]] = None
        self._draw_ref = 0.0
        self.edit_index = -1         # the shape whose corners are being edited
        self._drag_node = -1
        self._sel_node = -1
        self._fast_level = 1
        self._ever_drawn = False

        # What is on screen: the result, and a CRS built on this thread for
        # coordinate look-ups (CRS objects are not shared across threads).
        self._shown: Optional[RenderResult] = None
        self._shown_crs = None
        self._error = ""

        self._seq = 0
        self._last_seq_done = 0
        self._last_submitted: Optional[Tuple] = None
        self.worker = RenderWorker(self)
        self.worker.done.connect(self._on_result, type=Qt.QueuedConnection)

        self._resize_timer = QTimer(self)
        self._resize_timer.setSingleShot(True)
        self._resize_timer.setInterval(RESIZE_MS)
        self._resize_timer.timeout.connect(lambda: self._submit(full=True, force=True))

        self._busy_timer = QTimer(self)
        self._busy_timer.setSingleShot(True)
        self._busy_timer.setInterval(BUSY_DELAY_MS)
        self._busy_timer.timeout.connect(self._announce_busy)

        self._settle_timer = QTimer(self)
        self._settle_timer.setSingleShot(True)
        self._settle_timer.setInterval(SETTLE_MS)
        self._settle_timer.timeout.connect(self._settle)

        self._drag_mode: Optional[str] = None
        self._press: Optional[QPoint] = None
        self._last: Optional[QPoint] = None
        self._moved = False

        self.band = QFrame(self)
        self.band.setStyleSheet(
            f"background: {_pal('rgba(127, 119, 221,')} 45); border: 1px solid {T.ACCENT};"
            " border-radius: 3px;")
        self.band.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.band.hide()

    def shutdown(self):
        self.worker.stop()

    # ------------------------------------------------------------------ render
    def show_state(self, state: Dict[str, Any], fast: bool = False):
        """Show a state: instantly where possible, then properly."""
        self.state = copy.deepcopy(state)
        if self.edit_index >= 0 and self.editing_shape() is None:
            self.stop_edit()             # the shape was deleted or replaced
        elif self._sel_node >= 0 and self.editing_shape() is not None \
                and self._sel_node >= len(self.editing_shape()["points"]):
            self._sel_node = -1
        if not fast:
            self._fast_level = 1
            self._submit(full=True)
        elif self._shown is not None and _same_map(self._shown.state, self.state):
            pass    # a pure pan/zoom: moving the current image is enough for now
        else:
            self._submit(full=False)
        self.update()

    def _submit(self, full: bool, force: bool = False):
        w, h = self.width(), self.height()
        if w < 50 or h < 50:
            return  # not laid out yet; resizeEvent will ask again
        level = 0 if full else self._fast_level
        key = (level, w, h, cg.resolve_style(self.state["content"]["style"]),
               image_store.detail(), cg_json(self.state))
        if key == self._last_submitted and not force:
            return
        self._last_submitted = key
        self._seq += 1
        # Previews are only on screen while the map moves: drawing them at
        # standard resolution is four times less work on a Retina display.
        dpr = self.devicePixelRatioF()
        if level:
            dpr = min(dpr, PREVIEW_DPR)
        self.worker.submit(RenderRequest(self._seq, copy.deepcopy(self.state), level, w, h, dpr))
        if not self._busy_timer.isActive():
            self._busy_timer.start()

    def _background_note(self) -> str:
        """What the pill says while the slow background finishes."""
        c = self.state["content"]
        if cg.needs_relief_helper({"content": c}):
            return "Drawing the shaded relief\u2026"
        if c.get("daynight") and cg.night_spec(c)["lights"]:
            return "Drawing the night lights\u2026"
        return "Drawing the land\u2026"

    def _announce_busy(self):
        if self._last_seq_done >= self._seq:
            return
        scale = cg.relief_download_needed(self.state)
        if scale:
            mb = relief.SOURCES[scale][1]
            self.busyChanged.emit(f"Downloading Natural Earth shaded relief "
                                  f"(~{mb} MB, first use only)\u2026")
        elif cg.night_download_needed(self.state):
            self.busyChanged.emit("Downloading NASA's night-lights image "
                                  "(first use only)\u2026")
        elif not self._ever_drawn:
            self.busyChanged.emit("Drawing the first map\u2026  "
                                  "Natural Earth data downloads on first use.")
        else:
            self.busyChanged.emit("Drawing\u2026")

    def _on_result(self, res: RenderResult):
        if res.seq < self._last_seq_done or (res.partial and res.seq < self._seq):
            return
        if res.partial and res.seq == self._last_seq_done:
            return                      # the finished map for this view is already up
        if not res.partial:
            self._last_seq_done = res.seq
        if res.seq >= self._seq and not res.partial:
            self._busy_timer.stop()
            self.busyChanged.emit("")
        elif not res.error and self._busy_timer.isActive() is False:
            self.busyChanged.emit("Drawing\u2026")   # data is here; still catching up
        if res.error:
            if res.seq == self._seq:
                self._error = res.error
                self._shown = None
                self._shown_crs = None
                self.update()
            return
        self._error = ""
        try:
            self._shown_crs = pj.build_cached(res.state["projection"], res.state["params"])
        except Exception:  # noqa: BLE001
            self._shown_crs = None
        self._shown = res
        self._ever_drawn = True
        if res.partial:
            self._busy_timer.stop()
            self.busyChanged.emit(self._background_note())
            self.update()
            self.rendered.emit(res.seconds, True)   # not the finished map yet
            return
        if res.level and res.seconds > FAST_BUDGET_S:
            self._fast_level = 2
        if res.labels_dropped and res.seq == self._seq:
            self.state["content"]["labels"] = False
            self.labelsDropped.emit()
        if not res.level and res.note != getattr(self, "_last_note", ""):
            self._last_note = res.note
            if res.note:
                self.noteRaised.emit(res.note)
        self.update()
        self.rendered.emit(res.seconds, bool(res.level))

    # ------------------------------------------------------------------ paint
    def _preview(self) -> Tuple[float, float, float]:
        """(scale, tx, ty) that moves the shown image to the current view."""
        s = self._shown
        if s is None or self._shown_crs is None or not _same_map(s.state, self.state):
            return 1.0, 0.0, 0.0
        a, b = s.state, self.state
        if (a["zoom"], a["ox"], a["oy"]) == (b["zoom"], b["ox"], b["oy"]):
            return 1.0, 0.0, 0.0
        ax0, ax1, ay0, ay1 = pj.view_limits(self._shown_crs, a["zoom"], a["ox"], a["oy"])
        bx0, bx1, by0, by1 = pj.view_limits(self._shown_crs, b["zoom"], b["ox"], b["oy"])
        _l, _t, aw, _ah = s.axes
        scale = (ax1 - ax0) / (bx1 - bx0)
        k = aw / (bx1 - bx0)                     # pixels per unit, new view
        tx = ((ax0 + ax1) / 2 - (bx0 + bx1) / 2) * k
        ty = -((ay0 + ay1) / 2 - (by0 + by1) / 2) * k
        return scale, tx, ty

    def _axes_center(self) -> Tuple[float, float]:
        left, t, w, h = self._shown.axes
        return left + w / 2, t + h / 2

    def paintEvent(self, event):
        p = QPainter(self)
        bg = QColor(cg.palette(self.state["content"])["figure"])
        p.fillRect(self.rect(), bg)
        s = self._shown
        if s is not None and s.image is not None:
            p.setRenderHint(QPainter.SmoothPixmapTransform, True)
            scale, tx, ty = self._preview()
            cx, cy = self._axes_center()
            p.save()
            p.translate(cx + tx, cy + ty)
            p.scale(scale, scale)
            p.translate(-cx, -cy)
            p.drawImage(QPointF(0, 0), s.image)
            p.restore()
            self._paint_drawing(p)
        elif self._error:
            self._paint_message(p, "This view can't be drawn", self._error,
                                "Try other parameters, or press Undo.")
        p.end()

    # ------------------------------------------------------------ drawing
    def _to_screen(self, lons, lats):
        """Lon/lat -> widget pixels (x, y arrays; NaN where not on the map), or None."""
        import cartopy.crs as ccrs
        crs, s = self._shown_crs, self._shown
        if crs is None or s is None or len(lons) == 0:
            return None
        with np.errstate(all="ignore"):
            xyz = crs.transform_points(ccrs.PlateCarree(), np.asarray(lons, dtype=float),
                                       np.asarray(lats, dtype=float))
            left, t, w, h = s.axes
            x0, x1, y0, y1 = s.limits
            scale, tx, ty = self._preview()
            cx, cy = self._axes_center()
            sx = left + (xyz[:, 0] - x0) / (x1 - x0) * w
            sy = t + (y1 - xyz[:, 1]) / (y1 - y0) * h
            return cx + tx + (sx - cx) * scale, cy + ty + (sy - cy) * scale

    def _screen_paths(self, lons, lats) -> List[List[QPointF]]:
        """Lon/lat points as runs of on-screen points, broken where they can't be shown."""
        xy = self._to_screen(lons, lats)
        if xy is None:
            return []
        jump = 0.5 * self._axes_px()[0] * self._preview()[0]   # a seam, e.g. the map's edge
        runs: List[List[QPointF]] = []
        run: List[QPointF] = []
        prev = None
        for x, y in zip(*xy, strict=True):
            ok = bool(np.isfinite(x) and np.isfinite(y))
            seam = ok and prev is not None and abs(x - prev[0]) + abs(y - prev[1]) > jump
            if not ok or seam:
                if len(run) > 1:
                    runs.append(run)
                run = []
            if ok:
                run.append(QPointF(float(x), float(y)))
            prev = (x, y) if ok else None
        if len(run) > 1:
            runs.append(run)
        return runs

    def _great(self) -> bool:
        return bool(self.state["content"].get("shapes_great_circle"))

    def _outline(self, shape: Dict[str, Any]):
        # The line round the shape (no line to a pole it goes round).
        great = self._great() and shape["kind"] in shp.NODE_KINDS
        return shp.shape_outline(shape["kind"], shape["points"], shape["size"], great,
                                 over_pole=False)

    def _paint_drawing(self, p: QPainter):
        self._paint_editing(p)
        outline = None
        closed = self.draw_tool != "line"
        if self._draft is not None:
            outline = shp.shape_outline(self._draft["kind"], self._draft["points"],
                                        self._draft["size"])
        elif self._nodes:
            pts = list(self._nodes) + ([self._rubber] if self._rubber else [])
            if len(pts) >= 2:
                ring = shp.unwrap([q[0] for q in pts])
                kind = "polygon" if closed and len(pts) >= 3 else "line"
                outline = shp.shape_outline(kind, list(zip(ring, [q[1] for q in pts], strict=True)),
                                            (), self._great())
        if outline is None and not self._nodes:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        accent = QColor(T.ACCENT_LIGHT)
        fill = QColor(T.ACCENT)
        fill.setAlpha(50)
        pen = QPen(accent)
        pen.setWidthF(2.0)
        pen.setStyle(Qt.DashLine)
        p.setPen(pen)
        if outline is not None:
            runs = self._screen_paths(*outline)
            for run in runs:
                path = QPainterPath(run[0])
                for q in run[1:]:
                    path.lineTo(q)
                if len(runs) == 1 and closed:
                    path.closeSubpath()
                    p.fillPath(path, QBrush(fill))
                p.drawPath(path)
        p.setPen(QPen(QColor("#FFFFFF")))
        p.setBrush(QBrush(QColor(T.ACCENT)))
        for i, (lon, lat) in enumerate(self._nodes):
            pos = self._screen_point(lon, lat)
            if pos is not None:
                r = 6.0 if i == 0 and closed and len(self._nodes) >= 3 else 4.0
                p.drawEllipse(pos, r, r)
        p.restore()

    def _paint_editing(self, p: QPainter):
        shape = self.editing_shape()
        if shape is None:
            return
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor(T.ACCENT_LIGHT))
        pen.setWidthF(2.0)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        for run in self._screen_paths(*self._outline(shape)):
            path = QPainterPath(run[0])
            for q in run[1:]:
                path.lineTo(q)
            p.drawPath(path)
        for i, (lon, lat) in enumerate(shape["points"]):
            pos = self._screen_point(lon, lat)
            if pos is None:
                continue
            selected = i == self._sel_node
            p.setPen(QPen(QColor(T.ACCENT if not selected else "#FFFFFF")))
            p.setBrush(QBrush(QColor("#FFFFFF" if not selected else T.ACCENT)))
            p.drawRect(QRectF(pos.x() - 4.5, pos.y() - 4.5, 9.0, 9.0))
        p.restore()

    # --------------------------------------------------------- corner editing
    def shapes(self) -> List[Dict[str, Any]]:
        return shp.normalize_shapes(self.state["content"].get("shapes"))

    def editing_shape(self) -> Optional[Dict[str, Any]]:
        shapes = self.shapes()
        i = self.edit_index
        if 0 <= i < len(shapes) and shapes[i]["kind"] in shp.NODE_KINDS \
                and shapes[i]["visible"]:
            return shapes[i]
        return None

    def start_edit(self, index: int):
        """Show the corners of shape `index` for dragging."""
        if self.draw_tool:
            self.set_draw_tool("")
        if self.box_tool:
            self.set_box_tool(False)
        self.edit_index = index
        self._sel_node = self._drag_node = -1
        if self.editing_shape() is None:
            self.edit_index = -1
            return
        self.setFocus()
        self.editChanged.emit(index)
        self.update()

    def stop_edit(self):
        if self.edit_index < 0:
            return
        self.edit_index = -1
        self._sel_node = self._drag_node = -1
        if self._drag_mode == "node":
            self._drag_mode = None
        self.editChanged.emit(-1)
        self.update()

    @staticmethod
    def _near_run(run: List[QPointF], pos, tol: float) -> bool:
        pts = np.array([(q.x(), q.y()) for q in run])
        a, b = pts[:-1], pts[1:]
        p = np.array([pos.x(), pos.y()], dtype=float)
        ab = b - a
        denom = np.maximum((ab ** 2).sum(axis=1), 1e-12)
        t = np.clip(((p - a) * ab).sum(axis=1) / denom, 0.0, 1.0)
        dist = np.hypot(*(a + t[:, None] * ab - p).T)
        return bool(dist.min() <= tol)

    def shape_at(self, pos) -> int:
        """The topmost visible shape under (or right beside) `pos`, or -1."""
        from matplotlib.path import Path
        shapes = self.shapes()
        for i in reversed(range(len(shapes))):
            s = shapes[i]
            if not s["visible"]:
                continue
            runs = self._screen_paths(*self._outline(s))
            if any(self._near_run(run, pos, self.EDGE_PX) for run in runs):
                return i
            if s["kind"] != "line" and len(runs) == 1 and len(runs[0]) > 2:
                ring = Path([(q.x(), q.y()) for q in runs[0]])
                if ring.contains_point((pos.x(), pos.y())):
                    return i
        return -1

    def _node_at(self, pos) -> int:
        shape = self.editing_shape()
        if shape is None:
            return -1
        best, best_d = -1, float(self.NODE_PX)
        for i, (lon, lat) in enumerate(shape["points"]):
            q = self._screen_point(lon, lat)
            if q is None:
                continue
            d = math.hypot(q.x() - pos.x(), q.y() - pos.y())
            if d <= best_d:
                best, best_d = i, d
        return best

    def _edge_at(self, pos) -> int:
        """Index of the corner that starts the edge under `pos`, or -1."""
        shape = self.editing_shape()
        if shape is None:
            return -1
        pts = shape["points"]
        n = len(pts) if shape["kind"] != "line" else len(pts) - 1
        for j in range(n):
            a, b = pts[j], pts[(j + 1) % len(pts)]
            b = [shp.unwrap([b[0]], a[0])[0], b[1]]
            edge = shp.shape_outline("line", [a, b], (), self._great())
            if any(self._near_run(run, pos, self.EDGE_PX) for run in self._screen_paths(*edge)):
                return j
        return -1

    def _edit_points(self, points, commit: bool):
        self.shapeEdited.emit(self.edit_index, [list(p) for p in points], commit)

    def _insert_node(self, pos) -> bool:
        j = self._edge_at(pos)
        ll = self._lonlat(pos)
        if j < 0 or ll is None:
            return False
        pts = [list(p) for p in self.editing_shape()["points"]]
        pts.insert(j + 1, [shp.unwrap([ll[0]], pts[j][0])[0], ll[1]])
        self._sel_node = j + 1
        self._edit_points(pts, True)
        return True

    def _delete_node(self) -> None:
        shape = self.editing_shape()
        if shape is None or self._sel_node < 0:
            return
        pts = [list(p) for p in shape["points"]]
        if len(pts) <= shp.NODE_KINDS[shape["kind"]]:
            self.drawNote.emit(f"A {shp.KIND_NAMES[shape['kind']].lower()} needs at least "
                               f"{shp.NODE_KINDS[shape['kind']]} points.")
            return
        del pts[self._sel_node]
        self._sel_node = -1
        self._edit_points(pts, True)

    def _screen_point(self, lon: float, lat: float) -> Optional[QPointF]:
        """Where a lon/lat point is on screen, or None."""
        xy = self._to_screen([lon], [lat])
        if xy is None or not (np.isfinite(xy[0][0]) and np.isfinite(xy[1][0])):
            return None
        return QPointF(float(xy[0][0]), float(xy[1][0]))

    def _lonlat(self, pos) -> Optional[Tuple[float, float]]:
        crs = self._shown_crs
        if crs is None or not self._inside(pos):
            return None
        return pj.lonlat_at(crs, *self._data(pos))

    def _view_lon(self) -> float:
        """The longitude at the middle of the map, for unwrapping drawn points."""
        s = self._shown
        if s is None or self._shown_crs is None:
            return 0.0
        x0, x1, y0, y1 = s.limits
        ll = pj.lonlat_at(self._shown_crs, (x0 + x1) / 2, (y0 + y1) / 2)
        if ll is not None:
            return ll[0]
        spec = self._spec()
        return float(self.state["params"].get(spec.lon, 0.0)) if spec.lon else 0.0

    def set_draw_tool(self, kind: str):
        """Switch a drawing tool on ("rect", "ellipse", "polygon") or off ("")."""
        kind = kind if kind in ("rect", "ellipse", "polygon", "line") else ""
        if kind:
            self.stop_edit()
        self._draft, self._draw_start, self._rubber = None, None, None
        self._nodes = []
        changed = kind != self.draw_tool
        self.draw_tool = kind
        if kind and self.box_tool:
            self.set_box_tool(False)
        self.setCursor(Qt.CrossCursor if kind or self.box_tool else Qt.OpenHandCursor)
        if self._drag_mode == "draw":
            self._drag_mode = None
        self.update()
        if changed:
            self.drawToolChanged.emit(kind)
            self.drawNote.emit("")

    def _draft_from(self, a: Tuple[float, float], b: Tuple[float, float],
                    round_: bool, box: Optional[QRect] = None) -> Optional[Dict[str, Any]]:
        """The rectangle or oval dragged from `a` to `b` (lon/lat; b's longitude
        followed continuously from a's, so it can go more than halfway round).
        `box`: the dragged screen rectangle; with a pole inside it, the shape is
        the cap around that pole."""
        cap = self._cap_in(box) if box is not None else None
        if cap is not None:
            return cap
        lon_a = shp.unwrap([a[0]], self._draw_ref)[0]
        lon_b = lon_a + (b[0] - a[0])
        lon0, lon1 = sorted((lon_a, lon_b))
        lon1 = min(lon1, lon0 + 360.0)
        lat0, lat1 = sorted((a[1], b[1]))
        if self.draw_tool == "rect":
            if lon1 - lon0 < 1e-3 or lat1 - lat0 < 1e-3:
                return None
            return {"kind": "rect", "points": [[lon0, lat0], [lon1, lat1]], "size": []}
        rx, ry = min((lon1 - lon0) / 2, 180.0), (lat1 - lat0) / 2
        if round_:
            rx = ry = max(rx, ry)
        if rx < 1e-3 or ry < 1e-3:
            return None
        return {"kind": "ellipse", "points": [[(lon0 + lon1) / 2, (lat0 + lat1) / 2]],
                "size": [rx, ry]}

    def _cap_in(self, box: QRect) -> Optional[Dict[str, Any]]:
        """A pole inside the dragged screen rectangle (a polar view): the cap
        around it, out to where the box's sides are (on average). A rectangle
        becomes every longitude from that latitude to the pole; an oval, the
        circle around the pole."""
        box = box.normalized()
        if box.width() < 6 or box.height() < 6:
            return None
        for pole in (90.0, -90.0):
            q = self._screen_point(0.0, pole)
            if q is None or not box.contains(q.toPoint()):
                continue
            mids = [QPoint(box.center().x(), box.top()), QPoint(box.center().x(), box.bottom()),
                    QPoint(box.left(), box.center().y()), QPoint(box.right(), box.center().y())]
            lats = [ll[1] for ll in (self._lonlat(m) for m in mids) if ll is not None]
            if not lats:
                return None
            edge = sum(abs(v) for v in lats) / len(lats)
            if edge >= 89.9:
                return None
            if self.draw_tool == "rect":
                lon0 = self._draw_ref - 180.0
                lat0, lat1 = (edge, 90.0) if pole > 0 else (-90.0, -edge)
                return {"kind": "rect", "points": [[lon0, lat0], [lon0 + 360.0, lat1]],
                        "size": [], "cap": True}
            radius = (90.0 - edge) * math.pi / 180.0 * 6371.0088
            return {"kind": "circle", "points": [[0.0, pole]], "size": [round(radius, 1)],
                    "cap": True}
        return None

    def _add_node(self, pos) -> None:
        ll = self._lonlat(pos)
        if ll is None:
            self.drawNote.emit("Corners must be on the map.")
            return
        if self.draw_tool == "polygon" and len(self._nodes) >= 3:
            first = self._screen_point(*self._nodes[0])
            if first is not None and abs(first.x() - pos.x()) + abs(first.y() - pos.y()) \
                    <= self.CLOSE_PX:
                self.finish_polygon()
                return
        ref = self._nodes[-1][0] if self._nodes else self._draw_ref
        lon = shp.unwrap([ll[0]], ref)[0]
        if self._nodes and abs(lon - self._nodes[-1][0]) < 1e-6 \
                and abs(ll[1] - self._nodes[-1][1]) < 1e-6:
            return                               # the second press of a double-click
        self._nodes.append((lon, ll[1]))
        n = len(self._nodes)
        word = "corner" if self.draw_tool == "polygon" else "point"
        need = shp.NODE_KINDS[self.draw_tool]
        how = ("Double-click, press Enter or click the first corner to finish."
               if self.draw_tool == "polygon" else "Double-click or press Enter to finish.")
        self.drawNote.emit(f"{n} {word}{'s' if n != 1 else ''}. "
                           + (how if n >= need else f"Click to add {word}s."))
        self.update()

    def finish_polygon(self) -> bool:
        """Finish the polygon or line being drawn."""
        kind = self.draw_tool
        if kind not in shp.NODE_KINDS:
            return False
        need = shp.NODE_KINDS[kind]
        if len(self._nodes) < need:
            word = "corners" if kind == "polygon" else "points"
            self.drawNote.emit(f"A {shp.KIND_NAMES[kind].lower()} needs at least {need} {word}.")
            return False
        nodes = [[lon, lat] for lon, lat in self._nodes]
        self.set_draw_tool("")
        self.shapeDrawn.emit({"kind": kind, "points": nodes, "size": []})
        return True

    def _paint_message(self, p: QPainter, title: str, body: str, foot: str):
        r = self.rect().adjusted(40, 0, -40, 0)
        mid = r.center().y()
        f = QFont(self.font())
        f.setPixelSize(17)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QColor(T.TEXT))
        p.drawText(QRect(r.left(), mid - 60, r.width(), 30), Qt.AlignCenter, title)
        f.setPixelSize(14)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QColor(T.MUTED))
        p.drawText(QRect(r.left(), mid - 24, r.width(), 60),
                   Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, body)
        p.setPen(QColor(T.FAINT))
        p.drawText(QRect(r.left(), mid + 44, r.width(), 24), Qt.AlignCenter, foot)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._resize_timer.start()

    # --------------------------------------------------------------- geometry
    def _to_shown(self, pos) -> Optional[Tuple[float, float]]:
        """Undo the preview transform: where `pos` sits on the shown image."""
        if self._shown is None:
            return None
        scale, tx, ty = self._preview()
        cx, cy = self._axes_center()
        return (cx + (pos.x() - cx - tx) / scale, cy + (pos.y() - cy - ty) / scale)

    def _inside(self, pos) -> bool:
        q = self._to_shown(pos)
        if q is None:
            return False
        left, t, w, h = self._shown.axes
        return left <= q[0] <= left + w and t <= q[1] <= t + h

    def _data(self, pos) -> Optional[Tuple[float, float]]:
        q = self._to_shown(pos)
        if q is None:
            return None
        left, t, w, h = self._shown.axes
        x0, x1, y0, y1 = self._shown.limits
        return (x0 + (q[0] - left) / w * (x1 - x0), y1 - (q[1] - t) / h * (y1 - y0))

    def _axes_px(self) -> Tuple[float, float]:
        """Size of the map in logical pixels."""
        if self._shown is None:
            return max(1.0, self.width() * 0.9), max(1.0, self.height() * 0.9)
        return max(1.0, self._shown.axes[2]), max(1.0, self._shown.axes[3])

    @property
    def crs(self):
        return self._shown_crs

    def _spec(self) -> pj.ProjSpec:
        return pj.spec_for(self.state["projection"])

    def can_rotate(self) -> bool:
        s = self._spec()
        return bool(s.lon or s.lat)

    # ---------------------------------------------------------------- editing
    def _edit(self, commit: bool):
        self.stateEdited.emit(copy.deepcopy(self.state), commit)

    def _edit_and_settle(self):
        self._edit(False)
        self._settle_timer.start()

    def _settle(self):
        if self._drag_mode is None:
            self._edit(True)

    def _rotate_by(self, dx_px: float, dy_px: float):
        st, spec = self.state, self._spec()
        w, h = self._axes_px()
        k = spec.span / (w * st["zoom"])
        if spec.lon:
            st["params"][spec.lon] = round(pj.wrap_lon(st["params"][spec.lon] - dx_px * k), 3)
        else:
            st["ox"] -= dx_px / (w * st["zoom"])
        if spec.lat:
            p = spec.param(spec.lat)
            st["params"][spec.lat] = round(
                pj.clamp(st["params"][spec.lat] + dy_px * k, p.lo, p.hi), 3)
        else:
            st["oy"] += dy_px / (h * st["zoom"])
        st["region"] = None

    def _pan_by(self, dx_px: float, dy_px: float):
        st = self.state
        w, h = self._axes_px()
        st["ox"] -= dx_px / (w * st["zoom"])
        st["oy"] += dy_px / (h * st["zoom"])
        st["region"] = None

    def zoom_by(self, factor: float, pos: Optional[QPoint] = None):
        if self.view_locked:
            return                             # (locked: the + and − keep it too)
        st = self.state
        old = st["zoom"]
        new = pj.clamp(old * factor, pj.ZOOM_MIN, pj.ZOOM_MAX)
        if abs(new - old) < 1e-9:
            return
        crs = self._shown_crs
        if (pos is not None and crs is not None and self._inside(pos)
                and _same_map(self._shown.state, st)):
            mx, my = self._data(pos)
            fx0, fx1, fy0, fy1 = pj.full_limits(crs)
            ux = (mx - (fx0 + fx1) / 2) / (fx1 - fx0)
            uy = (my - (fy0 + fy1) / 2) / (fy1 - fy0)
            st["ox"] = ux - (ux - st["ox"]) * old / new
            st["oy"] = uy - (uy - st["oy"]) * old / new
        if new <= 1.0 + 1e-9 and factor < 1:
            # Zooming back out drifts home rather than stranding the map.
            t = min(1.0, (1.0 - new) / 0.5 + 0.35)
            st["ox"] *= (1 - t)
            st["oy"] *= (1 - t)
        st["zoom"] = new
        st["region"] = None
        self._edit_and_settle()

    def reset_view(self):
        st = self.state
        st["zoom"], st["ox"], st["oy"], st["region"] = 1.0, 0.0, 0.0, None
        self._edit(True)

    def recenter(self):
        """Bring a map that was dragged off to one side back into the middle
        of the plot area, keeping the zoom (see recentered_offsets)."""
        st = self.state
        ox, oy = recentered_offsets(float(st["zoom"]), float(st["ox"]), float(st["oy"]))
        if (ox, oy) == (st["ox"], st["oy"]):
            return
        st["ox"], st["oy"], st["region"] = ox, oy, None
        self._edit(True)

    def set_box_tool(self, on: bool):
        self.box_tool = on
        if on:
            self.stop_edit()
        if on and self.draw_tool:
            self.set_draw_tool("")
        self.setCursor(Qt.CrossCursor if on or self.draw_tool else Qt.OpenHandCursor)

    # ------------------------------------------------------------------ mouse
    def mousePressEvent(self, event):
        self.setFocus(Qt.MouseFocusReason)
        pos = event.position().toPoint()
        mods = event.modifiers()
        btn = event.button()
        # While drawing, the left button draws (Shift keeps an oval round) and
        # the middle or right button still pans.
        if self.draw_tool and self._draw_press(pos, btn):
            return
        if self.edit_index >= 0 and btn == Qt.LeftButton:
            node = self._node_at(pos)
            if node >= 0:
                self._settle_timer.stop()
                self._drag_node = self._sel_node = node
                self._drag_mode = "node"
                self._press = self._last = pos
                self._moved = False
                self.update()
                return
            if self._sel_node >= 0:
                self._sel_node = -1
                self.update()
        if self.view_locked:
            # The map is locked (the Map tab's Lock): no panning, turning or
            # zooming; a click still reaches what it is for (an overlay, say).
            self._drag_mode = None
            self._press = self._last = pos
            self._moved = False
            return
        if btn == Qt.LeftButton and (self.box_tool or mods & (Qt.ControlModifier | Qt.MetaModifier)):
            mode = "box"
        elif btn in (Qt.RightButton, Qt.MiddleButton) or mods & Qt.ShiftModifier:
            mode = "pan"
        elif btn == Qt.LeftButton:
            mode = "rotate" if self.can_rotate() else "pan"
        else:
            return
        self._settle_timer.stop()
        self._drag_mode = mode
        self._press = self._last = pos
        self._moved = False
        if mode == "box":
            self.band.setGeometry(QRect(pos, pos))
        else:
            self.setCursor(Qt.ClosedHandCursor)

    def _draw_press(self, pos, btn) -> bool:
        """A press while a drawing tool is on; True when it was used."""
        if self.draw_tool in shp.NODE_KINDS:
            if btn == Qt.RightButton and self._nodes:
                self.finish_polygon()
                return True
            if btn != Qt.LeftButton:
                return False
            if not self._nodes:
                self._draw_ref = self._view_lon()
            self._add_node(pos)
            return True
        if btn != Qt.LeftButton:
            return False
        ll = self._lonlat(pos)
        if ll is None:
            self.drawNote.emit("Start the shape on the map.")
            return True
        self._settle_timer.stop()
        self._draw_ref = self._view_lon()
        lon = shp.unwrap([ll[0]], self._draw_ref)[0]
        self._draw_start = (lon, ll[1])
        self._draw_lon = lon                 # the cursor's longitude, followed continuously
        self._draft = None
        self._drag_mode = "draw"
        self._press = self._last = pos
        self._moved = False
        return True

    def mouseMoveEvent(self, event):
        pos = event.position().toPoint()
        if self._drag_mode == "node":
            if not self._moved and (pos - self._press).manhattanLength() < 2:
                return
            self._moved = True
            ll = self._lonlat(pos)
            shape = self.editing_shape()
            if ll is not None and shape is not None:
                pts = [list(p) for p in shape["points"]]
                old = pts[self._drag_node][0]
                pts[self._drag_node] = [shp.unwrap([ll[0]], old)[0], ll[1]]
                self._edit_points(pts, False)
            self._hover(pos)
            return
        if self._drag_mode is None and self.edit_index >= 0 and not self.draw_tool:
            self.setCursor(Qt.SizeAllCursor if self._node_at(pos) >= 0 else Qt.OpenHandCursor)
        if self._drag_mode == "draw":
            if (pos - self._press).manhattanLength() >= 3:
                self._moved = True
            ll = self._lonlat(pos)
            if ll is not None:
                # Followed step by step, so a shape can go more than halfway round.
                lon = shp.unwrap([ll[0]], getattr(self, "_draw_lon", ll[0]))[0]
                self._draw_lon = lon
                ll = (lon, ll[1])
            if ll is not None and self._moved:
                shift = bool(event.modifiers() & Qt.ShiftModifier)
                self._draft = self._draft_from(self._draw_start, ll, shift,
                                               QRect(self._press, pos))
                self.update()
            self._hover(pos)
            return
        if self.draw_tool in shp.NODE_KINDS and self._drag_mode is None and self._nodes:
            ll = self._lonlat(pos)
            if ll is not None:
                self._rubber = (shp.unwrap([ll[0]], self._nodes[-1][0])[0], ll[1])
                self.update()
        if self._drag_mode is None:
            self._hover(pos)
            return
        if not self._moved and (pos - self._press).manhattanLength() < 3:
            return
        self._moved = True
        if self._drag_mode == "box":
            self.band.setGeometry(QRect(self._press, pos).normalized())
            self.band.show()
            return
        dx = pos.x() - self._last.x()
        dy = pos.y() - self._last.y()
        self._last = pos
        if self._drag_mode == "rotate":
            self._rotate_by(dx, dy)
        else:
            self._pan_by(dx, dy)
        self._edit(False)
        self._hover(pos)

    def mouseReleaseEvent(self, event):
        mode, moved = self._drag_mode, self._moved
        self._drag_mode = None
        if mode == "node":
            self._drag_node = -1
            shape = self.editing_shape()
            if moved and shape is not None:
                self._edit_points(shape["points"], True)
            self.update()
            return
        if mode == "draw":
            draft, self._draft = self._draft, None
            if moved and draft is not None:
                self.set_draw_tool("")
                self.shapeDrawn.emit(draft)
            else:
                self.drawNote.emit("Drag on the map to draw the shape.")
                self.update()
            return
        self.setCursor(Qt.CrossCursor if self.box_tool or self.draw_tool else Qt.OpenHandCursor)
        if mode == "box":
            self.band.hide()
            rect = self.band.geometry()
            if moved and rect.width() > 6 and rect.height() > 6:
                self._zoom_to_rect(rect)
            return
        if moved:
            self._edit(True)

    def _zoom_to_rect(self, rect: QRect):
        crs = self._shown_crs
        if crs is None or not _same_map(self._shown.state, self.state):
            return
        a = self._data(rect.topLeft())
        b = self._data(rect.bottomRight())
        if a is None or b is None:
            return
        zoom, ox, oy = pj.view_from_box(crs, a[0], b[0], a[1], b[1])
        st = self.state
        st["zoom"], st["ox"], st["oy"], st["region"] = zoom, ox, oy, None
        self._edit(True)

    def mouseDoubleClickEvent(self, event):
        pos = event.position().toPoint()
        if self.draw_tool in shp.NODE_KINDS:
            if event.button() == Qt.LeftButton:
                self.finish_polygon()
            return
        if self.draw_tool:
            return
        if event.button() == Qt.LeftButton and self._shown_crs is not None:
            if self.edit_index >= 0:
                if self._node_at(pos) >= 0 or self._insert_node(pos):
                    return
            hit = self.shape_at(pos)
            if hit >= 0:
                if self.shapes()[hit]["kind"] in shp.NODE_KINDS:
                    if hit != self.edit_index:
                        self.start_edit(hit)
                else:
                    self.stop_edit()
                    self.shapeActivated.emit(hit)
                return
            if self.edit_index >= 0:
                self.stop_edit()               # a double-click off the shape ends editing
                return
        crs = self._shown_crs
        if event.button() != Qt.LeftButton or crs is None or not self._inside(pos) \
                or self.view_locked:
            return
        if self._shown.state["projection"] != self.state["projection"]:
            return
        x, y = self._data(pos)
        st, spec = self.state, self._spec()
        fx0, fx1, fy0, fy1 = pj.full_limits(crs)
        if spec.recenter and (spec.lon or spec.lat):
            ll = pj.lonlat_at(crs, x, y)
            if ll is None:
                return
            lon, lat = ll
            if spec.lon:
                st["params"][spec.lon] = round(pj.wrap_lon(lon), 2)
                st["ox"] = 0.0
            if spec.lat:
                p = spec.param(spec.lat)
                st["params"][spec.lat] = round(pj.clamp(lat, p.lo, p.hi), 2)
                st["oy"] = 0.0
            elif st["zoom"] > 1:
                st["oy"] = (y - (fy0 + fy1) / 2) / (fy1 - fy0)
        else:
            st["ox"] = (x - (fx0 + fx1) / 2) / (fx1 - fx0)
            st["oy"] = (y - (fy0 + fy1) / 2) / (fy1 - fy0)
        st["region"] = None
        self._edit(True)

    def wheelEvent(self, event):
        if self.view_locked:
            event.accept()                     # (locked: no zooming)
            return
        delta = event.angleDelta().y()
        if not delta:
            delta = event.pixelDelta().y()
        if not delta:
            return
        self.zoom_by(1.2 ** (delta / 120.0), event.position().toPoint())
        event.accept()

    def leaveEvent(self, event):
        self.hovered.emit("")
        self.hoveredLonLat.emit(None)
        super().leaveEvent(event)

    def _hover(self, pos):
        crs = self._shown_crs
        if crs is None or not self._inside(pos):
            self.hovered.emit("")
            self.hoveredLonLat.emit(None)
            return
        ll = pj.lonlat_at(crs, *self._data(pos))
        self.hovered.emit("" if ll is None else f"{pj.fmt_lat(ll[1])}   {pj.fmt_lon(ll[0])}")
        self.hoveredLonLat.emit(ll)

    # --------------------------------------------------------------- keyboard
    def keyPressEvent(self, event):
        key = event.key()
        if self.edit_index >= 0 and not self.draw_tool:
            if key in (Qt.Key_Escape, Qt.Key_Return, Qt.Key_Enter):
                self.stop_edit()
                return
            if key in (Qt.Key_Backspace, Qt.Key_Delete):
                self._delete_node()
                return
        if self.draw_tool:
            if key == Qt.Key_Escape:
                self.set_draw_tool("")
                return
            if self.draw_tool in shp.NODE_KINDS:
                if key in (Qt.Key_Return, Qt.Key_Enter):
                    self.finish_polygon()
                    return
                if key in (Qt.Key_Backspace, Qt.Key_Delete) and self._nodes:
                    self._nodes.pop()
                    self._rubber = None
                    self.drawNote.emit(f"{len(self._nodes)} left.")
                    self.update()
                    return
        if self.view_locked:
            event.ignore()                     # (locked: the keys don't move it)
            return
        fine = bool(event.modifiers() & Qt.ShiftModifier)
        step_deg = 1.0 if fine else 5.0
        w, _h = self._axes_px()
        spec = self._spec()
        # Convert a step in degrees into the pixels _rotate_by expects.
        px = step_deg * w * self.state["zoom"] / spec.span if self.can_rotate() \
            else (0.02 if fine else 0.08) * w
        moves = {Qt.Key_Left: (px, 0), Qt.Key_Right: (-px, 0),
                 Qt.Key_Up: (0, px), Qt.Key_Down: (0, -px)}
        if key in moves:
            dx, dy = moves[key]
            if self.can_rotate():
                self._rotate_by(dx, dy)
            else:
                self._pan_by(dx, dy)
            self._edit_and_settle()
        elif key in (Qt.Key_Plus, Qt.Key_Equal):
            self.zoom_by(1.25)
        elif key in (Qt.Key_Minus, Qt.Key_Underscore):
            self.zoom_by(0.8)
        elif key in (Qt.Key_0, Qt.Key_Home):
            self.reset_view()
        elif key == Qt.Key_C and not event.modifiers():
            self.recenter()
        elif key == Qt.Key_Escape and self._drag_mode == "box":
            self._drag_mode = None
            self.band.hide()
        else:
            super().keyPressEvent(event)


def cg_json(state: Dict[str, Any]) -> str:
    return json.dumps(state, sort_keys=True, default=float)


# ---------------------------------------------------------------------------
# The canvas with its floating controls
# ---------------------------------------------------------------------------
HINT = ("Drag  rotate    ⇧-drag  pan    Scroll  zoom    "
        "⌘/Ctrl-drag  zoom to box    Double-click  center")
#: The hint while a drawing tool is on.
DRAW_HINTS = {
    "rect": "Drag  draw a rectangle    Right-drag  pan    Esc  cancel",
    "ellipse": "Drag  draw an oval    ⇧  round    Right/middle-drag  pan    Esc  cancel",
    "polygon": ("Click  add a corner    Double-click, Enter or first corner  finish    "
                "⌫  undo corner    Esc  cancel"),
    "line": ("Click  add a point    Double-click or Enter  finish    "
             "⌫  undo point    Esc  cancel"),
}
EDIT_HINT = ("Drag a corner  move it    Double-click an edge  add a corner    "
             "⌫  delete the selected corner    Esc  done")


class MapView(QFrame):
    """The map card: canvas plus zoom buttons and readouts laid over it.

    The overlays are positioned by hand in resizeEvent rather than by a
    layout, so their sizes can never push on the window's layout.
    """

    PAD = 14
    #: Width of each coordinate readout.
    READOUT_W = 200

    saveRequested = Signal()
    #: The tool buttons were shown (True) or hidden (False) by the user.
    toolsToggled = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("card")
        self.setStyleSheet(T.CARD_STYLE)
        self.setMinimumSize(360, 280)
        #: The figure's width : height (None: it fills the card). Set on the
        #: Plot page (Shape); saved figures and movies take the canvas' shape.
        self.aspect: Optional[float] = None

        self.canvas = MapCanvas(self)

        # -- zoom stack, top right ------------------------------------------
        # -- tool row, top right -------------------------------------------
        self.stack = QWidget(self)
        self.stack.setAttribute(Qt.WA_TranslucentBackground)
        col = QHBoxLayout(self.stack)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)

        def map_btn(text, tip, slot, checkable=False):
            b = QPushButton(text)
            b.setFixedSize(38, 38)
            b.setStyleSheet(T.MAP_BUTTON)
            b.setCursor(Qt.PointingHandCursor)
            b.setToolTip(tip)
            b.setCheckable(checkable)
            b.setFocusPolicy(Qt.NoFocus)
            (b.toggled if checkable else b.clicked).connect(slot)
            col.addWidget(b)
            return b

        self.zoom_in_btn = map_btn("+", "Zoom in  (+)", lambda: self.canvas.zoom_by(1.5))
        self.zoom_out_btn = map_btn("\u2212", "Zoom out  (\u2212)",
                                    lambda: self.canvas.zoom_by(1 / 1.5))
        self.box_btn = map_btn("\u2B1A", "Box zoom: drag a rectangle to zoom into it\n"
                               "(or hold \u2318/Ctrl while dragging)",
                               self.canvas.set_box_tool, checkable=True)
        self.center_btn = map_btn("\u25CE", "Recenter: bring the map back to the middle "
                                  "of the plot area, keeping the zoom  (C)",
                                  lambda: self.canvas.recenter())
        self.home_btn = map_btn("\u2302", "Reset zoom and pan  (0)", self.canvas.reset_view)
        self.save_btn = map_btn("\u2913", "Save figure\u2026  (\u2318/Ctrl+Shift+S)",
                                lambda: self.saveRequested.emit())
        # The last button, at the right end, folds the others away toward it
        # and brings them back.
        self.tools_btn = map_btn("\u203A", "Hide map tools", self.toggle_tools)
        self.tools_btn.setFixedSize(24, 38)
        self.tools_btn.setStyleSheet(T.MAP_BUTTON + "QPushButton { font-size: 16px; }")
        self.tools = [self.zoom_in_btn, self.zoom_out_btn, self.box_btn,
                      self.center_btn, self.home_btn, self.save_btn]
        self._tools_shown = True
        self.stack.adjustSize()

        # -- pills ------------------------------------------------------------
        def pill(extra: str = "") -> QLabel:
            lab = QLabel(self)
            lab.setStyleSheet(T.MAP_PILL + extra)
            lab.setAttribute(Qt.WA_TransparentForMouseEvents)
            lab.hide()
            return lab

        self.hint = pill()
        self.hint.setText(HINT)
        # Two readouts side by side at the bottom left: longitudes on
        # -180..180 and on 0..360 (degrees east), each tagged so they cannot
        # be mixed up.
        self.coords = pill(f"QLabel {{ color: {T.TEXT}; }}")
        self.coords.setTextFormat(Qt.RichText)
        self.coords.setAlignment(Qt.AlignCenter)
        self.coords360 = pill(f"QLabel {{ color: {T.TEXT}; }}")
        self.coords360.setTextFormat(Qt.RichText)
        self.coords360.setAlignment(Qt.AlignCenter)
        self.busy = pill(f"QLabel {{ color: {T.ACCENT_LIGHT}; }}")

        self.canvas.hoveredLonLat.connect(self._on_hover)
        self.canvas.busyChanged.connect(self._on_busy)
        self.canvas.drawToolChanged.connect(self._on_draw_tool)
        self.canvas.drawNote.connect(self._on_draw_note)
        self.canvas.editChanged.connect(self._on_edit)

    def _base_hint(self) -> str:
        if self.canvas.draw_tool:
            return DRAW_HINTS[self.canvas.draw_tool]
        return EDIT_HINT if self.canvas.edit_index >= 0 else HINT

    def _on_edit(self, _index: int):
        self.hint.setText(self._base_hint())
        self._place()

    def _on_draw_tool(self, kind: str):
        if kind and self.box_btn.isChecked():
            blocked = self.box_btn.blockSignals(True)
            self.box_btn.setChecked(False)
            self.box_btn.blockSignals(blocked)
        self.hint.setText(self._base_hint())
        self._place()

    def _on_draw_note(self, note: str):
        base = self._base_hint()
        busy = self.canvas.draw_tool or self.canvas.edit_index >= 0
        self.hint.setText(f"{note}    {base}" if note and busy else base)
        self._place()

    def tools_visible(self) -> bool:
        return self._tools_shown

    def set_tools_visible(self, shown: bool):
        """Show or fold away the map buttons; the toggle itself always stays."""
        self._tools_shown = bool(shown)
        for b in self.tools:
            b.setVisible(self._tools_shown)
        if not self._tools_shown and self.box_btn.isChecked():
            self.box_btn.setChecked(False)      # no hidden tool left switched on
        self.tools_btn.setText("\u203A" if self._tools_shown else "\u2039")
        self.tools_btn.setToolTip("Hide map tools" if self._tools_shown else "Show map tools")
        self.stack.adjustSize()
        self._place()

    def toggle_tools(self):
        self.set_tools_visible(not self._tools_shown)
        self.toolsToggled.emit(self._tools_shown)

    @staticmethod
    def _readout(tag: str, lat: str, lon: str) -> str:
        sp = "&nbsp;" * 3
        return (f'<span style="color:{T.FAINT}">{tag}</span>{sp}'
                f'{lat}{sp}{lon}')

    def _on_hover(self, lonlat):
        if lonlat is None:
            self.coords.hide()
            self.coords360.hide()
        else:
            lon, lat = lonlat
            la = pj.fmt_lat(lat)
            self.coords.setText(self._readout("\u00B1180", la, pj.fmt_lon(lon)))
            self.coords360.setText(self._readout("0\u2013360", la, pj.fmt_lon360(lon)))
            self.coords.show()
            self.coords360.show()
        self._place()

    def _on_busy(self, text: str):
        self.busy.setText(text)
        self.busy.setVisible(bool(text))
        self._place()

    def set_aspect(self, ratio: Optional[float]) -> None:
        """The figure's width : height as one number (None: fill the card)."""
        ratio = float(ratio) if ratio else None
        if ratio is not None and not (0.05 <= ratio <= 20.0):
            ratio = None
        if ratio != self.aspect:
            self.aspect = ratio
            self._place()

    def canvas_rect(self) -> Tuple[int, int, int, int]:
        """(x, y, width, height) of the canvas in the card: all of it, or the
        largest rectangle of the set shape, centred (the card shows round it)."""
        w, h = self.width() - 2, self.height() - 2
        if not self.aspect or w < 10 or h < 10:
            return 1, 1, w, h
        if w / h > self.aspect:
            cw, ch = int(round(h * self.aspect)), h
        else:
            cw, ch = w, int(round(w / self.aspect))
        return 1 + (w - cw) // 2, 1 + (h - ch) // 2, max(cw, 10), max(ch, 10)

    def _place(self):
        w, h, pad = self.width(), self.height(), self.PAD
        self.canvas.setGeometry(*self.canvas_rect())
        self.stack.move(w - pad - self.stack.width(), pad)
        self.stack.raise_()
        for lab in (self.hint, self.coords, self.coords360, self.busy):
            lab.adjustSize()
        self.busy.move(pad, pad)
        self.busy.raise_()
        # Both readouts share one fixed width, so they do not jitter as the
        # numbers change, and sit side by side on the bottom-left row.
        cw = max(self.READOUT_W, self.coords.width(), self.coords360.width())
        ch = self.coords.height()
        gap = 6
        self.coords.resize(cw, ch)
        self.coords360.resize(cw, ch)
        y = h - pad - ch
        self.coords.move(pad, y)
        self.coords360.move(pad + cw + gap, y)
        self.coords.raise_()
        self.coords360.raise_()
        # The gesture cheat-sheet sits bottom right. While the readouts are
        # up it stays only if both fit; otherwise it steps aside for them.
        readouts = 2 * cw + gap if self.coords.isVisible() else 0
        fits = readouts + self.hint.width() + 3 * pad < w
        # While drawing, the instructions matter more than the readouts.
        self.hint.setVisible(fits or bool(self.canvas.draw_tool) or self.canvas.edit_index >= 0)
        hy = h - pad - self.hint.height()
        if not fits:
            hy -= ch + gap                     # one row up, clear of the readouts
        self.hint.move(max(pad, w - pad - self.hint.width()), hy)
        self.hint.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place()

    def showEvent(self, event):
        super().showEvent(event)
        self._place()
