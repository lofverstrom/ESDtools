"""
app.py

Theme Builder: make a theme for every app of Plot Studio's (Plot Studio,
Climate Analysis, Projection Studio, Colormap Studio).

Click a part of the preview (a button, the sidebar, a card, ...) and its
colors show on the right; change them and the preview follows. A theme has a
light and a dark version: switch between them at the top. While "Keep the
other version in step" is on, every change to one remakes the other (an
educated guess: core/theme_spec.complement); switch it off to fine-tune the
other version by hand.

"Use this theme" installs the theme (~/.esdtools/themes), so every
app lists its two versions under Settings > Interface theme, and picks the
version being edited; the apps use it from their next start.

    theme-builder [theme.cptheme]            (after pip install -e .)
    python -m esdtools.tools.theme_builder

Opened from an app's Settings page it runs as a plug-in (theme_plugin.py):
"Use this theme" then also tells that app.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from typing import Any, Callable, Dict, List, Optional

from esdtools.core import theme_spec as ts
from esdtools.tools.theme_builder.doc import ThemeDoc, starting_points

APP_NAME = "Theme Builder"
PLUGIN_PREFIX = "ESDTOOLS_STATE "


def send_to_host(data: Dict[str, Any]) -> None:
    """What the plug-in host reads (plugin_host.py): one line per Apply."""
    sys.stdout.write(PLUGIN_PREFIX + json.dumps(data, default=str) + "\n")
    sys.stdout.flush()


def doc_for_theme_key(key: str) -> ThemeDoc:
    """A document to start from: an installed theme (by its Settings key), a
    built-in one, or the default."""
    if key.startswith("user:"):
        _u, slug, mode = (key.split(":") + ["", "", "light"])[:3]
        path = os.path.join(ts.theme_dir(), slug + ts.EXT)
        if os.path.exists(path):
            doc = ThemeDoc.load(path)
            doc.set_mode(mode if mode in ("light", "dark") else "light")
            return doc
    doc = ThemeDoc()
    points = starting_points()
    if key in points:
        doc.start_from(key)
        doc._undo.clear()
        doc.dirty = False
    return doc


def build_window(doc: Optional[ThemeDoc] = None, send: Optional[Callable] = None,
                 embedded: bool = False, done: Optional[Callable] = None):
    """The window. `embedded`: a page of Plot Studio's window (theme_tool.py),
    with Apply, Apply & go back (`done()`) and Apply & restart."""
    from PySide6.QtGui import QIcon, QKeySequence, QShortcut
    from PySide6.QtWidgets import (
        QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QMessageBox, QVBoxLayout, QWidget,
    )

    from esdtools.core import settings as prefs
    from esdtools.tools.theme_builder.inspector import Inspector
    from esdtools.tools.theme_builder.preview import Preview
    from esdtools.tools.theme_builder.readability import ReadabilityPanel
    from esdtools.ui import icons
    from esdtools.ui import theme as T
    from esdtools.ui.widgets import (DangerButton, GhostButton, PrimaryButton,
                                           SegmentedControl, Switch)

    class ThemeBuilder(QMainWindow):
        """`send(dict)`: set when an app opened it (Use this theme tells it)."""

        def __init__(self, doc: Optional[ThemeDoc], send):
            super().__init__()
            self.doc = doc or ThemeDoc()
            self._send = send
            self._done = done
            self.embedded = embedded
            self.setWindowTitle(APP_NAME)
            self.setWindowIcon(QIcon(icons.pixmap("palette", T.ACCENT, 64)))
            if embedded:
                from PySide6.QtCore import Qt
                self.setWindowFlags(Qt.Widget)
            else:
                self.setMinimumSize(1180, 760)
                self.resize(1480, 940)
            central = QWidget()
            central.setObjectName("Page")
            col = QVBoxLayout(central)
            col.setContentsMargins(14, 12, 14, 12)
            col.setSpacing(10)
            self._build_menus()
            col.addWidget(self._build_bar())
            body = QHBoxLayout()
            body.setSpacing(12)
            frame = QFrame()
            frame.setObjectName("Card")
            fl = QVBoxLayout(frame)
            fl.setContentsMargins(0, 0, 0, 0)
            self.preview = Preview()
            self.preview.picked.connect(self._on_picked)
            fl.addWidget(self.preview)
            # The preview, with the Readability panel under it (full width of
            # the preview: it matters as much as the colors themselves).
            left = QVBoxLayout()
            left.setSpacing(10)
            left.addWidget(frame, 1)
            self.readability = ReadabilityPanel()
            self.readability.roleRequested.connect(self.show_part)
            left.addWidget(self.readability)
            body.addLayout(left, 1)
            self.inspector = Inspector(self.doc)
            self.inspector.setFixedWidth(360)
            self.inspector.changed.connect(self.redraw)
            body.addWidget(self.inspector)
            col.addLayout(body, 1)
            self.setCentralWidget(central)
            QShortcut(QKeySequence("Ctrl+Y"), self, activated=self.redo)
            self.sync_controls()
            self.redraw()
            # Nothing is picked at the start: the panel says to click a part.

        # -- menus and the bar at the top -----------------------------------------
        def _build_menus(self):
            """File, Edit and Theme: what isn't needed at every step lives here,
            so the bar stays short enough for any window."""
            from PySide6.QtWidgets import QMenuBar
            bar = QMenuBar(self)
            bar.setNativeMenuBar(not self.embedded)
            self.setMenuBar(bar)
            m = bar.addMenu("&File")
            for text, slot, keys in (("New theme", self.new, "Ctrl+N"),
                                     ("Open…", self.open, "Ctrl+O"),
                                     ("Save…", self.save, "Ctrl+S")):
                a = m.addAction(text)
                a.setShortcut(QKeySequence(keys))
                a.triggered.connect(lambda _c=False, f=slot: f())
            m.addSeparator()
            m.addAction("Delete an installed theme…").triggered.connect(self.delete_installed)
            m.addAction("Show the themes folder").triggered.connect(self.show_folder)
            m = bar.addMenu("&Edit")
            self.undo_act = m.addAction("Undo")
            self.undo_act.setShortcut(QKeySequence("Ctrl+Z"))
            self.undo_act.triggered.connect(self.undo)
            self.redo_act = m.addAction("Redo")
            self.redo_act.setShortcut(QKeySequence("Ctrl+Shift+Z"))
            self.redo_act.triggered.connect(self.redo)
            m.addSeparator()
            m.addAction("Put back every color set on its own").triggered.connect(
                lambda: self.inspector._reset_all())
            m = bar.addMenu("&Theme")
            start = m.addMenu("Start from")
            for key, (name, _l, _d) in starting_points().items():
                start.addAction(name).triggered.connect(lambda _c=False, k=key: self.start_from(k))
            self.make_act = m.addAction("")
            self.make_act.triggered.connect(self.make_other)
            # All apps: the project's overview (no sidebar here, so a menu).
            m = bar.addMenu("&Apps")
            m.addAction("All apps…").triggered.connect(self._show_all_apps)

        def _show_all_apps(self):
            from esdtools.tools.apps.app import show_overview
            show_overview("theme_builder", self)

        def _build_bar(self) -> QWidget:
            card = QFrame()
            card.setObjectName("Card")
            col = QVBoxLayout(card)
            col.setContentsMargins(12, 8, 12, 8)
            col.setSpacing(6)
            row = QHBoxLayout()
            row.setSpacing(8)
            logo = QLabel()
            logo.setPixmap(icons.pixmap("palette", T.ACCENT, 24))
            row.addWidget(logo)
            name_label = QLabel("Theme")
            name_label.setObjectName("FieldLabel")
            row.addWidget(name_label)
            self.name_edit = QLineEdit()
            self.name_edit.setMinimumWidth(140)
            self.name_edit.setMaximumWidth(240)
            self.name_edit.setFixedHeight(32)
            self.name_edit.setToolTip("The theme's name, as the apps' Settings list it")
            self.name_edit.editingFinished.connect(
                lambda: self.doc.set_name(self.name_edit.text()) or self.sync_controls())
            row.addWidget(self.name_edit, 1)
            row.addSpacing(8)
            self.mode_seg = SegmentedControl({"light": "☀  Light", "dark": "☾  Dark"})
            self.mode_seg.setToolTip("Which version you are editing")
            self.mode_seg.changed.connect(self.set_mode)
            row.addWidget(self.mode_seg)
            row.addStretch()
            # Exit leaves the changes behind: in the danger color, and well
            # apart from the Apply buttons.
            exit_btn = DangerButton("✕  Exit")
            exit_btn.setToolTip("Leave Theme Builder without applying anything" +
                                (": back to the Settings page" if self.embedded else ""))
            exit_btn.clicked.connect(self.exit_without_applying)
            row.addWidget(exit_btn)
            row.addSpacing(28)
            if self.embedded:
                apply = GhostButton("Apply")
                apply.setToolTip("Install the theme and choose the version you are editing. "
                                 "The app uses it from its next start.")
                apply.clicked.connect(lambda: self.use_theme())
                row.addWidget(apply)
                restart = GhostButton("Apply & restart")
                restart.setToolTip("Apply, then start Plot Studio again in the new theme, "
                                   "with your plot as it is now")
                restart.clicked.connect(lambda: self.use_theme(restart=True))
                row.addWidget(restart)
                self.use_btn = PrimaryButton("Apply & go back", "", "")
                self.use_btn.setToolTip("Apply, and go back to the Settings page")
                self.use_btn.clicked.connect(self.apply_and_go_back)
            else:
                self.use_btn = PrimaryButton("Use this theme", "check", "")
                self.use_btn.setToolTip("Install the theme (both versions) and use the one "
                                        "you are editing in every app, from their next start")
                self.use_btn.clicked.connect(lambda: self.use_theme())
            row.addWidget(self.use_btn)
            col.addLayout(row)

            row = QHBoxLayout()
            row.setSpacing(8)
            self.link_switch = Switch(True)
            self.link_switch.toggled.connect(self._on_linked)
            row.addWidget(self.link_switch)
            self.link_label = QLabel("")
            self.link_label.setObjectName("FieldLabel")
            row.addWidget(self.link_label)
            self.note = QLabel("")
            self.note.setObjectName("Muted")
            self.note.setWordWrap(True)
            row.addWidget(self.note, 1)
            self.pick_seg = SegmentedControl({"pick": "Pick colors", "try": "Try it"})
            self.pick_seg.setToolTip("Pick colors: a click selects a part of the preview. "
                                     "Try it: the controls work, to see hover and "
                                     "pressed colors.")
            self.pick_seg.changed.connect(lambda v: self.preview.set_pick_mode(v == "pick"))
            row.addWidget(self.pick_seg)
            col.addLayout(row)
            return card

        # -- showing ----------------------------------------------------------------
        def redraw(self):
            tokens = self.doc.tokens()
            self.preview.set_tokens(tokens, T.build_qss(tokens))
            self.readability.show_spec(self.doc.spec())
            self.undo_act.setEnabled(self.doc.can_undo())
            self.redo_act.setEnabled(self.doc.can_redo())
            self.setWindowTitle(f"{APP_NAME} — {self.doc.name}"
                                + (" •" if self.doc.dirty else ""))

        def sync_controls(self):
            self.name_edit.setText(self.doc.name)
            self.mode_seg.set_value(self.doc.mode)
            blocked = self.link_switch.blockSignals(True)
            self.link_switch.setChecked(self.doc.linked)
            self.link_switch.blockSignals(blocked)
            other = self.doc.other_mode()
            self.link_label.setText(f"Keep the {other} version in step")
            self.link_switch.setToolTip(
                f"On: every change here remakes the {other} version to match (a guess you "
                f"can fine-tune later). Off: the {other} version stays as it is.")
            self.make_act.setText(f"Make the {other} version from this one")
            self.inspector.refresh()

        def say(self, text: str):
            self.note.setText(text)

        # -- actions ------------------------------------------------------------------
        def show_part(self, role: str):
            """A part of the preview picked from elsewhere (Readability): back
            to Pick colors, so its outline shows."""
            if not self.preview.pick_mode:
                self.pick_seg.set_value("pick")
                self.preview.set_pick_mode(True)
            self.preview.pick(role)

        def _on_picked(self, role: str):
            self.inspector.show_role(role)

        def _on_linked(self, on: bool):
            self.doc.set_linked(on)
            self.sync_controls()
            if on:
                self.say(f"The {self.doc.other_mode()} version now follows every change.")

        def set_mode(self, mode: str):
            self.doc.set_mode(mode)
            self.sync_controls()
            self.redraw()

        def make_other(self):
            self.doc.make_other()
            self.say(f"Made the {self.doc.other_mode()} version from the {self.doc.mode} one. "
                     f"Switch to it above to see it.")
            self.redraw()

        def undo(self):
            self.doc.undo()
            self.sync_controls()
            self.redraw()

        def redo(self):
            self.doc.redo()
            self.sync_controls()
            self.redraw()

        def start_from(self, key: str):
            self.doc.start_from(key)
            self.sync_controls()
            self.redraw()
            self.say(f"Started from {starting_points()[key][0]}.")

        def _keep_changes(self) -> bool:
            if not self.doc.dirty:
                return True
            answer = QMessageBox.question(
                self, APP_NAME, f"Save the changes to “{self.doc.name}” first?",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if answer == QMessageBox.Save:
                return bool(self.save())
            return answer == QMessageBox.Discard

        def _load(self, doc: ThemeDoc):
            self.doc = doc
            self.inspector.doc = doc
            self.sync_controls()
            self.inspector.show_role(self.inspector.role)
            self.redraw()

        def new(self):
            if self._keep_changes():
                self._load(ThemeDoc())
                self.say("A new theme, from Plot Studio's own colors.")

        def open(self, path: str = ""):
            if not path:
                if not self._keep_changes():
                    return
                path, _ = QFileDialog.getOpenFileName(self, "Open a theme", ts.theme_dir(),
                                                      ts.FILE_FILTER)
                if not path:
                    return
            try:
                self._load(ThemeDoc.load(path))
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, APP_NAME, f"Couldn't open that theme: {exc}")
                return
            self.say(f"Opened {os.path.basename(path)}.")

        def save(self, path: str = "") -> str:
            if not path:
                start = self.doc.path or os.path.join(os.path.expanduser("~"),
                                                      ts.slug(self.doc.name) + ts.EXT)
                path, _ = QFileDialog.getSaveFileName(self, "Save the theme", start,
                                                      ts.FILE_FILTER)
                if not path:
                    return ""
            try:
                self.doc.save(path)
            except OSError as exc:
                QMessageBox.warning(self, APP_NAME, f"Couldn't save: {exc}")
                return ""
            self.say(f"Saved as {os.path.basename(path)}.")
            self.redraw()
            return path

        def exit_without_applying(self):
            """Exit: nothing is installed or chosen (edits stay in the page, or
            are asked about when the window closes)."""
            if self.embedded and self._done is not None:
                self._done()
            else:
                self.close()

        def apply_and_go_back(self):
            if self.use_theme() and self._done is not None:
                self._done()

        def use_theme(self, restart: bool = False) -> str:
            """Install the theme and choose the version being edited
            (`restart`: and ask the app to start again in it)."""
            try:
                path = self.doc.install()
            except OSError as exc:
                QMessageBox.warning(self, APP_NAME, f"Couldn't install the theme: {exc}")
                return ""
            key = self.doc.key()
            try:
                prefs.put("ui_theme", key)
            except Exception:                  # noqa: BLE001 - the app is told anyway
                traceback.print_exc()
            if self._send is not None:
                self._send({"theme": key, "path": path, "restart": bool(restart)})
            mode = self.doc.mode
            from esdtools.ui.widgets import show_toast
            show_toast(self.centralWidget(), f"✓  “{self.doc.name}” ({mode}) installed and "
                       "chosen: used from the next start")
            self.say(f"“{self.doc.name}” ({mode}) is installed and chosen: every app uses it "
                     "from its next start. Settings > Interface theme lists both versions.")
            self.redraw()
            return key

        def delete_installed(self):
            """Pick an installed theme to delete (File menu)."""
            from PySide6.QtWidgets import QInputDialog
            names = [t["name"] for t in ts.installed_themes()]
            if not names:
                self.say(f"No installed themes yet (they go in {ts.theme_dir()}).")
                return
            name, ok = QInputDialog.getItem(self, "Delete a theme", "Theme to delete "
                                            "(both its versions):", names, 0, False)
            if not ok or not name:
                return
            if QMessageBox.question(self, "Delete a theme", f"Delete “{name}”? This can't be "
                                    "undone.") != QMessageBox.Yes:
                return
            ts.uninstall(name)
            T.load_user_themes()
            self.say(f"Deleted “{name}”.")

        def show_folder(self):
            from PySide6.QtCore import QUrl
            from PySide6.QtGui import QDesktopServices
            os.makedirs(ts.theme_dir(), exist_ok=True)
            QDesktopServices.openUrl(QUrl.fromLocalFile(ts.theme_dir()))

        def load_theme_key(self, key: str):
            """Start from the app's current theme (the embedded page)."""
            self._load(doc_for_theme_key(key))

        def closeEvent(self, event):
            if self.embedded or self._keep_changes():
                event.accept()
            else:
                event.ignore()

    return ThemeBuilder(doc, send)


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print("theme-builder [theme.cptheme]")
        return 0
    send, start_key, path = None, "", ""
    if "--state" in args:
        # Opened by an app's Settings page (theme_plugin.py).
        i = args.index("--state")
        try:
            with open(args[i + 1], encoding="utf-8") as fh:
                start_key = str((json.load(fh) or {}).get("theme") or "")
        except (OSError, ValueError, IndexError):
            start_key = ""
        send = send_to_host
    elif args:
        path = os.path.abspath(args[0])

    from PySide6.QtWidgets import QApplication

    from esdtools.core import settings as prefs
    from esdtools.ui.shell import prepare_application
    QApplication.setApplicationName(APP_NAME)
    from esdtools import SETTINGS_ORG
    QApplication.setOrganizationName(SETTINGS_ORG)
    app = QApplication(sys.argv[:1])
    prepare_application(app)
    from esdtools.ui.scroll_guard import ScrollGuard
    ScrollGuard.install(app)
    if path:
        try:
            doc = ThemeDoc.load(path)
        except (OSError, ValueError) as exc:
            print(f"[{APP_NAME}] Couldn't open {path}: {exc}", file=sys.stderr)
            doc = ThemeDoc()
    else:
        doc = doc_for_theme_key(start_key or str(prefs.get("ui_theme")))
    window = build_window(doc, send)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
