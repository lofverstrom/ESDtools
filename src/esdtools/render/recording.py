"""
recording.py

Recording what is drawn, for "Save plot... as Python" (export_code.py):
build_figure switches it on, and each drawing step notes what it drew.

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import threading as _threading
from typing import Any, Dict, Optional


_REC = _threading.local()


def _rec(entry: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Note what was just drawn, when build_figure was asked to record."""
    log = getattr(_REC, "log", None)
    if log is None:
        return None
    log.append(entry)
    return entry
