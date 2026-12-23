"""
views.py

Saved views: maps you like, kept between sessions and exported together as
one script. The Views tab of a map workspace (the Plot page, Projection
Studio).

A view is a map state (projection, parameters, zoom, content) with a name.
They are kept with Projection Studio's settings ("session/pins"), so the
Plot page and Projection Studio share one list, and views saved in the old
Projection Studio window are all here.
"""
from __future__ import annotations

import copy
import json
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QSettings, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLineEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
    QWidget,
)

#: Where the views are kept (shared with Projection Studio).
SETTINGS = ("ProjectionStudio", "ProjectionStudio")
KEY = "session/pins"


def same_view(a: Dict[str, Any], b: Dict[str, Any]) -> bool:
    """The same map, whatever its name (or region label)."""
    def key(s):
        s = dict(s)
        for k in ("name", "region"):
            s.pop(k, None)
        content = dict(s.get("content") or {})
        content.pop("shapes", None)                # overlays live in the workspace
        content.pop("shapes_great_circle", None)
        s["content"] = content
        return json.dumps(s, sort_keys=True, default=str)
    return key(a) == key(b)


def load_views(normalize: Callable[[Dict[str, Any]], Dict[str, Any]]) -> List[Dict[str, Any]]:
    raw = QSettings(*SETTINGS).value(KEY)
    try:
        items = json.loads(raw) if raw else []
    except (TypeError, ValueError):
        items = []
    out = []
    for item in items if isinstance(items, list) else []:
        if isinstance(item, dict):
            try:
                name = item.get("name", "")
                st = normalize(item)
                st["name"] = name
                out.append(st)
            except Exception:                  # noqa: BLE001 - a broken view is left out
                continue
    return out


def storage_place() -> str:
    """Where the saved views are kept, as Qt keeps settings on this system:
    a .plist on macOS (~/Library/Preferences), the registry on Windows
    (HKEY_CURRENT_USER\\Software\\ProjectionStudio), an .ini/.conf file on
    Linux (~/.config)."""
    try:
        place = str(QSettings(*SETTINGS).fileName() or "")
    except Exception:                              # noqa: BLE001 - said in general then
        place = ""
    if not place:
        place = "Projection Studio's settings"
    return f"{place} (under {KEY})"


def storage_tip() -> str:
    return ("Saved views are kept between sessions, and shared with Projection Studio, "
            f"in {storage_place()}. Export saved views… writes them all to a Python "
            "script to keep elsewhere.")


def save_views(views: List[Dict[str, Any]]) -> None:
    QSettings(*SETTINGS).setValue(KEY, json.dumps(views, default=str))


