"""
app.py

Projection Studio: explore map projections, style the map, and export the
Python code that draws it.

It is Plot Studio's map on its own: the window shell (ui/shell.py) with
the map workspace (tools/map_workspace) as its main page, the one the Plot
page is built on too, so both have the same map, tabs and saved views. The
sidebar:

    Map, Saved views                                      pages
    Copy code, Export code, Save figure, Save current view   buttons
    Settings                                              page
    How to, About, How to cite                            pages

Start it with `projection-studio [map.json | plot.pstudio]`, or
`python -m esdtools.tools.projection_studio`.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import threading
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple

from esdtools.app import app_settings as prefs
from esdtools.maps import citation as cite
from esdtools.tools.map_workspace.workspace import MapWorkspace
from esdtools.tools.registry import Registry, Tool
from esdtools.ui.shell import AppShell

APP_NAME = cite.APP_NAME
APP_VERSION = cite.APP_VERSION
#: Where the window's size and place are kept.
SETTINGS = ("ProjectionStudio", "ProjectionStudio")
#: Cartopy downloads Natural Earth data with no timeout of its own.
NETWORK_TIMEOUT_S = 45
#: Report the UI thread as stuck after this long without a heartbeat.
STALL_REPORT_S = 4.0
GROUPS = ("work", "actions", "app", "help")


def _tool_button(text: str, slot=None, kind: str = "plain", tip: str = ""):
    """A top-bar button as Colormap Studio's toolbar has them: flat, 15 px
    text, 8 x 14 px padding; "danger" outlined in red (New, Exit), "primary"
    filled with the accent (Apply & go back). Borrowed: Colormap Studio's
    toolbar style (tools/colormap_studio/main.py, TOOLBAR_DANGER)."""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QToolButton

    from esdtools.ui import studio_theme as ST
    btn = QToolButton()
    btn.setText(text.replace("&", "&&"))       # ("&" marks a shortcut key in Qt)
    btn.setCursor(Qt.PointingHandCursor)
    btn.setToolButtonStyle(Qt.ToolButtonTextOnly)
    if tip:
        btn.setToolTip(tip)
    if slot is not None:
        btn.clicked.connect(lambda _c=False, f=slot: f())
    base = ("font-size: 15px; padding: 8px 14px; border-radius: 8px;")
    if kind == "danger":
        qss = (f"QToolButton {{ {base} color: {ST.DANGER}; font-weight: 600;"
               f" border: 1px solid {ST.DANGER_DIM}; background: transparent; }}"
               f"QToolButton:hover {{ background: {ST.DANGER}; color: {ST.CARD}; }}")
    elif kind == "primary":
        qss = (f"QToolButton {{ {base} background: {ST.ACCENT}; color: white;"
               " font-weight: 600; border: none; }"
               f"QToolButton:hover {{ background: {ST.ACCENT_HOVER}; }}"
               f"QToolButton:pressed {{ background: {ST.ACCENT_DARK}; }}"
               f"QToolButton:disabled {{ background: {ST.BORDER}; color: {ST.MUTED}; }}")
    else:
        qss = (f"QToolButton {{ {base} color: {ST.TEXT}; background: transparent;"
               " border: none; }"
               f"QToolButton:hover:enabled {{ background: {ST.BORDER_OFF}; }}"
               f"QToolButton:disabled {{ color: {ST.FAINT}; background: transparent; }}")
    btn.setStyleSheet(qss + "QToolButton::menu-indicator { image: none; width: 0px; }")
    return btn


def _toolbar():
    """The row the top-bar buttons sit in: a QToolBar styled as Colormap
    Studio's (8 px between buttons, a thin rule between groups), so the two
    Studios' top bars are spaced the same way by construction. Borrowed:
    Colormap Studio's QToolBar style (tools/colormap_studio/main.py, APP_QSS)."""
    from PySide6.QtCore import QSize
    from PySide6.QtWidgets import QToolBar

    from esdtools.ui import studio_theme as ST
    tb = QToolBar()
    tb.setMovable(False)
    tb.setFloatable(False)
    tb.setIconSize(QSize(1, 1))
    tb.setStyleSheet(
        "QToolBar { background: transparent; border: none; padding: 0px; spacing: 8px; }"
        f"QToolBar::separator {{ background: {ST.BORDER}; width: 1px; margin: 6px 3px; }}")
    return tb


