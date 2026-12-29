"""The Pre-process page: masks (by value, by a region, from another file or layer), anomalies (in time, in space, from a file, significance), averages (in time, seasons, year by year, weights), coordinates, crops and its top bar."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import sys  # noqa: E402
import re  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F
from esdtools.ui import theme  # noqa: E402

theme.apply_theme("light")


def check_hide_values():
    """Pre-process > Mask > Hide values equal to."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess as P  # noqa: E402
    from esdtools.app.preprocess_page import PreprocessPage  # noqa: E402

    page = PreprocessPage(dm.DatasetStore())
    spec = dm.LayerSpec(name="Layer 1", path="", variable="pr")
    page.set_layers([spec], 0)
    page.mask_equal.setText("-999, 0")
    page._on_equal()
    assert P.settings(spec.processing)["mask_equal"] == [-999.0, 0.0], spec.processing
    page.mask_equal.setText("-999, oops")
    page._on_equal()
    assert "oops" in page.mask_equal_note.text()
    assert P.settings(spec.processing)["mask_equal"] == [-999.0, 0.0], "kept until fixed"
    page.mask_equal.setText("")
    page._on_equal()
    assert P.settings(spec.processing)["mask_equal"] == []


def check_field_to_subtract():
    """the field to subtract (Pre-process > Anomaly > Subtract a field) gets Pre-process steps of its own, set on the Pre-process page itself in a window of its own; Analyze and Go to Plot keep the same navy when disabled (the text dims instead)."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.app import reference_steps_dialog as RD  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import reference as R  # noqa: E402

    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    page = pp.PreprocessPage(store)
    page.set_layers([layer], 0)
    page._put("anomaly", "field")
    assert page.ref_steps_btn.toolTip() and "None" in page.ref_steps_note.text()

    # -- the window: the Pre-process page for the field ------------------------------------
    var = store.info.variables["tas"]
    ref_spec, _how = R.reference_spec(layer, var, store.info, store.info, var, {})
    assert ref_spec.time_index == 14 and ref_spec.variable == "tas"
    d = RD.ReferenceStepsDialog(store, ref_spec, "T")
    for w in (d.page.anomaly_card, d.page.go_btn, d.page.plugin_btn, d.page.layer_combo,
              d.page.hatch_only_box):
        assert not w.isVisible(), w
    assert d.page.title_label.text() == "Steps of tas" and d.page._calc_rows == []
    d.page._put("time_mean", "all")
    d.page._put("unit_to", "degC")
    assert ref_spec.processing == {}, "the layer's own copy, not touched"
    d._accept()
    assert d.steps() == {"time_mean": "all", "unit_to": "degC"}
    d2 = RD.ReferenceStepsDialog(store, ref_spec, "T")
    d2._clear()
    assert d2.steps() == {}

    # -- from the page: kept with the layer -----------------------------------------------------
    def fake_exec(self):
        self.page._put("time_mean", "all")
        self._accept()
        return 1


    RD.ReferenceStepsDialog.exec = fake_exec
    page._edit_ref_steps()
    assert layer.processing.get("ref_processing") == {"time_mean": "all"}, layer.processing
    assert "averages" in page.ref_steps_note.text()
    assert "time mean" in page.ref_note.text()

    # -- the navy buttons: the same color when disabled -------------------------------------------
    from esdtools.ui import theme as T  # noqa: E402
    qss = T.build_qss()
    dis = qss.split("QPushButton#Dark:disabled {", 1)[1].split("}", 1)[0]
    # (a greyed background of its own too, so disabled is plain to see.)
    assert "DARK_BUTTON_DISABLED" in T._DEFAULT_TOKENS or "background" in dis, dis


def check_field_to_subtract_from_a_section():
    """Anomaly › Field on a section of a 5-D variable (POP's MOC: time,
    transport_reg, moc_comp, moc_z, lat_aux_grid): listed, read along the
    section's axes with the layer's picks, and subtracted."""
    import numpy as np
    import test_slicing as TS  # noqa: E402
    import test_pop_moc as PM  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import reference as R  # noqa: E402
    from esdtools.render import layer_data as LD  # noqa: E402

    ds = PM._pop_moc()
    ds["MOC"].values[1] += 2.0                 # (the second month 2 Sv more)
    store = TS._Store(ds)
    layer = dm.LayerSpec(name="M", path="f.nc", variable="MOC", view="section",
                         axes={"x": "lat_aux_grid", "y": "moc_z"}, time_index=1,
                         picks={"transport_reg": {"how": "one", "index": 1},
                                "moc_comp": {"how": "one", "index": 0}})
    var = store.info.variables["MOC"]
    assert R.fits_section(layer, var, var)
    page = pp.PreprocessPage(store)
    page.set_layers([layer], 0)
    page._put("anomaly", "field")
    names = [page.ref_var.itemData(i) for i in range(page.ref_var.count())]
    assert "MOC" in names, names
    page._put("ref_match", "first")
    spec, how = R.section_reference_spec(layer, var, store.info, store.info, var,
                                         layer.processing)
    assert spec.time_index == 0 and spec.picks["transport_reg"]["index"] == 1
    m, _how, _units = LD.section_reference(layer, store, var, (6, 9))
    assert m.shape == (6, 9)
    got, problems = LD.prepare_layers([layer], store)[:2]
    z = np.asarray(got[0].z, float)
    assert z.shape == (6, 9) and np.allclose(z, 2.0), (problems, z)
    assert "Can't" not in page.ref_note.text(), page.ref_note.text()


def check_navy_mask_averages():
    """one navy for the navy buttons; Mask: Keep where the mask = threshold; Averages: no Every step, weights greyed with None, a seasonal climatology over from … to, the new names, step lists that are wide enough and can be typed in (Averages and Anomaly); the field to subtract: its step and its own steps kept in agreement, and what it is shown."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess as P  # noqa: E402
    from esdtools.core import reference as R  # noqa: E402
    from esdtools.core import slicing  # noqa: E402
    from esdtools.ui import theme as T  # noqa: E402
    from esdtools.ui.widgets import StepCombo  # noqa: E402

    # -- (1) the navy buttons: one flat color, white text ---------------------------------
    qss = T.build_qss()
    dark = qss.split("QPushButton#Dark {", 1)[1].split("}", 1)[0]
    assert "qlineargradient" not in dark and T.DARK_BUTTON in dark and T.DARK_BUTTON_TEXT in dark
    assert T.DARK_BUTTON.lower() == "#142543" and T.DARK_BUTTON_TEXT.upper() == "#FFFFFF"
    label = qss.split("QPushButton#Dark QLabel {", 1)[1].split("}", 1)[0]
    assert T.DARK_BUTTON_TEXT in label, "Qt's text and the labels' text the same white"
    assert T.tokens_for(dict(T._LIGHT_SPEC))["DARK_BUTTON"].lower() == "#142543"

    # -- (2) Keep where the mask = threshold, third ----------------------------------------
    assert list(P.MASK_RULES)[2] == "eq" and P.MASK_RULES["eq"] == "Keep where the mask = threshold"
    keep = P.keep_from_mask(np.array([0.0, 1.0, np.float32(1.0000001), 2.0, np.nan]),
                            {"mask_rule": "eq", "mask_threshold": 1})
    assert keep.tolist() == [False, True, True, False, False]
    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    page = pp.PreprocessPage(store)
    page.set_layers([layer], 0)
    assert page.mask_rule.itemData(2) == "eq"

    # -- (3) Averages ------------------------------------------------------------------------
    assert "all" not in pc.TIME_MEAN_CHOICES
    assert pc.TIME_MEAN_CHOICES["months"] == "Seasonal climatology"
    assert pc.TIME_MEAN_CHOICES["monthly"] == "Monthly climatology"
    assert not page.tweights_seg.isEnabled(), "greyed with None"
    page._on_tmean("range")
    assert page.tweights_seg.isEnabled() and page.tmean_range.isVisible()
    page._on_tmean("months")
    assert page.tmean_range.isVisible() and page.tmean_months.isVisible()
    assert page.tmean_from.text() == "Years from"
    # (each a StepPicker, its list a StepCombo with a Step box beside it.)
    assert isinstance(page.tmean_start.combo, StepCombo) and isinstance(page.anom_stop.combo, StepCombo)
    # A seasonal climatology over a range: DJF in steps 13-36 only.
    var = store.info.variables["tas"]
    p = P.settings({"time_mean": "months", "time_mean_months": [12, 1, 2],
                    "time_mean_start": 12, "time_mean_stop": -1})
    idx, words = slicing.time_steps(layer, var, store.info, p)
    assert idx == [12, 13, 23, 24, 25, 35], idx
    assert "DJF" in words
    p = P.settings({"time_mean": "months", "time_mean_months": [12, 1, 2]})
    assert slicing.time_steps(layer, var, store.info, p)[0] == [0, 1, 11, 12, 13, 23, 24, 25, 35]
    # An old "Every step" shows as A range; picking a step makes it one.
    layer.processing = {"time_mean": "all"}
    page.set_layers([layer], 0)
    assert page.tmean_seg.value() == "range"
    page.tmean_stop.setCurrentIndex(10)
    assert layer.processing.get("time_mean") == "range" and layer.processing["time_mean_stop"] == 10

    # -- (3vi, vii) step lists: typed in, wide enough -----------------------------------------
    box = StepCombo()
    box.addItems([f"Step {i + 1} – {2000 + i // 12}-{i % 12 + 1:02d}-15" for i in range(1200)])
    assert box.index_for("1000") == 999 and box.index_for(" step 3 ") == 2
    assert box.index_for("99999") == 1199, "past the end: the last"
    assert box.index_for("2050-02") == 601 and box.index_for("nonsense") == -1
    box.setCurrentIndex(5)
    assert box.jump("nonsense") == -1 and box.currentIndex() == 5
    assert box.jump("1000") == 999 and box.currentIndex() == 999
    box.fit_to_items()
    assert box.minimumWidth() >= StepCombo.MIN_W

    # -- (5) the field to subtract -------------------------------------------------------------
    layer.processing = {"anomaly": "field"}
    page.set_layers([layer], 0)
    assert "Dimensions" in page.ref_info.text.text() and "time 36" in page.ref_info.text.text()
    # By month: a long series becomes its monthly climatology, in its own steps.
    page.ref_match.setCurrentIndex(page.ref_match.findData("month"))
    own = R.own_steps(layer.processing)
    assert own.get("time_mean") == "monthly" and own["time_mean_months"] == list(range(1, 13))
    text = page.ref_info.text.text()
    assert "monthly climatology" in text and "March" in text, text
    # The nearest date: no time mean of its own.
    page.ref_match.setCurrentIndex(page.ref_match.findData("date"))
    assert "time_mean" not in R.own_steps(layer.processing)
    # A time mean set in its own steps: one field for every step.
    assert R.match_for_steps({"time_mean": "range"}, "auto") == "first"
    assert R.match_for_steps({"time_mean": "monthly"}, "date") == "month"
    assert R.match_for_steps({}, "date") == "date"
    from esdtools.app import reference_steps_dialog as RD  # noqa: E402


    def fake_exec(self):
        self.page._put("time_mean", "range")
        self.page._put("unit_to", "degC")
        self._accept()
        return 1


    RD.ReferenceStepsDialog.exec = fake_exec
    page._edit_ref_steps()
    assert layer.processing["ref_match"] == "first"
    assert page.ref_match.currentData() == "first"
    text = page.ref_info.text.text()
    assert "its time mean" in text and ("°C" in text or "degC" in text), text


