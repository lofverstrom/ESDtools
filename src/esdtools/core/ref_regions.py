"""
ref_regions.py

Standard regions: the CMIP6 standard regions, i.e. the IPCC AR6 WGI
reference regions (version 4: 46 land and 15 ocean regions, Iturbide et
al. 2020, https://doi.org/10.5194/essd-12-2959-2020; their corners in
region_data/, CC BY 4.0), and the CMIP7 output domains (glb, nh, sh,
30S-90S, Antarctica, Greenland: the "region" of a CMIP7 variable). No Qt.

    every()                    every Region, AR6 first
    find("MED")                a Region by its key ("ar6:MED"), acronym or name,
                               long names too ("Northwestern North America")
    resolve("Europe")          the Regions a typed word means: a region, or a
                               continent's or ocean's (groups())
    groups()                   (name, regions) by continent and ocean
    inside(lon, lat, ["ar6:MED", "ar6:WCE"])   True in any of them
    picks()                    (key, words) for a region picker
    outline(region)            its edges as lon/lat lines, with points every
                               0.5° (straight in longitude and latitude, as
                               the paper defines them), to draw on any map

An AR6 region is a polygon in longitude and latitude: its corners joined by
straight lines on the plane (the paper's definition). Four cross the date
line (RAR, NPO, EPO, SPO): two parts each, each within -180..180, and a
point is inside if it is inside either. A region's `box` (lon0, lon1, lat0,
lat1) holds it: what is read before the polygon cuts it (core/regions.py's
boxes go east from lon0 to lon1, so 132 to -91.7 crosses the date line).

The CMIP7 domains have no outline of their own in the CMIP7 vocabularies:
the bands of latitude are exact; Antarctica is AR6's East and West
Antarctica together, and Greenland AR6's Greenland/Iceland (so with
Iceland): said in their names.
"""
from __future__ import annotations

import csv
import os
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
AR6_CSV = os.path.join(HERE, "region_data", "IPCC-WGI-reference-regions-v4_coordinates.csv")
AR6_SOURCE = ("IPCC AR6 WGI reference regions v4 (Iturbide et al. 2020, "
              "doi:10.5194/essd-12-2959-2020, CC BY 4.0)")
#: The two sets: their names in pickers and the key's prefix.
SETS = {"ar6": "IPCC AR6 reference regions (CMIP6)", "cmip7": "CMIP7 output domains"}
#: Points along an edge when drawn (degrees apart).
DRAW_STEP = 0.5


@dataclass
class Region:
    key: str                         # "ar6:MED", "cmip7:nh"
    acronym: str                     # "MED", "nh"
    name: str                        # "Mediterranean"
    surface: str = ""                # "Land", "Ocean", "Land-Ocean" (AR6), "" (CMIP7)
    group: str = ""                  # "EUROPE", "POLAR" ... (AR6), "CMIP7"
    parts: List[np.ndarray] = field(default_factory=list)   # (n, 2) lon, lat corners
    note: str = ""                   # how a CMIP7 domain is drawn

    @property
    def set(self) -> str:
        return self.key.split(":", 1)[0]

    @property
    def land(self) -> bool:
        return "Land" in self.surface

    @property
    def ocean(self) -> bool:
        return "Ocean" in self.surface

    @property
    def words(self) -> str:
        """"Mediterranean (AR6 MED)": a region's name in pickers and titles."""
        if self.set == "ar6":
            return f"{self.name} (AR6 {self.acronym})"
        return f"{self.name} (CMIP7 {self.acronym})"

    @property
    def box(self) -> Tuple[float, float, float, float]:
        """(lon0, lon1, lat0, lat1) that holds it; east from lon0 to lon1."""
        pts = np.concatenate(self.parts)
        lat0, lat1 = float(pts[:, 1].min()), float(pts[:, 1].max())
        lon = pts[:, 0]
        if len(self.parts) > 1 and lon.min() <= -179.999 and lon.max() >= 179.999:
            # Across the date line: from the western part's west edge (east
            # longitudes) to the eastern part's east edge (west longitudes).
            east = [p for p in self.parts if p[:, 0].max() >= 179.999]
            west = [p for p in self.parts if p[:, 0].min() <= -179.999]
            lon0 = float(min(p[:, 0].min() for p in east))
            lon1 = float(max(p[:, 0].max() for p in west))
            return lon0, lon1, lat0, lat1
        return float(lon.min()), float(lon.max()), lat0, lat1


