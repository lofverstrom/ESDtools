"""
file_index.py

Open by search (Load Data › Find files…): the netCDF files in a folder, each
described by what its header says (the global attributes CMIP and most
climate data carry, and each variable's name, long name and units), and a
search over those words: "tas monthly CMIP6 ssp585" finds the files whose
variable is tas, whose frequency is monthly, whose mip_era is CMIP6 and whose
experiment is ssp585, whatever the files are called. No Qt.

    idx = build(folder, progress=None, cancelled=None)   # reads headers only
    hits = search(idx, "tas monthly CMIP6 ssp585")        # best first
    hit.path, hit.name, hit.summary()                     # its file, its words

Only headers are read (netCDF4: no data), so a folder of thousands of files
takes seconds, and what was read is kept: a file not changed since (its size
and time) is not read again. The index is kept on this computer only, in ESD
tools' cache folder, named by a hash of the folder (not the folder's name),
and holds each file's place relative to the folder: no full paths.

Words: each typed word must match (all of them); a word matches a global
attribute's value, a variable's name, long name or standard name, or a word
of the file's name. Some words stand for the values CMIP uses (SYNONYMS:
monthly for mon, temperature for tas ...). A hit's score adds up how
strongly each word matched (a variable or an attribute counts more than the
file name).

The attributes are those CMIP6 files carry (the WCRP CMIP6 global
attributes: variable_id, frequency, experiment_id, source_id ...) and CF's
descriptive ones (title, institution, source).
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import threading
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

#: The files read (netCDF, and HDF5 netCDF-4).
EXTENSIONS = (".nc", ".nc4", ".netcdf", ".cdf", ".nc3")
#: How deep into the folder's subfolders, and how many files at most.
MAX_DEPTH = 6
MAX_FILES = 20000
#: The global attributes kept (CMIP's, and CF's descriptive ones).
GLOBAL_KEYS = ("variable_id", "frequency", "experiment_id", "source_id", "mip_era",
               "project_id", "activity_id", "table_id", "variant_label", "member_id",
               "institution_id", "grid_label", "realm", "experiment", "title",
               "institution", "source", "product", "dataset", "model_id", "experiment_name")
#: Words people type for what the attributes say (CMIP's values).
SYNONYMS: Dict[str, Tuple[str, ...]] = {
    "monthly": ("mon", "amon", "omon", "lmon", "simon", "monthly"),
    "month": ("mon", "amon", "omon", "lmon", "simon", "monthly"),
    "daily": ("day", "daily"),
    "day": ("day", "daily"),
    "yearly": ("yr", "year", "annual", "yearly"),
    "annual": ("yr", "year", "annual", "yearly"),
    "hourly": ("1hr", "1hrpt", "hour", "hourly"),
    "temperature": ("tas", "ta", "ts", "tos", "thetao", "temperature"),
    "sst": ("tos", "sst"),
    "precipitation": ("pr", "precip", "precipitation"),
    "rain": ("pr", "precip", "precipitation", "rain"),
    "wind": ("ua", "va", "uas", "vas", "sfcwind", "wind"),
    "pressure": ("psl", "ps", "pressure"),
    "humidity": ("hus", "huss", "hur", "hurs", "humidity"),
    "ice": ("siconc", "sithick", "ice"),
    "historical": ("historical",),
    "control": ("picontrol", "control"),
}
#: How much a word counts where it matched.
WEIGHTS = {"variable": 4.0, "attribute": 3.0, "long_name": 2.0, "name": 1.0}

INDEX_VERSION = 1


@dataclass
class FileEntry:
    rel: str                                    # its place in the folder ("CMIP6/tas_….nc")
    stamp: str = ""                             # size:mtime, to know when to read it again
    attrs: Dict[str, str] = field(default_factory=dict)   # GLOBAL_KEYS found
    variables: List[Dict[str, str]] = field(default_factory=list)  # name, long_name, units
    error: str = ""                             # why it couldn't be read

    def words(self) -> Dict[str, List[str]]:
        """Its words by where they come from (lowercase)."""
        out: Dict[str, List[str]] = {"variable": [], "attribute": [], "long_name": [],
                                     "name": []}
        for v in self.variables:
            out["variable"].append(str(v.get("name", "")).lower())
            for k in ("long_name", "standard_name"):
                if v.get(k):
                    out["long_name"] += _split(v[k])
        for value in self.attrs.values():
            out["attribute"].append(str(value).lower())
            out["attribute"] += _split(value)
        out["name"] = _split(os.path.splitext(os.path.basename(self.rel))[0])
        return out


@dataclass
class Index:
    folder: str
    files: List[FileEntry] = field(default_factory=list)


@dataclass
class Hit:
    entry: FileEntry
    path: str
    score: float

    @property
    def name(self) -> str:
        return os.path.basename(self.entry.rel)

    def summary(self) -> str:
        """What the file holds, in a few words: "tas · Amon · ssp585 · CESM2"."""
        a = self.entry.attrs
        parts = [", ".join(v["name"] for v in self.entry.variables[:3])
                 if not a.get("variable_id") else a["variable_id"]]
        for k in ("table_id", "frequency", "experiment_id", "source_id", "variant_label"):
            if a.get(k) and a[k] not in parts:
                parts.append(a[k])
        return "  ·  ".join(p for p in parts if p)


def _split(text: Any) -> List[str]:
    return [w for w in re.split(r"[^0-9a-z.+-]+", str(text).lower()) if w]


# ---------------------------------------------------------------------------
# Where the index is kept
# ---------------------------------------------------------------------------
def index_dir() -> str:
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        base = os.path.join(home, "Library", "Caches", "ESD tools")
    elif sys.platform.startswith("win"):
        base = os.path.join(os.environ.get("LOCALAPPDATA") or
                            os.path.join(home, "AppData", "Local"), "ESD tools", "Cache")
    else:
        base = os.path.join(os.environ.get("XDG_CACHE_HOME") or
                            os.path.join(home, ".cache"), "esdtools")
    return os.path.join(base, "file_index")


def index_file(folder: str) -> str:
    """The folder's index, named by a hash of its path (not the path)."""
    key = hashlib.sha256(os.path.abspath(folder).encode("utf-8")).hexdigest()[:24]
    return os.path.join(index_dir(), f"{key}.json")


