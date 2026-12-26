"""The figure's legend (render/legend.py): its entries, placement and look,
drawn and written as a script; Overlays › Legend (its settings, Show, a box
for each layer's label, x and y following where it is drawn); its window
(⚙ Legend), kept in step; a layer's Legend card (Show, its label)."""
import types

import common
from common import src

import matplotlib.pyplot as plt
from esdtools.render import defaults as D
from esdtools.render import legend as lg


def L(kind, **s):
    return types.SimpleNamespace(kind=kind, name=kind, settings=s)


def check_entries_and_drawing():
    layers = [L("filled", legend_label="T", cmap="viridis"), L("contour", color="#f00"),
              L("vector", legend_label="Wind")]
    on = {"legend": {"show": "auto"}}
    assert [e[1] for e in lg.entries(layers, on)] == ["T", "Wind"]
    assert not lg.legend_on(layers, {"legend": {"show": "off"}})
    assert lg.DEFAULTS["show"] == "off" and D.DEFAULT_OPTIONS["legend"]["show"] == "off"
    assert lg.DEFAULTS["font_size"] == 12.0 == D.DEFAULT_OPTIONS["legend"]["font_size"]
    assert D.settings_for("vector", {"legend_label": "Wind"})["legend_label"] == "Wind"
    opts = D.options_for({"legend": {"loc": "lower left", "bogus": 1, "show": "auto"}})
    assert opts["legend"]["loc"] == "lower left" and "bogus" not in opts["legend"]
    fig, ax = plt.subplots()
    leg = lg.draw_legend(ax, layers, opts)
    assert [t.get_text() for t in leg.get_texts()] == ["T", "Wind"]
    code = "\n".join(lg.code_lines(lg.record(layers, opts), opts["legend"], "#000", "#fff",
                                   "#ccc"))
    fig, ax = plt.subplots()
    exec(code, {"ax": ax})  # noqa: S102 - the exported lines run


def check_placement_and_padding():
    assert ("At x, y", "manual") in lg.LOCATIONS
    kw = lg.placement({"loc": "manual", "x": 0.3, "y": 0.7})
    assert kw == {"loc": "upper left", "borderaxespad": 0.0, "bbox_to_anchor": (0.3, 0.7)}
    assert lg.placement({"loc": "manual", "x": "bad", "y": 9})["bbox_to_anchor"] == (0.02, 1.5)
    assert lg.placement({"loc": "lower left"}) == {"loc": "lower left"}
    layers = [L("contour", legend_label="Z", color="#000")]
    opts = {"legend": {"show": "auto", "loc": "manual", "x": 0.3, "y": 0.8, "pad": 1.5,
                       "spacing": 1.0}}
    fig, ax = plt.subplots()
    ax.plot([0, 1], [0, 1])
    leg = lg.draw_legend(ax, layers, opts)
    assert leg.borderpad == 1.5 and leg.labelspacing == 1.0
    fig.canvas.draw()
    x, y = lg.placed_corner(fig)                 # where it went: its top-left corner
    assert abs(x - 0.3) < 0.01 and abs(y - 0.8) < 0.01, (x, y)
    code = "\n".join(lg.code_lines(lg.record(layers, opts), lg.settings(opts), "#000",
                                   "#fff", "#ccc"))
    assert "borderpad=1.5" in code and "bbox_to_anchor=(0.3, 0.8)" in code


def check_overlays_card_and_window():
    from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel
    op = OverlaysPanel()
    init = src("tools", "map_workspace", "overlay_panel.py")
    init = init[init.index("def __init__"):init.index("self.col.addStretch(1)")]
    assert init.index("self._build_legend()") < init.index("self._build_add()"), "first"
    ls = op.legend_settings
    assert not ls.show_chip.isChecked(), "Show: off at first"
    op.set_legend({"loc": "upper left", "title": "Key"})
    assert op.legend()["loc"] == "upper left" and op.legend()["title"] == "Key"
    op.set_legend({"show": "on"})
    assert op.legend()["show"] == "auto", "the old On is Show on"
    # x and y: where it was drawn, until typed (then At X, Y there).
    op.show_legend_place((0.61, 0.93))
    assert (ls.x_field.value(), ls.y_field.value()) == (0.61, 0.93)
    assert op.legend()["loc"] == "best", "showing it changes nothing"
    ls.x_field.set_value(0.4)
    ls._place_at()
    v = op.legend()
    assert (v["loc"], v["x"], v["y"]) == ("manual", 0.4, 0.93)
    op.set_legend({"show": "off"})
    assert op.show_legend_on() and op.legend()["show"] == "auto"
    assert not op.show_legend_on(), "already on"
    # The window (⚙ Legend): one, reused, in step with the card.
    seen = []
    op.legendChanged.connect(lambda: seen.append(1))
    dlg = op.open_legend_dialog(None)
    assert op.open_legend_dialog(None) is dlg
    dlg.settings._put("loc", "lower left")
    assert op.legend()["loc"] == "lower left" and seen
    assert all(w.loc.currentData() == "lower left" for w in op._legend_views)
    # (The canvas says where each drawing put it.)
    assert "canvas.legendPlaced.connect(op.show_legend_place)" in src(
        "tools", "map_workspace", "workspace.py")
    # Enter in a box opens nothing (no default button: Text color's grid did).
    assert "enter_stays_in_fields(self)" in src("tools", "map_workspace", "legend_settings.py")


