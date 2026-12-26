"""
composer.py

Multi-panel figures (the Multi-panel page): plots kept as panels, laid out
in a grid or placed anywhere, and drawn together as one figure. No Qt.

A *panel* is a plot kept as its recipe, not as a picture: its layers (as a
.pstudio keeps them: file, variable, step, pre-processing, style), its map,
its figure options (titles with the step's date filled in, overlays...), the
color ranges and arrow scales the Plot page held, and the size it had on
the Plot page. So the whole figure is drawn at the end: vector PDF/SVG, and
a panel can be changed and put back.

Each panel is drawn into a matplotlib SubFigure (render/figure.py's
`into`), laid out in its own coordinates. With text_size "screen" (the
default) it is a ScaledSubFigure (render/scaled.py): the panel is drawn as
on the Plot page, at the Plot page's size, then made as small as its place
in the figure, text, lines and gaps with it, like a picture. With "points"
it is drawn at its place's size, text keeping its size in points.

    Layout                rows, columns, which panel in which cell, the
                          figure's width, gaps, letters, colorbars; and, once
                          something has been moved in the preview, where each
                          panel and the shared colorbar are ("free")
    placement(...)        where everything goes (inches from the top left)
    place / snap          one panel (or the colorbar) moved or resized
    compose(...)          the multi-panel Figure
    save(...)             written as PNG, PDF, SVG or JPEG
    stand_in_drawer(...)  the preview's panels: each drawn once, at the
                          preview's resolution and thinned to it, kept as a
                          picture; moving, resizing or nudging panels then
                          places pictures and draws nothing again
    project_doc / read_project
                          the panels and layout as a file of their own
                          (.esdfig), data files found again as a .pstudio's are
"""
from __future__ import annotations

import copy
from collections import OrderedDict
import dataclasses
import datetime
import json
import os
import string
import uuid
from typing import Any, Dict, List, Optional, Sequence, Tuple

#: Widths offered (mm): a journal's single column, 1.5 columns, two columns.
WIDTH_PRESETS_MM = (("Single column", 89.0), ("1.5 columns", 120.0),
                    ("Two columns", 183.0))
WIDTH_MIN_MM, WIDTH_MAX_MM = 40.0, 600.0
MAX_ROWS = MAX_COLS = 6
MM_PER_IN = 25.4
#: Colorbars: one per panel, or one for the whole figure.
COLORBAR_MODES = {"each": "Each panel", "shared": "One, shared"}
SHARED_PLACES = {"bottom": "Below", "right": "At the right"}
#: The shared colorbar's thickness (inches, as on the Plot page) and its gap.
SHARED_BAR_IN = 0.13
SHARED_GAP_IN = 0.08
#: Panel letters: how each one reads.
LETTER_STYLE_NAMES = {"paren": "(a)", "plain": "a", "upper": "A"}
#: Text, lines and gaps in a panel: as on the Plot page (scaled with the
#: panel, like a picture), or at their size in points.
TEXT_SIZES = {"screen": "As on the Plot page", "points": "Real size (points)"}
#: How panels are placed: in the grid, or where they were moved to.
ARRANGES = ("grid", "free")
#: The Plot page's figure when a panel didn't say (inches wide).
SCREEN_W_IN = 10.0
#: Smallest panel and colorbar (inches), and how near (inches) an edge
#: snaps to another's.
MIN_PANEL_IN = 0.6
MIN_BAR_IN = 0.25
SNAP_IN = 0.06
#: The key of the shared colorbar among the things placed.
BAR_KEY = "colorbar"
#: The most space between panels (mm).
GAP_MAX_MM = 40.0
#: Where a panel's letter goes: above its top-left corner, to the left of
#: it, or inside the panel at that corner.
LETTER_PLACES = {"above": "Above", "left": "Left", "inside": "Inside"}
#: Air (inches) between a letter and its panel.
LETTER_PAD_IN = 0.03


# ---------------------------------------------------------------------------
# Panels
# ---------------------------------------------------------------------------
def make_panel(name: str, layers: Sequence[Any], map_state: Dict[str, Any],
               options: Dict[str, Any], held: Optional[Dict[int, Tuple[float, float]]] = None,
               held_vectors: Optional[Dict[int, Dict[str, float]]] = None,
               aspect: float = 0.6, thumb: str = "",
               screen_in: Optional[Sequence[float]] = None) -> Dict[str, Any]:
    """A panel: everything needed to draw this plot again (see the module).

    `layers`: LayerSpecs (kept as dicts); `options`: the Plot page's figure
    options at that moment (its frame words fill {date} in the titles);
    `held` / `held_vectors`: color ranges and arrow scales by layer position;
    `aspect`: height / width of the figure on screen; `thumb`: a small PNG
    (base64) to show in the tray; `screen_in`: the Plot page's figure size
    (inches: the panel is drawn at it, then scaled to its place)."""
    aspect = float(aspect) if aspect and aspect > 0 else 0.6
    return {
        "id": uuid.uuid4().hex[:12],
        "name": str(name or "Panel"),
        "layers": [l.to_dict() if hasattr(l, "to_dict") else dict(l) for l in layers],
        "map": copy.deepcopy(map_state or {}),
        "options": copy.deepcopy(options or {}),
        "held": {str(k): list(v) for k, v in (held or {}).items()},
        "held_vectors": {str(k): dict(v) for k, v in (held_vectors or {}).items()},
        "aspect": aspect,
        "thumb": thumb or "",
        "screen_in": _screen(screen_in, aspect),
    }


def _screen(raw: Any, aspect: float) -> List[float]:
    """A figure size on the Plot page (inches), checked; the usual one
    (SCREEN_W_IN wide, the panel's shape) when missing."""
    try:
        w, h = (float(v) for v in raw)
        if w > 0.5 and h > 0.3 and w == w and h == h:
            return [w, h]
    except (TypeError, ValueError):
        pass
    return [SCREEN_W_IN, SCREEN_W_IN * aspect]


def normalize_panel(raw: Any) -> Optional[Dict[str, Any]]:
    """A panel read back (a saved plot, a session): missing parts filled in."""
    if not isinstance(raw, dict) or not isinstance(raw.get("layers"), list):
        return None
    out = make_panel(raw.get("name", "Panel"), raw["layers"], raw.get("map") or {},
                     raw.get("options") or {}, aspect=float(raw.get("aspect") or 0.6),
                     thumb=str(raw.get("thumb") or ""), screen_in=raw.get("screen_in"))
    out["id"] = str(raw.get("id") or out["id"])
    out["held"] = {str(k): list(v) for k, v in (raw.get("held") or {}).items()
                   if isinstance(v, (list, tuple)) and len(v) == 2}
    out["held_vectors"] = {str(k): dict(v) for k, v in (raw.get("held_vectors") or {}).items()
                           if isinstance(v, dict)}
    if raw.get("trim") is not None:
        out["trim"] = trim_of(raw)
    # A member of a series (core/series.py): which, its name beside the
    # letter, and whether it was changed on its own since.
    for key in ("series", "member", "letter_label"):
        if raw.get(key):
            out[key] = str(raw[key])
    if raw.get("own"):
        out["own"] = True
    # A difference: the reference's layers, subtracted (render/difference.py).
    minus = raw.get("minus")
    if isinstance(minus, dict) and isinstance(minus.get("layers"), list):
        out["minus"] = {"layers": [dict(d) for d in minus["layers"] if isinstance(d, dict)],
                        "label": str(minus.get("label") or "")}
    return out


