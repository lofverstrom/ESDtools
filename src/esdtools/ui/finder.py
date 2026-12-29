"""
finder.py

Find a setting: a search box at the top of each settings tab (Map,
Overlays, Figure, each layer). Typing shows only the boxes with a match,
opens them, lights the matching words, and says what was left out; Esc or
the clear button brings every box back as it was (folded or open).

The words searched are a box's heading, its labels and buttons, and their
help (tooltips), so "transparent" finds Opacity. Hidden settings (those
that don't apply now) are not searched.

    finder.attach(col, head, cards=lambda: folding.find_cards(col))

Qt only; the search text is not kept between sessions.
"""
from __future__ import annotations

import re
from typing import Callable, List, Optional

#: The words a match is lit with: the How to's highlighter yellow (help_pages),
#: dark words on it, in light and dark themes alike.
HIGHLIGHT = "#FFE066"
HIGHLIGHT_TEXT = "#1B2638"
#: The search box's words while empty.
PLACEHOLDER = "Find a setting (e.g. levels, opacity, title)"


def _plain(text: str) -> str:
    """`text` without HTML tags or entities, in lower case."""
    text = re.sub(r"<[^>]+>", " ", text or "")
    text = text.replace("&nbsp;", " ").replace("&amp;", "&")
    return text.replace("&", "").lower()


def _shown_in(widget, top) -> bool:
    """`widget` not hidden on its own, nor anything between it and `top`."""
    w = widget
    while w is not None and w is not top:
        try:
            if w.isHidden():
                return False
            w = w.parentWidget()
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            return True
    return True


def _words_of(card) -> list:
    """(widget, its words, its help) for each label and button in `card` that
    is not hidden (the heading first)."""
    from PySide6.QtWidgets import QAbstractButton, QComboBox, QLabel
    found = []
    head = getattr(card, "heading", None)
    if head is not None:
        found.append((head, _plain(head.text()), ""))
    content = getattr(card, "content", card)
    try:
        widgets = content.findChildren(QLabel) + content.findChildren(QAbstractButton) \
            + content.findChildren(QComboBox)
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        widgets = []
    for w in widgets:
        if not _shown_in(w, content):
            continue
        try:
            words = w.currentText() if isinstance(w, QComboBox) else w.text()
        except Exception:                      # noqa: BLE001
            words = ""
        try:
            tip = w.toolTip()
        except Exception:                      # noqa: BLE001
            tip = ""
        found.append((w, _plain(words), _plain(tip)))
    return found


class Finder:
    """A tab's search box, and what it hides and lights while searching."""

    def __init__(self, cards: Callable[[], list]):
        from PySide6.QtWidgets import QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget
        from esdtools.ui import studio_theme as T
        self.cards = cards
        #: That bar, and where the box sits in it (the Plot page moves the box
        #: into its deck while the tab is open, then back here: plot_page._place_search).
        self.bar = None
        self.bar_layout = None
        #: While searching: each card's (visible, folded) before, to put back.
        self._before: dict = {}
        #: The widgets lit now, with their own style sheets.
        self._lit: list = []
        self.box = QWidget()
        # (stays usable on a locked tab, as Fold all does: locks.set_panel_locked)
        self.box._fold_bar = True
        col = QVBoxLayout(self.box)
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(8)
        self.edit = _FindEdit(self.clear)
        self.edit.setFixedHeight(int(getattr(T, "CTRL_H", 30)))
        self.edit.setPlaceholderText(PLACEHOLDER)
        self.edit.setToolTip("Shows only the boxes with a setting that matches (its name or "
                             "its help). Esc or ✕ brings every box back.")
        self.edit.setClearButtonEnabled(True)
        try:
            from esdtools.ui import icons
            self.edit.addAction(icons.icon("search", T.MUTED, 14),
                                QLineEdit.LeadingPosition)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt, no icon)
            pass
        self.edit.textChanged.connect(lambda text: self.search(text))
        row.addWidget(self.edit, 1)
        col.addLayout(row)
        # What was found, and the boxes left out, on the line under it.
        self.count = QLabel("")
        self.count.setStyleSheet(T.LABEL_SMALL)
        self.count.setWordWrap(True)
        self.count.setVisible(False)
        col.addWidget(self.count)

    # -- searching -----------------------------------------------------------------
    def searching(self) -> bool:
        return bool(self._before)

    def search(self, text: str) -> None:
        """Only the boxes matching `text` (all words, in any order), opened."""
        words = [w for w in _plain(text).split() if w]
        self._unlight()
        if not words:
            self._put_back()
            return
        cards = [c for c in self.cards() if c is not None]
        if not self._before:
            self._before = {id(c): (c, not c.isHidden(), c.is_folded()) for c in cards}
        matches, boxes, missed = 0, 0, []
        for card in cards:
            if id(card) not in self._before:  # (a box made while searching)
                self._before[id(card)] = (card, not card.isHidden(), card.is_folded())
            if not self._before[id(card)][1]:
                continue                      # (hidden before: not for this layer)
            found = _words_of(card)
            text_all = " ".join(f"{a} {b}" for _w, a, b in found)
            hit = all(w in text_all for w in words)
            card.setVisible(hit)
            if not hit:
                missed.append(card.title() if hasattr(card, "title") else "")
                continue
            boxes += 1
            if card.is_foldable() and card.is_folded():
                card.set_folded(False)
            for w, own, _tip in found:
                if any(word in own for word in words):
                    self._light(w)
                    matches += 1
        if boxes:
            told = (f"{matches} match{'es' if matches != 1 else ''} in "
                    f"{boxes} box{'es' if boxes != 1 else ''}" if matches else
                    f"{boxes} box{'es' if boxes != 1 else ''} (a match in its help)")
        else:
            told = "No setting on this tab matches: try another word, or another tab"
        named = [m.capitalize() if m.isupper() else m for m in missed if m]
        if boxes and named:
            told += ". Not shown: " + ", ".join(named)
        self.count.setText(told + ".")
        self.count.setVisible(True)

    def clear(self) -> None:
        """Esc or ✕: every box back as it was."""
        if self.edit.text():
            self.edit.setText("")             # (textChanged: search(""))
        else:
            self.search("")

    def _put_back(self) -> None:
        for card, shown, folded in self._before.values():
            try:
                card.setVisible(shown)
                if card.is_foldable():
                    card.set_folded(folded)
            except RuntimeError:              # (deleted meanwhile)
                pass
        self._before = {}
        self.count.setVisible(False)

    # -- lighting the matches ------------------------------------------------------
    def _light(self, widget) -> None:
        try:
            own = widget.styleSheet()
            self._lit.append((widget, own))
            from PySide6.QtWidgets import QLabel
            if isinstance(widget, QLabel):
                widget.setStyleSheet(f"{own}; background: {HIGHLIGHT}; color: {HIGHLIGHT_TEXT}; "
                                     f"border-radius: 3px; padding: 0 3px;")
            else:
                # (a later rule of the same weight wins: the button's own border yields)
                widget.setStyleSheet(f"{own}\nQPushButton, QToolButton, QComboBox {{ "
                                     f"border: 2px solid {HIGHLIGHT}; }}")
        except Exception:                      # noqa: BLE001 - (a stand-in Qt, or deleted)
            pass

    def _unlight(self) -> None:
        for widget, own in self._lit:
            try:
                widget.setStyleSheet(own)
            except Exception:                  # noqa: BLE001 - (deleted meanwhile)
                pass
        self._lit = []