def check_label_boxes():
    from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel
    op = OverlaysPanel()
    typed = []
    op.set_legend_layers([(0, "Layer 1 (tas filled)", "Air"),
                          (1, "Layer 2 (psl contour)", "")], lambda i, t: typed.append((i, t)))
    assert sorted(op.legend_label_edits) == [0, 1]
    assert op.legend_label_edits[0].text() == "Air"
    op.legend_label_edits[1].setText("Pressure")
    op.legend_label_edits[1].editingFinished.emit()
    assert typed == [(1, "Pressure")]
    op.set_legend_layers([(0, "Layer 1 (tas filled)", "Air temp")])
    assert sorted(op.legend_label_edits) == [0] and op.legend_label_edits[0].text() == "Air temp"


def check_layer_card():
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import layer_panel as lp
    from esdtools.tools.plotter.plot_page import PlotPage
    layer = dm.LayerSpec(name="T", variable="tas", plot_type="filled")
    p = lp.LayerPanel(layer, "T", data=None)
    asked = []
    p.legendShowRequested.connect(asked.append)
    p.legend_show_chip.clicked[bool].emit(True)
    assert asked == [True]
    p.show_legend_state(False)
    assert not p.legend_show_chip.isChecked()
    p.set_legend_label("Sea ice")
    assert layer.settings["legend_label"] == "Sea ice" and p.legend_edit.text() == "Sea ice"
    fake = types.SimpleNamespace(_panels=[p], _layers=[layer])
    assert PlotPage._legend_rows(fake) == [(0, "T (tas filled)", "Sea ice")]
    # (The Plot page wires the card's ⚙ Legend, its label and Show.)
    page = src("tools", "plotter", "plot_page.py")
    for wire in ("legendSettingsRequested.connect(self.open_legend_settings)",
                 "legendLabelSet.connect(self._on_legend_label)",
                 "legendShowRequested.connect(self._on_legend_show)"):
        assert wire in page, wire



def check_frame_width_box_width_keys():
    """The frame's line width, the box's width (a share of the plot's: mode
    "expand"), each entry's key length and height; drawn, in a script; and a
    legend outside the map kept in a tight save (not clipped to the axes)."""
    import types
    import matplotlib.pyplot as plt
    from esdtools.render import legend as lg
    layers = [types.SimpleNamespace(kind="contour", name="c", settings={"legend_label": "Z"})]
    for loc in ("best", "upper left", "lower center", "outside right", "manual"):
        opts = {"legend": {"show": "auto", "loc": loc, "width": 1.0, "edge_width": 2.0,
                           "key_length": 4.0, "key_height": 1.0}}
        fig, ax = plt.subplots()
        leg = lg.draw_legend(ax, layers, opts)
        fig.canvas.draw()
        a, b = ax.get_window_extent(), leg.get_window_extent()
        assert abs((b.x1 - b.x0) / (a.x1 - a.x0) - 1.0) < 0.02, loc
        assert leg.get_frame().get_linewidth() == 2.0 and leg.handlelength == 4.0
        if loc not in ("outside right", "manual"):    # (those start where they are put)
            assert b.x0 >= a.x0 - 1 and b.x1 <= a.x1 + 1, f"{loc}: the plot's width"
    assert lg.placement({"loc": "best"}) == {"loc": "best"}, "no width: as before"
    s = lg.settings({"legend": {"show": "auto", "width": 0.5, "edge_width": 1.5}})
    code = "\n".join(lg.code_lines(lg.record(layers, {"legend": s}), s, "#000", "#fff", "#ccc"))
    assert "mode='expand'" in code and "set_linewidth(1.5)" in code
    fig, ax = plt.subplots()
    exec(code)  # noqa: S102
    # The Overlays card's controls.
    from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel
    op = OverlaysPanel()
    ls = op.legend_settings
    ls.box_width.valueEdited.emit(100.0)
    ls.edge_width.valueEdited.emit(1.5)
    ls.key_length.valueEdited.emit(3.0)
    ls.key_height.valueEdited.emit(1.2)
    got = op.legend()
    assert (got["width"], got["edge_width"], got["key_length"], got["key_height"]) == \
        (1.0, 1.5, 3.0, 1.2)
    # Tight margins: the legend outside the map is part of the figure's box.
    assert "leg.set_clip_on(False)" in common.src("render", "figure.py")

common.checks(check_frame_width_box_width_keys, check_entries_and_drawing, check_placement_and_padding,
              check_overlays_card_and_window, check_label_boxes, check_layer_card,
              name="legend")
