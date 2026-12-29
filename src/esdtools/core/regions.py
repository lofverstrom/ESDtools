"""
regions.py

Regions as boxes (lon0, lon1, lat0, lat1): the land and ocean regions
Plot Studio's map knows and the modes of variability (core/modes.py),
found by name; boxes read from what someone typed and written in words. No
Qt. Climate Analysis's region pickers and the Plot page's region series
(core/region_series.py) both use them.

    regions()            {name: box} of the land and ocean regions
    find_named(name)     (display name, box) of a mode or region, or None
    parse_box(text)      a box from a name, four numbers or "170W-120W, 5S-5N"
    check_box(box)       (box, "") or (None, why not)
    box_text(box)        "170°W–120°W, 5°S–5°N"
    area_mean_boxes()    (name, box) of the regions and index boxes a region
                         series offers: the indices that are area means
                         (Niño 3.4 ...) and the land and ocean regions

(Moved here from tools/analysis/catalog.py, which still offers them.)
"""
from __future__ import annotations

import re
from typing import Dict, List, Optional, Sequence, Tuple

#: (lon0, lon1, lat0, lat1), longitudes -180..180 or 0..360 as written.
Box = Tuple[float, float, float, float]


# The modes of variability live in core/modes.py (Plot Studio's overlays
# use them too).
from esdtools.core.modes import MODES, Mode  # noqa: E402,F401

MODES_BY_KEY: Dict[str, Mode] = {m.key: m for m in MODES}


def regions() -> Dict[str, Box]:
    """The land and ocean regions Plot Studio's map knows (maps/projections)."""
    try:
        from esdtools.maps.projections import REGIONS
        return dict(REGIONS)
    except Exception:                          # noqa: BLE001 - no Cartopy: a short list
        return {"Global": (-180, 180, -90, 90), "Tropics": (-180, 180, -23.5, 23.5)}


# ---------------------------------------------------------------------------
# Reading and writing a box
# ---------------------------------------------------------------------------
_NUM = r"[-+]?\d+(?:\.\d+)?"


def _coord(text: str, axis: str) -> Optional[float]:
    """'120E' -> 120, '5S' -> -5, '-30' -> -30 (axis 'lon' or 'lat')."""
    m = re.fullmatch(rf"\s*({_NUM})\s*°?\s*([NSEWnsew]?)\s*", text)
    if not m:
        return None
    value, hemi = float(m.group(1)), m.group(2).upper()
    if hemi and ((axis == "lat") != (hemi in "NS")):
        return None
    if hemi in ("S", "W"):
        value = -value
    return value


def parse_box(text: str) -> Tuple[Optional[Box], str]:
    """A box from what someone typed: a mode or region name ("Niño 3.4",
    "nao", "North Atlantic"), four numbers "lon0, lon1, lat0, lat1", or
    ranges with hemispheres in either order ("170W-120W, 5S-5N").
    Returns (box, "") or (None, why not)."""
    raw = (text or "").strip()
    if not raw:
        return None, "Type a region, a mode, or lon0, lon1, lat0, lat1"
    found = find_named(raw)
    if found is not None:
        return found[1], ""
    parts = [p for p in re.split(r"[,;]", raw) if p.strip()]
    if len(parts) == 4:
        nums = [_coord(p, "lon" if i < 2 else "lat") for i, p in enumerate(parts)]
        if None in nums:
            return None, "Four numbers: lon0, lon1, lat0, lat1"
        return check_box(tuple(nums))            # type: ignore[arg-type]
    if len(parts) == 2:
        ranges = []
        for part in parts:
            ends = re.split(r"\s*(?:–|—|\bto\b|(?<=[0-9NSEWnsew°])\s*-\s*)", part.strip())
            if len(ends) != 2:
                return None, "Ranges as 170W-120W, 5S-5N"
            ranges.append(ends)
        # Which range is latitude: the one with N/S, else the second.
        def is_lat(ends):
            return any(re.search(r"[NSns]\s*$", e) for e in ends)
        lon, lat = (ranges[1], ranges[0]) if is_lat(ranges[0]) else (ranges[0], ranges[1])
        vals = [_coord(lon[0], "lon"), _coord(lon[1], "lon"),
                _coord(lat[0], "lat"), _coord(lat[1], "lat")]
        if None in vals:
            return None, "Ranges as 170W-120W, 5S-5N"
        return check_box(tuple(vals))            # type: ignore[arg-type]
    return None, "Not a known region or mode; or type lon0, lon1, lat0, lat1"