class _FindEdit:
    """(made in _make_edit: a QLineEdit whose Esc clears it)"""

    def __new__(cls, on_escape):
        return _make_edit(on_escape)


def _make_edit(on_escape):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QLineEdit

    class FindEdit(QLineEdit):
        def keyPressEvent(self, event):        # noqa: N802
            try:
                if event.key() == Qt.Key_Escape:
                    on_escape()
                    return
            except Exception:                  # noqa: BLE001
                pass
            super().keyPressEvent(event)

    return FindEdit()


def attach(col, head=None, cards: Optional[Callable[[], List]] = None) -> Optional[Finder]:
    """The search box in the tab's column `col`, under its top row `head`
    (or first); `cards`: () -> the tab's boxes now (they can change)."""
    if cards is None:
        from esdtools.ui import folding
        cards = (lambda: folding.find_cards(col))
    try:
        finder = Finder(cards)
    except Exception:                          # noqa: BLE001 - (a stand-in Qt): none
        return None
    at = 0
    try:
        for i in range(col.count()):
            item = col.itemAt(i)
            if item is not None and head is not None and item.layout() is head:
                at = i + 1
                break
        col.insertWidget(at, finder.box)
    except Exception:                          # noqa: BLE001
        return None
    # (once the tab is built: its column is put in its scroll area last)
    try:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: _pin_above_scroll(col, head, finder))
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        pass
    return finder


def _pin_above_scroll(col, head, finder) -> bool:
    """The tab's search box out of the scrolling column, into a bar of its own
    just above it: it stays at the top of the tab while the boxes scroll under
    it (the tab's top row, its name, Show and Lock, scrolls with the boxes).
    On the Plot page the box goes on into its deck (plot_page._place_search)
    and the bar is hidden. False (left where it is) when the column isn't in a
    scroll area laid out in a column. A dark line under the bar shows where
    the boxes go under it."""
    box = finder.box
    try:
        from PySide6.QtWidgets import QAbstractScrollArea, QFrame, QVBoxLayout, QWidget
        from esdtools.ui import theme as CT
        inner = col.parentWidget()
        scroll = inner
        while scroll is not None and not isinstance(scroll, QAbstractScrollArea):
            scroll = scroll.parentWidget()
        holder = scroll.parentWidget().layout() if scroll is not None else None
        at = holder.indexOf(scroll) if holder is not None else -1
        if at < 0 or not hasattr(holder, "insertWidget"):
            return False
        m = col.contentsMargins()
        bar = QWidget()
        bar.setObjectName("SettingsHead")
        outer = QVBoxLayout(bar)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        lay = QVBoxLayout()
        # As the column's sides, so the box stays where it was across.
        lay.setContentsMargins(m.left(), 6, m.right(), 8)
        lay.setSpacing(col.spacing())
        outer.addLayout(lay)
        # The bar's lower edge: a dark line, as the deck's, the boxes going under it.
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background: {CT.SIDEBAR_TOP}; border: none;")
        outer.addWidget(line)
        col.removeWidget(box)
        lay.addWidget(box)
        holder.insertWidget(at, bar)
        finder.bar, finder.bar_layout = bar, lay
        # A page with a deck (the Plot page) puts the open tab's box in it.
        page = bar.parentWidget()
        while page is not None and not hasattr(page, "_place_search"):
            page = page.parentWidget()
        if page is not None:
            page._place_search()
        return True
    except Exception:                          # noqa: BLE001 - (a stand-in Qt): left in place
        return False
