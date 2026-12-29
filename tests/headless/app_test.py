"""The app window (app/window.py): layers added "From same file" follow
their source's file; plots opened from a script (advanced .py) or a saved
.pstudio, with a loading window; the Studios' names at the far
left of their bars."""
import os
import sys
import tempfile
import types

import common
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F
from common import src


def check_same_file_follows():
    from esdtools.app import window
    from esdtools.core import data_model as dm
    a = dm.LayerSpec(name="L1", path="/d/a.nc")
    b = dm.LayerSpec(name="L2", path="/d/a.nc", file_from=a.uid)
    c = dm.LayerSpec(name="L3", path="/d/other.nc", file_from=a.uid)
    loaded = []

    def ed(spec):
        return types.SimpleNamespace(
            layer=spec, load_file=lambda p, wait=True, s=spec: (loaded.append((s.name, p)),
                                                                 setattr(s, "path", p)))
    fake = types.SimpleNamespace(layers=[a, b, c], editors=[ed(a), ed(b), ed(c)],
                                 _files_seen={a.uid: "/d/a.nc", b.uid: "/d/a.nc",
                                              c.uid: "/d/other.nc"},
                                 statusBar=lambda: types.SimpleNamespace(
                                     showMessage=lambda *x: None))
    a.path = "/d/b.nc"
    moved = window.MainWindow._follow_file(fake, fake.editors[0])
    assert moved == [1] and loaded == [("L2", "/d/b.nc")], (moved, loaded)
    assert b.file_from == a.uid, "still follows"
    assert c.file_from == "", "had its own file: lets go"
    b.path = "/d/mine.nc"                       # a follower choosing its own file lets go
    window.MainWindow._follow_file(fake, fake.editors[1])
    assert b.file_from == ""
    assert "spec.file_from = src.uid" in src("app", "window.py")


def check_opening_plots():
    from esdtools.app import window
    from esdtools.core import plot_state
    tmp = tempfile.mkdtemp()
    script = os.path.join(tmp, "advanced.py")
    with open(script, "w") as fh:
        fh.write('print(1)\nESDTOOLS_STATE = r"""{"format": "ESD tools plot"}"""\n')
    plain = os.path.join(tmp, "plain.py")
    with open(plain, "w") as fh:
        fh.write("print(1)\n")
    assert plot_state.opens_as_plot(script) and plot_state.is_plot_script(script)
    # Any script or notebook opens as a plot: one made elsewhere is read for
    # the plot it makes (core/script_import.py), never run.
    assert plot_state.opens_as_plot(plain) and not plot_state.is_plot_script(plain)
    assert plot_state.opens_as_plot(os.path.join(tmp, "n.ipynb"))
    from esdtools.core import dropped
    assert dropped.what_to_open([plain]) == [("plot", plain)], "dropped: opened as a plot"
    assert plot_state.opens_as_plot("x.pstudio") and plot_state.opens_as_plot("y.py")
    with window.LoadingPlot(None, "x.pstudio", steps=3) as busy:
        busy.step("one")
        busy.step("two")
    assert busy.done == 2


def check_studio_names():
    sys.path.insert(0, os.path.join(common.SRC, "esdtools", "tools", "colormap_studio"))
    import main as cm
    win = cm.MainWindow()
    assert win.name_label.text() == "Colormap Studio"
    text = src("tools", "colormap_studio", "main.py")
    assert text.index("toolbar.addWidget(self.name_label)") < \
        text.index("toolbar.addAction(self.new_action)"), "at the far left"


