"""Gridline labels by hand: a label kept to its line or Free (anywhere,
saying anything); a latitude or a longitude label (Line); several chosen
and removed at once; placing stops with another Where (and a click
elsewhere); Move labels and Remove labels for every Where (labels round
the edge, inside or on lines first become labels placed by hand); + Add
wider. And Map content's rows (Coastlines, Detail under them, dividers),
and Lock map (the map's view kept; a padlock on Map in the deck)."""
import common  # noqa: F401

from esdtools.core import map_bridge as mb
mb.available = lambda: (True, "")
from esdtools.maps import codegen as cg  # noqa: E402
from esdtools.render import overlays as ov  # noqa: E402
from esdtools.tools.plotter import plot_page  # noqa: E402


def _page():
    page = plot_page.PlotPage()
    mp, op = page.map_panel, page.overlay_panel
    st = mp.state()
    st["content"]["label_style"] = dict(cg.label_spec(st["content"]), place="hand")
    page._set_map_state(st)
    return page, mp, op, mp.grid_box


def check_free_labels_and_line():
    item = ov.grid_label(-70.3, 55.0, [], 10.0, {"grid": "lon"})
    assert item["text"] == "70°W" and item["points"][0][0] == -70.0, "kept to its line"
    free = ov.set_grid_free(item, True)
    free = ov.set_grid_point(free, -68.0, 54.0)
    free = ov.set_grid_value(free, "65°W")
    assert free["text"] == "65°W" and free["points"][0] == [-68.0, 54.0], "anywhere, anything"
    assert ov.normalize(free)["text"] == "65°W", "kept when drawn or dragged"
    back = ov.set_grid_free(free, False)
    assert back["text"] == "68°W", "not free: says its line's value again"
    as_lat = ov.set_grid_axis(back, "lat")
    assert as_lat["grid"] == "lat" and as_lat["text"].endswith("N")
    page, mp, op, box = _page()
    op.add_grid_label(-70.0, 55.0)
    op.add_grid_label(10.0, 41.0)
    op.add_grid_label(20.0, 61.0)
    i0 = box._rows[0]
    box.table.cellWidget(0, 4).toggled.emit(True)       # Free
    assert op.grid_items()[i0]["grid_free"] is True
    cell = box.table.item(0, 2)
    cell.setText("Anywhere")
    box._on_cell(0, 2)
    assert op.grid_items()[i0]["text"] == "Anywhere"
    line = box.table.cellWidget(1, 3)
    line.setCurrentIndex(0 if line.currentData() == "lon" else 1)
    box._on_line(1, line.currentData())
    assert op.grid_items()[box._rows[1]]["grid"] == line.currentData()
    # Several chosen, removed together.
    box.table._sel = {0, 2}
    assert len(box._chosen_all()) == 2
    box._remove_one()
    assert len(op.grid_items()) == 1


def check_tools_stop_and_edit_modes():
    page, mp, op, box = _page()
    box.place_chip.toggled.emit(True)
    assert op.grid_tool_on() and not op.grid_removing()
    mp.place_seg._pick("inside")
    assert not op.grid_tool_on() and not box.place_chip.isChecked(), \
        "another Where: placing stops (no labels added unseen)"
    assert mp.grid_box.edit_row.isVisible(), "Move / Remove labels for every Where"
    # Remove labels with Inside: asked, then labels placed by hand where they are.
    from esdtools.ui import widgets
    widgets.confirm = lambda *a, **k: True
    mp._view_box = lambda: {"lon0": -40.0, "lon1": 20.0, "lat0": 30.0, "lat1": 70.0}
    box.erase_chip.toggled.emit(True)
    assert cg.label_spec(mp.state()["content"])["place"] == "hand"
    n = len(op.grid_items())
    assert n >= 4, n
    assert op.grid_removing() and box.erase_chip.isChecked()
    lon, lat = op.grid_items()[box._rows[0]]["points"][0]
    op.add_drawn({"kind": "text", "points": [[lon + 0.1, lat]]})
    assert len(op.grid_items()) == n - 1, "a click takes the nearest away"
    box.stop_tools()
    assert not op.grid_tool_on() and not box.erase_chip.isChecked()
    box.move_chip.toggled.emit(True)
    assert "Drag a label" in box.note.text()


def check_clicks_on_the_map_place_labels():
    """Place labels on the map: a click on the map adds one. The real Qt
    shows a press to the window (no widget) before the widget under the
    mouse: that mustn't count as a click elsewhere (it switched placing off
    before the map had the click). Move / Remove labels under the list,
    with a gap above them."""
    import inspect
    import types
    from PySide6.QtCore import QEvent
    from esdtools.tools.map_workspace import grid_label_settings as G, map_panel as MP
    page, mp, op, box = _page()
    box.move_chip.toggled.emit(False)
    box.place_chip.toggled.emit(True)
    assert op.grid_tool_on()
    press = types.SimpleNamespace(type=lambda: QEvent.MouseButtonPress)
    window = types.SimpleNamespace(isWidgetType=lambda: False)
    box._click_away.eventFilter(window, press)
    assert op.grid_tool_on() and box.place_chip.isChecked(), "the window's press: still on"
    box._click_away.eventFilter(page.view.canvas, press)
    assert op.grid_tool_on(), "a press on the map: still on"
    n = len(op.grid_items())
    op.add_drawn({"kind": "text", "points": [[-30.0, 61.0]]})
    assert len(op.grid_items()) == n + 1 and op.grid_tool_on(), "a label a click, and on"
    box._click_away.eventFilter(mp.place_seg, press)
    assert not op.grid_tool_on() and not box.place_chip.isChecked(), "elsewhere: off"
    src = inspect.getsource(MP.MapPanel)
    assert src.index("card.body.addWidget(self.grid_box)") < \
        src.index("card.body.addWidget(self.grid_box.edit_row)"), "under the list"
    assert G.EDIT_ROW_GAP >= 8 and "EDIT_ROW_GAP, 0, 0)" in inspect.getsource(G.GridLabelsBox)


