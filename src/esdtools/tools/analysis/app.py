"""
app.py

Climate Analysis: climatologies, anomalies, trends, EOFs, correlations,
regressions and regridding, in Plot Studio's window shell (ui/shell.py)
with Plot Studio's data loading and map.

    Home, Data                                    start
    Climatologies ... Interpolation & remapping   one page per analysis (catalog.py)
    Results                                       what the analyses made
    Settings                                      page
    How to, About, How to cite                    pages

Home shows the analyses as tiles; a tile opens the same page as the sidebar.

Start it with `climate-analysis [file.nc ...]`, or
`python -m esdtools.tools.analysis`. Plot Studio also shows it as a
page of its own window (tools/analysis_tool.py, `embedded`): its sidebar then
makes way for this one, and the Plot Studio button goes back.
"""
from __future__ import annotations

import json
import os
import sys
import traceback
from typing import List, Optional

from esdtools.core import settings as prefs
from esdtools.core import citation as cite
from esdtools.tools.analysis import catalog as cat
from esdtools.tools.analysis import memory
from esdtools.tools.analysis.session import Session
from esdtools.tools.registry import Registry, Tool
from esdtools.ui.shell import AppShell

APP_NAME = "Climate Analysis"
#: Started again by Restart now: the datasets to put back (a JSON file).
RESUME_ARG = "--resume"
#: Buttons' text in Climate Analysis: the segmented choices at the body size
#: (Plot Studio's are a size smaller), so every label reads easily.
BUTTON_FS = 14
APP_VERSION = cite.APP_VERSION
GROUPS = ("start", "analyses", "output", "app", "help")
#: Where the Home button sits: from the pages' right edge, and from their top.
HOME_BTN_RIGHT = 34
HOME_BTN_TOP = 26


# ---------------------------------------------------------------------------
# The tools of the sidebar
# ---------------------------------------------------------------------------
def _build_home(host):
    from esdtools.tools.analysis.home import HomePage
    host.home_page = HomePage(topics=getattr(host, "grouped", False))
    host.home_page.openRequested.connect(host.show_tool)
    return host.home_page


def _show_home(host, page, _request):
    page.set_status(len(host.session.ready_inputs()), len(host.session.results))


def _build_data(host):
    from esdtools.tools.analysis.data_page import DataPage
    host.data_page = DataPage(host.session)
    host.data_page.analyseRequested.connect(host.analyse)
    return host.data_page


def _build_results(host):
    from esdtools.tools.analysis.pages import ResultsPage
    host.results_page = ResultsPage(host.session)
    host.results_page.deliver = host.deliver_to_plotter
    return host.results_page


def _analysis_tool(a: cat.Analysis) -> Tool:
    def build(host):
        return _analysis_page(host, a)

    def show(host, page, request):
        if request.get("dataset"):
            page.select_input(request["dataset"])
        region = request.get("region")
        if region and getattr(page, "region", None) is not None:
            # A region from Plot Studio's region series: (box, name).
            try:
                box, name = region
                page.region.set_value(tuple(float(v) for v in box), str(name or ""))
            except (TypeError, ValueError):
                pass

    return Tool(a.key, a.title, a.icon, "analyses", a.order, build, show,
                save=lambda host, page: page.settings(), lazy=True, tip=a.about)


def _analysis_page(host, a: cat.Analysis, header: bool = True):
    """An analysis's page, wired to the window (on its own, or a topic's tab)."""
    from esdtools.tools.analysis.analysis_page import AnalysisPage
    page = AnalysisPage(a, host.session, header=header)
    page.dataRequested.connect(lambda: host.show_tool("data"))
    page.resultsRequested.connect(lambda: host.show_tool("results"))
    page.plotterRequested.connect(host.send_result_to_plotter)
    page.restore(host.saved_pages.get(a.key))
    return page


def _topic_tool(t: cat.Topic) -> Tool:
    """A topic: one page with a tab per analysis (topics.py)."""
    def build(host):
        from esdtools.tools.analysis.topics import TopicPage
        page = TopicPage(t, lambda a: _analysis_page(host, a, header=False))
        page.tabChanged.connect(lambda _k: host._place_corner_buttons())
        return page

    def show(host, page, request):
        if request.get("tab"):
            page.show_tab(request["tab"])
        if request.get("dataset"):
            page.select_input(request["dataset"])

    names = ", ".join(cat.ANALYSES_BY_KEY[k].title for k in t.analyses)
    return Tool(t.key, t.title, t.icon, "analyses", t.order, build, show,
                save=lambda host, page: page.settings_by_analysis(), lazy=True,
                tip=f"{t.blurb}\n{names}")


