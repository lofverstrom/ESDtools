"""The interface's details: tooltips over a selector-less style sheet shown
for the window (opaque); questions with their buttons in place (the risky
one red at the left, Cancel apart); Reset layer; No contours at the Levels
card's lower right; a gridded layer's Grid cells; the Map tab's Shape,
frame & labels card (nothing on until chosen)."""
import common  # noqa: F401  (the stand-in Qt, the paths)

import numpy as np

from esdtools.ui import theme

theme.apply_theme("light")


def check_tooltip_owner():
    from PySide6.QtWidgets import QLabel, QWidget
    from esdtools.ui import tooltips
    win = QWidget()
    plain = QLabel("Show layers", win)
    plain.setStyleSheet("color: grey; background: transparent;")
    picked = QLabel("Shape", win)
    picked.setStyleSheet("QLabel { color: grey; background: transparent; }")
    inner = QLabel("x", plain)                  # a parent's plain sheet reaches it too
    for w in (plain, picked, inner):
        w.window = lambda: win                  # (the stand-in's window() is itself)
    assert tooltips._plain_sheet(plain) and not tooltips._plain_sheet(picked)
    assert tooltips._style_owner(plain) is win
    assert tooltips._style_owner(picked) is picked
    assert tooltips._style_owner(inner) is win


def check_ask_buttons_in_place():
    from PySide6.QtWidgets import QWidget
    from esdtools.ui import widgets
    parent = QWidget()
    assert widgets.ask(parent, "t", "q", [("Reset layer", "yes", "Danger"), None,
                                          ("Cancel", "no", "Ghost")], default="no") == ""
    dlg = parent._ask_dialog
    keys = list(dlg.ask_buttons)
    assert keys == ["yes", "no"], "the risky one first (left)"
    assert dlg.ask_buttons["yes"].objectName() == "Danger"
    assert dlg.ask_buttons["no"].objectName() == "Ghost"
    dlg.ask_buttons["yes"].click()
    # confirm() uses it: the word asked for in red at the left.
    real = widgets.ask
    seen = {}
    widgets.ask = lambda p, t, x, b, default="", min_width=0: seen.update(b=b, d=default) or "yes"
    try:
        assert widgets.confirm(parent, "Load plot", "Replaces the layers", yes="Load plot")
    finally:
        widgets.ask = real
    assert seen["b"][0] == ("Load plot", "yes", "Danger") and seen["b"][1] is None
    assert seen["d"] == "no", "Enter can't destroy"


def check_close_and_quit_questions():
    from esdtools.app import window
    from esdtools.ui import widgets, shell
    asked = []
    real = widgets.ask
    widgets.ask = lambda p, t, x, b, default="", min_width=0: asked.append((b, default)) or ""
    try:
        cw = window.MainWindow()
        assert cw._ask_close(True, "a.pstudio") == "cancel"
        assert cw._ask_close(False, "") == "cancel"
        shell.confirm_quit(type("A", (), {"applicationName": lambda s: "Plot Studio",
                                          "activeWindow": lambda s: None})())
    finally:
        widgets.ask = real
    saved, unsaved, quit_ = asked
    assert saved[0][0][1] == "cancel" and saved[0][1] is None and saved[0][2][1] == "close"
    assert [b[1] if b else None for b in unsaved[0]] == ["leave", None, "cancel", None, "save"]
    assert quit_[0][0][1] == "cancel" and quit_[1] == "cancel", "Cancel at the left, the default"


def _gridded_panel(grid="regular", kind="gridded"):
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    from esdtools.tools.plotter import layer_panel as lp
    lat = np.linspace(-80, 80, 9)
    lon = np.linspace(0, 340, 18)
    z = np.cos(np.radians(lat))[:, None] + 0 * lon[None, :]
    layer = dm.LayerSpec(name="T", variable="tas", plot_type=kind)
    d = mr.LayerData(index=0, kind=kind, name="T", lon=lon, lat=lat, z=np.ma.masked_array(z),
                     units="K", label="T", when="", settings=mr.settings_for(kind, {}))
    d.grid = grid
    return lp.LayerPanel(layer, "label", data=d)