def check_greyed_navy_buttons():
    """disabled navy buttons greyed (their labels by their own :disabled, never an ancestor's); card buttons at the choices' size; a colormap that isn't color-blind safe gets a shaded box of safer ones, each previewed on the figure and kept only with Apply."""

    sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)  # noqa: E702

    # -- (1, 2) the navy buttons ------------------------------------------------------------
    qss = theme.build_qss()
    dis = qss.split("QPushButton#Dark:disabled {", 1)[1].split("}", 1)[0]
    assert theme.DARK_BUTTON_DISABLED in dis and theme.DARK_BUTTON_DISABLED != theme.DARK_BUTTON
    # Qt ignores a pseudo-state on an ancestor ("QPushButton:disabled QLabel" applies
    # always): such a rule left Go to Plot's labels always greyed.
    assert not re.search(r"QPushButton[#\w]*:\w+\s+QLabel", qss), "no ancestor pseudo-states"
    assert "QPushButton#Dark QLabel:disabled" in qss
    for name in theme.THEMES:
        tokens = theme.tokens_for(theme.THEMES[name][2]) if isinstance(theme.THEMES[name], tuple) \
            else None
        if tokens:
            assert tokens["DARK_BUTTON_DISABLED"] != tokens["DARK_BUTTON"], name

    # -- (4) one size for card buttons and choices ------------------------------------------------
    from esdtools.app import window  # noqa: E402
    window.apply_button_look()
    qss = theme.build_qss()
    size = lambda sel: re.search(r"font-size:\s*(\d+)px", qss.split(sel + " {", 1)[1].split("}")[0]).group(1)  # noqa: E731,E501
    assert size("QPushButton#Ghost") == size("QPushButton#Segment") == size("QPushButton#Danger")

    # -- (3) the suggestions: previewed, applied or put back ---------------------------------------
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402

    from esdtools.ui import background  # noqa: E402
    # (the safe colormaps found at once: the stand-in Qt has no event loop to
    # hand a thread's result back)
    background.run = lambda fn, done, name="": done(fn(), None)
    layer = dm.LayerSpec(name="L", variable="t", plot_type="filled")
    p = lp.LayerPanel(layer, "label", data=None)
    redraws = []
    p.changed.connect(lambda: redraws.append(layer.settings.get("cmap")))
    p._set("cmap", "RdYlGn")
    assert p.cvd_try.isVisible() and p._cvd_alts and not p.cvd_preview_row.isVisible()
    assert "RdYlGn" in p.cvd_try_title.text() and "preview" in p.cvd_try_title.text()
    assert "CvdSuggest" in p.cvd_try.styleSheet() and "background" in p.cvd_try.styleSheet()
    alts = list(p._cvd_alts)
    p._preview_cvd_alternative(1)
    assert layer.settings["cmap"] == alts[1] and redraws[-1] == alts[1], "drawn on the figure"
    assert p.cvd_try.isVisible() and p.cvd_preview_row.isVisible(), "still offered while previewing"
    assert p._cvd_alts == alts and p.cvd_buttons[1].isChecked()
    assert "Apply" in p.cvd_preview_note.text()
    p._preview_cvd_alternative(0)                       # another one: still from RdYlGn
    assert layer.settings["cmap"] == alts[0] and p._cvd_preview_from == "RdYlGn"
    p.end_cvd_preview(False)                            # Back
    assert layer.settings["cmap"] == "RdYlGn" and p._cvd_preview_from is None
    assert p.cvd_try.isVisible() and not p.cvd_preview_row.isVisible()
    p._preview_cvd_alternative(2 if len(alts) > 2 else 0)
    p.end_cvd_preview(True)                             # Apply
    kept = layer.settings["cmap"]
    assert kept in alts and p._cvd_preview_from is None and not p.cvd_try.isVisible()
    # Another colormap chosen while previewing: that one stays, the preview ends.
    p._set("cmap", "RdYlGn")
    p._preview_cvd_alternative(0)
    p._set("cmap", "jet")
    assert p._cvd_preview_from is None and layer.settings["cmap"] == "jet"


    class _Hide:
        def spontaneous(self):
            return False


    p._preview_cvd_alternative(0)
    p.hideEvent(_Hide())                               # leaving without Apply: put back
    assert layer.settings["cmap"] == "jet"


