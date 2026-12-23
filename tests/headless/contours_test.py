"""Contour layers: labels (Bold and Italic, Break line under labels);
Highlight (each line its own box: color, width, pattern, label, break,
Remove; drawn each in its own style; from the older shared style); and the
edge of the data (Leave open: the gap where the data's ends meet)."""
import common

import numpy as np
from esdtools.core import data_model as dm
from esdtools.render import fields
from esdtools.render import map_render as mr
from esdtools.tools.plotter import layer_panel as lp


def _panel():
    c = dm.LayerSpec(name="C", variable="t", plot_type="contour")
    return c, lp.LayerPanel(c, "C", data=None)


def check_labels():
    c, q = _panel()
    bold, italic = q.label_style_chips
    bold.clicked[bool].emit(True)
    italic.clicked[bool].emit(True)
    assert c.settings["label_weight"] == "bold" and c.settings["label_style"] == "italic"
    opts = mr.contour_label_options(mr.settings_for("contour", c.settings))
    assert opts["weight"] == "bold" and opts["style"] == "italic"
    assert q.label_inline.text() == "Break line under labels"


def check_highlight_editor():
    c, q = _panel()
    ed = q.hl_editor
    for v in ("0", "10", "x"):
        ed.value.setText(v)
        ed._add_typed()
    assert ed.note.isVisible() and "x" in ed.note.text(), "not a number: said"
    lines = c.settings["hl_lines"]
    assert [o["value"] for o in lines] == [0.0, 10.0] and c.settings["hl_values"] == [0.0, 10.0]
    ed._set(1, "color", "#FF0000")
    ed._set(1, "label", True)
    ed._set(0, "width", 3.0)
    lines = c.settings["hl_lines"]
    assert lines[1]["color"] == "#FF0000" and lines[1]["label"] and lines[0]["width"] == 3.0
    ed._remove(0)
    assert [o["value"] for o in c.settings["hl_lines"]] == [10.0]
    # From before each line had its own style: the shared one, for each value.
    old = fields.highlight_lines({"hl_values": [5, -5], "hl_color": "#00F", "hl_width": 1.5,
                                  "hl_style": "--", "hl_labels": True})
    assert [(o["value"], o["color"], o["width"], o["style"], o["label"]) for o in old] == \
        [(-5.0, "#00F", 1.5, "--", True), (5.0, "#00F", 1.5, "--", True)]


def check_highlight_drawn():
    from matplotlib.colors import to_hex
    from esdtools.render import legend as lg
    from esdtools.render import section_render as sr
    from esdtools.render.map_render import LayerData
    d = LayerData(0, "contour", "T", np.linspace(0, 1000, 10), np.linspace(0, 500, 8),
                  z=np.outer(np.linspace(-1, 1, 8), np.ones(10)) * 10, view="section")
    d.settings = mr.settings_for("contour", {
        "range": "manual", "levels_text": "-8, -4, 0, 4, 8",
        "hl_lines": [{"value": 0, "color": "#FF0000", "width": 3, "style": "--"},
                     {"value": 4, "color": "#0000FF", "width": 1, "style": "-", "label": True}]})
    fig = sr.build_figure({}, [d], 600, 400, 100.0, mr.options_for({}))
    sets = [a for a in fig.axes[0].get_children() if hasattr(a, "levels")]
    assert len(sets) == 3, sets
    assert list(sets[1].levels) == [0.0] and to_hex(sets[1].get_edgecolor()[0]) == "#ff0000"
    assert np.allclose(sets[1].get_linewidth(), 3.0)
    assert list(sets[2].levels) == [4.0] and to_hex(sets[2].get_edgecolor()[0]) == "#0000ff"
    assert 0.0 not in list(sets[0].levels) and 4.0 not in list(sets[0].levels), "drawn once"
    d.settings["hl_legend_label"] = "Zero"
    assert to_hex(lg.handle_for(d, "highlight").get_color()) == "#ff0000", "the first line's"


def check_leave_open():
    from esdtools.render.grids import _wrapped_columns
    lon = np.arange(0.0, 360.0, 10.0)
    f = np.tile(lon, (3, 1))
    w, g = _wrapped_columns(lon, f, 0.0, False)           # a map centred on 0
    gap = np.flatnonzero(np.ma.getmaskarray(g)[0])
    assert list(w[gap]) == [-5.0], "between 350 (-10) and 0: the data's own ends"
    assert w[0] < -179.9 and w[-1] > 179.9, "the map's edges filled"
    w2, g2 = _wrapped_columns(lon, f, 180.0, False)       # the data's ends at the map's edge
    assert not np.ma.isMaskedArray(g2) and w2[0] == 0.0
    # A regional grid crossing the map's edge isn't laid out (it needs cutting).
    lon_r = np.arange(190.0, 230.0, 5.0)
    assert _wrapped_columns(lon_r, np.ones((3, lon_r.size)), 30.0, False) is None



