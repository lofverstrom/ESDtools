"""A layer's tab (Plot page): the Colorbar card (Show, text sizes, greyed
buttons), Levels & range (every N from level k, emptied manual levels,
Outside's choices), Seen as, the vector cards (one scale for the arrow
sliders, the reference arrow's Reset); color buttons (the hex, transparent,
long dashes; every grid offers transparent); one size for buttons' words;
a control at a card heading's right."""
import inspect
import types

import common
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F
from common import src

from esdtools.core import data_model as dm
from esdtools.render import defaults as D
from esdtools.tools.plotter import layer_panel as lp
from esdtools.ui import controls as UC
from esdtools.ui import studio_theme as T


def check_card_heading():
    card = UC.Card("Colorbar")
    chip = UC.ToggleChip("Show", True)
    card.add_head_widget(chip)
    # (the fold arrow before the heading, its summary after it, then the chip)
    assert card.head_tools.layout().indexOf(chip) >= 0, "at the heading's right"
    assert card.heading.text() == "COLORBAR" and card.title() == "COLORBAR"


def check_colorbar():
    from esdtools.render import colorbars as CB
    assert CB.cbar_font_sizes({}) == (12.0, 10.0)
    assert CB.cbar_font_sizes({"cbar_scale": 0.5}) == (6.0, 5.0)
    assert CB.cbar_font_sizes({"cbar_label_size": 9}) == (9.0, 10.0)
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    p = lp.LayerPanel(layer, "T", data=None)
    assert p.cbar_show_chip.isChecked()
    p.cbar_show_chip.clicked[bool].emit(False)
    assert p.s["colorbar"] is False and not p.cbar_show_chip.isChecked()
    assert not (p.cbar_reset_btn.isEnabled() or p.every_level_btn.isEnabled()
                or p.ticks_text_btn.isEnabled()), "greyed with the colorbar off"
    p.vert_chip.clicked[bool].emit(True)
    assert p.s["colorbar"] and p.cbar_show_chip.isChecked(), "Vertical: Show on too"
    p.vert_chip.clicked[bool].emit(True)                     # (again: hidden)
    p.cbar_show_chip.clicked[bool].emit(True)
    assert p.s["colorbar"] and p.s["cbar_orientation"] == "horizontal", "Show: Horizontal"
    # Ticks: a slice of the levels, as Python slices a list (from 0).
    import numpy as np  # noqa: E402
    from esdtools.render import levels as LV  # noqa: E402
    lv = np.arange(0.0, 50.0)
    assert list(LV.typed_ticks({"cbar_ticks": "levels[1::10]"}, lv)) == [1, 11, 21, 31, 41]
    assert list(LV.typed_ticks({"cbar_ticks": "levels[::5]"}, lv))[:3] == [0, 5, 10]
    inner = list(LV.typed_ticks({"cbar_ticks": "levels[2:-2]"}, lv))
    assert inner[0] == 2 and inner[-1] == 47
    assert LV.levels_slice("levels[::0]") is None and LV.levels_slice("x[::2]") is None
    p.ticks_edit.setText("levels[1::10]")
    p._commit_ticks()
    assert p.s["cbar_ticks"] == "levels[1::10]" and not p.ticks_note.isVisible()
    p.ticks_edit.setText("levels[1::x]")
    p._commit_ticks()
    assert p.ticks_note.isVisible() and "levels[start:stop:step]" in p.ticks_note.text()
    import inspect  # noqa: E402
    from esdtools.tools.plotter import layer_colorbar as LC  # noqa: E402
    src = inspect.getsource(LC)
    i, j, k = (src.index("row.addWidget(self.cbar_tick_size)"),
               src.index("row.addWidget(self.every_level_btn)"),
               src.index("row.addWidget(self.ticks_text_btn)"))
    assert i < j < k and "addStretch" not in src[i:j], "Every level beside the size"


def check_levels():
    from esdtools.render import levels as LV
    from esdtools.tools.plotter.layer_common import EXTENDS
    from esdtools.tools.plotter.layer_levels import LevelsPart, _nth
    assert LevelsPart.picked_levels(range(10), 2, 1) == [0, 2, 4, 6, 8]
    assert LevelsPart.picked_levels(range(10), 3, 2) == [1, 4, 7]
    assert (_nth(2), _nth(3), _nth(4), _nth(11), _nth(22)) == ("nd", "rd", "th", "th", "nd")
    # Manual levels emptied: no lines (no stray automatic ones).
    d = types.SimpleNamespace(settings={"range": "manual", "levels_text": ""},
                              whole=types.SimpleNamespace(z=np.linspace(-0.35, 0.35, 50)))
    assert len(LV.contour_levels(d)) == 0
    d.settings["levels_text"] = "0, 0.1"
    assert list(LV.contour_levels(d)) == [0.0, 0.1]
    # Outside: Both, Over, Under, None (no Automatic: an old one is Both).
    assert EXTENDS == (("Both", "both"), ("Over", "max"), ("Under", "min"), ("None", "neither"))
    assert D.settings_for("filled", {"extend": "auto"})["extend"] == "both"


def check_seen_as():
    p = lp.LayerPanel(dm.LayerSpec(name="T", variable="t", plot_type="filled"), "T", data=None)
    assert p.normal_view.text() == "Normal vision"


def check_field_cards_resets_and_order():
    """A filled layer's tab: Reset at the top right of Hatching and of
    Colorbar (Show at its left), each its own settings only; ⚙ Legend at
    the Legend card's bottom right; Edge of the data between Legend and
    Drawing order."""
    layer = dm.LayerSpec(name="F", variable="t", plot_type="filled")
    p = lp.LayerPanel(layer, "F", data=None)
    p._set("cbar_width", 55.0)
    p._set("hatch_rule", "below")
    p._set("cmap", "magma")
    assert p.hatch_reset.text().endswith("Reset") and p.cbar_reset.text().endswith("Reset")
    assert p._reset_keys(("cbar_width",), "Colorbar", ask=False)
    keys_h = [k for k in layer.settings if k.startswith("hatch")]
    assert "cbar_width" not in layer.settings and keys_h and layer.settings["cmap"] == "magma"
    text = src("tools", "plotter", "layer_panel.py")
    built = text[text.index("self._build_legend_label()\n        if on_map"):]
    assert built.index("_build_cyclic") < built.index("_build_order"), "Legend, Edge, Order"
    legend = text[text.index("def _build_legend_label"):text.index("def show_legend_state")]
    assert legend.index("bottom.addWidget(self.legend_settings_btn)") > legend.index(
        "card.body.addWidget(self.legend_edit)")
    cbar = src("tools", "plotter", "layer_colorbar.py")
    assert cbar.index("add_head_widget(self.cbar_show_chip)") < cbar.index('_card_reset(card, keys, "Colorbar")')


def check_vectors():
    from esdtools.tools.plotter import layer_vectors as LVec
    assert LVec.ARROW_RANGE == (0.5, 10.0)
    assert src("tools", "plotter", "layer_vectors.py").count("lo, hi, 1") == 3, "one scale"
    layer = dm.LayerSpec(name="W", variable="u", plot_type="vector")
    p = lp.LayerPanel(layer, "W", data=None)
    # Each card's Reset (top right) puts its own settings back, nothing else.
    for btn in (p.colors_reset, p.arrows_reset, p.key_reset):
        assert btn.text().endswith("Reset")
    p._set("key_color", "#FF0000")
    p._set("key_box_pad", 9.0)
    p._set("color", "#00FF00")
    assert p._reset_keys(LVec.KEY_KEYS, "Reference arrow", ask=False)
    assert p.s.get("key_color") is None, "Reset: the arrows' own color"
    assert "key_box_pad" not in layer.settings and layer.settings["color"] == "#00FF00"
    p._set("arrow_width", 7.0)
    assert p._reset_keys(LVec.ARROW_KEYS, "Arrows", ask=False)
    assert "arrow_width" not in layer.settings
    assert p._reset_keys(LVec.COLOR_KEYS, "Colors", ask=False)
    assert "color" not in layer.settings
    # Names above their widgets; the short Show and Box behind.
    assert p.key_chip.text() == "Show" and p.key_box_chip.text() == "Box behind"
    assert not hasattr(p, "key_color_reset")
    text = src("tools", "plotter", "layer_vectors.py")
    for names in ('("Fill", self.color_swatch', '("Position", self.key_pos, 2)',
                  '("Arrow color", self.key_color_swatch', '("Box padding", self.key_box_pad',
                  '("Line width", self.key_box_width'):
        assert names in text, names


def check_color_buttons():
    from esdtools.ui import color_picker as CP, studio as SU
    sw = UC.ColorSwatch(30)
    sw.set_color("#1b2638", auto=True)
    assert sw.text() == "#1B2638", "the hex alone (no Default)"
    sw.set_color("none")
    assert sw.text() == "Transparent"
    assert "2px dashed" in sw.styleSheet() and "1px dashed" not in sw.styleSheet()
    assert inspect.signature(SU.pick_color).parameters["allow_none"].default is True
    assert inspect.signature(CP.ColorPickerDialog.get_color).parameters["allow_none"].default
    from esdtools.tools.colormap_studio import cmap_utils as cu
    boxes = cu.band_colors(["#0000FF", "#FFFFFF", "#FF0000"], 4)   # (each band's middle)
    assert len(boxes) == 4 and "#FFFFFF" not in (boxes[0], boxes[-1])


def check_button_words():
    assert T.BUTTON_FS == T.UI_FS
    chip = UC.ToggleChip("Horizontal", True)
    assert f"font-size: {T.BUTTON_FS}px" in chip.styleSheet()
    text = src("ui", "controls.py")
    assert "if btn.minimumWidth() < need:" in text, "wider buttons, not smaller words"
    assert text.count("self.setAutoDefault(False)") >= 2, "Enter never clicks a swatch or chip"


