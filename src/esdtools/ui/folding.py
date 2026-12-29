"""
folding.py

Foldable cards (Settings › Plot page › Cards). Open (the classic way):
every box on the Map, Overlays, Figure and layer tabs shows all it has.
Foldable: a click on a box's heading folds it to that one line (its title
and a short summary of what it is set to; its Reset and Show buttons are
hidden until it is opened, so nothing is reset unseen), and
"Fold all" (then "Unfold all") at the top of the tab does every box at once.

Which boxes are folded is remembered for each kind of tab (the Map tab,
a filled layer's tab, a vector layer's ...), so a new layer's tab opens
the way the last one of its kind was left.

    group = folding.attach("layer:filled", panel.col, summaries=fn)

`attach` finds the tab's cards (controls.Card with a heading), puts the
Fold all / Unfold all button in the tab's top row, and follows the setting;
and puts Find a setting (ui/finder.py) under that row.
"""
from __future__ import annotations

import weakref
from typing import Callable, Dict, List, Optional

from PySide6.QtWidgets import QHBoxLayout, QWidget

#: The preference (core/settings.py): "open" | "fold".
PREF = "cards"
OPEN, FOLD = "open", "fold"

#: Every tab's group, to follow the setting when it changes.
_GROUPS: List["weakref.ref"] = []


def mode() -> str:
    try:
        from esdtools.core import settings as prefs
        return FOLD if str(prefs.get(PREF)) == FOLD else OPEN
    except Exception:                          # noqa: BLE001 - (no settings): open
        return OPEN


def foldable() -> bool:
    return mode() == FOLD


def set_mode(value: str) -> None:
    """The setting changed: every tab follows it."""
    for ref in list(_GROUPS):
        group = ref()
        if group is None:
            _GROUPS.remove(ref)
            continue
        group.apply()


# ---------------------------------------------------------------------------
# What is folded, kept between sessions
# ---------------------------------------------------------------------------
def _qs():
    from PySide6.QtCore import QSettings
    from esdtools import SETTINGS_ID
    return QSettings(*SETTINGS_ID)


def _key(kind: str, title: str) -> str:
    safe = "".join(ch if ch.isalnum() else "_" for ch in title.lower()).strip("_")
    return f"cards_folded/{kind}/{safe or 'card'}"


#: This session's choices (also written to the settings, read back first).
_MEMORY: Dict[str, bool] = {}


def is_folded(kind: str, title: str) -> bool:
    key = _key(kind, title)
    if key in _MEMORY:
        return _MEMORY[key]
    try:
        value = _qs().value(key, False)
        on = value if isinstance(value, bool) else str(value).lower() in ("1", "true")
    except Exception:                          # noqa: BLE001
        on = False
    _MEMORY[key] = on
    return on


def remember(kind: str, title: str, folded: bool) -> None:
    key = _key(kind, title)
    _MEMORY[key] = bool(folded)
    try:
        _qs().setValue(key, bool(folded))
    except Exception:                          # noqa: BLE001 - kept for this session
        pass


# ---------------------------------------------------------------------------
# One tab's cards
# ---------------------------------------------------------------------------
def find_cards(layout, depth: int = 3) -> list:
    """The cards with a heading in `layout`, in order (looking a few levels
    into plain widgets that hold more, not into the cards themselves)."""
    from esdtools.ui.controls import Card
    found = []
    if layout is None or depth < 0:
        return found
    try:
        n = layout.count()
    except Exception:                          # noqa: BLE001
        return found
    for i in range(n):
        item = layout.itemAt(i)
        if item is None:
            continue
        w = item.widget()
        if isinstance(w, Card):
            if w.can_fold():
                found.append(w)
            continue
        sub = item.layout() if w is None else (w.layout() if hasattr(w, "layout") else None)
        if sub is not None:
            found += find_cards(sub, depth - 1)
    return found


#: The one button at the top of a tab: its words for folding and opening all.
FOLD_ALL, UNFOLD_ALL = "Fold all", "Unfold all"


