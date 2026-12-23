"""The Multi-panel page: panels in a grid and moved freely, series of figures (members, two-way, differences), saving each, nudging with the keys."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import tempfile  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F


def check_figure_page():
    """Gridline label gaps (one per axis), the "not ready" window's buttons, Save figure's resolution row and red Cancel, and the Figure page (panels, layout, preview, save, kept with a plot) (headless)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.maps import codegen as cg  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402

    # -- (1) label gaps ----------------------------------------------------------------------
    ls = cg.label_spec({"label_style": {"pad_lon": 3, "pad_lat": 99}})
    assert ls["pad_lon"] == 3.0 and ls["pad_lat"] == cg.LABEL_PAD_MAX
    assert cg.DEFAULT_CONTENT["label_style"]["pad_lat"] < 9, "less than last round's 9"
    from esdtools.ui.maps import dialogs as D  # noqa: E402

    content = cg.default_content()
    dlg = D.GridLabelDialog(content)
    got = []
    dlg.changed.connect(lambda path, v, c: got.append((path, v)))
    dlg.pad_lat.committed.emit(4.0)
    assert got[-1][0] == "label_style" and got[-1][1]["pad_lat"] == 4.0
    dlg.pad_lon.committed.emit(7.5)
    assert got[-1][1]["pad_lon"] == 7.5

    # -- (3) and (4) Save figure: the resolution row, red Cancel -----------------------------
    from esdtools.ui import studio as studio_ui  # noqa: E402
    from esdtools.tools.map_workspace import workspace as W  # noqa: E402

    S = studio_ui.studio()
    sdlg = W.make_save_dialog(S, S.cg.default_state(), 0.6, None, (10.0, 6.0))
    assert sdlg.dpi_field.width() >= 116 or D._dpi_box_width(sdlg) >= 116
    assert "dpi" in sdlg.dpi_field.text()
    assert hasattr(sdlg, "cancel_btn")

    # -- (2) the "not ready" window's buttons fit ---------------------------------------
    from esdtools.ui import widgets  # noqa: E402


    class Btn:
        def __init__(self, text):
            self._t, self.min_w = text, 0

        def text(self):
            return self._t

        def font(self):
            from PySide6.QtGui import QFont
            return QFont()

        def setMinimumWidth(self, w):
            self.min_w = w


    class Box:
        def __init__(self):
            self.b = [Btn("Fix them first"), Btn("Plot the 2 ready layers")]
            self.qss = ""

        def buttons(self):
            return self.b

        def styleSheet(self):
            return self.qss

        def setStyleSheet(self, s):
            self.qss = s


    box = Box()
    widgets.fit_message_buttons(box)
    assert box.b[1].min_w > box.b[0].min_w > 0 and "min-width" in box.qss

    # -- (7) the Figure page ------------------------------------------------------------------
    from esdtools.app import figure_page as FP  # noqa: E402
    from esdtools.render import composer  # noqa: E402

    page = FP.FigurePage()
    assert page.empty_note.isVisible() if hasattr(page.empty_note, "isVisible") else True
    spec = dm.LayerSpec(name="T", plot_type="filled")
    panels = [composer.make_panel(f"P{i}", [spec], {}, {"titles": {"left": f"P{i}"}},
                                  aspect=0.5) for i in range(3)]
    for i, p in enumerate(panels):
        n = page.add_panel(p)
        assert n == i + 1
    lay = page.layout_
    assert lay.cols == 2 and lay.rows == 2, "a row added when the grid is full"
    assert lay.cells[:3] == [p["id"] for p in panels] and lay.cells[3] == ""
    assert len(page.cell_combos) == 4
    page.cell_combos[3].setCurrentIndex(page.cell_combos[3].findData(panels[0]["id"]))
    page._on_cell(3, page.cell_combos[3])
    assert page.layout_.cells[3] == panels[0]["id"], "a panel can go in two cells"
    page.remove_panel(panels[0]["id"])
    assert panels[0]["id"] not in page.layout_.cells and len(page.panels) == 2
    page._rename(panels[1]["id"], "Winter")
    assert page.panels[panels[1]["id"]]["name"] == "Winter"
    # Kept and restored (with a plot file).
    state = page.state()
    page2 = FP.FigurePage()
    page2.set_state(state)
    assert page2.order == page.order and page2.layout_.cells == page.layout_.cells
    assert FP.FigurePage().state() is None, "nothing: nothing kept"
    # Preview and save: drawn by composer.save (here: a stand-in that writes a file).
    calls = []
    real_save = composer.save


    def fake_save(path, layout, panels_, store, **kw):
        calls.append((path, kw))
        open(path, "wb").write(b"x")
        return ["note"] if kw.get("fmt") == "pdf" else []


    composer.save = fake_save
    try:
        page.preview(wait=True)
        assert "first" in page.status.text.text() or "isn't available" in page.status.text.text()
        page.set_context(object())
        page.preview(wait=True)
        assert calls and calls[-1][1]["fmt"] == "png"
        out = os.path.join(tempfile.mkdtemp(), "fig")
        page.format.set_value("pdf")
        page.save(out, wait=True)
        assert calls[-1][0].endswith("fig.pdf") and "Saved" in page.status.text.text()
        assert "note" in page.status.text.text()
    finally:
        composer.save = real_save

    # The Plot page's panel, and the window adding it.
    from esdtools.tools.plotter import plot_page  # noqa: E402

    pp = plot_page.PlotPage()
    assert pp.panel_snapshot() is None, "no data: no panel"
    lat, lon = np.linspace(-60, 60, 7), np.linspace(0, 330, 12)
    d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=np.zeros((7, 12)),
                     label="temperature", when="2000-01-16",
                     settings=mr.settings_for("filled", spec.settings))
    pp._show_layers([spec], None, [d], [])
    snap = pp.panel_snapshot()
    assert snap is not None and snap["name"] == "temperature · 2000-01-16"
    assert snap["layers"][0]["name"] == "T" and "0" in snap["held"]

    # The window: Add to figure, the Figure page in the sidebar, kept with a plot.
    from esdtools.app import window  # noqa: E402

    cw = window.MainWindow()
    assert cw.page("figure") is not None
    cw.plot_page.panel_snapshot = lambda: composer.make_panel("X", [spec], {}, {})
    cw.add_to_figure()
    fpage = cw.page("figure")
    assert len(fpage.panels) == 1
    assert "figure" in cw.tool_states(), "kept with a saved plot"
    cw.plot_page.panel_snapshot = lambda: None
    cw.add_to_figure()
    assert len(fpage.panels) == 1