def check_contour_labels_and_text_windows():
    from esdtools.core import map_bridge as mb; mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm
    from esdtools.render import map_render as mr
    from esdtools.tools.plotter import layer_panel as lp
    from esdtools.tools.plotter import plot_page
    # contour labels UI
    layer = dm.LayerSpec(name="C", variable="t", plot_type="contour")
    p = lp.LayerPanel(layer, "label", data=None); p.current_levels = lambda *a, **k: None
    p.labels_chip.click(); print("labels:", layer.settings.get("labels"))
    p.label_style_chips[0].clicked[bool].emit(True); print("weight:", layer.settings.get("label_weight"))
    p.label_decimals.setCurrentIndex(3); p._on_label_decimals(3); print("decimals:", layer.settings.get("label_decimals"))
    p.label_every.setText("2"); p.label_every._commit(); print("every:", layer.settings.get("label_every"))
    p.label_inline.click(); print("inline:", layer.settings.get("label_inline"))
    print("opts:", mr.contour_label_options(mr.settings_for("contour", layer.settings)))
    # titles / axes advanced
    page = plot_page.PlotPage(); mp = page.map_panel
    mp._open_title_dialog(); d = mp._title_dialog
    d._w["center"]["size"].setText("18"); d._w["center"]["size"]._commit()
    d._w["center"]["dy"].setText("6"); d._w["center"]["dy"]._commit()
    d._w["center"]["bold"].click()
    print("titles:", {k: v for k, v in mp.titles().items() if k.startswith("center")}, "note:", mp.title_note.text())
    mp._open_axes_dialog(); a = mp._axes_dialog
    a._w["ylabel"]["rotation"]._buttons[1][0].click(); a._w["xlabel"]["dx"].setText("-10"); a._w["xlabel"]["dx"]._commit()
    print("axes:", mp.axis_labels()["ylabel_rotation"], mp.axis_labels()["xlabel_dx"], "note:", mp.axes_note.text())
    opts = page.figure_options(); print("opts carry:", opts["titles"]["center_size"], opts["axes"]["ylabel_rotation"])
    o = mr.options_for(opts); print("text_part:", mr.text_part(o["titles"], "center", "#000"))
    a._reset_current(); print("after reset tab0:", mp.axis_labels()["xlabel_dx"])


def check_copy_levels_statistics_opacity_hatching():
    """Copy its levels (by the button, linked), Statistics & histogram (card and toolbar), opacity on the Colormap / Lines card, Hatching only (p-values, Load Data and Pre-process), the numbers window's look, red reset buttons (headless)."""

    import test_slicing as TS  # noqa: E402
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import stats  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402
    from esdtools.ui import data_summary as ds  # noqa: E402

    lat = np.linspace(-80, 80, 17)
    lon = np.linspace(0, 350, 36)
    z = 290 + 25 * np.cos(np.radians(lat))[:, None] + 0 * lon[None, :]


    def layer(i, kind, name, variable="tas"):
        spec = dm.LayerSpec(name=name, variable=variable, plot_type=kind)
        d = mr.LayerData(index=i, kind=kind, name=name, lon=lon, lat=lat,
                         z=np.ma.masked_array(z.copy()), units="K", label=name, when="",
                         settings=mr.settings_for(kind, spec.settings))
        return spec, d


    # -- (3) Copy its levels: the button works, stays lit while linked, follows ----------
    page = plot_page.PlotPage()
    s1, d1 = layer(0, "filled", "Fill")
    s2, d2 = layer(1, "contour", "Lines")
    page._show_layers([s1, s2], None, [d1, d2], [])
    fill, lines = page._panels
    assert lines.copy_levels_combo.currentText() == "Fill"
    lines.copy_levels_btn.click()                    # (Qt hands the slot `checked`)
    assert lines.copy_levels_btn.isChecked(), "lit: linked"
    assert s2.settings["range"] == "manual" and s2.settings["levels_link"] == s1.uid
    want = [float(v) for v in fill.current_levels()[0]]
    assert np.allclose([float(v) for v in lines.current_levels()[0]], want)
    # The source's levels change: the linked layer follows (through the Plot page).
    fill._set_many(range="manual", levels_text="270, 280, 290, 300, 310, 320")
    assert np.allclose([float(v) for v in lines.current_levels()[0]],
                       [270, 280, 290, 300, 310, 320]), lines.current_levels()
    assert lines.copy_levels_btn.isChecked() and "Following Fill" in lines.copy_levels_note.text()
    fill._set("n_levels", 8)                         # (manual: no change) still the same
    fill._set_many(range="auto", n_levels=6)
    assert np.allclose([float(v) for v in lines.current_levels()[0]],
                       [float(v) for v in fill.current_levels()[0]])
    # The other way round, with Box centers: the numbers stay linked.
    fill.copy_levels_btn.click()
    assert fill.copy_levels_btn.isChecked() and s1.settings["levels_link"] == s2.uid
    assert not lines.copy_levels_btn.isChecked() and "levels_link" not in s2.settings, \
        "not both ways round"
    fill._set("levels_as", "centers")
    assert fill.copy_levels_btn.isChecked(), "Box centers keeps the link"
    assert s1.settings["levels_text"] == s2.settings["levels_text"]
    # Editing this layer's levels lets go (the button goes dark, levels stay).
    fill._set("levels_text", "1, 2, 3")
    assert not fill.copy_levels_btn.isChecked() and "levels_link" not in s1.settings
    # A click on the lit button lets go too.
    lines.copy_levels_btn.click()                    # on again (follows Fill's 1, 2, 3)
    assert lines.copy_levels_btn.isChecked()
    # (Fill draws 1, 2, 3 as box centers: the lines go between its colors.)
    assert np.allclose([float(v) for v in lines.current_levels()[0]],
                       [float(v) for v in fill.current_levels()[0]])
    assert np.allclose([float(v) for v in fill.current_levels()[0]], [0.5, 1.5, 2.5, 3.5])
    lines.copy_levels_btn.click()
    assert not lines.copy_levels_btn.isChecked() and "levels_link" not in s2.settings
    # The link is kept with the layer: rebuilt panels pick it up.
    lines.copy_levels_btn.click()
    page._show_layers([s1, s2], None, [d1, d2], [])
    assert page._panels[1].copy_levels_btn.isChecked()
    print("copy levels ok")

    # -- (1)(4) Statistics & histogram: the card's top, the toolbar; Show levels ------------
    p = page._panels[0]
    assert p.numbers_btn.text().replace("&&", "&") == "Statistics & histogram"
    assert "Show the numbers" not in p.numbers_btn.text()
    view = page.view
    lay = view.stack.layout()
    order = [lay.itemAt(i).widget() for i in range(lay.count())]
    assert order.index(view.stats_btn) == order.index(view.zoom_in_btn) - 1, "left of +"
    assert view.stats_btn in view.tools
    page.tabs.setCurrentWidget(page._panels[1])
    dlg = page.show_statistics()
    assert dlg is page._panels[1]._numbers_dialog
    view.stats_btn.click()
    print("statistics ok")

    # -- (5) Opacity at the end of the Colormap / Lines card, no card of its own -------------
    page._show_layers([s1, s2], None, [d1, d2], [])
    for panel in page._panels:
        assert hasattr(panel, "alpha_field")
        cards = [panel.col.itemAt(i).widget() for i in range(panel.col.count())]
        heads = [w.heading.text() for w in cards if getattr(w, "heading", None) is not None]
        assert "OPACITY" not in heads, heads
        assert ("COLORMAP" if panel.kind == "filled" else "LINES") in heads, heads
    print("opacity ok")

    # -- (2) The numbers window: outlined bars, larger labels, grouped table ----------------
    dlg = p._show_numbers()
    dlg.sigma_chip.setChecked(True)
    dlg.draw()
    ax = dlg.figure.axes[0]
    assert ax.get_ylabel() == "Number of values"
    bars = ax.patches
    assert bars and all(abs(b.get_edgecolor()[3] - ds.BAR_EDGE[3]) < 1e-6 for b in bars)
    marks = [t for t in ax.texts if t.get_text() in ("mean", "area mean", "+1σ", "−1σ")]
    assert marks and all(t.get_fontsize() == ds.MARK_FS for t in marks)
    assert all(t.xyann[1] < 0 for t in marks), "a little below the top"
    assert ax.xaxis.label.get_fontsize() == ds.AXIS_FS
    names = [n for n, _v in dlg._summaries[0].rows()]
    groups = sorted({stats.row_group(n) for n in names})
    assert len(dlg.table.bands) == len(groups) == 5
    print("numbers window ok")

    # -- (6)(7) Hatching only: the card's switch, p-values, Load Data and Pre-process --------
    assert dm.looks_like_significance("p_value") and dm.looks_like_significance("t-value")
    assert dm.looks_like_significance("tas", "P-value of the trend")
    assert not dm.looks_like_significance("p") and not dm.looks_like_significance("pressure")
    pv = dm.LayerSpec(name="P", variable="pvalue", plot_type="filled")
    assert dm.auto_hatching_only(pv, "pvalue") and dm.hatching_only(pv)
    pv.plot_type = "contour"
    assert dm.auto_hatching_only(pv, "pvalue") and not dm.hatching_only(pv), "undone"
    pv.plot_type = "gridded"
    dm.auto_hatching_only(pv, "pvalue")
    dm.set_hatching_only(pv, False)                  # the user's own choice is kept
    assert not dm.auto_hatching_only(pv, "pvalue") and not dm.hatching_only(pv)

    sp, dp = layer(0, "filled", "Sig", variable="p_value")
    dm.auto_hatching_only(sp, "p_value")
    page._show_layers([sp], None, [dp], [])
    chip = page._panels[0].hide_colors_chip
    assert chip.isChecked() and chip.text() == "Hide colormap"
    chip.click()
    assert sp.settings["shading"] is True and sp.settings["shading_auto"] is False


    @TS.with_xr
    def pages():
        from esdtools.app import load_page, preprocess_page
        from esdtools.ui.widgets import PlotTypeCard
        t = np.array(["2000-01-16", "2000-02-15"], dtype="datetime64[ns]")
        dset = TS.DS({"time": TS.DA(t, ("time",), {"axis": "T"}),
                      "lat": TS.DA(np.array([0.0, 10.0]), ("lat",), {"units": "degrees_north"}),
                      "lon": TS.DA(np.array([0.0, 10.0, 20.0]), ("lon",),
                                   {"units": "degrees_east"}),
                      "tas": TS.DA(np.zeros((2, 2, 3)), ("time", "lat", "lon"), {"units": "K"}),
                      "p_value": TS.DA(np.zeros((2, 2, 3)), ("time", "lat", "lon"), {})})
        store = TS._Store(dset)
        spec = dm.LayerSpec(name="L", path="f.nc", variable="p_value", plot_type="filled")
        ed = load_page.LayerEditor(spec, store)
        # (The fake variable list picks nothing: choose it as _on_variable_changed does.)
        spec.variable = "p_value"
        ed._auto_hatch_only(store.get("f.nc").variables["p_value"])
        assert dm.hatching_only(spec), "a p-value: hatching only by itself"
        assert ed.hatch_only_row.isVisible() and ed.hatch_only_switch.isChecked()
        assert "p-value" in ed.hatch_only_note.text()
        assert ed.type_cards["filled"].hatched and ed.type_cards["gridded"].hatched
        assert not ed.type_cards["contour"].hatched
        assert ed.type_cards["filled"]._subtitle.startswith("Hatching only")
        # Another variable: back to the colors (it was set by itself).
        spec.variable = "tas"
        ed._auto_hatch_only(store.get("f.nc").variables["tas"])
        assert not dm.hatching_only(spec) and not ed.type_cards["filled"].hatched
        # Contours: no switch.
        ed._on_plot_type("contour")
        assert not ed.hatch_only_row.isVisible()
        ed._on_plot_type("filled")
        # Switched by hand on Load Data ...
        ed.hatch_only_switch.setChecked(True)
        assert dm.hatching_only(spec) and spec.settings["shading_auto"] is False
        # ... Pre-process shows it, and switching it there comes back to Load Data.
        pre = preprocess_page.PreprocessPage(store)
        pre.set_layers([spec], 0)
        assert pre.hatch_only_box.isVisible() and pre.hatch_only_switch.isChecked()
        seen = []
        pre.hatchOnlyChanged.connect(seen.append)
        pre.hatch_only_switch.setChecked(False)
        assert seen == [0] and not dm.hatching_only(spec)
        ed.refresh_hatch_only()
        assert not ed.hatch_only_switch.isChecked() and not ed.type_cards["filled"].hatched
        # (5) Load Data: room between All, 2D, 3D, ...
        assert ed.dim_filter._spaced
        assert isinstance(ed.type_cards["filled"], PlotTypeCard)


    pages()
    print("hatching only ok")

    # -- (8) Reset, clear and delete buttons are red ---------------------------------------
    op = page.overlay_panel
    for b in (op.city_clear, op.clear_btn):
        assert b.property("danger") is True, b.text()
    assert "DANGER" not in op.city_clear.styleSheet()        # the colors, not the name
    from esdtools.ui import studio_theme as ST  # noqa: E402
    assert ST.DANGER in op.city_clear.styleSheet()