def _build_settings(host):
    from esdtools.tools.analysis.pages import SettingsPage
    host.settings_page = SettingsPage()
    host.settings_page.changed.connect(host.on_preference)
    host.settings_page.resetAllRequested.connect(host.reset_all)
    host.settings_page.restartRequested.connect(host.restart_keeping_data)
    if getattr(host, "embedded", False):
        # Inside Plot Studio: no restart of its own (it would close Plot Studio).
        host.settings_page.restart_btn.setVisible(False)
    return host.settings_page


def _build_howto(_host):
    from esdtools.tools.analysis.pages import how_to_page
    return how_to_page()


def _build_about(_host):
    from esdtools.tools.analysis.pages import about_page
    return about_page()


def _build_cite(_host):
    from esdtools.tools.analysis.pages import cite_page
    return cite_page()


def grouped_by_topic() -> bool:
    """Settings: Analyses "By topic" (the default) or "One by one"."""
    try:
        return bool(prefs.get("analysis_topics"))
    except Exception:                          # noqa: BLE001 - the default
        return True


def analysis_tools(grouped: Optional[bool] = None) -> Registry:
    """The sidebar's pages. `grouped`: the analyses as topics (a tab for each)
    or each on its own page (None: as Settings says)."""
    grouped = grouped_by_topic() if grouped is None else grouped
    reg = Registry(GROUPS)
    reg.register(Tool("home", "Home", "home", "start", 10, _build_home, _show_home,
                      tip="The analyses, as tiles  (Ctrl/⌘+H)"))
    reg.register(Tool("data", "Data", "database", "start", 20, _build_data,
                      tip="Load files, choose variables, time spans and regions"))
    if grouped:
        for t in cat.TOPICS:
            reg.register(_topic_tool(t))
    else:
        for a in cat.ANALYSES:
            reg.register(_analysis_tool(a))
    reg.register(Tool("results", "Results", "inbox", "output", 10, _build_results, lazy=True,
                      tip="What the analyses made"))
    reg.register(Tool("settings", "Settings", "settings", "app", 10, _build_settings,
                      lazy=True))
    reg.register(Tool("howto", "How to", "book", "help", 10, _build_howto, lazy=True))
    reg.register(Tool("about", "About", "info", "help", 20, _build_about, lazy=True))
    reg.register(Tool("cite", "How to cite", "quote", "help", 30, _build_cite, lazy=True))
    return reg


