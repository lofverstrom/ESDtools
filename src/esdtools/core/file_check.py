"""
file_check.py

Data Studio's Check tab without Qt: every variable of a file at once, each
with its numbers (range, mean, how much is missing) and what Plot Studio's
data check (core/data_check.py) finds wrong with it: fill values left in,
values outside what the units allow, time steps that repeat or are missing,
calendars, coordinates in radians. Any file Plot Studio opens (netCDF,
GRIB, tables ...).

    report = check_file(path)            FileReport
    report.variables                     [VarReport], the plottable ones
    report.notes                         about the file as a whole
    report.count                         how many findings (warnings and notes)

The numbers come from the same sample the check reads (a few steps through
the record, thinned): quick on a big file, and said so when it's a sample.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import List, Optional

import numpy as np

from esdtools.core import data_check as DC
from esdtools.core import data_model as dm


@dataclass
class VarReport:
    name: str
    what: str                         # long name, units
    shape: str                        # "time × lat × lon (1200 × 96 × 144)"
    grid: str                         # regular, curvilinear, unstructured, stations
    values: int = 0                   # numbers read
    sampled: bool = False             # True: a sample, not every value
    missing: float = 0.0              # share missing (0 to 1)
    lo: float = float("nan")
    hi: float = float("nan")
    mean: float = float("nan")
    findings: List[DC.Finding] = field(default_factory=list)


@dataclass
class FileReport:
    path: str
    variables: List[VarReport] = field(default_factory=list)
    skipped: List[str] = field(default_factory=list)       # "name: why not"
    notes: List[str] = field(default_factory=list)
    error: str = ""

    @property
    def count(self) -> int:
        return sum(len(v.findings) for v in self.variables)


def _coord_notes(info: dm.DatasetInfo) -> List[str]:
    """Longitudes 0 to 360 or -180 to 180, latitudes north to south: not
    wrong, but worth knowing when files are put together."""
    out = []
    ds = info.dataset
    for name in ("lon", "longitude", "nav_lon", "TLONG"):
        if name in ds.variables:
            try:
                v = np.asarray(ds[name].values, dtype=float)
                v = v[np.isfinite(v)]
                if v.size:
                    lo, hi = float(v.min()), float(v.max())
                    how = " (0 to 360: west is above 180)" if hi > 180 else \
                        " (west is negative)" if lo < 0 else ""
                    out.append(f"Longitudes from {lo:.4g} to {hi:.4g}{how}")
            except (TypeError, ValueError):
                pass
            break
    for name in ("lat", "latitude"):
        if name in ds.dims and ds[name].ndim == 1 and ds[name].size > 1:
            try:
                v = np.asarray(ds[name].values, dtype=float)
                if v[0] > v[-1]:
                    out.append("Latitudes go from north to south (fine for plotting; some "
                               "tools expect south to north)")
            except (TypeError, ValueError):
                pass
            break
    return out


def _few_fills(z: np.ndarray) -> List[DC.Finding]:
    """Fill numbers in a small sample (a short table), which core/data_check.py
    leaves alone below 10 values: a stand-in (-999, 1e20 ...) far from the rest."""
    z = z[np.isfinite(z)]
    if z.size == 0 or z.size >= 50:
        return []
    out = []
    for v in sorted(set(z.tolist())):
        if not (abs(v) >= DC.HUGE or v in DC.SENTINELS):
            continue
        rest = z[z != v]
        if rest.size:
            span = max(float(rest.max() - rest.min()), 1.0)
            if rest.min() - span <= v <= rest.max() + span and abs(v) < DC.HUGE:
                continue
        n = int((z == v).sum())
        out.append(DC.Finding("fill", f"{DC._num(v)} looks like a fill value that isn't "
                                      f"marked as missing ({n} of {z.size} values)",
                              hint="Mark it as missing (Tables) or set it as _FillValue "
                                   "(netCDF)"))
    return out


def _grid_words(var: dm.VarInfo) -> str:
    if getattr(var, "points", False):
        return "stations"
    return var.grid


def check_file(path: str, store: Optional[dm.DatasetStore] = None) -> FileReport:
    store = store or dm.DatasetStore()
    report = FileReport(path)
    try:
        info = store.open(path)
    except Exception as exc:                    # noqa: BLE001 - said, not raised
        report.error = str(exc) or type(exc).__name__
        return report
    DC.forget(getattr(info, "path", path))
    report.notes = _coord_notes(info)
    note = info.dataset.attrs.get("reader_note") if hasattr(info, "dataset") else ""
    if note:
        report.notes.insert(0, str(note))
    for name, var in info.variables.items():
        if not var.plottable:
            if var.reason:
                report.skipped.append(f"{name}: {var.reason}")
            continue
        dims = " × ".join(var.dims)
        sizes = " × ".join(str(n) for n in var.shape)
        what = ", ".join(t for t in (var.long_name, var.units) if t)
        r = VarReport(name, what, f"{dims} ({sizes})", _grid_words(var))
        try:
            z = DC._sample(info, var, None)
            total = int(np.prod(var.shape)) if var.shape else 1
            r.values = int(z.size)
            r.sampled = z.size < total
            if z.size:
                ok = np.isfinite(z)
                r.missing = 1.0 - float(ok.mean())
                if ok.any():
                    good = z[ok]
                    r.lo, r.hi, r.mean = float(good.min()), float(good.max()), float(good.mean())
        except Exception:                       # noqa: BLE001 - numbers are a bonus
            pass
        r.findings = DC.check(info, var, None)
        if not any(f.key == "fill" for f in r.findings):
            r.findings += _few_fills(z if r.values else np.array([]))
        report.variables.append(r)
    return report


def summary(report: FileReport) -> str:
    """In a line: "3 variables, 2 things to look at"."""
    if report.error:
        return "Couldn't be read"
    n = len(report.variables)
    k = report.count
    vars_ = f"{n} variable" + ("" if n == 1 else "s")
    if not k:
        return f"{vars_}, nothing found to look at"
    return f"{vars_}, {k} thing" + ("" if k == 1 else "s") + " to look at"


def file_label(path: str) -> str:
    return os.path.basename(path)
