"""Stations from a table drawn as dots, and line plots with error bars.

Station tables (core/readers.py): positions that don't make a grid become a
"station" dimension with lat/lon (and names), CF featureType point or
timeSeries; Load Data draws them as dots (data_model.auto_dots). A line's
error (render/layer_data._line_error): ± another variable, or low and high
variables, as far from the line as in the file, scaled by the line's units.
"""
import os

import numpy as np
import pytest

pd = pytest.importorskip("pandas")
pytest.importorskip("xarray")

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import readers as R  # noqa: E402


def _write(df, path, how="csv"):
    if how == "csv":
        df.to_csv(path, index=False)
    elif how == "txt":
        df.to_csv(path, index=False, sep="\t")
    return str(path)


# -- stations ------------------------------------------------------------------------------
def test_scattered_points_are_stations(tmp_path):
    rng = np.random.default_rng(0)
    df = pd.DataFrame({"lat": rng.uniform(-60, 70, 30).round(2),
                       "lon": rng.uniform(-170, 170, 30).round(2),
                       "temp": rng.normal(15, 5, 30)})
    ds = R.open_other(_write(df, tmp_path / "st.csv"))
    assert ds["temp"].dims == ("station",) and ds.attrs["featureType"] == "point"
    assert ds["lat"].attrs["units"] == "degrees_north" and ds.sizes["station"] == 30


def test_named_stations_with_time(tmp_path):
    rows = [{"time": t, "name": f"S{i}", "lat": 10.0 * i, "lon": 20.0 * i, "v": i + t.month}
            for t in pd.date_range("2000-01-01", periods=4, freq="MS") for i in range(3)]
    ds = R.open_other(_write(pd.DataFrame(rows), tmp_path / "sts.txt", "txt"))
    assert ds["v"].dims == ("time", "station") and ds["v"].shape == (4, 3)
    assert list(ds["station_name"].values) == ["S0", "S1", "S2"]
    assert ds.attrs["featureType"] == "timeSeries"
    assert ds["v"].values[1, 2] == 2 + 2


def test_grids_written_as_rows_stay_grids(tmp_path):
    full = pd.DataFrame([(la, lo, la + lo) for la in range(-10, 11, 5)
                         for lo in range(0, 50, 10)], columns=["lat", "lon", "val"])
    assert R.open_other(_write(full, tmp_path / "g.csv"))["val"].dims == ("lat", "lon")
    land = full.sample(frac=0.4, random_state=2)   # a regular grid, partly filled
    assert R.open_other(_write(land, tmp_path / "p.csv"))["val"].dims == ("lat", "lon")


def test_stations_are_points_and_drawn_as_dots(tmp_path):
    rng = np.random.default_rng(1)
    df = pd.DataFrame({"station": [f"S{i}" for i in range(12)],
                       "lat": rng.uniform(-50, 50, 12), "lon": rng.uniform(-150, 150, 12),
                       "rain": rng.gamma(2.0, 30.0, 12)})
    path = _write(df, tmp_path / "rain.csv")
    store = dm.DatasetStore()
    var = store.open(path).variables["rain"]
    assert var.grid == "unstructured" and var.points and var.plottable
    layer = dm.LayerSpec(name="Rain", path=path, variable="rain")
    assert dm.auto_dots(layer, var)
    assert layer.plot_type == "gridded" and layer.settings["cells"] == "dots"
    assert dm.plot_type_words(layer) == "Dots"
    layer.plot_type = "filled"                    # chosen since: stays
    assert not dm.auto_dots(layer, var) and layer.plot_type == "filled"


def test_dot_style_is_checked():
    from esdtools.render.fields import dot_style
    st = dot_style({"dot_size": 500, "dot_marker": "evil", "cell_color": "none",
                    "cell_width": 2})
    assert st["size"] == 40.0 and st["marker"] == "o" and st["edge"] == "none"
    assert st["width"] == 0.0
    assert dot_style({})["size"] == 8.0


