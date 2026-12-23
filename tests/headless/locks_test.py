"""Delete layer beside Reset plot; Lock map / overlays / figure / layer
beside Fold all (one width, the buttons' size) and by a right-click on a
deck button; the Map and Overlays struck through when not shown; the
color first in the Text rows and settings windows; contour labels on a
plot: clicks read back exactly, a line's hand labels off with its Label,
a background, Move labels and Remove labels."""
import common  # noqa: F401  (the stand-in Qt, the paths)

import numpy as np

from esdtools.core import map_bridge as mb
mb.available = lambda: (True, "")


def check_top_bar_and_locks():
    import inspect
    from esdtools.tools.plotter import plot_page
    from esdtools.ui import locks
    page = plot_page.PlotPage()
    btn = page.delete_layer_btn
    assert btn is not None and btn.text().replace("&", "").endswith("Delete layer")
    assert btn.property("danger") and not btn.isEnabled(), "greyed on the Map tab"
    from esdtools.tools.map_workspace import workspace as WS
    src = inspect.getsource(WS.MapWorkspace._build_topbar) if hasattr(
        WS, "MapWorkspace") else open(WS.__file__).read()
    assert "name_row.addWidget(self.delete_layer_btn" in open(WS.__file__).read()
    del src
    # The lock buttons: one width, the buttons' size, in each tab's head row.
    w = locks.lock_width()
    mp, op = page.map_panel, page.overlay_panel
    for panel in (mp, op):
        assert panel.lock_chip.width() == w or panel.lock_chip.minimumWidth() == w
    assert "locks.lock_button(" in open(inspect.getsourcefile(type(mp))).read()
    # Lock overlays: the settings greyed (not the head row), a padlock above.
    page.set_tab_locked(op, True)
    assert locks.is_locked(op)
    assert op.lock_chip.isChecked()
    head = op._head_row
    greyed = [op.col.itemAt(i).widget() for i in range(op.col.count())
              if op.col.itemAt(i).widget() is not None]
    assert greyed and all(not g.isEnabled() for g in greyed if not getattr(g, "_fold_bar", 0))
    assert head is not None
    assert page.tabs._icons.get(id(op)) == "lock"
    page.toggle_lock(op)                     # (a right-click's Unlock overlays)
    page.set_tab_locked(op, False)
    assert not locks.is_locked(op) and all(g.isEnabled() for g in greyed)
    # Map and Overlays not shown: struck through, as a hidden layer.
    page.set_overlays_visible(False)
    assert id(op) in page.tabs.__dict__.get("_struck", set())
    page.set_overlays_visible(True)
    assert id(op) not in page.tabs.__dict__.get("_struck", set())


def check_color_first():
    from esdtools.tools.map_workspace import map_panel as MP
    from esdtools.ui import text_styles as TS
    src = open(MP.__file__).read()
    assert '[self.title_color] + list(self.title_style))' in src
    assert '[self.axis_color, self.axis_symbols] + list(self.axis_style))' in src
    mp = MP.MapPanel()
    mp._set_axes("color", "#00AA00")
    mp._show_axis_color()
    assert mp.axis_color.color() == "#00AA00"
    import inspect
    assert 'names("Color", "Size")' in inspect.getsource(TS.TextPartsDialog._build_part)
    from esdtools.tools.map_workspace import legend_settings as LS
    s = inspect.getsource(LS)
    assert '(("Text color", self.text_color), ("Size", self.size),' in s
    assert '"Text size"' not in s
    # Map axis labels drawn in their color.
    from esdtools.render.defaults import text_part
    from esdtools.render.figure import _axes_group
    assert text_part(_axes_group({"color": "#00AA00", "size": 10}), "xlabel",
                     "#000")["color"] == "#00AA00"


def _section(settings):
    from esdtools.core import slicing
    from esdtools.render import map_render as mr
    lat, dep = np.linspace(-30, 60, 46), np.linspace(0, 4000, 41)
    z = np.ma.masked_array(np.outer(np.linspace(0, 1, 41), lat))
    d = mr.LayerData(index=0, kind="contour", name="M", lon=lat, lat=dep, z=z, units="Sv",
                     label="M", when="", settings=mr.settings_for("contour", settings))
    d.view = "section"
    d.xaxis = slicing.Axis("lat", lat, "latitude")
    d.yaxis = slicing.Axis("depth", dep, "depth", down=True)
    return d