# ---------------------------------------------------------------------------
# The layout
# ---------------------------------------------------------------------------
@dataclasses.dataclass
class Layout:
    rows: int = 1
    cols: int = 2
    #: Panel ids, row by row ("" for an empty cell); rows * cols long.
    cells: List[str] = dataclasses.field(default_factory=list)
    width_mm: float = 183.0
    #: Space between panels, in mm: across (between columns) and down
    #: (between rows), between the panels' drawn parts (they are trimmed).
    gap_x_mm: float = 2.0
    gap_y_mm: float = 2.0
    letters: bool = True
    letter_style: str = "paren"       # LETTER_STYLE_NAMES
    letter_size: float = 10.0          # points
    #: LETTER_PLACES: where a panel's letter goes by its top-left corner.
    letter_place: str = "above"
    #: Height / width of each cell; None: each row takes its panels' own shape.
    aspect: Optional[float] = None
    #: "each": every panel keeps its own colorbars; "shared": one colorbar for
    #: the whole figure (the panels must use the same colors: see compose).
    colorbars: str = "each"
    shared_where: str = "bottom"      # bottom | right
    #: The panel whose colorbar is shared ("": the first panel in the grid).
    shared_source: str = ""
    #: Gridline labels only along the figure's outer edges.
    outer_labels: bool = False
    #: TEXT_SIZES: panels as on the Plot page, or text at its size in points.
    text_size: str = "screen"
    #: "grid", or "free": each panel where it was moved (boxes, by cell_keys).
    arrange: str = "grid"
    #: Free: each panel's box [x, y, w, h], inches from the figure's top left.
    boxes: Dict[str, List[float]] = dataclasses.field(default_factory=dict)
    #: Free: the shared colorbar's box ([]: below or at the right, as in the grid).
    bar_box: List[float] = dataclasses.field(default_factory=list)

    def __post_init__(self):
        self.rows = max(1, min(MAX_ROWS, int(self.rows)))
        self.cols = max(1, min(MAX_COLS, int(self.cols)))
        self.width_mm = max(WIDTH_MIN_MM, min(WIDTH_MAX_MM, float(self.width_mm)))
        self.gap_x_mm = max(0.0, min(GAP_MAX_MM, float(self.gap_x_mm)))
        self.gap_y_mm = max(0.0, min(GAP_MAX_MM, float(self.gap_y_mm)))
        if self.letter_place not in LETTER_PLACES:
            self.letter_place = "above"
        if self.letter_style not in LETTER_STYLE_NAMES:
            self.letter_style = "paren"
        self.letter_size = max(5.0, min(30.0, float(self.letter_size)))
        if self.colorbars not in COLORBAR_MODES:
            self.colorbars = "each"
        if self.shared_where not in SHARED_PLACES:
            self.shared_where = "bottom"
        self.shared_source = str(self.shared_source or "")
        self.outer_labels = bool(self.outer_labels)
        if self.text_size not in TEXT_SIZES:
            self.text_size = "screen"
        if self.arrange not in ARRANGES:
            self.arrange = "grid"
        n = self.rows * self.cols
        cells = [str(c or "") for c in (self.cells or [])][:n]
        self.cells = cells + [""] * (n - len(cells))
        boxes = {}
        for k, v in (self.boxes or {}).items() if isinstance(self.boxes, dict) else []:
            box = _box(v)
            if box is not None:
                boxes[str(k)] = box
        self.boxes = boxes
        self.bar_box = _box(self.bar_box) or []

    def resized(self, rows: int, cols: int) -> "Layout":
        """The same panels, in reading order, in a grid of another size
        (moved panels stay where they were)."""
        kept = [c for c in self.cells if c]
        out = dataclasses.replace(self, rows=rows, cols=cols, cells=[],
                                  boxes=dict(self.boxes), bar_box=list(self.bar_box))
        out.cells = (kept + [""] * (out.rows * out.cols))[: out.rows * out.cols]
        return out

    def is_free(self) -> bool:
        return self.arrange == "free"

    def in_grid(self) -> "Layout":
        """The same layout, everything back in the grid."""
        return dataclasses.replace(self, cells=list(self.cells), arrange="grid", boxes={},
                                   bar_box=[])

    def to_dict(self) -> Dict[str, Any]:
        return dataclasses.asdict(self)

    @classmethod
    def from_dict(cls, raw: Any) -> "Layout":
        if not isinstance(raw, dict):
            return cls()
        names = {f.name for f in dataclasses.fields(cls)}
        raw = dict(raw)
        if "gap_mm" in raw:                    # one gap, before there were two
            raw.setdefault("gap_x_mm", raw["gap_mm"])
            raw.setdefault("gap_y_mm", raw["gap_mm"])
        try:
            return cls(**{k: v for k, v in raw.items() if k in names})
        except (TypeError, ValueError):
            return cls()


def _box(raw: Any) -> Optional[List[float]]:
    """[x, y, w, h] (inches), checked; None when it isn't one."""
    try:
        x, y, w, h = (float(v) for v in raw)
    except (TypeError, ValueError):
        return None
    if not all(v == v and abs(v) < 1e4 for v in (x, y, w, h)) or w <= 0 or h <= 0:
        return None
    return [x, y, w, h]


