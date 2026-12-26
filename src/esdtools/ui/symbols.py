"""
symbols.py

Symbols: a small window of symbols, units and math for labels, titles and
text on the map. Each button shows the symbol as it will look and puts its
LaTeX (matplotlib's mathtext, $...$) into the box being typed in, at the
cursor:

    °N   ->  $^\\circ$N          W m⁻²  ->  W m$^{-2}$          α  ->  $\\alpha$

A preview at the bottom shows the box's text as the figure will draw it
(a typed \\n a new line: core/text_breaks.py).

    btn = symbols.button([edit_a, edit_b])     # the box last typed in gets them
    btn = symbols.button(target=my_target)     # or any object with insert(text)

The window stays open while symbols are added; each click puts its LaTeX
in, and the box takes it as if typed (editingFinished), so the figure
follows at once.

Borrowed: matplotlib's mathtext for the preview
(https://matplotlib.org/stable/users/explain/text/mathtext.html).
"""
from __future__ import annotations

import weakref
from typing import Callable, List, Optional, Sequence, Tuple

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import (
    QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout,
    QWidget,
)

from esdtools.ui import controls as C
from esdtools.ui import studio_theme as T

#: The button's words (and the window's title).
TITLE = "Symbols"
TIP = ("Symbols, units and math (°N, W m⁻², α, ∂T/∂t ...) put into the box as LaTeX "
       "($...$), which the figure draws. \\n in a box starts a new line.")

