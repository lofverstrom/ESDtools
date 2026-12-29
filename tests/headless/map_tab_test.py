"""The Map tab: titles' Insert buttons and drawing order, gridline labels, Fill from the layers, the gridline and day & night windows, Marked lines, the preset lines' button."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import sys  # noqa: E402
import re  # noqa: E402
import types  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F
from esdtools.ui import theme  # noqa: E402

theme.apply_theme("light")


def check_title_insert_and_order():
    from esdtools.core import map_bridge as mb
    mb.available = lambda: (True, "")
    from PySide6.QtCore import QEvent
    from esdtools.tools.plotter import plot_page
    from esdtools.render import overlays as ov
    page = plot_page.PlotPage()
    mp = page.map_panel
    edits = mp.title_edits
    filt = edits["left"]._cp_last_clicked
    class Ev:
        def __init__(s, t): s.t = t
        def type(s): return s.t
    print("FocusIn:", QEvent.FocusIn, "initial key", filt.key)
    edits["right"].setText("abc")                 # programmatic: must not move
    print("after setText right:", filt.key)
    filt.eventFilter(edits["center"], Ev(QEvent.FocusIn)); print("after focus center:", filt.key)
    filt.eventFilter(edits["left"], Ev(QEvent.MouseButtonPress)); print("after click left:", filt.key)
    edits["right"].type_and_finish("x"); print("after typing right:", filt.key)
    assert filt.key == "right"
    # order buttons
    page.map_panel.set_order_state({"lines": True, "fields": None})
    print("order active:", {k: "background: #" in b.styleSheet() and "transparent" not in b.styleSheet().split("}")[0] for k, b in mp.order_buttons.items()})
    print("page order state:", page._order_state())
    # smooth corners model
    it = ov.starter("polygon", 0, 0)
    it = ov.toggle_smooth(it, 1); print("smooth:", it["smooth"], "handles looks:", [h[3] for h in ov.handles(it) if h[0][0]=="pt"])
    it2 = ov.insert_node(it, 0, 1, 1); print("after insert:", it2["smooth"])
    it3 = ov.delete_node(it2, 0); print("after delete:", it3["smooth"])
    ln = ov.starter("line", 0, 0); print("line end smooth?", ov.can_smooth(ln, 0), ov.can_smooth(ln, 1))
    ln = ov.normalize(ov.set_all_smooth(ln, True)); print("line all:", ln["smooth"])
    print("outline pts:", len(ov.outline(ln)[0]))
    code = ov.helper_source(ov.needs([ln])) + ov.code_lines([ln])
    print([l for l in code if "smooth_corners(" in l][:2])
    # canvas toggle
    c = page.view.canvas
    op = page.overlay_panel
    op.add_kind.setCurrentIndex(op.add_kind.findData("polygon")); op._add_at_center()
    sel = c._ov_sel
    c._ov_node = 1
    item = c._ov_items[sel]
    c._start_drag(("pt", 1), tuple(item["points"][1]), F.QPoint(0, 0) if hasattr(F, "QPoint") else None)
    print("again flag:", c._ov_drag["again"])
    c._toggle_smooth(1); print("canvas toggled:", page._annotations[sel].get("smooth"))
    op._rebuild_editor(); print("table cols:", op.table.columnCount())
    op._all_smooth(True); print("all round:", page._annotations[sel]["smooth"])
    op._all_smooth(False); print("all sharp:", page._annotations[sel]["smooth"])


def check_gridline_labels_titles_cities():
    """Gridline labels on both edges, "Fill from layers" titles that follow the time bar, a readable cog by Save frames, Connect cities, Recenter, the interface zoom, Loop when stepping by hand, and "All" lit when everything shows (headless)."""

    import matplotlib.ticker as mticker  # noqa: E402
    from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
    from matplotlib.figure import Figure  # noqa: E402
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.maps import codegen as cg  # noqa: E402


    # -- (1) Longitudes labeled here on a full-width cylindrical map: both edges ---------
    def crs(name, lon_0):
        return type(name, (), {"proj4_params": {"lon_0": lon_0}})()


    assert cg._edge_meridian_lines(crs("Robinson", 180.0), 1.0, 0.0, "ax") == [], "curved edges"
    lines = cg._edge_meridian_lines(crs("PlateCarree", 180.0), 1.0, 0.0, "ax")
    compile("\n".join(lines), "<edge>", "exec")


    class MapCRS:
        """Plate Carrée centred on lon_0: x = lon - lon_0, wrapped to -180..180."""
        x_limits = (-180.0, 180.0)
        y_limits = (-90.0, 90.0)

        def __init__(self, lon_0):
            self.lon_0 = lon_0

        def transform_point(self, lon, lat, src):
            x = (lon - self.lon_0 + 180.0) % 360.0 - 180.0
            return x, lat


    fake = types.ModuleType("cartopy.mpl.ticker")
    fake.LongitudeFormatter = lambda: (lambda v: "0°" if v == 0 else "180°" if abs(v) == 180 else
                                       f"{abs(v):g}°{'E' if 0 < v < 180 else 'W' if v < 0 else ''}")
    saved = {k: sys.modules.get(k) for k in ("cartopy", "cartopy.mpl", "cartopy.mpl.ticker")}
    sys.modules.update({"cartopy": types.ModuleType("cartopy"),
                        "cartopy.mpl": types.ModuleType("cartopy.mpl"), "cartopy.mpl.ticker": fake})
    ccrs_stub = types.SimpleNamespace(PlateCarree=lambda: None)


    def run(lon_0, ticks, bottom=True, top=False, xlim=(-180.0, 180.0)):
        fig = Figure()
        FigureCanvasAgg(fig)
        ax = fig.add_subplot()
        ax.projection = MapCRS(lon_0)
        ax.set_xlim(*xlim)
        ax.set_ylim(-90, 90)
        gl = types.SimpleNamespace(xlocator=mticker.FixedLocator(ticks), xpadding=5, bottom_labels=bottom,
                                   top_labels=top, xlabel_style={"color": "#123456", "size": 9})
        exec("\n".join(lines), {"gl": gl, "ax": ax, "mticker": mticker, "np": np,  # noqa: S102
                                "ccrs": ccrs_stub})
        return ax, gl


    try:
        for lon_0 in (180.0, -180.0):
            ax, gl = run(lon_0, [-180, -120, -60, 0, 60, 120, 180], top=True)
            texts = sorted((round((t.xy[0] + 180) / 360, 4), t.xy[1], t.get_text())
                           for t in ax.texts)
            edges = [t for t in texts if t[0] in (0.0, 1.0)]
            assert sorted(edges) == [(0.0, -90, "0°"), (0.0, 90, "0°"), (1.0, -90, "0°"),
                                     (1.0, 90, "0°")], (lon_0, edges)
            assert not gl.bottom_labels and not gl.top_labels, "Cartopy's own lon labels off"
            assert list(gl.xlocator.tick_values(0, 0)) == [-180, -120, -60, 0, 60, 120], \
                "the lines keep the same ticks (180 is -180)"
            middle = [t for t in texts if t[0] == 0.5 and t[1] == -90]
            assert middle and middle[0][2] == "180°", (lon_0, middle)
            assert ax.texts[0].get_color() == "#123456" and ax.texts[0].get_fontsize() == 9
        # Centred on 0: 180° on both edges, as before.
        ax, gl = run(0.0, [-180, -90, 0, 90, 180])
        edges = sorted((t.xy[0], t.get_text()) for t in ax.texts if abs(t.xy[0]) == 180)
        assert edges == [(-180.0, "180°"), (180.0, "180°")], edges
        # Zoomed out (the axes wider than the map): still both edges, at the map's.
        ax, gl = run(180.0, [-180, 0, 180], xlim=(-200.0, 200.0))
        assert sorted(t.xy[0] for t in ax.texts if t.get_text() == "0°") == [-180.0, 180.0]
        # Zoomed in (not the whole width): left to Cartopy.
        ax, gl = run(180.0, [-180, 0, 180], xlim=(-90.0, 90.0))
        assert not ax.texts and gl.bottom_labels
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


    # -- (5) Recenter ------------------------------------------------------------------------
    from esdtools.ui.maps import map_canvas as MC  # noqa: E402

    assert MC.recentered_offsets(1.0, 0.3, -0.2) == (0.0, 0.0), "whole map: centred"
    assert MC.recentered_offsets(0.8, 0.3, 0.1) == (0.0, 0.0)
    ox, oy = MC.recentered_offsets(2.0, 0.4, -0.1)
    assert abs(ox - 0.25) < 1e-12 and oy == -0.1, "zoomed: back just inside the map"
    assert MC.recentered_offsets(4.0, 0.1, 0.2) == (0.1, 0.2), "a region inside the map stays"


    # -- (6) Interface zoom -------------------------------------------------------------------
    from esdtools.ui import zoom  # noqa: E402

    assert zoom.step(100, 1) == 110 and zoom.step(110, 1) == 125 and zoom.step(200, 1) == 200
    assert zoom.step(100, -1) == 90 and zoom.step(80, -1) == 80 and zoom.step(150, 0) == 100
    assert zoom.step(117, 1) == 125 and zoom.step(117, -1) == 110
    assert zoom.clamp(500) == 200 and zoom.clamp("x") == 100
    store = {"z": 125}
    zoom.saved = lambda: store["z"]
    real_save = zoom.save
    zoom.save = lambda p: store.__setitem__("z", zoom.clamp(p)) or store["z"]
    os.environ.pop(zoom.ENV, None)
    assert zoom.apply_at_startup() == 125 and os.environ[zoom.ENV] == "1.25"
    zoom.for_restart()
    assert zoom.ENV not in os.environ, "the restarted run reads the preference again"
    os.environ[zoom.ENV] = "1.5"                       # set in the shell: wins
    assert zoom.apply_at_startup() == 150
    zoom.for_restart()
    assert os.environ[zoom.ENV] == "1.5"
    os.environ.pop(zoom.ENV, None)
    store["z"] = 100
    zoom.apply_at_startup()
    assert zoom.in_effect() == 100 and zoom.ENV not in os.environ, "100 %: nothing set"
    from esdtools.core import settings as prefs  # noqa: E402
    assert prefs.DEFAULTS["ui_zoom"] == 100 and "ui_zoom" in prefs._ALWAYS_KEPT


    # -- (3) The cog by Save frames: a drawn icon, readable --------------------------------
    from esdtools.app import time_bar as TB  # noqa: E402

    bar = TB.TimeBar()
    assert getattr(bar.setup_btn, "icon_name", "") == "settings" and bar.setup_btn.text() == ""
    fired = []
    bar.autosaveSetupRequested.connect(lambda: fired.append(1))
    bar.setup_btn.click()
    assert fired == [1]
    # -- (7) Loop: the step buttons go on past the ends ------------------------------------
    bar.show_position(9, 0, 9, 10, "2000-10")
    assert not bar.fwd_btn.isEnabled() and bar.back_btn.isEnabled()
    bar.loop_chip.setChecked(True)
    bar.loop_chip.toggled.emit(True)
    assert bar.fwd_btn.isEnabled() and bar.fwd_n_btn.isEnabled(), "Loop: ▶ at the last step"
    bar.show_position(0, 0, 9, 10, "2000-01")
    assert bar.back_btn.isEnabled() and not bar.first_btn.isEnabled()
    bar.loop_chip.setChecked(False)
    bar.loop_chip.toggled.emit(False)
    assert not bar.back_btn.isEnabled()


    # -- the Plot page: (7) stepping wraps, (2) titles, (8) All lit ------------------------
    from esdtools.tools.plotter import plot_page  # noqa: E402

    page = plot_page.PlotPage()
    lat = np.linspace(-60, 60, 7)
    lon = np.linspace(0, 330, 12)
    specs = [dm.LayerSpec(name=n, plot_type="filled") for n in ("A", "B")]
    datas = [mr.LayerData(index=i, kind="filled", name=n, lon=lon, lat=lat,
                          z=np.zeros((7, 12)), label=f"{n} label", when="2000-01-16",
                          settings=mr.settings_for("filled", s.settings))
             for i, (n, s) in enumerate(zip("AB", specs, strict=True))]
    page._show_layers(specs, None, datas, [])
    assert getattr(page._all_btn, "lit", False), "everything shown: All lit"
    page.set_layer_visible(1, False)
    assert not page._all_btn.lit and not page._none_btn.lit
    page.set_layer_visible(0, False)
    assert page._none_btn.lit, "every layer hidden: None lit"
    page.set_all_visible(True)
    assert page._all_btn.lit and not page._none_btn.lit
    page.set_map_visible(False)
    assert not page._all_btn.lit, "the map hidden: not everything"
    page.set_map_visible(True)
    assert page._all_btn.lit

    # Stepping past the last step with Loop on: back to the first (and the other way).
    T = plot_page.timeline
    real = (T.apply_delta, T.lead, T.step_range)
    jumps = []
    try:
        page._store = object()
        page._times = lambda: []
        T.apply_delta = lambda layers, times, delta: 0
        T.lead = lambda times: types.SimpleNamespace(index=9)
        T.step_range = lambda times: (-9, 0)
        page.jump_time = lambda i: jumps.append(i)
        page.time_bar.loop_chip.setChecked(True)
        page.step_time(1)
        page.step_time(-1)
        assert jumps == [0, 9], jumps
        page.time_bar.loop_chip.setChecked(False)
        page.step_time(1)
        assert jumps == [0, 9], "no Loop: stays at the end"
        # Fill from layers: the right title follows the time bar.
        got = {}
        page.map_panel = types.SimpleNamespace(set_titles=lambda **k: got.update(k))
        page._suggest_titles()
        assert got == {"left": "A label", "right": "{date} ({time})"}, got
        T.lead = lambda times: None                     # nothing moves: the date as it is
        page._suggest_titles()
        assert got["right"] == "2000-01-16"
    finally:
        T.apply_delta, T.lead, T.step_range = real
    from esdtools.core import timeline  # noqa: E402
    assert timeline.fill("{date} ({time})", {"date": "2000-01-16", "time": ""}) == "2000-01-16"
    assert timeline.fill("{date} ({time})", {"date": "2000-01-16", "time": "12:00"}) == \
        "2000-01-16 (12:00)"


    # -- (4) Connect cities -----------------------------------------------------------------
    from esdtools.maps import naturalearth  # noqa: E402
    from esdtools.tools.map_workspace import overlay_panel as OP  # noqa: E402
    from esdtools.ui import studio as studio_ui  # noqa: E402

    panel = OP.OverlaysPanel(studio_ui.studio())
    content = panel._content
    content["city_style"] = dict(content.get("city_style") or {}, names=["Oslo"])
    panel.sync_content(content)
    assert not panel.city_line_btn.isEnabled(), "one city: nothing to connect"
    content["city_style"]["names"] = ["Oslo", "Reykjavik", "Atlantis", "New York"]
    panel.sync_content(content)
    assert panel.city_line_btn.isEnabled()
    said = []
    panel.message.connect(said.append)
    places = {"oslo": ("Oslo", 10.75, 59.91), "reykjavik": ("Reykjavík", -21.9, 64.15),
              "new york": ("New York", -74.0, 40.7)}
    real_points = naturalearth.place_points
    naturalearth.place_points = lambda names, scale: (
        [places[naturalearth.fold(n)] for n in names if naturalearth.fold(n) in places],
        [n for n in names if naturalearth.fold(n) not in places])
    try:
        panel.city_great_switch.setChecked(True)
        panel._connect_cities()
        item = panel._items[-1]
        assert item["kind"] == "line" and item["great_circle"] is True
        assert [tuple(p) for p in item["points"]] == [(10.75, 59.91), (-21.9, 64.15), (-74.0, 40.7)]
        assert item["name"].startswith("Oslo – Reykjavík")
        assert "great-circle line through 3 cities" in said[-1] and "Atlantis" in said[-1]
        panel.city_great_switch.setChecked(False)
        panel._connect_cities()
        assert panel._items[-1]["great_circle"] is False and "straight" in said[-1]
    finally:
        naturalearth.place_points = real_points


    # -- (6) the window: Ctrl/⌘ + − 0, and the note offering a restart ---------------------
    from esdtools.app import window  # noqa: E402

    cp = window.MainWindow()
    store["z"] = 100
    zoom.APPLIED = 100
    cp.show_zoom_pending()
    assert not cp.zoom_bar.isVisible()
    plus = cp._zoom_shortcuts[1]                       # Ctrl+=
    plus.activated.emit()
    assert store["z"] == 110 and cp.zoom_bar.isVisible() and "110 %" in cp.zoom_label.text()
    cp._zoom_shortcuts[0].activated.emit()             # Ctrl++
    assert store["z"] == 125
    cp._zoom_shortcuts[3].activated.emit()             # Ctrl+0
    assert store["z"] == 100 and not cp.zoom_bar.isVisible(), "back to the zoom in use"
    cp._zoom_shortcuts[2].activated.emit()             # Ctrl+-
    assert store["z"] == 90 and cp.zoom_bar.isVisible()
    cp.zoom_keep_btn.click()
    assert store["z"] == 100 and not cp.zoom_bar.isVisible()
    zoom.save = real_save



def check_label_room_layer_list():
    """Room on the map's right for the last gridline label, the layer list at most 4 lines and at the bottom, the status bar in the sidebar's colors, scipy listed, Make movie / Export and Cancel buttons, and the code window's background (headless)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.render import figure  # noqa: E402

    # -- (1) Room for the last longitude label, and a little air on the right ------------
    def margins(sides):
        cg = types.SimpleNamespace(label_spec=lambda c: {"size": 8, "sides": sides})
        return figure._margins({"content": {"gridlines": True, "labels": True}}, {}, cg)


    m = margins({"left": True, "right": False, "top": False, "bottom": True})
    half = 8 * 0.62 * 5 / 2 + 4
    assert m["right"] >= half > 0, "the 180° at the bottom right needs half its width"
    assert m["left"] >= 8 * 0.62 * 6 + 8
    m = margins({"left": False, "right": False, "top": False, "bottom": False})
    assert m["left"] == m["right"] == 0.0
    assert figure.RIGHT_AIR > 0


    # -- (2) The layer list: 4 lines at most, under the status line ----------------------
    from esdtools.tools.plotter import plot_page  # noqa: E402

    page = plot_page.PlotPage()
    assert getattr(page, "_status_placed", False), "status line placed under the time bar"
    heights = []
    page.layer_info_scroll.setFixedHeight = heights.append
    lat, lon = np.linspace(-60, 60, 7), np.linspace(0, 330, 12)
    specs = [dm.LayerSpec(name=f"L{i}", plot_type="filled") for i in range(5)]
    datas = [mr.LayerData(index=i, kind="filled", name=f"L{i}", lon=lon, lat=lat,
                          z=np.zeros((7, 12)), settings=mr.settings_for("filled", s.settings))
             for i, s in enumerate(specs)]
    page._show_layers(specs, None, datas, [])
    line = page._layer_info_line_h()
    assert heights[-1] == 4 * line + 4 < 5 * line, (heights, line)

    # -- (2iii) The window's status bar in the sidebar's colors -------------------------
    qss = theme.build_qss() if hasattr(theme, "build_qss") else ""
    assert "QStatusBar" in qss and theme.SIDEBAR_BOTTOM.lower() in qss.lower(), "dark status bar"

    # -- (3) scipy listed ------------------------------------------------------------------
    from esdtools.core import requirements  # noqa: E402  (About's list)
    assert "scipy" in [name for name, _o, _w in requirements.CORE]
    assert "scipy" in open(os.path.join(ROOT, "requirements.txt")).read()

    # -- (4) and (5) the buttons -----------------------------------------------------------
    from esdtools.app import export_page, movie_page  # noqa: E402
    from esdtools.ui import widgets  # noqa: E402

    for P in (movie_page.MoviePage, export_page.ExportPage):
        p = P()
        assert isinstance(p.cancel_btn, widgets.DangerButton), "Cancel in red"
    assert movie_page.BUTTON_GAP >= 6

    # -- (6) the code window -----------------------------------------------------------------
    from esdtools.ui import studio_theme as ST  # noqa: E402

    assert "#121317" not in ST.CODE_VIEW and ST.FIELD in ST.CODE_VIEW
    src = common.page_source("plot", "tools/plotter")
    assert "Export the code…" in src



