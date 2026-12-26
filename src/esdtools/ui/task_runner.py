"""
task_runner.py

Runs one long job (a movie, a data export) on a worker thread, with
progress and a Cancel, for the Movie and Export data pages. The job is a
function fn(progress, cancelled) -> result; its progress and its end come
back on the GUI thread as signals.
"""
from __future__ import annotations

import threading
import traceback
from typing import Callable

from PySide6.QtCore import QObject, Signal


class TaskRunner(QObject):
    progress = Signal(int, int, str)          # done, total, what
    finished = Signal(object, object)         # result, error (an exception or None)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._cancel = threading.Event()
        self._running = False

    @property
    def running(self) -> bool:
        return self._running

    def start(self, fn: Callable) -> bool:
        if self._running:
            return False
        self._cancel.clear()
        self._running = True
        threading.Thread(target=self._work, args=(fn,), name="task", daemon=True).start()
        return True

    def cancel(self) -> None:
        self._cancel.set()

    def _work(self, fn):
        try:
            result = fn(lambda done, total, what="": self.progress.emit(int(done), int(total),
                                                                         str(what)),
                        self._cancel.is_set)
            error = None
        except Exception as exc:              # noqa: BLE001 - handed to the page
            traceback.print_exc()
            result, error = None, exc
        self._running = False
        self.finished.emit(result, error)