#: (heading, [(shown, LaTeX put in, what it is)]). Shown: as it will look.
GROUPS: Tuple[Tuple[str, Tuple[Tuple[str, str, str], ...]], ...] = (
    ("Directions and degrees", (
        ("°N", r"$^\circ$N", "degrees north"), ("°S", r"$^\circ$S", "degrees south"),
        ("°E", r"$^\circ$E", "degrees east"), ("°W", r"$^\circ$W", "degrees west"),
        ("°", r"$^\circ$", "degrees"), ("′", r"$'$", "minutes of arc"),
    )),
    ("Units", (
        ("°C", r"$^\circ$C", "degrees Celsius"), ("K", "K", "kelvin"),
        ("W m⁻²", r"W m$^{-2}$", "watts per square metre (radiation, heat flux)"),
        ("m s⁻¹", r"m s$^{-1}$", "metres per second (wind, currents)"),
        ("mm day⁻¹", r"mm day$^{-1}$", "millimetres per day (precipitation)"),
        ("kg m⁻² s⁻¹", r"kg m$^{-2}$ s$^{-1}$", "a flux of mass"),
        ("hPa", "hPa", "hectopascals (pressure)"), ("Pa", "Pa", "pascals"),
        ("m² s⁻¹", r"m$^{2}$ s$^{-1}$", "metres squared per second (diffusivity, "
         "streamfunction)"),
        ("s⁻¹", r"s$^{-1}$", "per second (vorticity, divergence)"),
        ("K day⁻¹", r"K day$^{-1}$", "kelvin per day (heating rate)"),
        ("J kg⁻¹", r"J kg$^{-1}$", "joules per kilogram (energy)"),
        ("g kg⁻¹", r"g kg$^{-1}$", "grams per kilogram (humidity, salinity)"),
        ("ppm", "ppm", "parts per million"), ("ppb", "ppb", "parts per billion"),
        ("‰", "‰", "per mil (salinity, isotopes)"),
        ("%", "%", "percent"),
        ("m yr⁻¹", r"m yr$^{-1}$", "metres per year (ice flow, sea level)"),
        ("Sv", "Sv", "sverdrups (ocean transport)"),
        ("μm", r"$\mu$m", "micrometres"),
    )),
    ("Climate and Earth science", (
        ("CO₂", r"CO$_2$", "carbon dioxide"), ("CH₄", r"CH$_4$", "methane"),
        ("N₂O", r"N$_2$O", "nitrous oxide"), ("O₃", r"O$_3$", "ozone"),
        ("H₂O", r"H$_2$O", "water"), ("SO₂", r"SO$_2$", "sulfur dioxide"),
        ("δ¹⁸O", r"$\delta^{18}$O", "oxygen isotope ratio"),
        ("δD", r"$\delta$D", "deuterium ratio"),
        ("T′", r"$T'$", "temperature anomaly"), ("ΔT", r"$\Delta T$", "temperature change"),
        ("T̄", r"$\overline{T}$", "mean temperature"),
        ("u, v", "$u$, $v$", "the wind's components"),
        ("θₑ", r"$\theta_e$", "equivalent potential temperature"),
        ("ζ", r"$\zeta$", "relative vorticity"), ("Ψ", r"$\Psi$", "streamfunction"),
        ("R²", r"R$^2$", "coefficient of determination"),
        ("p < 0.05", r"$p < 0.05$", "significance"),
    )),
    ("Math", (
        ("x²", r"$^{2}$", "squared (a superscript: change the 2)"),
        ("x³", r"$^{3}$", "cubed"),
        ("x⁻¹", r"$^{-1}$", "per (to the power -1)"),
        ("xᵢ", r"$_{i}$", "a subscript (change the i)"),
        ("±", r"$\pm$", "plus or minus"), ("×", r"$\times$", "times"),
        ("·", r"$\cdot$", "a centred dot"), ("÷", r"$\div$", "divided by"),
        ("≈", r"$\approx$", "about"), ("≠", r"$\neq$", "not equal"),
        ("≤", r"$\leq$", "at most"), ("≥", r"$\geq$", "at least"),
        ("∝", r"$\propto$", "proportional to"), ("∞", r"$\infty$", "infinity"),
        ("→", r"$\rightarrow$", "goes to"), ("√x", r"$\sqrt{x}$", "square root (change x)"),
        ("∂", r"$\partial$", "partial derivative"), ("∇", r"$\nabla$", "nabla (gradient)"),
        ("∂T/∂t", r"$\partial T / \partial t$", "a rate of change in time"),
        ("Σ", r"$\sum$", "sum"), ("∫", r"$\int$", "integral"),
        ("x̄", r"$\overline{x}$", "a mean (change x)"),
        ("x′", r"$x'$", "an anomaly, a departure from the mean (change x)"),
        ("⟨x⟩", r"$\langle x \rangle$", "an average (change x)"),
    )),
    ("Greek letters", tuple(
        (shown, f"$\\{name}$", name) for shown, name in (
            ("α", "alpha"), ("β", "beta"), ("γ", "gamma"), ("δ", "delta"), ("ε", "epsilon"),
            ("ζ", "zeta"), ("η", "eta"), ("θ", "theta"), ("κ", "kappa"), ("λ", "lambda"),
            ("μ", "mu"), ("ν", "nu"), ("π", "pi"), ("ρ", "rho"), ("σ", "sigma"),
            ("τ", "tau"), ("φ", "phi"), ("χ", "chi"), ("ψ", "psi"), ("ω", "omega"),
            ("Γ", "Gamma"), ("Δ", "Delta"), ("Θ", "Theta"), ("Λ", "Lambda"),
            ("Σ", "Sigma"), ("Φ", "Phi"), ("Ψ", "Psi"), ("Ω", "Omega")))),
)
#: The window at least this wide (the six columns' words whole beside the
#: scroll bar).
MIN_W = 640
#: Each group of symbols in a box of its own, the color of a card (lighter
#: than the window), so the groups stand apart.
GROUP_STYLE = (f"QFrame#symbolGroup {{ background: {T.CARD}; border: 1px solid {T.BORDER}; "
               "border-radius: 8px; }")

#: A line break (core/text_breaks.py), offered too.
NEW_LINE = ("New line", "\\n", "a new line (\\n)")


