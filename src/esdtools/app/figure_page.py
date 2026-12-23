"""
figure_page.py

The Multi-panel page: several plots in one figure (render/composer.py).

The figure is shown large, on the left, drawn again by itself a moment after
each change: pick up a panel (or the shared colorbar) and put it anywhere,
drag its corner or edges to resize it, over a grid it snaps to (shown or
not, its spacing set). The settings are in a column on the right:

    Panels        plots kept with "＋ Add to figure" on the Plot page: their
                  recipe (layers, map, figure options), redrawn at the end;
                  a small picture of each; rename, open on the Plot page
                  (where "⟳ Update panel" puts it back in its place), remove
    Series        figures in bulk (core/series.py, "Make a series…" on the
                  Plot page): a series' members are listed together under
                  a heading with Edit template (opens the template on the
                  Plot page, where "⟳ Update all" makes every member again),
                  Members… (add or take out members), Save each as a file…
                  and Remove series
    Layout        rows and columns, which panel goes in which cell, the
                  figure's width (journal column widths, or any), the space
                  between panels across and down (each panel trimmed of its
                  empty margins), panel letters (a), (b), ... and where they
                  go; colorbars (each panel its own, or one shared, with a
                  check that the panels' colors agree and a button to make
                  them agree); gridline labels on the outer edges only; text
                  as on the Plot page or at its size in points
    Save          PNG, PDF, SVG or JPEG, resolution, tight margins; or a
                  runnable Python script of the whole figure
                  (export/figure_code.py)
    Project       the panels and layout as a file of their own (.esdfig)

Drawing happens on a thread of its own (ui/background.py), so the window
keeps working. The panels and the layout are kept with a saved plot
(.pstudio) and over a restart.
"""
from __future__ import annotations

import base64
import os
from typing import Any, Dict, List, Optional, Tuple

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QSizePolicy, QVBoxLayout, QWidget,
)

from esdtools.app.cp_citation import APP_VERSION
from esdtools.app.movie_page import BUTTON_GAP, SETTINGS, card, muted, spin
from esdtools.render import composer
from esdtools.ui import theme as T
from esdtools.ui.widgets import (
    DangerButton, GhostButton, InfoPanel, PrimaryButton, SegmentedControl, Switch, confirm,
)

#: Save: format key -> (button text, file extension, raster?)
FORMATS = {"png": ("PNG", "png", True), "pdf": ("PDF", "pdf", False),
           "svg": ("SVG", "svg", False), "jpg": ("JPEG", "jpg", True)}
THUMB_W = 132
PREVIEW_DPI_MIN, PREVIEW_DPI_MAX = 30, 220
#: The settings column's width (pixels); the figure takes the rest.
SIDE_W = 450
#: Drawn again this long (ms) after the last change.
REDRAW_DELAY_MS = 450
#: The grid's lines over the figure: a faint blue, seen on white and on maps.
GRID_COLOR = (127, 166, 224, 110)


def pixmap_from_b64(data: str) -> Optional[QPixmap]:
    if not data:
        return None
    pm = QPixmap()
    try:
        ok = pm.loadFromData(base64.b64decode(data), "PNG")
    except Exception:                              # noqa: BLE001 - no picture then
        return None
    return pm if ok else None


class PanelRow(QFrame):
    """One kept panel: its picture, its name (editable), Open and Remove."""

    renamed = Signal(str, str)              # id, name
    openRequested = Signal(str)
    removeRequested = Signal(str)
    #: A series member changed on its own: made from the template again.
    followRequested = Signal(str)

    def __init__(self, panel: Dict[str, Any], parent=None, series_name: str = ""):
        super().__init__(parent)
        self.pid = panel["id"]
        self.setObjectName("Card")
        lay = QHBoxLayout(self)
        lay.setContentsMargins(8, 6, 8, 6)
        lay.setSpacing(10)
        self.thumb = QLabel()
        self.thumb.setFixedSize(THUMB_W, int(THUMB_W * 0.62))
        self.thumb.setAlignment(Qt.AlignCenter)
        pm = pixmap_from_b64(panel.get("thumb", ""))
        if pm is not None:
            self.thumb.setPixmap(pm.scaled(THUMB_W, int(THUMB_W * 0.62), Qt.KeepAspectRatio,
                                           Qt.SmoothTransformation))
        else:
            self.thumb.setText("(no picture)")
        lay.addWidget(self.thumb)
        col = QVBoxLayout()
        col.setSpacing(6)
        self.name = QLineEdit(panel.get("name", "Panel"))
        self.name.setFixedHeight(T.CTRL_H)
        self.name.setToolTip("The panel's name (only here, not drawn)")
        self.name.editingFinished.connect(
            lambda: self.renamed.emit(self.pid, self.name.text().strip() or "Panel"))
        col.addWidget(self.name)
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP)
        self.open_btn = GhostButton("Open on the Plot page")
        self.open_btn.setToolTip("Load this panel's layers, map and figure on the Plot page, "
                                 "to change it; there, ⟳ Update panel puts it back here, "
                                 "in its place")
        self.open_btn.clicked.connect(lambda *_: self.openRequested.emit(self.pid))
        self.remove_btn = DangerButton("Remove")
        self.remove_btn.clicked.connect(lambda *_: self.removeRequested.emit(self.pid))
        row.addWidget(self.open_btn)
        row.addWidget(self.remove_btn)
        row.addStretch(1)
        col.addLayout(row)
        # A member of a series: which, and whether it was changed on its own
        # (then updating the series from its template leaves it as it is).
        member = ""
        if panel.get("series"):
            member = f"Member of “{series_name or 'a series'}”"
            if panel.get("own"):
                member += " · changed on its own: Update all leaves it as it is"
        self.member_note = muted(member)
        self.member_note.setVisible(bool(member))
        col.addWidget(self.member_note)
        self.follow_btn = GhostButton("Follow the template again")
        self.follow_btn.setFixedHeight(30)
        self.follow_btn.setToolTip("Make this member again from the series' template, as the "
                                   "others are: what was changed on its own goes, and Update "
                                   "all changes it with the rest from then on")
        self.follow_btn.clicked.connect(lambda *_: self.followRequested.emit(self.pid))
        self.follow_btn.setVisible(bool(panel.get("series") and panel.get("own")))
        col.addWidget(self.follow_btn, 0, Qt.AlignLeft)
        self.editing_note = muted("Open on the Plot page: ⟳ Update panel there puts it back "
                                  "here, in its place.")
        self.editing_note.setVisible(False)
        col.addWidget(self.editing_note)
        lay.addLayout(col, 1)

    def set_editing(self, on: bool) -> None:
        """Marked as the panel open on the Plot page to be changed."""
        self.editing_note.setVisible(bool(on))
        self.open_btn.setText("Open again on the Plot page" if on else "Open on the Plot page")


class SeriesHeader(QFrame):
    """A series' heading in the Panels list (its members' rows follow it):
    its name and kind, how many members, and what can be done with it."""

    editRequested = Signal(str)             # series id
    membersRequested = Signal(str)
    filesRequested = Signal(str)
    removeRequested = Signal(str)
    renamed = Signal(str, str)              # id, name

    @staticmethod
    def describe(series: Dict[str, Any], count: int, own: int = 0) -> str:
        """"Seasons and the annual mean × files: 5 × 2 panels · minus “obs” ·
        colors: one range for all"."""
        from esdtools.core import series as SR
        n = len(SR.cells(series))
        what = SR.KINDS.get(series.get("kind", ""), "")
        size = f"{n}"
        if series.get("rows"):
            what += f" × {SR.KIND_WORDS.get(series.get('row_kind', ''), '')}"
            size = f"{len(series['members'])} × {len(series['rows'])}"
        shown = f"{count} of {size}" if count != n else size
        out = f"{what}: {shown} panel{'s' if n != 1 else ''}"
        minus = series.get("minus") or {}
        if minus.get("key"):
            pool = series.get("rows") if minus.get("axis") == "rows" else series.get("members")
            ref = next((m.get("label", "") for m in pool or [] if m["key"] == minus["key"]), "")
            out += f" · minus “{ref}”"
        out += f" · colors: {SR.COLOR_MODES.get(series.get('colors', 'span'), '').lower()}"
        if own:
            out += f" · {own} changed on {'its' if own == 1 else 'their'} own"
        return out

    def __init__(self, series: Dict[str, Any], count: int, parent=None, own: int = 0):
        super().__init__(parent)
        self.sid = series["id"]
        self.setObjectName("Card")
        col = QVBoxLayout(self)
        col.setContentsMargins(10, 8, 10, 8)
        col.setSpacing(6)
        top = QHBoxLayout()
        top.setSpacing(BUTTON_GAP)
        tag = QLabel("Series")
        tag.setObjectName("FieldLabel")
        top.addWidget(tag)
        self.name = QLineEdit(series.get("name", "Series"))
        self.name.setFixedHeight(T.CTRL_H)
        self.name.setToolTip("The series' name (here, and in file names as {series})")
        self.name.editingFinished.connect(
            lambda: self.renamed.emit(self.sid, self.name.text().strip() or "Series"))
        top.addWidget(self.name, 1)
        col.addLayout(top)
        self.info = muted(self.describe(series, count, own))
        col.addWidget(self.info)
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP)
        self.edit_btn = GhostButton("Edit template")
        self.edit_btn.setToolTip("Open the plot the members are made from on the Plot page; "
                                 "change it there (colors, titles, map...), then ⟳ Update all "
                                 "makes every member again, each in its place")
        self.edit_btn.clicked.connect(lambda *_: self.editRequested.emit(self.sid))
        self.members_btn = GhostButton("Members")
        self.members_btn.setToolTip("Add members to the series or take some out (and change "
                                    "how they share colors and show their names)")
        self.members_btn.clicked.connect(lambda *_: self.membersRequested.emit(self.sid))
        self.files_btn = GhostButton("Save each as a file", "export")
        self.files_btn.setToolTip("Every member as a figure file of its own, in a folder, "
                                  "named after the member")
        self.files_btn.clicked.connect(lambda *_: self.filesRequested.emit(self.sid))
        self.remove_btn = DangerButton("Remove series")
        self.remove_btn.setToolTip("Take every member of the series out of the figure")
        self.remove_btn.clicked.connect(lambda *_: self.removeRequested.emit(self.sid))
        for b in (self.edit_btn, self.members_btn, self.files_btn, self.remove_btn):
            b.setFixedHeight(30)
            row.addWidget(b)
        row.addStretch(1)
        col.addLayout(row)
        self.editing_note = muted("Its template is open on the Plot page: ⟳ Update all there "
                                  "makes every member again.")
        self.editing_note.setVisible(False)
        col.addWidget(self.editing_note)

    def set_editing(self, on: bool) -> None:
        self.editing_note.setVisible(bool(on))


