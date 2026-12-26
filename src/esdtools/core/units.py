"""
units.py

Unit conversions for the Pre-process page. No Qt, no xarray.

Units are recognised from the many ways files write them ("K", "degK",
"kelvin"; "m s-1", "m/s", "m s**-1"; "kg m-2 s-1" ...), reduced to a short
key, and converted along a table of linear conversions:

    new = old * scale + offset

Every conversion works in both directions (the reverse is worked out, not
typed twice), and conversions chain: K -> degC -> degF is found even though
only K <-> degC and degC <-> degF are listed.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

#: Seconds in a day, for precipitation rates.
DAY_S = 86400.0
#: Densities (kg m-3) to turn a volume transport into a mass transport:
#: sea water (a typical surface value; the ocean's MOC, heat and salt
#: transports) and fresh water (rivers, runoff).
SEAWATER_DENSITY = 1025.0
FRESHWATER_DENSITY = 1000.0
#: The one used unless the Pre-process page says otherwise: sea water.
WATER_DENSITY = SEAWATER_DENSITY
#: Standard gravity (m s-2): geopotential (m2/s2) = geopotential height (m)
#: x g0. The value of the WMO's definition of geopotential height, used by
#: ECMWF (ERA5, CARRA) and the CF conventions' standard names (WMO, Technical
#: Regulations, WMO-No. 49; https://codes.ecmwf.int/grib/param-db/129).
G0 = 9.80665


@dataclass(frozen=True)
class Unit:
    key: str            # "degC"
    label: str          # what goes in a colorbar label: "°C"
    quantity: str       # "temperature"


UNITS: Dict[str, Unit] = {u.key: u for u in (
    Unit("K", "K", "temperature"),
    Unit("degC", "°C", "temperature"),
    Unit("degF", "°F", "temperature"),
    Unit("m/s", "m/s", "velocity"),
    Unit("cm/s", "cm/s", "velocity"),
    Unit("km/h", "km/h", "velocity"),
    Unit("kt", "kt", "velocity"),
    Unit("g/g", "g/g", "mixing ratio"),
    Unit("kg/kg", "kg/kg", "mixing ratio"),
    Unit("g/kg", "g/kg", "mixing ratio"),
    Unit("ppm", "ppm", "mixing ratio"),
    Unit("Sv", "Sv", "transport"),
    Unit("m3/s", "m³/s", "transport"),
    Unit("kg/s", "kg/s", "transport"),
    Unit("m/s precip", "m/s", "precipitation"),
    Unit("kg/m2/s", "kg m⁻² s⁻¹", "precipitation"),
    Unit("mm/day", "mm/day", "precipitation"),
    Unit("mm/h", "mm/h", "precipitation"),
    Unit("Pa", "Pa", "pressure"),
    Unit("hPa", "hPa", "pressure"),
    Unit("m", "m", "length"),
    Unit("km", "km", "length"),
    Unit("cm", "cm", "length"),
    Unit("dam", "dam", "length"),
    # Geopotential (height x gravity): to geopotential height in m (or dam).
    Unit("m2/s2", "m²/s²", "geopotential"),
)}

#: (from, to, scale, offset): to = from * scale + offset. Each is also used backwards.
#: The transport pair with kg/s uses WATER_DENSITY (see conversion()).
_EDGES: List[Tuple[str, str, float, float]] = [
    ("K", "degC", 1.0, -273.15),
    ("degC", "degF", 1.8, 32.0),
    ("m/s", "cm/s", 100.0, 0.0),
    ("m/s", "km/h", 3.6, 0.0),
    ("m/s", "kt", 3600.0 / 1852.0, 0.0),
    ("g/g", "g/kg", 1000.0, 0.0),
    ("kg/kg", "g/kg", 1000.0, 0.0),
    ("g/g", "ppm", 1e6, 0.0),
    ("kg/kg", "g/g", 1.0, 0.0),
    ("Sv", "m3/s", 1e6, 0.0),
    # m/s of water depth -> mm/day: 1000 mm in a metre, 86400 s in a day.
    ("m/s precip", "mm/day", 1000.0 * DAY_S, 0.0),
    # 1 kg of water on 1 m2 is 1 mm deep (1 litre is about 1 kg).
    ("kg/m2/s", "mm/day", DAY_S, 0.0),
    ("mm/day", "mm/h", 1.0 / 24.0, 0.0),
    ("Pa", "hPa", 0.01, 0.0),
    ("m", "km", 0.001, 0.0),
    ("m", "cm", 100.0, 0.0),
    ("m", "dam", 0.1, 0.0),
    # Geopotential -> geopotential height: divided by standard gravity.
    ("m2/s2", "m", 1.0 / G0, 0.0),
]

#: Recognised spellings, after _squash(). Anything else is "not recognised".
_ALIASES: Dict[str, str] = {
    "k": "K", "degk": "K", "kelvin": "K", "degreesk": "K", "degreek": "K",
    "degc": "degC", "c": "degC", "°c": "degC", "celsius": "degC", "degreesc": "degC",
    "degreec": "degC", "degreescelsius": "degC", "degreecelsius": "degC",
    "degf": "degF", "°f": "degF", "f": "degF", "fahrenheit": "degF",
    "m/s": "m/s", "ms-1": "m/s", "ms**-1": "m/s", "ms^-1": "m/s", "m.s-1": "m/s",
    "meterspersecond": "m/s", "metrespersecond": "m/s", "mps": "m/s",
    "cm/s": "cm/s", "cms-1": "cm/s", "cms**-1": "cm/s", "cm.s-1": "cm/s", "cms^-1": "cm/s",
    "km/h": "km/h", "kmh-1": "km/h", "kt": "kt", "kts": "kt", "knots": "kt", "knot": "kt",
    "g/g": "g/g", "gg-1": "g/g", "g.g-1": "g/g",
    "kg/kg": "kg/kg", "kgkg-1": "kg/kg", "kgkg**-1": "kg/kg", "kg.kg-1": "kg/kg",
    "g/kg": "g/kg", "gkg-1": "g/kg", "gkg**-1": "g/kg", "g.kg-1": "g/kg",
    "ppm": "ppm", "ppmv": "ppm",
    "sv": "Sv", "sverdrup": "Sv", "sverdrups": "Sv",
    "m3/s": "m3/s", "m3s-1": "m3/s", "m^3/s": "m3/s", "m**3s**-1": "m3/s", "m3.s-1": "m3/s",
    "kg/s": "kg/s", "kgs-1": "kg/s", "kgs**-1": "kg/s", "kg.s-1": "kg/s",
    "kgm-2s-1": "kg/m2/s", "kg/m2/s": "kg/m2/s", "kg/(m2s)": "kg/m2/s", "kgm**-2s**-1": "kg/m2/s",
    "kg.m-2.s-1": "kg/m2/s", "mm/s": "kg/m2/s", "mms-1": "kg/m2/s",
    "mm/day": "mm/day", "mm/d": "mm/day", "mmday-1": "mm/day", "mmd-1": "mm/day",
    "mm/h": "mm/h", "mm/hr": "mm/h", "mmh-1": "mm/h",
    "pa": "Pa", "hpa": "hPa", "mb": "hPa", "mbar": "hPa", "millibar": "hPa", "millibars": "hPa",
    "m": "m", "km": "km", "cm": "cm", "gpm": "m", "dam": "dam", "dkm": "dam", "gpdm": "dam",
    "m2/s2": "m2/s2", "m2s-2": "m2/s2", "m**2s**-2": "m2/s2", "m^2s^-2": "m2/s2",
    "m^2/s^2": "m2/s2", "m2.s-2": "m2/s2", "m**2/s**2": "m2/s2", "j/kg": "m2/s2",
    "jkg-1": "m2/s2", "jkg**-1": "m2/s2", "j.kg-1": "m2/s2",
}


def _squash(text: str) -> str:
    return re.sub(r"\s+", "", (text or "").strip().lower()).replace("_", "").replace("°", "°")


def recognise(text: str, quantity_hint: str = "") -> Optional[str]:
    """The unit key for a units string, or None.

    "m/s" is a velocity unless `quantity_hint` is "precipitation" (a
    precipitation rate written as metres of water per second).
    """
    key = _ALIASES.get(_squash(text))
    if key == "m/s" and quantity_hint == "precipitation":
        return "m/s precip"
    return key


def looks_like_precipitation(name: str, long_name: str = "", standard_name: str = "") -> bool:
    text = f"{name} {long_name} {standard_name}".lower()
    return any(w in text for w in ("precip", "rain", "snowfall", "prect", "pr ", "evap", "runoff")) \
        or name.lower() in ("pr", "prect", "precc", "precl", "tp", "prw")


def _graph(density: float) -> Dict[str, List[Tuple[str, float, float]]]:
    edges = list(_EDGES) + [("m3/s", "kg/s", float(density), 0.0)]
    graph: Dict[str, List[Tuple[str, float, float]]] = {}
    for a, b, scale, offset in edges:
        graph.setdefault(a, []).append((b, scale, offset))
        # Backwards: a = (b - offset) / scale.
        graph.setdefault(b, []).append((a, 1.0 / scale, -offset / scale))
    return graph


def conversion(src: str, dst: str, density: float = WATER_DENSITY) -> Optional[Tuple[float, float]]:
    """(scale, offset) with dst = src * scale + offset, or None if not convertible."""
    if src == dst:
        return 1.0, 0.0
    graph = _graph(density)
    # Breadth-first, composing the linear maps along the way.
    seen = {src}
    frontier = [(src, 1.0, 0.0)]
    while frontier:
        nxt = []
        for node, scale, offset in frontier:
            for other, s2, o2 in graph.get(node, []):
                if other in seen:
                    continue
                s, o = scale * s2, offset * s2 + o2
                if other == dst:
                    return s, o
                seen.add(other)
                nxt.append((other, s, o))
        frontier = nxt
    return None


def targets(src: Optional[str]) -> List[str]:
    """Every unit `src` can be converted to (not including itself)."""
    if not src:
        return []
    return [k for k in UNITS if k != src and conversion(src, k) is not None]


def label(key: str) -> str:
    unit = UNITS.get(key)
    return unit.label if unit else key


def keys_for_quantity(quantity: str) -> List[str]:
    return [k for k, u in UNITS.items() if u.quantity == quantity]


def quantities() -> List[str]:
    return list(dict.fromkeys(u.quantity for u in UNITS.values()))
