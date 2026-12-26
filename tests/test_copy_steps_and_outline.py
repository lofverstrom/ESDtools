"""Copying pre-processing between layers (core/copy_steps.py),
{var} in a colorbar label, a filled layer's outline, minor ticks that stop
at the end ticks, and where day & night is drawn."""
from __future__ import annotations

import copy
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from esdtools.core import copy_steps as CS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import preprocess  # noqa: E402


# -- copying pre-processing ---------------------------------------------------------------
def _spec(**kw):
    return dm.LayerSpec(**kw)


def test_copyable_and_copy():
    src = _spec(path="/d/a.nc", variable="tas", plot_type="filled",
                processing={"unit_to": "degC", "mask_below": 0.5, "time_mean": "all",
                            "region_on": True, "region_lat0": -30.0, "region_lat1": 30.0})
    dst = _spec(path="/d/a.nc", variable="tas", view="section",
                processing={"scale": 2.0, "anomaly": "zonal"})
    keys = [s.key for s in CS.copyable(src)]
    assert keys == ["averages", "units", "mask_values", "mask_region"], keys
    # The same variable from the same file: nothing to warn about.
    assert all(not CS.caution(s, src, dst, "K", "K") for s in CS.copyable(src))
    out = CS.copy_steps(src.processing, dst.processing, ["units", "mask_region"])
    p = preprocess.settings(out)
    assert p["unit_to"] == "degC" and p["scale"] == 1.0, "a step copied whole"
    assert p["region_on"] and p["region_lat1"] == 30.0
    assert p["anomaly"] == "zonal", "steps not chosen stay"
    assert p["mask_below"] is None and p["time_mean"] == "none", "and those not ticked"
    assert dst.processing == {"scale": 2.0, "anomaly": "zonal"}, "the original untouched"
    words = {s.key: CS.describe(s, src) for s in CS.copyable(src)}
    assert "degC" in words["units"] and "0.5" in words["mask_values"]
    assert "-30 to 30" in words["mask_region"]


def test_cautions():
    src = _spec(path="/d/a.nc", variable="tas",
                processing={"unit_to": "degC", "mask_below": 0.5, "mask_var": "sftlf",
                            "time_mean": "range", "time_mean_start": 3, "time_mean_stop": 8,
                            "anomaly": "field", "ref_var": "clim"})
    other_var = _spec(path="/d/a.nc", variable="pr")
    other_file = _spec(path="/d/b.nc", variable="tas")
    steps = {s.key: s for s in CS.copyable(src)}
    assert "kg m-2 s-1" in CS.caution(steps["units"], src, other_var, "K", "kg m-2 s-1")
    assert CS.caution(steps["units"], src, other_file, "K", "K") == "", "same units"
    assert "values of tas" in CS.caution(steps["mask_values"], src, other_var)
    assert CS.caution(steps["mask_variable"], src, other_var) == "", "same file"
    assert "own file" in CS.caution(steps["mask_variable"], src, other_file)
    assert "other file" in CS.caution(steps["averages"], src, other_file)
    assert "own file" in CS.caution(steps["anomaly"], src, other_file)


# -- {var} in a colorbar label ---------------------------------------------------------------
def test_var_in_labels():
    from esdtools.render import levels as L
    assert L.fill_units("{var} [{unit}]", "K", "tas", "Air Temperature") == "tas [K]"
    assert L.fill_units("{long_name} ({unit})", "K", "tas", "Air Temperature") == \
        "Air Temperature (K)"
    assert L.fill_units("plain", "K", "tas") == "plain"
    assert L.fill_units("{unit}", "K") == "K", "the old call still works"


def test_colorbar_label_uses_var():
    import test_speed as TS
    from esdtools.render import map_render as mr

    @TS.with_fakes
    def go():
        d = copy.copy(TS._layers()[0])
        d.variable, d.long_name, d.units = "tas", "Near-Surface Air Temperature", "K"
        d.settings = mr.settings_for("filled", dict(d.settings, cbar_label="{var} in {unit}"))
        log = mr.record_figure(TS.STATE, [d], 700, 420, 100.0, {"thin": False})
        bar = next(r for r in log if r["call"] == "filled")["bar"]
        assert bar["label"] == "tas in K", bar["label"]
    go()


