"""
controller.py

What the mouse and the keys do to a sketch (no Qt): the canvas (canvas.py)
hands every press, drag and release over in page coordinates, and draws what
this says (the selection, its handles, a rubber band, a connector being
drawn). Kept apart from Qt so all of it can be tested.

Tools: "select"; "shape" (with `place_kind`: a click puts one of the default
size, a drag draws it); "connector" (from a shape or a point to another);
"text" (a click puts a text box and starts editing it).

With "select": a click picks the top item (and its group), Shift adds or
takes away; a drag moves the selection (Alt: a copy of it), or from empty
space draws a rubber band; the handles resize (Shift keeps the proportions),
turn (Shift: in steps of 15°), move a connector's ends (onto another shape
or a free point) or bend it.
"""
from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass, field
from typing import Callable, Dict, List, Optional, Sequence, Tuple

from esdtools.tools.sketch_studio import geometry as G
from esdtools.tools.sketch_studio import model as M

#: Handles' size and the pick tolerance, in screen pixels.
HANDLE_PX = 9.0
PICK_PX = 6.0
#: How far above the box the turning handle is (screen pixels).
ROTATE_PX = 26.0
#: A drag shorter than this (screen pixels) is a click.
CLICK_PX = 4.0
#: The size of a shape placed with a click.
DEFAULT_SIZE = {"ellipse": (130, 90), "star": (110, 105), "circular_arrow": (120, 120),
                "diamond": (140, 100), "triangle": (120, 100), "cloud": (170, 110),
                "cylinder": (110, 120), "callout": (170, 100), "chevron": (120, 70),
                "arrow": (160, 70), "notched_arrow": (160, 70), "double_arrow": (170, 70),
                "curved_arrow": (160, 100), "u_arrow": (130, 130), "text": (220, 40),
                "octagon": (110, 110), "hexagon": (140, 100)}
#: One-click looks (fill, line, text colour), in the project's colours.
PRESETS = (
    ("Blue", "#E6EEFD", "#2563EB", "#1B2638"),
    ("Accent", "#2563EB", "#1D55D6", "#FFFFFF"),
    ("Navy", "#1A2846", "#101A30", "#FFFFFF"),
    ("Teal", "#E3F5F3", "#0F8A80", "#0B3B37"),
    ("Green", "#E7F6EC", "#2E9D5B", "#14432A"),
    ("Amber", "#FDF3E1", "#C47F17", "#4D3205"),
    ("Red", "#FDECEC", "#D64545", "#5A1414"),
    ("Purple", "#F0EBFD", "#7C4DDB", "#2E1A5E"),
    ("Gray", "#F1F4F8", "#66768F", "#1B2638"),
    ("Outline", "#FFFFFF", "#1B2638", "#1B2638"),
)


def simplify(pts: List[Tuple[float, float]], tol: float) -> List[Tuple[float, float]]:
    """Fewer points along the same line, none further than `tol` from it
    (Douglas, D. H. and T. K. Peucker, 1973, Cartographica 10, 112–122)."""
    if len(pts) < 3:
        return list(pts)
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        best, idx = 0.0, -1
        for i in range(a + 1, b):
            d = G.dist_to_segment(pts[i], pts[a], pts[b])
            if d > best:
                best, idx = d, i
        if idx >= 0 and best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep, strict=True) if k]


def snap_value(v: float, step: float) -> float:
    return round(v / step) * step if step > 0 else v


@dataclass
class Drag:
    kind: str                         # move | resize | rotate | rubber | create | connect | end | bend
    x0: float
    y0: float
    handle: str = ""
    item: str = ""
    start: Dict[str, object] = field(default_factory=dict)
    moved: bool = False


