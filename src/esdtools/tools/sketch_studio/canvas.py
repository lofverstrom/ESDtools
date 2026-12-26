"""
canvas.py

The drawing surface: the page on a soft background, zoomed and scrolled, the
items, and what the controller says to show over them (the selection and its
handles, a rubber band, a connector being drawn, the anchors of the shape
under the pointer). Mouse and keys go to the controller in page coordinates;
text is edited in place, in a box over the item.

    wheel / two-finger scroll       scroll
    Ctrl/⌘ + wheel, pinch           zoom (about the pointer)
    Space + drag, middle button     pan
"""
from __future__ import annotations

from typing import Optional, Tuple

from PySide6.QtCore import QEvent, QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QPlainTextEdit, QWidget

from esdtools.tools.sketch_studio import geometry as G
from esdtools.tools.sketch_studio import model as M
from esdtools.tools.sketch_studio import painter as P
from esdtools.tools.sketch_studio.controller import HANDLE_PX, Controller
from esdtools.ui import theme as T

ZOOM_MIN, ZOOM_MAX = 0.1, 8.0
#: Space around the page (screen pixels) when it is fitted to the view.
FIT_MARGIN = 36


class TextEditor(QPlainTextEdit):
    """Editing an item's text in place: Esc cancels, ⌘/Ctrl+Enter or a click
    elsewhere keeps it; Enter is a new line."""

    done = Signal(bool)                    # True: keep the text

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.done.emit(False)
            return
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and \
                event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            self.done.emit(True)
            return
        super().keyPressEvent(event)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        # Its own right-click menu takes the focus for a moment: still editing.
        if event.reason() != Qt.PopupFocusReason:
            self.done.emit(True)


