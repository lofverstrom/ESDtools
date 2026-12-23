"""Saving: Save figure (what, resolution, tight margins, shaded fields), Save frames, movies (Detail kept, arrows locked, its own resolution, the Output card)."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F


def check_movies_detail_arrows():
    """Movies keep Detail's "every N-th point" (optional), arrows locked across time steps (the Plot page and the movie), and no "Mean of empty slice" warning from a quiver with no arrow to show (headless)."""
    import warnings

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.render import vectors  # noqa: E402

    lat = np.linspace(-60, 60, 13)
    lon = np.linspace(0, 350, 36)


    # -- (3) A quiver with nothing to show: no warning, no scale captured ------------------
    from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
    from matplotlib.figure import Figure  # noqa: E402

    fig = Figure()
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    x, y = np.meshgrid(np.arange(4.0), np.arange(3.0))
    q = ax.quiver(x, y, np.ma.masked_all((3, 4)), np.ma.masked_all((3, 4)))
    assert vectors._nothing_shown(q)
    assert not vectors._nothing_shown(ax.quiver(x, y, np.ones((3, 4)), np.ones((3, 4))))


    class PlainAx:
        """A map that is a plain Axes: what _draw_vector needs of it."""

        def __init__(self, ax):
            self._ax = ax
            self.transAxes = ax.transAxes

        def quiver(self, *a, transform=None, regrid_shape=None, **kw):
            return self._ax.quiver(*a, **kw)

        def quiverkey(self, *a, **kw):
            return self._ax.quiverkey(*a, **kw)

        def __getattr__(self, name):
            return getattr(self._ax, name)


    spec = dm.LayerSpec(name="Wind", plot_type="vector")
    empty = mr.LayerData(index=0, kind="vector", name="Wind", lon=lon, lat=lat,
                         u=np.full((lat.size, lon.size), np.nan),
                         v=np.full((lat.size, lon.size), np.nan), units="m/s",
                         settings=mr.settings_for("vector", spec.settings), vector_style="quiver")
    fig = Figure()
    FigureCanvasAgg(fig)
    pax = PlainAx(fig.add_subplot())
    vectors._same_crs = lambda ax, tr: False                       # (no Cartopy here)
    sink = {}
    vectors._VECTOR_CAPTURE.sink = sink
    try:
        vectors._draw_vector(pax, empty, None, correct=False)
        with warnings.catch_warnings():
            warnings.simplefilter("error")                          # a warning would raise
            fig.canvas.draw()
    finally:
        vectors._VECTOR_CAPTURE.sink = None
    assert sink[0]["empty"] and mr.vector_scales_from(sink).get(0, {}).get("arrow_scale") is None, \
        "no arrows: no scale to hold"
    # Arrows that are there: their scale as drawn is captured.
    full = mr.LayerData(index=0, kind="vector", name="Wind", lon=lon, lat=lat,
                        u=np.ones((lat.size, lon.size)) * 4.0, v=np.zeros((lat.size, lon.size)),
                        units="m/s", settings=mr.settings_for("vector", spec.settings),
                        vector_style="quiver")
    fig = Figure()
    FigureCanvasAgg(fig)
    pax = PlainAx(fig.add_subplot())
    sink = {}
    vectors._VECTOR_CAPTURE.sink = sink
    try:
        vectors._draw_vector(pax, full, None, correct=False)
        fig.canvas.draw()
    finally:
        vectors._VECTOR_CAPTURE.sink = None
    got = mr.vector_scales_from(sink)[0]
    assert got["arrow_scale"] > 0 and got["key_value"] == 5.0, got


    # -- (2) Lock lengths across time steps (the Plot page) -----------------------------------
    from esdtools.tools.plotter import plot_page  # noqa: E402

    page = plot_page.PlotPage()
    spec = dm.LayerSpec(name="Wind", plot_type="vector")


    def wind(speed):
        return mr.LayerData(index=0, kind="vector", name="Wind", lon=lon, lat=lat,
                            u=np.ones((lat.size, lon.size)) * speed,
                            v=np.zeros((lat.size, lon.size)), units="m/s",
                            settings=mr.settings_for("vector", spec.settings), vector_style="quiver")


    page._show_layers([spec], None, [wind(4.0)], [])
    panel = page._panels[0]
    assert hasattr(panel, "hold_chip") and not panel.hold_chip.isChecked(), "off by default"
    page._on_vectors_drawn({0: {"arrow_scale": 50.0, "key_value": 5.0}})
    d = page._render_layers()[0]
    assert d.settings.get("arrow_scale") is None, "unlocked: each step its own"
    panel.hold_chip.toggled.emit(True)                   # switched on in the Arrows card
    assert spec.settings.get("arrow_hold") is True
    d = page._render_layers()[0]
    assert d.settings["arrow_scale"] == 50.0 and d.settings["key_value"] == 5.0, d.settings
    assert page.held_vectors() == {0: {"arrow_scale": 50.0, "key_value": 5.0}}
    # The next step: faster winds, drawn (were they not locked) at another scale.
    page._capture_held_vectors()
    page._show_layers([spec], None, [wind(12.0)], [])
    page._on_vectors_drawn({0: {"arrow_scale": 150.0, "key_value": 10.0}})
    d = page._render_layers()[0]
    assert d.settings["arrow_scale"] == 50.0 and d.settings["key_value"] == 5.0, \
        "the same arrow length means the same speed in every step"
    # A Scale typed in wins.
    spec.settings["arrow_scale"] = 80.0
    page._on_layer_settings(panel)
    d = page._render_layers()[0]
    assert d.settings["arrow_scale"] == 80.0 and d.settings["key_value"] == 5.0
    spec.settings["arrow_scale"] = None
    page._on_layer_settings(panel)
    # Off: back to each step's own, and locked afresh (from the step shown) next time.
    panel.hold_chip.toggled.emit(False)
    d = page._render_layers()[0]
    assert d.settings.get("arrow_scale") is None and not page._held_vec
    panel.hold_chip.toggled.emit(True)
    d = page._render_layers()[0]
    assert d.settings["arrow_scale"] == 150.0, "locked at the step shown now"


    # -- (1) and (2) the Movie page: every N-th point kept, locked arrows passed on ---------
    from esdtools.app import movie_page  # noqa: E402
    from esdtools.export import movie  # noqa: E402

    assert [movie_page._ordinal(n) for n in (1, 2, 3, 4, 11, 12, 13, 21, 22, 101)] == \
        ["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd", "101st"]


    class Panel:
        def state(self):
            return {}


    class Page:
        map_panel = Panel()
        _store = object()
        _stride = 3

        def _save_options(self):
            return mr.options_for({"thin": False, "stride": 1})   # Save every point's

        def held_ranges(self):
            return {}

        def held_vectors(self):
            return {0: {"arrow_scale": 50.0, "key_value": 5.0}}

        def screen_figure_in(self):
            return 10.0, 6.0


    jobs = []
    real_job, real_available = movie.MovieJob, movie.available
    movie.MovieJob = lambda **kw: (jobs.append(kw), real_job(**kw))[1]
    movie.available = lambda fmt: (True, "")
    try:
        mp = movie_page.MoviePage()
        mp.plot_page = Page()
        mp.store = object()
        mp.runner.start = lambda fn: True
        mp.path.setText(os.path.join(HERE, "_movie_test.gif"))
        mp._update_stride_note()
        assert mp.stride_spin.value() == 3, "N starts at the Plot page's"
        assert "every 3rd point" in mp.keep_stride_note.text()
        mp.keep_stride.setChecked(True)
        mp.start()
        assert jobs[-1]["opts"]["stride"] == 3, "kept"
        assert jobs[-1]["held_vectors"] == {0: {"arrow_scale": 50.0, "key_value": 5.0}}
        mp.runner._running = False
        mp.keep_stride.setChecked(False)
        mp.start()
        assert jobs[-1]["opts"]["stride"] == 1, "every point"
        assert "every point" in mp.keep_stride_note.text()
    finally:
        movie.MovieJob, movie.available = real_job, real_available
    # make_movie keeps the locked arrows over the first frame's.
    job = real_job(layers=[], store=None, state={}, opts={}, deltas=[],
                   held_vectors={0: {"arrow_scale": 50.0}})
    real_scales = movie.vector_scales
    movie.vector_scales = lambda job, times: {0: {"arrow_scale": 99.0, "key_value": 9.0},
                                              1: {"arrow_scale": 7.0}}
    movie.timeline.layer_times = lambda layers, store: []
    try:
        try:
            movie.make_movie(job)
        except Exception:                                     # (nothing to write here)
            pass
    finally:
        movie.vector_scales = real_scales
    assert job.held_vectors == {0: {"arrow_scale": 50.0}, 1: {"arrow_scale": 7.0}}, job.held_vectors



