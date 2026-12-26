"""
exercise.py

Exercises: instructions for students, shown in Plot Studio's Exercise window
(ui/exercise_window.py), read-only. An exercise is a small JSON file
(``*.exercise``):

    {
      "format": "plotstudio-exercise", "version": 1,
      "title": "Antarctic sea surface temperature in winter",
      "intro": "What this exercise is about ...",
      "max_hints": 3,                 (hints allowed over the whole exercise; null: any)
      "start_plot": "",               (a .pstudio to start from, beside the file; "": none)
      "solution_plot": "SST_Antarctica.pstudio",   (shown once the work is submitted)
      "tasks": [
        {"title": "Open the data", "text": "...", "hints": ["...", "..."]},
        ...
      ]
    }

Task texts and hints may use simple HTML (<b>, <i>, <br>, <ul>/<li>). Paths
are relative to the exercise file, so a folder of exercises can be moved or
shared whole.

The student's progress (the hints they used, the tasks they ticked as done,
their notes, whether they submitted) is kept with their saved plot
(plot_state's "tools", key "exercise"), so it travels with the work they hand
in; and on the computer too (ui/exercise_window.py, by the exercise's ident),
so closing and opening the exercise again doesn't give the hints back.

Hints are written scrambled (base64, "hints_enc") by the instructor's editor,
so they aren't read at a glance in the file: a nudge, not a lock. Anyone can
undo it, and a solution plot handed out with the exercise can be opened like
any plot; keep the solution to yourself for graded work.

Teacher (test) mode, ``python main.py --teacher`` (or ``--testmode``, or the
environment variable PLOTSTUDIO_TEACHER=1): no limit on hints, hints can be
hidden again (Start over), the solution can be seen before submitting, and
nothing is kept on the computer, so an instructor can try an exercise out as
often as they like (`teacher_mode`).

This module knows nothing about Qt.

Planned (see the design in the round that started it): an instructor mode to
write exercises in the app, checks per task, and grading by comparing a
submitted plot with the solution.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

FORMAT = "plotstudio-exercise"
VERSION = 1
#: The file name extension of an exercise.
EXT = "exercise"
#: The file window's filter.
FILE_FILTER = "Plot Studio exercises (*.exercise);;All files (*)"


#: The environment variable for teacher mode (as --teacher).
TEACHER_ENV = "PLOTSTUDIO_TEACHER"
_teacher: list = [None]          # None: follow the environment variable


def set_teacher_mode(on: Optional[bool]) -> None:
    """Teacher mode on or off (None: as PLOTSTUDIO_TEACHER says)."""
    _teacher[0] = None if on is None else bool(on)


def teacher_mode() -> bool:
    """Exercises without their limits (see the module)."""
    if _teacher[0] is not None:
        return _teacher[0]
    return str(os.environ.get(TEACHER_ENV, "")).strip().lower() in ("1", "yes", "on", "true")


class ExerciseError(Exception):
    """An exercise file couldn't be read. The message is shown as it is."""


@dataclass
class Task:
    title: str = ""
    text: str = ""
    hints: List[str] = field(default_factory=list)
    #: What grading looks at for this task: keys of core/grading.facts (e.g.
    #: "layer1.variable", "map.projection"), compared with the solution's.
    checks: List[str] = field(default_factory=list)


@dataclass
class Exercise:
    title: str = ""
    intro: str = ""
    tasks: List[Task] = field(default_factory=list)
    #: Hints allowed over the whole exercise (None: as many as there are).
    max_hints: Optional[int] = None
    #: A plot to start from, and the solution (paths relative to the file).
    start_plot: str = ""
    solution_plot: str = ""
    #: Where it was read from ("" for one made in memory).
    path: str = ""

    def resolve(self, rel: str) -> str:
        """`rel` (start_plot, solution_plot) as a path on this computer."""
        if not rel:
            return ""
        if os.path.isabs(rel) or not self.path:
            return rel
        return os.path.normpath(os.path.join(os.path.dirname(self.path), rel))

    def to_dict(self) -> Dict[str, Any]:
        return {"format": FORMAT, "version": VERSION, "title": self.title,
                "intro": self.intro, "max_hints": self.max_hints,
                "start_plot": self.start_plot, "solution_plot": self.solution_plot,
                "tasks": [{"title": t.title, "text": t.text,
                           # Hints written scrambled (base64), so they can't just be
                           # read in the file: a nudge, not a lock (see the module).
                           "hints_enc": _scramble(t.hints), "checks": list(t.checks)}
                          for t in self.tasks]}

    def ident(self) -> str:
        """This exercise, whatever it is called on disk: its title and tasks
        (where a student's progress is kept on this computer)."""
        import hashlib
        text = json.dumps([self.title] + [[t.title, t.text] for t in self.tasks])
        return hashlib.sha1(text.encode("utf-8")).hexdigest()[:16]


