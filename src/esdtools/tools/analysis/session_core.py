"""
session_core.py

What Climate Analysis is working on, without Qt (session.py adds the Qt
signals the pages listen to; a script made with "Python code" uses this as
it is): the datasets loaded on the Data page
(each a file and a variable, with the time span, level and region to use)
and the results the analyses make. Every page reads from here, so a dataset
loaded once can go into any analysis, and a result can go into the next one.

Files are opened through Plot Studio's DatasetStore (core/data_model.py):
the same reading of NetCDF, patterns of many files, and OPeNDAP URLs.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from esdtools.core import data_model as dm


#: An input that is a result of this session (not a file): its path.
RESULT_PREFIX = "result://"


@dataclass
class Input:
    """One dataset of the session: a variable of a file, and what of it to use."""
    name: str = "Dataset 1"
    path: str = ""
    #: The variable (the first, when there are several).
    variable: str = ""
    #: Several variables of the file, for analyses that run on each; empty
    #: for just `variable`.
    variables: List[str] = field(default_factory=list)
    #: "all" steps, or the "range" time_start..time_stop (indices into the
    #: file's time axis; time_stop None: to the end).
    time_mode: str = "all"
    time_start: int = 0
    time_stop: Optional[int] = None
    #: Share the time range with the other datasets that have this on (matched
    #: by date, so files with different time axes line up).
    sync_time: bool = True
    level_index: Optional[int] = None
    #: Units: "" as stored; else a key of core/units.py. unit_from is what the
    #: data is in, when the file's units aren't recognised.
    unit_from: str = ""
    unit_to: str = ""
    #: (lon0, lon1, lat0, lat1), or None for the whole domain.
    region: Optional[Tuple[float, float, float, float]] = None
    region_name: str = "Whole domain"
    #: Where it came from and what it is, in a few lines (e.g. sent from
    #: Plot Studio: the layer, its file, what wasn't carried over).
    note: str = ""
    #: The file's time axis: from its time bounds (None: as the store opens
    #: it), and its dates moved by this many days (Plot Studio's Calendar).
    time_from_bounds: Optional[bool] = None
    time_shift_days: float = 0.0
    #: The file's formulas (variables made from a typed expression on
    #: Plot Studio's Load page, core/formula.py): {name: {"expr", "units"}}.
    formulas: Dict[str, Any] = field(default_factory=dict)

    def names(self) -> List[str]:
        """Every variable this dataset stands for."""
        return list(self.variables) if self.variables else ([self.variable] if self.variable else [])

    def span(self, n: int) -> Tuple[int, int]:
        """(first, last) step used, of `n` (inclusive)."""
        if n <= 0:
            return 0, -1
        if self.time_mode != "range":
            return 0, n - 1
        stop = n - 1 if self.time_stop is None else max(0, min(self.time_stop, n - 1))
        return max(0, min(self.time_start, stop)), stop

    def to_json(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_message(cls, msg: Dict[str, Any]) -> "Input":
        """A dataset sent from Plot Studio (core/bridge.dataset_message)."""
        item = cls.from_json(msg)
        if not str(msg.get("name") or "").strip():
            item.name = "From Plot Studio"
        return item

    @classmethod
    def from_json(cls, data: Dict[str, Any]) -> "Input":
        known = {k: v for k, v in (data or {}).items() if k in cls.__dataclass_fields__}
        if known.get("region") is not None:
            try:
                box = tuple(float(v) for v in known["region"])
            except (TypeError, ValueError):
                box = ()
            # Four numbers (lon0, lon1, lat0, lat1), or none at all.
            known["region"] = box if len(box) == 4 else None
        known["variables"] = list(known.get("variables") or [])
        return cls(**known)


@dataclass
class Result:
    """Something an analysis made: a field or series, and how it was made."""
    name: str
    analysis: str                    # a catalog key
    source: str                      # the input's name
    settings: Dict[str, Any] = field(default_factory=dict)
    data: Any = None                 # an xarray object, once analyses run
    summary: str = ""
    #: The variable of `data` to show first (Plot Studio opens it).
    main: str = ""
    #: Where it was saved as NetCDF ("" not yet).
    path: str = ""
    #: The calculation's own results (e.g. compute.eof.EOFResult), for previews.
    arrays: Any = None
    #: The session's datasets when it ran (Input.to_json each), so "Python
    #: code" can make it again as it was.
    inputs: List[Dict[str, Any]] = field(default_factory=list)

    def __post_init__(self):
        # Every result described: each dimension's entries labelled, units and
        # names where the calculation left them out (compute/metadata.py).
        if self.data is not None:
            from esdtools.tools.analysis.compute import metadata
            self.data = metadata.complete(self.data)


class SessionCore:
    """The datasets and results, and reading them (no Qt). `_datasets_changed`
    and `_results_changed` say when they change (session.Session: Qt signals)."""

    def __init__(self, *args, **kwargs):
        if getattr(self, "_core_ready", False):   # once (cooperative __init__s)
            return
        self._core_ready = True
        self.store = dm.DatasetStore()
        self.inputs: List[Input] = []
        self.results: List[Result] = []

    def _datasets_changed(self) -> None:
        pass

    def _results_changed(self) -> None:
        pass

    # -- datasets ---------------------------------------------------------------
    def new_input(self, **values) -> Input:
        n = len(self.inputs) + 1
        names = {i.name for i in self.inputs}
        while f"Dataset {n}" in names:
            n += 1
        item = Input(name=f"Dataset {n}", **values)
        self.inputs.append(item)
        self._datasets_changed()
        return item

    def add_input(self, item: Input) -> Input:
        """An input as it was (restored), renamed if its name is taken."""
        names = {i.name for i in self.inputs}
        base, n = item.name, 2
        while item.name in names:
            item.name = f"{base} ({n})"
            n += 1
        self.inputs.append(item)
        self._datasets_changed()
        return item

    def remove_input(self, item: Input) -> None:
        if item in self.inputs:
            self.inputs.remove(item)
            self.store.release_unused([i.path for i in self.inputs if i.path])
            self._datasets_changed()

    def open_input(self, item: Input) -> Optional[dm.DatasetInfo]:
        """Open the dataset's file (as the Data page does), its time axis as the
        dataset says: from its time bounds or not, the dates moved."""
        if not item.path or item.path.startswith(RESULT_PREFIX):
            return self.info(item)
        if item.formulas:
            self.store.register_formulas(item.path, item.formulas)
        info = self.store.open(item.path)
        if item.time_from_bounds is not None \
                and bool(item.time_from_bounds) != info.time_from_bounds:
            info.set_time_from_bounds(bool(item.time_from_bounds))
        shift = float(item.time_shift_days or 0.0)
        if shift and shift != info.time_shift_days:
            info.set_time_shift(shift)
        return info

    def ready_inputs(self) -> List[Input]:
        """Datasets with a file that opened and a variable chosen."""
        return [i for i in self.inputs if i.variable and self.info(i) is not None]

    def info(self, item: Input) -> Optional[dm.DatasetInfo]:
        if item.path.startswith(RESULT_PREFIX):
            return self._result_info(item.path[len(RESULT_PREFIX):])
        return self.store.get(item.path) if item.path else None

    # -- results as inputs ---------------------------------------------------------
    def result_input(self, name: str) -> Optional[Input]:
        """A result as an input of the next analysis ("result:<name>" in the
        input lists): its main variable, over its whole domain."""
        res = next((r for r in self.results if r.name == name), None)
        if res is None or res.data is None or self._result_info(name) is None:
            return None
        info = self._result_info(name)
        variable = res.main if res.main in info.variables else next(iter(info.variables), "")
        if not variable:
            return None
        return Input(name=f"Result: {name}", path=RESULT_PREFIX + name, variable=variable,
                     note=res.summary)

    def _result_info(self, name: str) -> Optional[dm.DatasetInfo]:
        res = next((r for r in self.results if r.name == name), None)
        if res is None or res.data is None:
            return None
        cache = self.__dict__.setdefault("_result_infos", {})
        key = (name, id(res.data))
        if key not in cache:
            ds = res.data
            info = dm.DatasetInfo(path=RESULT_PREFIX + name, dataset=ds, format="Result")
            names = list(getattr(ds, "data_vars", None) or getattr(ds, "variables", {}))
            for v in names:
                try:
                    vi = dm.describe_variable(ds, v)
                except Exception:              # noqa: BLE001 - not a field
                    continue
                if vi is not None and len(vi.dims):
                    info.variables[v] = vi
            info.raw_dataset = ds
            cache[key] = info if info.variables else None
        return cache[key]

    def var_info(self, item: Input) -> Optional[dm.VarInfo]:
        info = self.info(item)
        return info.variables.get(item.variable) if info is not None else None

    def find(self, name: str) -> Optional[Input]:
        """A dataset by its name, or a result as "result:<its name>"."""
        if isinstance(name, str) and name.startswith("result:"):
            return self.result_input(name[len("result:"):])
        return next((i for i in self.inputs if i.name == name), None)

    def describe(self, item: Input) -> str:
        """One line for lists: 'tas · 1950-01 to 2014-12 · 5°S–5°N'."""
        names = item.names()
        parts = [names[0] if len(names) == 1 else
                 f"{len(names)} variables" if names else "no variable"]
        var, info = self.var_info(item), self.info(item)
        if var is not None and var.time_dim and info is not None:
            labels = info.time_labels(var.time_dim)
            if labels:
                start, stop = item.span(len(labels))
                parts.append(f"{labels[start].text[:10]} to {labels[stop].text[:10]}")
        if item.unit_to:
            from esdtools.core import units as U
            parts.append(f"in {U.label(item.unit_to)}")
        parts.append(item.region_name or "Whole domain")
        return " · ".join(parts)

    def unit_change(self, item: Input, var: dm.VarInfo) -> Tuple[float, float, str]:
        """(scale, offset, units label) taking `var` to the dataset's units;
        (1, 0, its own units) when there's nothing to do or it can't be done."""
        from esdtools.core import units as U
        own = var.units or ""
        if not item.unit_to:
            return 1.0, 0.0, own
        hint = "precipitation" if U.looks_like_precipitation(
            var.name, var.long_name, var.standard_name) else ""
        src = item.unit_from or U.recognise(own, hint)
        conv = U.conversion(src, item.unit_to) if src else None
        if conv is None:
            return 1.0, 0.0, own
        return conv[0], conv[1], U.label(item.unit_to)

    def subset(self, item: Input, variable: str = ""):
        """A variable of the dataset (its first by default) as the analyses
        see it: in its units, over its time steps, at its level, in its region
        (an xarray DataArray, read lazily)."""
        import numpy as np
        import xarray as xr
        info = self.info(item)
        name = variable or item.variable
        var = info.variables.get(name) if info is not None else None
        if info is None or var is None:
            raise ValueError(f"{item.name}: no file or no variable")
        da = info.dataset[name]
        if var.time_dim in da.dims:
            first, last = item.span(da.sizes[var.time_dim])
            da = da.isel({var.time_dim: slice(first, last + 1)})
        if var.level_dim in da.dims and item.level_index is not None:
            da = da.isel({var.level_dim: item.level_index})
        for dim in var.extra_dims:
            if dim in da.dims:
                da = da.isel({dim: 0})
        if item.region is not None and var.lat_name and var.lon_name:
            lon0, lon1, lat0, lat1 = item.region
            lat, lon = da[var.lat_name], da[var.lon_name]
            in_lat = (lat >= lat0) & (lat <= lat1)
            if abs(lon1 - lon0) >= 360:
                in_lon = xr.ones_like(lon, dtype=bool)
            else:
                a, b, l360 = lon0 % 360, lon1 % 360, lon % 360
                # East west of West: the box crosses the date line (or 0°).
                in_lon = ((l360 >= a) & (l360 <= b)) if a <= b else ((l360 >= a) | (l360 <= b))
            if lat.ndim == 1 and lon.ndim == 1 and lat.dims != lon.dims:
                da = da.isel({lat.dims[0]: np.flatnonzero(in_lat.values),
                              lon.dims[0]: np.flatnonzero(in_lon.values)})
            else:
                da = da.where(in_lat & in_lon)
        scale, offset, label = self.unit_change(item, var)
        if (scale, offset) != (1.0, 0.0):
            attrs = dict(da.attrs, units=label)
            da = (da * scale + offset).assign_attrs(attrs)
        return da

    # -- results ----------------------------------------------------------------
    def add_result(self, result: Result) -> Result:
        names = {r.name for r in self.results}
        base, n = result.name, 2
        while result.name in names:
            result.name = f"{base} ({n})"
            n += 1
        self.results.append(result)
        self._results_changed()
        return result

    def remove_result(self, result: Result) -> None:
        if result in self.results:
            self.results.remove(result)
            self._results_changed()

    # -- saved between sessions -------------------------------------------------
    def to_json(self) -> Dict[str, Any]:
        return {"inputs": [i.to_json() for i in self.inputs]}

    def close(self) -> None:
        self.store.close_all()