def check_box(box: Sequence[float]) -> Tuple[Optional[Box], str]:
    lon0, lon1, lat0, lat1 = (float(v) for v in box)
    if lat0 > lat1:
        lat0, lat1 = lat1, lat0
    if not (-90 <= lat0 < lat1 <= 90):
        return None, "Latitudes must be between −90 and 90, and not equal"
    if not (-360 <= lon0 <= 360 and -360 <= lon1 <= 360) or lon0 == lon1:
        return None, "Longitudes must be between −360 and 360, and not equal"
    return (lon0, lon1, lat0, lat1), ""


def _norm(name: str) -> str:
    table = str.maketrans("ñÑ–—", "nN--")
    return re.sub(r"[^a-z0-9+.]", "", name.translate(table).lower())


def find_named(name: str) -> Optional[Tuple[str, Box]]:
    """(display name, box) of a mode or region called `name`, or None."""
    key = _norm(name)
    if not key:
        return None
    for mode in MODES:
        names = (mode.key, mode.name, *mode.aliases)
        short = re.findall(r"\(([^)]+)\)", mode.name)
        if key in {_norm(n) for n in (*names, *short)}:
            return mode.name, mode.box
    for rname, box in regions().items():
        if _norm(rname) == key:
            return rname, tuple(box)            # type: ignore[return-value]
    # The standard regions (AR6, CMIP7: core/ref_regions.py), by acronym,
    # key or their own words ("Mediterranean (AR6 MED)"): the box holding it.
    from esdtools.core import ref_regions as RR
    r = RR.find(name)
    if r is not None:
        return r.words, r.box
    return None


def shapes_of(name: str) -> List[str]:
    """The standard region a region's name is ([its key]), so its polygon is
    used, not only its box; [] for any other name (a box, a mode's box)."""
    from esdtools.core import ref_regions as RR
    found = find_named(name) if name else None
    if found is None:
        return []
    r = next((r for r in RR.every() if r.words == found[0]), None)
    return [r.key] if r is not None else []


def _fmt(value: float, pos: str, neg: str) -> str:
    v = abs(value)
    text = f"{v:.0f}" if float(v).is_integer() else f"{v:g}"
    return f"{text}°{pos if value > 0 else neg if value < 0 else ''}"


def lon_text(lon: float) -> str:
    lon = ((lon + 180) % 360) - 180 if lon > 180 or lon < -180 else lon
    return _fmt(lon, "E", "W")


def lat_text(lat: float) -> str:
    return _fmt(lat, "N", "S")


def box_text(box: Box) -> str:
    """'170°W–120°W, 5°S–5°N'."""
    lon0, lon1, lat0, lat1 = box
    return f"{lon_text(lon0)}–{lon_text(lon1)}, {lat_text(lat0)}–{lat_text(lat1)}"


def area_mean_boxes(standard: bool = True) -> List[Tuple[str, Box]]:
    """The named boxes a region series offers: the indices that are area
    means (Niño 3.4, Niño 3, ..., ATL3, the AMO; not the patterns, such as the NAO,
    which need an EOF or two boxes), then the land and ocean regions, then
    (`standard`) the AR6 reference regions and the CMIP7 domains (a box
    holding each; core/region_series uses its polygon: shapes_of)."""
    out: List[Tuple[str, Box]] = []
    for mode in MODES:
        if "area-mean" in str(mode.note).lower():
            out.append((mode.name, tuple(mode.box)))     # type: ignore[arg-type]
    seen = {n for n, _b in out}
    for name, box in regions().items():
        if name not in seen and name != "Global":
            out.append((name, tuple(box)))               # type: ignore[arg-type]
    if standard:
        from esdtools.core import ref_regions as RR
        out += [(r.words, r.box) for r in RR.every()]
    return out
