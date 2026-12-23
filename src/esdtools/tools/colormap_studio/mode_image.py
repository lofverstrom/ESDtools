"""
mode_image.py  (Colormap Studio)

From image: a colormap made from a picture of a colorbar (FromImageMode).

    [Open picture…] [Paste]  [Continuous][Banded]   Most stops [24]  [Rotate] [Reverse]
    +--------------------------------------------------------------------+
    |   the picture, with the line drawn along its bar (Start -> End)     |
    +--------------------------------------------------------------------+
    From the picture  [=========== the colors under the line ===========]
    Colormap          [=========== what is made of them ================]
    8 color stops ...   Closest named colormap: viridis (close)
    [Edit in Discretize] [Edit in Rebalance]                        [Clear]

Open a picture (or paste one, or drop a file on the tab); a line is put
along the bar it finds, and dragging draws another (drag an end to move
it; Shift keeps it level or upright; Rotate turns the picture a quarter turn,
so an upright bar lies along the wide way). What is made of the colors:

    the picture     Continuous                      Banded
    banded          its band colors spread evenly   one color per band
                    end to end (first 0, last 1),
                    blended between
    smooth          the fewest stops that follow    the continuous one cut
                    it (Most stops)                 into so many bands (Bands)

The arithmetic is in image_cmap.py
(no Qt). The picture itself is not kept in a project, only the colors read
from it (so a project file holds no screenshot of anything else on the screen).

Borrowed: Qt's QImage reading (https://doc.qt.io/qt-6/qimage.html) and its
clipboard (https://doc.qt.io/qt-6/qclipboard.html#image).
"""
from __future__ import annotations

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from typing import Dict, List, Optional, Tuple

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QKeySequence, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget,
)

import cmap_utils as cu
import image_cmap as IC
from mode_common import (
    UI_FS, UI_LABEL, _danger_button, _field_label, _ghost_button, _number_field, _pal,
    _title_row, segment_pair, style_segment,
)
from widgets import DiscreteBar, FoldRow, GradientBar

#: The longest side a picture is kept at (a bigger one is scaled down).
LONGEST = 3000
#: Pixels (on screen) from an end of the line that grab that end.
GRAB = 12
#: Picture files offered by Open.
FILE_TYPES = "Pictures (*.png *.jpg *.jpeg *.bmp *.gif *.tif *.tiff *.webp)"
#: What is made (the buttons), and what a picture is (image_cmap.guess_kind).
CONTINUOUS, BANDED = "continuous", "banded"
SMOOTH = "smooth"
MOST_DEFAULT = 24
#: Bands made of a smooth picture (Banded), at first.
BANDS_DEFAULT = 10
BANDS_MAX = 64
#: Room left right of the two bars (so they don't run to the window's edge).
BAR_RIGHT = 40
#: Clipboard formats that may hold a picture (macOS's names too).
PICTURE_FORMATS = ("png", "tiff", "tif", "jpeg", "jpg", "bmp", "gif", "image")


def qimage_to_array(img: QImage) -> Optional[np.ndarray]:
    """A QImage as an H x W x 4 uint8 array (RGBA), or None."""
    if img is None or img.isNull():
        return None
    img = img.convertToFormat(QImage.Format_RGBA8888)
    w, h, bpl = img.width(), img.height(), img.bytesPerLine()
    raw = np.frombuffer(img.constBits(), np.uint8, count=img.sizeInBytes())
    return raw.reshape(h, bpl)[:, :w * 4].reshape(h, w, 4).copy()


def array_to_qimage(a: np.ndarray) -> QImage:
    """An H x W x 3 or 4 uint8 array as a QImage (a copy)."""
    a = np.asarray(a)
    if a.shape[-1] == 3:
        a = np.concatenate([a, np.full(a.shape[:2] + (1,), 255, np.uint8)], axis=-1)
    a = np.ascontiguousarray(a.astype(np.uint8))
    h, w = a.shape[:2]
    return QImage(a.data, w, h, 4 * w, QImage.Format_RGBA8888).copy()


