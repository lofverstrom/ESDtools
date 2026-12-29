"""A tiny stand-in for the parts of xarray that slicing.py uses, so its
reductions can be tested where xarray isn't installed. Named dimensions,
isel, where, weighted means (NaNs left out), transpose, attrs and coords;
and for the exported scripts (export/time_code.py): the .dt accessor
(month, year, day, dayofyear, season, days_in_month), isin, sel by a boolean mask or a
label, groupby(...).sum() / .mean(), notnull, rename and xr.where.
Not a general xarray."""
from __future__ import annotations

from typing import Dict

import numpy as np


class DataArray:
    def __init__(self, values, dims=(), attrs=None, coords=None, name=None):
        self.values = np.asarray(values)
        self.dims = tuple(dims)
        assert self.values.ndim == len(self.dims), (self.values.shape, self.dims)
        self.attrs = dict(attrs or {})
        self.coords = dict(coords or {})        # name -> DataArray
        self.name = name

    # -- shape --------------------------------------------------------------
    @property
    def sizes(self) -> Dict[str, int]:
        return dict(zip(self.dims, self.values.shape, strict=True))

    @property
    def shape(self):
        return self.values.shape

    @property
    def ndim(self):
        return self.values.ndim

    @property
    def dtype(self):
        return self.values.dtype

    @property
    def size(self):
        return self.values.size

    def __getitem__(self, key):
        if isinstance(key, str):
            return self.coords[key]
        return self.values[key]

    def copy(self, data=None):
        """A copy, with `data` instead of the values when given (xarray's copy)."""
        values = self.values.copy() if data is None else np.asarray(data)
        return DataArray(values, self.dims, self.attrs, self.coords, self.name)

    # -- selection ----------------------------------------------------------
    def isel(self, sel: Dict[str, object] = None, **kw):
        sel = dict(sel or {}, **kw)
        index = []
        dims = []
        for d in self.dims:
            if d in sel:
                v = sel[d]
                if isinstance(v, slice):
                    v = np.arange(self.values.shape[self.dims.index(d)])[v]
                if np.ndim(v) == 0:
                    index.append(int(v))
                else:
                    index.append(np.asarray(v, int))
                    dims.append(d)
            else:
                index.append(slice(None))
                dims.append(d)
        # numpy mixes advanced indices oddly: take one dimension at a time.
        vals = self.values
        axis = 0
        for d, ix in zip(self.dims, index, strict=True):
            if isinstance(ix, slice):
                axis += 1
                continue
            vals = np.take(vals, ix, axis=axis)
            if np.ndim(ix) != 0:
                axis += 1
        coords = {}
        for name, c in self.coords.items():
            if set(c.dims) <= set(self.dims):
                sub = {d: sel[d] for d in c.dims if d in sel}
                sub = {d: (np.arange(c.sizes[d])[v] if isinstance(v, slice) else v)
                       for d, v in sub.items()}
                if c is self or name == self.name:
                    # A coordinate's own entry: its values, not itself again.
                    coords[name] = DataArray(np.take(c.values, sub[c.dims[0]], axis=0)
                                             if sub else c.values,
                                             c.dims if not sub or np.ndim(sub[c.dims[0]])
                                             else (), c.attrs)
                    continue
                coords[name] = c.isel(sub) if sub else c
        return DataArray(vals, dims, self.attrs, coords, self.name)

    def _aligned(self, other, dims):
        """other's values broadcast to `dims` (a superset of other's dims)."""
        vals = np.asarray(other.values)
        src = list(other.dims)
        for d in dims:
            if d not in src:
                vals = vals[..., None]
                src.append(d)
        order = [src.index(d) for d in dims]
        return np.transpose(vals, order)

    def where(self, cond):
        if not set(cond.dims) <= set(self.dims):             # (w.where(field.notnull()))
            return where(cond, self.astype_float(), np.nan)
        c = self._aligned(cond, self.dims)
        return DataArray(np.where(c, self.values.astype(float), np.nan), self.dims,
                         self.attrs, self.coords, self.name)

    def astype_float(self):
        return DataArray(self.values.astype(float), self.dims, self.attrs, self.coords,
                         self.name)

    def weighted(self, w):
        return _Weighted(self, w)

    def mean(self, dims, skipna=True):
        return self.weighted(DataArray(np.ones([self.sizes[d] for d in _list(dims)]),
                                       _list(dims))).mean(dims)

    def transpose(self, *dims):
        order = [self.dims.index(d) for d in dims]
        return DataArray(np.transpose(self.values, order), dims, self.attrs, self.coords,
                         self.name)

    def fillna(self, v):
        return DataArray(np.where(np.isnan(self.values), v, self.values), self.dims, self.attrs)

    # -- arithmetic used by preprocess.in_region ---------------------------
    def _op(self, other, fn):
        if isinstance(other, DataArray):
            dims = list(self.dims) + [d for d in other.dims if d not in self.dims]
            a = self._aligned(self, dims)
            b = self._aligned(other, dims)
            coords = {k: c for k, c in {**other.coords, **self.coords}.items()
                      if set(c.dims) <= set(dims) and (c.dims or k not in dims)}
            return DataArray(fn(a, b), dims, coords=coords)
        return DataArray(fn(self.values, other), self.dims, coords=self.coords)

    def __sub__(self, o): return self._op(o, np.subtract)
    def __mod__(self, o): return self._op(o, np.mod)
    def __ge__(self, o): return self._op(o, np.greater_equal)
    def __le__(self, o): return self._op(o, np.less_equal)
    def __gt__(self, o): return self._op(o, np.greater)
    def __lt__(self, o): return self._op(o, np.less)
    def __and__(self, o): return self._op(o, np.logical_and)
    def __or__(self, o): return self._op(o, np.logical_or)
    def __invert__(self): return DataArray(~self.values, self.dims)

    def __array__(self, dtype=None, copy=None):
        return np.asarray(self.values, dtype=dtype)

    # -- for the exported scripts' time selections (export/time_code.py) ----
    __hash__ = object.__hash__

    def __eq__(self, o): return self._op(o, np.equal)          # noqa: E704
    def __add__(self, o): return self._op(o, np.add)           # noqa: E704
    def __mul__(self, o): return self._op(o, np.multiply)      # noqa: E704
    def __truediv__(self, o):                                  # noqa: E301
        with np.errstate(invalid="ignore", divide="ignore"):
            return self._op(o, np.divide)

    @property
    def dt(self):
        return _Dt(self)

    def isin(self, values):
        return DataArray(np.isin(self.values, list(values)), self.dims, coords=self.coords)

    def notnull(self):
        v = self.values
        ok = np.isfinite(v) if np.issubdtype(v.dtype, np.number) else np.ones(v.shape, bool)
        return DataArray(ok, self.dims, coords=self.coords)

    def rename(self, name):
        return DataArray(self.values, self.dims, self.attrs, self.coords, name)

    def sel(self, indexers=None, **kw):
        """A boolean mask along a dimension, or a label of a dimension coordinate."""
        out = self
        for d, v in dict(indexers or {}, **kw).items():
            if isinstance(v, DataArray) and v.values.dtype == bool:
                out = out.isel({d: np.flatnonzero(v.values)})
            else:
                labels = np.asarray(out.coords[d].values)
                out = out.isel({d: int(np.flatnonzero(labels == v)[0])})
        return out

    def sum(self, dims, skipna=True):
        dims = _list(dims)
        axes = tuple(self.dims.index(d) for d in dims)
        out = np.nansum(np.asarray(self.values, float), axis=axes)
        rest = [d for d in self.dims if d not in dims]
        return DataArray(out, rest, coords={k: c for k, c in self.coords.items()
                                            if set(c.dims) <= set(rest)})

    def groupby(self, key):
        return _GroupBy(self, key)