def check_histogram_seen_as_picker_find():
    """The histogram's cursor readout, Seen as / Normal view widths, the color picker's steady width, Find extremes two to a row with a prominence example, Ctrl/⌘+Q (headless)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.ui import data_summary as ds  # noqa: E402

    lat = np.linspace(-80, 80, 17)
    lon = np.linspace(0, 350, 36)
    z = 290 + 25 * np.cos(np.radians(lat))[:, None] + 0 * lon[None, :]
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat,
                     z=np.ma.masked_array(z), units="K", label="T", when="",
                     settings=mr.settings_for("filled", {}))
    p = lp.LayerPanel(layer, "label", data=d)

    # -- (1) the histogram: what is under the cursor -----------------------------------------
    dlg = p._show_numbers()
    dlg.draw()
    assert dlg.hover.text() == ds.HOVER_IDLE
    counts, edges, total, area, units = dlg._hist
    assert total == z.size and units == "K" and not area
    x = float((edges[3] + edges[4]) / 2)


    class Ev:
        def __init__(self, x, y, inaxes=True):
            self.xdata, self.ydata = x, y
            self.inaxes = dlg.figure.axes[0] if inaxes else None


    dlg._on_motion(Ev(x, 5.0))
    text = dlg.hover.text()
    assert text.startswith(f"Value {x:.5g} K") and "height 5" in text, text
    assert f"{int(counts[3]):,} values" in text and "% below" in text, text
    dlg._on_motion(Ev(None, None, inaxes=False))
    assert dlg.hover.text() == ds.HOVER_IDLE
    # Area-weighted: the bar's share of the area.
    t = ds.hover_text((np.array([10.0, 30.0, 60.0]), np.array([0.0, 1, 2, 3]), 100.0, True, ""),
                      1.5, 20)
    assert "30% of the area" in t and "about 25% below" in t, t
    print("hover ok")

    # -- (2) Seen as: the list narrower, Normal view wider -------------------------------------
    from esdtools.tools.plotter import layer_colormap as lc  # noqa: E402
    assert lc.SEEN_AS_STRETCH[0] > lc.SEEN_AS_STRETCH[1] > 0
    print("seen as ok")

    # -- (3) the color picker: one width, Grayscale stays open ---------------------------------
    from esdtools.ui import colors as cl  # noqa: E402
    from esdtools.ui.color_picker import ColorPickerDialog  # noqa: E402
    _fixed = F.QWidget.setFixedWidth
    F.QWidget.setFixedWidth = lambda self, w: setattr(self, "_fixed_w", w)   # (the fake keeps none)
    try:
        dlg2 = ColorPickerDialog("#3D5A80", allow_auto=True, allow_none=True)
    finally:
        F.QWidget.setFixedWidth = _fixed
    pk = dlg2.picker
    assert pk._fixed_w == 5 * (30 + 6) + 4 * 5, getattr(pk, "_fixed_w", None)
    assert dlg2._fixed_w == ColorPickerDialog.WIDTH == 250, "as Colormap Studio's"
    assert pk.grid_label.wordWrap()
    pk.toggle(cl.GRAYSCALE_FAMILY)
    assert pk.open_family() == cl.GRAYSCALE_FAMILY
    pk.toggle(cl.GRAYSCALE_FAMILY)                    # a second click: stays open
    assert pk.open_family() == cl.GRAYSCALE_FAMILY and pk.chips()
    pk.toggle_variant(cl.GRAYSCALE_FAMILY)
    assert pk.open_family() == cl.GRAYSCALE_FAMILY and pk.variant() == "vivid"
    fam = [f for f, _b in cl.shade_families() if f != cl.GRAYSCALE_FAMILY][0]
    pk.toggle(fam)
    pk.toggle(fam)
    assert pk.variant() == "muted" and len(pk.grid_label.text()) < 60
    print("color picker ok")

    # -- (4) Find extremes: two to a row, an example of prominence -------------------------------
    from esdtools.tools.map_workspace.overlay_panel import (  # noqa: E402
        PROMINENCE_EXAMPLE, OverlaysPanel)
    op = OverlaysPanel()
    assert "1030 hPa" in PROMINENCE_EXAMPLE and op.find_prom_note.text().startswith(
        "Prominence, for example")
    op.set_field_provider(lambda: [("T", d)])
    assert "This layer spans 20.7 K: try 2.07 to 4.13 K" in op.find_prom_note.text() and "to start" in op.find_prom_note.text(), \
        op.find_prom_note.text()
    print("find extremes ok")

    # -- (5) Ctrl/⌘+Q ---------------------------------------------------------------------------
    from esdtools.ui import shell  # noqa: E402
    # Qt's real key and modifier values (the fake's are placeholders).
    Q = types.SimpleNamespace(Key_Q=0x51, Key_W=0x57, ControlModifier=0x04000000,
                              ShiftModifier=0x02000000, AltModifier=0x08000000,
                              MetaModifier=0x10000000, NoModifier=0)
    real_qt, shell.Qt = shell.Qt, Q
    try:
        assert shell.is_quit_key(Q.Key_Q, Q.ControlModifier)
        assert not shell.is_quit_key(Q.Key_Q, Q.ControlModifier | Q.ShiftModifier)
        assert not shell.is_quit_key(Q.Key_W, Q.ControlModifier)
        assert not shell.is_quit_key(Q.Key_Q, Q.NoModifier)
    finally:
        shell.Qt = real_qt
    # Installed once per app (the Studios inside Plot Studio share it).
    app = types.SimpleNamespace(installEventFilter=lambda f: installed.append(f))
    installed = []
    key = shell.install_quit_key(app)
    assert shell.install_quit_key(app) is key and len(installed) == 1


def check_one_color_outline_every_level():
    """the Colormap card's One color and Outline rows, the Colorbar card's Every level button, and Pick from screen in the color picker."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.ui import studio as studio_ui  # noqa: E402

    grid = lp.LayerPanel(dm.LayerSpec(name="Land", variable="lsm", plot_type="gridded"), "label")
    assert grid.one_row is not None and grid.outline_row is not None
    filled = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "label")
    assert filled.one_row is not None and filled.outline_row is not None, \
        "outline: filled layers too"
    # Picking colors (the picker stood in for).
    picks = iter(["#888888", "#000000", "none"])
    studio_ui.pick_color = lambda *a, **k: next(picks)
    lp.studio_ui.pick_color = studio_ui.pick_color
    grid.one_swatch.clicked.emit()
    assert grid.s.get("one_color") == "#888888"
    grid.edge_swatch.clicked.emit()
    assert grid.s.get("edge_color") == "#000000"
    grid.edge_width.valueEdited.emit(2.5)
    assert grid.s.get("edge_width") == 2.5
    grid.one_swatch.clicked.emit()
    assert not grid.s.get("one_color"), "the dashed square: the colormap again"

    # Every level: "levels" in the Ticks box; "all" is read as the same.
    part = filled
    part.every_level_btn.clicked.emit()
    assert filled.s.get("cbar_ticks") == "levels" and part.ticks_edit.text() == "levels"
    part.ticks_edit.setText("all")
    part._commit_ticks()
    assert filled.s.get("cbar_ticks") == "levels" and part.ticks_edit.text() == "levels"

    from esdtools.ui import color_picker as CP  # noqa: E402
    dlg = CP.ColorPickerDialog("#123456", "Test")
    assert dlg.screen_btn.text() == "Pick from screen"
    import esdtools.ui.screen_picker as spm  # noqa: E402
    spm.pick_screen_color = lambda parent=None: "#ABCDEF"
    dlg._screen_pick()
    assert dlg.hex_field.text() == "#ABCDEF"
    dlg._use_hex()
    assert dlg.chosen() == "#ABCDEF"
    spm.pick_screen_color = lambda parent=None: None      # Esc: nothing changes
    dlg2 = CP.ColorPickerDialog("#123456", "Test")
    dlg2._screen_pick()
    assert dlg2.hex_field.text() == "#123456"


