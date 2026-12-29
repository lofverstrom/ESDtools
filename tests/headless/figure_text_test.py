"""Titles and axis labels (the Map tab, and the Figure tab of a Section or
Hovmöller): each box on a line of its own, Bold and Italic toggles, each
axis label's own size, the text in the ⚙ windows kept in step with the tab,
{long_name}; and a Section's stretched vertical axis (its line: none by
default, or its pattern, color and width)."""
import types

import common
import os  # noqa: E402
import sys  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F

import matplotlib.pyplot as plt
from esdtools.render import defaults as D
from esdtools.render.defaults import text_part


def check_map_titles():
    from esdtools.tools.map_workspace import map_panel as MP
    assert [t for t, _k, _tip in MP.TITLE_TOKENS] == [
        "Date", "Time", "Variable", "Long name", "Units"]   # (Symbols first: symbols_token)
    mp = MP.MapPanel()
    bold, italic = mp.title_style
    bold.clicked[bool].emit(True)
    italic.clicked[bool].emit(True)
    assert mp.titles()["weight"] == "bold" and mp.titles()["style"] == "italic"
    italic.clicked[bool].emit(False)
    assert mp.titles()["style"] == "normal"
    mp._open_title_dialog()
    dlg = mp._title_dialog
    dlg._set("left", "Air temperature")
    assert mp.title_edits["left"].text() == "Air temperature", "the window's text on the tab"
    mp._set_title("center", "{long_name}")
    assert dlg._w["center"]["text"].text() == "{long_name}", "the tab's text in the window"
    # Clear (red, at the right of the heading): all three titles empty.
    mp._set_title("left", "Air temperature")
    mp.clear_titles()
    assert mp.titles()["left"] == "" and mp.title_edits["left"].text() == ""
    assert mp._title_dialog._w["left"]["text"].text() == ""
    # Axis labels: each its own size; the window's text on the tab.
    mp._open_axes_dialog()
    mp.axis_sizes["xlabel"].valueEdited.emit(14.0)
    assert mp.axis_labels()["xlabel_size"] == 14.0
    assert mp._axes_dialog._w["xlabel"]["size"].text() == "14.0 pt"
    mp._axes_dialog._set("ylabel", "Latitude")
    assert mp.axis_edits["ylabel"].text() == "Latitude"
    # No label: the {none} token; nothing drawn; off empties the box.
    from esdtools.render import defaults as DF
    mp._no_axis_label("xlabel", True)
    assert mp.axis_edits["xlabel"].text() == DF.NO_LABEL and DF.is_no_label(" {None} ")
    assert mp.axis_none["xlabel"].isChecked()
    mp._no_axis_label("xlabel", False)
    assert mp.axis_edits["xlabel"].text() == "" and not mp.axis_none["xlabel"].isChecked()
    # Italic shared, unless a text's own slant says otherwise.
    assert text_part({"style": "italic"}, "left", "#000")["style"] == "italic"
    assert text_part({"style": "italic", "left_style": "normal"}, "left", "#000")["style"] \
        == "normal"


def check_section_titles():
    from esdtools.render.section_render import axis_group
    from esdtools.tools.plotter.figure_panel import FigurePanel
    fp = FigurePanel()
    fp.title_style[0].clicked[bool].emit(True)
    assert fp.titles()["weight"] == "bold"
    fp.axis_sizes["ylabel"].valueEdited.emit(13.0)
    assert fp.section()["ylabel_size"] == 13.0
    fp.label_style[1].clicked[bool].emit(True)
    assert fp.section()["label_style"] == "italic"
    assert text_part(axis_group(fp.section()), "xlabel", "#000")["style"] == "italic"
    fp._open_axes_dialog()
    fp._axes_dialog._set("xlabel", "Distance (km)")
    assert fp.xlabel.text() == "Distance (km)"
    fp.set_values({"pad": 2.0}, {"label_weight": "bold"})
    assert fp.label_style[0].isChecked()


def check_long_name():
    from esdtools.core import timeline
    from esdtools.render.figure import _frame_words
    d = types.SimpleNamespace(date="", name="tas", units="K",
                              long_name="Near-surface air temperature")
    words = _frame_words({}, [d])
    assert words["long_name"] == "Near-surface air temperature"
    assert timeline.fill("{long_name} ($unit)", words) == "Near-surface air temperature (K)"