def check_one_labels_own_look():
    """Style chosen: a label (or several) with a look of its own (a color
    that reads over the data under it), kept when ⚙ Labels changes the
    others, saved with it, drawn and written in the code; Back to the
    labels' look undoes it."""
    page, mp, op, box = _page()
    op.add_grid_label(-40.0, 60.0)
    op.add_grid_label(-20.0, 60.0)
    box.refresh()
    box.table.setCurrentCell(0, 2)
    first, second = box._rows
    box._style_chosen()
    dlg = box.style_dialog
    assert dlg is not None and "1 chosen label" in dlg.what.text()
    dlg._put(color="#FFFF00", fontsize=14.0, bold=True)
    it = op.grid_items()[first]
    assert (it["color"], it["fontsize"], it["bold"]) == ("#FFFF00", 14.0, True)
    assert set(it["grid_own"]) == {"color", "fontsize", "bold"}
    # The labels' look changed (⚙ Labels): the others follow, its own stays.
    op.grid_look = dict(op.grid_look, color="#112233", fontsize=9.0, bold=False)
    op.apply_grid_look()
    a, b = op.grid_items()[first], op.grid_items()[second]
    assert a["color"] == "#FFFF00" and a["fontsize"] == 14.0 and a["bold"] is True
    assert b["color"] == "#112233" and b["fontsize"] == 9.0
    assert ov.normalize(a)["grid_own"] == a["grid_own"], "kept when saved and loaded"
    code = "\n".join(ov.code_lines([a], "ax"))
    assert "#FFFF00" in code, "written in the code with its own color"
    dlg._back()
    a = op.grid_items()[first]
    assert "grid_own" not in a and a["color"] == "#112233" and a["fontsize"] == 9.0
    # The background: a halo's width, a box's edge (color and width), opacity.
    dlg.behind.set_value("box")
    dlg._put(box="box", box_color="#FFFFFF", box_edge="#000000", box_edge_width=2.0,
             box_alpha=0.5)
    dlg.sync()
    a = op.grid_items()[first]
    assert (a["box"], a["box_edge"], a["box_edge_width"], a["box_alpha"]) == \
        ("box", "#000000", 2.0, 0.5)
    assert dlg.bg_stack.currentWidget() is dlg.box_row
    assert dlg.box_color is not dlg.back_color, "a color button each: the rows keep their widths"
    dlg._put(box="halo", box_width=5.0)
    dlg.sync()
    assert op.grid_items()[first]["box_width"] == 5.0
    assert dlg.bg_stack.currentWidget() is dlg.halo_row
    # None: the halo's row still there (nothing moves), greyed out.
    dlg._put(box="none")
    dlg.sync()
    assert dlg.bg_stack.currentWidget() is dlg.none_page, "None: nothing shown, room kept"
    assert dlg.opacity_stack.currentIndex() == 0
    # Enter in a width box commits it only (it clicked Background's None).
    dlg._put(box="box")
    dlg.sync()
    dlg.C.enter_stays_in_fields(dlg)              # (as the window does when shown)
    from PySide6.QtWidgets import QPushButton as _PB
    assert not any(b.autoDefault() for b in dlg.findChildren(_PB)), "Enter presses nothing"
    dlg.edge_width.valueEdited.emit(2.0)
    assert op.grid_items()[first]["box"] == "box" and \
        op.grid_items()[first]["box_edge_width"] == 2.0
    import inspect as _ins
    from esdtools.tools.map_workspace import grid_label_settings as _G
    src_d = _ins.getsource(_G.GridLabelStyleDialog.__init__)
    assert "QLayout.SetFixedSize" in src_d, "the window never left taller than it holds"
    from esdtools.tools.map_workspace import grid_label_settings as GL
    assert GL.LINE_COL_W >= 64 and GL.FREE_COL_W >= 56, "Lat ▾ and Free whole"
    assert dlg.back_btn.text() == "Reset"
    import inspect
    from esdtools.tools.map_workspace import grid_label_settings as G
    src = inspect.getsource(G.GridLabelStyleDialog.__init__)
    assert 'C.label("Background", T.LABEL)' in src and 'self._named([("Color", self.color)' in src


def check_widths_content_rows_and_lock():
    import inspect
    from esdtools.tools.map_workspace import grid_label_settings as G, map_panel as MP
    src = inspect.getsource(G.GridLabelsBox.__init__)
    assert "top.addWidget(self.place_chip, 3)" in src and "top.addWidget(self.add_btn, 2)" in src
    src = inspect.getsource(MP.MapPanel._build_content_card)
    assert src.index("self._add_line_rows(card)") < src.index('C.label("Detail", T.LABEL)') \
        < src.index("Background (under the data)"), "Detail under Coastlines"
    assert src.count("divider()") >= 2 and "Line detail" not in src
    page = plot_page.PlotPage()
    mp = page.map_panel
    mp.lock_chip.toggled.emit(True)
    assert page.view.canvas.view_locked
    btn = [b for b in page.tabs.buttons() if "Map" in b.text()][0]
    assert "locked" in btn.toolTip()
    mp.lock_chip.toggled.emit(False)
    assert not page.view.canvas.view_locked


common.checks(check_free_labels_and_line, check_tools_stop_and_edit_modes,
              check_clicks_on_the_map_place_labels, check_one_labels_own_look,
              check_widths_content_rows_and_lock, name="grid labels")
