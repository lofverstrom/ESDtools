"""The Missing data color over the map (render/fields.missing_fills_map), marked latitude/longitude lines
(maps/codegen.marked_lines), and shapes round a pole drawn without a line
out to the pole (maps/shapes.draw_shape)."""
from __future__ import annotations

import copy
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))



# -- missing data, outside the grid too ------------------------------------------------
def test_missing_color_fills_the_map_under_the_layer(tmp_path):
    """The Missing data color is painted over the whole map just under an
    opaque layer: it shows at missing cells and beyond the grid alike (the
    Outside grid setting it replaced)."""
    import test_figure_code as TF
    import test_speed as TS
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge as mb
    from esdtools.core import plot_state
    from esdtools.export import export_code, simple_code
    from esdtools.render import fields as FL
    from esdtools.render import map_render as mr

    @TS.with_fakes
    def go():
        pj, cg = mb._modules
        cg.script = TF._fake_map_script
        grid = copy.copy(TS._layers()[2])
        grid.index = 0
        keep = np.abs(grid.lat) < 60
        grid.lat = grid.lat[keep]                     # a grid that stops at 60°
        grid.z = grid.z[keep]
        grid.settings = mr.settings_for("gridded", dict(grid.settings, missing_color="#AAAAAA",
                                                          alpha=1.0))
        assert FL.missing_fills_map(grid)
        log = mr.record_figure(TS.STATE, [grid], 700, 420, 100.0, {"thin": False})
        rec = next(r for r in log if r["call"] == "missing_under")
        mesh = next(r for r in log if r.get("layer") is grid and r["call"] != "missing_under")
        assert rec["color"] == "#AAAAAA" and rec["zorder"] < mesh.get("zorder", 99)
        fig = mr.build_figure(TS.STATE, [grid], 700, 420, 100.0, {"thin": False})
        rects = [p for ax in fig.axes for p in ax.patches
                 if type(p).__name__ == "Rectangle" and getattr(p, "get_width", lambda: 0)() == 1.0]
        assert rects and rects[0].get_facecolor()[:3] == (2 / 3, 2 / 3, 2 / 3)
        spec = dm.LayerSpec(name="Ocean", plot_type="gridded", path="/data/t.nc",
                            variable="tas")
        doc = plot_state.make([spec], dict(TS.STATE), {}, str(tmp_path / "p.py"), "t")
        for text in (export_code.script(dict(TS.STATE), [spec], [grid], {"thin": False},
                                        TF._store(), doc, 8, 5, "t"),
                     simple_code.script(dict(TS.STATE), [spec], [grid], {"thin": False},
                                        TF._store(), 8, 5, "t")):
            compile(text, "<script>", "exec")
            assert "ax.add_patch(plt.Rectangle((0, 0), 1, 1, transform=ax.transAxes" in text
            assert "'#AAAAAA'" in text and "outside" not in text.lower().replace(
                "outside esdtools", "")
        # Not under a see-through layer (it would tint the data), and not by default.
        grid.settings = dict(grid.settings, alpha=0.5)
        assert not FL.missing_fills_map(grid)
        log = mr.record_figure(TS.STATE, [grid], 700, 420, 100.0, {"thin": False})
        assert not any(r["call"] == "missing_under" for r in log)
        grid.settings = mr.settings_for("gridded", {})
        assert grid.settings["missing_color"] is None and not FL.missing_fills_map(grid)
    go()


# -- marked lines --------------------------------------------------------------------------
def test_marked_lines():
    from esdtools.maps import codegen as cg
    c = cg.default_content()
    c["grid"] = dict(c["grid"], marked=[
        {"axis": "lat", "value": 66.56}, {"axis": "lon", "value": 190, "color": "#00aa00",
                                          "width": 99, "style": "--"},
        {"axis": "x", "value": 1}, {"axis": "lat", "value": "nope"}])
    got = cg.grid_spec(c)["marked"]
    assert len(got) == 2
    assert got[1] == {"axis": "lon", "value": -170.0, "color": "#00AA00",
                      "width": cg.LINE_WIDTH_MAX, "style": "--", "on": True}
    assert cg.marked_name(got[0]) == "Arctic Circle" and cg.marked_name(got[1]) == "170°W"
    assert cg.marked_name({"axis": "lat", "value": -40.0}) == "40°S"
    code = cg.marked_line_code(got[0])
    # A geometry (projected and cut by Cartopy), not ax.plot (a jagged polygon
    # on an orthographic map): points a degree apart along the parallel.
    assert code[1].startswith("ax.add_geometries([LineString([(x, 66.56) for x in "
                              "range(-180, 181)])], ccrs.PlateCarree(), "), code
    assert "range(-90, 91)" in cg.marked_line_code(got[1])[1]
    pts = eval(code[1].split("LineString(")[1].split(")], ccrs")[0])   # noqa: S307
    assert len(pts) == 361 and pts[0] == (-180, 66.56) and pts[-1] == (180, 66.56)
    # Kept through a whole map state, and drawn whether gridlines are on or not.
    st = cg.normalize({"projection": "PlateCarree", "content": c})
    assert st["content"]["grid"]["marked"] == got
    assert cg.marked_lines(None) == [] and len(cg.marked_lines(
        [{"axis": "lat", "value": 1}] * 50)) == cg.MAX_MARKED