class StudioWorkspace(MapWorkspace):
    """The map workspace as Projection Studio's main page: no data layers,
    saved views on a page of their own, and the buttons in the sidebar."""

    PAGE_TITLE = "Map"
    VIEWS_TAB = False

    #: The window's actions for the top bar, set just before the page is made
    #: (ProjectionStudio: load, save, apply, back).
    _actions: Dict[str, Any] = {}

    def _topbar_actions(self, bar, C) -> None:
        """The top bar as Colormap Studio's toolbar: flat buttons of its size
        and spacing, grouped by thin separators: New | Open, Save, Export ▾ |
        Undo, Redo | Apply, Apply & go back (opened from Plot Studio), and
        Exit on its own at the far right, well away from Apply (it drops the
        changes)."""
        acts = dict(type(self)._actions or {})
        # The workspace's own Undo and Redo (and the gap after them): replaced
        # by toolbar buttons.
        for w in (self.undo_btn, self.redo_btn):
            if w is not None:
                bar.removeWidget(w)
                w.hide()
                w.deleteLater()
        try:
            last = bar.itemAt(bar.count() - 1)
            if last is not None and last.spacerItem() is not None:
                bar.takeAt(bar.count() - 1)
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            pass
        from PySide6.QtWidgets import QMenu, QToolButton, QWidget
        tb = self.toolbar = _toolbar()
        #: The buttons in order, left to right (for tests and tooltips).
        self.topbar_buttons = []

        def add(btn):
            tb.addWidget(btn)
            self.topbar_buttons.append(btn)
            return btn

        self.new_btn = add(_tool_button("New", self.new_map, "danger",
                                        "Start over: the projection, view, map content, "
                                        "overlays and titles back to their defaults "
                                        "(Undo brings them back)"))
        tb.addSeparator()
        for key, text, tip in (
                ("load", "Open", "Open a map saved with Save, or the map of a saved "
                                 "plot (.pstudio)"),
                ("save", "Save", "Save the projection, view and map content to a file, "
                                 "to open again later")):
            if key in acts:
                add(_tool_button(text, acts[key], "plain", tip))
        # Export ▾: what Projection Studio writes for use elsewhere.
        export = _tool_button("Export ▾", None, "plain",
                              "The figure as an image or PDF, or the map as Python code")
        menu = QMenu(export)
        menu.addAction("Save figure…").triggered.connect(lambda: self.save_figure())
        menu.addAction("Export code…").triggered.connect(lambda: self.export_code())
        menu.addAction("Copy code").triggered.connect(lambda: self.copy_code())
        export.setMenu(menu)
        export.setPopupMode(QToolButton.InstantPopup)
        self.export_btn = add(export)
        tb.addSeparator()
        self.undo_btn = add(_tool_button("Undo", self.undo, "plain",
                                         "Undo the last change on this page  (Ctrl/⌘+Z)"))
        self.redo_btn = add(_tool_button("Redo", self.redo, "plain",
                                         "Redo what was undone  (Ctrl/⌘+Shift+Z)"))
        if "apply" in acts or "apply_close" in acts:
            tb.addSeparator()
        if "apply" in acts:
            add(_tool_button("Apply", acts["apply"], "plain",
                             "Send the projection, view and map content to "
                             "Plot Studio's Plot page  (Ctrl/⌘+Enter)"))
        if "apply_close" in acts:
            text, tip = acts.get("apply_close_label", ("Apply & go back", ""))
            add(_tool_button("✓  " + text, acts["apply_close"], "primary", tip))
        if "back" in acts:
            # Exit at the far right of the bar, well away from Apply, as in
            # Colormap Studio (colormap_plugin.py): an expanding spacer before it.
            from PySide6.QtWidgets import QSizePolicy
            spacer = QWidget()
            spacer.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
            spacer.setMinimumWidth(20)
            spacer.setStyleSheet("background: transparent;")
            tb.addWidget(spacer)
            self.exit_btn = add(_tool_button(
                "✕  Exit", acts["back"], "danger", "Leave Projection Studio without "
                "applying: the Plot page keeps its map as it was"))
            # The toolbar reaches the bar's right-hand edge, so its spacer
            # pushes Exit there; the titles keep a quarter of the spare room
            # (for the map's summary under the title).
            bar.addWidget(tb, 3)
        else:
            bar.addWidget(tb)

    def new_map(self, ask: bool = True) -> bool:
        """New: the map and the figure's settings back to their defaults (the
        projection, view, map content, overlays, titles). One step of Undo."""
        if self.map_panel is None:
            return False
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "New map", "Start over? The projection, view, map "
                           "content, overlays and titles go back to their defaults. "
                           "Undo brings them back.", yes="Start over"):
                return False
        self.apply_state(self._initial_map_state(), {})
        self._flash("A new map: everything back to its defaults.")
        return True

    def _topbar_actions_plain(self, bar) -> None:
        pass