def check_color_caption_go_to_plot_quit():
    """The color grid's caption keeps its room, Pre-process's Go to Plot, and a question before Ctrl/⌘+Q quits (headless)."""

    from esdtools.core import data_model as dm  # noqa: E402

    # -- (1) the color grid: two lines kept for the caption; the window fits again -------------
    from esdtools.ui import controls as C  # noqa: E402
    from esdtools.ui.color_picker import ColorPickerDialog  # noqa: E402
    heights = []
    _fixed_h = F.QWidget.setFixedHeight
    F.QWidget.setFixedHeight = lambda self, h: heights.append((self, h))
    try:
        dlg = ColorPickerDialog("#3D5A80")
        pk = dlg.picker
        cap = [h for w, h in heights if w is pk.grid_label]
        assert cap and cap[0] >= C.CAPTION_LINES * 15, cap
        picker_h = [h for w, h in heights if w is pk]
        window_h = [h for w, h in heights if w is dlg]
        assert len(picker_h) == 1 and len(window_h) == 1, "one fixed size each"
        fam_h = 2 * 36 + 5
        assert picker_h[0] >= fam_h + cap[0] + 5 * 30 + 4 * 4, picker_h
        assert window_h[0] > picker_h[0] + 3 * 30
        n = len(heights)
        resized = []
        dlg.adjustSize = lambda: resized.append(1)
        for fam in ("Purple", "Purple", "Grayscale", "Teal"):
            pk.toggle(fam)
        assert len(heights) == n and not resized, "nothing changes size as grids open"
        assert pk.grid_label.text()
        dlg._show_match("teal")
        dlg._use_hex() if False else None
        assert "teal" in dlg.hex_note.text().lower()
    finally:
        F.QWidget.setFixedHeight = _fixed_h
    assert type(dlg.close_btn).__name__ == "QPushButton"
    print("color grid ok")

    # -- (2) Pre-process: Go to Plot, top right ------------------------------------------------
    from esdtools.app import preprocess_page  # noqa: E402
    page = preprocess_page.PreprocessPage(dm.DatasetStore())
    went = []
    page.goToPlot.connect(lambda: went.append(1))
    assert type(page.go_btn).__name__ == "PrimaryButton", "as on Load Data"
    page.go_btn.clicked.emit()
    assert went == [1]
    print("go to plot ok")

    # -- (3) Ctrl/⌘+Q asks first ---------------------------------------------------------------
    from esdtools.ui import shell  # noqa: E402
    closed = []
    app = types.SimpleNamespace(closeAllWindows=lambda: closed.append(1), topLevelWidgets=lambda: [],
                                quit=lambda: closed.append("quit"), applicationName=lambda: "X")
    answers = [False]
    real = shell.confirm_quit
    shell.confirm_quit = lambda a: answers.pop(0)
    try:
        assert shell.quit_application(app) is False and closed == [], "Cancel: nothing closes"
        answers.append(True)
        assert shell.quit_application(app) is True and closed == [1, "quit"]
        assert shell.quit_application(app, ask=False) is True, "no question when asked not to"
    finally:
        shell.confirm_quit = real