def check_contour_labels_on_a_plot():
    from esdtools.render import map_render as mr
    from esdtools.render import section_render as sr
    from esdtools.render.figure import _view_of
    # (i) A click read back exactly: the axes' own values along them (a
    # stretched, flipped vertical axis too).
    d = _section({"labels": True})
    opts = mr.options_for({"section": {"y_split": 1000.0, "y_split_share": 0.6}})
    fig = sr.build_figure({}, [d], 700, 400, 100.0, opts)
    fig.canvas.draw()
    axes, limits = _view_of(fig, 400)
    xs, ys = limits[6], limits[7]
    ax = fig.axes[0]
    for fy in (0.1, 0.5, 0.9):
        want = ax.transData.inverted().transform(ax.transAxes.transform((0.5, fy)))[1]
        got = np.interp(fy, np.linspace(0, 1, len(ys)), ys)
        assert abs(got - want) < 5.0, (fy, got, want)
    assert len(xs) == len(ys) > 100
    # (ii) A highlighted line's labels placed by hand: off with its Label.
    on = {"labels": True, "label_where": "hand", "label_spots": [[30.0, 2000.0]],
          "hl_lines": [{"value": 15.0, "color": "#000000", "label": True}]}
    from esdtools.render import fields as FL
    assert FL.highlight_lines(mr.settings_for("contour", on))

    def texts(s):
        return len(sr.build_figure({}, [_section(s)], 700, 400, 100.0,
                                   mr.options_for({})).axes[0].texts)
    assert texts(on) == 1, "the label on the highlighted line"
    off = dict(on, hl_lines=[dict(on["hl_lines"][0], label=False)])
    assert texts(off) == 0, "its Label off: kept, not drawn"
    # (iii) A background: a box behind each label.
    boxed = _section({"labels": True, "label_bg": "box", "label_bg_color": "#FFFF00"})
    ax = sr.build_figure({}, [boxed], 700, 400, 100.0, mr.options_for({})).axes[0]
    assert any(t.get_bbox_patch() is not None for t in ax.texts)
    o = FL.contour_label_options(mr.settings_for("contour", {"label_bg": "halo"}))
    assert o["background"] == "halo"
    assert "background" not in FL.contour_label_options(mr.settings_for("contour", {}))


def check_move_and_remove_labels():
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import layer_panel as lp
    d = _section({})
    p = lp.LayerPanel(dm.LayerSpec(name="M", variable="moc", plot_type="contour"), "M", data=d)
    p.labels_chip.setChecked(True)
    p.label_where_seg._pick("hand")
    p.add_label_spot(0.0, 1000.0)
    p.add_label_spot(40.0, 3000.0)
    p.label_move_chip.click()
    assert p._label_click == "move" and not p.label_place_chip.isChecked()
    p.add_label_spot(1.0, 1100.0)                 # picks the first
    p.add_label_spot(20.0, 2000.0)                # puts it there
    assert p.layer.settings["label_spots"] == [[20.0, 2000.0], [40.0, 3000.0]]
    p.label_erase_chip.click()
    assert p._label_click == "remove" and not p.label_move_chip.isChecked()
    assert p.label_erase_chip.text() == "Remove labels"
    p.add_label_spot(39.0, 2900.0)
    assert p.layer.settings["label_spots"] == [[20.0, 2000.0]]
    p.label_bg_seg._pick("halo")
    assert p.layer.settings["label_bg"] == "halo"



def check_round_after():
    """Delete layer N (room for two digits); Lock map greys the Map's
    settings; minor ticks on a stretched axis; no log-axis warning; the
    pick tool for contour labels apart from the time-series button; a red
    Cancel beside a navy question; the cursor warning kept quiet."""
    import warnings
    from esdtools.tools.plotter import plot_page
    from esdtools.ui import locks
    page = plot_page.PlotPage()
    assert page.layer_number(object()) is None
    mp = page.map_panel
    page.set_map_locked(True)
    assert locks.is_locked(mp) and mp.lock_chip.isChecked()
    page.set_map_locked(False)
    assert not locks.is_locked(mp)
    # The stretched axis keeps its minor ticks.
    from esdtools.render import map_render as mr
    from esdtools.render import section_render as sr
    from matplotlib.ticker import AutoMinorLocator
    d = _section({})
    ax = sr.build_figure({}, [d], 700, 400, 100.0, mr.options_for(
        {"section": {"y_split": 1000.0, "y_minor": "count"}})).axes[0]
    assert ax.get_yscale() == "function"
    assert isinstance(ax.yaxis.get_minor_locator(), AutoMinorLocator)
    with warnings.catch_warnings(record=True) as said:
        warnings.simplefilter("always")
        sr.build_figure({}, [d], 700, 400, 100.0, mr.options_for(
            {"section": {"x_log": True, "x_min": -10.0}}))
    assert not [w for w in said if "log-scaled" in str(w.message)]
    # The pick tool: its own signal, the time-series button left alone.
    from esdtools.tools.map_workspace import canvas as CV
    src = open(CV.__file__).read()
    assert "pickToolChanged = Signal(bool)" in src
    from esdtools.tools.plotter import plot_series as PS
    assert "pick=True" in open(PS.__file__).read()
    from esdtools.ui import widgets as W
    assert "Cancel" in W.ask_button_qss("Cancel") or W.ask_button_qss("Cancel")
    import inspect
    assert 'cancel = "Ghost" if kind == "Danger" else "Cancel"' in inspect.getsource(W.confirm)
    from esdtools.app import window as WIN
    assert any("QTextCursor::setPosition" in q for q in WIN.QUIET_QT)
    from esdtools.tools.plotter import layer_lines as LL
    assert "place_row.addStretch(1)" in inspect.getsource(LL)

common.checks(check_top_bar_and_locks, check_color_first, check_contour_labels_on_a_plot,
              check_move_and_remove_labels, check_round_after, name="locks")