def check_mask_from_any_file():
    """a mask from any file open in Plot Studio (another layer's file); the Anomaly card in rows (in time, in space, from a file); the seasonal anomaly (each step minus its season's mean over the base period)."""

    import test_slicing as TS  # noqa: E402
    import fake_xr  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess as P  # noqa: E402
    from esdtools.core import slicing  # noqa: E402


    class Store:
        """Two files: the data (f.nc) and a land-sea mask (land.nc), open."""

        def __init__(self):
            self.infos = {"f.nc": TS._Store(TS._years3()).info}
            lat, lon = np.array([-45.0, 45.0]), np.array([0.0, 90.0, 180.0])
            ds = fake_xr.Dataset({
                "lat": fake_xr.DataArray(lat, ("lat",), {"units": "degrees_north"}),
                "lon": fake_xr.DataArray(lon, ("lon",), {"units": "degrees_east"}),
                "sftlf": fake_xr.DataArray(np.array([[0.0, 1, 1], [1, 0, 0]]), ("lat", "lon"),
                                           {"units": "1"})})
            info = dm.DatasetInfo("land.nc", ds, "netcdf")
            for name in ds.variables:
                info.variables[name] = dm.describe_variable(ds, name)
            self.infos["land.nc"] = info

        def open(self, path):
            return self.infos[os.path.basename(path)]

        get = open

        def paths(self):
            return list(self.infos)


    # -- (1) a mask from another open file ------------------------------------------------------
    store = Store()
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    other = dm.LayerSpec(name="Land", path="land.nc", variable="sftlf")
    page = pp.PreprocessPage(store)
    page.set_layers([layer, other], 0)
    assert page.mask_files() == ["f.nc", "land.nc"]
    # (the File row lists the open files; the Variable row that file's variables.)
    files = [page.mask_file.itemData(i) for i in range(page.mask_file.count())]
    assert files == ["", "land.nc"], files
    page.mask_file.setCurrentIndex(1)                    # land.nc: its variables listed
    assert os.path.basename(layer.processing.get("mask_file", "")) == "land.nc"
    items = [(page.mask_var.itemText(i), page.mask_var.itemData(i))
             for i in range(page.mask_var.count())]
    hit = next(i for i, (_t, d) in enumerate(items)
               if os.path.basename(d[0]) == "land.nc" and d[1] == "sftlf")
    assert "land.nc" not in items[hit][0], "no file name in the list"
    assert not any(d[1] == "tas" for _t, d in items), "only that file's variables"
    page.mask_var.setCurrentIndex(hit)
    assert os.path.basename(layer.processing.get("mask_file")) == "land.nc"
    assert layer.processing["mask_var"] == "sftlf"
    assert os.path.basename(page.mask_file.text()) == "land.nc"
    page.set_layers([layer, other], 0)                    # shown again: still chosen
    assert page.mask_var.currentData()[1] == "sftlf"
    assert os.path.basename(page.mask_file.text()) == "land.nc"

    # -- (2) the Anomaly card in rows -------------------------------------------------------------------
    seg = page.anomaly_seg
    assert [list(s._buttons) for s in seg.rows] == [["none"], ["time", "seasonal", "monthly"],
                                                     ["zonal", "meridional", "global"], ["field"]]
    assert pc.ANOMALY_CHOICES["monthly"] == "Monthly climatology"
    assert pc.ANOMALY_CHOICES["seasonal"] == "Seasonal climatology"
    assert pc.ANOMALY_CHOICES["field"] == "Field"
    seg._picked(seg.rows[1], "seasonal")
    seg.set_value("seasonal")
    assert seg.value() == "seasonal" and not seg._buttons["none"].isChecked()
    seg.set_value("zonal")
    assert seg.value() == "zonal" and not seg._buttons["seasonal"].isChecked()
    page._put("anomaly", "seasonal")
    assert page.anom_box.isVisible() and "season" in pc.ANOMALY_NOTES["seasonal"]

    # -- (3) the seasonal anomaly ------------------------------------------------------------------------
    var = store.infos["f.nc"].variables["tas"]
    p = P.settings({"anomaly": "seasonal"})
    idx, words = slicing.time_steps(layer, var, store.infos["f.nc"], dict(p, time_mean="month_anomaly"))
    # Step 15 is March 2001: MAM in every year.
    assert idx == [2, 3, 4, 14, 15, 16, 26, 27, 28] and words.startswith("MAM"), (idx, words)
    assert slicing.anomaly_group(1, p) == "DJF" and slicing.anomaly_group(1, {}) == 1


    def run():
        from esdtools.render import map_render as mr
        layer.processing = {"anomaly": "seasonal"}
        (d,), problems = mr.prepare_layers([layer], store)
        assert not problems, problems
        # value = 10 * year + month + lat: March 2001 is 10 + 3; the MAM mean 10 + 4.
        assert np.allclose(d.z, 13 - 14), d.z
        layer.processing = {"anomaly": "monthly"}
        (d,), _p = mr.prepare_layers([layer], store)
        assert np.allclose(d.z, 0.0), d.z                 # March 2001 minus the March mean


    sys.modules["xarray"] = fake_xr
    try:
        run()
    finally:
        sys.modules.pop("xarray", None)


