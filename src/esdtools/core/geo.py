"""
geo.py

Distances on the Earth, shared by the Overlays (render/overlays.py), Find
extremes (core/extremes.py) and sections along a path (core/path_section.py).
Distances, directions and the lines between points are geodesics on the WGS84
ellipsoid (cartopy's Geodesic, as the map's circles and great-circle lines
are drawn), or on the sphere when cartopy isn't there.

    distance_km(lon0, lat0, lon1, lat1)    geodesic distance (km); arrays broadcast
    destination(lon, lat, bearing, km)     the point that far along that bearing
    geodesic_points(lon0, lat0, lon1, lat1, n)   n points along the geodesic

    EARTH_KM                           the Earth's mean radius (km)
    haversine_km(lon0, lat0, lon1, lat1)   great-circle distance (km); arrays
                                       or numbers, broadcast as numpy does
    xyz(lon, lat)                      points on the unit sphere, (..., 3)
    lonlat(v)                          and back
    chord_to_km(chord)                 a k-d tree's straight distance as km
    nearest(lon, lat, at_lon, at_lat)  the nearest of many points, and how far (km)
    in_lon_range(lon, lon0, lon1)      inside a longitude range, the date line too

Borrowed: cartopy.geodesic.Geodesic (Karney 2013, "Algorithms for
geodesics", J. Geodesy 87, 43-55, through PROJ) on WGS84; the haversine formula (Sinnott 1984, "Virtues of the haversine",
Sky and Telescope 68(2), 159; https://en.wikipedia.org/wiki/Haversine_formula)
and the IUGG mean radius R1 = 6371.0088 km (Moritz 1980, Geodetic Reference
System 1980).
"""
from __future__ import annotations

import numpy as np

#: The Earth's mean radius, km (IUGG R1).
EARTH_KM = 6371.0088


def haversine_km(lon0, lat0, lon1, lat1):
    """The great-circle distance (km) between (lon0, lat0) and (lon1, lat1),
    in degrees: a number for numbers, an array for arrays."""
    p0, p1 = np.radians(lat0), np.radians(lat1)
    dp = p1 - p0
    dl = np.radians(np.asarray(lon1, dtype=float) - lon0)
    a = np.sin(dp / 2) ** 2 + np.cos(p0) * np.cos(p1) * np.sin(dl / 2) ** 2
    return 2 * EARTH_KM * np.arcsin(np.sqrt(np.clip(a, 0.0, 1.0)))


def xyz(lon, lat) -> np.ndarray:
    """Points (degrees) on the unit sphere: (..., 3), x towards (0°E, 0°N),
    z towards the north pole."""
    lo = np.radians(np.asarray(lon, dtype=float))
    la = np.radians(np.asarray(lat, dtype=float))
    return np.stack([np.cos(la) * np.cos(lo), np.cos(la) * np.sin(lo), np.sin(la)], axis=-1)


def lonlat(v):
    """(lon, lat) in degrees of points (..., 3) on, or off, the unit sphere."""
    v = np.asarray(v, dtype=float)
    with np.errstate(invalid="ignore", divide="ignore"):
        v = v / np.linalg.norm(v, axis=-1, keepdims=True)
    lon = np.degrees(np.arctan2(v[..., 1], v[..., 0]))
    lat = np.degrees(np.arcsin(np.clip(v[..., 2], -1.0, 1.0)))
    return lon, lat


def chord_to_km(chord, radius_km: float = EARTH_KM):
    """The great-circle distance (km) of a straight chord between two points
    of the unit sphere (as scipy's k-d tree gives it)."""
    return 2.0 * radius_km * np.arcsin(np.clip(np.asarray(chord, dtype=float) / 2.0, 0.0, 1.0))


def nearest(lon, lat, at_lon, at_lat, radius_km: float = EARTH_KM):
    """(flat index into lon/lat of the point nearest each (at_lon, at_lat), its
    great-circle distance in km). Points with a missing coordinate are never
    picked. Borrowed: scipy.spatial.cKDTree on unit vectors, whose straight
    (chord) distance orders points as the great-circle distance does."""
    from scipy.spatial import cKDTree
    pts = xyz(np.ravel(lon), np.ravel(lat))
    ok = np.all(np.isfinite(pts), axis=1)
    where = np.flatnonzero(ok)
    chord, k = cKDTree(pts[ok]).query(xyz(np.ravel(at_lon), np.ravel(at_lat)))
    return where[k], chord_to_km(chord, radius_km)


