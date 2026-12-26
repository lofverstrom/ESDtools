"""core/significance.py: the p-values behind the significance dots, checked
against scipy.stats; the dots on the map; and the figure's caption
(core/caption.py). On the stand-in xarray (tests/fake_xr.py) when the real
one isn't installed."""
from __future__ import annotations

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as TS  # noqa: E402
from test_slicing import DA, DS, _Store, with_xr  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import significance as SIG  # noqa: E402

YEARS = 20


def _noisy(signal=3.0):
    """20 years of monthly data, noise everywhere; from year 10 on, the
    first latitude row warmer by `signal`."""
    rng = np.random.default_rng(1)
    t = np.array([f"{1990 + y}-{m:02d}-15" for y in range(YEARS) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    lat = np.array([-30.0, 0.0, 30.0])
    lon = np.array([0.0, 90.0, 180.0, 270.0])
    vals = rng.normal(0.0, 1.0, (YEARS * 12, 3, 4))
    vals[YEARS * 6:, 0, :] += signal
    return DS({
        "time": DA(t, ("time",), {"axis": "T"}),
        "lat": DA(lat, ("lat",), {"units": "degrees_north"}),
        "lon": DA(lon, ("lon",), {"units": "degrees_east"}),
        "tas": DA(vals, ("time", "lat", "lon"), {"units": "K"}),
    }), vals


def test_blocks_are_season_years():
    store = _Store(TS._years3())
    var = store.info.variables["tas"]
    djf = [0, 1, 11, 12, 13, 23, 24, 25, 35]          # J F (2000) D J F (2001) D J F D
    kept, out = SIG.blocks(store.info, var, djf)
    # 2000: Jan, Feb only (left out); 2000/01: D J F; 2001/02: D J F; 2002/03: D only.
    assert kept == [[11, 12, 13], [23, 24, 25]] and out == 2, (kept, out)
    kept, out = SIG.blocks(store.info, var, range(36))
    assert len(kept) == 3 and out == 0


def test_fdr_threshold():
    p = np.array([0.001, 0.008, 0.039, 0.041, 0.042, 0.06, 0.074, 0.205, 0.212, 0.216])
    # Benjamini and Hochberg's own example's pattern: at 5%, (i/10) 0.05.
    assert SIG.fdr_threshold(p, 0.05) == 0.008
    assert SIG.fdr_threshold(np.array([0.5, 0.9]), 0.05) == 0.0


@with_xr
def test_welch_as_scipy():
    from scipy import stats
    from esdtools.render import map_render as mr
    ds, vals = _noisy()
    store = _Store(ds)
    half = YEARS * 6
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=0,
                         processing={"time_mean": "range", "time_mean_start": half,
                                     "time_mean_stop": YEARS * 12 - 1, "time_weights": "equal",
                                     "anomaly": "time", "anom_start": 0,
                                     "anom_stop": half - 1, "anom_weights": "equal",
                                     "sig_level": "95"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert d.pvalue is not None and d.pvalue.shape == d.z.shape
    yearly = vals.reshape(YEARS, 12, 3, 4).mean(axis=1)
    want = stats.ttest_ind(yearly[YEARS // 2:], yearly[:YEARS // 2], equal_var=False).pvalue
    assert np.allclose(d.pvalue, want), (d.pvalue, want)
    hit = d.sig.significant()
    assert hit[0].all() and hit[1:].mean() < 0.5         # the warmed row, and few others
    assert "Welch" in d.sig.words and "10 years" in d.sig.words
    # Field significance: never more points than without.
    layer.processing["sig_fdr"] = True
    (d2,), _p = mr.prepare_layers([layer], store)
    assert d2.sig.threshold <= 0.05 and d2.sig.significant().sum() <= hit.sum()
    # Drawn: the dots' mask, and none where the data is missing.
    d.settings = dict(d.settings)
    d.z = np.array(d.z, float)
    d.z[0, 0] = np.nan
    spec = mr.significance_spec(d)
    assert spec["mask"][0, 0] == 0.0 and spec["mask"][0, 1:].all() and spec["pattern"] == "..."
    d.settings["sig_mark"] = "not"
    assert mr.significance_spec(d)["mask"][0, 1:].sum() == 0
    d.settings["sig_show"] = False
    assert mr.significance_spec(d) is None


@with_xr
def test_one_step_against_its_months():
    from scipy import stats
    from esdtools.render import map_render as mr
    ds, vals = _noisy(signal=0.0)
    store = _Store(ds)
    i = 7 * 12 + 2                                      # March of year 7
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=i,
                         processing={"anomaly": "monthly", "sig_level": "90"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    marches = vals[2::12]
    n = marches.shape[0]
    m, s = marches.mean(axis=0), marches.std(axis=0, ddof=1)
    t = (vals[i] - m) / (s * np.sqrt(1 + 1 / n))
    want = 2 * stats.t.sf(np.abs(t), n - 1)
    assert np.allclose(d.pvalue, want), (d.pvalue, want)
    assert "one step" in d.sig.words and d.sig.alpha == 0.1 or abs(d.sig.alpha - 0.1) < 1e-9


@with_xr
def test_not_testable_said():
    from esdtools.render import map_render as mr
    ds, _v = _noisy()
    store = _Store(ds)
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=0,
                         processing={"anomaly": "zonal", "sig_level": "95"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert d.pvalue is None
    assert any("no significance test" in p for p in problems), problems


@with_xr
def test_caption():
    from esdtools.core import caption
    from esdtools.render import map_render as mr
    ds, _v = _noisy()
    store = _Store(ds)
    layer = dm.LayerSpec(name="T", path="/data/f.nc", variable="tas", time_index=0,
                         processing={"time_mean": "range", "time_mean_start": 120,
                                     "anomaly": "time", "anom_stop": 119,
                                     "sig_level": "95"})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    text = caption.caption([d], [layer], store, "Robinson")
    assert text.startswith("Colors show "), text
    assert "(tas in f.nc)" in text and "(K)" in text
    assert "base period 1990–1999" in text and "weighted by its length" in text, text
    assert "Dots mark where the anomaly is statistically significant at 95%" in text, text
    assert "Map: Robinson projection." in text
    assert text.endswith(")."), text and "Made with Plot Studio" in text


def test_dots_drawn_on_the_map():
    """The dots go on the map (as hatching does), and the script says so."""
    import test_speed as SP
    from esdtools.render import map_render as mr

    @SP.with_fakes
    def run():
        d = SP._layers()[0]
        shape = np.shape(d.z)
        pv = np.full(shape, 0.5)
        pv[: shape[0] // 2] = 0.001
        d.pvalue = pv
        d.sig = SIG.Result(pv, 0.05, 0.05, "Welch's t-test, 10 years; 95% confidence")
        log = mr.record_figure(SP.STATE, [d], 600, 300, 100.0, {"thin": False})
        r = next(x for x in log if x["call"] in ("filled", "gridded"))
        assert r.get("significance", {}).get("words", "").startswith("Welch"), r.keys()
        from esdtools.export.export_code import _mask_lines
        assert any("Significance dots" in line for line in _mask_lines(r, d))
    run()


def test_cut_out_keeps_its_p_values():
    from esdtools.render import map_render as mr
    from esdtools.render.grids import view_subset
    lon, lat = np.arange(0.0, 360.0, 10.0), np.arange(-80.0, 81.0, 10.0)
    z = np.add.outer(lat, lon)
    d = mr.LayerData(index=0, kind="filled", name="T", lon=lon, lat=lat, z=z, pvalue=z * 0 + 0.01,
                     settings=mr.settings_for("filled", {}))
    cut = view_subset(d, (0.0, 60.0, 0.0, 40.0), 1000, 1000)
    assert cut.pvalue is not None and cut.pvalue.shape == cut.z.shape != z.shape
