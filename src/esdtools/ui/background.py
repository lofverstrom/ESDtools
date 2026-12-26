"""
background.py

Slow work off the GUI thread, for jobs that aren't the Plot page's: opening
a data file (the Load Data page, Climate Analysis's Data page). While
xarray opens a file, which can take seconds for a large file or a set of
files, the window keeps redrawing and answering clicks.

    run(fn, on_done)          fn() on a thread of its own; then
                              on_done(result, error) on the GUI thread

The result comes back the same way as the Plot page's BackgroundJobs
(tools/map_workspace/workspace.py: a QObject's signal, queued, so the slot
runs on the GUI thread); that pattern is borrowed from there.

Reading the same file from two threads at once is still avoided: opening
goes through DatasetStore.open, which holds the store's lock, and xarray
keeps reads of NetCDF/HDF5 files behind its own global lock.
"""
from __future__ import annotations

import threading
from typing import Any, Callable, Set

from PySide6.QtCore import QObject, Qt, Signal


class _Bridge(QObject):
    # Borrowed from Plot Studio's workspace.py (_JobBridge / BackgroundJobs):
    # a signal emitted on the worker, delivered queued on the GUI thread.
    done = Signal(object)                        # (callback, result, error)


#: Bridges waiting for their job (kept here so nothing is collected early).
_pending: Set[_Bridge] = set()


def run(fn: Callable[[], Any], on_done: Callable[[Any, Any], None],
        name: str = "background") -> threading.Thread:
    """Run fn() on a new thread, then on_done(result, error) on the GUI
    thread (error is the exception, or None). Call from the GUI thread."""
    bridge = _Bridge()
    _pending.add(bridge)

    def deliver(item):
        _pending.discard(bridge)
        callback, result, error = item
        callback(result, error)

    bridge.done.connect(deliver, Qt.QueuedConnection)

    def job():
        try:
            result, error = fn(), None
        except Exception as exc:                  # noqa: BLE001 - handed back (shown there)
            result, error = None, exc
        bridge.done.emit((on_done, result, error))

    thread = threading.Thread(target=job, name=name, daemon=True)
    thread.start()
    return thread
