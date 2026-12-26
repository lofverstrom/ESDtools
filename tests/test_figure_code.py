"""The Multi-panel page's script export (export/figure_code.py) and the
step-3 parts of render/composer.py: column and row sizes dragged in the
preview, and the figure as a project file (.esdfig).

Cartopy isn't needed: test_speed's stand-ins draw the maps, and Projection
Studio's exported map code is replaced by a few lines. The script made is
then run, its data readers given the test's fields."""
from __future__ import annotations

import json
import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_speed as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import map_bridge as mb  # noqa: E402
from esdtools.export import figure_code as FC  # noqa: E402
from esdtools.render import composer as cp  # noqa: E402


def _panels(n=2, path="/data/t.nc"):
    out = {}
    for i in range(n):
        spec = dm.LayerSpec(name="T", plot_type="filled", path=path, variable="tas")
        state = dict(TS.STATE, ox=float(i))           # a map of its own per panel
        p = cp.make_panel(f"Panel {i}", [spec], state, {"thin": False,
                          "titles": {"left": f"T{i}"}}, aspect=0.5)
        out[p["id"]] = p
    return out


# -- placing: the grid, and panels moved anywhere -----------------------------------
def test_placement_grid_and_free():
    panels = {"a": {"aspect": 0.5}, "b": {"aspect": 0.5}, "c": {"aspect": 0.5}}
    lay = cp.Layout(rows=2, cols=2, cells=["a", "b", "c", ""], width_mm=183.0, gap_x_mm=3.0,
                    gap_y_mm=3.0, letters=False)
    W, H, boxes = cp.geometry(lay, panels)
    W1, H1, items = cp.placement(lay, panels)
    assert (W1, H1) == (W, H) and [it["key"] for it in items] == ["a", "b", "c"]
    assert np.allclose([(it["x"], it["y"]) for it in items], [(b[2], b[3]) for b in boxes[:3]])
    # Panel c moved to the right of b, and made smaller: the rest stays put.
    moved = cp.place(lay, panels, "c", [W - 1.5, 0.2, 1.5, 0.8])
    assert moved.is_free()
    _W, H2, items2 = cp.placement(moved, panels)
    got = {it["key"]: it for it in items2}
    assert (got["a"]["x"], got["a"]["y"]) == (items[0]["x"], items[0]["y"])
    assert np.allclose((got["c"]["x"], got["c"]["y"], got["c"]["w"]), (W - 1.5, 0.2, 1.5))
    assert abs(got["c"]["h"] - 0.75) < 1e-9, "the panel's own shape, in the box"
    assert H2 < H1, "the second row is empty now: the figure is shorter"
    # Kept inside the figure's width, and moved up together to touch the top.
    off = cp.place(moved, panels, "c", [W + 3, -2.0, 1.5, 0.8])
    _W, _H, items3 = cp.placement(off, panels)
    got = {it["key"]: it for it in items3}
    assert abs(got["c"]["x"] + got["c"]["w"] - W) < 1e-9 and got["c"]["y"] == 0.0
    assert got["a"]["y"] == 2.0, "the others moved down as c went above them"
    # A panel added while free goes under the others.
    panels["d"] = {"aspect": 0.5}
    more = cp.Layout.from_dict(dict(moved.to_dict(), cells=["a", "b", "c", "d"]))
    _W, Hm, items4 = cp.placement(more, panels)
    d = items4[-1]
    assert d["key"] == "d" and d["x"] == 0.0 and abs(d["y"] + d["h"] - Hm) < 1e-9
    # The same panel twice: two keys.
    assert cp.cell_keys(cp.Layout(rows=1, cols=3, cells=["a", "a", ""])) == ["a", "a#2", ""]
    # Back to the grid; kept with the layout; a bad box is dropped.
    assert not moved.in_grid().is_free() and not moved.in_grid().boxes
    back = cp.Layout.from_dict(json.loads(json.dumps(moved.to_dict())))
    assert back.boxes == moved.boxes and back.arrange == "free"
    assert cp.Layout(boxes={"a": [0, 0, -1, 1], "b": "x"}).boxes == {}
    assert cp.Layout(rows=2, cols=2, cells=["a"], arrange="free",
                     boxes={"a": [1, 1, 1, 1]}).resized(1, 3).boxes == {"a": [1.0, 1.0, 1.0, 1.0]}


