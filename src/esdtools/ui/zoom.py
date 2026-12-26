"""
zoom.py

Interface zoom: every button, menu, text and icon of Plot Studio drawn
larger (or smaller), for reading at a distance, for low vision, or when
showing the tool to a room. Ctrl/⌘ + and − step through ZOOM_STEPS,
Ctrl/⌘ 0 goes back to 100 % (the window's shortcuts); Settings ›
Appearance › Interface zoom chooses one directly.

Qt scales a whole interface evenly only when it starts (the QT_SCALE_FACTOR
environment variable, read when the QApplication is made): changing the
font sizes of a running window would leave the many controls of a fixed
size cut off. So a new zoom is kept as a preference and used from the next
start; "Restart now" (the window's restart_keeping_plot) does that at once
and brings the plot back as it was.

No Qt is imported here, so main() can call apply_at_startup() before the
QApplication exists.
"""
from __future__ import annotations

import os
from typing import Optional

#: The zoom levels, in percent, that Ctrl/⌘ + and − step through.
ZOOM_STEPS = (80, 90, 100, 110, 125, 150, 175, 200)
DEFAULT = 100
PREF = "ui_zoom"
ENV = "QT_SCALE_FACTOR"

#: The zoom this run was started with (apply_at_startup); None before.
APPLIED: Optional[int] = None
#: QT_SCALE_FACTOR as it was before apply_at_startup (set by the user: kept).
_USER_ENV: Optional[str] = None


def clamp(percent) -> int:
    try:
        value = int(round(float(percent)))
    except (TypeError, ValueError):
        return DEFAULT
    return max(ZOOM_STEPS[0], min(ZOOM_STEPS[-1], value))


def saved() -> int:
    """The zoom chosen (the preference), in percent."""
    from esdtools.app import app_settings as prefs
    return clamp(prefs.get(PREF))


def save(percent: int) -> int:
    from esdtools.app import app_settings as prefs
    value = clamp(percent)
    prefs.put(PREF, value)
    return value


def step(percent: int, direction: int) -> int:
    """The next zoom level up (direction > 0) or down from `percent`; 100 % for 0."""
    if direction == 0:
        return DEFAULT
    percent = clamp(percent)
    if direction > 0:
        return next((z for z in ZOOM_STEPS if z > percent), ZOOM_STEPS[-1])
    return next((z for z in reversed(ZOOM_STEPS) if z < percent), ZOOM_STEPS[0])


def apply_at_startup() -> int:
    """Set QT_SCALE_FACTOR from the saved zoom; call before the QApplication
    is made. A QT_SCALE_FACTOR already set (by the user, in the shell) wins.
    Returns the zoom in effect, in percent."""
    global APPLIED, _USER_ENV
    _USER_ENV = os.environ.get(ENV)
    if _USER_ENV:
        try:
            APPLIED = clamp(float(_USER_ENV) * 100)
        except ValueError:
            APPLIED = DEFAULT
        return APPLIED
    try:
        APPLIED = saved()
    except Exception:                              # noqa: BLE001 - no settings: 100 %
        APPLIED = DEFAULT
    if APPLIED != DEFAULT:
        os.environ[ENV] = f"{APPLIED / 100.0:g}"
    return APPLIED


def for_restart() -> None:
    """Before starting Plot Studio again: let the new run read the zoom
    preference afresh (not this run's QT_SCALE_FACTOR, which it inherits)."""
    if not _USER_ENV:
        os.environ.pop(ENV, None)


def in_effect() -> int:
    return APPLIED if APPLIED is not None else DEFAULT


def label(percent: int) -> str:
    return f"{clamp(percent)} %"
