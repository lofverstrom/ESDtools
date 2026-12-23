"""Contours drawn even when PROJ refuses a point Cartopy projects
(pyproj ProjError "Invalid coordinate"); a Plate Carrée map's centre read from
Cartopy 0.26's pm."""
from __future__ import annotations

import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import matplotlib  # noqa: E402
matplotlib.use("Agg")
from matplotlib.axes import Axes  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402

from esdtools.render import grids  # noqa: E402


class ProjError(RuntimeError):
    pass


class _Ortho:
    """A hemisphere seen from above: x = lon/90, y = lat/90 on the near side,
    NaN on the far side (like an Orthographic map)."""
    x_limits = (-1.0, 1.0)
    y_limits = (-1.0, 1.0)
    proj4_params = {"proj": "ortho", "lon_0": 0.0}

    def transform_points(self, src, lon, lat):
        lon = (np.asarray(lon, float) + 180.0) % 360.0 - 180.0
        x = np.where(np.abs(lon) <= 90, lon / 90.0, np.nan)
        y = np.where(np.abs(lon) <= 90, np.asarray(lat, float) / 90.0, np.nan)
        return np.stack([x, y, np.zeros_like(x)], axis=-1)


class _GeoAxes(Axes):
    """Cartopy's GeoAxes as it fails: the contours added, then ProjError."""
    projection = _Ortho()

    def contourf(self, *a, transform=None, **kw):
        super().contourf(*a, **kw)
        raise ProjError("transform error: Invalid coordinate")

    def contour(self, *a, transform=None, **kw):
        super().contour(*a, **kw)
        raise ProjError("transform error: Invalid coordinate")


def _field():
    lon = np.arange(0.0, 360.0, 10.0)
    lat = np.arange(-90.0, 91.0, 10.0)
    return lon, lat, np.cos(np.radians(lat))[:, None] * np.sin(np.radians(lon))[None, :]


def test_contours_drawn_after_proj_error():
    fig = Figure()
    ax = _GeoAxes(fig, (0.1, 0.1, 0.8, 0.8))
    fig.add_axes(ax)
    lon, lat, f = _field()
    m = grids.contour_on_map(ax, object(), "contourf", lon, lat, f, levels=[-1, 0, 1])
    assert len(ax.collections) == 1 and ax.collections[0] is m, "the half-drawn one taken away"
    xmin, xmax = np.nanmin(m.get_paths()[0].vertices[:, 0]), 1.0
    assert -1.0 <= xmin and xmax <= 1.0
    cs = grids.contour_on_map(ax, object(), "contour", lon, lat, f, levels=[0.5])
    assert len(ax.collections) == 2 and ax.collections[1] is cs


def test_other_errors_still_raised():
    class Broken(_GeoAxes):
        def contourf(self, *a, **kw):
            raise ValueError("something else")
    fig = Figure()
    ax = Broken(fig, (0.1, 0.1, 0.8, 0.8))
    lon, lat, f = _field()
    try:
        grids.contour_on_map(ax, object(), "contourf", lon, lat, f, levels=[-1, 0, 1])
        raise AssertionError("must raise")
    except ValueError:
        pass


def test_masked_grid():
    class Crs:
        projection = _Ortho()
    lon, lat, f = _field()
    X, Y, F = grids._masked_grid(Crs(), object(), lon, np.append(lat[:-1], 90.0001), f)
    assert np.all(np.isfinite(X)) and np.all(np.isfinite(Y))
    far = (lon > 90) & (lon < 270)
    assert F.mask[:, far].all() and not F.mask[:, lon == 0].any()


def test_map_center_pm():
    class Pc:
        proj4_params = {"proj": "latlong", "pm": 180.0}
    class Named:
        proj4_params = {"proj": "latlong", "pm": "greenwich"}
    class Eqc:
        proj4_params = {"proj": "eqc", "lon_0": -90}
    assert grids._map_center(Pc()) == 180.0
    assert grids._map_center(Named()) == 0.0
    assert grids._map_center(Eqc()) == -90.0
    assert grids._map_center(object()) == 0.0


# ---------------------------------------------------------------------------
# The field to subtract, with Pre-process steps of its own
# ---------------------------------------------------------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)


def _with_fake_xr(run):
    try:
        import xarray  # noqa: F401
        return run()
    except ImportError:
        pass
    import fake_xr
    sys.modules["xarray"] = fake_xr
    try:
        return run()
    finally:
        sys.modules.pop("xarray", None)