def check_reset_layer_and_no_contours():
    p = _gridded_panel(kind="contour")
    assert p.reset_btn.text() == "Reset layer"
    assert p.no_contours_btn is not None


def check_grid_cells():
    p = _gridded_panel()
    assert p.cells_seg.value() == "fill" and not p.cell_style_row.isVisible()
    p.cells_seg._pick("both")
    assert p.layer.settings["cells"] == "both" and p.cell_style_row.isVisible()
    assert "merged" in p.cells_note.text()
    p.cells_seg._pick("edges")
    p.cell_width.valueEdited.emit(1.25)
    assert p.layer.settings["cell_width"] == 1.25
    from esdtools.render.colorbars import shaded
    assert not shaded(p.layer.settings), "edges only: no colors, no colorbar"
    u = _gridded_panel(grid="unstructured")
    u.cells_seg._pick("both")
    assert "triangles" in u.cells_note.text()
    assert getattr(_gridded_panel(kind="filled"), "cells_row", None) is None, "gridded only"


def check_shape_frame_labels_card():
    from esdtools.maps import codegen as cg
    from esdtools.tools.map_workspace import map_panel as MP
    mp = MP.MapPanel()
    states = []
    mp.stateChanged.connect(states.append)
    assert mp.shape_seg.value() == "view" and mp.frame_seg.value() == "plain"
    assert not mp.wedge_box.isVisible() and not mp.frame_row.isVisible()
    assert mp.outline_row.isVisible(), "a plain frame: its color and width"
    assert mp.place_seg.value() == "edges" and not mp.along_row.isVisible()
    assert not hasattr(mp, "wedge_from_view"), "the wedge starts from the view itself"
    mp._view_box = lambda: {"lon0": -40.0, "lon1": 30.0, "lat0": 35.0, "lat1": 72.0}
    mp.shape_seg._pick("wedge")
    edge = cg.edge_spec(states[-1]["content"])
    assert edge["shape"] == "wedge" and (edge["lon0"], edge["lat1"]) == (-40.0, 72.0)
    assert mp.wedge_box.isVisible() and mp.wedge_fields["lat0"].value() == 35.0
    mp.wedge_fields["lat0"].committed.emit(40.0)
    assert cg.edge_spec(states[-1]["content"])["lat0"] == 40.0
    mp.frame_seg._pick("alternating")
    assert mp.frame_row.isVisible() and not mp.outline_row.isVisible()
    mp.frame_step.valueEdited.emit(15.0)
    assert cg.edge_spec(states[-1]["content"])["step"] == 15.0
    mp.frame_seg._pick("plain")
    mp.outline_width.valueEdited.emit(2.5)
    assert cg.edge_spec(states[-1]["content"])["outline_width"] == 2.5
    mp.place_seg._pick("along")
    assert mp.along_row.isVisible()
    ls = cg.label_spec(states[-1]["content"])
    assert ls["along_lons"] == [0.0] and ls["along_lats"] == [50.0], \
        "the first time: lines in the middle of what the map shows"
    mp.along_lats.setText("30S, 0, 60N")
    mp._set_along(mp.along_lats, "along_lats")
    assert cg.label_spec(states[-1]["content"])["along_lats"] == [-30.0, 0.0, 60.0]
    for key, text, want in (("lats_from", "40N", 40.0), ("lats_to", "80", 80.0),
                            ("lats_every", "10", 10.0), ("lons_every", "", None)):
        mp.along_edits[key].setText(text)
        mp._set_along(mp.along_edits[key], key)
        assert cg.label_spec(states[-1]["content"])[key] == want, key
    mp.along_lons.setText("abc")
    mp._set_along(mp.along_lons, "along_lons")
    assert "not a number" in mp.along_note.text()
    mp.place_seg._pick("hand")
    assert mp.grid_box.isVisible() and not mp.along_row.isVisible()
    # The wedge as it was, back from As the view (while the window is open).
    mp.shape_seg._pick("wedge")
    mp.wedge_fields["lon0"].committed.emit(-55.0)
    mp.shape_seg._pick("view")
    mp._view_box = lambda: {"lon0": 0.0, "lon1": 10.0, "lat0": 0.0, "lat1": 10.0}
    mp.shape_seg._pick("wedge")
    assert cg.edge_spec(states[-1]["content"])["lon0"] == -55.0, "remembered"
    # ⚙ Labels: numbers, look, the figure's background.
    mp.show_label_settings()
    d = mp.label_settings_dialog
    d.lon_seg._pick("360")
    assert cg.label_spec(states[-1]["content"])["lon_format"] == "360"
    d.box_seg._pick("halo")
    assert d.zorder.value() == 7.0, "over everything, the frame too"
    d.zorder.valueEdited.emit(30.0)
    ls = cg.label_spec(states[-1]["content"])
    assert ls["box"] == "halo" and ls["zorder"] == 30.0
    from esdtools.tools.map_workspace import label_settings as LS
    assert LS.CHIP_W >= 100 and d.fill.width() >= 100, "the color's code fits"
    # Every label setting is there: size, color, bold, italic, font, sides, gaps.
    d.size.valueEdited.emit(12.0)
    d.bold.click()
    d.italic.click()
    d.family._pick("serif")
    top_before = cg.label_spec(states[-1]["content"])["sides"]["top"]
    d.sides["top"].click()
    d.pad_lat.valueEdited.emit(9.0)
    d.hand_snap._pick("corner")
    ls = cg.label_spec(states[-1]["content"])
    assert (ls["size"], ls["weight"], ls["style"], ls["family"]) == (12.0, "bold", "italic",
                                                                     "serif")
    assert ls["sides"]["top"] is (not top_before) and ls["pad_lat"] == 9.0 and ls["hand_snap"] == "corner"
    assert d.hand_group.isEnabled() is (ls["place"] == "hand")
    d.reset_btn.click()
    ls = cg.label_spec(states[-1]["content"])
    assert ls["size"] == cg.DEFAULT_CONTENT["label_style"]["size"] and ls["place"] == "hand", \
        "Reset labels: the look back, where they go kept"
    d._set_edge("figure_color", "#EEEEEE")
    assert cg.edge_spec(states[-1]["content"])["figure_color"] == "#EEEEEE"