class _Weighted:
    def __init__(self, da, w):
        self.da, self.w = da, w

    def mean(self, dims, skipna=True):
        dims = _list(dims)
        da = self.da
        w = da._aligned(self.w, da.dims) if set(self.w.dims) <= set(da.dims) else None
        vals = np.asarray(da.values, float)
        w = np.broadcast_to(w, vals.shape).astype(float)
        ok = np.isfinite(vals)
        axes = tuple(da.dims.index(d) for d in dims)
        num = np.where(ok, vals * w, 0.0).sum(axis=axes)
        den = np.where(ok, w, 0.0).sum(axis=axes)
        with np.errstate(invalid="ignore", divide="ignore"):
            out = num / den
        rest = [d for d in da.dims if d not in dims]
        coords = {k: c for k, c in da.coords.items() if set(c.dims) <= set(rest)}
        return DataArray(out, rest, da.attrs, coords, da.name)


class _Dt:
    """The .dt accessor: from numpy dates, or cftime-like objects."""
    SEASON = {12: "DJF", 1: "DJF", 2: "DJF", 3: "MAM", 4: "MAM", 5: "MAM",
              6: "JJA", 7: "JJA", 8: "JJA", 9: "SON", 10: "SON", 11: "SON"}

    def __init__(self, da):
        self.da = da
        v = np.asarray(da.values)
        if np.issubdtype(v.dtype, np.datetime64):
            self._month = v.astype("datetime64[M]").astype(int) % 12 + 1
            self._year = v.astype("datetime64[Y]").astype(int) + 1970
        else:
            self._month = np.array([x.month for x in v.ravel()]).reshape(v.shape)
            self._year = np.array([x.year for x in v.ravel()]).reshape(v.shape)

    def _wrap(self, values):
        return DataArray(values, self.da.dims, coords={self.da.name: self.da}
                         if self.da.name else {})

    @property
    def month(self):
        return self._wrap(self._month)

    @property
    def year(self):
        return self._wrap(self._year)

    @property
    def day(self):
        v = np.asarray(self.da.values)
        if np.issubdtype(v.dtype, np.datetime64):
            return self._wrap((v.astype("datetime64[D]") - v.astype("datetime64[M]")).astype(int) + 1)
        return self._wrap(np.array([x.day for x in v.ravel()]).reshape(v.shape))

    @property
    def dayofyear(self):
        v = np.asarray(self.da.values)
        if np.issubdtype(v.dtype, np.datetime64):
            return self._wrap((v.astype("datetime64[D]") - v.astype("datetime64[Y]")).astype(int) + 1)
        return self._wrap(np.array([x.dayofyr for x in v.ravel()]).reshape(v.shape))

    @property
    def decimal_year(self):
        """The year and the share of it gone, in the dates' calendar."""
        v = np.asarray(self.da.values)
        if np.issubdtype(v.dtype, np.datetime64):
            y = v.astype("datetime64[Y]")
            start = y.astype("datetime64[s]")
            length = ((y + np.timedelta64(1, "Y")).astype("datetime64[s]") - start).astype(float)
            out = y.astype(int) + 1970 + (v.astype("datetime64[s]") - start).astype(float) / length
            return self._wrap(out)
        out = []
        for x in v.ravel():
            start = type(x)(x.year, 1, 1)
            length = (type(x)(x.year + 1, 1, 1) - start).total_seconds()
            out.append(x.year + (x - start).total_seconds() / length)
        return self._wrap(np.asarray(out).reshape(v.shape))

    @property
    def season(self):
        return self._wrap(np.array([self.SEASON[int(m)] for m in self._month.ravel()]
                                   ).reshape(self._month.shape))

    @property
    def days_in_month(self):
        import calendar
        v = np.asarray(self.da.values)
        if np.issubdtype(v.dtype, np.datetime64):
            days = [calendar.monthrange(int(y), int(m))[1]
                    for y, m in zip(self._year.ravel(), self._month.ravel(), strict=True)]
        else:
            days = [x.daysinmonth for x in v.ravel()]
        return self._wrap(np.asarray(days).reshape(v.shape))