class ViewCard(QFrame):
    """One saved view. Click to open it; rename it in place."""

    openRequested = Signal(object)
    removeRequested = Signal(object)
    updateRequested = Signal(object)
    renamed = Signal(object, str)

    def __init__(self, S, state: Dict[str, Any], parent=None):
        super().__init__(parent)
        C, T, pj = S.C, S.T, S.pj
        self.setObjectName("pin")
        self.setStyleSheet(T.PIN_CARD)
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(12, 10, 12, 10)
        lay.setSpacing(4)
        self.name = QLineEdit(state.get("name", ""))
        self.name.setPlaceholderText("Untitled view")
        self.name.setToolTip("Click to rename")
        self.name.setStyleSheet(
            f"QLineEdit {{ background: transparent; border: 1px solid transparent;"
            f" border-radius: 6px; padding: 2px 4px; color: {T.TEXT};"
            f" font-size: {T.UI_FS}px; font-weight: 600; }}"
            f"QLineEdit:hover {{ border-color: {T.BORDER}; }}"
            f"QLineEdit:focus {{ border-color: {T.ACCENT}; background: {T.FIELD}; }}")
        self.name.editingFinished.connect(
            lambda: self.renamed.emit(self, self.name.text().strip()))
        lay.addWidget(self.name)
        try:
            text = pj.summary(state["projection"], state["params"], state["zoom"])
        except Exception:                      # noqa: BLE001
            text = str(state.get("projection", ""))
        if state.get("region"):
            text += f"  ·  {state['region']}"
        info = C.label(text, T.LABEL_SMALL, wrap=True)
        info.setContentsMargins(5, 0, 0, 0)
        lay.addWidget(info)
        row = QHBoxLayout()
        row.setContentsMargins(0, 4, 0, 0)
        row.setSpacing(6)
        self.status = C.label("", f"color: {T.ACCENT_LIGHT}; font-size: 12px;")
        self.status.setContentsMargins(5, 0, 0, 0)
        row.addWidget(self.status, 1)
        self.update_btn = C.ghost_button(
            "Update", lambda: self.updateRequested.emit(self),
            "Overwrite this saved view with the map as it is now", height=28, pad_x=10)
        self.update_btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=10))
        C.fit_text(self.update_btn, 10)
        row.addWidget(self.update_btn)
        remove = C.ghost_button("Remove", lambda: self.removeRequested.emit(self), height=28)
        remove.setStyleSheet(T.DANGER_BUTTON)
        row.addWidget(remove)
        lay.addLayout(row)
        self.set_active(False, False)

    def set_active(self, active: bool, modified: bool):
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)
        self.status.setText("●  edited" if active and modified else
                            ("●  showing" if active else ""))
        self.update_btn.setVisible(active and modified)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.openRequested.emit(self)
        super().mousePressEvent(event)


