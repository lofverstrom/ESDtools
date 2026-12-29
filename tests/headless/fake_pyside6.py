"""A small stand-in for PySide6, enough to import and drive Plot Studio's
panels without a display. Widgets keep the state the app reads back (text,
checked, visibility, items); anything else is accepted and ignored.

Signals follow PySide6's rule for slots: a slot gets as many of the signal's
arguments as it has positional parameters (defaults included), so a
`lambda k=kind: ...` wired to `clicked` gets `checked` in `k`, as in Qt.
"""
from __future__ import annotations

import inspect
import itertools
import os
import sys
import types

_counter = itertools.count(1000)


# ---------------------------------------------------------------------------
# permissive values
# ---------------------------------------------------------------------------
class _AnyVal:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return _AnyVal()

    def __call__(self, *a, **k):
        return _AnyVal()

    def __bool__(self):
        return True

    def __int__(self):
        return 100

    def __float__(self):
        return 100.0

    def __index__(self):
        return 100

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def __or__(self, o):
        return self

    __ror__ = __and__ = __rand__ = __or__

    def _num(self, o, op):
        return op(100, o if not isinstance(o, _AnyVal) else 100)

    def __add__(self, o): return self._num(o, lambda a, b: a + b)
    def __radd__(self, o): return self._num(o, lambda a, b: b + a)
    def __sub__(self, o): return self._num(o, lambda a, b: a - b)
    def __rsub__(self, o): return self._num(o, lambda a, b: b - a)
    def __mul__(self, o): return self._num(o, lambda a, b: a * b)
    def __rmul__(self, o): return self._num(o, lambda a, b: b * a)
    def __truediv__(self, o): return self._num(o, lambda a, b: a / b)
    def __rtruediv__(self, o): return self._num(o, lambda a, b: b / a)
    def __floordiv__(self, o): return self._num(o, lambda a, b: a // b)
    def __lt__(self, o): return False
    def __gt__(self, o): return False
    def __le__(self, o): return True
    def __ge__(self, o): return True
    def __neg__(self): return -100


def _anyfunc(*a, **k):
    return _AnyVal()


class _AnyMeta(type):
    def __getattr__(cls, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name[:1].isupper():
            v = _EnumVal(next(_counter), name)
            setattr(cls, name, v)
            return v
        return _anyfunc


class _Any(metaclass=_AnyMeta):
    """Base for fake Qt classes: unknown methods do nothing."""

    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        if name.startswith("__") and name.endswith("__"):
            raise AttributeError(name)
        return _anyfunc


class _Enum:
    """Qt's enum namespaces: every name is a distinct int."""

    def __init__(self, name="Qt"):
        self._name = name
        self._vals = {}

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name[0].isupper() and name not in self._vals:
            v = _EnumVal(next(_counter), name)
            self._vals[name] = v
        return self._vals.get(name, _EnumSub(name))


class _EnumVal(int):
    def __new__(cls, v, name):
        o = int.__new__(cls, v)
        o._n = name
        return o

    def __or__(self, o):
        return _Flags({self}) | o

    def __and__(self, o):
        if isinstance(o, _Flags):
            return self in o.items
        return int(self) == int(o)


class _Flags:
    def __init__(self, items):
        self.items = set(items)

    def __or__(self, o):
        return _Flags(self.items | (o.items if isinstance(o, _Flags) else {o}))

    __ror__ = __or__

    def __and__(self, o):
        if isinstance(o, _Flags):
            return bool(self.items & o.items)
        return o in self.items

    def __bool__(self):
        return bool(self.items)


class _EnumSub(_Enum):
    pass


# ---------------------------------------------------------------------------
# signals
# ---------------------------------------------------------------------------
def _call(slot, args):
    try:
        sig = inspect.signature(slot)
    except (TypeError, ValueError):
        return slot(*args)
    ps = list(sig.parameters.values())
    if any(p.kind == p.VAR_POSITIONAL for p in ps):
        return slot(*args)
    n = sum(1 for p in ps if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD))
    return slot(*args[:n])


class _Bound:
    def __init__(self, owner):
        self._owner = owner
        self._slots = []

    def connect(self, slot, type=None):  # noqa: A002
        if isinstance(slot, _Bound):
            slot = slot.emit
        self._slots.append(slot)
        return True

    def disconnect(self, slot=None):
        if slot is None:
            if not self._slots:
                raise RuntimeError("nothing connected")
            self._slots = []
        else:
            self._slots = [s for s in self._slots if s != slot]

    def __getitem__(self, types_):
        # clicked[bool]: the real Qt's overload with a value; here the same signal.
        return self

    def emit(self, *args):
        if getattr(self._owner, "_fake_blocked", False):
            return
        for s in list(self._slots):
            _call(s, args)


class Signal:
    def __init__(self, *types_, **kw):
        self.name = None

    def __set_name__(self, owner, name):
        self.name = name

    def __get__(self, obj, objtype=None):
        if obj is None:
            return self
        d = obj.__dict__.setdefault("_fake_signals", {})
        if self.name not in d:
            d[self.name] = _Bound(obj)
        return d[self.name]


def Slot(*a, **k):
    return lambda f: f


# ---------------------------------------------------------------------------
# QtCore
# ---------------------------------------------------------------------------
_LOWER_OK = {"update", "repaint", "close", "lower", "move", "resize", "raise_", "show",
             "hide", "grab", "scroll", "setup", "clear", "accept", "reject", "done",
             "exec", "open", "select", "sync", "sort", "reset", "undo", "redo", "copy",
             "paste", "cut", "font", "palette", "style", "pos", "size", "geometry", "x", "y",
             "type", "position", "button", "buttons", "modifiers", "key", "text", "delta",
             "accept", "ignore", "angleDelta", "pixelDelta", "screen", "winId", "cursor",
             "height", "width", "rect", "frameGeometry", "setAttribute", "viewport", "model",
             "view", "document", "icon", "data", "row", "column", "value", "item", "count",
             "title", "name", "stop", "start", "wait", "quit", "terminate", "kill", "write",
             "read", "flush", "hasFocus", "setFocus", "installEventFilter", "effect", "done",
             "setup", "hint", "minimum", "maximum", "step", "text", "stretch", "spacing"}


_SIGNAL_WORDS = {"clicked", "toggled", "timeout", "triggered", "activated", "pressed",
                 "released", "accepted", "rejected", "finished", "destroyed"}
_SIGNAL_ENDS = ("Changed", "Finished", "Clicked", "Pressed", "Released", "Activated",
                "Triggered", "Edited", "Requested", "Moved")


class QObject(_Any):
    destroyed = Signal()

    def setObjectName(self, name):
        self.__dict__["_object_name"] = str(name)

    def objectName(self):
        return self.__dict__.get("_object_name", "")

    def property(self, name):
        return self.__dict__.get("_props", {}).get(name)

    def setProperty(self, name, value):
        self.__dict__.setdefault("_props", {})[name] = value
        return True

    def __getattr__(self, name):
        if name.startswith("__") or not (any(c.isupper() for c in name) or name in _LOWER_OK
                                         or name in _SIGNAL_WORDS):
            raise AttributeError(f"{type(self).__name__} has no attribute {name!r}")
        if name in _SIGNAL_WORDS or name.endswith(_SIGNAL_ENDS):
            d = self.__dict__.setdefault("_fake_signals", {})
            if name not in d:
                d[name] = _Bound(self)
            return d[name]
        return _anyfunc

    def __init__(self, parent=None, *a, **k):
        self._parent = parent

    def findChildren(self, cls=None, *a):
        """None: the stand-in doesn't track children (code that walks them
        does nothing here, as before)."""
        return []

    def findChild(self, cls=None, *a):
        found = self.findChildren(cls)
        return found[0] if found else None

    def parentWidget(self):
        return self._parent

    def blockSignals(self, on):
        old = getattr(self, "_fake_blocked", False)
        self._fake_blocked = bool(on)
        return old

    def signalsBlocked(self):
        return getattr(self, "_fake_blocked", False)

    def parent(self):
        return self._parent

    def setParent(self, p, *a):
        self._parent = p

    def deleteLater(self):
        self._deleted = True


class QTimer(QObject):
    timeout = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._active = False

    def start(self, *a):
        self._active = True

    def stop(self):
        self._active = False

    def isActive(self):
        return self._active

    @staticmethod
    def singleShot(ms, fn, *a):
        pass

    def fire(self):
        self._active = False
        self.timeout.emit()


class QPoint:
    def __init__(self, x=0, y=0):
        self._x, self._y = x, y

    def x(self):
        return self._x

    def y(self):
        return self._y

    def __sub__(self, o):
        return type(self)(self._x - o.x(), self._y - o.y())

    def __add__(self, o):
        return type(self)(self._x + o.x(), self._y + o.y())

    def manhattanLength(self):
        return abs(self._x) + abs(self._y)

    def toPoint(self):
        return QPoint(int(round(self._x)), int(round(self._y)))

    def __repr__(self):
        return f"QPoint({self._x}, {self._y})"


class QPointF(QPoint):
    def __init__(self, x=0.0, y=0.0):
        if isinstance(x, QPoint):
            x, y = x.x(), x.y()
        super().__init__(float(x), float(y))


class QRect(_Any):
    def __init__(self, *a):
        pass


class QRectF:
    def __init__(self, x=0, y=0, w=0, h=0):
        if isinstance(x, QPoint) and isinstance(y, QPoint):      # two corners
            x, y, w, h = x.x(), x.y(), y.x() - x.x(), y.y() - x.y()
        elif hasattr(x, "a") and isinstance(getattr(x, "a"), tuple):
            x, y, w, h = x.a
        self.a = (x, y, w, h)

    def contains(self, p):
        x, y, w, h = self.a
        return x <= p.x() <= x + w and y <= p.y() <= y + h

    def left(self): return self.a[0]
    def top(self): return self.a[1]
    def width(self): return self.a[2]
    def height(self): return self.a[3]
    def right(self): return self.a[0] + self.a[2]
    def bottom(self): return self.a[1] + self.a[3]
    def x(self): return self.a[0]
    def y(self): return self.a[1]

    def adjusted(self, dx0, dy0, dx1, dy1):
        x, y, w, h = self.a
        return QRectF(x + dx0, y + dy0, w - dx0 + dx1, h - dy0 + dy1)

    def normalized(self):
        x, y, w, h = self.a
        return QRectF(min(x, x + w), min(y, y + h), abs(w), abs(h))

    def translated(self, dx, dy=None):
        if dy is None:
            dx, dy = dx.x(), dx.y()
        x, y, w, h = self.a
        return QRectF(x + dx, y + dy, w, h)

    def topLeft(self): return QPointF(self.a[0], self.a[1])
    def topRight(self): return QPointF(self.right(), self.a[1])
    def bottomLeft(self): return QPointF(self.a[0], self.bottom())
    def bottomRight(self): return QPointF(self.right(), self.bottom())
    def center(self): return QPointF(self.a[0] + self.a[2] / 2, self.a[1] + self.a[3] / 2)
    def toRect(self): return QRect(*[int(v) for v in self.a])
    def isEmpty(self): return self.a[2] <= 0 or self.a[3] <= 0


class QSize(_Any):
    pass


class QEvent(_Any):
    EnabledChange = 1
    Type = _Enum("Type")


class QSettings(_Any):
    def value(self, key, default=None, *a, **k):
        return default


class QRegularExpression(_Any):
    pass


class QThread(QObject):
    pass


class QUrl(_Any):
    pass


class QCoreApplication(_Any):
    @staticmethod
    def instance():
        return None


QtCore = types.ModuleType("PySide6.QtCore")
for _n, _v in dict(Qt=_Enum("Qt"), Signal=Signal, Slot=Slot, QObject=QObject, QTimer=QTimer,
                   QPoint=QPoint, QPointF=QPointF, QRect=QRect, QRectF=QRectF, QSize=QSize,
                   QEvent=QEvent, QSettings=QSettings, QRegularExpression=QRegularExpression,
                   QThread=QThread, QUrl=QUrl, QCoreApplication=QCoreApplication,
                   QDateTime=_Any, QDate=_Any, QTime=_Any, QMargins=_Any,
                   QPropertyAnimation=_Any, QEasingCurve=_Any, QMimeData=_Any,
                   QStandardPaths=_Any, QLocale=_Any, QSizeF=_Any, QLineF=_Any,
                   QModelIndex=_Any, QAbstractListModel=QObject, QItemSelectionModel=_Any,
                   QProcess=QObject, QFileSystemWatcher=QObject, QByteArray=_Any,
                   QIODevice=_Any, QBuffer=_Any, QSortFilterProxyModel=QObject).items():
    setattr(QtCore, _n, _v)


# ---------------------------------------------------------------------------
# QtGui
# ---------------------------------------------------------------------------
class QColor:
    def __init__(self, *a):
        self._rgba = (0, 0, 0, 255)
        if len(a) == 1 and isinstance(a[0], str):
            h = a[0]
            if h.startswith("#") and len(h) in (7, 9):
                self._rgba = (int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16), 255)
            else:
                self._rgba = (255, 255, 255, 255)
        elif len(a) >= 3:
            self._rgba = (a[0], a[1], a[2], a[3] if len(a) > 3 else 255)
        elif len(a) == 1 and isinstance(a[0], QColor):
            self._rgba = a[0]._rgba

    def name(self, *a):
        return "#%02x%02x%02x" % self._rgba[:3]

    def red(self):
        return self._rgba[0]

    def green(self):
        return self._rgba[1]

    def blue(self):
        return self._rgba[2]

    def alpha(self):
        return self._rgba[3]

    def setAlpha(self, a):
        self._rgba = self._rgba[:3] + (a,)

    def isValid(self):
        return True

    def lightness(self):
        return sum(self._rgba[:3]) // 3

    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _anyfunc


