"""The Map tab's cards this round: Map content's Reset and its settings
buttons under what they go with (Line styles under Rivers, Background under
Relief, Detail under High); Coastlines & gridlines in thirds with a Reset;
Titles' Reset (a true one); the Gridlines window's 20°S or -20°; reset
buttons with ↺ (resets) or the bin (removing), each turning with the hover;
the Overlays list without the gridline labels (no hidden rows); Load Data's
Grid file row, and the time-bounds switch in the Timestep box."""
import common  # noqa: F401  (the stand-in Qt, the paths)

from esdtools.ui import theme

theme.apply_theme("light")


def check_content_and_lines_cards():
    from esdtools.maps import codegen as cg
    from esdtools.tools.map_workspace import map_panel as MP
    mp = MP.MapPanel()
    states = []
    mp.stateChanged.connect(states.append)
    mp._on_content("rivers", True)
    mp._on_content("background", "relief")
    mp._set_line("borders", "width", 3.0)
    mp._on_overlay("land", True)
    assert not mp._reset_content_card(), "asked first (Cancel)"
    assert mp._reset_content_card(ask=False)
    c = states[-1]["content"]
    from esdtools.core import map_bridge as mb
    assert c["rivers"] is False and c["background"] == mb.default_state()["content"]["background"]
    assert cg.line_spec(c, "borders") == cg.DEFAULT_CONTENT["lines"]["borders"]
    assert not mp.overlay()["land"]
    mp._set_line("gridlines", "width", 2.5)
    mp._set_line("gridlines", "style", ":")
    assert mp._reset_lines_card(ask=False)
    c = states[-1]["content"]
    assert cg.line_spec(c, "gridlines") == cg.DEFAULT_CONTENT["lines"]["gridlines"]
    # One card, Gridlines & labels: its one Reset puts the labels back too.
    mp._set_label("size", 13.0)
    mp._set_line("gridlines", "width", 2.5)
    assert mp._reset_lines_card(ask=False)
    assert cg.label_spec(states[-1]["content"])["size"] == \
        cg.DEFAULT_CONTENT["label_style"]["size"]
    src = open(MP.__file__).read()
    assert "GRIDLINES & LABELS" in src and '"GRIDLINE LABELS"' not in src
    assert 'C.label("Coastlines", T.LABEL)' in src and 'C.label("Labels", T.LABEL)' in src
    assert mp.load_btn.minimumWidth() >= 0.6 * max(mp._studio_shares), "Load: not narrow"
    # (2) The gridlines' chip, width and pattern a third each, as the labels' row.
    assert "for c, widget in enumerate((sw, width, self.pattern_combo)):" in src
    # (1) The frame's color and width a third each, as Coastlines'.
    assert '("Width", self.outline_width, 1), ("", QWidget(), 1)])' in src
    # (3) Titles: a color beside Bold and Italic; Symbols under Variable.
    mp._set_title("color", "#FF0000")
    mp._show_title_color()
    assert mp.title_color.color() == "#FF0000"
    assert "self.title_symbols = symbols_token(" in src
    mp._set_label("size", 14.0)
    assert mp._reset_lines_card(ask=False)
    assert cg.label_spec(states[-1]["content"])["size"] == \
        cg.DEFAULT_CONTENT["label_style"]["size"]
    # Axis labels: Reset.
    mp._set_axes("xlabel", "Longitude")
    assert mp._reset_axes(ask=False) and mp.axis_labels()["xlabel"] == ""
    # Titles: Reset empties them and puts the look back.
    mp._set_title("left", "T")
    mp._set_title("size", 20.0)
    assert mp.clear_titles_btn.text() == "Reset"
    assert mp._reset_titles(ask=False)
    assert mp.titles()["left"] == "" and mp.titles()["size"] != 20.0
    # The settings buttons, renamed.
    from esdtools.ui.studio_theme import __name__ as _n  # noqa: F401
    import inspect
    src = inspect.getsource(MP.MapPanel._build_content_card)
    assert '"Background…"' in src and '"Detail…"' in src and '"Line styles…"' in src
    assert src.index('"Line styles…"') > src.index("CONTENT_TOGGLES"), "under Rivers"


