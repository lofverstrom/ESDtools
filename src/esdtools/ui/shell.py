"""
shell.py

An app's window: a sidebar that folds down to its icons on the left, pages
on the right. Plot Studio's main window is one (app/window.py), and so is
Projection Studio's.

The sidebar is built from a list of tools (see tools/registry.py for the
Tool type; anything with the same attributes will do): one button per tool,
tools of one group together with a thin line between groups. A tool with a
`build` function is a page; one with a `run` function instead is an action
(a button that does something where you are, such as "Copy code").

A subclass builds the window in its own __init__, once what its pages need
is ready:

    self.build_shell(app_name, tools, logo="waves")

and can add under the buttons (`_build_sidebar_bottom`, e.g. the layer
list), follow the folding (`_on_folded`), and say whether the sidebar stays
folded when a page that folded it is left (`_keep_folded`).

What a tool's functions get as `host` is this window: show_tool(key,
**request), page(key), current_tool(), set_sidebar_folded(folded).

Every app has All apps at the top of its sidebar, under its name: an
overview of the project's apps (tools/apps/page.py), a page like the others
(key "apps") that isn't where the app starts. A subclass says which app it
is in APP_KEY, so its own tile says "You are here".
"""
from __future__ import annotations

import traceback
from typing import Any, Dict, List, Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont, QFontDatabase, QKeySequence, QPalette, QShortcut
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QFrame, QHBoxLayout, QLabel, QMainWindow, QStackedWidget, QToolButton,
    QVBoxLayout, QWidget,
)

from esdtools.ui import theme as T
from esdtools.ui.widgets import NavButton, icon_label, set_state

#: Width of the sidebar when folded away: just the icons.
SIDEBAR_FOLDED_W = 68


def light_palette(app: QApplication) -> QPalette:
    """Fusion's palette in the theme's colors.

    Without this, a Mac in dark mode hands Qt a dark palette, and the parts
    of the UI the stylesheet doesn't reach (file dialogs, message boxes,
    text selection) would come out dark against the light page.
    """
    palette = app.style().standardPalette()
    palette.setColor(QPalette.Window, QColor(T.PAGE_BG))
    palette.setColor(QPalette.Base, QColor("#FFFFFF"))
    palette.setColor(QPalette.Text, QColor(T.TEXT))
    palette.setColor(QPalette.WindowText, QColor(T.TEXT))
    palette.setColor(QPalette.ButtonText, QColor(T.TEXT))
    palette.setColor(QPalette.Highlight, QColor(T.ACCENT))
    palette.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    palette.setColor(QPalette.PlaceholderText, QColor(T.TEXT_FAINT))
    return palette


def is_quit_key(key: int, modifiers) -> bool:
    """Ctrl+Q (⌘Q on a Mac, which Qt reports as Ctrl), and nothing else held."""
    try:
        mods = int(modifiers.value) if hasattr(modifiers, "value") else int(modifiers)
        ctrl = int(Qt.ControlModifier.value) if hasattr(Qt.ControlModifier, "value") \
            else int(Qt.ControlModifier)
        others = 0
        for m in (Qt.AltModifier, Qt.ShiftModifier, Qt.MetaModifier):
            others |= int(m.value) if hasattr(m, "value") else int(m)
    except (TypeError, ValueError):
        return False
    return key == Qt.Key_Q and bool(mods & ctrl) and not (mods & others)


def confirm_quit(app) -> bool:
    """Ask before quitting (Ctrl/⌘+Q): Quit, or Cancel (the default, and Esc)."""
    name = ""
    try:
        name = app.applicationName() or ""
    except Exception:                          # noqa: BLE001
        pass
    name = name if name and name.lower() not in ("python", "python3") else "the app"
    parent = app.activeWindow() if hasattr(app, "activeWindow") else None
    from esdtools.ui.widgets import ask
    # Cancel at the left, Quit apart at the right: a slip of the mouse can't quit.
    return ask(parent, f"Quit {name}", f"<b>Quit {name}?</b><br><br>Every window of it "
               "closes (each may still ask to save first).",
               [("Cancel", "cancel", "Ghost"), None, ("Quit", "quit", "Primary")],
               default="cancel") == "quit"


