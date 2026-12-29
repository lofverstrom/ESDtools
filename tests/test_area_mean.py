"""The area-weighted mean on the map (core/area_mean.py): weighted by the
cells' areas, over the whole field or the view's box, and the share of the
area the significance dots cover."""
import os
import sys
from types import SimpleNamespace

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.core import area_mean as AM  # noqa: E402


class Sig:
    words = "significant at 95 %"

    def significant(self, p):
        with np.errstate(invalid="ignore"):
            return np.isfinite(p) & (p <= 0.05)


def _layer(z, lon, lat, **kw):
    d = SimpleNamespace(kind="filled", name="T", units="degC", view="map", z=z, lon=lon,
                        lat=lat, settings={}, pvalue=None, sig=None, probe_cache={})
    for k, v in kw.items():
        setattr(d, k, v)
    return d


def test_weighted_by_area():
    lat = np.array([-80.0, 0.0, 80.0])          # rows 80 degrees apart
    lon = np.arange(0.0, 360.0, 90.0)
    z = np.zeros((3, 4))
    z[1] = 10.0                                  # warm only at the equator
    m = AM.area_mean(_layer(z, lon, lat))
    # Each row's band: -90..-40, -40..40, 40..90 (sin of the edges).
    s = np.sin(np.deg2rad([-90.0, -40.0, 40.0, 90.0]))
    w = np.diff(s)
    assert abs(m.value - 10.0 * w[1] / w.sum()) < 1e-9, "the equator counts most"
    assert m.value > 10.0 / 3, "more than the plain mean"
    assert m.region == "the whole field" and m.points == 12
    assert m.text().startswith("+") and "°C" in m.text()


def test_missing_and_box():
    lat = np.linspace(-89.5, 89.5, 180)
    lon = np.arange(0.5, 360.0, 1.0)
    LON, LAT = np.meshgrid(lon, lat)
    z = np.where(LAT > 0, 1.0, -1.0)
    m = AM.area_mean(_layer(z, lon, lat))
    assert abs(m.value) < 1e-9, "the two halves balance"
    north = AM.area_mean(_layer(z, lon, lat), box=(-30.0, 60.0, 10.0, 80.0))
    assert abs(north.value - 1.0) < 1e-9 and north.region == "10°N–80°N, 30°W–60°E"
    across = AM.in_box(np.array([170.0, 179.0, -175.0, 0.0]), np.zeros(4),
                       (160.0, 200.0, -10.0, 10.0))
    assert across.tolist() == [True, True, True, False], "across the date line"
    z2 = z.copy()
    z2[LAT < 0] = np.nan                         # a region mask: only the north counts
    assert abs(AM.area_mean(_layer(z2, lon, lat)).value - 1.0) < 1e-9
    assert AM.area_mean(_layer(np.full_like(z, np.nan), lon, lat)) is None


def test_dots_share_of_the_area():
    lat = np.linspace(-89.5, 89.5, 180)
    lon = np.arange(0.5, 360.0, 1.0)
    LON, LAT = np.meshgrid(lon, lat)
    p = np.where(np.abs(LAT) < 30, 0.01, 0.5)    # significant in the tropics
    d = _layer(np.ones_like(LAT), lon, lat, pvalue=p, sig=Sig())
    m = AM.area_mean(d)
    assert abs(m.sig_fraction - 0.5) < 0.01, m.sig_fraction   # sin(30°) of the sphere
    assert "dots on 50 % of the area" in m.text()
    d.settings = {"sig_mark": "not"}
    assert abs(AM.area_mean(d).sig_fraction - 0.5) < 0.01
    d.settings = {"sig_show": False}
    assert AM.area_mean(d).sig_fraction is None


def test_curvilinear_and_which_layer():
    lat2 = np.repeat(np.linspace(-60, 60, 13)[:, None], 24, axis=1)
    lon2 = np.repeat(np.arange(0.0, 360.0, 15.0)[None, :], 13, axis=0)
    z = np.cos(np.deg2rad(lat2))
    m = AM.area_mean(_layer(z, lon2, lat2))
    assert m is not None and 0.0 < m.value < 1.0
    lines = _layer(z * 0 + 5.0, lon2, lat2, kind="contour")
    shaded = _layer(z * 0 + 2.0, lon2, lat2)
    vec = _layer(None, lon2, lat2, kind="vector")
    assert AM.map_mean([shaded, lines, vec]).value == 2.0, "a shaded layer first"
    assert AM.map_mean([lines]).value == 5.0
    assert AM.map_mean([vec]) is None