def check_gridlines_window_numbers():
    from esdtools.maps import codegen as cg
    from esdtools.ui.maps import dialogs as D
    got = []
    dlg = D.GridLabelDialog(cg.normalize({"projection": "PlateCarree"})["content"])
    dlg.changed.connect(lambda path, v, commit: got.append((path, v)))
    dlg.lat_format._pick("signed")
    dlg.lon_format._pick("360")
    assert got[-2][1]["lat_format"] == "signed" and got[-1][1]["lon_format"] == "360"


def check_reset_icons():
    from esdtools.ui import controls as C
    from esdtools.ui.widgets import DangerButton
    b = C.danger_style(C.ghost_button("Reset map"))
    assert b.property("resetIcon") and getattr(b, "_hover_icon", None) is not None
    d = C.danger_style(C.ghost_button("Delete all"))
    assert not d.property("resetIcon"), "the bin is for removing, ↺ for resets"
    r = DangerButton("Reset", "trash")
    hi = r._hover_icon
    assert hi._icons[0] is not hi._icons[1], "another icon on the red fill"
    x = DangerButton("Delete layer", "trash")
    assert x._hover_icon is not None


def check_overlays_list_without_grid_labels():
    from esdtools.tools.map_workspace import overlay_panel as OP
    p = OP.OverlaysPanel()
    p.add_grid_label(10.0, 41.0)
    p.add_drawn({"kind": "marker", "points": [[0.0, 0.0]]})
    p.add_grid_label(20.0, 51.0)
    assert p.list.count() == 1 and p._list_rows == [1]
    p.select(1)
    assert p.list.currentRow() == 0
    p.select(2)                                 # (a gridline label chosen on the map)
    assert p.list.currentRow() == -1
    p._on_row(0)
    assert p.selected_index() == 1


def check_grid_file_row():
    import types
    from esdtools.app import load_page as LP
    from esdtools.core import data_model as dm
    from esdtools.core import grid_file as GF
    ed = LP.LayerEditor(dm.LayerSpec(name="L", path="d.nc"), dm.DatasetStore())
    var = dm.VarInfo("PHIS", dims=("ncol",), shape=(48600,), grid="unstructured",
                     lat_name="lat", lon_name="lon", y_dim="ncol", x_dim="ncol")
    var.plottable = True
    info = types.SimpleNamespace(variables={"PHIS": var}, grid_file="", grid_cells={},
                                 dataset=types.SimpleNamespace(variables={}), path="d.nc")
    ed.info = info
    ed._show_grid_file(info)
    assert ed.grid_row.isVisible() and "triangles" in ed.grid_note.text()
    calls = []
    real = GF.attach
    GF.attach = lambda inf, path: calls.append(path) or setattr(inf, "grid_file", path) or "ok"
    try:
        ed._fill_var_combo = lambda current=None: current
        ed._on_variable_changed = lambda *a: None
        assert ed._set_grid_file("/x/ne30pg3_scrip.nc")
    finally:
        GF.attach = real
    assert calls == ["/x/ne30pg3_scrip.nc"] and ed.layer.grid_file == "/x/ne30pg3_scrip.nc"
    assert ed.grid_clear.isVisible()


def check_legend_card_and_cities():
    from esdtools.tools.map_workspace import overlay_panel as OP
    p = OP.OverlaysPanel()
    ls = p.legend_settings
    assert p.legend_more_btn.text().strip().endswith("Legend")
    import inspect
    src = inspect.getsource(OP.OverlaysPanel._build_legend)
    assert src.index("bl.addWidget(self.legend_settings.show_chip)") < \
        src.index("bl.addWidget(self.legend_reset_btn)"), "Reset at the right of Show"
    body = [p.legend_card.body.itemAt(i) for i in range(p.legend_card.body.count())]
    last = body[-1].layout()
    assert last is not None and last.itemAt(last.count() - 1).widget() is p.legend_more_btn, \
        "⚙ Legend at the bottom right"
    assert ls.title_row not in [b.widget() for b in body], "no title box on the card"
    p._set_legend("frame", False)
    assert not ls.frame_rows.isVisible(), "the frame's settings only while it is on"
    p._set_legend("frame", True)
    assert ls.frame_rows.isVisible()
    p._set_legend("show", "auto")
    p._set_legend("ncol", 3)
    assert not p.reset_legend(), "asked first"
    assert p.reset_legend(ask=False) and p.legend()["ncol"] == 1 and p.legend()["show"] == "off"
    got = []
    p.contentChanged.connect(lambda path, v, c: got.append(v))
    assert p.city_clear.text() == "Reset"
    p._clear_cities()
    assert got[-1]["cities"] is False and got[-1]["city_style"]["names"] == []


