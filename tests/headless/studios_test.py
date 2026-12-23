"""The two Studios on their own: they find the shared kit, share its look, and build
their windows (Projection Studio: the whole app, opened on a map sent to it)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6; fake_pyside6.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
which = sys.argv[1] if len(sys.argv) > 1 else "projection_studio"
folder = os.path.join(ROOT, "src", "esdtools", "tools", which)
sys.path.insert(0, folder)
os.chdir(folder)
if which == "colormap_studio":
    # Its main window needs matplotlib's real Qt canvas: check its own modules.
    import cmap_utils  # noqa: E402,F401
    import modes  # noqa: E402,F401
    import widgets  # noqa: E402
    print("gradient bar:", widgets.GradientBar(["#000000", "#FFFFFF"]) is not None)
    # From scratch: the Discretize tools, the palettes taking turns, and an
    # Import menu of this project's colormaps and every package's.
    sc = modes.ScratchMode()
    assert not sc.quick_panel.isVisible() and sc.shade_picker.isVisible()
    sc._toggle_quick_palette()
    assert sc.quick_panel.isVisible() and not sc.shade_picker.isVisible()
    assert sc.quick_btn.text() == modes.DEFAULT_PALETTE_LABEL
    sc._toggle_quick_palette()
    assert sc.quick_btn.text() == modes.QUICK_PALETTE_LABEL
    # Import: the same Package / Category / Colormap dropdowns as Discretize.
    names = [sc.import_picker.source_combo.itemText(i)
             for i in range(sc.import_picker.source_combo.count())]
    assert names, "the Colormap dropdown lists colormaps"
    sc.import_picker.source_combo.setCurrentIndex(min(3, len(names) - 1))
    assert sc.import_picker.name == sc.import_picker.source_combo.currentText()
    assert not any(sc.hex_colors), "picking alone changes nothing"
    sc.import_btn.click()
    assert all(sc.hex_colors), "imported into every box"
    assert not sc.insert_after_btn.isEnabled()
    sc.select_box(3)
    assert sc.insert_after_btn.isEnabled()
    # The hex code sits right beside the selected box's chip.
    items = [sc.readout_row.itemAt(i).widget() for i in range(sc.readout_row.count())]
    assert items.index(sc.selected_hex) == items.index(sc.selected_swatch) + 1
    assert "pick_btn" not in sc.__dict__
    sc._on_insert_after()
    assert sc.n_slots == modes.BOXES_DEFAULT + 1
    # Splice: a locked weight stays put; the unlocked ones trade.
    sp = modes.SpliceMode()
    sp.add_row()
    r0, r1, r2 = sp.rows
    r0.lock_btn.setChecked(True)
    assert r0.is_locked() and not r0.weight_slider.isEnabled()
    assert r1.weight_slider.isEnabled()
    w0 = r0.weight()
    r1.weight_slider.setValue(50)
    assert [r.weight() for r in sp.rows] == [w0, 50, 100 - w0 - 50], \
        [r.weight() for r in sp.rows]
    r2.lock_btn.setChecked(True)
    assert not r1.weight_slider.isEnabled(), "nothing left to trade with"
    assert sp.rows[2].state()["locked"] is True
    # Typed colors: a name works in the hex field and in the palette's own chip.
    sc.select_box(0)
    sc.selected_hex.setText("teal")
    sc._on_hex_typed()
    assert sc.hex_colors[0] == "#008080"
    got = []
    sc.typed_chip.colorChosen.connect(got.append)
    sc.typed_chip.set_text("xkcd:ultramarine")
    assert sc.typed_chip.color() and sc.typed_chip.chip.color() == sc.typed_chip.color()
    sc.typed_chip.chip.clicked.emit(sc.typed_chip.chip.color())
    assert got == [sc.typed_chip.color()]
    sc.typed_chip.set_text("")
    assert sc.typed_chip.color() is None
    # Colormap colors: a colormap as chips; a click colors the selection.
    sc._on_pick_from_colormap()
    dlg = sc._cmap_chips_dialog
    sc._on_pick_from_colormap()
    assert dlg is sc._cmap_chips_dialog, "one window"
    assert len(dlg.chips) == modes.CHIPS_DEFAULT == 14
    assert getattr(sc.cmap_colors_btn, "_lit", False), "lit while the window is open"
    # One row of chips as tall as From scratch's boxes, however many there are.
    assert {c._height for c in dlg.chips} == {widgets.ColorSwatch.HEIGHT}
    assert dlg.minimumWidth() >= 1100
    # A chip's tooltip isn't squeezed by the chip's own size rules.
    assert "QLabel#paletteChip" in dlg.chips[0].styleSheet()
    # Drawn like the boxes: 2px clear all round, so the same gaps; and a ruler.
    assert "margin: 2px" in dlg.chips[0].styleSheet()
    assert isinstance(dlg.ruler, widgets.PercentRuler)
    dlg.hideEvent(None)
    assert not sc.cmap_colors_btn._lit, "unlit once it closes"
    dlg.showEvent(None)
    assert sc.cmap_colors_btn._lit
    dlg.count_field.set_value(5)
    dlg.count_slider.setValue(5)
    assert len(dlg.chips) == 5
    sc.select_box(1)
    dlg.chips[0].clicked.emit(dlg.chips[0].color())
    assert sc.hex_colors[1] == dlg.chips[0].color()
    # The palette: Custom and Colormap side by side; the typed chip under the grids.
    assert sc.custom_btn.text() == "Custom" and sc.cmap_colors_btn.text() == "Colormap"
    row = [sc.palette_buttons_row.itemAt(i).widget()
           for i in range(sc.palette_buttons_row.count())]
    assert row == [sc.custom_btn, sc.cmap_colors_btn], row
    # Custom lights up while the system color window is open.
    seen = []

    class _Picked:
        def isValid(self):
            return False

    modes.QColorDialog.getColor = staticmethod(
        lambda *a, **k: (seen.append(sc.custom_btn._lit), _Picked())[1])
    sc._add_custom_chip()
    assert seen == [True] and not sc.custom_btn._lit

    # Custom: the picked color goes into the selected boxes; with none
    # selected nothing happens, and nothing joins the palette.
    class _Teal:
        def isValid(self):
            return True

        def name(self):
            return "#008080"

    modes.QColorDialog.getColor = staticmethod(lambda *a, **k: _Teal())
    fresh = modes.ScratchMode()
    fresh._add_custom_chip()
    assert not any(fresh.hex_colors) and fresh.custom_chip_grid.count() == 0
    fresh.select_box(5)
    fresh._add_custom_chip()
    assert fresh.hex_colors[5] == "#008080" and fresh.custom_chip_grid.count() == 0
    assert sum(1 for c in fresh.hex_colors if c) == 1
    # The destructive three, in red, at the tools card's right edge.
    for btn, text in ((fresh.clear_cell_btn, "Clear color"),
                      (fresh.remove_slot_btn, "Delete box"),
                      (fresh.clear_all_btn, "Reset colors")):
        assert btn.text().endswith(text), btn.text()
        assert modes.DANGER in btn.styleSheet()
    for row, btn in ((fresh.readout_row, fresh.clear_cell_btn),
                     (fresh.blend_row, fresh.remove_slot_btn),
                     (fresh.danger_row, fresh.clear_all_btn)):
        items = [row.itemAt(i).widget() for i in range(row.count())]
        assert items[-1] is btn, items
    # Delete box needs a selection: greyed out with none, and does nothing.
    fresh.set_selection([])
    fresh._rebuild_grid()
    assert not fresh.remove_slot_btn.isEnabled()
    n = fresh.n_slots
    fresh._remove_slot()
    assert fresh.n_slots == n
    assert modes.ScratchMode().remove_slot_btn.isEnabled() is False
    # Add blank, in words again.
    assert fresh.add_start_btn.text().endswith("Start")
    # Copy and paste: one color fills the selection; several fill on from it.
    clip = []
    import mode_common  # noqa: E402  (where the box keys copy from)
    mode_common.clipboard_set_text = clip.append
    fresh.hex_colors[:3] = ["#112233", "#445566", None]
    fresh._rebuild_grid(select=0)
    fresh.select_box(1, extend=True)
    assert fresh.copy_selection() == "#112233\n#445566" and clip[-1] == "#112233\n#445566"
    fresh.select_box(6)
    assert fresh.paste_into_selection("teal")
    assert fresh.hex_colors[6] == "#008080"
    fresh.select_box(8)
    assert fresh.paste_into_selection("#112233\n#445566, tab:blue")
    assert fresh.hex_colors[8:11] == ["#112233", "#445566", "#1F77B4"]
    assert not fresh.paste_into_selection("nonsense")
    fresh.set_selection([])
    assert not fresh.paste_into_selection("teal"), "nothing selected"
    # Locks: Interpolate blends between locked boxes, overwriting what lies
    # between them; locks travel with their boxes.
    lk = modes.ScratchMode()
    lk.hex_colors[:6] = ["#000000", "#FF0000", None, "#00FF00", "#0000FF", "#FFFFFF"]
    lk._rebuild_grid()
    lk.toggle_lock(0)
    lk.toggle_lock(4)
    assert lk.locked_indices() == [0, 4]
    assert lk.interpolate_btn.isEnabled()
    lk.interpolate_btn.click()
    assert lk.hex_colors[0] == "#000000" and lk.hex_colors[4] == "#0000FF"
    assert lk.hex_colors[2] == modes.cu.interpolate_hex("#000000", "#0000FF", 0.5)
    assert lk.hex_colors[5] == "#FFFFFF", "beyond the last lock: left alone"
    lk.select_box(1)
    lk._on_insert_before()                      # a box at 1: the lock at 4 moves to 5
    assert lk.locked_indices() == [0, 5]
    lk.reverse_boxes()
    n = lk.n_slots
    assert lk.locked_indices() == [n - 6, n - 1]
    lk.select_box(n - 1)
    assert lk.lock_btn.text() == modes.UNLOCK_LABEL
    lk.toggle_lock_selection()
    assert lk.locked_indices() == [n - 6] and lk.lock_btn.text() == modes.LOCK_LABEL
    state = lk.project_state()
    again = modes.ScratchMode()
    again.load_project_state(state)
    assert again.locked_indices() == [n - 6]
    # Double-clicking a box locks it; it is drawn locked.
    sw = [again.grid_layout.itemAt(i).widget() for i in range(again.grid_layout.count())]
    sw[2].lockToggled.emit(sw[2])
    assert 2 in again.locked_indices()
    sw = [again.grid_layout.itemAt(i).widget() for i in range(again.grid_layout.count())]
    assert sw[2].is_locked()
    # Discretize locks too.
    dl = modes.DiscretizeMode()
    dl.toggle_lock(0)
    dl.toggle_lock(5)
    first, last = dl.hex_colors[0], dl.hex_colors[5]
    dl._interpolate_blanks()
    assert dl.hex_colors[0] == first and dl.hex_colors[5] == last
    assert dl.hex_colors[3] == modes.cu.interpolate_hex(first, last, 3 / 5)
    assert dl.project_state()["locked"] == [0, 5]
    # Rebalance: faint lines between the bands when discrete.
    rb2 = modes.RebalanceMode()
    rb2.set_discrete(True)
    bands = rb2.result_track.bands()
    assert bands and len(bands) == rb2.n_levels, "drawn as flat cells, one per band"
    assert bands == modes.cu.resample_hex_list(rb2.colors(), rb2.n_levels)
    rb2.set_discrete(False)
    assert rb2.result_track.bands() is None
    # Locks are full locks: no drag, no drop, no clear, no delete, no recolor.
    fl = modes.ScratchMode()
    fl.hex_colors[:4] = ["#111111", "#222222", "#333333", "#444444"]
    fl._rebuild_grid()
    fl.toggle_lock(1)

    class _T:
        def __init__(self, i):
            self.index = i
    fl._on_move_requested(_T(1), 0)              # swap with a locked box
    assert fl.hex_colors[:2] == ["#111111", "#222222"]
    fl.set_drag_mode(modes.DRAG_MOVE)
    fl._on_move_requested(_T(2), 0)              # a move passing over it
    assert fl.hex_colors[:3] == ["#111111", "#222222", "#333333"]
    fl.select_box(1)
    fl.clear_selected_boxes()
    fl.apply_color_to_selection("#FF0000")
    fl.paste_into_selection("#00FF00")
    assert fl.hex_colors[1] == "#222222"
    assert not fl.clear_cell_btn.isEnabled() and not fl.remove_slot_btn.isEnabled()
    n = fl.n_slots
    fl._remove_slot()
    assert fl.n_slots == n
    sw = [fl.grid_layout.itemAt(i).widget() for i in range(fl.grid_layout.count())]
    assert not sw[1]._draggable and sw[0]._draggable
    # Unlock all.
    fl.toggle_lock(3)
    assert fl.unlock_all_btn.isEnabled()
    fl.unlock_all_btn.click()
    assert fl.locked_indices() == [] and not fl.unlock_all_btn.isEnabled()
    du = modes.DiscretizeMode()
    assert not du.unlock_all_btn.isEnabled()
    du.toggle_lock(2)
    assert du.unlock_all_btn.isEnabled()
    du.unlock_all()
    assert du.locked_indices() == []
    # Interpolate, then Match levels, then the Boxes slider at the row's end,
    # on both tabs (Rulers in % is on the Empty ends row, where there's room).
    for page, slider in ((du, du.n_slider), (fl, fl.boxes_slider)):
        row = page.count_row
        items = [row.itemAt(i).widget() for i in range(row.count())]
        items = [w for w in items if w is not None]
        assert page.percent_switch not in items
        k = items.index(page.interpolate_btn)
        assert items[k + 1] is page.match_switch, items
        assert items[k + 4] is slider, items   # switch, its label, "Boxes", slider
    # Discretize: the chip as small as From scratch's, beside the hex field;
    # "Insert  ← Before  After →"; "Box 3 of 14".
    row = [du.edit_row.itemAt(i).widget() for i in range(du.edit_row.count())]
    assert row[0] is du.preview_swatch and row[1] is du.hex_input
    assert du.insert_before_btn.text().endswith("Before")
    assert du.insert_after_btn.text().startswith("After")
    du.select_box(2)
    assert du.edit_label.text().startswith("Box 3 of"), du.edit_label.text()
    # The color grid window: tall enough for an open grid.
    gd = widgets.ShadeGridDialog("#FF0000")
    assert gd.minimumHeight() >= widgets.ShadeGridDialog.MIN_HEIGHT
    # The color grids: vivid by default; clicking the open family again (or a
    # right-click) shows the muted one.
    pk = widgets.ShadeGridPicker()
    pk.toggle("Red")
    assert pk.variant() == "vivid" and pk.chips() == [
        c for row in modes.cu.shade_grid_for("Red") for c in row]
    pk.toggle("Red")
    assert pk.variant() == "muted" and pk.chips() == [
        c for row in modes.cu.shade_grid_for("Red", variant="muted") for c in row]
    pk.toggle("Red")
    assert pk.variant() == "vivid"
    pk.toggle_variant("Blue")
    assert pk.open_family() == "Blue" and pk.variant() == "muted"
    pk.toggle("Grayscale")
    pk.toggle("Grayscale")
    assert pk.open_family() == "Grayscale", "Grayscale has one grid: a second click keeps it"
    dz2 = modes.DiscretizeMode()
    dz2.select_box(0)
    assert dz2.paste_into_selection("#ABCDEF") and dz2.hex_colors[0] == "#ABCDEF"
    assert dz2.copy_selection() == "#ABCDEF"
    for row, btn in ((dz2.edit_row, dz2.clear_cell_btn), (dz2.box_row, dz2.delete_btn),
                     (dz2.blank_row, dz2.reset_btn)):
        items = [row.itemAt(i).widget() for i in range(row.count())]
        assert items[-1] is btn and modes.DANGER in btn.styleSheet()
    # The Color grid window is as wide as From scratch's palette column.
    assert widgets.ShadeGridDialog().width() == widgets.PALETTE_W
    # The most boxes is 32, and Rebalance's levels start at 14 too.
    assert modes.BOXES_MAX == 32 and modes.RebalanceMode().n_levels == 14
    # Fourteen boxes to start, here, on Discretize and in the preview.
    assert modes.ScratchMode().n_slots == 14 == len(modes.DiscretizeMode().hex_colors)
    # Discretize: Interpolate fills the blanks between colors.
    dz = modes.DiscretizeMode()
    dz.hex_colors[2] = dz.hex_colors[3] = None
    dz._rebuild_grid()
    assert dz.interpolate_btn.isEnabled()
    dz.interpolate_btn.click()
    assert all(dz.hex_colors) and not dz.interpolate_btn.isEnabled()
    dz.select_box(0)
    dz.hex_input.setText("tab:blue")
    dz._on_hex_edited()
    assert dz.hex_colors[0] == "#1F77B4"
    # The color grid window takes a typed color too.
    grid = widgets.ShadeGridDialog()
    grid.typed.set_text("teal")
    grid.typed.chip.clicked.emit(grid.typed.chip.color())
    assert grid.chosen() == "#008080"
    rb = modes.RebalanceMode()
    assert (rb.shift_row, rb.bar_row) == (rb.shift_fold.first, rb.shift_fold.second)
    assert (rb.point_row, rb.all_points_row) == (rb.point_fold.first, rb.point_fold.second)
    # Wide rows fold in two rather than make the tab scroll sideways.
    for fold in (rb.picker_fold, rb.shift_fold, rb.point_fold, du.picker_fold,
                 du.count_fold, fl.count_fold):
        assert isinstance(fold, widgets.FoldRow)
    print("STUDIO OK")
    sys.exit(0)
# Projection Studio: the window shell with the map workspace (app.py).
import _kit  # noqa: E402,F401  (finds src/, as its main.py does)
from esdtools.ui import studio_theme as theme  # noqa: E402
for flat in ("codegen", "projections", "controls", "dialogs", "map_canvas", "theme"):
    assert flat not in sys.modules, f"{flat} loaded as a flat module"
print("accent:", theme.ACCENT, "bg:", theme.BG)
from esdtools.core import map_bridge as mb  # noqa: E402
mb.available = lambda: (True, "")
from esdtools.tools.projection_studio import app  # noqa: E402
import json  # noqa: E402
import tempfile  # noqa: E402
with tempfile.NamedTemporaryFile("w", suffix=".json", delete=False) as fh:
    # A map as Plot Studio sends it ("Open this map in Projection Studio").
    json.dump({"format": app.MAP_FORMAT,
               "map": mb.with_projection(mb.default_state(), "Robinson"),
               "figure": {"titles": {"left": "Sent over"}, "overlay": {"land": True},
                          "annotations": [{"kind": "marker", "points": [[10, 20]],
                                           "size": []}]}}, fh)
start = app.read_start(fh.name)
w = app.ProjectionStudio(start)
buttons = [b.full_text.strip() for b in w.nav_buttons]
print("sidebar:", buttons)
assert buttons == ["All apps", "Map", "Saved views", "Copy code", "Export code", "Save figure",
                   "Save current view", "Save map", "Settings", "How to", "About",
                   "How to cite"], buttons
assert not w.send_map(), "on its own: nothing to apply to"
ws = w.workspace
assert w.current_tool() == "map" and ws is not None
assert [ws.tabs.tabText(i) for i in range(ws.tabs.count())] == ["Map", "Overlays"]
assert ws.map_panel.state()["projection"] == "Robinson", "opened on the map it was sent"
assert ws.map_panel.titles()["left"] == "Sent over" and len(ws._annotations) == 1
assert not any(ws.map_panel.overlay().values()), "no fills over the data without data"
n = len(ws.views_panel.views)
from PySide6.QtWidgets import QInputDialog
QInputDialog.next_text = "Sent over"         # (the name it is asked for)
w.actions_nav["save_view"].click()
assert len(ws.views_panel.views) == n + 1, "Save current view"
ws.views_panel._remove(ws.views_panel.cards[-1])
for key in ("views", "settings", "howto", "about", "cite"):
    assert w.show_tool(key), key
w.settings_page._set("map_style", "dark")
assert ws.map_panel.state()["content"]["style"] == "dark", "Settings reach the map"
w.show_tool("settings")
w.actions_nav["copy_code"].click()
assert w.current_tool() == "map", "an action on the map shows the map"
# Save map…: a file the Plot page's Load projection reads.
import json, tempfile  # noqa: E401,E402
path = w.save_map_file(os.path.join(tempfile.mkdtemp(), "m.json"))
with open(path) as fh:
    assert json.load(fh)["map"]["projection"] == ws.map_panel.state()["projection"]
assert app.read_start(path)[0]["projection"] == ws.map_panel.state()["projection"]
# Opened from Plot Studio: Apply and Apply & close send the map back.
got = []
w2 = app.ProjectionStudio(start, send=got.append)
acts = w2.topbar_actions()
assert set(acts) >= {"load", "save", "apply", "apply_close", "back"}
assert acts["apply_close_label"][0] == "Apply & close"
acts["apply"]()
assert got and got[0]["map"]["projection"] == "Robinson"
# Inside Plot Studio's window: Apply and Apply & go back.
back = []
w3 = app.ProjectionStudio(None, send=got.append, done=lambda: back.append(1), embedded=True)
acts = w3.topbar_actions()
assert acts["apply_close_label"][0] == "Apply & go back" and "back" in acts
w3.open_map(start[0], start[1])
acts["apply_close"]()
assert back == [1] and got[-1]["map"]["projection"] == "Robinson"
# The top bar in Colormap Studio's order, Exit on its own at the far right.
ws3 = w3.workspace
# (In a QToolBar styled as Colormap Studio's, so the spacing is the same.)
assert ws3.toolbar is not None
order = [b.text().strip() for b in ws3.topbar_buttons]
want = ["New", "Open", "Save", "Export ▾", "Undo", "Redo", "Apply", "✓  Apply && go back",
        "✕  Exit"]
assert [t for t in order if t in want] == want, order
assert order[-1] == "✕  Exit", order
# New: everything back to its defaults (asked first; Undo brings it back).
ws3.map_panel.set_titles_silent({"left": "Something"})
assert ws3.new_map(ask=False)
assert ws3.map_panel.titles().get("left") == "", ws3.map_panel.titles()
assert ws3.undo_btn.text() == "Undo"
print(type(w).__name__, "built")
print("STUDIO OK", flush=True)
os._exit(0)                  # its background render workers needn't be waited for