class _GuiAny(_Any):
    pass


QtGui = types.ModuleType("PySide6.QtGui")
for _n in ("QPainter", "QPen", "QBrush", "QImage", "QPixmap", "QIcon", "QFont", "QPainterPath",
           "QPalette", "QTextCharFormat", "QKeySequence", "QFontMetrics", "QFontDatabase",
           "QLinearGradient", "QPolygonF", "QCursor", "QDesktopServices", "QTransform",
           "QPixmapCache", "QValidator", "QDoubleValidator", "QIntValidator",
           "QRegularExpressionValidator", "QTextCursor", "QTextOption", "QImageReader",
           "QFontInfo", "QMouseEvent", "QWheelEvent", "QKeyEvent", "QResizeEvent",
           "QPaintEvent", "QAction", "QClipboard", "QStandardItemModel", "QStandardItem",
           "QRadialGradient", "QConicalGradient", "QPolygon", "QRegion", "QTextDocument",
           "QGradient", "QMovie", "QPageSize", "QPdfWriter", "QScreen", "QWindow",
           "QTextBlockFormat", "QTextFormat", "QFontMetricsF", "QPainterPathStroker",
           "QDrag", "QDropEvent", "QDragEnterEvent", "QHelpEvent", "QEnterEvent"):
    setattr(QtGui, _n, type(_n, (_GuiAny,), {}))