def check_popup_styles_remove_all():
    """the popup buttons' own style sheets, the Multi-panel page's name, Remove all, the "added" message on the map, and step 2 of the multi-panel figure (shared colorbar controls, outer-edge labels, Use these colors for all, a strict save) (headless)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402

    # -- (1) each popup button gets its own min-width (the app's QSS min-width wins
    # over setMinimumWidth, so that alone did nothing) --------------------------------------
    from esdtools.ui import widgets  # noqa: E402


    class Btn:
        def __init__(self, text):
            self._t, self.min_w, self.qss = text, 0, ""

        def text(self):
            return self._t

        def font(self):
            from PySide6.QtGui import QFont
            return QFont()

        def setMinimumWidth(self, w):
            self.min_w = w

        def setStyleSheet(self, s):
            self.qss = s


    class Box:
        def __init__(self):
            self.b = [Btn("Fix them first"), Btn("Plot the 2 ready layers")]
            self.qss = ""

        def buttons(self):
            return self.b

        def styleSheet(self):
            return self.qss

        def setStyleSheet(self, s):
            self.qss = s


    box = Box()
    widgets.fit_message_buttons(box)
    long_btn = box.b[1]
    assert "min-width" in long_btn.qss, "the width is in the button's own style sheet"
    qss_w = int(long_btn.qss.split("min-width:")[1].split("px")[0])
    short_w = int(box.b[0].qss.split("min-width:")[1].split("px")[0])
    assert qss_w > short_w > 84, (qss_w, short_w)
    assert "qt_msgbox_label" in box.qss and box.fit_width >= long_btn.fit_width + box.b[0].fit_width

    # -- (2) the sidebar says Multi-panel -----------------------------------------------------
    from esdtools.app import pages  # noqa: E402

    tool = next(t for t in pages.TOOLS if t.key == "figure") if hasattr(pages, "TOOLS") else None
    if tool is not None:
        assert tool.title == "Multi-panel", tool.title

    # -- (3) Remove all, and (5) step 2 on the page -------------------------------------------
    from esdtools.app import figure_page as FP  # noqa: E402
    from esdtools.render import composer  # noqa: E402

    page = FP.FigurePage()
    assert not page.remove_all_btn.isEnabled(), "nothing to remove"
    assert type(page.remove_all_btn).__name__ == "DangerButton", "red"
    spec = dm.LayerSpec(name="T", plot_type="filled")
    spec.settings["cmap"] = "RdBu_r"
    panels = [composer.make_panel(f"P{i}", [spec], {}, {}, aspect=0.5) for i in range(3)]
    panels[1]["layers"][0]["settings"]["cmap"] = "viridis"
    for p in panels:
        page.add_panel(p)
    assert page.remove_all_btn.isEnabled()
    # The shared-colorbar controls: off until "One, shared".
    assert not page.cbar_place.isEnabled() and not page.match_btn.isEnabled()
    page.cbar_mode.set_value("shared")
    page._on_layout_value()
    assert page.layout_.colorbars == "shared"
    assert page.cbar_place.isEnabled() and page.match_btn.isEnabled()
    page.cbar_place.set_value("right")
    page.outer_labels.setChecked(True)
    page._on_layout_value()
    assert page.layout_.shared_where == "right" and page.layout_.outer_labels
    # Colors from: every panel, and "first in the grid".
    assert page.cbar_source.count() == 4
    page.cbar_source.setCurrentIndex(page.cbar_source.findData(panels[2]["id"]))
    page._on_layout_value()
    assert page.layout_.shared_source == panels[2]["id"]
    assert composer.source_id(page.layout_, page.panels) == panels[2]["id"]
    # Use these colors for all.
    changed = page.match_colors()
    assert sorted(changed) == sorted([panels[0]["id"], panels[1]["id"]])
    assert page.panels[panels[1]["id"]]["layers"][0]["settings"]["cmap"] == "RdBu_r"
    assert "now use" in page.status.text.text()
    # Kept with a plot.
    page2 = FP.FigurePage()
    page2.set_state(page.state())
    lay2 = page2.layout_
    assert lay2.colorbars == "shared" and lay2.shared_where == "right" and lay2.outer_labels
    assert lay2.shared_source == panels[2]["id"]
    assert page2.cbar_source.currentData() == panels[2]["id"]
    assert page2.cbar_mode.value() == "shared" and page2.outer_labels.isChecked()
    # Save is strict: colors that differ stop it, said.
    real_save = composer.save
    seen = {}


    def fake_save(path, layout, panels_, store, **kw):
        seen.update(kw)
        raise composer.ColorsDiffer("One shared colorbar: P1 use other colors")


    composer.save = fake_save
    try:
        page.set_context(object())
        page.save(os.path.join(tempfile.mkdtemp(), "fig"), wait=True)
    finally:
        composer.save = real_save
    assert seen.get("strict") is True
    assert page.status.text.text().startswith("Not saved."), page.status.text.text()
    # Remove all (asked first: the question answered here).
    asked = []
    real_confirm = FP.confirm
    FP.confirm = lambda *a, **k: asked.append(a) or False
    try:
        page.remove_all()
        assert len(page.panels) == 3, "No: nothing removed"
        FP.confirm = lambda *a, **k: True
        page.remove_all()
    finally:
        FP.confirm = real_confirm
    assert asked and not page.panels and not page.order
    assert all(c == "" for c in page.layout_.cells)
    assert not page.remove_all_btn.isEnabled()
    assert "Removed all 3 panels" in page.status.text.text()

    # -- (4) the "added" message on the map ---------------------------------------------------
    from esdtools.app import window  # noqa: E402

    cw = window.MainWindow()
    cw.plot_page.panel_snapshot = lambda: composer.make_panel("X", [spec], {}, {})
    toasts = []
    view = getattr(cw.plot_page, "view", None)
    if view is not None and hasattr(view, "show_toast"):
        real_toast = view.show_toast
        view.show_toast = lambda text, ms=1800: (toasts.append((text, ms)), real_toast(text, ms))
        cw.add_to_figure()
        assert toasts and "multi-panel figure" in toasts[-1][0] and toasts[-1][1] <= 2500
        assert view.toast.text() == toasts[-1][0]
    else:
        cw.add_to_figure()
    assert len(cw.page("figure").panels) == 1



def check_step_three():
    """multi-panel step 3 on the Multi-panel page (headless): panels moved and resized in the preview, Back to the grid, text as on the Plot page, the project saved and opened, and the script export (export/figure_code.py is tested in tests/test_figure_code.py)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.app import figure_page as FP  # noqa: E402
    from esdtools.render import composer  # noqa: E402

    tmp = tempfile.mkdtemp()
    data = os.path.join(tmp, "t.nc")
    open(data, "wb").write(b"x")
    spec = dm.LayerSpec(name="T", plot_type="filled", path=data, variable="tas")
    page = FP.FigurePage()
    panels = [composer.make_panel(f"P{i}", [spec], {}, {}, aspect=0.5) for i in range(2)]
    for p in panels:
        page.add_panel(p)
    assert not page.reset_sizes_btn.isEnabled(), "all in the grid"

    # -- the preview canvas: panels picked up and moved, resized -------------------------
    calls = []
    real_save = composer.save


    def fake_save(path, layout, panels_, store, **kw):
        calls.append((layout, kw))
        open(path, "wb").write(b"x")
        return []


    composer.save = fake_save
    import time  # noqa: E402


    def settle():
        for _ in range(200):                       # the preview is drawn on a thread
            if not page._rendering:
                return
            time.sleep(0.02)


    try:
        page.set_context(object())
        lay = page.layout_
        W, H, items = composer.placement(lay, page.panels)
        canvas = page.preview_label
        canvas.resize(600, 400)

        class PM:                                  # the preview's picture: 500 px wide
            def width(self):
                return 500

            def height(self):
                return int(500 * H / W)

            def copy(self, *a):
                return self
        canvas.setPixmap = lambda pm: None
        canvas.set_grid(0.0)                       # (snapping to the grid: checked above)
        canvas.room = lambda: (500, 10000)         # the picture as drawn, not scaled to fit
        canvas.set_figure(PM(), W, H, items)
        k = 500 / W
        a, b = items
        ax, ay, aw, ah = canvas.box_pixels([a["x"], a["y"], a["w"], a["h"]])
        assert canvas.hit(ax + aw / 2, ay + ah / 2) == (canvas.items[0], "move")
        assert canvas.hit(ax + aw - 1, ay + ah - 1)[1] == "resize", "the corner"
        assert canvas.hit(ax + aw - 1, ay + ah / 2)[1] == "resize_w"
        assert canvas.hit(ax + aw / 2, ay + ah - 2)[1] == "resize_h"
        assert canvas.hit(ax - 30, ay - 30) == (None, "")
        got = []
        canvas.changed.connect(lambda key, box: got.append((key, box)))
        n = len(calls)
        # Panel a picked up and put under b.
        assert canvas.press(ax + aw / 2, ay + ah / 2)
        canvas.move(ax + aw / 2 + 0.25 * k * 0 + (b["x"] - a["x"]) * k, ay + ah / 2 + (ah + 30))
        canvas.release()
        assert got and got[0][0] == a["key"]
        box = got[0][1]
        assert abs(box[0] - b["x"]) < 1e-6 and abs(box[1] - (a["y"] + (ah + 30) / k)) < 1e-6
        settle()
        # The page (connected to changed): placed there, the preview drawn again.
        assert page.layout_.is_free() and page.reset_sizes_btn.isEnabled()
        assert page.layout_.boxes[a["key"]][:2] == box[:2]
        assert len(calls) > n and calls[-1][0].boxes == page.layout_.boxes
        # A click that doesn't move anything changes nothing.
        got.clear()
        canvas.press(ax + aw / 2, ay + ah / 2)
        canvas.release()
        assert not got
        # Resized from the corner: a panel keeps its shape.
        W, H, items = composer.placement(page.layout_, page.panels)
        canvas.set_figure(PM(), W, H, items)
        it = next(i for i in canvas.items if i["key"] == b["key"])
        bx, by, bw, bh = canvas.box_pixels([it["x"], it["y"], it["w"], it["h"]])
        canvas.press(bx + bw - 1, by + bh - 1)
        canvas.move(bx + bw - 1 - 40, by + bh - 1 - 40)
        canvas.release()
        key, box = got[-1]
        assert key == b["key"] and box[2] < it["w"]
        assert abs(box[3] / box[2] - it["h"] / it["w"]) < 1e-6, "same shape"
        settle()
        # Kept with a plot; back to the grid.
        p2 = FP.FigurePage()
        p2.set_state(page.state())
        assert p2.layout_.boxes == page.layout_.boxes and p2.reset_sizes_btn.isEnabled()
        boxes = dict(page.layout_.boxes)
        page.reset_sizes()
        settle()
        assert not page.layout_.is_free() and not page.reset_sizes_btn.isEnabled()
        page.layout_ = composer.Layout.from_dict(dict(page.layout_.to_dict(), arrange="free",
                                                      boxes=boxes))
        page._sync_sizes()
        # Text and lines: as on the Plot page, or at their size in points.
        assert page.layout_.text_size == "screen"
        page.text_size.set_value("points")
        page._on_layout_value()
        assert page.layout_.text_size == "points" and page.layout_.boxes == boxes
        page.text_size.set_value("screen")
        page._on_layout_value()

        # -- the project ------------------------------------------------------------------
        path = os.path.join(tmp, "fig")
        assert page.save_project(path)
        assert os.path.exists(path + ".esdfig")
        assert "Saved the project" in page.status.text.text()
        p3 = FP.FigurePage()
        assert not p3.save_project_btn.isEnabled()
        assert p3.open_project(path + ".esdfig")
        assert p3.order == page.order and p3.layout_.boxes == page.layout_.boxes
        assert p3.panels[p3.order[0]]["layers"][0]["path"] == data
        assert "Opened fig.esdfig (2 panels)" in p3.status.text.text()
        # Opening over panels asks first.
        real_confirm = FP.confirm
        FP.confirm = lambda *a, **k: False
        try:
            assert not p3.open_project(path + ".esdfig")
        finally:
            FP.confirm = real_confirm
        bad = os.path.join(tmp, "bad.esdfig")
        open(bad, "w").write("{}")
        assert not p3.open_project(bad, ask=False)
        assert "isn't a Plot Studio multi-panel figure" in p3.status.text.text()

        # -- the script ---------------------------------------------------------------------
        from esdtools.export import figure_code
        real_script = figure_code.figure_script
        seen = {}

        def fake_script(layout, panels_, store, project=None, app_version=""):
            seen.update(layout=layout, project=project, version=app_version)
            return "# the figure\n"
        figure_code.figure_script = fake_script
        try:
            out = os.path.join(tmp, "figure")
            page.export_script(out, wait=True)
            assert open(out + ".py").read() == "# the figure\n"
            assert seen["project"]["format"] == composer.PROJECT_FORMAT
            assert seen["layout"].boxes == page.layout_.boxes and seen["version"]
            assert page.status.text.text() == f"Exported {out}.py"

            def differ(*a, **k):
                raise composer.ColorsDiffer("One shared colorbar: P1 use other colors")
            figure_code.figure_script = differ
            page.export_script(out, wait=True)
            assert page.status.text.text().startswith("Not exported. One shared colorbar")
        finally:
            figure_code.figure_script = real_script
    finally:
        composer.save = real_save



