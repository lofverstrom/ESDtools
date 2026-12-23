"""The Plot page's Figure tab (Sections, Hovmöllers, lines): a Reset at the
top right of Titles, Axis labels and Grid (each its own settings only);
Axis labels' ⚙ at its bottom right, the axes' own settings (which way,
log, stretched) in a card of their own; the grid lines every so much from a
value, or at the values listed, and drawn there. And files dropped on the
window."""
import common
import copy

from esdtools.render import map_render as mr
from esdtools.tools.plotter.figure_panel import FigurePanel


def check_resets():
    p = FigurePanel()
    seen = []
    p.changed.connect(lambda: seen.append(1))
    p._set_title("left", "T")
    p._set_title("size", 20.0)
    p._set("tick_size", 14.0)
    p._set("label_pad", 9.0)
    p._set("grid_width", 2.0)
    p._set("x_at", [1.0, 2.0])
    assert p.reset_titles(ask=False)
    assert p.titles()["left"] == "" and p.titles()["size"] == mr.DEFAULT_OPTIONS["titles"]["size"]
    assert p.section()["tick_size"] == 14.0, "Titles' Reset: titles only"
    assert p.reset_axis_labels(ask=False)
    assert p.section()["tick_size"] == 9.0 and p.section()["label_pad"] == 4.0
    assert p.section()["grid_width"] == 2.0, "Axis labels' Reset: those only"
    assert p.reset_grid(ask=False)
    assert p.section()["grid_width"] == 0.5 and p.section()["x_at"] == []
    for btn in (p.titles_reset, p.axes_reset, p.grid_reset):
        assert btn.text().endswith("Reset")


def check_grid_lines():
    p = FigurePanel()
    e = p.at_edits["x_at"]
    e.setText("0, 500;1000 x 2000")
    p._set_at("x_at", e)
    assert p.section()["x_at"] == [] and p.levels_note.isVisibleTo(p) is not False, \
        "a mistake said, nothing taken"
    assert "can't read" in p.levels_note.text()
    e.setText("0, 500;1000 2000")
    p._set_at("x_at", e)
    assert p.section()["x_at"] == [0.0, 500.0, 1000.0, 2000.0]
    assert e.text() == "0, 500, 1000, 2000"
    # (3) start:step:stop, kept as typed.
    y = p.at_edits["y_at"]
    y.setText("-30:10:70")
    p._set_at("y_at", y)
    assert p.section()["y_at"] == [float(v) for v in range(-30, 71, 10)]
    assert p.section()["y_at_text"] == "-30:10:70"
    r = FigurePanel()
    r.set_values(None, p.section())
    assert r.at_edits["y_at"].text() == "-30:10:70"
    p._set("y_at", [])
    # The levels Every and From give, grey in the levels box.
    import types as _t
    import numpy as np
    from esdtools.core.slicing import Axis
    d = _t.SimpleNamespace(xaxis=Axis("lat", np.linspace(-30, 60, 10), "latitude"),
                           yaxis=Axis("z", np.linspace(0, 4000, 9), "depth", down=True),
                           view="section", settings={}, z=None)
    p.set_kind("section", [d])
    assert p.invert.isChecked(), "Down lit: depth runs downwards by itself"
    p._set("x_step", 30.0)
    assert p.levels_shown["x_at"] == "-30, 0, 30, 60"
    p._set("x_from", 15.0)
    assert p.levels_shown["x_at"] == "-15, 15, 45"
    p._set("x_step", None)
    p._set("x_from", None)
    assert not p.grid.isChecked(), "a Section: no grid until asked"
    p.set_kind("line", [d])
    assert p.grid.isChecked() and p.grid_alpha.field.is_auto()
    assert p.grid_alpha.field.text().strip() == "0.80", p.grid_alpha.field.text()
    p.grid.clicked[bool].emit(False)
    assert p.section()["grid"] == "off"
    p._set("y_step", 10.0)
    p._set("y_from", 5.0)
    sec = p.section()
    q = FigurePanel()
    q.set_values(None, copy.deepcopy(sec))
    assert q.from_edits["y_from"].text() == "5" and q.at_edits["x_at"].text().startswith("0, 500")
    # Drawn there (matplotlib's own axes, no Qt).
    from matplotlib.figure import Figure
    from esdtools.render import section_render as SR
    ax = Figure().add_subplot()
    ax.set_xlim(0, 3000)
    ax.set_ylim(0, 50)
    SR._tick_steps(ax, sec)
    assert list(ax.get_xticks()) == [0.0, 500.0, 1000.0, 2000.0]
    ys = [v for v in ax.get_yticks() if 0 <= v <= 50]
    assert ys[:3] == [5.0, 15.0, 25.0], ys