def check_colorbar_pad_save_what():
    """A negative colorbar pad, no empty grey bands (the status bar, the layer list under the map), Save figure's "What", the movie's own N, spacing on the Movie page, Auto's bins to start, and where saved views are kept (headless)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402

    lat = np.linspace(-60, 60, 7)
    lon = np.linspace(0, 330, 12)


    # -- (2) A negative pad ------------------------------------------------------------------
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402

    spec = dm.LayerSpec(name="T", plot_type="filled")
    d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=np.zeros((7, 12)),
                     settings=mr.settings_for("filled", spec.settings))
    panel = lp.LayerPanel(spec, "label", data=d)
    pad = panel.cbar_fields["cbar_pad"]
    pad.setText("-12")
    pad._commit()
    assert abs(spec.settings["cbar_pad"] + 0.12) < 1e-9, spec.settings.get("cbar_pad")
    pad.setText("-500")
    pad._commit()
    assert abs(spec.settings["cbar_pad"] + 1.0) < 1e-9, "down to -100 %"
    assert panel.cbar_fields["cbar_width"]._lo == 0.0, "width and height stay positive"
    assert mr.cbar_geometry({"cbar_pad": -0.2})[2] == -0.2


    # -- (3) The layer list under the map: at most 4 lines; the status bar hides ----------
    from esdtools.tools.plotter import plot_page  # noqa: E402

    assert plot_page.LAYER_INFO_LINES == 4
    page = plot_page.PlotPage()
    heights = []
    page.layer_info_scroll.setFixedHeight = heights.append
    specs = [dm.LayerSpec(name=f"L{i}", plot_type="filled") for i in range(7)]
    datas = [mr.LayerData(index=i, kind="filled", name=f"L{i}", lon=lon, lat=lat,
                          z=np.zeros((7, 12)), settings=mr.settings_for("filled", s.settings))
             for i, s in enumerate(specs)]
    page._show_layers(specs, None, datas, [])
    assert page.layer_info_rows == 7
    cap = 4 * plot_page.LAYER_INFO_LINE_H + 6
    assert heights and heights[-1] <= cap, heights


    # -- (4) Save figure: What -----------------------------------------------------------------
    from esdtools.tools.map_workspace import workspace as W  # noqa: E402
    from esdtools.ui import studio as studio_ui  # noqa: E402

    S = studio_ui.studio()
    state = S.cg.default_state()
    dlg = W.make_save_dialog(S, state, 0.6, None, (10.0, 6.0), parts=True)
    assert hasattr(dlg, "part_seg") and dlg.part == "all"
    dlg.part_seg.changed.emit("colorbar")
    assert dlg.part == "colorbar"
    plain = W.make_save_dialog(S, state, 0.6, None, (10.0, 6.0))
    assert not hasattr(plain, "part_seg") and plain.part == "all", "no colorbar: no choice"
    assert page._has_colorbars(), "filled layers with colorbars"
    for d_ in page._data:
        d_.settings = dict(d_.settings, colorbar=False)
    assert not page._has_colorbars()


    # -- (5) and (6) the Movie page -------------------------------------------------------------
    from esdtools.app import movie_page  # noqa: E402


    class Page:
        _stride = 4


    mp = movie_page.MoviePage()
    mp.plot_page = Page()
    mp.keep_stride.setChecked(True)
    mp._update_stride_note()
    assert mp.stride_spin.value() == 4 and mp.movie_stride() == 4, "starts at the Plot page's N"
    mp.stride_spin.setValue(2)
    mp.stride_spin.valueChanged.emit(2)
    assert mp.movie_stride() == 2 and "for the movie only" in mp.keep_stride_note.text()
    Page._stride = 6
    mp._update_stride_note()
    assert mp.stride_spin.value() == 2, "a number typed here stays"
    mp.keep_stride.setChecked(False)
    mp._update_stride_note()
    assert mp.movie_stride() == 1 and not mp.stride_spin.isEnabled()
    assert mp.colors._spaced and mp.format._spaced, "spaced segments"
    assert movie_page.BUTTON_GAP >= 6


    # -- (8) Saved views: where, and buttons that fit -----------------------------------------
    from esdtools.tools.map_workspace import views  # noqa: E402

    assert "session/pins" in views.storage_place()
    assert "Projection Studio" in views.storage_tip()
    if page.views_panel is not None and getattr(page, "open_views_btn", None) is not None:
        assert page.open_views_btn.sizePolicy() is not None



def check_frames_like_figures():
    """Save frames' look as Save figure has it (background, margins, what, the shaded fields in a PDF or SVG), and Save figure's "Shaded fields" choice (headless)."""
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.app import app_settings as prefs  # noqa: E402

    store = {}
    prefs.get = lambda key: store.get(key, prefs.DEFAULTS[key])
    prefs.put = lambda key, value: store.__setitem__(key, value)

    # -- Save frames: the new rows, remembered ------------------------------------------------
    from esdtools.app.frame_dialog import FrameSaveDialog  # noqa: E402
    dlg = FrameSaveDialog({})
    dlg.folder.setText("/tmp/frames")
    dlg.format.setCurrentIndex([k for _l, k in __import__(
        "esdtools.app.frame_dialog", fromlist=["FORMATS"]).FORMATS].index("png"))
    dlg._preview()
    assert not dlg.fields.isEnabled(), "a PNG has no vector shading to choose"
    assert dlg.dpi.isEnabled()
    dlg.format.setCurrentIndex(2)                       # PDF
    dlg._preview()
    assert dlg.fields.isEnabled()
    assert not dlg.dpi.isEnabled(), "a vector file: no resolution unless its fields are an image"
    dlg.fields.set_value(True)
    dlg._preview()
    assert dlg.dpi.isEnabled(), "the resolution of the fields' image"
    dlg.format.setCurrentIndex(1)                       # JPEG
    dlg._preview()
    assert not dlg.background.isEnabled(), "JPEG has no transparency"
    dlg.background.set_value(True)
    dlg.margins.set_value(True)
    dlg.part.set_value("map")
    dlg._accept()
    assert store["frames_transparent"] is True and store["frames_tight"] is True
    assert store["frames_part"] == "map" and store["frames_fields_image"] is True

    # -- Save figure: Shaded fields ----------------------------------------------------------
    from esdtools.tools.map_workspace import workspace as W  # noqa: E402
    from esdtools.ui import studio as studio_ui  # noqa: E402
    S = studio_ui.studio()
    state = S.cg.default_state()
    dlg = W.make_save_dialog(S, state, 0.6, None, (10.0, 6.0), shaded=True)
    assert hasattr(dlg, "fields_seg")
    dlg.format_seg.set_value("pdf")
    dlg._refresh()
    assert dlg.fields_seg.isEnabled() and not dlg.dpi_seg.isEnabled()
    dlg.fields_seg.changed.emit(True)
    assert dlg.fields_as_image is True
    assert dlg.dpi_seg.isEnabled(), "the resolution is the fields' image's"
    assert "one image at" in dlg.note.text(), dlg.note.text()
    dlg.format_seg.set_value("png")
    dlg._refresh()
    assert not dlg.fields_seg.isEnabled()
    plain = W.make_save_dialog(S, state, 0.6, None, (10.0, 6.0))
    assert not hasattr(plain, "fields_seg") and plain.fields_as_image is False


def check_save_this_frame():
    """Save frames' "Save this frame"; the Movie page's own resolution for the PNG frames; units in parentheses (Settings › Units in); Make series' All lit while every member is ticked; the time-series window (Click to show on the map a switch, on; Return periods… lit while its window is open; red Close buttons; the histogram's boxes shown as a number; this step's marker on top and not cut off; the texts keep their height; the return-period legend under the plot); and the Drawing order's stack of layers with ▲ / ▼ (Manual)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    from esdtools.ui import studio_theme as ST  # noqa: E402

    # -- (1) Save frames: "Save this frame" -----------------------------------------------
    from esdtools.app.frame_dialog import FrameSaveDialog  # noqa: E402
    dlg = FrameSaveDialog({}, can_save_now=True)
    assert dlg.save_now_btn.isEnabled() and "Save this frame" in dlg.save_now_btn.text()
    dlg.folder.setText("")
    dlg._accept_and_save()
    assert not dlg.save_now, "no folder: nothing saved"
    dlg.folder.setText("/tmp/frames-test")
    dlg._accept_and_save()
    assert dlg.save_now, "settings kept, and the frame on screen to be saved"
    assert not FrameSaveDialog({}, can_save_now=False).save_now_btn.isEnabled(), \
        "nothing on the map: nothing to save"

    # -- (3) units in parentheses, Settings › Units in -------------------------------------
    from esdtools.app import app_settings as prefs  # noqa: E402
    from esdtools.app import settings_page  # noqa: E402
    from esdtools.core import unit_text  # noqa: E402
    assert prefs.DEFAULTS["unit_brackets"] == "parens" and unit_text.BRACKETS == "parens"
    assert unit_text.labelled("Wind speed", "m s-1") == "Wind speed (m/s)"
    sp = settings_page.SettingsPage()
    assert "unit_brackets" in sp._controls

    # -- (2) the Movie page: the PNG frames' own resolution -------------------------------
    from esdtools.app import movie_page  # noqa: E402
    mp = movie_page.MoviePage()
    mp.keep_frames.setChecked(True)
    mp.width_px.setValue(1000)
    mp.frames_width.setValue(3000)
    mp._update_summary()
    assert "dpi" in mp.size_note.text() and "3000 ×" in mp.frames_note.text(), mp.frames_note.text()
    assert "drawn a second time" in mp.frames_note.text()
    mp.keep_frames.setChecked(False)
    mp._update_summary()
    assert mp.frames_note.text() == "" and not mp.frames_width.isEnabled()

    # -- (4) Make series: All lit while every member is ticked ------------------------------
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import series as SR  # noqa: E402
    from esdtools.render import composer  # noqa: E402
    from esdtools.app import series_dialog as SD  # noqa: E402
    spec = dm.LayerSpec(name="T", path="/x/f.nc", variable="tas", plot_type="filled")
    tpl = composer.make_panel("Temperature", [spec], {}, {})
    SR.available = lambda template, store: {"months": "no", "seasons": "", "steps": "",
                                            "files": "", "levels": "no"}
    SR.season_members = lambda template, store, seasons=SR.SEASON_KEYS: [
        SR._member(k.lower(), SR.SEASON_LABELS.get(k, k),
                   {0: {"processing": {"time_mean": "months"}}},
                   {"season": SR.SEASON_LABELS.get(k, k)}) for k in seasons]
    sd = SD.SeriesDialog(tpl, None)
    cols = sd.cols
    assert cols.all_btn.isCheckable() and cols.all_btn.isChecked(), "all ticked: All lit"
    cols._boxes[0].setChecked(False)
    assert not cols.all_btn.isChecked(), "one off: not lit"
    cols._boxes[0].setChecked(True)
    assert cols.all_btn.isChecked(), "ticked one by one: lit again"
    cols._tick_all(False)
    assert not cols.all_btn.isChecked()
    cols._tick_all(True)
    assert cols.all_btn.isChecked(), "All clicked: lit"

    # -- (5)-(11) the time-series window ---------------------------------------------------
    from esdtools.core import point_series as PS  # noqa: E402
    from esdtools.ui.point_series_dialog import MembersDialog, PointSeriesDialog  # noqa: E402
    from esdtools.ui.widgets import Switch  # noqa: E402


    def _series(n=60, current=None):
        rng = np.random.default_rng(5)
        vals = 30 + 2 * rng.gumbel(size=n)
        x = np.arange(1960, 1960 + n, dtype=float)
        return PS.PointSeries(
            name="summer temperature", units="degC", lon=10.0, lat=50.0, index=(3, 4), x=x,
            labels=[f"JJA {int(y)}" for y in x], values=vals,
            current=int(np.argmax(vals)) if current is None else current,
            expected=np.full(n, 30.0), spread=np.full(n, 2.0), anomaly=vals - 30.0,
            kind="yearly", steps=[[i] for i in range(n)], compared="the mean of the years")


    pd = PointSeriesDialog()
    assert isinstance(pd.click_mode, Switch) and pd.click_mode.isChecked(), "a switch, on"
    assert pd.close_btn.text() == "Close" and pd.close_btn.styleSheet() == ST.DANGER_BUTTON
    s = _series()
    pd.show_series(s)
    # (9) the boxes in use, as a number (Auto's, in grey); 0 back to Auto.
    assert pd.bins.is_auto() and pd.bins.text() == str(pd.bin_count(60)), pd.bins.text()
    assert "0 sets it back to Auto" in pd.bins.toolTip()
    pd.bins.setText("12")
    pd.bins._commit()
    assert not pd.bins.is_auto() and pd.bin_count(60) == 12
    assert len(pd._hist[1]) == 12
    pd.bins.setText("0")
    pd.bins._commit()
    assert pd.bins.is_auto() and pd.bins.text() == str(pd.bin_count(60))
    # (10) the step on the map: on top, not cut off by the plot's edge.
    ax1 = pd._axes[0]
    marker = [ln for ln in ax1.lines if ln.get_label() == "the step on the map"][0]
    assert not marker.get_clip_on() and marker.get_zorder() >= 10
    # (11) the texts keep the tallest height they've needed.
    h = pd.sentence.minimumHeight()
    pd.set_current_step(3)
    assert pd.sentence.minimumHeight() >= h
    # (6) Return periods… lit while its window is open, and a second click closes it.
    rp = pd.toggle_return_periods()
    assert rp is not None and rp.isVisible() and pd.returns_btn.property("lit")
    assert pd.returns_btn.styleSheet() == ST.ghost_qss(checked=True)
    assert pd.toggle_return_periods() is None and not pd.returns_btn.property("lit")
    rp = pd.show_return_periods()
    rp.close()
    rp.hideEvent(None)                         # (Qt sends it when the window closes)
    assert not pd.returns_btn.property("lit"), "closed by its own button: not lit"
    # (7) the return-period window: a red Close; (12) its legend under the plot.
    assert rp.close_btn.text() == "Close" and rp.close_btn.styleSheet() == ST.DANGER_BUTTON
    rp.show_series(s)
    ax = rp.figure.axes[0]
    assert ax.get_legend() is None and rp.figure.legends, "the legend in its own strip"
    leg = rp.figure.legends[0]
    texts = [t.get_text() for t in leg.get_texts()]
    assert any("about every" in t or "19" in t for t in texts), texts
    assert ax.get_position().y0 > 0.1, "room kept for the legend under the plot"
    # (8) a bar's list: a red Close.
    md = MembersDialog()
    assert md.close_btn.text() == "Close" and md.close_btn.styleSheet() == ST.DANGER_BUTTON

    # -- (13) Drawing order: the stack, ▲ / ▼ ---------------------------------------------
    import test_slicing as TS  # noqa: E402


    class _NowJobs:
        def submit(self, fn, on_done, background=False):
            if background:
                return
            try:
                result, error = fn(), None
            except Exception as exc:              # noqa: BLE001
                result, error = None, exc
            on_done(result, error)

        def call(self, fn):
            return fn()

        def drop_background(self):
            return 0


    @TS.with_xr
    def drawing_order():
        from esdtools.tools.plotter import plot_page
        store = TS._Store(TS._years3())
        layers = [dm.LayerSpec(name="Shading", path="f.nc", variable="tas", plot_type="filled"),
                  dm.LayerSpec(name="Lines", path="f.nc", variable="tas", plot_type="contour"),
                  dm.LayerSpec(name="Grid", path="f.nc", variable="tas", plot_type="gridded")]
        page = plot_page.PlotPage()
        page.jobs = _NowJobs()
        page.set_layers(layers, store)
        shading = next(p for p in page._panels if p.layer is layers[0])
        rows = page.stack_rows(shading)
        assert [r["name"] for r in rows] == ["Lines", "Grid", "Shading"], rows
        assert [r["this"] for r in rows] == [False, False, True]
        assert shading.stack_holder.isVisible() and shading.stack_list.count() == 3
        assert not shading.order_down.isEnabled() and shading.order_up.isEnabled()
        shading.moveRequested.emit(1)                  # ▲: over the gridded layer
        assert [r["name"] for r in page.stack_rows(shading)] == ["Lines", "Shading", "Grid"]
        assert all(s.settings.get("draw_order") == "manual" for s in layers), "every one Manual"
        assert shading.layer_order_seg.value() == "manual"
        shading.moveRequested.emit(1)                  # ▲ again: over the contour lines
        assert [r["name"] for r in page.stack_rows(shading)] == ["Shading", "Lines", "Grid"]
        assert not shading.order_up.isEnabled()
        assert not page.move_in_stack(shading, 1), "the top one: nowhere to go"
        # Another layer's tab shows the same stack, itself in bold.
        grid = next(p for p in page._panels if p.layer is layers[2])
        assert grid.stack_list.item(2).text().startswith("3.  Grid")
        assert grid.stack_list.item(2).font().bold()
        # Back to Automatic for one: where its kind goes again.
        shading._on_order_mode("auto")
        assert layers[0].settings["draw_order"] == "auto"
        # Manual chosen on the buttons: pinned where it is drawn now.
        grid._on_order_mode("manual")
        assert layers[2].settings["draw_order"] == "manual" and layers[2].settings["draw_z"]

        # The type chips at the top of a tab: Lines instead of Filled, drawn again.
        shading = next(p for p in page._panels if p.layer is layers[0])
        assert shading.type_chips.value() == "filled"
        styles = []
        page.layerStyleChanged.connect(styles.append)
        shading.type_chips.chips["contour"].clicked[bool].emit(False)
        assert layers[0].plot_type == "contour" and styles == [0]
        now = next(p for p in page._panels if p.layer is layers[0])
        assert now.kind == "contour" and now.type_chips.value() == "contour", "its tab anew"
        assert any(d.index == 0 and d.kind == "contour" for d in page._data)


    drawing_order()


