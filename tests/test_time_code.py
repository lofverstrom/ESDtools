"""The exported scripts' time selections in xarray's words (export/
time_code.py): seasons by .dt.season, months by .dt.month, base periods by
.dt.year, weights by .dt.days_in_month, year by year by groupby; checked
against the app's own steps, and a list of steps when they can't be said
so. The scripts are run (on the stand-in xarray here, the real one where it
is installed) and must give the app's values."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as SL  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402


def _info():
    store = SL._Store(SL._years3())
    return store, store.info, store.info.variables["tas"]


# -- the selections ------------------------------------------------------------------
def test_months_seasons_and_years():
    from esdtools.export import time_code as TC

    @SL.with_xr
    def go():
        _store, info, var = _info()
        cal = TC.calendar(info, var)
        assert cal.months[:3].tolist() == [1, 2, 3] and cal.years[[0, 35]].tolist() == [2000, 2002]
        djf = [i for i in range(36) if cal.months[i] in (12, 1, 2)]
        p = TC.time_pick(info, var, djf)
        assert p.parts == ['times.dt.season == "DJF"'] and p.select() == ".sel(time=chosen)"
        assert p.setup() == ["    times = ds['time']", '    chosen = times.dt.season == "DJF"']
        # Chosen months in season order; one month; within whole years.
        nd = [i for i in range(36) if cal.months[i] in (11, 12, 1, 2, 3)]
        assert TC.time_pick(info, var, nd).parts == ["times.dt.month.isin([11, 12, 1, 2, 3])"]
        jan = [i for i in range(12, 36) if cal.months[i] == 1]
        assert TC.time_pick(info, var, jan).parts == [
            "times.dt.month == 1", "(times.dt.year >= 2001) & (times.dt.year <= 2002)"]
        # One winter: its months in the year it starts in.
        winter = [11, 12, 13]                         # Dec 2000, Jan and Feb 2001
        p = TC.time_pick(info, var, winter)
        assert p.parts == ['times.dt.season == "DJF"', "season_year == 2000"], p.parts
        assert "season_year = times.dt.year - (times.dt.month < 12)" in p.setup()[1]
        # Every step, a range, and a range that ends mid-year.
        assert TC.time_pick(info, var, range(36)).select() == ""
        assert TC.time_pick(info, var, range(12, 24)).parts == ["times.dt.year == 2001"]
        p = TC.time_pick(info, var, range(5, 17))
        assert p.whole == "slice" and p.select() == ".isel(time=slice(5, 17))"
        # Jan, Jun and Aug 2000 are said so; with Aug 2001 instead, listed.
        assert TC.time_pick(info, var, [0, 5, 7]).parts == [
            "times.dt.month.isin([1, 6, 8])", "times.dt.year == 2000"]
        p = TC.time_pick(info, var, [0, 5, 19])
        assert p.listed and p.setup() == ["    chosen = [0, 5, 19]   # the steps, by position"]
        assert p.select() == ".isel(time=chosen)"
        assert TC.indexer("time step", "chosen") == "{'time step': chosen}"
        assert TC.isel_code({"plev": 3}) == ".isel(plev=3)" and TC.isel_code({}) == ""
    go()


def test_weights():
    from esdtools.core import slicing
    from esdtools.export import time_code as TC

    @SL.with_xr
    def go():
        _store, info, var = _info()
        steps = list(range(0, 12))
        w, _how = slicing.time_weights(info, var, steps, "length")
        p = TC.time_pick(info, var, steps, w)
        assert p.weighting == "days" and p.mean("da") == \
            "da.weighted(da['time'].dt.days_in_month).mean('time')"
        assert TC.time_pick(info, var, steps, np.ones(12)).mean("da") == "da.mean('time')"
        odd = np.arange(1.0, 13.0)
        p = TC.time_pick(info, var, steps, odd)
        assert p.weighting == "list" and p.weights("da").startswith("xr.DataArray([1, 2, 3")
    go()


def test_year_groups():
    from esdtools.core import slicing
    from esdtools.export import time_code as TC

    @SL.with_xr
    def go():
        _store, info, var = _info()
        p = {"time_mean": "yearly", "time_mean_months": [12, 1, 2]}
        blocks, _labels, left = slicing.season_blocks(info, var, p)
        assert len(blocks) == 2 and left == 2          # Jan-Feb 2000, Dec 2002: part
        g = TC.time_groups(info, var, blocks, [12, 1, 2])
        assert g is not None and g.labels == [2000, 2001] and g.key_name == "season_year"
        assert g.pick.parts[0] == 'times.dt.season == "DJF"'
        # Blocks that aren't each year's (one missing in the middle): None.
        assert TC.time_groups(info, var, [blocks[0], blocks[1][:2]], [12, 1, 2]) is None
    go()


# -- the scripts give the app's values -----------------------------------------------
CASES = [
    {"time_mean": "all"},
    {"time_mean": "range", "time_mean_start": 12, "time_mean_stop": 23},
    {"time_mean": "range", "time_mean_start": 5, "time_mean_stop": 16},
    {"time_mean": "months", "time_mean_months": [12, 1, 2]},
    {"time_mean": "months", "time_mean_months": [11, 12, 1, 2, 3]},
    {"time_mean": "months", "time_mean_months": [6, 7, 8], "time_mean_start": 12},
    {"time_mean": "monthly", "time_mean_months": list(range(1, 13))},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2]},
    {"time_mean": "yearly", "time_mean_months": [6, 7, 8], "time_weights": "equal"},
    {"anomaly": "monthly"},
    {"anomaly": "seasonal"},
    {"anomaly": "monthly", "anom_start": 12, "anom_stop": 35},
    {"anomaly": "time", "anom_start": 12, "anom_stop": 23},
    {"time_mean": "months", "time_mean_months": [6, 7, 8], "anomaly": "monthly",
     "anom_months": [12, 1, 2]},
    {"rank": True},
    {"time_mean": "yearly", "time_mean_months": [12, 1, 2], "rank": True},
    {"time_mean": "yearly", "time_mean_months": [6, 7, 8], "rank": True,
     "time_weights": "equal"},
]


def _run(text, ds):
    import fake_xr
    xr = sys.modules.get("xarray", fake_xr)
    ns = {"np": np, "xr": xr}
    exec(text.replace("xr.open_dataset('f.nc')", "DATA"), dict(ns, DATA=ds), ns)
    return ns["load_layer_1"]()


def test_scripts_give_the_apps_values():
    from esdtools.export import export_code
    from esdtools.render import map_render as mr

    @SL.with_xr
    def go():
        store, info, _var = _info()
        listed = []
        for proc in CASES:
            layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=26,
                                 processing=dict(proc))
            (d,), problems = mr.prepare_layers([layer], store)
            assert not problems, (proc, problems)
            text = "\n".join(export_code.layer_loader(1, layer, store, set()))
            compile(text, "<loader>", "exec")
            _lon, _lat, z = _run(text, info.dataset)
            assert np.allclose(z, d.z, equal_nan=True), (proc, text, z, d.z)
            if "# the steps, by position" in text or "def year_field" in text:
                listed.append(proc)
        # Every one in words (the range that ends mid-year: a slice), none listed.
        assert listed == [], listed
    go()
