"""Time series at a point or of a region: the tools on the map, the windows (hover, click to show, the histogram's and climatology's lists), the area mean, return periods."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import sys  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F


def check_point_tool():
    """Time series at a point. The map tools' button switches the canvas's point tool on; a click there picks a point (pointPicked); the Plot page shows that point's record, climatology and anomaly for the top layer there, in a window of its own."""

    import test_slicing as TS  # noqa: E402
    import fake_xr  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402

    # -- the canvas's tool (source: its click is the release without a drag) ---------------------
    src = open(os.path.join(ROOT, "src", "esdtools", "tools", "map_workspace", "canvas.py"),
               encoding="utf-8").read()
    assert "pointPicked = Signal(float, float)" in src and "def set_point_tool" in src
    assert "self.point_btn.toggled.connect(self.canvas.set_point_tool)" in src
    ws = open(os.path.join(ROOT, "src", "esdtools", "tools", "map_workspace",
                           "workspace.py"), encoding="utf-8").read()
    assert "canvas.pointPicked.connect(self.show_point_series)" in ws

    # -- the Plot page: the top layer with a record there ----------------------------------------
    sys.modules["xarray"] = fake_xr
    try:
        from esdtools.tools.plotter import plot_page  # noqa: E402
        store = TS._Store(TS._years3())
        spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", plot_type="filled",
                            time_index=14)
        (d,), problems = mr.prepare_layers([spec], store)
        assert not problems, problems
        page = plot_page.PlotPage()
        page._store, page._layers, page._data = store, [spec], [d]
        page._shown = lambda: [d]
        got = page.point_layer(90.0, -45.0)
        assert got is not None and got[2] == (0, 1), got
        dlg = page.show_point_series(90.0, -45.0)
        assert dlg.series is not None and dlg.series.current == 14
        assert "45.0°S, 90.0°E" in dlg.heading.text() and "[0, 1]" in dlg.heading.text()
        assert "Anomaly:" in dlg.sentence.text() and "March" in dlg.sentence.text()
        assert len(dlg.figure.axes) == 3
        # Nowhere near the data (a regional grid would end): said, nothing drawn.
        page._shown = lambda: []
        dlg = page.show_point_series(0.0, 0.0)
        assert dlg.series is None and "No layer has a record" in dlg.sentence.text()
    finally:
        sys.modules.pop("xarray", None)


def check_area_mean():
    """The area-weighted mean: the canvas hands each full drawing's mean to the Plot page, which shows it on its layer's line in the list under the map (a place that doesn't move with the cursor's readouts), with how much of the area the dots cover; not for other layers, and not when switched off (headless)."""
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.app import app_settings as prefs  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core.area_mean import AreaMean  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.tools.map_workspace import canvas as CV  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402

    store = {"map_mean": True}
    prefs.get = lambda key: store.get(key, prefs.DEFAULTS[key])

    page = plot_page.PlotPage()
    lat, lon = np.linspace(-60, 60, 7), np.linspace(0, 330, 12)
    specs = [dm.LayerSpec(name=f"L{i}", plot_type="filled") for i in range(2)]
    datas = [mr.LayerData(index=i, kind="filled", name=f"L{i}", lon=lon, lat=lat,
                          z=np.zeros((7, 12)), settings=mr.settings_for("filled", s.settings),
                          label=f"Temperature {i}")
             for i, s in enumerate(specs)]
    page._show_layers(specs, None, datas, [])
    assert "area mean" not in page.layer_info.text(), "no drawing yet: no mean"
    m = AreaMean(layer="L1", value=1.234, units="degC", region="the whole field", points=84,
                 sig_fraction=0.34, sig_words="significant at 95 %", index=1)
    page._on_mean_drawn(m)
    rows = page.layer_info.text().split("<br>")
    assert "area mean" not in rows[0], "only on its own layer's line"
    assert "area mean (whole field): <b>+1.23 °C</b>" in rows[1], rows[1]
    assert "dots on 34 % of it" in rows[1]
    assert "area of its grid" in page.layer_info.toolTip()
    store["map_mean"] = False
    page.apply_preference("map_mean", False)
    assert "area mean" not in page.layer_info.text(), "Settings: off"
    store["map_mean"] = True
    page._show_layers(specs, None, datas, [])
    assert "area mean" not in page.layer_info.text(), "new layers: the old mean goes"
    assert page.view is not None
    if True:                                        # the canvas's signal reaches the list
        page.view.canvas.meanDrawn.emit(m)
        assert "area mean (whole field)" in page.layer_info.text()
    # The map card has no pill of its own any more; the canvas reports each mean.
    view = CV.make_map_view()
    assert not hasattr(view, "mean_pill") and hasattr(view.canvas, "meanDrawn")
    src = open(CV.__file__).read()
    assert "res.mean = _map_mean(req.state, layers)" in src


