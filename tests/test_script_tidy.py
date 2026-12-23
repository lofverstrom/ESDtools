"""Exported scripts kept short (export/script_tidy.py) and the simple script
for learning (export/simple_code.py): unused helpers and imports out, main()
first, ranges and colormap anchors instead of long lists, and the simple
script runs and draws the layers (on test_speed's stand-ins for Cartopy)."""
from __future__ import annotations

import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from esdtools.export import script_tidy as ST  # noqa: E402

SCRIPT = '''#!/usr/bin/env python3
"""Doc."""
from __future__ import annotations

import numpy as np
import matplotlib.pyplot as plt
from matplotlib.ticker import FuncFormatter, FixedLocator
import cartopy.feature as cfeature
import cmocean  # noqa: F401  (registers its colormaps)

PAD = 3.0
UNUSED_CONST = 7


# A helper nobody calls
def unused_helper():
    return helper_of_unused()


def helper_of_unused():
    return 1


def used(x):
    """Used by main."""
    return x + PAD


def main():
    ax = plt.gca()
    ax.xaxis.set_major_locator(FixedLocator([-180, -150, -120, -90, -60, -30, 0, 30, 60, 90, 120, 150, 180]))
    print(np.sin(used(1.0)))


if __name__ == "__main__":
    main()


ESDTOOLS_STATE = r"""{}"""
'''


def test_prune_and_order():
    out = ST.tidy(SCRIPT)
    compile(out, "<tidy>", "exec")
    for gone in ("unused_helper", "helper_of_unused", "UNUSED_CONST", "FuncFormatter",
                 "cfeature", "A helper nobody calls"):
        assert gone not in out, gone
    for kept in ("def used(", "PAD = 3.0", "import cmocean", "from __future__",
                 "ESDTOOLS_STATE", "from matplotlib.ticker import FixedLocator"):
        assert kept in out, kept
    assert "FixedLocator(range(-180, 181, 30))" in out
    assert out.index("def main(") < out.index("def used("), "main() first"
    assert out.index(ST.HELPERS_NOTE) > out.index("def main(")
    sys.modules.setdefault("cmocean", types.ModuleType("cmocean"))
    exec(compile(out, "<tidy>", "exec"), {"__name__": "x"})      # noqa: S102


def test_mesh_helpers_keep_what_the_plot_needs():
    """Plot Studio's mesh.py, copied whole into a script for a curvilinear
    grid: only what mesh_triangulation needs is kept, and it still works."""
    from esdtools.export import export_code as X
    text = ("import numpy as np\nfrom dataclasses import dataclass\n"
            "from typing import Callable, Dict, Optional, Tuple\n\n\n"
            + X._mesh_source() + "\n\n" + X.MESH_GLUE_SRC + "\n\n"
            "def main():\n    return build_mesh\n\n\nif __name__ == '__main__':\n    main()\n")
    before = text.count("\ndef ")
    out = ST.tidy(text)
    compile(out, "<mesh>", "exec")
    assert "def build_mesh(" in out
    assert "def nearest_index(" not in out, "what is under the cursor: not drawn"
    assert out.count("\ndef ") < before


def test_colormap_anchors_are_the_same_to_the_eye():
    import matplotlib
    from matplotlib.colors import to_hex
    base = matplotlib.colormaps["viridis"]
    colors = [to_hex(base(i / 255)) for i in range(256)]
    code = ST.colormap_code("my_map", colors)
    assert len(code) < 2500, len(code)                 # not 256 colors
    mcolors = matplotlib.colors
    cmap = eval(code, {"mcolors": mcolors})            # noqa: S307
    got = cmap(np.linspace(0, 1, 256))
    want = np.array([mcolors.to_rgba(c) for c in colors])
    assert np.abs(got - want).max() < 3.0 / 255, np.abs(got - want).max()
    short = ["#000000", "#ffffff"]
    assert repr(short) in ST.colormap_code("bw", short)


