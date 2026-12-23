"""Pre-processing steps register themselves: a step added from outside gets its
settings into every layer's processing, runs on the data, writes its lines in
an exported script, and gets a card on the Pre-process page."""
import os
import sys
import types

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

import numpy as np  # noqa: E402

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import preprocess as P  # noqa: E402
from esdtools.core import steps  # noqa: E402

print("built in:", [s.key for s in steps.all_steps()])
assert [s.key for s in steps.all_steps()] == ["calendar", "coords", "coords_pick", "averages", "units", "mask_values", "mask_region",
                                              "mask_variable", "mask_layer", "anomaly", "dims"]
assert not steps.problems()


def clip_apply(s, p):
    s.z = np.minimum(s.z, float(p["clip_at"]))
    s.done.append(f"clipped at {p['clip_at']:g}")


def clip_code(c, p):
    return [f"    {t} = np.minimum({t}, {c.num(p['clip_at'])})   # clipped" for t in c.targets]


steps.register(steps.Step(
    key="clip", title="Clip", card="clip", stage="values", order=50,
    defaults={"clip_at": None, "clip_mode": "hard", "clip_on": False},
    description="Values above a limit are set to the limit.",
    active=lambda p: p.get("clip_at") is not None,
    apply=clip_apply, code=clip_code,
    fields=[steps.Field("clip_at", "Clip at"),
            steps.Field("clip_mode", "Mode", "choice", {"hard": "Hard", "soft": "Soft"}),
            steps.Field("clip_on", "On", "switch")]))
try:
    steps.register(steps.Step(key="dup", title="x", card="x", stage="values", order=1,
                              defaults={"anomaly": "x"}, description="", active=bool))
    raise SystemExit("a setting of another step was taken")
except ValueError as exc:
    print("refused:", exc)

# Its settings are every layer's now, and it runs after the units.
assert P.settings({"clip_at": 2.0})["clip_at"] == 2.0 and "clip" in P.GROUPS
z = np.array([[270.0, 280.0], [290.0, 300.0]])
out, label, done, problem = P.apply(z, np.array([0.0, 10.0]), np.array([0.0, 10.0]), "K",
                                    {"unit_to": "degC", "clip_at": 20.0})
print("applied:", out.tolist(), label, "|", done)
assert np.allclose(out, [[-3.15, 6.85], [16.85, 20.0]]) and done.endswith("clipped at 20")
assert P.is_active({"clip_at": 1.0}) and not P.is_active({})

# ... in the exported script,
from esdtools.export import export_code  # noqa: E402
var = dm.VarInfo(name="tas", units="K", dims=("time", "lat", "lon"), shape=(3, 2, 2),
                 time_dim="time", y_dim="lat", x_dim="lon", lat_name="lat", lon_name="lon",
                 plottable=True)
store = types.SimpleNamespace(open=lambda path: types.SimpleNamespace(
    variables={"tas": var}, dataset={}))
spec = dm.LayerSpec(path="/x/a.nc", variable="tas", processing={"clip_at": 20.0,
                                                                 "anomaly": "zonal"})
lines = export_code._layer_loader(1, spec, store, set())
print("\n".join(lines[-4:]))
i_clip = next(i for i, x in enumerate(lines) if "# clipped" in x)
i_anom = next(i for i, x in enumerate(lines) if "zonal anomaly" in x)
assert i_clip < i_anom, "in the order they run"

# ... and on the Pre-process page, a card of its own.
from esdtools.app import preprocess_page  # noqa: E402
page = preprocess_page.PreprocessPage(dm.DatasetStore())
print("step widgets:", sorted(page._step_widgets))
assert sorted(page._step_widgets) == ["clip_at", "clip_mode", "clip_on", "coords_radians"]
layer = dm.LayerSpec(path="/x/a.nc", variable="tas")
page.layers, page.index = [layer], 0
f, edit = page._step_widgets["clip_at"]
edit.setText("5")
page._on_step_text("clip_at", edit, "number")
page._step_widgets["clip_mode"][1].changed.emit("soft")
print("processing:", layer.processing)
assert layer.processing == {"clip_at": 5.0, "clip_mode": "soft"}
page._reset_group("clip")
assert layer.processing == {}, layer.processing
steps.unregister("clip")
assert "clip_at" not in P.settings({})
print("STEPS OK")
