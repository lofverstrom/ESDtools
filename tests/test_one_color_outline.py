"""One color for a filled or gridded layer, a line along the data's outer
edge (render/outline.py), colorbar ticks at every level ("levels"), and
all three in the exported scripts. On test_speed's stand-ins for Cartopy."""
from __future__ import annotations

import copy
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_figure_code as TF  # noqa: E402
import test_speed as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import map_bridge as mb  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402
from esdtools.render import outline as OL  # noqa: E402


# -- the outline -------------------------------------------------------------------------
def test_edge_segments_follow_the_data_not_every_cell():
    lon = np.array([0.0, 10.0, 20.0, 30.0])
    lat = np.array([0.0, 10.0, 20.0])
    z = np.full((3, 4), np.nan)
    z[1, 1:3] = 1.0                            # a 1 x 2 block of land
    segs = OL.edge_segments(lon, lat, z)
    assert len(segs) == 6, len(segs)          # 2 + 2 long sides, 1 + 1 short
    pts = {tuple(np.round(p, 6)) for s in segs for p in s}
    assert pts == {(5.0, 5.0), (15.0, 5.0), (25.0, 5.0), (5.0, 15.0), (15.0, 15.0),
                   (25.0, 15.0)}, pts
    # No side inside the block: the two land cells share no line.
    assert not any(np.allclose(s, [[15, 5], [15, 15]]) for s in segs)
    # Corners halfway between centres, half a step beyond the ends.
    lon_c, lat_c = OL.outline_corners(lon, lat)
    assert lon_c[0].tolist() == [-5, 5, 15, 25, 35] and lat_c[:, 0].tolist() == [-5, 5, 15, 25]


def test_edge_segments_round_the_earth_and_curvilinear():
    lon = np.arange(0.0, 360.0, 90.0)
    lat = np.array([0.0])
    z = np.array([[1.0, np.nan, np.nan, np.nan]])
    assert len(OL.edge_segments(lon, lat, z)) == 1
    assert len(OL.edge_segments(lon, lat, z, cyclic=True)) == 2, "and across 360°"
    # A curvilinear grid across the date line: corners not averaged to 0°.
    lat2, lon2 = np.meshgrid([60.0, 61.0, 62.0], [178.0, 179.0, -180.0, -179.0], indexing="ij")
    lon_c, _lat_c = OL.outline_corners(lon2, lat2)
    assert np.allclose(np.diff(lon_c, axis=1), 1.0), lon_c


def test_outline_drops_sides_past_a_pole_and_strays():
    """A grid ending just short of the pole: its extrapolated corners go
    past 90°, and a side from one would run to the pole (the line from
    Greenland to the North Pole); such sides, and far too long ones, go."""
    lon = np.arange(0.5, 360.0, 1.0)
    lat = np.array([88.0, 89.5])                 # corners at 87.25 .. 90.25
    z = np.ones((2, lon.size))
    z[:, 100:] = np.nan
    segs = OL.edge_segments(lon, lat, z)
    assert len(segs) and np.abs(segs[..., 1]).max() <= 90.0
    stray = np.array([[[0.0, 0.0], [0.0, 0.5]]] * 10 + [[[0.0, 0.0], [90.0, 60.0]]])
    assert len(OL._plausible(stray)) == 10


def test_outline_turns_0_to_360_longitudes_for_other_maps():
    """Sides at longitudes past 180 (a grid stored 0..360: the Americas) are
    brought to -180..180 before going to another projection."""
    seen = {}

    class Proj:
        x_limits = (-1e7, 1e7)

        def transform_points(self, _src, x, y):
            seen["lon"] = np.asarray(x)
            return np.stack([x * 1e4, y * 1e4, 0 * x], -1)

    class Ax:
        projection = Proj()

        def add_collection(self, c):
            seen["lines"] = c

    import types
    fake = types.ModuleType("cartopy")
    fake.crs = types.SimpleNamespace(PlateCarree=lambda: None)
    real = sys.modules.get("cartopy"), sys.modules.get("cartopy.crs")
    sys.modules["cartopy"], sys.modules["cartopy.crs"] = fake, fake.crs
    try:
        lon = np.arange(240.5, 300.0, 1.0)       # the Americas, 0..360 style
        lat = np.arange(-10.5, 10.0, 1.0)
        z = np.ones((lat.size, lon.size))
        z[:, :20] = np.nan
        OL.draw_outline(Ax(), lon, lat, z)
    finally:
        for name, mod in zip(("cartopy", "cartopy.crs"), real, strict=True):
            if mod is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = mod
    assert seen["lon"].max() <= 180.0 and seen["lon"].min() >= -180.0
    assert np.allclose(seen["lon"], 260.0 - 360.0)
    assert len(seen["lines"].get_segments()) == lat.size


@TS.with_fakes
def test_outline_and_one_color_drawn_and_recorded():
    layers = TS._layers()
    grid = copy.copy(layers[2])                # gridded
    z = grid.z.copy()
    z[z < 10] = np.nan                         # "land" only
    grid.z = z
    grid.settings = mr.settings_for("gridded", dict(grid.settings, one_color="#888888", edge_color="#000000",
                         edge_width=1.5))
    log = mr.record_figure(TS.STATE, [grid], 700, 420, 100.0, {"thin": False})
    calls = {r["call"]: r for r in log}
    g = calls["gridded"]
    assert list(g["cmap"].colors) == ["#888888"] and len(g["norm"].boundaries) == 2
    assert not g.get("bar"), "one color: no colorbar"
    out = calls["outline"]
    assert out["color"] == "#000000" and out["width"] == 1.5
    fig = mr.build_figure(TS.STATE, [grid], 700, 420, 100.0, {"thin": False})
    from matplotlib.collections import LineCollection
    lines = [c for ax in fig.axes for c in ax.collections if isinstance(c, LineCollection)]
    assert lines and len(lines[0].get_segments()) > 10
    # A filled layer in one color: two levels, the same color below and above.
    filled = copy.copy(layers[0])
    filled.settings = mr.settings_for("filled", dict(filled.settings, one_color="#336699"))
    log = mr.record_figure(TS.STATE, [filled], 700, 420, 100.0, {"thin": False})
    f = next(r for r in log if r["call"] == "filled")
    assert len(f["levels"]) == 2 and f["extend"] == "both"
    assert np.allclose(f["cmap"].get_under(), f["cmap"].get_over())


