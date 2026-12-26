"""
perf.py

A timing log for the slow steps: reading data, drawing the map and each
layer, and saving. Off unless switched on (Settings, "Timing log", or
`python main.py --timing`). When on, every drawing writes a short block to
the terminal and to PlotStudio-timing.log in your home folder, e.g.:

    12:04:31  draw full  1624x1086 px  (layered, 8 of 9 parts reused)   total 0.212 s
        build: map features              0.004
        build: layer 2 Z500 (contour)    0.121
        draw: layer 2 Z500 (contour)     0.051
        pass: layer 2 Z500 (contour)     0.058
        stack the parts                  0.012

"read" is reading a layer's data (and pre-processing it). "build" is making
matplotlib's artists (contouring happens here). "draw" is turning them into
pixels (Cartopy projects coastlines and places gridline labels here). With
layered drawing (map_render.LayerCache), "pass" is one part's whole drawing
pass, overhead included, and "stack the parts" lays the parts together. A
drawing made in one go has "draw: total" instead. No Qt.
"""
from __future__ import annotations

import contextlib
import datetime
import os
import sys
import threading
import time
from typing import Dict, List, Optional

ENABLED = False
LOG_PATH = os.path.join(os.path.expanduser("~"), "PlotStudio-timing.log")

_local = threading.local()
_write_lock = threading.Lock()


def enable(on: bool) -> None:
    global ENABLED
    ENABLED = bool(on)


class Timing:
    """The steps of one job, in order; repeated labels add up."""

    def __init__(self, title: str):
        self.title = title
        self.notes: List[str] = []
        self.steps: Dict[str, float] = {}
        self.t0 = time.perf_counter()

    def add(self, label: str, seconds: float) -> None:
        self.steps[label] = self.steps.get(label, 0.0) + seconds

    def note(self, text: str) -> None:
        if text not in self.notes:
            self.notes.append(text)

    def text(self) -> str:
        total = time.perf_counter() - self.t0
        head = f"{datetime.datetime.now():%H:%M:%S}  {self.title}"
        if self.notes:
            head += "  (" + ", ".join(self.notes) + ")"
        lines = [f"{head}   total {total:.3f} s"]
        width = max([len(k) for k in self.steps] + [10])
        for label, sec in self.steps.items():
            lines.append(f"    {label:<{width}}  {sec:7.3f}")
        return "\n".join(lines)


def current() -> Optional[Timing]:
    return getattr(_local, "timing", None)


@contextlib.contextmanager
def job(title: str):
    """Time everything inside; write the log when it ends (if switched on)."""
    if not ENABLED or current() is not None:     # off, or already inside a job
        yield current()
        return
    t = Timing(title)
    _local.timing = t
    try:
        yield t
    finally:
        _local.timing = None
        _write(t.text())


@contextlib.contextmanager
def step(label: str):
    t = current()
    if t is None:
        yield
        return
    t0 = time.perf_counter()
    try:
        yield
    finally:
        t.add(label, time.perf_counter() - t0)


def note(text: str) -> None:
    t = current()
    if t is not None:
        t.note(text)


def time_draws(artists, label: str) -> None:
    """Count the time these artists take to draw under `label` (while a job
    is being timed). Wraps each artist's own draw method."""
    t = current()
    if t is None:
        return
    for artist in artists:
        original = artist.draw
        if getattr(original, "_perf_wrapped", False):
            continue

        def draw(renderer, *args, _orig=original, _t=t, **kwargs):
            t0 = time.perf_counter()
            try:
                return _orig(renderer, *args, **kwargs)
            finally:
                _t.add(label, time.perf_counter() - t0)

        draw._perf_wrapped = True
        artist.draw = draw


def _write(text: str) -> None:
    with _write_lock:
        print(text, file=sys.stderr, flush=True)
        try:
            with open(LOG_PATH, "a", encoding="utf-8") as fh:
                fh.write(text + "\n")
        except OSError:
            pass