def check_label_gaps_tight_margins():
    """Latitude labels further from the map, Save figure's Custom resolution and Tight margins, and day & night On top (headless)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.maps import codegen as cg  # noqa: E402
    from esdtools.maps import figure_export as fx  # noqa: E402

    # -- (2) and (3) options ------------------------------------------------------------------
    o = fx.normalize_options({"dpi": 450, "tight": True})
    assert o["dpi"] == 450 and o["tight"] is True, "any resolution, and tight"
    assert fx.normalize_options({"dpi": 10})["dpi"] == fx.DPI_MIN
    assert fx.normalize_options({"dpi": 99999})["dpi"] == fx.DPI_MAX
    assert fx.normalize_options({})["tight"] is False

    # The dialog: compact dpi buttons with Custom and a box; Margins.
    from esdtools.ui import studio as studio_ui  # noqa: E402
    from esdtools.tools.map_workspace import workspace as W  # noqa: E402

    S = studio_ui.studio()
    dlg = W.make_save_dialog(S, S.cg.default_state(), 0.6, None, (10.0, 6.0))
    assert dlg.dpi_value() == 300 and not dlg.dpi_field.isEnabled()
    dlg.dpi_seg.set_value("custom")
    dlg._on_dpi_choice("custom")
    dlg.dpi_field.set_value(450.0)
    assert dlg.dpi_value() == 450 and dlg.dpi_field.isEnabled()
    assert dlg.current_options()["dpi"] == 450
    dlg.margin_seg.set_value(True)
    dlg._refresh()
    assert dlg.current_options()["tight"] is True and "Tight" in dlg.note.text()
    dlg.format_seg.set_value("pdf")
    dlg._refresh()
    assert not dlg.dpi_field.isEnabled() and not dlg.dpi_seg.isEnabled(), "vector: no dpi"

    # -- (1) latitude labels further out ----------------------------------------------------
    state = cg.default_state("PlateCarree")
    state["content"]["gridlines"] = True
    state["content"]["labels"] = True
    crs = type("PlateCarree", (), {"proj4_params": {"lon_0": 0.0}, "x_limits": (-180, 180),
                                   "y_limits": (-90, 90)})()
    cg.pj.view_lonlat_box = lambda *a, **k: (-180.0, 180.0, -90.0, 90.0)
    lines = cg.body_lines(cg.normalize(state), crs, "ax")
    ls = cg.label_spec(cg.normalize(state)["content"])
    fmt = cg.pj.fmt_num
    assert f"gl.ypadding = {fmt(ls['pad_lat'])}" in lines and f"gl.xpadding = {fmt(ls['pad_lon'])}" in lines

    # -- (4) day & night on top -----------------------------------------------------------
    state["content"]["daynight"] = True
    state["content"]["night"] = {"when": "2026-06-21 12:00", "shade": 0.4}
    under = dict(state["content"]["night"], layer="under")
    low = "\n".join(cg._night_lines(cg.normalize(dict(state, content=dict(
        state["content"], night=under))), crs, "ax", 0, 1000))
    assert "zorder=1.4" in low
    # The default: over the shading, under contour lines and arrows.
    mid = "\n".join(cg._night_lines(cg.normalize(state), crs, "ax", 0, 1000))
    assert "zorder=1.9" in mid, mid
    state["content"]["night"]["top"] = True             # an old "On top"
    assert cg.night_spec(state["content"])["top"] is True
    assert cg.night_spec(state["content"])["layer"] == "arrows"
    top = "\n".join(cg._night_lines(cg.normalize(state), crs, "ax", 0, 1000))
    assert f"zorder={cg.NIGHT_TOP_ZORDER}" in top and cg.NIGHT_TOP_ZORDER > 4.0
    from esdtools.tools.map_workspace import overlay_panel as OP  # noqa: E402

    panel = OP.OverlaysPanel(S)
    got = []
    panel.contentChanged.connect(lambda p, v, c: got.append((p, v)))
    panel.sync_content(cg.normalize(state)["content"])
    assert panel.night_layer_seg.value() == "arrows" and panel.night_layer_seg.isEnabled()
    panel.night_layer_seg.changed.emit("lines")
    assert got[-1] == ("content", {"night.layer": "lines"})



def check_gridlines_window():
    """the Gridlines window without Marked lines (they are on the Map tab)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    # The Gridlines window has no Marked lines (they are on the Map tab).
    from esdtools.maps import codegen as cg  # noqa: E402
    from esdtools.ui.maps import dialogs as D  # noqa: E402
    dlg = D.GridLabelDialog(cg.default_content())
    assert not hasattr(dlg, "marked")