def check_region():
    """Time series of a region: with the time-series tool on, a drag on the map draws a box (regionPicked, outlined), a click still picks a point; the Plot page reads the region's series for the top layer and shows it with its trend; a region picked or typed in the window does the same; "Open in Climate Analysis" hands the layer and the box on (headless)."""
    from PySide6.QtCore import QPointF, Qt  # noqa: E402
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.tools.map_workspace import canvas as CV  # noqa: E402

    # -- the canvas: drag = box, click = point -------------------------------------------
    view = CV.make_map_view()
    canvas = view.canvas
    canvas._lonlat = lambda pos: (float(pos.x()), 60.0 - float(pos.y()) / 2.0)
    canvas._hover = lambda pos: None
    canvas._overlay_at = lambda pos: -1
    boxes, points = [], []
    canvas.regionPicked.connect(boxes.append)
    canvas.pointPicked.connect(lambda lon, lat: points.append((lon, lat)))


    class Ev:
        def __init__(self, x, y):
            self._p = QPointF(x, y)

        def position(self):
            return self._p

        def button(self):
            return Qt.LeftButton

        def modifiers(self):
            return F._Flags(set())


    canvas.set_point_tool(True)
    canvas.mousePressEvent(Ev(170, 100))
    canvas.mouseMoveEvent(Ev(200, 120))
    assert canvas._pt_box == (170.0, 200.0, 0.0, 10.0), canvas._pt_box
    canvas.mouseReleaseEvent(Ev(200, 120))
    assert boxes == [(170.0, 200.0, 0.0, 10.0)] and not points
    assert canvas._region_mark == (170.0, 200.0, 0.0, 10.0) and canvas._point_mark is None
    canvas.mousePressEvent(Ev(30, 40))
    canvas.mouseReleaseEvent(Ev(31, 41))                 # a click: a point
    assert points == [(31.0, 39.5)] and len(boxes) == 1
    assert canvas._region_mark is None and canvas._point_mark == (31.0, 39.5)
    canvas.mousePressEvent(Ev(10, 10))
    canvas.mouseMoveEvent(Ev(60, 60))
    assert canvas._pt_box is not None


    class Key:
        def key(self):
            return Qt.Key_Escape


    canvas.keyPressEvent(Key())                          # Esc: the box being dragged goes
    assert canvas._pt_box is None and canvas._point_tool, "the tool stays on"

    # -- the Plot page: the series, its trend, the window's own region picks ---------------
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402
    from esdtools.ui import background  # noqa: E402

    background.run = lambda fn, done, name="": done(*_call(fn))


    def _data():
        """Three years, monthly, on 4 latitudes x 4 longitudes (as test_region_series)."""
        t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                     dtype="datetime64[ns]")
        lat = np.array([-60.0, -20.0, 20.0, 60.0])
        lon = np.array([0.0, 90.0, 180.0, 270.0])
        year, month = np.repeat(np.arange(3), 12), np.tile(np.arange(1, 13), 3)
        vals = (10.0 * year + month)[:, None, None] + lat[None, :, None] / 10.0 \
            + 0.0 * lon[None, None, :]
        return TS.DS({
            "time": TS.DA(t, ("time",), {"axis": "T"}),
            "lat": TS.DA(lat, ("lat",), {"units": "degrees_north"}),
            "lon": TS.DA(lon, ("lon",), {"units": "degrees_east"}),
            "tas": TS.DA(vals, ("time", "lat", "lon"), {"units": "K"}),
        })


    def _call(fn):
        try:
            return fn(), None
        except Exception as exc:  # noqa: BLE001
            return None, exc


    @TS.with_xr
    def run():
        store = TS._Store(_data())
        spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14,
                            plot_type="filled")
        (d,), problems = mr.prepare_layers([spec], store)
        assert not problems
        page = plot_page.PlotPage()
        page._show_layers([spec], store, [d], [])
        page._shown = lambda: [d]
        page.view.canvas.regionPicked.emit((-180.0, 180.0, 10.0, 90.0))
        dlg = page._region_dialog
        s = dlg.series
        assert s is not None and s.points == 8, dlg.sentence.text()
        assert "area mean over 180°W–180°E, 10°N–90°N" in dlg.heading.text(), dlg.heading.text()
        assert "Trend +" in dlg.sentence.text() and "per decade" in dlg.sentence.text()
        assert "8 grid points" in dlg.note.text() and "over the region" in dlg.note.text()
        assert dlg.edit.text() == "180°W–180°E, 10°N–90°N"
        # A named region from the window's dropdown.
        i = dlg.combo.findData("Niño 3.4")
        assert i > 0
        dlg.combo.setCurrentIndex(i)
        dlg._on_combo(i)
        assert page.view.canvas._region_mark == (-170.0, -120.0, -5.0, 5.0)
        assert "couldn't" not in dlg.sentence.text().lower()
        # No grid point there (the test grid is coarse): said, not a crash.
        assert dlg.series is None or dlg.series.region_name == "Niño 3.4"
        # Typed.
        dlg.edit.setText("0E-100E, 0N-90N")
        dlg._on_typed()
        assert dlg.series is not None and dlg.series.box == (0.0, 100.0, 0.0, 90.0)
        dlg.edit.setText("nonsense")
        dlg._on_typed()
        assert dlg.problem.text(), "why the box wasn't read"
        # Open in Climate Analysis: the layer and the box.
        sent = []
        page.analysisRegionRequested.connect(lambda i, r: sent.append((i, r)))
        dlg._to_analysis()
        assert sent == [(0, ((0.0, 100.0, 0.0, 90.0), ""))], sent
        # No layer there.
        page.show_region_series((100.0, 110.0, -80.0, -70.0))
        assert dlg.series is None and "No layer has a record" in dlg.sentence.text()


    run()

    # -- Climate Analysis takes the region with the layer ------------------------------------
    src = open(os.path.join(ROOT, "src/esdtools/tools/analysis/app.py")).read()
    assert 'request.get("region")' in src and "page.region.set_value" in src
    src = open(os.path.join(ROOT, "src/esdtools/app/window.py")).read()
    assert 'msg["series_region"] = [list(region[0]), str(region[1] or "")]' in src
    # What arrives (a region series sent on): the dataset's own region is four
    # numbers or none, whatever else the message carries (a [box, name] once
    # landed there and broke the Data page's region picker).
    from esdtools.tools.analysis.session_core import Input  # noqa: E402
    item = Input.from_message({"path": "f.nc", "variables": ["tas"],
                               "series_region": [[0.0, 100.0, 0.0, 90.0], "Box"]})
    assert item.region is None, item.region
    item = Input.from_message({"path": "f.nc", "variables": ["tas"],
                               "region": [[0.0, 100.0, 0.0, 90.0], "Box"]})
    assert item.region is None, item.region
    item = Input.from_message({"path": "f.nc", "variables": ["tas"], "region": [0, 100, 0, 90]})
    assert item.region == (0.0, 100.0, 0.0, 90.0), item.region
    from esdtools.tools.analysis.data_page import DatasetEditor  # noqa: E402
    from esdtools.tools.analysis.session import Session  # noqa: E402
    DatasetEditor(item, Session())          # its region picker shows the box


