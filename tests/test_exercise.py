"""Exercises (core/exercise.py): the file read and written, paths beside it,
hints counted against the allowance, and the progress kept with a plot."""
import json
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from esdtools.core import exercise as EX  # noqa: E402


def _example():
    return EX.Exercise(title="Winter SST", intro="About it", max_hints=2,
                       solution_plot="solution.pstudio",
                       tasks=[EX.Task("Open", "Open the file", ["Load Data", "Browse…"]),
                              EX.Task("Mean", "June to August", ["Pre-process"])])


def test_written_and_read_back():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "sst.exercise")
    EX.save(_example(), path)
    ex = EX.load(path)
    assert ex.title == "Winter SST" and len(ex.tasks) == 2 and ex.max_hints == 2
    assert ex.tasks[0].hints == ["Load Data", "Browse…"]
    assert ex.resolve(ex.solution_plot) == os.path.join(folder, "solution.pstudio")


def test_not_an_exercise():
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "x.exercise")
    with open(path, "w") as fh:
        json.dump({"format": "something else"}, fh)
    try:
        EX.load(path)
    except EX.ExerciseError as exc:
        assert "isn't a Plot Studio exercise" in str(exc)
    else:
        raise AssertionError("read anyway")


def test_hints_counted_against_the_allowance():
    ex, pr = _example(), EX.Progress()
    assert pr.show_hint(ex, 0) == "Load Data" and pr.left(ex) == 1
    assert pr.show_hint(ex, 1) == "Pre-process" and pr.left(ex) == 0
    assert not pr.can_hint(ex, 0) and pr.show_hint(ex, 0) is None, "the allowance used up"
    ex.max_hints = None
    assert pr.show_hint(ex, 0) == "Browse…" and pr.show_hint(ex, 0) is None, "no more hints"
    back = EX.progress_from(json.loads(json.dumps(pr.to_dict(ex))))
    assert back.hints_shown == {0: 2, 1: 1} and back.used() == 3