def _number(text: str) -> float:
    return float(text.strip().replace("−", "-"))


@lru_cache(maxsize=1)
def ar6() -> Tuple[Region, ...]:
    """The 58 AR6 reference regions, in the file's order."""
    regions: Dict[str, Region] = {}
    with open(AR6_CSV, encoding="utf-8") as fh:
        rows = list(csv.reader(fh))
    for row in rows[1:]:
        if len(row) < 5 or not row[3].strip():
            continue
        group, surface, name, acronym = (c.strip() for c in row[:4])
        corners = []
        for cell in row[4:]:
            if "|" in cell:
                lo, la = cell.split("|", 1)
                corners.append((_number(lo), _number(la)))
        if len(corners) < 3:
            continue
        acronym = acronym.rstrip("*")
        r = regions.get(acronym)
        if r is None:
            r = regions[acronym] = Region(f"ar6:{acronym}", acronym, _tidy(name),
                                          surface, group)
        r.parts.append(np.asarray(corners, float))
    return tuple(regions.values())


def _tidy(name: str) -> str:
    """"N.W.North-America" → "N.W. North America"; "Equatorial.Pacific-Ocean" →
    "Equatorial Pacific Ocean" (the file's names, spaced)."""
    import re
    name = name.replace("-", " ").replace("&", " & ")
    name = re.sub(r"\b([A-Za-z]{3,})\.(?=\S)", r"\1 ", name)     # a word, then a dot
    name = re.sub(r"(\b[A-Z]\.)(?=[A-Z][a-z])", r"\1 ", name)       # N.W.North → N.W. North
    return re.sub(r"\s+", " ", name).strip()


#: The CMIP7 domains that are bands of latitude (the rest: AR6 outlines).
BANDS = ("glb", "nh", "sh", "30S-90S")


def _band(key, acronym, name, lat0, lat1, note) -> Region:
    part = np.array([[-180.0, lat0], [180.0, lat0], [180.0, lat1], [-180.0, lat1]])
    return Region(key, acronym, name, "", "CMIP7", [part], note)


@lru_cache(maxsize=1)
def cmip7() -> Tuple[Region, ...]:
    """The CMIP7 output domains (see the module)."""
    by = {r.acronym: r for r in ar6()}
    ant = [p for a in ("EAN", "WAN") for p in by["EAN" if a == "EAN" else "WAN"].parts]
    return (
        _band("cmip7:glb", "glb", "Global", -90.0, 90.0, "the whole globe"),
        _band("cmip7:nh", "nh", "Northern Hemisphere", 0.0, 90.0, "north of the equator"),
        _band("cmip7:sh", "sh", "Southern Hemisphere", -90.0, 0.0, "south of the equator"),
        _band("cmip7:30S-90S", "30S-90S", "South of 30°S", -90.0, -30.0,
              "the Southern Ocean and Antarctica: south of 30°S"),
        Region("cmip7:antarctica", "antarctica", "Antarctica (AR6 EAN + WAN)", "", "CMIP7",
               [p.copy() for p in ant],
               "drawn as AR6's East and West Antarctica (CMIP7 gives no outline)"),
        Region("cmip7:greenland", "greenland", "Greenland (AR6 GIC, with Iceland)", "",
               "CMIP7", [p.copy() for p in by["GIC"].parts],
               "drawn as AR6's Greenland/Iceland (CMIP7 gives no outline)"),
    )


def every() -> Tuple[Region, ...]:
    return ar6() + cmip7()