def check_hover_and_click():
    """The time-series windows (a point's, a region's): hovering over the record or the anomaly says that value, its date and its anomaly; with "Click to show on the map" on, a click sends that step (a year's first step, Year by year) to the map, which moves every layer by as many steps; when the map moves, the window marks the step it shows (headless)."""
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import region_series as RS  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.ui.region_series_dialog import RegionSeriesDialog  # noqa: E402


    def _data():
        t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                     dtype="datetime64[ns]")
        lat = np.array([-60.0, -20.0, 20.0, 60.0])
        lon = np.array([0.0, 90.0, 180.0, 270.0])
        year, month = np.repeat(np.arange(3), 12), np.tile(np.arange(1, 13), 3)
        vals = (10.0 * year + month)[:, None, None] + lat[None, :, None] / 10.0 \
            + 0.0 * lon[None, None, :]
        return TS.DS({
            "time": TS.DA(t, ("time",), {"axis": "T"}),
            "lat": TS.DA(lat, ("lat",), {"units": "degrees_north"}),
            "lon": TS.DA(lon, ("lon",), {"units": "degrees_east"}),
            "tas": TS.DA(vals, ("time", "lat", "lon"), {"units": "K"}),
        })


    class Ev:
        def __init__(self, ax, x):
            self.inaxes, self.xdata, self.button = ax, x, 1


    @TS.with_xr
    def run():
        store = TS._Store(_data())
        for processing, steps_per_value in (({"anomaly": "monthly"}, 1),
                                            ({"time_mean": "yearly",
                                              "time_mean_months": [6, 7, 8]}, 3)):
            spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14,
                                processing=processing)
            (d,), problems = mr.prepare_layers([spec], store)
            assert not problems
            s = RS.region_series(spec, store, (-180, 180, -90, 90), map_layer=d)
            assert all(len(b) == steps_per_value for b in s.steps), s.steps
            dlg = RegionSeriesDialog()
            dlg.show_series(s)
            ax1, _ax2, ax3 = dlg._axes
            k = 5 if s.kind == "steps" else 1
            dlg._on_motion(Ev(ax1, float(s.x[k]) + 0.001))
            text = dlg.hover.text()
            assert s.labels[k] in text and "anomaly" in text, text
            dlg._on_motion(Ev(ax3, float(s.x[k])))
            assert s.labels[k] in dlg.hover.text()
            dlg._on_motion(Ev(None, None))
            assert dlg.hover.text() == ""
            dlg._on_motion(Ev(ax1, float(s.x[-1]) + 50.0))      # far past the end
            assert dlg.hover.text() == ""
            sent = []
            dlg.stepRequested.connect(sent.append)
            assert dlg.click_mode.isChecked(), "on to start with"
            dlg.click_mode.setChecked(False)
            dlg._on_press(Ev(ax1, float(s.x[k])))
            assert sent == [], "click mode off: nothing"
            dlg.click_mode.setChecked(True)
            dlg._on_motion(Ev(ax1, float(s.x[k])))
            assert "click to show it on the map" in dlg.hover.text()
            dlg._on_press(Ev(ax3, float(s.x[k])))
            assert sent == [s.steps[k][0]], (sent, s.steps[k])
            # The map moved there: marked.
            dlg.set_current_step(s.steps[k][-1])
            assert dlg.series.current == k
            assert "Trend" in dlg.sentence.text() or s.trend() is None


    run()

    # -- the Plot page moves the map to the step clicked ----------------------------------------
    # The time bar counts its own places: Year by year one a year (a DJF season
    # by its December), so a step of the file is turned into places first (a
    # click on a year used to send the file's step count and land at an end).
    from esdtools.core import timeline  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402


    @TS.with_xr
    def follow():
        store = TS._Store(_data())
        page = plot_page.PlotPage()
        page._store = store
        yearly = {"time_mean": "yearly", "time_mean_months": [12, 1, 2]}
        page._layers = [dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=0,
                                     processing=dict(yearly, anomaly="seasonal"))]
        times = page._times()
        assert times[0].steps == [11, 23], times[0].steps      # DJF 2000/01 and 2001/02
        moved = []
        page.step_time = moved.append
        page._region_index = 0
        page._series_step("_region_index", 23)                 # the second winter
        assert moved == [1], moved
        page._layers[0].time_index = 23
        page._series_step("_region_index", 11)
        assert moved == [1, -1], moved
        page._series_step("_region_index", 24)                 # its January: the same winter
        assert moved == [1, -1], "already there"
        # Every step, monthly: places are steps.
        page._layers = [dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)]
        page._series_step("_region_index", 20)
        assert moved[-1] == 6, moved
        assert timeline.delta_to(page._times(), 3, 5) is None, "no such layer: nothing"
        # Lined up by time with a monthly layer that sets the pace: its places.
        page._layers = [dm.LayerSpec(name="M", path="f.nc", variable="tas", time_index=0),
                        dm.LayerSpec(name="Y", path="f.nc", variable="tas", time_index=0,
                                     processing=dict(yearly))]
        times = page._times()
        if timeline.by_time(times):
            assert timeline.lead(times).pos == 0
            assert timeline.delta_to(times, 1, 23) == 23, timeline.delta_to(times, 1, 23)
        else:
            assert timeline.delta_to(times, 1, 23) == 1
        marked = []

        class Dlg:
            def isVisible(self):
                return True

            def set_current_step(self, step):
                marked.append(step)

        page._region_dialog = Dlg()
        page._sync_series_windows()
        assert marked == [page._layers[0].time_index], marked


    follow()


