"""The real window (PySide6, drawn off screen): opened with two layers and
the Plot page, every page of the sidebar shown, without an error. Run in a
process of its own (gui_smoke.py), with its settings in a temporary folder
so a run never touches your own."""
from __future__ import annotations

import os
import subprocess
import sys

import pytest

pytest.importorskip("PySide6")
pytest.importorskip("cartopy")
pytest.importorskip("xarray")

HERE = os.path.dirname(os.path.abspath(__file__))


def _caches() -> dict:
    """Your own Cartopy maps and Matplotlib font cache, though HOME is a
    temporary folder: without them each run downloaded Natural Earth and
    rebuilt the font cache, minutes of the time allowed."""
    import matplotlib
    home = os.path.expanduser("~")
    return {"XDG_DATA_HOME": os.environ.get("XDG_DATA_HOME")
            or os.path.join(home, ".local", "share"),
            "MPLCONFIGDIR": matplotlib.get_configdir()}


def test_window_pages_and_plot(sample, tmp_path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", MPLBACKEND="Agg",
               HOME=str(tmp_path), USERPROFILE=str(tmp_path), CP_SETTINGS_DIR=str(tmp_path),
               **_caches())
    run = subprocess.run([sys.executable, os.path.join(HERE, "gui_smoke.py"), sample],
                         env=env, capture_output=True, text=True, timeout=900)
    tail = (run.stdout + "\n" + run.stderr)[-4000:]
    assert run.returncode == 0 and "GUI OK" in run.stdout, tail


def test_main_starts_and_quits(sample, tmp_path):
    """python main.py FILE, as you start it (the command line, the settings,
    the window): shown, then quit (ESDTOOLS_STARTUP=quit, app/startup.py)."""
    root = os.path.abspath(os.path.join(HERE, "..", ".."))
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", MPLBACKEND="Agg",
               HOME=str(tmp_path), USERPROFILE=str(tmp_path),
               ESDTOOLS_STARTUP="quit")
    run = subprocess.run([sys.executable, os.path.join(root, "main.py"), sample, "-v", "tas"],
                         env=env, capture_output=True, text=True, timeout=300, cwd=root)
    tail = (run.stdout + "\n" + run.stderr)[-4000:]
    assert run.returncode == 0 and "window shown" in run.stderr, tail
