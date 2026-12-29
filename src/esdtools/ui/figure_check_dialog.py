"""
figure_check_dialog.py

"Before saving": every check as a list (✓ passed, ! to look at, i a note:
render/figure_check.checklist), then what was found, one card each, with
its fix as a button. From Save figure: Go back (red) or Save anyway (Save once
everything with a fix is fixed). From Export ▾ › Check the figure…: Close.

    dialog = FigureCheckDialog(findings, width_in, apply_fix, saving=True)
    if dialog.exec(): ...save, at dialog.width_in

FigureCheckPanel: the same, as Save figure's right column, run again (after
a pause) whenever the width, the journal, the text size or the format change.

`apply_fix(finding)` makes the change (a layer's colormap or colorbar label,
the legend's place) and returns whether it could; a width fix is the
dialog's own (dialog.width_in).
"""
from __future__ import annotations

from typing import Callable, List, Optional, Sequence

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QDialog, QFrame, QHBoxLayout, QLabel, QScrollArea,
                               QVBoxLayout, QWidget)


class _CheckParts:
    """The checklist and a finding's card (the window's and the panel's)."""

    MARKS = {"ok": "\u2713", "warning": "!", "note": "i"}

    def _checklist(self, fc, T, C) -> QWidget:
        box = QWidget()
        grid = QVBoxLayout(box)
        grid.setContentsMargins(0, 0, 0, 4)
        grid.setSpacing(2)
        self.check_rows = []
        for words, outcome in fc.checklist(self.findings):
            color = {"ok": T.SUCCESS, "warning": T.WARNING}.get(outcome, T.MUTED)
            row = QHBoxLayout()
            row.setSpacing(8)
            mark = QLabel(self.MARKS.get(outcome, "\u2713"))
            mark.setFixedWidth(14)
            mark.setAlignment(Qt.AlignCenter)
            mark.setStyleSheet(f"color: {color}; font-weight: 700;")
            row.addWidget(mark, 0, Qt.AlignTop)
            text = C.label(words, T.LABEL_SMALL, wrap=True)
            row.addWidget(text, 1)
            grid.addLayout(row)
            self.check_rows.append((words, outcome))
        return box

    def _card(self, f, T, C) -> QWidget:
        card = QFrame()
        card.setObjectName("CheckCard")
        color = T.WARNING if f.severity == "warning" else T.MUTED
        card.setStyleSheet(f"QFrame#CheckCard {{ border: 1px solid {T.BORDER}; "
                           f"border-left: 4px solid {color}; border-radius: 6px; }}")
        box = QVBoxLayout(card)
        box.setContentsMargins(12, 8, 12, 10)
        box.setSpacing(4)
        text = QLabel(f.text)
        text.setWordWrap(True)
        text.setStyleSheet(T.LABEL)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)
        box.addWidget(text)
        for more in getattr(f, "details", []) or []:
            box.addWidget(C.label(more, T.LABEL_SMALL, wrap=True))
        if f.fix and f.fix[0] != "none" and f.fix_label:
            row = QHBoxLayout()
            row.setSpacing(8)
            btn = C.ghost_button(f.fix_label, lambda _=False, f=f: self._fix(f),
                                 "Make this change to the figure")
            row.addWidget(btn)
            row.addStretch(1)              # (the button is as wide as its words)
            box.addLayout(row)
            self._buttons[id(f)] = btn
        return card


class FigureCheckPanel(_CheckParts, QWidget):
    """Save figure's right column: the figure looked over as it will print,
    run again a moment after the choices change (the check draws the figure,
    so not at every step of a slider).

    `run(width_in, true_size)` -> findings; `apply_fix(finding)` -> made;
    `set_width(inches)`: a width fix's own (the dialog's Width);
    `set_true_size()`: text too small, the other way out (Text › True size:
    the width kept, a journal's say, and the text at its point size)."""

    DELAY_MS = 450

    def __init__(self, run, apply_fix=None, set_width=None, set_true_size=None, parent=None):
        super().__init__(parent)
        from esdtools.ui import studio as studio_ui
        S = studio_ui.studio()
        self.C, self.T = C, T = S.C, S.T
        self.run, self.apply_fix, self.set_width = run, apply_fix, set_width
        self.set_true_size = set_true_size
        self.findings: List = []
        self.check_rows: List = []
        self._buttons = {}
        self._args = (10.0, False)
        col = QVBoxLayout(self)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(6)
        col.addWidget(C.label("BEFORE YOU SAVE", T.SECTION))
        self.heading = C.label("Checking…", T.LABEL_STRONG, wrap=True)
        col.addWidget(self.heading)
        self.where = C.label("", T.LABEL_SMALL, wrap=True)
        col.addWidget(self.where)
        inner = QWidget()
        self.rows = QVBoxLayout(inner)
        self.rows.setContentsMargins(0, 0, 4, 0)
        self.rows.setSpacing(8)
        self.rows.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        col.addWidget(scroll, 1)
        col.addWidget(C.label("Turn this check off in Settings › Plot page (Check before "
                              "saving).", T.LABEL_SMALL, wrap=True))
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.check_now)

    def schedule(self, width_in: float, true_size: bool = False) -> None:
        """Look again at this width, once the choices stop changing."""
        self._args = (float(width_in), bool(true_size))
        self.heading.setText("Checking…")
        self._timer.start(self.DELAY_MS)

    def check_now(self) -> None:
        from PySide6.QtWidgets import QApplication
        self._timer.stop()
        self.heading.setText("Checking…")
        QApplication.processEvents()
        try:
            found = list(self.run(*self._args) or [])
        except Exception:                      # noqa: BLE001 - never stops saving
            found = []
        self.show_findings(found)

    def show_findings(self, findings) -> None:
        from esdtools.render import figure_check as fc
        T, C = self.T, self.C
        self.findings = list(findings)
        self._buttons = {}
        while self.rows.count():
            item = self.rows.takeAt(0)
            if item.widget() is not None:
                item.widget().deleteLater()
        self.heading.setText(fc.summary(self.findings))
        w = self._args[0]
        self.where.setText(f"As it will print, {w:.1f} in wide ({w * 2.54:.1f} cm)"
                           + (", at its true size." if self._args[1] else "."))
        self.rows.addWidget(self._checklist(fc, T, C))
        for f in self.findings:
            card = self._card(f, T, C)
            if f.key == "small_text" and not self._args[1] and callable(self.set_true_size):
                row = QHBoxLayout()
                btn = C.ghost_button("Use True size", lambda _=False: self.set_true_size(),
                                     "Keep this width and draw the figure at it: text "
                                     "prints at its point size, the map takes the room left")
                row.addWidget(btn)
                row.addStretch(1)
                card.layout().addLayout(row)
                self._buttons["true_size"] = btn
            self.rows.addWidget(card)
        self.rows.addStretch(1)

    def warnings(self) -> List:
        return [f for f in self.findings if f.severity == "warning"]

    def _fix(self, f) -> None:
        if f.fix[0] == "width":
            if callable(self.set_width):
                self.set_width(float(f.fix[1]))    # (the dialog checks again)
            return
        ok = bool(self.apply_fix(f)) if self.apply_fix is not None else False
        btn = self._buttons.get(id(f))
        if ok and btn is not None:
            btn.setText("\u2713  Done")
            btn.setEnabled(False)
        if ok:
            self.schedule(*self._args)