def check_marked_lines():
    """Marked lines on the Map tab (a list with a switch, color, width and pattern per line; add, presets, remove), Load projection and Load Colormap in the Studios' dark navy, and the Gridlines window wide enough for its buttons."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.maps import codegen as cg  # noqa: E402
    from esdtools.tools.map_workspace.workspace import MapWorkspace  # noqa: E402

    ws = MapWorkspace()
    mp = ws.map_panel
    ed = mp.marked


    def marked():
        return cg.grid_spec(mp.state()["content"])["marked"]


    assert marked() == [] and ed.empty.isVisible()
    ed.add("lat", 66.56)                                 # Presets > Arctic Circle
    assert [(m["axis"], m["value"], m["on"]) for m in marked()] == [("lat", 66.56, True)]
    assert len(ed._rows) == 1 and ed._rows[0]["chip"].text() == "Arctic Circle", \
        "the line is listed"
    assert not ed.empty.isVisible()
    # Switch it off: kept, not drawn; and on again.
    ed._rows[0]["chip"].toggled.emit(False)
    assert marked()[0]["on"] is False and len(marked()) == 1
    assert cg.marked_on(mp.state()["content"]) == []
    assert not ed._rows[0]["width"].isEnabled(), "its style is greyed out while off"
    ed._rows[0]["chip"].toggled.emit(True)
    assert marked()[0]["on"] is True
    # Its style.
    row = ed._rows[0]
    ed._set(0, "color", "#123456")
    ed._rows[0]["width"].valueEdited.emit(2.5)
    p = ed._rows[0]["pattern"]
    p.setCurrentIndex(p.findData("--"))
    m = marked()[0]
    assert (m["color"], m["width"], m["style"]) == ("#123456", 2.5, "--"), m
    assert ed._rows[0] is row, "a change of style keeps the row (no rebuild)"
    # Typed: a longitude; and a preset already there is switched on, not doubled.
    ed.axis.set_value("lon")
    ed.value.setText("-30")
    ed._add_typed()
    assert [(m["axis"], m["value"]) for m in marked()] == [("lat", 66.56), ("lon", -30.0)]
    assert marked()[1]["color"] == "#123456", "a new line looks like the last one"
    ed._rows[0]["chip"].toggled.emit(False)
    ed.add("lat", 66.56)
    assert len(marked()) == 2 and marked()[0]["on"] is True
    ed.axis.set_value("lat")
    ed.value.setText("95")                                # not a latitude: nothing added
    ed._add_typed()
    assert len(marked()) == 2
    # Remove.
    ed._remove(0)
    assert [(m["axis"], m["value"]) for m in marked()] == [("lon", -30.0)]
    assert len(ed._rows) == 1 and ed._rows[0]["chip"].text() == "30°W"
    # Reset of the gridlines keeps them.
    mp._reset_grid_labels()
    assert len(marked()) == 1

    dark = theme.DARK_BUTTON
    from esdtools.tools.map_workspace import map_panel as MP  # noqa: E402
    src = open(MP.__file__, encoding="utf-8").read()
    assert 'C.dark_button("Load ▾"' in src
    # Load ▾: the saved views, then a projection from a file.
    opened, loaded = [], []
    from PySide6 import QtWidgets as _QW
    _QW.QFileDialog.getOpenFileName = staticmethod(lambda *a, **k: ("", ""))   # (Cancel)
    mp.views_source = lambda: [("Arctic", lambda: opened.append("Arctic"))]
    mp.loadMapRequested.connect(lambda: loaded.append(1))
    mp._fill_load_menu()
    acts = mp.load_menu.actions()
    texts = [a.text().strip() for a in acts]
    assert texts[:2] == ["Saved views", "Arctic"] and texts[-1] == "Projection from a file…"
    acts[1].triggered.emit(False)
    acts[-1].triggered.emit(False)
    assert opened == ["Arctic"] and loaded == [1]
    mp.views_source = None
    mp._fill_load_menu()
    assert "None saved yet" in [a.text().strip() for a in mp.load_menu.actions()]
    from esdtools.tools.plotter import layer_colormap as LC  # noqa: E402
    assert 'C.dark_button("Load colormap"' in open(LC.__file__, encoding="utf-8").read()
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    panel = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "label")
    loads = [b for b in panel.findChildren(F.QPushButton) if "Load colormap" in b.text()] \
        if hasattr(panel, "findChildren") else []
    for b in loads:
        assert dark in b.styleSheet()

    from esdtools.ui.maps import dialogs as D  # noqa: E402
    dlg = D.GridLabelDialog(cg.default_content())
    assert dlg.minimumWidth() >= 1040


def check_preset_line_button():
    """"Add a preset line" drawn as a drop-down; Load Data's path on a row of its own with Browse… under it, and its Timestep list typed in; Pre-process's from and to as Load Data's Timestep (a list and a Step box); the mask's File list wide, Anomaly's Variable as the Mask's; the units listed under headings."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.ui import widgets as W  # noqa: E402

    # -- (1) the preset lines' button --------------------------------------------------------
    from esdtools.ui.maps import marked_lines as ML  # noqa: E402
    btn = ML.presets_button(lambda axis, value: None)
    # (words and arrow are labels: the words set in as a drop-down's text.)
    assert btn.text() == "" and btn.text_label.text() == ML.PRESET_TEXT
    assert ML.PRESET_TEXT_INSET >= 12 and btn.arrow_label is not None
    assert "image: none" in btn.styleSheet(), "Qt's own indicator hidden"

    # -- (2, 3) Load Data -----------------------------------------------------------------------
    src = common.page_source("load")   # (the page and its parts)
    assert 'GhostButton("Browse", "folder")' in src and "self.time_combo = StepCombo()" in src

    # -- (4) from / to: a list and a Step box -----------------------------------------------------
    p = W.StepPicker()
    got = []
    p.currentIndexChanged.connect(got.append)
    p.addItems([f"Step {i + 1} – {2000 + i // 12}-{i % 12 + 1:02d}" for i in range(1200)])
    p.setCurrentIndex(4)
    assert got == [4] and p.spin.value() == 5 and p.combo.currentIndex() == 4
    p.spin.setValue(1000)                                  # the Step box moves the list
    p.spin.valueChanged.emit(1000)                         # (the stand-in Qt doesn't emit)
    assert p.combo.currentIndex() == 999 and got[-1] == 999
    p.combo.jump("2050-02")                                # typed: the Step box follows
    assert p.spin.value() == 602 and got[-1] == 601
    p.blockSignals(True)
    p.setCurrentIndex(0)
    p.blockSignals(False)
    assert got[-1] == 601 and p.spin.value() == 1, "quiet while blocked"
    store = TS._Store(TS._years3())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    page = pp.PreprocessPage(store)
    page.set_layers([layer], 0)
    for box in (page.tmean_start, page.tmean_stop, page.anom_start, page.anom_stop):
        assert isinstance(box, W.StepPicker) and box.count() == 36
    page._put("time_mean", "range")
    page.tmean_stop.spin.setValue(20)
    page.tmean_stop.spin.valueChanged.emit(20)
    assert layer.processing["time_mean_stop"] == 19

    # -- (5, 6, 7) ------------------------------------------------------------------------------
    psrc = common.page_source("preprocess")   # (the page and its parts)
    assert "grid.addWidget(self.mask_file, 0, 1, 1, 3)" in psrc
    assert "self.ref_var.setMaximumWidth(MASK_COMBO_MAX_W)" in psrc
    # Headings: rows with no text and no unit of their own (the stand-in Qt keeps one
    # data value per row, so their heading text can't be read back here).
    heads = [i for i in range(page.src_combo.count())
             if page.src_combo.itemText(i) == "" and not page.src_combo.itemData(i)]
    assert len(heads) >= 5, heads
    assert "add_group_header(self.src_combo" in psrc and "group_delegate(self.src_combo)" in psrc
    i = page.src_combo.findData("degC")
    assert i > 0 and page.src_combo.itemText(i) and "·" not in page.src_combo.itemText(i)


