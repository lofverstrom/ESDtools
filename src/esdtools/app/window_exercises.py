"""
window_exercises.py

MainWindow's exercises (a mixin; core/exercise.py, ui/exercise_window.py):
writing one, opening it, checking submissions, and each tool's state.
"""
from __future__ import annotations

import os
from typing import List, Optional

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import (QFileDialog, QMessageBox)

from esdtools import __version__ as APP_VERSION  # (window.APP_VERSION)
from esdtools.core import settings as prefs

from esdtools.core import plot_state
from esdtools.app.load_common import SETTINGS


class WindowExercises:
    """Exercises: writing, opening, checking and submitting them."""

    # -- exercises (core/exercise.py, ui/exercise_window.py) -----------------------------
    def tool_states(self) -> dict:
        """The tools' states, and the exercise in hand (its hints used), kept
        with a saved plot."""
        from esdtools.ui.exercise_window import exercise_state
        out = super().tool_states()
        state = exercise_state(getattr(self, "_exercise", None),
                               getattr(self, "_exercise_progress", None))
        if state is not None:
            out["exercise"] = state
        # The Plot page's snapshots (core/snapshots.py), pictures and all.
        snaps = self.plot_page.snapshots_doc() if hasattr(self.plot_page, "snapshots_doc") \
            else []
        if snaps:
            out["snapshots"] = snaps
        return out

    def restore_tool_states(self, states: dict) -> List[str]:
        states = dict(states or {})
        ex_state = states.pop("exercise", None)
        # The plot's snapshots (or none: a plot opened without any has none).
        snaps = states.pop("snapshots", None)
        if hasattr(self.plot_page, "set_snapshots_doc"):
            self.plot_page.set_snapshots_doc(snaps or [])
        notes = super().restore_tool_states(states)
        if ex_state:
            notes += self._restore_exercise(ex_state)
        return notes

    def _restore_exercise(self, state: dict) -> List[str]:
        """A saved plot with an exercise: that exercise again, with its hints used."""
        from esdtools.core import exercise as EX
        path = str(state.get("path") or "")
        if not path or not os.path.isfile(path):
            return [f"This plot was made for the exercise “{state.get('title', '')}”, "
                    "whose file isn't here."] if state.get("title") else []
        try:
            ex = EX.load(path)
        except EX.ExerciseError as exc:
            return [str(exc)]
        self.show_exercise(ex, EX.progress_from(state))
        return []

    def open_exercise(self, path: str = "") -> bool:
        """The sidebar's Exercise: the exercise in hand, or (none yet, or Open
        another…) one chosen from a file. True when one is shown."""
        from esdtools.core import exercise as EX
        win = getattr(self, "_exercise_window", None)
        if not path and win is not None and getattr(self, "_exercise", None) is not None \
                and not getattr(self, "_choose_exercise", False):
            win.show()
            win.raise_()
            win.activateWindow()
            return True
        self._choose_exercise = False
        if not path:
            choice = self._choose_exercise_action()
            if choice == "write":
                return self.write_exercise(new=True)
            if choice == "edit":
                return self.write_exercise()
            if choice == "check":
                return self.check_submissions()
            if choice != "open":
                return False
            path = self._pick_exercise_file("Open an exercise")
            if not path:
                return False
        try:
            ex = EX.load(path)
        except EX.ExerciseError as exc:
            QMessageBox.warning(self, "Open an exercise", str(exc))
            return False
        self.show_exercise(ex, EX.Progress())
        return True

    def _choose_exercise_action(self) -> str:
        """The chooser (ui/exercise_editor.ExerciseChooser): "open", "write",
        "edit", "check", or "" when cancelled."""
        from esdtools.ui.exercise_editor import ExerciseChooser
        box = ExerciseChooser(self)
        self._exercise_chooser = box
        box.exec()
        return box.choice

    def _pick_exercise_file(self, title: str) -> str:
        from esdtools.core import exercise as EX
        settings = QSettings(*SETTINGS)
        folder = str(settings.value("exercise_dir", "") or settings.value("state_dir", "") or "")
        path, _ = QFileDialog.getOpenFileName(self, title, folder, EX.FILE_FILTER)
        if path:
            settings.setValue("exercise_dir", os.path.dirname(path))
        return path or ""

    def exercise_plot_doc(self, path: str) -> Optional[dict]:
        """The plot on screen as a document to save at `path`, without the
        exercise's progress (an instructor's solution); None: no plot."""
        if not self.layers:
            return None
        return plot_state.make(self.layers, self.plot_page.map_state() or {},
                               self.plot_page.figure_state(), path, APP_VERSION,
                               tools=super().tool_states(),
                               private=bool(prefs.get("private_paths")))

    def write_exercise(self, path: str = "", new: bool = False) -> bool:
        """Write an exercise (new) or change one (`path`, else chosen): the
        instructor's editor (ui/exercise_editor.ExerciseEditor). True when saved."""
        from esdtools.core import exercise as EX
        from esdtools.ui.exercise_editor import ExerciseEditor
        ex = None
        if not new:
            path = path or self._pick_exercise_file("Change an exercise")
            if not path:
                return False
            try:
                ex = EX.load(path)
            except EX.ExerciseError as exc:
                QMessageBox.warning(self, "Change an exercise", str(exc))
                return False
        editor = ExerciseEditor(ex, self.exercise_plot_doc, self)
        self._exercise_editor = editor
        if not editor.exec():
            return False
        saved = editor.ex
        self.statusBar().showMessage(f"Exercise saved to {saved.path}", 6000)
        mine = getattr(self, "_exercise", None)
        if mine is not None and mine.path and os.path.abspath(mine.path) == saved.path:
            self.show_exercise(EX.load(saved.path), self._exercise_progress)
        return True

    def check_submissions(self, exercise_path: str = "",
                          paths: Optional[List[str]] = None) -> bool:
        """Check submissions: students' plots against an exercise's solution,
        step by step (ui/exercise_editor.CheckDialog). True when shown."""
        from esdtools.core import exercise as EX
        from esdtools.ui.exercise_editor import PLOT_FILTER, CheckDialog
        exercise_path = exercise_path or self._pick_exercise_file(
            "Check submissions: the exercise")
        if not exercise_path:
            return False
        try:
            ex = EX.load(exercise_path)
        except EX.ExerciseError as exc:
            QMessageBox.warning(self, "Check submissions", str(exc))
            return False
        if paths is None:
            settings = QSettings(*SETTINGS)
            folder = str(settings.value("submissions_dir", "") or os.path.dirname(exercise_path))
            paths, _ = QFileDialog.getOpenFileNames(
                self, "Check submissions: the students' plots", folder, PLOT_FILTER)
            if not paths:
                return False
            settings.setValue("submissions_dir", os.path.dirname(paths[0]))
        box = CheckDialog(ex, list(paths), self)
        self._check_dialog = box
        box.exec()
        return True

    def show_exercise(self, ex, progress=None) -> None:
        from esdtools.ui.exercise_window import ExerciseWindow
        self._exercise, self._exercise_progress = ex, progress
        win = getattr(self, "_exercise_window", None)
        if win is None:
            win = ExerciseWindow(ex, progress, self)
            win.submitRequested.connect(self.submit_exercise)
            win.solutionRequested.connect(self.show_exercise_solution)
            win.startRequested.connect(self.open_exercise_start)
            win.openRequested.connect(self._open_another_exercise)
            win.progressChanged.connect(self._note_exercise_progress)
            self._exercise_window = win
        else:
            win.show_exercise(ex, progress)
        self._exercise_progress = win.progress
        win.show()
        win.raise_()

    def _open_another_exercise(self):
        self._choose_exercise = True
        self.open_exercise()

    def _note_exercise_progress(self):
        self._exercise_progress = self._exercise_window.progress

    def submit_exercise(self) -> bool:
        """Submit…: the plot saved (the usual Save plot), with the exercise and
        the hints used in it, marked as handed in. True when saved."""
        pr = getattr(self, "_exercise_progress", None)
        if pr is None:
            return False
        was = pr.submitted
        pr.submitted = True
        self._last_save_ok = False
        self.save_plot_state("pstudio")
        if not self._last_save_ok:
            pr.submitted = was                 # (cancelled: not handed in)
        win = getattr(self, "_exercise_window", None)
        if win is not None:
            win._refresh()
        return bool(self._last_save_ok)

    def _exercise_plot(self, rel: str, what: str) -> None:
        ex = getattr(self, "_exercise", None)
        path = ex.resolve(rel) if ex is not None else ""
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "Exercise", f"The exercise's {what} isn't here"
                                + (f" ({os.path.basename(path)})." if path else "."))
            return
        self.load_plot_state(path)

    def show_exercise_solution(self) -> None:
        """Show solution (once submitted): the solution's plot, in place of the
        student's (saved already)."""
        pr = getattr(self, "_exercise_progress", None)
        ex = getattr(self, "_exercise", None)
        from esdtools.core import exercise as EX
        if ex is None or pr is None or not (pr.submitted or EX.teacher_mode()):
            return
        self._exercise_plot(ex.solution_plot, "solution")

    def open_exercise_start(self) -> None:
        ex = getattr(self, "_exercise", None)
        if ex is not None:
            self._exercise_plot(ex.start_plot, "starting plot")
