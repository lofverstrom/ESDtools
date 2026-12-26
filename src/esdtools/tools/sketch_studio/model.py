"""
model.py

A sketch (no Qt): its page, and its items in drawing order (the last on
top). An item is a Shape (a box with a kind: rectangle, ellipse, block arrow,
...; free text is a Shape of kind "text") or a Connector (a line or arrow
between two shapes or points, which follows the shapes when they move).

Every change goes through Sketch.checkpoint() first, so Undo puts the sketch
back as it was. A sketch is saved as JSON (.cpsketch).
"""
from __future__ import annotations

import copy
import itertools
import json
import os
from dataclasses import asdict, dataclass, field, fields
from typing import Any, Dict, Iterable, List, Optional, Tuple, Union

EXT = ".cpsketch"
FILE_FILTER = "Sketches (*.cpsketch)"
VERSION = 1
UNDO_DEPTH = 200

#: The kinds of shape, by group, as the palette lists them.
SHAPES = ("rect", "rounded", "ellipse", "diamond", "triangle", "parallelogram",
          "trapezoid", "hexagon", "octagon", "star", "cylinder", "document", "cloud",
          "callout")
ARROWS = ("arrow", "double_arrow", "chevron", "notched_arrow", "curved_arrow",
          "circular_arrow", "u_arrow")
#: Drawn by hand (Freeform) and made by combining shapes (Merge, ...): their
#: outline is their own points (Shape.paths).
DRAWN = ("freeform", "custom")
KINDS = SHAPES + ARROWS + ("text",) + DRAWN
KIND_NAMES = {
    "rect": "Rectangle", "rounded": "Rounded box", "ellipse": "Ellipse",
    "diamond": "Diamond (decision)", "triangle": "Triangle", "parallelogram": "Parallelogram "
    "(input/output)", "trapezoid": "Trapezoid", "hexagon": "Hexagon", "octagon": "Octagon",
    "star": "Star", "cylinder": "Cylinder (data store)", "document": "Document",
    "cloud": "Cloud", "callout": "Speech bubble", "arrow": "Block arrow",
    "double_arrow": "Double arrow", "chevron": "Chevron", "notched_arrow": "Notched arrow",
    "curved_arrow": "Curved arrow", "circular_arrow": "Circular arrow (cycle)",
    "u_arrow": "U-turn arrow", "text": "Text", "freeform": "Freeform",
    "custom": "Combined shape",
}
#: Each kind's own settings and their defaults (fractions of the box, mostly).
PARAMS: Dict[str, Dict[str, float]] = {
    "rounded": {"corner": 14.0},
    "star": {"points": 5, "inner": 0.45},
    "parallelogram": {"slant": 0.22},
    "trapezoid": {"slant": 0.2},
    "callout": {"tail_x": 0.25},
    "arrow": {"shaft": 0.5, "head": 0.4},
    "double_arrow": {"shaft": 0.5, "head": 0.3},
    "chevron": {"notch": 0.35},
    "notched_arrow": {"shaft": 0.5, "head": 0.4, "notch": 0.15},
    "curved_arrow": {"shaft": 0.28, "head": 0.32},
    "circular_arrow": {"sweep": 300.0, "thickness": 0.12},
    "u_arrow": {"shaft": 0.22, "head": 0.3},
}
HEADS = ("none", "arrow", "open", "stealth", "circle", "diamond", "bar")


@dataclass
class Style:
    fill: str = "#E6EEFD"
    fill_opacity: float = 1.0
    stroke: str = "#2563EB"
    stroke_width: float = 2.0
    dash: str = "solid"
    shadow: bool = False
    gradient: bool = False             # a soft gradient from the fill to white

    @classmethod
    def from_json(cls, d) -> "Style":
        return _from(cls, d)


@dataclass
class TextStyle:
    size: float = 15.0
    bold: bool = False
    italic: bool = False
    color: str = "#1B2638"
    align: str = "center"              # left | center | right
    valign: str = "middle"             # top | middle | bottom
    family: str = ""                   # "" the app's font

    @classmethod
    def from_json(cls, d) -> "TextStyle":
        return _from(cls, d)


def _from(cls, d):
    d = dict(d or {})
    names = {f.name for f in fields(cls)}
    return cls(**{k: v for k, v in d.items() if k in names})