def check_dropped_files():
    """Data files dropped on the window: the empty layer takes the first,
    a new layer each of the others, opened in the background; a saved
    plot opens as the plot."""
    from esdtools.app import window
    from esdtools.app.load_page import LayerEditor
    opened = []
    LayerEditor.load_file = lambda self, path, wait=True: opened.append((path, wait))
    w = window.MainWindow()
    w.open_dropped([("data", "/d/a.nc"), ("data", "/d/runs/*.nc")])
    assert opened == [("/d/a.nc", False), ("/d/runs/*.nc", False)], opened
    assert len(w.layers) == 2 and w.layers[1].name == "Layer 2"
    loaded = []
    w.load_plot_state = loaded.append
    w.open_dropped([("plot", "/d/f.pstudio"), ("data", "/d/b.nc")])
    assert loaded == ["/d/f.pstudio"] and len(w.layers) == 2


def check_axes_and_ranges_resets_and_figure():
    p = FigurePanel()
    p._set("y_log", True)
    p._set("y_split", 2000.0)
    p._set("x_min", 5.0)
    p._set_title("left", "T")
    assert p.reset_axes(ask=False)
    assert p.section()["y_log"] is False and p.section()["y_split"] is None
    assert p.section()["x_min"] is None, "(5) the Ranges are in Axes now: reset with it"
    assert p.titles()["left"] == "T"
    assert p.axes_card_reset.text().endswith("Reset")
    titles = [c.title() for c in p.folds.cards]
    assert "RANGES" not in titles
    card = p.folds.cards[titles.index("AXES")]
    assert card.head_tools.layout().indexOf(p.axes_card_reset) >= 0, "at the box's top right"
    # (5) a third each for the stretch line's pattern, color and width.
    import inspect
    from esdtools.tools.plotter import figure_panel as FP
    src = inspect.getsource(FP.FigurePanel.__init__)
    assert '("Color", self.split_color, 1), ("Width", self.split_width, 1)])' in src
    assert '("Share of height", self.split_share, 1)])' in src
    p._set("y_log", True)
    assert p.reset_all(ask=False)
    assert p.titles()["left"] == "" and p.section()["y_log"] is False, "Reset figure"


def _section_layer():
    import numpy as np
    from esdtools.core import slicing
    from esdtools.render.layer_data import LayerData
    lat, dep = np.linspace(-30, 60, 10), np.linspace(0, 4000, 8)
    d = LayerData(0, "filled", "M", lat, dep, z=np.outer(np.ones(8), lat), view="section")
    d.xaxis = slicing.Axis("lat", lat, "latitude")
    d.yaxis = slicing.Axis("z", dep, "depth", down=True)
    d.settings = mr.settings_for("filled", {})
    d.units, d.label = "Sv", "MOC (Sv)"
    return d