def find(text: str) -> Optional[Region]:
    """A region by its key ("ar6:MED"), its acronym ("MED", "nh"), its name
    ("Mediterranean") or its picker words ("Mediterranean (AR6 MED)")."""
    t = str(text or "").strip()
    if not t:
        return None
    low = t.lower()
    for r in every():
        if low in (r.key.lower(), r.words.lower()):
            return r
    import re
    m = re.search(r"\((AR6|CMIP7)\s+([^)]+)\)\s*$", t, re.IGNORECASE)
    if m:
        return find(f"{m.group(1).lower()}:{m.group(2).strip()}")
    for r in every():
        if low == r.acronym.lower():
            return r
    for r in every():
        if low == r.name.lower():
            return r
    return _by_long_name(t)


# ---------------------------------------------------------------------------
# Long names, and the regions of a continent or an ocean
# ---------------------------------------------------------------------------
#: The words of a direction, and its short forms in the names (N.W. North America).
_DIRECTIONS = {"n": "north", "s": "south", "e": "east", "w": "west", "c": "central",
               "northern": "north", "southern": "south", "eastern": "east",
               "western": "west", "centre": "central", "center": "central",
               "northwest": "north west", "northeast": "north east",
               "southwest": "south west", "southeast": "south east",
               "northwestern": "north west", "northeastern": "north east",
               "southwestern": "south west", "southeastern": "south east",
               "equator": "equatorial", "&": "and"}
#: Words left out when names are compared ("the Mediterranean", "Arctic Ocean").
_FILLER = {"the", "and", "of", "ocean", "region", "regions", "sea"}


def _name_words(text: str) -> Tuple[str, ...]:
    """A name as its plain words: "N.W. North-America" and "northwestern
    North America" are both ("north", "west", "north", "america")."""
    import re
    t = str(text or "").lower().replace("&", " and ").replace("/", " ")
    t = re.sub(r"[.\-_,()']", " ", t)
    words = []
    for w in t.split():
        words += _DIRECTIONS.get(w, w).split()
    return tuple(w for w in words if w not in _FILLER)


def _by_long_name(text: str) -> Optional[Region]:
    """A region by its name written out in full (any case, with or without
    dots, dashes, "the" or "Ocean"); None if none, or not one alone."""
    words = _name_words(text)
    if not words:
        return None
    same = [r for r in every() if _name_words(r.name) == words]
    if len(same) == 1:
        return same[0]
    # The words in another order ("Europe, West & Central"): one alone.
    same = [r for r in every() if sorted(_name_words(r.name)) == sorted(words)]
    return same[0] if len(same) == 1 else None


#: The AR6 groups (the file's first column) by continent and ocean, as
#: shown; the Mediterranean is in Europe and in Africa.
GROUPS = (("Polar", ("POLAR",)), ("North America", ("NORTH-AMERICA",)),
          ("Central America", ("CENTRAL-AMERICA",)), ("South America", ("SOUTH-AMERICA",)),
          ("Europe", ("EUROPE", "EUROPE-AFRICA")), ("Africa", ("AFRICA", "EUROPE-AFRICA")),
          ("Asia", ("ASIA",)), ("Oceania", ("OCEANIA",)), ("Arctic Ocean", ("ARCTIC",)),
          ("Pacific Ocean", ("PACIFIC",)), ("Atlantic Ocean", ("ATLANTIC",)),
          ("Indian Ocean", ("INDIAN",)), ("Southern Ocean", ("SOUTHERN",)))


def groups() -> List[Tuple[str, List[Region]]]:
    """(name, its AR6 regions) for each continent and ocean, in GROUPS' order."""
    return [(name, [r for r in ar6() if r.group in tags]) for name, tags in GROUPS]


def group(name: str) -> List[Region]:
    """A continent's or an ocean's regions ("Europe", "south america",
    "Pacific"); [] if it isn't one."""
    words = _name_words(name)
    if not words:
        return []
    for title, regions in groups():
        if _name_words(title) == words:
            return regions
    return []