@dataclass
class Shape:
    id: str
    kind: str = "rect"
    x: float = 0.0
    y: float = 0.0
    w: float = 160.0
    h: float = 90.0
    rotation: float = 0.0               # degrees, clockwise, about the centre
    flip_x: bool = False
    flip_y: bool = False
    style: Style = field(default_factory=Style)
    text: str = ""
    text_style: TextStyle = field(default_factory=TextStyle)
    params: Dict[str, float] = field(default_factory=dict)
    group: str = ""
    locked: bool = False
    #: Freeform and combined shapes: their outlines, each a list of [u, v]
    #: as fractions of the box (so they stretch with it); closed or open;
    #: drawn as smooth curves through the points or as straight lines.
    paths: List[List[List[float]]] = field(default_factory=list)
    closed: bool = True
    smooth: bool = False

    is_connector = False

    @property
    def center(self) -> Tuple[float, float]:
        return self.x + self.w / 2, self.y + self.h / 2

    def param(self, name: str) -> float:
        return float(self.params.get(name, PARAMS.get(self.kind, {}).get(name, 0.0)))

    def to_json(self) -> Dict[str, Any]:
        d = asdict(self)
        d["type"] = "shape"
        return d

    @classmethod
    def from_json(cls, d) -> "Shape":
        d = dict(d)
        d.pop("type", None)
        style = Style.from_json(d.pop("style", {}))
        ts = TextStyle.from_json(d.pop("text_style", {}))
        names = {f.name for f in fields(cls)}
        s = cls(**{k: v for k, v in d.items() if k in names and k not in ("style",
                                                                            "text_style")})
        s.style, s.text_style = style, ts
        return s


@dataclass
class End:
    """A connector's end: on a shape (`item`; `anchor` "auto" for the nearest
    side, or n, e, s, w, c) or a free point (x, y)."""
    item: str = ""
    anchor: str = "auto"
    x: float = 0.0
    y: float = 0.0

    @classmethod
    def from_json(cls, d) -> "End":
        return _from(cls, d)


@dataclass
class Connector:
    id: str
    a: End = field(default_factory=End)
    b: End = field(default_factory=End)
    routing: str = "straight"
    style: Style = field(default_factory=lambda: Style(fill="#2563EB", stroke="#2563EB"))
    start_head: str = "none"
    end_head: str = "arrow"
    head_size: float = 1.0
    tapered: bool = False               # a body that widens towards the end
    bend: float = 0.0                   # curved: how far it bows (+/−); elbow: where it turns
    text: str = ""
    text_style: TextStyle = field(default_factory=lambda: TextStyle(size=13))
    group: str = ""
    locked: bool = False

    is_connector = True
    kind = "connector"

    def to_json(self) -> Dict[str, Any]:
        d = asdict(self)
        d["type"] = "connector"
        return d

    @classmethod
    def from_json(cls, d) -> "Connector":
        d = dict(d)
        d.pop("type", None)
        c = cls(id=str(d.get("id", "")))
        for k, v in d.items():
            if k in ("a", "b"):
                setattr(c, k, End.from_json(v))
            elif k == "style":
                c.style = Style.from_json(v)
            elif k == "text_style":
                c.text_style = TextStyle.from_json(v)
            elif k in {f.name for f in fields(cls)}:
                setattr(c, k, v)
        return c


Item = Union[Shape, Connector]


@dataclass
class Page:
    w: float = 1280.0
    h: float = 800.0
    background: str = "#FFFFFF"
    transparent: bool = False
    grid: float = 20.0
    show_grid: bool = True
    snap: bool = True

    @classmethod
    def from_json(cls, d) -> "Page":
        return _from(cls, d)


def item_from_json(d) -> Item:
    return Connector.from_json(d) if d.get("type") == "connector" else Shape.from_json(d)