def check_long_dropdowns():
    """Pre-process's long dropdowns take their row's width, not their longest entry's (and the long ones have rows of their own); two filled / gridded layers: a note, and only the first one's colorbar unless asked; the Studio buttons' new names, each as wide as its words."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402

    # -- (1) no page wider than the window ------------------------------------------------
    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    page = pp.PreprocessPage(store)
    page.set_layers([layer], 0)
    for box in (page.mask_var, page.mask_file, page.ref_var, page.ref_match, page.src_combo,
                page.dst_combo, page.mask_time, page.layer_combo):
        assert box.property("fitText") is False, box
    assert len(page.scale.placeholderText()) <= 14

    # -- (2) two filled layers --------------------------------------------------------------
    a = dm.LayerSpec(name="Layer 1", path="f.nc", variable="tas", plot_type="filled")
    b = dm.LayerSpec(name="Layer 2", path="f.nc", variable="tas", plot_type="gridded")
    c = dm.LayerSpec(name="Layer 3", path="f.nc", variable="tas", plot_type="contour")
    assert dm.default_colorbars([a, b, c]) == ["Layer 2"]
    assert "colorbar" not in a.settings and b.settings["colorbar"] is False
    assert "Layer 1, Layer 2" in dm.clash_note([a, b, c]) and dm.clash_note([a, c]) == ""
    # Layer 1 taken away: Layer 2's automatic choice follows (it is the first now).
    dm.default_colorbars([b, c])
    assert "colorbar" not in b.settings and "cbar_auto" not in b.settings
    dm.default_colorbars([a, b])
    # Turned on by hand: kept.
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    panel = lp.LayerPanel(b, "label")
    panel._set("colorbar", True)
    assert "cbar_auto" not in b.settings
    assert dm.default_colorbars([a, b]) == [] and b.settings["colorbar"] is True
    panel.set_clash_note(dm.clash_note([a, b]))
    notes = panel.notices.notes()
    assert not panel.notices.isHidden() and "cover each other" in notes[0].text
    assert notes[0].short == "overlapping fills" and "1 note" == panel.notices.count.text()
    assert [f[0] for f in notes[0].fixes] == ["Opacity 0.6", "Drawing order"]
    notes[0].fixes[0][1]()                              # Opacity 0.6: done, its button goes
    assert panel.layer.settings["alpha"] == 0.6
    assert [f[0] for f in panel.notices.notes()[0].fixes] == ["Drawing order"]
    panel.notices.set_open(True)
    assert not panel.notices.body.isHidden() and panel.notices.is_open()
    panel.notices.set_open(False)
    assert panel.notices.body.isHidden()
    panel.set_clash_note("")
    assert panel.notices.isHidden() and panel.notices.notes() == []

    # -- (3, 4) the Studio buttons ----------------------------------------------------------
    assert panel.studio_btn.text() == "Open colormap studio" and panel.load_btn.text() == "Load colormap"
    from esdtools.tools.map_workspace import map_panel as MP  # noqa: E402
    src = open(MP.__file__, encoding="utf-8").read()
    assert 'C.dark_button("Open projection studio"' in src and "share_row([studio, load]" in src
    from esdtools.ui import controls as C  # noqa: E402
    x, y = C.dark_button("Open projection studio"), C.dark_button("Load projection")
    wx, wy = C.share_row([x, y], 15, 10)
    assert wx >= wy > 0          # (the stand-in Qt measures every text alike)
    assert theme.DARK_BUTTON in x.styleSheet() and "qlineargradient" not in x.styleSheet()


def check_averages_rows():
    """Averages in rows as Anomaly (None; In time with its from … to, months and Weights; In space: the zonal mean); Seasonal before Monthly climatology in both; the mask rule's words in full; the mask's File a list of the open files and Variable that file's variables only."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402

    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    page = pp.PreprocessPage(store)
    page.set_layers([layer], 0)

    # -- Averages in rows ------------------------------------------------------------------
    seg = page.tmean_seg
    assert isinstance(seg, pp.RowsChoice)
    assert [list(s._buttons) for s in seg.rows] == [["none"], ["range", "months", "monthly",
                                                               "yearly"]]
    assert [l.text() for l in seg.labels.values()] == ["In time", "Weights", "Part seasons",
                                                       "In space", "Rank", "Trend"]   # (53: Trend map…; 61: Rank)
    assert page.tweights_label is seg.labels[[k for k, l in seg.labels.items()
                                              if l.text() == "Weights"][0]]
    assert not page.tweights_seg.isEnabled()
    seg.set_value("months")
    page._on_tmean("months")
    assert seg.value() == "months" and page.tweights_seg.isEnabled()
    seg.set_value("none")
    assert seg.value() == "none"
    order = list(pc.TIME_MEAN_CHOICES)
    assert order.index("months") < order.index("monthly"), "Seasonal before Monthly"
    anomaly_time = [list(s._buttons) for s in page.anomaly_seg.rows][1]
    assert anomaly_time == ["time", "seasonal", "monthly"]

    # -- the mask ------------------------------------------------------------------------------
    assert page.mask_rule.property("fitText") is not False, "fits its words, not elided"
    assert isinstance(page.mask_file, pp.FileCombo) and page.mask_file.itemData(0) == ""
    texts = [page.mask_var.itemText(i) for i in range(page.mask_var.count())]
    assert all("·" not in t for t in texts), texts

    # -- Rank among the years: shown with no time mean, or Year by year ----------
    for mode, shown in (("none", True), ("months", False), ("yearly", True)):
        layer.processing = {"time_mean": mode, "time_mean_months": [6, 7, 8]}
        page.set_layers([layer], 0)
        assert page.rank_row.isVisible() is not False if shown else \
            page.rank_row.isVisible() is False, mode
    layer.processing = {"rank": True}
    page.set_layers([layer], 0)
    assert page.rank_on.isChecked()
    assert page.rank_colors.isChecked() and page.rank_colors.isEnabled(), "record colours: on"
    assert not page.rank_records.isChecked()
    page.rank_records.setChecked(True)
    assert layer.processing.get("rank_records") is True
    page.rank_colors.setChecked(False)
    assert layer.processing.get("rank_colors") is False
    layer.processing = {}
    page.set_layers([layer], 0)
    assert not page.rank_colors.isEnabled() and not page.rank_records.isEnabled(), "rank off"
    page.rank_on.setChecked(True)
    assert page.rank_colors.isEnabled(), "turned on here: the colours follow at once"