def check_histogram_range_new_design():
    """the histogram's range, Colormap Studio's colormap kept whole, the sidebar's tooltips, and the Multi-panel page's new design (the figure to arrange in a big area with a grid, spacing across and down, letters by the trimmed panels, a panel updated in place)."""
    import time

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import stats  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402

    # -- (1) the histogram's range -----------------------------------------------------
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    rng = np.random.default_rng(1)
    z = rng.normal(10.0, 2.0, (20, 30))
    z[0, 0] = 400.0                                  # one far outlier
    lat, lon = np.linspace(-60, 60, 20), np.linspace(0, 348, 30)
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=z, units="K",
                     label="T [K]", settings=mr.settings_for("filled", {}))
    dlg = lp.LayerPanel(layer, "label", data=d)._show_numbers()
    s = dlg._summaries[0]
    assert dlg.x_range() == (s.min, s.max), "full range by default"
    assert dlg.range_lo.text() == stats.fmt(s.min) and dlg.range_hi.text() == stats.fmt(s.max)
    dlg.range_combo.setCurrentIndex(dlg.range_combo.findData("p2"))
    dlg._on_range_mode()
    lo, hi = dlg.x_range()
    assert (lo, hi) == (s.pct[2], s.pct[98]) and hi < 50, "the outlier left out"
    assert dlg.range_lo.text() == stats.fmt(lo), "the boxes show the ends in use"
    assert dlg.range_note.isVisible() and "left out" in dlg.range_note.text()
    assert abs(dlg.figure.axes[0].get_xlim()[1] - hi) < 1e-9
    dlg.range_combo.setCurrentIndex(dlg.range_combo.findData("s1"))
    dlg._on_range_mode()
    assert np.allclose(dlg.x_range(), (max(s.min, s.mean - s.std), s.mean + s.std)), \
        "never past the data"
    # Typing a number: Manual from then on (an empty box: the data's own end).
    dlg.range_lo.setText("5")
    dlg.range_hi.setText("")
    dlg._on_range_typed()
    assert dlg.range_combo.currentData() == "manual" and dlg.x_range() == (5.0, s.max)
    dlg.range_combo.setCurrentIndex(dlg.range_combo.findData("full"))
    dlg._on_range_mode()
    assert not dlg.range_note.isVisible()
    assert stats.x_range("s2", stats.Summary()) == (0.0, 1.0)

    # -- (2) Colormap Studio's colormap: boxes and their count kept -----------------------
    boxes = ["#FF0000", "#FFFF00", "#00FF00", "#0000FF", "#000000"]
    panel = lp.LayerPanel(layer, "label", data=d)
    part = panel
    part.set_studio_colormap({"name": "five", "colors": ["#FF0000", "#000000"],
                              "discrete": boxes, "n_levels": 5, "project": {"tabs": {}}})
    cm = panel.s["cmap"]
    assert cm["discrete"] == boxes and panel.s["n_levels"] == 5 and not panel.s["reverse"]
    # Reversed here, then applied again from the Studio: the flip stays.
    panel.s["reverse"] = True
    part.set_studio_colormap({"name": "five", "colors": ["#FF0000", "#000000"],
                              "discrete": boxes, "n_levels": 5})
    assert panel.s["reverse"] is True

    # -- (3) and (4) the sidebar's tooltips ----------------------------------------------
    from esdtools.ui import shell  # noqa: E402
    assert shell.nav_tooltip("Plot", "Draw it", False) == "Draw it"
    assert "Plot" in shell.nav_tooltip("Plot", "Draw it", True)
    from esdtools.app import window  # noqa: E402
    cw = window.MainWindow()
    for key in ("load", "preprocess", "plot", "figure", "movie", "export", "settings", "howto",
                "about", "cite"):
        btn = cw.nav[key]
        tip = btn.toolTip()
        assert tip and len(tip) > 15, (key, tip)
        assert not getattr(btn, "_status_tip", ""), "no status tip (it showed in a band below)"

    # -- (5) the Multi-panel page ---------------------------------------------------------
    from esdtools.app import figure_page as FP  # noqa: E402
    from esdtools.render import composer  # noqa: E402

    calls = []
    real_save = composer.save


    def fake_save(path, layout, panels_, store, **kw):
        calls.append((composer.Layout.from_dict(layout.to_dict()), kw))
        open(path, "wb").write(b"x")
        return []


    def settle(page):
        for _ in range(200):
            if not page._rendering:
                return
            time.sleep(0.02)


    composer.save = fake_save
    try:
        page = FP.FigurePage()
        page.set_context(object())
        spec = dm.LayerSpec(name="T", plot_type="filled")
        ps = [composer.make_panel(f"P{i}", [spec], {}, {}, aspect=0.5, screen_in=(10, 5))
              for i in range(3)]
        for p in ps:
            page.add_panel(p)
        # (ii) spacing across and down, (iii) where the letters go.
        page.gap_x.setValue(4.0)
        page.gap_y.setValue(6.0)
        page._on_layout_value()
        assert page.layout_.gap_x_mm == 4.0 and page.layout_.gap_y_mm == 6.0
        page.letter_place.set_value("left")
        page._on_layout_value()
        assert page.layout_.letter_place == "left"
        W, H, items = composer.placement(page.layout_, page.panels)
        a = items[0]
        assert a["letter"][2] == "right" and a["letter"][0] < a["x"], "left of the panel"
        page.letter_place.set_value("above")
        page._on_layout_value()
        # Changes redraw by themselves (a moment later).
        page._redraw_timer.timeout.emit() if hasattr(page._redraw_timer, "timeout") else None
        page._auto_preview()
        settle(page)
        assert calls and calls[-1][0].gap_y_mm == 6.0
        assert FP.PREVIEW_DPI_MIN <= calls[-1][1]["dpi"] <= FP.PREVIEW_DPI_MAX
        # (i) the grid: drawn over the figure, and what panels snap to.
        canvas = page.preview_label
        canvas.resize(800, 600)
        W, H, items = composer.placement(page.layout_, page.panels)

        class PM:
            def width(self):
                return 600

            def height(self):
                return int(600 * H / W)

            def copy(self, *a):
                return self

            def scaled(self, *a):
                return self
        canvas.setPixmap = lambda pm: None
        canvas.room = lambda: (600, 10000)
        canvas.set_figure(PM(), W, H, items)
        page.grid_switch.setChecked(True)
        page.grid_mm.setValue(5.0)
        page._on_grid_view()
        assert abs(canvas.grid - 5 / 25.4) < 1e-9
        xs, ys = canvas.grid_lines()
        k = 600 / W
        assert len(xs) >= 2 and abs((xs[1] - xs[0]) - 5 / 25.4 * k) < 1e-6
        it = canvas.items[0]
        bx, by, bw, bh = canvas.box_pixels([it["x"], it["y"], it["w"], it["h"]])
        got = []
        canvas.changed.connect(lambda key, box: got.append(box))
        canvas.press(bx + bw / 2, by + bh / 2)
        canvas.move(bx + bw / 2 + 0.33 * k, by + bh / 2 + 1.07 * k)
        canvas.release()
        box = got[-1]
        g = 5 / 25.4
        on_grid = lambda v: min(abs(v - round(v / g) * g), 1.0)   # noqa: E731
        assert on_grid(box[0]) < 1e-6 or on_grid(box[0] + box[2]) < 1e-6, box
        page.grid_switch.setChecked(False)
        page._on_grid_view()
        assert canvas.grid == 0.0 and canvas.grid_lines() == ([], [])
        settle(page)
        # (iv) a panel updated in place: same id, place and name; measured again.
        pid = ps[1]["id"]
        page._rename(pid, "Winter")
        page.panels[pid]["trim"] = [0.1, 0.1, 0.1, 0.1]
        cells = list(page.layout_.cells)
        new = composer.make_panel("New name", [spec], {"projection": "Robinson"}, {}, aspect=0.6)
        assert page.replace_panel(pid, new)
        assert page.layout_.cells == cells and page.panels[pid]["map"] == {"projection": "Robinson"}
        assert page.panels[pid]["name"] == "Winter" and "trim" not in page.panels[pid]
        assert page.order.count(pid) == 1 and len(page.panels) == 3
        assert page.panel_label(pid) == "(b)"
        assert not page.replace_panel("nope", new)
        # Kept and opened again exactly (no control echoing an old value back).
        p2 = FP.FigurePage()
        p2.set_state(page.state())
        for name in ("gap_x_mm", "gap_y_mm", "letter_place", "text_size", "letters", "letter_style"):
            assert getattr(p2.layout_, name) == getattr(page.layout_, name), name
        settle(page)
    finally:
        composer.save = real_save

    # The window: Open on the Plot page, then Update panel puts it back in place.
    fpage = cw.page("figure")
    cw.plot_page.panel_snapshot = lambda: composer.make_panel("X", [spec], {}, {})
    cw.add_to_figure()
    cw.add_to_figure()
    first, second = fpage.order
    cw.load_plot_state = lambda path: True
    cw.open_panel(fpage.panels[second])
    assert cw._editing_panel == second and fpage.editing == second
    assert cw.plot_page.update_panel_btn.isVisible()
    assert "(b)" in cw.plot_page.update_panel_btn.text()
    cw.plot_page.panel_snapshot = lambda: composer.make_panel(
        "Y", [spec], {"projection": "Mollweide"}, {})
    cw.update_figure_panel()
    assert fpage.order == [first, second] and len(fpage.panels) == 2, "replaced, not added"
    assert fpage.panels[second]["map"] == {"projection": "Mollweide"}
    # Removing it there: no more updating.
    fpage.remove_panel(second)
    assert cw._editing_panel == "" and not cw.plot_page.update_panel_btn.isVisible()