QtGui.QColor = QtCore.Qt and QColor


class _FakeAction(QObject):
    """QAction enough for toolbars and window shortcuts: text, enabled,
    tooltip and triggered."""
    triggered = Signal(bool)
    toggled = Signal(bool)

    def __init__(self, text="", parent=None, *a, **k):
        super().__init__()
        self.__dict__.update(_text=str(text) if isinstance(text, str) else "", _enabled=True,
                             _tip="")

    def text(self):
        return self._text

    def setText(self, t):
        self._text = t

    def setEnabled(self, on):
        self._enabled = bool(on)

    def isEnabled(self):
        return self._enabled

    def setToolTip(self, t):
        self._tip = t

    def toolTip(self):
        return self._tip

    def trigger(self):
        self.triggered.emit(False)


QtGui.QAction = _FakeAction


class QSyntaxHighlighter(_Any):
    pass


class QShortcut(QObject):
    activated = Signal()

    def setToolTip(self, *a):
        # (Qt's QShortcut has no tooltip: calling it is a mistake to catch here.)
        raise AttributeError("'QShortcut' object has no attribute 'setToolTip'")

    def __init__(self, *a, **k):
        super().__init__()
        self._enabled = True
        if "activated" in k:
            self.activated.connect(k["activated"])

    def setEnabled(self, v):
        self._enabled = bool(v)

    def isEnabled(self):
        return self._enabled


class QGuiApplication(_Any):
    @staticmethod
    def palette():
        return _AnyVal()

    @staticmethod
    def styleHints():
        return _AnyVal()

    @staticmethod
    def primaryScreen():
        return _AnyVal()