def test_shared_colorbar_moved():
    panels = {"a": {"aspect": 0.5, "layers": []}, "b": {"aspect": 0.5, "layers": []}}
    lay = cp.Layout(rows=1, cols=2, cells=["a", "b"], colorbars="shared")
    W, H, items = cp.placement(lay, panels)
    bar = items[-1]
    assert bar["kind"] == "bar" and bar["key"] == cp.BAR_KEY and bar["w"] == W
    assert cp.bar_orientation(lay, bar) == "horizontal"
    side = cp.place(lay, panels, cp.BAR_KEY, [W - 0.6, 0.0, 0.6, 2.0])
    _W, _H, items2 = cp.placement(side, panels)
    bar2 = items2[-1]
    assert (bar2["w"], bar2["h"]) == (0.6, 2.0)
    assert cp.bar_orientation(side, bar2) == "vertical", "taller than wide"


def test_snap_lines_edges_up():
    others = [[0.0, 0.0, 3.0, 2.0]]
    assert cp.snap([3.04, 0.03, 2.0, 1.0], others, 7.0) == [3.0, 0.0, 2.0, 1.0]
    assert cp.snap([3.5, 0.5, 2.0, 1.0], others, 7.0) == [3.5, 0.5, 2.0, 1.0]
    # Resizing: only the right and bottom edges move.
    assert cp.snap([3.5, 0.0, 3.46, 1.97], others, 7.0, resizing=True) == [3.5, 0.0, 3.5, 2.0]
    # A grid: onto its nearest line (another panel's edge, when near, first).
    assert np.allclose(cp.snap([0.33, 2.71, 1.0, 1.0], [], 7.0, grid=0.2), [0.4, 2.8, 1.0, 1.0])
    assert np.allclose(cp.snap([3.03, 0.5, 1.0, 1.0], others, 7.0, grid=0.2)[0], 3.0)
    assert np.allclose(cp.snap([1.0, 1.0, 1.33, 0.71], [], 7.0, resizing=True, grid=0.2),
                       [1.0, 1.0, 1.4, 0.8])


def test_panels_drawn_as_on_the_plot_page():
    """Text as on the Plot page: a panel half the Plot page's width is drawn
    with its text at half size (render/scaled.py)."""
    panel = {"aspect": 0.5, "screen_in": [10.0, 5.0]}
    lay = cp.Layout(rows=1, cols=1, cells=["a"], width_mm=127.0)    # 5 inches
    _W, _H, items = cp.placement(lay, {"a": panel})
    assert abs(items[0]["scale"] - 0.5) < 1e-9
    assert cp.placement(cp.Layout(rows=1, cols=1, cells=["a"], width_mm=127.0,
                                  text_size="points"), {"a": panel})[2][0]["scale"] == 1.0
    old = cp.normalize_panel({"layers": [], "aspect": 0.5})
    assert old["screen_in"] == [cp.SCREEN_W_IN, cp.SCREEN_W_IN * 0.5]


