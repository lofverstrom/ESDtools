"""Exercises: the Exercise window (read-only tasks, hints counted against the
allowance, Done ticks and notes, progress kept on the computer so hints
don't come back, Submit, then Show solution), the sidebar's Exercise button
in a section of its own, the exercise kept with the saved plot, the
instructor's editor and checking submissions."""
import common

import json
import os
import tempfile

from esdtools.core import exercise as EX


class _MemoryStore:
    """In place of QSettings (exercise_window.store)."""

    def __init__(self):
        self.kept = {}

    def get(self, ex):
        text = self.kept.get(ex.ident())
        return EX.progress_from(json.loads(text)) if text else None

    def put(self, ex, progress):
        self.kept[ex.ident()] = json.dumps(progress.to_dict())


def _fresh_store():
    from esdtools.ui import exercise_window
    exercise_window.store = _MemoryStore()
    return exercise_window.store


def _exercise(folder):
    ex = EX.Exercise(title="Winter SST", intro="<b>Southern Ocean</b> in winter",
                     max_hints=2, solution_plot="solution.pstudio",
                     tasks=[EX.Task("Open the data", "Open the SST file", ["Load Data", "Browse"]),
                            EX.Task("Winter mean", "June to August", ["Pre-process › Averages"])])
    path = os.path.join(folder, "sst.exercise")
    EX.save(ex, path)
    return path


def check_window():
    from esdtools.ui.exercise_window import ExerciseWindow
    _fresh_store()
    ex = EX.load(_exercise(tempfile.mkdtemp()))
    win = ExerciseWindow(ex)
    assert win.hints_note.text() == "Done: 0 of 2  ·  Hints used: 0 of 2"
    assert win._hint_buttons[0].text() == "Show a hint (2 more)"
    assert win.show_hint(0) == "Load Data"
    assert "Hint 1:" in win._hint_labels[0].text() and win.hints_note.text().endswith("1 of 2")
    assert win.show_hint(1) == "Pre-process › Averages"
    assert not win._hint_buttons[0].isEnabled() and win._hint_buttons[0].text() == "No hints left"
    assert win.solution_btn.isVisible() and not win.solution_btn.isEnabled(), "after Submit"
    assert not win.start_btn.isVisible(), "no starting plot in this one"
    win.progress.submitted = True
    win._refresh()
    assert win.solution_btn.isEnabled() and win.submit_btn.text() == "Submit again"


def check_done_and_notes():
    from esdtools.ui.exercise_window import ExerciseWindow
    _fresh_store()
    ex = EX.load(_exercise(tempfile.mkdtemp()))
    win = ExerciseWindow(ex)
    changed = []
    win.progressChanged.connect(lambda: changed.append(1))
    win._done_boxes[1].setChecked(True)
    assert win.progress.done == [1] and changed
    assert "✓" in win._task_titles[1].text() and "✓" not in win._task_titles[0].text()
    assert win.hints_note.text().startswith("Done: 1 of 2")
    win.set_done(1, False)
    assert win.progress.done == [] and not win._done_boxes[1].isChecked()
    # Notes: per step (behind My notes) and for the whole exercise.
    assert not win._note_boxes[0].isVisible()
    win._note_boxes[0].setPlainText("Used the 2020 file")
    win.notes_box.setPlainText("Ask about seasons")
    assert win.progress.notes == {0: "Used the 2020 file", -1: "Ask about seasons"}
    win._note_boxes[0].setPlainText("  ")
    assert 0 not in win.progress.notes
    state = win.progress.to_dict(ex)
    assert state["notes"] == {"-1": "Ask about seasons"}
    assert EX.progress_from(state).notes == {-1: "Ask about seasons"}


def check_hints_kept_on_the_computer():
    """Closed and opened again (a new window, nothing from a plot): the hints
    already shown stay shown and counted; ticks and notes come back too."""
    from esdtools.ui.exercise_window import ExerciseWindow
    _fresh_store()
    folder = tempfile.mkdtemp()
    ex = EX.load(_exercise(folder))
    win = ExerciseWindow(ex)
    win.show_hint(0)
    win.set_done(0, True)
    win.notes_box.setPlainText("mine")
    again = ExerciseWindow(EX.load(os.path.join(folder, "sst.exercise")), EX.Progress())
    assert again.progress.used() == 1 and again.progress.hints_shown == {0: 1}
    assert again.progress.done == [0] and again.notes_box.toPlainText() == "mine"
    assert again.hints_note.text().endswith("1 of 2")
    # The same exercise copied elsewhere: still the same exercise.
    other = tempfile.mkdtemp()
    EX.save(EX.load(os.path.join(folder, "sst.exercise")), os.path.join(other, "copy.exercise"))
    third = ExerciseWindow(EX.load(os.path.join(other, "copy.exercise")))
    assert third.progress.used() == 1
    # A plot saying more hints were used than the computer kept: the more.
    pr = EX.Progress(hints_shown={0: 2})
    fourth = ExerciseWindow(ex, pr)
    assert fourth.progress.hints_shown[0] == 2


