"""
memory.py

What Climate Analysis keeps between sessions: nothing, unless "Remember
settings between sessions" is on (Settings). That switch itself is always
kept, and so is the interface theme (shared with Plot Studio, in its own
settings). With the switch off, the app starts with every page at its
defaults, and what was kept before is cleared when it closes.

During a session everything is kept in memory as usual (the last folder a
file was opened from, for example); only what goes to disk depends on the
switch.
"""
from __future__ import annotations

import os
from typing import Any, Dict

from esdtools import SETTINGS_ORG

ORG, APP = SETTINGS_ORG, "ClimateAnalysis"
REMEMBER = "remember"

#: This session's values, whatever the switch says.
_session: Dict[str, Any] = {}


def _qs():
    from PySide6.QtCore import QSettings
    return QSettings(ORG, APP)


def _as_bool(value) -> bool:
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in ("1", "true", "yes", "on")


def remembering() -> bool:
    """Is "Remember settings between sessions" on? (Off unless switched on.)"""
    try:
        return _as_bool(_qs().value(REMEMBER, False))
    except Exception:                          # noqa: BLE001 - no settings: off
        return False


def set_remembering(on: bool) -> None:
    _qs().setValue(REMEMBER, bool(on))


def get(key: str, default: Any = None) -> Any:
    """This session's value, else the one kept from last time (only while
    remembering), else `default`."""
    if key in _session:
        return _session[key]
    if remembering():
        try:
            value = _qs().value(key, default)
            return default if value is None else value
        except Exception:                      # noqa: BLE001
            return default
    return default


def put(key: str, value: Any) -> None:
    """Keep `value` for this session; on disk too while remembering."""
    _session[key] = value
    if remembering():
        _qs().setValue(key, value)


def save_all(values: Dict[str, Any]) -> None:
    """At closing: write these (remembering) or clear what's kept (not)."""
    if remembering():
        qs = _qs()
        for key, value in {**_session, **values}.items():
            qs.setValue(key, value)
    else:
        forget()


def forget() -> None:
    """Clear everything kept on disk, except the switch itself."""
    try:
        qs = _qs()
        for key in list(qs.allKeys()):
            if key != REMEMBER:
                qs.remove(key)
    except Exception:                          # noqa: BLE001
        pass


def reset() -> None:
    """Everything back to the defaults: this session's values, what's kept,
    and the switch (off)."""
    _session.clear()
    forget()
    set_remembering(False)


def last_dir() -> str:
    return str(get("last_dir", "") or os.path.expanduser("~"))


def set_last_dir(folder: str) -> None:
    put("last_dir", folder)