@TS.with_fakes
def test_scaled_panel_looks_as_on_the_plot_page():
    """A panel in the figure is the Plot page's figure trimmed of its empty
    margins and made smaller like a picture: the same pixels as the Plot
    page's figure saved with tight margins at the matching resolution."""
    import io
    from PIL import Image
    layers = TS._layers()[:1]
    state = dict(TS.STATE)
    from esdtools.render.figure import build_figure

    def png(fig, dpi, **kw):
        buf = io.BytesIO()
        fig.savefig(buf, format="png", dpi=dpi, **kw)
        buf.seek(0)
        return np.asarray(Image.open(buf).convert("L")).astype(int)
    opts = {"thin": False, "titles": {"left": "Title"}}
    panel = {"aspect": 0.5, "screen_in": [8.0, 4.0], "map": state, "layers": [],
             "options": opts}
    lay = cp.Layout(rows=1, cols=1, cells=["p"], width_mm=4 * 25.4, letters=False)

    def draw(p, sub, w_px, h_px, bars_out=None):
        assert (w_px, h_px) == (800, 400), "laid out at the Plot page's size"
        build_figure(p["map"], layers, w_px, h_px, 100.0, p["options"], into=sub,
                     bars_out=bars_out)
    fig, problems = cp.compose(lay, {"p": panel}, None, draw_panel=draw)
    assert not problems
    ml, mb, mr_, mt = panel["trim"]
    assert min(ml, mb, mr_, mt) >= 0 and max(ml, mb, mr_, mt) > 0.01, panel["trim"]
    s = 4.0 / (8.0 - ml - mr_)
    W, H = fig.get_size_inches()
    assert abs(W - 4.0) < 1e-6 and abs(H - (4.0 - mb - mt) * s) < 1e-6, "trimmed"
    b = png(fig, 100)
    # The Plot page's figure, tight, at the resolution that makes it as big.
    alone = build_figure(state, layers, 800, 400, 100.0, opts)
    a = png(alone, 100 * s, bbox_inches="tight", pad_inches=0)
    assert abs(a.shape[0] - b.shape[0]) <= 2 and abs(a.shape[1] - b.shape[1]) <= 2
    # (savefig's tight crop rounds to whole pixels: allow one either way)
    best = 255.0
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            aa = a[max(0, dy):, max(0, dx):]
            bb = b[max(0, -dy):, max(0, -dx):]
            h, w = min(aa.shape[0], bb.shape[0]), min(aa.shape[1], bb.shape[1])
            best = min(best, float(np.abs(aa[:h, :w] - bb[:h, :w]).mean()))
    assert best < 2.5, best


# -- the project file ------------------------------------------------------------------
def test_project_file(tmp_path):
    data = tmp_path / "data"
    data.mkdir()
    (data / "t.nc").write_bytes(b"x")
    panels = _panels(2, path=str(data / "t.nc"))
    ids = list(panels)
    lay = cp.Layout(rows=1, cols=2, cells=ids, colorbars="shared", arrange="free",
                    boxes={ids[0]: [0.0, 0.0, 3.0, 1.5]})
    path = str(tmp_path / "fig.esdfig")
    doc = cp.project_doc([panels[i] for i in ids], lay, path, "9.9")
    assert doc["panels"][0]["layers"][0]["rel_path"] == os.path.join("data", "t.nc")
    cp.write_project(path, doc)
    got, lay2, notes = cp.read_project(path)
    assert [p["id"] for p in got] == ids and lay2.cells == ids and not notes
    assert lay2.colorbars == "shared" and lay2.boxes == {ids[0]: [0.0, 0.0, 3.0, 1.5]}
    assert "rel_path" not in got[0]["layers"][0]
    # Moved as a whole: found again relative to the project.
    moved = tmp_path / "moved"
    os.rename(tmp_path / "data", tmp_path / "elsewhere")
    moved.mkdir()
    (moved / "data").mkdir()
    (moved / "data" / "t.nc").write_bytes(b"x")
    os.replace(path, moved / "fig.esdfig")
    got, _lay, notes = cp.read_project(str(moved / "fig.esdfig"))
    assert got[0]["layers"][0]["path"] == str(moved / "data" / "t.nc")
    assert notes and "found at" in notes[0]
    # Not a figure: said.
    bad = tmp_path / "x.esdfig"
    bad.write_text('{"format": "something else"}')
    from esdtools.core.plot_state import StateError
    try:
        cp.read_project(str(bad))
    except StateError as exc:
        assert "isn't a Plot Studio multi-panel figure" in str(exc)
    else:
        raise AssertionError("refused")
    # A script carries the project, and gives it back.
    lines = cp.figure_block(doc)
    assert lines[0].startswith(cp.FIGURE_NAME)
    assert cp.figure_from_script("x = 1\n" + "\n".join(lines) + "\n")["panels"][1]["id"] == ids[1]
    assert cp.figure_from_script("ESDTOOLS_STATE = r'''{}'''") is None


