"""
test_colormaps.py

Checks for the app as it ships: the four building tabs, the registry that
lets each use the others' colormaps, the palette grids, and the percent
rulers.

Two halves, as before. The first tests `cmap_utils` for real. The second
constructs each mode page and drives its handlers against the Qt stub in
`qt_stub`, which is not a GUI test: it cannot tell you a control is in the
right place, only that every code path runs. It is what catches a misspelled
attribute or a signal wired to a method that is not there, on a machine with
no Qt installed.

The old "Make colorbar" tab and its checks were removed (git history has them).

Run:  python3 test_colormaps.py
"""
import os, sys, traceback
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import matplotlib
matplotlib.use("Agg")
import qt_stub
qt_stub.install()

import cmap_utils as cu

failures = []


def check(name, fn):
    try:
        fn()
    except Exception:
        failures.append((name, traceback.format_exc()))
        print(f"  FAIL  {name}")
    else:
        print(f"  ok    {name}")


def assert_has(obj, *names):
    """Assert real methods exist, past the stub's answer-to-anything.

    qt_stub's widgets return a null object for any attribute, so a call to a
    method that has been renamed away succeeds silently. dir() reads the class
    dictionary rather than going through __getattr__, so it still tells the
    truth — without this, a rename would quietly stop being tested.
    """
    attrs = dir(type(obj))
    missing = [n for n in names if n not in attrs]
    assert not missing, f"{type(obj).__name__} is missing {missing}"


# ===========================================================================
# 1 — the logic, for real
# ===========================================================================
print("This project's own colormaps")


def test_studio_registry_round_trip():
    for key in ("splice", "rebalance", "discretize", "scratch"):
        cu.set_studio_colors(key, [])
    cu.set_studio_colors("splice", cu.discretize_colormap("magma", 64))
    name = cu.STUDIO_NAMES["splice"]
    assert cu.is_studio_name(name)
    assert cu.studio_names() == [name]
    # A tab is never offered itself: on the tabs that re-sample their source
    # that is a feedback loop, and everywhere else it is a no-op.
    assert cu.studio_names(exclude="splice") == []
    assert cu.source_colormap_names(cu.STUDIO_SOURCE, exclude="splice") == []
    assert cu.source_of_colormap(name) == cu.STUDIO_SOURCE
    # And it resolves through the ordinary colormap lookup, which is the whole
    # point — nothing downstream needs to know it is special.
    assert cu.get_cmap(name).N == 256
    assert len(cu.sample_colormap(name, 8)) == 8


def test_unpublished_studio_name_still_resolves():
    cu.set_studio_colors("scratch", [])
    assert cu.STUDIO_NAMES["scratch"] not in cu.studio_names()
    # Not listed, but a project file naming it must not blow up on load.
    assert cu.get_cmap(cu.STUDIO_NAMES["scratch"]).N == 256


def test_a_studio_colormap_tracks_its_tab():
    cu.set_studio_colors("rebalance", cu.discretize_colormap("Blues", 64))
    first = cu.sample_colormap(cu.STUDIO_NAMES["rebalance"], 4)
    before = cu.studio_revision()
    cu.set_studio_colors("rebalance", cu.discretize_colormap("Reds", 64))
    assert cu.studio_revision() > before, "the revision must move on a change"
    assert cu.sample_colormap(cu.STUDIO_NAMES["rebalance"], 4) != first
    # Publishing the same colors again is not a change, so caches downstream
    # are not invalidated for nothing.
    steady = cu.studio_revision()
    cu.set_studio_colors("rebalance", cu.discretize_colormap("Reds", 64))
    assert cu.studio_revision() == steady


check("studio registry round trip", test_studio_registry_round_trip)
check("an unpublished name still resolves",
      test_unpublished_studio_name_still_resolves)
check("a studio colormap tracks its tab", test_a_studio_colormap_tracks_its_tab)

print("Shifting a colormap")


def test_roll_keeps_every_color_and_its_spacing():
    colors = cu.discretize_colormap("viridis", 12)
    for shift in (0.0, 0.25, 0.5, -0.25, 1.0, -1.0):
        rolled = cu.roll_hex_list(colors, shift)
        assert len(rolled) == len(colors)
        assert sorted(rolled) == sorted(colors), "a roll may not lose a color"
    # A full turn either way comes back to where it started.
    assert cu.roll_hex_list(colors, 1.0) == colors
    assert cu.roll_hex_list(colors, -1.0) == colors
    assert cu.roll_hex_list(colors, 0.0) == colors


def test_roll_matches_numpy_roll():
    """The behaviour people expect, since np.roll is how it is usually done."""
    import numpy as np
    colors = cu.discretize_colormap("twilight", 16)
    for shift in (0.125, 0.5, -0.375):
        expected = list(np.roll(np.array(colors, dtype=object),
                                int(round(shift * len(colors)))))
        assert cu.roll_hex_list(colors, shift) == expected