def _stores():
    from esdtools.core import data_model as dm
    import xarray as X
    if hasattr(X, "Variable"):                 # the real one
        DA = lambda v, d, a=None: X.Variable(d, np.asarray(v), a or {})  # noqa: E731

        def DS(variables):
            coords = {k: v for k, v in variables.items() if len(v.dims) == 1 and v.dims[0] == k}
            return X.Dataset({k: v for k, v in variables.items() if k not in coords},
                             coords=coords)
    else:
        import fake_xr
        DA = lambda v, d, a=None: fake_xr.DataArray(v, d, a)  # noqa: E731
        DS = fake_xr.Dataset

    t = np.array([f"{2000 + y}-{m:02d}-15" for y in range(3) for m in range(1, 13)],
                 dtype="datetime64[ns]")
    lat = np.array([-45.0, 45.0])
    lon = np.array([0.0, 90.0, 180.0])

    def ds(values, units):
        return DS({"time": DA(t, ("time",), {"axis": "T"}),
                   "lat": DA(lat, ("lat",), {"units": "degrees_north"}),
                   "lon": DA(lon, ("lon",), {"units": "degrees_east"}),
                   "tas": DA(values, ("time", "lat", "lon"), {"units": units})})

    year = np.repeat(np.arange(3), 12)[:, None, None]
    data = ds(280.0 + year + np.zeros((36, 2, 3)), "K")       # 280, 281, 282 K by year
    ref = ds(5.0 + 2 * year + np.zeros((36, 2, 3)), "degC")   # 5, 7, 9 °C: mean 7 °C

    class Store:
        def __init__(self):
            self.infos = {}
            for path, d in (("a.nc", data), ("b.nc", ref)):
                info = dm.DatasetInfo(path, d, "netcdf")
                for name in d.variables:
                    info.variables[name] = dm.describe_variable(d, name)
                self.infos[path] = info

        def open(self, path):
            return self.infos[path]

        get = open
    return Store()


def test_reference_with_its_own_steps():
    def run():
        from esdtools.core import data_model as dm
        from esdtools.core import reference as R
        from esdtools.render import map_render as mr
        store = _stores()
        base = {"unit_to": "degC", "anomaly": "field", "ref_file": "b.nc", "ref_var": "tas"}
        layer = dm.LayerSpec(name="A", path="a.nc", variable="tas", time_index=24,
                             processing=dict(base))
        # As before: the reference is taken as in the layer's units (K), step 25: 9 "K".
        (d,), problems = mr.prepare_layers([layer], store)
        assert np.allclose(d.z, (282.0 - 273.15) - (9.0 - 273.15)), (d.z, problems)
        # Its own steps: the mean over every step, in °C: 7 °C; the data 282 K = 8.85 °C.
        own = {"time_mean": "all", "time_weights": "equal", "anomaly": "zonal", "ref_file": "x.nc"}
        layer.processing = dict(base, ref_processing=own)
        assert R.own_steps(layer.processing) == {"time_mean": "all", "time_weights": "equal"}
        assert R.has_own_steps(layer.processing)
        assert "averages" in R.describe_own_steps(layer.processing)
        (d,), problems = mr.prepare_layers([layer], store)
        assert not problems, problems
        assert np.allclose(d.z, (282.0 - 273.15) - 7.0), d.z
        # Units that don't match are said.
        layer.processing = dict(base, unit_to="", ref_processing={"time_mean": "all"})
        (d,), problems = mr.prepare_layers([layer], store)
        assert any("°C" in p or "degC" in p for p in problems), problems
    _with_fake_xr(run)


def test_anomaly_step_subtracts_a_processed_reference_as_it_is():
    from esdtools.core import preprocess as P
    z = np.full((2, 3), 10.0)
    out, label, done, problem = P.apply(z, np.arange(3.0), np.arange(2.0), "K",
                                        {"anomaly": "field", "scale": 2.0},
                                        reference=np.full((2, 3), 4.0))
    assert np.allclose(out, 20 - 8)                          # as read: scaled like the data
    out, label, done, problem = P.apply(z, np.arange(3.0), np.arange(2.0), "K",
                                        {"anomaly": "field", "scale": 2.0},
                                        reference=np.full((2, 3), 4.0), reference_units="K")
    assert np.allclose(out, 20 - 4) and not problem          # its own steps: as it is
