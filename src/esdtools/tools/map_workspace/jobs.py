"""
jobs.py

Work done on worker threads: BackgroundJobs (reading the layers' data and
writing scripts, one job at a time, results back on the GUI thread) and
FigureSaver (Save figure without stopping the window).
"""
from __future__ import annotations

import collections
import copy
import threading
import traceback
from typing import Any, Dict, List

from PySide6.QtCore import QObject, Qt, Signal

from esdtools.render import map_render


# ---------------------------------------------------------------------------
# Saving on a worker thread
# ---------------------------------------------------------------------------
class _Bridge(QObject):
    done = Signal(str, str)                      # path, error


class _JobBridge(QObject):
    done = Signal(object)                        # (callback, result, error)


class BackgroundJobs(QObject):
    """One worker thread for slow jobs that aren't drawing: reading the
    layers' data and writing Python scripts. Jobs run one at a time, in
    order (so the files are never read from two threads at once), and each
    result comes back on the GUI thread.

    Background jobs (reading the next time steps ahead) wait until no other
    job is waiting: a read the page asks for goes before them, and waits at
    most for the one background job running then."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bridge = _JobBridge()
        self._bridge.done.connect(self._deliver, Qt.QueuedConnection)
        self._jobs: "collections.deque" = collections.deque()
        self._later: "collections.deque" = collections.deque()
        self._ready = threading.Condition()
        threading.Thread(target=self._run, name="plot-jobs", daemon=True).start()

    def submit(self, fn, on_done, background: bool = False):
        """Run fn() on the worker; then on_done(result, error) on the GUI
        thread (none: nothing). Background: after every other job."""
        with self._ready:
            (self._later if background else self._jobs).append((fn, on_done, None))
            self._ready.notify()

    def call(self, fn):
        """Run fn() on the worker, after anything already queued (not the
        background jobs), and wait for it."""
        box: Dict[str, Any] = {}
        event = threading.Event()
        with self._ready:
            self._jobs.append((fn, None, (box, event)))
            self._ready.notify()
        event.wait()
        if "error" in box:
            raise box["error"]
        return box.get("result")

    def drop_background(self) -> int:
        """Forget the background jobs not started yet. Returns how many."""
        with self._ready:
            n = len(self._later)
            self._later.clear()
        return n

    def _next(self):
        with self._ready:
            while not (self._jobs or self._later):
                self._ready.wait()
            return (self._jobs or self._later).popleft()

    def _run(self):
        while True:
            fn, on_done, waiter = self._next()
            try:
                result, error = fn(), None
            except Exception as exc:              # noqa: BLE001 - handed back
                traceback.print_exc()
                result, error = None, exc
            if waiter is not None:
                box, event = waiter
                if error is not None:
                    box["error"] = error
                else:
                    box["result"] = result
                event.set()
            elif on_done is not None:
                self._bridge.done.emit((on_done, result, error))

    @staticmethod
    def _deliver(item):
        on_done, result, error = item
        on_done(result, error)


class FigureSaver(QObject):
    """Saves figures one at a time on a worker thread."""

    saved = Signal(str, str)                     # path, error

    def __init__(self, parent=None):
        super().__init__(parent)
        self._bridge = _Bridge()
        self._bridge.done.connect(self._on_done, Qt.QueuedConnection)
        self._queue: List[Dict[str, Any]] = []
        self._busy = False

    @property
    def busy(self) -> bool:
        return self._busy or bool(self._queue)

    def save(self, path, state, layers, width_in, height_in, dpi, opts,
             transparent=False, fmt="", part="all", tight=False, fields_as_image=False):
        self._queue.append(dict(path=path, state=copy.deepcopy(state), layers=list(layers),
                                width_in=width_in, height_in=height_in, dpi=dpi,
                                opts=copy.deepcopy(opts), transparent=transparent, fmt=fmt,
                                part=part, tight=tight, fields_as_image=fields_as_image))
        self._next()

    def _next(self):
        if self._busy or not self._queue:
            return
        job = self._queue.pop(0)
        self._busy = True
        threading.Thread(target=self._work, args=(job,), name="map-save", daemon=True).start()

    def _work(self, job):
        try:
            map_render.save(job["path"], job["state"], job["layers"], job["width_in"],
                            job["height_in"], job["dpi"], job["opts"],
                            transparent=job.get("transparent", False), fmt=job.get("fmt", ""),
                            part=job.get("part", "all"), tight=job.get("tight", False),
                            fields_as_image=job.get("fields_as_image", False))
            self._bridge.done.emit(job["path"], "")
        except Exception as exc:                  # noqa: BLE001 - reported in the status line
            traceback.print_exc()
            self._bridge.done.emit(job["path"], f"{exc.__class__.__name__}: {exc}")

    def _on_done(self, path, error):
        self._busy = False
        self.saved.emit(path, error)
        self._next()
