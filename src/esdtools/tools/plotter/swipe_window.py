"""
swipe_window.py

Swipe compare (the map toolbar's split button; render/swipe.py): two
versions of the plot on top of each other, and a line to drag across: the
left side's picture shows on its left, the right side's on its right. Each
side is the plot as it is or one of its layers alone, at a time step of its
own: January against July, one model against another, a field against its
anomaly. "Same colors on both sides" gives the two one color range, so a
color means the same value on each.

Reading goes through the page's own worker (page.jobs: the files are never
read from two threads); drawing is on a thread of its own. Nothing on the
page changes.
"""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPen
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QSizePolicy, QVBoxLayout,
                               QWidget)

from esdtools.render import swipe as SW

#: Where the line starts (a share of the width), and a key press's step.
START = 0.5
KEY_STEP = 0.02


class SwipeView(QWidget):
    """Picture A, and B over it right of the line (B scaled to meet A's map).
    What each side is and any note are said above it (the window's row), so
    nothing covers the figure's own titles."""
    moved = Signal(float)
    said = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.a: Optional[QImage] = None
        self.b: Optional[QImage] = None
        self.a_axes = self.b_axes = None
        self.split = START
        self.words = ("", "")
        self.note = "Drawing…"
        self.setMinimumSize(320, 220)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCursor(Qt.SplitHCursor)
        self.setMouseTracking(False)

    #: Said when the two sides are laid out differently (a colorbar on one).
    SCALED = "Laid out differently: the right side is scaled so the maps meet"

    def set_pictures(self, a, a_axes, b, b_axes) -> None:
        self.a, self.a_axes, self.b, self.b_axes = a, a_axes, b, b_axes
        self.note = self.SCALED if a_axes and b_axes and \
            SW.laid_out_differently(a_axes, b_axes) else ""
        self.said.emit()
        self.update()

    def set_note(self, text: str) -> None:
        self.note = text
        self.said.emit()
        self.update()

    def set_split(self, share: float) -> None:
        self.split = min(max(float(share), 0.0), 1.0)
        self.moved.emit(self.split)
        self.update()

    # -- painting -------------------------------------------------------------------
    def _b_rect(self) -> QRectF:
        """Where picture B goes (logical pixels): over A, its map on A's."""
        b = self.b
        w = b.width() / b.devicePixelRatio()
        h = b.height() / b.devicePixelRatio()
        if self.a_axes and self.b_axes and not SW.aligned(self.a_axes, self.b_axes):
            sx, sy, dx, dy = SW.align(self.a_axes, self.b_axes)
            return QRectF(dx, dy, w * sx, h * sy)
        return QRectF(0, 0, w, h)

    def paintEvent(self, event):                 # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.fillRect(self.rect(), QColor("white"))
        if self.a is None or self.b is None:
            p.setPen(QColor("#6B7280"))
            p.drawText(self.rect(), Qt.AlignCenter, self.note)
            return
        x = self.split * self.width()
        p.drawImage(QPointF(0, 0), self.a)
        p.save()
        p.setClipRect(QRectF(x, 0, self.width() - x, self.height()))
        p.drawImage(self._b_rect(), self.b)
        p.restore()
        # The line: white with a dark edge (seen on any colors), and its handle.
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(0, 0, 0, 110), 4))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        p.setPen(QPen(QColor("white"), 2))
        p.drawLine(QPointF(x, 0), QPointF(x, self.height()))
        r = 15
        cy = self.height() / 2
        p.setPen(QPen(QColor(0, 0, 0, 120), 1.5))
        p.setBrush(QColor("white"))
        p.drawEllipse(QPointF(x, cy), r, r)
        p.setPen(QPen(QColor("#374151"), 2))
        for sign in (-1, 1):
            tip = x + sign * 9
            p.drawLine(QPointF(x + sign * 3, cy), QPointF(tip, cy))
            p.drawLine(QPointF(tip, cy), QPointF(tip - sign * 4, cy - 4))
            p.drawLine(QPointF(tip, cy), QPointF(tip - sign * 4, cy + 4))

    # -- the line ---------------------------------------------------------------------
    def mousePressEvent(self, event):            # noqa: N802
        if event.button() == Qt.LeftButton and self.width() > 0:
            self.set_split(event.position().x() / self.width())

    def mouseMoveEvent(self, event):             # noqa: N802
        if event.buttons() & Qt.LeftButton and self.width() > 0:
            self.set_split(event.position().x() / self.width())

    def keyPressEvent(self, event):              # noqa: N802
        if event.key() == Qt.Key_Left:
            self.set_split(self.split - KEY_STEP)
        elif event.key() == Qt.Key_Right:
            self.set_split(self.split + KEY_STEP)
        else:
            super().keyPressEvent(event)


