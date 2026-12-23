"""core/ranks.py: "Is this a record?" — the step's rank at every point among
the same time of every year (1 = highest), Year by year or month by month;
and the map layer showing it. On the stand-in xarray when the real one
isn't installed."""
from __future__ import annotations

import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

import test_slicing as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import ranks  # noqa: E402

YEARS = 5


def _data():
    """Five years, monthly, 2 x 3 points: value = month + a year's number
    that is highest in year 2 at the first point, else rising with the year."""
    n = 12 * YEARS
    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(YEARS) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    year = np.repeat(np.arange(YEARS), 12).astype(float)
    month = np.tile(np.arange(1, 13), YEARS).astype(float)
    vals = np.zeros((n, 2, 3)) + (month + year)[:, None, None]
    vals[:, 0, 0] = month + np.where(year == 2, 10.0, year)
    return TS.DS({
        "time": TS.DA(t, ("time",), {"axis": "T"}),
        "lat": TS.DA(np.array([-10.0, 10.0]), ("lat",), {"units": "degrees_north"}),
        "lon": TS.DA(np.array([0.0, 90.0, 180.0]), ("lon",), {"units": "degrees_east"}),
        "tas": TS.DA(vals, ("time", "lat", "lon"), {"units": "K"}),
    })


@TS.with_xr
def test_month_by_month():
    store = TS._Store(_data())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=12 * 4 + 2)
    rank, valid, words = ranks.rank_field(layer, store)          # March of the last year
    assert words == "5 years of March", words
    assert rank[0, 1] == 1 and rank[1, 2] == 1, "rising: the last year is the highest"
    assert rank[0, 0] == 2, "year 2 was higher at the first point"
    assert np.all(valid == 5)
    layer.time_index = 12 * 2 + 2                                  # March of year 2
    rank, *_ = ranks.rank_field(layer, store)
    assert rank[0, 0] == 1 and rank[0, 1] == 3


@TS.with_xr
def test_year_by_year_and_the_map():
    from esdtools.render import map_render as mr
    store = TS._Store(_data())
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=12 * 2 + 6,
                         processing={"time_mean": "yearly", "time_mean_months": [6, 7, 8],
                                     "anomaly": "monthly", "rank": True})
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert d.z[0, 0] == 1 and d.z[0, 1] == 3, d.z
    assert "rank among 5 years of JJA (1 = highest)" in d.label, d.label
    assert "[" not in d.label, "a rank has no units"
    assert "record high at" in d.steps
    assert ranks.describe(np.array([1.0, 2.0, np.nan]), np.array([2, 2, 0])).startswith(
        "record high at 50 %")


def test_record_style_bands():
    s = ranks.record_style(64, "temperature")
    assert s["levels_text"] == "0.5, 1.5, 6.5, 58.5, 63.5, 64.5", s["levels_text"]
    assert s["cmap"]["discrete"] == list(ranks.RECORD_COLORS[""]) and s["range"] == "manual"
    assert "1 = warmest on record" in s["cbar_tick_labels"]
    assert "64 = coldest on record" in s["cbar_tick_labels"]
    assert "2nd–6th warmest" in s["cbar_tick_labels"], s["cbar_tick_labels"]
    wet = ranks.record_style(64, "precipitation")
    assert wet["cmap"]["discrete"][0] == ranks.RECORD_COLORS["precipitation"][0]
    assert "wettest on record" in wet["cbar_tick_labels"]
    short = ranks.record_style(5)
    assert short["levels_text"] == "0.5, 1.5, 2.5, 3.5, 4.5, 5.5", short["levels_text"]
    assert ranks.record_style(4)["levels_text"] == "0.5, 1.5, 3.5, 4.5"
    assert ranks.record_style(2)["levels_text"] == "0.5, 1.5, 2.5"
    # Bands go up, always.
    for n in range(2, 40):
        edges = [float(e) for e in ranks.record_style(n)["levels_text"].split(",")]
        assert edges == sorted(set(edges)), (n, edges)


def test_records_only():
    rank = np.array([1.0, 2.0, 5.0, 3.0, np.nan])
    valid = np.array([5.0, 5.0, 5.0, 3.0, 5.0])
    out = ranks.records_only(rank, valid)
    assert out[0] == 1 and np.isnan(out[1]) and out[2] == 5 and out[3] == 5 and np.isnan(out[4])


@TS.with_xr
def test_map_colors_records_and_scripts():
    from esdtools.export import export_code
    from esdtools.render import map_render as mr
    store = TS._Store(_data())
    proc = {"time_mean": "yearly", "time_mean_months": [6, 7, 8], "rank": True}
    layer = dm.LayerSpec(name="T", path="f.nc", variable="tas", time_index=12 * 2 + 6,
                         processing=dict(proc))
    (d,), _p = mr.prepare_layers([layer], store)
    assert d.settings["cmap"]["name"] == "record ranks" and d.settings["range"] == "manual"
    # Restyled on the Plot page: the record colors stay over the layer's own.
    assert mr.layer_settings(d, {"cmap": "viridis"})["cmap"]["name"] == "record ranks"
    # Off: the layer's own colors.
    layer.processing = dict(proc, rank_colors=False)
    (d,), _p = mr.prepare_layers([layer], store)
    assert d.settings["cmap"] != "record ranks" and not d.style_over
    # Records only: the first point (year 2 the highest) and nothing else but lows.
    layer.processing = dict(proc, rank_records=True)
    (d,), _p = mr.prepare_layers([layer], store)
    assert d.z[0, 0] == 1 and np.isnan(d.z[0, 1]), d.z
    assert "records only" in d.label
    # The scripts work the rank out too: run the reader on the stand-in data.
    layer.processing = dict(proc)
    lines = export_code.layer_loader(1, layer, store, set())
    text = "\n".join(lines)
    assert "Rank among 5 years of JJA" in text and ".groupby(year)" in text, text
    # (the xarray the test runs with: the stand-in, or the real one where installed)
    import sys
    ns = {"np": np, "xr": sys.modules["xarray"]}
    exec(text.replace("xr.open_dataset('f.nc')", "DATA"), dict(ns, DATA=store.info.dataset), ns)
    lon, lat, z = ns["load_layer_1"]()
    (d,), _p = mr.prepare_layers([layer], store)
    assert np.array_equal(z, d.z), (z, d.z)