class _Remember(QObject):
    """The last of the boxes typed in (focused): where the symbols go."""

    def __init__(self, owner: "_Target", edit):
        super().__init__(edit)
        self.owner, self.edit = owner, edit
        edit.installEventFilter(self)

    def eventFilter(self, obj, event):         # noqa: N802 - Qt's name
        try:
            if event.type() == QEvent.FocusIn:
                self.owner.last = weakref.ref(self.edit)
        except Exception:                      # noqa: BLE001 - never in the way
            pass
        return False


def _many_lines(edit) -> bool:
    """A box of several lines (QPlainTextEdit), not a one-line QLineEdit."""
    from PySide6.QtWidgets import QPlainTextEdit, QTextEdit
    return isinstance(edit, (QPlainTextEdit, QTextEdit))


class _Target:
    """Where symbols go: the box of `edits` last typed in (the first at
    first), with the cursor where it was."""

    def __init__(self, edits: Sequence):
        self.edits = [e for e in edits if e is not None]
        self.last = weakref.ref(self.edits[0]) if self.edits else None
        self._watch = [_Remember(self, e) for e in self.edits]

    def edit(self):
        e = self.last() if self.last is not None else None
        return e if e is not None else (self.edits[0] if self.edits else None)

    def text(self) -> str:
        e = self.edit()
        if e is None:
            return ""
        return e.toPlainText() if _many_lines(e) else e.text()

    def insert(self, latex: str) -> None:
        e = self.edit()
        if e is None:
            return
        if _many_lines(e):                     # (a box of several lines: its Apply applies)
            e.insertPlainText(latex)
            e.setFocus()
            return
        e.insert(latex)
        try:
            e.setFocus()
            e.editingFinished.emit()           # (taken as typed: the figure follows)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass


def preview_pixmap(text: str, color: str = "#111111", size_pt: float = 12.0,
                   dpi: int = 120) -> Optional[QPixmap]:
    """`text` as the figure draws it (mathtext, a typed \\n a new line), or
    None if it can't be read (the reason: preview_problem)."""
    if not text:
        return None
    try:
        import matplotlib
        from matplotlib.backends.backend_agg import FigureCanvasAgg
        from matplotlib.figure import Figure
        from esdtools.core.text_breaks import breaks
        fig = Figure(dpi=dpi)
        FigureCanvasAgg(fig)
        fig.patch.set_alpha(0.0)
        t = fig.text(0, 0, breaks(text), fontsize=size_pt, color=color)
        fig.canvas.draw()
        bb = t.get_window_extent()
        w, h = max(1, int(bb.width) + 4), max(1, int(bb.height) + 4)
        fig.set_size_inches(w / dpi, h / dpi)
        t.set_position((2 / w, 2 / h))
        fig.canvas.draw()
        buf = fig.canvas.buffer_rgba()
        img = QImage(bytes(buf), w, h, QImage.Format_RGBA8888)
        del matplotlib
        return QPixmap.fromImage(img.copy())
    except Exception:                          # noqa: BLE001 - LaTeX that doesn't parse
        return None


