"""
exercise_editor.py

The instructor's side of exercises (core/exercise.py, core/grading.py):

* ExerciseChooser: what the sidebar's Exercise button offers when no
  exercise is open (or Open another): open one (students), and, for
  instructors, write or change one, or check submissions.

* ExerciseEditor: write an exercise in the app.

      Title [...........................]        Hints allowed [Any]
      Introduction [.............................................]
      ┌ Steps ────────┐  ┌ Step 2 ─────────────────────────────────┐
      │ 1. Open data  │  │ Title [...]                             │
      │ 2. Winter mean│  │ What to do [...]                        │
      │               │  │ Hints, one per line [...]               │
      │ [Add] [Remove]│  │ Checked when grading                    │
      │ [Up]  [Down]  │  │  [x] Layer 1: variable  (sst)           │
      └───────────────┘  └─────────────────────────────────────────┘
      Solution  sst_solution.pstudio   [Use the plot on screen] [Choose]
      Starting plot  none                            [Choose] [None]
      [Cancel]                                         [Save exercise]

  "Use the plot on screen" saves the plot as the solution, beside the
  exercise; the checks are picked from the solution's facts.

* CheckDialog: one or more submitted plots checked against the solution,
  task by task (grading.report_html), with a summary table for several.

Plots are named relative to the exercise file, so the folder can be moved.
"""
from __future__ import annotations

import copy
import json
import os
from typing import Callable, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox,
    QTextBrowser, QVBoxLayout, QWidget,
)

from esdtools.core import exercise as EX
from esdtools.core import grading as G
from esdtools.ui import theme as T
from esdtools.ui.widgets import GhostButton

PLOT_FILTER = "Plot Studio plots (*.pstudio);;All files (*)"


def _button(text: str, kind: str = "Ghost", tip: str = "") -> QPushButton:
    btn = QPushButton(text)
    btn.setObjectName(kind)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setAutoDefault(False)
    if tip:
        btn.setToolTip(tip)
    return btn