def check_layer_tab_delete():
    import numpy as np
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    from esdtools.tools.plotter import layer_panel as lp
    lat, lon = np.linspace(-80, 80, 9), np.linspace(0, 340, 18)
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat,
                     z=np.ma.masked_array(np.ones((9, 18))), settings=mr.settings_for("filled", {}))
    panel = lp.LayerPanel(layer, "label", data=d)
    asked = []
    panel.deleteRequested.connect(lambda: asked.append(1))
    assert panel.delete_btn.text().replace("&", "") == "Delete layer"
    import inspect
    src = inspect.getsource(lp.LayerPanel.__init__)
    assert "self.delete_btn.hide()" in src, "(1) Delete layer: in the page's top bar now"
    assert not panel.reset_btn.isVisible(), "Reset layer: in the deck (SETTINGS FOR)"
    panel.delete_btn.click()
    assert asked == [1]


def check_view_card_and_label_card():
    from esdtools.tools.map_workspace import map_panel as MP
    mp = MP.MapPanel()
    assert [b.text() for b, _v in mp.shape_seg._buttons] == ["As the view", "Circle", "Wedge", "As the data"]
    assert not hasattr(mp, "circle_chip"), "Circle is a Shape, for every projection"
    assert hasattr(mp, "label_swatch") and hasattr(mp, "grid_box")
    states = []
    mp.stateChanged.connect(states.append)
    mp.shape_seg._pick("circle")
    mp.frame_seg._pick("alternating")
    mp._reset_view()
    from esdtools.maps import codegen as cg
    e = cg.edge_spec(states[-1]["content"])
    assert e["shape"] == "view" and e["frame"] == "plain", "View's Reset: shape and frame too"
    from esdtools.ui.maps import dialogs as D
    dlg = D.GridLabelDialog(states[-1]["content"])
    assert not dlg._labels_card.isVisible(), "the labels: ⚙ Labels, one place"


def check_shape_as_the_data():
    """View › Shape: four in a 2 x 2 grid; As the data takes the outline of
    the data's grid from the Plot page (none: the map as the view)."""
    from esdtools.maps import codegen as cg
    from esdtools.tools.map_workspace import map_panel as MP
    mp = MP.MapPanel()
    src = open(MP.__file__).read()
    assert "columns=2" in src[src.index("self.shape_seg = C.Segmented"):][:200]
    assert [v for _t, v in cg.EDGE_SHAPES] == ["view", "circle", "wedge", "data"]
    said = []
    mp.message.connect(said.append)
    mp._on_shape("data")                       # no Plot page: no outline
    assert said and cg.edge_spec(mp.state()["content"])["shape"] == "data"
    assert not cg.is_data_shaped(mp.state())
    ring = [[-60, 50], [20, 50], [20, 85], [-60, 85]]
    mp.data_ring_source = lambda: ring
    mp._on_shape("data")
    assert cg.edge_spec(mp.state()["content"])["ring"] == ring and cg.is_data_shaped(mp.state())
    mp._on_shape("view")
    assert not cg.is_cut(mp.state())