class ViewsPanel(QWidget):
    """The Views tab. `current()` gives the map as it is now; opening a view
    emits `openRequested(state)`; `exportRequested` asks for the export
    window with the saved views chosen."""

    openRequested = Signal(object)
    exportRequested = Signal()
    message = Signal(str)

    def __init__(self, S, current: Callable[[], Dict[str, Any]], parent=None):
        super().__init__(parent)
        self.S = S
        self._current = current
        C, T = S.C, S.T
        self.views: List[Dict[str, Any]] = load_views(S.cg.normalize)
        self.active: Optional[int] = None
        self._last_removed = None
        self.cards: List[ViewCard] = []
        col = QVBoxLayout(self)
        col.setContentsMargins(4, 8, 4, 8)
        col.setSpacing(10)
        col.addWidget(C.label("Keep the maps you like and export them together. Saved views "
                              "are kept between sessions, and shared with Projection Studio.",
                              T.LABEL_SMALL, wrap=True))
        add = QPushButton("+   Save current view")
        add.setStyleSheet(T.ADD_BUTTON)
        add.setFixedHeight(46)
        add.setCursor(Qt.PointingHandCursor)
        add.setToolTip("Keep the map as it is now: projection, view and map content. "
                       + storage_tip())
        add.clicked.connect(self.save_current)
        col.addWidget(add)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self._rows = QVBoxLayout(inner)
        self._rows.setContentsMargins(0, 0, 4, 0)
        self._rows.setSpacing(8)
        self._rows.addStretch(1)
        scroll.setWidget(inner)
        col.addWidget(scroll, 1)
        self.empty = C.label("Nothing saved yet.\n\nFind a view you like, then save it "
                             "here.", T.LABEL_SMALL, wrap=True)
        self.empty.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._rows.insertWidget(0, self.empty)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.restore_btn = C.ghost_button("Restore removed", self.restore_removed,
                                          "Put back the view removed last")
        self.restore_btn.setVisible(False)
        row.addWidget(self.restore_btn)
        row.addStretch(1)
        self.export_btn = C.ghost_button("Export saved views",
                                         lambda: self.exportRequested.emit(),
                                         "All saved views as one Python script")
        row.addWidget(self.export_btn)
        col.addLayout(row)
        self._rebuild()

    # ------------------------------------------------------------------
    def _default_name(self, st: Dict[str, Any]) -> str:
        try:
            name = self.S.pj.spec_for(st["projection"]).label
        except Exception:                      # noqa: BLE001
            name = str(st.get("projection", "View"))
        if st.get("region"):
            name += f" · {st['region']}"
        taken = {v.get("name") for v in self.views}
        if name not in taken:
            return name
        n = 2
        while f"{name} {n}" in taken:
            n += 1
        return f"{name} {n}"

    def _now(self) -> Dict[str, Any]:
        st = copy.deepcopy(self._current())
        st.pop("name", None)
        return st

    def default_name(self) -> str:
        """The name the map as it is now would be saved under."""
        return self._default_name(self._now())

    def save_current(self, name: Optional[str] = None):
        st = self._now()
        st["name"] = (name or "").strip() or self._default_name(st)
        self.views.append(st)
        self.active = len(self.views) - 1
        self._changed()
        self.message.emit(f"Saved “{st['name']}”.")

    def _rebuild(self):
        for card in self.cards:
            self._rows.removeWidget(card)
            card.deleteLater()
        self.cards = []
        for st in self.views:
            card = ViewCard(self.S, st)
            card.openRequested.connect(self._open)
            card.removeRequested.connect(self._remove)
            card.updateRequested.connect(self._update)
            card.renamed.connect(self._rename)
            self._rows.insertWidget(self._rows.count() - 1, card)
            self.cards.append(card)
        self.empty.setVisible(not self.views)
        self.export_btn.setEnabled(bool(self.views))
        self.refresh()

    def _changed(self):
        save_views(self.views)
        self._rebuild()
        hook = getattr(self, "changed_views", None)     # the Map tab's Saved views card
        if callable(hook):
            hook()

    def refresh(self, current: Optional[Dict[str, Any]] = None):
        """Mark the view showing (and whether the map has moved on from it)."""
        if current is None:
            try:
                current = self._current()
            except Exception:                  # noqa: BLE001 - no map yet
                return
        for i, card in enumerate(self.cards):
            active = i == self.active
            card.set_active(active, active and not same_view(self.views[i], current))

    def _index(self, card) -> int:
        return self.cards.index(card) if card in self.cards else -1

    def _open(self, card):
        i = self._index(card)
        if i < 0:
            return
        self.active = i
        st = copy.deepcopy(self.views[i])
        st.pop("name", None)
        self.openRequested.emit(st)
        self.refresh()

    def _update(self, card):
        i = self._index(card)
        if i < 0:
            return
        name = self.views[i].get("name", "")
        self.views[i] = self._now()
        self.views[i]["name"] = name
        self._changed()
        self.message.emit(f"Updated “{name}”.")

    def _rename(self, card, text: str):
        i = self._index(card)
        if i >= 0 and text and self.views[i].get("name") != text:
            self.views[i]["name"] = text
            save_views(self.views)
            hook = getattr(self, "changed_views", None)
            if callable(hook):
                hook()

    def rename_view(self, index: int, name: str) -> bool:
        """Give saved view `index` a new name (blank: left as it is)."""
        name = (name or "").strip()
        if not (0 <= index < len(self.views)) or not name:
            return False
        if self.views[index].get("name") != name:
            self.views[index]["name"] = name
            self._changed()
        return True

    def _remove(self, card):
        i = self._index(card)
        if i < 0:
            return
        removed = self.views.pop(i)
        if self.active == i:
            self.active = None
        elif self.active is not None and self.active > i:
            self.active -= 1
        self._last_removed = (i, removed)
        save_views(self.views)
        # Later: this runs inside the card's own click handler.
        QTimer.singleShot(0, self._rebuild)
        self.restore_btn.setVisible(True)
        self.message.emit(f"Removed “{removed.get('name', '')}”. Restore removed puts it "
                          "back.")

    def restore_removed(self):
        if not self._last_removed:
            return
        i, st = self._last_removed
        self.views.insert(min(i, len(self.views)), st)
        self._last_removed = None
        self.restore_btn.setVisible(False)
        self._changed()