def check_mask_lists_time_mean():
    """the mask's File and Variable lists not the card's width; "Time mean" for the range; a thin ring round chosen buttons (window and Studio styles, every theme); every drop-down arrow the same size; "Add a preset line" with no arrow."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402

    page = pp.PreprocessPage(TS._Store(TS._years3()))
    page.set_layers([dm.LayerSpec(name="T", path="f.nc", variable="tas")], 0)
    src = open(pp.__file__, encoding="utf-8").read()
    assert "self.mask_var.setMaximumWidth(MASK_COMBO_MAX_W)" in src
    assert "grid.addWidget(self.mask_var, 1, 1, 1, 2)" in src and pc.MASK_COMBO_MAX_W <= 460
    assert pc.TIME_MEAN_CHOICES["range"] == "Time mean"

    qss = theme.build_qss()
    for sel in ("QPushButton#Segment:checked", "QPushButton#Ghost:checked"):
        rule = qss.split(sel + " {", 1)[1].split("}", 1)[0]
        assert theme.ACCENT_RING in rule and theme.ACCENT_RING != theme.ACCENT, rule
    for key, (_n, _d, spec) in theme.THEMES.items():
        tokens = theme.tokens_for(spec)
        assert tokens["ACCENT_RING"] not in (tokens["ACCENT"], tokens["CARD_BG"]), key
    from esdtools.ui import studio_theme as ST  # noqa: E402
    assert ST.ACCENT_RING in ST.SEGMENT_ACTIVE and ST.ACCENT_RING in ST.ghost_qss(checked=True)

    sizes = set(re.findall(r"QComboBox::down-arrow \{[^}]*width: (\d+)px", qss))
    sizes |= {str(ST.ARROW_PX)} if f"width: {ST.ARROW_PX}px" in ST.COMBO else {"?"}
    assert sizes == {"16"}, sizes
    svg = open(os.path.join(ROOT, "src", "esdtools", "ui", "assets", "chevron-down.svg")).read()
    assert 'd="M3 4.5 6 7.5 9 4.5"' in svg, "the icons' chevron, at 12"
    from esdtools.ui.maps import marked_lines as ML  # noqa: E402
    btn = ML.presets_button(lambda axis, value: None)
    # (the words are a label inside the button.)
    assert btn.text_label.text() == "Add a preset line" and "menu-indicator" in btn.styleSheet()


def check_climatology_weights():
    """Weights (length of each step, or equal) for the monthly and the seasonal climatology too, as for the time mean's anomaly: in the page, in the numbers, and in the exported script."""

    import test_slicing as TS  # noqa: E402
    import fake_xr  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402

    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=13)  # Feb 2001
    page = pp.PreprocessPage(store)
    page.set_layers([layer], 0)
    for kind in ("time", "monthly", "seasonal"):
        page._put("anomaly", kind)
        assert page.anom_weights_row.isVisible(), kind
    page._put("anomaly", "seasonal")
    assert "weighed by its length" in page.anom_note.text(), page.anom_note.text()
    page._put("anom_weights", "equal")
    assert "weighing the same" in page.anom_note.text(), page.anom_note.text()
    page._put("anomaly", "global")
    assert not page.anom_weights_row.isVisible()

    # value = 10 * year + month (+ lat); DJF: the Decembers, Januaries and Februaries of
    # 2000-2002 (the base period: every step). Days: Feb 2000 has 29.
    steps = [(y, m) for y in range(3) for m in (12, 1, 2)]
    days = np.array([31 if m != 2 else (29 if y == 0 else 28) for y, m in steps], float)
    vals = np.array([10 * y + m for y, m in steps], float)
    by_length = (days * vals).sum() / days.sum()
    equal = vals.mean()
    assert abs(by_length - equal) > 1e-3


    def run():
        from esdtools.render import map_render as mr
        for how, clim in (("length", by_length), ("equal", equal)):
            layer.processing = {"anomaly": "seasonal", "anom_weights": how}
            (d,), problems = mr.prepare_layers([layer], store)
            assert not problems, problems
            assert np.allclose(d.z, (10 + 2) - clim, atol=1e-4), (how, d.z, (10 + 2) - clim)
        # The monthly climatology: Februaries of 29, 28, 28 days.
        feb = np.array([29, 28, 28], float)
        layer.processing = {"anomaly": "monthly"}
        (d,), _p = mr.prepare_layers([layer], store)
        want = 12 - (feb * np.array([2, 12, 22])).sum() / feb.sum()
        assert np.allclose(d.z, want, atol=1e-4), (d.z, want)
        # The script: weighed the same way.
        from esdtools.core.steps import anomaly as A
        from esdtools.core import preprocess as P

        class C:                                   # the bits of CodeContext _lines reads
            spec, sel_nt, vector, scale = layer, {}, False, 1.0
            needs = set()

            @staticmethod
            def affine(t, scale, offset):
                return t
        C.store = store
        var = store.info.variables["tas"]
        C.var = var
        # (in xarray's words since: the days in each month, leap Februaries too)
        for kind in ("seasonal", "time"):
            p = P.settings({"anomaly": kind})
            pick = A._pick(var, store.info, list(range(36)) if kind == "time" else [0, 1, 11], p)
            assert pick.mean("mean") == "mean.weighted(mean['time'].dt.days_in_month)" \
                ".mean('time')", pick.mean("mean")
        p = P.settings({"anomaly": "seasonal", "anom_weights": "equal"})
        assert A._pick(var, store.info, [11, 12, 13], p).mean("mean") == "mean.mean('time')"


    sys.modules["xarray"] = fake_xr
    try:
        run()
    finally:
        sys.modules.pop("xarray", None)