def check_missing_data_row():
    """the Colormap card's Missing data, Outline and Width on one row with their names above (no Outside grid: Missing data covers it), and the Reverse row with the color-blind badge at its right."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.ui import studio as studio_ui  # noqa: E402


    def widgets(lay):
        return [lay.itemAt(i).widget() for i in range(lay.count())]


    def named_parts(holder):
        """(names, controls) of a row with names above (a grid)."""
        lay = holder.layout()
        if hasattr(lay, "itemAtPosition") and lay.itemAtPosition(0, 0) is not None:
            cols = sorted(c for (r, c) in lay._pos if r == 0)
            return ([lay.itemAtPosition(0, c).widget() for c in cols],
                    [lay.itemAtPosition(1, c).widget() for c in cols])
        return widgets(lay.itemAt(0).layout()), widgets(lay.itemAt(1).layout())


    for kind in ("gridded", "filled"):
        p = lp.LayerPanel(dm.LayerSpec(name="SST", variable="sst", plot_type=kind), "label")
        assert not hasattr(p, "outside_swatch") and "outside_color" not in p.s
        row = p.missing_row
        names, controls = named_parts(row)
        texts = [w.text() for w in names]
        assert texts == ["Missing data", "Outline", "Width"], texts
        assert controls == [p.missing_swatch, p.edge_swatch, p.edge_width]
        assert p.outline_row is row
        studio_ui.pick_color = lambda *a, **k: "#B0B0B0"
        p.missing_swatch.clicked.emit()
        assert p.s.get("missing_color") == "#B0B0B0"
        studio_ui.pick_color = lambda *a, **k: "none"
        p.missing_swatch.clicked.emit()
        assert not p.s.get("missing_color")

    p = lp.LayerPanel(dm.LayerSpec(name="SST", variable="sst", plot_type="gridded"), "label")
    assert p.s.get("missing_color") is None, "gridded: no missing color by default"
    # Color and Edge color as wide as Missing data (_same_width); Edge width takes
    # the rest of its row.
    if p.cells_row is not None:
        from PySide6.QtCore import QEvent  # noqa: E402

        class _Resized:
            def type(self):
                return QEvent.Resize
        p.missing_swatch.width = lambda: 151
        p.missing_swatch.__dict__["_same_width"].eventFilter(p.missing_swatch, _Resized())
        assert p.one_swatch.width() == 151 and p.cell_swatch.width() == 151
        # Edges' Width box as wide as the Outline's, right beside Edge color.
        from esdtools.tools.plotter.layer_colormap import EDGE_WIDTH_W  # noqa: E402
        assert p.cell_width.width() == p.edge_width.width() == EDGE_WIDTH_W
    chip = p.reverse_chip
    assert chip.minimumWidth() >= chip.sizeHint().width() + 30, "Reverse a bit wider"
    # The Reverse row: the chip, a stretch, then the badge at the right.
    from esdtools.tools.plotter import layer_colormap as LC  # noqa: E402
    src = open(LC.__file__, encoding="utf-8").read()
    i = src.index("line.addWidget(self.reverse_chip)")
    assert src.index("line.addStretch(1)", i) < src.index("line.addWidget(self.cvd_badge)", i)


def check_vector_scale_studio_buttons():
    """Scale and Lock across time steps on one row (vector layers); the Studio buttons inside the Map tab's Projection card; the colorbar's Label and Ticks sizes on the layer tab; one window for the colorbar's text and ticks; the Marked lines card's layout."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.tools.plotter import layer_colorbar as LC  # noqa: E402


    def widgets(lay):
        out = []
        for i in range(lay.count()):
            it = lay.itemAt(i)
            if it.widget() is not None:
                out.append(it.widget())
            elif it.layout() is not None:
                out += widgets(it.layout())
        return out


    # -- (1) vector Scale and the lock on one row ---------------------------------------------
    v = lp.LayerPanel(dm.LayerSpec(name="UV", variable="u", plot_type="vector"), "label")
    assert v.hold_chip.text() == "Lock across time steps"
    row = v.scale_field_v.parent()
    assert row is v.hold_chip.parent(), "Scale and the lock share one row"
    v.hold_chip.toggled.emit(True)
    assert v.s.get("arrow_hold") is True

    # -- (2) the Studio buttons inside the Projection card --------------------------------------
    from esdtools.tools.map_workspace.workspace import MapWorkspace  # noqa: E402
    ws = MapWorkspace()
    mp = ws.map_panel
    card = mp.proj_combo.parent()
    while card is not None and type(card).__name__ != "Card":
        card = card.parent()
    assert card is not None and card.heading.text() == "PROJECTION"
    first = card.body.itemAt(0).widget()          # the first under the heading
    assert mp.studio_btn in widgets(first.layout()), "the Studio row opens the card"

    # -- (3) Label and Ticks sizes on the layer tab ---------------------------------------------
    p = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "label")
    assert p.cbar_label_size.is_auto() and p.cbar_label_size.text() == "12.0 pt"
    assert p.cbar_tick_size.is_auto() and p.cbar_tick_size.text() == "10.0 pt"
    p.cbar_label_size.valueEdited.emit(11.0)
    p.cbar_tick_size.valueEdited.emit(9.0)
    assert (p.s.get("cbar_label_size"), p.s.get("cbar_tick_size")) == (11.0, 9.0)
    assert p.cbar_label_size.text() == "11.0 pt" and not p.cbar_label_size.is_auto()
    p._open_text_style()
    dlg = p._cbar_dialog
    assert dlg.size.text() == "11.0 pt" and dlg.ticks.text() == "9.0 pt", "in the window too"
    dlg.size.valueEdited.emit(12.0)
    assert p.cbar_label_size.text() == "12.0 pt", "the window's change shows on the tab"
    p.cbar_label_size.valueEdited.emit(0.0)
    assert p.s.get("cbar_label_size") is None and p.cbar_label_size.is_auto()

    # -- (4) one window for text and ticks ------------------------------------------------------
    p._open_tick_dialog()
    assert p._tick_dialog is p._text_dialog is p._cbar_dialog
    assert LC.TextStyleDialog is LC.TickDialog is LC.ColorbarDialog
    assert hasattr(dlg, "tick_length") and hasattr(dlg, "tick_weight")
    p._set("cbar_minor", "auto")
    dlg._reset_ticks()
    assert p.s.get("cbar_minor") == "off" and p.s.get("cbar_tick_size") == 9.0, \
        "Reset ticks leaves the text"
    dlg._reset_text()
    assert p.s.get("cbar_tick_size") is None

    # -- (5) marked lines -------------------------------------------------------------------------
    ed = mp.marked
    assert "preset" in mp.marked_presets.text_label.text().lower()   # (a label)
    assert ed.add_btn.text() == "Add line" and ed.value.width() <= 70
    ed.add("lat", 66.56)
    ed.add("lat", 0.0)
    r = ed._rows[0]
    assert r["remove"].text() == "Remove"
    from esdtools.ui import studio_theme as ST  # noqa: E402
    assert r["remove"].styleSheet().endswith(ST.DANGER_OUTLINE), "in red"
    # The color button no wider than its hex code; the Pattern box as wide as
    # its longest word needs (it was cut: "Dashe▾").
    from esdtools.ui.maps import marked_lines as ML  # noqa: E402
    assert r["swatch"].maximumWidth() <= ML.SWATCH_W
    assert ML.SWATCH_MIN_W + 6 + 70 + 6 + ML.pattern_width(r["pattern"]) <= 300, \
        "the row fits the Map tab's column at its least"
    assert r["pattern"].minimumWidth() >= ML.pattern_width(r["pattern"]) >= ML.PATTERN_W
    frame = r["chip"].parent()
    assert type(frame).__name__ == "QFrame" and "markedLine" in frame.styleSheet() and frame is not ed._rows[1]["chip"].parent(), \
        "each line in a box of its own"