class Canvas(QWidget):
    """`zoomChanged(float)`; `status(str)`: a line for under the canvas."""

    zoomChanged = Signal(float)
    status = Signal(str)
    #: The drawing changed (anything to repaint, or the document itself).
    changed = Signal()
    #: A right-click: show the menu at this point (global screen coordinates).
    contextMenuAt = Signal(object)

    def __init__(self, controller: Controller, parent=None):
        super().__init__(parent)
        self.ctl = controller
        self.zoom = 1.0
        self.offset = QPointF(FIT_MARGIN, FIT_MARGIN)
        self.family = ""
        self._pan: Optional[Tuple[QPointF, QPointF]] = None
        self._space = False
        self._editing = ""
        self._fitted = False
        self.editor = TextEditor(self)
        self.editor.hide()
        self.editor.done.connect(self._end_edit)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAttribute(Qt.WA_AcceptTouchEvents, False)
        self.setMinimumSize(320, 240)
        controller.changed = self._changed
        controller.edit = self.start_edit
        self.setAccessibleName("Sketch canvas")

    # ======================================================================
    # Coordinates
    # ======================================================================
    def to_page(self, pos: QPointF) -> Tuple[float, float]:
        return ((pos.x() - self.offset.x()) / self.zoom, (pos.y() - self.offset.y()) / self.zoom)

    def to_screen(self, x: float, y: float) -> QPointF:
        return QPointF(x * self.zoom + self.offset.x(), y * self.zoom + self.offset.y())

    def set_zoom(self, zoom: float, about: Optional[QPointF] = None):
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, float(zoom)))
        about = about if about is not None else QPointF(self.width() / 2, self.height() / 2)
        px, py = self.to_page(about)
        self.zoom = zoom
        self.offset = QPointF(about.x() - px * zoom, about.y() - py * zoom)
        self.ctl.scale = zoom
        self._place_editor()
        self.update()
        self.zoomChanged.emit(zoom)

    def zoom_by(self, factor: float, about: Optional[QPointF] = None):
        self.set_zoom(self.zoom * factor, about)

    def fit(self, region: Optional[Tuple[float, float, float, float]] = None):
        """The page (or `region`) fitted to the view."""
        x0, y0, x1, y1 = region or (0.0, 0.0, self.ctl.doc.page.w, self.ctl.doc.page.h)
        w, h = max(self.width() - 2 * FIT_MARGIN, 50), max(self.height() - 2 * FIT_MARGIN, 50)
        zoom = max(ZOOM_MIN, min(ZOOM_MAX, min(w / max(x1 - x0, 1), h / max(y1 - y0, 1))))
        self.zoom = zoom
        self.ctl.scale = zoom
        self.offset = QPointF((self.width() - (x1 - x0) * zoom) / 2 - x0 * zoom,
                              (self.height() - (y1 - y0) * zoom) / 2 - y0 * zoom)
        self._place_editor()
        self.update()
        self.zoomChanged.emit(zoom)

    def fit_drawing(self):
        b = G.union_bounds(G.item_bounds(self.ctl.doc, i) for i in self.ctl.doc.items)
        self.fit(None if b is None else (b[0] - 20, b[1] - 20, b[2] + 20, b[3] + 20))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._fitted and self.width() > 100 and self.height() > 100:
            self._fitted = True
            self.fit()

    # ======================================================================
    # Drawing
    # ======================================================================
    def _changed(self):
        self.update()
        self.changed.emit()

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        p.fillRect(self.rect(), QColor(T.PAGE_BG))
        doc = self.ctl.doc
        page = QRectF(self.to_screen(0, 0), self.to_screen(doc.page.w, doc.page.h))
        # The page: a soft shadow, then white (or a checkerboard when transparent).
        for k, alpha in ((6, 10), (4, 14), (2, 20)):
            p.fillRect(page.adjusted(-k / 2, -k / 2 + 2, k / 2, k / 2 + 2), QColor(20, 30, 50, alpha))
        if doc.page.transparent:
            self._checkers(p, page)
        else:
            p.fillRect(page, P.color(doc.page.background))
        if doc.page.show_grid and doc.page.grid > 0:
            self._grid(p, page)
        p.save()
        p.translate(self.offset)
        p.scale(self.zoom, self.zoom)
        p.setClipRect(QRectF(-1e6, -1e6, 2e6, 2e6))
        P.paint_items(p, doc, family=self.family, hidden_text=self._editing)
        P.paint_selection(p, doc, self.ctl.selected(), T.ACCENT, self.zoom)
        self._preview(p)
        self._drawing(p)
        p.restore()
        self._hover(p)
        self._handles(p)
        self._rubber(p)
        self._badge(p)
        p.end()

    def _on_screen(self, page: QRectF) -> Tuple[float, float, float, float]:
        """(x0, y0, x1, y1): the part of the page on the screen."""
        return (max(page.left(), 0.0), max(page.top(), 0.0),
                min(page.right(), float(self.width())), min(page.bottom(), float(self.height())))

    def _checkers(self, p: QPainter, page: QRectF):
        """A transparent page: the usual checkerboard (where it shows)."""
        p.save()
        p.setClipRect(page)
        p.fillRect(page, QColor("#FFFFFF"))
        step = 10
        c = QColor("#E9EDF3")
        x0, y0, x1, y1 = self._on_screen(page)
        i0 = int((y0 - page.top()) // step)
        j0 = int((x0 - page.left()) // step)
        i = i0
        y = page.top() + i0 * step
        while y < y1:
            j = j0 + ((i + j0) % 2)
            x = page.left() + j * step
            while x < x1:
                p.fillRect(QRectF(x, y, step, step), c)
                x += 2 * step
            y += step
            i += 1
        p.restore()

    def _grid(self, p: QPainter, page: QRectF):
        g = self.ctl.doc.page.grid * self.zoom
        if g < 6:
            return                                  # too fine to show
        every = 1
        while g * every < 14:
            every += 1
        p.save()
        p.setClipRect(page)
        dot = QColor(T.TEXT_FAINT)
        dot.setAlpha(110)
        p.setPen(Qt.NoPen)
        p.setBrush(dot)
        step = g * every
        r = 0.9 if self.zoom < 1.5 else 1.2
        vx0, vy0, vx1, vy1 = self._on_screen(page)
        i0 = max(0, int((vx0 - page.left()) // step))
        j0 = max(0, int((vy0 - page.top()) // step))
        i1 = int((vx1 - page.left()) // step) + 1
        j1 = int((vy1 - page.top()) // step) + 1
        if (i1 - i0) * (j1 - j0) > 40000:
            p.restore()
            return
        for i in range(i0, i1 + 1):
            x = page.left() + i * step
            for j in range(j0, j1 + 1):
                p.drawEllipse(QPointF(x, page.top() + j * step), r, r)
        p.restore()

    def _preview(self, p: QPainter):
        """A connector being drawn: dashed, to the pointer."""
        if self.ctl.preview is None:
            return
        end, (x, y) = self.ctl.preview
        doc = self.ctl.doc
        tmp = M.Connector("preview", end, self.ctl._end_at(x, y), self.ctl.routing,
                          style=M.Style(fill=T.ACCENT, stroke=T.ACCENT, stroke_width=2.0))
        tmp.end_head = self.ctl.end_head
        tmp.start_head = self.ctl.start_head
        P.paint_connector(p, doc, tmp)

    def _drawing(self, p: QPainter):
        """What is being drawn, before the button is let go: a shape's outline
        as it will be, a line, or a freeform stroke (page coordinates)."""
        ctl = self.ctl
        accent = QColor(T.ACCENT)
        if ctl.ghost is not None:
            kind, x0, y0, x1, y1 = ctl.ghost
            w, h = abs(x1 - x0), abs(y1 - y0)
            if w > 1 and h > 1:
                tmp = M.Shape("ghost", kind, min(x0, x1), min(y0, y1), w, h)
                tmp.params = dict(M.PARAMS.get(kind, {}))
                if kind == "text":
                    pen = QPen(accent, 1.2)
                    pen.setCosmetic(True)
                    pen.setDashPattern([4, 3])
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawRect(QRectF(tmp.x, tmp.y, w, h))
                else:
                    tmp.style = M.Style(**vars(ctl.style))
                    p.save()
                    p.setOpacity(0.55)
                    P.paint_shape(p, tmp, draw_label=False)
                    p.restore()
        if ctl.line_preview is not None:
            x0, y0, x1, y1 = ctl.line_preview
            st = ctl.line_style
            tmp = M.Connector("preview", M.End("", "auto", x0, y0), M.End("", "auto", x1, y1),
                              "straight", style=M.Style(**vars(st)))
            tmp.start_head, tmp.end_head = ctl.line_start_head, ctl.line_end_head
            if (x0, y0) != (x1, y1):
                P.paint_connector(p, ctl.doc, tmp)
            dot = QPen(accent, 1.5)
            dot.setCosmetic(True)
            p.setPen(dot)
            p.setBrush(QColor("#FFFFFF"))
            r = 3.5 / max(self.zoom, 1e-6)
            for x, y in ((x0, y0), (x1, y1)):
                p.drawEllipse(QPointF(x, y), r, r)
        if len(ctl.stroke) >= 2:
            path = QPainterPath()
            path.moveTo(*ctl.stroke[0])
            for x, y in ctl.stroke[1:]:
                path.lineTo(x, y)
            p.strokePath(path, P.pen(ctl.style.stroke, ctl.style.stroke_width))

    def _badge(self, p: QPainter):
        """How many are selected, over their top-left corner (when several)."""
        n = len(self.ctl.selection)
        if n < 2 or self.ctl.drag is not None:
            return
        b = self.ctl.selection_bounds()
        if b is None:
            return
        pt = self.to_screen(b[0], b[1])
        P.paint_badge(p, f"{n} selected", pt.x() - 8, pt.y() - 12, T.ACCENT)

    def _hover(self, p: QPainter):
        """The shape under the pointer: outlined; with the connector tool, its
        anchors too (the one it would attach to filled)."""
        ctl = self.ctl
        if not ctl.hover or ctl.hover in ctl.selection and ctl.tool == "select":
            return
        it = ctl.doc.get(ctl.hover)
        if it is None or it.is_connector:
            return
        poly = G.shape_polygon(it)
        path = QPainterPath()
        for k, (x, y) in enumerate(poly):
            pt = self.to_screen(x, y)
            (path.moveTo if k == 0 else path.lineTo)(pt)
        path.closeSubpath()
        accent = QColor(T.ACCENT)
        accent.setAlpha(150)
        pen = QPen(accent, 2)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)
        if ctl.tool == "connector" or (ctl.drag is not None and ctl.drag.kind in ("connect",
                                                                                    "end")):
            for name in ("n", "e", "s", "w"):
                (ax, ay), _d = G.anchor_point(it, name)
                pt = self.to_screen(ax, ay)
                on = name == ctl.hover_anchor
                p.setPen(QPen(QColor(T.ACCENT), 1.5))
                p.setBrush(QColor(T.ACCENT) if on else QColor("#FFFFFF"))
                p.drawEllipse(pt, 5 if on else 4, 5 if on else 4)

    def _handles(self, p: QPainter):
        handles = self.ctl.handles()
        if not handles:
            return
        r = HANDLE_PX / 2
        accent = QColor(T.ACCENT)
        names = dict((n, (x, y)) for n, x, y in handles)
        if "rotate" in names and "n" in names:
            a, b = self.to_screen(*names["n"]), self.to_screen(*names["rotate"])
            p.setPen(QPen(accent, 1.2))
            p.drawLine(a, b)
        for name, x, y in handles:
            pt = self.to_screen(x, y)
            p.setPen(QPen(accent, 1.5))
            if name in ("rotate", "a", "b", "mid"):
                p.setBrush(QColor("#FFFFFF") if name != "mid" else accent)
                p.drawEllipse(pt, r, r)
            else:
                p.setBrush(QColor("#FFFFFF"))
                p.drawRoundedRect(QRectF(pt.x() - r, pt.y() - r, 2 * r, 2 * r), 2, 2)

    def _rubber(self, p: QPainter):
        if self.ctl.rubber is None:
            return
        x0, y0, x1, y1 = self.ctl.rubber
        a, b = self.to_screen(x0, y0), self.to_screen(x1, y1)
        rect = QRectF(a, b).normalized()
        fill = QColor(T.ACCENT)
        fill.setAlpha(28)
        p.setBrush(fill)
        p.setPen(QPen(QColor(T.ACCENT), 1))
        p.drawRect(rect)

    # ======================================================================
    # Mouse
    # ======================================================================
    def _mods(self, event) -> Tuple[bool, bool]:
        m = event.modifiers()
        return bool(m & Qt.ShiftModifier), bool(m & Qt.AltModifier)

    def mousePressEvent(self, event):
        self.setFocus()
        pos = event.position()
        if event.button() == Qt.MiddleButton or (event.button() == Qt.LeftButton
                                                 and self._space):
            self._pan = (pos, QPointF(self.offset))
            self.setCursor(Qt.ClosedHandCursor)
            return
        if event.button() != Qt.LeftButton:
            return
        if self._editing:
            self.editor.done.emit(True)
        shift, alt = self._mods(event)
        self.ctl.press(*self.to_page(pos), shift=shift, alt=alt)
        self._update_status()

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._pan is not None:
            start, offset = self._pan
            self.offset = offset + (pos - start)
            self._place_editor()
            self.update()
            return
        x, y = self.to_page(pos)
        shift, _alt = self._mods(event)
        self.ctl.move(x, y, shift=shift)
        if self.ctl.drag is None and not self._space:
            self._set_cursor(self.ctl.cursor(x, y))
        self._update_status(x, y)

    def mouseReleaseEvent(self, event):
        if self._pan is not None:
            self._pan = None
            self.setCursor(Qt.OpenHandCursor if self._space else Qt.ArrowCursor)
            return
        if event.button() != Qt.LeftButton:
            return
        shift, _alt = self._mods(event)
        self.ctl.release(*self.to_page(event.position()), shift=shift)
        self._update_status()

    def contextMenuEvent(self, event):
        """Right-click (or Ctrl-click on a Mac): what's there is selected, then
        the window shows its menu for the selection."""
        if self._editing or self.ctl.drag is not None:
            return
        pos = event.pos()
        self.ctl.context_at(*self.to_page(QPointF(pos.x(), pos.y())))
        self._update_status()
        self.contextMenuAt.emit(event.globalPos())
        event.accept()

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.ctl.double_click(*self.to_page(event.position()))

    def wheelEvent(self, event):
        mods = event.modifiers()
        dy = event.angleDelta().y()
        dx = event.angleDelta().x()
        if mods & (Qt.ControlModifier | Qt.MetaModifier):
            step = dy or event.pixelDelta().y()
            if step:
                self.zoom_by(1.15 ** (step / 120.0), event.position())
            event.accept()
            return
        pd = event.pixelDelta()
        if not pd.isNull():
            dx, dy = pd.x(), pd.y()
        else:
            dx, dy = dx * 0.5, dy * 0.5
        if mods & Qt.ShiftModifier and not dx:
            dx, dy = dy, 0
        self.offset += QPointF(dx, dy)
        self._place_editor()
        self.update()
        event.accept()

    def event(self, event):
        if event.type() == QEvent.NativeGesture:
            try:
                if event.gestureType() == Qt.ZoomNativeGesture:
                    self.zoom_by(1.0 + event.value(), event.position())
                    return True
            except AttributeError:
                pass
        return super().event(event)

    def _set_cursor(self, name: str):
        shapes = {"cross": Qt.CrossCursor, "move": Qt.SizeAllCursor,
                  "size_v": Qt.SizeVerCursor, "size_h": Qt.SizeHorCursor,
                  "size_fd": Qt.SizeFDiagCursor, "size_bd": Qt.SizeBDiagCursor,
                  "rotate": Qt.PointingHandCursor, "arrow": Qt.ArrowCursor}
        self.setCursor(shapes.get(name, Qt.ArrowCursor))

    # ======================================================================
    # Keys
    # ======================================================================
    def keyPressEvent(self, event):
        key = event.key()
        if key == Qt.Key_Space and not event.isAutoRepeat():
            self._space = True
            self.setCursor(Qt.OpenHandCursor)
            return
        names = {Qt.Key_Delete: "Delete", Qt.Key_Backspace: "Backspace",
                 Qt.Key_Escape: "Escape", Qt.Key_Left: "Left", Qt.Key_Right: "Right",
                 Qt.Key_Up: "Up", Qt.Key_Down: "Down"}
        shift = bool(event.modifiers() & Qt.ShiftModifier)
        if key in names and self.ctl.key(names[key], shift=shift):
            self._update_status()
            return
        plain = not (event.modifiers() & (Qt.ControlModifier | Qt.MetaModifier | Qt.AltModifier))
        if plain and event.text():
            letter = event.text().lower()
            tools = {"v": ("select", ""), "c": ("connector", ""), "t": ("text", ""),
                     "r": ("shape", "rect"), "o": ("shape", "ellipse"),
                     "b": ("shape", "rounded"), "d": ("shape", "diamond"),
                     "a": ("shape", "arrow"), "l": ("line", ""), "f": ("freeform", "")}
            if letter in tools:
                tool, kind = tools[letter]
                self.ctl.set_tool(tool, kind)
                self.status.emit(self._tool_hint())
                return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key_Space and not event.isAutoRepeat():
            self._space = False
            self.setCursor(Qt.ArrowCursor)
            return
        super().keyReleaseEvent(event)

    # ======================================================================
    # Text in place
    # ======================================================================
    def _text_rect(self, item) -> Tuple[float, float, float, float]:
        """(x0, y0, x1, y1) on the screen where an item's text is edited."""
        if item.is_connector:
            g = G.connector_geometry(self.ctl.doc, item)
            x, y = g.label_at
            w, h = 160.0, max(32.0, item.text_style.size * 2.2)
            c = self.to_screen(x, y)
            return (c.x() - w * self.zoom / 2, c.y() - h * self.zoom / 2,
                    c.x() + w * self.zoom / 2, c.y() + h * self.zoom / 2)
        if item.rotation % 360:
            x0, y0, x1, y1 = G.shape_bounds(item)
        else:
            u, v, w, h = G.text_box(item)
            x0, y0, x1, y1 = item.x + u, item.y + v, item.x + u + w, item.y + v + h
        a, b = self.to_screen(x0, y0), self.to_screen(x1, y1)
        return (a.x(), a.y(), b.x(), b.y())

    def start_edit(self, item_id: str):
        item = self.ctl.doc.get(item_id)
        if item is None:
            return
        self._editing = item_id
        ts = item.text_style
        f = P.font_for(ts, self.family)
        f.setPixelSize(max(6, int(round(ts.size * self.zoom))))
        self.editor.setFont(f)
        self.editor.setPlainText(item.text)
        align = {"left": Qt.AlignLeft, "right": Qt.AlignRight}.get(ts.align, Qt.AlignHCenter)
        # The size in the style sheet too: the app's own sheet sets every widget's.
        px = max(6, int(round(ts.size * self.zoom)))
        weight = "bold" if ts.bold else "normal"
        style = "italic" if ts.italic else "normal"
        self.editor.setStyleSheet(
            f"QPlainTextEdit {{ font-size: {px}px; font-weight: {weight}; "
            f"font-style: {style}; background: rgba(255,255,255,235); color: {ts.color}; "
            f"border: 1.5px solid {T.ACCENT}; border-radius: 6px; padding: 2px; }}")
        self._place_editor()
        self.editor.show()
        self.editor.setFocus()
        self.editor.selectAll()
        try:
            opt = self.editor.document().defaultTextOption()
            opt.setAlignment(align)
            self.editor.document().setDefaultTextOption(opt)
        except Exception:                          # noqa: BLE001 - alignment is a nicety
            pass
        self.update()

    def _place_editor(self):
        if not self._editing:
            return
        item = self.ctl.doc.get(self._editing)
        if item is None:
            return
        x0, y0, x1, y1 = self._text_rect(item)
        x0, y0, x1, y1 = x0 - 4, y0 - 4, x1 + 4, y1 + 4
        if x1 - x0 < 120:                           # room to type, however small
            grow = (120 - (x1 - x0)) / 2
            x0, x1 = x0 - grow, x1 + grow
        if y1 - y0 < 34:
            grow = (34 - (y1 - y0)) / 2
            y0, y1 = y0 - grow, y1 + grow
        self.editor.setGeometry(int(round(x0)), int(round(y0)), int(round(x1 - x0)),
                                int(round(y1 - y0)))

    def _end_edit(self, keep: bool):
        item_id, self._editing = self._editing, ""
        if not item_id:
            return
        text = self.editor.toPlainText()
        self.editor.hide()
        if keep:
            self.ctl.set_text(item_id, text)
        else:
            item = self.ctl.doc.get(item_id)
            if item is not None and item.kind == "text" and not item.text:
                self.ctl.set_text(item_id, "")      # a new, empty text box goes
        # Back to the canvas, unless the click that ended it went to a field.
        from PySide6.QtWidgets import QApplication
        fw = QApplication.focusWidget()
        if fw is None or fw is self.editor or fw is self:
            self.setFocus()
        self.update()

    def commit_edit(self):
        if self._editing:
            self._end_edit(True)

    # ======================================================================
    # Status
    # ======================================================================
    def _tool_hint(self) -> str:
        ctl = self.ctl
        if ctl.tool == "shape":
            return (f"{M.KIND_NAMES.get(ctl.place_kind, ctl.place_kind)}: click to place, "
                    "drag to draw (Shift: as wide as tall). Esc: back to Select")
        if ctl.tool == "connector":
            return ("Connector: drag from a shape (or anywhere) to another. Near a side's "
                    "middle it holds there; elsewhere it finds the nearest side")
        if ctl.tool == "text":
            return "Text: click to put a text box"
        if ctl.tool == "line":
            return "Line: drag from one end to the other (Shift: in steps of 15°). Esc: back"
        if ctl.tool == "freeform":
            return ("Freeform: draw with the mouse held down; end where you began for a closed "
                    "shape (Shift at the end: straight segments). Esc: back")
        return ""

    def _update_status(self, x: Optional[float] = None, y: Optional[float] = None):
        ctl = self.ctl
        hint = self._tool_hint()
        if not hint:
            items = ctl.selected()
            if len(items) == 1 and not items[0].is_connector:
                s = items[0]
                hint = (f"{M.KIND_NAMES.get(s.kind, s.kind)}  ·  {s.w:.0f} × {s.h:.0f}  at  "
                        f"{s.x:.0f}, {s.y:.0f}" + (f"  ·  {s.rotation:.0f}°" if s.rotation else ""))
            elif len(items) == 1 and not (items[0].a.item or items[0].b.item):
                hint = "Line: drag its ends to move them, its middle dot to bend it"
            elif len(items) == 1:
                hint = "Connector: drag its ends onto shapes, its middle dot to bend it"
            elif items:
                n = len(self.ctl.combinable())
                hint = f"{len(items)} selected" + (
                    "  ·  right-click to merge them into one shape" if n >= 2 else "")
            else:
                hint = ("Double-click a shape to type in it, or empty space for a text box. "
                        "Space + drag pans; ⌘/Ctrl + scroll zooms")
        self.status.emit(hint)

    def leaveEvent(self, event):
        if self.ctl.hover:
            self.ctl.hover = ""
            self.update()
        super().leaveEvent(event)