def _load(folder: str) -> Dict[str, FileEntry]:
    try:
        with open(index_file(folder), encoding="utf-8") as fh:
            doc = json.load(fh)
        if doc.get("version") != INDEX_VERSION:
            return {}
        return {e["rel"]: FileEntry(**e) for e in doc.get("files", [])}
    except (OSError, ValueError, TypeError, KeyError):
        return {}


def _save(index: Index) -> None:
    try:
        os.makedirs(index_dir(), exist_ok=True)
        doc = {"version": INDEX_VERSION,
               "files": [dict(rel=e.rel, stamp=e.stamp, attrs=e.attrs,
                              variables=e.variables, error=e.error) for e in index.files]}
        tmp = index_file(index.folder) + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh)
        os.replace(tmp, index_file(index.folder))
    except OSError:
        pass                                    # (not kept: read again next time)


# ---------------------------------------------------------------------------
# Reading headers
# ---------------------------------------------------------------------------
def _stamp(path: str) -> str:
    try:
        st = os.stat(path)
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return ""


def files_in(folder: str) -> List[str]:
    """The netCDF files under `folder` (relative paths, sorted), MAX_DEPTH
    folders deep at most, hidden folders left out."""
    out: List[str] = []
    root = os.path.abspath(folder)
    depth0 = root.rstrip(os.sep).count(os.sep)
    for here, dirs, names in os.walk(root):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        if here.count(os.sep) - depth0 >= MAX_DEPTH:
            dirs[:] = []
        for n in sorted(names):
            if n.lower().endswith(EXTENSIONS) and not n.startswith("."):
                out.append(os.path.relpath(os.path.join(here, n), root))
                if len(out) >= MAX_FILES:
                    return out
    return out


def _netcdf_lock():
    """The lock xarray holds round the netCDF and HDF5 libraries (they are not
    safe to call from two threads at once: a file read for a layer while the
    index is built crashed the process); a lock of our own without xarray."""
    try:
        from xarray.backends.netCDF4_ import NETCDF4_PYTHON_LOCK
        return NETCDF4_PYTHON_LOCK
    except Exception:                          # noqa: BLE001 - (no xarray)
        return _OWN_LOCK