class FoldGroup:
    """A tab's cards, folding together, and its Fold all / Unfold all button."""

    def __init__(self, kind: str, cards: list, toggle=None, bar: Optional[QWidget] = None,
                 summaries: Optional[Callable[[str], str]] = None):
        self.kind = kind
        self.cards = list(cards)
        self.toggle = toggle
        #: What shows only while cards can fold: the button (or its row).
        self.bar = bar if bar is not None else toggle
        self.summaries = summaries
        for card in self.cards:
            if summaries is not None and card.summary_fn is None:
                card.summary_fn = (lambda c=card: summaries(c.title()))
            card.foldToggled.connect(lambda on, c=card: self._toggled(c, on))
        if toggle is not None:
            toggle.clicked.connect(lambda _c=False: self.fold_all(not self.all_folded()))
        self.apply()

    def add(self, card) -> None:
        """A card made after the tab (the Plot page's Caption): folding with the rest."""
        if card in self.cards:
            return
        self.cards.append(card)
        if self.summaries is not None and card.summary_fn is None:
            card.summary_fn = (lambda c=card: self.summaries(c.title()))
        card.foldToggled.connect(lambda on, c=card: self._toggled(c, on))
        on = foldable()
        card.set_foldable(on)
        if on:
            card.set_folded(is_folded(self.kind, card.title()))
        self._show_toggle()

    def _toggled(self, card, on: bool) -> None:
        remember(self.kind, card.title(), on)
        self._show_toggle()

    def all_folded(self) -> bool:
        cards = [c for c in self.cards if c.is_foldable()]
        return bool(cards) and all(c.is_folded() for c in cards)

    def _show_toggle(self) -> None:
        if self.toggle is not None:
            folded = self.all_folded()
            self.toggle.setText(UNFOLD_ALL if folded else FOLD_ALL)
            self.toggle.setToolTip("Open every box on this tab" if folded else
                                   "Fold every box on this tab to its heading")

    def apply(self) -> None:
        """Follow the setting: foldable, as each card was left; or all open."""
        on = foldable()
        if self.bar is not None:
            self.bar.setVisible(on)
        for card in self.cards:
            card.set_foldable(on)
            if on:
                card.set_folded(is_folded(self.kind, card.title()))
        self._show_toggle()

    def fold_all(self, folded: bool = True) -> None:
        for card in self.cards:
            if card.is_foldable():
                card.set_folded(folded)
                remember(self.kind, card.title(), folded)
        self._show_toggle()

    def refresh(self) -> None:
        """The summaries again (the settings changed)."""
        for card in self.cards:
            card.refresh_summary()


def make_toggle():
    """Fold all / Unfold all: one button, as wide for either words (nothing
    beside it moves when they change)."""
    from esdtools.ui import controls as C
    from esdtools.ui import studio_theme as T
    btn = C.ghost_button(FOLD_ALL, None, "", height=28, pad_x=12)
    btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=12))
    try:
        from PySide6.QtGui import QFont, QFontMetrics
        font = QFont(btn.font())
        font.setPixelSize(int(T.BUTTON_FS))
        fm = QFontMetrics(font)
        wide = max(int(fm.horizontalAdvance(t)) for t in (FOLD_ALL, UNFOLD_ALL))
        btn.setFixedWidth(wide + 2 * 12 + 8)
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        pass
    return btn


def _first_card_at(col) -> int:
    """Where the first card is in `col` (or holds one): the button goes there."""
    try:
        for i in range(col.count()):
            item = col.itemAt(i)
            w = item.widget() if item is not None else None
            sub = item.layout() if (item is not None and w is None) else \
                (w.layout() if w is not None and hasattr(w, "layout") else None)
            from esdtools.ui.controls import Card
            if isinstance(w, Card) or (sub is not None and find_cards(sub)):
                return i
    except Exception:                          # noqa: BLE001
        pass
    return 0


def attach(kind: str, col, summaries: Optional[Callable[[str], str]] = None,
           head=None) -> FoldGroup:
    """Make the cards in the tab's column `col` foldable (when the setting
    says so), with the Fold all / Unfold all button at the right of the
    tab's top row `head` (or on a row of its own above the first card)."""
    from PySide6.QtCore import Qt
    cards = find_cards(col)
    toggle = make_toggle()
    bar = None
    try:
        if head is not None:
            head.addWidget(toggle, 0, Qt.AlignTop)
        else:
            bar = QWidget()
            row = QHBoxLayout(bar)
            row.setContentsMargins(0, 0, 0, 0)
            row.addStretch(1)
            row.addWidget(toggle)
            col.insertWidget(_first_card_at(col), bar)
    except Exception:                          # noqa: BLE001 - no button then
        toggle = bar = None
    group = FoldGroup(kind, cards, toggle, bar, summaries)
    _GROUPS.append(weakref.ref(group))
    # Find a setting (ui/finder.py): the search box under the tab's top row,
    # searching the tab's boxes as they are then (a layer's change with its type).
    from esdtools.ui import finder
    group.finder = finder.attach(col, head, cards=lambda: find_cards(col))
    return group