def check_middle_panel_lists():
    """The time-series windows' middle panel: a click on a histogram bar (Year by year) or on a month of the climatology lists what goes into it in a table (when, value, anomaly, timestep, highest first); a row clicked sends that step to the map (headless)."""
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import region_series as RS  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.ui.region_series_dialog import RegionSeriesDialog  # noqa: E402


    def _data():
        t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                     dtype="datetime64[ns]")
        lat = np.array([-60.0, -20.0, 20.0, 60.0])
        lon = np.array([0.0, 90.0, 180.0, 270.0])
        year, month = np.repeat(np.arange(3), 12), np.tile(np.arange(1, 13), 3)
        vals = (10.0 * year + month)[:, None, None] + lat[None, :, None] / 10.0 \
            + 0.0 * lon[None, None, :]
        return TS.DS({
            "time": TS.DA(t, ("time",), {"axis": "T"}),
            "lat": TS.DA(lat, ("lat",), {"units": "degrees_north"}),
            "lon": TS.DA(lon, ("lon",), {"units": "degrees_east"}),
            "tas": TS.DA(vals, ("time", "lat", "lon"), {"units": "K"}),
        })


    class Ev:
        def __init__(self, ax, x):
            self.inaxes, self.xdata, self.button = ax, x, 1


    @TS.with_xr
    def run():
        store = TS._Store(_data())
        # Year by year (JJA): the histogram's bars.
        spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14,
                            processing={"time_mean": "yearly", "time_mean_months": [6, 7, 8]})
        (d,), problems = mr.prepare_layers([spec], store)
        assert not problems
        s = RS.region_series(spec, store, (-180, 180, -90, 90), map_layer=d)
        dlg = RegionSeriesDialog()
        dlg.show_series(s)
        _ax1, ax2, _ax3 = dlg._axes
        assert dlg._hist is not None
        edges = dlg._hist[0]
        total = 0
        for b in range(len(edges) - 1):
            ks, words, bar = dlg.members_at(Ev(ax2, 0.5 * (edges[b] + edges[b + 1])))
            assert bar == b
            total += len(ks)
        assert total == int(np.isfinite(s.values).sum()), (total, s.values)
        top = float(np.nanmax(s.values))
        ks, words, bar = dlg.members_at(Ev(ax2, edges[-1]))      # the last bar's right edge
        assert bar == len(edges) - 2 and any(s.values[k] == top for k in ks), (ks, bar)
        assert dlg.members_at(Ev(ax2, edges[-1] + 100.0))[0] == []
        dlg._on_motion(Ev(ax2, edges[-1]))
        assert "click for the list" in dlg.hover.text(), dlg.hover.text()
        sent = []
        dlg.stepRequested.connect(sent.append)
        dlg._on_press(Ev(ax2, edges[-1]))                      # works without click mode
        m = dlg.members
        assert m.rows and m.rows[0][1] == top, m.rows
        values = [r[1] for r in m.rows]
        assert values == sorted(values, reverse=True)
        assert m.table.rowCount() == len(m.rows)
        assert dlg._picked_bar == len(edges) - 2
        m._on_row(0)
        k_top = int(np.nanargmax(s.values))
        assert sent == [s.step_of(k_top)], (sent, s.step_of(k_top))
        m._on_row(99)
        assert len(sent) == 1, "no such row: nothing"

        # Every step, monthly: a month of the climatology.
        spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14,
                            processing={"anomaly": "monthly"})
        (d,), problems = mr.prepare_layers([spec], store)
        s = RS.region_series(spec, store, (-180, 180, -90, 90), map_layer=d)
        dlg = RegionSeriesDialog()
        dlg.show_series(s)
        ks, words, bar = dlg.members_at(Ev(dlg._axes[1], 3.2))
        assert words == "every Mar" or "Mar" in words, words
        assert len(ks) == 3 and bar == -1, ks
        sent = []
        dlg.stepRequested.connect(sent.append)
        dlg._on_press(Ev(dlg._axes[1], 3.0))
        assert [r[3] for r in dlg.members.rows] == [26, 14, 2], dlg.members.rows
        dlg.members._on_row(1)
        assert sent == [14], sent
        # A new series closes the list.
        dlg.show_series(s)



    @TS.with_xr
    def rank():
        """Averages › Rank among the years: the map shows ranks (1 = highest)."""
        store = TS._Store(_data())
        spec = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=26,
                            processing={"rank": True})
        (d,), problems = mr.prepare_layers([spec], store)
        assert not problems, problems
        z = np.asarray(d.z, float)
        assert np.nanmax(z) == 1.0 and np.nanmin(z) == 1.0, z     # the last year: highest
        spec.time_index = 2
        (d,), problems = mr.prepare_layers([spec], store)
        assert np.nanmin(np.asarray(d.z, float)) == 3.0           # the first: lowest of 3


    run()
    rank()


