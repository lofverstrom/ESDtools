"""Lighter on memory and quicker. Bounded caches (core/lru.py), a
time mean read in pieces, the nearest grid points by a sorted search, float32
fields kept float32, meshes shared between time steps, a range scan without
a copy, the layout key without the frame's words."""
from __future__ import annotations

import os
import sys
import warnings

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from esdtools.core import lru  # noqa: E402


def test_byte_lru_keeps_the_newest_within_budget():
    c = lru.ByteLRU("test", budget_mb=1, max_items=10)
    a = np.zeros(100_000)                       # 0.8 MB
    c.put(("/d/a.nc", 1), a)
    assert c.get(("/d/a.nc", 1)) is a
    c.put(("/d/b.nc", 1), np.zeros(50_000))     # 0.4 MB: a goes (over 1 MB)
    assert c.get(("/d/a.nc", 1)) is None and c.get(("/d/b.nc", 1)) is not None
    big = np.zeros(1_000_000)                   # 8 MB: handed back, not kept
    assert c.put(("/d/c.nc", 1), big) is big and ("/d/c.nc", 1) not in c
    c.put(("/d/b.nc", 2), (np.zeros(10), "how"))
    assert lru.nbytes((np.zeros(10), "how")) == 80
    lru.forget_path("/d/b.nc")
    assert len(c) == 0
    small = lru.ByteLRU("count", budget_mb=10, max_items=2)
    for i in range(3):
        small.put(i, np.zeros(1))
    assert 0 not in small and 2 in small


class _DA:
    """Just what the chunked time mean asks of a DataArray."""

    def __init__(self, values, dims):
        self.values, self.dims = np.asarray(values), tuple(dims)
        self.dtype = self.values.dtype
        self.chunks = None

    @property
    def sizes(self):
        return dict(zip(self.dims, self.values.shape, strict=True))

    def isel(self, sel, drop=False):
        idx = tuple(sel.get(d, slice(None)) for d in self.dims)
        dims = tuple(d for d in self.dims if not isinstance(sel.get(d), int))
        return _DA(self.values[idx], dims)

    def copy(self, data=None):
        return _DA(self.values if data is None else data, self.dims)


def test_chunked_time_mean_matches_the_mean():
    from esdtools.core import data_model as dm
    rng = np.random.default_rng(1)
    v = rng.normal(size=(150, 4, 5)).astype(np.float32)
    v[3:90, 1, 2] = np.nan
    v[:, 0, 0] = np.nan                          # never any data: NaN
    got = dm._chunked_time_mean(_DA(v, ("time", "lat", "lon")), "time")
    with np.errstate(invalid="ignore"), warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)    # the all-NaN column: NaN, as wanted
        want = np.nanmean(v.astype(float), axis=0)
    assert got.dims == ("lat", "lon") and got.values.dtype == np.float32
    assert np.isnan(got.values[0, 0])
    ok = np.isfinite(want)
    assert np.allclose(got.values[ok], want[ok], atol=1e-5)


def test_nearest_index_is_the_nearest():
    from esdtools.core import mesh
    from esdtools.render import layer_data as L
    rng = np.random.default_rng(0)
    for mlat in (np.linspace(-89.5, 89.5, 180), np.linspace(89.5, -89.5, 180)):
        lat = rng.uniform(-90, 90, 400)
        j = L.nearest_index(mlat, lat)
        brute = np.abs(mlat[None, :] - lat[:, None]).min(axis=1)
        assert np.allclose(np.abs(mlat[j] - lat), brute)
    mlon = np.arange(0.5, 360.0, 1.0)
    lon = rng.uniform(-180, 360, 400)
    i = L.nearest_index(mlon, lon, periodic=True)
    brute = np.abs(mesh.wrap180(mlon[None, :] - lon[:, None])).min(axis=1)
    assert np.allclose(np.abs(mesh.wrap180(mlon[i] - lon)), brute)


def test_fields_stay_float32():
    from esdtools.render import layer_data as L
    a = np.ones((3, 4), np.float32)
    assert L._as_field(a) is a
    assert L._as_field(np.ones(3, np.int16)).dtype == np.float64
    assert L._as_field(np.ones(3)).dtype == np.float64


def test_meshes_shared_between_time_steps():
    from esdtools.core import mesh
    lat, lon = np.meshgrid(np.linspace(-60, 60, 12), np.linspace(0, 350, 20), indexing="ij")
    mesh.forget_shared_meshes()
    first = mesh.get_mesh({}, lon, lat, 0.0, True)
    again = mesh.get_mesh({}, lon.copy(), lat.copy(), 0.0, True)   # a new step's layer
    assert again is first
    other = mesh.get_mesh({}, lon + 1.0, lat, 0.0, True)
    assert other is not first
    cells = mesh.get_cell_mesh({}, lon, lat, 0.0, True)
    assert mesh.get_cell_mesh({}, lon.copy(), lat, 0.0, True) is cells


def test_range_scan():
    from esdtools.render import levels as L
    z = np.array([[np.nan, 1.0], [np.inf, -3.0]])
    assert L._scan_minmax(z) == (-3.0, 1.0)
    assert L._scan_minmax(np.full(3, np.nan)) is None
    assert L._scan_minmax(np.array([2, 5], np.int16)) == (2.0, 5.0)
    assert L._scan_minmax(np.ones(4, np.float32) * 2) == (2.0, 2.0)


def test_vector_key_on_a_large_field():
    from esdtools.render import vectors as V
    rng = np.random.default_rng(2)
    u = rng.normal(5, 1, 3_000_000)
    v = np.zeros_like(u)
    assert V._nice_key_now(u, v) == V._nice_key_now(u[:900_000], v[:900_000])


def test_layout_key_ignores_the_frame_words_titles_dont_use():
    import test_speed as TS
    from esdtools.render import layered

    @TS.with_fakes
    def go():
        layers = TS._layers()
        a = {"frame": {"date": "2000-01-01", "step": "1"}}
        b = {"frame": {"date": "2000-01-02", "step": "2"}}
        key = lambda o: layered._geometry_key(TS.STATE, layers, 700, 420, 100.0, o)  # noqa
        assert key(a) == key(b), "no title uses them: the same layout"
        ta = dict(a, titles={"left": "T on {date}"})
        tb = dict(b, titles={"left": "T on {date}"})
        assert key(ta) != key(tb), "a title with {date}: drawn again"
    go()


def test_stepping_keeps_the_map_part():
    """A new time step (new data, new frame words) redraws the layers only:
    the layout stays, and the picture is the one-pass one."""
    import test_speed as TS
    from esdtools.render import map_render as mr

    @TS.with_fakes
    def go():
        cache = mr.LayerCache()
        layers = TS._layers()
        for frame in ("2000-01-01", "2000-01-01"):
            mr.render_view(TS.STATE, layers, 700, 420, 100.0,
                           {"thin": False, "frame": {"date": frame}}, 0, cache)
        geometry = cache.geometry
        nxt = TS._layers()
        for d in nxt:
            d.z = None if d.z is None else d.z * 1.1      # the next step's data
        opts = {"thin": False, "frame": {"date": "2000-01-02"}}
        got = mr.render_view(TS.STATE, nxt, 700, 420, 100.0, opts, 0, cache)[0]
        assert cache.geometry == geometry, "the same layout: parts reused"
        want = mr.render_view(TS.STATE, nxt, 700, 420, 100.0, opts)[0]
        # (stacking see-through parts rounds a little differently: a few levels)
        assert TS._diff(got, want) <= 6
    go()
