"""
exercise_window.py

The Exercise window: an exercise's instructions (core/exercise.py), read-only,
in a window of its own beside the work, so a student can read a task, go back
to the work, and come back to it. Opened from the sidebar's Exercise button.

    [title]                                   (hints used: 1 of 3)
    intro
    ┌ 1. Open the data ─────────────────────┐
    │ text                                  │
    │ Hint 1: ...                           │
    │ [My notes]          [Show a hint (2)] │   (notes: a box under the task)
    └───────────────────────────────────────┘   (Done: ticked by the student)
    ...
    ┌ My notes ─────────────────────────────┐   (for the whole exercise)
    [Open another] [Start plot]      [Show solution] [Submit] [Close]

Submit saves the plot (the window's usual Save plot), with the exercise and
the hints used kept in it; the solution can be looked at after that.

The student's progress (hints shown, steps ticked, notes) is also kept on
this computer, by the exercise's ident (core/exercise.Exercise.ident), and
taken in whenever the exercise is shown: closing Plot Studio and opening the
exercise again doesn't give the hints back (`store`). In teacher mode
(core/exercise.teacher_mode) nothing is kept, and Start over begins afresh.
"""
from __future__ import annotations

import html
import json
from typing import Any, List, Optional

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QScrollArea, QVBoxLayout,
    QWidget,
)

from esdtools.core import exercise as EX
from esdtools.ui import theme as T
from esdtools.ui.widgets import Card, GhostButton, Switch, make_dark


#: Where the progress is kept on this computer (as load_common.SETTINGS).
from esdtools import SETTINGS_ID as SETTINGS  # noqa: E402
#: How tall a notes box is.
NOTES_H = 84


class ProgressStore:
    """A student's progress on this computer, by exercise (QSettings)."""

    def _key(self, ex: EX.Exercise) -> str:
        return f"exercise_progress/{ex.ident()}"

    def get(self, ex: EX.Exercise) -> Optional[EX.Progress]:
        """What this computer kept of `ex` (None: nothing yet)."""
        try:
            text = QSettings(*SETTINGS).value(self._key(ex), "")
            return EX.progress_from(json.loads(text)) if text else None
        except (TypeError, ValueError):
            return None

    def put(self, ex: EX.Exercise, progress: EX.Progress) -> None:
        QSettings(*SETTINGS).setValue(self._key(ex), json.dumps(progress.to_dict()))


#: The store the window uses (tests put an in-memory one in its place).
store = ProgressStore()