def check_preset_words_weights():
    """the preset lines' words set in as a drop-down's text; the time mean's anomaly with Weights (length of each step, or equal); one citation, Plot Studio's, everywhere."""

    import test_slicing as TS  # noqa: E402
    from esdtools.app import preprocess_page as pp  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import preprocess as P  # noqa: E402

    # -- (2) weights for the time mean's anomaly -------------------------------------------
    assert P.settings({})["anom_weights"] == "length"
    page = pp.PreprocessPage(TS._Store(TS._years3()))
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=14)
    page.set_layers([layer], 0)
    page._put("anomaly", "time")
    assert page.anom_weights_row.isVisible() and page.anom_weights.value() == "length"
    assert "weighed by its length" in page.anom_note.text()
    page._put("anom_weights", "equal")
    assert layer.processing["anom_weights"] == "equal"
    assert "weighing the same" in page.anom_note.text()
    page._put("anomaly", "monthly")
    assert page.anom_weights_row.isVisible()          # (the climatologies too)

    # -- (3) one citation -------------------------------------------------------------------
    from esdtools.core import citation as cp  # noqa: E402
    from esdtools.maps import citation as ps  # noqa: E402
    assert len(cp.all_entries()) == 1 and cp.all_entries()[0][0] == "ESD tools"
    assert ps.citation_apa() == cp.apa() and ps.citation_bibtex() == cp.bibtex()
    cms = common.colormap_modes_source()   # (mode_*.py: what was modes.py)
    assert "return _cp().apa()" in cms and "return _cp().bibtex()" in cms
    assert cp.apa() == ("Lofverstrom, M. (2026). ESD tools (Version 1.1.0) [Computer "
                        "software]. Zenodo. https://doi.org/10.5281/zenodo.25507637")
    assert "doi       = {10.5281/zenodo.25507637}" in cp.bibtex()
    assert "Projection Studio" not in cp.apa()
    assert "esdtools" in cp.bibtex().split(",")[0]
    assert not hasattr(cp, "LIBRARIES") and not hasattr(cp, "COMPANIONS")
    src_root = os.path.join(ROOT, "src", "esdtools")
    for folder, _dirs, files in os.walk(src_root):
        for name in files:
            if name.endswith(".py") and os.path.join(folder, name) != os.path.join(
                    src_root, "core", "citation.py"):
                text = open(os.path.join(folder, name), encoding="utf-8").read()
                assert "[Computer software]" not in text, f"{name}: a citation of its own"
                assert not re.search(r"@software\{", text), f"{name}: a BibTeX entry of its own"