def check_series_phase_one():
    """figures in bulk, phase 1 (headless): a series kept on the Multi-panel page: its members added in an automatic grid, rebuilt in place from a changed template (a member changed on its own left as it is), kept with a saved plot and a project, and gone when its last member goes."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import series as SR  # noqa: E402
    from esdtools.app import figure_page as FP  # noqa: E402
    from esdtools.render import composer  # noqa: E402

    spec = dm.LayerSpec(name="T", path="/x/f.nc", variable="tas", plot_type="filled")
    tpl = composer.make_panel("Temperature", [spec], {}, {"titles": {"left": "Temp"}})
    members = [SR._member(k.lower(), SR.SEASON_LABELS.get(k, k),
                          {0: {"processing": {"time_mean": "months", "time_mean_months": m}}},
                          {"season": SR.SEASON_LABELS.get(k, k)})
               for k, m in (("DJF", [12, 1, 2]), ("MAM", [3, 4, 5]), ("JJA", [6, 7, 8]),
                            ("SON", [9, 10, 11]), ("ANN", list(range(1, 13))))]
    series = SR.make_series(tpl, "seasons", members)

    page = FP.FigurePage()
    ids = page.add_series(series)
    assert len(ids) == 5 and page.order == ids
    assert (page.layout_.rows, page.layout_.cols) == (2, 3), "an automatic grid"
    assert page.layout_.cells[:5] == ids
    assert page.series_of(ids[0])["id"] == series["id"]
    assert page.panels[ids[2]]["options"]["series_words"]["season"] == "JJA"

    # A member changed on its own (Open on the Plot page, then Update panel).
    own = composer.make_panel("X", [spec], {"projection": "Mollweide"}, {})
    page.replace_panel(ids[1], own)
    assert page.panels[ids[1]]["own"] and page.panels[ids[1]]["series"] == series["id"]
    # The template changed: every member rebuilt in place, but that one.
    new = SR.rebuild(series, dict(tpl, map={"projection": "Robinson"}))
    done = page.update_series(new)
    assert ids[1] not in done and len(done) == 4
    assert page.order == ids and page.layout_.cells[:5] == ids, "same places"
    assert page.panels[ids[0]]["map"] == {"projection": "Robinson"}
    assert page.panels[ids[1]]["map"] == {"projection": "Mollweide"}

    # Kept with a saved plot, and with a project.
    p2 = FP.FigurePage()
    p2.set_state(page.state())
    assert list(p2.series) == [series["id"]] and p2.order == ids
    assert p2.series[series["id"]]["template"]["map"] == {"projection": "Robinson"}
    path = os.path.join(tempfile.mkdtemp(), "fig")
    assert page.save_project(path)
    p3 = FP.FigurePage()
    assert p3.open_project(path + ".esdfig", ask=False)
    assert list(p3.series) == [series["id"]] and len(p3.series[series["id"]]["members"]) == 5

    # The last member gone: the series goes too.
    for pid in ids:
        page.remove_panel(pid)
    assert page.series == {}
    page.add_series(series)
    page.remove_all(ask=False)
    assert page.series == {}



def check_series_windows():
    """figures in bulk, phase 2 (headless): the windows (Make a series…, Members…, Save each as a file…), the Plot page's button, the window's flows (make a series, edit its template and Update all, change its members, a file per member) and the Multi-panel page's series group."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import series as SR  # noqa: E402
    from esdtools.render import composer  # noqa: E402
    from esdtools.app import series_dialog as SD  # noqa: E402
    from esdtools.app import figure_page as FP  # noqa: E402

    spec = dm.LayerSpec(name="T", path="/x/f.nc", variable="tas", plot_type="filled")
    tpl = composer.make_panel("Temperature", [spec], {}, {"titles": {"left": "Temp"}})


    def seasons(template, store, seasons=SR.SEASON_KEYS):
        return [SR._member(k.lower(), SR.SEASON_LABELS.get(k, k),
                           {0: {"processing": {"time_mean": "months"}}},
                           {"season": SR.SEASON_LABELS.get(k, k)}) for k in seasons]


    # No data here: what the plot allows, and its members, stood in for.
    SR.available = lambda template, store: {"months": "needs a layer with a monthly climatology",
                                            "seasons": "", "steps": "", "files": "",
                                            "levels": "needs a vertical dimension"}
    SR.season_members = seasons

    # -- the window: Make a series ----------------------------------------------------
    dlg = SD.SeriesDialog(tpl, None)
    keys = [dlg.cols.kind.itemData(i) for i in range(dlg.cols.kind.count())]
    assert keys == ["seasons", "steps", "files"], keys
    assert "monthly climatology" in dlg.not_here.text()
    assert dlg.kind_key() == "seasons"
    assert [b.text() for b in dlg.cols._boxes] == ["DJF", "MAM", "JJA", "SON", "Annual"]
    assert all(b.isChecked() for b in dlg.cols._boxes)
    assert dlg.estimate.text().startswith("5 panels")
    dlg.cols._boxes[4].setChecked(False)
    got = dlg.collect()
    assert [m["label"] for m in got["members"]] == ["DJF", "MAM", "JJA", "SON"]
    assert got["colors"] == "span" and got["label"] == "right" and got["output"] == "figure"
    assert not dlg.has_vectors
    dlg.cols._tick_all(False)
    try:
        dlg.collect()
    except SR.SeriesError as exc:
        assert "at least one" in str(exc)
    else:
        raise AssertionError("no members: refused")
    dlg.make()
    assert dlg.spec is None and dlg.problem.isVisible()
    # Files: the template's own file first, more added.
    dlg.cols.kind.setCurrentIndex(keys.index("files"))
    dlg.cols._fill_members()
    assert dlg.cols.files_list == ["/x/f.nc"]
    dlg.cols.add_files(["/x/run2.nc", "/x/f.nc", "/x/run3.nc"])
    assert dlg.cols.files_list == ["/x/f.nc", "/x/run2.nc", "/x/run3.nc"]
    got = dlg.collect()
    assert [m["label"] for m in got["members"]] == ["f", "run2", "run3"]
    dlg.cols._drop_file()
    assert len(dlg.collect()["members"]) == 2
    # Files as the output: a folder is needed.
    dlg.output.set_value("files")
    dlg._sync_output()
    assert dlg.files_box.isVisible()
    dlg.files_box.folder.setText("")
    try:
        dlg.collect()
    except SR.SeriesError as exc:
        assert "folder" in str(exc)
    else:
        raise AssertionError("no folder: refused")
    dlg.files_box.folder.setText("/tmp/out")
    got = dlg.collect()
    assert got["output"] == "files" and got["files"]["folder"] == "/tmp/out"
    assert got["files"]["pattern"] == SR.FILE_PATTERN and got["files"]["format"] == "png"

    # Members…: the kind fixed, the members it has ticked.
    series = SR.make_series(tpl, "seasons", seasons(tpl, None, ("DJF", "JJA")), colors="each")
    dlg = SD.SeriesDialog(series["template"], None, series=series)
    assert not dlg.cols.kind.isEnabled() and dlg.kind_key() == "seasons"
    assert [b.isChecked() for b in dlg.cols._boxes] == [True, False, True, False, False]
    assert dlg.colors.value() == "each" and not dlg.files_box.isVisible()
    assert dlg.collect()["output"] == "figure"

    # -- the Multi-panel page: a series group -------------------------------------------
    page = FP.FigurePage()
    page.add_panel(composer.make_panel("Alone", [spec], {}, {}))
    ids = page.add_series(series)
    heads = [page.rows_box.itemAt(i).widget() for i in range(page.rows_box.count())]
    kinds = [type(w).__name__ for w in heads]
    assert kinds == ["PanelRow", "SeriesHeader", "PanelRow", "PanelRow"], kinds
    head = heads[1]
    assert "2 panels" in head.info.text(), head.info.text()
    assert heads[2].member_note.isVisible() and "Member of" in heads[2].member_note.text()
    asked = []
    page.editSeriesRequested.connect(lambda sid: asked.append(("edit", sid)))
    page.seriesFilesRequested.connect(lambda sid: asked.append(("files", sid)))
    page.seriesMembersRequested.connect(lambda sid: asked.append(("members", sid)))
    head.edit_btn.clicked.emit()
    head.files_btn.clicked.emit()
    head.members_btn.clicked.emit()
    assert asked == [("edit", series["id"]), ("files", series["id"]),
                     ("members", series["id"])], asked
    head.name.setText("Seasons")
    head.name.editingFinished.emit()
    assert page.series[series["id"]]["name"] == "Seasons"
    # Other members: JJA out, MAM in (its panel added, JJA's gone).
    more = SR.with_members(page.series[series["id"]], seasons(tpl, None, ("DJF", "MAM")))
    page.set_series_members(more)
    assert [page.panels[p].get("member") or "" for p in page.order] == ["", "djf", "mam"]
    assert SR.panel_id(more, more["members"][0]) == ids[0], "kept its place"
    # Removing the series: its members go; the panel on its own stays.
    page.remove_series(series["id"], ask=False)
    assert len(page.panels) == 1 and not page.series

    # -- the window --------------------------------------------------------------------
    from esdtools.app import window  # noqa: E402
    cw = window.MainWindow()
    assert cw.plot_page.series_btn.text() == "Make a series"
    fpage = cw.page("figure")
    cw.plot_page.panel_snapshot = lambda: composer.make_panel("Temperature", [spec], {}, {})
    reads = []


    def fake_shared(series, store, progress=None, cancelled=None):
        reads.append(series["id"])
        return {"0": [250.0, 300.0]}, {}


    SR.shared_ranges = fake_shared
    spec_in = {"kind": "seasons", "members": seasons(tpl, None), "colors": "span",
               "arrows": "span", "label": "letter", "output": "figure"}
    made = cw.make_series(dict(spec_in), wait=True)
    assert made is not None and made["name"] == "tas (seasons)"
    assert reads == [made["id"]], "one color range for all, worked out once"
    sid = made["id"]
    assert sid in fpage.series and len(fpage.order) == 5
    assert (fpage.layout_.rows, fpage.layout_.cols) == (2, 3)
    first = fpage.panels[fpage.order[0]]
    assert first["held"] == {"0": [250.0, 300.0]} and first["letter_label"] == "DJF"

    # Each its own colors: nothing read first.
    reads.clear()
    other = cw.make_series(dict(spec_in, colors="each", output="figure",
                                members=seasons(tpl, None, ("DJF",))), wait=True)
    assert reads == [] and other["held"] == {}
    fpage.remove_series(other["id"], ask=False)

    # Edit template, then Update all: every member made again in its place.
    loaded = []
    cw._load_panel = lambda panel: loaded.append(panel) or True
    cw.open_series_template(sid)
    assert loaded and loaded[0]["name"] == "Temperature" and cw._editing_series == sid
    assert fpage.editing_series == sid
    btn = cw.plot_page.update_panel_btn
    assert btn.isVisible() and btn.text() == "⟳ Update all (5)", btn.text()
    order = list(fpage.order)
    cw.plot_page.panel_snapshot = lambda: composer.make_panel(
        "Temperature", [spec], {"projection": "Robinson"}, {})
    cw.update_figure_panel = cw.update_figure_panel     # (the Plot page's button)
    reads.clear()
    real_job = cw._series_job
    cw._series_job = lambda title, fn, done, wait=False: real_job(title, fn, done, True)
    cw.update_figure_panel()
    assert reads == [sid], "the range worked out again"
    assert fpage.order == order and all(fpage.panels[p]["map"] == {"projection": "Robinson"}
                                        for p in order)
    assert fpage.series[sid]["template"]["map"] == {"projection": "Robinson"}
    # Opening a single panel ends editing the series.
    cw.open_panel(fpage.panels[order[0]])
    assert cw._editing_series == "" and fpage.editing_series == ""
    assert btn.text().startswith("⟳ Update panel")
    cw.set_editing_panel("")

    # Members…: two left.
    reads.clear()
    cw.edit_series_members(sid, {"members": seasons(tpl, None, ("JJA", "ANN")),
                                 "colors": "span", "arrows": "span", "label": "right"}, wait=True)
    assert [fpage.panels[p]["member"] for p in fpage.order] == ["jja", "ann"]
    assert fpage.series[sid]["label"] == "right" and reads == [sid]

    # Save each as a file.
    saved = []
    real_save = SR.save_members


    def fake_members(series, store, folder, pattern=SR.FILE_PATTERN, fmt="png", dpi=200,
                     width_in=10.0, progress=None, cancelled=None):
        out = [os.path.join(folder, SR.member_file_name(series, m, pattern, fmt))
               for m in series["members"]]
        saved.extend(out)
        return out


    SR.save_members = fake_members
    folder = tempfile.mkdtemp()
    got = cw.save_series_files(sid, {"folder": folder, "pattern": "{var}_{member}",
                                     "format": "pdf", "dpi": 150}, wait=True)
    assert [os.path.basename(p) for p in got] == ["tas_JJA.pdf", "tas_Annual.pdf"], got
    assert "2 files saved" in fpage.status.text.text(), fpage.status.text.text()
    # Make a series straight to files: no panels added.
    n = len(fpage.panels)
    cw.make_series(dict(spec_in, output="files", files={"folder": folder, "pattern": "{member}",
                                                         "format": "png", "dpi": 100}), wait=True)
    assert len(fpage.panels) == n and saved[-1].endswith("Annual.png")
    SR.save_members = real_save
    # Removing the series whose template is open ends editing it.
    cw.open_series_template(sid)
    fpage.remove_series(sid, ask=False)
    assert cw._editing_series == "" and not btn.isVisible()

    # The SeriesProgress window.
    box = SD.SeriesProgress("Making the series")
    box.show_progress(2, 5, "Reading JJA")
    assert "3 of 5" in box.what.text()