def check_significance():
    """significance of an anomaly in time (Pre-process > Anomaly > Significance; dots on the Plot page's Significance card), and a caption for the figure (Export ▾ › A caption for the figure…)."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess as P  # noqa: E402

    # -- Pre-process: the Significance row -----------------------------------------------------
    assert P.settings({})["sig_level"] == "off" and P.settings({})["sig_fdr"] is False
    page = pp.PreprocessPage(TS._Store(TS._years3()))
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    page.set_layers([layer], 0)
    page._put("anomaly", "zonal")
    assert not page.sig_row.isVisible()
    for kind in ("time", "monthly", "seasonal"):
        page._put("anomaly", kind)
        assert page.sig_row.isVisible(), kind
    assert "Off." in page.sig_note.text() and not page.sig_fdr.isEnabled()
    page._put("sig_level", "95")
    assert layer.processing["sig_level"] == "95" and page.sig_fdr.isEnabled()
    assert "one step" in page.sig_note.text(), page.sig_note.text()
    page._put("time_mean", "range")
    assert "Welch" in page.sig_note.text(), page.sig_note.text()

    # -- Plot: the Significance card -----------------------------------------------------------
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.core import significance as SIG  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402

    lon, lat = np.array([0.0, 90.0, 180.0]), np.array([-30.0, 30.0])
    spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", plot_type="filled")
    plain = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=np.ones((2, 3)),
                         settings=mr.settings_for("filled", spec.settings))
    panel = lp.LayerPanel(spec, "T", data=plain)
    assert panel.sig_none.isVisible() and not panel.sig_controls.isVisible()
    pv = np.array([[0.01, 0.2, 0.04], [0.5, 0.001, np.nan]])
    tested = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=np.ones((2, 3)),
                          settings=mr.settings_for("filled", spec.settings), pvalue=pv,
                          sig=SIG.Result(pv, 0.05, 0.05, "Welch's t-test, 10 years; 95% confidence"))
    panel.refresh_data(tested, "T")
    assert panel.sig_controls.isVisible() and not panel.sig_none.isVisible()
    assert panel.significance_summary().startswith("60% of the points are significant"), \
        panel.significance_summary()
    panel._set("sig_mark", "not")
    assert spec.settings["sig_mark"] == "not"

    # -- The caption ----------------------------------------------------------------------------
    from esdtools.tools.plotter import plot_page  # noqa: E402
    assert "show_caption" in dir(plot_page.PlotPage)
    src = common.page_source("plot", "tools/plotter")   # (the page and its parts)
    assert "A caption for the figure…" in src
    pg = plot_page.PlotPage()
    pg.show_caption()                                     # nothing yet: said so
    assert "nothing on the map" in pg._caption_edit.toPlainText()
    pg._store = TS._Store(TS._years3())
    pg._layers = [spec]
    pg._data = [tested]
    text = pg.caption_text()
    assert text.startswith("Colors show ") and "Made with ESD tools" in text, text
    assert "Dots mark where the anomaly is statistically significant at 95%" in text, text


def check_region_greyed_year_by_year():
    """Mask › Or by a region greyed while its switch is off; Averages › Year by year (each year's chosen months: the Januaries, or each winter's DJF mean), with Part seasons and the anomaly's own months."""

    import test_slicing as TS  # noqa: E402
    import fake_xr  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402

    assert "QLabel:disabled" in theme.build_qss()
    sys.modules["xarray"] = fake_xr
    try:
        page = pp.PreprocessPage(TS._Store(TS._years3()))
        layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=13)
        page.set_layers([layer], 0)
        # -- (1) the region's choices greyed while it is off ------------------------------------
        widgets = [page.region_keep, *page.region_boxes.values(), *page.region_labels]
        assert not any(w.isEnabled() for w in widgets)
        page.region_on.setChecked(True)
        page.region_on.toggled.emit(True)
        assert all(w.isEnabled() for w in widgets) and layer.processing["region_on"] is True
        page.region_on.setChecked(False)
        page.region_on.toggled.emit(False)
        assert not any(w.isEnabled() for w in widgets)
        # -- (2) Year by year ---------------------------------------------------------------------
        page._on_tmean("yearly")
        assert layer.processing["time_mean"] == "yearly"
        assert page.tmean_months.isVisible() and page.season_ends.isVisible()
        assert page.tmean_from.text() == "Years from"
        assert "steps through the years" in page.tmean_note.text()
        page._put("season_ends", "keep")
        assert layer.processing["season_ends"] == "keep"
        page._put("anomaly", "monthly")
        assert not page.anom_months_row.isVisible(), "Year by year: the same months"
        page._on_tmean("months")
        assert page.anom_months_row.isVisible() and not page.season_ends.isVisible()
        # Nothing complete: said in red.
        page._on_tmean("yearly")
        page._put("season_ends", "drop")
        page._put("time_mean_months", [12, 1, 2])
        page._put("time_mean_start", 13)
        page._put("time_mean_stop", 22)
        page._check_tmean_steps(layer, page._var(), "yearly")
        assert page.tmean_warn.isVisible() and "No year has all" in page.tmean_warn.text()
    finally:
        sys.modules.pop("xarray", None)


def check_top_bar():
    """Pre-process's top bar on one line (Hatching only, Copy pre-processing, Analyze, Go to Plot, as wide as their text); the layer dropdown with Reset beside it in the grey box (no "Layer" label); "Copy pre-processing" without an ellipsis on both pages; How to cite: the BibTeX box as tall as its text, and the copy buttons saying "Copied"."""


    pp_src = common.page_source("preprocess")   # (the page and its parts)
    for w in ("self.hatch_only_box", "self.copy_steps_btn", "self.plugin_btn", "self.go_btn"):
        assert f"hl.addWidget({w})" in pp_src, w
    order = [pp_src.index(f"hl.addWidget({w})") for w in
             ("self.hatch_only_box", "self.copy_steps_btn", "self.plugin_btn", "self.go_btn")]
    assert order == sorted(order), "Hatching only, Copy, Analyze, Go to Plot"
    assert "QSizePolicy.Fixed, QSizePolicy.Fixed)   # as wide as their text" in pp_src
    assert "self.info.layout().addWidget(self.reset_top_btn" in pp_src
    for name in ("preprocess", "load"):
        src = common.page_source(name)
        assert 'GhostButton("Copy pre-processing", "sliders")' in src, name

    from esdtools.ui import pages  # noqa: E402
    fired = []
    pages.QTimer.singleShot = staticmethod(lambda ms, fn: fired.append((ms, fn)))
    btn = pages.copy_button(lambda: "text", "Copy APA")
    btn.clicked[bool].emit(False)
    assert btn.text().endswith("Copied"), btn.text()
    ms, back = fired[-1]
    assert ms == pages.COPIED_MS
    back()
    assert btn.text() == "Copy APA", "back to its name"
    from PySide6.QtGui import QFont  # noqa: E402
    box = pages.FitTextBox("@software{x,\n  title = {Plot Studio},\n  year = 2026\n}", QFont())
    assert box.needed_height() >= 4 * 12, box.needed_height()