def test_marked_lines_switched_off_are_kept_not_drawn():
    from esdtools.maps import codegen as cg
    c = cg.default_content()
    c["grid"] = dict(c["grid"], marked=[{"axis": "lat", "value": 66.56, "on": False},
                                        {"axis": "lat", "value": 0.0}])
    got = cg.grid_spec(c)["marked"]
    assert [m["on"] for m in got] == [False, True], "kept, with the switch"
    assert [m["value"] for m in cg.marked_on(c)] == [0.0]
    st = cg.normalize({"projection": "PlateCarree", "content": c})
    body = "\n".join(cg.body_lines(st, None, "ax", 0)) if hasattr(cg, "body_lines") else ""
    if body:
        assert "# Equator" in body and "Arctic Circle" not in body
    c["grid"]["marked"][1]["on"] = False
    assert cg.marked_on(c) == []


# -- shapes round a pole -------------------------------------------------------------------
def test_shape_round_a_pole_has_no_line_to_it():
    from esdtools.maps import shapes as shp
    pts = [(0.0, 70.0), (120.0, 70.0), (240.0, 70.0)]
    lons, lats = shp.shape_outline("polygon", pts)
    assert 90.0 in lats, "the filled area is closed over the pole"
    lons, lats = shp.shape_outline("polygon", pts, over_pole=False)
    assert lats.max() <= 70.0 + 1e-9, "the edge never goes to the pole"
    assert abs(lons[-1] - lons[0]) > 300, "but goes all the way round"
    # draw_shape: the fill from the closed area (no edge), the edge on its own.
    calls = []
    ns = shp._ns
    real = ns["shape_geometry"], ns["shape_edge"]
    ns["shape_geometry"] = lambda *a, **k: ("area", "crs")
    ns["shape_edge"] = lambda *a, **k: ("edge", "crs")
    try:
        ax = type("Ax", (), {"add_geometries": lambda self, g, crs, **kw: calls.append(
            (g[0], kw["facecolor"], kw["edgecolor"]))})()
        shp.draw_shape(ax, "polygon", pts, facecolor="#FF000033", edgecolor="#000000")
        assert calls == [("area", "#FF000033", "none"), ("edge", "none", "#000000")], calls
        calls.clear()
        shp.draw_shape(ax, "line", pts, facecolor="#FF000033", edgecolor="#000000")
        assert calls == [("edge", "none", "#000000")]
    finally:
        ns["shape_geometry"], ns["shape_edge"] = real
    # The scripts draw shapes the same way.
    lines = shp.code_lines([dict(shp.DEFAULT_STYLE, kind="polygon", name="P",
                                 points=[list(p) for p in pts], size=[])])
    assert any(line.startswith("draw_shape(ax, \"polygon\"") for line in lines), lines


# -- the settings reach the drawing ------------------------------------------------------
def test_every_setting_the_layer_tabs_write_is_kept():
    """A layer's settings are read through render/defaults.DEFAULTS, which
    drops any key it doesn't know: a setting the tabs write but DEFAULTS
    lacks is silently ignored (One color and Outline were,
    at first). Every key the layer tabs set must be in DEFAULTS."""
    import glob
    import re
    from esdtools.render import defaults as D
    known = set().union(*[set(v) for v in D.DEFAULTS.values()])
    root = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src",
                        "esdtools", "tools", "plotter")
    written = set()
    for path in glob.glob(os.path.join(root, "layer_*.py")):
        text = open(path, encoding="utf-8").read()
        written |= set(re.findall(r'_(?:set|pick|pick_color)\(\s*"(\w+)"', text))
    assert written, "the pattern still finds the settings"
    assert not sorted(written - known), sorted(written - known)
    for kind in ("filled", "gridded"):
        s = D.settings_for(kind, {"one_color": "#888888", "missing_color": "#AAAAAA",
                                  "edge_color": "#000000", "edge_width": 2.0})
        assert (s["one_color"], s["missing_color"], s["edge_color"], s["edge_width"]) == \
            ("#888888", "#AAAAAA", "#000000", 2.0), kind