def check_grid_labels_placed_by_hand():
    """The Overlays tab's Grid label: a click places a label on the nearest
    gridline (snapped), its words the line's value; dragged, it keeps to
    the line; a plain text afterwards is still plain."""
    from esdtools.render import overlays as ov
    from esdtools.tools.map_workspace import overlay_panel as OP
    lab = ov.grid_label(23.0, 58.7, [], 10.0)
    assert lab["grid"] == "lat" and lab["points"][0][1] == 60.0 and lab["text"] == "60°N"
    lab2 = ov.grid_label(-119.2, 13.0, [lab], 10.0)
    assert lab2["grid"] == "lon" and lab2["points"][0][0] == -120.0
    assert lab2["text"] == "120°W" and lab2["name"] == "Grid label 2"
    moved = ov.drag(lab, ("move",), (23.0, 60.0), (40.0, 47.0))
    assert moved["points"][0] == [40.0, 50.0] and moved["text"] == "50°N"
    plain = ov.new_item("text", [(0, 0)], (), [lab])
    assert plain["grid"] == "" and plain["text"] == "Label"
    assert ov.degrees_text(-30, "lat") == "30°S" and ov.degrees_text(180, "lon") == "180°"
    panel = OP.OverlaysPanel()
    assert "gridlabel" not in panel.tool_chips, "placed from the Map tab now"
    asked, said = [], []
    panel.toolRequested.connect(asked.append)
    panel.gridToolChanged.connect(said.append)
    panel.set_grid_tool(True)
    assert asked[-1] == "text", "the map places it with a click, as a text"
    panel.set_tool("text")                      # (the map says which tool is on)
    assert panel.grid_tool_on() and said[-1] is True
    panel.add_drawn({"kind": "text", "points": [[5.0, -31.0]]})
    assert panel.items()[-1]["text"] == "30°S"


