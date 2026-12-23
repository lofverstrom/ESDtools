"""
value_bar.py

Data values along the colormap, kept out of the way: one chip in the
preview dock's header that says what the scale is ("−10 … 30 Sv · 9 levels · from the
plot", or "Values: none"), and a small pop-up under it to change it: the
range, the levels, whether each band takes an equal share of the colormap,
the rulers in percent instead, Import a color table (.cpt or "value color" lines: core/color_tables.py),
and Clear (back to percent). The scale itself is values.SCALE.

Most of the time nothing needs setting: opened from a layer, the values are
the layer's, and an imported table brings its own. Whatever is set, the
rulers read in data values (hovering shows the percent too), dragged
handles snap to the levels (hold Alt/⌥ to place one freely), and the
discrete boxes follow the levels (main.py) until you change their number.

Opened from a layer in Plot Studio, the levels can be changed here for the
plot too: the first change asks first (it changes the main plot's colorbar
and bands), and Apply then sends the new levels with the colormap.
"""
from __future__ import annotations

import os

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtWidgets import (
    QFileDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QToolButton, QVBoxLayout,
)

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from esdtools.ui import palette as _palette

import values
from mode_common import UI_CTRL_H, UI_EDIT_STYLE, UI_FS, _danger_button, _ghost_button, \
    _primary_button
from widgets import PillSwitch

_pal, _hover = _palette.surface()
#: The pop-up's words: the tabs' bright text, and their accent's light shade.
BAR_TEXT = _pal("#D6D6DE")
MUTED_TEXT = _pal("#9C9CA8")
ACCENT_TEXT = _pal("#B9B4F0")

#: The chip's widest.
CHIP_MAX_W = 380

#: Opened from Plot Studio (colormap_plugin.py sets it): the layer whose
#: levels these are. Changing them here then changes the plot's levels when
#: the colormap is applied, after a warning (ValuesPopup). "": not linked.
PLOT_LAYER = ""
#: The warning's color (amber, readable on both surfaces).
WARN_TEXT = "#E1A43C"

#: What Import reads.
IMPORT_FILTER = ("Color tables (*.cpt *.txt *.csv *.dat);;GMT color palette (*.cpt);;"
                 "All files (*)")

#: The hint under the pop-up's fields.
SNAP_HINT = ("Dragged handles snap to the levels: hold Alt (⌥) to place one freely. The "
             "discrete boxes follow the levels until you change their number.")


def level_text(v: float) -> str:
    """A level as typed: 255, 2.5, 0.001 (no float noise like 0.30000000000000004)."""
    v = round(float(v), 10)
    return f"{v:.10g}" if v != int(v) else str(int(v))


def summary(scale: "values.ValueScale") -> str:
    """The chip's words: "Values: −10 … 30 Sv · 9 levels · from the plot"."""
    if not scale.active():
        return "Values: none"
    units = f" {scale.units}" if scale.units else ""
    bits = [f"{scale.fmt(scale.vmin)} … {scale.fmt(scale.vmax)}{units}"]
    n = len([v for v in scale.levels if scale.vmin <= v <= scale.vmax])
    if n:
        bits.append(f"{n} level{'s' if n != 1 else ''}")
    if scale.how not in ("by value", ""):
        bits.append(scale.how)
    origin = {"plot": "from the plot", "import": "imported", "typed": ""}.get(scale.origin, "")
    if origin:
        bits.append(origin)
    return "Values: " + " · ".join(bits).replace("-", "−")