def check_movie_resolution():
    """Pre-process's top bar has Copy pre-processing… and Reset; the Movie page sets its resolution in pixels or in dpi (kept in step); a box behind the reference arrow (fill, edge, edge width, padding) on a vector layer's tab; and behind a marker's label in the Overlays."""

    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402


    # -- (1) (2) Pre-process: Copy pre-processing… and Reset in the top bar ----------------
    @TS.with_xr
    def preprocess():
        from esdtools.app import preprocess_page as pp
        store = TS._Store(TS._years3())
        a = dm.LayerSpec(name="A", path="f.nc", variable="tas",
                         processing={"scale": 2.0, "anomaly": "time"})
        b = dm.LayerSpec(name="B", path="f.nc", variable="tas")
        page = pp.PreprocessPage(store)
        page.set_layers([a, b], 0)
        asked, changed = [], []
        page.copyStepsRequested.connect(asked.append)
        page.changed.connect(changed.append)
        assert "Copy pre-processing" in page.copy_steps_btn.text()
        page.copy_steps_btn.clicked[bool].emit(False)
        assert asked == [0], "for the layer shown"
        assert "Reset" in page.reset_top_btn.text()
        page.reset_top_btn.clicked[bool].emit(False)
        assert a.processing == {} and changed == [0], "every step taken off"


    preprocess()
    # The window takes the request (as Load Data's button does).
    from esdtools.app import pages  # noqa: E402
    src = open(pages.__file__).read()
    assert "copyStepsRequested.connect(w.copy_steps)" in src

    # -- (3) Movie: resolution in pixels or in dpi -----------------------------------------
    from esdtools.app import movie_page  # noqa: E402
    mp = movie_page.MoviePage()
    mp._screen_in = lambda: (10.0, 6.0)                 # the Plot page's figure, in inches
    mp.width_px.setValue(1500)
    mp._sync_dpi()                                      # (refresh() does it)
    assert mp.movie_dpi.value() == 150, "1500 px across 10 inches: 150 dpi"
    mp.res_unit.set_value("dpi")
    mp._show_res_unit()
    assert mp.movie_dpi.isVisible() and not mp.width_px.isVisible()
    mp.movie_dpi.setValue(300)
    mp.movie_dpi.valueChanged.emit(300)                 # (the stand-in's spin boxes don't)
    assert mp.width_px.value() == 3000, "300 dpi: 3000 px"
    mp.frames_dpi.setValue(200)
    mp.frames_dpi.valueChanged.emit(200)
    assert mp.frames_width.value() == 2000
    mp.res_unit.set_value("px")
    mp._show_res_unit()
    assert mp.width_px.isVisible() and not mp.movie_dpi.isVisible()

    # -- (4) a box behind the reference arrow -----------------------------------------------
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    vec = dm.LayerSpec(name="Wind", variable="u", v_variable="v", plot_type="vector")
    p = lp.LayerPanel(vec, "Wind", data=None)
    assert not p.key_box_chip.isChecked() and not p.key_box_fill.isEnabled()
    p.key_box_chip.toggled.emit(True)
    assert vec.settings["key_box"] is True and p.key_box_fill.isEnabled()
    p.key_box_width.setText("2")
    p.key_box_width._commit()
    p.key_box_pad.setText("6")
    p.key_box_pad._commit()
    assert vec.settings["key_box_edge_width"] == 2.0 and vec.settings["key_box_pad"] == 6.0
    s = mr.settings_for("vector", vec.settings)
    from esdtools.render.label_box import box_style  # noqa: E402
    assert box_style(s, "key") == {"facecolor": "#FFFFFF", "edgecolor": "#444444",
                                   "linewidth": 2.0, "pad": 6.0}

    # -- (5) a box behind a marker's label; (6) the extremes' values with tidy units -----------
    from esdtools.render import overlays as ov  # noqa: E402
    from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel  # noqa: E402
    op = OverlaysPanel()
    marker = ov.normalize({"kind": "marker", "points": [[10.0, 60.0]], "label": "31.2 m/s",
                           "value": 31.2, "value_units": "m s-1", "value_kind": "max"})
    op.set_items([marker])
    op.select(0)
    op._set("label_box", True)
    it = op.items()[0]
    assert it["label_box"] is True
    op._set("label_box_pad", 5.0)
    op._set("label_box_edge", "none")
    it = op.items()[0]
    assert it["label_box_pad"] == 5.0 and it["label_box_edge"] == "none"
    assert ov._label_box(it)["edgecolor"] == "none"
    from esdtools.core import extremes as ex  # noqa: E402
    assert ex.fmt(31.2, "m s-1") == "31.2 m/s"


def check_output_card():
    """The Movie page's Output card without empty notes taking room."""



    from esdtools.app import movie_page  # noqa: E402
    from esdtools.export import movie  # noqa: E402
    mp = movie_page.MoviePage()
    ok, _why = movie.available("mp4")
    assert mp.format_note.isVisible() == (not ok), "no note when MP4 can be made"
    mp.keep_frames.setChecked(False)
    mp._update_summary()
    assert not mp.frames_note.isVisible(), "PNGs not kept: no empty line"
    mp.keep_frames.setChecked(True)
    mp._update_summary()
    assert mp.frames_note.isVisible() and "PNG frames" in mp.frames_note.text()


common.checks(check_movies_detail_arrows, check_colorbar_pad_save_what, check_frames_like_figures, check_save_this_frame, check_movie_resolution, check_output_card, name="save and movies")