def check_end_colors_and_rows():
    """the colorbar's end colors; Missing data, Outline and Width on one row and One color behind a switch; wrapped tooltips that can be switched off; the Settings page's buttons and tooltips switch; Pick from screen filling the Color box; the color grid opened; the Day & night buttons' words."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.ui import studio as studio_ui  # noqa: E402


    def widgets(lay):
        return [lay.itemAt(i).widget() for i in range(lay.count()) if lay.itemAt(i).widget()]


    def named_parts(holder):
        """(names, controls) of a row with names above (a grid)."""
        lay = holder.layout()
        if hasattr(lay, "itemAtPosition") and lay.itemAtPosition(0, 0) is not None:
            cols = sorted(c for (r, c) in lay._pos if r == 0)
            return ([lay.itemAtPosition(0, c).widget() for c in cols],
                    [lay.itemAtPosition(1, c).widget() for c in cols])
        return widgets(lay.itemAt(0).layout()), widgets(lay.itemAt(1).layout())


    # -- (1) end colors -------------------------------------------------------------------------------
    p = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "label")
    assert set(p.end_swatches) == {"under_color", "over_color"}
    studio_ui.pick_color = lambda *a, **k: "#0000FF"
    p.end_swatches["under_color"].clicked.emit()
    assert p.s.get("under_color") == "#0000FF"
    studio_ui.pick_color = lambda *a, **k: "none"         # the dashed square: automatic
    p.end_swatches["under_color"].clicked.emit()
    assert p.s.get("under_color") is None
    p._set("extend", "neither")
    assert not p.end_swatches["over_color"].isEnabled(), "no flags: nothing to color"

    # -- (2) the colormap card's rows -------------------------------------------------------------------
    for kind in ("filled", "gridded"):
        p = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type=kind), "label")
        names, controls = named_parts(p.missing_row)
        assert [w.text() for w in names] == ["Missing data", "Outline", "Width"]
        assert controls == [p.missing_swatch, p.edge_swatch, p.edge_width]
        names, controls = named_parts(p.one_row)
        assert [w.text() for w in names] == ["One color (no colormap)", "Color"]
        assert controls == [p.one_chip, p.one_swatch]
        assert p.one_chip.text().strip() == "Use one color", "short: \"no colormap\" in its name"
        assert not p.one_chip.isChecked() and not p.one_swatch.isEnabled(), "off by default"
        p.one_chip.toggled.emit(True)
        assert p.s.get("one_color") == "#888888" and p.one_swatch.isEnabled()
        studio_ui.pick_color = lambda *a, **k: "#336699"
        p.one_swatch.clicked.emit()
        assert p.s.get("one_color") == "#336699"
        p.one_chip.toggled.emit(False)
        assert p.s.get("one_color") is None and not p.one_swatch.isEnabled()
        p.one_chip.toggled.emit(True)
        assert p.s.get("one_color") == "#336699", "the last color comes back"

    # -- (3) tooltips -------------------------------------------------------------------------------------
    from esdtools.ui import tooltips as TT  # noqa: E402
    assert TT.wrapped("Short") == "Short"
    long = "A tooltip long enough to need wrapping, " * 4
    w = TT.wrapped(long)
    assert w.startswith(f"<table width='{TT.WRAP_PX}'>") and "A tooltip" in w
    assert TT.wrapped("<b>rich</b> " + "x" * 100).startswith("<b>"), "rich text: as it is"
    assert TT.wrapped("a < b & c " * 20).count("&lt;") == 20, "escaped"
    TT.set_enabled(False)
    assert not TT.enabled()
    TT.set_enabled(None)

    # -- (3), (4), (5) the Settings page --------------------------------------------------------------------
    from esdtools.app import settings_page as SP  # noqa: E402
    page = SP.SettingsPage()
    assert "tooltips" in page._controls
    sw = page._controls["tooltips"]
    from esdtools.core import settings as prefs  # noqa: E402
    store = {}
    prefs.put = lambda k, v: store.__setitem__(k, v)      # (the fakes keep no settings)
    real_get = prefs.get
    prefs.get = lambda k: store.get(k, prefs.DEFAULTS[k])
    sw.toggled.emit(False)
    assert store["tooltips"] is False and not TT.enabled()
    sw.toggled.emit(True)
    assert TT.enabled()
    prefs.get = real_get
    # The page: a description beside each setting, the descriptions short.
    src = open(SP.__file__, encoding="utf-8").read()
    import ast  # noqa: E402
    joined = []
    for n in ast.walk(ast.parse(src)):
        if isinstance(n, ast.Call) and getattr(n.func, "attr", "") in ("_row", "_seg"):
            last = n.args[-1]
            if isinstance(last, ast.Constant) and isinstance(last.value, str):
                joined.append(last.value)
    assert joined and max(len(s) for s in joined) <= 160, max(joined, key=len)
    assert 'make_dark(GhostButton("Theme Builder"), "palette")' in src
    assert 'DangerButton("Restart now")' in src
    i = src.index("line.addWidget(builder)")
    assert i < src.index("line.addWidget(restart)") < src.index("line.addWidget(self.theme_note, 1)"), \
        "the buttons first, at the left"

    # -- (6), (7) the color picker -----------------------------------------------------------------------
    from esdtools.ui import color_picker as CP  # noqa: E402
    import esdtools.ui.screen_picker as spm  # noqa: E402
    dlg = CP.ColorPickerDialog(None, "Test")
    assert dlg.picker.open_family() is not None, "a family open: no empty gap"
    seen = []
    dlg.hide = lambda: seen.append("hidden")              # hiding would end the dialog
    spm.pick_screen_color = lambda parent=None: (seen.append(parent), "#ABCDEF")[1]
    dlg._screen_pick()
    assert "hidden" not in seen and seen[0] is dlg, "the overlays are the dialog's own"
    assert dlg.hex_field.text() == "#ABCDEF" and dlg.chosen() is None, "in the Color box"
    dlg._use_hex()
    assert dlg.chosen() == "#ABCDEF"

    # -- (8) day & night ------------------------------------------------------------------------------------
    from esdtools.maps import codegen as cg  # noqa: E402
    assert [label for label, _z in cg.NIGHT_LAYERS.values()] == ["None", "Shading", "Lines", "Arrows"]


def check_drawing_order_hidden_layers():
    """hidden layers aren't read while stepping through time, and are read when shown again; a layer's Drawing order (Automatic, On top, At the bottom); the arrow Scale box shows the scale worked out (three significant figures) instead of "Auto"."""

    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.core import slicing  # noqa: E402
    from esdtools.ui import controls as C  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402


    class _NowJobs:
        def submit(self, fn, on_done):
            try:
                result, error = fn(), None
            except Exception as exc:              # noqa: BLE001
                result, error = None, exc
            on_done(result, error)

        def call(self, fn):
            return fn()


    # -- the numbers in the Scale box -------------------------------------------------
    assert [C.significant(v) for v in (237.4, 1.523, 0.002341, 12345.0, 0.5)] == \
        ["237", "1.52", "0.00234", "12,300", "0.500"]
    f = C.FloatField(0.0, 0.0, 1e9, decimals=None, width=90)
    f.set_auto(None)
    assert f.text() == "Auto"
    f.set_auto(0.002341)
    assert f.is_auto() and f.text() == "0.00234"
    got = []
    f.valueEdited.connect(got.append)
    f.type_and_finish("2.5e-3")
    assert got == [0.0025] and f.text() == "0.00250", (got, f.text())
    f.type_and_finish("12E")
    assert got[-1] == 12.0, "a compass letter, not an exponent"

    # -- the arrow layer's Scale box ---------------------------------------------------
    vec = dm.LayerSpec(name="Wind", variable="u", v_variable="v", plot_type="vector")
    p = lp.LayerPanel(vec, "Wind", data=None)
    assert p.scale_field_v.text() == "Auto"
    assert "smaller number makes every arrow longer" in p.scale_field_v.toolTip()
    p.scale_field_v.hasFocus = lambda: False                  # (the stand-in's has focus)
    p.show_drawn_scale(237.4)
    assert p.scale_field_v.is_auto() and p.scale_field_v.text() == "237"
    p._sync()
    assert p.scale_field_v.text() == "237", "kept when the panel is synced again"
    p._set("arrow_scale", 100.0)
    p._sync()
    p.show_drawn_scale(300.0)
    assert p.scale_field_v.text() == "100", "a scale typed in stays as typed"

    # -- Drawing order ---------------------------------------------------------------
    fill = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    q = lp.LayerPanel(fill, "T", data=None)
    assert q.layer_order_seg.value() == "auto"
    q.layer_order_seg._pick("top")
    assert fill.settings.get("draw_order") == "top"
    q._sync()
    assert q.layer_order_seg.value() == "top"


    # -- hidden layers ----------------------------------------------------------------
    @TS.with_xr
    def hidden_layers():
        store = TS._Store(TS._years3())
        a = dm.LayerSpec(name="Shown", path="f.nc", variable="tas", time_index=2)
        b = dm.LayerSpec(name="Hidden", path="f.nc", variable="tas", time_index=9,
                         plot_type="contour")
        page = plot_page.PlotPage()
        page.jobs = _NowJobs()
        reads = []
        real = slicing.read

        def counted(layer, store_, *args, **kwargs):
            reads.append(layer.name)
            return real(layer, store_, *args, **kwargs)
        slicing.read = counted
        try:
            page.set_layers([a, b], store)
            assert reads == ["Shown", "Hidden"], reads
            page.set_layer_visible(1, False)
            a.time_index, b.time_index = 3, 10                  # a step on
            reads.clear()
            page.set_layers([a, b], store)
            assert reads == ["Shown"], reads
            d = [x for x in page._data if x.index == 1][0]
            assert d.stale, "step 9's data, kept"
            assert len(page._data) == 2, "its data (and tab) stays"
            reads.clear()
            page.set_layer_visible(1, True)                      # shown: read at step 10
            assert reads == ["Hidden"], reads
            d = [x for x in page._data if x.index == 1][0]
            assert not d.stale
        finally:
            slicing.read = real


    hidden_layers()


def check_rename_from_the_deck():
    """Right-click a layer's button › Rename…: the layer's Show layers chip and
    its Settings for button take the name; the window's rename when there is
    one (Load Data follows); a name another layer has is refused; "Layer N"
    is automatic again; a layer following its levels follows it whatever it
    is called (by its uid), and an old link by name is pointed at the uid."""
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402

    class _NowJobs:
        def submit(self, fn, on_done):
            try:
                result, error = fn(), None
            except Exception as exc:              # noqa: BLE001
                result, error = None, exc
            on_done(result, error)

        def call(self, fn):
            return fn()

    class _Menu:
        def __init__(self):
            self.words = []

        def addAction(self, text):
            self.words.append(text)
            return types.SimpleNamespace(setToolTip=lambda *_a: None,
                                         setEnabled=lambda *_a: None,
                                         triggered=types.SimpleNamespace(
                                             connect=lambda *_a: None))

        def addSeparator(self):
            pass

    @TS.with_xr
    def run():
        store = TS._Store(TS._years3())
        a = dm.LayerSpec(name="Layer 1", path="f.nc", variable="tas")
        b = dm.LayerSpec(name="Layer 2", path="f.nc", variable="tas", plot_type="contour",
                         settings={"levels_link": "Layer 1", "range": "manual",
                                   "levels_text": "1, 2, 3", "levels_link_text": "1, 2, 3"})
        page = plot_page.PlotPage()
        page.jobs = _NowJobs()
        page.set_layers([a, b], store)
        assert b.settings["levels_link"] == a.uid, "an old link by name: by uid now"
        panel_a = next(p for p in page._panels if p.layer is a)
        panel_b = next(p for p in page._panels if p.layer is b)
        menu = _Menu()
        page._deck_menu_items(menu, panel_a)
        assert menu.words == ["Rename…", "Bring to top", "Send to bottom", "Copy style to…",
                              "Duplicate layer"], menu.words
        menu = _Menu()
        page._deck_menu_last(menu, panel_a)              # (after Lock layer: Delete, set apart)
        assert menu.words == ["Delete Layer 1…"], menu.words
        menu = _Menu()
        page._deck_menu_items(menu, page.map_panel)
        assert menu.words == [], "the Map isn't renamed"
        # On its own (no window): the page renames the layer itself.
        assert page.rename_layer(0, "  Sea surface   temperature ") == ""
        assert a.name == "Sea surface temperature" and not a.auto_named
        assert page._chips[0].toolTip().startswith("Show or hide Sea surface temperature")
        texts = [page.tabs.tabText(i) for i in range(page.tabs.count())]
        assert "Sea surface temperature" in texts and "Layer 1" not in texts, texts
        assert any("Sea surface" in btn.text() for btn in page.tabs.buttons())
        assert b.settings["levels_link"] == a.uid
        assert panel_b.level_link_name() == "Sea surface temperature"
        assert "Another layer" in page.rename_layer(1, "sea surface temperature")
        assert b.name == "Layer 2"
        assert page.rename_layer(0, "   ") and a.name == "Sea surface temperature"
        assert page.rename_layer(0, "layer 7") == "" and a.auto_named and a.name == "Layer 1"
        # With the window: its rename, which tells the page.
        asked = []
        page.renamer = lambda i, name: asked.append((i, name)) or ""
        assert page.rename_layer(1, "Lines") == "" and asked == [(1, "Lines")]

    run()


def check_plot_type_on_buttons():
    """Each layer's plot type under its name on both of its deck buttons
    (Show layers, Settings for), Map and Overlays as tall, and the open
    layer's type beside SETTINGS FOR (none for the Map)."""
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402

    class _NowJobs:
        def submit(self, fn, on_done):
            try:
                result, error = fn(), None
            except Exception as exc:              # noqa: BLE001
                result, error = None, exc
            on_done(result, error)

        def call(self, fn):
            return fn()

    @TS.with_xr
    def run():
        store = TS._Store(TS._years3())
        a = dm.LayerSpec(name="Layer 1", path="f.nc", variable="tas")
        b = dm.LayerSpec(name="Layer 2", path="f.nc", variable="tas", plot_type="contour")
        page = plot_page.PlotPage()
        page.jobs = _NowJobs()
        page.set_layers([a, b], store)
        assert page._chips[0].subtitle() == "Filled contour", page._chips[0].subtitle()
        assert page._chips[1].subtitle() == "Contour lines"
        assert page._chips[0].text() == "Layer 1", "the name stays the button's text"
        assert "(Contour lines)" in page._chips[1].toolTip()
        tall = page._chips[0].height() if hasattr(page._chips[0], "height") else None
        if tall is not None and page._map_chip is not None:
            assert page._map_chip.height() == tall, "Map as tall as the layers' buttons"
        subs = {btn.text(): btn.subtitle() for btn in page.tabs.buttons()}
        assert subs.get("Layer 2") == "Contour lines" and subs.get("Layer 1") == "Filled contour", subs
        assert subs.get("Map") == "", subs
        panel = next(p for p in page._panels if p.layer is b)
        page.tabs.setCurrentWidget(panel)
        page.update_tab_reset()
        assert page.tab_type_label.text() == "Contour lines", page.tab_type_label.text()
        page.tabs.setCurrentWidget(page.map_panel)
        page.update_tab_reset()
        assert page.tab_type_label.text() == "", "nothing beside SETTINGS FOR for the Map"
        # Hidden: the plot type stays; renamed: the second line too.
        page.set_layer_visible(0, False)
        assert page._chips[0].subtitle() == "Filled contour" and page._chips[0].is_hidden()
        page.rename_layer(1, "Isotherms")
        subs = {btn.text(): btn.subtitle() for btn in page.tabs.buttons()}
        assert subs.get("Isotherms") == "Contour lines", subs

    run()


