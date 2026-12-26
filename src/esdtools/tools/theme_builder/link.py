"""
link.py

Theme Builder as a plug-in of the other apps: their Settings pages have a
"Theme Builder…" button next to the Interface theme list. It opens Theme
Builder in a window of its own (plugin_host.py, theme_plugin.py) on the
current theme; when "Use this theme" is clicked there, the app lists the new
theme, selects it, and says it is used from the next start.
"""
from __future__ import annotations

import os
from typing import Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QComboBox, QGridLayout, QLabel, QWidget

from esdtools.ui import theme as T


def fill_theme_combo(box: QComboBox, current: Optional[str] = None,
                     grouped: bool = False) -> None:
    """Every theme (built-in and installed) in `box`, `current` selected."""
    T.load_user_themes()
    blocked = box.blockSignals(True)
    box.clear()
    if grouped:
        light = [k for k, (_n, _t, s) in T.THEMES.items() if s is None or s.get("light")]
        dark = [k for k in T.THEMES if k not in light]
        groups = (("Light", light), ("Dark", dark))
    else:
        groups = (("", list(T.THEMES)),)
    for heading, keys in groups:
        if heading:
            box.addItem(heading)
            item = box.model().item(box.count() - 1)
            if item is not None:
                item.setEnabled(False)
        for key in keys:
            name, note, _spec = T.THEMES[key]
            box.addItem(f"{name}  —  {note}" if note else name, key)
    if current is not None:
        box.setCurrentIndex(max(0, box.findData(current)))
    box.blockSignals(blocked)


DEFAULT_THEME = "afterglow"