def test_roll_is_not_a_rebalance():
    """The two compose but are different operations.

    A roll keeps every gap between colors and moves the lot; a rebalance keeps
    the ends pinned and changes the gaps. Neither can express the other, which
    is why the tab has both.
    """
    colors = cu.discretize_colormap("RdBu", 64)
    rolled = cu.roll_hex_list(colors, 0.25)
    rebalanced = cu.rebalance_hex_list(colors, [(0.5, 0.25)], 64)
    assert rolled != rebalanced
    assert set(rolled) == set(colors)
    assert rolled[0] != colors[0]
    assert rebalanced[0] == colors[0], "a rebalance pins the ends"


check("a roll keeps every color", test_roll_keeps_every_color_and_its_spacing)
check("a roll matches np.roll", test_roll_matches_numpy_roll)
check("a roll is not a rebalance", test_roll_is_not_a_rebalance)

print("Palette grids")


def test_every_shade_grid_is_the_same_shape():
    # The reported bug was the Grayscale grid coming out wider than the other
    # eight. The grids themselves were always 5x5 of identically sized chips —
    # what differed was the width the column gave them — so the shape check
    # here guards the data and the centring in ShadeGridPicker guards the
    # layout.
    shapes = set()
    for family, _base in cu.shade_families():
        grid = cu.shade_grid_for(family)
        shapes.add((len(grid), tuple(len(row) for row in grid)))
        assert all(cell for row in grid for cell in row), f"{family} has a gap"
    assert len(shapes) == 1, f"grids disagree on shape: {shapes}"
    assert shapes.pop() == (cu.SHADE_GRID_ROWS,
                            (cu.SHADE_GRID_COLS,) * cu.SHADE_GRID_ROWS)


def test_quick_palette_rows_are_the_same_width_as_a_shade_grid():
    import modes
    assert modes.CHIPS_PER_ROW == cu.SHADE_GRID_COLS
    assert not hasattr(modes, "QUICK_CHIP_SIZE"), \
        "the quick palette should use CHIP_SIZE like every other grid"
    for _family, row in cu.default_palette_rows():
        assert len(row) == modes.CHIPS_PER_ROW


check("shade grids all the same shape", test_every_shade_grid_is_the_same_shape)
check("quick palette matches the shade grid",
      test_quick_palette_rows_are_the_same_width_as_a_shade_grid)


# ===========================================================================
# 2 — the tabs, against the Qt stub
# ===========================================================================
print("Every mode page constructs")
import modes
import widgets

pages = {}
for name in ("SpliceMode", "RebalanceMode", "DiscretizeMode", "ScratchMode",
             "CitationMode"):
    check(name, lambda n=name: pages.__setitem__(n, getattr(modes, n)()))

print("Percent rulers")


def test_the_ruler_maps_fractions_to_its_own_width():
    """0% at the left edge, 100% at the right, and the inset respected."""
    ruler = widgets.PercentRuler()
    # The stub has no geometry, so drive _x directly with a known width.
    ruler.width = lambda: 200
    assert ruler._x(0.0) == 0
    assert ruler._x(1.0) == 200
    assert ruler._x(0.5) == 100
    ruler.set_inset(10, 10)
    assert ruler._x(0.0) == 10
    assert ruler._x(1.0) == 190
    assert ruler._x(0.5) == 100


def test_the_ruler_holds_its_settings():
    ruler = widgets.PercentRuler()
    assert_has(ruler, "show_midpoint", "set_marks", "set_inset", "paintEvent")
    ruler.show_midpoint(True)
    assert ruler._midpoint is True
    ruler.set_marks([0.0, 0.25, 1.0, 5.0, -1.0])
    # Out-of-range marks are dropped rather than drawn off the end.
    assert ruler._marks == [0.0, 0.25, 1.0]


def test_every_edited_colormap_has_a_ruler():
    """The tabs where you position something all carry a scale for it."""
    rulers = {
        "RebalanceMode": ("source_ruler", "result_ruler"),
        "DiscretizeMode": ("grid_ruler",),
        "ScratchMode": ("grid_ruler",),
    }
    for page_name, names in rulers.items():
        page = pages[page_name]
        for attr in names:
            ruler = getattr(page, attr)
            assert isinstance(ruler, widgets.PercentRuler), \
                f"{page_name}.{attr} is not a PercentRuler"
    # A splice card carries one too, under its range handles.
    splice = pages["SpliceMode"]
    assert splice.rows, "the splice tab should open with cards"
    for row in splice.rows:
        assert isinstance(row.track_ruler, widgets.PercentRuler)


def test_the_box_tabs_mark_their_midpoint():
    """Asked for on Discretize and From scratch specifically."""
    for page_name in ("DiscretizeMode", "ScratchMode"):
        assert pages[page_name].grid_ruler._midpoint is True, page_name
    # …and the rebalance tracks do not: there the interesting positions are
    # the handles you put there, not the halfway mark.
    assert pages["RebalanceMode"].result_ruler._midpoint is False