def check_color_window_histogram():
    """The color window's fixed size and Close, the histogram's steady plot and levels inside its frame, Analyze's "Opening…", "&" in segment buttons (headless)."""

    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402

    # -- (1) the color window: Close (blue) beside More colors; one size --------------------------
    from esdtools.ui.color_picker import ColorPickerDialog  # noqa: E402
    dlg = ColorPickerDialog("#3D5A80", allow_auto=True)
    assert dlg.close_btn.text() == "Close"
    from esdtools.ui import studio_theme as ST  # noqa: E402
    assert dlg.close_btn.styleSheet() == ST.PRIMARY_BUTTON, "blue, the primary look"
    print("color window ok")

    # -- (2) the histogram: the same plot area whatever is shown; levels inside --------------------
    lat = np.linspace(-80, 80, 17)
    lon = np.linspace(0, 350, 36)
    z = 290 + 25 * np.cos(np.radians(lat))[:, None] + 0 * lon[None, :]
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=np.ma.masked_array(z),
                     units="K", label="T", when="", settings=mr.settings_for("filled", {}))
    p = lp.LayerPanel(layer, "label", data=d)
    nd = p._show_numbers()
    nd.figure.set_size_inches(7, 4)
    boxes = set()
    for lv, sg, fit in ((True, True, "normal"), (False, False, "none"), (True, False, "smooth"),
                        (False, True, "none")):
        nd.levels_chip.setChecked(lv)
        nd.sigma_chip.setChecked(sg)
        nd.fit_combo.setCurrentIndex(nd.fit_combo.findData(fit))
        nd.draw()
        boxes.add(tuple(round(v, 6) for v in nd.figure.axes[0].get_position().bounds))
    assert len(boxes) == 1, boxes
    nd.levels_chip.setChecked(True)
    nd.draw()
    sec = [a for a in nd.figure.axes[0].child_axes]
    assert sec and [t for a in sec for t in a.xaxis.get_major_ticks()]
    assert all(a.xaxis.get_tick_params().get("direction", "in") == "in" for a in sec)
    print("histogram ok")

    # -- (3) Analyze: "Opening…" until Climate Analysis is up --------------------------------------
    from esdtools.app import window as W  # noqa: E402
    from esdtools.core import bridge  # noqa: E402
    btn = F.QPushButton("Analyze")
    host = types.SimpleNamespace(statusBar=lambda: types.SimpleNamespace(
        showMessage=lambda *a: msgs.append(a[0])))
    msgs = []
    timers = []


    class Timer:
        def __init__(self, *_a):
            self.timeout = types.SimpleNamespace(connect=lambda f: setattr(self, "f", f))
            timers.append(self)

        def start(self, _ms): self.on = True
        def stop(self): self.on = False

        @staticmethod
        def singleShot(_ms, f): f()


    import PySide6.QtCore as QC  # noqa: E402
    real_timer, QC.QTimer = QC.QTimer, Timer
    up = [False]
    real_running, bridge.is_running = bridge.is_running, lambda app, timeout_ms=60: up[0]
    try:
        W.MainWindow.show_opening(host, btn, "started")
        assert btn.text().startswith("Opening") and not btn.isEnabled()
        t = timers[-1]
        t.f()
        assert btn.text().startswith("Opening")
        up[0] = True
        t.f()
        t.f()                                         # up twice: its window is drawing
        assert btn.text() == "Analyze" and btn.isEnabled(), btn.text()
        assert "Climate Analysis is open." in msgs
        W.MainWindow.show_opening(host, btn, "sent")
        assert btn.text() == "Analyze" and btn.isEnabled()
        W.MainWindow.show_opening(host, btn, "")      # couldn't: the window says so
        assert btn.isEnabled()
    finally:
        QC.QTimer = real_timer
        bridge.is_running = real_running
    print("opening ok")

    # -- (4) "&" shows in segment buttons -----------------------------------------------------------
    from esdtools.ui.widgets import SegmentedControl  # noqa: E402
    seg = SegmentedControl({"a": "Trends & detrending", "b": "Already && doubled"})
    assert seg._buttons["a"].text() == "Trends && detrending"
    assert seg._buttons["b"].text() == "Already && doubled"


def check_navigation_buttons():
    """the buttons that go somewhere else (Go to Plot, Back to layers, Projection Studio, Colormap Studio) in the sidebar's dark colors, "Colormap Studio" as the button's name, and Colormap Studio's plug-in (tools/colormap_plugin.py) importable again."""

    from esdtools.ui import theme  # (light: common.py)
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")

    # Colormap Studio's plug-in: it compiles and imports (the IndentationError).
    import importlib  # noqa: E402
    plugin = importlib.import_module("esdtools.tools.colormap_plugin")
    assert plugin is not None

    # The window's stylesheet has the dark look; Go to Plot uses it.
    from esdtools.ui import widgets as W  # noqa: E402
    go = W.PrimaryButton("Go to Plot", dark=True)
    assert go.dark and not W.PrimaryButton("Save").dark
    from esdtools.ui import controls as C  # noqa: E402
    btn = C.dark_button("Colormap Studio")
    assert theme.DARK_BUTTON in btn.styleSheet() and theme.DARK_BUTTON_TEXT in btn.styleSheet()

    from esdtools.app import window  # noqa: E402
    cw = window.MainWindow()
    cw.page("load")
    assert cw.editors, "a layer's editor on Load Data"
    for b in (cw.editors[0].top_go, cw.editors[0].bottom_go):
        assert b.dark
    pre = cw.page("preprocess")
    assert pre.go_btn.dark
    plot = cw.plot_page


    def plot_back(page):
        """The Plot page's Back to layers button (its top bar's)."""
        for b in page.findChildren(F.QPushButton) if hasattr(page, "findChildren") else []:
            if "Back to layers" in b.text():
                return b
        return None


    from esdtools.tools.map_workspace import map_panel as MP  # noqa: E402
    src = open(MP.__file__, encoding="utf-8").read()
    assert 'C.dark_button("Open projection studio"' in src
    studio = getattr(plot.map_panel, "studio_btn", None) if plot.map_panel is not None else None
    if studio is not None:
        assert theme.DARK_BUTTON in studio.styleSheet(), studio.styleSheet()[:80]
    assert theme.DARK_BUTTON in plot_back(plot).styleSheet() if plot_back(plot) else True
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    panel = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "label")
    assert panel.studio_btn.text() == "Open colormap studio"
    assert theme.DARK_BUTTON in panel.studio_btn.styleSheet()