def check_circular_map():
    """A polar stereographic map as a circle: the Map tab's switch (only for
    those projections), the circle in the map's own code."""
    from esdtools.maps import codegen as cg
    from esdtools.tools.map_workspace import map_panel as MP
    mp = MP.MapPanel()
    st = cg.default_state("NorthPolarStereo")
    mp.set_state(st) if hasattr(mp, "set_state") else None
    st = cg.normalize(dict(st, content=dict(st["content"], circular=True)))
    assert cg.is_circular(st)
    assert not cg.is_circular(cg.normalize(dict(cg.default_state("PlateCarree"),
                                                 content=dict(st["content"]))))
    import types
    got = {}
    ax = types.SimpleNamespace(get_xlim=lambda: (-1, 1), get_ylim=lambda: (-2, 2),
                               transData="data",
                               set_boundary=lambda p, transform: got.update(p=p, t=transform))
    exec("\n".join(cg.circle_lines("ax")), {"ax": ax})  # noqa: S102
    v = got["p"].vertices
    assert abs(v[:, 0].max() - 1.0) < 1e-9 and abs(v[:, 1].max() - 1.0) < 1e-9, "round"
    # View › Shape › Circle: any projection now.
    pc = cg.normalize(dict(cg.default_state("PlateCarree"),
                           content=dict(st["content"], circular=False,
                                        edge={"shape": "circle"})))
    assert cg.is_circular(pc) and not cg.is_wedge(pc)
    states = []
    mp.stateChanged.connect(states.append)
    mp.shape_seg._pick("circle")
    assert cg.edge_spec(states[-1]["content"])["shape"] == "circle"
    assert mp.shape_seg.value() == "circle"