class SymbolsDialog(QDialog):
    """See the module. `target`: an object with insert(text) and text()."""

    COLS = 6

    def __init__(self, target, parent=None):
        super().__init__(parent)
        self.target = target
        self.setWindowTitle(TITLE)
        self.setStyleSheet(T.APP)
        self.setModal(False)
        self.setMinimumWidth(MIN_W)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(8)
        intro = C.label("Click a symbol to put it in the box, where the cursor is. It goes "
                        "in as LaTeX ($...$), which the figure draws as shown; the "
                        "tooltip says what it is.", T.LABEL_SMALL, wrap=True)
        root.addWidget(intro)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        col = QVBoxLayout(inner)
        col.setContentsMargins(0, 0, 8, 0)
        col.setSpacing(6)
        self.buttons: List[QPushButton] = []
        self.groups: List[QFrame] = []
        for heading, items in GROUPS:
            box = QFrame()
            box.setObjectName("symbolGroup")
            box.setStyleSheet(GROUP_STYLE)
            bl = QVBoxLayout(box)
            bl.setContentsMargins(10, 8, 10, 10)
            bl.setSpacing(6)
            bl.addWidget(C.label(heading, T.SECTION))
            grid = QGridLayout()
            grid.setHorizontalSpacing(6)
            grid.setVerticalSpacing(6)
            for k, (shown, latex, what) in enumerate(items):
                grid.addWidget(self._button(shown, latex, what), k // self.COLS, k % self.COLS)
            for c in range(self.COLS):
                grid.setColumnStretch(c, 1)
            bl.addLayout(grid)
            col.addWidget(box)
            self.groups.append(box)
        col.addStretch(1)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)
        # The part that doesn't scroll, under a divider: a new line, the preview.
        from esdtools.ui.widgets import divider
        root.addWidget(divider())
        row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(self._button(*NEW_LINE))
        row.addStretch(1)
        root.addLayout(row)
        root.addWidget(C.label("As the figure will show it", T.LABEL))
        self.preview = QLabel()
        self.preview.setMinimumHeight(40)
        self.preview.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.preview.setStyleSheet(f"background: #FFFFFF; border: 1px solid {T.BORDER}; "
                                   "border-radius: 6px; padding: 6px;")
        root.addWidget(self.preview)
        self.problem = C.label("", T.LABEL_SMALL, wrap=True)
        self.problem.setVisible(False)
        root.addWidget(self.problem)
        close = C.danger_style(C.ghost_button("Close", lambda _c=False: self.close(),
                                              height=30))
        self.close_btn = close
        foot = QHBoxLayout()
        foot.addStretch(1)
        foot.addWidget(close)
        root.addLayout(foot)
        self.resize(MIN_W + 20, 660)
        self.show_preview()

    def _button(self, shown: str, latex: str, what: str) -> QPushButton:
        btn = C.ghost_button(shown, lambda _c=False, s=latex: self.put(s), height=30)
        btn.setToolTip(f"{what}: puts in {latex}")
        btn.setMinimumWidth(0)
        self.buttons.append(btn)
        return btn

    def put(self, latex: str) -> None:
        self.target.insert(latex)
        self.show_preview()

    def show_preview(self) -> None:
        text = self.target.text() if self.target is not None else ""
        pix = preview_pixmap(text)
        self.problem.setVisible(bool(text) and pix is None)
        if pix is None:
            self.preview.setText(text or "(the box is empty)")
            self.problem.setText("Its LaTeX can't be read yet (a $ left open?): the figure "
                                 "shows it as typed until it can.")
        else:
            self.preview.setPixmap(pix)


def button(edits: Sequence = (), target=None, parent=None, height: int = 30,
           text: str = TITLE) -> QPushButton:
    """A Symbols… button for `edits` (the one last typed in gets the symbols)
    or for `target` (an object with insert(text) and text())."""
    tgt = target if target is not None else _Target(list(edits))
    btn = C.ghost_button(text, None, TIP, height=height, pad_x=10)
    btn.setToolTip(TIP)
    holder = {"dlg": None}

    def open_it(_c=False):
        dlg = holder["dlg"]
        if dlg is None:
            dlg = holder["dlg"] = SymbolsDialog(tgt, btn.window() if parent is None else parent)
        dlg.show_preview()
        dlg.show()
        try:
            dlg.raise_()
            dlg.activateWindow()
        except Exception:                      # noqa: BLE001
            pass
    btn.clicked.connect(open_it)
    btn.symbols_target = tgt
    btn.open_symbols = open_it
    try:
        C.fit_text(btn, 10)
    except Exception:                          # noqa: BLE001
        pass
    return btn


class CallbackTarget:
    """A target for symbols that isn't a box: get() the text, put(new text)."""

    def __init__(self, get: Callable[[], str], put: Callable[[str], None]):
        self.get, self.put = get, put

    def text(self) -> str:
        try:
            return self.get() or ""
        except Exception:                      # noqa: BLE001
            return ""

    def insert(self, latex: str) -> None:
        self.put(self.text() + latex)
