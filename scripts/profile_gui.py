"""
profile_gui.py

How the window itself responds, measured off screen (run by
profile_app.py; on its own: python scripts/profile_gui.py FILE VARIABLE).

A timer that should fire every 10 ms notes each time it fires late: that
is how long the window couldn't react to a click or a key (a "stall"). The
stalls are counted while the window starts and is left alone (the warm-up
imports), while a file is opened and its layer plotted, while stepping
through time, and after changing a colormap; with the slowest of
Plot Studio's functions on the window's own thread (cProfile).

Borrowed: QTimer as an event-loop latency probe, and Python's cProfile
(https://docs.python.org/3/library/profile.html).
"""
from __future__ import annotations

import cProfile
import io
import os
import pstats
import re
import sys
import time

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")


def tidy(text: str) -> str:
    return re.sub(r"(/[^\s:'\"]+)+/([^/\s:'\"]+)", r"\2", text)


class Stalls:
    """Late ticks of a 10 ms timer, by phase."""

    def __init__(self, app):
        from PySide6.QtCore import QTimer
        self.app = app
        self.phase = "start"
        self.gaps = {}
        self.last = time.perf_counter()
        self.timer = QTimer()
        self.timer.setInterval(10)
        self.timer.timeout.connect(self._tick)
        self.timer.start()

    def _tick(self):
        now = time.perf_counter()
        gap = now - self.last
        self.last = now
        if gap > 0.05:
            self.gaps.setdefault(self.phase, []).append(gap)

    def set(self, phase):
        self.phase = phase
        self.last = time.perf_counter()

    def line(self, phase) -> str:
        g = self.gaps.get(phase, [])
        if not g:
            return "no stall over 50 ms"
        return (f"{len(g)} stalls over 50 ms, the longest {max(g) * 1000:.0f} ms, "
                f"{sum(g):.2f} s in all")


def wait(app, until, seconds):
    end = time.time() + seconds
    while time.time() < end:
        app.processEvents()
        if until():
            return True
        time.sleep(0.005)
    return False


def main(sample: str, variable: str) -> int:
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope,
                      os.path.join(ROOT, ".gui_smoke"))       # (never the user's settings)
    t0 = time.perf_counter()
    from esdtools.app import startup
    from esdtools.app import window as W
    from esdtools.core import cli
    from esdtools.ui.shell import prepare_application
    app = QApplication(sys.argv[:1])
    W.apply_button_look()
    prepare_application(app)
    stalls = Stalls(app)
    prof = cProfile.Profile()
    out = []

    # -- 1. the window alone, while the warm-up imports -----------------------------
    win = W.MainWindow(cli.parse([]))
    win.show()
    startup.schedule(app)
    out.append(f"window made and shown      {time.perf_counter() - t0:6.2f} s")
    stalls.set("idle")
    wait(app, lambda: False, 5.0)
    out.append(f"left alone 5 s (warm-up)   {stalls.line('idle')}")
    win.close()

    # -- 2. a file opened and plotted --------------------------------------------------
    stalls.set("plot")
    prof.enable()
    t = time.perf_counter()
    win = W.MainWindow(cli.parse([sample, "-v", variable, "--plot"]))
    win.show()
    full, hooked = [], []

    def hook() -> bool:
        """Note each full drawing as soon as the map exists; True once one came."""
        if not hooked and win.built("plot"):
            view = getattr(win.plot_page, "view", None)
            worker = getattr(getattr(view, "canvas", None), "worker", None)
            if worker is not None:
                worker.done.connect(lambda res: full.append(time.perf_counter())
                                    if not getattr(res, "level", 0) else None)
                hooked.append(worker)
        return bool(full)

    ok = wait(app, hook, 120)
    out.append(f"open, read and plot        {time.perf_counter() - t:6.2f} s   "
               f"{stalls.line('plot')}" + ("" if ok else "   (the plot didn't come)"))

    # -- 3. stepping through time --------------------------------------------------------
    page = win.plot_page if ok else None
    if page is not None and page.time_bar is not None:
        stalls.set("steps")
        times = []
        for _i in range(5):
            n = len(full)
            t = time.perf_counter()
            page.step_time(1)
            wait(app, lambda: len(full) > n, 30)
            times.append(time.perf_counter() - t)
        out.append(f"5 time steps, each        {min(times):5.2f} to {max(times):.2f} s   "
                   f"{stalls.line('steps')}")

    # -- 4. a colormap changed -----------------------------------------------------------
    panels = getattr(page, "_panels", []) if page is not None else []
    if panels:
        stalls.set("style")
        n = len(full)
        t = time.perf_counter()
        panels[0]._set("cmap", "viridis")
        wait(app, lambda: len(full) > n, 30)
        out.append(f"colormap changed          {time.perf_counter() - t:6.2f} s   "
                   f"{stalls.line('style')}")
    prof.disable()
    win.close()
    app.processEvents()

    print("\n".join("  " + line for line in out))
    s = io.StringIO()
    st = pstats.Stats(prof, stream=s)
    st.sort_stats("cumulative").print_stats(r"esdtools", 30)
    st.sort_stats("tottime").print_stats(15)
    print("  the window's own thread, slowest (cumulative, then own time):")
    for ln in s.getvalue().splitlines():
        if ln.strip() and not ln.startswith(("   Ordered", "   List reduced")):
            print("    " + tidy(ln))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1], sys.argv[2]))
