"""Saved plots say "ESD tools plot"; a file of another format isn't opened."""
import json
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from esdtools.core import plot_state  # noqa: E402


def _plot_file(fmt):
    path = os.path.join(tempfile.mkdtemp(), "p.pstudio")
    with open(path, "w") as fh:
        json.dump({"format": fmt, "version": 1, "layers": []}, fh)
    return path


def test_a_plot_opens():
    assert plot_state.FORMAT == "ESD tools plot"
    plot_state.read(_plot_file(plot_state.FORMAT))        # no StateError


def test_other_formats_refused():
    try:
        plot_state.read(_plot_file("Something else"))
    except plot_state.StateError:
        return
    raise AssertionError("a file of another format was opened")