def check_titles_and_axis_labels_like_the_map():
    """(1), (2): each title its own size above its box; the Text rows'
    Bold, Italic, color and Symbols from the left (not spread out); the
    color drawn and written into the code."""
    import inspect
    from matplotlib.colors import to_hex
    from esdtools.render import section_render as sr
    from esdtools.tools.plotter import figure_panel as FP
    p = FigurePanel()
    assert set(p.title_sizes) == {"left", "center", "right"} and not hasattr(p, "title_size")
    p.title_sizes["left"].valueEdited.emit(18.0)
    assert p.titles()["left_size"] == 18.0
    assert p.title_symbols.symbols_target.edits == list(p.title_edits.values())
    assert p.axis_symbols.symbols_target.edits == [p.xlabel, p.ylabel]
    p.xlabel.setText("Depth ")
    p.axis_units_btn.clicked.emit()                    # (6), (7): Insert › Units
    assert p.section()["xlabel"] == "Depth {unit}", p.section()["xlabel"]
    src = inspect.getsource(FP.FigurePanel.__init__)
    # (6), (7) Insert, Text and Gap named on lines of their own, the controls
    # a third each under them; the gaps both ways; the numbers apart.
    # (7) the color first; the gaps saved for later (made, not shown)
    assert 'named_thirds(C, T, card.body, ["Text"], [self.title_color] + ' \
        'list(self.title_style))' in src
    assert 'named_thirds(C, T, card.body, ["Vertical gap", "Horizontal gap"],' in src
    assert FP.FigurePanel.SHOW_TITLE_GAPS is False and "SAVED FOR LATER" in src
    assert 'C.label("The numbers along the axes", T.LABEL)' in src
    p.title_pad_x.valueEdited.emit(12.0)
    p.ylabel_pad.valueEdited.emit(9.0)
    assert p.titles()["pad_x"] == 12.0 and p.section()["ylabel_pad"] == 9.0
    assert p.invert.text() == "Low on top"
    p._set_title("pad_x", 0.0)
    p._set("ylabel_pad", None)
    p._set_title("left", "Overturning")
    p._set_title("color", "#FF0000")
    p._set("label_color", "#00AA00")
    p._show_text_colors()
    assert p.title_color.color() == "#FF0000"
    opts = mr.options_for({"titles": p.titles(), "section": p.section()})
    fig = sr.build_figure({}, [_section_layer()], 700, 400, 100.0, opts)
    ax = fig.axes[0]
    assert to_hex(ax._left_title.get_color()) == "#ff0000"
    assert to_hex(ax.xaxis.label.get_color()) == "#00aa00"
    # The horizontal gap: the left title in from the plot's side.
    import numpy as np
    def left_x(pad_x):
        o = mr.options_for({"titles": dict(p.titles(), pad_x=pad_x), "section": p.section()})
        f = sr.build_figure({}, [_section_layer()], 700, 400, 100.0, o)
        f.canvas.draw()
        return f.axes[0]._left_title.get_window_extent().x0
    assert np.isclose(left_x(36.0) - left_x(0.0), 50.0, atol=1.0), "36 pt at 100 dpi: 50 px"
    # Its own (⚙) color first.
    p._set("ylabel_color", "#0000FF")
    opts = mr.options_for({"titles": p.titles(), "section": p.section()})
    ax = sr.build_figure({}, [_section_layer()], 700, 400, 100.0, opts).axes[0]
    assert to_hex(ax.yaxis.label.get_color()) == "#0000ff"
    from esdtools.export import section_code as SC
    code = "\n".join(SC._figure_lines([_section_layer()], opts))
    assert "color='#00AA00'" in code and "color='#0000FF'" in code
    assert "loc='left', color='#FF0000'" in code


def check_axes_card_and_ticks_per_axis():
    """(3), (4): Down and the log scales as buttons on one row, names above;
    ⚙ Ticks for each axis on its own (the vertical one as the horizontal
    until changed), Top and Right as wide as their words, Close red."""
    from matplotlib.ticker import AutoMinorLocator, NullLocator
    from esdtools.render import section_render as sr
    from esdtools.tools.plotter.section_ticks import SectionTicksDialog
    p = FigurePanel()
    p.invert.clicked[bool].emit(True)
    assert p.section()["y_invert"] == "yes"
    p.invert.clicked[bool].emit(False)
    assert p.section()["y_invert"] == "no"
    dlg = SectionTicksDialog(p)
    assert dlg.close_btn.property("danger")
    import inspect
    from esdtools.tools.plotter import section_ticks as ST
    assert "side.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)" in inspect.getsource(ST)
    dlg.blocks["x"]["direction"]._pick("in")
    assert dlg.blocks["y"]["direction"].value() == "in", "the vertical as the horizontal"
    dlg.blocks["y"]["minor"]._pick("count")
    dlg.right.click()
    sec = p.section()
    assert sec["y_minor"] == "count" and sec["minor"] == "off" and sec["ticks_right"]
    ax = sr.build_figure({}, [_section_layer()], 700, 400, 100.0,
                         mr.options_for({"section": sec})).axes[0]
    assert isinstance(ax.yaxis.get_minor_locator(), AutoMinorLocator)
    assert isinstance(ax.xaxis.get_minor_locator(), NullLocator)
    assert ax.yaxis.get_major_ticks()[0].tick2line.get_visible(), "on the right too"
    assert not ax.xaxis.get_major_ticks()[0].tick2line.get_visible()
    assert p.reset_grid(ask=False) and p.section()["y_minor"] is None



