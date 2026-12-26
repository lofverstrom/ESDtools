"""Plot: Overlays, Find extremes (core/extremes.py)."""
import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
from esdtools.core import extremes as X  # noqa: E402


def _field():
    lon = np.arange(0.0, 360.0, 2.0)
    lat = np.arange(-60.0, 61.0, 2.0)
    LON, LAT = np.meshgrid(lon, lat)

    def bump(x0, y0, h, w):
        d = X.haversine_km(x0, y0, LON, LAT)
        return h * np.exp(-(d / w) ** 2)
    # A big peak at (100, 10), a shoulder on its flank, a second peak at
    # (250, -20), a deep low at (180, 30), a shallow one at (300, 40).
    z = (bump(100, 10, 10.0, 1500) + bump(115, 10, 1.0, 300) + bump(250, -20, 6.0, 1200)
         - bump(180, 30, 8.0, 1200) - bump(300, 40, 2.0, 800))
    return lon, lat, LON, LAT, z


def test_region_shapes():
    lon = np.array([[10.0, 50.0, 170.0, -170.0]])
    lat = np.array([[0.0, 0.0, 0.0, 0.0]])
    rect = {"kind": "rect", "points": [[160.0, -5.0], [200.0, 5.0]]}       # across 180
    assert X.region_mask(rect, lon, lat).tolist() == [[False, False, True, True]]
    whole = {"kind": "rect", "points": [[-180.0, -90.0], [180.0, 90.0]]}
    assert X.region_mask(whole, lon, lat).all()
    oval = {"kind": "ellipse", "points": [[45.0, 0.0]], "size": [10.0, 5.0]}
    assert X.region_mask(oval, lon, lat).tolist() == [[False, True, False, False]]
    circle = {"kind": "circle", "points": [[180.0, 0.0]], "size": [1200.0]}
    assert X.region_mask(circle, lon, lat).tolist() == [[False, False, True, True]]
    poly = {"kind": "polygon", "points": [[165.0, -5.0], [195.0, -5.0], [180.0, 10.0]]}
    assert X.region_mask(poly, lon, lat).tolist() == [[False, False, True, True]]


def test_maxima_minima_count_and_distance():
    lon, lat, LON, LAT, z = _field()
    inside = np.ones(z.shape, bool)
    top = X.find(z, lon, lat, inside, X.ExtremeOptions(kind="max", count=1))
    assert len(top) == 1 and abs(top[0].lon - 100) < 2.1 and abs(top[0].lat - 10) < 2.1
    two = X.find(z, lon, lat, inside, X.ExtremeOptions(kind="max", count=2))
    assert [round(e.lon) for e in two][1] in (248, 250, 252), "the second peak, not the flank"
    lows = X.find(z, lon, lat, inside, X.ExtremeOptions(kind="min", count=2))
    assert abs(lows[0].lon - 180) < 2.1 and lows[0].value < -7 and abs(lows[1].lon - 300) < 2.1
    both = X.find(z, lon, lat, inside, X.ExtremeOptions(kind="both", count=1))
    assert [e.kind for e in both] == ["max", "min"]
    # Without "local": simply the highest values, kept apart by the distance.
    near = X.find(z, lon, lat, inside, X.ExtremeOptions(count=3, local=False))
    assert all(X.haversine_km(near[0].lon, near[0].lat, e.lon, e.lat) < 600 for e in near)
    apart = X.find(z, lon, lat, inside, X.ExtremeOptions(count=3, local=False,
                                                          distance_km=3000))
    d = X.haversine_km(apart[0].lon, apart[0].lat, apart[1].lon, apart[1].lat)
    assert d >= 3000


def test_height_prominence_and_edge():
    lon, lat, LON, LAT, z = _field()
    inside = np.ones(z.shape, bool)
    many = X.find(z, lon, lat, inside, X.ExtremeOptions(count=10))
    assert any(abs(e.lon - 116) < 5 for e in many) or len(many) >= 2
    # Prominence leaves out the small shoulder on the big peak's flank.
    prom = X.find(z, lon, lat, inside, X.ExtremeOptions(count=10, prominence=3.0))
    assert len(prom) == 2 and all(e.prominence >= 3.0 for e in prom)
    assert abs(prom[0].prominence - (prom[0].value - z.min())) < 1e-9, "the highest: to the bottom"
    tall = X.find(z, lon, lat, inside, X.ExtremeOptions(count=10, height=8.0))
    assert len(tall) == 1 and tall[0].value >= 8.0
    # A region that cuts the big peak's flank: its highest value is on the edge.
    box = (LON >= 120) & (LON <= 140) & (np.abs(LAT) <= 10)
    edge = X.find(z, lon, lat, box, X.ExtremeOptions(count=1, local=False))
    assert edge[0].lon == 120.0
    none = X.find(z, lon, lat, box, X.ExtremeOptions(count=1, local=False, edge=True))
    assert not none or none[0].lon > 120.0
    try:
        X.find(z, lon, lat, np.zeros(z.shape, bool), X.ExtremeOptions())
        raise AssertionError("empty region")
    except ValueError:
        pass
    o = X.ExtremeOptions.from_dict({"count": 999, "kind": "x", "height": "", "prominence": "2"})
    assert o.count == X.MAX_COUNT and o.kind == "max" and o.height is None and o.prominence == 2
    assert X.fmt(12.345, "K") == "12.3 K"


def test_search_on_a_regular_grid():
    lat = np.linspace(-60, 60, 25)
    lon = np.linspace(0, 355, 72)
    LON, LAT = np.meshgrid(lon, lat)
    z = np.exp(-(((LON - 200) / 10) ** 2 + ((LAT - 5) / 10) ** 2))
    item = {"kind": "rect", "points": [[150, -30], [250, 30]], "size": []}
    found = X.search(item, z, lon, lat, X.ExtremeOptions())
    assert len(found) == 1 and found[0].lon == 200 and found[0].lat == 5
    # A region that wraps across 0/360 in -180..180 terms.
    item = {"kind": "rect", "points": [[-170, -30], [-100, 30]], "size": []}
    assert X.search(item, z, lon, lat, X.ExtremeOptions())[0].lon == 200
    with pytest.raises(ValueError):
        X.search({"kind": "rect", "points": [[0, 70], [10, 80]], "size": []},
                  z, lon, lat, X.ExtremeOptions())