def test_splice_seams_are_reported_for_the_ruler():
    """The one thing you cannot read off a spliced bar is where the joins are."""
    splice = pages["SpliceMode"]
    assert_has(splice, "preview_marks")
    # Two cards at equal weight: one seam, in the middle.
    assert len(splice.rows) == 2
    for row in splice.rows:
        row.weight_slider.setValue(50)
    assert splice.preview_marks() == [0.5]

    # Weights decide where it falls. 75/25 puts the join three quarters along.
    splice.rows[0].weight_slider.setValue(75)
    splice.rows[1].weight_slider.setValue(25)
    assert splice.preview_marks() == [0.75]

    # Reversing the whole bar reverses the seams with it, or they would point
    # at the wrong colors. Driven through the handler rather than through
    # set_global_reversed, which goes via the toggle's signal — and the stub's
    # buttons do not emit.
    splice._on_global_reverse(True)
    assert splice.preview_marks() == [0.25]
    splice._on_global_reverse(False)
    assert splice.preview_marks() == [0.75]

    # A single card has no join to report.
    while len(splice.rows) > 1:
        splice.remove_row(splice.rows[-1])
    assert splice.preview_marks() == []


def test_splice_weights_add_up_to_100():
    assert cu.rebalance([50, 50], 0, 28) == [28, 72]
    assert sum(cu.rebalance([25, 25, 50], 0, 60)) == 100
    assert cu.rebalance([50, 50], 1, 100) == [1, 99]          # each keeps 1%
    assert cu.normalize_weights([50, 50, 50]) in ([34, 33, 33], [33, 34, 33], [33, 33, 34])
    # Thirds (34/33/33) with one removed: an even 50/50, not 51/49.
    assert cu.normalize_weights([34, 33]) == [50, 50] == cu.normalize_weights([33, 34])
    splice = pages["SpliceMode"]
    while len(splice.rows) > 1:
        splice.remove_row(splice.rows[-1])
    assert [r.weight() for r in splice.rows] == [100]
    splice.add_row()
    assert [r.weight() for r in splice.rows] == [50, 50]
    splice._on_weight(splice.rows[0], 28)                    # what the slider does
    assert [r.weight() for r in splice.rows] == [28, 72]
    splice.add_row()
    weights = [r.weight() for r in splice.rows]
    assert sum(weights) == 100 and weights[2] == 33, weights
    splice.remove_row(splice.rows[2])
    got = [r.weight() for r in splice.rows]
    assert sum(got) == 100 and abs(got[0] / got[1] - weights[0] / weights[1]) < 0.05, got
    splice.undo_remove()
    assert sum(r.weight() for r in splice.rows) == 100


def test_splice_locked_weights_stay_put():
    # Lock the first at 30: the other two share the remaining 70.
    assert cu.rebalance([30, 35, 35], 1, 50, locked={0}) == [30, 50, 20]
    assert cu.rebalance([30, 35, 35], 1, 99, locked={0}) == [30, 69, 1]
    # Nothing unlocked to trade with: nothing changes.
    assert cu.rebalance([30, 35, 35], 1, 50, locked={0, 2}) == [30, 35, 35]
    # Removing a colormap: the unlocked ones take up its share.
    assert cu.normalize_weights([30, 20, 20], locked={0}) == [30, 35, 35]
    # All locked: can't keep them all, so scale as if none were.
    assert sum(cu.normalize_weights([30, 20], locked={0, 1})) == 100
    splice = modes.SpliceMode()
    splice.add_row()
    rows = splice.rows
    assert len(rows) == 3
    before = [r.weight() for r in rows]                  # 34/33/33
    rows[0].is_locked = lambda: True       # the stub's toggle can't hold a state
    assert splice._locked() == {0}
    splice._on_weight(rows[1], 50)
    got = [r.weight() for r in rows]
    assert got == [before[0], 50, 100 - before[0] - 50], got
    assert "locked" in rows[0].state()
    splice._update_weight_locks()


def test_rebalance_points_are_reported_for_the_ruler():
    page = pages["RebalanceMode"]
    assert_has(page, "preview_marks")
    keep = list(page.anchors)
    try:
        page.anchors = [(0.5, 0.25), (0.8, 0.9)]
        assert page.preview_marks() == [0.25, 0.9]
    finally:
        page.anchors = keep


check("splice seams reach the ruler",
      test_splice_seams_are_reported_for_the_ruler)
check("splice weights add up to 100%", test_splice_weights_add_up_to_100)
check("splice locked weights stay put", test_splice_locked_weights_stay_put)
check("rebalance points reach the ruler",
      test_rebalance_points_are_reported_for_the_ruler)
check("the ruler maps fractions to its width",
      test_the_ruler_maps_fractions_to_its_own_width)
check("the ruler holds its settings", test_the_ruler_holds_its_settings)
check("every edited colormap has a ruler", test_every_edited_colormap_has_a_ruler)
check("the box tabs mark their midpoint", test_the_box_tabs_mark_their_midpoint)

print("Rebalance")
rb = pages["RebalanceMode"]


