"""Gridline labels Inside and On lines drawn (whether a
label is on the map is worked out from the map's own edge, not from the
axes' patch, which isn't placed until the map is drawn), On lines' own
range and spacing; labels placed by hand typed to a place; coordinates:
the surest latitude and longitude (lat, not LANDM_COSLAT), and any of the
file's to pick from."""
import types

import numpy as np

from esdtools.core import data_model as dm
from esdtools.core.steps import coords as CS
from esdtools.maps import codegen as cg
from esdtools.render import overlays as ov
from test_map_edge import _Ax, _run


def _st(**ls):
    return cg.normalize({"projection": "PlateCarree", "content": {"label_style": ls}})


def test_on_lines_their_own_range_and_spacing():
    st = _st(place="along", along_lons=[-50.0], along_lats=[60.0], lats_from=40.0,
             lats_to=80.0, lats_every=10.0, lons_every=20.0)
    ls = cg.label_spec(st["content"])
    assert (ls["lats_from"], ls["lats_to"], ls["lats_every"]) == (40.0, 80.0, 10.0)
    ax = _Ax((-180, 180), (-90, 90))
    _run(cg.label_look_lines(st, True) + cg.along_label_lines(st), ax)
    lats = sorted(y for x, y, _w in ax.texts if x == -50)
    assert lats == [40.0, 50.0, 70.0, 80.0], lats   # (60: the crossing, a longitude's)
    lons = sorted(x for x, y, _w in ax.texts if y == 60)
    assert len(lons) >= 15 and all(abs(v % 20) < 1e-9 for v in lons), lons


def test_labels_outside_the_wedge_left_out():
    st = cg.normalize({"projection": "PlateCarree",
                       "content": {"edge": {"shape": "wedge", "lon0": -60, "lon1": 0,
                                            "lat0": 20, "lat1": 60},
                                   "label_style": {"place": "along", "along_lons": [-30.0],
                                                   "along_lats": [40.0]}}})
    ax = _Ax((-180, 180), (-90, 90))
    lines = cg.wedge_lines(st, "ax") + cg.label_look_lines(st, True) + cg.along_label_lines(st)
    _run(lines, ax)
    assert ax.texts, "drawn"
    assert all(-60 <= x <= 0 and 20 <= y <= 60 for x, y, _w in ax.texts), ax.texts


def test_a_hand_label_typed_to_a_place():
    it = ov.grid_label(12.0, 58.0, [], 10.0, {"grid": "lat"})
    moved = ov.set_grid_point(it, 25.0, 60.0)
    assert moved["points"][0] == [25.0, 60.0] and moved["text"] == "60°N"
    assert moved["grid_snap"] == "line", "still on a gridline: keeps to it"
    off = ov.set_grid_point(it, 25.0, 63.5)
    assert off["points"][0] == [25.0, 63.5] and off["grid_snap"] == "none"
    assert off["text"] == "63.5°N"


class _Var:
    def __init__(self, dims, values, **attrs):
        self.dims = dims
        self.values = np.asarray(values, float)
        self.attrs = attrs
        self.dtype = self.values.dtype
        self.size = self.values.size
        self.shape = self.values.shape
        self.ndim = self.values.ndim


def _ncol_file():
    n = 6
    return types.SimpleNamespace(variables={
        "PHIS": _Var(("ncol",), np.arange(n) * 100.0, long_name="surface geopotential"),
        "LANDM_COSLAT": _Var(("ncol",), np.linspace(0, 1, n),
                             long_name="smoothed land fraction"),
        "lat": _Var(("ncol",), np.linspace(-80, 80, n), long_name="latitude",
                    units="degrees_north"),
        "lon": _Var(("ncol",), np.linspace(0, 350, n), long_name="longitude",
                    units="degrees_east"),
        "area": _Var(("ncol",), np.full(n, 0.01), units="m")})


def test_the_surest_latitude():
    ds = _ncol_file()
    assert dm._coord_role(ds, "LANDM_COSLAT") == "other", "its long name says otherwise"
    assert dm._coord_role(ds, "lat") == "lat"
    assert dm.coord_score(ds, "lat", "lat") > dm.coord_score(ds, "LANDM_COSLAT", "lat")


def test_any_of_the_files_coordinates_to_pick():
    ds = _ncol_file()
    var = dm.VarInfo("PHIS", dims=("ncol",), shape=(6,), lat_name="lat", lon_name="lon",
                     grid="unstructured")
    info = types.SimpleNamespace(dataset=ds, variables={"PHIS": var})
    lats, lons = CS.coordinate_choices(info, var)
    assert lats[0] == "lat" and "LANDM_COSLAT" in lats and "PHIS" not in lats
    assert lons[0] == "lon" and "lat" in lons