def check_no_frame_and_title_sizes():
    from esdtools.maps import codegen as cg
    from esdtools.tools.map_workspace import map_panel as MP
    mp = MP.MapPanel()
    states = []
    mp.stateChanged.connect(states.append)
    mp.frame_seg._pick("plain")                       # the chosen one clicked again: off
    e = cg.edge_spec(states[-1]["content"])
    assert e["frame"] == cg.NO_FRAME and mp.frame_seg.value() == cg.NO_FRAME
    assert not mp.outline_row.isVisible() and not mp.frame_row.isVisible()
    mp.frame_seg._pick("alternating")
    assert cg.edge_spec(states[-1]["content"])["frame"] == "alternating"
    import inspect
    src = inspect.getsource(cg)
    assert 'spines["geo"].set_visible(False)' in src, "no frame: the outline hidden"
    # Titles: each its own size above its box; no shared size; Bold, Italic at the left.
    assert not hasattr(mp, "title_size")
    assert set(mp.title_sizes) == {"left", "center", "right"}
    assert mp.title_sizes["left"].is_auto(), "grey: the usual size"
    mp.title_sizes["left"].valueEdited.emit(18.0)
    assert mp.titles()["left_size"] == 18.0
    mp.title_sizes["left"].valueEdited.emit(0.0)
    assert mp.titles()["left_size"] is None and mp.title_sizes["left"].is_auto()



def check_one_blue_hidden_layers_and_fonts():
    """(1) Every chosen thing the one accent blue, flat; (2) a hidden layer's
    deck buttons struck through with an eye-off icon, no "(hidden)" cut off;
    (3), (4) Land, Ocean and Add line at the buttons' size; (5) the labels'
    color and size as wide as the gridlines' above."""
    from esdtools.ui import theme as TH
    from esdtools.ui import icons
    assert TH.NAV_ACTIVE == TH.NAV_ACTIVE_TOP == TH.LAYER_ACTIVE == TH.ACCENT
    from esdtools.core import theme_spec as TS
    derived = TH._derive(TS.complete({"accent": "#2563EB", "light": True}))
    assert derived["NAV_ACTIVE"] == derived["LAYER_ACTIVE"] == "#2563EB"
    assert "eye_off" in icons.ICON_NAMES
    from esdtools.tools.map_workspace import workspace as WS
    # A hidden tab: grey, its words dimmer and struck through (a shown one isn't).
    assert "line-through" in WS._deck_button_qss(False, True)
    assert "line-through" not in WS._deck_button_qss(False, False)
    assert WS.CT.SIDEBAR_MUTED in WS._deck_button_qss(False, True)
    assert WS._hidden_key(False)[0] in WS._deck_button_qss(False, True)
    tabs = WS.DeckTabs()
    from PySide6.QtWidgets import QWidget
    page = QWidget()
    tabs.addTab(page, "Layer 1")
    tabs.set_tab_hidden_layer(page, True)
    btn = tabs.buttons()[0]
    assert btn.text() == "Layer 1" and btn.is_hidden() and "hidden" in btn.toolTip()
    tabs.set_tab_hidden_layer(page, False)
    assert not tabs.buttons()[0].is_hidden()
    from esdtools.tools.plotter import plot_page  # noqa: F401
    src = common.page_source("plot", "tools/plotter")
    assert '(hidden)")' not in src and "set_tab_hidden_layer(panel, not panel.layer.visible)" in src
    import inspect
    from esdtools.ui import controls as UC
    assert "(T.BUTTON_FS, 8) if self._prefix" in inspect.getsource(UC.ColorSwatch._restyle)
    from esdtools.ui.maps import marked_lines as ML
    assert "font_size=T.BUTTON_FS" in inspect.getsource(ML.MarkedLinesEditor._button)
    from esdtools.tools.map_workspace import map_panel as MP
    src = open(MP.__file__).read()
    assert "follow_width(self, grid_sw, [self.label_swatch])" in src
    assert "follow_width(self, grid_width, [self.label_size])" in src

common.checks(check_no_frame_and_title_sizes, check_shape_as_the_data, check_legend_card_and_cities, check_layer_tab_delete,
              check_view_card_and_label_card, check_content_and_lines_cards, check_gridlines_window_numbers, check_reset_icons,
              check_overlays_list_without_grid_labels, check_grid_file_row,
              check_one_blue_hidden_layers_and_fonts, name="map cards")