# -- merging scripts ---------------------------------------------------------------------
def test_merge_keeps_shared_parts_once():
    a = ('#!/usr/bin/env python3\n"""A."""\nfrom __future__ import annotations\n'
         'ESDTOOLS_STATE = r"""{}"""\nimport numpy as np\n\n'
         'MAP_PROJ = 1\n\n\ndef helper(x):\n    return x\n\n\n'
         'def draw_map(ax):\n    return MAP_PROJ\n\n\ndef panel_a(fig):\n'
         '    return draw_map(fig), helper(1), load_layer_1()\n\n\n'
         'def load_layer_1():\n    return "a"\n')
    b = a.replace("MAP_PROJ = 1", "MAP_PROJ = 2").replace("panel_a", "panel_b") \
        .replace('return "a"', 'return "b"')
    text = FC.merge([a, b], ["a", "b"])
    compile(text, "<merged>", "exec")
    assert text.count("import numpy as np") == 1
    assert text.count("def helper(") == 1, "the same helper once"
    assert "MAP_PROJ_b = 2" in text and "def draw_map_b(ax):\n    return MAP_PROJ_b" in text, \
        "a map defined differently, and what uses it, renamed"
    assert "def load_layer_1_b()" in text and "load_layer_1_b()" in text.split("def panel_b")[1]
    assert "ESDTOOLS_STATE" not in text and "__future__" not in text
    assert '"""A."""' not in text
    ns: Dict = {}
    exec(text, ns)  # noqa: S102
    assert ns["panel_a"](None)[0] == 1 and ns["panel_b"](None)[0] == 2
    assert ns["panel_b"](None)[2] == "b"


from typing import Dict  # noqa: E402


# -- the whole script, run ---------------------------------------------------------------
def _fake_map_script(states):
    st = states[0]
    return ('#!/usr/bin/env python3\n"""A map."""\nimport matplotlib.pyplot as plt\n'
            'import cartopy.crs as ccrs\nimport cartopy.feature as cfeature\n\n'
            f'# PlateCarree\nPLATECARREE_PROJ = ccrs.PlateCarree(central_longitude='
            f'{float(st.get("ox", 0.0))!r})\n\n\n'
            'def draw_platecarree(ax):\n    """Draw the map."""\n'
            '    ax.set_xlim(-180, 180)\n    ax.set_ylim(-90, 90)\n\n\n'
            'def main():\n    pass\n')


def _store():
    var = dm.VarInfo(name="tas", units="K", dims=("lat", "lon"), shape=(90, 180),
                     y_dim="lat", x_dim="lon", lat_name="lat", lon_name="lon",
                     plottable=True)
    return types.SimpleNamespace(open=lambda path: types.SimpleNamespace(
        variables={"tas": var}, dataset={}, time_from_bounds=False),
        get=lambda path: None)


