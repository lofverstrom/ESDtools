"""
quitting.py

What happens once Plot Studio's last window has closed, so nothing of it
stays behind using the computer:

1. Render processes (Projection Studio's map pools: ui/maps/map_canvas.py)
   are stopped, and any other child process this program started (and still
   running) is ended.
2. Open data files are closed (each window's DatasetStore closes its own as
   it closes; this catches any left), matplotlib's figures are let go, and
   Python's garbage collector runs once.
3. Worker threads get a few seconds to finish (a file being written, say).
   Threads still busy after that (a long calculation nobody is waiting for)
   would keep the program running, invisibly, until they end: so then the
   program ends at once (os._exit), after flushing its output.

Everything a person can lose (an unsaved plot) was asked about before the
windows closed; files are written before a window's close is accepted.

Borrowed: multiprocessing.active_children
(https://docs.python.org/3/library/multiprocessing.html#multiprocessing.active_children),
os._exit (https://docs.python.org/3/library/os.html#os._exit): "exit the
process ... without calling cleanup handlers", the documented way to end
without waiting for non-daemon threads.
"""
from __future__ import annotations

import gc
import os
import sys
import threading
import time
from typing import List

#: How long busy worker threads are waited for (seconds).
GRACE_S = 3.0


def tidy() -> List[str]:
    """Stop processes, close what's open, free memory (steps 1 and 2). What
    was done, for the log."""
    done: List[str] = []
    try:
        from esdtools.ui.maps import map_canvas
        n = map_canvas.stop_all_pools()
        if n:
            done.append(f"{n} render pool(s) stopped")
    except Exception:                          # noqa: BLE001 - quitting anyway
        pass
    try:
        import multiprocessing
        for child in multiprocessing.active_children():
            child.terminate()
            child.join(1.0)
            if child.is_alive():
                child.kill()
            done.append(f"process {child.pid} ended")
    except Exception:                          # noqa: BLE001
        pass
    try:
        from esdtools.core import data_model as dm
        closer = getattr(dm, "close_every_store", None)
        if closer is not None:
            closer()
    except Exception:                          # noqa: BLE001
        pass
    try:
        if "matplotlib.pyplot" in sys.modules:
            sys.modules["matplotlib.pyplot"].close("all")
    except Exception:                          # noqa: BLE001
        pass
    gc.collect()
    return done


def busy_threads() -> List[threading.Thread]:
    """Worker threads that would keep the program running."""
    me = threading.current_thread()
    return [t for t in threading.enumerate()
            if t is not me and t.is_alive() and not t.daemon]


def finish(code: int, grace: float = GRACE_S, exit_now=os._exit) -> int:
    """After the event loop: tidy up, wait a little for busy threads, and
    end at once if some are still busy (see the module). Returns `code`
    when the program can end the usual way."""
    tidy()
    deadline = time.monotonic() + max(0.0, grace)
    for t in busy_threads():
        t.join(max(0.0, deadline - time.monotonic()))
    if busy_threads():
        for stream in (sys.stdout, sys.stderr):
            try:
                stream.flush()
            except Exception:                  # noqa: BLE001
                pass
        exit_now(int(code or 0))
    return int(code or 0)
