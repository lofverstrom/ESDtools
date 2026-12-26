"""
prefs.py

Sketch Studio's settings between sessions (QSettings "ESD tools" /
"SketchStudio"): the new page's size and grid, snapping, the export's scale
and what it covers, the recent files and the last folder.
"""
from __future__ import annotations

from typing import Any, Dict, List

from esdtools import SETTINGS_ORG

ORG, APP = SETTINGS_ORG, "SketchStudio"
DEFAULTS: Dict[str, Any] = {
    "page_w": 1280,
    "page_h": 720,
    "grid": 20,
    "snap": True,
    "show_grid": True,
    "export_scale": 2,
    "export_region": "drawing",          # drawing | page
    "reopen_last": False,
    "last_folder": "",
    "recent": "",                        # paths, separated by "\n"
}
_session: Dict[str, Any] = {}


def _qs():
    from PySide6.QtCore import QSettings
    return QSettings(ORG, APP)


def get(key: str) -> Any:
    default = DEFAULTS[key]
    if key in _session:
        return _session[key]
    try:
        value = _qs().value(key, default)
    except Exception:                          # noqa: BLE001 - no settings store
        return default
    try:
        if isinstance(default, bool):
            return value if isinstance(value, bool) else str(value).lower() in ("1", "true",
                                                                                "yes")
        if isinstance(default, int):
            return int(float(value))
        if isinstance(default, float):
            return float(value)
    except (TypeError, ValueError):
        return default
    return value if value is not None else default


def put(key: str, value: Any) -> None:
    _session[key] = value
    try:
        _qs().setValue(key, value)
    except Exception:                          # noqa: BLE001
        pass


def recent() -> List[str]:
    text = get("recent") or ""
    return [p for p in str(text).split("\n") if p]


def add_recent(path: str, most: int = 8) -> None:
    items = [path] + [p for p in recent() if p != path]
    put("recent", "\n".join(items[:most]))


def reset() -> None:
    _session.clear()
    try:
        _qs().clear()
    except Exception:                          # noqa: BLE001
        pass
