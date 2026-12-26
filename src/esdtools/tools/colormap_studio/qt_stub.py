"""A null-object stand-in for PySide6, for import and construction smoke tests off-GUI.

Not a test double for behaviour — it cannot tell you a layout is right. What
it does do is execute every line of the tabs' __init__ and handlers, which is
what catches a misspelled attribute, a helper imported under the wrong name,
or a signal connected to a method that does not exist. On a machine with Qt
installed, run the real app instead.
"""
from __future__ import annotations

import sys
import types


class _Any:
    """Answers to anything, and behaves as a falsey zero when pressed."""

    def __call__(self, *a, **k):
        return _Any()

    def __getattr__(self, name):
        return _Any()

    def __setattr__(self, name, value):
        pass

    def __getitem__(self, item):
        return _Any()

    def __iter__(self):
        return iter(())

    def __len__(self):
        return 0

    def __int__(self):
        return 0

    def __index__(self):
        return 0

    def __float__(self):
        return 0.0

    def __bool__(self):
        return False

    def __eq__(self, other):
        return False

    def __ne__(self, other):
        return True

    def __hash__(self):
        return 0

    def __lt__(self, other):
        return False

    def __le__(self, other):
        return False

    def __gt__(self, other):
        return False

    def __ge__(self, other):
        return False

    def __add__(self, other=None):
        return _Any()

    __radd__ = __sub__ = __rsub__ = __mul__ = __rmul__ = __add__
    # Qt enum flags get OR-ed together (Qt.AlignRight | Qt.AlignVCenter).
    __or__ = __ror__ = __and__ = __rand__ = __add__
    __truediv__ = __rtruediv__ = __floordiv__ = __mod__ = __neg__ = __add__

    def __round__(self, ndigits=None):
        return 0

    def __str__(self):
        return ""

    def __repr__(self):
        return "<_Any>"


class _SignalInstance:
    def __init__(self):
        self._slots = []

    def connect(self, slot, *a, **k):
        self._slots.append(slot)

    def disconnect(self, *a, **k):
        self._slots.clear()

    def emit(self, *a, **k):
        for slot in list(self._slots):
            slot(*a, **k)


class Signal:
    """PySide6's Signal, as a per-instance descriptor."""

    def __init__(self, *types_, **kwargs):
        self._name = None

    def __set_name__(self, owner, name):
        self._name = name

    def __get__(self, obj, owner=None):
        if obj is None:
            return self
        store = obj.__dict__.setdefault("_signal_store", {})
        key = self._name or id(self)
        if key not in store:
            store[key] = _SignalInstance()
        return store[key]


class _Meta(type):
    def __getattr__(cls, name):
        return _Any()


class QObject(metaclass=_Meta):
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return _Any()


#: Methods the app calls through ``super()``. Instance __getattr__ is not
#: consulted for a super() lookup, so these have to exist as real attributes
#: rather than being conjured on demand like everything else.
for _name in ("setStyleSheet", "showPopup", "sizeHint", "keyPressEvent",
              "resizeEvent", "minimumSizeHint", "paintEvent",
              "mousePressEvent", "mouseMoveEvent", "mouseReleaseEvent",
              "dragEnterEvent", "dragLeaveEvent", "dropEvent"):
    setattr(QObject, _name, (lambda *a, **k: _Any()))
del _name


class _StubSlider(QObject):
    """A QSlider that actually remembers its value.

    Worth the twenty lines: sliders carry real decisions all over this app —
    splice weights, box counts, the rebalance shift — and a stub that forgets
    what it was set to makes every test that goes through one vacuously true.
    The signal fires on a real change, like Qt's.
    """

    def __init__(self, *a, **k):
        super().__init__(*a, **k)
        self.__dict__["_value"] = 0
        self.__dict__["_min"] = 0
        self.__dict__["_max"] = 99
        self.__dict__["valueChanged"] = _SignalInstance()

    def setRange(self, lo, hi):
        self.__dict__["_min"], self.__dict__["_max"] = int(lo), int(hi)
        self.setValue(self._value)

    def minimum(self):
        return self._min

    def maximum(self):
        return self._max

    def setValue(self, value):
        try:
            value = int(value)
        except (TypeError, ValueError):
            return
        value = max(self._min, min(self._max, value))
        if value != self.__dict__["_value"]:
            self.__dict__["_value"] = value
            self.valueChanged.emit(value)

    def value(self):
        return self.__dict__["_value"]


def _make_module(name: str, classes, extra=None):
    module = types.ModuleType(name)
    for cls_name in classes:
        setattr(module, cls_name, type(cls_name, (QObject,), {}))
    for key, value in (extra or {}).items():
        setattr(module, key, value)
    sys.modules[name] = module
    return module


def install():
    """Put the stub in sys.modules, ahead of any real PySide6."""
    core = [
        "QObject", "QSize", "QRect", "QRectF", "QPoint", "QByteArray", "QMimeData",
        "QTimer", "QEvent", "QThread", "QPointF", "QUrl",
    ]
    gui = [
        "QColor", "QPainter", "QLinearGradient", "QMouseEvent", "QDrag",
        "QPixmap", "QPen", "QBrush", "QDragEnterEvent", "QDropEvent", "QIcon",
        "QPalette", "QFontMetrics", "QAction", "QFont", "QKeySequence",
        "QKeyEvent", "QImage", "QPixmap", "QPolygon", "QShortcut", "QPainterPath",
    ]
    widgets = [
        "QWidget", "QLabel", "QCheckBox", "QTextBrowser", "QGraphicsDropShadowEffect", "QAbstractButton", "QSizePolicy", "QToolButton", "QComboBox",
        "QLineEdit", "QSlider", "QApplication", "QVBoxLayout", "QGridLayout",
        "QPushButton", "QDialog", "QHBoxLayout", "QMessageBox",
        "QStyledItemDelegate", "QScrollArea", "QFrame", "QColorDialog",
        "QMainWindow", "QStackedWidget", "QToolBar", "QFileDialog", "QMenu",
        "QListWidget", "QListWidgetItem", "QMenuBar",
    ]

    pkg = types.ModuleType("PySide6")
    pkg.__path__ = []
    pkg.__version__ = "0.0.0-stub"
    sys.modules["PySide6"] = pkg

    _make_module("PySide6.QtCore", core, {"Qt": _Any(), "Signal": Signal})
    _make_module("PySide6.QtGui", gui)
    module = _make_module("PySide6.QtWidgets", widgets)
    module.QSlider = _StubSlider

    # matplotlib's Qt backend introspects the real bindings. Nothing imports
    # it any more — the colorbar preview renders through Agg — but standing it
    # in costs nothing and keeps the stub usable if something does again.
    backend = types.ModuleType("matplotlib.backends.backend_qtagg")
    backend.FigureCanvasQTAgg = type("FigureCanvasQTAgg", (QObject,), {})
    sys.modules["matplotlib.backends.backend_qtagg"] = backend