def check_one_row_deck_folds():
    """The Plot page's deck: one row of buttons, each with an eye that shows
    or hides it (the Show layers buttons kept, not shown), and a Show beside
    each tab's Lock; LAYERS (a round fold button) folds it to two lines (the
    open tab's menu and To top; Show, its Lock, its Reset), only by hand."""
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402

    class _NowJobs:
        def submit(self, fn, on_done):
            try:
                result, error = fn(), None
            except Exception as exc:              # noqa: BLE001
                result, error = None, exc
            on_done(result, error)

        def call(self, fn):
            return fn()

    @TS.with_xr
    def run():
        store = TS._Store(TS._years3())
        a = dm.LayerSpec(name="Layer 1", path="f.nc", variable="tas")
        b = dm.LayerSpec(name="Layer 2", path="f.nc", variable="tas", plot_type="contour")
        page = plot_page.PlotPage()
        page.jobs = _NowJobs()
        page.set_layers([a, b], store)
        assert page.ONE_ROW_DECK and not page._chip_box.isVisible()
        buttons = {btn.toolTip().split(":")[0].split(" (")[0]: btn for btn in page.tabs.buttons()}
        eyes = {btn.text(): btn.eye_shown() for btn in page.tabs.buttons()}
        assert eyes.get("Layer 1") is True and eyes.get("Layer 2") is True, eyes
        assert eyes.get("Map") is True and eyes.get("Overlays") is True, eyes
        # The eye hides the layer (and its button says so), the button itself opens it.
        lb = next(btn for btn in page.tabs.buttons() if btn.text() == "Layer 2")
        lb._eye_click()
        assert b.visible is False
        lb = next(btn for btn in page.tabs.buttons() if btn.text() == "Layer 2")
        assert lb.eye_shown() is False and lb.is_hidden()
        lb._eye_click()
        assert b.visible is True
        del buttons
        # The padlock under the eye, always: swung open while unlocked (a click
        # locks), shut while locked; the name as it was.
        pa = next(p for p in page._panels if p.layer is a)
        lb = next(btn for btn in page.tabs.buttons() if btn.text() == "Layer 1")
        assert lb._corner_name == "lock_open" and lb._corner.isVisible()
        for btn in page.tabs.buttons():
            if btn.text() in ("Map", "Overlays"):
                assert btn._corner_name == "lock_open", btn.text()
        lb._corner_click()
        assert pa.lock_chip.isChecked(), "the open padlock locks"
        lb = next(btn for btn in page.tabs.buttons() if btn.text() == "Layer 1")
        assert lb._corner_name == "lock_shut" and lb._corner.isVisible()
        page.toggle_lock(pa)
        # Fold by hand: one line, the open tab named with its type; open again.
        panel = next(p for p in page._panels if p.layer is a)
        page.tabs.setCurrentWidget(panel)
        page.update_tab_reset()
        page.toggle_deck_fold()
        assert page.deck_folded() and page._strip.isVisible() and not page.tabs.grid.isVisible()
        assert page._strip_open.text().startswith("Layer 1") and "Filled contour" in page._strip_open.text()
        assert page._strip_show.isChecked(), "Show lit: shown"
        page._strip_set_shown(False)                            # Show off: hidden
        assert a.visible is False and "hidden" in page._strip_open.text()
        assert not page._strip_show.isChecked()
        page._strip_set_shown(False)                            # (Hide again: still hidden)
        assert a.visible is False
        page._strip_set_shown(True)                             # Show
        assert a.visible is True
        assert page._strip_reset.text() == "Reset Layer 1", page._strip_reset.text()
        # Its menu: another tab, the deck still folded.
        other = next(p for p in page._panels if p.layer is b)
        page._strip_pick(page.tabs.indexOf(other))
        assert page.tabs.currentWidget() is other and page.deck_folded()
        assert page._strip_open.text().startswith("Layer 2")
        assert page._strip_reset.text() == "Reset Layer 2"
        page._strip_pick(page.tabs.indexOf(page.map_panel))
        assert page.deck_folded() and page._strip_reset.text() == "Reset map"
        page._strip_pick(page.tabs.indexOf(panel))
        # To top on the last row, at the right of the search (open or folded);
        # the tab's Lock in the middle of the folded row; it locks and unlocks
        # the open tab.
        assert page._strip_top_slot is page._find_row
        assert page._find_row.indexOf(page._strip_top) > page._find_row.indexOf(page._deck_find)
        assert page._strip_lock.text() == "Lock layer" and not page._strip_lock.isChecked()
        page._strip_toggle_lock()
        assert panel.lock_chip.isChecked() and page._strip_lock.isChecked()
        assert page._strip_lock.text().replace("&", "") == panel.lock_chip.text().replace("&", "")
        page._strip_toggle_lock()
        assert not panel.lock_chip.isChecked() and not page._strip_lock.isChecked()
        page._strip_pick(page.tabs.indexOf(page.map_panel))
        assert page._strip_lock.text() == "Lock map"
        page._strip_pick(page.tabs.indexOf(panel))
        # Show beside each tab's Lock: lit while shown; off hides it (as the eye).
        page._add_show_chips()
        for p in [page.map_panel, page.overlay_panel, *page._panels]:
            head = p._head_row
            assert head.indexOf(p.show_chip) == head.indexOf(p.lock_chip) - 1, "Show before Lock"
        pb = next(p for p in page._panels if p.layer is b)
        assert pb.show_chip.isChecked()
        pb.show_chip.setChecked(False)
        page._panel_show(pb, False)
        assert b.visible is False and not pb.show_chip.isChecked()
        lb = next(btn for btn in page.tabs.buttons() if btn.text() == "Layer 2")
        assert lb.eye_shown() is False
        lb._eye_click()                                         # the eye: Show lit again
        assert b.visible is True and pb.show_chip.isChecked()
        # LAYERS: the round fold button the settings' boxes have, and the word.
        from esdtools.ui import studio_theme as ST  # noqa: E402
        assert f"border-radius: {ST.FOLD_BTN // 2}px" in page._fold_btn._esd_chev.styleSheet()
        was = page.deck_folded()
        page._fold_btn._esd_chev.clicked.emit(False)
        assert page.deck_folded() is not was
        page._fold_btn._esd_chev.clicked.emit(False)
        assert page.deck_folded() is was
        # To top: the deck open again.
        page.settings_to_top()
        assert not page.deck_folded()
        page.toggle_deck_fold()
        page.toggle_deck_fold()
        assert not page.deck_folded() and page.tabs.grid.isVisible()
        # Folded by hand, it stays folded on another tab (only LAYERS or To top open it).
        page.set_deck_folded(True)
        page._on_tab_changed()
        assert page.deck_folded()
        page.set_deck_folded(False)
        # A locked tab: the gold stripe, and a click on its corner lock unlocks it.
        pa = next(p for p in page._panels if p.layer is a)
        page.toggle_lock(pa)
        lb = next(btn for btn in page.tabs.buttons() if btn.text() == "Layer 1")
        assert lb._stripe.isVisible() and lb._corner_name == "lock_shut"
        lb._corner_click()
        assert not pa.lock_chip.isChecked(), "the corner lock unlocks"
        lb = next(btn for btn in page.tabs.buttons() if btn.text() == "Layer 1")
        assert getattr(lb, "_stripe", None) is None or not lb._stripe.isVisible()
    run()