QtGui.QSyntaxHighlighter = QSyntaxHighlighter
QtGui.QShortcut = QShortcut
QtGui.QGuiApplication = QGuiApplication


# ---------------------------------------------------------------------------
# QtWidgets
# ---------------------------------------------------------------------------
class QWidget(QObject):
    def __init__(self, *a, **k):
        parent = a[0] if a and isinstance(a[0], QWidget) else k.get("parent")
        super().__init__(parent)
        self._visible = True
        self._enabled = True
        self._tip = ""
        self._style = ""
        self._layout = None
        self._w, self._h = 400, 300


    def closeEvent(self, event):
        pass

    def showEvent(self, event):
        pass

    def hideEvent(self, event):
        pass
    def setVisible(self, v):
        self._visible = bool(v)

    def isVisible(self):
        return self._visible

    def isVisibleTo(self, *a):
        return self._visible

    def isHidden(self):
        return not self._visible

    def show(self):
        self._visible = True

    def hide(self):
        self._visible = False

    def setEnabled(self, v):
        self._enabled = bool(v)

    def isEnabled(self):
        return self._enabled

    def setToolTip(self, t):
        self._tip = t

    def toolTip(self):
        return self._tip

    def setStyleSheet(self, s):
        assert isinstance(s, str), s
        self._style = s

    def styleSheet(self):
        return self._style

    def setLayout(self, lay):
        self._layout = lay

    def layout(self):
        return self._layout

    def width(self):
        return self._w

    def setFixedWidth(self, w):
        self._w = int(w)

    def height(self):
        return self._h

    def resize(self, *a):
        pass

    def isAncestorOf(self, w):
        while w is not None:
            w = w.parent() if hasattr(w, "parent") else None
            if w is self:
                return True
        return False

    def rect(self):
        return QRect()

    def font(self):
        return QtGui.QFont()

    def fontMetrics(self):
        return _AnyVal()

    def devicePixelRatioF(self):
        return 1.0

    def window(self):
        return self


class _LayoutItem:
    def __init__(self, w=None, lay=None):
        self._w, self._l = w, lay

    def widget(self):
        return self._w

    def layout(self):
        return self._l