def check_no_contours_and_label_size():
    """No contours (0 levels: no lines but the highlighted ones; the slider
    goes to 0); a highlighted line's own label size."""
    from esdtools.render import levels as LV
    import types
    c = dm.LayerSpec(name="C", variable="t", plot_type="contour")
    p = lp.LayerPanel(c, "C", data=None)
    assert p.count_field._lo == 0
    p._set("n_levels", 9)
    p.no_contours_btn.clicked[bool].emit(True)
    assert c.settings["n_levels"] == 0
    assert p.no_contours_btn.isChecked(), "highlighted when on"
    p.no_contours_btn.clicked[bool].emit(False)
    assert c.settings["n_levels"] == 9, "untoggling brings back the number"
    p.no_contours_btn.clicked[bool].emit(True)
    d = types.SimpleNamespace(settings=mr.settings_for("contour", c.settings),
                              whole=types.SimpleNamespace(z=np.linspace(-1, 1, 50)))
    assert len(LV.contour_levels(d)) == 0
    d.settings["n_levels"] = 8
    assert len(LV.contour_levels(d)) > 2
    # With Manual levels too: no lines, the typed levels kept.
    p._set_many(range="manual", levels_text="-1, 0, 1", n_levels=8)
    p.no_contours_btn.clicked[bool].emit(True)
    assert c.settings["no_contours"] and c.settings["levels_text"] == "-1, 0, 1"
    d.settings = mr.settings_for("contour", c.settings)
    assert len(LV.contour_levels(d)) == 0
    assert p.no_contours_btn.isChecked(), "one chip, the same place, Manual too"
    p.no_contours_btn.clicked[bool].emit(False)
    d.settings = mr.settings_for("contour", c.settings)
    assert list(LV.contour_levels(d)) == [-1.0, 0.0, 1.0]
    p._set_many(range="auto")
    ed = p.hl_editor
    ed.value.setText("0")
    ed._add_typed()
    ed._set(0, "size", 11.0)
    assert fields.highlight_lines(c.settings)[0]["size"] == 11.0
    ed._set(0, "size", None)
    assert fields.highlight_lines(c.settings)[0]["size"] is None, "back to the Labels card's"

def check_edit_shown_levels():
    """Show levels: the list can be edited and sent to the Manual levels."""
    c = dm.LayerSpec(name="C", variable="t", plot_type="contour")
    p = lp.LayerPanel(c, "C", data=None)
    dlg = lp.LevelsDialog(p, [0.0, 1.0, 2.0]) if hasattr(lp, "LevelsDialog") else None
    if dlg is None:
        from esdtools.tools.plotter import layer_levels as LL
        dlg = LL.LevelsDialog(p, [0.0, 1.0, 2.0])
    dlg.box.setPlainText("abc")
    dlg._use()
    assert dlg.note.isVisible(), "a bad list is caught"
    dlg.box.setPlainText("0, 1.5,\n 3")
    dlg._use()
    assert c.settings["range"] == "manual" and c.settings["levels_as"] == "edges"
    assert c.settings["levels_text"] == "0, 1.5, 3"
    assert p.copy_levels_btn.text() == "Copy levels"


def check_levels_buttons_and_spacing():
    """Show levels and Use as Manual levels side by side (Use greyed while
    Manual); Spacing with none typed yet changes the levels at once."""
    from esdtools.render.layer_data import LayerData
    lat = np.linspace(-80, 80, 9)
    d = LayerData(0, "filled", "T", np.linspace(0, 350, 8), lat,
                  z=np.outer(lat, np.ones(8)) / 8.0)
    d.settings = mr.settings_for("filled", {"range": "symmetric"})
    f = dm.LayerSpec(name="F", variable="t", plot_type="filled",
                     settings={"range": "symmetric"})
    p = lp.LayerPanel(f, "F", data=d)
    assert p.use_manual_btn.isEnabled() and p.use_manual_btn.text() == "Use as Manual levels"
    before = list(mr.levels_and_ticks(d.z, mr.settings_for("filled", f.settings))[0])
    p.mode_seg.changed.emit("interval")
    assert f.settings["level_mode"] == "interval" and f.settings["interval"] > 0
    after = list(mr.levels_and_ticks(d.z, mr.settings_for("filled", f.settings))[0])
    assert after != before, "the levels change at once"
    assert np.allclose(np.diff(after), f.settings["interval"])
    p._use_as_manual()
    assert f.settings["range"] == "manual" and f.settings["levels_text"]
    assert not p.use_manual_btn.isEnabled(), "greyed while Manual"


common.checks(check_no_contours_and_label_size, check_edit_shown_levels,
              check_levels_buttons_and_spacing, check_labels, check_highlight_editor, check_highlight_drawn, check_leave_open,
              name="contours")