def test_rebalance_discrete():
    assert_has(rb, "set_discrete", "output_colors", "_result_track_colors",
               "_on_levels_changed", "refresh_sources")
    rb.set_discrete(False)
    smooth = rb.output_colors()
    assert len(smooth) == cu.REBALANCE_N

    rb.n_levels = 7
    rb.set_discrete(True)
    banded = rb.output_colors()
    # Emits the band colors themselves, exactly as the discretize tab does
    # with its boxes, so "this colormap has N levels" means one thing.
    assert len(banded) == 7
    # The bar it paints is the same colors written out at full length, so a
    # track that blends between its colors still shows flat bands.
    track = rb._result_track_colors()
    assert len(track) == cu.REBALANCE_N
    assert len(set(track)) == 7

    # Banding is applied to the finished colormap, so switching back gets the
    # rebalance out intact rather than approximately.
    rb.set_discrete(False)
    assert rb.output_colors() == smooth


def test_rebalance_shift():
    assert_has(rb, "_on_shift_changed", "_reset_shift", "_update_shift_note")
    # A roll is a permutation of the colors only while the rebalance is the
    # identity. With a point moved, the rebalance samples the rolled colormap
    # at different places and the two operations genuinely compose into
    # something that is not a permutation — so the roll is tested on its own.
    rb.anchors = [(0.5, 0.5)]
    rb.set_discrete(False)
    rb._on_shift_changed(0)
    plain = rb.output_colors()

    rb._on_shift_changed(25)
    assert abs(rb.shift - 0.25) < 1e-9
    shifted = rb.output_colors()
    assert shifted != plain
    assert sorted(shifted) == sorted(plain), "a roll invents nothing"

    # A full turn is the identity, so the ends of the slider meet.
    rb._on_shift_changed(100)
    assert rb.output_colors() == plain
    rb._on_shift_changed(-100)
    assert rb.output_colors() == plain

    # Shift and the points compose rather than fighting.
    rb._on_shift_changed(30)
    before = list(rb.anchors)
    rb._on_shift_changed(-30)
    assert rb.anchors == before
    rb._reset_shift()


def test_rebalance_round_trips_through_a_project():
    rb.n_levels = 5
    rb.set_discrete(True)
    rb._on_shift_changed(40)
    state = rb.project_state()
    assert state["discrete"] is True and state["n_levels"] == 5
    assert abs(state["shift"] - 0.4) < 1e-9
    rb.set_discrete(False)
    rb._on_shift_changed(0)
    rb.load_project_state(state)
    assert rb.discrete is True and rb.n_levels == 5
    assert abs(rb.shift - 0.4) < 1e-9
    rb._on_shift_changed(0)


check("discrete rebalance", test_rebalance_discrete)
check("rebalance shift", test_rebalance_shift)
check("rebalance round-trips", test_rebalance_round_trips_through_a_project)

print("Importing between tabs")
sc = pages["ScratchMode"]


def test_scratch_imports_from_another_tab():
    assert_has(sc, "_import_selected", "_import_colormap", "refresh_sources")
    cu.set_studio_colors("splice", cu.discretize_colormap("turbo", 256))
    sc._import_colormap(cu.STUDIO_NAMES["splice"])
    assert len(sc.hex_colors) == sc.n_slots
    assert all(c for c in sc.hex_colors), "every box should be filled"
    assert cu.STUDIO_NAMES[sc.STUDIO_KEY] not in cu.source_colormap_names(
        cu.STUDIO_SOURCE, exclude=sc.STUDIO_KEY)
    sc.refresh_sources()


def test_every_building_tab_excludes_itself():
    for page in (pages["SpliceMode"], pages["RebalanceMode"],
                 pages["DiscretizeMode"], pages["ScratchMode"]):
        key = page.STUDIO_KEY
        assert key in cu.STUDIO_NAMES, f"{key} is not a registry key"
        for name in cu.source_colormap_names(cu.STUDIO_SOURCE, exclude=key):
            assert name != cu.STUDIO_NAMES[key]


check("scratch imports from another tab", test_scratch_imports_from_another_tab)


class _Target:
    def __init__(self, index):
        self.index = index


def test_scratch_has_the_discretize_tools():
    page = modes.ScratchMode()
    assert_has(page, "set_drag_mode",
               "_on_insert_before", "_on_insert_after", "_on_duplicate")
    # Picking a color is the palette's job here: no Pick color / Color grid.
    assert "pick_btn" not in page.__dict__ and "grid_btn" not in page.__dict__
    for name in ("drag_move_btn", "drag_swap_btn",
                 "insert_before_btn", "insert_after_btn", "duplicate_btn",
                 "remove_slot_btn", "clear_all_btn", "add_start_btn", "edit_card"):
        assert name in page.__dict__, name
    page.n_slots = 12
    page.hex_colors = ["#000000", None, "#FFFFFF", "#FF0000"] + [None] * 8
    # Swap is the default here: onto an empty box, the color moves there.
    assert page.drag_mode == modes.DRAG_SWAP
    page._on_move_requested(_Target(1), 0)
    assert page.hex_colors[:4] == [None, "#000000", "#FFFFFF", "#FF0000"]
    # Move shifts the boxes between along by one.
    page.set_drag_mode(modes.DRAG_MOVE)
    page._on_move_requested(_Target(0), 3)
    assert page.hex_colors[:4] == ["#FF0000", None, "#000000", "#FFFFFF"]
    # Insert blends with the nearest real colors either side, skipping holes.
    page.set_selection([2], current=2, anchor=2)
    page._on_insert_after()
    assert page.n_slots == 13 and len(page.hex_colors) == 13
    assert page.hex_colors[3] == cu.interpolate_hex("#000000", "#FFFFFF", 0.5)
    page.set_selection([2], current=2, anchor=2)
    page._on_insert_before()
    assert page.hex_colors[2] == cu.interpolate_hex("#FF0000", "#000000", 0.5)
    assert page.n_slots == 14
    page.set_selection([0], current=0, anchor=0)
    page._on_duplicate()
    assert page.hex_colors[:2] == ["#FF0000", "#FF0000"] and page.n_slots == 15