def clipboard_picture():
    """(the picture on the clipboard as a QImage, or a file path to one, or
    None; what the clipboard holds, in words, for a message).

    Tried in turn: the clipboard's picture; any of its formats that is a
    picture's (a screenshot on macOS is "public.png" or "public.tiff"); a
    file copied (Finder, Explorer); a path copied as text.
    Borrowed: QMimeData's formats and data (https://doc.qt.io/qt-6/qmimedata.html)."""
    import os
    cb = QApplication.clipboard()
    md = cb.mimeData()
    formats = list(md.formats()) if md is not None else []
    if md is not None and md.hasImage():
        obj = md.imageData()
        img = obj if isinstance(obj, QImage) else (
            obj.toImage() if hasattr(obj, "toImage") else None)
        if img is not None and not img.isNull():
            return img, ""
    img = cb.image()
    if img is not None and not img.isNull():
        return img, ""
    for fmt in formats:
        if any(k in fmt.lower() for k in PICTURE_FORMATS):
            try:
                img = QImage.fromData(md.data(fmt))
            except Exception:                  # noqa: BLE001 - not one Qt reads
                continue
            if not img.isNull():
                return img, ""
    if md is not None:
        for url in md.urls():
            if url.isLocalFile():
                return url.toLocalFile(), ""
        text = (md.text() or "").strip().strip('"').strip("'")
        if text.startswith("file://"):
            from PySide6.QtCore import QUrl
            text = QUrl(text).toLocalFile()
        if text and "\n" not in text and os.path.isfile(os.path.expanduser(text)):
            return os.path.expanduser(text), ""
    held = ", ".join(formats[:4]) if formats else "nothing"
    return None, held