def check_export_menu():
    """the Plot page's Export menu offers a simple Python script (for learning) and an advanced one (an exact copy); saving each goes to its writer; a simple script can't be loaded back, and says why."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import plot_state  # noqa: E402

    assert set(plot_state.KINDS) == {"ipynb", "py_simple", "py", "py_esd", "ipynb_esd", "pstudio"}
    assert "simple" in plot_state.KINDS["py_simple"][0] and "advanced" in plot_state.KINDS["py"][0]
    assert all(plot_state.KIND_TIPS[k] for k in plot_state.KINDS)

    from esdtools.tools.plotter import plot_page as PP  # noqa: E402
    saved = []
    menu = PP.export_menu(F.QWidget(), saved.append)
    acts = [a for a in menu.actions() if hasattr(a, "text") and "…" in a.text()]
    texts = [a.text().strip() for a in acts]
    # The plot file first; then the scripts and notebooks (the advanced script
    # only with PLOTSTUDIO_ADVANCED_SCRIPT=1, as the checks run).
    assert texts[:6] == ["Plot Studio plot (.pstudio)…", "Python script, simple (.py)…",
                         "Python script, advanced (.py)…",
                         "Python script, using ESD tools (.py)…",
                         "Jupyter notebook (.ipynb)…",
                         "Jupyter notebook, using ESD tools (.ipynb)…"], texts
    for a in acts[:6]:
        a.triggered.emit(False)
    assert saved == ["pstudio", "py_simple", "py", "py_esd", "ipynb", "ipynb_esd"], saved
    # As users see it in 1.0.0: no advanced script, and a line after the plot file.
    from esdtools.core import features  # noqa: E402
    os.environ[features.ADVANCED_SCRIPT_ENV] = "0"
    try:
        assert plot_state.menu_groups() == (("pstudio",),
                                             ("py_simple", "py_esd", "ipynb", "ipynb_esd"))
        menu = PP.export_menu(F.QWidget(), saved.append)
        texts = [a.text().strip() for a in menu.actions()
                 if hasattr(a, "text") and "…" in a.text()]
        assert not any("advanced" in t for t in texts), texts
    finally:
        os.environ[features.ADVANCED_SCRIPT_ENV] = "1"

    from esdtools.app import window  # noqa: E402
    cw = window.MainWindow()
    written = []
    cw._write_script = lambda path, doc, simple=False, notebook=False, esd=False: \
        written.append((os.path.basename(path), simple, notebook) + (("esd",) if esd else ()))
    cw.keep_temporary_data = lambda what: True
    folder = tempfile.mkdtemp()
    cw.save_plot_state("py_simple", path=os.path.join(folder, "lesson"))
    cw.save_plot_state("py", path=os.path.join(folder, "exact.py"))
    cw.save_plot_state("ipynb", path=os.path.join(folder, "lesson"))
    cw.save_plot_state("py_esd", path=os.path.join(folder, "short"))
    cw.save_plot_state("ipynb_esd", path=os.path.join(folder, "short"))
    assert written == [("lesson.py", True, False), ("exact.py", False, False),
                       ("lesson.ipynb", False, True), ("short.py", False, False, "esd"),
                       ("short.ipynb", False, True, "esd")], written

    path = os.path.join(folder, "lesson.py")
    with open(path, "w") as fh:
        fh.write('"""\nT\n\nA simple script exported from Plot Studio 1 on today.\n"""\n')
    try:
        plot_state.read(path)
    except plot_state.StateError as exc:
        assert "simple script" in str(exc) and "advanced" in str(exc), exc
    else:
        raise AssertionError("a simple script has no settings to load")
    path = os.path.join(folder, "lesson.ipynb")
    with open(path, "w") as fh:
        fh.write("{}")
    try:
        plot_state.read(path)
    except plot_state.StateError as exc:
        assert "notebook" in str(exc), exc
    else:
        raise AssertionError("a notebook has no settings to load")


def check_alt_text():
    """alt text for the figure (Export ▾ › Alt text for the figure…): the window with the short alt text (its length counted) and the long description, each to copy; the menu entry; what a saved figure carries."""

    import test_alt_text as TA  # noqa: E402
    from esdtools.core import alt_text as A  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402

    A._LAND["geom"] = None
    # The menu entry.
    saved = []
    pg = plot_page.PlotPage()
    menu = plot_page.export_menu(F.QWidget(), saved.append, page=pg)
    texts = [a.text() for a in menu.actions() if hasattr(a, "text")]
    assert "Alt text for the figure…" in texts, texts
    # Nothing yet: said so, and no alt text in a saved file.
    pg.show_alt_text()
    assert "nothing on the map" in pg._alt_edits["short"][0].toPlainText()
    assert pg.alt_text_for_file() == ""
    # A layer: its alt text, counted, and the long description.
    pg._layers = [dm.LayerSpec(name="T", path="/data/tas.nc", variable="tas")]
    pg._data = [TA._anomaly_layer()]
    pg.show_alt_text()
    edit, count, _btn = pg._alt_edits["short"]
    assert "Warmest over Siberia" in edit.toPlainText(), edit.toPlainText()
    assert count.text() == f"{len(edit.toPlainText())} characters", count.text()
    edit.setPlainText("x" * (A.ALT_GOOD + 1))
    edit.textChanged.emit()                       # (the stand-in doesn't)
    assert "many journals ask for 250 or fewer" in count.text(), count.text()
    assert "(65°N, 101°E)" in pg._alt_edits["long"][0].toPlainText()
    assert pg.alt_text_for_file().startswith("Map of near-surface air temperature")


def check_reading_ahead():
    """reading ahead. The next few time steps are read in the background while one is shown; a step read ahead shows at once, without the worker; a read the page asks for goes before the background ones; the Settings switch (Speed › Read ahead) turns it off and lets them go."""
    import threading
    import time

    import test_slicing as TS  # noqa: E402
    from esdtools.core import settings as prefs  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import slicing  # noqa: E402
    from esdtools.tools.map_workspace.workspace import BackgroundJobs  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402

    # -- background jobs go after the others --------------------------------------------
    jobs = BackgroundJobs()
    order, gate = [], threading.Event()
    jobs.submit(lambda: (gate.wait(5), order.append("ahead 0")), None, background=True)
    time.sleep(0.1)                                      # (running, held at the gate)
    for k in (1, 2):
        jobs.submit(lambda k=k: order.append(f"ahead {k}"), None, background=True)
    asked = threading.Event()
    threading.Thread(target=lambda: (jobs.call(lambda: order.append("asked")), asked.set()),
                     daemon=True).start()
    time.sleep(0.1)
    gate.set()
    assert asked.wait(5)
    time.sleep(0.2)
    assert order == ["ahead 0", "asked", "ahead 1", "ahead 2"], order
    gate2 = threading.Event()
    jobs.submit(lambda: gate2.wait(5), None, background=True)
    time.sleep(0.1)
    for k in (3, 4):
        jobs.submit(lambda k=k: order.append(f"ahead {k}"), None, background=True)
    assert jobs.drop_background() == 2
    gate2.set()
    time.sleep(0.2)
    assert "ahead 3" not in order and "ahead 4" not in order


    # -- the Plot page ------------------------------------------------------------------
    class _Jobs:
        """The page's worker stood in: asked-for jobs run at once; background
    ones kept until run_background()."""

        def __init__(self):
            self.later, self.asked = [], 0

        def submit(self, fn, on_done, background=False):
            if background:
                self.later.append(fn)
                return
            self.asked += 1
            try:
                result, error = fn(), None
            except Exception as exc:              # noqa: BLE001
                result, error = None, exc
            on_done(result, error)

        def call(self, fn):
            self.asked += 1
            return fn()

        def drop_background(self):
            n, self.later = len(self.later), []
            return n

        def run_background(self):
            while self.later:
                self.later.pop(0)()


    @TS.with_xr
    def stepping():
        store = TS._Store(TS._years3())
        a = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=2)
        page = plot_page.PlotPage()
        page.jobs = _Jobs()
        reads = []
        real = slicing.read

        def counted(layer, store_, *args, **kwargs):
            reads.append(layer.time_index)
            return real(layer, store_, *args, **kwargs)
        slicing.read = counted
        # (The stand-in QSettings keeps nothing: the switch set here.)
        switch = {"read_ahead": True}
        real_get = prefs.get
        prefs.get = lambda key: switch[key] if key in switch else real_get(key)
        try:
            page.set_layers([a], store)
            assert reads == [2], reads
            page._read_ahead(1)                          # (after a step forward)
            assert len(page.jobs.later) == 3
            page.jobs.run_background()
            assert reads == [2, 3, 4, 5], reads
            asked = page.jobs.asked
            a.time_index = 3
            page.set_layers([a], store)                 # step 3: read ahead
            assert reads == [2, 3, 4, 5], "not read again"
            assert page.jobs.asked == asked, "shown at once, not through the worker"
            assert page._data and float(page._data[0].z.flat[0]) == float(
                real(a, store).data.values.flat[0]), "step 3's data"
            page._read_ahead(1)
            assert len(page.jobs.later) == 1, "4 and 5 there already: only 6"
            page.jobs.run_background()
            assert reads[-1] == 6, reads
            page._read_ahead(-1)                         # turned back
            assert len(page.ahead) <= 1, "the steps ahead the other way let go"
            # The switch off: nothing read ahead, what was let go.
            switch["read_ahead"] = False
            page.apply_preference("read_ahead", False)
            assert len(page.ahead) == 0 and page.jobs.later == []
            page._read_ahead(1)
            assert page.jobs.later == [], "off: nothing read ahead"
        finally:
            slicing.read = real
            prefs.get = real_get


    stepping()

    # -- the switch in Settings ----------------------------------------------------------
    from esdtools.app import settings_page  # noqa: E402
    assert prefs.DEFAULTS["read_ahead"] is True
    sp = settings_page.SettingsPage()
    assert "read_ahead" in sp._controls


def check_all_apps():
    """All apps, the project's overview. A tile per app (its own says "You are here"), a click starts the app in a window of its own; the other ways in; at the top of every AppShell app's sidebar (and Colormap Studio's), a page that isn't where the app starts, with Back."""


    from esdtools.tools.apps import catalog  # noqa: E402
    from esdtools.tools.apps.page import AppsPage, launched_text  # noqa: E402

    # -- the catalog ------------------------------------------------------------------------
    keys = [a.key for a in catalog.APPS]
    assert keys == ["esdtools", "climate_analysis", "projection_studio", "colormap_studio",
                    "data_studio", "sketch_studio", "theme_builder"], keys
    cmd = catalog.command("colormap_studio")
    assert cmd[1:] == ["-m", "esdtools.tools.launch", "colormap_studio"], cmd
    assert catalog.command("esdtools")[1:] == ["-m", "esdtools"]
    assert catalog.command("apps")[-1] == "apps"
    assert os.path.isdir(os.path.join(catalog.SRC, "esdtools")), catalog.SRC
    assert not catalog.launch("no_such_app")
    from esdtools.tools import launch as L  # noqa: E402
    assert callable(L.apps)

    # -- the page ---------------------------------------------------------------------------
    started = []
    said = []
    page = AppsPage(current="esdtools", back=lambda: said.append("back"),
                    links={"How to cite": lambda: said.append("cite")},
                    launcher=lambda k: started.append(k) or True)
    assert len(page.tiles) == 7 and len(page.others) == 2   # (no browser: old_ideas/)
    here = [t for t in page.tiles if t.here]
    assert [t.key for t in here] == ["esdtools"], "its own tile only"
    page.launched.connect(lambda k, ok: said.append((k, ok)))
    page.tiles[3].clicked.emit()
    assert started == ["colormap_studio"] and ("colormap_studio", True) in said
    here[0].clicked.emit()
    assert started == ["colormap_studio"], "its own tile starts nothing"
    page.back_btn.clicked.emit()
    page.link_buttons["How to cite"].clicked.emit()
    assert "back" in said and "cite" in said
    assert "Starting Colormap Studio" in launched_text("colormap_studio", True)
    alone = AppsPage(current="")
    assert not any(t.here for t in alone.tiles) and not alone.back_btn.isVisible()

    # -- in Plot Studio's sidebar -------------------------------------------------------
    from esdtools.app import window  # noqa: E402
    from esdtools.tools.apps import page as P  # noqa: E402
    cw = window.MainWindow()
    assert cw.nav_buttons[0] is cw.apps_btn and cw.apps_btn.full_text.strip() == "All apps"
    start = cw.current_tool()
    assert start != "apps", "not the start page"
    cw.show_tool("plot") if cw.tool("plot") else None
    before = cw.current_tool()
    assert cw.show_all_apps() and cw.current_tool() == "apps"
    apps_page = cw.page("apps")
    assert isinstance(apps_page, P.AppsPage) and apps_page.current == "esdtools"
    assert apps_page.back_btn.text().endswith(cw.tool(before).title), apps_page.back_btn.text()
    assert set(apps_page.link_buttons) == {"How to", "About", "How to cite"}
    apps_page.back_btn.clicked.emit()
    assert cw.current_tool() == before


def check_all_apps_exit():
    """All apps' red Exit (asked first in an app; the overview on its own just closes); Plot Studio's own logo on its tile; Colormap Studio on a light surface: Plot Studio's navy sidebar with a light line on its left, softened colors, outlined chips, roomier sliders."""


    from esdtools.tools.apps import catalog, page as P  # noqa: E402
    from esdtools.ui import theme as T, palette  # noqa: E402

    # -- Exit --------------------------------------------------------------------------------
    assert catalog.get("esdtools").icon == "waves", "Plot Studio's own logo"
    quits = []
    from PySide6.QtWidgets import QApplication  # noqa: E402
    class _App:
        def quit(self):
            quits.append(1)


    QApplication.instance = staticmethod(lambda: _App())
    asked = []
    P.confirm_exit = lambda parent, name: asked.append(name) or False     # Cancel
    page = P.AppsPage(current="colormap_studio")
    assert page.exit_btn.text() == "Exit" and "AppsExit" in P.page_style()
    page.exit_btn.clicked.emit()
    assert asked == ["Colormap Studio"] and not quits, "asked; Cancel keeps it open"
    P.confirm_exit = lambda parent, name: True
    assert page.exit_app() and quits == [1]
    alone = P.AppsPage(current="")
    asked.clear()
    assert alone.exit_app() and quits == [1, 1], "the overview on its own: no question"

    # -- Colormap Studio's light surface -----------------------------------------------------
    T.apply_theme("light")
    palette.request_surface(False)
    pal, _hover = palette.surface()
    assert palette.is_light(pal("#17181C")) and not palette.is_light(T.SIDEBAR_TOP)
    assert pal("#202126") != "#FFFFFF", "cards a softened white"
    assert pal("#1D1E23") != pal("#202126"), "the preview dock a grey under the page"
    sys.path.insert(0, os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio"))
    for name in ("main", "widgets", "modes"):
        sys.modules.pop(name, None)         # (imported by a check before, on the dark surface)
    import main as cm  # noqa: E402
    import widgets as cw  # noqa: E402
    assert cm.LIGHT and cw.LIGHT
    side = cm._side()
    assert T.SIDEBAR_TOP in side["bg"] and side["left"], "navy, with a line on its left"
    assert "min-height: 24px" in cm.APP_QSS, "room for the slider's handle"
    chip = cw.PaletteChip("#FFEE00", "yellow") if hasattr(cw, "PaletteChip") else None
    if chip is not None:
        assert cw.OUTLINE_RGBA in chip.styleSheet(), chip.styleSheet()
    palette.request_surface(False)


def check_asked_before_closing():
    """Closing Plot Studio: an empty plot just closes; with data, "Save your plot
    before closing?" (Exit without saving in red at the left; Cancel and Save
    plot at the right); once saved, "Your plot is saved (name). Close?"."""
    from esdtools.app import window  # noqa: E402
    cw = window.MainWindow()
    assert cw.confirm_close(), "nothing loaded: closes without asking"
    cw.layers[0].path, cw.layers[0].variable = "/data/sst.nc", "sst"
    asked = []
    pick = {"v": "cancel"}

    def ask(saved, name):
        asked.append((saved, name))
        return pick["v"]
    cw._ask_close = ask
    assert not cw.confirm_close() and asked[-1] == (False, ""), "Cancel: stays open"
    pick["v"] = "leave"
    assert cw.confirm_close()
    cw._mark_saved("/data/my_plot.pstudio")
    pick["v"] = "close"
    assert cw.confirm_close() and asked[-1] == (True, "my_plot.pstudio")
    cw.layers[0].variable = "ssta"                 # changed since: asked to save again
    pick["v"] = "cancel"
    assert not cw.confirm_close() and asked[-1][0] is False
    # The window itself: nothing clicked is Cancel.
    del cw._ask_close
    assert cw._ask_close(False, "") == "cancel" and cw._close_dialog is not None


def check_analysis_greyed_for_users():
    """Climate Analysis isn't open to everyone yet (core/features.py): without
    PLOTSTUDIO_ANALYSIS=1, Load Data's and Pre-process's Analyze, Trend map…,
    the layer menu's item and the region series' button are greyed (saying
    why), its All apps tile says it is being developed and can't be opened,
    and Plot Studio sends nothing to it."""
    import os
    from esdtools.core import features, data_model as dm
    from esdtools.app import load_page, preprocess_page, window
    from esdtools.tools.apps import catalog, page as P
    before = os.environ.get(features.ANALYSIS_ENV)
    os.environ[features.ANALYSIS_ENV] = "0"
    try:
        assert not features.analysis_enabled()
        ed = load_page.LayerEditor(dm.LayerSpec(name="L"), dm.DatasetStore())
        assert not ed.analyse_btn.isEnabled()
        assert ed.analyse_btn.toolTip() == features.ANALYSIS_NOTE
        pre = preprocess_page.PreprocessPage(dm.DatasetStore())
        assert not pre.plugin_btn.isEnabled() and not pre.trend_btn.isEnabled()
        assert not catalog.available("climate_analysis") and catalog.available("esdtools")
        apps = P.AppsPage("esdtools")
        tile = next(t for t in apps.tiles if t.key == "climate_analysis")
        assert tile.unavailable and not tile.isEnabled()
        assert not apps.open_app("climate_analysis"), "can't be opened"
        cw = window.MainWindow()
        assert cw.send_to_analysis(0) == "" and cw.open_analysis(0) == ""
        # Started from the command line anyway: a lasting note on its window.
        from esdtools.tools.analysis import app as A
        aw = A.ClimateAnalysis([])
        A.show_in_development(aw)
        assert "proceed with caution" in aw.in_development_note.text()
    finally:
        if before is None:
            os.environ.pop(features.ANALYSIS_ENV, None)
        else:
            os.environ[features.ANALYSIS_ENV] = before
    assert features.analysis_enabled(), "(the checks' own setting back)"
    # The Multi-panel page is under development: its Plot page buttons hidden
    # without PLOTSTUDIO_MULTIPANEL=1 (and its sidebar button, pages.py).
    from esdtools.tools.plotter import plot_page
    os.environ[features.MULTIPANEL_ENV] = "0"
    try:
        assert not features.multipanel_enabled()
        pp = plot_page.PlotPage()
        assert not pp.add_figure_btn.isVisible() and not pp.series_btn.isVisible()
    finally:
        os.environ[features.MULTIPANEL_ENV] = "1"
    pp = plot_page.PlotPage()
    assert pp.add_figure_btn.isVisible() and pp.series_btn.isVisible()


common.checks(check_same_file_follows, check_asked_before_closing,
              check_analysis_greyed_for_users, check_opening_plots, check_studio_names, check_color_caption_go_to_plot_quit, check_color_window_histogram, check_navigation_buttons, check_export_menu, check_alt_text, check_reading_ahead, check_all_apps, check_all_apps_exit, name="app")