def resolve(text: str) -> List[Region]:
    """What a typed word means: a region ("MED", "Mediterranean",
    "Northwestern North America") or, if it is a continent's or an ocean's
    name, its regions ("Europe": NEU, WCE, EEU, MED). [] if neither."""
    r = find(text)
    if r is not None:
        return [r]
    return group(text)


def joined_parts(r: Region) -> List[np.ndarray]:
    """Its parts, those cut at the date line joined again (the western one's
    longitudes beyond 180°), for a shape that can go past 180° (Overlays)."""
    if len(r.parts) < 2:
        return [p.copy() for p in r.parts]
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        # (the part west of the date line, -180 to 0: on beyond 180 instead)
        shapes = [Polygon(p + [360.0, 0.0] if p[:, 0].min() <= -179.999
                          and p[:, 0].max() <= 0.0 else p) for p in r.parts]
        whole = unary_union([s.buffer(0) for s in shapes])
        if whole.geom_type == "Polygon":
            return [np.asarray(whole.exterior.coords, float)[:-1]]
    except Exception:                          # noqa: BLE001 - (no shapely): apart
        pass
    return [p.copy() for p in r.parts]


def picks(which: str = "all") -> List[Tuple[str, str]]:
    """(key, words) for a picker: "all", "ar6", "land", "ocean" or "cmip7"."""
    out = []
    for r in every():
        if which == "ar6" and r.set != "ar6":
            continue
        if which == "cmip7" and r.set != "cmip7":
            continue
        if which == "land" and not (r.set == "ar6" and r.land):
            continue
        if which == "ocean" and not (r.set == "ar6" and r.ocean):
            continue
        out.append((r.key, r.words))
    return out


def chosen(which: str, keys: Sequence[str] = ()) -> List[Region]:
    """The regions a Standard regions setting shows: "all" (the 58 AR6),
    "land", "ocean", "cmip7" (the domains) or "list" (`keys`)."""
    if which == "list":
        out = [find(k) for k in keys]
        return [r for r in out if r is not None]
    if which == "none":
        return []
    return [find(k) for k, _w in picks(which if which != "all" else "ar6")]


# ---------------------------------------------------------------------------
# Inside
# ---------------------------------------------------------------------------
def _wrap(lon) -> np.ndarray:
    lon = np.asarray(lon, float)
    return ((lon + 180.0) % 360.0) - 180.0