# ---------------------------------------------------------------------------
# The tools of the sidebar
# ---------------------------------------------------------------------------
def _workspace(host) -> Optional[StudioWorkspace]:
    return host.page("map")


def _run_on_map(method: str):
    def run(host):
        ws = _workspace(host)
        if ws is None:
            return
        if host.current_tool() not in ("map", "views"):
            host.show_tool("map")              # the result shows on the map
        getattr(ws, method)()
    return run


def _build_map(host):
    StudioWorkspace._actions = host.topbar_actions()
    try:
        host.workspace = StudioWorkspace()
    finally:
        StudioWorkspace._actions = {}
    host.workspace.mapStyleChanged.connect(
        lambda v: host.settings_page.show_value("map_style", v)
        if getattr(host, "settings_page", None) is not None else None)
    return host.workspace


def _build_views(host):
    from esdtools.tools.projection_studio.pages import ViewsPage
    return ViewsPage(host.page("map"))


def _build_settings(host):
    from esdtools.tools.projection_studio.pages import SettingsPage
    host.settings_page = SettingsPage()
    host.settings_page.changed.connect(host.on_preference)
    return host.settings_page


def _build_howto(_host):
    from esdtools.tools.projection_studio.pages import how_to_page
    return how_to_page()


def _build_about(_host):
    from esdtools.tools.projection_studio.pages import about_page
    return about_page()


def _build_cite(_host):
    from esdtools.tools.projection_studio.pages import cite_page
    return cite_page()


def _close_map(_host, page):
    page.shutdown()


def _save_map(host):
    host.save_map_file()