class PreviewCanvas(QLabel):
    """The figure's preview, where each panel and the shared colorbar can be
    picked up and put anywhere, or made bigger or smaller.

    Over a panel the pointer becomes a four-way arrow (move) and its outline
    shows; near its bottom-right corner, or its right or bottom edge, a
    two-way arrow (resize). While dragging, the panel's picture follows the
    pointer, its edges snapping onto the other panels' (composer.snap), so
    panels line up; on release `changed(key, [x, y, w, h])` (inches) is
    sent, and the page draws the preview again with it there.

    The interaction is borrowed from the usual drag-to-move, drag-the-corner
    -to-resize of drawing programs, made with Qt's mouse events (mouse
    tracking on, https://doc.qt.io/qt-6/qwidget.html#mouseTracking-prop),
    its cursor shapes (https://doc.qt.io/qt-6/qt.html#CursorShape-enum),
    and QPainter drawing a copy of the panel's part of the picture
    (QPixmap.copy, https://doc.qt.io/qt-6/qpixmap.html#copy) where it goes.

    A click selects a panel (or the colorbar); the arrow keys then nudge it
    (NUDGE_MM a press, Shift: NUDGE_BIG_MM), the picture moving at once and
    the figure drawn again a moment after the last press (Qt's key events,
    https://doc.qt.io/qt-6/qwidget.html#keyPressEvent, with the keyboard
    focus taken on a click). Esc lets go of it."""

    changed = Signal(str, object)
    #: How near (pixels) to an edge or corner the pointer resizes.
    EDGE_PX = 8
    #: How far (mm) an arrow key nudges the selected panel; with Shift.
    NUDGE_MM = 0.5
    NUDGE_BIG_MM = 5.0
    #: The figure is drawn again this long (ms) after the last nudge.
    NUDGE_DELAY_MS = 450

    def __init__(self, parent=None):
        super().__init__(parent)
        # At the top, in the middle across: the room below is for moving
        # panels down (the figure grows).
        self.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.setMouseTracking(True)
        self.items: List[Dict[str, Any]] = []
        self.inches = (0.0, 0.0)
        self.pm_size = (0, 0)
        self._pm = None
        self._pm_full = None
        #: The grid's spacing (inches; 0: no grid).
        self.grid = 0.0
        self._hover: Optional[Dict[str, Any]] = None
        self._drag: Optional[Dict[str, Any]] = None   # item, mode, start, box
        #: The panel (or colorbar) clicked last: the arrow keys move it.
        self.selected_key = ""
        self._nudge: Optional[Dict[str, Any]] = None  # item, box (not yet drawn)
        self.setFocusPolicy(Qt.ClickFocus)
        from PySide6.QtCore import QTimer
        self._nudge_timer = QTimer(self)
        self._nudge_timer.setSingleShot(True)
        self._nudge_timer.setInterval(self.NUDGE_DELAY_MS)
        self._nudge_timer.timeout.connect(self._nudged)

    def set_figure(self, pixmap, w_in: float, h_in: float,
                   items: List[Dict[str, Any]]) -> None:
        """Show `pixmap`, a picture of a figure w_in x h_in inches holding
        `items` (composer.placement's)."""
        self._pm_full = pixmap
        self.inches = (float(w_in), float(h_in))
        self.items = [dict(it) for it in items]
        self._drag = self._hover = None
        n = self._nudge
        if n is not None:
            # Until the figure drawn with the nudge arrives (one already being
            # drawn may come first), the nudged picture stays where it went.
            now = next((it for it in self.items if it.get("key") == n["item"].get("key")), None)
            arrived = now is not None and all(abs(a - b) < 1e-3
                                              for a, b in zip(self._box(now), n["box"], strict=True))
            if now is None or arrived or n.get("waits", 0) >= 2:
                self._nudge = None
            else:
                n["item"] = now
                if n.get("sent"):
                    n["waits"] = n.get("waits", 0) + 1
        if self.selected() is None:
            self.selected_key = ""
        self._fit_pixmap()

    def _fit_pixmap(self) -> None:
        """The picture as big as fits the area (it was drawn to fit; after the
        window is resized, scaled to fit again until it is drawn anew)."""
        pm = self._pm_full
        if pm is None:
            return
        try:
            w, h = int(pm.width()), int(pm.height())
            room_w, room_h = self.room()
            if w > room_w or h > room_h or (w < room_w * 0.8 and h < room_h * 0.8):
                pm = pm.scaled(room_w, room_h, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        except Exception:                      # noqa: BLE001 - as it is
            pass
        self.setPixmap(pm)
        self._pm = pm
        self.pm_size = (int(pm.width()), int(pm.height()))
        self.update()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit_pixmap()

    def set_grid(self, step_in: float) -> None:
        """A grid every `step_in` inches over the figure (0: none); moved and
        resized panels snap to its lines."""
        self.grid = max(0.0, float(step_in))
        self.update()

    def room(self) -> Tuple[int, int]:
        """The pixels the picture may take."""
        # A little room left below the figure, to move panels down into.
        return max(50, self.width() - 8), max(50, int(self.height() * 0.88))

    def clear_figure(self) -> None:
        self.clear()
        self.items, self.pm_size, self._pm, self._pm_full = [], (0, 0), None, None
        self._drag = self._hover = self._nudge = None
        self.selected_key = ""

    # -- the arrow keys -----------------------------------------------------------------
    def selected(self) -> Optional[Dict[str, Any]]:
        return next((it for it in self.items if it.get("key") == self.selected_key), None)

    def nudge(self, dx_mm: float, dy_mm: float) -> bool:
        """Move the selected panel (or colorbar) by (dx, dy) mm, right and
        down; drawn again a moment after the last nudge. False: none selected."""
        it = self.selected()
        if it is None:
            return False
        if self._nudge is None or self._nudge["item"].get("key") != it.get("key"):
            self._nudge = {"item": it, "box": self._box(it)}
        box = list(self._nudge["box"])
        box[0] += dx_mm / composer.MM_PER_IN
        box[1] += dy_mm / composer.MM_PER_IN
        self._nudge["box"] = box
        self._nudge_timer.start()
        self.update()
        return True

    def _nudged(self) -> None:
        n = self._nudge
        if n is None:
            return
        if any(abs(a - b) > 1e-6 for a, b in zip(n["box"], self._box(n["item"]), strict=True)):
            n["sent"] = True
            self.changed.emit(n["item"]["key"], list(n["box"]))
        else:
            self._nudge = None

    def keyPressEvent(self, event):
        key = event.key()
        step = self.NUDGE_MM
        try:
            if event.modifiers() & Qt.ShiftModifier:
                step = self.NUDGE_BIG_MM
        except TypeError:                      # noqa: PERF203 - no modifiers to read
            pass
        moves = {Qt.Key_Left: (-step, 0.0), Qt.Key_Right: (step, 0.0),
                 Qt.Key_Up: (0.0, -step), Qt.Key_Down: (0.0, step)}
        if key in moves and self.nudge(*moves[key]):
            event.accept()
            return
        if key == Qt.Key_Escape and self.selected_key:
            self.selected_key = ""
            self.update()
            event.accept()
            return
        super().keyPressEvent(event)

    # -- pixels <-> inches -------------------------------------------------------------
    def _frame(self):
        """(left, top, pixels per inch) of the picture in the widget."""
        pw, ph = self.pm_size
        if not pw or not self.inches[0]:
            return None
        return ((self.width() - pw) / 2.0, 0.0, pw / self.inches[0])

    def to_inches(self, x: float, y: float):
        f = self._frame()
        if f is None:
            return None
        ox, oy, k = f
        return ((x - ox) / k, (y - oy) / k)

    def box_pixels(self, box) -> Tuple[float, float, float, float]:
        """A box [x, y, w, h] (inches) in widget pixels."""
        f = self._frame()
        if f is None:
            return (0.0, 0.0, 0.0, 0.0)
        ox, oy, k = f
        x, y, w, h = box
        return (ox + x * k, oy + y * k, w * k, h * k)

    @staticmethod
    def _box(it) -> List[float]:
        return [it["x"], it["y"], it["w"], it["h"]]

    def hit(self, x: float, y: float):
        """(item, mode) under (x, y) (widget pixels): mode "move", or
        "resize", "resize_w", "resize_h" near the corner or right or bottom
        edge; (None, "") over nothing. The colorbar and later panels are on
        top."""
        for it in reversed(self.items):
            bx, by, bw, bh = self.box_pixels(self._box(it))
            e = self.EDGE_PX
            if not (bx - 2 <= x <= bx + bw + e / 2 and by - 2 <= y <= by + bh + e / 2):
                continue
            near_r = abs(x - (bx + bw)) <= e
            near_b = abs(y - (by + bh)) <= e
            if near_r and near_b:
                return it, "resize"
            if near_r:
                return it, "resize_w"
            if near_b:
                return it, "resize_h"
            if x <= bx + bw and y <= by + bh:
                return it, "move"
        return None, ""

    _CURSORS = {"move": "SizeAllCursor", "resize": "SizeFDiagCursor",
                "resize_w": "SizeHorCursor", "resize_h": "SizeVerCursor"}

    # -- the mouse -------------------------------------------------------------------
    @staticmethod
    def _xy(event):
        p = event.position() if hasattr(event, "position") else event.pos()
        return float(p.x()), float(p.y())

    def press(self, x: float, y: float) -> bool:
        it, mode = self.hit(x, y)
        at = self.to_inches(x, y)
        if it is None or at is None:
            if self.selected_key:
                self.selected_key = ""
                self.update()
            return False
        if self._nudge is not None:            # a pending nudge: drawn now
            self._nudge_timer.stop()
            self._nudged()
        self.selected_key = str(it.get("key") or "")
        self.setFocus()
        self._drag = {"item": it, "mode": mode, "start": at, "box": self._box(it)}
        return True

    def _dragged_box(self, x: float, y: float) -> Optional[List[float]]:
        d = self._drag
        at = self.to_inches(x, y)
        if d is None or at is None:
            return None
        dx, dy = at[0] - d["start"][0], at[1] - d["start"][1]
        bx, by, bw, bh = self._box(d["item"])
        least = composer.MIN_BAR_IN if d["item"]["kind"] == "bar" else composer.MIN_PANEL_IN
        if d["mode"] == "move":
            box = [bx + dx, by + dy, bw, bh]
        else:
            if d["mode"] in ("resize", "resize_w"):
                bw = max(least, bw + dx)
            if d["mode"] in ("resize", "resize_h"):
                bh = max(least, bh + dy)
            if d["mode"] == "resize" and d["item"]["kind"] == "panel":
                # A panel keeps its shape from the corner (a map's shape is the map's).
                k = max(bw / max(d["item"]["w"], 1e-9), bh / max(d["item"]["h"], 1e-9))
                bw, bh = d["item"]["w"] * k, d["item"]["h"] * k
            box = [bx, by, bw, bh]
        others = [self._box(o) for o in self.items if o is not d["item"]]
        return composer.snap(box, others, self.inches[0], resizing=d["mode"] != "move",
                             grid=self.grid)

    def move(self, x: float, y: float) -> None:
        if self._drag is not None:
            box = self._dragged_box(x, y)
            if box is not None:
                self._drag["box"] = box
        else:
            it, mode = self.hit(x, y)
            if it is not None:
                self.setCursor(getattr(Qt, self._CURSORS[mode]))
            elif self._hover is not None:
                self.unsetCursor()
            self._hover = it
        self.update()

    def release(self) -> None:
        d, self._drag = self._drag, None
        self.update()
        if d is None:
            return
        if any(abs(a - b) > 1e-3 for a, b in zip(d["box"], self._box(d["item"]), strict=True)):
            self.changed.emit(d["item"]["key"], list(d["box"]))

    def mousePressEvent(self, event):
        if not self.press(*self._xy(event)):
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        self.move(*self._xy(event))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        self.release()
        super().mouseReleaseEvent(event)

    def leaveEvent(self, event):
        if self._drag is None and self._hover is not None:
            self._hover = None
            self.unsetCursor()
            self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self._frame() is None:
            return
        if self.grid > 0:
            self._paint_grid()
        d = self._drag if self._drag is not None else self._nudge
        it = d["item"] if d is not None else (self._hover or self.selected())
        if it is None:
            return
        painter = QPainter(self)
        accent = QColor(T.ACCENT)
        if d is not None and self._pm is not None:
            # The panel's part of the picture, drawn where it is going.
            ox, oy, _k = self._frame()
            sx, sy, sw, sh = self.box_pixels(self._box(it))
            part = self._pm.copy(int(sx - ox), int(sy - oy), int(sw), int(sh))
            painter.setOpacity(0.35)
            painter.fillRect(int(sx), int(sy), int(sw), int(sh), QColor("#FFFFFF"))
            painter.setOpacity(0.85)
            nx, ny, nw, nh = self.box_pixels(d["box"])
            painter.drawPixmap(int(nx), int(ny), int(nw), int(nh), part)
            painter.setOpacity(1.0)
            box = (nx, ny, nw, nh)
        else:
            box = self.box_pixels(self._box(it))
        pen = QPen(accent)
        pen.setWidth(2)
        if d is None and it.get("key") != self.selected_key:
            pen.setStyle(Qt.DashLine)          # hovered; the selected one: solid
        painter.setPen(pen)
        x, y, w, h = (int(round(v)) for v in box)
        painter.drawRect(x, y, w, h)
        # The resize corner.
        painter.fillRect(x + w - 5, y + h - 5, 10, 10, accent)
        painter.end()

    def grid_lines(self) -> Tuple[List[float], List[float]]:
        """The grid's lines (widget pixels): across (x) and down (y), over
        the figure and a little past its bottom (room to move panels to)."""
        f = self._frame()
        if f is None or self.grid <= 0:
            return [], []
        ox, oy, k = f
        step = self.grid * k
        if step < 4:                           # too dense to see: none
            return [], []
        w_px = self.inches[0] * k
        bottom = self.height()
        xs = [ox + i * step for i in range(int(w_px / step) + 1)]
        ys = [oy + i * step for i in range(int(max(0.0, bottom - oy) / step) + 1)]
        return xs, ys

    def _paint_grid(self) -> None:
        f = self._frame()
        xs, ys = self.grid_lines()
        if f is None or not xs:
            return
        ox, oy, k = f
        painter = QPainter(self)
        pen = QPen(QColor(*GRID_COLOR))
        pen.setWidth(1)
        painter.setPen(pen)
        right = int(round(ox + self.inches[0] * k))
        bottom = self.height()
        for x in xs:
            painter.drawLine(int(round(x)), int(oy), int(round(x)), bottom)
        for y in ys:
            painter.drawLine(int(ox), int(round(y)), right, int(round(y)))
        painter.end()


class FigurePage(QWidget):
    """Several plots in one figure (see the module)."""

    #: Open a panel on the Plot page (the window does it).
    openPanelRequested = Signal(object)
    #: The panel open on the Plot page is gone (removed): no more updating it.
    editingEnded = Signal()
    #: A series' heading: Edit template, Members…, Save each as a file… (the
    #: window does them: they need the Plot page, a window, a thread).
    editSeriesRequested = Signal(str)
    seriesMembersRequested = Signal(str)
    seriesFilesRequested = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.store = None
        self.panels: Dict[str, Dict[str, Any]] = {}
        self.order: List[str] = []
        #: The series the panels came from (core/series.py), by id.
        self.series: Dict[str, Dict[str, Any]] = {}
        #: The series whose template is open on the Plot page ("": none).
        self.editing_series = ""
        self.layout_ = composer.Layout(rows=1, cols=2)
        self._rendering = False
        settings = QSettings(*SETTINGS)

        col, arrange = self._scaffold()

        # -- panels ----------------------------------------------------------------
        lay = card(col, "layers", "Panels")
        self.empty_note = muted("No panels yet. On the Plot page, set up a plot and click "
                                "＋ Add to figure; it is kept here as it is (data, map, "
                                "titles and colors), and drawn again when the figure is made.")
        lay.addWidget(self.empty_note)
        self.rows_box = QVBoxLayout()
        self.rows_box.setSpacing(8)
        lay.addLayout(self.rows_box)
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP)
        self.open_project_btn = GhostButton("Open project", "folder")
        self.open_project_btn.setFixedHeight(T.CTRL_H)
        self.open_project_btn.setToolTip("Open a multi-panel figure saved before (.esdfig), or a "
                                         "script exported from this page (it carries one)")
        self.open_project_btn.clicked.connect(lambda *_: self.open_project())
        self.save_project_btn = GhostButton("Save project", "file")
        self.save_project_btn.setFixedHeight(T.CTRL_H)
        self.save_project_btn.setToolTip("Keep the panels and the layout as a file of their own "
                                         "(.esdfig), to open and change later. The data files "
                                         "are kept by their place, as a .pstudio keeps them.")
        self.save_project_btn.clicked.connect(lambda *_: self.save_project())
        row.addWidget(self.open_project_btn)
        row.addWidget(self.save_project_btn)
        row.addStretch(1)
        self.remove_all_btn = DangerButton("Remove all", "trash")
        self.remove_all_btn.setFixedHeight(T.CTRL_H)
        self.remove_all_btn.setToolTip("Take every panel out of the multi-panel figure "
                                       "(you're asked first).")
        self.remove_all_btn.clicked.connect(lambda *_: self.remove_all())
        row.addWidget(self.remove_all_btn)
        lay.addLayout(row)

        # -- layout --------------------------------------------------------------------
        lay = card(col, "tiles", "Layout")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.rows_spin = spin(1, composer.MAX_ROWS, 1, width=90)
        self.cols_spin = spin(1, composer.MAX_COLS, 2, width=90)
        self.rows_spin.valueChanged.connect(self._on_grid_size)
        self.cols_spin.valueChanged.connect(self._on_grid_size)
        self.width_combo = QComboBox()
        for name, mm in composer.WIDTH_PRESETS_MM:
            self.width_combo.addItem(f"{name} ({mm:g} mm)", mm)
        self.width_combo.addItem("Custom", None)
        self.width_combo.setFixedHeight(T.CTRL_H)
        self.width_combo.setCurrentIndex(2)
        self.width_combo.currentIndexChanged.connect(self._on_width_choice)
        self.width_mm = QDoubleSpinBox()
        self.width_mm.setRange(composer.WIDTH_MIN_MM, composer.WIDTH_MAX_MM)
        self.width_mm.setDecimals(0)
        self.width_mm.setSuffix(" mm")
        self.width_mm.setValue(183.0)
        self.width_mm.setFixedHeight(T.CTRL_H)
        self.width_mm.setFixedWidth(110)
        self.width_mm.setKeyboardTracking(False)
        self.width_mm.valueChanged.connect(self._on_layout_value)
        self.gap_x = self._mm_box(composer.Layout().gap_x_mm,
                                  "Space between the panels side by side (their drawn "
                                  "parts: each panel is trimmed of its empty margins)")
        self.gap_y = self._mm_box(composer.Layout().gap_y_mm,
                                  "Space between one row of panels and the next (and their "
                                  "letters, when they go above)")
        gaps_row = QHBoxLayout()
        gaps_row.setSpacing(BUTTON_GAP)
        gaps_row.addWidget(QLabel("↔"))
        gaps_row.addWidget(self.gap_x)
        gaps_row.addSpacing(8)
        gaps_row.addWidget(QLabel("↕"))
        gaps_row.addWidget(self.gap_y)
        gaps_row.addStretch(1)
        width_row = QHBoxLayout()
        width_row.setSpacing(BUTTON_GAP)
        width_row.addWidget(self.width_combo)
        width_row.addWidget(self.width_mm)
        width_row.addStretch(1)
        self.letters = Switch(True)
        self.letters.toggled.connect(lambda *_: self._on_layout_value())
        self.letter_style = SegmentedControl(composer.LETTER_STYLE_NAMES, spacing=BUTTON_GAP)
        self.letter_style.set_value("paren")
        self.letter_style.changed.connect(lambda *_: self._on_layout_value())
        self.letter_size = spin(5, 30, 10, width=90)
        self.letter_size.setSuffix(" pt")
        self.letter_size.valueChanged.connect(lambda *_: self._on_layout_value())
        letters_row = QHBoxLayout()
        letters_row.setSpacing(BUTTON_GAP)
        letters_row.addWidget(self.letters)
        letters_row.addWidget(self.letter_style)
        letters_row.addWidget(self.letter_size)
        letters_row.addStretch(1)
        self.letter_place = SegmentedControl(composer.LETTER_PLACES, spacing=BUTTON_GAP)
        self.letter_place.set_value("above")
        self.letter_place.setToolTip("Where each letter goes by its panel's top-left corner: "
                                     "above it, to its left, or inside the panel")
        self.letter_place.changed.connect(lambda *_: self._on_layout_value())
        # Colorbars: each panel its own, or one shared (step 2).
        self.cbar_mode = SegmentedControl(composer.COLORBAR_MODES, spacing=BUTTON_GAP)
        self.cbar_mode.set_value("each")
        self.cbar_mode.changed.connect(lambda *_: self._on_layout_value())
        self.cbar_place = SegmentedControl(composer.SHARED_PLACES, spacing=BUTTON_GAP)
        self.cbar_place.set_value("bottom")
        self.cbar_place.changed.connect(lambda *_: self._on_layout_value())
        cbar_row = QHBoxLayout()
        cbar_row.setSpacing(BUTTON_GAP)
        cbar_row.addWidget(self.cbar_mode)
        cbar_row.addWidget(self.cbar_place)
        cbar_row.addStretch(1)
        self.cbar_source = QComboBox()
        self.cbar_source.setFixedHeight(T.CTRL_H)
        self.cbar_source.setToolTip("The panel whose colors and levels the shared colorbar "
                                    "shows. Every other panel must use the same.")
        self.cbar_source.currentIndexChanged.connect(lambda *_: self._on_layout_value())
        self.match_btn = GhostButton("Use these colors for all", "palette")
        self.match_btn.setFixedHeight(T.CTRL_H)
        self.match_btn.setToolTip("Give every panel's first filled or gridded layer this "
                                  "panel's colormap, range, levels and scaling, so one "
                                  "colorbar is right for all of them.")
        self.match_btn.clicked.connect(lambda *_: self.match_colors())
        source_row = QHBoxLayout()
        source_row.setSpacing(BUTTON_GAP)
        source_row.addWidget(self.cbar_source)
        source_row.addWidget(self.match_btn)
        source_row.addStretch(1)
        self.outer_labels = Switch(False, "Gridline labels only along the figure's outer "
                                          "edges: a side that faces another panel has none.")
        self.outer_labels.toggled.connect(lambda *_: self._on_layout_value())
        outer_row = QHBoxLayout()
        outer_row.setSpacing(BUTTON_GAP)
        outer_row.addWidget(self.outer_labels)
        outer_row.addWidget(muted("Outer edges only"))
        outer_row.addStretch(1)
        self.text_size = SegmentedControl(composer.TEXT_SIZES, spacing=BUTTON_GAP)
        self.text_size.set_value("screen")
        self.text_size.setToolTip(
            "As on the Plot page: each panel is drawn as it looks on the Plot page, then made "
            "as small as its place in the figure (text, lines and gaps with it, like a "
            "picture). Real size: text keeps its size in points whatever the panel's size.")
        self.text_size.changed.connect(lambda *_: self._on_layout_value())
        self.source_label = None
        for r, (text, w) in enumerate((("Rows", self.rows_spin), ("Columns", self.cols_spin),
                                       ("Width", width_row), ("Spacing", gaps_row),
                                       ("Letters", letters_row),
                                       ("Letter place", self.letter_place),
                                       ("Colorbars", cbar_row),
                                       ("Colors from", source_row),
                                       ("Grid labels", outer_row),
                                       ("Text and lines", self.text_size))):
            label = QLabel(text)
            label.setObjectName("FieldLabel")
            grid.addWidget(label, r, 0)
            if w is source_row:
                self.source_label = label
            if isinstance(w, QHBoxLayout):
                grid.addLayout(w, r, 1)
            else:
                grid.addWidget(w, r, 1, Qt.AlignLeft)
        grid.setColumnStretch(1, 1)
        lay.addLayout(grid)
        lay.addWidget(muted("Each panel is trimmed of its empty margins, so Spacing is the "
                            "space between what the panels draw. Each row is as tall as its "
                            "tallest panel at the column width. Which panel goes in which "
                            "cell:"))
        self.cells_box = QGridLayout()
        self.cells_box.setHorizontalSpacing(8)
        self.cells_box.setVerticalSpacing(8)
        lay.addLayout(self.cells_box)
        self.cell_combos: List[QComboBox] = []

        # -- the figure, to arrange (the big area on the left) ------------------------
        lay = arrange
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP + 4)
        self.preview_btn = PrimaryButton("Draw", "image", "")
        self.preview_btn.setFixedHeight(T.CTRL_H)
        self.preview_btn.setToolTip("Draw the figure again (it is drawn by itself after each "
                                    "change; this is for after the data changed)")
        self.preview_btn.clicked.connect(lambda *_: self.preview())
        row.addWidget(self.preview_btn)
        row.addSpacing(10)
        self.grid_switch = Switch(settings.value("figure_page/grid", "true") in (True, "true"),
                                  "A grid over the figure: panels moved or resized snap to "
                                  "its lines")
        self.grid_switch.toggled.connect(lambda *_: self._on_grid_view())
        row.addWidget(self.grid_switch)
        row.addWidget(QLabel("Grid"))
        self.grid_mm = self._mm_box(float(settings.value("figure_page/grid_mm", 5.0)),
                                    "The grid's spacing", lo=1.0, hi=50.0, decimals=0)
        self.grid_mm.valueChanged.disconnect()
        self.grid_mm.valueChanged.connect(lambda *_: self._on_grid_view())
        row.addWidget(self.grid_mm)
        row.addSpacing(10)
        self.reset_sizes_btn = GhostButton("Back to the grid", "tiles")
        self.reset_sizes_btn.setFixedHeight(T.CTRL_H)
        self.reset_sizes_btn.setToolTip("Every panel back in its cell of the layout's rows "
                                        "and columns, and the shared colorbar below or at the "
                                        "right")
        self.reset_sizes_btn.clicked.connect(lambda *_: self.reset_sizes())
        row.addWidget(self.reset_sizes_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.preview_label = PreviewCanvas()
        self.preview_label.setMinimumSize(240, 200)
        self.preview_label.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.preview_label.setToolTip("Drag a panel to move it; drag its corner or edge to "
                                      "resize it")
        self.preview_label.changed.connect(self._on_moved)
        lay.addWidget(self.preview_label, 1)
        lay.addWidget(muted("Pick up a panel (or the shared colorbar) and put it anywhere; "
                            "drag its bottom-right corner to make it bigger or smaller, or "
                            "an edge to stretch it. Edges snap to the grid and to the other "
                            "panels, so they line up."))
        # Drawn again by itself a moment after a change (not on every keystroke).
        from PySide6.QtCore import QTimer
        self._redraw_timer = QTimer(self)
        self._redraw_timer.setSingleShot(True)
        self._redraw_timer.setInterval(REDRAW_DELAY_MS)
        self._redraw_timer.timeout.connect(self._auto_preview)
        self.editing = ""

        # -- save ----------------------------------------------------------------------
        lay = card(col, "file", "Save")
        self.format = SegmentedControl({k: v[0] for k, v in FORMATS.items()},
                                       spacing=BUTTON_GAP)
        self.format.set_value(str(settings.value("figure_page/format", "pdf")))
        self.format.changed.connect(lambda *_: self._sync_save())
        self.dpi = SegmentedControl({"150": "150 dpi", "300": "300 dpi", "600": "600 dpi"},
                                    spacing=BUTTON_GAP)
        self.dpi.set_value(str(settings.value("figure_page/dpi", "300")))
        self.tight = Switch(settings.value("figure_page/tight", "false") in (True, "true"))
        self.fields_image = Switch(settings.value("figure_page/fields_image", "false")
                                   in (True, "true"),
                                   "PDF and SVG: the filled and gridded layers' shading as "
                                   "one image at the resolution chosen; the maps, lines, "
                                   "arrows and text stay vectors (a much smaller file)")
        self.fields_image.toggled.connect(lambda *_: self._sync_save())
        save_grid = QGridLayout()
        save_grid.setHorizontalSpacing(12)
        save_grid.setVerticalSpacing(8)
        for r, (text, w) in enumerate((("Format", self.format), ("Resolution", self.dpi),
                                       ("Tight margins", self.tight),
                                       ("Shaded fields as image", self.fields_image))):
            label = QLabel(text)
            label.setObjectName("FieldLabel")
            save_grid.addWidget(label, r, 0)
            save_grid.addWidget(w, r, 1, Qt.AlignLeft)
        save_grid.setColumnStretch(1, 1)
        lay.addLayout(save_grid)
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP + 4)
        self.save_btn = PrimaryButton("Save the figure", "export", "")
        self.save_btn.setFixedHeight(T.CTRL_H)
        self.save_btn.clicked.connect(lambda *_: self.save())
        row.addWidget(self.save_btn)
        self.script_btn = GhostButton("Export as Python script", "code")
        self.script_btn.setFixedHeight(T.CTRL_H)
        self.script_btn.setToolTip("A runnable script (xarray, matplotlib, Cartopy) that reads "
                                   "the data and draws this whole figure: each panel in a "
                                   "function of its own, laid out as here. It carries the "
                                   "project too (Open project… reads it).")
        self.script_btn.clicked.connect(lambda *_: self.export_script())
        row.addWidget(self.script_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.status = InfoPanel()
        self.status.setVisible(False)
        lay.addWidget(self.status)
        col.addStretch(1)

        self._rebuild_rows()
        self._rebuild_cells()
        self._sync_save()
        self._sync_colorbars()
        self._sync_sizes()
        self._on_grid_view(redraw=False)

    # ------------------------------------------------------------------ building
    def _scaffold(self):
        """The page: its title across the top; under it, the figure to arrange
        (as big as the window allows) on the left, and the settings in a
        scrolling column on the right. Returns (the column, the figure's
        area), both QVBoxLayouts."""
        from PySide6.QtWidgets import QScrollArea
        from esdtools.ui.widgets import Card, icon_label
        outer = QVBoxLayout(self)
        outer.setContentsMargins(16, 12, 18, 12)
        outer.setSpacing(10)
        header = Card()
        hl = QHBoxLayout(header)
        hl.setContentsMargins(18, 10, 12, 10)
        hl.setSpacing(12)
        hl.addWidget(icon_label("tiles", T.TEXT, 26))
        heading = QLabel("Multi-panel figure")
        heading.setObjectName("PageTitle")
        hl.addWidget(heading)
        sub = QLabel("Several plots in one figure: keep each with ＋ Add to figure on the Plot "
                     "page, arrange them here, and save them together.")
        sub.setObjectName("Muted")
        sub.setWordWrap(True)
        hl.addWidget(sub, 1)
        outer.addWidget(header)
        split = QHBoxLayout()
        split.setSpacing(12)
        area = Card()
        area_lay = QVBoxLayout(area)
        area_lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 12)
        area_lay.setSpacing(8)
        area.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        split.addWidget(area, 1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setFixedWidth(SIDE_W)
        body = QWidget()
        body.setObjectName("PageBody")
        col = QVBoxLayout(body)
        col.setContentsMargins(0, 0, 4, 0)
        col.setSpacing(10)
        scroll.setWidget(body)
        split.addWidget(scroll)
        outer.addLayout(split, 1)
        return col, area_lay

    def _mm_box(self, value: float, tip: str, lo: float = 0.0,
                hi: float = composer.GAP_MAX_MM, decimals: int = 1) -> QDoubleSpinBox:
        box = QDoubleSpinBox()
        box.setRange(lo, hi)
        box.setDecimals(decimals)
        box.setSingleStep(0.5 if decimals else 1.0)
        box.setSuffix(" mm")
        box.setValue(float(value))
        box.setFixedHeight(T.CTRL_H)
        box.setFixedWidth(100)
        box.setKeyboardTracking(False)
        box.setToolTip(tip)
        box.valueChanged.connect(self._on_layout_value)
        return box

    # ------------------------------------------------------------------ the grid
    def _on_grid_view(self, redraw: bool = True) -> None:
        """The grid over the figure: shown or not, and its spacing (also what
        moved and resized panels snap to)."""
        on = bool(self.grid_switch.isChecked())
        self.grid_mm.setEnabled(on)
        self.preview_label.set_grid(float(self.grid_mm.value()) / composer.MM_PER_IN
                                    if on else 0.0)
        settings = QSettings(*SETTINGS)
        settings.setValue("figure_page/grid", "true" if on else "false")
        settings.setValue("figure_page/grid_mm", float(self.grid_mm.value()))

    # ------------------------------------------------------------------ redrawing
    def _schedule_preview(self) -> None:
        """Draw the figure again a moment from now (after the last change)."""
        if any(c in self.panels for c in self.layout_.cells) and self.store is not None:
            self._redraw_timer.start()

    def _auto_preview(self) -> None:
        if self._rendering:
            self._redraw_timer.start()           # once the one drawing now is done
            return
        if not self._check():
            self.preview()

    def showEvent(self, event):
        super().showEvent(event)
        if not self.preview_label.items:
            self._schedule_preview()

    # ------------------------------------------------------------------ context
    def set_context(self, store) -> None:
        self.store = store

    # ------------------------------------------------------------------ panels
    def add_panel(self, panel: Dict[str, Any]) -> int:
        """Keep a panel, and put it in the first empty cell (a new row if
        none is free). Returns how many panels there are."""
        panel = composer.normalize_panel(panel)
        if panel is None:
            return len(self.panels)
        self.panels[panel["id"]] = panel
        self.order.append(panel["id"])
        lay = self.layout_
        if "" not in lay.cells:
            lay = lay.resized(min(composer.MAX_ROWS, lay.rows + 1), lay.cols)
        if "" in lay.cells:
            lay.cells[lay.cells.index("")] = panel["id"]
        self.layout_ = lay
        self._show_layout()
        self._rebuild_rows()
        self._rebuild_cells()
        self._schedule_preview()
        return len(self.panels)

    def replace_panel(self, pid: str, panel: Dict[str, Any]) -> bool:
        """The panel `pid` replaced by `panel` (the plot as changed on the Plot
        page), in its place: same id, cell, box and letter, and the name it
        was given here. False if there is no such panel."""
        new = composer.normalize_panel(panel)
        if new is None or pid not in self.panels:
            return False
        new["id"] = pid
        old = self.panels[pid]
        new["name"] = old.get("name") or new["name"]
        if old.get("series"):
            # A series member changed on its own: it stays in its series, but
            # rebuilding the series from its template leaves it as it is now.
            new.update(series=old["series"], member=old.get("member", ""), own=True,
                       letter_label=old.get("letter_label", ""))
        if old.get("minus") and not new.get("minus"):
            # A difference stays one: the Plot page shows the member itself.
            new["minus"] = old["minus"]
        new.pop("trim", None)                  # what it draws changed: measured again
        self.panels[pid] = new
        self._rebuild_rows()
        self._rebuild_cells()
        self._schedule_preview()
        return True

    # ------------------------------------------------------------------ series
    def add_series(self, series: Dict[str, Any]) -> List[str]:
        """A series (core/series.py) added: its members' panels in the grid,
        in order, each in the next empty cell (more rows when needed; a grid
        as wide as fits the members when it is empty). Returns their ids."""
        from esdtools.core import series as SR
        panels = SR.build_panels(series)
        if not panels:
            return []
        if not any(c in self.panels for c in self.layout_.cells):
            # An empty figure: a grid that fits the series (its rows by its
            # columns, for a two-way series).
            rows, cols = SR.grid_of(series)
            self.layout_ = self.layout_.resized(min(rows, composer.MAX_ROWS),
                                                min(cols, composer.MAX_COLS))
        self.series[series["id"]] = series
        ids = []
        for panel in panels:
            self.add_panel(panel)
            ids.append(panel["id"])
        return ids

    def update_series(self, series: Dict[str, Any]) -> List[str]:
        """A series changed (a new template, or its shared colors worked out):
        each member's panel rebuilt in its place (same id, cell, letter and
        name); a member changed on its own is left as it is; members new to
        the series are added. Returns the ids rebuilt or added."""
        from esdtools.core import series as SR
        self.series[series["id"]] = series
        done = []
        for panel in SR.build_panels(series):
            pid = panel["id"]
            old = self.panels.get(pid)
            if old is None:
                self.add_panel(panel)
            elif old.get("own"):
                continue
            else:
                panel["name"] = old.get("name") or panel["name"]
                panel["thumb"] = panel.get("thumb") or old.get("thumb", "")
                self.panels[pid] = composer.normalize_panel(panel)
            done.append(pid)
        self._rebuild_rows()
        self._rebuild_cells()
        self._schedule_preview()
        return done

    def series_of(self, pid: str) -> Optional[Dict[str, Any]]:
        """The series a panel is a member of, or None."""
        sid = (self.panels.get(pid) or {}).get("series")
        return self.series.get(sid) if sid else None

    def _prune_series(self) -> None:
        """A series none of whose members is left goes too (and if its
        template was open on the Plot page, editing it ends)."""
        used = {p.get("series") for p in self.panels.values() if p.get("series")}
        self.series = {k: v for k, v in self.series.items() if k in used}
        if self.editing_series and self.editing_series not in self.series:
            self.editing_series = ""
            self.editingEnded.emit()

    def set_series_members(self, series: Dict[str, Any]) -> List[str]:
        """A series with other members (Members…): the panels of members
        left out are taken out of the figure, new members' panels added,
        the rest made again in their places. Returns the ids rebuilt or
        added."""
        from esdtools.core import series as SR
        old = self.series.get(series["id"])
        keep = {SR.panel_id(series, m) for m in SR.cells(series)}
        if old is not None:
            for pid in [p for p, panel in self.panels.items()
                        if panel.get("series") == series["id"] and p not in keep]:
                self.panels.pop(pid, None)
                self.order = [p for p in self.order if p != pid]
                self.layout_.cells = [c if c != pid else "" for c in self.layout_.cells]
                if pid == self.editing:
                    self.editing = ""
                    self.editingEnded.emit()
        self.series[series["id"]] = series
        return self.update_series(series)

    def remove_series(self, sid: str, ask: bool = True) -> None:
        """Every member of the series out of the figure (asked first; `ask`
        False for tests)."""
        series = self.series.get(sid)
        if series is None:
            return
        pids = [p for p in self.order if self.panels.get(p, {}).get("series") == sid]
        n = len(pids)
        if ask and not confirm(self, "Remove series",
                               f"Take all {n} member{'s' if n != 1 else ''} of "
                               f"“{series.get('name', 'Series')}” out of the multi-panel "
                               "figure? This can't be undone.", yes="Remove series"):
            return
        for pid in pids:
            self.panels.pop(pid, None)
            self.layout_.cells = [c if c != pid else "" for c in self.layout_.cells]
            if pid == self.editing:
                self.editing = ""
                self.editingEnded.emit()
        self.order = [p for p in self.order if p not in pids]
        self._prune_series()
        self._rebuild_rows()
        self._rebuild_cells()
        self._schedule_preview()
        self._say(f"Removed the series “{series.get('name', 'Series')}” ({n} panel"
                  f"{'s' if n != 1 else ''}).")

    def set_editing_series(self, sid: str = "") -> None:
        """The series whose template is open on the Plot page ("": none):
        marked in the list."""
        self.editing_series = sid if sid in self.series else ""
        self._rebuild_rows()

    def _rename_series(self, sid: str, name: str) -> None:
        if sid in self.series:
            self.series[sid]["name"] = name

    def panel_label(self, pid: str) -> str:
        """The panel's letter in the figure ("(b)"), or its name if it isn't
        in the grid."""
        for it in composer.placement(self.layout_, self.panels)[2]:
            if it.get("pid") == pid and it["kind"] == "panel":
                return composer.letter(it["n"], self.layout_.letter_style)
        return f"“{self.panels.get(pid, {}).get('name', '')}”" if pid in self.panels else ""

    def set_editing(self, pid: str = "") -> None:
        """The panel open on the Plot page to be changed ("": none): marked in
        the list."""
        self.editing = pid if pid in self.panels else ""
        self._rebuild_rows()

    def remove_panel(self, pid: str) -> None:
        self.panels.pop(pid, None)
        self.order = [p for p in self.order if p != pid]
        self._prune_series()
        self.layout_.cells = [c if c != pid else "" for c in self.layout_.cells]
        if pid == self.editing:
            self.editing = ""
            self.editingEnded.emit()
        self._rebuild_rows()
        self._rebuild_cells()
        self._schedule_preview()

    def remove_all(self, ask: bool = True) -> None:
        """Take every panel out (asked first; `ask` False for tests)."""
        if not self.panels:
            return
        n = len(self.panels)
        if ask and not confirm(self, "Remove all panels",
                               f"Remove all {n} panel{'s' if n != 1 else ''} from the "
                               "multi-panel figure? This can't be undone.",
                               yes="Remove all"):
            return
        self.panels, self.order, self.series = {}, [], {}
        self.layout_.cells = ["" for _ in self.layout_.cells]
        self.layout_.shared_source = ""
        self.preview_label.clear_figure()
        if self.editing or self.editing_series:
            self.editing = self.editing_series = ""
            self.editingEnded.emit()
        self._rebuild_rows()
        self._rebuild_cells()
        self._say(f"Removed all {n} panel{'s' if n != 1 else ''}.")

    def _rename(self, pid: str, name: str) -> None:
        if pid in self.panels:
            self.panels[pid]["name"] = name
            self._rebuild_cells()

    def _rebuild_rows(self) -> None:
        while self.rows_box.count():
            item = self.rows_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        # A series' members follow its heading, together, where its first one is.
        seen = set()
        for pid in self.order:
            sid = self.panels[pid].get("series", "")
            series = self.series.get(sid) if sid else None
            if series is not None and sid not in seen:
                seen.add(sid)
                count = sum(1 for p in self.order if self.panels[p].get("series") == sid)
                own = sum(1 for p in self.order if self.panels[p].get("series") == sid
                          and self.panels[p].get("own"))
                head = SeriesHeader(series, count, own=own)
                head.renamed.connect(self._rename_series)
                head.editRequested.connect(self.editSeriesRequested.emit)
                head.membersRequested.connect(self.seriesMembersRequested.emit)
                head.filesRequested.connect(self.seriesFilesRequested.emit)
                head.removeRequested.connect(lambda s_: self.remove_series(s_))
                head.set_editing(sid == self.editing_series)
                self.rows_box.addWidget(head)
                for member_pid in self.order:
                    if self.panels[member_pid].get("series") == sid:
                        self._add_row(member_pid, series.get("name", ""))
            elif series is None:
                self._add_row(pid)
        self.empty_note.setVisible(not self.order)
        self.remove_all_btn.setEnabled(bool(self.order))
        self.save_project_btn.setEnabled(bool(self.order))

    def _add_row(self, pid: str, series_name: str = "") -> None:
        row = PanelRow(self.panels[pid], series_name=series_name)
        row.renamed.connect(self._rename)
        row.removeRequested.connect(self.remove_panel)
        row.openRequested.connect(lambda p: self.openPanelRequested.emit(self.panels.get(p)))
        row.followRequested.connect(self.follow_template)
        row.set_editing(pid == self.editing)
        self.rows_box.addWidget(row)

    def follow_template(self, pid: str) -> bool:
        """A series member changed on its own made from the template again
        (its place, letter and name kept). False if it isn't one."""
        from esdtools.core import series as SR
        old = self.panels.get(pid)
        series = self.series_of(pid)
        if old is None or series is None:
            return False
        panel = SR.follow_template(series, old.get("member", ""))
        if panel is None:
            return False
        panel["name"] = old.get("name") or panel["name"]
        panel["thumb"] = old.get("thumb", "")
        self.panels[pid] = composer.normalize_panel(panel)
        self._rebuild_rows()
        self._rebuild_cells()
        self._schedule_preview()
        self._say(f"“{panel['name']}” follows the template again.")
        return True

    # ------------------------------------------------------------------ layout
    def _show_layout(self) -> None:
        lay = self.layout_
        for w, v in ((self.rows_spin, lay.rows), (self.cols_spin, lay.cols)):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)

    def _on_grid_size(self, *_):
        self.layout_ = self.layout_.resized(self.rows_spin.value(), self.cols_spin.value())
        self._rebuild_cells()
        self._sync_sizes()
        self._schedule_preview()

    # -- panels moved and resized in the preview ---------------------------------------
    def _on_moved(self, key: str, box: List[float]) -> None:
        """A panel (or the shared colorbar) put in `box` [x, y, w, h]
        (inches) in the preview: placed there (composer.place), and the
        preview drawn again."""
        self.layout_ = composer.place(self.layout_, self.panels, key, box)
        self._sync_sizes()
        self._auto_preview()              # (after the one being drawn, if any)

    def reset_sizes(self) -> None:
        """Everything back in the grid."""
        self.layout_ = self.layout_.in_grid()
        self._sync_sizes()
        if self.preview_label.items and not self._check():
            self.preview()

    def _sync_sizes(self) -> None:
        self.reset_sizes_btn.setEnabled(self.layout_.is_free())

    def _on_width_choice(self, *_):
        mm = self.width_combo.currentData()
        self.width_mm.setEnabled(mm is None)
        if mm is not None:
            self.width_mm.setValue(float(mm))
        self._on_layout_value()

    def _on_layout_value(self, *_):
        lay = self.layout_
        lay.width_mm = float(self.width_mm.value())
        lay.gap_x_mm = float(self.gap_x.value())
        lay.gap_y_mm = float(self.gap_y.value())
        lay.letters = bool(self.letters.isChecked())
        lay.letter_style = str(self.letter_style.value() or "paren")
        lay.letter_size = float(self.letter_size.value())
        lay.colorbars = str(self.cbar_mode.value() or "each")
        lay.shared_where = str(self.cbar_place.value() or "bottom")
        lay.shared_source = str(self.cbar_source.currentData() or "")
        lay.outer_labels = bool(self.outer_labels.isChecked())
        lay.text_size = str(self.text_size.value() or "screen")
        lay.letter_place = str(self.letter_place.value() or "above")
        self.layout_ = composer.Layout.from_dict(lay.to_dict())
        self._sync_colorbars()
        self._schedule_preview()

    def _sync_colorbars(self) -> None:
        """The shared-colorbar controls count only with one shared colorbar."""
        shared = self.layout_.colorbars == "shared"
        for w in (self.cbar_place, self.cbar_source, self.match_btn):
            w.setEnabled(shared)

    def _rebuild_sources(self) -> None:
        """The panels the shared colorbar can take its colors from."""
        box = self.cbar_source
        box.blockSignals(True)
        box.clear()
        box.addItem("First panel in the grid", "")
        for p in self.order:
            box.addItem(self.panels[p].get("name", "Panel"), p)
        i = box.findData(self.layout_.shared_source)
        box.setCurrentIndex(i if i >= 0 else 0)
        if i < 0:
            self.layout_.shared_source = ""
        box.blockSignals(False)

    def match_colors(self) -> List[str]:
        """Every panel given the chosen panel's colors (composer.match_colors)."""
        src = composer.source_id(self.layout_, self.panels)
        if not src:
            self._say("Put at least one panel in the grid first.", "error")
            return []
        changed = composer.match_colors(self.panels, src)
        name = self.panels[src].get("name", "the chosen panel")
        if changed:
            names = ", ".join(self.panels[p].get("name", "panel") for p in changed)
            self._say(f"{names} now use{'s' if len(changed) == 1 else ''} the colors and "
                      f"levels of {name}. Draw the preview to see.")
        else:
            self._say(f"No other panel has a filled or gridded layer to give {name}'s "
                      "colors to.", "error")
        return changed

    def _rebuild_cells(self) -> None:
        """A dropdown for each cell: which panel goes there."""
        self._rebuild_sources()
        while self.cells_box.count():
            item = self.cells_box.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.cell_combos = []
        lay = self.layout_
        for i, pid in enumerate(lay.cells):
            box = QComboBox()
            box.setFixedHeight(T.CTRL_H)
            box.addItem("(empty)", "")
            for p in self.order:
                box.addItem(self.panels[p].get("name", "Panel"), p)
            box.setCurrentIndex(max(0, box.findData(pid)))
            box.setToolTip(f"Row {i // lay.cols + 1}, column {i % lay.cols + 1}")
            box.currentIndexChanged.connect(lambda _j, k=i, b=box: self._on_cell(k, b))
            self.cells_box.addWidget(box, i // lay.cols, i % lay.cols)
            self.cell_combos.append(box)

    def _on_cell(self, index: int, box: QComboBox) -> None:
        if 0 <= index < len(self.layout_.cells):
            self.layout_.cells[index] = str(box.currentData() or "")
            self._schedule_preview()

    # ------------------------------------------------------------------ drawing
    def _check(self) -> str:
        if not any(c in self.panels for c in self.layout_.cells):
            return "Put at least one panel in the grid first."
        if self.store is None:
            return "The data isn't available yet: open the Plot page once."
        if self._rendering:
            return "Still drawing the last one…"
        return ""

    def _say(self, text: str, state: str = "normal") -> None:
        self.status.set_text(text, state)
        self.status.setVisible(bool(text))

    def preview(self, wait: bool = False) -> None:
        """Draw the whole figure (small) on a thread, and show it."""
        problem = self._check()
        if problem:
            self._say(problem, "error")
            return
        import tempfile
        path = os.path.join(tempfile.gettempdir(), "esdtools_figure_preview.png")
        lay = composer.Layout.from_dict(self.layout_.to_dict())   # as drawn
        dpi = self.preview_dpi(lay)
        # Each panel as its picture, drawn once at this resolution from data
        # thinned to it (composer.stand_in_drawer): moving panels draws nothing again.
        self._run(lambda: composer.save(path, lay, self.panels, self.store,
                                        fmt="png", dpi=dpi, stand_ins=True),
                  lambda problems: self._show_preview(path, problems, lay), wait)

    def preview_dpi(self, lay: Optional[composer.Layout] = None) -> int:
        """The resolution at which the whole figure fits the area it is shown in."""
        W, H, _items = composer.placement(lay or self.layout_, self.panels)
        room_w, room_h = self.preview_label.room()
        dpi = min(room_w / max(W, 0.1), room_h / max(H, 0.1))
        return int(max(PREVIEW_DPI_MIN, min(PREVIEW_DPI_MAX, dpi)))

    def _show_preview(self, path: str, problems: List[str],
                      lay: Optional[composer.Layout] = None) -> None:
        lay = lay or self.layout_
        pm = QPixmap(path)
        if not pm.isNull():
            W, H, items = composer.placement(lay, self.panels)
            self.preview_label.set_figure(pm, W, H, items)
        self._say("; ".join(problems) if problems else "", "error" if problems else "normal")
        if lay.to_dict() != self.layout_.to_dict() and not self._check():
            self.preview()                     # resized while it was drawing: once more

    def save(self, path: str = "", wait: bool = False) -> None:
        problem = self._check()
        if problem:
            self._say(problem, "error")
            return
        fmt = self.format.value() or "pdf"
        label, ext, _raster = FORMATS[fmt]
        settings = QSettings(*SETTINGS)
        if not path:
            # (No remembered path: it would name folders on this computer.)
            settings.remove("figure_page/path")
            start = os.path.join(os.path.expanduser("~"), f"figure.{ext}")
            path, _ = QFileDialog.getSaveFileName(self, "Save the figure", start,
                                                  f"{label} (*.{ext})")
            if not path:
                return
        if not path.lower().endswith("." + ext):
            path += "." + ext
        settings.setValue("figure_page/format", fmt)
        settings.setValue("figure_page/dpi", self.dpi.value())
        settings.setValue("figure_page/tight", "true" if self.tight.isChecked() else "false")
        settings.setValue("figure_page/fields_image",
                          "true" if self.fields_image.isChecked() else "false")
        dpi = int(self.dpi.value() or 300)
        tight = bool(self.tight.isChecked())
        self._say(f"Drawing and saving {os.path.basename(path)}…")
        as_image = bool(self.fields_image.isChecked())
        self._run(lambda: composer.save(path, self.layout_, self.panels, self.store, fmt=fmt,
                                        dpi=dpi, tight=tight, strict=True,
                                        fields_as_image=as_image),
                  lambda problems: self._say(
                      f"Saved {path}" + (f" (with problems: {'; '.join(problems)})"
                                         if problems else ""),
                      "error" if problems else "normal"), wait)

    def _run(self, job, done, wait: bool, not_done: str = "Not saved.") -> None:
        """job() on a thread (or here, with `wait`); done(result) after.
        `not_done` starts the message when the panels' colors differ."""
        self._rendering = True
        buttons = (self.preview_btn, self.save_btn, self.script_btn)
        for b in buttons:
            b.setEnabled(False)

        def finish(result, error):
            self._rendering = False
            for b in buttons:
                b.setEnabled(True)
            if isinstance(error, composer.ColorsDiffer):
                self._say(f"{not_done} {error}", "error")
                return
            if error is not None:
                self._say(f"Couldn't draw the figure: {error}", "error")
                return
            done(result or [])

        if wait:
            try:
                result, error = job(), None
            except Exception as exc:              # noqa: BLE001 - said
                result, error = None, exc
            finish(result, error)
            return
        from esdtools.ui import background
        background.run(job, finish, name="figure-page")

    # ------------------------------------------------------------------ script
    def export_script(self, path: str = "", wait: bool = False) -> None:
        """The whole figure as a runnable Python script (figure_code.py),
        written on a thread."""
        problem = self._check()
        if problem:
            self._say(problem, "error")
            return
        settings = QSettings(*SETTINGS)
        if not path:
            start = str(settings.value("figure_page/script_path", "") or
                        os.path.join(os.path.expanduser("~"), "figure.py"))
            path, _ = QFileDialog.getSaveFileName(self, "Export the figure as a Python script",
                                                  start, "Python script (*.py)")
            if not path:
                return
        if not path.lower().endswith(".py"):
            path += ".py"
        settings.setValue("figure_page/script_path", path)
        layout = composer.Layout.from_dict(self.layout_.to_dict())
        panels = {k: dict(v) for k, v in self.panels.items()}
        doc = composer.project_doc([panels[p] for p in self.order], layout, path,
                                   APP_VERSION, series=list(self.series.values()))
        store = self.store

        def job():
            from esdtools.export import figure_code
            text = figure_code.figure_script(layout, panels, store, project=doc,
                                             app_version=APP_VERSION)
            tmp = path + ".part"
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write(text)
            os.replace(tmp, path)
            return []

        self._say(f"Writing {os.path.basename(path)}…")
        self._run(job, lambda _r: self._say(f"Exported {path}"), wait, not_done="Not exported.")

    # ------------------------------------------------------------------ project
    def save_project(self, path: str = "") -> bool:
        """The panels and the layout as a .esdfig file (composer.project_doc)."""
        if not self.panels:
            self._say("No panels to keep yet.", "error")
            return False
        settings = QSettings(*SETTINGS)
        ext = composer.PROJECT_EXT
        if not path:
            start = str(settings.value("figure_page/project_path", "") or
                        os.path.join(os.path.expanduser("~"), f"figure.{ext}"))
            path, _ = QFileDialog.getSaveFileName(self, "Save the multi-panel figure", start,
                                                  composer.PROJECT_FILTER)
            if not path:
                return False
        if not path.lower().endswith("." + ext):
            path += "." + ext
        try:
            composer.write_project(path, composer.project_doc(
                [self.panels[p] for p in self.order], self.layout_, path, APP_VERSION,
                series=list(self.series.values())))
        except OSError as exc:
            self._say(f"Couldn't save {os.path.basename(path)}: {exc}", "error")
            return False
        settings.setValue("figure_page/project_path", path)
        self._say(f"Saved the project {path}")
        return True

    def open_project(self, path: str = "", ask: bool = True) -> bool:
        """A .esdfig (or a script exported from this page) opened: its panels
        and layout replace the ones here (asked first when there are some)."""
        from esdtools.core.plot_state import StateError
        settings = QSettings(*SETTINGS)
        if not path:
            start = os.path.dirname(str(settings.value("figure_page/project_path", "") or
                                        os.path.join(os.path.expanduser("~"), "x")))
            path, _ = QFileDialog.getOpenFileName(self, "Open a multi-panel figure", start,
                                                  composer.PROJECT_OPEN_FILTER)
            if not path:
                return False
        try:
            found_series: list = []
            panels, layout, notes = composer.read_project(path, series_out=found_series)
        except StateError as exc:
            self._say(str(exc)[:1].upper() + str(exc)[1:] + ".", "error")
            return False
        if ask and self.panels and not confirm(
                self, "Open project", "Opening a project replaces the panels you have now.",
                yes="Open project"):
            return False
        settings.setValue("figure_page/project_path", path)
        self.set_state({"panels": panels, "layout": layout.to_dict(),
                        "series": found_series})
        self.preview_label.clear_figure()
        n = len(panels)
        self._say(f"Opened {os.path.basename(path)} ({n} panel{'s' if n != 1 else ''})"
                  + (". " + " ".join(notes) if notes else ""), "error" if any(
                      "wasn't found" in x for x in notes) else "normal")
        return True

    def _sync_save(self) -> None:
        raster = FORMATS.get(self.format.value() or "pdf", FORMATS["pdf"])[2]
        # The resolution: the picture's, or in a PDF or SVG the shaded fields' image.
        self.fields_image.setEnabled(not raster)
        self.dpi.setEnabled(raster or self.fields_image.isChecked())

    # ------------------------------------------------------------------ keeping
    def state(self) -> Optional[Dict[str, Any]]:
        """The panels, the layout and the series, kept with a saved plot
        (None: nothing)."""
        if not self.panels:
            return None
        out = {"panels": [self.panels[p] for p in self.order],
               "layout": self.layout_.to_dict()}
        if self.series:
            out["series"] = list(self.series.values())
        return out

    def set_state(self, state: Any) -> None:
        from esdtools.core import series as SR
        self.panels, self.order, self.series = {}, [], {}
        if isinstance(state, dict):
            for raw in state.get("panels") or []:
                p = composer.normalize_panel(raw)
                if p is not None:
                    self.panels[p["id"]] = p
                    self.order.append(p["id"])
            for raw in state.get("series") or []:
                one = SR.normalize_series(raw)
                if one is not None:
                    self.series[one["id"]] = one
            self._prune_series()
            self.layout_ = composer.Layout.from_dict(state.get("layout"))
        else:
            self.layout_ = composer.Layout(rows=1, cols=2)
        self.layout_.cells = [c if c in self.panels else "" for c in self.layout_.cells]
        self._show_layout()
        lay = self.layout_
        # Every control shows the layout, none of them telling it anything back.
        for w, v in ((self.width_mm, lay.width_mm), (self.gap_x, lay.gap_x_mm),
                     (self.gap_y, lay.gap_y_mm), (self.letter_size, int(lay.letter_size))):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)
        for w, v in ((self.letters, lay.letters), (self.outer_labels, lay.outer_labels)):
            w.blockSignals(True)
            w.setChecked(v)
            w.blockSignals(False)
        for w, v in ((self.letter_style, lay.letter_style), (self.cbar_mode, lay.colorbars),
                     (self.cbar_place, lay.shared_where), (self.text_size, lay.text_size),
                     (self.letter_place, lay.letter_place)):
            w.blockSignals(True)
            w.set_value(v)
            w.blockSignals(False)
        i = self.width_combo.findData(lay.width_mm)
        self.width_combo.blockSignals(True)
        self.width_combo.setCurrentIndex(i if i >= 0 else self.width_combo.count() - 1)
        self.width_combo.blockSignals(False)
        self.layout_ = lay
        self.width_mm.setEnabled(i < 0)
        self._rebuild_rows()
        self._rebuild_cells()
        self._sync_colorbars()
        self._sync_sizes()
        self.preview_label.clear_figure()
        gone = ((self.editing and self.editing not in self.panels)
                or (self.editing_series and self.editing_series not in self.series))
        if gone:
            self.editing = self.editing_series = ""
            self.editingEnded.emit()
        self._schedule_preview()