class SwipeWindow(QDialog):
    """See the module. `page`: the Plot page (its layers, store, map, figure)."""

    def __init__(self, page, parent=None):
        super().__init__(parent)
        from esdtools.ui import studio as studio_ui
        from esdtools.ui.widgets import Switch
        S = studio_ui.studio()
        self.C, self.T = C, T = S.C, S.T
        self.page = page
        self._seq = 0
        self._closed = False
        self.setWindowTitle("Swipe compare")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        self.resize(1000, 720)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 14, 18, 14)
        col.setSpacing(8)
        col.addWidget(C.label("Drag the line across the plot (or use ← →): the left "
                              "side shows on its left, the right side on its right.",
                              T.LABEL_SMALL, wrap=True))
        sides = QHBoxLayout()
        sides.setSpacing(18)
        self.show_box: List[QComboBox] = []
        self.time_box: List[QComboBox] = []
        for name in ("Left", "Right"):
            box = QVBoxLayout()
            box.setSpacing(4)
            box.addWidget(C.label(name, T.LABEL_STRONG))
            row = QHBoxLayout()
            row.setSpacing(8)
            show, when = QComboBox(), QComboBox()
            for combo, tip in ((show, "The plot as it is, or one layer alone"),
                               (when, "The time step this side shows")):
                combo.setToolTip(tip)
                combo.setFixedHeight(getattr(T, "UI_CTRL_H", 30))
                if getattr(T, "COMBO", ""):
                    combo.setStyleSheet(T.COMBO)          # (the app's dropdowns)
                combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
                combo.setMinimumContentsLength(14)
            show.currentIndexChanged.connect(lambda _i, s=len(self.show_box): self._on_show(s))
            when.currentIndexChanged.connect(lambda _i: self._redraw_soon())
            row.addWidget(show)
            row.addWidget(when)
            row.addStretch(1)
            box.addLayout(row)
            self.show_box.append(show)
            self.time_box.append(when)
            sides.addLayout(box, 1)
        col.addLayout(sides)
        opts = QHBoxLayout()
        opts.setSpacing(8)
        self.same = Switch(True)
        self.same.setToolTip("Both sides with one color range (theirs together), so a color "
                             "means the same value on each. Typed levels already agree.")
        self.same.toggled.connect(lambda _on: self._redraw_soon())
        opts.addWidget(self.same)
        opts.addWidget(C.label("Same colors on both sides", T.LABEL))
        opts.addSpacing(16)
        self.swap_btn = C.ghost_button("⇄  Swap sides", self.swap, "Left becomes right")
        opts.addWidget(self.swap_btn)
        opts.addStretch(1)
        col.addLayout(opts)
        self.view = SwipeView(self)
        heads = QHBoxLayout()
        heads.setSpacing(8)
        self.left_words = C.label("", T.LABEL_STRONG)
        self.note_words = C.label("", T.LABEL_SMALL)
        self.right_words = C.label("", T.LABEL_STRONG)
        heads.addWidget(self.left_words)
        heads.addStretch(1)
        heads.addWidget(self.note_words)
        heads.addStretch(1)
        heads.addWidget(self.right_words)
        col.addLayout(heads)
        self.view.said.connect(self._say)
        col.addWidget(self.view, 1)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.close_btn = C.danger_button("Close", self.close, "Close this window")
        bottom.addWidget(self.close_btn)
        col.addLayout(bottom)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(200)
        self._timer.timeout.connect(self.redraw)
        self._fill_choices()

    def _say(self) -> None:
        a, b = self.view.words
        self.left_words.setText(f"◀  {a}" if a else "")
        self.right_words.setText(f"{b}  ▶" if b else "")
        self.note_words.setText(self.view.note if self.view.a is not None else
                                self.view.note or "")

    # -- what each side shows ---------------------------------------------------------
    def _specs(self):
        return list(getattr(self.page, "_layers", []) or [])

    def _times(self):
        try:
            return self.page._times()
        except Exception:                          # noqa: BLE001 - no time then
            return []

    def _fill_choices(self) -> None:
        specs, times = self._specs(), self._times()
        view = getattr(self.page, "_kind", "map") or "map"
        drawable = [d.index for d in (getattr(self.page, "_data", None) or [])
                    if getattr(d, "view", "map") == view and d.index < len(specs)]
        options = SW.choices(specs, drawable)
        # Two layers with colors: each alone (one field at two times, two
        # models ...); else the plot now and later (render/swipe.default_sides).
        start = SW.default_sides(specs, times, drawable)
        for combo, side in zip(self.show_box, start, strict=True):
            combo.blockSignals(True)
            combo.clear()
            for value, words in options:
                combo.addItem(words, value)
            combo.setCurrentIndex(max(0, combo.findData(side.what)))
            combo.blockSignals(False)
        for k, side in enumerate(start):
            self._fill_times(k, side)
        self._redraw_soon()

    def _fill_times(self, k: int, side: SW.Side) -> None:
        specs, times = self._specs(), self._times()
        labels = SW.steps(times, side, specs)
        combo = self.time_box[k]
        combo.blockSignals(True)
        combo.clear()
        for i, words in enumerate(labels):
            combo.addItem(words, i)
        step = side.step if side.step is not None else SW.now_step(times, side, specs)
        if labels and step is not None:
            combo.setCurrentIndex(int(step))
        combo.setVisible(bool(labels))
        combo.blockSignals(False)

    def side(self, k: int) -> SW.Side:
        what = self.show_box[k].currentData()
        what = -1 if what is None else int(what)
        step = self.time_box[k].currentData() if self.time_box[k].count() else None
        return SW.Side(what, None if step is None else int(step))

    def _on_show(self, k: int) -> None:
        what = self.show_box[k].currentData()
        self._fill_times(k, SW.Side(-1 if what is None else int(what)))
        self._redraw_soon()

    def swap(self) -> None:
        a, b = self.side(0), self.side(1)
        for k, s in ((0, b), (1, a)):
            combo = self.show_box[k]
            combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(s.what)))
            combo.blockSignals(False)
            self._fill_times(k, s)
        self._redraw_soon()

    # -- drawing ----------------------------------------------------------------------
    def _redraw_soon(self) -> None:
        self._timer.start()

    def resizeEvent(self, event):                # noqa: N802
        super().resizeEvent(event)
        self._redraw_soon()

    def redraw(self) -> None:
        """Read both sides (the page's worker), then draw them (a thread)."""
        page = self.page
        store = getattr(page, "_store", None)
        if store is None or self._closed:
            return
        self._seq += 1
        seq = self._seq
        specs, times = self._specs(), self._times()
        sides = (self.side(0), self.side(1))
        self.view.words = tuple(SW.words(specs, times, s) for s in sides)
        self.view.set_note("Drawing…")
        side_specs = [SW.side_specs(specs, times, s) for s in sides]
        same = self.same.isChecked()
        state = page.map_panel.state() if page.map_panel is not None else {}
        opts = [SW.options_for(page.figure_options(), sp, store) for sp in side_specs]
        dpr = self.view.devicePixelRatioF() or 1.0
        w, h = max(50, self.view.width()), max(50, self.view.height())
        view = getattr(page, "_kind", "map") or "map"

        own = [len(sp) for sp in side_specs]
        if view != "map":
            # The same axes on both sides: each with the other's data as ghosts.
            side_specs = [SW.with_ghosts(side_specs[0], side_specs[1]),
                          SW.with_ghosts(side_specs[1], side_specs[0])]

        def read():
            from esdtools.render import layer_data as LD
            out = []
            for sp, n in zip(side_specs, own, strict=True):
                datas, _problems = LD.prepare_layers(sp, store, skip_hidden=True)
                datas = [d for d in datas if getattr(d, "view", "map") == view]
                out.append(SW.mark_ghosts(datas, n))
            return out

        def draw(both):
            from esdtools.render import map_render
            from esdtools.render.defaults import detail_scale_for
            a, b = both
            if same:
                a, b = SW.same_colors(a, b)
            pics = []
            for datas, o in ((a, opts[0]), (b, opts[1])):
                o = dict(o, detail_scale=detail_scale_for(dpr, False))
                rgba, axes, _limits = map_render.render_view(
                    state, datas, int(w * dpr), int(h * dpr), 100.0 * dpr, o)
                pics.append((rgba, tuple(v / dpr for v in axes)))
            return pics

        def drawn(pics, error):
            if self._closed or seq != self._seq:
                return
            if error is not None:
                self.view.set_note(f"Couldn't draw: {error}")
                return
            images = []
            for rgba, axes in pics:
                img = QImage(rgba.data, rgba.shape[1], rgba.shape[0], rgba.strides[0],
                             QImage.Format_RGBA8888).copy()
                img.setDevicePixelRatio(dpr)
                images.append((img, axes))
            (a, a_axes), (b, b_axes) = images
            self.view.set_pictures(a, a_axes, b, b_axes)

        def got(both, error):
            from esdtools.ui import background
            if self._closed or seq != self._seq:
                return
            if error is not None:
                self.view.set_note(f"Couldn't read the data: {error}")
                return
            background.run(lambda: draw(both), drawn, name="swipe-draw")

        page.jobs.submit(read, got)

    def closeEvent(self, event):                 # noqa: N802
        self._closed = True
        super().closeEvent(event)