class ExerciseWindow(QDialog):
    """Shows `ex` and the student's `progress` (see the module)."""

    #: Submit… clicked (the main window saves the plot with the exercise).
    submitRequested = Signal()
    #: Show solution clicked (the main window opens the solution plot).
    solutionRequested = Signal()
    #: Start plot clicked.
    startRequested = Signal()
    #: Open another… clicked.
    openRequested = Signal()
    #: A hint was shown, a step ticked, a note written (the plot's saved state
    #: changes).
    progressChanged = Signal()

    def __init__(self, ex: EX.Exercise, progress: Optional[EX.Progress] = None, parent=None):
        super().__init__(parent)
        self.setModal(False)
        self.setMinimumSize(520, 560)
        self.resize(600, 720)
        self.ex = ex
        self.progress = progress or EX.Progress()
        self._hint_labels: List[QLabel] = []
        self._hint_buttons: List[Any] = []
        self._done_boxes: List[Switch] = []
        self._task_titles: List[QLabel] = []
        self._note_boxes: List[QPlainTextEdit] = []
        self.notes_box: Optional[QPlainTextEdit] = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(10)
        head = QHBoxLayout()
        self.title_label = QLabel()
        self.title_label.setWordWrap(True)
        self.title_label.setStyleSheet(f"font-size: {T.FS_TITLE}px; font-weight: 700;")
        head.addWidget(self.title_label, 1)
        self.hints_note = QLabel()
        self.hints_note.setObjectName("Muted")
        head.addWidget(self.hints_note, 0, Qt.AlignTop)
        outer.addLayout(head)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        self.col = QVBoxLayout(body)
        self.col.setContentsMargins(0, 0, 6, 0)
        self.col.setSpacing(10)
        scroll.setWidget(body)
        outer.addWidget(scroll, 1)
        foot = QHBoxLayout()
        foot.setSpacing(8)
        self.open_btn = GhostButton("Open another", "folder")
        self.open_btn.setToolTip("Open another exercise file")
        self.open_btn.clicked.connect(lambda: self.openRequested.emit())
        foot.addWidget(self.open_btn)
        self.start_btn = GhostButton("Starting plot", "chart")
        self.start_btn.setToolTip("Open the plot this exercise starts from (the plot on "
                                  "screen is replaced)")
        self.start_btn.clicked.connect(lambda: self.startRequested.emit())
        foot.addWidget(self.start_btn)
        foot.addStretch(1)
        self.restart_btn = GhostButton("Start over")
        self.restart_btn.setToolTip("Teacher mode: hide the hints again and clear the "
                                    "ticks and notes, to try the exercise afresh")
        self.restart_btn.clicked.connect(self.start_over)
        self.restart_btn.setVisible(EX.teacher_mode())
        foot.addWidget(self.restart_btn)
        self.solution_btn = GhostButton("Show solution", "check")
        self.solution_btn.clicked.connect(lambda: self.solutionRequested.emit())
        foot.addWidget(self.solution_btn)
        self.submit_btn = GhostButton("Submit", "export")
        self.submit_btn.setToolTip("Save your plot, with this exercise and the hints you "
                                   "used, to hand in")
        make_dark(self.submit_btn, "export")
        self.submit_btn.clicked.connect(lambda: self.submitRequested.emit())
        foot.addWidget(self.submit_btn)
        close = GhostButton("Close")
        close.setToolTip("Close the instructions (the Exercise button opens them again)")
        close.clicked.connect(self.close)
        foot.addWidget(close)
        outer.addLayout(foot)
        self.show_exercise(ex, self.progress)

    # -- showing ------------------------------------------------------------------
    def show_exercise(self, ex: EX.Exercise, progress: Optional[EX.Progress] = None):
        """Show `ex` (anew), with `progress` (the hints already shown), and
        what this computer kept of it (`store`)."""
        self.ex = ex
        self.progress = progress or EX.Progress()
        kept = None if EX.teacher_mode() else store.get(ex)
        if kept is not None:
            self.progress.merge(kept, newer=True)
        self._building = True
        self.setWindowTitle(f"Exercise · {ex.title}"
                            + ("  (teacher mode: no limits)" if EX.teacher_mode() else ""))
        self.title_label.setText(html.escape(ex.title))
        while self.col.count():
            item = self.col.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._hint_labels, self._hint_buttons = [], []
        self._done_boxes, self._task_titles, self._note_boxes = [], [], []
        if ex.intro:
            intro = QLabel(ex.intro)
            intro.setWordWrap(True)
            intro.setTextFormat(Qt.RichText)
            intro.setTextInteractionFlags(Qt.TextSelectableByMouse)
            self.col.addWidget(intro)
        for i, task in enumerate(ex.tasks):
            self.col.addWidget(self._task_card(i, task))
        self.col.addWidget(self._notes_card())
        self.col.addStretch(1)
        self._building = False
        self._refresh()
        self._keep()

    def _notes_box(self, key: int, tip: str) -> QPlainTextEdit:
        box = QPlainTextEdit()
        box.setPlaceholderText(tip)
        box.setFixedHeight(NOTES_H)
        box.setPlainText(self.progress.notes.get(key, ""))
        box.textChanged.connect(lambda k=key, b=box: self._note_changed(k, b))
        return box

    def _notes_card(self) -> QWidget:
        """My notes: the student's own, for the whole exercise."""
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        title = QLabel("My notes")
        title.setStyleSheet("font-weight: 700;")
        lay.addWidget(title)
        self.notes_box = self._notes_box(-1, "Anything you want to remember about this "
                                             "exercise. Kept with your plot.")
        lay.addWidget(self.notes_box)
        return card

    def _task_card(self, i: int, task: EX.Task) -> QWidget:
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 12, 14, 12)
        lay.setSpacing(6)
        top = QHBoxLayout()
        title = QLabel()
        title.setWordWrap(True)
        title.setTextFormat(Qt.RichText)
        top.addWidget(title, 1)
        self._task_titles.append(title)
        # Done: a switch (easier to see than a tick box), its word beside it.
        tip = "Switch on when you have finished this step (for yourself: it isn't checked)"
        word = QLabel("Done")
        word.setObjectName("Muted")
        word.setToolTip(tip)
        top.addWidget(word, 0, Qt.AlignTop)
        done = Switch(i in self.progress.done, tip)
        done.toggled.connect(lambda on, k=i: self.set_done(k, on))
        top.addWidget(done, 0, Qt.AlignTop)
        self._done_boxes.append(done)
        lay.addLayout(top)
        text = QLabel(task.text)
        text.setWordWrap(True)
        text.setTextFormat(Qt.RichText)
        text.setTextInteractionFlags(Qt.TextSelectableByMouse)   # (read, copy: not edit)
        lay.addWidget(text)
        hints = QLabel("")
        hints.setWordWrap(True)
        hints.setTextFormat(Qt.RichText)
        hints.setVisible(False)
        lay.addWidget(hints)
        self._hint_labels.append(hints)
        notes = self._notes_box(i, "Your notes on this step")
        notes.setVisible(bool(self.progress.notes.get(i)))
        lay.addWidget(notes)
        self._note_boxes.append(notes)
        row = QHBoxLayout()
        notes_btn = GhostButton("My notes")
        notes_btn.setToolTip("Write notes on this step (kept with your plot)")
        notes_btn.clicked.connect(lambda _c=False, b=notes: self._toggle_notes(b))
        row.addWidget(notes_btn)
        row.addStretch(1)
        btn = GhostButton("Show a hint")
        btn.clicked.connect(lambda _c=False, k=i: self.show_hint(k))
        btn.setVisible(bool(task.hints))
        row.addWidget(btn)
        self._hint_buttons.append(btn)
        lay.addLayout(row)
        return card

    def show_hint(self, task: int) -> Optional[str]:
        """The next hint of `task`, counted (None: none left to show)."""
        hint = self.progress.show_hint(self.ex, task)
        if hint is not None:
            self._changed()
        self._refresh()
        return hint

    def set_done(self, task: int, on: bool) -> None:
        """Step `task` ticked (or not) as done, by the student."""
        done = set(self.progress.done)
        (done.add if on else done.discard)(task)
        if sorted(done) != self.progress.done:
            self.progress.done = sorted(done)
            self._changed()
        box = self._done_boxes[task] if 0 <= task < len(self._done_boxes) else None
        if box is not None and box.isChecked() != on:
            box.setChecked(on)
        self._refresh()

    def start_over(self) -> None:
        """Teacher mode: the exercise afresh (hints hidden, nothing ticked)."""
        self.show_exercise(self.ex, EX.Progress())
        self.progressChanged.emit()

    def _toggle_notes(self, box: QPlainTextEdit) -> None:
        box.setVisible(not box.isVisible())
        if box.isVisible():
            box.setFocus()

    def _note_changed(self, key: int, box: QPlainTextEdit) -> None:
        if getattr(self, "_building", False):
            return
        text = box.toPlainText()
        if text.strip():
            self.progress.notes[key] = text
        else:
            self.progress.notes.pop(key, None)
        self._changed()

    def _changed(self) -> None:
        self._keep()
        self.progressChanged.emit()

    def _keep(self) -> None:
        """The progress kept on this computer too (see the module); not in
        teacher mode."""
        if EX.teacher_mode():
            return
        try:
            store.put(self.ex, self.progress)
        except Exception:                      # noqa: BLE001 - a nicety: never in the way
            pass

    def _refresh(self):
        ex, pr = self.ex, self.progress
        if getattr(self, "_building", False):
            return
        total = sum(len(t.hints) for t in ex.tasks)
        left = pr.left(ex)
        parts = []
        if ex.tasks:
            parts.append(f"Done: {len([d for d in pr.done if 0 <= d < len(ex.tasks)])} "
                         f"of {len(ex.tasks)}")
        if total:
            parts.append(f"Hints used: {pr.used()}"
                         + (f" of {ex.max_hints}" if ex.max_hints is not None else ""))
        if EX.teacher_mode():
            parts.append("Teacher mode")
        self.hints_note.setText("  ·  ".join(parts))
        self.hints_note.setVisible(bool(parts))
        for i, task in enumerate(ex.tasks):
            finished = i in pr.done
            mark = f"<span style='color:{T.SUCCESS}'>✓</span>  " if finished else ""
            self._task_titles[i].setText(f"<b>{mark}{i + 1}.  {html.escape(task.title)}</b>")
            n = pr.hints_shown.get(i, 0)
            label = self._hint_labels[i]
            shown = task.hints[:n]
            label.setText("<br>".join(f"<b>Hint {k + 1}:</b> {h}" for k, h in enumerate(shown)))
            label.setVisible(bool(shown))
            btn = self._hint_buttons[i]
            more = len(task.hints) - n
            btn.setEnabled(pr.can_hint(ex, i))
            if more <= 0:
                btn.setText("No more hints")
            elif left == 0:
                btn.setText("No hints left")
            else:
                btn.setText(f"Show a hint ({more} more)")
        self.start_btn.setVisible(bool(ex.start_plot))
        has_solution = bool(ex.solution_plot)
        self.solution_btn.setVisible(has_solution)
        open_ = pr.submitted or EX.teacher_mode()
        self.solution_btn.setEnabled(open_)
        self.solution_btn.setToolTip("The solution's plot (the plot on screen is replaced; "
                                     "yours is saved)" if open_ else
                                     "Submit your work first")
        self.submit_btn.setText("Submit again" if pr.submitted else "Submit")


def exercise_state(ex: Optional[EX.Exercise], progress: Optional[EX.Progress]) -> Optional[dict]:
    """What a saved plot keeps of the exercise (None without one)."""
    if ex is None:
        return None
    return (progress or EX.Progress()).to_dict(ex)