def test_scratch_imports_any_colormap():
    page = modes.ScratchMode()
    page._import_colormap("viridis")
    assert page.hex_colors == cu.resample_hex_list(
        cu.discretize_colormap("viridis", page.n_slots), page.n_slots)
    page._import_colormap("not a colormap")          # nothing happens
    assert all(page.hex_colors)
    page.import_picker.name = "magma"
    page.hex_colors = [None] * page.n_slots
    page._import_selected()
    assert page.hex_colors == cu.resample_hex_list(
        cu.discretize_colormap("magma", page.n_slots), page.n_slots)


def test_typed_colors_and_interpolate():
    assert widgets.parse_typed_color("teal") == "#008080"
    assert widgets.parse_typed_color("xkcd:ultramarine") is not None
    assert widgets.parse_typed_color("light red") is not None
    assert widgets.parse_typed_color("3d5a80") == "#3D5A80"
    assert widgets.parse_typed_color("not a color") is None
    gaps = ["#000000", None, None, "#FFFFFF", None]
    assert modes.interior_gaps(gaps) == [1, 2]
    assert modes.fill_interior_gaps(gaps) and gaps[1] and gaps[2] and gaps[4] is None
    assert not modes.fill_interior_gaps(["#000000", "#FFFFFF"])
    d = modes.DiscretizeMode()
    d.hex_colors[3] = None
    d.hex_colors[4] = None
    d._interpolate_blanks()
    assert all(d.hex_colors)
    d.set_selection([2], current=2, anchor=2)
    d._use_colormap_chip("#123456")
    assert d.hex_colors[2] == "#123456"
    dlg = modes.ColormapChipsDialog()
    assert len(dlg.colors()) == modes.CHIPS_DEFAULT


def test_scratch_palettes_take_turns():
    page = modes.ScratchMode()
    assert not page.quick_palette_showing()
    page._toggle_quick_palette()
    assert page.quick_palette_showing()
    page._toggle_quick_palette()
    assert not page.quick_palette_showing()
    page._toggle_quick_palette()
    page.reset()
    assert not page.quick_palette_showing()


check("scratch has the discretize tools", test_scratch_has_the_discretize_tools)
check("scratch imports any colormap", test_scratch_imports_any_colormap)
check("scratch palettes take turns", test_scratch_palettes_take_turns)
check("typed colors and interpolate", test_typed_colors_and_interpolate)
check("no tab offers itself", test_every_building_tab_excludes_itself)

print("MainWindow")
import main as app_main

win = app_main.MainWindow()

def test_the_window_has_its_parts():
    """Attributes the window itself sets (the stub answers to any name, so
    __dict__: an attribute made on another object, say the preview dock's,
    and used from the window must be the window's own too)."""
    for name in ("preview_panel", "value_chip", "stack", "rebalance_mode",
                 "discretize_mode", "_boxes_follow"):
        assert name in win.__dict__, name
    assert "value_chip" in win.preview_panel.__dict__
    assert "match_switch" in win.preview_panel.__dict__
    assert "percent_switch" in win.preview_panel.__dict__
    for page in (win.discretize_mode, win.scratch_mode, win.rebalance_mode):
        assert "match_switch" in page.__dict__ and "match_label" in page.__dict__, page


check("the window has its parts", test_the_window_has_its_parts)
check("window has the methods the tabs are wired to",
      lambda: assert_has(win, "_publish_tab_colors", "_tab_pages",
                         "_switch_page", "_update_export_labels",
                         "_tab_index_from"))


def test_nav_matches_the_pages():
    assert len(win._nav_buttons()) == len(win.TAB_KEYS), (
        f"{len(win._nav_buttons())} nav buttons for "
        f"{len(win.TAB_KEYS)} tab keys")
    # The retired tab is gone from all three. __dict__ rather than hasattr:
    # the stub answers to any attribute name, so hasattr is always True here.
    assert "colorbar" not in win.TAB_KEYS
    assert "nav_colorbar" not in win.__dict__
    assert "colorbar_mode" not in win.__dict__
    assert "colorbar" not in dict(win._tab_pages())


def test_the_preview_dock_has_rulers():
    dock = win.preview_panel
    for attr in ("bar_ruler", "discrete_ruler"):
        assert isinstance(getattr(dock, attr), widgets.PercentRuler), attr
    # Both bars' middles marked (in percent and in data values alike).
    assert dock.discrete_ruler._midpoint is True
    assert dock.bar_ruler._midpoint is True