# -- error bars ---------------------------------------------------------------------------
def _series(tmp_path):
    t = np.arange(2000, 2010)
    z = np.linspace(0.0, 0.9, t.size)
    df = pd.DataFrame({"year": t, "temp": z, "temp_err": np.full(t.size, 0.1),
                       "temp_lo": z - 0.2, "temp_hi": z + 0.3})
    return _write(df, tmp_path / "ts.csv")


def _line(path, **settings):
    store = dm.DatasetStore()
    info = store.open(path)
    layer = dm.LayerSpec(name="T", path=path, variable="temp")
    dm.set_series_view(layer, info.variables["temp"], "line")
    layer.settings.update(settings)
    from esdtools.render import layer_data as LD
    data, problems = LD.prepare_layers([layer], store)
    assert not problems
    return data[0]


def test_error_from_a_variable_and_from_bounds(tmp_path):
    path = _series(tmp_path)
    d = _line(path, err_mode="pm", err_var="temp_err")
    assert d.err is not None and np.allclose(d.err[1] - d.z, 0.1)
    assert d.err_candidates[:1] == ["temp_err"]
    d = _line(path, err_mode="bounds", err_lo="temp_lo", err_hi="temp_hi")
    assert np.allclose(d.z - d.err[0], 0.2) and np.allclose(d.err[1] - d.z, 0.3)
    assert _line(path).err is None, "none asked for"
    d = _line(path, err_mode="pm", err_var="nope")
    assert d.err is None and "no variable nope" in d.err_note


def test_error_follows_units_not_the_anomaly(tmp_path):
    path = _series(tmp_path)
    d = _line(path, err_mode="pm", err_var="temp_err")
    store = dm.DatasetStore()
    info = store.open(path)
    layer = dm.LayerSpec(name="T", path=path, variable="temp",
                         processing={"anomaly": "time"})
    dm.set_series_view(layer, info.variables["temp"], "line")
    layer.settings.update(err_mode="pm", err_var="temp_err")
    from esdtools.render import layer_data as LD
    a = LD.prepare_layers([layer], store)[0][0]
    assert not np.allclose(a.z, d.z), "an anomaly moves the line"
    assert np.allclose(a.err[1] - a.z, 0.1), "not how far its error reaches"


def test_guessing_the_error_variables():
    from esdtools.render.layer_data import guess_error
    assert guess_error("temp", ["temp_lo", "temp_hi", "temp_err"]) == {
        "err_lo": "temp_lo", "err_hi": "temp_hi"}
    assert guess_error("temp", ["temp_sd", "rain"]) == {"err_var": "temp_sd"}
    assert guess_error("temp", ["rain"]) == {}


def test_error_style():
    from esdtools.render.section_render import error_style
    st = error_style({"err_style": "both", "err_alpha": 9, "err_capsize": -1,
                      "color": "#123456"})
    assert st["style"] == "both" and st["alpha"] == 1.0 and st["caps"] == 0.0
    assert st["color"] == "#123456" and error_style({})["style"] == "band"


def test_exported_scripts_carry_dots_and_error_bars(tmp_path):
    pytest.importorskip("cartopy")
    from esdtools.export import section_code
    from esdtools.render import map_render as mr
    path = _series(tmp_path)
    store = dm.DatasetStore()
    info = store.open(path)
    layer = dm.LayerSpec(name="T", path=path, variable="temp")
    dm.set_series_view(layer, info.variables["temp"], "line")
    layer.settings.update(err_mode="bounds", err_lo="temp_lo", err_hi="temp_hi",
                          err_style="both")
    from esdtools.render import layer_data as LD
    data, _p = LD.prepare_layers([layer], store)
    text = section_code.script([layer], data, mr.options_for({}), store, "1.1", 8.0, 4.0)
    assert "ax.fill_between(x, lo, hi" in text and "ax.errorbar(x, z" in text
    assert "def open_other(" in text, "a table: its reader in the script"
    compile(text, "line.py", "exec")
    assert os.path.exists(path)
