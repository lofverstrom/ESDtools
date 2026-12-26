import sys
import os
import types
sys.path.insert(0, os.path.dirname(__file__))
import fake_pyside6 as F; F.install()
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)
import numpy as np
from esdtools.ui import theme; theme.apply_theme("light")
from esdtools.core import data_model as dm
from esdtools.render import map_render as mr
from esdtools.tools.plotter import layer_panel as lp
for kind in ("filled", "gridded"):
    layer = dm.LayerSpec(name="L", variable="t", plot_type=kind)
    d = types.SimpleNamespace(z=np.arange(12.).reshape(3, 4) * 1.37, view="map", kind=kind)
    p = lp.LayerPanel(layer, "label", data=None); p.data = d; p.current_levels = lambda *a, **k: None
    print(kind, "missing row:", p.missing_row is not None, "default missing:", p.s.get("missing_color"))
    p.hatch_chip.click(); print(" hatch on:", layer.settings.get("hatch"), "value guess:", layer.settings.get("hatch_value"), "note:", p.hatch_note.text())
    p.hatch_rule._buttons[2][0].click(); print(" rule:", layer.settings.get("hatch_rule"), "v2 visible:", p.hatch_v2.isVisible() if hasattr(p.hatch_v2, "isVisible") else "?")
    p.hatch_v2.setText("9"); p.hatch_v2.editingFinished.emit(); print(" v2:", layer.settings.get("hatch_value2"), "note:", p.hatch_note.text())
    p.hatch_style_btn.click(); dlg = p._hatch_dialog
    dlg.pattern._buttons[2][0].click(); print(" pattern:", repr(layer.settings.get("hatch_pattern")))
    dlg._reset(); print(" after reset:", layer.settings.get("hatch_pattern"), layer.settings.get("hatch_density"))
    print(" spec:", mr.hatch_spec(p.s))
# Hatching only (the colormap hidden): no colors, no colorbar; said on the card.
for kind in ("filled", "gridded"):
    layer = dm.LayerSpec(name="L", variable="p", plot_type=kind)
    p = lp.LayerPanel(layer, "label", data=None)
    assert not p.hide_colors_chip.isChecked() and not p.shading_note.isVisible()
    p.hide_colors_chip.setChecked(True)
    p.hide_colors_chip.toggled.emit(True)
    assert layer.settings.get("shading") is False
    assert p.shading_note.isVisible() and "draws nothing" in p.shading_note.text()
    p.hatch_chip.click()
    assert "Hatching only" in p.shading_note.text(), p.shading_note.text()
    assert p.hatch_cvd.text() == "" or not p.hatch_cvd.isVisible()
    p._set("shading", True)
    assert not p.hide_colors_chip.isChecked() and not p.shading_note.isVisible()
# The look in the card itself: pattern, color, density and width (⚙ Hatching too).
layer = dm.LayerSpec(name="L", variable="t", plot_type="filled")
p = lp.LayerPanel(layer, "label", data=None)
assert p.hide_colors_chip.text() == "Hide colormap"
assert not p.hatch_look.isEnabled(), "greyed while hatching is off"
p.hatch_chip.click()
assert p.hatch_look.isEnabled()
p.hatch_pattern.changed.emit("x")
p.hatch_density.committed.emit(5.0)
p.hatch_width.committed.emit(1.6)
assert (layer.settings["hatch_pattern"], layer.settings["hatch_density"],
        layer.settings["hatch_width"]) == ("x", 5, 1.6)
p.hatch_face_swatch.clicked  # (the shade's chip in the card)
p._set("hatch_face", "#FF0000")
assert p.hatch_face_alpha.isEnabled(), "the shade's opacity, with a shade"
p.hatch_face_alpha.committed.emit(0.5)
assert layer.settings["hatch_face_alpha"] == 0.5
assert not p.hatch_style_btn.isVisible(), "⚙ Hatching hidden: all of it is in the card"
print("HATCH UI OK")