def check_main_window():
    from esdtools.app import window
    from esdtools.tools import registry
    assert "learn" in registry.GROUPS
    _fresh_store()
    cw = window.MainWindow()
    tool = cw.tool("exercise")
    assert tool is not None and tool.group == "learn" and tool.run is not None
    folder = tempfile.mkdtemp()
    path = _exercise(folder)
    assert cw.open_exercise(path)
    win = cw._exercise_window
    win.show_hint(0)
    state = cw.tool_states()["exercise"]
    assert state["title"] == "Winter SST" and state["hints_used"] == 1
    assert state["path"] == os.path.abspath(path)
    # Submit: saved (the usual Save plot) with the exercise marked handed in.
    target = os.path.join(folder, "mine.pstudio")
    saved = {}

    def fake_save(kind="pstudio", path_=""):
        saved["exercise"] = cw.tool_states()["exercise"]
        cw._last_save_ok = True
    cw.save_plot_state = fake_save
    assert cw.submit_exercise() and saved["exercise"]["submitted"]
    assert win.solution_btn.isEnabled()
    # A cancelled save: not handed in.
    cw._exercise_progress.submitted = False
    cw.save_plot_state = lambda *a, **k: None
    assert not cw.submit_exercise() and not cw._exercise_progress.submitted
    # A saved plot with an exercise in it: the exercise again, its hints used.
    cw._exercise = None
    notes = cw.restore_tool_states({"exercise": state})
    assert notes == [] and cw._exercise.title == "Winter SST"
    assert cw._exercise_progress.used() == 1
    del target


def _plot_doc(variable="sst", cmap="RdBu", projection="Orthographic", lon=0.0):
    return {"format": "plotstudio-plot", "version": 1,
            "layers": [{"name": "Layer 1", "path": "/data/sst.nc", "variable": variable,
                        "plot_type": "filled", "view": "map", "time_index": 6,
                        "settings": {"cmap": cmap, "range": "symmetric"}}],
            "map": {"projection": projection, "params": {"central_longitude": lon,
                                                         "central_latitude": -90.0},
                    "zoom": 2.0}, "figure": {}}


def check_editor():
    """Write an exercise: steps added, moved and removed, hints one per line,
    the plot on screen as the solution (saved beside the exercise), checks
    ticked from its facts; saved, hints scrambled."""
    from esdtools.ui.exercise_editor import ExerciseEditor
    folder = tempfile.mkdtemp()
    ex_path = os.path.join(folder, "winter.exercise")
    asked = []

    def plot_doc(path):
        asked.append(path)
        return _plot_doc()
    ed = ExerciseEditor(None, plot_doc)
    ed._ask_path = lambda: ex_path
    ed.title_edit.setText("Winter SST")
    ed.max_hints.setValue(3)
    assert ed.task_list.count() == 1 and ed._row == 0
    ed.task_title.setText("Open the data")
    ed.task_text.setPlainText("Open <b>sst.nc</b>")
    ed.task_hints.setPlainText("Load Data\n\nBrowse")
    assert "Set the solution" in ed.checks_note.text()
    ed.add_task()
    assert ed.task_list.count() == 2 and ed._row == 1
    ed.task_title.setText("Map it")
    assert ed.use_current_plot()
    assert asked == [os.path.join(folder, "winter_solution.pstudio")]
    assert os.path.isfile(asked[0]) and ed.ex.solution_plot == "winter_solution.pstudio"
    assert "map.projection" in ed._check_boxes and "layer1.colors" in ed._check_boxes
    ed._check_boxes["map.projection"].setChecked(True)
    ed._check_boxes["layer1.colors"].setChecked(True)
    ed.task_list.setCurrentRow(0)
    assert ed.task_title.text() == "Open the data" and ed.task_hints.toPlainText() == \
        "Load Data\nBrowse"
    ed._check_boxes["layer1.variable"].setChecked(True)
    # A third step, moved up, then removed.
    ed.add_task()
    ed.task_title.setText("Extra")
    ed.move_task(-1)
    assert [t.title for t in ed.ex.tasks] == ["Extra", "Open the data", "Map it"]
    assert ed._row == 0
    ed.remove_task()
    assert [t.title for t in ed.ex.tasks] == ["Open the data", "Map it"]
    assert ed.save()
    with open(ex_path, encoding="utf-8") as fh:
        raw = fh.read()
    assert "Browse" not in raw and "hints_enc" in raw, "hints scrambled"
    ex = EX.load(ex_path)
    assert ex.title == "Winter SST" and ex.max_hints == 3
    assert ex.tasks[0].hints == ["Load Data", "Browse"]
    assert ex.tasks[0].checks == ["layer1.variable"]
    assert sorted(ex.tasks[1].checks) == ["layer1.colors", "map.projection"]
    # Changed again: what was there is shown, checks ticked.
    ed2 = ExerciseEditor(ex, plot_doc)
    assert ed2._check_boxes["layer1.variable"].isChecked()
    assert ed2.solution_label.text() == "winter_solution.pstudio"