def _in_part(part: np.ndarray, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Points in one part (its corners within -180..180), edges included.
    Borrowed: matplotlib.path.Path.contains_points, with a small radius so a
    point on an edge (a grid point on 180° or on a region's side) counts
    (https://matplotlib.org/stable/api/path_api.html)."""
    from matplotlib.path import Path
    path = Path(np.vstack([part, part[:1]]), closed=True)
    pts = np.column_stack([lon, lat])
    # The sign of the radius depends on the path's orientation: take both.
    a = path.contains_points(pts, radius=1e-9)
    b = path.contains_points(pts, radius=-1e-9)
    return a | b


def inside_region(r: Region, lon, lat) -> np.ndarray:
    lon, lat = np.broadcast_arrays(np.asarray(lon, float), np.asarray(lat, float))
    shape = lon.shape
    lo, la = _wrap(lon).ravel(), lat.ravel()
    out = np.zeros(lo.size, bool)
    ok = np.isfinite(lo) & np.isfinite(la)
    for part in r.parts:
        hit = np.zeros(lo.size, bool)
        hit[ok] = _in_part(part, lo[ok], la[ok])
        out |= hit
        # A point at 180° is also at -180°.
        edge = ok & (np.abs(np.abs(lo) - 180.0) < 1e-9)
        if edge.any():
            flipped = -lo[edge]
            more = _in_part(part, flipped, la[edge])
            out[np.flatnonzero(edge)[more]] = True
    return out.reshape(shape)


def inside(lon, lat, keys: Sequence[str]) -> np.ndarray:
    """True where a point is in any of the regions `keys` (unknown keys:
    none). lon and lat of the same shape (or broadcast)."""
    lon, lat = np.broadcast_arrays(np.asarray(lon, float), np.asarray(lat, float))
    out = np.zeros(lon.shape, bool)
    for k in keys or ():
        r = find(k)
        if r is not None:
            out |= inside_region(r, lon, lat)
    return out


def box_of(keys: Sequence[str]) -> Optional[Tuple[float, float, float, float]]:
    """A box holding every region `keys` (the one region's own box when one;
    several: the whole globe's longitudes, their latitudes)."""
    rs = [r for r in (find(k) for k in keys or ()) if r is not None]
    if not rs:
        return None
    if len(rs) == 1:
        return rs[0].box
    pts = np.concatenate([p for r in rs for p in r.parts])
    return -180.0, 180.0, float(pts[:, 1].min()), float(pts[:, 1].max())


def words_of(keys: Sequence[str]) -> str:
    """"Mediterranean (AR6 MED)", or "MED, WCE and NEU (AR6)" for several."""
    rs = [r for r in (find(k) for k in keys or ()) if r is not None]
    if not rs:
        return ""
    if len(rs) == 1:
        return rs[0].words
    names = [r.acronym for r in rs]
    sets = sorted({r.set.upper() for r in rs})
    joined = ", ".join(names[:-1]) + " and " + names[-1]
    return f"{joined} ({' and '.join(sets)})"


# ---------------------------------------------------------------------------
# Drawing
# ---------------------------------------------------------------------------
def _minus(a: float, b: float, cuts: Sequence[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """The stretches of [a, b] (in that direction) not inside any of `cuts`."""
    lo, hi = min(a, b), max(a, b)
    pieces = [(lo, hi)]
    for c0, c1 in cuts:
        c0, c1 = min(c0, c1), max(c0, c1)
        nxt = []
        for p0, p1 in pieces:
            if c1 <= p0 + 1e-9 or c0 >= p1 - 1e-9:
                nxt.append((p0, p1))
                continue
            if c0 > p0 + 1e-9:
                nxt.append((p0, c0))
            if c1 < p1 - 1e-9:
                nxt.append((c1, p1))
        pieces = nxt
    if a > b:
        pieces = [(p1, p0) for p0, p1 in reversed(pieces)]
    return pieces


def edge_runs(r: Region) -> List[np.ndarray]:
    """Its edges as runs of corners (lon, lat), less what isn't an edge on
    the globe: a side along a pole, and the stretch of a side along the date
    line (±180°) that the region also covers on the other side of it (where
    it was cut in two: NPO's halves meet from 7.6°N to 59.9°N, and its
    side from 59.9°N to 65°N is a real edge)."""
    lons = np.concatenate([p[:, 0] for p in r.parts])
    seams: Dict[float, List[Tuple[float, float]]] = {180.0: [], -180.0: []}
    if lons.min() <= -179.999 and lons.max() >= 179.999:
        for part in r.parts:
            pts = np.vstack([part, part[:1]])
            for a, b in zip(pts[:-1], pts[1:], strict=True):
                if abs(a[0] - b[0]) < 1e-9 and abs(abs(a[0]) - 180.0) < 1e-9:
                    seams[180.0 if a[0] > 0 else -180.0].append((a[1], b[1]))
    runs: List[List[np.ndarray]] = []
    for part in r.parts:
        pts = np.vstack([part, part[:1]])
        part_runs: List[List[np.ndarray]] = []
        for a, b in zip(pts[:-1], pts[1:], strict=True):
            if abs(abs(a[1]) - 90.0) < 1e-9 and abs(abs(b[1]) - 90.0) < 1e-9:
                pieces = []                         # along a pole
            elif abs(a[0] - b[0]) < 1e-9 and abs(abs(a[0]) - 180.0) < 1e-9:
                other = seams[-180.0 if a[0] > 0 else 180.0]
                pieces = [(np.array([a[0], y0]), np.array([a[0], y1]))
                          for y0, y1 in _minus(a[1], b[1], other)]
            else:
                pieces = [(a, b)]
            for p, q in pieces:
                if part_runs and np.allclose(part_runs[-1][-1], p):
                    part_runs[-1].append(q)
                else:
                    part_runs.append([p, q])
        # The part is closed: its last run may go on into its first.
        if len(part_runs) > 1 and np.allclose(part_runs[-1][-1], part_runs[0][0]):
            part_runs[0] = part_runs.pop() + part_runs[0][1:]
        runs += part_runs
    return [np.asarray(run, float) for run in runs if len(run) > 1]


def densify(run: np.ndarray, step: float = DRAW_STEP) -> np.ndarray:
    """A run of corners with a point every `step` degrees along each side."""
    out = [run[:1]]
    for a, b in zip(run[:-1], run[1:], strict=True):
        k = max(1, int(np.ceil(np.hypot(*(b - a)) / step)))
        t = np.linspace(0, 1, k + 1)[1:, None]
        out.append(a + t * (b - a))
    return np.concatenate(out)


def outline(r: Region, step: float = DRAW_STEP) -> List[np.ndarray]:
    """Its edges to draw (edge_runs, a point every `step` degrees: straight
    in longitude and latitude, as the regions are defined)."""
    return [densify(run, step) for run in edge_runs(r)]


def label_point(r: Region) -> Tuple[float, float]:
    """Where its acronym goes: the middle of its biggest part (its corners'
    area-weighted centre in longitude and latitude), or the middle of a band."""
    if r.set == "cmip7" and r.acronym in ("glb", "nh", "sh", "30S-90S"):
        lat0, lat1 = r.parts[0][:, 1].min(), r.parts[0][:, 1].max()
        return 0.0, float((lat0 + lat1) / 2)
    best = max(r.parts, key=_area)
    x, y = best[:, 0], best[:, 1]
    x1, y1 = np.roll(x, -1), np.roll(y, -1)
    cross = x * y1 - x1 * y
    a = cross.sum() / 2.0
    if abs(a) < 1e-12:
        return float(x.mean()), float(y.mean())
    cx = ((x + x1) * cross).sum() / (6 * a)
    cy = ((y + y1) * cross).sum() / (6 * a)
    return float(cx), float(cy)


def _area(part: np.ndarray) -> float:
    x, y = part[:, 0], part[:, 1]
    return abs(float((x * np.roll(y, -1) - np.roll(x, -1) * y).sum()) / 2.0)


# ---------------------------------------------------------------------------
# In an exported script
# ---------------------------------------------------------------------------
def code_lines(keys: Sequence[str], lon: str = "LON", lat: str = "LAT", out: str = "inside",
               indent: str = "    ") -> List[str]:
    """Python lines that set `out` True where (lon, lat) are in any of the
    regions (their corners written out; matplotlib's Path tests them), for
    an exported script."""
    rs = [r for r in (find(k) for k in keys or ()) if r is not None]
    i = indent
    L = [f"{i}# {words_of([r.key for r in rs])}: corners in longitude, latitude"
         + (f" ({AR6_SOURCE})" if any(r.set == "ar6" for r in rs) else ""),
         f"{i}from matplotlib.path import Path",
         f"{i}regions = {{"]
    for r in rs:
        parts = ", ".join("[" + ", ".join(f"({x:g}, {y:g})" for x, y in p) + "]"
                          for p in r.parts)
        L.append(f"{i}    {r.acronym!r}: [{parts}],")
    L += [f"{i}}}",
          f"{i}points = np.column_stack([((np.ravel({lon}) + 180) % 360) - 180, np.ravel({lat})])",
          f"{i}{out} = np.zeros(len(points), bool)",
          f"{i}for parts in regions.values():",
          f"{i}    for part in parts:",
          f"{i}        edge = Path(part + part[:1], closed=True)",
          f"{i}        {out} |= edge.contains_points(points, radius=1e-9)",
          f"{i}        {out} |= edge.contains_points(points, radius=-1e-9)",
          f"{i}{out} = {out}.reshape(np.shape({lon}))"]
    return L