def quit_application(app: Optional[QApplication] = None, ask: bool = True) -> bool:
    """Ask first (`ask`), then close every window (each may still ask to save,
    or refuse), then quit when none is left open. True when the app quits."""
    app = app or QApplication.instance()
    if app is None:
        return False
    if ask and not confirm_quit(app):
        return False
    app.closeAllWindows()
    left = [w for w in app.topLevelWidgets() if w.isVisible() and w.isWindow()]
    if left:
        return False
    app.quit()
    return True


def install_quit_key(app: Optional[QApplication] = None):
    """Ctrl/⌘+Q quits the app from any window or dialog of it (once per app:
    the Studios inside Plot Studio share its key)."""
    from PySide6.QtCore import QEvent, QObject, QTimer
    app = app or QApplication.instance()
    if app is None or getattr(app, "_cp_quit_key", None) is not None:
        return getattr(app, "_cp_quit_key", None)

    class QuitKey(QObject):
        def __init__(self, parent):
            super().__init__(parent)
            self.pending = False

        def eventFilter(self, obj, event):   # noqa: N802 - Qt's name
            kind = event.type()
            if kind in (QEvent.ShortcutOverride, QEvent.KeyPress) and \
                    is_quit_key(event.key(), event.modifiers()):
                if kind == QEvent.KeyPress and not self.pending:
                    self.pending = True
                    QTimer.singleShot(0, self.fire)
                # Accepting the override turns any Quit shortcut of the window's
                # own into this key press: one quit, never two.
                event.accept()
                return True
            return False

        def fire(self):
            # Still pending while the question is open: another Ctrl/⌘+Q then
            # doesn't stack a second one.
            try:
                quit_application(app)
            finally:
                self.pending = False

    key = QuitKey(app)
    app.installEventFilter(key)
    app._cp_quit_key = key
    return key


def prepare_application(app: QApplication) -> None:
    """The look every app of Plot Studio's shares: Fusion (so the style
    sheet renders the same on macOS, Windows and Linux), the theme's palette,
    font and style sheet; and Ctrl/⌘+Q to quit."""
    install_quit_key(app)
    from esdtools.ui import tooltips
    tooltips.install(app)                  # wrapped to a readable width; can be switched off
    from esdtools.ui import no_sideways
    no_sideways.install(app)               # panels without a sideways bar never scroll sideways
    app.setStyle("Fusion")
    app.setPalette(light_palette(app))
    family = T.pick_font_family(QFontDatabase.families())
    if family:
        app.setFont(QFont(family, 10))
    app.setStyleSheet(T.build_qss())


def nav_tooltip(title: str, tip: str, folded: bool) -> str:
    """A sidebar button's tooltip: what the page is for (its name too when
    the sidebar is folded down to icons, where the name isn't shown)."""
    if folded:
        return f"<b>{title}</b><br>{tip}" if tip else title
    return tip