class ValuesPopup(QFrame):
    """The pop-up under the chip (see the module)."""

    importRequested = Signal()
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent, Qt.Popup)
        self.setObjectName("valuespopup")
        self.setStyleSheet(
            f"QFrame#valuespopup {{ background: {_pal('#202126')};"
            f" border: 2px solid {_pal('#4B4C58')}; border-radius: 10px; }}"
            f"QFrame#valuespopup QLabel {{ color: {BAR_TEXT}; background: transparent;"
            f" font-size: {UI_FS}px; }}"
            f"QFrame#valuespopup QCheckBox {{ color: {BAR_TEXT}; font-size: {UI_FS}px; }}")
        self._syncing = False
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        title = QLabel("Data values")
        title.setStyleSheet(f"color: {BAR_TEXT}; font-size: {UI_FS + 2}px; font-weight: 600;")
        # Exit (red, at the title's right): close without keeping what was
        # changed since it opened; Done keeps it.
        self.exit_btn = _danger_button("Exit", self._exit)
        self.exit_btn.setToolTip("Close without keeping the changes made here")
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(title, 1)
        head.addWidget(self.exit_btn)
        col.addLayout(head)
        self._opened_with = None               # the scale as it was when opened (Exit)
        self._shown = None                     # what the fields said when last shown
        self.origin = QLabel("")
        self.origin.setStyleSheet(f"color: {ACCENT_TEXT}; font-size: {UI_FS - 1}px;")
        self.origin.setWordWrap(True)
        col.addWidget(self.origin)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        # From, to and how many steps: evenly spaced levels, written into
        # Levels below (as the Plot page's levels); or type the levels there.
        self.lo_edit, self.hi_edit = self._edit(84, "from"), self._edit(84, "to")
        self.steps_edit = self._edit(60, "steps")
        self.lo_edit.setToolTip("The lowest level: the colormap's left-hand end")
        self.hi_edit.setToolTip("The highest level: the colormap's right-hand end")
        self.steps_edit.setToolTip(
            "How many equal steps between From and To: 12 steps from 250 to 310 give "
            "the levels 250, 255, … 310 (written into Levels below). Empty: the "
            "range alone, no levels.")
        grid.addWidget(QLabel("Range"), 0, 0)
        rng = QHBoxLayout()
        rng.setSpacing(6)
        rng.addWidget(self.lo_edit)
        rng.addWidget(QLabel("to"))
        rng.addWidget(self.hi_edit)
        rng.addWidget(QLabel("in"))
        rng.addWidget(self.steps_edit)
        rng.addWidget(QLabel("steps"))
        rng.addSpacing(8)
        self.units_edit = self._edit(70, "units")
        self.units_edit.setToolTip("The values' units, shown on the rulers (optional)")
        rng.addWidget(self.units_edit)
        rng.addStretch(1)
        grid.addLayout(rng, 0, 1)
        grid.addWidget(QLabel("Levels"), 1, 0)
        self.levels_edit = self._edit(330, "0, 5, 10  or  0:5:50")
        self.levels_edit.setToolTip(
            "The plot's levels (the edges of its color bands): marked on the rulers, and "
            "what dragged handles snap to. A list (0, 5, 10) or from:step:to (0:5:50); "
            "or made from the Range and its steps above. Empty: just the range.")
        grid.addWidget(self.levels_edit, 1, 1)
        col.addLayout(grid)
        # Linked to a layer in Plot Studio: what changing these does, and
        # (before the first change) a warning to confirm.
        self.link_note = QLabel("")
        self.link_note.setWordWrap(True)
        self.link_note.setStyleSheet(f"color: {WARN_TEXT}; font-size: {UI_FS - 1}px;")
        col.addWidget(self.link_note)
        self.confirm_box = QFrame()
        self.confirm_box.setObjectName("valuesconfirm")
        self.confirm_box.setStyleSheet(
            f"QFrame#valuesconfirm {{ border: 1px solid {WARN_TEXT}; border-radius: 8px; }}")
        box = QVBoxLayout(self.confirm_box)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(8)
        self.confirm_text = QLabel("")
        self.confirm_text.setWordWrap(True)
        self.confirm_text.setStyleSheet(f"color: {WARN_TEXT}; font-size: {UI_FS - 1}px;"
                                        " font-weight: 600;")
        box.addWidget(self.confirm_text)
        answers = QHBoxLayout()
        answers.setSpacing(8)
        self.confirm_yes = _danger_button("Change the plot's levels", self._confirm_change)
        self.confirm_no = _ghost_button("Keep the plot's levels", self._keep_plot)
        answers.addWidget(self.confirm_yes)
        answers.addWidget(self.confirm_no)
        answers.addStretch(1)
        box.addLayout(answers)
        self.confirm_box.setVisible(False)
        col.addWidget(self.confirm_box)
        self._confirmed = False
        self.band_check = PillSwitch(False, (
            "However wide a band is (0 to 1, 1 to 5, 5 to 20), it gets the same length "
            "of the colormap: Plot Studio's discrete boxes, matplotlib's BoundaryNorm. "
            "Off: each value at its own place (a linear colorbar)."))
        self.band_check.toggled.connect(lambda _on: self._apply())
        col.addLayout(self._switch_row(self.band_check,
                                       "Each band an equal share of the colormap"))
        self.percent_switch = PillSwitch(False, (
            "The rulers under the colormap in percent along it (the levels still "
            "marked) instead of in data values. Clicking a ruler does the same."))
        self.percent_switch.toggled.connect(self._on_percent)
        col.addLayout(self._switch_row(self.percent_switch, "Rulers in percent"))
        # The range or its steps changed: the levels made again from them; the
        # levels typed: the range and steps follow them.
        for w in (self.lo_edit, self.hi_edit, self.steps_edit):
            w.editingFinished.connect(self._from_range)
        self.levels_edit.editingFinished.connect(self._from_levels)
        self.units_edit.editingFinished.connect(self._apply)
        self.note = QLabel(SNAP_HINT)
        self.note.setWordWrap(True)
        self.note.setStyleSheet(f"color: {MUTED_TEXT}; font-size: {UI_FS - 2}px;")
        col.addWidget(self.note)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.import_btn = _ghost_button("Import color table")
        self.import_btn.setToolTip(
            "Read a color table: GMT's .cpt, or a list of “value color” lines "
            "(#rrggbb, a name, r/g/b or three numbers). Its colors become a colormap of "
            "this project, at its values.")
        self.import_btn.clicked.connect(self._import)
        buttons.addWidget(self.import_btn)
        self.clear_btn = _danger_button("Clear", self._clear)
        self.clear_btn.setToolTip("No data values: the rulers read 0% to 100% again")
        buttons.addWidget(self.clear_btn)
        buttons.addStretch(1)
        buttons.addWidget(_primary_button("Done", self.hide))
        col.addLayout(buttons)
        self.setMinimumWidth(500)

    def _switch_row(self, switch, text: str) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addWidget(switch)
        label = QLabel(text)
        label.setToolTip(switch.toolTip())
        row.addWidget(label)
        row.addStretch(1)
        return row

    def _on_percent(self, on: bool):
        if self._syncing:
            return
        values.SCALE.rulers_percent = bool(on)
        values.changed()

    def _edit(self, width: int, hint: str) -> QLineEdit:
        e = QLineEdit()
        e.setFixedHeight(UI_CTRL_H - 4)
        e.setMinimumWidth(width)
        e.setStyleSheet(UI_EDIT_STYLE)
        e.setPlaceholderText(hint)
        return e

    def sync(self):
        """Show the scale as it is (from the plot, an import, a project)."""
        s = values.SCALE
        self._syncing = True
        try:
            on = s.active()
            self.lo_edit.setText(s.fmt(s.vmin) if on else "")
            self.hi_edit.setText(s.fmt(s.vmax) if on else "")
            self.units_edit.setText(s.units if on else "")
            self.levels_edit.setText(", ".join(s.fmt(v) for v in s.levels) if on else "")
            inside = [v for v in s.levels if s.vmin <= v <= s.vmax] if on else []
            self.steps_edit.setText(str(len(inside) - 1) if len(inside) >= 2 else "")
            # (No values yet: each band an equal share, the default.)
            self.band_check.set_checked_silent(s.how == "by band" if on else True)
            self.percent_switch.set_checked_silent(bool(s.rulers_percent))
            self.percent_switch.setEnabled(on)
            # A mapping from the plot of another shape (log, two slopes) is
            # kept as it is until something is typed here.
            other = on and s.how not in ("by value", "by band")
            self.band_check.setEnabled(not other)
            where = {"plot": "From the layer in Plot Studio",
                     "import": "From the imported color table",
                     "typed": "Typed here"}.get(s.origin, "")
            if not on:
                self.origin.setText("None yet: type a range (and levels), or import a color "
                                    "table. The rulers read 0% to 100% meanwhile.")
            else:
                self.origin.setText(where + (f", {s.how}" if other else "") + ".")
            self.clear_btn.setEnabled(on)
            self._show_link()
        finally:
            self._syncing = False
        self._shown = self._typed()

    def _typed(self):
        """What the fields say now (to tell whether anything was changed)."""
        return (self.lo_edit.text().strip(), self.hi_edit.text().strip(),
                self.steps_edit.text().strip(), self.levels_edit.text().strip(),
                self.units_edit.text().strip(), self.band_check.isChecked())

    def begin(self):
        """Opened: remember the scale, for Exit."""
        import copy
        self._opened_with = copy.deepcopy(values.SCALE.__dict__)
        self._confirmed = False
        self.confirm_box.setVisible(False)

    def _exit(self):
        """Close, the scale back as it was when opened (nothing kept)."""
        if self._opened_with is not None:
            values.SCALE.__dict__.clear()
            values.SCALE.__dict__.update(self._opened_with)
            values.changed()
        self.confirm_box.setVisible(False)
        self.hide()

    def _show_link(self):
        """What changing the values does when they are a Plot Studio layer's."""
        s = values.SCALE
        if not PLOT_LAYER or not s.active():
            self.link_note.setVisible(False)
            return
        if s.origin == "plot":
            text = (f"These are the levels of {PLOT_LAYER} in Plot Studio. Change them "
                    "here and they change in the plot too when you Apply.")
        elif s.origin == "typed":
            text = (f"Changed here: these levels go to {PLOT_LAYER} in the plot when you "
                    "Apply (its colorbar and bands change). Clear, or reopen Colormap "
                    "Studio from the plot, to keep the plot's.")
        else:
            text = (f"From the imported table: these levels go to {PLOT_LAYER} in the plot "
                    "when you Apply.")
        self.link_note.setText(text)
        self.link_note.setVisible(True)

    @staticmethod
    def _number(edit):
        text = edit.text().strip().replace("−", "-")
        return float(text) if text else None

    def _from_range(self):
        """From, To and Steps: evenly spaced levels written into Levels (and
        used); Steps empty: the range alone."""
        if self._syncing:
            return
        try:
            lo, hi = self._number(self.lo_edit), self._number(self.hi_edit)
            steps_text = self.steps_edit.text().strip()
            steps = int(float(steps_text)) if steps_text else 0
        except ValueError:
            self.origin.setText("From, To and Steps need numbers")
            return
        if lo is not None and hi is not None and lo != hi and steps:
            if not 1 <= steps <= 1000:
                self.origin.setText("Steps: 1 to 1000")
                return
            lo, hi = min(lo, hi), max(lo, hi)
            levels = [lo + (hi - lo) * i / steps for i in range(steps + 1)]
            self.levels_edit.setText(", ".join(level_text(v) for v in levels))
        elif not steps:
            self.levels_edit.setText("")
        self._apply()

    def _from_levels(self):
        """Levels typed: From, To and Steps follow them."""
        if self._syncing:
            return
        try:
            levels = values.parse_levels(self.levels_edit.text())
        except ValueError as exc:
            self.origin.setText(f"Levels: {exc}")
            return
        if len(levels) >= 2:
            self.lo_edit.setText(level_text(levels[0]))
            self.hi_edit.setText(level_text(levels[-1]))
            self.steps_edit.setText(str(len(levels) - 1))
        self._apply()

    def _needs_confirm(self) -> bool:
        """The plot's own levels about to be changed (the first change only)."""
        return bool(PLOT_LAYER) and values.SCALE.active() and \
            values.SCALE.origin == "plot" and not self._confirmed

    def _confirm_change(self):
        self._confirmed = True
        self.confirm_box.setVisible(False)
        self._apply()

    def _keep_plot(self):
        self.confirm_box.setVisible(False)
        self.sync()                            # (the plot's values back in the fields)

    def _apply(self):
        """What is typed, as the scale (any field: they go together). The
        plot's own levels are changed only once the warning is answered."""
        if self._syncing:
            return
        if self._typed() == self._shown:
            return                             # (nothing changed: no warning, nothing to do)
        if self._needs_confirm():
            self.confirm_text.setText(
                f"⚠  This changes the levels of {PLOT_LAYER} in the main plot: its "
                "colorbar and color bands change when you Apply. Proceed with care.")
            self.confirm_box.setVisible(True)
            self.adjustSize()
            return
        s = values.SCALE
        try:
            levels = values.parse_levels(self.levels_edit.text())
        except ValueError as exc:
            self.origin.setText(f"Levels: {exc}")
            return

        def num(edit, default):
            text = edit.text().strip().replace("−", "-")
            return float(text) if text else default
        try:
            lo = num(self.lo_edit, levels[0] if levels else None)
            hi = num(self.hi_edit, levels[-1] if levels else None)
        except ValueError:
            self.origin.setText("The range needs two numbers")
            return
        if lo is None or hi is None:
            return                             # (not enough typed yet)
        if lo == hi:
            self.origin.setText("The range needs two different numbers")
            return
        lo, hi = min(lo, hi), max(lo, hi)
        units = self.units_edit.text().strip()
        if self.band_check.isChecked() and len(levels) >= 2:
            s.set_by_band(levels, "typed", units)
        else:
            s.set_linear(lo, hi, levels, "typed", units)
        values.changed()

    def _clear(self):
        self.confirm_box.setVisible(False)
        values.SCALE.__init__()
        values.changed()

    def _import(self):
        self.hide()
        self.importRequested.emit()


