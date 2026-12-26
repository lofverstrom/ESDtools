"""
fonts.py

The font families offered for figure text (Settings page, colorbar labels):
matplotlib's generic families first, then every family it has found on this
computer.
"""
from __future__ import annotations

from typing import List, Optional

GENERIC = ("sans-serif", "serif", "monospace")
_cache: Optional[List[str]] = None


def families() -> List[str]:
    global _cache
    if _cache is None:
        try:
            from matplotlib import font_manager
            found = sorted({f.name for f in font_manager.fontManager.ttflist
                            if f.name and not f.name.startswith(".")}, key=str.lower)
        except Exception:                      # noqa: BLE001 - generic families still work
            found = []
        _cache = list(GENERIC) + [f for f in found if f not in GENERIC]
    return list(_cache)