class Sketch:
    """The document: `items` in drawing order, the `page`, undo and redo."""

    def __init__(self):
        self.items: List[Item] = []
        self.page = Page()
        self.name = "Untitled sketch"
        self.path = ""
        self.dirty = False
        self._undo: List[Dict[str, Any]] = []
        self._redo: List[Dict[str, Any]] = []
        self._ids = itertools.count(1)

    # -- ids and finding ---------------------------------------------------------
    def new_id(self, prefix: str = "s") -> str:
        taken = {i.id for i in self.items}
        while True:
            key = f"{prefix}{next(self._ids)}"
            if key not in taken:
                return key

    def get(self, item_id: str) -> Optional[Item]:
        return next((i for i in self.items if i.id == item_id), None)

    def shapes(self) -> List[Shape]:
        return [i for i in self.items if not i.is_connector]

    def connectors(self) -> List[Connector]:
        return [i for i in self.items if i.is_connector]


    def group_of(self, ids: Iterable[str]) -> List[str]:
        """`ids` and everything grouped with them."""
        ids = [k for k in dict.fromkeys(ids) if self.get(k) is not None]
        groups = {i.group for i in self.items if i.id in ids and i.group}
        # In the order given (the first is the one others match), then the rest.
        return ids + [i.id for i in self.items
                      if i.id not in ids and i.group and i.group in groups]

    # -- undo -------------------------------------------------------------------------
    def snapshot(self) -> Dict[str, Any]:
        return {"items": [i.to_json() for i in self.items], "page": asdict(self.page),
                "name": self.name}

    def restore(self, snap: Dict[str, Any]):
        self.items = [item_from_json(d) for d in snap.get("items", [])]
        self.page = Page.from_json(snap.get("page", {}))
        self.name = snap.get("name", self.name)

    def checkpoint(self):
        """Call before a change: Undo comes back to here."""
        self._undo.append(self.snapshot())
        del self._undo[:-UNDO_DEPTH]
        self._redo.clear()
        self.dirty = True

    def drop_checkpoint(self):
        """The change after the last checkpoint didn't happen (a click that
        didn't move anything): forget it."""
        if self._undo:
            self._undo.pop()

    def can_undo(self) -> bool:
        return bool(self._undo)

    def can_redo(self) -> bool:
        return bool(self._redo)

    def undo(self) -> bool:
        if not self._undo:
            return False
        self._redo.append(self.snapshot())
        self.restore(self._undo.pop())
        self.dirty = True
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        self._undo.append(self.snapshot())
        self.restore(self._redo.pop())
        self.dirty = True
        return True

    # -- adding and removing ---------------------------------------------------------
    def add_shape(self, kind: str, x: float, y: float, w: float, h: float,
                  style: Optional[Style] = None, text: str = "",
                  text_style: Optional[TextStyle] = None) -> Shape:
        s = Shape(self.new_id("s"), kind, x, y, w, h)
        if style is not None:
            s.style = copy.deepcopy(style)
        if text_style is not None:
            s.text_style = copy.deepcopy(text_style)
        if kind == "text":
            s.style = Style(fill="none", stroke="none", stroke_width=0)
        s.text = text
        self.items.append(s)
        return s

    def add_connector(self, a: End, b: End, routing: str = "straight",
                      style: Optional[Style] = None) -> Connector:
        c = Connector(self.new_id("c"), a, b, routing)
        if style is not None:
            c.style = copy.deepcopy(style)
        self.items.append(c)
        return c

    def remove(self, ids: Iterable[str]):
        """Remove items; connectors of a removed shape keep their end where it was."""
        ids = set(ids)
        for c in self.connectors():
            if c.id in ids:
                continue
            for end in (c.a, c.b):
                if end.item in ids:
                    shape = self.get(end.item)
                    if shape is not None:
                        end.x, end.y = shape.center
                    end.item = ""
        self.items = [i for i in self.items if i.id not in ids]

    # -- order ----------------------------------------------------------------------
    def reorder(self, ids: Iterable[str], how: str):
        """front | back | forward | backward."""
        ids = set(ids)
        moving = [i for i in self.items if i.id in ids]
        rest = [i for i in self.items if i.id not in ids]
        if how == "front":
            self.items = rest + moving
        elif how == "back":
            self.items = moving + rest
        else:
            step = 1 if how == "forward" else -1
            order = list(self.items)
            idx = [k for k, i in enumerate(order) if i.id in ids]
            for k in (reversed(idx) if step > 0 else idx):
                j = k + step
                if 0 <= j < len(order) and order[j].id not in ids:
                    order[k], order[j] = order[j], order[k]
            self.items = order

    # -- saving -----------------------------------------------------------------------
    def to_json(self) -> Dict[str, Any]:
        return {"app": "Sketch Studio", "version": VERSION, **self.snapshot()}

    def save(self, path: str):
        with open(path, "w", encoding="utf-8") as fh:
            json.dump(self.to_json(), fh, indent=1)
        self.path = path
        self.name = os.path.splitext(os.path.basename(path))[0]
        self.dirty = False

    @classmethod
    def load(cls, path: str) -> "Sketch":
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        if not isinstance(data, dict) or "items" not in data:
            raise ValueError("not a sketch")
        sk = cls()
        sk.restore(data)
        sk.path = path
        sk.name = os.path.splitext(os.path.basename(path))[0]
        nums = [int(i.id[1:]) for i in sk.items if i.id[1:].isdigit()]
        sk._ids = itertools.count(max(nums, default=0) + 1)
        return sk