class ValueChip(QToolButton):
    """The chip (in the preview dock's header): what the scale is, a click to change it. Emits
    `imported(table, name)` after a color table is read."""

    imported = Signal(object, str)
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.PointingHandCursor)
        self.popup = ValuesPopup(self)
        self.popup.importRequested.connect(lambda: self.import_file())
        self.clicked.connect(self.open_popup)
        values.NOTIFY.changed.connect(self.sync)
        self.sync()

    def sync(self):
        s = values.SCALE
        on = s.active()
        text = summary(s)
        try:
            # At most CHIP_MAX_W wide (the preview's header has Seen as and
            # the view buttons too): cut short with "…", the whole in the tooltip.
            from PySide6.QtGui import QFont, QFontMetrics
            font = QFont(self.font())
            font.setPixelSize(UI_FS)
            short = QFontMetrics(font).elidedText(text, Qt.ElideRight, CHIP_MAX_W - 30)
        except Exception:                      # noqa: BLE001 - the whole text, then
            short = text
        self.setText(short if isinstance(short, str) and short else text)
        self.setToolTip(text + "\n\nClick to set the values, import a color table or "
                               "clear them.")
        accent, text = _pal("#7F77DD"), BAR_TEXT
        self.setStyleSheet(
            f"QToolButton {{ font-size: {UI_FS}px; padding: 6px 14px; border-radius: 14px;"
            f" color: {text if on else MUTED_TEXT};"
            f" border: 1px solid {accent if on else _pal('#4B4C58')};"
            f" background: {_pal('#2A2839') if on else 'transparent'}; }}"
            f"QToolButton:hover {{ border-color: {accent}; color: {_hover()}; }}")
        if self.popup.isVisible():
            self.popup.sync()

    def open_popup(self):
        self.popup.begin()
        self.popup.sync()
        self.popup.adjustSize()
        try:
            # Above the chip (it sits in the preview dock at the foot of the
            # window), or below it when there's no room above.
            h = self.popup.sizeHint().height()
            above = self.mapToGlobal(QPoint(0, -h - 6))
            if above.y() < 0:
                above = self.mapToGlobal(QPoint(0, self.height() + 6))
            self.popup.move(above)
        except Exception:                      # noqa: BLE001 - where it opens, then
            pass
        self.popup.show()
        self.popup.lo_edit.setFocus()

    def import_file(self, path: str = "") -> bool:
        """Read a color table and hand it on (imported)."""
        from esdtools.core import color_tables as CT
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Import a color table", "",
                                                  IMPORT_FILTER)
            if not path:
                return False
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                table = CT.parse_table(fh.read())
        except (OSError, CT.ColorTableError) as exc:
            self.message.emit(f"Couldn't import {os.path.basename(path)}: {exc}")
            return False
        self.imported.emit(table, os.path.splitext(os.path.basename(path))[0])
        return True