def check_reset_and_ranges():
    """Pre-process's Reset all pre-processing; Mask by value as a range kept or hidden (ends in order); In radians switched off puts the file's coordinates back (for every layer of the file); the Copy pre-processing dialog's Cancel in red."""

    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess as P  # noqa: E402

    # -- (3) the value range: kept, or hidden ---------------------------------------------
    z = np.array([-30.0, -1.0, 0.0, 0.5, 1.0, 30.0])
    keep = P.value_keep(z, {"mask_below": -1.0, "mask_above": 1.0})
    assert keep.tolist() == [False, True, True, True, True, False], "keep only -1 to 1"
    hide = P.value_keep(z, {"mask_below": -1.0, "mask_above": 1.0, "mask_between": True})
    assert hide.tolist() == [True, False, False, False, False, True], "hide -1 to 1"
    assert P.value_keep(z, {"mask_below": 1.0, "mask_above": -1.0}).tolist() == keep.tolist(), \
        "typed the wrong way round: the same range, not everything hidden"
    assert P.value_keep(z, {"mask_below": 0.5, "mask_between": True}).tolist() == \
        [True, True, True, False, False, False], "hide 0.5 and above"
    assert P.range_text({"mask_below": -1.0, "mask_above": 1.0, "mask_between": True}) \
        == "hide -1 to 1"
    assert P.range_text({"mask_below": 0.0, "mask_above": 50.0}) == "keep only 0 to 50"
    assert P.range_text({"mask_below": 0.0}) == "hide below 0"
    # The exported scripts hide the same.
    from esdtools.core import steps  # noqa: E402
    step = steps.get("mask_values")


    class Ctx:
        vector = False
        targets = ["z"]

        @staticmethod
        def num(v):
            return repr(float(v))


    lines = step.code(Ctx, P.settings({"mask_below": -1.0, "mask_above": 1.0,
                                       "mask_between": True}))
    ns = {"np": np, "z": z.copy()}
    exec("\n".join(line[4:] for line in lines), ns)
    assert np.isnan(ns["z"]).tolist() == (~hide).tolist(), lines
    lines = step.code(Ctx, P.settings({"mask_below": 1.0, "mask_above": -1.0}))
    ns = {"np": np, "z": z.copy()}
    exec("\n".join(line[4:] for line in lines), ns)
    assert np.isnan(ns["z"]).tolist() == (~keep).tolist(), lines
    # Vectors: the range applies to the speed.
    u, v, *_ = P.apply_vector(np.array([[3.0, 0.5]]), np.array([[4.0, 0.0]]), np.array([0.0, 1.0]),
                              np.array([0.0]), "m/s",
                              {"mask_below": 0.0, "mask_above": 1.0, "mask_between": True})
    assert np.isnan(u[0, 1]) and u[0, 0] == 3.0
    # A data check's fix (keep a sensible range) turns a hidden range back to kept.
    from esdtools.core import data_check as dc  # noqa: E402
    f = dc.Finding("range", "x", fix={"mask_below": 0.0}, fix_label="", where="mask")
    assert not dc.fixed({"mask_below": 0.0, "mask_between": True}, f)
    assert dc.apply_fix({"mask_below": -5.0, "mask_between": True}, f)["mask_between"] is False


    @TS.with_xr
    def page_checks():
        from esdtools.app import preprocess_page as pp
        from esdtools.app import preprocess_common as pc  # noqa: E402, F401
        from esdtools.core.steps import coords
        store = TS._Store(TS._years3())
        a = dm.LayerSpec(name="A", path="f.nc", variable="tas")
        b = dm.LayerSpec(name="B", path="f.nc", variable="tas")
        page = pp.PreprocessPage(store)
        page.set_layers([a, b], 0)
        # (1) the top Reset says what it resets.
        assert page.reset_top_btn.text().strip().endswith("Reset all pre-processing")
        # (3) the Mask card: Keep only / Hide, values from .. to ..
        assert [page.mask_mode.itemText(i) for i in range(page.mask_mode.count())] == \
            ["Keep only", "Hide"]
        page.mask_below.setText("1")
        page.mask_above.setText("-1")
        page._on_cutoffs()
        assert (a.processing["mask_below"], a.processing["mask_above"]) == (-1.0, 1.0)
        assert page.mask_below.text() == "-1" and page.mask_above.text() == "1", "put in order"
        page.mask_mode.setCurrentIndex(1)
        page.mask_mode.currentIndexChanged.emit(1)
        assert a.processing["mask_between"] is True
        page._sync()
        assert page.mask_mode.currentIndex() == 1
        page.mask_mode.setCurrentIndex(0)
        page.mask_mode.currentIndexChanged.emit(0)
        assert "mask_between" not in a.processing, "Keep only: the default, left out"
        # (4) In radians: on, then off again puts the file's coordinates back.
        info = store.info
        lat_units = lambda: info.dataset.variables["lat"].attrs.get("units")  # noqa: E731
        page._put("coords_radians", True)
        assert a.processing["coords_radians"] is True and b.processing["coords_radians"] is True
        coords.match_file(a, info)
        assert lat_units() == "radian"
        page._put("coords_radians", False)
        assert a.processing.get("coords_radians") is False, "off said, not left out"
        assert b.processing.get("coords_radians") is False, "every layer of the file"
        page._put("scale", 2.0)                     # another step changed: still said off
        assert a.processing.get("coords_radians") is False
        assert coords.match_file(a, info) and lat_units() == "degrees_north"
        coords.match_file(b, info)
        assert lat_units() == "degrees_north", "the other layer doesn't turn it back on"
        # Reset all pre-processing after radians on: off again, for both.
        page._put("coords_radians", True)
        coords.match_file(a, info)
        page._reset()
        assert a.processing == {"coords_radians": False} and b.processing["coords_radians"] is False
        coords.match_file(a, info)
        assert lat_units() == "degrees_north"


    page_checks()

    # -- (5) the Copy pre-processing dialog's Cancel is red --------------------------------
    from esdtools.app import copy_steps_dialog as cd  # noqa: E402
    src = open(cd.__file__).read()
    assert "DangerButton(\"Cancel\"" in src or "danger_cancel" in src, "a red Cancel"


def check_coordinates():
    """Pre-process › Coordinates & dimensions lists every numeric dimension (POP's moc_z in cm, and lat_aux_grid), each with Flip."""

    import test_slicing as TS  # noqa: E402
    import test_pop_moc as PM  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402


    @TS.with_xr
    def dims_card():
        from esdtools.app import preprocess_page as pp
        from esdtools.app import preprocess_common as pc  # noqa: E402, F401
        store = TS._Store(PM._pop_moc())
        layer = dm.LayerSpec(name="M", path="f.nc", variable="MOC", view="section",
                             axes={"x": "lat_aux_grid", "y": "moc_z"})
        page = pp.PreprocessPage(store)
        page.set_layers([layer], 0)
        grid = page.dims_grid
        labels = [grid.itemAtPosition(r, 0).widget().text() for r in range(grid.rowCount())
                  if grid.itemAtPosition(r, 0) is not None]
        assert any(t.startswith("moc_z  (centimeters") for t in labels), labels
        assert any(t.startswith("lat_aux_grid") for t in labels), labels
        r = next(i for i, t in enumerate(labels) if t.startswith("moc_z"))
        box = grid.itemAtPosition(r, 1).widget()
        assert any("in m" in box.itemText(i) for i in range(box.count())), "cm as m or km"
        flip = page.dim_flip_switches["moc_z"]
        assert grid.itemAtPosition(r, 2) is not None
        flip.setChecked(True)
        flip.toggled.emit(True)
        assert layer.processing["dim_flip"] == ["moc_z"]
        flip.setChecked(False)
        flip.toggled.emit(False)
        assert "dim_flip" not in layer.processing


    dims_card()