def in_lon_range(lon, lon0: float, lon1: float, tol: float = 1e-9) -> np.ndarray:
    """True where `lon` lies from lon0 eastwards to lon1 (degrees, any
    convention: -180..180 or 0..360; lon1 < lon0 or past 180 crosses the date
    line). A range of 360 degrees or more holds every longitude, as does one
    from a longitude to the same place a whole turn away (180 to -180), and
    then even a missing longitude counts as inside (the latitude decides);
    otherwise a missing longitude is never inside."""
    lon = np.asarray(lon, dtype=float)
    lon0, lon1 = float(lon0), float(lon1)
    span = (lon1 - lon0) % 360.0
    if lon1 - lon0 >= 360.0 or (span == 0.0 and lon1 != lon0):
        return np.ones(lon.shape, bool)
    with np.errstate(invalid="ignore"):
        return ((lon - lon0) % 360.0) <= span + tol


# ---------------------------------------------------------------------------
# Geodesics on WGS84 (cartopy), the sphere as the fallback
# ---------------------------------------------------------------------------
_GEOD = []


def _geodesic():
    """cartopy's WGS84 Geodesic, made once; None without cartopy."""
    if not _GEOD:
        try:
            from cartopy.geodesic import Geodesic
            _GEOD.append(Geodesic())
        except Exception:                      # noqa: BLE001 - no cartopy: the sphere
            _GEOD.append(None)
    return _GEOD[0]


def distance_km(lon0, lat0, lon1, lat1):
    """The geodesic distance (km) between (lon0, lat0) and (lon1, lat1), in
    degrees, on WGS84: a number for numbers, an array for arrays (broadcast
    as numpy does)."""
    g = _geodesic()
    if g is None:
        return haversine_km(lon0, lat0, lon1, lat1)
    a, b, c, d = np.broadcast_arrays(*(np.asarray(v, dtype=float)
                                       for v in (lon0, lat0, lon1, lat1)))
    if a.size == 0:
        return np.zeros(a.shape)
    out = np.asarray(g.inverse(np.column_stack([a.ravel(), b.ravel()]),
                               np.column_stack([c.ravel(), d.ravel()])))[:, 0] / 1000.0
    out = out.reshape(a.shape)
    return float(out) if out.ndim == 0 else out


def _azimuth(lon0, lat0, lon1, lat1) -> float:
    g = _geodesic()
    return float(np.asarray(g.inverse([lon0, lat0], [lon1, lat1]))[0, 1])


def destination(lon: float, lat: float, bearing_deg: float, dist_km: float):
    """(lon, lat) of the point `dist_km` from (lon, lat) along `bearing_deg`
    (clockwise from north), on WGS84 (the sphere without cartopy)."""
    g = _geodesic()
    if g is None:
        import math
        d = dist_km / EARTH_KM
        b = math.radians(bearing_deg)
        p1, l1 = math.radians(lat), math.radians(lon)
        p2 = math.asin(math.sin(p1) * math.cos(d) + math.cos(p1) * math.sin(d) * math.cos(b))
        l2 = l1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(p1),
                             math.cos(d) - math.sin(p1) * math.sin(p2))
        return math.degrees(l2), math.degrees(p2)
    out = np.asarray(g.direct([lon, lat], bearing_deg, dist_km * 1000.0))[0]
    return float(out[0]), float(out[1])


def geodesic_points(lon0: float, lat0: float, lon1: float, lat1: float, n: int):
    """(lon, lat) of `n` points evenly along the geodesic from the first point
    to the second (both ends included), on WGS84; on the sphere without
    cartopy (the great circle, by slerp of the unit vectors)."""
    n = max(2, int(n))
    g = _geodesic()
    if g is None:
        a, b = xyz(lon0, lat0), xyz(lon1, lat1)
        omega = float(np.arccos(np.clip(np.dot(a, b), -1.0, 1.0)))
        t = np.linspace(0.0, 1.0, n)[:, None]
        if omega < 1e-12:
            v = np.repeat(a[None, :], n, axis=0)
        else:
            v = (np.sin((1 - t) * omega) * a + np.sin(t * omega) * b) / np.sin(omega)
        return lonlat(v)
    dist_m = float(np.asarray(g.inverse([lon0, lat0], [lon1, lat1]))[0, 0])
    if dist_m < 1e-6:
        return np.full(n, float(lon0)), np.full(n, float(lat0))
    az = _azimuth(lon0, lat0, lon1, lat1)
    s = np.linspace(0.0, dist_m, n)
    out = np.asarray(g.direct(np.tile([lon0, lat0], (n, 1)), np.full(n, az), s))
    lon, lat = out[:, 0].copy(), out[:, 1].copy()
    lon[-1], lat[-1] = lon1, lat1                  # (the end exactly)
    return lon, lat
