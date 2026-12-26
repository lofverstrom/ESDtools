"""Check, with the real Cartopy, that longitude labels show on both edges of a
Plate Carrée map centred on -180, 0 and 180 (and Mercator on 180):

    python tests/manual/check_edge_labels.py

Draws each map exactly as Plot Studio's Plot page does (the map code from
maps/codegen.py), prints the longitude labels it made with where they sit
(0 = left edge, 1 = right edge), and saves edge_labels_<name>.png beside
this script to look at.
"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "..", "src"))

import matplotlib  # noqa: E402

matplotlib.use("Agg")
from matplotlib.backends.backend_agg import FigureCanvasAgg  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from esdtools.core import map_bridge as mb  # noqa: E402

pj, cg = mb.load()
ok = True
for key, lon_0 in (("PlateCarree", -180.0), ("PlateCarree", 180.0), ("PlateCarree", 0.0),
                   ("Mercator", 180.0)):
    state = cg.default_state(key)
    state["params"]["central_longitude"] = lon_0
    state["content"]["gridlines"] = True
    state["content"]["labels"] = True
    state = cg.normalize(state)
    crs = pj.build(state["projection"], state["params"])
    fig = Figure(figsize=(10, 5.5), dpi=100)
    FigureCanvasAgg(fig)
    ax = fig.add_axes([0.08, 0.1, 0.84, 0.8], projection=crs)
    ns = cg.exec_namespace(state)
    ns["ax"] = ax
    exec(compile("\n".join(cg.body_lines(state, crs, "ax")), "<map>", "exec"), ns)  # noqa: S102
    fig.canvas.draw()
    x0, x1 = crs.x_limits
    labels = sorted((round((t.xy[0] - x0) / (x1 - x0), 3), t.xy[1], t.get_text())
                    for t in ax.texts if t.get_text().endswith(("°", "°E", "°W")))
    edge = [lab for lab in labels if lab[0] in (0.0, 1.0)]
    left = {lab[2] for lab in edge if lab[0] == 0.0}
    right = {lab[2] for lab in edge if lab[0] == 1.0}
    good = bool(left) and left == right
    ok = ok and good
    name = f"{key}_{int(lon_0)}"
    fig.savefig(os.path.join(HERE, f"edge_labels_{name}.png"))
    print(f"{'ok  ' if good else 'FAIL'} {name:18s} left edge {sorted(left)}  "
          f"right edge {sorted(right)}  ({len(labels)} longitude labels)")
print("both edges labeled on every map" if ok else "SOME EDGES MISSING")
sys.exit(0 if ok else 1)