def test_a_retired_tab_in_a_project_lands_somewhere_real():
    """An old save naming the colorbar tab must not land on Splice by default."""
    assert win._tab_index_from({"tab": "colorbar"}) == win.TAB_KEYS.index("scratch")
    assert win._tab_index_from({"tab": "cite"}) == win.TAB_KEYS.index("cite")
    assert win._tab_index_from({"tab": "splice"}) == 0
    # A version-2 file still lands where it used to.
    assert win._tab_index_from({"tab": 2}) == win.TAB_KEYS.index("scratch")
    # And anything unrecognisable falls back rather than raising.
    assert win._tab_index_from({"tab": "nonsense"}) == 0
    assert win._tab_index_from({}) == 0


check("nav buttons match the pages", test_nav_matches_the_pages)
check("the preview dock has rulers", test_the_preview_dock_has_rulers)
check("a retired tab lands somewhere real",
      test_a_retired_tab_in_a_project_lands_somewhere_real)
check("switch to every page",
      lambda: [win._switch_page(i, b) for i, b in enumerate(win._nav_buttons())])
check("export labels", win._update_export_labels)
check("tabs publish into the registry",
      lambda: [win._publish_tab_colors(k)(cu.discretize_colormap("plasma", 32))
               for k, _p in win._tab_pages()])


def test_the_danger_buttons_share_a_row():
    """Less scrolling: Reset colors (Discretize) ends the tools card's last
    row, and Reset weights / Drop all points (Rebalance) end the Bar row."""
    d, r = win.discretize_mode, win.rebalance_mode
    assert d.danger_row is d.blank_row
    # Rebalance: Bar and Levels on the Shift row above the bars; Reset and
    # Drop all on the point row below them.
    # (Each pair is one FoldRow: one line, or two when the tab is narrow.)
    assert (r.shift_row, r.bar_row) == (r.shift_fold.first, r.shift_fold.second)
    assert (r.point_row, r.all_points_row) == (r.point_fold.first, r.point_fold.second)


check("danger buttons share a row", test_the_danger_buttons_share_a_row)
check("the stack is sized by the tab on show", win._fit_stack_to_page)


def test_the_project_file_still_round_trips():
    data = win._project_data()
    assert data["version"] == win.PROJECT_VERSION
    assert set(data["tabs"]) == {k for k, _p in win._tab_pages()}
    # Every tab's state must be a dict the matching page can read back.
    for key, page in win._tab_pages():
        state = data["tabs"][key]
        assert isinstance(state, dict), key
        page.load_project_state(state)


check("the project file round-trips", test_the_project_file_still_round_trips)

print("Color vision")
import vision

RDYLGN = cu.discretize_colormap("RdYlGn", 11)
VIRIDIS = cu.discretize_colormap("viridis", 11)


def test_the_check_rates_what_the_preview_shows():
    safe = vision.run_check(VIRIDIS, 8)
    assert safe.rating == "safe" and safe.kind == "sequential", safe.summary()
    assert safe.badge()[1] == "Color-blind safe"
    bad = vision.run_check(RDYLGN, 10)
    assert bad.rating == "problem" and bad.kind == "diverging"
    assert bad.continuous is not None and bad.discrete is not None
    assert "deuteranopia" in bad.summary() or "protanopia" in bad.summary()
    # Greyscale notes come last: they are about printing.
    visions = [i.vision for _w, i in bad.issues]
    assert visions.index("greyscale") > max(i for i, v in enumerate(visions) if v != "greyscale") - 1
    cats = vision.run_check(["#E69F00", "#56B4E9", "#009E73", "#0072B2"], 4, "qualitative")
    assert cats.continuous is None and cats.kind == "qualitative"
    assert vision.run_check(["#123456"], 10).rating == "none"


def test_issue_spans_point_at_the_bar():
    bad = vision.run_check(RDYLGN, 10)
    for which, issue in bad.issues:
        for lo, hi in vision.issue_spans(which, issue, bad):
            assert 0.0 <= lo < hi <= 1.0, (which, issue.where, lo, hi)
    boxes = next(i for w, i in bad.issues if w == "discrete" and i.where)
    lo, hi = vision.issue_spans("discrete", boxes, bad)[0]
    assert abs(lo * bad.n_boxes - round(lo * bad.n_boxes)) < 1e-9
    # The two sides of a diverging map: two marks, not one stretch.
    sides = next(i for w, i in bad.issues if w == "continuous" and "two sides" in i.message)
    marks = vision.issue_spans("continuous", sides, bad)
    assert len(marks) == 2 and marks[0][1] < 0.5 < marks[1][0]


def test_simulated_colors_only_in_the_preview():
    assert vision.show(VIRIDIS, "normal") == VIRIDIS
    seen = vision.show(RDYLGN, "deutan")
    assert seen != RDYLGN and len(seen) == len(RDYLGN)
    assert vision.short_name("deutan") == "Green-blind (deutan)"
    assert vision.short_name("deutan", 0.5) == "Green-weak (deutan)"


