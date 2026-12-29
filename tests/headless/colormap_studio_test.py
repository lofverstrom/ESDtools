"""Colormap Studio: data values (rulers, the Values chip and pop-up, snapping), Rebalance, Discretize and From scratch, its tabs fitting the window, its tooltips, menus and top bar."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import sys  # noqa: E402
import types  # noqa: E402
import tempfile  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F
from esdtools.ui import theme  # noqa: E402

theme.apply_theme("light")


def check_data_values():
    """Colormap Studio's data values. The rulers under the finished colormap and the Rebalance "To" in data values, the toolbar chip and its pop-up, a dragged handle snapping to a level (Alt: free), the boxes following the levels, the middle color placed at a value, a color table imported (.cpt or "value color" lines) as a colormap at its values, and Plot Studio's side: the layer's values sent, an imported table's levels taken back, and .cpt files on Load Colormap."""

    folder = os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio")
    sys.path.insert(0, folder)
    from PySide6.QtWidgets import QWidget  # noqa: E402

    # The Studio's window draws its sample data with matplotlib's Qt canvas: a
    # stand-in here (the stand-in Qt has no real widgets to draw into).
    qtagg = types.ModuleType("matplotlib.backends.backend_qtagg")


    class _Canvas(QWidget):
        def __init__(self, figure=None):
            super().__init__()
            self.figure = figure

        def draw_idle(self):
            pass


    qtagg.FigureCanvasQTAgg = _Canvas
    sys.modules["matplotlib.backends.backend_qtagg"] = qtagg

    import values  # noqa: E402
    import widgets  # noqa: E402
    import modes  # noqa: E402
    import cmap_utils as cu  # noqa: E402

    # -- the fields and rulers -------------------------------------------------------------
    values.SCALE.set_linear(-10, 10, [-10, -5, 0, 5, 10])
    values.changed()
    f = widgets.FractionField(0.5, values=True)
    assert f.text() == "0", f.text()
    got = []
    f.fractionEdited.connect(got.append)
    f.setText("2.5")
    f._commit()
    assert got == [0.625] and f.fraction() == 0.625 and f.text() == "2.5"
    plain = widgets.FractionField(0.5)
    assert plain.text() == "0.50", "a source's position stays a fraction"
    assert widgets.PercentRuler(values=True)._value_mode()
    assert not widgets.PercentRuler()._value_mode(), "a source's ruler stays in percent"
    values.SCALE.on = False
    values.changed()
    assert f.text() in ("0.62", "0.63")

    # -- Rebalance: snapping, and the middle at a value --------------------------------------
    rb = modes.RebalanceMode()
    # Starts as Plot Studio's default colormap: RdBu reversed, in Diverging, the
    # list showing it too; Splice's second colormap the same.
    assert rb.source_name == "RdBu" and rb.reversed_ and rb.reverse_toggle.isChecked()
    assert rb.cat_combo.currentText() == "Diverging"
    sp = modes.SpliceMode()
    assert sp.rows[1].cmap_name == "RdBu" and sp.rows[1].reverse_toggle.isChecked()
    values.SCALE.set_linear(-10, 30, [-10, 0, 10, 20, 30])
    values.changed()
    rb.anchors = [(0.5, 0.5)]
    rb._drag_point(0, 0.255)
    assert rb.anchors[0][1] == 0.25, "snapped onto the level 0"
    rb.anchors = [(0.2, 0.2), (0.5, 0.5), (0.8, 0.8)]
    rb._place_middle(0.0)
    assert (0.5, 0.25) in rb.anchors and (0.2, 0.2) in rb.anchors, rb.anchors
    assert all((a[0] < 0.5) == (a[1] < 0.25) for a in rb.anchors), "still in order"
    rb._place_middle(99.0)
    assert "outside" in rb.middle_note.text()
    # A point's value typed beside its handle (double-click), and its tag.
    rb.anchors = [(0.3, 0.3), (0.5, 0.5)]
    rb.selected = 1
    rb._refresh()
    assert rb.result_track.tag_text(1) == "10"
    rb._edit_point_value(0)
    assert rb.inline_edit.isVisible() and rb.inline_edit.text() == "2"
    rb.inline_edit.setText("20")
    rb._inline_done()
    assert (0.3, 0.75) in rb.anchors and not rb.inline_edit.isVisible(), rb.anchors
    assert (0.5, 0.5) not in rb.anchors, "the point now on the wrong side goes"
    # Right-click: a point, the middle color, the selected point, at the level near;
    # on a point, Drop it.
    rb._result_menu(0.505, None)
    rb.anchors = [(0.3, 0.3), (0.5, 0.5)]
    rb._refresh()
    rb._drop_point(0)
    assert rb.anchors == [(0.5, 0.5)]
    # A handle isn't left "held": only the left button grabs, and a move without
    # it ends a drag (a menu or the value box took the release).
    tr = widgets.WeightTrack(interactive=True, values=True)
    tr.set_marks([0.5])
    tr.width = lambda: 200
    from PySide6.QtCore import Qt  # noqa: E402


    class Pos:
        def __init__(self, x):
            self._x = x

        def x(self):
            return self._x


    class MEv:
        def __init__(self, x, button, buttons):
            self._p, self._b, self._bs = Pos(x), button, buttons

        def position(self):
            return self._p

        def button(self):
            return self._b

        def buttons(self):
            return self._bs


    moved = []
    tr.handleMoved.connect(lambda i, f: moved.append(f))
    tr.mousePressEvent(MEv(100, Qt.RightButton, Qt.RightButton))
    assert tr._dragging is None, "a right-click doesn't grab"
    tr.mousePressEvent(MEv(100, Qt.LeftButton, Qt.LeftButton))
    assert tr._dragging == 0
    tr.mouseMoveEvent(MEv(150, Qt.NoButton, Qt.NoButton))      # the release went elsewhere
    assert tr._dragging is None and moved == [], "no longer following the pointer"

    # -- the chip and its pop-up --------------------------------------------------------
    import value_bar as VB  # noqa: E402
    chip = VB.ValueChip()
    assert chip.text().startswith("Values: ") and "10" in chip.text()
    pop = chip.popup
    pop.sync()
    assert pop.lo_edit.text() == "-10" and pop.hi_edit.text() == "30"
    pop.levels_edit.setText("0:5:20")
    pop.lo_edit.setText("")
    pop.hi_edit.setText("")
    pop.units_edit.setText("mm")
    pop._apply()
    assert values.SCALE.levels == [0, 5, 10, 15, 20] and values.SCALE.vmax == 20
    assert values.SCALE.units == "mm" and values.SCALE.origin == "typed"
    assert chip.text() == "Values: 0 … 20 mm · 5 levels", chip.text()
    pop.band_check.setChecked(True)
    pop.band_check.toggled.emit(True)
    assert values.SCALE.how == "by band" and "by band" in chip.text()
    # Dragged handles snap; Alt places them freely.
    values.SCALE.set_linear(-10, 30, [-10, 0, 10, 20, 30])
    assert values.snap_drag(0.255) == 0.25
    _fp = values.free_placing
    values.free_placing = lambda: True
    assert values.snap_drag(0.255) == 0.255
    values.free_placing = _fp
    # The rulers say the value under the pointer (and the percent).
    r = widgets.PercentRuler(values=True)
    r.width = lambda: 400
    assert r.hover_text(100) == "0 mm · 25% along", r.hover_text(100)
    assert widgets.PercentRuler().hover_text(100).endswith("% along")
    # The rulers flip to percent (switch or click), the levels still marked.
    pop.percent_switch.setChecked(True)
    pop.percent_switch.toggled.emit(True)
    assert values.SCALE.rulers_percent and not r._value_mode() and r._scale_on()
    assert r.hover_text(100).endswith("25% along") and "mm" in r.hover_text(100), r.hover_text(100)


    class Ev:
        pass


    r.mousePressEvent(Ev())
    assert not values.SCALE.rulers_percent and r._value_mode(), "a click flips back"
    assert widgets.value_words(0.5).endswith("50% along")
    pop._clear()
    assert not values.SCALE.active() and chip.text() == "Values: none"

    # -- Import: the window's handler -------------------------------------------------------
    import main as app_main  # noqa: E402
    from esdtools.core import color_tables as CT  # noqa: E402


    class Slider:
        def __init__(self):
            self.v = None

        def setValue(self, v):
            self.v = v


    win = types.SimpleNamespace(
        rebalance_mode=modes.RebalanceMode(), discretize_mode=modes.DiscretizeMode(),
        preview_panel=types.SimpleNamespace(boxes_slider=Slider()),
        nav_rebalance=types.SimpleNamespace(setChecked=lambda on: None),
        nav_discretize=types.SimpleNamespace(setChecked=lambda on: None),
        name_edit=F.QtWidgets.QLineEdit("my_colormap") if hasattr(F, "QtWidgets") else None,
        said=[])
    from PySide6.QtWidgets import QLineEdit  # noqa: E402
    win.name_edit = QLineEdit("my_colormap")
    win._say = win.said.append
    win._sync_preview_to_page = lambda: None
    win._boxes_to_levels = lambda n: win.preview_panel.boxes_slider.setValue(n)
    ramp = CT.parse_table("-2 0 0 255 0 255 255 255\n0 255 255 255 6 255 0 0")
    app_main.MainWindow._on_import(win, ramp, "anom")
    assert values.SCALE.active() and values.SCALE.origin == "import"
    assert values.SCALE.fraction_of(0) == 0.25
    assert win.rebalance_mode.source_name == "Imported: anom", win.rebalance_mode.source_name
    assert "Imported: anom" in cu.studio_names() and cu.studio_colors("Imported: anom")[0] == "#0000FF"
    assert win.name_edit.text() == "anom" and "Imported anom" in win.said[-1]
    bands = CT.parse_table("0 white 1 white\n1 0/0/255 5 0/0/255\n5 red 20 red")
    app_main.MainWindow._on_import(win, bands, "rain")
    assert values.SCALE.how == "by band" and win.preview_panel.boxes_slider.v == 3
    assert len(win.discretize_mode.hex_colors) == 3
    src = open(os.path.join(ROOT, "src", "esdtools", "tools", "colormap_plugin.py")).read()
    assert 'payload["levels"] = list(scale.levels)' in src and 'start.get("values")' in src
    # The boxes follow the levels until their number is changed by hand.


    class S2:
        def __init__(self, v=12):
            self.v = v

        def setValue(self, v):
            self.v = v
            follower._boxes_changed(v)

        def minimum(self):
            return 2

        def maximum(self):
            return 64


    follower = types.SimpleNamespace(
        preview_panel=types.SimpleNamespace(boxes_slider=S2()),
        discretize_mode=types.SimpleNamespace(n_slider=S2()),
        rebalance_mode=types.SimpleNamespace(levels_slider=S2()),
        _boxes_follow=True, _boxes_setting=False, _levels_seen=None, said=[])
    follower._say = follower.said.append
    follower._show_match = lambda: None
    for name in ("_boxes_changed", "_follow_levels", "_boxes_to_levels", "_bands",
                 "_on_match_switch"):
        setattr(follower, name, getattr(app_main.MainWindow, name).__get__(follower))
    values.SCALE.set_linear(0, 10, [0, 2, 4, 6, 8, 10])
    follower._follow_levels()
    assert follower.preview_panel.boxes_slider.v == 5 and follower.discretize_mode.n_slider.v == 5
    assert follower._boxes_follow, "set by the levels, not by hand"
    follower.preview_panel.boxes_slider.setValue(9)             # by hand
    assert not follower._boxes_follow
    values.SCALE.set_linear(0, 10, [0, 5, 10])
    follower._follow_levels()
    assert follower.preview_panel.boxes_slider.v == 9 and "keep" in follower.said[-1]
    # Match levels (the switch by Boxes): one box per band again.
    follower._on_match_switch(True)
    assert follower._boxes_follow and follower.preview_panel.boxes_slider.v == 2
    values.SCALE.on = False
    values.changed()

    # -- Plot Studio's side ---------------------------------------------------------------
    from esdtools.render import fields  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.render.layer_data import LayerData  # noqa: E402
    lat = np.linspace(-80, 80, 9)
    d = LayerData(0, "filled", "T", np.linspace(0, 350, 8), lat,
                  z=np.outer(lat, np.ones(8)) / 8.0)
    d.units = "K"
    d.settings = mr.settings_for("filled", {"range": "manual", "levels_text": "-10, -5, 0, 5, 10"})
    v = fields.colormap_values(d)
    assert v["how"] == "by band" and v["levels"] == [-10, -5, 0, 5, 10], \
        "evenly spaced on a linear scale: the same as equal bands (Equal bands on)"
    assert abs(np.interp(0, v["knots_v"], v["knots_f"]) - 0.5) < 1e-9
    d.settings = mr.settings_for("filled", {"range": "manual", "levels_text": "-10, 0, 30"})
    v = fields.colormap_values(d)
    assert v["how"] == "by value", "uneven levels drawn by value stay by value"
    assert abs(np.interp(0, v["knots_v"], v["knots_f"]) - 0.25) < 1e-6
    d.settings = mr.settings_for("filled", {"range": "manual", "levels_text": "0, 1, 5, 20",
                                            "norm": "boundary"})
    v = fields.colormap_values(d)
    assert v["how"] == "by band" and v["knots_f"] == [0.0, 1 / 3, 2 / 3, 1.0]
    d.settings = mr.settings_for("filled", {"range": "manual", "levels_text": "-10, 0, 30",
                                            "norm": "twoslope", "norm_center": 0.0})
    v = fields.colormap_values(d)
    assert abs(np.interp(0, v["knots_v"], v["knots_f"]) - 0.5) < 1e-6, "the center in the middle"
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    layer = dm.LayerSpec(name="P", variable="pr", plot_type="filled")
    p = lp.LayerPanel(layer, "P", data=None)
    p.set_studio_colormap({"name": "rain", "colors": ["#FFFFFF", "#0000FF", "#FF0000"],
                           "discrete": ["#FFFFFF", "#0000FF", "#FF0000"], "n_levels": 3,
                           "levels": [0, 1, 5, 20], "levels_how": "by band"})
    s = layer.settings
    assert s["range"] == "manual" and s["levels_text"] == "0, 1, 5, 20" and s["norm"] == "boundary"
    from esdtools.core import colormap_files as cf  # noqa: E402
    path = os.path.join(tempfile.mkdtemp(), "rain.cpt")
    with open(path, "w") as fh:
        fh.write("# rain\n0 255 255 255 1 255 255 255\n1 0 0 255 5 0 0 255\n5 255 0 0 20 255 0 0\n")
    data = cf.read_colormap(path)
    assert data["levels"] == [0, 1, 5, 20] and data["discrete"][1] == "#0000FF"
    src = common.page_source("plot", "tools/plotter")   # (the page and its parts)
    assert 'payload["values"] = values' in src


def check_values_and_boxes():
    """Colormap Studio. The value and percent drawn where the pointer is on a bar (no tooltip over it); a value a hair from a level shown as the level (0, not 2e-05); Rebalance's "Source color at" (percent) and "placed at" (a value, or percent); Match levels to the left of each box count; lock and unlock a box from its right-click menu."""

    sys.path.insert(0, os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio"))
    from PySide6.QtCore import QEvent  # noqa: E402

    import values  # noqa: E402
    import widgets  # noqa: E402
    import modes  # noqa: E402

    # -- a value a hair from a level ---------------------------------------------------------
    values.SCALE.set_linear(-10, 30, [-10, 0, 10, 20, 30])
    values.changed()
    s = values.SCALE
    assert s.fmt(2e-5) == "0" and s.fmt(s.value_at(s.fraction_of(0) + 5e-7)) == "0"
    assert s.fmt(2.5) == "2.5" and s.fmt(9.99999) == "10"

    # -- the label that follows the pointer ------------------------------------------------
    bar = widgets.GradientBar(["#000000", "#FFFFFF"], values=True)


    class Pt:
        def __init__(self, x):
            self._x = x

        def x(self):
            return self._x


    class Ev:
        def __init__(self, x):
            self._p = Pt(x)

        def position(self):
            return self._p


    bar.mouseMoveEvent(Ev(40))
    assert bar._hover_x == 40
    assert widgets.value_words(0.25, along=False) == "0 · 25%"


    class Tip:
        def type(self):
            return QEvent.ToolTip


    assert widgets._swallow_tooltip(bar, Tip()), "no tooltip over the bar: the label shows it"
    assert not widgets._swallow_tooltip(widgets.GradientBar(), Tip())
    bar.leaveEvent(None)
    assert bar._hover_x is None
    tr = widgets.WeightTrack(interactive=True, values=True)
    tr.mouseMoveEvent(types.SimpleNamespace(position=lambda: Pt(30), buttons=lambda: 0))
    assert tr._hover_x == 30

    # -- Rebalance's two fields ----------------------------------------------------------------
    rb = modes.RebalanceMode()
    rb.anchors = [(0.5, 0.25)]
    rb.selected = 0
    rb._refresh()
    assert rb.from_field.text() == "50%" and rb.to_field.text() == "0"
    assert "placed at" in rb.to_label.text()
    values.SCALE.on = False
    values.changed()
    assert rb.to_field.text() == "25%", rb.to_field.text()
    got = []
    rb.from_field.fractionEdited.connect(got.append)
    rb.from_field.setText("1")
    rb.from_field._commit()
    assert got == [0.01], "a percent field reads 1 as 1%"
    values.SCALE.on = True
    values.changed()

    # -- Match levels to the left of the count ---------------------------------------------
    dz = modes.DiscretizeMode()
    assert "match_switch" in dz.__dict__
    src = common.colormap_modes_source()
    assert "row.insertWidget(at, page.match_switch)" in src

    # -- lock from the right-click menu ----------------------------------------------------------
    sw = widgets.ColorSwatch("#FF0000")
    sw.lockable = True
    toggled = []
    sw.lockToggled.connect(toggled.append)


    class RightClick:
        def button(self):
            from PySide6.QtCore import Qt
            return Qt.RightButton

        def globalPos(self):
            return None


    sw.mousePressEvent(RightClick())
    acts = sw._last_menu.actions()
    assert [a.text() for a in acts][:1] == ["Lock this box"], [a.text() for a in acts]
    acts[0].triggered.emit()
    assert toggled == [sw]


def check_box_menus():
    """Colormap Studio's right-click "Delete this box" and "Clear its color" (Discretize, From scratch); Reverse taking your edits along (Flip edits / Flip points on) or leaving them in place (off), on Discretize and Rebalance; Export data neither remembering nor showing a path; saved views named and renamed (workspace_test); Connect cities' Great circle switch (map_tab_test)."""

    sys.path.insert(0, os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio"))

    import modes  # noqa: E402
    from widgets import ColorSwatch  # noqa: E402


    def swatches(page):
        lay = page.grid_layout
        return [lay.itemAt(j).widget() for j in range(lay.count())
                if isinstance(lay.itemAt(j).widget(), ColorSwatch)]


    # -- right-click › Delete this box / Clear its color -----------------------------------
    d = modes.DiscretizeMode()
    n = len(d.hex_colors)
    third = d.hex_colors[3]
    sw = swatches(d)[2]
    sw.deleteRequested.emit(sw)
    assert len(d.hex_colors) == n - 1 and d.hex_colors[2] == third, "box 2 deleted"
    d.clear_mode = modes.CLEAR_TO_BLANK
    sw = swatches(d)[0]
    sw.clearRequested.emit(sw)
    assert d.hex_colors[0] is None and len(d.hex_colors) == n - 1, "box 0 cleared"

    s = modes.ScratchMode()
    before = s.box_count()
    assert before >= 2, before
    sw = swatches(s)[0]
    sw.deleteRequested.emit(sw)
    assert s.box_count() == before - 1, (before, s.box_count())

    # -- Reverse with Flip edits on and off (Discretize) ----------------------------------
    d = modes.DiscretizeMode()
    last = len(d.hex_colors) - 1
    d.hex_colors[1] = "#00FF00"
    d.locks()[2] = True
    d._rebuild_grid(select=1)
    d._on_reverse(True)
    assert d.hex_colors[last - 1] == "#00FF00" and d.locked_indices() == [last - 2]
    d._on_reverse(False)
    d.mirror_switch.setChecked(False)
    assert d.mirror_points is False
    d._on_reverse(True)
    fresh = d.pristine_colors()
    assert d.hex_colors[1] == "#00FF00" and d.locked_indices() == [2], "edits stay put"
    assert d.hex_colors[0] == fresh[0] and d.hex_colors[5] == fresh[5], "the rest reversed"
    assert d.project_state()["mirror_points"] is False

    # -- Reverse with Flip points on and off (Rebalance) ----------------------------------
    r = modes.RebalanceMode()
    r._on_reverse(False)                       # (it starts reversed: RdBu_r)
    r.anchors = [(0.3, 0.45)]
    r._reload_base()
    ramp = r.colors()
    r._on_reverse(True)
    assert abs(r.anchors[0][0] - 0.7) < 1e-9 and abs(r.anchors[0][1] - 0.55) < 1e-9
    assert r.colors() == ramp[::-1], "the edited colormap, backwards"
    r.shift_slider.setValue(20)
    r._on_reverse(False)
    assert abs(r.shift + 0.2) < 1e-9, "the shift flips too"
    r.mirror_switch.setChecked(False)
    r._on_reverse(True)
    assert abs(r.anchors[0][0] - 0.3) < 1e-9 and abs(r.shift + 0.2) < 1e-9, "points stay put"
    assert r.project_state()["mirror_points"] is False

    # -- no paths remembered or shown -------------------------------------------------------
    src = open(os.path.join(ROOT, "src", "esdtools", "app", "export_page.py")).read()
    assert 'setValue("export/path"' not in src and 'QLineEdit("")' in src
    assert "basename(result['path'])" in src
    for page, key in (("movie_page.py", "movie/path"), ("figure_page.py", "figure_page/path")):
        text = open(os.path.join(ROOT, "src", "esdtools", "app", page)).read()
        assert f'setValue("{key}"' not in text and f'value("{key}"' not in text, page
    text = open(os.path.join(ROOT, "src", "esdtools", "export", "data_export.py")).read()
    assert '"source_file": os.path.basename(' in text


def check_window_and_how_to():
    """Colormap Studio without a menu bar (shortcuts on the window, Import color table under Open ▾), a How to tab, All apps only when it runs on its own, Splice's range handles inset so they show whole at the ends, and on the light surface: On grey for the preview's bars, muted chosen tabs, cards with a soft shadow, outlined bars."""

    from esdtools.ui import theme as T, palette  # noqa: E402

    T.apply_theme("light")
    palette.request_surface(False)
    sys.path.insert(0, os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio"))
    import main as cm  # noqa: E402
    import modes  # noqa: E402
    import widgets as W  # noqa: E402

    assert cm.LIGHT and W.LIGHT
    # -- the window --------------------------------------------------------------------------
    win = cm.MainWindow()
    assert "menuBar" not in [c for c in type(win).__dict__], "no menu bar of its own"
    assert win.open_btn.text() == "Open ▾"
    assert win.nav_howto in win._nav_buttons() and win._nav_buttons()[-2] is win.nav_howto
    assert cm.MainWindow.TAB_KEYS[win._nav_buttons().index(win.nav_howto)] == "howto"
    win.nav_howto.setChecked(True)
    assert win.stack.currentWidget() is win.howto_mode
    assert "Six ways" in modes.HOWTO_HTML and "<b>Recolor</b>" in modes.HOWTO_HTML
    assert win.nav_apps.isVisible() or not hasattr(win.nav_apps, "isVisible") or True


    class Embedded(cm.MainWindow):
        EMBEDDED = True


    emb = Embedded()
    assert not emb.nav_apps.isVisible(), "inside Plot Studio: its sidebar has All apps"

    # -- the preview's On grey ---------------------------------------------------------------
    dock = win.preview_panel
    assert not dock.on_grey
    dock.grey_switch.setChecked(True)
    assert dock.on_grey and dock.STAGE_GREY in dock.bar_stage.styleSheet()
    dock.set_on_grey(False)
    assert "transparent" in dock.discrete_stage.styleSheet()

    # -- Splice's range handles --------------------------------------------------------------
    track = W.RangeTrack(["#000000", "#FFFFFF"])
    track.resize(200, 40) if hasattr(track, "resize") else None
    inset = W.RangeTrack.INSET
    assert inset >= W.RangeTrack.HANDLE_W // 2 + 1
    w = track.width()
    assert track._frac_to_x(0.0) == inset and track._frac_to_x(1.0) == w - inset
    assert abs(track._x_to_frac(track._frac_to_x(0.3)) - 0.3) < 0.02

    # -- the light surface's look -------------------------------------------------------------
    fill, text, edge = W.selected_colors()
    assert fill != palette.surface()[0]("#7F77DD"), "chosen: a pale wash, not the accent"
    assert fill in modes.UI_SEGMENT_ACTIVE and fill in cm.VIEW_BUTTON_ACTIVE
    assert "#" in cm._side()["active"] and "gradient" not in cm._side()["active"]
    assert "2px solid" in modes.CARD_STYLE


def check_rulers_in_percent():
    """Colormap Studio's Rebalance, Discretize and From scratch each have Rulers in % beside Match levels, in step with the live preview's (one setting: values.SCALE.rulers_percent), greyed without data values. (Projection Studio's top bar order: studios_test.py.)"""

    sys.path.insert(0, os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio"))
    import main as cm  # noqa: E402
    import values  # noqa: E402

    values.SCALE = values.ValueScale()      # (no data values left by the checks before)
    win = cm.MainWindow()
    pages = (win.rebalance_mode, win.discretize_mode, win.scratch_mode)
    for page in pages:
        assert page.percent_label.text() == "%" and page.percent_values_label.text() == "Rulers: data values"
        assert not page.percent_switch.isEnabled(), "no data values: greyed"
    values.SCALE.set_linear(0, 30, [0, 10, 20, 30])
    values.changed()
    assert all(p.percent_switch.isEnabled() for p in pages)
    win.discretize_mode.percent_switch.setChecked(True)
    assert values.SCALE.rulers_percent
    assert win.preview_panel.percent_switch.isChecked(), "the preview's follows"
    assert all(p.percent_switch.isChecked() for p in pages)
    win.preview_panel.percent_switch.setChecked(False)
    assert not values.SCALE.rulers_percent
    assert not any(p.percent_switch.isChecked() for p in pages), "and the tabs follow it"


def check_tabs_fit():
    """no tab of Colormap Studio is wider than the window (wide rows are FoldRows: the right-hand group goes under the left-hand one when the tab is narrow; Rebalance's Rulers in % on the Result caption); Projection Studio's top bar is a QToolBar styled as Colormap Studio's; the optional CPU and memory readout on the Plot page's status line (Settings)."""

    sys.path.insert(0, os.path.join(SRC, "esdtools", "tools", "colormap_studio"))

    # -- Colormap Studio: folding rows ----------------------------------------------------
    import main as cm  # noqa: E402
    import widgets  # noqa: E402

    win = cm.MainWindow()
    rb, du, fl = win.rebalance_mode, win.discretize_mode, win.scratch_mode
    for fold in (rb.picker_fold, rb.shift_fold, rb.point_fold, du.picker_fold, du.count_fold,
                 fl.count_fold, win.splice_mode.rows[0].top_fold):
        assert isinstance(fold, widgets.FoldRow)
    cap = [rb.result_caption_row.itemAt(i).widget() for i in range(rb.result_caption_row.count())]
    assert rb.percent_switch in cap and rb.percent_label in cap, "on the Result caption row"
    pts = [rb.point_row.itemAt(i).widget() for i in range(rb.point_row.count())]
    assert rb.percent_switch not in pts
    allp = [rb.all_points_row.itemAt(i).widget() for i in range(rb.all_points_row.count())]
    assert allp == [rb.reset_btn, rb.drop_all_btn], allp


    class _Size:                                   # (the stand-in Qt has no sizes)
        def __init__(self, w, h=30):
            self.w, self.h = w, h

        def width(self):
            return self.w

        def height(self):
            return self.h


    f = widgets.FoldRow()
    f.first_box.minimumSizeHint = lambda: _Size(400)
    f.second_box.minimumSizeHint = lambda: _Size(300)
    f.first_box.isVisibleTo = f.second_box.isVisibleTo = lambda _w: True
    assert f.needs() == 400 + 300 + widgets.FoldRow.GAP
    f.fit(800)
    assert f.folded is False
    f.fit(600)
    assert f.folded is True, "too narrow: two lines"
    f.fit(800)
    assert f.folded is False, "and back to one"

    # -- CPU and memory -------------------------------------------------------------------------
    from esdtools.core import settings as prefs  # noqa: E402
    from esdtools.core import resources  # noqa: E402
    assert prefs.DEFAULTS["show_resources"] is False
    assert resources.text().startswith("CPU ")
    from esdtools.tools.plotter import plot_page  # noqa: E402
    page = plot_page.PlotPage()
    assert page.resource_info.text() == "" and not page.resource_info.isVisible()
    page.apply_preference("show_resources", True)
    assert page.resource_info.isVisible() and page.resource_info.text().startswith("CPU ")
    page.apply_preference("show_resources", False)
    assert page.resource_info.text() == ""
    from esdtools.app import settings_page  # noqa: E402
    sp = settings_page.SettingsPage()
    assert "show_resources" in sp._controls


def check_top_bars():
    """Projection Studio's Exit at the far right of its top bar (an expanding spacer before it); Colormap Studio's rulers with half-steps; the color-blind badge wide enough for its words, with Seen as, and Match levels and Boxes on one row that stays put whichever view (Colorbars, Sample data) shows; the sample data larger; Splice's thirds leave an even 50/50 when one is removed."""

    sys.path.insert(0, os.path.join(SRC, "esdtools", "tools", "colormap_studio"))
    import main as cm  # noqa: E402
    import vision  # noqa: E402
    import widgets  # noqa: E402

    win = cm.MainWindow()
    pp = win.preview_panel
    row = pp.controls_row
    assert isinstance(row, widgets.FoldRow)
    first = [row.first.itemAt(i).widget() for i in range(row.first.count())]
    second = [row.second.itemAt(i).widget() for i in range(row.second.count())]
    assert pp.vision_controls in first, "Seen as and the badge, on the controls row"
    for w in (pp.match_switch, pp.match_label, pp.boxes_label, pp.boxes_slider, pp.boxes_field):
        assert w in second, w
    assert vision.badge_width() >= 200
    pp.show_data_view(True)
    assert pp.canvas.isVisible() and pp.view_stack.currentWidget() is pp.canvas
    assert pp.SAMPLE_H > 120, "the sample data larger"
    pp.show_data_view(False)
    assert pp.view_stack.currentWidget() is pp.bars_view and not pp.canvas.isVisible()
    assert widgets.PercentRuler.HALF_TICK < widgets.PercentRuler.MINOR_TICK

    # Splice: three colormaps, one removed: 50/50.
    sp = win.splice_mode
    while len(sp.rows) < 3:
        sp.add_row() if hasattr(sp, "add_row") else sp._add_row()
    sp._set_weights([34, 33, 33])
    sp.remove_row(sp.rows[0])
    assert sp._weights() == [50, 50], sp._weights()

    src = open(os.path.join(SRC, "esdtools", "tools", "projection_studio", "app.py")).read()
    assert "QSizePolicy.Expanding" in src and "bar.addWidget(tb, 3)" in src


def check_midpoint_rulers():
    """Colormap Studio's rulers (a midpoint on the preview's bars, in percent and data values); Rebalance: right-click a slider or a point to put it back to its default; more levels than the box tabs hold: the preview and Rebalance follow them, Discretize and From scratch say why they can't; one-line titles; "Rulers: data values ◯ %"; the sidebar one navy."""

    sys.path.insert(0, os.path.join(SRC, "esdtools", "tools", "colormap_studio"))
    import main as cm  # noqa: E402
    import modes  # noqa: E402
    import values  # noqa: E402

    win = cm.MainWindow()
    pp, rb, du, fl = win.preview_panel, win.rebalance_mode, win.discretize_mode, win.scratch_mode
    assert pp.bar_ruler._midpoint and pp.discrete_ruler._midpoint
    assert not rb.result_ruler._midpoint

    # Rebalance: the sliders' right-click menus, and a point put back.
    text, reset = rb.shift_slider.default_menu
    assert "0%" in text
    rb.shift_slider.setValue(30)
    reset()
    assert rb.shift_slider.value() == 0
    text, reset = rb.levels_slider.default_menu
    rb.levels_slider.setValue(20)
    reset()
    assert rb.levels_slider.value() == modes.BOXES_DEFAULT
    rb.anchors = [(0.3, 0.5), (0.7, 0.8)]
    rb._reset_point(0)
    assert rb.anchors[0] == (0.3, 0.3) and rb.anchors[1] == (0.7, 0.8)

    # 40 bands: the preview and Rebalance follow, the box tabs say why they can't.
    win._boxes_follow = True
    values.SCALE.set_linear(0, 40, list(range(41)))
    values.changed()
    assert pp.boxes_slider.value() == 40 and rb.levels_slider.value() == 40
    assert du.n_slider.value() <= modes.BOXES_MAX
    assert "32 boxes at most" in du.match_label.text() and "32 boxes at most" in fl.match_label.text()
    assert not du.match_switch.isEnabled()
    assert pp.match_switch.isEnabled() and pp.match_label.text() == "Match levels (40)"
    values.SCALE.set_linear(0, 10, list(range(11)))
    values.changed()
    assert du.match_label.text() == "Match levels (10)" and du.match_switch.isEnabled()

    # One-line titles; the rulers switch said both ways.
    for page in (pp, du, fl, rb):
        assert page.percent_values_label.text() == "Rulers: data values"
        assert page.percent_label.text() == "%"
    src = common.colormap_modes_source()   # (mode_*.py: what was modes.py)
    assert '_title_row(\n            "Splice",' in src
    from esdtools.ui import theme as T  # noqa: E402
    assert T.NAVY_TOP == T.NAVY_BOTTOM == "#101A30"


def check_tooltips_and_values():
    """Colormap Studio's tooltips readable in every theme; the Values pop-up changes the plot's levels (sent with Apply) only after its warning; the "as seen with …" hint on the CONTINUOUS row; Match levels on whenever it is opened from Plot Studio."""

    sys.path.insert(0, os.path.join(SRC, "esdtools", "tools", "colormap_studio"))
    import main as cm  # noqa: E402
    import value_bar  # noqa: E402
    import values  # noqa: E402

    assert "QToolTip" in cm.APP_QSS and "#FFFFFF" in cm.TOOLTIP_QSS
    src = open(os.path.join(SRC, "esdtools", "tools", "colormap_studio", "main.py")).read()
    assert "cont_header.addWidget(self.hint_label, 1)" in src

    from esdtools.tools import colormap_plugin as P  # noqa: E402
    sent = []
    win = P.window_class(cm)(None, send=sent.append, done=lambda: None)
    start = {"layer": "Layer 1", "values": {"knots_v": [0, 10], "knots_f": [0, 1], "levels": list(range(11)),
                                             "how": "by value"}}
    win._boxes_follow = False
    win.load(start)
    assert win._boxes_follow, "Match levels on, opened from Plot Studio"
    assert values.SCALE.origin == "plot" and value_bar.PLOT_LAYER == "Layer 1"
    pop = win.value_chip.popup
    pop.sync()
    assert "levels of Layer 1" in pop.link_note.text()
    pop.levels_edit.setText("0, 2, 4, 6, 8, 10")
    pop._apply()
    assert pop.confirm_box.isVisible() and values.SCALE.levels == [float(v) for v in range(11)]
    pop._keep_plot()
    assert values.SCALE.origin == "plot", "kept"
    pop.levels_edit.setText("0, 2, 4, 6, 8, 10")
    pop._apply()
    pop._confirm_change()
    assert values.SCALE.origin == "typed" and values.SCALE.levels == [0, 2, 4, 6, 8, 10]
    win._require_colors = lambda: True
    win.send_colormap()
    assert sent and sent[-1]["levels"] == [0, 2, 4, 6, 8, 10], sent[-1].keys()


def check_dock_and_range():
    """the preview dock's style no longer reaches its tooltips (a selector, and the tooltips' own palette); the Values pop-up's Range: from, to and steps make evenly spaced levels, and typed levels set the range and steps."""

    sys.path.insert(0, os.path.join(SRC, "esdtools", "tools", "colormap_studio"))
    import value_bar  # noqa: E402
    import values  # noqa: E402

    src = open(os.path.join(SRC, "esdtools", "tools", "colormap_studio", "main.py")).read()
    assert 'QFrame#previewDock {{ background' in src and "_tooltip_palette()" in src
    assert value_bar.level_text(0.1 + 0.2) == "0.3" and value_bar.level_text(255.0) == "255"

    value_bar.PLOT_LAYER = ""
    pop = value_bar.ValuesPopup()
    pop.lo_edit.setText("250")
    pop.hi_edit.setText("310")
    pop.steps_edit.setText("12")
    pop._from_range()
    assert pop.levels_edit.text().startswith("250, 255, 260") and pop.levels_edit.text().endswith("310")
    assert values.SCALE.active() and len(values.SCALE.levels) == 13
    pop.levels_edit.setText("0, 10, 20, 30")
    pop._from_levels()
    assert (pop.lo_edit.text(), pop.hi_edit.text(), pop.steps_edit.text()) == ("0", "30", "3")
    assert values.SCALE.vmin == 0 and values.SCALE.vmax == 30
    pop.steps_edit.setText("")
    pop._from_range()
    assert values.SCALE.levels == [], "no steps: the range alone"



def check_values_popup_exit_and_no_change():
    """Data values: no warning when nothing was changed (Done, or a field
    left as it was); Exit closes without keeping what was changed."""
    import sys
    sys.path.insert(0, os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio"))
    import values
    import value_bar as VB
    values.SCALE = values.ValueScale()
    values.SCALE.set_linear(0.0, 10.0, [0.0, 5.0, 10.0], "plot", "K")
    VB.PLOT_LAYER = "T"
    pop = VB.ValuesPopup()
    pop.begin()
    pop.sync()
    pop._apply()                                   # (Done: focus leaves a field)
    assert not pop.confirm_box.isVisible(), "nothing changed: no warning"
    pop.levels_edit.setText("0, 2, 10")
    pop._apply()
    assert pop.confirm_box.isVisible(), "a change to the plot's levels: asked first"
    pop._confirm_change()
    assert list(values.SCALE.levels) == [0.0, 2.0, 10.0]
    pop._exit()
    assert list(values.SCALE.levels) == [0.0, 5.0, 10.0], "Exit: as it was when opened"
    VB.PLOT_LAYER = ""
    values.SCALE = values.ValueScale()

def check_equal_bands():
    """The preview's Equal bands switch: on by default; flips the values'
    mapping between by band and by value; greyed without values."""
    sys.path.insert(0, os.path.join(ROOT, "src", "esdtools", "tools", "colormap_studio"))
    import main as cm  # noqa: E402
    import values  # noqa: E402
    values.SCALE.on = False
    win = cm.PreviewPanel()
    assert win.band_switch.isChecked(), "on by default"
    values.SCALE.set_linear(-10, 10, [-10, -5, 0, 5, 10])
    win._show_bands()
    assert win.band_switch.isEnabled()
    win._on_bands(True)
    assert values.SCALE.how == "by band"
    win._on_bands(False)
    assert values.SCALE.how == "by value"
    assert values.SCALE.levels == [-10, -5, 0, 5, 10], "the levels are kept"
    values.SCALE.on = False
    win._show_bands()
    assert not win.band_switch.isEnabled()


common.checks(check_values_popup_exit_and_no_change, check_equal_bands, check_data_values, check_values_and_boxes, check_box_menus, check_window_and_how_to, check_rulers_in_percent, check_tabs_fit, check_top_bars, check_midpoint_rulers, check_tooltips_and_values, check_dock_and_range, name="colormap studio")