def check_submissions_checked():
    from esdtools.core import grading as G
    from esdtools.ui.exercise_editor import CheckDialog
    folder = tempfile.mkdtemp()
    ex = EX.Exercise(title="Winter SST", solution_plot="sol.pstudio", max_hints=3,
                     tasks=[EX.Task("Open", "", [], ["layer1.variable"]),
                            EX.Task("Map", "", [], ["map.projection", "layer1.colors",
                                                    "map.center"])])
    ex_path = os.path.join(folder, "w.exercise")
    EX.save(ex, ex_path)
    for name, doc in (("sol.pstudio", _plot_doc()),
                      ("ann.pstudio", _plot_doc(lon=0.4)),
                      ("bob.pstudio", _plot_doc(cmap="viridis", projection="Robinson"))):
        if name == "ann.pstudio":
            doc["tools"] = {"exercise": {"hints_shown": {"0": 2}, "submitted": True,
                                         "notes": {"1": "centred on the pole"}}}
        with open(os.path.join(folder, name), "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
    box = CheckDialog(EX.load(ex_path), [os.path.join(folder, "ann.pstudio"),
                                         os.path.join(folder, "bob.pstudio")])
    text = box.html
    assert "<h3>Submissions</h3>" in text
    assert "ann.pstudio</td><td>4 of 4</td><td>2" in text
    assert "bob.pstudio</td><td>2 of 4</td><td>—" in text
    assert "centred on the pole" in text and "wasn't made with the exercise open" in text
    # Without checks: said so.
    EX.save(EX.Exercise(title="x", solution_plot="sol.pstudio", tasks=[EX.Task("a")]), ex_path)
    assert "says what to check" in CheckDialog(EX.load(ex_path), []).html
    del G


def check_chooser_from_the_sidebar():
    from esdtools.app import window
    _fresh_store()
    cw = window.MainWindow()
    seen = []
    cw._choose_exercise_action = lambda: seen.append("asked") or ""
    assert not cw.open_exercise() and seen == ["asked"], "no exercise: the chooser"
    called = []
    cw._choose_exercise_action = lambda: "check"
    cw.check_submissions = lambda *a, **k: called.append("check") or True
    assert cw.open_exercise() and called == ["check"]
    cw._choose_exercise_action = lambda: "write"
    cw.write_exercise = lambda *a, **k: called.append(k) or True
    assert cw.open_exercise() and called[-1] == {"new": True}
    from esdtools.ui.exercise_editor import ExerciseChooser
    box = ExerciseChooser()
    box.buttons["edit"].click()
    assert box.choice == "edit"


def check_teacher_mode():
    """--teacher (or --testmode): every hint, again and again, the solution
    before submitting, nothing kept on the computer."""
    from esdtools.core import cli
    from esdtools.ui.exercise_window import ExerciseWindow
    assert cli.parse(["--teacher"]).teacher and cli.parse(["--testmode"]).teacher
    assert not cli.parse([]).teacher
    store = _fresh_store()
    ex = EX.load(_exercise(tempfile.mkdtemp()))
    EX.set_teacher_mode(True)
    try:
        win = ExerciseWindow(ex)
        assert win.restart_btn.isVisible() and win.solution_btn.isEnabled()
        assert "Teacher mode" in win.hints_note.text()
        for _ in range(3):
            win.show_hint(0) or win.show_hint(1)
        assert win.progress.used() == 3, "past the allowance of 2"
        assert store.kept == {}, "nothing kept"
        win.start_over()
        assert win.progress.used() == 0 and win._hint_buttons[0].isEnabled()
    finally:
        EX.set_teacher_mode(None)
    win = ExerciseWindow(ex)
    assert not win.restart_btn.isVisible() and not win.solution_btn.isEnabled()


common.checks(check_window, check_done_and_notes, check_teacher_mode, check_hints_kept_on_the_computer,
              check_main_window, check_editor, check_submissions_checked,
              check_chooser_from_the_sidebar, name="exercise")