class FigureCheckDialog(_CheckParts, QDialog):
    def __init__(self, findings: Sequence, width_in: float,
                 apply_fix: Optional[Callable] = None, saving: bool = True, parent=None):
        super().__init__(parent)
        from esdtools.render import figure_check as fc
        from esdtools.ui import studio as studio_ui
        S = studio_ui.studio()
        self.C, self.T = C, T = S.C, S.T
        self.findings: List = list(findings)
        self.width_in = float(width_in)
        self.apply_fix = apply_fix
        self.saving = bool(saving)
        self.fixed: List = []
        self._buttons = {}
        self.setWindowTitle("Before saving" if saving else "Figure check")
        self.setModal(True)
        self.setStyleSheet(T.APP)
        self.resize(560, min(400 + 110 * max(1, len(self.findings)), 760))
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 18, 14)
        col.setSpacing(8)
        self.heading = C.label(fc.summary(self.findings), T.LABEL_STRONG, wrap=True)
        col.addWidget(self.heading)
        self.where = C.label("", T.LABEL_SMALL, wrap=True)
        col.addWidget(self.where)
        self._say_width()

        inner = QWidget()
        rows = QVBoxLayout(inner)
        rows.setContentsMargins(0, 0, 0, 0)
        rows.setSpacing(8)
        rows.addWidget(self._checklist(fc, T, C))
        if not self.findings:
            rows.addWidget(C.label("Nothing to fix: the text is big enough to read, the "
                                   "colors are easy to tell apart and nothing covers "
                                   "the data.", T.LABEL, wrap=True))
        for f in self.findings:
            rows.addWidget(self._card(f, T, C))
        rows.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setWidget(inner)
        col.addWidget(scroll, 1)

        col.addWidget(C.label("Turn this check off in Settings › Plot page (Check before saving).",
                              T.LABEL_SMALL, wrap=True))
        bottom = QHBoxLayout()
        bottom.setSpacing(8)
        bottom.addStretch(1)
        if self.saving:
            self.back_btn = C.danger_button("Go back", self.reject,
                                            "Don't save yet: change the figure first")
            bottom.addWidget(self.back_btn)
            self.save_btn = C.primary_button("Save anyway", self.accept,
                                             "Save the figure as it is now")
            bottom.addWidget(self.save_btn)
        else:
            self.back_btn = C.danger_button("Close", self.reject, "Close this window")
            bottom.addWidget(self.back_btn)
            self.save_btn = None
        col.addLayout(bottom)
        self._update_save()

    def _fix(self, f) -> None:
        if f.fix[0] == "width":
            self.width_in = float(f.fix[1])
            ok = True
            if self.apply_fix is not None:          # (remembered for Save figure)
                self.apply_fix(f)
        else:
            ok = bool(self.apply_fix(f)) if self.apply_fix is not None else False
        btn = self._buttons.get(id(f))
        if ok:
            self.fixed.append(f)
            if btn is not None:
                btn.setText("✓  Done")
                btn.setEnabled(False)
        self._say_width()
        self._update_save()

    # -- words ----------------------------------------------------------------------
    def _say_width(self) -> None:
        self.where.setText(f"As it will print, {self.width_in:.1f} in wide "
                           f"({self.width_in * 2.54:.1f} cm).")

    def left(self) -> List:
        """The findings with a fix not made yet."""
        return [f for f in self.findings if f.fix and f.fix[0] != "none" and f not in self.fixed]

    def _update_save(self) -> None:
        if self.save_btn is None:
            return
        done = not self.left()
        self.save_btn.setText(self.C.button_text("Save") if done else
                              self.C.button_text("Save anyway"))