def _run_script(text, layers):
    """Run an exported script with the data readers giving `layers`' fields."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    feature = types.ModuleType("cartopy.feature")
    saved = {k: sys.modules.get(k) for k in ("cartopy.feature", "xarray")}
    sys.modules["cartopy.feature"] = feature
    sys.modules["cartopy"].feature = feature
    if saved["xarray"] is None:                # never read: load_layer_* are replaced
        sys.modules["xarray"] = types.ModuleType("xarray")
    ns = {"__name__": "exported"}
    try:
        exec(compile(text, "<figure script>", "exec"), ns)  # noqa: S102
    finally:
        for k, v in saved.items():             # the other tests see what was there
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v
    d = layers[0]
    for name in list(ns):
        if name.startswith("load_layer_"):
            ns[name] = lambda d=d: (d.lon, d.lat, d.z)
    shown = []
    real_show = plt.show
    plt.show = lambda *a, **k: shown.append(plt.gcf())
    try:
        ns["main"]()
    finally:
        plt.show = real_show
    return ns, shown[0]


@TS.with_fakes
def test_figure_script_runs(tmp_path):
    from esdtools.export import export_code
    pj, cg = mb._modules
    cg.script = _fake_map_script
    layers = TS._layers()[:1]
    real_layers = cp.panel_layers
    cp.panel_layers = lambda panel, store: (layers, [])
    try:
        panels = _panels(2)
        ids = list(panels)
        for mode in ("each", "shared"):
            lay = cp.Layout(rows=1, cols=2, cells=ids, colorbars=mode, letters=True)
            # Panel b moved under a, and made smaller.
            lay = cp.place(lay, panels, ids[1], [0.5, 2.2, 2.4, 1.2])
            doc = cp.project_doc([panels[i] for i in ids], lay, str(tmp_path / "f.esdfig"))
            text = FC.figure_script(lay, panels, _store(), project=doc, app_version="t",
                                    panel_script=export_code.script)
            compile(text, "<figure script>", "exec")
            if mode == "shared":
                open(os.path.join(os.path.dirname(str(tmp_path)), "figure_script_example.py"),
                     "w").write(text)
            assert "def panel_a(fig):" in text and "def panel_b(fig):" in text
            assert text.count("def draw_platecarree") == 1, "the same map code once"
            assert "PLATECARREE_PROJ_b" in text, "panel b's own projection, renamed"
            assert cp.figure_from_script(text)["layout"]["colorbars"] == mode
            ns, fig = _run_script(text, layers)
            subs = fig.subfigs
            W, H, items = cp.placement(lay, panels)
            assert abs(fig.get_size_inches()[0] - W) < 1e-3
            assert abs(fig.get_size_inches()[1] - H) < 1e-3
            fig.canvas.draw()
            dpi = fig.dpi
            for sub, it in zip(subs, items, strict=True):          # each where it was placed
                bb = sub.bbox
                assert abs(bb.x0 / dpi - it["sx"]) < 0.02
                assert abs(bb.width / dpi - it["sw"]) < 0.02
                assert abs((H - bb.y1 / dpi) - it["sy"]) < 0.02, (bb, it)
                assert abs(getattr(sub, "_cp_scale", 1.0) - it["scale"]) < 1e-4
            assert items[1]["scale"] < items[0]["scale"] < 1.0, "b drawn smaller still"
            letters = [t.get_text() for t in fig.texts]
            assert "(a)" in letters and "(b)" in letters
            if mode == "each":
                assert len(subs) == 2
                assert sum(len(s.axes) for s in subs) == 4, "a map and a colorbar each"
            else:
                assert len(subs) == 3, "two panels and the colorbar's strip"
                assert len(subs[2].axes) == 1, "one colorbar"
                assert all(len(s.axes) == 1 for s in subs[:2]), "only the maps in the panels"
                assert "m_a = panel_a(sub_a)" in text
    finally:
        cp.panel_layers = real_layers
        del cg.script


@TS.with_fakes
def test_figure_script_refuses_colors_that_differ():
    import copy as _copy
    from esdtools.export import export_code
    pj, cg = mb._modules
    cg.script = _fake_map_script
    base = TS._layers()[0]
    other = _copy.copy(base)
    other.settings = dict(base.settings, cmap="magma")
    real_layers = cp.panel_layers
    cp.panel_layers = lambda panel, store: ([other] if panel["name"] == "Panel 1" else [base], [])
    try:
        panels = _panels(2)
        lay = cp.Layout(rows=1, cols=2, cells=list(panels), colorbars="shared")
        try:
            FC.figure_script(lay, panels, _store(), panel_script=export_code.script)
        except cp.ColorsDiffer as exc:
            assert "Panel 1" in str(exc)
        else:
            raise AssertionError("refused")
    finally:
        cp.panel_layers = real_layers
        del cg.script


# -- a series as one loop ------------------------------------------------------------
def test_parametrize_values_only():
    a = "def f():\n    x = load(3)\n    ax.set_title('DJF', loc='left')\n    return [1, 2]\n"
    b = "def f():\n    x = load(5)\n    ax.set_title('JJA · run − obs', loc='left')\n    return [1, 2]\n"
    body, names, values = FC.parametrize([a, b], "M")
    assert names == ["load", "set_title"], names
    assert "x = load(M['load'])" in body and "ax.set_title(M['set_title'], loc='left')" in body
    assert values == [{"load": 3, "set_title": "DJF"}, {"load": 5, "set_title": "JJA · run − obs"}]
    ns = {"load": lambda v: v, "ax": types.SimpleNamespace(set_title=lambda *a, **k: None),
          "M": values[1]}
    exec(compile(body, "<t>", "exec"), ns)             # noqa: S102
    assert ns["f"]() == [1, 2]
    # More than values differ: no loop.
    assert FC.parametrize([a, a.replace("x = load(3)", "x = other(3)")], "M") is None
    assert FC.parametrize([a, a], "M") is None, "nothing differs"


@TS.with_fakes
def test_series_script_is_one_loop(tmp_path):
    from esdtools.core import series as SR
    from esdtools.export import export_code
    pj, cg = mb._modules
    cg.script = _fake_map_script
    layers = TS._layers()[:1]
    real_layers = cp.panel_layers
    cp.panel_layers = lambda panel, store: (layers, [])
    try:
        spec = dm.LayerSpec(name="T", plot_type="filled", path="/data/t.nc", variable="tas")
        tpl = cp.make_panel("T", [spec], dict(TS.STATE), {"thin": False,
                            "titles": {"left": "T"}}, aspect=0.5)
        members = [SR._member(k.lower(), k, {0: {"processing": {"time_mean": "months"}}},
                              {"season": k}) for k in ("DJF", "MAM", "ANN")]
        for minus in (None, {"key": "ann"}):
            series = SR.make_series(tpl, "seasons", members, name="tas (seasons)", minus=minus)
            panels = {p["id"]: p for p in SR.build_panels(series)}
            ids = list(panels)
            lay = cp.Layout(rows=1, cols=3, cells=ids, letters=True)
            doc = cp.project_doc([panels[i] for i in ids], lay, str(tmp_path / "f.esdfig"),
                                 series=[series])
            text = FC.figure_script(lay, panels, _store(), project=doc, app_version="t",
                                    panel_script=export_code.script)
            compile(text, "<series script>", "exec")
            if minus is None:
                assert text.count("def panel_tas_seasons(fig):") == 1, "one function"
                assert "def panel_a(" not in text
            else:
                # The two differences in a loop; the annual mean, on its own, as it is.
                assert text.count("def panel_tas_seasons_minus(fig):") == 1
                assert "def panel_c(fig):" in text and "TAS_SEASONS_MINUS_MEMBERS" in text
            assert "for name, box, scale, letter in [" in text
            if minus is None:
                assert "TAS_SEASONS_MEMBERS = {" in text and "TAS_SEASONS_MEMBER.update(" in text
            ns, fig = _run_script(text, layers)
            titles = [t.get_text() for s_ in fig.subfigs for ax in s_.axes
                      for t in (ax.title, ax._left_title, ax._right_title)]
            letters = [t.get_text() for t in fig.texts]
            assert len(fig.subfigs) == 3 and {"(a)", "(b)", "(c)"} <= set(letters)
            if minus is None:
                assert "DJF" in titles and "ANN" in titles, titles
                assert "subtract_fields" not in text
            else:
                assert "DJF − ANN" in titles and "ANN" in titles, titles
                assert "subtract_fields(load_layer_1(), load_layer_1_minus())" in text
                assert text.count("def subtract_fields(") == 1
                if minus:
                    open(os.path.join(os.path.dirname(str(tmp_path)),
                                      "series_script_example.py"), "w").write(text)
    finally:
        cp.panel_layers = real_layers
        del cg.script
