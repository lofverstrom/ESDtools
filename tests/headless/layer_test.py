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
def walk(layout, out):
    for i in range(layout.count()):
        it = layout.itemAt(i)
        if it.widget() is not None:
            out.append(it.widget()); lay = it.widget().layout()
            if lay is not None: walk(lay, out)
        elif it.layout() is not None: walk(it.layout(), out)
    return out
for kind in ("vector", "filled", "gridded"):
    layer = dm.LayerSpec(name="L", variable="u", plot_type=kind, v_variable="v" if kind == "vector" else "")
    d = types.SimpleNamespace(u=np.ones((3, 3)), v=np.ones((3, 3)), units="m/s", z=np.arange(9.).reshape(3, 3), whole=None, kind=kind, grid="regular")
    p = lp.LayerPanel(layer, "label", data=d if kind == "vector" else None)
    print(kind, "built")
    if kind == "vector":
        p.edge_width.setText("1.5"); p.edge_width._commit(); print(" edge width:", layer.settings.get("edge_width"))
        p.key_size.setText("11"); p.key_size._commit(); print(" key size:", layer.settings.get("key_size"))
        p.key_y.setText("1.07"); p.key_y._commit(); print(" key:", layer.settings.get("key_pos"), layer.settings.get("key_y"))
    else:
        p.tick_dir._buttons[2][0].click(); print(" dir:", layer.settings.get("cbar_tick_dir"), "note:", p.tick_adv_note.text())
        p.tick_adv_btn.click(); dlg = p._tick_dialog
        dlg.labels.setPlainText("0 = dry, 10 = wet"); dlg._apply_labels()
        dlg.rotation.slider.setValue(750); dlg.rotation.slider.sliderReleased.emit()
        dlg.minor._buttons[2][0].click(); dlg.minor_n.setText("3"); dlg.minor_n._commit()
        dlg.tick_length.setText("6"); dlg.tick_length._commit()
        print(" settings:", {k: v for k, v in layer.settings.items() if k.startswith(("cbar_tick", "cbar_minor"))})
        print(" note:", p.tick_adv_note.text(), "| ticks field enabled:", p.ticks_edit.isEnabled())
        dlg.labels.setPlainText("x=1"); dlg._apply_labels(); print(" bad labels:", dlg.labels_error.text())
        dlg._reset(); print(" after reset:", layer.settings.get("cbar_tick_labels"), layer.settings.get("cbar_minor"))
        print(" marks:", mr.tick_marks(mr.settings_for(kind, layer.settings)))

# Load Colormap: a script exported from Colormap Studio, and a project.
import json, tempfile  # noqa: E401,E402
tmp = tempfile.mkdtemp()
script = os.path.join(tmp, "warm.py")
with open(script, "w") as fh:
    fh.write('warm_colors = [\n    "#112233",\n    "#AABBCC",\n]\n')
layer = dm.LayerSpec(name="L", variable="t", plot_type="filled")
p = lp.LayerPanel(layer, "label", data=None)
assert p.load_colormap_file(script)
assert layer.settings["cmap"]["name"] == "warm" and layer.settings["cmap"]["colors"] == ["#112233", "#AABBCC"]
proj = os.path.join(tmp, "p.json")
with open(proj, "w") as fh:
    json.dump({"format": "colormap-studio", "name": "mine", "colors": ["#000000", "#FFFFFF"],
               "tabs": {"splice": {}}}, fh)
assert p.load_colormap_file(proj) and p.studio_project()["name"] == "mine"
bad = os.path.join(tmp, "bad.txt")
with open(bad, "w") as fh:
    fh.write("nothing here")
assert not p.load_colormap_file(bad) and "Couldn't load" in p.custom_note.text()
print(" load colormap: OK")
print("LAYER TESTS PASSED")