def check_two_way_series():
    """figures in bulk, phase 3 (headless): two-way series (rows and columns) and differences in the Make a series window, a member followed back to the template, the series heading's words, and a two-way series with differences made by the window and kept in a grid of its own."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import series as SR  # noqa: E402
    from esdtools.render import composer  # noqa: E402
    from esdtools.app import series_dialog as SD  # noqa: E402

    spec = dm.LayerSpec(name="T", path="/x/obs.nc", variable="tas", plot_type="filled")
    tpl = composer.make_panel("Temperature", [spec], {}, {"titles": {"left": "Temp"}})


    def seasons(template, store, keys=SR.SEASON_KEYS):
        return [SR._member(k.lower(), SR.SEASON_LABELS.get(k, k),
                           {0: {"processing": {"time_mean": "months"}}},
                           {"season": SR.SEASON_LABELS.get(k, k)}) for k in keys]


    SR.available = lambda template, store: {"months": "", "seasons": "", "steps": "",
                                            "files": "", "levels": "needs a vertical dimension"}
    SR.season_members = seasons

    # -- the window: down the rows, and differences --------------------------------------
    dlg = SD.SeriesDialog(tpl, None)
    assert dlg.kind_key() == "months" or dlg.cols.kind.count() == 4
    dlg.cols.kind.setCurrentIndex(dlg.cols.kind.findData("seasons"))
    dlg.cols._fill_members()
    dlg._sync_pickers()
    rows_kinds = [dlg.rows.kind.itemData(i) for i in range(dlg.rows.kind.count())]
    assert rows_kinds == ["", "files"], rows_kinds          # no second kind of time
    assert dlg.rows.kind_key() == ""
    assert not dlg.show_ref.isVisible(), "no differences yet"
    refs = [dlg.minus.itemText(i) for i in range(dlg.minus.count())]
    assert refs[0] == "None" and "Minus Annual (a column)" in refs, refs
    # Files down the rows: obs (the template's) and a run.
    dlg.rows.kind.setCurrentIndex(1)
    dlg.rows._fill_members()
    dlg.rows.add_files(["/x/run.nc"])
    refs = [dlg.minus.itemText(i) for i in range(dlg.minus.count())]
    assert "Minus obs (a row)" in refs and "Minus run (a row)" in refs, refs
    dlg.minus.setCurrentIndex(refs.index("Minus obs (a row)"))
    dlg._sync_diff()
    assert dlg.show_ref.isVisible() and dlg.diff_colors.isVisible()
    got = dlg.collect()
    assert got["row_kind"] == "files" and [m["label"] for m in got["rows"]] == ["obs", "run"]
    assert got["minus"] == {"axis": "rows", "key": "f0"} and got["show_reference"] is True
    assert got["diff_colors"] == "diverging"
    assert "10 panels" in dlg.estimate.text() and "difference" in dlg.estimate.text(), \
        dlg.estimate.text()
    dlg.show_ref.setChecked(False)
    dlg._update_estimate()
    assert dlg.estimate.text().startswith("5 panels"), dlg.estimate.text()
    dlg.show_ref.setChecked(True)
    spec_in = dlg.collect()

    # -- the window glue: the series made, in its own grid -------------------------------
    from esdtools.app import window  # noqa: E402
    cw = window.MainWindow()
    fpage = cw.page("figure")
    cw.plot_page.panel_snapshot = lambda: composer.make_panel("Temperature", [spec], {}, {})
    SR.shared_ranges = lambda series, store, progress=None, cancelled=None: (
        {"0": [250.0, 300.0], "diff:0": [-4.0, 4.0]}, {})
    made = cw.make_series(dict(spec_in, output="figure"), wait=True)
    assert made["name"] == "tas (seasons × files)", made["name"]
    assert (fpage.layout_.rows, fpage.layout_.cols) == (2, 5)
    names = [fpage.panels[p]["name"].split(" · ", 1)[1] for p in fpage.order]
    assert names[0] == "DJF · obs" and names[5] == "DJF · run − obs", names
    diff = fpage.panels[fpage.order[5]]
    assert diff["minus"]["label"] == "obs" and diff["held"] == {"0": [-4.0, 4.0]}
    assert fpage.panels[fpage.order[0]]["held"] == {"0": [250.0, 300.0]}
    head = [fpage.rows_box.itemAt(i).widget() for i in range(fpage.rows_box.count())][0]
    assert "× files: 5 × 2 panels · minus “obs”" in head.info.text(), head.info.text()

    # -- a member changed on its own, then following the template again -------------------
    pid = fpage.order[6]
    fpage.replace_panel(pid, composer.make_panel("X", [spec], {"projection": "Robinson"}, {}))
    assert fpage.panels[pid]["own"] and fpage.panels[pid]["minus"], "still a difference"
    rows = [fpage.rows_box.itemAt(i).widget() for i in range(fpage.rows_box.count())]
    assert "1 changed on its own" in rows[0].info.text()
    own_row = [r for r in rows if getattr(r, "pid", "") == pid][0]
    assert own_row.follow_btn.isVisible()
    assert not [r for r in rows if getattr(r, "pid", "") == fpage.order[0]][0].follow_btn.isVisible()
    own_row.follow_btn.clicked.emit()
    assert not fpage.panels[pid].get("own") and fpage.panels[pid]["map"] == {}
    assert fpage.order.index(pid) == 6, "in its place"

    # -- Members…: no more rows, and no more differences ---------------------------------
    sid = made["id"]
    cw.edit_series_members(sid, {"members": seasons(tpl, None, ("DJF", "JJA")), "rows": [],
                                 "minus": {}, "colors": "span", "arrows": "span",
                                 "label": "right"}, wait=True)
    assert [fpage.panels[p]["member"] for p in fpage.order] == ["djf", "jja"]
    assert not any(fpage.panels[p].get("minus") for p in fpage.order)
    assert fpage.series[sid]["row_kind"] == ""


def check_arrow_key_nudges():
    """The multi-panel preview: a panel selected with a click is nudged with the arrow keys (Shift: further), and the figure is drawn again once, a moment after the last press (headless)."""
    from PySide6.QtCore import Qt  # noqa: E402
    from esdtools.app import figure_page as FP  # noqa: E402
    from esdtools.render import composer  # noqa: E402

    canvas = FP.PreviewCanvas()
    items = [{"key": "p1", "kind": "panel", "x": 0.5, "y": 0.5, "w": 3.0, "h": 2.0},
             {"key": "p2", "kind": "panel", "x": 4.0, "y": 0.5, "w": 3.0, "h": 2.0}]
    canvas.items = [dict(it) for it in items]
    sent = []
    canvas.changed.connect(lambda key, box: sent.append((key, box)))

    assert not canvas.nudge(1.0, 0.0), "nothing selected: nothing moves"
    canvas.selected_key = "p2"
    mm = 1.0 / composer.MM_PER_IN


    class Key:
        def __init__(self, key, shift=False):
            self._k, self._shift = key, shift
            self.accepted = False

        def key(self):
            return self._k

        def modifiers(self):
            return Qt.ShiftModifier if self._shift else 0

        def accept(self):
            self.accepted = True


    for ev in (Key(Qt.Key_Right), Key(Qt.Key_Right), Key(Qt.Key_Down, shift=True),
               Key(Qt.Key_Left)):
        canvas.keyPressEvent(ev)
        assert ev.accepted
    assert not sent, "drawn again only after the last press"
    assert canvas._nudge_timer.isActive()
    canvas._nudge_timer.fire()
    assert len(sent) == 1 and sent[0][0] == "p2", sent
    x, y, w, h = sent[0][1]
    step, big = FP.PreviewCanvas.NUDGE_MM, FP.PreviewCanvas.NUDGE_BIG_MM
    assert abs(x - (4.0 + step * mm)) < 1e-9, x               # right, right, left
    assert abs(y - (0.5 + big * mm)) < 1e-9, y                # Shift+down
    assert (w, h) == (3.0, 2.0), "nudged, not resized"
    # The figure drawn before the nudge arrives first: the nudge stays where it went.
    canvas.set_figure(None, 8.0, 3.0, items)
    assert canvas._nudge is not None and canvas.selected_key == "p2"
    # Then the one drawn with it: done.
    moved = [dict(items[0]), dict(items[1], x=x, y=y)]
    canvas.set_figure(None, 8.0, 3.0, moved)
    assert canvas._nudge is None and canvas.selected_key == "p2", "still selected for more"
    esc = Key(Qt.Key_Escape)
    canvas.keyPressEvent(esc)
    assert canvas.selected_key == "" and esc.accepted


common.checks(check_figure_page, check_popup_styles_remove_all, check_step_three, check_histogram_range_new_design, check_series_phase_one, check_series_windows, check_two_way_series, check_arrow_key_nudges, name="multipanel")
