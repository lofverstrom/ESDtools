"""
progress.py

How far a calculation is, and a way to stop it, shared between the worker
thread that runs it and the page that shows it (no Qt, no signals: the page
reads it on a timer).

    p = Progress()
    p.set(0.25, "Reading the data: step 120 of 480")   # and check for Cancel
    part = p.part(0.4, 0.9)          # 0..1 of a stage -> 0.4..0.9 of the whole
    p.cancel()                       # the next set()/check() raises Cancelled
"""
from __future__ import annotations

import threading
from typing import Optional

import numpy as np


class Cancelled(Exception):
    """The calculation was stopped (Cancel)."""


class Progress:
    def __init__(self):
        self._lock = threading.Lock()
        self.fraction = 0.0
        self.text = ""
        self._cancelled = False

    @property
    def cancelled(self) -> bool:
        return self._cancelled

    def cancel(self) -> None:
        self._cancelled = True

    def check(self) -> None:
        if self._cancelled:
            raise Cancelled()

    def set(self, fraction: float, text: Optional[str] = None) -> None:
        """How far (0..1, never backwards) and what it's doing; stops here when
        cancelled."""
        self.check()
        with self._lock:
            self.fraction = max(self.fraction, min(1.0, max(0.0, float(fraction))))
            if text is not None:
                self.text = text

    def part(self, start: float, stop: float) -> "Part":
        return Part(self, start, stop)

    def snapshot(self):
        with self._lock:
            return self.fraction, self.text


class Part:
    """A stage of a Progress: its 0..1 is start..stop of the whole."""

    def __init__(self, whole, start: float, stop: float):
        self.whole, self.start, self.stop = whole, float(start), float(stop)

    def set(self, fraction: float, text: Optional[str] = None) -> None:
        self.whole.set(self.start + (self.stop - self.start) * min(1.0, max(0.0, fraction)),
                       text)

    def check(self) -> None:
        self.whole.check()

    def part(self, start: float, stop: float) -> "Part":
        span = self.stop - self.start
        return Part(self.whole, self.start + span * start, self.start + span * stop)

    @property
    def cancelled(self) -> bool:
        return self.whole.cancelled


class _Quiet:
    """No progress to show, nothing to cancel."""

    cancelled = False

    def set(self, fraction: float, text: Optional[str] = None) -> None:
        pass

    def check(self) -> None:
        pass

    def part(self, start: float, stop: float) -> "_Quiet":
        return self


QUIET = _Quiet()

#: Read about this many pieces, so the bar moves while a big file is read.
READ_PIECES = 40


def read_values(da, time_dim: str, dims, progress=QUIET, what: str = "the data"
                ) -> np.ndarray:
    """`da`'s values (time first, then `dims`) read a piece of the time axis
    at a time, saying how far it is (and stopping when cancelled)."""
    arr = da.transpose(time_dim, *dims)
    n = int(arr.sizes[time_dim]) if hasattr(arr, "sizes") else int(arr.shape[0])
    if n == 0:
        return np.asarray(arr.values, dtype=float)
    step = max(1, -(-n // READ_PIECES))
    out = None
    for a in range(0, n, step):
        b = min(n, a + step)
        piece = np.asarray(arr.isel({time_dim: slice(a, b)}).values, dtype=float)
        if out is None:
            out = np.empty((n,) + piece.shape[1:], dtype=float)
        out[a:b] = piece
        progress.set(b / n, f"Reading {what}: step {b} of {n}")
    return out