def read_plot(path: str) -> Optional[dict]:
    """A saved plot as its JSON document (None: not readable)."""
    try:
        with open(path, encoding="utf-8") as fh:
            doc = json.load(fh)
        return doc if isinstance(doc, dict) else None
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------------------
# The chooser
# ---------------------------------------------------------------------------
class ExerciseChooser(QDialog):
    """Open an exercise; for instructors: write, change, check (see the module).
    `choice` is "open", "write", "edit" or "check" once one is clicked."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Exercise")
        self.setMinimumWidth(420)
        self.choice = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(20, 18, 20, 16)
        lay.setSpacing(10)
        self.buttons: Dict[str, QPushButton] = {}

        def add(key, text, tip, kind="Ghost"):
            btn = _button(text, kind, tip)
            btn.setMinimumHeight(T.CTRL_H + 6)
            btn.clicked.connect(lambda _c=False, k=key: self._choose(k))
            lay.addWidget(btn)
            self.buttons[key] = btn

        add("open", "Open an exercise", "Open an exercise file and follow its steps",
            "Primary")
        note = QLabel("For instructors")
        note.setObjectName("Muted")
        lay.addSpacing(6)
        lay.addWidget(note)
        add("write", "Write an exercise", "Write a new exercise: steps, hints, the solution")
        add("edit", "Change an exercise", "Open an exercise file to change it")
        add("check", "Check submissions", "Compare students' plots with an exercise's "
                                          "solution, step by step")
        foot = QHBoxLayout()
        foot.addStretch(1)
        close = _button("Cancel")
        close.clicked.connect(self.reject)
        foot.addWidget(close)
        lay.addLayout(foot)

    def _choose(self, key: str) -> None:
        self.choice = key
        self.accept()


# ---------------------------------------------------------------------------
# The editor
# ---------------------------------------------------------------------------
class ExerciseEditor(QDialog):
    """Write or change an exercise (see the module).

    `plot_doc(path)` is the plot on screen as a document to save at `path`
    (None: there is no plot), for "Use the plot on screen"."""

    def __init__(self, ex: Optional[EX.Exercise] = None,
                 plot_doc: Optional[Callable[[str], Optional[dict]]] = None, parent=None):
        super().__init__(parent)
        self.setMinimumSize(760, 620)
        self.resize(860, 700)
        self.ex = copy.deepcopy(ex) if ex is not None else EX.Exercise(
            title="", tasks=[EX.Task(title="Step 1")])
        self.plot_doc = plot_doc
        self._row = -1
        self._solution_facts: Dict[str, G.Fact] = {}
        self._check_boxes: Dict[str, QCheckBox] = {}
        self.setWindowTitle("Write an exercise" if not self.ex.path else
                            f"Change an exercise · {os.path.basename(self.ex.path)}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(18, 16, 18, 14)
        outer.setSpacing(8)

        top = QGridLayout()
        top.setHorizontalSpacing(10)
        top.addWidget(QLabel("Title"), 0, 0)
        self.title_edit = QLineEdit(self.ex.title)
        self.title_edit.setPlaceholderText("What the exercise is about")
        top.addWidget(self.title_edit, 0, 1)
        top.addWidget(QLabel("Hints allowed"), 0, 2)
        self.max_hints = QSpinBox()
        self.max_hints.setRange(-1, 99)
        self.max_hints.setSpecialValueText("Any")
        self.max_hints.setToolTip("How many hints a student may see over the whole "
                                  "exercise (Any: all of them)")
        self.max_hints.setValue(-1 if self.ex.max_hints is None else self.ex.max_hints)
        top.addWidget(self.max_hints, 0, 3)
        top.addWidget(QLabel("Introduction"), 1, 0, Qt.AlignTop)
        self.intro_edit = QPlainTextEdit()
        self.intro_edit.setPlainText(self.ex.intro)
        self.intro_edit.setPlaceholderText("What the exercise is about, shown above the "
                                           "steps (simple HTML: <b>, <i>, <br>)")
        self.intro_edit.setFixedHeight(64)
        top.addWidget(self.intro_edit, 1, 1, 1, 3)
        top.setColumnStretch(1, 1)
        outer.addLayout(top)

        mid = QHBoxLayout()
        mid.setSpacing(12)
        left = QVBoxLayout()
        left.addWidget(QLabel("<b>Steps</b>"))
        self.task_list = QListWidget()
        self.task_list.setFixedWidth(220)
        self.task_list.currentRowChanged.connect(self._show_task)
        left.addWidget(self.task_list, 1)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.add_btn = _button("Add", tip="Add a step after this one")
        self.add_btn.clicked.connect(self.add_task)
        self.remove_btn = _button("Remove", "Danger", "Remove this step")
        self.remove_btn.clicked.connect(self.remove_task)
        self.up_btn = _button("Up", tip="Move this step up")
        self.up_btn.clicked.connect(lambda: self.move_task(-1))
        self.down_btn = _button("Down", tip="Move this step down")
        self.down_btn.clicked.connect(lambda: self.move_task(1))
        grid.addWidget(self.add_btn, 0, 0)
        grid.addWidget(self.remove_btn, 0, 1)
        grid.addWidget(self.up_btn, 1, 0)
        grid.addWidget(self.down_btn, 1, 1)
        left.addLayout(grid)
        mid.addLayout(left)

        right = QVBoxLayout()
        right.setSpacing(6)
        self.task_heading = QLabel()
        self.task_heading.setStyleSheet("font-weight: 700;")
        right.addWidget(self.task_heading)
        form = QGridLayout()
        form.setHorizontalSpacing(10)
        form.setVerticalSpacing(6)
        form.addWidget(QLabel("Title"), 0, 0)
        self.task_title = QLineEdit()
        self.task_title.textEdited.connect(self._title_edited)
        form.addWidget(self.task_title, 0, 1)
        form.addWidget(QLabel("What to do"), 1, 0, Qt.AlignTop)
        self.task_text = QPlainTextEdit()
        self.task_text.setPlaceholderText("The step, as students read it (simple HTML: <b>, "
                                          "<i>, <br>, <ul><li>)")
        self.task_text.setFixedHeight(96)
        form.addWidget(self.task_text, 1, 1)
        form.addWidget(QLabel("Hints"), 2, 0, Qt.AlignTop)
        self.task_hints = QPlainTextEdit()
        self.task_hints.setPlaceholderText("One hint per line, the gentlest first")
        self.task_hints.setFixedHeight(76)
        form.addWidget(self.task_hints, 2, 1)
        form.setColumnStretch(1, 1)
        right.addLayout(form)
        checks_head = QLabel("<b>Checked when grading</b>")
        right.addWidget(checks_head)
        self.checks_note = QLabel()
        self.checks_note.setObjectName("Muted")
        self.checks_note.setWordWrap(True)
        right.addWidget(self.checks_note)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.checks_body = QWidget()
        self.checks_col = QVBoxLayout(self.checks_body)
        self.checks_col.setContentsMargins(4, 4, 4, 4)
        self.checks_col.setSpacing(2)
        scroll.setWidget(self.checks_body)
        right.addWidget(scroll, 1)
        mid.addLayout(right, 1)
        outer.addLayout(mid, 1)

        plots = QGridLayout()
        plots.setHorizontalSpacing(8)
        plots.addWidget(QLabel("Solution"), 0, 0)
        self.solution_label = QLabel()
        self.solution_label.setObjectName("Muted")
        plots.addWidget(self.solution_label, 0, 1)
        self.use_plot_btn = _button("Use the plot on screen",
                                    tip="Save the plot on screen as this exercise's "
                                        "solution, beside the exercise")
        self.use_plot_btn.clicked.connect(self.use_current_plot)
        self.use_plot_btn.setEnabled(plot_doc is not None)
        plots.addWidget(self.use_plot_btn, 0, 2)
        self.solution_btn = _button("Choose", tip="Choose a saved plot as the solution")
        self.solution_btn.clicked.connect(lambda: self.choose_plot("solution"))
        plots.addWidget(self.solution_btn, 0, 3)
        plots.addWidget(QLabel("Starting plot"), 1, 0)
        self.start_label = QLabel()
        self.start_label.setObjectName("Muted")
        plots.addWidget(self.start_label, 1, 1)
        self.start_btn = _button("Choose", tip="A plot students start from (optional)")
        self.start_btn.clicked.connect(lambda: self.choose_plot("start"))
        plots.addWidget(self.start_btn, 1, 2)
        self.no_start_btn = _button("None", tip="No starting plot")
        self.no_start_btn.clicked.connect(lambda: self.set_plot("start", ""))
        plots.addWidget(self.no_start_btn, 1, 3)
        plots.setColumnStretch(1, 1)
        outer.addLayout(plots)

        foot = QHBoxLayout()
        cancel = _button("Cancel", "Danger")
        cancel.clicked.connect(self.reject)
        foot.addWidget(cancel)
        foot.addStretch(1)
        self.save_btn = _button("Save exercise", "Primary")
        self.save_btn.setDefault(True)
        self.save_btn.clicked.connect(self.save)
        foot.addWidget(self.save_btn)
        outer.addLayout(foot)

        self._load_solution()
        self._fill_list(0)
        self._show_plots()

    # -- steps ---------------------------------------------------------------------
    def _fill_list(self, row: int) -> None:
        self._row = -1                         # (nothing to keep while refilling)
        self.task_list.blockSignals(True)
        self.task_list.clear()
        for i, t in enumerate(self.ex.tasks):
            self.task_list.addItem(f"{i + 1}. {t.title}")
        self.task_list.blockSignals(False)
        row = max(0, min(row, len(self.ex.tasks) - 1))
        self.task_list.setCurrentRow(-1)
        self.task_list.setCurrentRow(row)
        if row == 0 and self._row != 0 and self.ex.tasks:
            self._show_task(0)
        self.remove_btn.setEnabled(len(self.ex.tasks) > 1)

    def _keep_task(self) -> None:
        """The step on show, as edited, back into the exercise."""
        i = self._row
        if not 0 <= i < len(self.ex.tasks):
            return
        t = self.ex.tasks[i]
        t.title = self.task_title.text().strip() or f"Step {i + 1}"
        t.text = self.task_text.toPlainText().strip()
        t.hints = [h.strip() for h in self.task_hints.toPlainText().splitlines() if h.strip()]
        kept = [k for k in t.checks if k not in self._check_boxes]   # (not in the solution)
        t.checks = kept + [k for k, box in self._check_boxes.items() if box.isChecked()]

    def _show_task(self, row: int) -> None:
        if row == self._row:
            return
        self._keep_task()
        self._row = row
        if not 0 <= row < len(self.ex.tasks):
            return
        t = self.ex.tasks[row]
        self.task_heading.setText(f"Step {row + 1}")
        self.task_title.setText(t.title)
        self.task_text.setPlainText(t.text)
        self.task_hints.setPlainText("\n".join(t.hints))
        self._fill_checks(t)
        self.up_btn.setEnabled(row > 0)
        self.down_btn.setEnabled(row < len(self.ex.tasks) - 1)

    def _title_edited(self, text: str) -> None:
        item = self.task_list.item(self._row)
        if item is not None:
            item.setText(f"{self._row + 1}. {text}")

    def add_task(self) -> None:
        self._keep_task()
        at = self._row + 1 if self._row >= 0 else len(self.ex.tasks)
        self.ex.tasks.insert(at, EX.Task(title=f"Step {at + 1}"))
        self._fill_list(at)

    def remove_task(self) -> None:
        if len(self.ex.tasks) <= 1 or not 0 <= self._row < len(self.ex.tasks):
            return
        at = self._row
        self._row = -1                         # (the step shown is going: don't keep it)
        del self.ex.tasks[at]
        self._fill_list(at)

    def move_task(self, step: int) -> None:
        self._keep_task()
        i, j = self._row, self._row + step
        if not (0 <= i < len(self.ex.tasks) and 0 <= j < len(self.ex.tasks)):
            return
        self.ex.tasks[i], self.ex.tasks[j] = self.ex.tasks[j], self.ex.tasks[i]
        self._fill_list(j)

    # -- checks --------------------------------------------------------------------
    def _load_solution(self) -> None:
        doc = read_plot(self.ex.resolve(self.ex.solution_plot)) if self.ex.solution_plot else None
        self._solution_facts = G.facts(doc) if doc else {}

    def _fill_checks(self, task: EX.Task) -> None:
        while self.checks_col.count():
            item = self.checks_col.takeAt(0)
            w = item.widget() if item is not None else None
            if w is not None:
                w.setParent(None)
                w.deleteLater()
        self._check_boxes = {}
        if not self._solution_facts:
            self.checks_note.setText("Set the solution (below) to choose what grading "
                                     "checks for this step.")
            self.checks_note.setVisible(True)
            return
        self.checks_note.setText("Tick what this step asks for: grading compares it with "
                                 "the solution's.")
        for key, fact in self._solution_facts.items():
            box = QCheckBox(f"{fact.label}  ({G.show(fact.value)})")
            box.setToolTip(key)
            box.setChecked(key in task.checks)
            self.checks_col.addWidget(box)
            self._check_boxes[key] = box
        self.checks_col.addStretch(1)

    # -- the plots -----------------------------------------------------------------
    def _rel(self, path: str) -> str:
        if not path or not self.ex.path:
            return path
        try:
            return os.path.relpath(path, os.path.dirname(self.ex.path))
        except ValueError:                     # another drive (Windows)
            return path

    def _show_plots(self) -> None:
        self.solution_label.setText(self.ex.solution_plot or "none yet")
        self.start_label.setText(self.ex.start_plot or "none")
        self.no_start_btn.setEnabled(bool(self.ex.start_plot))

    def set_plot(self, which: str, path: str) -> None:
        rel = self._rel(path)
        if which == "solution":
            self._keep_task()
            self.ex.solution_plot = rel
            self._load_solution()
            row, self._row = self._row, -1
            self._show_task(row)
        else:
            self.ex.start_plot = rel
        self._show_plots()

    def choose_plot(self, which: str) -> None:
        folder = os.path.dirname(self.ex.path) if self.ex.path else ""
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose the solution" if which == "solution" else "Choose the starting plot",
            folder, PLOT_FILTER)
        if path:
            self.set_plot(which, path)

    def _ask_path(self) -> str:
        """Where the exercise is saved (asked the first time)."""
        if self.ex.path:
            return self.ex.path
        name = "".join(c if c.isalnum() or c in "-_ " else "_"
                       for c in (self.title_edit.text().strip() or "exercise"))
        path, _ = QFileDialog.getSaveFileName(self, "Save the exercise",
                                              name.replace(" ", "_") + "." + EX.EXT,
                                              EX.FILE_FILTER)
        if path and not path.lower().endswith("." + EX.EXT):
            path += "." + EX.EXT
        return path

    def use_current_plot(self) -> bool:
        """The plot on screen saved as the solution, beside the exercise (which
        is given a place first, if it has none). True when saved."""
        if self.plot_doc is None:
            return False
        ex_path = self._ask_path()
        if not ex_path:
            return False
        stem = os.path.splitext(os.path.basename(ex_path))[0]
        target = os.path.join(os.path.dirname(os.path.abspath(ex_path)),
                              f"{stem}_solution.pstudio")
        doc = self.plot_doc(target)
        if not doc:
            QMessageBox.information(self, "Use the plot on screen", "There is no plot yet.")
            return False
        from esdtools.core import plot_state
        try:
            plot_state.write(target, doc)
        except OSError as exc:
            QMessageBox.warning(self, "Use the plot on screen",
                                f"Couldn't save the solution:\n{exc}")
            return False
        self.ex.path = os.path.abspath(ex_path)
        self.set_plot("solution", target)
        return True

    # -- saving --------------------------------------------------------------------
    def collect(self) -> EX.Exercise:
        """The exercise as edited."""
        self._keep_task()
        self.ex.title = self.title_edit.text().strip() or "Exercise"
        self.ex.intro = self.intro_edit.toPlainText().strip()
        n = int(self.max_hints.value())
        self.ex.max_hints = None if n < 0 else n
        return self.ex

    def save(self, path: str = "") -> bool:
        ex = self.collect()
        path = path or self._ask_path()
        if not path:
            return False
        old_dir = os.path.dirname(ex.path) if ex.path else ""
        new_dir = os.path.dirname(os.path.abspath(path))
        if old_dir and old_dir != new_dir:
            # Somewhere else: the plots named from there.
            for attr in ("solution_plot", "start_plot"):
                rel = getattr(ex, attr)
                if rel and not os.path.isabs(rel):
                    full = os.path.normpath(os.path.join(old_dir, rel))
                    try:
                        setattr(ex, attr, os.path.relpath(full, new_dir))
                    except ValueError:
                        setattr(ex, attr, full)
        try:
            EX.save(ex, path)
        except OSError as exc:
            QMessageBox.warning(self, "Save exercise", f"Couldn't save the exercise:\n{exc}")
            return False
        self.accept()
        return True


# ---------------------------------------------------------------------------
# Checking submissions
# ---------------------------------------------------------------------------
class CheckDialog(QDialog):
    """Submitted plots checked against `ex`'s solution (see the module)."""

    def __init__(self, ex: EX.Exercise, paths: List[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Check submissions · {ex.title}")
        self.setMinimumSize(640, 560)
        self.resize(760, 720)
        self.ex = ex
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 14)
        self.view = QTextBrowser()
        lay.addWidget(self.view, 1)
        foot = QHBoxLayout()
        foot.addStretch(1)
        close = GhostButton("Close")
        close.clicked.connect(self.accept)
        foot.addWidget(close)
        lay.addLayout(foot)
        self.html = self.check(paths)
        self.view.setHtml(self.html)

    def check(self, paths: List[str]) -> str:
        ex = self.ex
        solution = read_plot(ex.resolve(ex.solution_plot)) if ex.solution_plot else None
        if solution is None:
            return ("<p>This exercise has no solution plot to compare with "
                    f"({ex.solution_plot or 'none set'}). Set one in Change an exercise.</p>")
        if not any(t.checks for t in ex.tasks):
            return ("<p>None of this exercise's steps says what to check. Tick the checks "
                    "for each step in Change an exercise.</p>")
        parts, rows = [], []
        for path in paths:
            name = os.path.basename(path)
            doc = read_plot(path)
            if doc is None:
                parts.append(f"<h3>{name}</h3><p>This isn't a readable plot.</p>")
                continue
            results = G.grade(ex, doc, solution)
            pr = G.submission_progress(doc)
            parts.append(G.report_html(name, ex, results, pr, T.SUCCESS, T.DANGER))
            got, total = G.score(results)
            rows.append((name, got, total, "—" if pr is None else pr.used()))
        if len(rows) > 1:
            parts.insert(0, G.summary_html(rows))
        return "<hr>".join(parts)