def check_levels_grid_and_growing_box():
    """Levels & range on a contour layer: Automatic, Symmetric, Manual and No
    contours in a 2 x 2 grid; the Manual levels in a box that grows with its
    text; the Labels card's rows; Above land & ocean fills as wide as its words."""
    p = _gridded_panel(kind="contour")
    seg = p.range_seg
    assert [b.text() for b, _v in seg._buttons] == ["Automatic", "Symmetric", "Manual"]
    assert getattr(seg, "grid", None) is not None, "a grid of two columns"
    from esdtools.ui import controls
    assert isinstance(p.levels_edit, controls.GrowingEdit)
    p.levels_edit.setText("0, 5, 10")
    assert p.levels_edit.text() == "0, 5, 10"
    got = []
    p.levels_edit.editingFinished.connect(lambda: got.append(1))
    p.levels_edit.editingFinished.emit()
    assert got
    assert p.labels_chip.text() == "Label the lines"
    assert p.label_inline.text() == "Break line under labels"
    assert p.order_chip.text() == "Above land && ocean fills"
    f = _gridded_panel(kind="filled")
    assert getattr(f.range_seg, "grid", None) is None, "one row without No contours"


def check_draw_against_other_coordinates():
    """Pre-process › Coordinates: a latitude and a longitude picked apart,
    from any of the file's on the grid (the automatic choice can be wrong)."""
    import types
    from esdtools.app import preprocess_page as pp
    from esdtools.core import data_model as dm
    from esdtools.core.steps import coords as CS
    real = CS.coordinate_choices
    CS.coordinate_choices = lambda info, var: (["TLAT", "ULAT"], ["TLONG", "ULONG"])
    var = dm.VarInfo(name="TEMP", lat_name="TLAT", lon_name="TLONG", grid="curvilinear")
    info = types.SimpleNamespace(variables={"TEMP": var}, dataset=None, path="pop.nc")
    matched = []
    real_match = CS.match_coords
    CS.match_coords = lambda spec, inf: matched.append(dict(spec.processing)) or True
    try:
        page = pp.PreprocessPage(dm.DatasetStore())
        page.store = types.SimpleNamespace(get=lambda path: info)
        spec = dm.LayerSpec(name="T", path="pop.nc", variable="TEMP")
        other = dm.LayerSpec(name="T2", path="pop.nc", variable="TEMP")
        page.layers, page.index = [spec, other], 0
        page._sync_coords_pick(spec, var)
        assert page.coords_pick_row.isVisible()
        assert page.coords_lat.count() == 2 and page.coords_lon.count() == 2
        page.coords_lat.setCurrentIndex(1)
        page._on_coords_pick(1)
        assert spec.processing[CS.COORDS_LAT] == "ULAT"
        assert spec.processing[CS.COORDS_LON] == "TLONG", "each picked on its own"
        assert other.processing[CS.COORDS_LAT] == "ULAT", "every layer of the variable"
        assert matched
        CS.coordinate_choices = lambda info, var: (["TLAT"], ["TLONG"])
        page._sync_coords_pick(spec, var)
        assert not page.coords_pick_row.isVisible(), "no choice: hidden"
    finally:
        CS.coordinate_choices, CS.match_coords = real, real_match


