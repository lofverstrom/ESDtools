"""A region's record as a line layer (the region window's Add as a line
layer): a line along time, its area mean over a box (LayerSpec.where), the
same numbers as the window's (core/region_series.py), and an exported
script that writes the region and gives the same numbers again."""
import copy
import os

import numpy as np
import pytest

xr = pytest.importorskip("xarray")
pd = pytest.importorskip("pandas")

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import region_series as RS  # noqa: E402
from esdtools.render import layer_data as LD  # noqa: E402

BOXES = ((-170.0, -120.0, -5.0, 5.0),        # Niño 3.4
         (170.0, -170.0, -20.0, 20.0),       # across the date line
         (0.0, 60.0, 30.0, 60.0),
         (-180.0, 180.0, -90.0, 90.0))       # the globe


def _file(tmp_path):
    rng = np.random.default_rng(1)
    t = pd.date_range("2000-01-01", periods=36, freq="MS") + pd.Timedelta(days=14)
    lat = np.linspace(-87.5, 87.5, 36)
    lon = np.arange(0, 360, 10.0)
    z = (15 + 10 * np.cos(np.radians(lat))[None, :, None]
         + 3 * np.sin(np.arange(36) * 2 * np.pi / 12)[:, None, None]
         + rng.normal(0, 0.5, (36, 36, 36)))
    path = str(tmp_path / "t.nc")
    xr.Dataset({"tas": (("time", "lat", "lon"), z, {"units": "degC", "long_name": "temp"})},
               coords={"time": t, "lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    return path


def _line(base, box):
    line = dm.LayerSpec.from_dict(copy.deepcopy(base.to_dict()))
    line.uid = dm.LayerSpec().uid
    line.view, line.axes, line.plot_type = "hovmoller", {"y": ""}, "line"
    line.where = {"mode": "region", "lon0": box[0], "lon1": box[1], "lat0": box[2],
                  "lat1": box[3]}
    return line


@pytest.mark.parametrize("box", BOXES)
def test_the_line_is_the_windows_series(tmp_path, box):
    path = _file(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    base = dm.LayerSpec(name="Layer 1", path=path, variable="tas")
    drawn, _ = LD.prepare_layers([base], store)
    series = RS.region_series(base, store, box, map_layer=drawn[0])
    out, problems = LD.prepare_layers([_line(base, box)], store)
    assert not problems and out[0].view == "line"
    assert np.allclose(np.asarray(out[0].z, float).ravel(), series.values, atol=1e-5)


@pytest.mark.parametrize("anomaly", ["time", "monthly"])
def test_an_anomaly_too(tmp_path, anomaly):
    path = _file(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    base = dm.LayerSpec(name="Layer 1", path=path, variable="tas",
                        processing={"anomaly": anomaly})
    drawn, _ = LD.prepare_layers([base], store)
    series = RS.region_series(base, store, BOXES[0], map_layer=drawn[0])
    assert series.map_anomaly
    out, _ = LD.prepare_layers([_line(base, BOXES[0])], store)
    # (the mean then the anomaly, or the other way round: the same but for rounding)
    assert np.allclose(np.asarray(out[0].z, float).ravel(), series.anomaly, atol=2e-3)


@pytest.mark.parametrize("box", BOXES)
def test_an_exported_script_writes_the_region(tmp_path, box, monkeypatch):
    pytest.importorskip("matplotlib")
    import matplotlib
    matplotlib.use("Agg")
    from esdtools.export import section_code
    from esdtools.render import map_render as mr
    path = _file(tmp_path)
    store = dm.DatasetStore()
    store.open(path)
    line = _line(dm.LayerSpec(name="Layer 1", path=path, variable="tas"), box)
    data, _ = LD.prepare_layers([line], store)
    text = section_code.script([line], data, mr.options_for({}), store, "1.2", 8.0, 4.0)
    assert "isn't written here" not in text
    assert "The area-weighted mean over the region" in text
    assert "lo - -" not in text
    monkeypatch.chdir(tmp_path)
    ns = {"__name__": "region_line"}
    exec(compile(text, "region_line.py", "exec"), ns)
    _x, z = ns["load_layer_1"]()
    assert np.allclose(np.asarray(z, float), np.asarray(data[0].z, float).ravel(), atol=1e-9)
    assert os.path.exists(path)
