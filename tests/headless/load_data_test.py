"""Load Data: the path and its matches, Browse, copying pre-processing, data from the web and through an SSH tunnel, formulas, the data check."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import sys  # noqa: E402
import tempfile  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F


def check_path_matches():
    from PySide6.QtCore import QEvent, Qt
    from esdtools.core import data_model as dm
    from esdtools.app import load_page
    from esdtools.app import settings_page
    store = dm.DatasetStore()
    ed = load_page.LayerEditor(dm.LayerSpec(), store) if True else None
    d = tempfile.mkdtemp() + "/"
    for _n in ("tas_1990.nc", "tas_1991.nc", "tas_1992.nc", "tas_1993.nc", "pr_1990.nc", "tasmax_1990.nc"):
        open(d + _n, "w").close()
    os.makedirs(d + "sub", exist_ok=True)
    class Ev:
        def __init__(s, k): s.k = k
        def type(s): return QEvent.KeyPress
        def key(s): return s.k
        def modifiers(s): return Qt.NoModifier
    ed.path_edit.setText(d + "tas_")
    print("consumed:", ed._tab.eventFilter(ed.path_edit, Ev(Qt.Key_Tab)), "->", ed.path_edit.text()[len(d):])
    print("note:", ed.path_note.text()[:80])
    ed.path_edit.setText(d + r"re:tas_\d{4}\.nc"); ed._show_matches(); print("match note:", ed.path_note.text()[:90])
    sp = settings_page.SettingsPage(); print("settings has time_align:", "time_align" in sp._controls)
    from esdtools.app import window  # noqa


def check_copy_preprocessing_rows():
    """Copy pre-processing… on Load Data; Missing data and One color on one row, the Outline (filled layers too) on the next; the Load buttons' words; Analyze in navy; minor ticks past the end ones; the How to's contents and search."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402


    def widgets(lay):
        return [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget()]


    # -- (1) copy pre-processing -------------------------------------------------------------------
    from esdtools.app import copy_steps_dialog as CD  # noqa: E402
    a = dm.LayerSpec(name="Layer 1", path="/d/a.nc", variable="tas", plot_type="filled",
                     processing={"unit_to": "degC", "mask_below": 0.5, "time_mean": "all"})
    b = dm.LayerSpec(name="Layer 2", path="/d/a.nc", variable="pr", view="section")
    c = dm.LayerSpec(name="Layer 3", path="/d/a.nc", variable="ua")
    assert CD.sources(1, [a, b, c]) == [0], "only layers with steps to copy"
    units = {"tas": "K", "pr": "kg m-2 s-1"}
    dlg = CD.CopyStepsDialog(1, [a, b, c], lambda s: units.get(s.variable, ""))
    assert dlg.source() == 0
    assert set(dlg.boxes) == {"averages", "units", "mask_values"}
    assert dlg.boxes["averages"].isChecked(), "no caution: ticked"
    assert not dlg.boxes["units"].isChecked() and not dlg.boxes["mask_values"].isChecked(), \
        "another variable's units and values: unticked"
    dlg.boxes["units"].setChecked(True)
    dlg._accept()
    assert dlg.chosen() == (0, ["averages", "units"]), dlg.chosen()

    from esdtools.app import window  # noqa: E402
    cw = window.MainWindow()
    cw.layers[0].path, cw.layers[0].variable = "/d/a.nc", "tas"
    cw.layers[0].processing = {"unit_to": "degC", "time_mean": "all", "anomaly": "zonal"}
    cw._add_layer(dm.LayerSpec(name="Layer 2", path="/d/a.nc", variable="tas", view="section"))
    cw.apply_copied_steps(0, 1, ["averages", "units"])
    p = preprocess.settings(cw.layers[1].processing)
    assert p["unit_to"] == "degC" and p["time_mean"] == "all" and p["anomaly"] == "none"
    assert cw.layers[0].processing["anomaly"] == "zonal"
    ed = cw.editors[1]
    assert ed.copy_steps_btn.text().startswith("Copy pre-processing")
    got = []
    cw.copy_steps = lambda i: got.append(i)            # the window asks (stood in for)
    ed.copyStepsRequested.emit()

    # -- (5) Analyze in the navy of Go to Plot -----------------------------------------------------
    assert ed.analyse_btn.objectName() == "Dark" or getattr(ed.analyse_btn, "dark", False)
    pre = cw.page("preprocess")
    assert getattr(pre.plugin_btn, "dark", False)

    # -- (2), (3) colormap rows, an outline for filled layers ----------------------------------------
    for kind in ("filled", "gridded"):
        p = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type=kind), "label")
        assert p.outline_row is not None and p.edge_swatch is not None, kind

    # -- (4) the Load buttons' words ------------------------------------------------------------------
    from esdtools.tools.plotter import layer_colormap as LC  # noqa: E402
    from esdtools.tools.map_workspace import map_panel as MP  # noqa: E402
    assert 'C.dark_button("Load colormap"' in open(LC.__file__, encoding="utf-8").read()
    assert 'C.dark_button("Load ▾"' in open(MP.__file__, encoding="utf-8").read()

    # -- (6) minor ticks past the end ones -------------------------------------------------------------
    p = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "label")
    p._open_tick_dialog()
    d = p._cbar_dialog
    assert not d.minor_beyond.isChecked() and not d.minor_beyond.isEnabled(), "minor ticks off"
    p._set("cbar_minor", "auto")
    assert d.minor_beyond.isEnabled()
    d.minor_beyond.toggled.emit(True)
    assert p.s.get("cbar_minor_beyond") is True
    assert "past the end" in p.tick_adv_note.text()
    d._reset_ticks()
    assert p.s.get("cbar_minor_beyond") is False

    # -- (9) the How to: contents and search ----------------------------------------------------------
    from esdtools.app import help_pages as H  # noqa: E402
    text = H._how_to_html()
    assert text.count("<a name='s") >= 15 and "<a name='contents'>" in text
    assert "href='#s1'" in text and "href='#contents'" in text
    assert text.index("<a name='contents'>") < text.index("<a name='s1'>"), "contents first"
    page = H.HowToPage()
    assert page.find_edit is not None and page.find_note.text() == ""


    class Cur:
        def __init__(self, end):
            self.end = end

        def isNull(self):
            return self.end is None

        def position(self):
            return self.end


    class Doc:
        """QTextDocument.find, stood in for by a plain string (case ignored)."""

        def __init__(self, text):
            self.text = text.lower()

        def find(self, q, at):
            start = at if isinstance(at, int) else at.position()
            i = self.text.find(q.lower(), start)
            return Cur(None if i < 0 else i + len(q))


    doc = Doc("Colorbar ticks; the colorbar's label; COLORBAR")
    assert [c.position() for c in H.find_all(doc, "colorbar")] == [8, 28, 46]
    assert H.find_all(doc, "") == [] and H.find_all(doc, "nope") == []