# ---------------------------------------------------------------------------
# The window
# ---------------------------------------------------------------------------
class ClimateAnalysis(AppShell):
    """`files`: data files to open on the Data page."""

    APP_KEY = "climate_analysis"

    def __init__(self, files: Optional[List[str]] = None, grouped: Optional[bool] = None,
                 embedded: bool = False, host=None, done=None):
        """`grouped`: the analyses by topic (None: as Settings says).
        `embedded`: a page of Plot Studio's window (tools/analysis_tool.py):
        `host` is that window (results go to its receive_message), `done()`
        goes back to its pages. The way Projection Studio is embedded
        (projection_studio/app.py) is the model here."""
        super().__init__()
        self.embedded = bool(embedded)
        self._host = host
        self._done = done
        if self.embedded:
            from PySide6.QtCore import Qt
            self.setWindowFlags(Qt.Widget)
            if host is not None and callable(getattr(host, "statusBar", None)):
                # One status bar, Plot Studio's (not a second one under the page).
                self.statusBar = lambda: host.statusBar()
        self.grouped = grouped_by_topic() if grouped is None else bool(grouped)
        from PySide6.QtGui import QIcon, QKeySequence, QShortcut

        from esdtools.ui import icons
        from esdtools.ui import theme as T
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon(icons.pixmap("modes", T.ACCENT, 64)))
        if not self.embedded:
            self.setMinimumSize(1100, 680)
            # Inside Plot Studio its own button look stays (T.SEGMENT_FS is
            # every app's): Climate Analysis's larger one only in its own window.
            apply_button_look(self)
        self.session = Session(self)
        self.home_page = self.data_page = self.settings_page = self.results_page = None
        #: Each analysis page's settings from last time (restored when built;
        #: empty unless "Remember settings between sessions" is on).
        self.saved_pages = {}
        try:
            self.saved_pages = json.loads(memory.get("pages", "{}") or "{}")
        except (TypeError, ValueError):
            self.saved_pages = {}
        self.build_shell(APP_NAME, analysis_tools(self.grouped).tools(), logo="modes")
        self._build_corner_buttons()
        self.session.datasetsChanged.connect(self._on_data)
        self.session.resultsChanged.connect(self._on_data)
        for keys, slot in (("Ctrl+O", self.open_file),
                           ("Ctrl+N", lambda: self.show_tool("data")
                            and self.data_page.add_dataset()),
                           ("Ctrl+H", lambda: self.show_tool("home"))):
            self._shortcuts.append(QShortcut(QKeySequence(keys), self, activated=slot))
        self.bridge = None
        if not self.embedded:
            geometry = memory.get("window/geometry")
            if geometry is not None:
                self.restoreGeometry(geometry)
            else:
                self.resize(1480, 920)
            # Datasets sent from Plot Studio (core/bridge.py). Embedded, they
            # come straight from its window (receive_message).
            from esdtools.core import bridge
            self.bridge = bridge.listener(self)
            if self.bridge is not None:
                self.bridge.received.connect(self.receive_message)
                self.bridge.start(bridge.ANALYSIS)
        files = [f for f in (files or []) if f]
        if not files:
            self._restore_datasets()
        if files and self.data_page is not None:
            first = self.data_page.editors[0]
            first.load_file(files[0])
            for path in files[1:]:
                self.data_page.add_dataset(path)
            self.show_tool("data")
        else:
            self.show_tool("home")

    # ------------------------------------------------------------------
    def _build_corner_buttons(self):
        """Home and Reset, at the top right of the pages: Home on every page
        but Home itself, Reset on the pages that have settings to reset."""
        from PySide6.QtCore import QEvent, QObject

        from esdtools.ui.widgets import DangerButton, GhostButton
        self.home_btn = GhostButton("Home", "home", self.pages)
        self.home_btn.setToolTip("Back to the Home page  (Ctrl/⌘+H)")
        self.home_btn.clicked.connect(lambda: self.show_tool("home"))
        # Home: back to Plot Studio (started if it isn't open). Inside
        # Plot Studio's window: on every page, back to its pages.
        self.plotter_btn = GhostButton("Back to Plot Studio" if self.embedded
                                       else "Plot Studio", "waves", self.pages)
        self.plotter_btn.setToolTip(
            "Back to Plot Studio's pages (its sidebar comes back); Climate Analysis "
            "keeps its datasets and results" if self.embedded else
            "Back to Plot Studio: its window comes forward (it starts if it isn't open)")
        self.plotter_btn.clicked.connect(self.open_plotter)
        self.reset_btn = DangerButton("Reset", "trash", self.pages)
        self.reset_btn.setToolTip("This page's settings back to their defaults")
        self.reset_btn.clicked.connect(lambda: self.reset_page(self.current_tool()))

        class Follow(QObject):
            def eventFilter(inner, obj, event):   # noqa: N805 - Qt's signature
                if event.type() == QEvent.Resize:
                    self._place_corner_buttons()
                return False

        self._corner_follow = Follow(self.pages)
        self.pages.installEventFilter(self._corner_follow)
        self._place_corner_buttons()

    def _place_corner_buttons(self):
        home, reset = getattr(self, "home_btn", None), getattr(self, "reset_btn", None)
        if home is None or reset is None:
            return
        key = self.current_tool()
        page = self._tool_pages.get(key) if key else None
        # Inside the page header card, at its right end: Reset, then Home.
        x = self.pages.width() - HOME_BTN_RIGHT
        plotter = getattr(self, "plotter_btn", None)
        for btn, shown in ((home, key not in ("home", None, "")),
                           (reset, callable(getattr(page, "reset_settings", None))),
                           (plotter, key == "home" or (self.embedded and bool(key)))):
            if btn is None:
                continue
            btn.adjustSize()
            btn.setVisible(shown)
            if shown:
                x -= btn.width()
                btn.move(max(0, x), HOME_BTN_TOP)
                x -= 10
                btn.raise_()

    # -- reset ------------------------------------------------------------------------
    def _confirm(self, title: str, text: str) -> bool:
        from PySide6.QtWidgets import QMessageBox
        answer = QMessageBox.question(self, title, text, QMessageBox.Yes | QMessageBox.No,
                                      QMessageBox.No)
        return answer == QMessageBox.Yes

    def reset_page(self, key: str, ask: bool = True) -> bool:
        """Page `key`'s settings back to their defaults."""
        page = self._tool_pages.get(key)
        if page is None and self.grouped and key in cat.TOPIC_OF:
            page = self.page(key)                 # an analysis on a topic's tab
        reset = getattr(page, "reset_settings", None)
        if not callable(reset):
            return False
        if key == "data" and ask and page.has_data() and not self._confirm(
                "Reset Data", "Close every dataset and start with an empty one?"):
            return False
        reset()
        self.saved_pages.pop(key, None)
        title = self._by_key[key].title if key in self._by_key else key
        if key in cat.TOPICS_BY_KEY and getattr(page, "current", ""):
            self.saved_pages.pop(page.current, None)      # the tab showing
            title = cat.ANALYSES_BY_KEY[page.current].title
        elif key in cat.ANALYSES_BY_KEY:
            title = cat.ANALYSES_BY_KEY[key].title
        self.statusBar().showMessage(f"{title}: back to the defaults.", 5000)
        return True

    def reset_all(self, ask: bool = True) -> bool:
        """Every page back to its defaults, what was kept cleared, and
        "Remember settings" off. The theme stays."""
        if ask and not self._confirm(
                "Reset everything",
                "Close every dataset, put every page back to its defaults, clear what "
                "was kept between sessions and stop keeping it?"):
            return False
        for key, page in list(self._tool_pages.items()):
            if callable(getattr(page, "reset_all_settings", None)):
                page.reset_all_settings()             # a topic: every tab
            elif callable(getattr(page, "reset_settings", None)):
                page.reset_settings()
        memory.reset()
        self.saved_pages = {}
        self.show_tool("home")
        self.statusBar().showMessage("Everything is back to the defaults.", 6000)
        return True

    def _restore_datasets(self):
        if self.data_page is None:
            return
        try:
            saved = json.loads(memory.get("datasets", "[]") or "[]")
        except (TypeError, ValueError):
            saved = []
        missing = self.data_page.restore(saved)
        if missing:
            self.statusBar().showMessage("Couldn't open: " + ", ".join(missing), 10000)

    def _on_data(self):
        if self.home_page is not None:
            _show_home(self, self.home_page, {})

    def _to_front(self):
        if self.embedded:
            return                                # the host shows the page
        if self.isMinimized():
            self.showNormal()
        self.raise_()
        self.activateWindow()

    def receive_message(self, msg):
        """A message from Plot Studio: a layer's data, onto the Data page."""
        from esdtools.core import bridge
        from esdtools.tools.analysis.session import Input
        msg = bridge.check(msg)
        if msg is not None and msg.get("kind") == "open":
            self.show_tool("home")
            self._to_front()
            return None
        if msg is None or msg.get("kind") != "dataset" or self.data_page is None:
            return None
        editor = self.data_page.receive(Input.from_message(msg))
        wanted = msg.get("analysis")
        if wanted in cat.ANALYSES_BY_KEY:
            # Plot Studio asked for one (Pre-process › Averages › Trend map…):
            # its page, with this dataset picked.
            extra = {"region": msg["series_region"]} if msg.get("series_region") else {}
            self.show_tool(wanted, dataset=editor.item.name, **extra)
        else:
            # Home, to pick an analysis for it (the one picked starts with it).
            self.analyse(editor.item.name)
        self._to_front()
        self.statusBar().showMessage(
            f"From Plot Studio: {editor.item.name} "
            f"({', '.join(editor.item.names()) or 'no variable'}).", 10000)
        return editor

    # -- Plot Studio ------------------------------------------------------------
    def deliver_to_plotter(self, msg) -> str:
        """A message for Plot Studio: straight to its window when this is a
        page of it, else over the bridge (core/bridge.py). "sent", "started"
        or "" (couldn't)."""
        from esdtools.core import bridge
        if self.embedded and self._host is not None:
            try:
                self._host.receive_message(msg)
            except Exception:                  # noqa: BLE001 - said by the caller
                traceback.print_exc()
                return ""
            return "sent"
        return bridge.deliver(bridge.PLOTTER, msg)

    def open_plotter(self) -> str:
        """Home: Plot Studio's window forward (started if it isn't open);
        inside its window, back to its pages."""
        from esdtools.core import bridge
        if self.embedded:
            if self._done is not None:
                self._done()
            return "sent"
        how = bridge.deliver(bridge.PLOTTER, bridge.message("open", sender=APP_NAME))
        self.statusBar().showMessage(
            {"sent": "Plot Studio is in front.", "started": "Starting Plot Studio…",
             "": "Couldn't reach or start Plot Studio."}[how], 6000)
        return how

    def send_result_to_plotter(self, result) -> str:
        """An analysis page's "Send to Plot Studio": its result as a new
        layer (results_io.plotter_message: no file of the user's needed)."""
        from esdtools.tools.analysis import results_io
        if result is None:
            return ""
        try:
            msg = results_io.plotter_message(result)
        except Exception as exc:              # noqa: BLE001 - said in the status bar
            self.statusBar().showMessage(f"Couldn't hand it over: {exc}", 8000)
            return ""
        how = self.deliver_to_plotter(msg)
        self.statusBar().showMessage(
            {"sent": f"{result.name} sent to Plot Studio (a new layer).",
             "started": f"Starting Plot Studio with {result.name}…",
             "": "Couldn't reach or start Plot Studio."}[how], 8000)
        return how

    def restart_keeping_data(self) -> bool:
        """Settings: Restart now. Climate Analysis again (a new theme, say) with
        the datasets as they are, then this window closes."""
        import tempfile

        from PySide6.QtCore import QProcess
        from PySide6.QtWidgets import QApplication

        from esdtools.core import bridge
        if self.embedded:
            self.statusBar().showMessage("Inside Plot Studio: the change is used from "
                                         "Plot Studio's next start.", 8000)
            return False
        args = []
        if self.data_page is not None and self.data_page.state():
            fd, path = tempfile.mkstemp(prefix="climate_analysis_resume_", suffix=".json")
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(self.data_page.state(), f, default=str)
            args = [RESUME_ARG, path]
        cmd = bridge.launch_command(bridge.ANALYSIS, "")[:3] + args
        if not QProcess.startDetached(cmd[0], cmd[1:]):
            self.statusBar().showMessage("Couldn't start Climate Analysis again.", 8000)
            return False
        QApplication.instance().closeAllWindows()
        QApplication.instance().quit()
        return True

    def resume(self, path: str) -> None:
        """The datasets a restart kept (restart_keeping_data)."""
        try:
            with open(path, encoding="utf-8") as f:
                saved = json.load(f)
            os.remove(path)
        except (OSError, ValueError):
            return
        if self.data_page is not None and saved:
            missing = self.data_page.restore(saved)
            if missing:
                self.statusBar().showMessage("Couldn't open: " + ", ".join(missing), 10000)

    def open_file(self):
        self.show_tool("data")
        if self.data_page is not None:
            self.data_page.browse()

    def analyse(self, dataset: str):
        """"Analyse" on the Data page: Home, to pick an analysis for it."""
        self._pending_dataset = dataset
        self.show_tool("home")
        self.statusBar().showMessage(f"Pick an analysis for {dataset}.", 6000)

    def page(self, key: str):
        """A page by its key; by topic, an analysis key gives its tab's page."""
        if getattr(self, "grouped", False) and key in cat.TOPIC_OF:
            topic = super().page(cat.TOPIC_OF[key].key)
            return topic.page(key) if topic is not None else None
        return super().page(key)

    def tool_states(self) -> dict:
        """Each page's settings, by analysis (a topic's tabs one by one), so
        they carry over between the two layouts."""
        out = super().tool_states()
        for t in cat.TOPICS:
            tabs = out.pop(t.key, None)
            if isinstance(tabs, dict):
                out.update(tabs)
        return out

    def show_tool(self, key: str, **request) -> bool:
        if getattr(self, "grouped", False) and key in cat.TOPIC_OF:
            request.setdefault("tab", key)        # an analysis: its topic, on its tab
            key = cat.TOPIC_OF[key].key
        pending = getattr(self, "_pending_dataset", "")
        if pending and (cat.ANALYSES_BY_KEY.get(key) is not None
                        or key in cat.TOPICS_BY_KEY):
            request.setdefault("dataset", pending)
            self._pending_dataset = ""
        shown = super().show_tool(key, **request)
        self._place_corner_buttons()
        return shown

    def on_preference(self, key: str, value):
        if self.embedded and key in ("ui_theme", "analysis_topics"):
            self.statusBar().showMessage("Used from Plot Studio's next start.", 6000)
        elif key == "ui_theme":
            self.statusBar().showMessage("The new theme is used from the next start.", 6000)
        elif key == "analysis_topics":
            self.statusBar().showMessage("The new layout is used from the next start "
                                         "(Settings: Restart now).", 6000)

    def save_memory(self):
        """The pages' settings and the datasets, for next time (kept only with
        "Remember settings between sessions" on; else cleared)."""
        try:
            pages = dict(self.saved_pages)
            pages.update(self.tool_states())
            datasets = self.data_page.state() if self.data_page is not None else []
            values = {"pages": json.dumps(pages, default=str),
                      "datasets": json.dumps(datasets, default=str)}
            if not self.embedded:
                values["window/geometry"] = self.saveGeometry()
            memory.save_all(values)
        except Exception:                      # noqa: BLE001 - closing anyway
            traceback.print_exc()

    def shutdown(self):
        """Plot Studio is closing (the embedded page, tools/analysis_tool.py)."""
        if getattr(self, "_shut", False):
            return
        self._shut = True
        self.save_memory()
        self.close_tools()
        self.session.close()

    def closeEvent(self, event):
        self.shutdown()
        super().closeEvent(event)