def check_axis_labels_window_side_by_side():
    """(4) ⚙ Axis labels: Horizontal and Vertical side by side, each name
    above its control; the text across; Size, Color, Symbols a row; Bold
    and Italic toggles (off: normal), no As tab / Normal / Upright."""
    from esdtools.ui.text_styles import TextPartsDialog
    values = {"xlabel": "", "ylabel": "", "size": 10.0, "weight": "normal",
              "style": "normal"}
    d = TextPartsDialog(None, "Axis labels", (("xlabel", "Horizontal"), ("ylabel", "Vertical")),
                        lambda: values, values.__setitem__, rotation="ylabel", texts=True)
    assert d.side_by_side and d.tabs is None and set(d.reset_buttons) == {"xlabel", "ylabel"}
    assert d.minimumWidth() >= 800, "twice as wide"
    w = d._w["ylabel"]
    assert {"text", "size", "color", "symbols", "bold", "italic", "rotation"} <= set(w)
    w["bold"].clicked[bool].emit(True)
    assert values["ylabel_weight"] == "bold"
    w["bold"].clicked[bool].emit(False)
    assert values["ylabel_weight"] == "normal"
    values["style"] = "italic"                       # the tab's Italic: lit, as it is drawn
    d.sync()
    assert d._w["xlabel"]["italic"].isChecked()
    d._reset("ylabel")
    assert values["ylabel_weight"] == "" and d.reset_buttons["ylabel"].property("danger")
    # Three titles: one tab each, as before.
    t = TextPartsDialog(None, "Titles", (("left", "L"), ("center", "C"), ("right", "R")),
                        lambda: values, values.__setitem__)
    assert not t.side_by_side and t.tabs is not None


def check_degree_numbers_in_axis_labels_window():
    """⚙ Axis labels: Latitude 30°S | -30 and Longitude 120°W | 240, kept in
    the section options; Reset puts them back."""
    p = FigurePanel()
    p._open_axes_dialog()
    assert p.lat_format.value() == "signed" and p.lon_format.value() == "360"
    p.lat_format.changed.emit("ns")
    p.lon_format.changed.emit("ew")
    assert p.section()["label_lat_format"] == "ns" and p.section()["label_lon_format"] == "ew"
    p._axes_dialog.sync()
    assert p.lat_format.value() == "ns" and p.lon_format.value() == "ew"
    assert p.reset_axis_labels(ask=False)
    assert p.section()["label_lat_format"] == "signed"
    assert p.section()["label_lon_format"] == "360"



def check_plot_background():
    """Figure tab › Plot background: a color for the figure round a Section,
    Hovmöller or line plot (None: the theme's), with its own Reset."""
    p = FigurePanel()
    assert p.section()["figure_color"] is None
    p._set("figure_color", "#101010")
    p._show_background()
    assert p.section()["figure_color"] == "#101010"
    assert p.reset_background(ask=False) and p.section()["figure_color"] is None
    assert p.background_reset.text().endswith("Reset")


common.checks(check_plot_background, check_degree_numbers_in_axis_labels_window, check_axes_and_ranges_resets_and_figure, check_resets, check_grid_lines,
              check_dropped_files, check_titles_and_axis_labels_like_the_map,
              check_axes_card_and_ticks_per_axis, check_axis_labels_window_side_by_side,
              name="figure tab")