def check_stretch_line():
    from esdtools.render import section_render as S
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 6000])
    n = len(ax.lines)
    assert S.split_axis(ax, 2000, 0.5, True, "#FF0000", style=":", width=2.0)
    line = ax.lines[-1]
    assert len(ax.lines) == n + 1 and line.get_linestyle() == ":" and line.get_linewidth() == 2.0
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 6000])
    n = len(ax.lines)
    assert S.split_axis(ax, 2000, 0.5, True, style="") and len(ax.lines) == n, "None: no line"
    assert D.DEFAULT_OPTIONS["section"]["y_split_style"] == "", "no line by default"


def check_figure_shape_and_sections():
    """the figure's shape (Auto, or width : height); a Section's missing-data color and outline; the Map tab hidden for Sections; the Figure tab's grid (color, width, style, opacity, spacing); {date} for a Section averaged over time; Sverdrups shown as Sv."""

    import test_slicing as TS  # noqa: E402
    import test_pop_moc as PM  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402

    # -- (6) Sverdrups as Sv ---------------------------------------------------------------
    from esdtools.core import unit_text  # noqa: E402
    assert unit_text.tidy("Sverdrups") == "Sv" and unit_text.tidy("sverdrup") == "Sv"

    # -- (5) {date} of a Section averaged over time -------------------------------------------
    @TS.with_xr
    def section_date():
        from esdtools.render import layer_data as LD
        from esdtools.render.figure import _frame_words
        store = TS._Store(PM._pop_moc())
        var = store.info.variables["MOC"]
        layer = dm.LayerSpec(path="f.nc", variable="MOC", view="section",
                             axes={"x": "lat_aux_grid", "y": "moc_z"},
                             picks={"time": {"how": "all"},
                                    "transport_reg": {"how": "one", "index": 1},
                                    "moc_comp": {"how": "one", "index": 0}})
        d = LD._prepare_section(0, layer, store, store.info, var)
        labels = [t.text for t in store.info.time_labels("time")]
        assert d.date == f"{labels[0]} to {labels[-1]}", (d.date, d.when)
        words = _frame_words({}, [d])
        assert words["datetime"] == d.date and " to " in words["date"], (words, d.date)
        assert "transport_reg" not in words["date"] and ":" not in words["date"]
        from esdtools.core import timeline
        w = timeline.span_words("0250-01-15 to 0250-12-15")
        assert w == {"date": "0250-01-15 to 0250-12-15", "time": "",
                     "datetime": "0250-01-15 to 0250-12-15"}
        layer.picks["time"] = {"how": "one", "index": 1}
        layer.time_index = 1
        d = LD._prepare_section(0, layer, store, store.info, var)
        assert d.date == labels[1], d.date
        return d


    d = section_date()

    # -- (2) missing data and its outline on a Section ------------------------------------
    from esdtools.render import fields  # noqa: E402
    from esdtools.render import outline  # noqa: E402
    from esdtools.render.layer_data import LayerData  # noqa: E402
    sec = LayerData(0, "filled", "M", np.array([-30.0, 0.0, 30.0, 60.0]),
                    np.array([0.0, 100.0, 1000.0]),
                    z=np.array([[1.0, 2.0, 3.0, 4.0], [1.0, np.nan, 3.0, 4.0],
                                [np.nan, np.nan, np.nan, 4.0]]), view="section")
    sec.settings = {"missing_color": "#888888", "alpha": 1.0}
    assert fields.missing_fills_map(sec), "a Section's missing data colored under it"
    from matplotlib.figure import Figure  # noqa: E402
    ax = Figure().add_subplot()
    lines = outline.draw_outline(ax, sec.lon, sec.lat, sec.z, color="#000000")
    assert lines is not None and len(lines.get_segments()) > 0
    assert max(abs(p[1]) for seg in lines.get_segments() for p in seg) > 90, \
        "depths kept (not dropped as past a pole)"
    from esdtools.tools.plotter import layer_colormap  # noqa: E402
    assert 'self.view in ("map", "section")' in open(layer_colormap.__file__).read()

    # -- (4) the grid ----------------------------------------------------------------------
    from esdtools.render import section_render as sr  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    opts = mr.options_for({"section": {"grid": "on", "grid_color": "#FF0000", "grid_width": 1.5,
                                       "grid_style": "--", "grid_alpha": 0.9, "x_step": 30.0,
                                       "y_step": 250.0}})
    d.settings = mr.settings_for("filled", {})
    fig = sr.build_figure({}, [d], 600, 400, 100.0, opts)
    ax = fig.axes[0]
    gl = ax.xaxis.get_gridlines()[0]
    from matplotlib.colors import to_hex  # noqa: E402
    assert to_hex(gl.get_color()) == "#ff0000" and gl.get_linewidth() == 1.5
    assert gl.get_linestyle() == "--" and abs(gl.get_alpha() - 0.9) < 1e-9
    xt = [t for t in ax.get_xticks() if ax.get_xlim()[0] <= t <= ax.get_xlim()[1]]
    assert np.allclose(np.diff(xt), 30.0), xt
    from esdtools.tools.plotter.figure_panel import FigurePanel  # noqa: E402
    fp = FigurePanel()
    fp.grid_width.valueEdited.emit(2.0)
    fp.step_edits["y_step"].setText("500")
    fp._set_step("y_step", fp.step_edits["y_step"])
    fp._set_grid_alpha(2.0)
    s = fp.section()
    assert s["grid_width"] == 2.0 and s["y_step"] == 500.0 and s["grid_alpha"] == 1.0
    fp.set_values({}, {"grid_color": "#00FF00", "x_step": 10.0, "grid_style": ":"})
    assert fp.step_edits["x_step"].text() == "10"
    assert fp.grid_style.currentData() == ":"

    # -- (3) the Map tab hidden for a Section -------------------------------------------------
    from esdtools.tools.plotter import plot_page  # noqa: E402, F401  (it imports)
    src = common.page_source("plot", "tools/plotter")
    assert "self.tabs.setTabVisible(0, False)" in src

    # -- (1) the shape ----------------------------------------------------------------------
    from esdtools.ui.maps import map_canvas as MC  # noqa: E402
    view = MC.MapView.__new__(MC.MapView)
    view.aspect = None
    view.width = lambda: 1002
    view.height = lambda: 502
    assert MC.MapView.canvas_rect(view) == (1, 1, 1000, 500)
    view.aspect = 1.0
    assert MC.MapView.canvas_rect(view) == (251, 1, 500, 500), "square, centred"
    view.aspect = 4.0
    assert MC.MapView.canvas_rect(view) == (1, 126, 1000, 250)
    assert "aspect=list(self.aspect())" in src and "self.set_aspect(figure.get(\"aspect\")" in src