class ImageCanvas(QWidget):
    """The picture, fitted to the widget, with the line along its bar."""

    #: The line moved (while dragging too).
    lineChanged = Signal()
    #: A picture file dropped on it (its path).
    fileDropped = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(170)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.image: Optional[QImage] = None
        #: The line's ends, in the picture's pixels.
        self.p0: Optional[QPointF] = None
        self.p1: Optional[QPointF] = None
        self._drag: Optional[str] = None        # "p0", "p1" or "new"
        self.empty_text = ("Open a picture of a colorbar, paste one (Ctrl+V), "
                           "or drop a picture file here.")

    # -- what is shown --------------------------------------------------------
    def set_image(self, image: Optional[QImage]):
        self.image = image
        self.p0 = self.p1 = None
        self.update()

    def set_line(self, p0: Tuple[float, float], p1: Tuple[float, float]):
        self.p0, self.p1 = QPointF(*p0), QPointF(*p1)
        self.update()

    def line(self) -> Optional[Tuple[Tuple[float, float], Tuple[float, float]]]:
        if self.p0 is None or self.p1 is None:
            return None
        return (self.p0.x(), self.p0.y()), (self.p1.x(), self.p1.y())

    def _fit(self) -> Tuple[float, float, float]:
        """(scale, left, top) of the picture in the widget."""
        if self.image is None:
            return 1.0, 0.0, 0.0
        w, h = self.image.width(), self.image.height()
        r = self.rect().adjusted(8, 8, -8, -8)
        scale = min(r.width() / max(1, w), r.height() / max(1, h))
        # Enlarged, by whole screen pixels per picture pixel (each pixel a
        # sharp square, not a blur), 8 at most.
        dpr = self._dpr()
        dev = min(scale * dpr, 8.0)
        if dev >= 1.0:
            dev = float(int(dev))
        scale = dev / dpr
        left = r.left() + (r.width() - w * scale) / 2
        top = r.top() + (r.height() - h * scale) / 2
        return scale, left, top

    def _dpr(self) -> float:
        try:
            return max(1.0, float(self.devicePixelRatioF()))
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            return 1.0

    def _shown(self, s: float):
        """The picture at the size it is drawn, in screen pixels: made
        smaller once, carefully (Qt's smooth scaling, kept until the size
        changes), rather than by the painter at each paint, which blurred
        it; drawn larger with each pixel a square (see _fit)."""
        dpr = self._dpr()
        w = int(round(self.image.width() * s * dpr))
        h = int(round(self.image.height() * s * dpr))
        if w >= self.image.width():
            return None                        # (as it is, no smoothing)
        key = (id(self.image), w, h)
        if getattr(self, "_cache_key", None) != key:
            small = self.image.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
            small.setDevicePixelRatio(dpr)
            self._cache_key, self._cache = key, small
        return self._cache

    def _to_screen(self, p: QPointF) -> QPointF:
        s, x, y = self._fit()
        return QPointF(x + (p.x() + 0.5) * s, y + (p.y() + 0.5) * s)

    def _to_image(self, p: QPointF) -> QPointF:
        s, x, y = self._fit()
        w, h = self.image.width(), self.image.height()
        return QPointF(min(max((p.x() - x) / s - 0.5, 0), w - 1),
                       min(max((p.y() - y) / s - 0.5, 0), h - 1))

    def paintEvent(self, _event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        rect = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        painter.setPen(QPen(QColor(_pal("#3A3B42")), 1, Qt.DashLine if self.image is None
                            else Qt.SolidLine))
        painter.setBrush(QColor(_pal("#1C1D22")))
        painter.drawRoundedRect(rect, 10, 10)
        if self.image is None:
            painter.setPen(QColor(_pal("#9C9CA8")))
            f = painter.font()
            f.setPixelSize(UI_FS)
            painter.setFont(f)
            painter.drawText(rect.adjusted(20, 0, -20, 0), Qt.AlignCenter | Qt.TextWordWrap,
                             self.empty_text)
            return
        s, x, y = self._fit()
        small = self._shown(s)
        if small is not None:
            painter.drawImage(QPointF(x, y), small)
        else:
            painter.setRenderHint(QPainter.SmoothPixmapTransform, False)
            painter.drawImage(QRectF(x, y, self.image.width() * s, self.image.height() * s),
                              self.image)
            painter.setRenderHint(QPainter.SmoothPixmapTransform, True)
        if self.p0 is None or self.p1 is None:
            return
        a, b = self._to_screen(self.p0), self._to_screen(self.p1)
        # Dark under light, so the line shows on any color.
        painter.setPen(QPen(QColor(0, 0, 0, 170), 4, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(a, b)
        painter.setPen(QPen(QColor("#FFFFFF"), 2, Qt.SolidLine, Qt.RoundCap))
        painter.drawLine(a, b)
        for p, word, fill in ((a, "Start", "#FFFFFF"), (b, "End", "#111111")):
            painter.setPen(QPen(QColor("#111111" if fill == "#FFFFFF" else "#FFFFFF"), 2))
            painter.setBrush(QColor(fill))
            painter.drawEllipse(p, 6, 6)
            f = painter.font()
            f.setPixelSize(12)
            f.setBold(True)
            painter.setFont(f)
            box = QRectF(p.x() - 30, p.y() + 9, 60, 16)
            if box.bottom() > self.height() - 2:
                box.moveBottom(p.y() - 9)
            painter.setPen(QColor(0, 0, 0, 200))
            painter.drawText(box.translated(1, 1), Qt.AlignCenter, word)
            painter.setPen(QColor("#FFFFFF"))
            painter.drawText(box, Qt.AlignCenter, word)

    # -- dragging -------------------------------------------------------------
    def _near(self, pos: QPointF) -> Optional[str]:
        for key in ("p0", "p1"):
            p = getattr(self, key)
            if p is not None:
                q = self._to_screen(p)
                if (q - pos).manhattanLength() <= GRAB * 1.4:
                    return key
        return None

    def mousePressEvent(self, event):
        if self.image is None or event.button() != Qt.LeftButton:
            return super().mousePressEvent(event)
        pos = event.position()
        self._drag = self._near(pos)
        if self._drag is None:
            self._drag = "new"
            self.p0 = self.p1 = self._to_image(pos)
        self.update()

    def mouseMoveEvent(self, event):
        pos = event.position()
        if self._drag is None:
            self.setCursor(Qt.SizeAllCursor if self.image is not None and self._near(pos)
                           else Qt.CrossCursor)
            return
        p = self._to_image(pos)
        moving = "p1" if self._drag in ("new", "p1") else "p0"
        other = self.p0 if moving == "p1" else self.p1
        if event.modifiers() & Qt.ShiftModifier and other is not None:
            d = p - other
            p = QPointF(p.x(), other.y()) if abs(d.x()) >= abs(d.y()) else QPointF(other.x(), p.y())
        setattr(self, moving, p)
        self.update()
        if self.p0 is not None and (self.p1 - self.p0).manhattanLength() >= 3:
            self.lineChanged.emit()

    def mouseReleaseEvent(self, event):
        if self._drag is not None:
            self._drag = None
            self.update()
            if self.p0 is not None and (self.p1 - self.p0).manhattanLength() >= 3:
                self.lineChanged.emit()
        super().mouseReleaseEvent(event)

    # -- dropping a file ------------------------------------------------------
    def dragEnterEvent(self, event):
        md = event.mimeData()
        if md.hasUrls() or md.hasImage():
            event.acceptProposedAction()

    def dropEvent(self, event):
        md = event.mimeData()
        for url in md.urls():
            if url.isLocalFile():
                self.fileDropped.emit(url.toLocalFile())
                event.acceptProposedAction()
                return
        if md.hasImage():
            page = self.parent()
            while page is not None and not hasattr(page, "set_picture"):
                page = page.parent()
            if page is not None:
                page.set_picture(QImage(md.imageData()))
            event.acceptProposedAction()


class FromImageMode(QWidget):
    """A colormap read from a picture of a colorbar (see the module)."""

    colormapChanged = Signal(list)
    #: ("discretize" or "rebalance", the colors): open them on that tab.
    sendTo = Signal(str, list)
    #: Words for the status bar.
    message = Signal(str)

    STUDIO_KEY = "image"

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFocusPolicy(Qt.StrongFocus)
        #: What is made: CONTINUOUS or BANDED (the buttons).
        self.kind = CONTINUOUS
        self._kind_chosen = False               # (chosen by hand: kept for a new line)
        #: What the picture is: SMOOTH or BANDED (found in it).
        self.picture_kind = SMOOTH
        self.most = MOST_DEFAULT
        self.n_bands = BANDS_DEFAULT
        self._array: Optional[np.ndarray] = None
        #: The colors under the line (STEPS, start to end), hex.
        self.samples: List[str] = []
        self._result: List[str] = []
        self._candidates: Optional[Dict[str, List[str]]] = None
        self._bands: List[str] = []

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 16, 20, 16)
        root.setSpacing(12)
        root.addLayout(_title_row(
            "From image",
            "Open or paste a picture of a colorbar, then drag a line along the bar "
            "from one end to the other."))

        # A FoldRow: too narrow for one line, the right-hand group goes under
        # the left-hand one (no sideways scrolling).
        self.top_fold = FoldRow()
        top = self.top_fold.first
        self.open_btn = _ghost_button("Open picture…", self.open_file)
        self.open_btn.setToolTip("A picture file of a colorbar (PNG, JPEG ...)")
        self.paste_btn = _ghost_button("Paste", self.paste)
        self.paste_btn.setToolTip("A picture copied to the clipboard (a screenshot, say)")
        top.addWidget(self.open_btn)
        top.addWidget(self.paste_btn)
        top.addSpacing(12)
        self.kind_btns = segment_pair(
            "Continuous", "Banded",
            "Colors that blend into each other. A banded picture's colors are spread "
            "evenly from end to end, blended between",
            "Blocks of one color each: one per band of the picture")
        for i, btn in enumerate(self.kind_btns):
            btn.clicked.connect(lambda _c=False, k=(CONTINUOUS, BANDED)[i]:
                                self.set_kind(k, True))
            top.addWidget(btn)
        top = self.top_fold.second
        self.most_label = _field_label("Most stops")
        top.addWidget(self.most_label)
        self.most_field = _number_field(
            self.most, IC.FEWEST_STOPS, IC.MOST_STOPS,
            tooltip="The most color stops a smooth colormap is made of (fewer are used "
                    "when fewer follow the picture just as well)")
        self.most_field.valueEdited.connect(self._on_most)
        top.addWidget(self.most_field)
        top.addSpacing(8)
        self.rotate_btn = _ghost_button("Rotate", self.rotate)
        self.rotate_btn.setToolTip("Turn the picture a quarter turn: an upright colorbar "
                                   "lies the wide way, its bottom on the left")
        top.addWidget(self.rotate_btn)
        self.swap_btn = _ghost_button("Reverse", self.swap_ends)
        self.swap_btn.setToolTip("Read the bar the other way: its end becomes the start")
        top.addWidget(self.swap_btn)
        root.addWidget(self.top_fold)

        self.canvas = ImageCanvas(self)
        self.canvas.lineChanged.connect(self._on_line)
        self.canvas.fileDropped.connect(self.open_path)
        root.addWidget(self.canvas, 1)

        grid = QVBoxLayout()
        grid.setSpacing(6)
        for attr, words, tip in (
                ("picture_bar", "From the picture",
                 "The colors under the line, from Start to End"),
                ("result_bar", "Colormap", "The colormap made of them")):
            row = QHBoxLayout()
            row.setSpacing(10)
            lab = QLabel(words)
            lab.setStyleSheet(UI_LABEL)
            lab.setFixedWidth(130)
            row.addWidget(lab)
            bar = GradientBar(height=30)
            bar.setToolTip(tip)
            setattr(self, attr, bar)
            row.addWidget(bar, 1)
            if attr == "result_bar":
                self.band_bar = DiscreteBar(height=30)
                self.band_bar.setToolTip(tip)
                self.band_bar.hide()
                row.addWidget(self.band_bar, 1)
            row.addSpacing(BAR_RIGHT)
            grid.addLayout(row)
        root.addLayout(grid)

        self.info = QLabel("")
        self.info.setStyleSheet(UI_LABEL)
        self.info.setWordWrap(True)
        root.addWidget(self.info)

        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.to_discretize = _ghost_button("Edit in Discretize", lambda: self._send("discretize"))
        self.to_discretize.setToolTip(
            "Its colors as boxes on the Discretize tab, to change one by one")
        self.to_rebalance = _ghost_button("Edit in Rebalance", lambda: self._send("rebalance"))
        self.to_rebalance.setToolTip("On the Rebalance tab, to move where its colors sit")
        foot.addWidget(self.to_discretize)
        foot.addWidget(self.to_rebalance)
        foot.addStretch(1)
        self.clear_btn = _danger_button("Clear", self._ask_reset)
        self.clear_btn.setToolTip("Take the picture away and start again")
        foot.addWidget(self.clear_btn)
        root.addLayout(foot)

        paste = QShortcut(QKeySequence(QKeySequence.Paste), self)
        paste.setContext(Qt.WidgetWithChildrenShortcut)
        paste.activated.connect(self.paste)
        self.canvas.setFocusPolicy(Qt.ClickFocus)
        self._update_rotate()
        self._refresh()

    def showEvent(self, event):
        # (so Ctrl/Cmd+V pastes as soon as the tab is opened)
        super().showEvent(event)
        try:
            self.setFocus()
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass

    def _say(self, text: str):
        """Words where they are seen: on the tab, and the status bar."""
        self.info.setText(text)
        self.message.emit(text)

    # -- the picture ----------------------------------------------------------
    def open_file(self):
        path, _f = QFileDialog.getOpenFileName(self, "Open a picture of a colorbar", "",
                                               FILE_TYPES)
        if path:
            self.open_path(path)

    def open_path(self, path: str) -> bool:
        img = QImage(path)
        if img.isNull():
            self._say("That file couldn't be read as a picture.")
            return False
        self.set_picture(img)
        return True

    def paste(self):
        """The picture on the clipboard (see clipboard_picture)."""
        got, held = clipboard_picture()
        if isinstance(got, str):
            self.open_path(got)
        elif got is not None:
            self.set_picture(got)
        else:
            self._say("There is no picture on the clipboard (it holds: " + held + "). Copy "
                      "one, or take a screenshot to the clipboard (on a Mac: Cmd+Ctrl+Shift+4), "
                      "and paste again.")

    def set_picture(self, img: QImage):
        """Show `img`, put a line along the bar it seems to have, and read it."""
        if img is None or img.isNull():
            return
        if max(img.width(), img.height()) > LONGEST:
            img = img.scaled(LONGEST, LONGEST, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        self.use_picture(qimage_to_array(img), img)

    def use_picture(self, array: Optional[np.ndarray], img):
        """The picture as pixels (H x W x 3 or 4) and as shown (`img`)."""
        if array is None:
            return
        self._array = array
        self.canvas.set_image(img)
        self._kind_chosen = False
        self._update_rotate()
        p0, p1 = IC.guess_line(self._array)
        self.canvas.set_line(p0, p1)
        self._read_line()

    def rotate(self):
        """The picture a quarter turn clockwise (an upright bar's bottom to the
        left), the line turned with it."""
        if self._array is None:
            return
        h = self._array.shape[0]
        line = self.canvas.line()
        self._array = np.ascontiguousarray(np.rot90(self._array, k=-1))
        self.canvas.set_image(array_to_qimage(self._array))
        if line is not None:
            # (x, y) -> (h - 1 - y, x): where a pixel goes in a clockwise turn
            self.canvas.set_line(*[(h - 1 - y, x) for x, y in line])
        self._update_rotate()
        self._read_line()

    def _update_rotate(self):
        a = self._array
        self.rotate_btn.setEnabled(a is not None)
        tall = a is not None and a.shape[0] > a.shape[1]
        self.rotate_btn.setToolTip(
            "Turn the picture a quarter turn: this upright colorbar then lies the wide way, "
            "its bottom on the left" if tall else "Turn the picture a quarter turn")

    def swap_ends(self):
        line = self.canvas.line()
        if line is not None:
            self.canvas.set_line(line[1], line[0])
            self._read_line()
        elif self.samples:
            self.samples = self.samples[::-1]
            self._refresh()

    def _on_line(self):
        self._read_line()

    def _read_line(self):
        line = self.canvas.line()
        if self._array is None or line is None:
            return
        rgb = IC.trim_ends(IC.sample_line(self._array, *line))
        self.samples = IC.hex_list(rgb)
        self._refresh()

    # -- choices --------------------------------------------------------------
    def set_kind(self, kind: str, by_hand: bool = False):
        self.kind = BANDED if kind == BANDED else CONTINUOUS
        if by_hand:
            self._kind_chosen = True
        self._show_kind()
        self._refresh()

    def _show_kind(self):
        """The buttons, and the number beside them: Most stops (continuous,
        of a smooth picture), Bands (banded, of a smooth picture: so many;
        of a banded picture: as many as it has, greyed)."""
        style_segment(self.kind_btns, 1 if self.kind == BANDED else 0)
        if self.kind == CONTINUOUS and self.picture_kind == SMOOTH:
            self.most_label.setText("Most stops")
            self._field_to(self.most, IC.FEWEST_STOPS, IC.MOST_STOPS)
            self.most_field.setToolTip(
                "The most color stops the colormap is made of (fewer are used when fewer "
                "follow the picture just as well)")
            on = True
        elif self.picture_kind == SMOOTH:
            self.most_label.setText("Bands")
            self._field_to(self.n_bands, 2, BANDS_MAX)
            self.most_field.setToolTip("How many bands the colormap is cut into")
            on = True
        else:
            self.most_label.setText("Bands")
            self._field_to(len(self._bands), 2, BANDS_MAX)
            self.most_field.setToolTip("The bands found in the picture")
            on = False
        self.most_label.setEnabled(on)
        self.most_field.setEnabled(on)

    def _field_to(self, value: int, lo: int, hi: int):
        f = self.most_field
        f._min, f._max = lo, hi                 # (NumberField's range)
        f.set_value(max(lo, min(hi, int(value))))

    def _on_most(self, n: int):
        if self.picture_kind == SMOOTH and self.kind == BANDED:
            self.n_bands = int(n)
        elif self.picture_kind == SMOOTH:
            self.most = int(n)
        else:
            return
        self._refresh()

    # -- the result -----------------------------------------------------------
    def _rgb(self) -> np.ndarray:
        if not self.samples:
            return np.zeros((0, 3))
        return np.array([IC.from_hex(c) for c in self.samples])

    def colors(self) -> List[str]:
        return list(self._result)

    def _refresh(self):
        has = len(self.samples) >= 2
        for w in (self.swap_btn, self.clear_btn):
            w.setEnabled(has or self._array is not None)
        self.to_discretize.setEnabled(has)
        self.to_rebalance.setEnabled(has)
        self._bands: List[str] = []
        if not has:
            self._result = []
            self.picture_kind = SMOOTH
            self.picture_bar.set_colors([])
            self.result_bar.set_colors([])
            self.band_bar.hide()
            self.result_bar.show()
            self._show_kind()
            self.info.setText("No colormap yet.")
            return
        rgb = self._rgb()
        self.picture_bar.set_colors(self.samples)
        # What the picture is (each line read again), and what is made of it
        # unless chosen by hand: a banded picture banded, a smooth one continuous.
        self.picture_kind = IC.guess_kind(rgb)
        if self.picture_kind == BANDED:
            self._bands = IC.band_colors(rgb)
            if len(self._bands) < 2:
                self.picture_kind = SMOOTH
        if not self._kind_chosen:
            self.kind = BANDED if self.picture_kind == BANDED else CONTINUOUS
        self._show_kind()
        uneven = self.picture_kind == BANDED and IC.bands_uneven(rgb)
        if self.picture_kind == BANDED and self.kind == BANDED:
            self._result = list(self._bands)
            words = f"{len(self._bands)} bands, one color each."
            if uneven:
                words += " (They differ in width in the picture; here each band gets the same.)"
        elif self.picture_kind == BANDED:
            # The bands' colors as anchors, first at 0, last at 1, the rest
            # evenly between, blended in between (256 colors).
            self._result = IC.resample(self._bands, 256)
            words = (f"The picture's {len(self._bands)} band colors, spread evenly from "
                     "end to end and blended between.")
        elif self.kind == BANDED:
            smooth = IC.stops_to_colors(IC.smooth_stops(rgb, IC.MOST_STOPS))
            self._result = IC.resample(smooth, self.n_bands)
            words = f"The picture cut into {self.n_bands} bands."
        else:
            stops = IC.smooth_stops(rgb, self.most)
            self._result = IC.stops_to_colors(stops)
            err = IC.worst_error(rgb, self._result)
            words = (f"{len(stops)} color stops; it strays from the picture by "
                     f"{err * 100:.0f}% at most.")
        if self.kind == BANDED:
            self.band_bar.set_colors(self._result)
            self.band_bar.set_n_boxes(len(self._result))
            self.result_bar.hide()
            self.band_bar.show()
        else:
            self.result_bar.set_colors(self._result)
            self.band_bar.hide()
            self.result_bar.show()
        name, rev, d = IC.closest(self._result, self._named())
        if name:
            words += (f"   Closest named colormap: {name}{' reversed' if rev else ''} "
                      f"({IC.likeness_words(d)}).")
        self.info.setText(words)
        self._emit()

    def _named(self) -> Dict[str, List[str]]:
        """matplotlib's colormaps' colors (64 each), read once."""
        if self._candidates is None:
            out: Dict[str, List[str]] = {}
            for name in cu.all_colormap_names():
                try:
                    out[name] = IC.hex_list(np.array(cu.sample_colormap(name, 64))[:, :3])
                except Exception:              # noqa: BLE001 - not in this matplotlib
                    continue
            self._candidates = out
        return self._candidates

    def _emit(self):
        if len(self._result) >= 2:
            self.colormapChanged.emit(list(self._result))

    def emit_current(self):
        self._emit()

    def _send(self, where: str):
        if len(self._result) >= 2:
            self.sendTo.emit(where, list(self._result))

    def _ask_reset(self):
        from widgets import confirm
        if confirm(self, "Clear", "Take the picture away and start again?"):
            self.reset()

    def reset(self):
        self._array = None
        self.samples = []
        self._result = []
        self.kind = CONTINUOUS
        self._kind_chosen = False
        self.most = MOST_DEFAULT
        self.n_bands = BANDS_DEFAULT
        self.canvas.empty_text = ("Open a picture of a colorbar, paste one (Ctrl+V), "
                                  "or drop a picture file here.")
        self.canvas.set_image(None)
        self._update_rotate()
        self._refresh()

    # -- project --------------------------------------------------------------
    def project_state(self) -> dict:
        """The colors read and the choices (not the picture: see the module)."""
        return {"samples": list(self.samples), "kind": self.kind,
                "kind_chosen": self._kind_chosen, "most": self.most, "bands": self.n_bands}

    def load_project_state(self, data: dict):
        if not isinstance(data, dict):
            return
        samples = [c for c in data.get("samples", []) or [] if isinstance(c, str)
                   and len(c) == 7 and c.startswith("#")]
        self._array = None
        self.canvas.set_image(None)
        try:
            self.most = int(max(IC.FEWEST_STOPS, min(IC.MOST_STOPS,
                                                     int(data.get("most", MOST_DEFAULT)))))
        except (TypeError, ValueError):
            self.most = MOST_DEFAULT
        try:
            self.n_bands = int(max(2, min(BANDS_MAX, int(data.get("bands", BANDS_DEFAULT)))))
        except (TypeError, ValueError):
            self.n_bands = BANDS_DEFAULT
        # ("smooth": what Continuous was called)
        self.kind = BANDED if data.get("kind") == BANDED else CONTINUOUS
        self._kind_chosen = bool(data.get("kind_chosen", False))
        self.samples = samples
        if samples:
            self.canvas.empty_text = ("The picture isn't kept in a project, only the colors "
                                      "read from it (below). Open or paste it again to "
                                      "draw another line.")
        self._update_rotate()
        self._refresh()
