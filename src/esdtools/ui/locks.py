"""
locks.py

Lock map / Lock overlays / Lock figure / Lock layer: a button beside Fold
all at the top of each settings tab (and a right-click on the tab's button
in the deck above). Locked, a tab's settings can't be changed (greyed; Fold
all and the lock itself still work) and a padlock shows on its deck
buttons. The Map's lock also keeps the view as it is (dragging and
zooming on the map leave it).

    btn = lock_button("Lock layer", tip)   # every tab's the same width (LOCK_W)
    set_panel_locked(panel, on)            # greys everything but the head row

Qt only; nothing kept between sessions (a plot opened again starts unlocked).
"""
from __future__ import annotations

from typing import Any

#: Every lock button's words (their width is the widest's, so a tab's
#: buttons never move as the tabs change).
WORDS = ("Lock map", "Lock overlays", "Lock figure", "Lock layer")
#: Room for the padlock beside the words.
ICON_W = 15


def lock_width() -> int:
    """The lock buttons' one width: the widest words at the buttons' size,
    the padlock and padding."""
    from esdtools.ui import studio_theme as T
    try:
        from PySide6.QtGui import QFont, QFontMetrics
        font = QFont()
        font.setPixelSize(int(T.BUTTON_FS))
        font.setWeight(QFont.DemiBold)          # (on: bold)
        fm = QFontMetrics(font)
        wide = max(int(fm.horizontalAdvance(w)) for w in WORDS)
        if wide > 0:
            return wide + ICON_W + 6 + 2 * 10 + 6
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        pass
    return 150


def lock_button(text: str, tip: str):
    """A Lock … toggle at the buttons' size (as Fold all), the padlock
    before the words, LOCK width."""
    from PySide6.QtWidgets import QSizePolicy
    from esdtools.ui import controls as C
    from esdtools.ui import studio_theme as T
    chip = C.ToggleChip(text, False, tip, height=28)
    chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    chip.setFixedWidth(lock_width())
    try:
        from PySide6.QtCore import QSize
        from esdtools.ui import icons
        chip.setIcon(icons.icon("lock", T.TEXT, ICON_W))
        chip.setIconSize(QSize(ICON_W, ICON_W))
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        pass
    return chip


def set_panel_locked(panel: Any, on: bool) -> None:
    """Every setting on `panel` greyed (on) or free again, but its head row
    (the tab's name, Fold all, the lock)."""
    col = panel.__dict__.get("col")
    head = panel.__dict__.get("_head_row")
    panel._locked = bool(on)
    if col is None:
        return
    for i in range(col.count()):
        item = col.itemAt(i)
        if item is None:
            continue
        lay = item.layout()
        if lay is not None and lay is head:
            continue
        w = item.widget()
        if w is not None:
            if getattr(w, "_fold_bar", False):
                continue
            w.setEnabled(not on)
        elif lay is not None:
            for k in range(lay.count()):
                sub = lay.itemAt(k).widget() if lay.itemAt(k) is not None else None
                if sub is not None:
                    sub.setEnabled(not on)


def is_locked(panel: Any) -> bool:
    # (its __dict__: a layer's tab built later must not be built by asking)
    return bool(getattr(panel, "__dict__", {}).get("_locked", False))