def check_browse_and_anomaly():
    """Load Data's Browse… and the time-bounds switch on one row; the time mean's anomaly over a base period (Years from … to); Colormap Studio's empty ends stretched over (the colors that remain spread over the whole colormap, as Splice does) or held."""

    import test_slicing as TS  # noqa: E402
    import fake_xr  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402

    # -- (1) one row: the switch and Browse… --------------------------------------------------
    src = common.page_source("load")   # (the page and its parts)
    i, j = src.index("self.grid_row = QWidget()"), src.index('browse = GhostButton("Browse"')
    assert 0 < j - i < 3000, "the grid file and Browse on one row"
    k = src.index("left.addWidget(self.bounds_row)")
    assert src.index("self.sync_switch = Switch") < k < src.index("self.time_box = self._boxed"), \
        "the time-bounds switch in the Timestep box"
    from esdtools.app import load_page as LP  # noqa: E402
    ed = LP.LayerEditor(dm.LayerSpec(name="L"), dm.DatasetStore())
    assert not ed.busy_note.isVisible()
    ed._show_busy("sst.nc")
    assert ed.busy_note.isVisible() and "Loading…" in ed.busy_note.text() \
        and "sst.nc" in ed.busy_note.toolTip()
    ed._hide_busy()
    assert not ed.busy_note.isVisible(), "gone once loaded"

    # -- From a layer ▾: its file; its file and variable; with its pre-processing too ----
    import test_slicing as TS2  # noqa: E402
    st = TS2._Store(TS2._years3())
    one = dm.LayerSpec(name="L1", path="f.nc", variable="tas", view="map", time_index=20,
                       plot_type="contour", settings={"cmap": "viridis", "n_levels": 7},
                       processing={"unit_to": "degC"})
    two = dm.LayerSpec(name="L2", settings={"cmap": "magma"}, sync_time=False)
    e2 = LP.LayerEditor(two, st)
    assert not e2.from_layer_btn.isEnabled(), "greyed when it starts"
    e2.others_source = lambda: [two]
    e2.refresh_from_layer()
    assert not e2.from_layer_btn.isEnabled(), "greyed with no other layer's file"
    e2.others_source = lambda: [one, two]
    e2.refresh_from_layer()
    assert e2.from_layer_btn.isEnabled()
    e2._fill_from_layer()
    texts = [a.text().strip() for a in e2.from_layer_menu.actions()]
    assert texts == ["L1  (tas in f.nc)", "Open its file", "Open its file and variable (tas)",
                     "Open its file and variable, with its pre-processing and plot style"], texts
    times = []
    e2.timeChanged.connect(lambda: times.append(1))
    e2.take_file_of(one)
    assert two.path.endswith("f.nc") and two.settings == {"cmap": "magma"}, "its own style"
    assert two.sync_time and two.time_index == 20 and times, "at L1's step, kept in step"
    assert e2.busy_note.isVisible() and "Loaded" in e2.busy_note.text(), "said in green"
    e2._file_opened("nowhere.nc", None, "no such file")
    assert "Not opened" in e2.busy_note.text()
    e2.load_file("")
    assert not e2.busy_note.isVisible(), "no file: nothing said"
    e2.load_file("f.nc")
    e2.take_file_of(one)
    e2.take_variable_of(one)
    # (the stand-in Qt's variable list stays empty: the variable isn't checked here)
    assert two.plot_type != "contour" and two.settings == {"cmap": "magma"}
    assert two.processing == {}, "its file and variable only"
    copied = []
    e2.processingCopied.connect(lambda: copied.append(1))
    e2.take_variable_of(one, everything=True)
    assert two.plot_type == "contour" and two.processing == {"unit_to": "degC"} and copied
    assert two.settings == {"cmap": "viridis", "n_levels": 7}, "L1's style too"
    two.settings["cmap"] = "magma"
    two.processing["unit_to"] = "K"
    assert one.settings["cmap"] == "viridis" and one.processing["unit_to"] == "degC", \
        "copies, not shared"
    three = dm.LayerSpec(name="L3", path="g.nc", variable="tas", settings={"cmap": "magma"})
    e3 = LP.LayerEditor(three, st)
    # Under the plot types, one row of a fixed height: Draw as for a vector,
    # Hatching only for filled and gridded, nothing for contour. The vector's
    # pairing note goes in the Variable panel on the right, not under the boxes.
    three.plot_type = "vector"
    e3._refresh_vector(None)
    assert e3.draw_as.isVisible() and e3.style_seg.isVisible()
    assert e3._vector_note and "zonal (U)" in e3._vector_note[0]
    assert not e3.var_hint.isVisible(), "not under the boxes"
    three.plot_type = "contour"
    e3._refresh_vector(None)
    e3._refresh_hatch_only()
    assert not e3.draw_as.isVisible() and not e3.hatch_only_row.isVisible()
    assert e3._vector_note is None
    # The Plot page's type chips: the form shows the new type.
    three.plot_type = "gridded"
    e3.sync_from_layer()
    assert e3.type_cards["gridded"].isChecked()

    # -- (2) the time mean's anomaly over a base period ------------------------------------------
    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    page = pp.PreprocessPage(store)
    page.set_layers([layer], 0)
    page._put("anomaly", "time")
    assert page.anom_box.isVisible() and not page.anom_months_row.isVisible()
    page.anom_start.setCurrentIndex(12)
    page.anom_stop.setCurrentIndex(23)
    assert layer.processing["anom_start"] == 12 and layer.processing["anom_stop"] == 23
    assert "steps 13–24" in page.anom_note.text(), page.anom_note.text()
    page._put("anomaly", "monthly")
    assert page.anom_months_row.isVisible()


    def run():
        from esdtools.render import map_render as mr
        # value = 10 * year + month + lat; March 2001 (step 15) = 10 + 3 + lat.
        layer.processing = {"anomaly": "time", "anom_start": 12, "anom_stop": 23,
                            "anom_weights": "equal"}
        (d,), problems = mr.prepare_layers([layer], store)
        assert not problems, problems
        assert np.allclose(d.z, (10 + 3) - (10 + 6.5)), d.z     # minus the 2001 mean
        # each month by its days: the 2001 mean of 1..12 weighed by 31, 28, 31 ...
        layer.processing = {"anomaly": "time", "anom_start": 12, "anom_stop": 23}
        (d,), problems = mr.prepare_layers([layer], store)
        days = np.array([31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31], float)
        weighted = (days * np.arange(1, 13)).sum() / days.sum()
        assert np.allclose(d.z, 3 - weighted, atol=1e-4), (d.z, 3 - weighted)
        layer.processing = {"anomaly": "time", "anom_weights": "equal"}
        (d,), _p = mr.prepare_layers([layer], store)
        assert np.allclose(d.z, (10 + 3) - (10 + 6.5)), d.z     # every year: also 10 + 6.5
        layer.processing = {"anomaly": "time", "anom_start": 0, "anom_stop": 11,
                            "anom_weights": "equal"}
        (d,), _p = mr.prepare_layers([layer], store)
        assert np.allclose(d.z, (10 + 3) - 6.5), d.z            # minus the 2000 mean


    sys.modules["xarray"] = fake_xr
    try:
        run()
    finally:
        sys.modules.pop("xarray", None)

    # -- (3) Colormap Studio: empty ends --------------------------------------------------------
    sys.path.insert(0, os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio"))
    from esdtools.tools.colormap_studio import cmap_utils as cu  # noqa: E402
    row = [None, None, "#000000", None, "#FFFFFF"]
    assert cu.trim_slots(row) == ["#000000", None, "#FFFFFF"]
    held = cu.interpolate_slots(row, 5)
    stretched = cu.interpolate_slots(row, 5, ends="stretch")
    assert held[:3] == ["#000000"] * 3, held                   # the first color held
    assert stretched[0] == "#000000" and stretched[-1] == "#FFFFFF"
    assert stretched[2] in ("#7F7F7F", "#808080"), stretched   # grey in the middle
    msrc = common.colormap_modes_source()   # (mode_*.py: what was modes.py)
    assert msrc.count("ends = ends_row(self)") == 2, "Discretize and From scratch"
    assert "boxes = cu.trim_slots(boxes)" in msrc and 'ends=ends' in msrc


def check_web_and_trends():
    """data from the web (Load Data › From the web…), a trend map from Pre-process › Averages (Climate Analysis's Trends page with the layer), and big files read in pieces (Settings › Speed)."""

    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import web_data as W  # noqa: E402

    # -- From the web… ---------------------------------------------------------------------------
    from esdtools.app import load_page  # noqa: E402
    from esdtools.app.web_data_dialog import WebDataDialog  # noqa: E402
    ed = load_page.LayerEditor(dm.LayerSpec(name="L"), dm.DatasetStore())
    assert ed.web_btn.text().startswith("From the web")
    dlg = WebDataDialog("")
    assert not dlg.open_btn.isEnabled()
    url = W.DATASETS[0][2]
    dlg.url.setText(url)
    dlg._on_typed(url)
    assert dlg.open_btn.isEnabled() and dlg.problem.text() == ""
    link = url.replace("/dodsC/", "/fileServer/")
    dlg.url.setText(link)
    dlg._on_typed(link)
    assert "Opens as the OPeNDAP address" in dlg.problem.text()
    dlg._open()
    assert dlg.address() == url
    dlg2 = WebDataDialog("")
    dlg2._on_typed("ftp.example/x.nc")
    assert "https://" in dlg2.problem.text() and not dlg2.open_btn.isEnabled()

    # -- Trend map… -------------------------------------------------------------------------------
    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    page = pp.PreprocessPage(TS._Store(TS._years3()))
    page.set_layers([dm.LayerSpec(name="T", path="f.nc", variable="tas")], 0)
    asked = []
    page.trendRequested.connect(asked.append)
    page.trend_btn.clicked.emit()
    assert asked == [0], asked
    src = open(os.path.join(ROOT, "src", "esdtools", "app", "pages.py"), encoding="utf-8").read()
    assert 'send_to_analysis(i, "trends")' in src
    from esdtools.tools.analysis import app as A  # noqa: E402
    from esdtools.tools.analysis import catalog as cat  # noqa: E402
    assert "trends" in cat.ANALYSES_BY_KEY
    shown = []


    class _Stub:
        data_page = type("DP", (), {"receive": lambda self, item: type(
            "E", (), {"item": item})()})()

        def show_tool(self, key, **request):
            shown.append((key, request))

        def analyse(self, name):
            shown.append(("home", name))

        def _to_front(self):
            pass

        def statusBar(self):
            return type("SB", (), {"showMessage": lambda *a: None})()


    msg = {"kind": "dataset", "version": 1, "name": "T", "path": "f.nc", "variable": "tas",
           "analysis": "trends"}
    from esdtools.core import bridge  # noqa: E402
    msg["version"] = bridge.VERSION
    A.ClimateAnalysis.receive_message(_Stub(), msg)
    assert shown and shown[-1][0] == "trends" and shown[-1][1].get("dataset") == "T", shown
    msg.pop("analysis")
    A.ClimateAnalysis.receive_message(_Stub(), msg)
    assert shown[-1] == ("home", "T"), shown

    # -- Read big files in pieces ---------------------------------------------------------------
    from esdtools.core import settings as prefs  # noqa: E402
    from esdtools.app import settings_page  # noqa: E402
    assert prefs.DEFAULTS["read_in_pieces"] is True
    sp = settings_page.SettingsPage()
    assert "read_in_pieces" in sp._controls


def check_formulas():
    """formulas. Load Data's "Formula" makes a variable of the file from a typed expression (checked as typed, units worked out, or typed), chosen at once and seen by every layer on the file; "From other layers" adds a layer worked out from the others (A - B), with letters that stay with the layers."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    import test_slicing as SL  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402


    def _store(store=None):
        store = store or dm.DatasetStore()
        ds = SL._years3()
        info = dm.DatasetInfo("f.nc", ds, "netcdf")
        for name in ds.variables:
            info.variables[name] = dm.describe_variable(ds, name)
        store._open[dm.normalize_path("f.nc")] = info
        return store, info


    @SL.with_xr
    def dialog():
        from esdtools.ui import formula_dialog as FD
        store, info = _store()
        dlg = FD.FormulaDialog(store, "f.nc")
        # Cancel in red and tall as Make it; the lists narrower than the Kind
        # buttons (PICK_SHARE), a divider between Variable and Kind.
        assert dlg.cancel_btn.property("danger") and FD.FOOT_H >= 38
        assert len(dlg.pick_rows) == 2 and FD.PICK_SHARE < 100
        import inspect  # noqa: E402
        src = inspect.getsource(FD.FormulaDialog.__init__)
        assert 'grid.addWidget(QLabel("Units"), 2, 0' in src, "Units under the formula"
        assert not dlg.ok_btn.isEnabled()
        # Functions in two lists: their kind, then the kind's functions.
        from esdtools.core import formula as FX
        listed = {f for _k, fs in FX.FUNCTION_GROUPS for f, _w in fs}
        assert listed == set(FX.FUNCTIONS), "every function, in one kind each"
        assert list(dlg.kind_buttons) == [k for k, _f in FX.FUNCTION_GROUPS]
        dlg.kind_buttons["Trigonometry"].clicked[bool].emit(True)
        assert dlg.kind_buttons["Trigonometry"].isChecked()
        assert not dlg.kind_buttons["Powers and roots"].isChecked()
        assert dlg.fn_pick.itemData(1) == "sin(" and dlg.fn_pick.findData("where(") < 0
        dlg.name_edit.setText("tasC")
        dlg.expr_edit.setText("tas - 273")
        assert "C" not in dlg.units_edit.text() or dlg.units_edit.text() == "K"
        dlg.expr_edit.setText("tas - 273.15")
        assert dlg.units_edit.text() == "degC", dlg.units_edit.text()
        assert "°C" in dlg.units_note.text() and dlg.ok_btn.isEnabled()
        assert "Uses tas" in dlg.status.text()
        dlg.expr_edit.setText("tsa - 273.15")
        assert "did you mean tas" in dlg.status.text() and not dlg.ok_btn.isEnabled()
        dlg.expr_edit.setText("")
        dlg.var_pick.setCurrentIndex(dlg.var_pick.findData("tas"))
        dlg._put(dlg.var_pick)
        assert dlg.expr_edit.text() == "tas"
        dlg.expr_edit.setText("tas - 273.15")
        dlg._accept()
        assert dlg.made == "tasC" and store.formulas_for("f.nc")["tasC"]["units"] == "degC"
        assert info.variables["tasC"].units == "degC"
        # Changed: units typed stay typed.
        dlg = FD.FormulaDialog(store, "f.nc", name="tasC")
        assert dlg.editing == "tasC" and dlg.expr_edit.text() == "tas - 273.15"
        assert not dlg._units_typed and dlg.remove_btn.isVisible() is not False
        dlg.units_edit.setText("Celsius")
        dlg._on_units_typed("Celsius")
        dlg.expr_edit.setText("tas - 273")
        assert dlg.units_edit.text() == "Celsius"
        dlg._accept()
        assert store.formulas_for("f.nc")["tasC"] == {"expr": "tas - 273", "units": "Celsius"}
        dlg = FD.FormulaDialog(store, "f.nc", name="tasC")
        assert dlg._units_typed and dlg.units_edit.text() == "Celsius"
        dlg._remove()
        assert dlg.removed == ["tasC"] and "tasC" not in info.variables


    @SL.with_xr
    def load_page():
        from esdtools.app import load_page as LP
        from esdtools.ui import formula_dialog as FD
        store, info = _store()
        a = dm.LayerSpec(name="A", path="f.nc", variable="tas")
        b = dm.LayerSpec(name="B", path="f.nc", variable="tas")
        ea, eb = LP.LayerEditor(a, store), LP.LayerEditor(b, store)
        assert ea.formula_btn.isEnabled() and ea.formula_btn.text() == "Formula"
        before = ea.var_combo.count()

        def fake_exec(dlg):
            dlg.name_edit.setText("tasC")
            dlg.expr_edit.setText("tas - 273.15")
            dlg._accept()
            return True
        FD.FormulaDialog.exec = fake_exec
        told = []
        ea.formulasChanged.connect(told.append)
        ea._formula()
        assert told == ["f.nc"] and "tasC" in info.variables, told
        # (the stand-in combo box keeps no item data: counted instead)
        assert ea.var_combo.count() == before + 1, (before, ea.var_combo.count())
        # (the stand-in combo box chooses nothing: the layer's variable set by hand)
        a.variable = "tasC"
        ea._on_variable_changed = lambda *_: None
        ea._update_var_info(info.variables["tasC"])
        assert "A formula: tasC = tas - 273.15" in ea.var_info.text.text(), ea.var_info.text.text()
        assert eb.var_combo.count() == before
        eb.variables_changed()
        assert eb.var_combo.count() == before + 1


    @SL.with_xr
    def window():
        from esdtools.app import window as W
        from esdtools.app.combine_editor import CombineEditor
        cw = W.MainWindow()
        _store(cw.store)
        cw.store.define_formula("f.nc", "tasC", "tas - 273.15")
        cw.layers[0].path, cw.layers[0].variable = "f.nc", "tas"
        cw._keep_formulas(cw.layers[0])
        assert cw.layers[0].formulas == {"tasC": {"expr": "tas - 273.15", "units": "degC"}}
        cw._add_layer(dm.LayerSpec(name="Two", path="f.nc", variable="tasC", time_index=2))
        cw._on_add_requested(cw.editors[0], "formula")
        ed = cw.editors[-1]
        assert isinstance(ed, CombineEditor)
        spec = cw.layers[-1]
        assert spec.combine["expr"] == "A - B"
        assert spec.combine["refs"] == {"A": cw.layers[0].uid, "B": cw.layers[1].uid}
        assert "<b>A</b> = " in ed.legend.text() and ed.problems() == []
        ed.expr_edit.setText("A - C")
        assert ed.problems() and "no variable called C" in ed.problems()[0]
        assert spec.combine["expr"] == "A - B", "only a usable formula is kept"
        ed.expr_edit.setText("(A + B) / 2")
        assert spec.combine["expr"] == "(A + B) / 2"
        # A third layer gets C; moving and renaming keep the letters.
        cw._add_layer(dm.LayerSpec(name="Three", path="f.nc", variable="tas"))
        ed.refresh()
        assert spec.combine["refs"]["C"] == cw.layers[-1].uid
        cw._move(0, 1)
        assert spec.combine["refs"]["A"] == cw.layers[1].uid
        # A copy is a layer of its own; a formula of layers doesn't go to Analysis.
        cw._duplicate(0)
        assert cw.layers[1].uid != cw.layers[0].uid
        # Duplicate layer from the Plot page (a layer's right-click): a copy after it.
        n, first = len(cw.layers), cw.layers[0]
        assert cw.duplicate_layer_from_plot(first)
        assert len(cw.layers) == n + 1 and cw.layers[1].uid != first.uid
        assert cw.layers[1].variable == first.variable
        assert not cw.duplicate_layer_from_plot(dm.LayerSpec(name="Not here"))
        cw._remove(1, ask=False)
        # Snapshots go with the plot file (tools › snapshots), and come back.
        from esdtools.core import snapshots as SN
        row = SN.to_doc([SN.make({"map": {}, "figure": {}, "layers": []}, [],
                                 b"\xff\xd8\xff\xe0" + b"\x00" * 16, "Kept")])
        cw.restore_tool_states({"snapshots": row})
        assert [x.name for x in cw.plot_page.snapshots()] == ["Kept"]
        assert cw.tool_states()["snapshots"][0]["name"] == "Kept"
        cw.restore_tool_states({})                     # a plot without any: none
        assert cw.plot_page.snapshots() == [] and "snapshots" not in cw.tool_states()
        assert cw.send_to_analysis(cw.layers.index(spec)) == ""
        # The Pre-process page takes it (nothing of its own to pre-process).
        from esdtools.app import preprocess_page as PP
        page = PP.PreprocessPage(cw.store)
        page.set_layers(cw.layers, cw.layers.index(spec))


    dialog()
    load_page()
    window()


def check_data_check():
    """the data check on Load Data. Picking a variable checks it (core/data_check.py); what looks wrong shows in the Data check box with a Fix button, which sets the fix on Pre-process and takes the line away; a clean variable shows nothing."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    import test_data_check as TC  # noqa: E402
    import test_slicing as SL  # noqa: E402
    from esdtools.core import data_check  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.ui import background  # noqa: E402

    # The check's thread, run at once here.
    background.run = lambda fn, done, name="": done(fn(), None)


    def _store(ds):
        store = dm.DatasetStore()
        info = dm.DatasetInfo("f.nc", ds, "netcdf")
        for name in ds.variables:
            info.variables[name] = dm.describe_variable(ds, name)
        store._open[dm.normalize_path("f.nc")] = info
        return store, info


    def _editor(LP, layer, store):
        """(The stand-in combo box chooses nothing: the variable picked by hand.)"""
        ed = LP.LayerEditor(layer, store)
        ed.var_combo.current_name = lambda: "tas"
        ed._on_variable_changed()
        return ed


    @SL.with_xr
    def run():
        from esdtools.app import load_page as LP
        data_check.forget()
        clean = TC._ds()
        vals = np.array(clean["tas"].values, float)
        vals[:, 0, 0] = -999.0
        vals[0, 1, 1] = 420.0
        store, info = _store(TC._ds(vals))
        layer = dm.LayerSpec(name="T", path="f.nc", variable="tas")
        ed = _editor(LP, layer, store)

        panel = ed.check_panel
        assert panel.isVisible(), "something to say"
        keys = [f.key for f in panel.findings]
        assert keys == ["fill", "range"], keys
        assert "2 things to look at" in panel.heading.text()
        assert [b.text() for b in panel.buttons] == ["Hide -999", "Hide values above 350"]
        changed = []
        ed.changed.connect(lambda: changed.append(1))
        panel.buttons[0].clicked[bool].emit(False)
        assert layer.processing.get("mask_equal") == [-999.0], layer.processing
        assert [f.key for f in panel.findings] == ["range"] and changed
        panel.buttons[0].clicked[bool].emit(False)
        assert layer.processing.get("mask_above") == 350.0
        assert not panel.isVisible(), "all fixed"
        # A clean variable: nothing.
        data_check.forget()
        store, info = _store(clean)
        layer = dm.LayerSpec(name="T", path="f.nc", variable="tas")
        ed = _editor(LP, layer, store)

        assert not ed.check_panel.isVisible()
        # Month-end stamps: the fix moves the file's dates (Pre-process › Calendar).
        ends = np.array([np.datetime64(f"{2000 + (m // 12)}-{m % 12 + 1:02d}-01")
                         for m in range(1, 37)], dtype="datetime64[ns]")
        data_check.forget()
        store, info = _store(TC._ds(times=ends))
        layer = dm.LayerSpec(name="T", path="f.nc", variable="tas")
        ed = _editor(LP, layer, store)
        moved = []
        ed.timeAxisChanged.connect(moved.append)
        assert [f.key for f in ed.check_panel.findings] == ["time_stamp"]
        ed.check_panel.buttons[0].clicked[bool].emit(False)
        assert layer.processing.get("time_shift_days") == -15.0 and moved == ["f.nc"]
        assert info.time_shift_days == -15.0
        assert not ed.check_panel.isVisible()


    run()
    # Pre-process has a card for the coordinates (built from the step's fields).
    from esdtools.app import preprocess_page as pp  # noqa: E402
    page = pp.PreprocessPage(SL._Store(SL._years3()))
    assert "coords_radians" in page._step_widgets


def check_ssh_tunnel():
    """data through an SSH tunnel and HDF5 file locking. From the web… has "Through an SSH tunnel"; the tunnel window connects with a stand-in ssh, remembers the server (never a secret), lists the tunnel, and gives the address to open; Settings has "Lock files while reading"."""
    import stat

    from esdtools.ui import background  # noqa: E402
    background.run = lambda fn, done, name="": done(fn(), None)
    from esdtools.core import settings as prefs  # noqa: E402
    from esdtools.core import tunnel as TN  # noqa: E402
    kept = {}
    prefs.put = lambda k, v: kept.__setitem__(k, v)            # (what is remembered)
    prefs_get = prefs.get
    prefs.get = lambda k: kept.get(k, prefs_get(k))

    folder = tempfile.mkdtemp()
    ssh = os.path.join(folder, "ssh")
    with open(ssh, "w") as f:
        f.write("#!" + sys.executable + "\n" + """
import socket, sys
spec = sys.argv[sys.argv.index("-L") + 1]
s = socket.socket(); s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
s.bind(("127.0.0.1", int(spec.split(":")[1]))); s.listen(5)
while True:
    c, _a = s.accept(); c.close()
""")
    os.chmod(ssh, os.stat(ssh).st_mode | stat.S_IEXEC)
    real_init = TN.Tunnel.__init__
    TN.Tunnel.__init__ = lambda self, *a, **k: real_init(self, *a, **dict(k, ssh=ssh))

    from esdtools.app.web_data_dialog import WebDataDialog  # noqa: E402
    from esdtools.app.tunnel_dialog import TunnelDialog  # noqa: E402
    web = WebDataDialog()
    assert hasattr(web, "_through_tunnel")

    dlg = TunnelDialog()
    dlg.host.setText("-oProxyCommand=evil")
    dlg.connect_tunnel()
    assert dlg.status.text().startswith("A server is"), dlg.status.text()
    assert not dlg.use_btn.isEnabled()
    dlg.host.setText("me@server")
    dlg.local_port.setValue(TN.free_port())
    dlg.connect_tunnel()
    assert dlg.status.text().startswith("Connected"), dlg.status.text()
    assert dlg.open_list.count() == 1 and dlg.use_btn.isEnabled()
    assert kept["tunnel_host"] == "me@server"
    dlg.path.setText("data/REPO/sst.nc")             # a path on the server's disk: said
    dlg._use()
    assert "server's disk" in dlg.status.text() and dlg.address() == ""
    dlg.path.setText("thredds/dodsC/data/sst.nc")
    dlg._use()
    port = dlg.tunnel.local_port
    assert dlg.address() == f"http://127.0.0.1:{port}/thredds/dodsC/data/sst.nc", dlg.address()
    assert kept["tunnel_path"] == "thredds/dodsC/data/sst.nc"
    assert set(kept) <= {"tunnel_host", "tunnel_remote_port", "tunnel_local_port", "tunnel_path"}
    assert not any("pass" in k for k in prefs.DEFAULTS if k.startswith("tunnel")), "no secrets"
    # Closed: an address through it says how to open it again.
    from esdtools.core import web_data  # noqa: E402
    TN.stop_all()
    assert "SSH tunnel" in web_data.problem_hint("error", dlg.address())

    from esdtools.app.settings_page import SettingsPage  # noqa: E402
    page = SettingsPage()
    assert "hdf5_file_locking" in page._controls


def check_analyze_and_detail():
    """Load Data's Analyze (no ellipsis); Pre-process: the Layer box in the grey box under the bar, the Detail bar (kept in step with Load Data's), Calendar's "Time axis from time bounds", one "Coordinates & dimensions" card (radians and the dimensions' units, one Reset), and the units on one row: the file's, and what to convert them to."""

    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402

    src = common.page_source("load")
    assert 'GhostButton("Analyze", "modes")' in src


    @TS.with_xr
    def preprocess():
        from esdtools.app import preprocess_page as pp
        store = TS._Store(TS._years3())
        store.info.variables["tas"].units = "m s**-1"
        a = dm.LayerSpec(name="A", path="f.nc", variable="tas")
        page = pp.PreprocessPage(store)
        page.set_layers([a], 0)
        # The Layer box in the grey info box.
        page_src = open(pp.__file__).read()
        assert "self.info.layout().addWidget(self.layer_combo" in page_src
        # Detail: Load Data's bar, here too.
        from esdtools.app.load_common import DetailBar
        assert isinstance(page.detail_bar, DetailBar)
        got = []
        page.detail_bar.changed.connect(lambda thin, stride: got.append((thin, stride)))
        page.detail_bar.stride_spin.set_value(4)
        page.detail_bar._on_change()
        assert got == [(True, 4)]
        # Time bounds: the switch in Calendar (hidden: this file has none).
        assert hasattr(page, "bounds_row") and not page.bounds_row.isVisible()
        # One card for coordinates and dimensions; its Reset takes both off.
        assert "coords" in pp.OWN_CARDS and "coords_radians" in page._step_widgets
        assert '"Coordinates & dimensions"' in page_src
        a.processing = {"coords_radians": True, "dim_scale": {"lev": [0.001, "km"]}}
        page._reset_group("coords+dims")
        assert a.processing == {"coords_radians": False}, a.processing
        # Units: the data's units on the Convert row, in its dropdown.
        page._sync()
        first = page.src_combo.itemText(0)
        assert "m s**-1" in first and "m/s" in first and "as in the file" in first, first
        store.info.variables["tas"].units = "furlongs"
        page._sync()
        assert "not recognised" in page.src_combo.itemText(0)


    preprocess()
    # The window keeps Pre-process's Detail bar, Load Data's and the Plot page's in step.
    pages_src = open(os.path.join(ROOT, "src/esdtools/app/pages.py")).read()
    assert "w.pre_page.detail_bar.changed.connect" in pages_src
    win_src = open(os.path.join(ROOT, "src/esdtools/app/window.py")).read()
    assert "self.pre_page.detail_bar.set_value(thin, stride)" in win_src
    assert "self.pre_page.time_axis_changed()" in win_src


common.checks(check_path_matches, check_copy_preprocessing_rows, check_browse_and_anomaly, check_web_and_trends, check_formulas, check_data_check, check_ssh_tunnel, check_analyze_and_detail, name="load data")