class Controller:
    def __init__(self, doc: Optional[M.Sketch] = None):
        self.doc = doc or M.Sketch()
        self.tool = "select"
        self.place_kind = "rounded"
        self.sticky = False
        self.selection: List[str] = []
        self.scale = 1.0
        self.style = M.Style()
        self.text_style = M.TextStyle()
        self.line_style = M.Style(fill="#2563EB", stroke="#2563EB", stroke_width=2.0)
        self.routing = "elbow"
        self.end_head = "arrow"
        self.start_head = "none"
        self.drag: Optional[Drag] = None
        self.hover: str = ""
        self.hover_anchor: str = ""
        self.rubber: Optional[Tuple[float, float, float, float]] = None
        self.preview: Optional[Tuple[M.End, Tuple[float, float]]] = None
        #: Being drawn: a line (x0, y0, x1, y1), a freeform stroke (points),
        #: a shape's box (kind, x0, y0, x1, y1).
        self.line_preview: Optional[Tuple[float, float, float, float]] = None
        self.stroke: List[Tuple[float, float]] = []
        self.ghost: Optional[Tuple[str, float, float, float, float]] = None
        #: The Line tool's arrowheads (none: a plain line).
        self.line_start_head = "none"
        self.line_end_head = "none"
        self.clipboard: List[dict] = []
        #: Called when the drawing changed (repaint) and when the selection
        #: changed (the inspector); `edit(item_id)` starts editing a text.
        self.changed: Callable[[], None] = lambda: None
        self.selection_changed: Callable[[], None] = lambda: None
        self.edit: Callable[[str], None] = lambda item_id: None
        self.message: Callable[[str], None] = lambda text: None

    # ======================================================================
    # Basics
    # ======================================================================
    def set_doc(self, doc: M.Sketch):
        self.doc = doc
        self.selection = []
        self.drag = None
        self.rubber = None
        self.preview = None
        self.selection_changed()
        self.changed()

    def set_tool(self, tool: str, kind: str = "", sticky: bool = False):
        was, self.tool = self.tool, tool
        if kind:
            self.place_kind = kind
        self.sticky = sticky
        self.drag = None
        self.preview = None
        self.changed()
        if "line" in (was, tool) and was != tool:
            self.selection_changed()        # the inspector shows the next lines' heads

    def tol(self, px: float = PICK_PX) -> float:
        return px / max(self.scale, 1e-6)

    def snap(self, v: float) -> float:
        p = self.doc.page
        return snap_value(v, p.grid) if p.snap and p.grid > 0 else v

    def selected(self) -> List[M.Item]:
        return [i for i in (self.doc.get(k) for k in self.selection) if i is not None]

    def select(self, ids: Sequence[str], add: bool = False):
        ids = self.doc.group_of(ids)
        if add:
            new = list(self.selection)
            for k in ids:
                if k in new:
                    new.remove(k)
                else:
                    new.append(k)
            self.selection = new
        else:
            self.selection = list(ids)
        self.selection_changed()
        self.changed()

    def select_all(self):
        self.select([i.id for i in self.doc.items])

    def clear_selection(self):
        if self.selection:
            self.selection = []
            self.selection_changed()
            self.changed()

    # ======================================================================
    # Picking
    # ======================================================================
    def item_at(self, x: float, y: float, shapes_only: bool = False,
                skip: Sequence[str] = ()) -> Optional[M.Item]:
        tol = self.tol()
        for item in reversed(self.doc.items):
            if item.id in skip:
                continue
            if item.is_connector:
                if not shapes_only and G.connector_hit(self.doc, item, (x, y), tol):
                    return item
            elif G.shape_hit(item, (x, y), tol):
                return item
        return None

    def anchor_near(self, shape: M.Shape, x: float, y: float) -> str:
        """A named anchor of `shape` close to (x, y) ("" for none: auto)."""
        best, best_d = "", self.tol(12)
        for name in ("n", "e", "s", "w"):
            (ax, ay), _d = G.anchor_point(shape, name)
            d = math.hypot(ax - x, ay - y)
            if d < best_d:
                best, best_d = name, d
        return best

    def handles(self) -> List[Tuple[str, float, float]]:
        """The selection's handles: (name, x, y) on the page."""
        items = self.selected()
        if len(items) != 1 or items[0].locked:
            return []
        it = items[0]
        if it.is_connector:
            pts = G.route(self.doc, it)
            mid, _d = G.point_along(pts, 0.5)
            return [("a",) + tuple(pts[0]), ("b",) + tuple(pts[-1]), ("mid",) + tuple(mid)]
        tf = G.Transform(it.x, it.y, it.w, it.h, it.rotation)      # no flips: the box itself
        out = []
        for name, (u, v) in (("nw", (0, 0)), ("n", (0.5, 0)), ("ne", (1, 0)), ("e", (1, 0.5)),
                             ("se", (1, 1)), ("s", (0.5, 1)), ("sw", (0, 1)), ("w", (0, 0.5))):
            out.append((name,) + tuple(tf(u * it.w, v * it.h)))
        out.append(("rotate",) + tuple(tf(it.w / 2, -self.tol(ROTATE_PX))))
        return out

    def handle_at(self, x: float, y: float) -> str:
        r = self.tol(HANDLE_PX)
        for name, hx, hy in self.handles():
            if abs(hx - x) <= r and abs(hy - y) <= r:
                return name
        return ""

    def context_at(self, x: float, y: float):
        """A right-click at (x, y): the item there is selected (unless it is
        already, with others: then they all stay selected); empty space clears
        the selection. Returns the item, or None."""
        hit = self.item_at(x, y)
        if hit is None:
            if self.selection:
                self.clear_selection()
        elif hit.id not in self.selection:
            self.select([hit.id])
        return hit

    def selection_bounds(self):
        return G.union_bounds(G.item_bounds(self.doc, i) for i in self.selected())

    # ======================================================================
    # The mouse
    # ======================================================================
    def press(self, x: float, y: float, shift: bool = False, alt: bool = False):
        if self.tool == "line":
            self.drag = Drag("line", self.snap(x), self.snap(y))
            self.line_preview = (self.drag.x0, self.drag.y0, self.drag.x0, self.drag.y0)
            return
        if self.tool == "freeform":
            self.drag = Drag("stroke", x, y)
            self.stroke = [(x, y)]
            return
        if self.tool == "shape":
            self.drag = Drag("create", self.snap(x), self.snap(y))
            return
        if self.tool == "text":
            self.drag = Drag("create", self.snap(x), self.snap(y))
            return
        if self.tool == "connector":
            self.drag = Drag("connect", x, y)
            self.preview = (self._end_at(x, y), (x, y))
            self.changed()
            return
        handle = self.handle_at(x, y)
        if handle:
            it = self.selected()[0]
            if it.is_connector:
                kind = "bend" if handle == "mid" else "end"
                self.drag = Drag(kind, x, y, handle, it.id, {"json": it.to_json()})
            else:
                kind = "rotate" if handle == "rotate" else "resize"
                self.drag = Drag(kind, x, y, handle, it.id, {"json": it.to_json()})
            self.doc.checkpoint()
            return
        hit = self.item_at(x, y)
        if hit is None:
            if not shift:
                self.clear_selection()
            self.drag = Drag("rubber", x, y)
            self.rubber = (x, y, x, y)
            return
        if shift:
            self.select([hit.id], add=True)
        elif hit.id not in self.selection:
            self.select([hit.id])
        if any(i.locked for i in self.selected()):
            self.drag = None
            return
        self.drag = Drag("move", x, y, start={"alt": alt, "items": self._positions()})
        self.doc.checkpoint()

    def move(self, x: float, y: float, shift: bool = False):
        d = self.drag
        if d is None:
            self.hover_move(x, y)
            return
        if math.hypot(x - d.x0, y - d.y0) >= self.tol(CLICK_PX):
            d.moved = True
        if d.kind == "move" and d.moved:
            self._drag_move(x, y, shift)
        elif d.kind == "resize":
            self._drag_resize(x, y, shift)
        elif d.kind == "rotate":
            self._drag_rotate(x, y, shift)
        elif d.kind == "rubber":
            self.rubber = (d.x0, d.y0, x, y)
        elif d.kind == "create":
            kind = "text" if self.tool == "text" else self.place_kind
            self.ghost = (kind, d.x0, d.y0, self.snap(x), self.snap(y))
        elif d.kind == "line":
            self.line_preview = (d.x0, d.y0) + self._line_end(d, x, y, shift)
        elif d.kind == "stroke":
            lx, ly = self.stroke[-1]
            if math.hypot(x - lx, y - ly) >= self.tol(1.5):
                self.stroke.append((x, y))
        elif d.kind == "connect":
            self.preview = (self.preview[0], (x, y))
            self.hover_move(x, y, shapes_only=True)
        elif d.kind == "end":
            self._drag_end(x, y)
        elif d.kind == "bend":
            self._drag_bend(x, y)
        self.changed()

    def release(self, x: float, y: float, shift: bool = False):
        d, self.drag = self.drag, None
        if d is None:
            return
        if d.kind == "create":
            self._create(d, x, y, shift)
        elif d.kind == "line":
            self._make_line(d, x, y, shift)
        elif d.kind == "stroke":
            self.stroke.append((x, y))
            self._make_freeform(shift)
        elif d.kind == "connect":
            self._connect(d, x, y)
        elif d.kind == "rubber":
            self._rubber_select(shift)
        elif d.kind in ("move", "resize", "rotate", "end", "bend") and not d.moved:
            self.doc.drop_checkpoint()
        self.rubber = None
        self.preview = None
        self.line_preview = None
        self.stroke = []
        self.ghost = None
        self.hover = self.hover_anchor = ""
        self.changed()
        self.selection_changed()

    def double_click(self, x: float, y: float):
        hit = self.item_at(x, y)
        if hit is not None and not hit.locked:
            self.select([hit.id])
            self.edit(hit.id)
        elif hit is None and self.tool == "select":
            # A double click on empty space: a text box there.
            self.doc.checkpoint()
            s = self.doc.add_shape("text", self.snap(x) - 110, self.snap(y) - 20, 220, 40,
                                   text="", text_style=self.text_style)
            self.select([s.id])
            self.edit(s.id)

    def hover_move(self, x: float, y: float, shapes_only: bool = False):
        hit = self.item_at(x, y, shapes_only=shapes_only or self.tool == "connector")
        hover = hit.id if hit is not None else ""
        anchor = self.anchor_near(hit, x, y) if hit is not None and not hit.is_connector \
            and self.tool == "connector" else ""
        if (hover, anchor) != (self.hover, self.hover_anchor):
            self.hover, self.hover_anchor = hover, anchor
            self.changed()

    def cursor(self, x: float, y: float) -> str:
        """What the pointer should look like over (x, y)."""
        if self.tool in ("shape", "text", "connector", "line", "freeform"):
            return "cross"
        h = self.handle_at(x, y)
        if h == "rotate":
            return "rotate"
        if h in ("n", "s"):
            return "size_v"
        if h in ("e", "w"):
            return "size_h"
        if h in ("nw", "se"):
            return "size_fd"
        if h in ("ne", "sw"):
            return "size_bd"
        if h:
            return "move"
        return "move" if self.item_at(x, y) is not None else "arrow"

    # -- drags ------------------------------------------------------------------------
    def _positions(self) -> Dict[str, dict]:
        out = {}
        for it in self.selected():
            if it.is_connector:
                out[it.id] = {"a": (it.a.x, it.a.y), "b": (it.b.x, it.b.y)}
            else:
                out[it.id] = {"x": it.x, "y": it.y}
        return out

    def _drag_move(self, x, y, shift):
        d = self.drag
        if d.start.get("alt") and not d.start.get("copied"):
            # Alt-drag: leave the originals, move copies.
            new_ids = self._duplicate(self.selection, offset=0.0)
            self.selection = new_ids
            d.start["items"] = self._positions()
            d.start["copied"] = True
            self.selection_changed()
        dx, dy = x - d.x0, y - d.y0
        if shift:                              # along one axis
            if abs(dx) > abs(dy):
                dy = 0.0
            else:
                dx = 0.0
        start = d.start["items"]
        # Snap the first shape's corner to the grid; the rest keep their places to it.
        first = next((self.doc.get(k) for k in start if "x" in start[k]), None)
        if first is not None and self.doc.page.snap and first.rotation % 90 == 0:
            sx, sy = start[first.id]["x"], start[first.id]["y"]
            dx = self.snap(sx + dx) - sx
            dy = self.snap(sy + dy) - sy
        for k, pos in start.items():
            it = self.doc.get(k)
            if it is None:
                continue
            if it.is_connector:
                if not it.a.item:
                    it.a.x, it.a.y = pos["a"][0] + dx, pos["a"][1] + dy
                if not it.b.item:
                    it.b.x, it.b.y = pos["b"][0] + dx, pos["b"][1] + dy
            else:
                it.x, it.y = pos["x"] + dx, pos["y"] + dy

    def _drag_resize(self, x, y, shift):
        d = self.drag
        it = self.doc.get(d.item)
        s0 = M.Shape.from_json(d.start["json"])
        hu = {"nw": 0, "w": 0, "sw": 0, "n": 0.5, "s": 0.5, "ne": 1, "e": 1, "se": 1}[d.handle]
        hv = {"nw": 0, "n": 0, "ne": 0, "w": 0.5, "e": 0.5, "sw": 1, "s": 1, "se": 1}[d.handle]
        a = math.radians(s0.rotation)
        ex, ey = (math.cos(a), math.sin(a)), (-math.sin(a), math.cos(a))
        if s0.rotation % 360 == 0:
            x, y = self.snap(x), self.snap(y)
        ou, ov = 1 - hu, 1 - hv
        cx0, cy0 = s0.center
        ox = cx0 + (ou - 0.5) * s0.w * ex[0] + (ov - 0.5) * s0.h * ey[0]
        oy = cy0 + (ou - 0.5) * s0.w * ex[1] + (ov - 0.5) * s0.h * ey[1]
        du = (x - ox) * ex[0] + (y - oy) * ex[1]
        dv = (x - ox) * ey[0] + (y - oy) * ey[1]
        minimum = 6.0
        w = s0.w if hu == 0.5 else max(minimum, du if hu == 1 else -du)
        h = s0.h if hv == 0.5 else max(minimum, dv if hv == 1 else -dv)
        if shift and s0.w > 0 and s0.h > 0:
            k = max(w / s0.w if hu != 0.5 else 0, h / s0.h if hv != 0.5 else 0)
            w, h = s0.w * k, s0.h * k
        cx = ox - (ou - 0.5) * w * ex[0] - (ov - 0.5) * h * ey[0]
        cy = oy - (ou - 0.5) * w * ex[1] - (ov - 0.5) * h * ey[1]
        it.w, it.h = w, h
        it.x, it.y = cx - w / 2, cy - h / 2

    def _drag_rotate(self, x, y, shift):
        it = self.doc.get(self.drag.item)
        cx, cy = it.center
        ang = math.degrees(math.atan2(y - cy, x - cx)) + 90.0
        step = 15.0 if shift else 1.0
        it.rotation = round(ang / step) * step % 360

    def _end_at(self, x, y, skip: Sequence[str] = ()) -> M.End:
        shape = self.item_at(x, y, shapes_only=True, skip=skip)
        if shape is not None and not shape.is_connector:
            return M.End(shape.id, self.anchor_near(shape, x, y) or "auto")
        return M.End("", "auto", self.snap(x), self.snap(y))

    def _drag_end(self, x, y):
        c = self.doc.get(self.drag.item)
        end = self._end_at(x, y, skip=[c.id])
        setattr(c, self.drag.handle, end)
        self.hover_move(x, y, shapes_only=True)

    def _drag_bend(self, x, y):
        c = self.doc.get(self.drag.item)
        c.bend = 0.0
        pts = G.route(self.doc, c)
        p0, p1 = pts[0], pts[-1]
        if c.routing == "elbow":
            horizontal_mid = len(pts) >= 4 and abs(pts[1][1] - pts[2][1]) > abs(pts[1][0] - pts[2][0])
            # The middle leg moves across itself.
            if horizontal_mid:
                c.bend = x - (p0[0] + p1[0]) / 2
            else:
                c.bend = y - (p0[1] + p1[1]) / 2
            return
        nx, ny = G._unit(-(p1[1] - p0[1]), p1[0] - p0[0])
        mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
        c.bend = (x - mx) * nx + (y - my) * ny

    def _create(self, d: Drag, x, y, shift):
        kind = "text" if self.tool == "text" else self.place_kind
        x1, y1 = self.snap(x), self.snap(y)
        w, h = abs(x1 - d.x0), abs(y1 - d.y0)
        self.doc.checkpoint()
        if w < self.tol(CLICK_PX * 2) and h < self.tol(CLICK_PX * 2):
            w, h = DEFAULT_SIZE.get(kind, (150, 80))
            x0, y0 = self.snap(d.x0 - w / 2), self.snap(d.y0 - h / 2)
        else:
            if shift:
                w = h = max(w, h)
            x0 = d.x0 if x1 >= d.x0 else d.x0 - w
            y0 = d.y0 if y1 >= d.y0 else d.y0 - h
        s = self.doc.add_shape(kind, x0, y0, w, h, style=self.style,
                               text_style=self.text_style)
        if kind in M.PARAMS:
            s.params = dict(M.PARAMS[kind])
        self.select([s.id])
        if not self.sticky:
            self.tool = "select"
        if kind == "text":
            self.edit(s.id)

    def _line_end(self, d: Drag, x, y, shift) -> Tuple[float, float]:
        """Where a line being drawn ends: on the grid; Shift: at a multiple of 15°."""
        if shift:
            dx, dy = x - d.x0, y - d.y0
            r = math.hypot(dx, dy)
            a = round(math.atan2(dy, dx) / math.radians(15)) * math.radians(15)
            return d.x0 + r * math.cos(a), d.y0 + r * math.sin(a)
        return self.snap(x), self.snap(y)

    def _make_line(self, d: Drag, x, y, shift):
        x1, y1 = self._line_end(d, x, y, shift)
        if math.hypot(x1 - d.x0, y1 - d.y0) < self.tol(CLICK_PX * 2):
            return
        self.doc.checkpoint()
        c = self.doc.add_connector(M.End("", "auto", d.x0, d.y0), M.End("", "auto", x1, y1),
                                   "straight", self.line_style)
        c.start_head, c.end_head = self.line_start_head, self.line_end_head
        self.select([c.id])
        if not self.sticky:
            self.tool = "select"

    def _make_freeform(self, straight: bool = False):
        """The stroke drawn as a shape: thinned (Douglas–Peucker), smooth unless
        Shift was held at the end, closed when it ends where it began."""
        pts = self.stroke
        if len(pts) < 2 or G.length(pts) < self.tol(CLICK_PX * 2):
            return
        closed = len(pts) >= 4 and math.hypot(pts[-1][0] - pts[0][0],
                                              pts[-1][1] - pts[0][1]) <= self.tol(14) \
            and G.length(pts) > self.tol(60)
        if closed:
            pts = pts[:-1]
        pts = simplify(pts, self.tol(1.2))
        if len(pts) < 2 or (closed and len(pts) < 3):
            return
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        x0, y0 = min(xs), min(ys)
        w, h = max(max(xs) - x0, 1.0), max(max(ys) - y0, 1.0)
        self.doc.checkpoint()
        style = M.Style(**vars(self.style))
        if not closed:
            style.fill = "none"
        s = self.doc.add_shape("freeform", x0, y0, w, h, style=style,
                               text_style=self.text_style)
        s.paths = [[[(px - x0) / w, (py - y0) / h] for px, py in pts]]
        s.closed, s.smooth = closed, not straight
        self.select([s.id])
        if not self.sticky:
            self.tool = "select"

    # -- combining shapes ------------------------------------------------------------
    def combinable(self) -> List[M.Shape]:
        """The selected shapes that can be combined (not text, lines or locked
        ones), in the order they are drawn."""
        ids = set(self.selection)
        return [i for i in self.doc.items if i.id in ids and not i.is_connector
                and i.kind != "text" and not i.locked
                and any(c for _p, c in G.shape_rings(i))]

    def combine(self, op: str = "union") -> bool:
        """Merge (union), intersect, subtract (the others from the one at the
        back) or exclude (where an odd number overlap) the selected shapes:
        one shape, outlined where the result's edge is, with the look of the
        first one selected (subtract: the one at the back)."""
        from esdtools.tools.sketch_studio import boolean as B
        shapes = self.combinable()
        if len(shapes) < 2:
            self.message("Select two shapes or more to combine them.")
            return False
        # Curves as fine straight pieces: within 0.05 of the true outline.
        regions = [[pts for pts, closed in G.shape_rings(s, tol=0.05) if closed]
                   for s in shapes]
        rings = B.combine(regions, op)
        if not rings:
            self.message({"intersect": "Nothing left: the shapes don't overlap.",
                          "subtract": "Nothing left: the others cover it all."}
                         .get(op, "Nothing left."))
            return False
        first = shapes[0] if op == "subtract" else next(
            (self.doc.get(k) for k in self.selection if self.doc.get(k) in shapes), shapes[0])
        xs = [p[0] for r in rings for p in r]
        ys = [p[1] for r in rings for p in r]
        x0, y0 = min(xs), min(ys)
        w, h = max(max(xs) - x0, 1.0), max(max(ys) - y0, 1.0)
        self.doc.checkpoint()
        new = M.Shape(self.doc.new_id("s"), "custom", x0, y0, w, h)
        new.style = M.Style(**vars(first.style))
        new.text_style = M.TextStyle(**vars(first.text_style))
        new.text = next((s.text for s in [first] + shapes if s.text), "")
        new.paths = [[[(px - x0) / w, (py - y0) / h] for px, py in r] for r in rings]
        new.closed, new.smooth = True, False
        old = {s.id for s in shapes}
        at = min(k for k, i in enumerate(self.doc.items) if i.id in old)
        for c in self.doc.connectors():
            for end in (c.a, c.b):
                if end.item in old:
                    end.item, end.anchor = new.id, "auto"
        self.doc.items = [i for i in self.doc.items if i.id not in old]
        self.doc.items.insert(min(at, len(self.doc.items)), new)
        self.select([new.id])
        names = {"union": "Merged", "intersect": "Intersected", "subtract": "Subtracted",
                 "xor": "Combined"}
        self.message(f"{names.get(op, 'Combined')} {len(shapes)} shapes into one.")
        return True

    def _connect(self, d: Drag, x, y):
        a = self.preview[0] if self.preview else self._end_at(d.x0, d.y0)
        b = self._end_at(x, y)
        if a.item and b.item == a.item and not d.moved:
            return
        if not a.item and not b.item and math.hypot(x - d.x0, y - d.y0) < self.tol(CLICK_PX * 2):
            return
        if a.item and a.item == b.item:
            return
        self.doc.checkpoint()
        c = self.doc.add_connector(a, b, self.routing, self.line_style)
        c.end_head, c.start_head = self.end_head, self.start_head
        self.select([c.id])
        if not self.sticky:
            self.tool = "select"

    def _rubber_select(self, add: bool):
        if self.rubber is None:
            return
        x0, y0, x1, y1 = self.rubber
        rx0, rx1 = sorted((x0, x1))
        ry0, ry1 = sorted((y0, y1))
        if rx1 - rx0 < self.tol(CLICK_PX) and ry1 - ry0 < self.tol(CLICK_PX):
            return
        ids = []
        for it in self.doc.items:
            bx0, by0, bx1, by1 = G.item_bounds(self.doc, it)
            if bx0 >= rx0 and by0 >= ry0 and bx1 <= rx1 and by1 <= ry1:
                ids.append(it.id)
        self.select(ids, add=add)

    # ======================================================================
    # Commands (menus, keys, the inspector)
    # ======================================================================
    def delete(self):
        if not self.selection:
            return
        self.doc.checkpoint()
        self.doc.remove(self.selection)
        self.selection = []
        self.selection_changed()
        self.changed()

    def _duplicate(self, ids: Sequence[str], offset: float = 20.0) -> List[str]:
        items = [copy.deepcopy(self.doc.get(k)) for k in ids if self.doc.get(k) is not None]
        return self._paste_items([i.to_json() for i in items], offset)

    def _paste_items(self, data: List[dict], offset: float) -> List[str]:
        mapping: Dict[str, str] = {}
        groups: Dict[str, str] = {}
        new_items = []
        for d in data:
            it = M.item_from_json(json.loads(json.dumps(d)))
            old = it.id
            it.id = self.doc.new_id("c" if it.is_connector else "s")
            mapping[old] = it.id
            if it.group:
                groups.setdefault(it.group, self.doc.new_id("g"))
                it.group = groups[it.group]
            new_items.append(it)
            self.doc.items.append(it)
        for it in new_items:
            if it.is_connector:
                for end in (it.a, it.b):
                    if end.item in mapping:
                        end.item = mapping[end.item]
                    elif end.item:
                        # The shape it was on wasn't copied: a free end where it was.
                        shape = self.doc.get(end.item)
                        if shape is not None:
                            end.x, end.y = G.anchor_point(shape, end.anchor)[0] \
                                if end.anchor in G.ANCHORS else shape.center
                        end.item = ""
                    if not end.item:
                        end.x += offset
                        end.y += offset
            else:
                it.x += offset
                it.y += offset
        return [i.id for i in new_items]

    def duplicate(self):
        if not self.selection:
            return
        self.doc.checkpoint()
        ids = self._duplicate(self.selection)
        self.select(ids)

    def copy(self) -> str:
        """Copy the selection; the JSON (for the system clipboard) is returned."""
        self.clipboard = [i.to_json() for i in self.selected()]
        return json.dumps({"sketch_items": self.clipboard})

    def cut(self) -> str:
        text = self.copy()
        self.delete()
        return text

    def paste(self, text: str = "") -> bool:
        data = self.clipboard
        if text:
            try:
                got = json.loads(text)
                if isinstance(got, dict) and isinstance(got.get("sketch_items"), list):
                    data = got["sketch_items"]
            except (TypeError, ValueError):
                pass
        if not data:
            return False
        self.doc.checkpoint()
        ids = self._paste_items(data, 20.0)
        self.clipboard = [self.doc.get(k).to_json() for k in ids]   # the next paste steps on
        self.select(ids)
        return True

    def nudge(self, dx: float, dy: float):
        if not self.selection:
            return
        self.doc.checkpoint()
        for it in self.selected():
            if it.locked:
                continue
            if it.is_connector:
                for end in (it.a, it.b):
                    if not end.item:
                        end.x += dx
                        end.y += dy
            else:
                it.x += dx
                it.y += dy
        self.changed()

    def group(self):
        if len(self.selection) < 2:
            return
        self.doc.checkpoint()
        gid = self.doc.new_id("g")
        for it in self.selected():
            it.group = gid
        self.message("Grouped: they select and move together (Ungroup to split them).")
        self.changed()

    def ungroup(self):
        if not any(i.group for i in self.selected()):
            return
        self.doc.checkpoint()
        for it in self.selected():
            it.group = ""
        self.changed()

    def reorder(self, how: str):
        if not self.selection:
            return
        self.doc.checkpoint()
        self.doc.reorder(self.selection, how)
        self.changed()

    def lock(self, on: bool):
        if not self.selection:
            return
        self.doc.checkpoint()
        for it in self.selected():
            it.locked = on
        self.selection_changed()
        self.changed()

    def _shapes(self) -> List[M.Shape]:
        return [i for i in self.selected() if not i.is_connector and not i.locked]

    def align(self, how: str):
        """left | center | right | top | middle | bottom: to the selection's
        box (to the page when one shape is selected)."""
        shapes = self._shapes()
        if not shapes:
            return
        self.doc.checkpoint()
        boxes = {s.id: G.shape_bounds(s) for s in shapes}
        if len(shapes) == 1:
            ref = (0.0, 0.0, self.doc.page.w, self.doc.page.h)
        else:
            ref = G.union_bounds(boxes.values())
        for s in shapes:
            x0, y0, x1, y1 = boxes[s.id]
            if how == "left":
                s.x += ref[0] - x0
            elif how == "center":
                s.x += (ref[0] + ref[2]) / 2 - (x0 + x1) / 2
            elif how == "right":
                s.x += ref[2] - x1
            elif how == "top":
                s.y += ref[1] - y0
            elif how == "middle":
                s.y += (ref[1] + ref[3]) / 2 - (y0 + y1) / 2
            elif how == "bottom":
                s.y += ref[3] - y1
        self.changed()

    def distribute(self, axis: str):
        """Even gaps between three or more shapes, across (h) or down (v)."""
        shapes = self._shapes()
        if len(shapes) < 3:
            self.message("Distribute needs three shapes or more.")
            return
        self.doc.checkpoint()
        i0, i1 = (0, 2) if axis == "h" else (1, 3)
        boxes = {s.id: G.shape_bounds(s) for s in shapes}
        order = sorted(shapes, key=lambda s: boxes[s.id][i0])
        first, last = boxes[order[0].id], boxes[order[-1].id]
        span = last[i1] - first[i0]
        sizes = sum(boxes[s.id][i1] - boxes[s.id][i0] for s in order)
        gap = (span - sizes) / (len(order) - 1)
        pos = first[i0]
        for s in order:
            b = boxes[s.id]
            shift = pos - b[i0]
            if axis == "h":
                s.x += shift
            else:
                s.y += shift
            pos += b[i1] - b[i0] + gap
        self.changed()

    def same_size(self, what: str = "both"):
        shapes = self._shapes()
        if len(shapes) < 2:
            return
        self.doc.checkpoint()
        ref = shapes[0]
        for s in shapes[1:]:
            cx, cy = s.center
            if what in ("w", "both"):
                s.w = ref.w
            if what in ("h", "both"):
                s.h = ref.h
            s.x, s.y = cx - s.w / 2, cy - s.h / 2
        self.changed()

    def flip(self, axis: str):
        shapes = self._shapes()
        if not shapes:
            return
        self.doc.checkpoint()
        for s in shapes:
            if axis == "h":
                s.flip_x = not s.flip_x
            else:
                s.flip_y = not s.flip_y
        self.changed()

    def rotate_by(self, degrees: float):
        shapes = self._shapes()
        if not shapes:
            return
        self.doc.checkpoint()
        for s in shapes:
            s.rotation = (s.rotation + degrees) % 360
        self.changed()

    # -- the inspector -------------------------------------------------------------
    def set_style(self, checkpoint: bool = True, **kw):
        """Style changes for the selection (or, with nothing selected, the
        look of the next shapes and lines). `checkpoint` False: a slider
        still moving (its first step made the undo point)."""
        items = self.selected()
        if not items:
            for k, v in kw.items():
                if hasattr(self.style, k):
                    setattr(self.style, k, v)
                if k in ("stroke", "stroke_width", "dash"):
                    setattr(self.line_style, k, v)
                    if k == "stroke":
                        self.line_style.fill = v
            return
        if checkpoint:
            self.doc.checkpoint()
        for it in items:
            for k, v in kw.items():
                if hasattr(it.style, k):
                    setattr(it.style, k, v)
                if it.is_connector and k == "stroke":
                    it.style.fill = v
        self.changed()

    def set_text_style(self, checkpoint: bool = True, **kw):
        items = self.selected()
        targets = [i.text_style for i in items] or [self.text_style]
        if items and checkpoint:
            self.doc.checkpoint()
        for ts in targets:
            for k, v in kw.items():
                if hasattr(ts, k):
                    setattr(ts, k, v)
        self.changed()

    def apply_preset(self, name: str):
        preset = next((p for p in PRESETS if p[0] == name), None)
        if preset is None:
            return
        _n, fill, stroke, text = preset
        items = self.selected()
        if not items:
            self.style.fill, self.style.stroke = fill, stroke
            self.text_style.color = text
            self.line_style.stroke = self.line_style.fill = stroke
            return
        self.doc.checkpoint()
        for it in items:
            if it.is_connector:
                it.style.stroke = it.style.fill = stroke
            elif it.kind != "text":
                it.style.fill, it.style.stroke = fill, stroke
                it.text_style.color = text
            else:                              # free text: dark enough to read on the page
                it.text_style.color = stroke if text == "#FFFFFF" else text
        self.changed()

    def set_connector(self, checkpoint: bool = True, **kw):
        """routing, start_head, end_head, head_size, tapered, bend (the
        selected connectors, or the next ones)."""
        cons = [i for i in self.selected() if i.is_connector]
        if not cons:
            if self.tool == "line":                 # the next lines' arrowheads
                for k in ("start_head", "end_head"):
                    if k in kw:
                        setattr(self, "line_" + k, kw[k])
                return
            for k in ("routing", "start_head", "end_head"):
                if k in kw:
                    setattr(self, k, kw[k])
            return
        if checkpoint:
            self.doc.checkpoint()
        for c in cons:
            for k, v in kw.items():
                if hasattr(c, k):
                    setattr(c, k, v)
            if "routing" in kw:
                c.bend = 0.0
        self.changed()

    def set_drawn(self, checkpoint: bool = True, **kw):
        """smooth, closed: of the selected freeform shapes. Closing one fills
        it (with the next shapes' fill, if it had none)."""
        shapes = [s for s in self._shapes() if s.kind == "freeform"]
        if not shapes:
            return
        if checkpoint:
            self.doc.checkpoint()
        for s in shapes:
            if "smooth" in kw:
                s.smooth = bool(kw["smooth"])
            if "closed" in kw:
                s.closed = bool(kw["closed"])
                if s.closed and s.style.fill in ("none", ""):
                    s.style.fill = self.style.fill if self.style.fill not in ("none", "") \
                        else M.Style().fill
        self.changed()

    def set_param(self, name: str, value: float, checkpoint: bool = True):
        shapes = self._shapes()
        if not shapes:
            return
        if checkpoint:
            self.doc.checkpoint()
        for s in shapes:
            s.params[name] = float(value)
        self.changed()

    def set_geometry(self, checkpoint: bool = True, **kw):
        """x, y, w, h, rotation of the one selected shape."""
        shapes = self._shapes()
        if len(shapes) != 1:
            return
        s = shapes[0]
        if checkpoint:
            self.doc.checkpoint()
        for k, v in kw.items():
            if k in ("x", "y", "w", "h", "rotation"):
                v = float(v)
                if k in ("w", "h"):
                    v = max(4.0, v)
                setattr(s, k, v % 360 if k == "rotation" else v)
        self.changed()

    def set_text(self, item_id: str, text: str):
        it = self.doc.get(item_id)
        if it is None or it.text == text:
            if it is not None and it.kind == "text" and not text.strip():
                self.doc.remove([item_id])        # an empty new text box goes
                self.selection = [k for k in self.selection if k != item_id]
                self.selection_changed()
                self.changed()
            return
        if it.kind == "text" and not text.strip():
            self.doc.checkpoint()
            self.doc.remove([item_id])
            self.selection = [k for k in self.selection if k != item_id]
            self.selection_changed()
        else:
            self.doc.checkpoint()
            it.text = text
        self.changed()

    def undo(self):
        if self.doc.undo():
            self.selection = [k for k in self.selection if self.doc.get(k) is not None]
            self.selection_changed()
            self.changed()

    def redo(self):
        if self.doc.redo():
            self.selection = [k for k in self.selection if self.doc.get(k) is not None]
            self.selection_changed()
            self.changed()

    # -- keys -------------------------------------------------------------------------
    def key(self, name: str, shift: bool = False) -> bool:
        """Delete, Backspace, Escape and the arrow keys: True when used."""
        if name in ("Delete", "Backspace"):
            self.delete()
            return True
        if name == "Escape":
            if self.drag is not None:
                if self.drag.kind in ("move", "resize", "rotate", "end", "bend") and \
                        self.drag.moved:
                    self.doc.undo()
                    self.doc._redo.clear()
                self.drag = None
                self.rubber = None
                self.preview = None
                self.line_preview = None
                self.stroke = []
                self.ghost = None
            elif self.tool != "select":
                self.set_tool("select")
            else:
                self.clear_selection()
            self.changed()
            return True
        step = (10.0 if shift else 1.0) * (self.doc.page.grid / 10.0 if self.doc.page.snap
                                           and self.doc.page.grid else 1.0)
        moves = {"Left": (-step, 0), "Right": (step, 0), "Up": (0, -step), "Down": (0, step)}
        if name in moves and self.selection:
            self.nudge(*moves[name])
            return True
        return False

    # ======================================================================
    # Page
    # ======================================================================
    def fit_page_to_drawing(self, margin: float = 40.0):
        """The page made to fit the drawing (and moved so it starts at the margin)."""
        b = G.union_bounds(G.item_bounds(self.doc, i) for i in self.doc.items)
        if b is None:
            return
        self.doc.checkpoint()
        dx, dy = margin - b[0], margin - b[1]
        for it in self.doc.items:
            if it.is_connector:
                for end in (it.a, it.b):
                    if not end.item:
                        end.x += dx
                        end.y += dy
            else:
                it.x += dx
                it.y += dy
        self.doc.page.w = round(b[2] - b[0] + 2 * margin)
        self.doc.page.h = round(b[3] - b[1] + 2 * margin)
        self.changed()