class AppShell(QMainWindow):
    """A window with a foldable sidebar of pages and actions."""

    #: Which of the project's apps this is (tools/apps/catalog.py), for All apps.
    APP_KEY = ""
    #: The All apps page's key.
    APPS_KEY = "apps"

    def __init__(self, parent=None):
        super().__init__(parent)
        self._folded = False
        self._auto_folded = False          # folded by a page, not by hand
        self._page_folded = False          # folded because a `fold` page showed
        self.tools: List[Any] = []
        self._by_key: Dict[str, Any] = {}
        self._tool_pages: Dict[str, QWidget] = {}
        self._holders: Dict[str, QWidget] = {}
        self._current_tool = ""
        #: The window's own shortcuts, off while a page with its own shows.
        self._shortcuts: List[QShortcut] = []
        self.nav: Dict[str, Any] = {}
        self.actions_nav: Dict[str, Any] = {}
        self.nav_buttons: tuple = ()
        self.nav_rules: list = []

    # ======================================================================
    # Building
    # ======================================================================
    def build_shell(self, app_name: str, tools, logo: str = "waves") -> None:
        """The sidebar (from `tools`, in their order) and the pages."""
        self.tools = list(tools)
        if not any(t.key == self.APPS_KEY for t in self.tools):
            self.tools.append(self._apps_tool())
        self._by_key = {t.key: t for t in self.tools}
        self._before_apps = ""
        central = QWidget()
        row = QHBoxLayout(central)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(0)
        row.addWidget(self._build_sidebar(app_name, logo))
        self.pages = QStackedWidget()
        self.pages.setObjectName("Page")
        # A lazy tool's page is made the first time it is shown; until then a
        # placeholder holds its place.
        for tool in self.tools:
            if getattr(tool, "build", None) is None:
                continue                       # an action: no page
            if getattr(tool, "lazy", False):
                holder = QWidget()
                QVBoxLayout(holder).setContentsMargins(0, 0, 0, 0)
                self._holders[tool.key] = holder
                self.pages.addWidget(holder)
            else:
                self.pages.addWidget(self._build_tool(tool))
        row.addWidget(self.pages, 1)
        self.setCentralWidget(central)
        QShortcut(QKeySequence("Ctrl+B"), self,
                  activated=lambda: self.set_sidebar_folded(not self._folded))

    def _build_sidebar(self, app_name: str, logo: str) -> QWidget:
        bar = QFrame()
        bar.setObjectName("Sidebar")
        self.sidebar_w = self._sidebar_width(app_name)
        bar.setFixedWidth(self.sidebar_w)
        col = QVBoxLayout(bar)
        col.setContentsMargins(12, 16, 12, 14)
        col.setSpacing(6)
        self.sidebar = bar

        row = QHBoxLayout()
        row.setContentsMargins(8, 0, 0, 0)
        row.setSpacing(12)
        self.logo_icon = icon_label(logo, T.LOGO_ACCENT, 28)
        row.addWidget(self.logo_icon)
        self.logo_name = QLabel(app_name)
        self.logo_name.setObjectName("Logo")
        row.addWidget(self.logo_name)
        row.addStretch()
        self.fold_btn = QToolButton()
        self.fold_btn.setObjectName("SidebarToggle")
        self.fold_btn.setCursor(Qt.PointingHandCursor)
        self.fold_btn.setFixedSize(30, 30)
        self.fold_btn.clicked.connect(lambda: self.set_sidebar_folded(not self._folded))
        row.addWidget(self.fold_btn)
        self.logo_row = row
        col.addLayout(row)
        col.addSpacing(12)

        self.nav_group = QButtonGroup(self)
        self.nav_group.setExclusive(True)
        # All apps: the project's overview, the same button in every app.
        self.apps_btn = NavButton("tiles", "All apps")
        self.apps_btn.setProperty("apps", True)
        self.apps_btn.full_text = self.apps_btn.text()
        self.apps_btn.tip_text = "Every app of the project, and what each is for"
        self.apps_btn.setToolTip(self.apps_btn.tip_text)
        self.nav_group.addButton(self.apps_btn)
        self.apps_btn.clicked.connect(lambda _c=False: self.show_all_apps())
        self.nav[self.APPS_KEY] = self.apps_btn
        col.addWidget(self.apps_btn)
        col.addSpacing(10)
        group = None
        for tool in self.tools:
            if getattr(tool, "hidden", False):
                continue                       # a page without a button
            if group is not None and tool.group != group:
                col.addWidget(self._divider())
            group = tool.group
            # "&" marks a keyboard shortcut in a button's text: "&&" shows one.
            btn = NavButton(tool.icon, tool.title.replace("&", "&&"))
            btn.full_text = btn.text()
            # A tooltip of its own (not a status tip, which shows in the
            # status bar along the window's bottom and moves the page up).
            btn.tip_text = getattr(tool, "tip", "") or ""
            btn.setToolTip(nav_tooltip(tool.title, btn.tip_text, False))
            col.addWidget(btn)
            if getattr(tool, "build", None) is None:
                # An action: it does something, it isn't a place to go.
                btn.setCheckable(False)
                btn.clicked.connect(lambda _c=False, t=tool: self._run(t))
                self.actions_nav[tool.key] = btn
            else:
                self.nav_group.addButton(btn)
                btn.clicked.connect(lambda _c=False, k=tool.key: self.show_tool(k))
                self.nav[tool.key] = btn
        self.nav_buttons = (self.apps_btn,) + tuple(
            b for t in self.tools if t.key != self.APPS_KEY
            for b in (self.nav.get(t.key) or self.actions_nav.get(t.key),) if b is not None)
        self._build_sidebar_bottom(col)
        self._style_fold_button()
        return bar

    def _sidebar_width(self, app_name: str) -> int:
        """Wide enough for the app's name beside its logo and the fold button,
        and for the longest page name (the style sheet's fonts aren't on the
        labels yet, so they are measured here)."""
        from PySide6.QtGui import QFont, QFontMetrics
        try:
            def width(text: str, px: int, weight) -> int:
                font = QFont()
                font.setPixelSize(px)
                font.setWeight(weight)
                return int(QFontMetrics(font).horizontalAdvance(text))
            # margins 12+12, logo row inset 8, icon 28, two gaps 12, fold button 30.
            logo = width(app_name, T.FS_LOGO, QFont.Bold) + 12 + 12 + 8 + 28 + 12 + 12 + 30 + 10
            # margins 12+12, the button's padding and icon (about 60).
            longest = max((width(t.title, T.FS_NAV, QFont.DemiBold) for t in self.tools),
                          default=0) + 12 + 12 + 60
            return max(T.SIDEBAR_W, logo, longest)
        except Exception:                      # noqa: BLE001 - no fonts: the default
            return T.SIDEBAR_W

    def _divider(self) -> QWidget:
        rule = QFrame()
        rule.setObjectName("SidebarDivider")
        rule.setFixedHeight(1)
        holder = QWidget()
        hl = QVBoxLayout(holder)
        hl.setContentsMargins(10, 4, 10, 4)
        hl.addWidget(rule)
        self.nav_rules.append(hl)
        return holder

    # -- All apps ----------------------------------------------------------------
    def _apps_tool(self):
        """All apps as a page of this window (no button of its own in the
        list: it has the one at the top)."""
        from esdtools.tools.registry import Tool

        def build(host):
            from esdtools.tools.apps.page import AppsPage, launched_text
            links = {title: (lambda k=key: host.show_tool(k))
                     for key, title in (("howto", "How to"), ("about", "About"),
                                        ("cite", "How to cite"))
                     if key in host._by_key}
            page = AppsPage(current=host.APP_KEY, back=host._apps_back, links=links)
            page.launched.connect(lambda key, ok: host.statusBar().showMessage(
                launched_text(key, ok), 6000))
            return page

        def show(host, page, _request):
            if host._current_tool and host._current_tool != host.APPS_KEY:
                host._before_apps = host._current_tool
            before = host._by_key.get(host._before_apps)
            page.back_btn.setVisible(before is not None)
            if before is not None:
                page.set_back_text(f"Back to {before.title}")

        return Tool(self.APPS_KEY, "All apps", "tiles", "apps", 0, build, show, lazy=True,
                    hidden=True, tip="Every app of the project, and what each is for")

    def show_all_apps(self) -> bool:
        """The All apps page (the project's overview). A Studio shown inside
        Plot Studio's window shows Plot Studio's (one overview there)."""
        if getattr(self, "embedded", False):
            try:
                from esdtools.tools import registry
                host = registry.host()
            except Exception:                  # noqa: BLE001 - its own, then
                host = None
            if host is not None and host is not self and hasattr(host, "show_all_apps"):
                return bool(host.show_all_apps())
        return self.show_tool(self.APPS_KEY)

    def _apps_back(self):
        if self._before_apps and self._before_apps in self._by_key:
            self.show_tool(self._before_apps)

    def _build_sidebar_bottom(self, col: QVBoxLayout) -> None:
        """hook: what goes under the buttons (Plot Studio: the layers)."""
        col.addStretch(1)

    # ======================================================================
    # Folding
    # ======================================================================
    def set_sidebar_folded(self, folded: bool, auto: bool = False):
        """Fold the sidebar down to its icons (more room for the page), or open it."""
        self._folded = bool(folded)
        self._auto_folded = self._folded and auto
        if not self._folded:
            self._page_folded = False
        self.sidebar.setFixedWidth(SIDEBAR_FOLDED_W if self._folded else self.sidebar_w)
        self.logo_icon.setVisible(not self._folded)
        self.logo_name.setVisible(not self._folded)
        self.logo_row.setContentsMargins(0 if self._folded else 8, 0, 0, 0)
        for hl in self.nav_rules:
            hl.setContentsMargins(4 if self._folded else 10, 4, 4 if self._folded else 10, 4)
        for btn in self.nav_buttons:
            btn.setText("" if self._folded else btn.full_text)
            btn.setToolTip(nav_tooltip(btn.full_text.strip().replace("&&", "&"),
                                       getattr(btn, "tip_text", ""), self._folded))
            set_state(btn, "collapsed", self._folded)
        self._on_folded(self._folded)
        self._style_fold_button()

    def is_folded(self) -> bool:
        return self._folded

    def _on_folded(self, folded: bool) -> None:
        """hook: the sidebar folded or opened."""

    def _unfold_if_auto(self):
        if self._auto_folded:
            self.set_sidebar_folded(False)

    def _style_fold_button(self):
        self.fold_btn.setText("»" if self._folded else "«")
        self.fold_btn.setToolTip(("Open the sidebar" if self._folded
                                  else "Fold the sidebar away, for more room")
                                 + "  (Ctrl/⌘+B)")

    def _keep_folded(self, key: str) -> bool:
        """hook: stay folded when page `key` shows after a page that folded
        the sidebar (Plot Studio's Plot page, if Settings says so)."""
        return False

    # ======================================================================
    # Pages
    # ======================================================================
    def tool(self, key: str) -> Optional[Any]:
        return self._by_key.get(key)

    def _build_tool(self, tool) -> QWidget:
        page = tool.build(self)
        self._tool_pages[tool.key] = page
        return page

    def built(self, key: str) -> bool:
        """Whether tool `key`'s page has been made yet (a lazy one is made
        the first time it is shown or asked for)."""
        return key in self._tool_pages

    def page(self, key: str) -> Optional[QWidget]:
        """Tool `key`'s page, made now if it wasn't yet (None: no such page)."""
        if key in self._tool_pages:
            return self._tool_pages[key]
        tool = self._by_key.get(key)
        if tool is None or key not in self._holders:
            return None
        page = self._build_tool(tool)
        self._holders[key].layout().addWidget(page)
        return page

    def show_tool(self, key: str, **request) -> bool:
        """Show a tool's page. Its show hook may say no (False); the sidebar
        then stays on the page that was showing."""
        tool = self._by_key.get(key)
        page = self.page(key) if tool is not None else None
        if page is None:
            return False
        show = getattr(tool, "show", None)
        if show is not None and show(self, page, request) is False:
            if self._current_tool in self.nav:
                self.nav[self._current_tool].setChecked(True)
            return False
        self.pages.setCurrentWidget(self._holders.get(key, page))
        if key in self.nav:
            self.nav[key].setChecked(True)
        self._current_tool = key
        self.sidebar.setVisible(not getattr(tool, "hide_sidebar", False))
        # A page that wants the whole width folds the sidebar while it shows,
        # and it opens again after (unless the next page folds it anyway).
        if getattr(tool, "fold", False):
            if not self._folded:
                self.set_sidebar_folded(True, auto=True)
                self._page_folded = True
        elif self._page_folded:
            self._page_folded = False
            if self._auto_folded and not self._keep_folded(key):
                self.set_sidebar_folded(False)
        for shortcut in self._shortcuts:
            shortcut.setEnabled(not getattr(tool, "own_shortcuts", False))
        return True

    def current_tool(self) -> str:
        return self._current_tool

    def _run(self, tool):
        try:
            tool.run(self)
        except Exception as exc:              # noqa: BLE001 - reported, not fatal
            traceback.print_exc()
            self.statusBar().showMessage(f"{tool.title}: {exc}", 8000)

    # ======================================================================
    # Saved with a document, and closing
    # ======================================================================
    def tool_states(self) -> dict:
        """What each tool with a save hook keeps with a saved document."""
        out = {}
        for tool in self.tools:
            page = self._tool_pages.get(tool.key)
            save = getattr(tool, "save", None)
            if save is None or page is None:
                continue
            try:
                value = save(self, page)
            except Exception as exc:          # noqa: BLE001 - saved anyway
                print(f"[tools] {tool.key} couldn't save its state: {exc}")
                continue
            if value is not None:
                out[tool.key] = value
        return out

    def restore_tool_states(self, states: dict) -> List[str]:
        notes = []
        for key, value in states.items():
            tool = self._by_key.get(key)
            restore = getattr(tool, "restore", None) if tool is not None else None
            if restore is None:
                notes.append(f"The file keeps settings for “{key}”, which isn't here; "
                             "they were left out.")
                continue
            try:
                restore(self, self.page(key), value)
            except Exception as exc:          # noqa: BLE001
                notes.append(f"{tool.title}: couldn't restore its settings ({exc}).")
        return notes

    def close_tools(self):
        """Every page's close hook (call from closeEvent)."""
        for tool in self.tools:
            page = self._tool_pages.get(tool.key)
            close = getattr(tool, "close", None)
            if close is not None and page is not None:
                try:
                    close(self, page)
                except Exception:              # noqa: BLE001 - closing anyway
                    traceback.print_exc()