class ThemePicker(QWidget):
    """The interface theme, in two lists: the built-in themes, and yours
    (made with Theme Builder), with Delete for yours and where they are kept.
    `changed(key)`: a theme was picked (or the one in use was deleted)."""

    changed = Signal(str)
    message = Signal(str)

    def __init__(self, current: Optional[str] = None, parent=None):
        super().__init__(parent)
        from esdtools.ui.widgets import DangerButton, GhostButton
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        self.builtin = QComboBox()
        self.user = QComboBox()
        for box in (self.builtin, self.user):
            box.setFixedHeight(T.CTRL_H)
            box.setMinimumWidth(300)
            box.setMaxVisibleItems(18)
        self.builtin.setToolTip("The themes that come with Plot Studio")
        self.user.setToolTip("Themes made with Theme Builder (a light and a dark version each)")
        for row, (text, box) in enumerate((("Built-in", self.builtin), ("Yours", self.user))):
            label = QLabel(text)
            label.setObjectName("FieldLabel")
            grid.addWidget(label, row, 0)
            grid.addWidget(box, row, 1)
        self.delete_btn = DangerButton("Delete", "trash")
        self.delete_btn.setToolTip("Delete this theme (both its versions)")
        self.delete_btn.clicked.connect(self._delete)
        grid.addWidget(self.delete_btn, 1, 2)
        self.folder_btn = GhostButton("Show folder", "folder")
        self.folder_btn.clicked.connect(self._show_folder)
        grid.addWidget(self.folder_btn, 1, 3)
        from esdtools.core import theme_spec as ts
        self.where = QLabel(f"Your themes are kept in {ts.theme_dir()}")
        self.where.setObjectName("Muted")
        self.where.setWordWrap(True)
        self.where.setTextInteractionFlags(Qt.TextSelectableByMouse)
        grid.addWidget(self.where, 2, 1, 1, 3)
        grid.setColumnStretch(4, 1)
        self.builtin.currentIndexChanged.connect(lambda _i: self._picked(self.builtin))
        self.user.currentIndexChanged.connect(lambda _i: self._picked(self.user))
        self._key = ""
        self.refresh(current)

    # -- the lists --------------------------------------------------------------
    def refresh(self, current: Optional[str] = None):
        """Fill both lists again (a theme added or deleted); `current` picked."""
        T.load_user_themes()
        current = current if current is not None else self._key
        for box in (self.builtin, self.user):
            box.blockSignals(True)
            box.clear()
        self.builtin.addItem("— one of yours, below —", None)
        light = [k for k, (_n, _t, sp) in T.THEMES.items()
                 if not k.startswith("user:") and (sp is None or sp.get("light"))]
        dark = [k for k in T.THEMES if not k.startswith("user:") and k not in light]
        for heading, keys in (("Light", light), ("Dark", dark)):
            self.builtin.addItem(heading)
            item = self.builtin.model().item(self.builtin.count() - 1)
            if item is not None:
                item.setEnabled(False)
            for key in keys:
                name, note, _spec = T.THEMES[key]
                self.builtin.addItem(f"   {name}  —  {note}" if note else f"   {name}", key)
        mine = [k for k in T.THEMES if k.startswith("user:")]
        self.user.addItem("— a built-in one, above —" if mine else
                          "None yet: make one with Theme Builder", None)
        for key in mine:
            self.user.addItem(T.THEMES[key][0], key)
        self.user.setEnabled(bool(mine))
        for box in (self.builtin, self.user):
            box.blockSignals(False)
        self.set_value(current or DEFAULT_THEME)

    def value(self) -> str:
        return self._key

    currentData = value                         # as a combo box's, for callers

    def set_value(self, key: str):
        """Show `key` picked (without telling anyone)."""
        self._key = key or ""
        mine = self._key.startswith("user:")
        for box, own in ((self.builtin, not mine), (self.user, mine)):
            box.blockSignals(True)
            i = box.findData(self._key) if own else 0
            box.setCurrentIndex(max(0, i))
            box.blockSignals(False)
        self.delete_btn.setEnabled(mine)

    def _picked(self, box: QComboBox):
        key = box.currentData()
        if not key:
            self.set_value(self._key)             # the placeholder: nothing changes
            return
        self.set_value(key)
        self.changed.emit(key)

    def _delete(self):
        from esdtools.core import theme_spec as ts
        from esdtools.ui.widgets import confirm
        key = self._key
        if not key.startswith("user:"):
            return
        name = T.THEMES.get(key, ("this theme",))[0].split(" · ")[0]
        if not confirm(self, "Delete theme",
                       f"Delete “{name}” (its light and dark versions)? This can't be "
                       "undone.", yes="Delete"):
            return
        try:
            ts.uninstall(key)
        except OSError as exc:
            self.message.emit(f"Couldn't delete it: {exc}")
            return
        self.refresh(DEFAULT_THEME)
        self.changed.emit(DEFAULT_THEME)
        self.message.emit(f"Deleted “{name}”. {T.THEMES[DEFAULT_THEME][0]} is chosen instead "
                          "(from the next start).")

    def _show_folder(self):
        import os

        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        from esdtools.core import theme_spec as ts
        folder = ts.theme_dir()
        os.makedirs(folder, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(folder))


class ThemeBuilderLink(QObject):
    """`chosen(key)`: Theme Builder's "Use this theme" (the key is installed
    and saved as the theme); `message(text)`: for the page to show."""

    chosen = Signal(str)
    message = Signal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        from esdtools.tools.plugin_host import PluginHost
        self.host = PluginHost("Theme Builder", "theme_plugin.py", self)
        self.host.received.connect(self._received)
        self.host.message.connect(self.message.emit)

    def launch(self, current_key: str = "") -> bool:
        from esdtools.tools import theme_builder
        folder = os.path.dirname(os.path.abspath(theme_builder.__file__))
        return self.host.launch(folder, {"theme": current_key or T.CURRENT_THEME})

    def _received(self, data):
        key = str((data or {}).get("theme") or "")
        if not key:
            return
        T.load_user_themes()
        if key not in T.THEMES:
            self.message.emit("Theme Builder sent a theme this app can't find.")
            return
        try:
            from esdtools.app import app_settings as prefs
            prefs.put("ui_theme", key)
        except Exception:                      # noqa: BLE001 - chosen anyway
            pass
        self.chosen.emit(key)
        self.message.emit(f"{T.THEMES[key][0]} is installed and chosen: it is used from the "
                          "next start.")

    def shutdown(self):
        self.host.shutdown()