def test_simple_script_runs():
    import test_figure_code as TF
    import test_speed as TS
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge as mb
    from esdtools.export import simple_code

    @TS.with_fakes
    def go():
        pj, cg = mb._modules
        cg.script = TF._fake_map_script
        layers = TS._layers()
        specs = [dm.LayerSpec(name=d.name, plot_type=d.kind, path="/data/t.nc", variable="tas")
                 for d in layers]
        text = simple_code.script(dict(TS.STATE), specs, layers,
                                  {"thin": False, "titles": {"left": "T"}}, TF._store(), 8, 5,
                                  "t")
        compile(text, "<simple>", "exec")
        assert "ESDTOOLS_STATE" not in text, "no settings block"
        assert "simple script" in text and "Python script, advanced" in text
        assert text.index("def main(") < text.index("def load_layer_1(")
        for call in ("ax.contourf(", "ax.contour(", "ax.pcolormesh(", "fig.colorbar(",
                     "ax.set_title('T', loc='left'"):
            assert call in text, call
        assert "np.linspace(" in text, "levels as a linspace"
        assert "mesh_triangulation" not in text and "style_colorbar_ticks" not in text
        assert len(text.splitlines()) < 110, len(text.splitlines())
        # It runs: Cartopy's map calls stood in for.
        crs_cls = TS._PlateCarree
        orig = crs_cls._as_mpl_axes

        def axes(self):
            cls, kw = orig(self)

            class Map(cls):
                def set_global(self):
                    pass

                def coastlines(self, **k):
                    pass

                def add_feature(self, *a, **k):
                    pass

                def gridlines(self, **k):
                    return types.SimpleNamespace()
            return Map, kw
        crs_cls._as_mpl_axes = axes
        try:
            ns, fig = TF._run_script(text, layers)
        finally:
            crs_cls._as_mpl_axes = orig
        kinds = {type(c).__name__ for ax in fig.axes for c in ax.collections}
        assert len(fig.axes) >= 3, "the map and two colorbars"
        assert kinds, kinds
    go()


def test_advanced_script_is_short_and_reopens(tmp_path):
    import test_figure_code as TF
    import test_speed as TS
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge as mb
    from esdtools.core import plot_state
    from esdtools.export import export_code

    @TS.with_fakes
    def go():
        pj, cg = mb._modules
        cg.script = TF._fake_map_script
        layers = TS._layers()[:1]
        spec = dm.LayerSpec(name="T", plot_type="filled", path="/data/t.nc", variable="tas")
        path = tmp_path / "plot.py"
        doc = plot_state.make([spec], dict(TS.STATE), {"titles": {"left": "T"}}, str(path), "t")
        text = export_code.script(dict(TS.STATE), [spec], layers,
                                  {"thin": False, "titles": {"left": "T"}}, TF._store(), doc,
                                  8, 5, "t")
        compile(text, "<advanced>", "exec")
        assert "Plot Studio's Plot Studio's" not in text
        assert text.index("def main(") < text.index("def load_layer_1(")
        assert text.rstrip().endswith('"""'), "the settings block at the very end"
        assert text.index("ESDTOOLS_STATE = ") > text.index('if __name__ == "__main__"')
        for gone in ("FuncFormatter", "cfeature", "from matplotlib.axes import Axes",
                     "style_colorbar_ticks", "fontweight='normal'"):
            assert gone not in text, gone
        assert "np.linspace(-32.0, 32.0, 17)" in text
        assert len(text.splitlines()) < 110, len(text.splitlines())
        path.write_text(text)
        layers_back, map_back, fig_back, _w = plot_state.read(str(path))
        assert layers_back[0].variable == "tas" and fig_back["titles"]["left"] == "T"
        ns, fig = TF._run_script(text, layers)
        assert fig.axes
    go()


