"""
formula_dialog.py

Load Data › "Formula…": a new variable of the file, worked out from its
variables with a typed expression (core/formula.py), e.g.

    speed = sqrt(u**2 + v**2)      tas_C = tas - 273.15      pr_day = pr * 86400

The formula is checked as it is typed (what it uses, its dimensions, its
units, worked out); the units can be typed instead. Opened on a formula
already made, it changes it; a new name makes another (the first stays).

    dlg = FormulaDialog(store, path, parent, name="")   # name: one to change
    if dlg.exec():
        dlg.made        # the variable's name
"""
from __future__ import annotations

from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QComboBox, QDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QVBoxLayout,
)

from esdtools.core import data_model as dm
from esdtools.core import formula as FX
from esdtools.core import htmltext as html

#: Shown under the boxes: what can be written.
HELP = ("Use the file's variables by name, numbers, + − × ÷ (+ - * /), powers (**), "
        "brackets and numpy's functions, written plainly or the numpy way (where or "
        "np.where, sqrt or np.sqrt): sqrt, abs, log, sin, minimum, maximum, clip, isnan, "
        "where(condition, then, else) … Combine conditions with & | ~, each in brackets: "
        "where((m > 0) & (m < 4), 1, 0). Missing values stay missing.")
EXAMPLES = ["sqrt(u**2 + v**2)", "tas - 273.15", "pr * 86400", "where(sic > 15, sst, nan)",
            "np.where((mask > 0) & (mask < 4), 1, 0)", "thk[:, 1:] - thk[:, :-1]"]


#: The kinds of function, as their buttons say them (formula.FUNCTION_GROUPS).
#: The Variable and Function lists' share of their row (the Kind buttons span it).
PICK_SHARE = 72
#: Cancel's and Make it's height.
FOOT_H = 40

KIND_WORDS = {
    "Powers and roots": "Powers, roots", "Exponentials and logarithms": "Exp, log",
    "Trigonometry": "Trigonometry", "Hyperbolic": "Hyperbolic",
    "Rounding and remainders": "Rounding", "Larger, smaller, limits": "Min, max",
    "Missing values and choices": "Missing, where", "Comparisons and logic": "Logic",
}