def check_plot_background_card():
    """PLOT BACKGROUND, the Map tab's last card: the figure's color round the
    map (content edge figure_color), its chip laid out as Map content's
    Coastlines chip (a third of the card's width), Reset back to the style's."""
    from esdtools.core import map_bridge as mb
    mb.available = lambda: (True, "")
    from esdtools.tools.plotter import plot_page
    mp = plot_page.PlotPage().map_panel
    sw = mp.background_swatch
    coast = mp.line_rows["coastlines"][0]
    assert type(sw) is type(coast), "the same kind of chip"
    import inspect
    src = inspect.getsource(type(mp)._build_background_card)
    coast_src = inspect.getsource(type(mp)._line_widgets) + \
        inspect.getsource(type(mp)._add_line_rows)
    for line in ("C.ColorSwatch(30)", "sw.setMinimumWidth(0)",
                 "sw.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)",
                 "grid = self._thirds()", "grid.addWidget(sw, 0, 0)"):
        assert line in src and line in coast_src, line
    mp._set_edge(figure_color="#0B0C0F")
    assert mp.state()["content"]["edge"]["figure_color"] == "#0B0C0F"
    mp._set_edge(figure_color=None)
    assert mp.state()["content"]["edge"]["figure_color"] is None


common.checks(check_plot_background_card, check_circular_map, check_title_insert_and_order, check_gridline_labels_titles_cities, check_label_room_layer_list, check_label_gaps_tight_margins, check_gridlines_window, check_marked_lines, check_preset_line_button, check_preset_words_weights, name="map tab")