def studio_tools(linked: bool = False, embedded: bool = False) -> Registry:
    """The sidebar. (Opened from Plot Studio, Apply and Apply & go back are
    at the top of the map: ProjectionStudio.topbar_actions.)"""
    reg = Registry(GROUPS)
    for tool in (
        Tool("map", "Map", "map", "work", 10, _build_map, close=_close_map,
             tip="The map, with its Map and Overlays settings"),
        Tool("views", "Saved views", "layers", "work", 20, _build_views,
             tip="Maps you keep between sessions"),
        Tool("copy_code", "Copy code", "file", "actions", 10, run=_run_on_map("copy_code"),
             tip="A Python script that draws this map, to the clipboard  (Ctrl/⌘+Shift+C)"),
        Tool("export_code", "Export code", "export", "actions", 20,
             run=_run_on_map("export_code"),
             tip="The script, with a preview; this map or every saved view  (Ctrl/⌘+E)"),
        Tool("save_figure", "Save figure", "chart", "actions", 30,
             run=_run_on_map("save_figure"),
             tip="PNG, PDF, SVG or JPEG  (Ctrl/⌘+Shift+S)"),
        Tool("save_view", "Save current view", "plus", "actions", 40,
             run=_run_on_map("save_current_view"),
             tip="Keep the map as it is, under Saved views  (Ctrl/⌘+S)"),
        Tool("save_map", "Save map", "folder", "actions", 50, run=_save_map,
             tip="The projection, view and map content to a file, for Plot Studio's "
                 "Load projection (Map tab)"),
        Tool("settings", "Settings", "settings", "app", 10, _build_settings),
        Tool("howto", "How to", "book", "help", 10, _build_howto),
        Tool("about", "About", "info", "help", 20, _build_about),
        Tool("cite", "How to cite", "quote", "help", 30, _build_cite),
    ):
        reg.register(tool)
    return reg


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------
class ProjectionStudio(AppShell):
    """`start`: (map state, figure settings) to open on, or None."""

    APP_KEY = "projection_studio"

    def __init__(self, start: Optional[Tuple[Dict[str, Any], Dict[str, Any]]] = None,
                 send=None, done=None, embedded: bool = False):
        """`send(dict)`: set when Plot Studio opened this window; Apply
        calls it with {"map": map state}. `embedded`: a page of Plot Studio's
        window (projection_tool.py); `done()` then goes back to the Plot page."""
        super().__init__()
        self._send = send
        self._done = done
        self.embedded = embedded
        if embedded:
            from PySide6.QtCore import Qt
            self.setWindowFlags(Qt.Widget)
        from PySide6.QtCore import QSettings
        from PySide6.QtGui import QIcon, QKeySequence, QShortcut

        from esdtools.ui import icons
        from esdtools.ui import theme as T
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(icons.pixmap("map", T.ACCENT, 64)))
        if not embedded:
            self.setMinimumSize(1100, 680)
        self.workspace: Optional[StudioWorkspace] = None
        self.settings_page = None
        self.build_shell(APP_NAME, studio_tools(linked=send is not None, embedded=embedded).tools(), logo="map")
        self.show_tool("map")
        ws = self.workspace
        if send is not None:
            for keys in ("Ctrl+Return", "Ctrl+Enter"):
                self._shortcuts.append(QShortcut(QKeySequence(keys), self,
                                                 activated=self.send_map))
        for keys, slot in (("Ctrl+S", lambda: ws.save_current_view()),
                           ("Ctrl+E", lambda: ws.export_code()),
                           ("Ctrl+Shift+C", lambda: ws.copy_code()),
                           ("Ctrl+Shift+S", lambda: ws.save_figure()),
                           ("Ctrl+Shift+U", lambda: ws.views_panel
                            and ws.views_panel.restore_removed()),
                           ("Ctrl+[", lambda: ws.map_panel and ws.map_panel.proj_combo.step(-1)),
                           ("Ctrl+]", lambda: ws.map_panel and ws.map_panel.proj_combo.step(1))):
            self._shortcuts.append(QShortcut(QKeySequence(keys), self, activated=slot))
        self._settings = QSettings(*SETTINGS)
        if not embedded:
            geometry = self._settings.value("window/geometry")
            if geometry is not None:
                self.restoreGeometry(geometry)
            else:
                self.resize(1560, 940)
        if ws is not None:
            # Which app this is: its name at the far left of the top bar (on its
            # own and inside Plot Studio alike), then the page's title.
            from esdtools.ui import studio_theme as ST
            from PySide6.QtWidgets import QLabel, QSizePolicy
            name = self.name_label = QLabel("Projection Studio")
            name.setObjectName("studioName")
            name.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
            name.setContentsMargins(0, 0, 18, 0)
            name.setStyleSheet(f"QLabel#studioName {{ color: {ST.ACCENT}; font-size: 20px;"
                               " font-weight: 700; background: transparent; }")
            name.setToolTip("Projection Studio: maps, projections and views"
                            + (", opened from Plot Studio's Map tab. Apply sends the map "
                               "back; Exit leaves without applying." if embedded else ""))
            try:
                ws.topbar.insertWidget(0, name)
            except Exception:                  # noqa: BLE001 - (no top bar)
                pass
            if embedded:
                ws.page_title.setText(f'Map<span style="color:{ST.MUTED}; font-weight:400">'
                                      '  ·  for the Plot page</span>')
        if embedded and ws is not None:
            self.set_sidebar_folded(True)
        if start is not None:
            self.open_map(*start)

    def open_map(self, map_state: Dict[str, Any], figure: Optional[Dict[str, Any]] = None):
        """Show a map sent by Plot Studio (with its titles and overlays)."""
        ws = self.workspace
        if ws is None or ws.map_panel is None or not map_state:
            return
        # Fills over the data mean nothing without data (and would cover the map).
        figure = {k: v for k, v in (figure or {}).items() if k != "overlay"}
        try:
            ws.apply_state(map_state, figure)
            ws._flash("Opened the map from Plot Studio.")
        except Exception as exc:           # noqa: BLE001 - the plain map then
            traceback.print_exc()
            ws._flash(f"Couldn't open that map: {exc}")

    def topbar_actions(self) -> Dict[str, Any]:
        """The map page's top-bar buttons (StudioWorkspace._topbar_actions)."""
        acts: Dict[str, Any] = {"load": lambda: self.workspace and self.workspace.load_map_file(),
                                "save": lambda: self.save_map_file()}
        if self._send is not None:
            acts["apply"] = self.send_map
            acts["apply_close"] = lambda: self.send_map() and self.finish()
            acts["apply_close_label"] = (
                ("Apply & go back", "Send the map back and return to the Plot page")
                if self.embedded else
                ("Apply & close", "Send the map back and close Projection Studio"))
        if self.embedded and self._done is not None:
            acts["back"] = self._done
        elif self._send is not None:
            acts["back"] = self.close
        return acts

    def finish(self):
        """After Apply & close / Apply & go back."""
        if self._done is not None:
            self._done()
        else:
            self.close()

    def shutdown(self):
        """Plot Studio is closing (the embedded page)."""
        self.close_tools()

    # -- back to Plot Studio, and to a file ----------------------------------
    def map_state(self) -> Optional[Dict[str, Any]]:
        ws = self.workspace
        if ws is None or ws.map_panel is None:
            return None
        return ws.map_panel.state()

    def send_map(self) -> bool:
        """Apply: the map (projection, view, content) to Plot Studio."""
        st = self.map_state()
        if self._send is None or st is None:
            return False
        self._send({"map": st})
        text = "✓  Map applied to Plot Studio's plot: projection, view and map content"
        self.workspace._flash(text)
        from esdtools.ui.widgets import show_toast
        show_toast(self.workspace, text)
        return True

    def save_map_file(self, path: str = "") -> str:
        """Save map…: a file Plot Studio's Load projection reads."""
        st = self.map_state()
        if st is None:
            return ""
        if not path:
            from PySide6.QtWidgets import QFileDialog
            path, _ = QFileDialog.getSaveFileName(
                self, "Save map", "map.json", "Projection Studio map (*.json)")
            if not path:
                return ""
        try:
            with open(path, "w", encoding="utf-8") as fh:
                json.dump({"format": MAP_FORMAT, "map": st,
                           "figure": self.workspace.figure_state()}, fh, indent=1, default=str)
        except OSError as exc:
            self.workspace._flash(f"Couldn't save the map: {exc}")
            return ""
        self.workspace._flash(f"Saved the map as {os.path.basename(path)}.")
        return path

    def on_preference(self, key: str, value):
        if self.workspace is not None:
            self.workspace.apply_preference(key, value)
        if key == "ui_theme":
            self.statusBar().showMessage("The new theme is used from the next start.", 6000)

    def closeEvent(self, event):
        self.close_tools()
        self._settings.setValue("window/geometry", self.saveGeometry())
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Starting
# ---------------------------------------------------------------------------
#: What Plot Studio sends ("Open this map in Projection Studio").
MAP_FORMAT = "ESD tools map"


