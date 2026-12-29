"""core/geo.py's shared helpers: nearest points and longitude ranges, and the
colour pair in core/color_math.py now on matplotlib."""
import numpy as np

from esdtools.core import color_math as CM
from esdtools.core import geo


def test_nearest_matches_a_full_search():
    rng = np.random.default_rng(3)
    lon, lat = rng.uniform(-180, 180, 500), rng.uniform(-90, 90, 500)
    lon[7] = np.nan                                   # never picked
    qlon, qlat = rng.uniform(-180, 180, 200), rng.uniform(-90, 90, 200)
    k, km = geo.nearest(lon, lat, qlon, qlat)
    d = geo.haversine_km(lon[None, :], lat[None, :], qlon[:, None], qlat[:, None])
    d[:, 7] = np.inf
    assert (k == np.argmin(d, axis=1)).all()
    assert np.allclose(km, d.min(axis=1), rtol=1e-9, atol=1e-6)


def test_in_lon_range():
    lon = np.array([-179.0, -10.0, 0.0, 10.0, 170.0, 179.0, 190.0, 350.0, np.nan])
    assert geo.in_lon_range(lon, 170, -170).tolist() == [
        True, False, False, False, True, True, True, False, False]     # across the date line
    assert geo.in_lon_range(lon, -10, 10).tolist() == [
        False, True, True, True, False, False, False, True, False]     # 350 is -10
    assert geo.in_lon_range(lon, 0, 360).all()                          # every longitude
    assert geo.in_lon_range(lon, 180, -180).all()                       # a whole turn
    assert geo.in_lon_range(lon, 359.5, -170).tolist() == geo.in_lon_range(lon, -0.5, 190).tolist()


def test_hex_pair_round_trips_and_rounds_as_before():
    for i in range(256):
        h = "#{0:02X}{0:02X}{0:02X}".format(i)
        assert CM.rgb_to_hex(CM.hex_to_rgb(h)) == h
    assert CM.rgb_to_hex((1.2, -0.1, 0.5)) == "#FF0080"     # clipped; round half to even
    assert CM.hex_to_rgb("#3366cc") == (0.2, 0.4, 0.8)