def check_crop_and_density():
    """Pre-process's Crop per dimension (in the units shown), the Density sea water by default with a Fresh water switch, Reset all pre-processing at the foot too; Load Data's long dimension names cut short (not widening the page), and its two Go to Plot buttons equally wide."""

    import test_slicing as TS  # noqa: E402
    import test_pop_moc as PM  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess as P  # noqa: E402
    from esdtools.core import units as U  # noqa: E402

    assert P.settings({})["density"] == U.SEAWATER_DENSITY == 1025.0
    assert abs(U.conversion("Sv", "kg/s")[0] - 1.025e9) < 1.0, "sea water unless said"


    @TS.with_xr
    def preprocess_checks():
        from esdtools.app import preprocess_page as pp
        from esdtools.app import preprocess_common as pc  # noqa: E402, F401
        store = TS._Store(PM._pop_moc())
        layer = dm.LayerSpec(name="M", path="f.nc", variable="MOC", view="section",
                             axes={"x": "lat_aux_grid", "y": "moc_z"})
        page = pp.PreprocessPage(store)
        page.set_layers([layer], 0)
        # Crop moc_z in m (shown in m, kept in cm).
        page._set_dim_units("moc_z", "m", 0.01)
        lo, hi = page.dim_crop_edits["moc_z"]
        lo.setText("1000")
        hi.setText("0")
        lo.editingFinished.emit()
        assert layer.processing["dim_crop"]["moc_z"] == [0.0, 100000.0], layer.processing
        assert (lo.text(), hi.text()) == ("0", "1000"), "put in order"
        page._sync()
        assert page.dim_crop_edits["moc_z"][1].text() == "1000", "shown in m again"
        hi = page.dim_crop_edits["moc_z"][1]
        hi.setText("")
        page.dim_crop_edits["moc_z"][0].setText("")
        hi.editingFinished.emit()
        assert "dim_crop" not in layer.processing
        # Density: sea water; Fresh water switches to 1000 and back.
        assert page.density.value() == 1025.0 and not page.fresh_water.isChecked()
        page.fresh_water.setChecked(True)
        page.fresh_water.toggled.emit(True)
        assert layer.processing["density"] == 1000.0 and page.density.value() == 1000.0
        page.fresh_water.setChecked(False)
        page.fresh_water.toggled.emit(False)
        assert "density" not in layer.processing, "sea water: the default"
        page.density.setValue(1027.0)
        page.density.valueChanged.emit(1027.0)
        assert layer.processing["density"] == 1027.0 and not page.fresh_water.isChecked()
        page.density.setValue(1000.0)
        page.density.valueChanged.emit(1000.0)
        assert page.fresh_water.isChecked(), "fresh water's density typed: the switch on"


    preprocess_checks()
    from esdtools.app import preprocess_page  # noqa: E402, F401  (it imports)
    src = common.page_source("preprocess")
    assert src.count('DangerButton("Reset all pre-processing"') == 2

    # Load Data: a long name cut short; the Go to Plot buttons alike.
    from esdtools.app import load_page  # noqa: E402
    editor = load_page.LayerEditor(dm.LayerSpec(name="L"), dm.DatasetStore())
    assert editor.top_go.width() == editor.bottom_go.width() or \
        editor.top_go.minimumWidth() == editor.bottom_go.minimumWidth()
    from esdtools.app import dims_panel  # noqa: E402
    src = open(dims_panel.__file__).read()
    assert "flexible_combo(box, 120, max_popup=640)" in src


def check_layer_filter():
    """Pre-process › Mask › "Or as another layer's filter": layer B keeps its data where layer A's masks keep A's (A's value range, at A's own step); the dropdown lists the other layers, says what their masks are, and a change to A reads B again."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.app import preprocess_common as pc  # noqa: E402, F401
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess as P  # noqa: E402
    from esdtools.render import layer_data as LD  # noqa: E402


    @TS.with_xr
    def main():
        mask = np.array([[0.0, 1, 2], [3, 4, 2]])
        ds = TS.DS({"lat": TS.DA(np.array([60.0, 70.0]), ("lat",), {"units": "degrees_north"}),
                    "lon": TS.DA(np.array([0.0, 10.0, 20.0]), ("lon",), {"units": "degrees_east"}),
                    "mask_topg": TS.DA(mask, ("lat", "lon"), {"units": "1"}),
                    "thk": TS.DA(np.full((2, 3), 100.0), ("lat", "lon"), {"units": "m"})})
        store = TS._Store(ds)
        a = dm.LayerSpec(name="Layer 1", path="f.nc", variable="mask_topg")
        b = dm.LayerSpec(name="Layer 2", path="f.nc", variable="thk")

        # -- the dropdown ---------------------------------------------------------------
        page = pp.PreprocessPage(store)
        page.set_layers([a, b], 1)
        items = [page.mask_layer.itemText(i) for i in range(page.mask_layer.count())]
        assert items[0] == "None" and items[1].startswith("Filter from Layer 1"), items
        assert len(items) == 2, "not itself"
        page.mask_layer.setCurrentIndex(1)
        assert b.processing.get("mask_layer") == a.uid
        assert "no masks yet" in page.mask_layer_note.text(), page.mask_layer_note.text()
        a.processing = {"mask_below": 1.0, "mask_above": 3.0}        # Layer 1: keep 1 to 3
        page._show_mask_layer_note(a.uid)
        assert "keep only 1 to 3" in page.mask_layer_note.text(), page.mask_layer_note.text()
        page.set_layers([a, b], 0)
        assert [page.mask_layer.itemText(i) for i in range(page.mask_layer.count())][1] \
            .startswith("Filter from Layer 2")

        # -- what it does -------------------------------------------------------------------
        cache = {}
        out, problems = LD.prepare_layers([a, b], store, cache)
        assert problems == [], problems
        z_b = out[1].z
        keep = (mask >= 1) & (mask <= 3)
        assert np.array_equal(np.isfinite(z_b), keep), z_b
        assert np.array_equal(np.isfinite(out[0].z), keep), "Layer 1 masked as itself"
        # A change to Layer 1's masks: Layer 2 read again.
        key_b = LD._prepare_key(b)
        a.processing = {"mask_below": 2.0}
        LD.know_layers([a, b])
        assert LD._prepare_key(b) != key_b
        out, problems = LD.prepare_layers([a, b], store, cache)
        assert np.array_equal(np.isfinite(out[1].z), mask >= 2)
        # The words; a layer filtering by itself; one removed.
        assert P.mask_words(P.settings(a.processing)) == ["hide below 2"]
        a.processing = {"mask_layer": a.uid}
        out, problems = LD.prepare_layers([a, b], store, {})
        assert any("circle" in p for p in problems), problems
        a.processing = {}
        b.processing = {"mask_layer": "gone"}
        out, problems = LD.prepare_layers([a, b], store, {})
        assert any("isn't in the plot" in p for p in problems), problems


    main()


common.checks(check_hide_values, check_field_to_subtract_from_a_section, check_field_to_subtract, check_navy_mask_averages, check_greyed_navy_buttons, check_mask_from_any_file, check_long_dropdowns, check_averages_rows, check_mask_lists_time_mean, check_climatology_weights, check_significance, check_region_greyed_year_by_year, check_top_bar, check_reset_and_ranges, check_coordinates, check_crop_and_density, check_layer_filter, name="preprocess")