def check_grid_label_settings():
    """The Map tab's By hand: a table (Latitude, Longitude, Label); Place
    labels on the map keeps placing (each click a label, even though the map
    switches its tool off before handing the click over); + Add; a number
    typed moves a label, a label typed (60°N) moves it to that line; Remove,
    Remove all; their look from ⚙ Labels (look_from_labels); hidden from the
    Overlays list."""
    from esdtools.maps import codegen as cg
    from esdtools.tools.map_workspace import overlay_panel as OP
    from esdtools.tools.map_workspace import grid_label_settings as GL
    panel = OP.OverlaysPanel()
    box = GL.GridLabelsBox()
    box.center = lambda: (-40.0, 62.0)
    box.attach(panel)
    assert box.look is panel.grid_look
    ls = dict(cg.label_spec({}), hand_snap="corner", hand_axis="lon", lon_format="360")
    box.set_look(GL.look_from_labels(ls, cg.palette({"style": "light"})))
    box.place_chip.click()
    assert panel.grid_tool_on() and box.place_chip.isChecked()
    # The map: tool off first (canvas._place), then the click.
    panel.set_tool("")
    panel.add_drawn({"kind": "text", "points": [[-118.0, 33.0]], "tool": "text"})
    it = panel.items()[-1]
    assert it["grid"] == "lon" and it["points"][0] == [-120.0, 30.0] and it["text"] == "240°", it
    assert panel.grid_tool_on(), "placing goes on"
    panel.set_tool("text")
    panel.set_tool("")
    panel.add_drawn({"kind": "text", "points": [[12.0, 51.0]], "tool": "text"})
    assert box.table.rowCount() == 2
    assert box.table.item(0, 2).text() == "240°" and box.table.item(0, 0).text() == "30"
    assert panel.list.count() == 0, "listed in the Map tab, not the Overlays"
    # The look from ⚙ Labels: every label at once.
    box.set_look(GL.look_from_labels(dict(ls, size=14.0, box="none"), cg.palette({"style": "light"})))
    assert all(i["fontsize"] == 14.0 and i["box"] == "none" for i in panel.items())
    box._add()
    assert box.table.rowCount() == 3 and panel.items()[-1]["points"][0][1] == 60.0
    # Typed: a latitude moves it (kept there, off the gridlines), a label to its line.
    box.table.item(0, 0).setText("33.5")
    box._on_cell(0, 0)
    assert panel.items()[0]["points"][0] == [-120.0, 33.5]
    assert panel.items()[0]["grid_snap"] == "none"
    box.table.item(1, 2).setText("60°N")
    box._on_cell(1, 2)
    assert panel.items()[1]["grid"] == "lat" and panel.items()[1]["points"][0][1] == 60.0
    box.table.item(1, 1).setText("nonsense")       # (cellChanged: _on_cell)
    assert box.note.isVisible() and box.table.item(1, 1).text() != "nonsense"
    box.table.selectRow(2)
    box._remove_one()
    assert len(panel.items()) == 2 and box.table.rowCount() == 2
    panel._delete_all()
    assert len(panel.items()) == 2, "the Overlays' Delete all leaves them (the Map tab's)"
    box._remove_all()
    assert panel.items() == [] and box.table.rowCount() == 0 and box.empty.isVisible()