# -- a filled layer's outline ------------------------------------------------------------------
def test_filled_outline_follows_the_quads():
    from esdtools.render import outline as OL
    lon = np.arange(0.0, 5.0)
    lat = np.arange(0.0, 4.0)
    z = np.ones((4, 5))
    z[:, 3:] = np.nan                       # data in columns 0..2
    segs = OL.edge_segments(lon, lat, z, centers=True)
    # The filled area ends at the last column with data (x = 2), through the
    # grid points, not half a cell beyond (x = 2.5) as a gridded layer's.
    xs = np.unique(np.round(segs[..., 0], 6))
    assert xs.tolist() == [2.0], xs
    assert np.unique(np.round(OL.edge_segments(lon, lat, z)[..., 0], 6)).tolist() == [2.5]
    # Round the Earth: the quads across the seam count.
    lon = np.arange(0.0, 360.0, 30.0)
    z = np.ones((3, lon.size))
    z[:, 5] = np.nan
    segs = OL.edge_segments(lon, np.array([0.0, 10.0, 20.0]), z, cyclic=True, centers=True)
    assert sorted(np.unique(segs[..., 0]).tolist()) == [120.0, 180.0]


def test_filled_outline_drawn_and_exported(tmp_path):
    import test_figure_code as TF
    import test_speed as TS
    from esdtools.core import map_bridge as mb
    from esdtools.core import plot_state
    from esdtools.export import export_code, simple_code
    from esdtools.render import map_render as mr

    @TS.with_fakes
    def go():
        pj, cg = mb._modules
        cg.script = TF._fake_map_script
        d = copy.copy(TS._layers()[0])
        d.index = 0
        z = d.z.copy()
        z[z < 5] = np.nan
        d.z = z
        d.settings = mr.settings_for("filled", dict(d.settings, edge_color="#000000"))
        log = mr.record_figure(TS.STATE, [d], 700, 420, 100.0, {"thin": False})
        rec = next(r for r in log if r["call"] == "outline")
        assert rec["centers"] is True
        spec = dm.LayerSpec(name="T", plot_type="filled", path="/data/t.nc", variable="tas")
        doc = plot_state.make([spec], dict(TS.STATE), {}, str(tmp_path / "p.py"), "t")
        adv = export_code.script(dict(TS.STATE), [spec], [d], {"thin": False}, TF._store(),
                                 doc, 8, 5, "t")
        simple = simple_code.script(dict(TS.STATE), [spec], [d], {"thin": False},
                                    TF._store(), 8, 5, "t")
        for text in (adv, simple):
            compile(text, "<script>", "exec")
            assert "centers=True)" in text and "def _quads(" in text
        ns, fig = TF._run_script(adv, [d])
        from matplotlib.collections import LineCollection
        assert any(isinstance(c, LineCollection) for ax in fig.axes for c in ax.collections)
    go()


# -- minor ticks --------------------------------------------------------------------------------
def test_minor_ticks_stop_at_the_end_ticks():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from esdtools.render import colorbars as CB
    from esdtools.render import defaults as D
    assert D.settings_for("filled", {})["cbar_minor_beyond"] is False
    fig, ax = plt.subplots()
    m = ax.contourf(np.arange(25.0).reshape(5, 5) % 10, levels=np.arange(0, 11, 2))
    cb = fig.colorbar(m, orientation="horizontal")
    cb.set_ticks([1, 3, 5, 7, 9])                # at the box centers
    for beyond, want in ((False, [2, 4, 6, 8]), (True, [0, 2, 4, 6, 8, 10])):
        marks = CB.tick_marks({"cbar_minor": "count", "cbar_minor_n": 1,
                               "cbar_minor_beyond": beyond})
        CB.style_colorbar_ticks(cb, "horizontal", marks, "k", "k", 7)
        fig.canvas.draw()
        got = [round(v, 6) for v in cb.ax.xaxis.get_minorticklocs()]
        assert got == want, (beyond, got)
    plt.close(fig)


# -- day and night ------------------------------------------------------------------------------
def test_night_layers():
    from esdtools.maps import codegen as cg
    assert cg.night_spec({})["layer"] == "shading", "over the shading by default"
    assert cg.night_spec({"night": {"top": True}})["layer"] == "arrows", "an old On top"
    assert cg.night_spec({"night": {"layer": "nope"}})["layer"] == "shading"
    zs = [z for _label, z in cg.NIGHT_LAYERS.values()]
    assert zs == sorted(zs)
    from esdtools.render import defaults as D
    over = D.ZORDER_OVER_FILL
    z = dict((k, v[1]) for k, v in cg.NIGHT_LAYERS.items())
    assert z["under"] < over["filled"] < z["shading"] < over["contour"] < z["lines"] \
        < over["vector"] < z["arrows"]