class QLayout(QObject):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._items = []
        if isinstance(parent, QWidget):
            parent.setLayout(self)
        self._owner = parent

    def _adopt(self, w):
        if isinstance(w, QWidget) and self._owner is not None:
            w.setParent(self._owner)

    def addWidget(self, w, *a, **k):
        assert isinstance(w, QWidget), w
        self._adopt(w)
        self._items.append(_LayoutItem(w=w))

    def insertWidget(self, i, w, *a, **k):
        self._adopt(w)
        self._items.insert(i, _LayoutItem(w=w))

    def insertSpacing(self, i, *a):
        self._items.insert(i, _LayoutItem())

    def indexOf(self, w):
        for i, it in enumerate(self._items):
            if it.widget() is w:
                return i
        return -1

    def removeWidget(self, w):
        self._items = [it for it in self._items if it.widget() is not w]

    def addLayout(self, lay, *a, **k):
        assert isinstance(lay, QLayout), lay
        lay._owner = self._owner
        for it in lay._items:
            if it.widget() is not None:
                lay._adopt(it.widget())
        self._items.append(_LayoutItem(lay=lay))

    def insertLayout(self, i, lay, *a, **k):
        assert isinstance(lay, QLayout), lay
        lay._owner = self._owner
        for it in lay._items:
            if it.widget() is not None:
                lay._adopt(it.widget())
        self._items.insert(i, _LayoutItem(lay=lay))

    def addStretch(self, *a):
        self._items.append(_LayoutItem())

    def addSpacing(self, *a):
        self._items.append(_LayoutItem())

    def count(self):
        return len(self._items)

    def itemAt(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def takeAt(self, i):
        return self._items.pop(i)


class QVBoxLayout(QLayout):
    pass


class QHBoxLayout(QLayout):
    pass


class QGridLayout(QLayout):
    def __init__(self, parent=None):
        super().__init__(parent)
        self._pos = {}

    def addWidget(self, w, r=0, c=0, *a, **k):
        super().addWidget(w)
        self._pos[(r, c)] = self._items[-1]

    def addLayout(self, lay, r=0, c=0, *a, **k):
        super().addLayout(lay)
        self._pos[(r, c)] = self._items[-1]

    def itemAtPosition(self, r, c):
        return self._pos.get((r, c))


class QFormLayout(QLayout):
    def addRow(self, *a):
        for x in a:
            if isinstance(x, QWidget):
                self.addWidget(x)
            elif isinstance(x, QLayout):
                self.addLayout(x)


class QStackedLayout(QLayout):
    pass


class QLabel(QWidget):
    linkActivated = Signal(str)

    def __init__(self, text="", parent=None, *a, **k):
        if isinstance(text, QWidget):
            text, parent = "", text
        super().__init__(parent)
        self._text = text

    def setText(self, t):
        assert isinstance(t, str), t
        self._text = t

    def text(self):
        return self._text


class QAbstractButton(QWidget):
    clicked = Signal(bool)
    toggled = Signal(bool)
    pressed = Signal()
    released = Signal()

    def __init__(self, text="", parent=None, *a, **k):
        if isinstance(text, QWidget):
            text, parent = "", text
        super().__init__(parent)
        self._text = text if isinstance(text, str) else ""
        self._checkable = False
        self._checked = False

    def setText(self, t):
        self._text = t

    def text(self):
        return self._text

    def setCheckable(self, v):
        self._checkable = bool(v)

    def isCheckable(self):
        return self._checkable

    def setChecked(self, v):
        v = bool(v)
        if v != self._checked:
            self._checked = v
            group = getattr(self, "_fake_group", None)
            if v and group is not None and group._exclusive:
                for other in group._buttons:
                    if other is not self and other.isChecked():
                        other.setChecked(False)
            self.toggled.emit(v)

    def isChecked(self):
        return self._checked

    def click(self):
        if not self._enabled:
            return
        if self._checkable:
            self.setChecked(not self._checked)
        self.clicked.emit(self._checked)


class QPushButton(QAbstractButton):
    pass


class QToolButton(QAbstractButton):
    pass


class QCheckBox(QAbstractButton):
    stateChanged = Signal(int)


class QRadioButton(QAbstractButton):
    pass


class QLineEdit(QWidget):
    editingFinished = Signal()
    textChanged = Signal(str)
    textEdited = Signal(str)
    returnPressed = Signal()

    def __init__(self, text="", parent=None, *a, **k):
        if isinstance(text, QWidget):
            text, parent = "", text
        super().__init__(parent)
        self._text = text

    def setText(self, t):
        self._text = t
        self.textChanged.emit(t)

    def text(self):
        return self._text

    def insert(self, t):
        self._text += t
        self.textChanged.emit(self._text)

    def type_and_finish(self, t):
        self._text = t
        self.textEdited.emit(t)
        self.editingFinished.emit()


class QPlainTextEdit(QWidget):
    textChanged = Signal()

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._text = ""

    def setPlainText(self, t):
        self._text = t
        self.textChanged.emit()

    def toPlainText(self):
        return self._text

    def insertPlainText(self, t):
        self._text += t
        self.textChanged.emit()


class QTextEdit(QPlainTextEdit):
    pass


class QTextBrowser(QPlainTextEdit):
    anchorClicked = Signal(object)


class _Model(_Any):
    def __init__(self, combo):
        self.c = combo

    def item(self, i):
        return _AnyVal()

    def rowCount(self, *a):
        return len(self.c._items)


class QComboBox(QWidget):
    currentIndexChanged = Signal(int)
    currentTextChanged = Signal(str)
    activated = Signal(int)
    SizeAdjustPolicy = _Enum("SizeAdjustPolicy")
    InsertPolicy = _Enum("InsertPolicy")

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._items = []
        self._cur = -1

    def addItem(self, *a):
        a = [x for x in a if not isinstance(x, QtGui.QIcon)]
        text = a[0] if a else ""
        data = a[1] if len(a) > 1 else None
        self._items.append((text, data))
        if self._cur < 0:
            self._cur = 0

    def addItems(self, texts):
        for t in texts:
            self.addItem(t)

    def insertSeparator(self, *a):
        pass

    def completer(self):
        return None

    def lineEdit(self):
        return None

    def clear(self):
        self._items = []
        self._cur = -1

    def count(self):
        return len(self._items)

    def itemText(self, i):
        return self._items[i][0]

    def itemData(self, i, *a):
        return self._items[i][1]

    def findData(self, d, *a):
        for i, (_t, x) in enumerate(self._items):
            if x == d:
                return i
        return -1

    def findText(self, t, *a):
        for i, (x, _d) in enumerate(self._items):
            if x == t:
                return i
        return -1

    def currentIndex(self):
        return self._cur

    def setCurrentIndex(self, i):
        if i != self._cur:
            self._cur = i
            self.currentIndexChanged.emit(i)

    def currentData(self, *a):
        return self._items[self._cur][1] if 0 <= self._cur < len(self._items) else None

    def currentText(self):
        return self._items[self._cur][0] if 0 <= self._cur < len(self._items) else ""

    def model(self):
        return _Model(self)

    def view(self):
        return _AnyVal()


class QListWidgetItem(_Any):
    def __init__(self, *a):
        a = [x for x in a if not isinstance(x, QtGui.QIcon)]
        self._text = a[0] if a and isinstance(a[0], str) else ""
        self._selected = False

    def text(self):
        return self._text

    def setText(self, t):
        self._text = t

    def setSelected(self, v):
        self._selected = v

    def isSelected(self):
        return self._selected


class QListWidget(QWidget):
    def setRowHidden(self, row, hidden):
        self.__dict__.setdefault("_hidden_rows", set())
        (self._hidden_rows.add if hidden else self._hidden_rows.discard)(row)

    def isRowHidden(self, row):
        return row in self.__dict__.get("_hidden_rows", set())

    currentRowChanged = Signal(int)
    itemSelectionChanged = Signal()
    itemDoubleClicked = Signal(object)
    itemClicked = Signal(object)
    itemChanged = Signal(object)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._items = []
        self._row = -1

    def addItem(self, it):
        if isinstance(it, str):
            it = QListWidgetItem(it)
        self._items.append(it)

    def clear(self):
        self._items = []
        self.__dict__["_hidden_rows"] = set()
        if self._row != -1:
            self._row = -1
            self.currentRowChanged.emit(-1)

    def count(self):
        return len(self._items)

    def item(self, i):
        return self._items[i] if 0 <= i < len(self._items) else None

    def currentRow(self):
        return self._row

    def setCurrentRow(self, r, *a):
        if r != self._row:
            self._row = r
            self.currentRowChanged.emit(r)
            self.itemSelectionChanged.emit()

    def row(self, it):
        return self._items.index(it)

    def selectedItems(self):
        return [self._items[self._row]] if 0 <= self._row < len(self._items) else []

    def takeItem(self, i):
        return self._items.pop(i)

    def insertItem(self, i, it):
        self._items.insert(i, it)

    def clearSelection(self):
        pass


class QTableWidgetItem(_Any):
    def __init__(self, text=""):
        self._text = text
        self._table = None
        self._rc = (0, 0)

    def text(self):
        return self._text

    def setText(self, t):
        self._text = t
        if self._table is not None:
            self._table.cellChanged.emit(*self._rc)


class QTableWidget(QWidget):
    cellChanged = Signal(int, int)
    itemSelectionChanged = Signal()

    def __init__(self, rows=0, cols=0, parent=None):
        super().__init__(parent)
        self._cells = {}
        self._rows = rows
        self._cols = cols
        self._cur = -1

    def rowCount(self):
        return self._rows

    def setRowCount(self, n):
        self._rows = n

    def insertRow(self, r):
        new = {}
        for (rr, cc), it in self._cells.items():
            new[(rr + 1 if rr >= r else rr, cc)] = it
        self._cells = new
        self._rows += 1

    def setItem(self, r, c, it):
        it._table, it._rc = self, (r, c)
        self._cells[(r, c)] = it

    def item(self, r, c):
        return self._cells.get((r, c))

    def currentRow(self):
        return self._cur

    def selectRow(self, r):
        self._cur = r
        self._sel = {r}

    def setCurrentCell(self, r, c):
        self._cur = r

    def setCellWidget(self, r, c, w):
        if not hasattr(self, "_widgets"):
            self._widgets = {}
        self._widgets[(r, c)] = w

    def cellWidget(self, r, c):
        return getattr(self, "_widgets", {}).get((r, c))

    def selectedRanges(self):
        rows = sorted(getattr(self, "_sel", set()))
        return [types.SimpleNamespace(topRow=lambda r=r: r, bottomRow=lambda r=r: r)
                for r in rows if 0 <= r < self._rows]

    def horizontalHeader(self):
        return _AnyVal()

    def verticalHeader(self):
        return _AnyVal()


class QSlider(QWidget):
    valueChanged = Signal(int)
    sliderReleased = Signal()
    sliderPressed = Signal()
    sliderMoved = Signal(int)

    def __init__(self, *a, **k):
        super().__init__()
        self._v = 0
        self._range = (0, 99)

    def setRange(self, lo, hi):
        self._range = (lo, hi)

    def setValue(self, v):
        v = int(v)
        if v != self._v:
            self._v = v
            self.valueChanged.emit(v)

    def value(self):
        return self._v


class QSpinBox(QWidget):
    valueChanged = Signal(int)
    editingFinished = Signal()

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._v = 0

    def setValue(self, v):
        self._v = v

    def value(self):
        return self._v


class QDoubleSpinBox(QSpinBox):
    pass


class QAbstractItemView(QWidget):
    SelectionMode = _Enum("SelectionMode")
    SelectionBehavior = _Enum("SelectionBehavior")
    EditTrigger = _Enum("EditTrigger")
    ScrollHint = _Enum("ScrollHint")
    SingleSelection = 1
    SelectRows = 1
    NoEditTriggers = 0


class QHeaderView(QWidget):
    ResizeMode = _Enum("ResizeMode")
    Stretch = 1
    ResizeToContents = 2
    Interactive = 0
    Fixed = 3


class QDialog(QWidget):
    accepted = Signal()
    rejected = Signal()
    finished = Signal(int)
    Accepted = 1
    Rejected = 0
    DialogCode = _Enum("DialogCode")

    def exec(self):
        return 0

    def setModal(self, *a):
        pass

    def setWindowTitle(self, *a):
        pass


class QInputDialog(QDialog):
    next_multiline = None

    @staticmethod
    def getMultiLineText(parent, title, label, text=""):
        v = QInputDialog.next_multiline
        return (v, True) if v is not None else (text, False)

    #: What the next getText answers (then cleared); None: Cancel.
    next_text = None

    @staticmethod
    def getText(*a, **k):
        v, QInputDialog.next_text = QInputDialog.next_text, None
        return (v, True) if v is not None else ("", False)


class QMessageBox(QDialog):
    StandardButton = _Enum("StandardButton")
    Icon = _Enum("Icon")
    ButtonRole = _Enum("ButtonRole")
    Yes = 1
    No = 2
    Ok = 4
    Cancel = 8

    @staticmethod
    def question(*a, **k):
        return QMessageBox.No

    @staticmethod
    def warning(*a, **k):
        return QMessageBox.Ok

    @staticmethod
    def information(*a, **k):
        return QMessageBox.Ok

    @staticmethod
    def critical(*a, **k):
        return QMessageBox.Ok


class QApplication(_Any):
    _focus = None

    @staticmethod
    def focusWidget():
        return QApplication._focus

    @staticmethod
    def instance():
        return None

    @staticmethod
    def clipboard():
        return _AnyVal()

    @staticmethod
    def setOverrideCursor(*a):
        pass

    @staticmethod
    def restoreOverrideCursor(*a):
        pass

    @staticmethod
    def processEvents(*a):
        pass

    @staticmethod
    def palette(*a):
        return _AnyVal()

    @staticmethod
    def style():
        return _AnyVal()


class QSizePolicy(_Any):
    Policy = _Enum("Policy")
    Expanding = 7
    Fixed = 0
    Preferred = 5
    Minimum = 1
    Maximum = 4
    Ignored = 13
    MinimumExpanding = 3


class QFrame(QWidget):
    Shape = _Enum("Shape")
    Shadow = _Enum("Shadow")
    NoFrame = 0
    HLine = 4
    VLine = 5
    StyledPanel = 6
    Sunken = 48
    Plain = 16


class QScrollArea(QFrame):
    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._widget = None

    def setWidget(self, w):
        self._widget = w
        w.setParent(self)

    def widget(self):
        return self._widget


class QTabWidget(QWidget):
    currentChanged = Signal(int)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._tabs = []
        self._cur = -1

    def addTab(self, w, text):
        self._tabs.append([w, text, True])
        w.setParent(self)
        if self._cur < 0:
            self._cur = 0
        return len(self._tabs) - 1

    def insertTab(self, i, w, text):
        self._tabs.insert(i, [w, text, True])
        return i

    def removeTab(self, i):
        self._tabs.pop(i)

    def count(self):
        return len(self._tabs)

    def widget(self, i):
        return self._tabs[i][0] if 0 <= i < len(self._tabs) else None

    def indexOf(self, w):
        for i, t in enumerate(self._tabs):
            if t[0] is w:
                return i
        return -1

    def tabText(self, i):
        return self._tabs[i][1]

    def setTabVisible(self, i, v):
        if 0 <= i < len(self._tabs):
            self._tabs[i][2] = v

    def currentIndex(self):
        return self._cur

    def setCurrentIndex(self, i):
        self._cur = i
        self.currentChanged.emit(i)

    def currentWidget(self):
        return self.widget(self._cur)

    def setCurrentWidget(self, w):
        self._cur = self.indexOf(w)

    def tabBar(self):
        return _AnyVal()

    def setTabText(self, i, t):
        self._tabs[i][1] = t

    def setTabToolTip(self, i, t):
        self.__dict__.setdefault("_tips", {})[i] = t

    def tabToolTip(self, i):
        return self.__dict__.get("_tips", {}).get(i, "")

    def setTabEnabled(self, i, on):
        self.__dict__.setdefault("_en", {})[i] = on

    def isTabEnabled(self, i):
        return self.__dict__.get("_en", {}).get(i, True)


class QStackedWidget(QWidget):
    currentChanged = Signal(int)

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._ws = []
        self._cur = 0

    def addWidget(self, w):
        self._ws.append(w)
        return len(self._ws) - 1

    def setCurrentIndex(self, i):
        self._cur = i

    def currentIndex(self):
        return self._cur

    def setCurrentWidget(self, w):
        if w in self._ws:
            self._cur = self._ws.index(w)

    def currentWidget(self):
        return self._ws[self._cur] if self._ws else None

    def count(self):
        return len(self._ws)

    def widget(self, i):
        return self._ws[i]


class _MenuAction(QObject):
    triggered = Signal(bool)

    def __init__(self, text=""):
        super().__init__()
        self._text, self._enabled = str(text), True

    def text(self):
        return self._text

    def setText(self, text):
        self._text = str(text)

    def setEnabled(self, on):
        self._enabled = bool(on)

    def isEnabled(self):
        return self._enabled

    def setCheckable(self, on):
        self._checkable = bool(on)

    def setChecked(self, on):
        self._checked = bool(on)

    def isChecked(self):
        return bool(getattr(self, "_checked", False))

    def setIcon(self, icon):
        self._icon = icon

    def setToolTip(self, tip):
        self._tip = tip


class QMenu(QWidget):
    """A menu that remembers its actions, for the tests."""
    aboutToShow = Signal()

    def clear(self):
        self.__dict__["_acts"] = []
        self.__dict__["_menus"] = []

    def setToolTipsVisible(self, *a):
        pass

    def addAction(self, text="", *a, **k):
        act = _MenuAction(text)
        self.__dict__.setdefault("_acts", []).append(act)
        return act

    def addSeparator(self):
        return self.addAction("")

    def actions(self):
        return list(self.__dict__.get("_acts", []))

    def addMenu(self, title="", *a):
        menu = QMenu()
        self.__dict__.setdefault("_menus", []).append(menu)
        return menu


class QMenuBar(QMenu):
    def setNativeMenuBar(self, *a):
        pass


class _ButtonGroup(QObject):
    """Exclusive by default, as Qt's: checking one button unchecks the others."""

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self._buttons = []
        self._exclusive = True

    def setExclusive(self, v):
        self._exclusive = bool(v)

    def addButton(self, btn, *_a):
        self._buttons.append(btn)
        btn._fake_group = self

    def buttons(self):
        return list(self._buttons)

    def checkedButton(self):
        return next((b for b in self._buttons if b.isChecked()), None)


QtWidgets = types.ModuleType("PySide6.QtWidgets")
_classes = dict(
    QWidget=QWidget, QLayout=QLayout, QVBoxLayout=QVBoxLayout, QHBoxLayout=QHBoxLayout,
    QGridLayout=QGridLayout, QFormLayout=QFormLayout, QStackedLayout=QStackedLayout,
    QLabel=QLabel, QAbstractButton=QAbstractButton, QPushButton=QPushButton,
    QToolButton=QToolButton, QCheckBox=QCheckBox, QRadioButton=QRadioButton,
    QLineEdit=QLineEdit, QPlainTextEdit=QPlainTextEdit, QTextEdit=QTextEdit,
    QTextBrowser=QTextBrowser, QComboBox=QComboBox, QListWidget=QListWidget,
    QListWidgetItem=QListWidgetItem, QTableWidget=QTableWidget,
    QTableWidgetItem=QTableWidgetItem, QSlider=QSlider, QSpinBox=QSpinBox,
    QDoubleSpinBox=QDoubleSpinBox, QAbstractItemView=QAbstractItemView,
    QHeaderView=QHeaderView, QDialog=QDialog, QInputDialog=QInputDialog,
    QMessageBox=QMessageBox, QApplication=QApplication, QSizePolicy=QSizePolicy,
    QFrame=QFrame, QScrollArea=QScrollArea, QTabWidget=QTabWidget,
    QStackedWidget=QStackedWidget, QMainWindow=QWidget, QSplitter=QWidget,
    QGroupBox=QWidget, QButtonGroup=_ButtonGroup, QDialogButtonBox=QWidget,
    QFileDialog=QDialog, QColorDialog=QDialog, QMenu=QMenu, QMenuBar=QMenuBar, QStyledItemDelegate=QObject,
    QStyle=_Any, QStyleOptionViewItem=_Any, QRubberBand=QWidget, QProgressBar=QWidget,
    QSpacerItem=_Any, QGraphicsDropShadowEffect=QObject, QDateEdit=QWidget,
    QTimeEdit=QWidget, QCalendarWidget=QWidget, QStatusBar=QWidget, QToolBar=QWidget,
    QListView=QWidget, QTreeWidget=QWidget, QTreeWidgetItem=_Any, QSizeGrip=QWidget,
    QStyleFactory=_Any, QDockWidget=QWidget, QCompleter=QObject, QTabBar=QWidget,
    QGraphicsOpacityEffect=QObject, QScrollBar=QWidget, QKeySequenceEdit=QWidget,
    QToolTip=_Any, QStylePainter=_Any, QStyleOptionComboBox=_Any, QAction=QObject,
)
for _n, _v in _classes.items():
    setattr(QtWidgets, _n, _v)

def _missing(base):
    cache = {}

    def get(name):
        if name.startswith("__"):
            raise AttributeError(name)
        if name not in cache:
            cache[name] = type(name, (base,), {})
        return cache[name]
    return get


QtWidgets.__getattr__ = _missing(QWidget)
QtGui.__getattr__ = _missing(_GuiAny)
QtCore.__getattr__ = _missing(_Any)

PySide6 = types.ModuleType("PySide6")
PySide6.QtCore, PySide6.QtGui, PySide6.QtWidgets = QtCore, QtGui, QtWidgets
PySide6.__version__ = "6.fake"


QtSvg = types.ModuleType("PySide6.QtSvg")
QtSvg.__getattr__ = _missing(_GuiAny)
PySide6.QtSvg = QtSvg


class _FigureCanvas(QWidget):
    """matplotlib's Qt canvas (backend_qtagg) needs the real bindings: this
    keeps the figure, draws it through Agg, and takes what a window asks."""

    def __init__(self, figure=None, *a):
        super().__init__()
        self.figure = figure
        if figure is not None:
            from matplotlib.backends.backend_agg import FigureCanvasAgg
            FigureCanvasAgg(figure)

    def mpl_connect(self, *a):
        return 0

    def draw_idle(self):
        if self.figure is not None:
            self.figure.canvas.draw()

    def draw(self):
        self.draw_idle()


#: The libraries the headless checks are written without (they run with
#: stand-ins, or take the path for when these are missing). Where they are
#: installed, install() hides them, so the checks see the same world
#: everywhere; tests/real tests the real ones. CP_HEADLESS_REAL=1: don't hide.
#: (shapely is not hidden: Sketch Studio's shapes are built on it.)
HIDDEN = ("xarray", "cartopy", "netCDF4", "h5netcdf", "dask", "cftime", "cmocean",
          "cmcrameri", "colorcet", "pyproj", "xesmf", "numba", "statsmodels",
          "pooch", "zarr", "cmasher", "palettable")


class _Hide:
    """An import finder that says a hidden library isn't there (PEP 451:
    find_spec raising ModuleNotFoundError, as for any missing module)."""

    def find_spec(self, name, path=None, target=None):
        if name.split(".")[0] in HIDDEN:
            raise ModuleNotFoundError(f"No module named {name!r} (hidden for the "
                                      "headless checks)", name=name)
        return None


def hide_libraries():
    """None in sys.modules is Python's own "not installed": import raises
    ModuleNotFoundError and importlib.util.find_spec says None. The finder
    catches the rest (submodules; a test that put a stand-in in and took it
    out again)."""
    if os.environ.get("CP_HEADLESS_REAL") or any(isinstance(f, _Hide) for f in sys.meta_path):
        return
    for name in HIDDEN:
        sys.modules.setdefault(name, None)
    sys.meta_path.insert(0, _Hide())


def install():
    hide_libraries()
    # Climate Analysis is greyed for users (core/features.py); the checks test
    # it as its developers use it. (Its greyed state has a check of its own.)
    os.environ.setdefault("PLOTSTUDIO_ANALYSIS", "1")
    os.environ.setdefault("PLOTSTUDIO_MULTIPANEL", "1")     # (the same for Multi-panel)
    # Exercises and the advanced script, set aside for 1.0.0, are still tested.
    os.environ.setdefault("PLOTSTUDIO_EXERCISES", "1")
    os.environ.setdefault("PLOTSTUDIO_ADVANCED_SCRIPT", "1")
    # Each line out at once: a check that ends with os._exit(0) still shows
    # its "... OK" when its output goes to a pipe (run_all.py).
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(line_buffering=True)
        except (AttributeError, ValueError):
            pass
    backend = types.ModuleType("matplotlib.backends.backend_qtagg")
    backend.FigureCanvasQTAgg = _FigureCanvas
    sys.modules["matplotlib.backends.backend_qtagg"] = backend
    sys.modules["PySide6.QtSvg"] = QtSvg
    sys.modules["PySide6"] = PySide6
    sys.modules["PySide6.QtCore"] = QtCore
    sys.modules["PySide6.QtGui"] = QtGui
    sys.modules["PySide6.QtWidgets"] = QtWidgets