def check_contour_labels_by_hand():
    p = _gridded_panel(kind="contour")
    p.labels_chip.setChecked(True)
    p.label_values.setText("0, 10")
    p._on_label_values()
    assert p.layer.settings["label_values"] == [0.0, 10.0]
    assert [b.text() for b, _v in p.label_angle_seg._buttons] == ["Along", "Fixed"]
    p.label_angle_seg._pick("fixed")
    p.label_angle.valueEdited.emit(45.0)
    assert p.layer.settings["label_angle"] == 45.0
    p.label_angle_seg._pick("line")
    assert p.layer.settings["label_angle"] is None
    assert not p.hand_box.isVisible()
    p.label_where_seg._pick("hand")
    assert p.layer.settings["label_where"] == "hand" and p.hand_box.isVisible()
    asked = []
    p.labelPlaceRequested.connect(asked.append)
    p.label_place_chip.click()
    assert asked == [True]
    p.add_label_spot(10.0, 50.0)
    p.add_label_spot(-20.0, 40.0)
    p.add_label_spot(100.0, -10.0)
    assert p.layer.settings["label_spots"] == [[10.0, 50.0], [-20.0, 40.0], [100.0, -10.0]]
    t = p.label_table
    assert t.rowCount() == 3 and t.item(0, 2).text() == "50.0°N"
    assert t.item(1, 1).text() == "20.0°W"
    assert p.label_remove_btn.property("danger") and p.label_clear_btn.property("danger")
    assert p.label_place_chip.text() == "Place on the figure"
    t.setCurrentCell(1, 1)
    p._remove_label_spot()
    assert p.layer.settings["label_spots"] == [[10.0, 50.0], [100.0, -10.0]]
    # Remove by clicking: the one nearest the click goes.
    p.label_erase_chip.click()
    assert not p.label_place_chip.isChecked() and p._label_click == "remove"
    p.add_label_spot(98.0, -12.0)
    assert p.layer.settings["label_spots"] == [[10.0, 50.0]]
    p.label_keep_chip.click()
    assert p.layer.settings["label_auto"] is True
    p._clear_label_spots()
    assert p.layer.settings["label_spots"] == [] and p.label_table.rowCount() == 0
    p._label_spots_from_auto()
    assert len(p.layer.settings["label_spots"]) > 0, "started from matplotlib's places"
    assert p.layer.settings["label_auto"] is False
    p.label_place_chip.click()
    assert p._label_click == "add"
    # The Plot page sends the map's clicks to the panel while placing.
    from esdtools.tools.plotter import plot_page
    page = plot_page.PlotPage.__new__(plot_page.PlotPage)
    page._label_placer = p
    n = len(p.layer.settings["label_spots"])
    plot_page.PlotPage.show_point_series(page, 5.0, 6.0)
    assert p.layer.settings["label_spots"][-1] == [5.0, 6.0]
    assert len(p.layer.settings["label_spots"]) == n + 1
    plot_page.PlotPage._on_point_tool_for_labels(page, False)
    assert page._label_placer is None and not p.label_place_chip.isChecked()
    p.label_where_seg._pick("auto")
    assert p.layer.settings["label_where"] == "auto" and not p.hand_box.isVisible()
    # A number typed in the table moves a label (30S, 120W on a map).
    p.label_where_seg._pick("hand")
    p._clear_label_spots()
    p.add_label_spot(10.0, 50.0)
    p.label_table.item(0, 2).setText("30S")
    p._on_label_cell(0, 2)
    assert p.layer.settings["label_spots"] == [[10.0, -30.0]]


def check_contour_labels_by_hand_on_a_section():
    """(5) On a Section: the plot's own x, y; the nearest label by each
    axis' extent; the table named by the axes; a click on the plot comes to
    the panel as x, y."""
    from esdtools.core import data_model as dm
    from esdtools.core import slicing
    from esdtools.render import map_render as mr
    from esdtools.tools.plotter import layer_panel as lp
    lat, dep = np.linspace(-30, 60, 10), np.linspace(0, 4000, 8)
    d = mr.LayerData(index=0, kind="contour", name="M", lon=lat, lat=dep,
                     z=np.ma.masked_array(np.outer(np.linspace(0, 1, 8), lat)), units="Sv",
                     label="M", when="", settings=mr.settings_for("contour", {}))
    d.view = "section"
    d.xaxis = slicing.Axis("lat", lat, "latitude")
    d.yaxis = slicing.Axis("depth", dep, "depth", down=True)
    p = lp.LayerPanel(dm.LayerSpec(name="M", variable="moc", plot_type="contour"), "M", data=d)
    p.label_where_seg._pick("hand")
    p.add_label_spot(0.0, 1000.0)
    p.add_label_spot(10.0, 3000.0)
    t = p.label_table
    assert t.item(0, 1).text() == "0" and t.item(0, 2).text() == "1000"
    assert p._label_heads() == ["#", "lat", "depth"]
    # 9 apart along a 90-wide axis is further than 1000 down a 4000 one ...
    p.label_erase_chip.click()
    p.add_label_spot(9.0, 2000.0)
    assert p.layer.settings["label_spots"] == [[0.0, 1000.0]], p.layer.settings["label_spots"]
    # The plot's clicks: x, y while the point tool is on.
    import inspect
    from esdtools.tools.map_workspace import canvas as CV
    src = inspect.getsource(CV)
    assert "self.pointPicked.emit(float(xy[0]), float(xy[1]))" in src