def check_outline_shape_highlight():
    """a filled layer's outline along what contourf fills (corners cut across); a Section's plot keeps its Shape whatever the titles, with the Map tab's title controls and axis-title controls; highlighted contour lines (values of your own, their own style)."""

    from esdtools.render import outline as OL  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.render import section_render as sr  # noqa: E402
    from esdtools.render.layer_data import LayerData  # noqa: E402
    from esdtools.core import slicing  # noqa: E402

    # -- (1) the outline of a filled layer: the corner cut across ---------------------------
    z = np.ones((3, 3))
    z[2, 2] = np.nan                       # one corner missing
    segs = OL.edge_segments(np.arange(3.0), np.arange(3.0), z, centers=True, geographic=False)
    pts = {tuple(sorted(map(tuple, np.round(s, 6)))) for s in segs}
    assert pts == {((1.0, 2.0), (2.0, 1.0))}, pts      # the diagonal contourf fills to
    z = np.ones((4, 5))
    z[:, 3:] = np.nan
    segs = OL.edge_segments(np.arange(5.0), np.arange(4.0), z, centers=True)
    assert np.unique(np.round(segs[..., 0], 6)).tolist() == [2.0], "a straight edge stays straight"

    # -- (2) the plot's shape with and without titles ---------------------------------------
    lat, dep = np.linspace(-30, 60, 10), np.linspace(0, 4000, 8)
    d = LayerData(0, "filled", "M", lat, dep, z=np.outer(np.ones(8), lat), view="section")
    d.xaxis = slicing.Axis("lat", lat, "latitude")
    d.yaxis = slicing.Axis("z", dep, "depth", down=True)
    d.settings = mr.settings_for("filled", {})
    d.units, d.label = "Sv", "MOC (Sv)"


    def box(opts):
        fig = sr.build_figure({}, [d], 900, 500, 100.0, mr.options_for(opts))
        ax = fig.axes[0]
        ax.apply_aspect()
        p = ax.get_position()
        return fig, ax, (p.width * 900) / (p.height * 500)


    _f, _a, plain = box({"box_aspect": 0.5})
    fig, ax, titled = box({"box_aspect": 0.5, "titles": {"left": "MOC", "size": 20.0,
                                                         "center": "x"}})
    assert abs(plain - 2.0) < 0.02 and abs(titled - 2.0) < 0.02, (plain, titled)
    # the Map tab's title controls: weight, gap, each title's own size and nudge
    fig, ax, _r = box({"titles": {"left": "MOC", "weight": "bold", "pad": 12.0,
                                  "left_size": 16.0, "left_dx": 5.0},
                       "section": {"label_size": 14.0, "label_weight": "bold", "label_pad": 9.0,
                                   "tick_size": 11.0, "ylabel_rotation": 0,
                                   "xlabel_color": "#FF0000"}})
    t = ax._left_title
    assert t.get_fontweight() == "bold" and t.get_fontsize() == 16.0
    assert ax.xaxis.label.get_fontsize() == 14.0 and ax.xaxis.label.get_fontweight() == "bold"
    assert ax.xaxis.labelpad == 9.0 and ax.yaxis.label.get_rotation() == 0
    from matplotlib.colors import to_hex  # noqa: E402
    assert to_hex(ax.xaxis.label.get_color()) == "#ff0000"
    assert ax.xaxis.get_ticklabels()[0].get_fontsize() == 11.0
    from esdtools.tools.plotter.figure_panel import FigurePanel  # noqa: E402
    fp = FigurePanel()
    fp.title_style[0].clicked[bool].emit(True)          # (Bold, a toggle)
    fp.title_pad.valueEdited.emit(10.0)
    fp._set("label_size", 13.0)       # (each label its own size beside it)
    fp.label_pad.valueEdited.emit(6.0)
    fp.tick_size.valueEdited.emit(10.0)
    fp._set("ylabel_rotation", 270)
    assert fp.titles()["weight"] == "bold" and fp.titles()["pad"] == 10.0
    sec = fp.section()
    assert (sec["label_size"], sec["label_pad"], sec["tick_size"], sec["ylabel_rotation"]) == \
        (13.0, 6.0, 10.0, 270)
    fp.set_values({"pad": 2.0}, {"label_weight": "bold"})
    assert fp.label_style[0].isChecked()
    from esdtools.tools.plotter import plot_page  # noqa: E402, F401  (it imports)
    assert '"box_aspect"' in common.page_source("plot", "tools/plotter")

    # -- (4) highlighted contour lines ----------------------------------------------------
    c = LayerData(0, "contour", "T", lat, dep, z=np.outer(np.linspace(-1, 1, 8), np.ones(10)) * 10,
                  view="section")
    c.xaxis, c.yaxis = d.xaxis, d.yaxis
    c.settings = mr.settings_for("contour", {"range": "manual", "levels_text": "-8, -4, 0, 4, 8",
                                             "hl_values": [0.0], "hl_color": "#FF0000",
                                             "hl_width": 3.0, "hl_style": "--"})
    from esdtools.render import fields  # noqa: E402
    assert fields.highlight_values(c.settings) == [0.0]
    fig = sr.build_figure({}, [c], 600, 400, 100.0, mr.options_for({}))
    ax = fig.axes[0]
    sets = [a for a in ax.get_children() if hasattr(a, "levels")]
    assert len(sets) == 2, sets
    main, hl = sets
    assert 0.0 not in list(main.levels), "drawn once, as highlighted"
    assert list(hl.levels) == [0.0] and to_hex(hl.get_edgecolor()[0]) == "#ff0000"
    assert np.allclose(hl.get_linewidth(), 3.0)
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    layer = dm.LayerSpec(name="T", variable="t", plot_type="contour")
    p = lp.LayerPanel(layer, "T", data=None)
    p.hl_editor.value.setText("0")
    p.hl_editor._add_typed()
    p.hl_editor.value.setText("x")
    p.hl_editor._add_typed()
    assert p.hl_editor.note.isVisible() and "x" in p.hl_editor.note.text()
    assert [o["value"] for o in layer.settings["hl_lines"]] == [0.0]

    # -- (5) Drawing order on a section: shading put over the contour lines ---------------
    import copy as _copy
    sh = _copy.copy(d)
    sh.settings = mr.settings_for("filled", {"draw_order": "top"})
    lines = _copy.copy(c)
    lines.index = 1
    fig = sr.build_figure({}, [sh, lines], 600, 400, 100.0, mr.options_for({}))
    ax = fig.axes[0]
    fill_z = max(a.get_zorder() for a in ax.get_children()
                 if hasattr(a, "levels") and getattr(a, "filled", False))
    line_z = max(a.get_zorder() for a in ax.get_children()
                 if hasattr(a, "levels") and not getattr(a, "filled", True))
    assert fill_z > line_z, (fill_z, line_z)
    # -- (6) the type chips at the top of a tab ------------------------------------------
    from esdtools.tools.plotter import layer_type as LT
    lay = dm.LayerSpec(name="G", variable="t", plot_type="gridded")
    gp = lp.LayerPanel(lay, "G", data=None)
    assert list(gp.type_chips.chips) == ["gridded", "filled", "contour"]
    assert [c.text() for c in gp.type_chips.chips.values()] == ["Gridded", "Filled", "Contour"]
    asked = []
    gp.plotTypeRequested.connect(asked.append)
    gp.type_chips.chips["gridded"].clicked[bool].emit(False)
    assert asked == [], "the one chosen: nothing"
    gp.type_chips.chips["filled"].clicked[bool].emit(False)
    assert asked == ["filled"]
    from esdtools.ui import theme as _th
    assert _th.DARK_BUTTON in gp.type_chips.chips["filled"].styleSheet(), "the chosen one navy"
    off = gp.type_chips.chips["gridded"].styleSheet().split("}")[0]
    assert "border: 1px solid" in off and "transparent" in off, "the others outlined"
    vec = dm.LayerSpec(name="W", variable="u", v_variable="v", plot_type="vector",
                       vector_style="quiver")
    vp = lp.LayerPanel(vec, "W", data=None)
    assert vp.type_chips is None and isinstance(vp.vstyle_seg, LT.TypeChips)
    assert [c.text() for c in vp.vstyle_seg.chips.values()] == ["Arrows", "Streamlines", "Barbs"]
    vp.vstyle_seg.chips["barbs"].clicked[bool].emit(False)
    assert vec.vector_style == "barbs"
    sec = dm.LayerSpec(name="M", variable="MOC", plot_type="filled", view="section")
    assert hasattr(lp.LayerPanel(sec, "M", data=None), "layer_order_seg"), \
        "a section's layer has Drawing order too"