def check_readers_and_stretched_axis():
    """other data formats (core/readers.py) offered on Load Data, with "Describe binary file…"; a stretched vertical axis on the Figure tab; the Studios' names in their bars; saved plots are .pstudio."""

    sys.path.insert(0, os.path.join(SRC, "esdtools", "tools", "colormap_studio"))

    from esdtools.app import load_common as load_page  # noqa: E402
    for ext in ("*.grib", "*.ctl", "*.npz", "*.csv", "*.xlsx", "*.nc"):
        assert ext in load_page.FILE_FILTER, ext
    from esdtools.app import binary_dialog as B  # noqa: E402
    assert B.grads_date("2000-03-15 06:00") == "06Z15MAR2000"
    assert B.grads_date("1990-01-01") == "00Z01JAN1990"
    from esdtools.core import readers  # noqa: E402
    assert readers.handles("x.npz") and readers.handles("t.CSV") and not readers.handles("a.nc")

    from esdtools.render import defaults, section_render  # noqa: E402
    assert defaults.DEFAULT_OPTIONS["section"]["y_split"] is None \
        if hasattr(defaults, "DEFAULT_OPTIONS") else True
    fwd, inv = section_render.split_scale(0, 6000, 2000, 0.5)
    assert list(fwd([0, 2000, 6000])) == [0, 0.5, 1] and list(inv([0.25])) == [1000]
    from esdtools.tools.plotter import figure_panel  # noqa: E402
    src = open(figure_panel.__file__).read()
    assert '"Stretch top to"' in src and '"y_split"' in src

    import main as cm  # noqa: E402
    assert cm.MainWindow.NAME_IN_TOOLBAR
    label = cm.studio_name_label()
    assert label.text() == "Colormap Studio"
    from esdtools.tools import colormap_plugin as P  # noqa: E402
    assert P.window_class(cm).NAME_IN_TOOLBAR, "the name at the far left inside Plot Studio too"
    src = open(os.path.join(SRC, "esdtools", "tools", "projection_studio", "app.py")).read()
    assert "ws.topbar.insertWidget(0, name)" in src

    from esdtools.core import plot_state  # noqa: E402
    assert plot_state.EXTENSION == "pstudio"
    assert plot_state.is_plot_file("a.pstudio") and plot_state.is_plot_file("B.PSTUDIO")
    assert "*.pstudio" in plot_state.FILE_FILTER
    assert plot_state.FORMAT == "ESD tools plot"
    from esdtools.core import settings as app_settings
    from esdtools.app import window  # noqa: E402
    assert app_settings.ORG == "ESD tools"
    assert window.APP_NAME == "Plot Studio"


common.checks(check_map_titles, check_section_titles, check_long_name, check_stretch_line, check_figure_shape_and_sections, check_readers_and_stretched_axis, name="figure text")