# ---------------------------------------------------------------------------
# Starting
# ---------------------------------------------------------------------------
def apply_button_look(window) -> None:
    """Climate Analysis's buttons: the segmented choices in the body's text
    size (sized for it), the others as they are (already the body size)."""
    from esdtools.ui import theme as T
    T.SEGMENT_FS = BUTTON_FS
    window.setStyleSheet(f"QPushButton#Segment {{ font-size: {BUTTON_FS}px; }}")


def missing_dependencies() -> List[str]:
    missing = []
    for mod in ("xarray", "numpy", "matplotlib"):
        try:
            __import__(mod)
        except Exception:                      # noqa: BLE001
            missing.append(mod)
    return missing


def show_in_development(window) -> None:
    """A lasting orange note on the window: not supported yet, use with care,
    and the title says so too (core/features.py)."""
    from PySide6.QtWidgets import QLabel
    from esdtools.core import features
    from esdtools.ui import theme as _T
    try:
        window.setWindowTitle(f"{window.windowTitle()} — in development (not supported)")
        note = QLabel("\u26A0  In development, not supported yet: proceed with caution")
        note.setToolTip(features.ANALYSIS_WARNING)
        note.setStyleSheet(f"color: {getattr(_T, 'WARNING', '#C47F17')}; font-weight: 600; "
                           "padding: 0 8px;")
        window.statusBar().addPermanentWidget(note)
        window.in_development_note = note
    except Exception:                          # noqa: BLE001 - the message still says it
        pass