class FormulaDialog(QDialog):
    def __init__(self, store: dm.DatasetStore, path: str, parent=None, name: str = ""):
        super().__init__(parent)
        self.store, self.path = store, path
        self.info = store.open(path)
        self.editing = name if name in store.formulas_for(path) else ""
        self.made = ""
        self.removed: List[str] = []
        self._units_typed = False
        self._worked_out = ""
        self.setWindowTitle("Change a formula" if self.editing else "A variable from a formula")
        self.setMinimumWidth(720)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 14)
        col.setSpacing(10)
        intro = QLabel("A new variable of this file, worked out from its variables. It is "
                       "used like the file's own: Pre-process, time series, Climate "
                       "Analysis, and the exported scripts.")
        intro.setWordWrap(True)
        col.addWidget(intro)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        self.name_edit = QLineEdit(self.editing)
        self.name_edit.setPlaceholderText("speed")
        self.name_edit.setFixedWidth(150)
        self.name_edit.setToolTip("The new variable's name: letters, digits and _")
        from esdtools.ui.widgets import FormulaBox
        self.expr_edit = FormulaBox(store.formulas_for(path).get(self.editing, {})
                                    .get("expr", ""))
        self.expr_edit.setPlaceholderText("e.g. " + "   or   ".join(EXAMPLES[:3]))
        self.expr_edit.setToolTip(
            "Numbers, the file's variables, + - * / ** and the functions below. A "
            "variable can be cut by position, counting from 0: u[0] is the first step, "
            "u[1, 1:, :-1] the second step without the first row and the last column, "
            "thk[:, 1:] - thk[:, :-1] a difference along the rows.")
        grid.addWidget(QLabel("Name"), 0, 0)
        grid.addWidget(QLabel("Formula"), 0, 2)
        grid.addWidget(self.name_edit, 1, 0)
        grid.addWidget(QLabel("="), 1, 1)
        grid.addWidget(self.expr_edit, 1, 2)
        grid.setAlignment(self.name_edit, Qt.AlignTop)
        grid.setColumnStretch(2, 1)
        col.addLayout(grid)

        # Variables and functions put in at the cursor: under the formula, as
        # wide as it, their names in the Name column (in the same grid).
        self.var_pick = QComboBox()
        self.var_pick.addItem("Put in a variable…", "")
        for v in self.info.variables.values():
            if not FX.NAME_RE.match(v.name) or v.name == self.editing:
                continue
            units = f"  [{v.units}]" if v.units else ""
            dims = " × ".join(v.dims)
            self.var_pick.addItem(f"{v.name}{units}  ({dims})", v.name)
        self.var_pick.activated.connect(lambda _i: self._put(self.var_pick))
        # Functions in two lists, not one long one: their kind (powers and
        # roots, trigonometry, logic …), then the function, each with a line
        # on what it does (formula.FUNCTION_GROUPS).
        # The kinds as buttons (one chosen), four to a row, in short words.
        from PySide6.QtWidgets import QButtonGroup
        self.kind_buttons = {}
        self._kind = FX.FUNCTION_GROUPS[0][0]
        kinds = QGridLayout()
        kinds.setHorizontalSpacing(6)
        kinds.setVerticalSpacing(6)
        group = QButtonGroup(self)
        group.setExclusive(True)
        for n, (kind, fns) in enumerate(FX.FUNCTION_GROUPS):
            btn = QPushButton(KIND_WORDS.get(kind, kind))
            btn.setObjectName("Ghost")              # (theme.py: outlined; filled when chosen)
            btn.setFixedHeight(32)
            btn.setStyleSheet("QPushButton { padding: 0 8px; }")   # (four to a row)
            btn.setCheckable(True)
            btn.setChecked(n == 0)
            btn.setToolTip(f"{kind}: " + ", ".join(f for f, _w in fns))
            btn.clicked.connect(lambda _c=False, k=kind: self._choose_kind(k))
            group.addButton(btn)
            kinds.addWidget(btn, n // 4, n % 4)
            self.kind_buttons[kind] = btn
        self._kind_group = group
        self.fn_pick = QComboBox()
        self.fn_pick.setToolTip("Put the function in at the cursor")
        self.fn_pick.activated.connect(lambda _i: self._put(self.fn_pick))
        self._fill_functions()
        for box in (self.var_pick, self.fn_pick):
            # Taller, with larger words, so they read as the lists they are.
            box.setFixedHeight(36)
            box.setStyleSheet("QComboBox { font-size: 15px; padding: 0 10px; }")
            box.setMinimumWidth(0)
        # The lists a little narrower than the Kind buttons (PICK_SHARE of the
        # row), so they stand out from them; a divider between Variable and
        # the functions (Kind, Function).
        from esdtools.ui.widgets import divider
        self.pick_rows = []
        # (Row 2: Units, under the formula; then a divider: what is made above
        # it, what helps write it below.)
        grid.addWidget(divider(), 3, 0, 1, 3)
        r = 4
        for word, part in (("Variable", self.var_pick), ("", None), ("Kind", kinds),
                           ("Function", self.fn_pick)):
            if part is None:
                grid.addWidget(divider(), r, 0, 1, 3)
                r += 1
                continue
            grid.addWidget(QLabel(word), r, 0, Qt.AlignVCenter)
            if isinstance(part, QGridLayout):
                grid.addLayout(part, r, 2)
            else:
                line = QHBoxLayout()
                line.setContentsMargins(0, 0, 0, 0)
                line.addWidget(part, PICK_SHARE)
                line.addStretch(100 - PICK_SHARE)
                grid.addLayout(line, r, 2)
                self.pick_rows.append(line)
            r += 1
        grid.setVerticalSpacing(10)

        # Units: under the name and formula, in their grid (the formula's own).
        units_row = QHBoxLayout()
        units_row.setSpacing(8)
        units_row.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(QLabel("Units"), 2, 0, Qt.AlignVCenter)
        self.units_edit = QLineEdit(store.formulas_for(path).get(self.editing, {})
                                    .get("units", "") or "")
        self.units_edit.setFixedWidth(150)
        self.units_edit.setToolTip("Worked out from the variables' units when it can be; "
                                   "type others to use those instead")
        self.units_edit.textEdited.connect(self._on_units_typed)
        units_row.addWidget(self.units_edit)
        self.units_note = QLabel("")
        self.units_note.setObjectName("Muted")
        self.units_note.setWordWrap(True)
        units_row.addWidget(self.units_note, 1)
        grid.addLayout(units_row, 2, 2)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.RichText)
        col.addWidget(self.status)
        help_label = QLabel(HELP)
        help_label.setObjectName("Muted")
        help_label.setWordWrap(True)
        col.addWidget(help_label)

        buttons = QHBoxLayout()
        # The theme's own buttons (theme.py: #Danger, #Ghost, #Primary), so they
        # read in light and dark themes alike.
        self.remove_btn = QPushButton("Remove this formula")
        self.remove_btn.setObjectName("Danger")
        self.remove_btn.setVisible(bool(self.editing))
        self.remove_btn.clicked.connect(self._remove)
        buttons.addWidget(self.remove_btn)
        buttons.addStretch()
        cancel = QPushButton("Cancel")
        cancel.setObjectName("Ghost")
        cancel.clicked.connect(self.reject)
        # Cancel in red, as the Reset buttons are; both taller (FOOT_H).
        from esdtools.ui import controls as UC
        UC.danger_style(cancel)
        self.cancel_btn = cancel
        self.ok_btn = QPushButton("Change it" if self.editing else "Make it")
        self.ok_btn.setObjectName("Primary")
        self.ok_btn.setDefault(True)
        self.ok_btn.clicked.connect(self._accept)
        for b in (cancel, self.ok_btn):
            b.setFixedHeight(FOOT_H)
            b.setMinimumWidth(110)
        buttons.addWidget(cancel)
        buttons.addWidget(self.ok_btn)
        col.addLayout(buttons)

        # Units typed before (not the ones worked out) stay typed.
        stored = self.units_edit.text()
        self._units_typed = False
        self._summary = ""
        self.name_edit.textChanged.connect(self._check)
        self.expr_edit.edited.connect(self._check)
        self._check()
        if self.editing and stored != self._worked_out:
            self._units_typed = True
            self.units_edit.setText(stored)
        (self.expr_edit if self.editing else self.name_edit).setFocus()

    # -- typing ------------------------------------------------------------------------
    def _put(self, combo: QComboBox):
        text = combo.currentData() or ""
        combo.setCurrentIndex(0)
        if text:
            self.expr_edit.insert(text)
            self.expr_edit.setFocus()

    def _on_units_typed(self, _text: str):
        self._units_typed = True
        self._check()

    def _names(self) -> List[str]:
        return [n for n in self.info.variables if FX.NAME_RE.match(n)
                and n != (self.editing or "") and n != self.name_edit.text().strip()]

    def check(self) -> Optional[str]:
        """What's wrong (words), or None when the formula can be made."""
        name = self.name_edit.text().strip()
        if not name:
            return "Give the new variable a name"
        if not FX.NAME_RE.match(name):
            return "A name is letters, digits and _ (not starting with a digit)"
        if name in self.info.variables and name != self.editing \
                and name not in self.store.formulas_for(self.path):
            return f"The file already has a variable called {html.escape(name)}"
        try:
            parsed = FX.check(self.expr_edit.text(), self._names(), pieces=True)
        except FX.FormulaError as exc:
            return html.escape(str(exc))
        try:
            # The same dimensions, or some of them: one without time (a mask)
            # is used for every time step of the others; one on a grid a
            # little apart (staggered: x0, y0 beside x1, y1) is put on theirs;
            # one cut by position (thk[:, 1:]) as cut.
            bases = {parsed.subs[n].var if n in parsed.subs else n for n in parsed.names}
            dims = {d for n in bases for d in self.info.variables[n].dims}
            lay = FX.layout(parsed, self.info.variables, self.info.dataset, name,
                            FX._coords(self.info.dataset, dims))
            variables, plans = lay.inputs, lay.plans
            full_dims = lay.out_dims
        except FX.FormulaError as exc:
            return html.escape(str(exc))
        hints = {}
        from esdtools.core import units as U
        for n in parsed.names:
            v = variables[n]
            if U.looks_like_precipitation(v.name, v.long_name, v.standard_name):
                hints[n] = "precipitation"
        units, how = FX.units_for(parsed, {n: variables[n].units for n in parsed.names},
                                  hints)
        self._worked_out = units
        if not self._units_typed:
            self.units_edit.setText(units)
        from esdtools.core.unit_text import shown
        self.units_note.setText(f"worked out: {shown(units) or 'none'} ({how})" if units
                                else how)
        self._summary = (f"Uses {', '.join(parsed.names)}; dimensions "
                         f"{' × '.join(full_dims)}")
        if plans:
            from esdtools.core import stagger

            def nearest(n):
                try:
                    v = self.info.dataset[n]
                    return stagger.categorical(getattr(v, "dtype", None),
                                               dict(getattr(v, "attrs", {}) or {}))
                except Exception:              # noqa: BLE001
                    return False
            self._summary += "; on that grid: " + "; ".join(
                f"{n} ({stagger.describe(p, nearest(n))})" for n, p in plans.items())
        return None

    def _choose_kind(self, kind: str):
        self._kind = kind
        for k, btn in self.kind_buttons.items():
            btn.setChecked(k == kind)
        self._fill_functions()

    def _fill_functions(self):
        """The functions of the kind chosen with the buttons above."""
        kind = self._kind
        fns = next((f for k, f in FX.FUNCTION_GROUPS if k == kind), [])
        blocked = self.fn_pick.blockSignals(True)
        self.fn_pick.clear()
        self.fn_pick.addItem("Put in a function…", "")
        for fn, what in fns:
            self.fn_pick.addItem(f"{fn}(…)  —  {what}", fn + "(")
        self.fn_pick.setCurrentIndex(0)
        self.fn_pick.blockSignals(blocked)

    def _check(self, *_):
        problem = self.check()
        from esdtools.ui import theme as T
        if problem is None:
            self.status.setText(f"<span style='color:{getattr(T, 'GOOD', '#2E7D32')}'>✓</span> "
                                + html.escape(self._summary))
        else:
            self.status.setText(f"<span style='color:{getattr(T, 'DANGER', '#C62828')}'>"
                                f"{problem}</span>")
        self.ok_btn.setEnabled(problem is None)

    # -- done --------------------------------------------------------------------------
    def _accept(self):
        if self.check() is not None:
            return
        name = self.name_edit.text().strip()
        units = self.units_edit.text().strip() if self._units_typed else None
        try:
            self.store.define_formula(self.path, name, self.expr_edit.text(), units)
        except Exception as exc:              # noqa: BLE001 - said here
            self.status.setText(f"<span style='color:#C62828'>{html.escape(str(exc))}</span>")
            return
        self.made = name
        self.accept()

    def _remove(self):
        if self.editing:
            gone = self.store.remove_formula(self.path, self.editing)
            self.made = ""
            self.removed = gone
        self.accept()