def read_start(path: str) -> Optional[Tuple[Dict[str, Any], Dict[str, Any]]]:
    """(map state, figure settings) to open: a map sent by Plot Studio
    (.json: the map, and its titles, overlays and fills), a map state on its
    own (.json), or the map of a Plot Studio plot (.pstudio)."""
    if not path:
        return None
    if path.lower().endswith(".pstudio"):
        from esdtools.core import plot_state
        _layers, map_state, figure, _warnings = plot_state.read(path)
        return (map_state, figure) if map_state else None
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        return None
    if data.get("format") == MAP_FORMAT:
        return data.get("map") or {}, data.get("figure") or {}
    return data, {}


#: What Plot Studio's plug-in host reads from standard output (plugin_host.py).
PLUGIN_PREFIX = "ESDTOOLS_STATE "


def send_to_esdtools(data: Dict[str, Any]) -> None:
    sys.stdout.write(PLUGIN_PREFIX + json.dumps(data, default=str) + "\n")
    sys.stdout.flush()


def missing_dependencies() -> List[str]:
    missing = []
    for mod in ("cartopy", "matplotlib"):
        try:
            __import__(mod)
        except Exception:                      # noqa: BLE001
            missing.append(mod)
    return missing


#: Qt warnings with no effect on the app (macOS's accessibility layer losing
#: track of list rows while a list is updated).
QUIET_QT_MESSAGES = (
    "QAccessibleList::child: Invalid index",
    "Invalid child in QAccessibleEvent",
    "QCocoaAccessibility::notifyAccessibilityUpdate: invalid element",
    # (a text box's cursor beyond its text for a moment as the text is put in)
    "QTextCursor::setPosition: Position",
)