_OWN_LOCK = threading.Lock()


def read_header(path: str, rel: str = "") -> FileEntry:
    """What a file's header says (no data read)."""
    entry = FileEntry(rel or os.path.basename(path), _stamp(path))
    try:
        import netCDF4
        with _netcdf_lock(), netCDF4.Dataset(path, "r") as nc:
            for k in GLOBAL_KEYS:
                if k in nc.ncattrs():
                    entry.attrs[k] = str(nc.getncattr(k))[:200]
            dims = set(nc.dimensions)
            for name, var in nc.variables.items():
                if name in dims or len(var.dimensions) < 2:
                    continue                    # (coordinates and bounds' cousins)
                if name.endswith(("_bnds", "_bounds")):
                    continue
                attrs = var.ncattrs()
                entry.variables.append({k: str(var.getncattr(k))[:200] if k in attrs else ""
                                        for k in ("long_name", "standard_name", "units")}
                                       | {"name": name})
    except Exception as exc:                    # noqa: BLE001 - kept with its reason
        # (its reason without where it is: the message often names the full path)
        words = str(exc).replace(os.path.abspath(path), os.path.basename(path))
        words = words.replace(path, os.path.basename(path))
        entry.error = f"{type(exc).__name__}: {words}"[:200]
    return entry


def build(folder: str, progress: Optional[Callable[[int, int, str], None]] = None,
          cancelled: Optional[Callable[[], bool]] = None) -> Index:
    """The folder's index: each file's header, read again only when the file
    changed since the index was kept (then kept again)."""
    kept = _load(folder)
    rels = files_in(folder)
    index = Index(os.path.abspath(folder))
    for n, rel in enumerate(rels):
        if cancelled is not None and cancelled():
            break
        path = os.path.join(index.folder, rel)
        old = kept.get(rel)
        if old is not None and old.stamp and old.stamp == _stamp(path):
            index.files.append(old)
        else:
            index.files.append(read_header(path, rel))
        if progress is not None and (n % 20 == 0 or n + 1 == len(rels)):
            progress(n + 1, len(rels), os.path.basename(rel))
    _save(index)
    return index


# ---------------------------------------------------------------------------
# Searching
# ---------------------------------------------------------------------------
def _matches(word: str, words: Dict[str, List[str]]) -> float:
    """How strongly one typed word matches a file's words (0: not at all)."""
    targets = SYNONYMS.get(word, (word,))
    best = 0.0
    for where, have in words.items():
        w = WEIGHTS[where]
        for t in targets:
            if t in have:
                best = max(best, w)
            elif len(t) >= 4 and any(h.startswith(t) for h in have):
                best = max(best, w * 0.5)       # (a beginning: "ssp5" finds ssp585)
    return best


def search(index: Index, query: str, limit: int = 500) -> List[Hit]:
    """The files matching every word of `query`, best first ("" : all of them,
    by name)."""
    words = [w for w in _split(query) if w]
    hits: List[Hit] = []
    for e in index.files:
        if e.error:
            continue
        have = e.words()
        if words:
            scores = [_matches(w, have) for w in words]
            if not all(scores):
                continue
            score = sum(scores)
        else:
            score = 0.0
        hits.append(Hit(e, os.path.join(index.folder, e.rel), score))
    hits.sort(key=lambda h: (-h.score, h.entry.rel.lower()))
    return hits[:limit]


def unreadable(index: Index) -> List[FileEntry]:
    return [e for e in index.files if e.error]


def facets(index: Index, keys: Sequence[str] = ("variable_id", "frequency",
                                                 "experiment_id", "source_id")
           ) -> Dict[str, List[Tuple[str, int]]]:
    """The values each attribute takes in the folder, with how many files:
    words to try ({"experiment_id": [("historical", 40), ("ssp585", 12)]})."""
    out: Dict[str, Dict[str, int]] = {k: {} for k in keys}
    for e in index.files:
        for k in keys:
            v = e.attrs.get(k)
            if v:
                out[k][v] = out[k].get(v, 0) + 1
    return {k: sorted(v.items(), key=lambda kv: (-kv[1], kv[0])) for k, v in out.items()}