def main(argv: Optional[List[str]] = None) -> int:
    from esdtools.core import bridge
    args, received = bridge.pop_receive_arg(list(sys.argv[1:] if argv is None else argv))
    resume = ""
    if RESUME_ARG in args:
        i = args.index(RESUME_ARG)
        resume = args[i + 1] if i + 1 < len(args) else ""
        del args[i:i + 2]
    if args and args[0] in ("-h", "--help"):
        print("climate-analysis [file.nc ...]")
        return 0
    from PySide6.QtCore import qInstallMessageHandler
    from PySide6.QtWidgets import QApplication, QMessageBox

    from esdtools.tools.projection_studio.app import qt_message, start_stall_watchdog
    from esdtools.ui.shell import prepare_application
    qInstallMessageHandler(qt_message)
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(APP_VERSION)
    from esdtools import SETTINGS_ORG
    QApplication.setOrganizationName(SETTINGS_ORG)
    app = QApplication(sys.argv[:1])
    prepare_application(app)
    from esdtools.ui.scroll_guard import ScrollGuard
    ScrollGuard.install(app)
    missing = missing_dependencies()
    if missing:
        QMessageBox.critical(None, APP_NAME, f"{APP_NAME} needs " + " and ".join(missing)
                             + ".\n\nInstall with:\n    conda install -c conda-forge "
                             + " ".join(missing))
        return 1
    start_stall_watchdog(app)
    window = ClimateAnalysis([os.path.abspath(a) if "://" not in a else a for a in args])
    window.show()
    from esdtools.core import features
    if not features.analysis_enabled():
        # Not open to everyone yet (core/features.py): said on the window, for good,
        # and once in a message.
        show_in_development(window)
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: QMessageBox.warning(
            window, f"{APP_NAME}: in development", features.ANALYSIS_WARNING))
    if resume:
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: window.resume(resume))
    if received:
        # Started by Plot Studio, with a layer's data to analyse.
        from PySide6.QtCore import QTimer
        QTimer.singleShot(0, lambda: window.receive_message(bridge.read_payload(received)))
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