def test_the_dock_sees_as_a_color_blind_reader():
    dock = win.preview_panel
    dock.set_colors(RDYLGN)
    assert dock.check.rating == "problem"
    real = dock.continuous_colors()
    dock.set_vision("deutan")
    assert dock.vision == "deutan"
    assert dock.bar._colors == vision.show(real, "deutan")
    assert dock.bar._colors != real
    # Exports read the real colors whatever the preview shows.
    assert dock.continuous_colors() == real
    assert dock.discrete_colors() == cu.resample_hex_list(RDYLGN, dock.n_boxes())
    dock._draw_data_preview()
    dock.set_severity(0.5)
    assert dock.check.discrete.severity == 0.5
    dock.set_severity(1.0)
    dock.set_vision("normal")
    assert dock.bar._colors == real
    dock.set_check_kind("qualitative")
    assert dock.check.continuous is None
    dock.set_check_kind("auto")
    dock.set_colors([])
    assert dock.check.rating == "none"


def test_the_check_window():
    dock = win.preview_panel
    dock.set_colors(RDYLGN)
    dlg = dock.open_check()
    assert dlg is dock.open_check(), "one window, brought back"
    assert dlg._check is dock.check and len(dlg._rows) == 2 * len(vision.VISIONS)
    dlg._on_issue(0)
    assert dlg._highlight is not None
    dlg._on_issue(-1)
    assert dlg._highlight is None
    # It follows the preview.
    dock.set_colors(VIRIDIS)
    assert dlg._check is dock.check and dlg._check.rating == "safe"
    dlg.show_check([], vision.Check(kind="auto"))
    dlg.draw()


def test_ratings_and_the_safe_category():
    assert cu.SAFE_CATEGORY in cu.category_names()
    assert cu.cvd_rating("viridis").safe and cu.cvd_rating("cividis").safe
    bad = cu.cvd_rating("RdYlGn")
    assert bad.rating == "problem" and bad.kind == "diverging" and "two sides" in bad.reason
    assert cu.cvd_rating("jet").kind == "rainbow"
    assert cu.cvd_rating("Dark2").safe_count == 3, "ColorBrewer: safe up to 3 classes"
    safe = cu.names_for(cu.MATPLOTLIB_SOURCE, cu.SAFE_CATEGORY)
    assert "viridis" in safe and "jet" not in safe and "RdYlGn" not in safe
    assert cu.names_in_category(cu.SAFE_CATEGORY) == safe
    # "Color-blind safe" works for every source; matplotlib's categories don't.
    assert cu.category_allowed("cmocean", cu.SAFE_CATEGORY)
    assert not cu.category_allowed("cmocean", "Diverging")
    assert cu.category_allowed(cu.MATPLOTLIB_SOURCE, "Diverging")
    # Reversing a colormap changes nothing: the rating is kept by name.
    assert cu.cvd_rating("RdYlGn") is bad


def test_suggestions_are_safe_and_alike():
    for name in ("RdYlGn", "Spectral", "jet", "hsv"):
        r = cu.cvd_rating(name)
        alts = cu.safe_alternatives(name, r.kind, 3, exclude=(name,))
        assert alts, name
        want = "sequential" if r.kind == "rainbow" else r.kind
        for alt in alts:
            assert cu.cvd_rating(alt).safe and cu.cvd_rating(alt).kind == want, (name, alt)
    assert cu.safe_alternatives("tab10", "qualitative") == []
    check = vision.run_check(RDYLGN, 10)
    assert check.suggestions and "diverging" in vision.suggestion_words(check)
    assert vision.run_check(VIRIDIS, 8).suggestions == []


def test_a_studio_colormap_is_rated_as_it_is_now():
    cu.set_studio_colors("scratch", ["#D62728", "#FFFFFF", "#2CA02C"])
    name = cu.STUDIO_NAMES["scratch"]
    assert not cu.cvd_rating(name).safe
    cu.set_studio_colors("scratch", cu.discretize_colormap("viridis", 11))
    assert cu.cvd_rating(name).safe


def test_one_colormap_one_rating_everywhere():
    """The Studio's badge, the pickers' marks and the Plot page rate the same
    colors the same way, whatever the number of levels or the resolution."""
    cases = [VIRIDIS, RDYLGN, cu.discretize_colormap("cividis", 7),
             cu.discretize_colormap("coolwarm", 12), cu.discretize_colormap("jet", 9),
             ["#2166AC", "#F7F7F7", "#B2182B"], ["#FFFFCC", "#41B6C4", "#0C2C84"]]
    for anchors in cases:
        want = cu.rate_colors(anchors).rating
        for n in (3, 8, 10, 20, 64):
            assert vision.run_check(anchors, n).rating == want, (anchors[:2], n)
        # What the Plot page is sent (the smooth colors at the preview's N) rates
        # the same as what the Studio checked, at the usual N.
        assert cu.rate_colors(cu.interpolate_hex_list(anchors, 256)).rating == want
    # A named colormap: the list's mark is the badge's rating.
    for name in ("viridis", "RdYlGn", "jet", "Dark2", "twilight"):
        kind = cu.cvd_kind_of(name)
        assert vision.run_check(cu.colormap_hex(name, kind), 10, kind).rating \
            == cu.cvd_rating(name).rating, name


