"""
startup.py

A quick start: the window first, the heavy libraries after.

    warm_up()            import the data and drawing libraries on a thread,
                         once the window is showing (see WARM_UP)
    report_when_shown()  how long the window took to appear (and, asked to,
                         quit), for measuring startup:

        ESDTOOLS_STARTUP=report  python main.py     prints the time
        ESDTOOLS_STARTUP=quit    python main.py     prints it and quits
        ESDTOOLS_STARTUP=quit    python -X importtime main.py 2> imports.txt
                                       ... with every import's cost

The window shows only the Load Data page at first; the other pages are made
when first opened (app/pages.py). Opening a file needs xarray and netCDF4,
and the Plot page matplotlib and Cartopy (with PROJ and GEOS): imported here
on a thread a moment after the window appears, they are ready by the time
they are needed, without holding the window up. A Python import made twice
is made once (the second finds it in sys.modules), so nothing is lost if the
page is opened first.

Before the window shows, not even numpy is imported (core/lazy.py: a module
imported the first time it is used), nor the Pre-process steps or the
drawing code; outside plug-ins are looked for the full way only when some
installed package declares them (core/plugins.py).

Only libraries without Qt are imported on the thread: Qt's widgets belong
to the main thread. ESDTOOLS_NO_WARMUP=1 turns it off.

Borrowed: importing in a background thread is safe in Python 3 (imports
take a per-module lock: https://docs.python.org/3/library/importlib.html,
"import lock"); the timing is time.perf_counter's.
"""
from __future__ import annotations

import importlib
import os
import sys
import threading
import time
from typing import List, Optional

#: When main.py (or python -m esdtools) started, if it said.
T0_ENV = "ESDTOOLS_T0"

#: What the warm-up imports, in order: the data libraries first (opening a
#: file comes first), then the drawing ones and Plot Studio's own
#: Qt-free drawing modules. A library that isn't installed is skipped.
WARM_UP = (
    "numpy", "xarray", "netCDF4", "xarray.backends.netCDF4_", "cftime",
    "matplotlib", "matplotlib.figure", "matplotlib.backends.backend_agg",
    "matplotlib.contour", "matplotlib.collections", "matplotlib.tri",
    "shapely.geometry", "cartopy.crs", "cartopy.feature",
    "esdtools.render.map_render", "esdtools.maps.codegen",
)
#: How long after the window shows the warm-up starts (milliseconds): the
#: window draws itself first.
WARM_UP_DELAY_MS = 400

_state = {"thread": None, "done": [], "failed": []}


def started_at() -> float:
    """time.time() when the program started (main.py notes it), or now."""
    try:
        return float(os.environ.get(T0_ENV, ""))
    except ValueError:
        return time.time()


#: While the warm-up runs, Python hands the interpreter back and forth
#: between threads this often (seconds; its own default is 0.005): the window
#: gets its turn sooner while a library imports in the background.
WARM_UP_SWITCH = 0.001
#: A pause between two imports (seconds), for the window's events.
WARM_UP_PAUSE = 0.03


def _warm(names: List[str]) -> None:
    before = sys.getswitchinterval()
    sys.setswitchinterval(min(before, WARM_UP_SWITCH))
    try:
        for name in names:
            try:
                importlib.import_module(name)
                _state["done"].append(name)
            except Exception:                  # noqa: BLE001 - not installed: imported later, or never
                _state["failed"].append(name)
            time.sleep(WARM_UP_PAUSE)
    finally:
        sys.setswitchinterval(before)


def warm_up(names=WARM_UP) -> Optional[threading.Thread]:
    """Import `names` on a background thread (once); None when turned off."""
    if os.environ.get("ESDTOOLS_NO_WARMUP"):
        return None
    if _state["thread"] is not None:
        return _state["thread"]
    t = threading.Thread(target=_warm, args=(list(names),), name="warm-up", daemon=True)
    _state["thread"] = t
    t.start()
    return t


def warmed() -> List[str]:
    """What the warm-up has imported so far."""
    return list(_state["done"])


def schedule(app_or_window) -> None:
    """After the window shows: the warm-up, and the startup report if asked."""
    from PySide6.QtCore import QTimer
    QTimer.singleShot(WARM_UP_DELAY_MS, warm_up)
    mode = os.environ.get("ESDTOOLS_STARTUP", "").lower()
    if mode in ("report", "quit"):
        QTimer.singleShot(0, lambda: report_when_shown(mode == "quit"))


def report_when_shown(quit_after: bool = False) -> float:
    """Print how long the window took to appear; quit when asked."""
    seconds = time.time() - started_at()
    heavy = [m for m in ("matplotlib", "cartopy", "xarray", "netCDF4", "scipy")
             if m in sys.modules]
    print(f"Plot Studio: window shown {seconds:.2f} s after start "
          f"(already imported: {', '.join(heavy) or 'none of the heavy libraries'})",
          file=sys.stderr)
    if quit_after:
        from PySide6.QtWidgets import QApplication
        app = QApplication.instance()
        if app is not None:
            app.quit()
    return seconds