class _GroupBy:
    """groupby(key).sum() / .mean() along the key's dimension, the groups in
    the order of their labels (as xarray's)."""

    def __init__(self, da, key):
        self.da, self.key = da, key

    def _reduce(self, fn):
        dim = self.key.dims[0]
        labels = np.asarray(self.key.values)
        axis = self.da.dims.index(dim)
        vals = np.asarray(self.da.values, float)
        groups = sorted(set(labels.tolist()))
        import warnings
        with np.errstate(invalid="ignore"), warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)       # (an all-missing group)
            out = np.stack([fn(np.compress(labels == g, vals, axis=axis), axis=axis)
                            for g in groups])
        rest = [d for d in self.da.dims if d != dim]
        name = self.key.name or "group"
        coords = {name: DataArray(np.asarray(groups), (name,))}
        coords.update({k: c for k, c in self.da.coords.items() if set(c.dims) <= set(rest)})
        return DataArray(out, [name] + rest, coords=coords)

    def sum(self, dim=None, skipna=True):
        return self._reduce(np.nansum)

    def mean(self, dim=None, skipna=True):
        return self._reduce(np.nanmean)

    def std(self, dim=None, ddof=0, skipna=True):
        def f(v, axis):
            n = np.isfinite(v).sum(axis=axis)
            with np.errstate(invalid="ignore", divide="ignore"):
                out = np.nanstd(v, axis=axis, ddof=0) * np.sqrt(n / np.maximum(n - ddof, 0))
            return np.where(n > ddof, out, np.nan)
        return self._reduce(f)