def test_the_check_kind_travels_with_the_colormap():
    from esdtools.tools import colormap_plugin
    W = colormap_plugin.window_class(app_main, embedded=True)
    w = W({}, send=lambda payload: None)
    dock = w.preview_panel
    dock.set_check_kind("qualitative")
    assert w._project_data()["vision"] == {"kind": "qualitative"}
    # Another colormap opened in the same window: back to Automatic...
    w.load({"layer": "L", "project": {"tabs": {}, "tab": "splice"}}, fresh=True)
    assert dock.check_kind == "auto"
    # ...unless its project says how it was checked.
    w.load({"layer": "L", "project": {"tabs": {}, "vision": {"kind": "diverging"}}})
    assert dock.check_kind == "diverging"
    w.load({"layer": "M"}, fresh=True)
    assert dock.check_kind == "auto"
    assert w.exit_action is not None


check("the check rates what the preview shows", test_the_check_rates_what_the_preview_shows)
check("one colormap, one rating everywhere", test_one_colormap_one_rating_everywhere)
check("the check kind travels with the colormap", test_the_check_kind_travels_with_the_colormap)


def test_a_loaded_colormap_opens_on_its_tab():
    """A colormap loaded on a Plot Studio layer without a Studio project gets
    one (core/colormap_files.project_for): Open colormap studio shows it on
    Discretize (boxes) or Rebalance (a ramp, imported)."""
    from esdtools.core import colormap_files as cf
    from esdtools.tools import colormap_plugin
    W = colormap_plugin.window_class(app_main, embedded=True)
    w = W({}, send=lambda payload: None)
    boxes = ["#FF0000", "#00FF00", "#0000FF", "#FFFFFF"]
    project = cf.project_for("four", boxes)
    w.load({"layer": "L", "project": project}, fresh=True)
    assert w.TAB_KEYS[w._tab_index_from(project)] == "discretize"
    assert [c for c in w.discretize_mode.hex_colors if c] == boxes
    ramp = cu.interpolate_hex_list(["#000000", "#FF8000", "#FFFFFF"], 64)
    project = cf.project_for("fire", ramp)
    w.load({"layer": "L", "project": project}, fresh=True)
    assert w.TAB_KEYS[w._tab_index_from(project)] == "rebalance"
    # (Rebalance's colormap box is a stand-in here: its source, and the
    # colormap listed there.)
    assert w.rebalance_mode.source_key == cu.STUDIO_SOURCE
    assert "Imported: fire" in w.rebalance_mode._available_names()
    assert cu.studio_colors("Imported: fire") == ramp
    # The project as the Studio holds it: what a layer reads from here when it
    # takes a tab's colormap (cmap_utils.current_project).
    held = cu.current_project()
    assert isinstance(held, dict) and held["imported"]["Imported: fire"] == ramp


check("a loaded colormap opens on its tab", test_a_loaded_colormap_opens_on_its_tab)
check("ratings and the safe category", test_ratings_and_the_safe_category)
check("suggestions are safe and alike", test_suggestions_are_safe_and_alike)
check("a studio colormap is rated as it is now", test_a_studio_colormap_is_rated_as_it_is_now)
check("issue spans point at the bar", test_issue_spans_point_at_the_bar)
check("simulated colors only in the preview", test_simulated_colors_only_in_the_preview)
check("the dock sees as a color-blind reader", test_the_dock_sees_as_a_color_blind_reader)
check("the check window", test_the_check_window)

print("Data values")
import values


def test_the_scale_maps_values():
    sc = values.ValueScale()
    sc.set_linear(-10, 10, [-10, -5, 0, 5, 10])
    assert sc.active() and sc.fraction_of(0) == 0.5 and sc.value_at(0.75) == 5.0
    assert sc.snap(0.505) == 0.5 and sc.snap(0.53) == 0.53, "only near a level"
    sc.snap_on = False
    assert sc.snap(0.505) == 0.505
    assert sc.fmt(2.5) == "2.5" and sc.fmt(-5.0) == "-5" and sc.ticks() == [-10, -5, 0, 5, 10]
    sc.set_by_band([0, 1, 5, 20])
    assert sc.how == "by band" and abs(sc.fraction_of(5) - 2 / 3) < 1e-12
    assert abs(sc.value_at(1 / 3) - 1.0) < 1e-12
    sc2 = values.ValueScale()
    sc2.load(sc.to_dict())
    assert sc2.knots_v == sc.knots_v and sc2.on
    assert values.parse_levels("0:5:20") == [0, 5, 10, 15, 20]
    assert values.parse_levels("3, 1 2") == [1.0, 2.0, 3.0]


check("the scale maps values", test_the_scale_maps_values)

print()
if failures:
    for name, tb in failures:
        print("=" * 70)
        print(name)
        print(tb)
    sys.exit(1)
print("all smoke checks passed")
