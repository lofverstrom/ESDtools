"""
geo.py

Distances on the sphere, shared by the Overlays (render/overlays.py), Find
extremes (core/extremes.py) and sections along a path (core/path_section.py),
which each had a copy.

    EARTH_KM                           the Earth's mean radius (km)
    haversine_km(lon0, lat0, lon1, lat1)   great-circle distance (km); arrays
                                       or numbers, broadcast as numpy does
    xyz(lon, lat)                      points on the unit sphere, (..., 3)
    lonlat(v)                          and back
    chord_to_km(chord)                 a k-d tree's straight distance as km

Borrowed: the haversine formula (Sinnott 1984, "Virtues of the haversine",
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