# -- ticks at every level -----------------------------------------------------------------
def test_ticks_at_every_level():
    assert mr.ticks_at_levels("levels") and mr.ticks_at_levels(" All ")
    assert mr.ticks_at_levels("every level") and not mr.ticks_at_levels("0:5:50")
    lv = np.array([0.0, 5.0, 10.0])
    assert mr.typed_ticks({"cbar_ticks": "levels"}, lv).tolist() == [0.0, 5.0, 10.0]
    assert mr.typed_ticks({"cbar_ticks": "levels"}) is None
    assert mr.typed_ticks({"cbar_ticks": "1, 2"}, lv).tolist() == [1.0, 2.0]


@TS.with_fakes
def test_ticks_at_every_level_drawn():
    a = TS._layers()[0]
    a.settings = mr.settings_for("filled", dict(a.settings, cbar_ticks="levels"))
    log = mr.record_figure(TS.STATE, [a], 700, 420, 100.0, {"thin": False})
    f = next(r for r in log if r["call"] == "filled")
    assert f["bar"]["ticks"] is not None
    assert np.allclose(f["bar"]["ticks"], f["levels"]), (f["bar"]["ticks"], f["levels"])


# -- in the scripts ------------------------------------------------------------------------
@TS.with_fakes
def test_scripts_draw_one_color_and_the_outline(tmp_path):
    from esdtools.core import plot_state
    from esdtools.export import export_code, simple_code
    pj, cg = mb._modules
    cg.script = TF._fake_map_script
    grid = copy.copy(TS._layers()[2])
    grid.index = 0
    z = grid.z.copy()
    z[z < 10] = np.nan
    grid.z = z
    grid.settings = mr.settings_for("gridded", dict(grid.settings, one_color="#888888", edge_color="#000000",
                         edge_width=1.5))
    spec = dm.LayerSpec(name="Land", plot_type="gridded", path="/data/t.nc", variable="tas")
    doc = plot_state.make([spec], dict(TS.STATE), {}, str(tmp_path / "p.py"), "t")
    adv = export_code.script(dict(TS.STATE), [spec], [grid], {"thin": False}, TF._store(), doc,
                             8, 5, "t")
    simple = simple_code.script(dict(TS.STATE), [spec], [grid], {"thin": False}, TF._store(),
                                8, 5, "t")
    for text in (adv, simple):
        compile(text, "<script>", "exec")
        assert "draw_outline(ax, lon, lat, z, color='#000000', linewidth=1.5" in text
        assert "def edge_segments(" in text and "def outline_corners(" in text
        assert "#888888" in text and "plt.colorbar" not in text and "fig.colorbar" not in text
    assert "mcolors.ListedColormap(['#888888'])" in simple
    # The advanced one runs, outline and all.
    ns, fig = TF._run_script(adv, [grid])
    from matplotlib.collections import LineCollection
    assert any(isinstance(c, LineCollection) for ax in fig.axes for c in ax.collections)


def test_one_color_changes_the_layout():
    """With One color the layer has no colorbar, so the cached layout (the
    room kept for colorbars) must be made again."""
    from esdtools.render import layered
    a = TS._layers()[0]
    before = layered._geometry_key(TS.STATE, [a], 700, 420, 100.0, {})
    b = copy.copy(a)
    b.settings = mr.settings_for("filled", dict(a.settings, one_color="#888888"))
    assert layered._geometry_key(TS.STATE, [b], 700, 420, 100.0, {}) != before


def test_script_helpers_never_share_a_name():
    """Every block of helpers a script may carry (mesh.py, its glue, the
    outline, the readers' pre-processing, the colormap and hatch helpers)
    defines each top-level name once: two cell_corners (mesh.py's and the
    outline's) made the outline call the wrong one."""
    import ast
    import inspect
    from esdtools.export import export_code as X
    blocks = {"mesh": X._mesh_source(), "glue": X.MESH_GLUE_SRC,
              "banded": X.BANDED_SRC, "midpoint": X.MIDPOINT_SRC,
              "outline": "\n".join(X.outline_helpers()),
              "loaders": "\n".join(X.loader_helpers({"banded", "area"}))}
    for name, value in vars(X).items():
        if name.endswith("_SRC") and isinstance(value, str) and name not in (
                "BANDED_SRC", "MIDPOINT_SRC", "MESH_GLUE_SRC"):
            blocks[name] = value
    for name in ("hatch_helpers", "colormap_helpers", "shape_helpers"):
        fn = getattr(X, name, None)
        if callable(fn) and not inspect.signature(fn).parameters:
            blocks[name] = "\n".join(fn())
    seen = {}
    for block, src in blocks.items():
        tree = ast.parse(inspect.cleandoc(src) if src.startswith((" ", "\n")) else src)
        for node in tree.body:
            if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                assert node.name not in seen, (node.name, seen.get(node.name), block)
                seen[node.name] = block
    assert "outline_corners" in seen and "cell_corners" in seen