def check_reset_tab():
    """A layer tab's Reset: every setting back to its default (after asking)."""
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import layer_panel as lp
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    p = lp.LayerPanel(layer, "T", data=None)
    p._set("cmap", "magma")
    p._set("legend_label", "Air")
    assert p.reset_all(ask=False)
    assert layer.settings == {} and p.s["cmap"] != "magma" and p.legend_edit.text() == ""
    from esdtools.ui import widgets
    widgets.confirm = lambda *a, **k: False             # Cancel: nothing changes
    p._set("cmap", "magma")
    assert not p.reset_all() and layer.settings["cmap"] == "magma"

def check_opacity_under_seen_as_and_dividers():
    p = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "T")
    body = p.seen_as_row.parent().layout()
    at = body.indexOf(p.seen_as_row)
    assert body.itemAt(at + 1).widget() is p.alpha_field, "Opacity right under Seen as"
    v = lp.LayerPanel(dm.LayerSpec(name="UV", variable="u", plot_type="vector"), "UV")
    for card in (v.arrow_card, v.key_card):
        kinds = [type(card.body.itemAt(i).widget()).__name__ for i in range(card.body.count())]
        assert "QFrame" in kinds, (card.title(), kinds)


def check_find_a_setting():
    """Find a setting: the boxes with a match only (opened), the rest back as
    they were once it is cleared; the help words count too."""
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import layer_panel as lp
    from esdtools.ui import finder
    p = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "T")
    f = getattr(p.folds, "finder", None)
    assert f is not None, "a search box on the tab"
    cards = [c for c in f.cards() if not c.isHidden()]
    assert cards
    titles = [c.title().lower() for c in cards]
    assert "colormap" in titles and "levels & range" in titles, titles
    before = {id(c): c.is_folded() for c in cards}
    f.edit.setText("levels")
    shown = [c.title().lower() for c in cards if not c.isHidden()]
    assert "levels & range" in shown and "legend" not in shown, shown
    assert f.searching() and "Not shown" in f.count.text() and not f.count.isHidden()
    assert all(not c.is_folded() for c in cards if not c.isHidden())
    f.edit.setText("zzzz no such setting")
    assert all(c.isHidden() for c in cards) and "No setting" in f.count.text()
    f.clear()
    assert f.edit.text() == "" and not f.searching() and f.count.isHidden()
    assert all(not c.isHidden() for c in cards)
    assert {id(c): c.is_folded() for c in cards} == before, "folded as before"
    assert finder._plain("<b>Line&nbsp;width</b>") == " line width "


def check_delete_from_right_click():
    """Delete layer: on a layer's right-click menus (the deck, its line under the
    map), not the top bar; greyed while the layer is locked."""
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402

    @TS.with_xr
    def run():
        store = TS._Store(TS._years3())
        a = dm.LayerSpec(name="Layer 1", path="f.nc", variable="tas")
        b = dm.LayerSpec(name="Layer 2", path="f.nc", variable="tas", plot_type="contour")
        page = plot_page.PlotPage()

        class _Jobs:
            def submit(self, fn, on_done):
                on_done(fn(), None)

            def call(self, fn):
                return fn()
        page.jobs = _Jobs()
        page.set_layers([a, b], store)
        assert page.delete_layer_btn is None
        got = []
        page.layerDeleteRequested.connect(lambda layer: got.append(layer.name))
        texts = []

        class Act:
            def __init__(self, text):
                self.text, self.enabled, self.slot = text, True, None
                self.triggered = self

            def connect(self, slot):
                self.slot = slot

            def setEnabled(self, on):
                self.enabled = on

            def setToolTip(self, tip):
                pass

        class Menu:
            def addAction(self, text):
                texts.append(text)
                return Act(text)

            def addSeparator(self):
                texts.append("---")
        page._layer_menu_actions(Menu(), 1, open_settings=True)
        assert texts == ["Settings for Layer 2", "Rename…", "Bring to top", "Send to bottom",
                         "Copy style to…", "Duplicate layer", "---", "Delete Layer 2…"], texts
        page.delete_layer(1)
        assert got == ["Layer 2"]
        page._update_layer_info()
        assert page._info_rows == [d.index for d in page._data]
    run()


def check_what_changed():
    """What did I change? Each box counts its settings not at their default; a
    click on the count resets that box (asked first); boxes with room get a
    red Reset while they have changes, a crowded heading the number alone."""
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import layer_panel as lp
    from esdtools.ui import folding, widgets
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    p = lp.LayerPanel(layer, "T")
    cards = {c.title(): c for c in folding.find_cards(p.col)}
    assert all(c.changed_count() == 0 for c in cards.values())
    p._set("cmap", "magma")
    p._set("alpha", 0.7)
    p._set("n_levels", 21)
    assert cards["COLORMAP"].changed_count() == 2
    assert cards["LEVELS & RANGE"].changed_count() == 1
    chip = cards["COLORMAP"]._changed_chip
    assert chip.text() == "2 changed" and "Opacity" in chip.toolTip()
    assert cards["LEVELS & RANGE"]._changed_chip.text() == "1", "crowded: the number alone"
    reset = cards["COLORMAP"].__dict__.get("_changes_reset")
    assert reset is not None and not reset.isHidden()
    widgets.confirm = lambda *a, **k: True
    cards["COLORMAP"]._changed_click()                  # the chip: Colormap's Reset
    assert "cmap" not in layer.settings and "alpha" not in layer.settings
    assert layer.settings.get("n_levels") == 21, "only that box"
    assert cards["COLORMAP"].changed_count() == 0 and reset.isHidden()


def check_draw_order_in_the_deck():
    """Draw order in the deck: each layer's place (1 on top) on its button,
    dropping one layer's button on another's takes that one's place, and
    Bring to top / Send to bottom on its right-click menu."""
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402

    @TS.with_xr
    def run():
        store = TS._Store(TS._years3())
        layers = [dm.LayerSpec(name=f"Layer {k}", path="f.nc", variable="tas",
                               plot_type=kind)
                  for k, kind in ((1, "filled"), (2, "contour"), (3, "gridded"))]
        page = plot_page.PlotPage()

        class _Jobs:
            def submit(self, fn, on_done):
                on_done(fn(), None)

            def call(self, fn):
                return fn()
        page.jobs = _Jobs()
        page.set_layers(layers, store)
        panels = {p.layer.name: p for p in page._panels}
        places = {n: page.stack_place(p) for n, p in panels.items()}
        assert sorted(v[0] for v in places.values()) == [1, 2, 3], places
        assert all(v[1] == 3 for v in places.values())
        assert page.tabs.badge_for is not None and page.tabs.drop_onto is not None
        badge = page._deck_badge(panels["Layer 1"])
        assert badge[0] == str(places["Layer 1"][0]) and "Drag" in badge[1]
        # Dropped on another's button: it takes that one's place.
        a, b = panels["Layer 1"], panels["Layer 3"]
        target = page.stack_place(b)[0]
        page._deck_drop(a, b)
        assert page.stack_place(a)[0] == target
        assert a.layer.settings["draw_order"] == "manual"
        # By the deck's own handler (the tabs' indexes it carries).
        i_a, i_b = page.tabs.indexOf(a), page.tabs.indexOf(b)
        target = page.stack_place(b)[0]
        page.tabs._dropped(str(i_a), str(i_b))
        assert page.stack_place(a)[0] == target
        # Bring to top, Send to bottom.
        assert page.move_to_place(b, 0) and page.stack_place(b)[0] == 1
        assert page.move_to_place(b, -1) and page.stack_place(b)[0] == 3
        assert not page.move_to_place(b, -1), "already at the bottom"
    run()


def check_copy_style_and_duplicate():
    """Copy style to… : the same family ticked, the boxes with changes ticked
    (not Legend, Drawing order); copying gives only what a layer has; and
    Duplicate layer asks the window for a copy."""
    import test_slicing as TS  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402
    from esdtools.app.copy_style_dialog import CopyStyleDialog  # noqa: E402

    @TS.with_xr
    def run():
        store = TS._Store(TS._years3())
        layers = [dm.LayerSpec(name=f"Layer {k}", path="f.nc", variable="tas", plot_type=kind)
                  for k, kind in ((1, "filled"), (2, "contour"), (3, "gridded"))]
        layers[0].settings.update(cmap="RdBu", reverse=True, n_levels=20, legend_label="SST")
        page = plot_page.PlotPage()

        class _Jobs:
            def submit(self, fn, on_done):
                on_done(fn(), None)

            def call(self, fn):
                return fn()
        page.jobs = _Jobs()
        page.set_layers(layers, store)
        kinds = [page._kind_of(i) for i in range(3)]
        assert kinds == ["filled", "contour", "gridded"], kinds
        d = CopyStyleDialog(0, page._layers, kinds)
        assert d.chosen_targets() == [2], "the same family: a gridded layer"
        assert d.chosen_parts() == ["COLORMAP", "LEVELS & RANGE"], d.chosen_parts()
        assert page.copy_style(0, [1, 2], ["COLORMAP", "LEVELS & RANGE"]) == 2
        assert layers[2].settings["cmap"] == "RdBu" and layers[2].settings["n_levels"] == 20
        assert "cmap" not in layers[1].settings and layers[1].settings["n_levels"] == 20
        assert "legend_label" not in layers[2].settings
        got = []
        page.layerDuplicateRequested.connect(lambda spec: got.append(spec.name))
        page.layerDuplicateRequested.emit(layers[1])
        assert got == ["Layer 2"]
    run()


common.checks(check_field_cards_resets_and_order, check_reset_tab, check_card_heading, check_colorbar, check_levels, check_seen_as, check_vectors,
              check_color_buttons, check_button_words, check_contour_labels_and_text_windows, check_copy_levels_statistics_opacity_hatching, check_histogram_seen_as_picker_find, check_one_color_outline_every_level, check_missing_data_row, check_vector_scale_studio_buttons, check_end_colors_and_rows, check_drawing_order_hidden_layers, check_outline_shape_highlight, check_opacity_under_seen_as_and_dividers, check_rename_from_the_deck, check_plot_type_on_buttons, check_one_row_deck_folds, check_find_a_setting, check_delete_from_right_click, check_what_changed, check_draw_order_in_the_deck, check_copy_style_and_duplicate, name="layer cards")
