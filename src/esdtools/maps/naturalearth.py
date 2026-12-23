"""
naturalearth.py

Natural Earth vector data for country fills and cities, with a cache.

`shpreader` stands in for `cartopy.io.shapereader` when the window runs the
generated drawing code: the same two calls (`natural_earth` and `Reader`),
but each file is downloaded, located and read only once per session. The
exported script uses Cartopy's own module, so its code is identical.

No Qt in this module.
"""
from __future__ import annotations

import re
import threading
import types
import unicodedata
from typing import Any, Dict, Iterable, List, Sequence, Set, Tuple

_lock = threading.RLock()
_paths: Dict[tuple, str] = {}
_records: Dict[str, List[Any]] = {}

#: The country list in the Line styles window comes from this scale: it has
#: nearly every country, including small ones, and is a small download.
LIST_SCALE = "50m"


def natural_earth(resolution: str = "110m", category: str = "physical",
                  name: str = "coastline") -> str:
    """The local path of a Natural Earth shapefile, downloading it once."""
    key = (resolution, category, name)
    with _lock:
        if key not in _paths:
            import cartopy.io.shapereader as shp
            _paths[key] = shp.natural_earth(resolution=resolution,
                                            category=category, name=name)
        return _paths[key]


class Reader:
    """Like `cartopy.io.shapereader.Reader`, with the records kept in memory."""

    def __init__(self, filename, *args, **kwargs):
        self._path = str(filename)

    def records(self):
        with _lock:
            recs = _records.get(self._path)
            if recs is None:
                import cartopy.io.shapereader as shp
                recs = list(shp.Reader(self._path).records())
                _records[self._path] = recs
        return iter(recs)

    def geometries(self):
        return (r.geometry for r in self.records())

    def close(self):
        pass


shpreader = types.SimpleNamespace(natural_earth=natural_earth, Reader=Reader)


def attributes(record) -> Dict[str, Any]:
    """A record's attributes with lower-case names (Natural Earth versions differ)."""
    return {str(k).lower(): v for k, v in (record.attributes or {}).items()}


def load_countries(scale: str = LIST_SCALE) -> List[Dict[str, str]]:
    """Every country as {"code", "name", "short"}, sorted by name.

    `code` is the ADM0_A3 code the drawing code matches on. `name` is the
    long form ("Democratic Republic of the Congo"), `short` the map label
    ("Dem. Rep. Congo"); searches match either.
    """
    path = natural_earth(scale, "cultural", "admin_0_countries")
    seen: Dict[str, Dict[str, str]] = {}
    for rec in Reader(path).records():
        info = attributes(rec)
        code = str(info.get("adm0_a3") or "").strip()
        if not code or code in seen:
            continue
        short = " ".join(str(info.get("name") or code).split())
        name = " ".join(str(info.get("name_long") or short).split())
        seen[code] = {"code": code, "name": name, "short": short}
    return sorted(seen.values(), key=lambda c: (c["name"].casefold(), c["code"]))


# ---------------------------------------------------------------------------
# City names
# ---------------------------------------------------------------------------
def fold(text) -> str:
    """Lower case, no accents: 'São Paulo' -> 'sao paulo'."""
    text = unicodedata.normalize("NFKD", str(text or ""))
    return " ".join(text.encode("ascii", "ignore").decode().casefold().split())


def place_keys(info: Dict[str, Any]) -> Set[str]:
    """Every folded name a populated place answers to."""
    name = str(info.get("name") or "")
    keys = {fold(name), fold(name.split(",")[0])}
    keys.update(fold(info.get(k)) for k in ("nameascii", "name_en"))
    keys.discard("")
    return keys


def load_places(scale: str) -> List[Tuple[str, Set[str]]]:
    """(display name, names it answers to) for every populated place at `scale`."""
    path = natural_earth(scale, "cultural", "populated_places")
    out = []
    for rec in Reader(path).records():
        info = attributes(rec)
        name = " ".join(str(info.get("name") or "").split())
        if name:
            out.append((name, place_keys(info)))
    return out


def place_points(names: Sequence[str], scale: str):
    """Where the named places are, in the order named: ([(name, lon, lat)],
    [names not found]). A name several places answer to (Portland, Oregon
    and Maine) is the most populous of them, as the map's labels show it."""
    path = natural_earth(scale, "cultural", "populated_places")
    best: Dict[str, Tuple[float, str, float, float]] = {}
    wanted = {fold(n): n for n in names}
    for rec in Reader(path).records():
        info = attributes(rec)
        hits = place_keys(info) & wanted.keys()
        if not hits:
            continue
        try:
            lon, lat = float(rec.geometry.x), float(rec.geometry.y)
            pop = float(info.get("pop_max") or 0)
        except (AttributeError, TypeError, ValueError):
            continue
        name = " ".join(str(info.get("name") or "").split())
        for key in hits:
            if key not in best or pop > best[key][0]:
                best[key] = (pop, name, lon, lat)
    found, missing = [], []
    for n in names:
        hit = best.get(fold(n))
        if hit is None:
            missing.append(n)
        else:
            found.append((hit[1], hit[2], hit[3]))
    return found, missing


def split_names(text: str, known: Iterable[str] = ()) -> List[str]:
    """'New York, London' -> ['New York', 'London'].

    Names are separated by commas, semicolons or new lines. A name that
    itself contains a comma ('Washington, D.C.') is kept whole when it is
    one of the `known` (folded) names. Duplicates are dropped.
    """
    known = set(known)
    out: List[str] = []
    seen: Set[str] = set()
    for chunk in re.split(r"[;\n]+", text or ""):
        parts = [p.strip() for p in chunk.split(",")]
        i = 0
        while i < len(parts):
            name = parts[i]
            if i + 1 < len(parts) and fold(f"{name}, {parts[i + 1]}") in known:
                name = f"{name}, {parts[i + 1]}"
                i += 1
            i += 1
            name = " ".join(name.split())[:60]
            if name and fold(name) not in seen:
                seen.add(fold(name))
                out.append(name)
    return out


def match_names(names: Sequence[str], places: Sequence[Tuple[str, Set[str]]]):
    """({query: [matching place names]}, [queries with no match])."""
    found: Dict[str, List[str]] = {}
    missing: List[str] = []
    for query in names:
        key = fold(query)
        hits = [name for name, keys in places if key in keys]
        if hits:
            found[query] = hits
        else:
            missing.append(query)
    return found, missing