def where(cond, x, y):
    """xr.where: x where cond, else y, broadcast over every dimension."""
    parts = [p for p in (cond, x, y) if isinstance(p, DataArray)]
    dims = []
    for p in parts:
        dims += [d for d in p.dims if d not in dims]
    probe = DataArray(np.zeros([1] * len(dims)), dims)

    def full(p):
        return probe._aligned(p, dims) if isinstance(p, DataArray) else p
    out = np.where(full(cond), full(x), full(y))
    coords = {}
    for p in parts:
        coords.update({k: c for k, c in p.coords.items() if set(c.dims) <= set(dims)})
    return DataArray(out, dims, coords=coords)


def _list(dims) -> list:
    return [dims] if isinstance(dims, str) else list(dims)


class Dataset:
    def __init__(self, variables: Dict[str, DataArray], coords=None, attrs=None):
        # As xarray's: values may be (dims, values[, attrs]) tuples.
        def as_da(spec):
            if isinstance(spec, DataArray):
                return spec
            if hasattr(spec, "dims") and hasattr(spec, "values"):
                # A real xarray Variable or DataArray (test_slicing's DA when
                # xarray is installed): its values, dims and attributes.
                return DataArray(np.asarray(spec.values), tuple(spec.dims),
                                 dict(getattr(spec, "attrs", {}) or {}))
            dims, values, *rest = spec
            dims = (dims,) if isinstance(dims, str) else tuple(dims)
            return DataArray(values, dims, rest[0] if rest else None)
        variables = {k: as_da(v) for k, v in dict(variables).items()}
        variables.update({k: as_da(v) for k, v in dict(coords or {}).items()})
        self.attrs = dict(attrs or {})
        self.variables = dict(variables)
        for name, v in self.variables.items():
            v.name = name
        # Every variable carries the coordinates on its dims: with `coords`
        # given (as xarray's), just those; else any variable on its dims.
        coord_names = set(coords) if coords is not None else set(self.variables)
        # As xarray's: what came in `coords` is a coordinate, not a data variable.
        self._coord_names = set(coords or {})
        for v in self.variables.values():
            if coords is not None and v.name in coord_names:
                continue
            for name, c in self.variables.items():
                if name in coord_names and len(c.dims) >= 1 \
                        and set(c.dims) <= set(v.dims) and name != v.name:
                    v.coords.setdefault(name, c)

    def __getitem__(self, name):
        return self.variables[name]

    @property
    def dims(self):
        out = {}
        for v in self.variables.values():
            out.update(v.sizes)
        return out

    sizes = dims

    @property
    def data_vars(self):
        return {k: v for k, v in self.variables.items()
                if not (len(v.dims) == 1 and v.dims[0] == k)
                and k not in getattr(self, "_coord_names", ())}

    def assign_coords(self, coords):
        """A new Dataset with these coordinates (name: (dims, values, attrs))."""
        new = {k: DataArray(v.values, v.dims, v.attrs) for k, v in self.variables.items()}
        for name, spec in coords.items():
            dims, values, attrs = (tuple(spec) + ({},))[:3] if isinstance(spec, tuple) \
                else (spec.dims, spec.values, spec.attrs)
            new[name] = DataArray(values, (dims,) if isinstance(dims, str) else dims, attrs)
        out = Dataset(new, attrs=self.attrs)
        out._coord_names = set(getattr(self, "_coord_names", ())) | set(coords)
        return out

    def to_netcdf(self, path):
        """A stand-in: the variables' names and shapes, as JSON."""
        import json
        with open(path, "w") as f:
            json.dump({k: list(v.dims) for k, v in self.variables.items()}, f)