def check_line_and_markers_card():
    """A layer with one dimension: Line and markers (Show a line, markers or
    both; the markers' shape, size, fill and edge)."""
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    from esdtools.tools.plotter import layer_panel as lp
    t = np.arange(10.0)
    layer = dm.LayerSpec(name="S", variable="value", view="section",
                         axes={"x": "time", "y": ""})
    layer.settings["series"] = "markers"
    d = mr.LayerData(index=0, kind="line", name="S", lon=t, lat=np.zeros(0), z=t * 2,
                     view="line", settings=mr.settings_for("line", layer.settings))
    p = lp.LayerPanel(layer, "label", data=d)
    assert p.kind == "line" and p.series_seg.value() == "markers"
    assert not p.line_rows[0].isEnabled() and p.marker_rows[0].isEnabled()
    p.line_marker.setCurrentIndex(p.line_marker.findData("s"))
    assert layer.settings["marker"] == "s" and layer.settings["marker_shape"] == "s"
    p.marker_size.committed.emit(9.0)
    assert layer.settings["markersize"] == 9.0
    p.series_seg._pick("line")
    assert layer.settings["series"] == "line" and layer.settings["marker"] == ""
    assert p.line_rows[0].isEnabled() and not p.marker_rows[0].isEnabled()
    p.series_seg._pick("both")
    assert layer.settings["marker"] == "s", "its shape kept"


def check_legend_card():
    """Overlays › Legend: Where, x and y at the top; Box width, Padding,
    Between and the keys' sizes in ⚙ Settings only."""
    from esdtools.tools.map_workspace import overlay_panel as OP
    panel = OP.OverlaysPanel()
    ls = panel.legend_settings
    assert all(not r.isVisible() for r in ls.size_rows), "in the window only"
    body = panel.legend_card.body
    order = [body.itemAt(i).widget() for i in range(body.count())]
    assert ls.xy_row in order and order.index(ls.xy_row) < order.index(ls), "Where first"
    dlg = panel.open_legend_dialog()
    assert all(r.isVisible() for r in dlg.settings.size_rows)


def check_section_ticks():
    """A Section's ⚙ Ticks: marks in, on the top too, minor ticks (so many)
    with grid lines on them; the window sets them."""
    from esdtools.core import slicing
    from esdtools.render import map_render as mr
    from esdtools.render import section_render as sr
    from esdtools.render.layer_data import LayerData
    from matplotlib.ticker import AutoMinorLocator
    lat, dep = np.linspace(-30, 60, 10), np.linspace(0, 4000, 8)
    d = LayerData(0, "filled", "M", lat, dep, z=np.outer(np.ones(8), lat), view="section")
    d.xaxis = slicing.Axis("lat", lat, "latitude")
    d.yaxis = slicing.Axis("z", dep, "depth", down=True)
    d.settings = mr.settings_for("filled", {})
    d.units, d.label = "Sv", "MOC (Sv)"
    sec = {"tick_dir": "in", "ticks_top": True, "minor": "count", "minor_n": 3,
           "grid": "on", "grid_minor": True}
    fig = sr.build_figure({}, [d], 700, 400, 100.0, mr.options_for({"section": sec}))
    ax = fig.axes[0]
    assert isinstance(ax.xaxis.get_minor_locator(), AutoMinorLocator)
    tick = ax.xaxis.get_major_ticks()[0]
    assert tick.tick2line.get_visible(), "on the top too"
    assert ax.xaxis.get_minor_ticks()[0].gridline.get_visible(), "grid on the minor ticks"
    from esdtools.tools.plotter.section_ticks import SectionTicksDialog
    import types
    seen = {}
    panel = types.SimpleNamespace(_sec={}, _set=lambda k, v: seen.update({k: v}))
    dlg = SectionTicksDialog(panel)
    dlg.minor._pick("auto")
    dlg.top.click()
    assert seen.get("minor") == "auto" and seen.get("ticks_top") is True


common.checks(check_tooltip_owner, check_ask_buttons_in_place, check_close_and_quit_questions,
              check_reset_layer_and_no_contours, check_grid_cells,
              check_shape_frame_labels_card, check_grid_labels_placed_by_hand,
              check_levels_grid_and_growing_box, check_draw_against_other_coordinates,
              check_grid_label_settings, check_contour_labels_by_hand,
              check_contour_labels_by_hand_on_a_section,
              check_section_ticks, check_line_and_markers_card, check_legend_card,
              name="ui details")