def check_return_periods():
    """return periods in the time-series windows. The window says the once-in-100-years value and how often this year's comes; "Return periods" shows how it's estimated (the yearly extremes, the fitted curve, its likely range) for the highest or the lowest, for any return period; a short record says why there's none."""

    from esdtools.core import point_series as PS  # noqa: E402
    from esdtools.ui.point_series_dialog import PointSeriesDialog  # noqa: E402


    def _series(n):
        rng = np.random.default_rng(5)
        vals = 30 + 2 * rng.gumbel(size=n)
        x = np.arange(1960, 1960 + n, dtype=float)
        return PS.PointSeries(
            name="summer temperature", units="degC", lon=10.0, lat=50.0, index=(3, 4), x=x,
            labels=[f"JJA {int(y)}" for y in x], values=vals, current=n - 1,
            expected=np.full(n, 30.0), spread=np.full(n, 2.0), anomaly=vals - 30.0,
            kind="yearly", steps=[[i] for i in range(n)], compared="the mean of the years")


    dlg = PointSeriesDialog()
    dlg.show_series(_series(60))
    text = dlg.returns.text()
    assert text.startswith("A once-in-100-years high here is ") and "2019's value" in text, text
    assert dlg.returns_btn.isEnabled()
    rp = dlg.show_return_periods()
    assert rp.fit is not None and "<b>" in rp.answer.text() and "likely" in rp.answer.text()
    assert "How it's worked out" in rp.how.text() and "1 % chance" in rp.how.text()
    ax = rp.figure.axes[0]
    assert ax.get_xscale() == "log" and len(ax.lines) >= 2
    high = rp.fit.level(100)
    rp.period.setValue(10)
    rp._say()
    assert rp.answer.text() != "" and rp.fit.level(10) < high
    rp.side.set_value("min")
    rp._refresh()
    assert rp.fit.side == "min" and rp.fit.level(100) < rp.fit.level(2)
    # The map steps to another year: the sentence follows.
    dlg.set_current_step(30)
    assert "1990's value" in dlg.returns.text(), dlg.returns.text()
    # Too short a record: why there is none.
    dlg.show_series(_series(8))
    assert "at least 15 years" in dlg.returns.text() and not dlg.returns_btn.isEnabled()
    dlg.show_message("nothing here")
    assert dlg.returns.text() == ""


common.checks(check_point_tool, check_area_mean, check_region, check_hover_and_click, check_middle_panel_lists, check_return_periods, name="time series")