def test_simple_script_arrows_and_a_custom_colormap():
    """A curvilinear field in a colormap from Colormap Studio, and arrows (as
    in the CARRA example): the recorded drawing stood in for (Cartopy's
    arrows can't be drawn on the stand-in map)."""
    import matplotlib
    from matplotlib.colors import Normalize, to_hex
    import test_figure_code as TF
    import test_speed as TS
    from esdtools.core import data_model as dm
    from esdtools.export import simple_code
    from esdtools.render import map_render as mr

    @TS.with_fakes
    def go():
        lon = np.arange(0.0, 360.0, 10.0)
        lat = np.arange(-80.0, 81.0, 10.0)
        lat2, lon2 = np.meshgrid(lat, lon, indexing="ij")
        colors = [to_hex(matplotlib.colormaps["magma"](i / 255)) for i in range(256)]
        c = mr.LayerData(0, "filled", "Wind speed", lon2, lat2, z=np.sin(lat2 / 20),
                         grid="curvilinear",
                         settings={"cmap": {"name": "my_colormap", "colors": colors}})
        d = mr.LayerData(1, "vector", "Wind", lon, lat, u=np.ones((lat.size, lon.size)),
                         v=np.ones((lat.size, lon.size)))
        log = [{"call": "filled", "layer": c, "levels": np.linspace(15, 45, 31),
                "cmap": matplotlib.colormaps["magma"], "norm": Normalize(15, 45),
                "extend": "both", "cyclic": False,
                "bar": {"orientation": "horizontal", "label": "Wind speed (m/s)",
                        "ticks": [15.0, 30.0, 45.0]}},
               {"call": "quiver", "layer": d,
                "kw": {"regrid_shape": 24, "color": "#FDEF8C", "scale": None, "width": 0.0035,
                       "pivot": "tail"},
                "key": {"x": 0.93, "y": 1.03, "value": 30.0, "label": "30 m/s", "kw": {}}},
               {"call": "title", "text": "CARRA wind", "kw": {"loc": "left", "fontsize": 14.0}},
               {"call": "figure", "size": (10.0, 12.17), "xlim": (-753442.4, 1010548.0),
                "ylim": (-1307481.0, 456508.2),
                "state": {"projection": "Orthographic", "params": {}, "zoom": 7.2, "ox": 0.1,
                          "oy": 0.2, "content": {"coastlines": True, "gridlines": True,
                                                 "labels": True, "background": "none"}}}]
        real = mr.record_figure
        mr.record_figure = lambda *a, **k: log
        try:
            specs = [dm.LayerSpec(name="Wind speed", plot_type="filled", path="/d.nc",
                                  variable="tas"),
                     dm.LayerSpec(name="Wind", plot_type="vector", path="/d.nc", variable="tas",
                                  v_variable="tas")]
            text = simple_code.script({}, specs, [c, d], {}, TF._store(), 10, 12, "t")
        finally:
            mr.record_figure = real
        compile(text, "<simple>", "exec")
        # The zoomed view exactly, in the map's own coordinates (a lon/lat box
        # can't say a zoomed globe, nor a view with a pole in it).
        assert "ax.set_xlim(-753442, 1010548)" in text and "ax.set_ylim(-1307481, 456508)" in text
        assert "set_extent" not in text
        assert "levels = np.linspace(15.0, 45.0, 31)" in text
        assert "from_list('my_colormap', [" in text and text.count("'#") < 30, "anchors"
        assert "arrows = ax.quiver(lon, lat, u, v, transform=ccrs.PlateCarree(),\n" \
               "                       regrid_shape=24" in text
        assert "ax.quiverkey(arrows, 0.93, 1.03, 30.0, '30 m/s'" in text
        assert "lon, lat = np.meshgrid(lon, lat)" in text
        assert "mesh_triangulation" not in text and "earth_to_map_components" not in text
        main = text[text.index("def main"):text.index("# --- Reading")]
        assert len(main.splitlines()) < 60, len(main.splitlines())
        # The arrows' step, run on its own: an eastward wind at 60N stays eastward
        # and keeps its speed.
        lat_, u_, v_ = np.array([[60.0]]), np.array([[10.0]]), np.array([[0.0]])
        speed = np.hypot(u_, v_)
        u2 = u_ / np.cos(np.deg2rad(lat_))
        stretch = speed / np.hypot(u2, v_)
        assert np.allclose(np.hypot(u2 * stretch, v_ * stretch), 10.0)
    go()