def from_dict(data: Dict[str, Any], path: str = "") -> Exercise:
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ExerciseError("This isn't a Plot Studio exercise file.")
    if int(data.get("version") or 1) > VERSION:
        raise ExerciseError("This exercise was made by a newer Plot Studio: please update.")
    tasks = []
    for i, t in enumerate(data.get("tasks") or [], 1):
        if not isinstance(t, dict):
            raise ExerciseError(f"Task {i} isn't written as a task.")
        hints = t.get("hints")
        if hints is None and t.get("hints_enc"):
            hints = _unscramble(t["hints_enc"])
        tasks.append(Task(title=str(t.get("title") or f"Task {i}"),
                          text=str(t.get("text") or ""),
                          hints=[str(h) for h in (hints or []) if str(h).strip()],
                          checks=[str(c) for c in (t.get("checks") or [])]))
    max_hints = data.get("max_hints")
    try:
        max_hints = None if max_hints in (None, "") else max(0, int(max_hints))
    except (TypeError, ValueError):
        raise ExerciseError("max_hints must be a whole number (or null for any).")
    return Exercise(title=str(data.get("title") or "Exercise"),
                    intro=str(data.get("intro") or ""), tasks=tasks, max_hints=max_hints,
                    start_plot=str(data.get("start_plot") or ""),
                    solution_plot=str(data.get("solution_plot") or ""), path=path)


def _scramble(hints: List[str]) -> str:
    import base64
    return base64.b64encode(json.dumps(list(hints)).encode("utf-8")).decode("ascii")


def _unscramble(text: str) -> List[str]:
    import base64
    try:
        out = json.loads(base64.b64decode(str(text).encode("ascii")).decode("utf-8"))
    except (ValueError, TypeError):
        raise ExerciseError("A task's hints can't be read.")
    return [str(h) for h in out] if isinstance(out, list) else []


def load(path: str) -> Exercise:
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except OSError as exc:
        raise ExerciseError(f"Couldn't open {os.path.basename(path)}: {exc.strerror or exc}")
    except ValueError as exc:
        raise ExerciseError(f"{os.path.basename(path)} isn't readable JSON: {exc}")
    return from_dict(data, os.path.abspath(path))


def save(ex: Exercise, path: str) -> None:
    tmp = path + ".part"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(ex.to_dict(), fh, indent=2, ensure_ascii=False)
    os.replace(tmp, path)
    ex.path = os.path.abspath(path)


# ---------------------------------------------------------------------------
# A student's progress
# ---------------------------------------------------------------------------
@dataclass
class Progress:
    #: Hints shown, by task (its position): how many of its hints.
    hints_shown: Dict[int, int] = field(default_factory=dict)
    submitted: bool = False
    #: Tasks the student has ticked as done (for themselves).
    done: List[int] = field(default_factory=list)
    #: The student's own notes, by task; -1: notes for the whole exercise.
    notes: Dict[int, str] = field(default_factory=dict)

    def merge(self, other: "Progress", newer: bool = False) -> None:
        """Take in progress kept elsewhere (on this computer, in a plot): the
        hints shown never go down, whichever says more. The steps ticked and
        the notes: `other`'s when it is the `newer` (what this computer kept
        last), else both together."""
        for k, n in other.hints_shown.items():
            self.hints_shown[k] = max(self.hints_shown.get(k, 0), n)
        self.submitted = self.submitted or other.submitted
        if newer:
            self.done = sorted(set(other.done))
            self.notes = dict(other.notes)
            return
        self.done = sorted(set(self.done) | set(other.done))
        for k, text in other.notes.items():
            if text and not self.notes.get(k):
                self.notes[k] = text

    def used(self) -> int:
        return sum(self.hints_shown.values())

    def left(self, ex: Exercise) -> Optional[int]:
        """Hints still allowed over the exercise (None: no limit, as in
        teacher mode)."""
        return None if ex.max_hints is None or teacher_mode() else max(0, ex.max_hints - self.used())

    def can_hint(self, ex: Exercise, task: int) -> bool:
        """Another of task `task`'s hints may be shown."""
        if not 0 <= task < len(ex.tasks):
            return False
        more = self.hints_shown.get(task, 0) < len(ex.tasks[task].hints)
        left = self.left(ex)
        return more and (left is None or left > 0)

    def show_hint(self, ex: Exercise, task: int) -> Optional[str]:
        """The next hint of task `task` (counted), or None when there is none
        to show (no more, or the allowance used up)."""
        if not self.can_hint(ex, task):
            return None
        n = self.hints_shown.get(task, 0)
        self.hints_shown[task] = n + 1
        return ex.tasks[task].hints[n]

    def to_dict(self, ex: Optional[Exercise] = None) -> Dict[str, Any]:
        out: Dict[str, Any] = {"hints_shown": {str(k): v for k, v in self.hints_shown.items()},
                               "hints_used": self.used(), "submitted": self.submitted,
                               "done": list(self.done),
                               "notes": {str(k): v for k, v in self.notes.items() if v}}
        if ex is not None:
            out.update(title=ex.title, path=ex.path, max_hints=ex.max_hints)
        return out


def progress_from(data: Optional[Dict[str, Any]]) -> Progress:
    data = data if isinstance(data, dict) else {}
    shown = {}
    for k, v in (data.get("hints_shown") or {}).items():
        try:
            shown[int(k)] = max(0, int(v))
        except (TypeError, ValueError):
            continue
    notes = {}
    for k, v in (data.get("notes") or {}).items():
        try:
            notes[int(k)] = str(v)
        except (TypeError, ValueError):
            continue
    done = []
    for k in data.get("done") or []:
        try:
            done.append(int(k))
        except (TypeError, ValueError):
            continue
    return Progress(hints_shown=shown, submitted=bool(data.get("submitted")),
                    done=sorted(set(done)), notes=notes)