def qt_message(_mode, context, message: str) -> None:
    """Print Qt's messages as Qt would, minus the harmless ones above."""
    if any(quiet in message for quiet in QUIET_QT_MESSAGES):
        return
    category = getattr(context, "category", None)
    prefix = f"{category}: " if category and category != "default" else ""
    sys.stderr.write(f"{prefix}{message}\n")


def start_stall_watchdog(app) -> None:
    """Print where the UI thread is stuck if it stops responding (a heartbeat
    on the UI thread, watched from another)."""
    from PySide6.QtCore import QTimer
    main_id = threading.main_thread().ident
    beat = [time.monotonic()]
    heart = QTimer(app)
    heart.timeout.connect(lambda: beat.__setitem__(0, time.monotonic()))
    heart.start(250)
    app._stall_heartbeat = heart

    def watch():
        reported = False
        while True:
            time.sleep(1.0)
            stalled = time.monotonic() - beat[0]
            if stalled > STALL_REPORT_S and not reported:
                frame = sys._current_frames().get(main_id)
                print(f"\n[{APP_NAME}] The window has been unresponsive for {stalled:.0f} s. "
                      "The UI thread is here:", file=sys.stderr)
                if frame is not None:
                    traceback.print_stack(frame, file=sys.stderr)
                sys.stderr.flush()
                reported = True
            elif stalled < 1.0:
                reported = False

    threading.Thread(target=watch, name="stall-watchdog", daemon=True).start()


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print("projection-studio [map.json | plot.pstudio]")
        return 0
    start, send = None, None
    if "--state" in args:
        # Opened by Plot Studio (projection_plugin.py): Apply writes the
        # map to standard output, where Plot Studio reads it.
        i = args.index("--state")
        state_file = args[i + 1] if i + 1 < len(args) else ""
        args = []
        try:
            start = read_start(state_file) if state_file else None
        except Exception as exc:               # noqa: BLE001 - open on the plain map
            print(f"[{APP_NAME}] Couldn't read {state_file}: {exc}", file=sys.stderr)
        send = send_to_esdtools
    if args:
        try:
            start = read_start(os.path.abspath(args[0]))
        except Exception as exc:               # noqa: BLE001 - open on the plain map
            print(f"[{APP_NAME}] Couldn't read {args[0]}: {exc}", file=sys.stderr)
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QApplication, QMessageBox

    from esdtools.ui.shell import prepare_application
    socket.setdefaulttimeout(NETWORK_TIMEOUT_S)
    qInstallMessageHandler(qt_message)
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(APP_VERSION)
    QApplication.setOrganizationName("ProjectionStudio")
    app = QApplication(sys.argv[:1])
    prepare_application(app)
    prefs.ScrollGuard.install(app)
    missing = missing_dependencies()
    if missing:
        QMessageBox.critical(
            None, APP_NAME,
            "Projection Studio needs " + " and ".join(missing) + ".\n\n"
            "Install with:\n    conda install -c conda-forge cartopy\n"
            "or:\n    pip install cartopy matplotlib")
        return 1
    start_stall_watchdog(app)
    window = ProjectionStudio(start, send=send)
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