def letter(i: int, style: str) -> str:
    """The i-th panel letter (0 -> "(a)" / "a" / "A")."""
    base = string.ascii_lowercase[i % 26] * (1 + i // 26)
    if style == "upper":
        return base.upper()
    if style == "plain":
        return base
    return f"({base})"


def letter_text(item: Dict[str, Any], panels: Dict[str, Dict[str, Any]],
                layout: Layout) -> str:
    """A placed panel's letter, and a series member's name beside it when
    the series puts it there ("(a) DJF")."""
    text = letter(item["n"], layout.letter_style)
    extra = str((panels.get(item.get("pid")) or {}).get("letter_label") or "")
    return f"{text} {extra}" if extra else text


def source_id(layout: Layout, panels: Dict[str, Dict[str, Any]]) -> str:
    """The panel whose colorbar is shared: the one chosen, else the first."""
    if layout.shared_source in panels and layout.shared_source in layout.cells:
        return layout.shared_source
    return next((c for c in layout.cells if c in panels), "")


def cell_keys(layout: Layout) -> List[str]:
    """A key for each cell's panel ("" for an empty cell): its id, and
    "<id>#2", "#3"... where the same panel is in the grid again. Moved
    panels keep their box by it when the grid changes size."""
    seen: Dict[str, int] = {}
    out = []
    for pid in layout.cells:
        if not pid:
            out.append("")
            continue
        seen[pid] = seen.get(pid, 0) + 1
        out.append(pid if seen[pid] == 1 else f"{pid}#{seen[pid]}")
    return out


def screen_size(panel: Dict[str, Any]) -> Tuple[float, float]:
    """The panel's figure on the Plot page (inches)."""
    sw, sh = _screen(panel.get("screen_in"), float(panel.get("aspect") or 0.6))
    return float(sw), float(sh)


def trim_of(panel: Dict[str, Any]) -> List[float]:
    """The panel's empty margins [left, bottom, right, top] (inches of its
    own figure, the Plot page's size), as last measured when the figure was
    drawn (compose); none until then."""
    raw = panel.get("trim")
    try:
        vals = [float(v) for v in raw]
        if len(vals) == 4 and all(v == v and abs(v) < 100 for v in vals):
            return vals
    except (TypeError, ValueError):
        pass
    return [0.0, 0.0, 0.0, 0.0]


def content_size(panel: Dict[str, Any]) -> Tuple[float, float]:
    """The panel's drawn part (its figure less the empty margins), inches
    on the Plot page."""
    sw, sh = screen_size(panel)
    ml, mb, mr, mt = trim_of(panel)
    return max(0.2, sw - ml - mr), max(0.2, sh - mt - mb)


def panel_scale(layout: Layout, panel: Dict[str, Any], w: float, h: float) -> float:
    """How much smaller than on the Plot page the panel's drawn part is when
    it fills (fits in) a w x h inch box (1: text at its size in points)."""
    if layout.text_size != "screen":
        return 1.0
    cw, ch = content_size(panel)
    return max(0.05, min(w / cw, h / ch))


def letter_room(layout: Layout) -> Tuple[float, float]:
    """(left, top): the room a panel's letter takes beside or above it
    (inches; 0 inside the panel or without letters)."""
    if not layout.letters or layout.letter_place == "inside":
        return 0.0, 0.0
    h = layout.letter_size * 1.25 / 72.0 + LETTER_PAD_IN
    if layout.letter_place == "above":
        return 0.0, h
    longest = len(letter(max(0, len(layout.cells) - 1), layout.letter_style))
    return layout.letter_size * 0.62 * longest / 72.0 + LETTER_PAD_IN, 0.0


def strip_inches(layout: Layout, panels: Dict[str, Dict[str, Any]]) -> float:
    """The shared colorbar's strip in the grid: its height (below) or width
    (right), room for the bar, its numbers and its label included, scaled as
    its panel is; 0 without one."""
    if layout.colorbars != "shared":
        return 0.0
    from esdtools.render.colorbars import cbar_text_room
    src = panels.get(source_id(layout, panels))
    settings, label = {}, "x"
    for raw in (src or {}).get("layers") or []:
        if raw.get("plot_type") in ("filled", "gridded"):
            settings, label = dict(raw.get("settings") or {}), raw.get("name") or "x"
            break
    orient = "vertical" if layout.shared_where == "right" else "horizontal"
    room = cbar_text_room(dict(settings, cbar_scale=1.0), orient, label) / 72.0
    return (SHARED_GAP_IN + SHARED_BAR_IN + room) * _strip_scale(layout, panels)


def _cell_width(layout: Layout, right: float = 0.0) -> float:
    left_room, _top = letter_room(layout)
    W = layout.width_mm / MM_PER_IN
    gx = layout.gap_x_mm / MM_PER_IN
    return max(0.3, (W - right - gx * (layout.cols - 1) - left_room * layout.cols) / layout.cols)


def _strip_scale(layout: Layout, panels: Dict[str, Dict[str, Any]]) -> float:
    """The shared colorbar's scale: its panel's, at a grid cell's size."""
    src = panels.get(source_id(layout, panels))
    if src is None:
        return 1.0
    cell_w = _cell_width(layout)
    cw, ch = content_size(src)
    return panel_scale(layout, src, cell_w, cell_w * ch / cw)


def geometry(layout: Layout, panels: Dict[str, Dict[str, Any]]):
    """The grid: the figure's size and each cell's box, in inches: (width,
    height, [(row, col, x0, y0, w, h)]) with y from the top. A cell holds a
    panel's drawn part (trimmed of its empty margins); a row is as tall as
    its tallest panel's at the column width (or layout.aspect, if set). The
    panels are `gap_x` apart across and `gap_y` down, with room for their
    letters above or beside them. A shared colorbar takes a strip below
    (the figure grows) or at the right (the panels narrow: the width stays
    the one asked for)."""
    W = layout.width_mm / MM_PER_IN
    gx, gy = layout.gap_x_mm / MM_PER_IN, layout.gap_y_mm / MM_PER_IN
    left_room, top_room = letter_room(layout)
    strip = strip_inches(layout, panels)
    right = strip if layout.shared_where == "right" else 0.0
    below = strip if layout.shared_where == "bottom" else 0.0
    cell_w = _cell_width(layout, right)
    heights = []
    for r in range(layout.rows):
        need = []
        for c in range(layout.cols):
            pid = layout.cells[r * layout.cols + c]
            if layout.aspect:
                need.append(cell_w * float(layout.aspect))
            elif pid in panels:
                cw, ch = content_size(panels[pid])
                need.append(cell_w * ch / cw)
        heights.append(max(need) if need else cell_w * 0.6)
    boxes = []
    y = 0.0
    for r in range(layout.rows):
        y += top_room
        for c in range(layout.cols):
            x = left_room + c * (cell_w + gx + left_room)
            boxes.append((r, c, x, y, cell_w, heights[r]))
        y += heights[r] + (gy if r < layout.rows - 1 else 0.0)
    H = y + (gy + below if below else 0.0)
    return W, H, boxes


# ---------------------------------------------------------------------------
# Where everything goes: the grid, or where things were moved
# ---------------------------------------------------------------------------
def _fill_panel_item(layout: Layout, panel: Dict[str, Any], it: Dict[str, Any],
                     fit: bool) -> None:
    """The panel's drawn part in its box, and its SubFigure around that (the
    whole figure, empty margins included, which may stick out of the box):
    scale, sub-figure box (sx, sy, sw, sh) and the size it stands for (vw,
    vh: the Plot page's, or, with text at its size in points, its own).
    `fit`: the drawn part is made as big as fits the box, at the box's top,
    in its middle across; else it fills the box."""
    ml, mb, mr, mt = trim_of(panel)
    cw, ch = content_size(panel)
    if layout.text_size == "screen":
        s = max(0.05, min(it["w"] / cw, it["h"] / ch))
        w, h = cw * s, ch * s
        if fit:
            it["x"] += (it["w"] - w) / 2.0
        it["w"], it["h"] = w, h
        vw, vh = screen_size(panel)
    else:
        s = 1.0
        if fit:
            h = min(it["h"], it["w"] * ch / cw)
            it["h"] = h
        vw, vh = it["w"] + ml + mr, it["h"] + mt + mb
    it.update(scale=s, vw=vw, vh=vh, sx=it["x"] - ml * s, sy=it["y"] - mt * s,
              sw=vw * s, sh=vh * s)


def _letter_spot(layout: Layout, it: Dict[str, Any]) -> None:
    """Where the panel's letter goes (x, y, ha, va; inches from the top left)."""
    pad = LETTER_PAD_IN
    if layout.letter_place == "left":
        it["letter"] = (it["x"] - pad, it["y"], "right", "top")
    elif layout.letter_place == "inside":
        it["letter"] = (it["x"] + pad, it["y"] + pad, "left", "top")
    else:
        it["letter"] = (it["x"], it["y"] - pad, "left", "bottom")


def placement(layout: Layout, panels: Dict[str, Dict[str, Any]]):
    """(width, height, items): every panel in the grid and the shared
    colorbar, in drawing order, each a dict: key, kind ("panel" or "bar"),
    n (the panel's letter), pid, row, col, x, y, w, h (its drawn part,
    inches from the top left), scale, the SubFigure's box (sx, sy, sw, sh)
    and the size it stands for (vw, vh), and where its letter goes.

    In the grid: geometry(). Free: each panel's drawn part in its box (a
    panel not moved yet, e.g. one just added, goes under the others at a
    cell's size), kept inside the figure's width with room for its letter,
    and everything moved up together so the top one touches the top; the
    figure is as tall as what is in it."""
    W, H, boxes = geometry(layout, panels)
    gy = layout.gap_y_mm / MM_PER_IN
    left_room, top_room = letter_room(layout)
    keys = cell_keys(layout)
    items: List[Dict[str, Any]] = []
    n = 0
    for i, (r, c, x, y, w, h) in enumerate(boxes):
        pid = layout.cells[i]
        if pid not in panels:
            continue
        items.append({"key": keys[i], "kind": "panel", "n": n, "pid": pid, "row": r,
                      "col": c, "x": x, "y": y, "w": w, "h": h})
        n += 1
    shared = layout.colorbars == "shared" and bool(items)
    strip = strip_inches(layout, panels) if shared else 0.0
    bar = None
    if shared:
        if layout.shared_where == "right":
            bar = {"x": W - strip, "y": 0.0, "w": strip, "h": H}
        else:
            bar = {"x": 0.0, "y": H - strip, "w": W, "h": strip}
        bar.update(key=BAR_KEY, kind="bar", n=-1, pid=source_id(layout, panels), row=-1,
                   col=-1)
    free = layout.is_free()
    if free:
        placed = [it for it in items if it["key"] in layout.boxes]
        bottom = max([layout.boxes[it["key"]][1] + layout.boxes[it["key"]][3]
                      for it in placed] or [0.0])
        for it in items:
            box = layout.boxes.get(it["key"])
            if box is not None:
                it["x"], it["y"], it["w"], it["h"] = box
            else:                              # not placed yet: under the rest
                it["x"], it["y"] = left_room, bottom + (gy if bottom else 0.0) + top_room
                bottom = it["y"] + it["h"]
        if bar is not None and layout.bar_box:
            bar["x"], bar["y"], bar["w"], bar["h"] = layout.bar_box
    for it in items:
        _fill_panel_item(layout, panels[it["pid"]], it, fit=not free)
        _letter_spot(layout, it)
    if free:
        everything = items + ([bar] if bar is not None else [])
        for it in everything:
            least = MIN_BAR_IN if it["kind"] == "bar" else MIN_PANEL_IN
            if it["kind"] == "bar":
                it["w"], it["h"] = max(least, min(W, it["w"])), max(least, it["h"])
            room = left_room if it["kind"] == "panel" else 0.0
            shift = max(room, min(W - it["w"], it["x"])) - it["x"]
            it["x"] += shift
            if "sx" in it:
                it["sx"] += shift
        top = min(it["y"] - (top_room if it["kind"] == "panel" else 0.0) for it in everything)
        for it in everything:
            it["y"] -= top
            if "sy" in it:
                it["sy"] -= top
        for it in items:
            _letter_spot(layout, it)
        H = max(it["y"] + it["h"] for it in everything)
    if bar is not None:
        src = next((it for it in items if it["pid"] == bar["pid"]), None)
        s = src["scale"] if src is not None else 1.0
        bar.update(scale=s, sx=bar["x"], sy=bar["y"], sw=bar["w"], sh=bar["h"],
                   vw=bar["w"] / s, vh=bar["h"] / s)
        items.append(bar)
    return W, H, items


def place(layout: Layout, panels: Dict[str, Dict[str, Any]], key: str,
          box: Sequence[float]) -> Layout:
    """The layout with the panel (or, BAR_KEY, the shared colorbar) `key`
    moved or resized to `box` [x, y, w, h] (its drawn part, inches from the
    top left of the figure as now placed). The layout becomes free:
    everything else stays exactly where it is now."""
    _W, _H, items = placement(layout, panels)
    out = Layout.from_dict(layout.to_dict())
    out.arrange = "free"
    out.boxes = {it["key"]: [it["x"], it["y"], it["w"], it["h"]]
                 for it in items if it["kind"] == "panel"}
    bar = next((it for it in items if it["kind"] == "bar"), None)
    if bar is not None:
        out.bar_box = [bar["x"], bar["y"], bar["w"], bar["h"]]
    new = _box(box)
    if new is not None:
        if key == BAR_KEY:
            out.bar_box = new
        else:
            out.boxes[key] = new
    return Layout.from_dict(out.to_dict())


def snap(box: Sequence[float], others: Sequence[Sequence[float]], width: float,
         resizing: bool = False, tol: float = SNAP_IN, grid: float = 0.0) -> List[float]:
    """`box` [x, y, w, h] with its edges pulled onto another's (or the
    figure's sides) when within `tol` inches, so panels line up; failing
    that, with a `grid` (inches apart; 0: none), onto the grid's nearest
    line. Moving: the whole box shifts (its left and top edges go on the
    grid); resizing: only its right and bottom edges move."""
    x, y, w, h = (float(v) for v in box)
    xs = [0.0, width] + [v for o in others for v in (o[0], o[0] + o[2])]
    ys = [0.0] + [v for o in others for v in (o[1], o[1] + o[3])]

    def nearest(edges, targets, lead):
        best = None
        for e in edges:
            for t in targets:
                d = t - e
                if abs(d) <= tol and (best is None or abs(d) < abs(best)):
                    best = d
        if best is not None:
            return best
        if grid > 0:                           # the grid's nearest line
            return round(lead / grid) * grid - lead
        return 0.0

    if resizing:
        w += nearest([x + w], xs, x + w)
        h += nearest([y + h], ys, y + h)
    else:
        x += nearest([x, x + w], xs, x)
        y += nearest([y, y + h], ys, y)
    return [x, y, w, h]


def outer_sides(layout: Layout, panels: Dict[str, Any], r: int, c: int) -> Dict[str, bool]:
    """Which edges of the panel at (r, c) face the outside of the figure (no
    panel next to it there): with outer_labels, only those keep labels."""
    def filled(rr, cc):
        if not (0 <= rr < layout.rows and 0 <= cc < layout.cols):
            return False
        return layout.cells[rr * layout.cols + cc] in panels
    return {"left": not filled(r, c - 1), "right": not filled(r, c + 1),
            "top": not filled(r - 1, c), "bottom": not filled(r + 1, c)}


def color_signature(mappable) -> tuple:
    """What a colorbar shows: the colormap, and the levels (or the range and
    scaling), rounded: two panels with the same signature can share one."""
    import numpy as np
    cmap = getattr(getattr(mappable, "cmap", None), "name", "")
    norm = getattr(mappable, "norm", None)
    levels = getattr(mappable, "levels", None)
    if levels is not None and len(levels):
        scale = max(1e-12, float(np.nanmax(np.abs(levels))))
        lv = tuple(round(float(v) / scale, 6) for v in levels) + (round(scale, 9),)
    else:
        lv = (round(float(getattr(norm, "vmin", 0.0) or 0.0), 9),
              round(float(getattr(norm, "vmax", 0.0) or 0.0), 9))
    return (cmap, type(norm).__name__ if norm is not None else "", lv)


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------
#: Each panel's layers as read last time, by the panel's id (the newest
#: PANEL_CACHE_KEEP panels): redrawing the figure after a change of layout,
#: or saving it, doesn't read and work out every panel's data again. A
#: panel's own entries go when its layers change (prepare_layers keeps only
#: what it used).
PANEL_CACHE_KEEP = 24
_PANEL_DATA: "OrderedDict[tuple, dict]" = None  # type: ignore[assignment]


def _panel_cache(pid: str, store) -> Optional[dict]:
    global _PANEL_DATA
    if not pid:
        return None
    if _PANEL_DATA is None:
        _PANEL_DATA = OrderedDict()
    key = (pid, id(store))
    cache = _PANEL_DATA.get(key)
    if cache is None:
        cache = _PANEL_DATA[key] = {}
        while len(_PANEL_DATA) > PANEL_CACHE_KEEP:
            _PANEL_DATA.popitem(last=False)
    else:
        _PANEL_DATA.move_to_end(key)
    return cache


def panel_layers(panel: Dict[str, Any], store) -> Tuple[list, List[str]]:
    """A panel's layers read and worked out again (as on the Plot page), with
    the color ranges and arrow scales it held; only the layers it showed."""
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr

    specs = [dm.LayerSpec.from_dict(d) for d in panel.get("layers") or []]
    pid = str(panel.get("id") or "")
    # The files opened first (a script using ESD tools, or a figure opened on
    # its own: nothing has opened them yet), and every shown layer that can't
    # be drawn said why, never left out without a word.
    opened: List[str] = []
    for spec in specs:
        if spec.path and not spec.combine and spec.visible:
            try:
                store.open(spec.path)
            except Exception as exc:           # noqa: BLE001 - said, as a problem
                opened.append(f"{spec.name}: {spec.path} couldn't be opened ({exc})")
    datas, problems = mr.prepare_layers(specs, store, _panel_cache(pid, store),
                                        skip_hidden=True)   # (hidden: not read)
    problems = opened + list(problems)
    drawn = {d.index for d in datas}
    for i, spec in enumerate(specs):
        if i not in drawn and spec.visible and not spec.combine \
                and store.get(spec.path) is not None:
            for why in dm.layer_problems(spec, store):
                problems.append(f"{spec.name}: {why}")
    minus = panel.get("minus")
    if minus and minus.get("layers"):
        # A difference (core/series.py): minus the reference, read the same way.
        from esdtools.render.difference import minus_reference
        refs, ref_problems = mr.prepare_layers(
            [dm.LayerSpec.from_dict(d) for d in minus["layers"]], store,
            _panel_cache(pid + "-minus", store) if pid else None, skip_hidden=True)
        problems += [f"the reference: {p}" for p in ref_problems]
        datas, diff_problems = minus_reference(datas, refs, str(minus.get("label") or ""))
        problems += diff_problems
    out = []
    held = panel.get("held") or {}
    held_vec = panel.get("held_vectors") or {}
    for d in datas:
        if d.index >= len(specs) or not specs[d.index].visible:
            continue
        rng = held.get(str(d.index))
        if rng is not None and d.kind in ("filled", "gridded", "contour"):
            d.settings = dict(d.settings, _held_range=tuple(rng))
        vec = held_vec.get(str(d.index))
        if vec and d.kind == "vector":
            updates = {k: v for k, v in vec.items() if d.settings.get(k) is None}
            if updates:
                d.settings = dict(d.settings, **updates)
        out.append(d)
    # Of the kinds a figure can hold, the first layer's (as the Plot page draws).
    if out:
        kind = getattr(out[0], "view", "map")
        out = [d for d in out if getattr(d, "view", "map") == kind]
    return out, list(problems)


class ColorsDiffer(ValueError):
    """A shared colorbar asked for, but the panels' colors differ."""


def check_shared(layout: Layout, panels: Dict[str, Dict[str, Any]], src: str,
                 bars_by_panel: Dict[str, list]) -> List[str]:
    """Which panels' colors differ from the shared colorbar's panel (as
    problems; empty: one colorbar is right for all)."""
    if src not in bars_by_panel:
        return ["One shared colorbar: the chosen panel has no colorbar (a filled or "
                "gridded layer with its colorbar on)."]
    want = color_signature(bars_by_panel[src][0].mappable)
    differ = [panels[p].get("name", "panel") for p, bars in bars_by_panel.items()
              if p != src and color_signature(bars[0].mappable) != want]
    if not differ:
        return []
    return [f"One shared colorbar: {', '.join(differ)} use other colors or levels than "
            f"{panels[src].get('name', 'the chosen panel')}, so it would be wrong for them. "
            "Make them match (Use these colors for all), or give each panel its own colorbar."]


def _shared_colorbar(fig, W: float, H: float, item: Dict[str, Any], layout: Layout, panels,
                     src: str, bars_by_panel: Dict[str, list]) -> List[str]:
    """The one colorbar, in its strip, if every panel's colors match.

    One colorbar for several plots that share a mappable's norm and colormap
    is borrowed from matplotlib's example "Multiple images with one colorbar":
      https://matplotlib.org/stable/gallery/images_contours_and_fields/multi_image.html
    (there the panels are made to share one Normalize; here they are checked
    to agree, color_signature, and match_colors makes them agree)."""
    problems = check_shared(layout, panels, src, bars_by_panel)
    if problems:
        return problems
    strip = add_panel_figure(fig, W, H, item)
    strip.set_facecolor("none")
    place_shared_bar(strip, layout, bars_by_panel[src][0],
                     orientation=bar_orientation(layout, item))
    return []


def place_shared_bar(strip, layout: Layout, source_bar, record: Optional[Dict] = None,
                     orientation: str = ""):
    """The shared colorbar (a copy of `source_bar`, colorbars._Bar) in its
    strip, as thick as SHARED_BAR_IN; `record` (a dict) gets what was drawn,
    for the exported script (figure_code.py). `orientation`: "vertical" or
    "horizontal" (default: by layout.shared_where)."""
    from matplotlib.transforms import Bbox

    from esdtools.render.colorbars import _place_colorbars
    bar = copy.copy(source_bar)
    bar.record = record
    w_in, h_in = strip.bbox.width / strip.dpi, strip.bbox.height / strip.dpi
    bar.scale = 1.0
    if not orientation:
        orientation = "vertical" if layout.shared_where == "right" else "horizontal"
    if orientation == "vertical":
        bar.orientation = "vertical"
        # A box ending at the strip's left edge, the bar just right of it.
        pos = Bbox.from_bounds(-1.0, 0.1, 1.0, 0.8)
        bar.width = SHARED_BAR_IN / max(w_in, 1e-6)
        bar.height = 1.0
        bar.pad = SHARED_GAP_IN / max(w_in, 1e-6)
    else:
        bar.orientation = "horizontal"
        # A box starting at the strip's top, the bar just below it.
        pos = Bbox.from_bounds(0.15, 1.0, 0.7, 1.0)
        bar.width = 1.0
        bar.height = SHARED_BAR_IN / max(h_in, 1e-6)
        bar.pad = SHARED_GAP_IN / max(h_in, 1e-6)
    pal = {"label": "#111111", "outline": "#444444"}
    _place_colorbars(strip, pos, [bar], pal)
    return bar


def _with_outer_labels(panel: Dict[str, Any], outer: Dict[str, bool]) -> Dict[str, Any]:
    """The panel with its gridline labels only on its outer edges (a side
    the user switched off stays off)."""
    from esdtools.core import map_bridge as mb
    try:
        _pj, cg = mb.load()
        content = dict((panel.get("map") or {}).get("content") or {})
        style = cg.label_spec(content)
    except Exception:                          # noqa: BLE001 - as it is
        return panel
    style["sides"] = {k: bool(v) and bool(outer.get(k, True))
                      for k, v in style["sides"].items()}
    out = dict(panel)
    out["map"] = dict(panel.get("map") or {}, content=dict(content, label_style=style))
    return out


def outer_sides_at(items: Sequence[Dict[str, Any]], item: Dict[str, Any]) -> Dict[str, bool]:
    """Which edges of a placed panel face the outside of the figure: no
    other panel beside it there (overlapping it across)."""
    eps = 1e-6
    others = [o for o in items if o is not item and o["kind"] == "panel"]

    def across_y(o):
        return min(o["y"] + o["h"], item["y"] + item["h"]) - max(o["y"], item["y"]) > eps

    def across_x(o):
        return min(o["x"] + o["w"], item["x"] + item["w"]) - max(o["x"], item["x"]) > eps
    return {"left": not any(across_y(o) and o["x"] + o["w"] <= item["x"] + eps for o in others),
            "right": not any(across_y(o) and o["x"] >= item["x"] + item["w"] - eps
                             for o in others),
            "top": not any(across_x(o) and o["y"] + o["h"] <= item["y"] + eps for o in others),
            "bottom": not any(across_x(o) and o["y"] >= item["y"] + item["h"] - eps
                              for o in others)}


def place_box(sub, W: float, H: float, x: float, y: float, w: float, h: float) -> None:
    """A SubFigure put in the box (x, y, w, h), inches from the top left of
    the W x H figure, even partly outside it (a panel's empty margins may
    stick out): its box relative to the figure set directly, as
    SubFigure._redo_transform_rel_fig(bbox) allows."""
    from matplotlib.transforms import Bbox
    W, H = max(W, 1e-6), max(H, 1e-6)
    sub._redo_transform_rel_fig(bbox=Bbox.from_bounds(x / W, 1.0 - (y + h) / H, w / W, h / H))
    sub.stale = True


def add_panel_figure(fig, W: float, H: float, item: Dict[str, Any]):
    """The SubFigure for a placed item, in its box (sx, sy, sw, sh): a
    ScaledSubFigure (render/scaled.py), so it can be drawn smaller than on
    the Plot page, and moved and scaled once its empty margins are known."""
    from esdtools.render.scaled import add_scaled_subfigure
    sub = add_scaled_subfigure(fig, fig.add_gridspec(1, 1)[0, 0],
                               float(item.get("scale") or 1.0))
    place_box(sub, W, H, item["sx"], item["sy"], item["sw"], item["sh"])
    return sub


def _move_panel_figure(fig, W: float, H: float, sub, item: Dict[str, Any]) -> None:
    """A drawn SubFigure put in the item's box at the item's scale (what is
    in it is laid out for box / scale, which stays the same)."""
    place_box(sub, W, H, item["sx"], item["sy"], item["sw"], item["sh"])
    sub.set_scale(float(item.get("scale") or 1.0))


def measure_trim(fig, sub) -> List[float]:
    """A drawn SubFigure's empty margins [left, bottom, right, top], in
    inches of the figure it stands for (its box / its scale): from the
    tight box round everything drawn in it (text included). A stand-in
    (a picture of the panel) says its own, measured when it was drawn."""
    known = getattr(sub, "_cp_trim", None)
    if known is not None:
        return [float(v) for v in known]
    renderer = fig.canvas.get_renderer()
    box = sub.get_tightbbox(renderer)
    outer = sub.bbox
    if box is None or not (box.width > 0 and box.height > 0):
        return [0.0, 0.0, 0.0, 0.0]
    per_in = fig.dpi * float(getattr(sub, "_cp_scale", 1.0))
    return [float(box.x0 - outer.x0) / per_in, float(box.y0 - outer.y0) / per_in,
            float(outer.x1 - box.x1) / per_in, float(outer.y1 - box.y1) / per_in]


# The SubFigure-per-panel layout is borrowed from matplotlib's own pattern
# for figures within a figure (Figure.add_subfigure on a GridSpec slot):
#   https://matplotlib.org/stable/gallery/subplots_axes_and_figures/subfigures.html
#   https://matplotlib.org/stable/api/figure_api.html#matplotlib.figure.Figure.add_subfigure
# and the trimming of each panel's empty margins on matplotlib's tight
# bounding box (Artist.get_tightbbox, as savefig(bbox_inches="tight") uses):
#   https://matplotlib.org/stable/api/figure_api.html#matplotlib.figure.Figure.get_tightbbox
def compose(layout: Layout, panels: Dict[str, Dict[str, Any]], store,
            draw_panel=None, progress=None):
    """The multi-panel matplotlib Figure (and the problems met, as text).

    `draw_panel(panel, subfigure, w_px, h_px, bars_out=None)` draws one panel
    (by default render/figure.py's build_figure into the SubFigure, after
    reading its data) as a figure of w_px x h_px at 100 dpi: the size the
    SubFigure stands for (the Plot page's, with text as there). With a
    shared colorbar `bars_out` is a list that gets the panel's colorbars
    instead of their being placed. `progress(done, total, what)` is told as
    each panel is drawn.

    Panels are trimmed: each is drawn, the empty margins round what it drew
    are measured (measure_trim, kept with the panel as "trim"), and the
    panels are placed again by their drawn parts, so the gaps between them
    are the ones asked for. (With text as on the Plot page, a panel keeps
    the size it stands for, so it is only moved and scaled; with text at
    its size in points, one whose size changed is drawn again.)

    A shared colorbar is drawn only when every panel's first colorbar shows
    the same colors and levels as the chosen panel's (color_signature);
    otherwise none is drawn and the problems say which panels differ (a
    colorbar that is right for one panel and wrong for another would
    mislead)."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    W, H, items = placement(layout, panels)
    fig = Figure(figsize=(W, max(H, 0.1)), dpi=100.0, facecolor="white")
    FigureCanvasAgg(fig)
    shared = layout.colorbars == "shared"
    src = source_id(layout, panels) if shared else ""
    problems: List[str] = []
    bars_by_panel: Dict[str, list] = {}
    filled = [it for it in items if it["kind"] == "panel"]
    subs: Dict[str, Any] = {}
    background = None

    def draw(it, sub) -> None:
        nonlocal background
        pid = it["pid"]
        panel = panels[pid]
        if layout.outer_labels:
            panel = _with_outer_labels(panel, outer_sides_at(items, it))
        bars: Optional[list] = [] if shared else None
        w_px, h_px = int(round(it["vw"] * 100)), int(round(it["vh"] * 100))
        try:
            if draw_panel is not None:
                draw_panel(panel, sub, w_px, h_px, bars_out=bars)
            else:
                _draw_panel(panel, sub, w_px, h_px, store, bars)
        except Exception as exc:              # noqa: BLE001 - said, the rest still drawn
            problems.append(f"{panel.get('name', 'panel')}: {exc}")
            sub.text(0.5, 0.5, f"{panel.get('name', 'panel')}\ncouldn't be drawn",
                     ha="center", va="center", fontsize=9, color="#A33")
        if bars:
            bars_by_panel[pid] = bars
        # The panels' empty margins may overlap their neighbours: see-through,
        # on the figure's own background (the first panel's).
        if background is None:
            background = sub.get_facecolor()
        sub.set_facecolor("none")

    for it in filled:
        if progress is not None:
            progress(it["n"], len(filled), f"Drawing {panels[it['pid']].get('name', 'panel')}")
        sub = subs[it["key"]] = add_panel_figure(fig, W, H, it)
        draw(it, sub)
    if background is not None:
        fig.set_facecolor(background)

    # Trim: measure what each panel drew, and place them again by that.
    if filled:
        try:
            fig.canvas.draw()
            for it in filled:
                panels[it["pid"]]["trim"] = measure_trim(fig, subs[it["key"]])
        except Exception as exc:              # noqa: BLE001 - placed untrimmed
            problems.append(f"Couldn't trim the panels' margins: {exc}")
        W, H, items = placement(layout, panels)
        fig.set_size_inches(W, max(H, 0.1))
        filled = [it for it in items if it["kind"] == "panel"]
        for it in filled:
            sub = subs[it["key"]]
            if abs(sub.bbox.width / fig.dpi / max(sub._cp_scale, 1e-9) - it["vw"]) > 0.01 or \
                    abs(sub.bbox.height / fig.dpi / max(sub._cp_scale, 1e-9) - it["vh"]) > 0.01:
                # Text at its size in points, and the panel's size changed: again.
                fig.subfigs.remove(sub)
                sub = subs[it["key"]] = add_panel_figure(fig, W, H, it)
                draw(it, sub)
            else:
                _move_panel_figure(fig, W, H, sub, it)
    if layout.letters:
        # Letters at their size in points, by each panel's drawn part.
        for it in filled:
            x, y, ha, va = it["letter"]
            fig.text(x / W, 1.0 - y / max(H, 1e-6), letter_text(it, panels, layout),
                     ha=ha, va=va, fontsize=layout.letter_size, fontweight="bold",
                     color="#111111", zorder=100)
    bar = next((it for it in items if it["kind"] == "bar"), None)
    if bar is not None:
        problems += _shared_colorbar(fig, W, H, bar, layout, panels, src, bars_by_panel)
    if progress is not None:
        progress(len(filled), len(filled), "Done")
    return fig, problems


def bar_orientation(layout: Layout, item: Dict[str, Any]) -> str:
    """The shared colorbar's way: in the grid, by where it is; moved, by its
    box's shape (taller than wide: vertical)."""
    if layout.is_free() and layout.bar_box:
        return "vertical" if item["h"] > item["w"] else "horizontal"
    return "vertical" if layout.shared_where == "right" else "horizontal"


def _draw_panel(panel: Dict[str, Any], sub, w_px: int, h_px: int, store,
                bars_out: Optional[list] = None) -> None:
    from esdtools.render.figure import build_figure
    layers, problems = panel_layers(panel, store)
    build_figure(panel.get("map") or {}, layers, w_px, h_px, 100.0,
                 panel.get("options") or {}, into=sub, bars_out=bars_out)


# ---------------------------------------------------------------------------
# Stand-ins: the preview's panels as pictures
# ---------------------------------------------------------------------------
#: How many panel pictures the preview keeps (each a few MB at most).
STAND_IN_KEEP = 48
#: A stand-in's resolution is the preview's (times the panel's scale),
#: rounded up to a multiple of this, so a slightly resized preview reuses it;
#: and at most STAND_IN_DPI_MAX.
STAND_IN_DPI_STEP = 25
STAND_IN_DPI_MAX = 400
_STAND_INS: "OrderedDict[tuple, dict]" = None  # type: ignore[assignment]
_STAND_IN_LOCK = None


def _stand_in_store():
    global _STAND_INS, _STAND_IN_LOCK
    if _STAND_INS is None:
        import threading
        _STAND_INS, _STAND_IN_LOCK = OrderedDict(), threading.Lock()
    return _STAND_INS, _STAND_IN_LOCK


def forget_stand_ins() -> None:
    """Drop every panel picture (a panel's data changed on disk, say)."""
    cache, lock = _stand_in_store()
    with lock:
        cache.clear()


def panel_key(panel: Dict[str, Any]) -> str:
    """What decides how a panel looks (not its trim, picture or name)."""
    keep = {k: v for k, v in panel.items() if k not in ("trim", "thumb", "name")}
    return json.dumps(keep, sort_keys=True, default=str)


def stand_in_dpi(preview_dpi: float, scale: float) -> int:
    """The resolution a panel's picture is drawn at: as fine as the preview
    shows it (a panel at scale 0.5 of its own size needs half the dpi)."""
    step = STAND_IN_DPI_STEP
    want = max(step, float(preview_dpi) * max(float(scale), 0.05))
    return int(min(STAND_IN_DPI_MAX, step * -(-want // step)))


def render_stand_in(panel: Dict[str, Any], w_px: int, h_px: int, dpi: int, store,
                    shared: bool = False) -> Dict[str, Any]:
    """One panel drawn on its own, as a figure of w_px x h_px at 100 dpi (its
    size on the Plot page) rendered at `dpi`, with its data thinned to what
    that shows (as the Plot page thins to the screen). Returns its picture
    (RGBA, the figure's own background see-through), its empty margins
    (inches, as measure_trim gives), its background color and, with
    `shared`, its colorbars (not drawn; for the shared colorbar)."""
    import numpy as np
    from matplotlib.backends.backend_agg import FigureCanvasAgg

    from esdtools.render.figure import build_figure
    layers, problems = panel_layers(panel, store)
    opts = dict(panel.get("options") or {}, thin=True, stride=1)
    # The thinning is worked out for the picture's own pixels.
    opts["detail_scale"] = min(1.0, max(0.05, dpi / 100.0))
    bars: Optional[list] = [] if shared else None
    fig = build_figure(panel.get("map") or {}, layers, w_px, h_px, 100.0, opts,
                       bars_out=bars)
    FigureCanvasAgg(fig)
    face = fig.get_facecolor()
    fig.patch.set_alpha(0.0)                  # its margins: see-through, as in compose
    fig.set_dpi(dpi)
    fig.canvas.draw()
    renderer = fig.canvas.get_renderer()
    W, H = fig.get_size_inches()
    box = fig.get_tightbbox(renderer)         # inches
    trim = [0.0, 0.0, 0.0, 0.0]
    if box is not None and box.width > 0 and box.height > 0:
        trim = [float(box.x0), float(box.y0), float(W - box.x1), float(H - box.y1)]
    rgba = np.asarray(fig.canvas.buffer_rgba()).copy()
    return {"rgba": rgba, "trim": trim, "face": face, "bars": bars or [],
            "problems": list(problems)}


def stand_in_drawer(store, preview_dpi: float, problems_out: Optional[list] = None):
    """A draw_panel for compose that shows each panel as its picture
    (render_stand_in), drawn once and kept (by what the panel shows, its
    size and the resolution): moving, resizing or nudging panels in the
    preview places pictures and reads and draws nothing again."""
    cache, lock = _stand_in_store()

    def draw(panel: Dict[str, Any], sub, w_px: int, h_px: int, bars_out=None) -> None:
        scale = float(getattr(sub, "_cp_scale", 1.0) or 1.0)
        dpi = stand_in_dpi(preview_dpi, scale)
        key = (panel_key(panel), int(w_px), int(h_px), dpi, bars_out is not None,
               id(store))
        with lock:
            hit = cache.get(key)
            if hit is not None:
                cache.move_to_end(key)
        if hit is None:
            hit = render_stand_in(panel, w_px, h_px, dpi, store, shared=bars_out is not None)
            with lock:
                cache[key] = hit
                while len(cache) > STAND_IN_KEEP:
                    cache.popitem(last=False)
        if problems_out is not None and hit["problems"]:
            problems_out.extend(f"{panel.get('name', 'panel')}: {p}" for p in hit["problems"])
        ax = sub.add_axes([0.0, 0.0, 1.0, 1.0])
        ax.imshow(hit["rgba"], aspect="auto", interpolation="antialiased")
        ax.set_axis_off()
        sub.set_facecolor(hit["face"])
        sub._cp_trim = list(hit["trim"])
        if bars_out is not None:
            bars_out.extend(hit["bars"])
    return draw


def save(path: str, layout: Layout, panels: Dict[str, Dict[str, Any]], store,
         fmt: str = "png", dpi: int = 300, transparent: bool = False,
         tight: bool = False, progress=None, draw_panel=None,
         strict: bool = False, stand_ins: bool = False,
         fields_as_image: bool = False) -> List[str]:
    """Draw the multi-panel figure and write it; returns the problems met.
    `strict`: a shared colorbar whose panels' colors differ stops the save
    (ColorsDiffer) rather than writing a figure without it. `stand_ins`
    (the preview): each panel as its picture, drawn at `dpi` from data
    thinned to it, and kept (stand_in_drawer). `fields_as_image` (PDF,
    SVG): the shaded fields embedded as one image at `dpi`, the rest
    vectors (as render/draw.save).

    The figure font (Settings) holds for the whole build and draw, as for a
    single figure (figure._font_context: gridline labels are made while
    drawing); the first panel's is used for all."""
    from esdtools.render.figure import _font_context
    first = next((panels[c] for c in layout.cells if c in panels), {})
    extra: List[str] = []
    if stand_ins and draw_panel is None:
        draw_panel = stand_in_drawer(store, dpi, extra)
    import warnings
    with _font_context(first.get("options") or {}), warnings.catch_warnings():
        # A stand-in's colorbar comes from the figure it was drawn in: the
        # shared colorbar made from it is right (its colors and levels).
        warnings.filterwarnings("ignore", message="Adding colorbar to a different Figure")
        fig, problems = compose(layout, panels, store, draw_panel=draw_panel,
                                progress=progress)
        problems = list(problems) + [p for p in dict.fromkeys(extra) if p not in problems]
        if fields_as_image and fmt not in ("png", "jpg", "jpeg"):
            from esdtools.render.fields import SHADED
            for artist in fig.findobj(lambda a: getattr(a, SHADED, False)):
                with warnings.catch_warnings():        # (see render/draw.save)
                    warnings.filterwarnings("ignore", message="Rasterization of")
                    artist.set_rasterized(True)
        if strict and any(p.startswith("One shared colorbar") for p in problems):
            raise ColorsDiffer(next(p for p in problems if p.startswith("One shared colorbar")))
        kwargs: Dict[str, Any] = {"dpi": int(dpi),
                                  "format": "jpeg" if fmt == "jpg" else (fmt or None)}
        if transparent and fmt != "jpg":
            fig.patch.set_alpha(0.0)
            kwargs["facecolor"] = "none"
        if tight:
            kwargs.update(bbox_inches="tight", pad_inches=0.04)
        fig.savefig(path, **kwargs)
    return problems


#: Settings that decide a filled or gridded layer's colors (copied by
#: match_colors): the colormap, the range and levels, the scaling.
def _color_keys() -> List[str]:
    from esdtools.render import defaults as D
    return ["cmap", "reverse"] + list(D._RANGE_AND_LEVELS) + list(D._NORM)


def match_colors(panels: Dict[str, Dict[str, Any]], src: str) -> List[str]:
    """Every panel's first filled or gridded layer given the colors of
    `src`'s: its colormap, range and levels, scaling, and the color range it
    held, so one colorbar is right for all. Returns the panels changed."""
    if src not in panels:
        return []

    def first_field(panel):
        for i, raw in enumerate(panel.get("layers") or []):
            if raw.get("plot_type") in ("filled", "gridded"):
                return i, raw
        return None, None

    i0, base = first_field(panels[src])
    if base is None:
        return []
    keys = _color_keys()
    settings = dict(base.get("settings") or {})
    held = (panels[src].get("held") or {}).get(str(i0))
    changed = []
    for pid, panel in panels.items():
        if pid == src:
            continue
        i, raw = first_field(panel)
        if raw is None:
            continue
        new = dict(raw.get("settings") or {})
        for k in keys:
            if k in settings:
                new[k] = copy.deepcopy(settings[k])
            else:
                new.pop(k, None)
        raw["settings"] = new
        if held is not None:
            panel.setdefault("held", {})[str(i)] = list(held)
        changed.append(pid)
    return changed


# ---------------------------------------------------------------------------
# The figure as a project of its own (.esdfig)
# ---------------------------------------------------------------------------
PROJECT_FORMAT = "ESD tools multi-panel figure"
PROJECT_VERSION = 1
PROJECT_EXT = "esdfig"
PROJECT_FILTER = "Plot Studio multi-panel figure (*.esdfig)"
#: Opening: a project, or a script exported from this page (it carries one).
PROJECT_OPEN_FILTER = ("Multi-panel figures and scripts (*.esdfig *.py);;"
                       f"{PROJECT_FILTER};;Python script (*.py);;All files (*)")
#: The name of the project block at the top of an exported script.
FIGURE_NAME = "ESDTOOLS_FIGURE"


def project_doc(panels: Sequence[Dict[str, Any]], layout: Layout, path: str,
                app_version: str = "",
                series: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    """The project written to `path`: the panels (in their order), the
    layout, and the series their members came from (core/series.py). Each
    layer's data file is kept by its full path and by its path relative to
    the project, as a .pstudio keeps them (core/plot_state.py), so a folder
    with the data and the project can be moved as a whole."""
    from esdtools.core.plot_state import _relative
    base = os.path.dirname(os.path.abspath(path)) if path else ""

    def rel(value: str) -> str:
        return _relative(value or "", base) if base else ""

    def keep_layers(layers):
        for d in layers or []:
            d["rel_path"] = rel(d.get("path"))
            mask = (d.get("processing") or {}).get("mask_file")
            if mask:
                d["rel_mask_file"] = rel(mask)
    out_panels = []
    for panel in panels:
        p = copy.deepcopy(panel)
        keep_layers(p.get("layers"))
        keep_layers((p.get("minus") or {}).get("layers"))
        out_panels.append(p)
    out_series = []
    for one in series or []:
        sr = copy.deepcopy(one)
        keep_layers((sr.get("template") or {}).get("layers"))
        for m in list(sr.get("members") or []) + list(sr.get("rows") or []):
            for change in (m.get("change") or {}).values():
                if change.get("path"):
                    change["rel_path"] = rel(change["path"])
        out_series.append(sr)
    doc = {"format": PROJECT_FORMAT, "version": PROJECT_VERSION, "app_version": app_version,
           "saved": datetime.datetime.now().isoformat(timespec="seconds"),
           "panels": out_panels, "layout": layout.to_dict()}
    if out_series:
        doc["series"] = out_series
    return doc


def write_project(path: str, doc: Dict[str, Any]) -> None:
    from esdtools.core.plot_state import write
    write(path, doc)


def read_project(path: str, series_out: Optional[list] = None
                 ) -> Tuple[List[Dict[str, Any]], Layout, List[str]]:
    """(panels, layout, notes) from a .esdfig, or from a script exported from
    the Multi-panel page; a data file that moved is looked for relative to
    the project and beside it. Raises plot_state.StateError."""
    from esdtools.core.plot_state import StateError, _find
    name = os.path.basename(path)
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
        if path.lower().endswith(".py"):
            doc = figure_from_script(text)
            if doc is None:
                raise StateError(f"{name} wasn't exported from the Multi-panel page "
                                 f"(it has no {FIGURE_NAME} block)")
        else:
            doc = json.loads(text)
    except (OSError, ValueError) as exc:
        raise StateError(f"couldn't read {name}: {exc}") from exc
    if not isinstance(doc, dict) or doc.get("format") != PROJECT_FORMAT:
        raise StateError(f"{name} isn't a Plot Studio multi-panel figure")
    if int(doc.get("version", 0)) > PROJECT_VERSION:
        raise StateError(f"{name} was saved by a newer Plot Studio")
    base = os.path.dirname(os.path.abspath(path))
    notes: List[str] = []
    panels = []
    for raw in doc.get("panels") or []:
        panel = normalize_panel(raw)
        if panel is None:
            continue
        pairs = [(panel["layers"], raw.get("layers") or [], "")]
        if panel.get("minus"):
            pairs.append((panel["minus"]["layers"], (raw.get("minus") or {}).get("layers") or [],
                          " (its reference)"))
        for layers, raws, extra in pairs:
            for i, (d, src) in enumerate(zip(layers, raws, strict=False)):
                what = f"{panel['name']}{extra}, layer {i + 1}"
                d["path"] = _find(d.get("path") or "", src.get("rel_path", ""), base, notes,
                                  what)
                proc = d.get("processing")
                if isinstance(proc, dict) and proc.get("mask_file"):
                    proc["mask_file"] = _find(proc["mask_file"], src.get("rel_mask_file", ""),
                                              base, notes, f"the mask of {what}")
                d.pop("rel_path", None)
                d.pop("rel_mask_file", None)
        panels.append(panel)
    if series_out is not None:
        from esdtools.core import series as SR
        for raw in doc.get("series") or []:
            one = SR.normalize_series(raw)
            if one is None:
                continue
            for i, (d, src) in enumerate(zip(one["template"]["layers"],
                                             (raw.get("template") or {}).get("layers") or [], strict=False)):
                what = f"{one['name']} (template), layer {i + 1}"
                d["path"] = _find(d.get("path") or "", src.get("rel_path", ""), base, notes,
                                  what)
                d.pop("rel_path", None)
                d.pop("rel_mask_file", None)
            raw_members = {str(r.get("key")): r
                           for r in list(raw.get("members") or []) + list(raw.get("rows") or [])
                           if isinstance(r, dict)}
            for m in list(one["members"]) + list(one.get("rows") or []):
                raw_m = raw_members.get(m["key"], {})
                for pos, change in m["change"].items():
                    if change.get("path"):
                        rel_path = ((raw_m.get("change") or {}).get(pos) or {}).get("rel_path", "")
                        change["path"] = _find(change["path"], rel_path, base, notes,
                                               f"{one['name']} · {m['label']}")
                        change.pop("rel_path", None)
            series_out.append(one)
    layout = Layout.from_dict(doc.get("layout"))
    ids = {p["id"] for p in panels}
    layout.cells = [c if c in ids else "" for c in layout.cells]
    return panels, layout, notes


def figure_block(doc: Dict[str, Any]) -> List[str]:
    """The lines that carry a project at the top of an exported script."""
    from esdtools.core.plot_state import state_block, STATE_NAME
    return [line.replace(STATE_NAME, FIGURE_NAME, 1) if i == 0 else line
            for i, line in enumerate(state_block(doc))]


def figure_from_script(text: str) -> Optional[Dict[str, Any]]:
    """The project carried by an exported script, or None."""
    from esdtools.core.plot_state import state_from_script, STATE_NAME
    if FIGURE_NAME not in text:
        return None
    return state_from_script(text.replace(FIGURE_NAME, STATE_NAME))
