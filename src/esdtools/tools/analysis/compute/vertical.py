"""
vertical.py

Vertical interpolation: a field on hybrid sigma–pressure, sigma or pressure
levels onto pressure levels, or onto another dataset's levels (no Qt).

BORROWED CODE
-------------
The method here is borrowed from GeoCAT-comp (NSF NCAR), and its functions
are adapted from there, rewritten for numpy arrays. See the "Borrowed from"
note on each function.

    geocat/comp/interpolation.py, commit 413560f (2026-09-10):
    https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/interpolation.py
    in particular interp_hybrid_to_pressure (#L520) and the functions it uses.
    The line numbers (#L…) below are those of that commit:
    https://github.com/NCAR/geocat-comp/blob/413560fe513795591ae9c3be1e6ba4084500eddc/geocat/comp/interpolation.py
    Copyright 2019 University Corporation for Atmospheric Research (NSF NCAR).
    Apache License 2.0
    (licenses/GEOCAT-COMP-LICENSE.txt; THIRD_PARTY_NOTICES.md).

GeoCAT-comp acknowledges that its implementation is "mostly based on" the
work of Brian Medeiros, Matthew Long and Deepak Cherian (NSF NCAR). It mirrors
NCL's vinth2p and vinth2p_ecmwf:
    https://www.ncl.ucar.edu/Document/Functions/Built-in/vinth2p.shtml
    https://www.ncl.ucar.edu/Document/Functions/Built-in/vinth2p_ecmwf.shtml

GeoCAT-comp interpolates along the level axis with MetPy's interpolate_1d
and log_interpolate_1d. interp_columns below follows how those work:
    https://github.com/Unidata/MetPy/blob/main/src/metpy/interpolate/one_dimension.py
    (commit 07df928; interpolate_1d at #L52, log_interpolate_1d at #L181).
    Copyright (c) 2008-2025, MetPy Developers. BSD 3-Clause
    License (licenses/METPY-LICENSE.txt).

The extrapolation below the ground follows ECMWF's formulas, as given in
Trenberth, K. E., J. C. Berry and L. E. Buja, 1993: Vertical Interpolation and
Truncation of Model-Coordinate Data. NCAR Technical Note NCAR/TN-396+STR,
https://dx.doi.org/10.5065/D6HX19NH (equations 15 and 16).

Changes from GeoCAT-comp:
* numpy rather than xarray, dask and pint;
* columns interpolated all at once, with missing levels left out of a column;
* the target can be levels that change from column to column (another
  dataset's hybrid levels with this field's surface pressure), which also
  covers GeoCAT-comp's interp_sigma_to_hybrid;
* the surface level comes from the column's highest pressure rather than the
  level coordinate's largest value;
* the hybrid, sigma or pressure coordinate is found in the file from its CF
  attributes (formula_terms) or the usual names.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.progress import QUIET

#: The 21 mandatory pressure levels (Pa).
#: Borrowed from GeoCAT-comp's __pres_lev_mandatory__ (interpolation.py, top of file).
MANDATORY_LEVELS_PA = np.array([1000, 925, 850, 700, 500, 400, 300, 250, 200, 150, 100, 70,
                                50, 30, 20, 10, 7, 5, 3, 2, 1], dtype=float) * 100.0

#: Constants of the extrapolation, as in GeoCAT-comp's _temp_extrapolate and
#: _geo_height_extrapolate.
R_D = 287.04                 # dry air gas constant (J kg-1 K-1)
G = 9.80616                  # gravity (m s-2)
LAPSE = 0.0065               # standard lapse rate (K m-1)

METHODS = ("linear", "log")
VARIABLES = ("auto", "temperature", "geopotential", "other")


# ---------------------------------------------------------------------------
# Pressure on the model levels
# ---------------------------------------------------------------------------
def pressure_at_hybrid_levels(ps: np.ndarray, hya: np.ndarray, hyb: np.ndarray,
                              p0: float = 100000.0) -> np.ndarray:
    """Pressure (Pa) at hybrid levels, p(k) = hya(k)·p0 + hyb(k)·ps, levels
    first: (levels, *ps.shape).

    Borrowed from GeoCAT-comp's pressure_at_hybrid_levels (interpolation.py,
    https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/interpolation.py#L353;
    NCL's pres_hybrid_ccm). For the other CF form, p = ap(k) + b(k)·ps, pass
    ap as `hya` with p0 = 1 (GeoCAT-comp's docstring suggests the same)."""
    hya = np.asarray(hya, dtype=float).reshape(-1)
    hyb = np.asarray(hyb, dtype=float).reshape(-1)
    if hya.shape != hyb.shape:
        raise ValueError(f"dimension mismatch: hya: {hya.shape} hyb: {hyb.shape}")
    ps = np.asarray(ps, dtype=float)
    expand = (slice(None),) + (None,) * ps.ndim
    return hya[expand] * float(p0) + hyb[expand] * ps[None]


def sigma_from_hybrid(ps, hya, hyb, p0: float = 100000.0) -> np.ndarray:
    """Sigma at hybrid levels, sig(k) = hya(k)·p0/ps + hyb(k).

    Borrowed from GeoCAT-comp's _sigma_from_hybrid (interpolation.py#L154)."""
    return pressure_at_hybrid_levels(ps, hya, hyb, p0) / np.asarray(ps, dtype=float)[None]


# ---------------------------------------------------------------------------
# Interpolation along each column
# ---------------------------------------------------------------------------
def interp_columns(x, xp: np.ndarray, values: np.ndarray, log: bool = False,
                   fill_value: float = np.nan) -> np.ndarray:
    """`values` (levels × columns) given at `xp` (levels × columns), linearly
    interpolated to `x`: new levels (n,) the same in every column, or
    (n × columns). Points outside a column's levels get `fill_value`.

    Adapted from MetPy's interpolate_1d and log_interpolate_1d (one_dimension.py,
    see the top of this file), which GeoCAT-comp's interp_hybrid_to_pressure
    calls. As in MetPy: each column's levels are sorted; a new level is
    interpolated between the level just below and just above it (its
    searchsorted position); a level exactly at the first or last one is kept;
    `log` interpolates in log(x) (log_interpolate_1d). Unlike MetPy, missing
    levels (NaN in `xp`) are left out of their own column, and the result is in
    the order of `x`."""
    xp = np.asarray(xp, dtype=float)
    values = np.asarray(values, dtype=float)
    if xp.ndim == 1:
        xp = np.broadcast_to(xp[:, None], values.shape)
    x = np.asarray(x, dtype=float)
    per_column = x.ndim == 2
    if log:
        with np.errstate(invalid="ignore", divide="ignore"):
            x, xp = np.log(x), np.log(xp)
    nlev, ncol = values.shape
    ok_level = np.isfinite(xp)
    order = np.argsort(np.where(ok_level, xp, np.inf), axis=0, kind="stable")
    xs = np.take_along_axis(np.where(ok_level, xp, np.nan), order, axis=0)
    vs = np.take_along_axis(values, order, axis=0)
    n_ok = ok_level.sum(axis=0)
    cols = np.arange(ncol)
    out = np.full((x.shape[0], ncol), fill_value, dtype=float)
    with np.errstate(invalid="ignore", divide="ignore"):
        for j in range(x.shape[0]):
            xj = x[j] if per_column else np.full(ncol, x[j])
            minv = (xs < xj[None, :]).sum(axis=0)          # searchsorted (left)
            above = np.clip(minv, 1, np.maximum(n_ok - 1, 1))
            below = above - 1
            xa, xb = xs[above, cols], xs[below, cols]
            va, vb = vs[above, cols], vs[below, cols]
            res = vb + (va - vb) * ((xj - xb) / (xa - xb))
            bad = (minv >= n_ok) | (xj < xb) | (n_ok < 2) | ~np.isfinite(xj)
            out[j] = np.where(bad, fill_value, res)
    return out


# ---------------------------------------------------------------------------
# Below the ground (ECMWF; Trenberth et al. 1993)
# ---------------------------------------------------------------------------
def temp_extrapolate(t_bot, lev, p_sfc, ps, phi_sfc) -> np.ndarray:
    """Temperature below the ground, Trenberth et al. (1993) equation 16:

        T = T* (1 + α ln(p/ps) + ½ (α ln(p/ps))² + ⅙ (α ln(p/ps))³)

    Borrowed from GeoCAT-comp's _temp_extrapolate (interpolation.py#L173),
    with numpy in place of xarray. `t_bot`: temperature at the lowest model
    level (K); `lev`: the pressure levels (Pa); `p_sfc`: pressure at the
    lowest model level; `ps`: surface pressure; `phi_sfc`: surface
    geopotential (J/kg). All broadcast together."""
    g_inv = 1 / G
    alpha = LAPSE * R_D * g_inv
    with np.errstate(invalid="ignore", divide="ignore"):
        tstar = t_bot * (1 + alpha * (ps / p_sfc - 1))
        hgt = phi_sfc * g_inv
        t0 = tstar + LAPSE * hgt
        tplat = np.minimum(298, t0)
        tprime0 = np.where((2000 <= hgt) & (hgt <= 2500),
                           0.002 * ((2500 - hgt) * t0 + ((hgt - 2000) * tplat)), np.nan)
        tprime0 = np.where(2500 < hgt, tplat, tprime0)
        alnp = np.where(hgt < 2000, alpha * np.log(lev / ps),
                        R_D * (tprime0 - tstar) / phi_sfc * np.log(lev / ps))
        alnp = np.where(tprime0 < tstar, 0, alnp)
        return tstar * (1 + alnp + (0.5 * (alnp ** 2)) + (1 / 6 * (alnp ** 3)))


def geo_height_extrapolate(t_bot, lev, p_sfc, ps, phi_sfc) -> np.ndarray:
    """Geopotential height (m) below the ground, Trenberth et al. (1993)
    equation 15:

        Φ = Φs − Rd T* ln(p/ps) [1 + ½ α ln(p/ps) + ⅙ (α ln(p/ps))²]

    Borrowed from GeoCAT-comp's _geo_height_extrapolate (interpolation.py#L230),
    with numpy in place of xarray. Arguments as temp_extrapolate."""
    g_inv = 1 / G
    alpha = LAPSE * R_D * g_inv
    with np.errstate(invalid="ignore", divide="ignore"):
        tstar = t_bot * (1 + alpha * (ps / p_sfc - 1))
        hgt = phi_sfc * g_inv
        t0 = tstar + LAPSE * hgt
        alph = np.where((tstar <= 290.5) & (t0 > 290.5), R_D / phi_sfc * (290.5 - tstar),
                        alpha)
        alph = np.where((tstar > 290.5) & (t0 > 290.5), 0, alph)
        tstar = np.where((tstar > 290.5) & (t0 > 290.5), 0.5 * (290.5 + tstar), tstar)
        tstar = np.where((tstar < 255), 0.5 * (tstar + 255), tstar)
        alnp = alph * np.log(lev / ps)
        return hgt - R_D * tstar * g_inv * np.log(lev / ps) * (1 + 0.5 * alnp
                                                               + 1 / 6 * alnp ** 2)


def extrapolate_below(out: np.ndarray, new_p: np.ndarray, pressure: np.ndarray,
                      values: np.ndarray, ps: np.ndarray, variable: str,
                      t_bot=None, phi_sfc=None) -> np.ndarray:
    """`out` (new levels × columns) filled below the lowest model level.

    Borrowed from GeoCAT-comp's _vertical_remap_extrap (interpolation.py#L285):
    where a new level's pressure is above the pressure at the lowest model
    level (p_sfc), "temperature" and "geopotential" take Trenberth et al.'s
    formulas and "other" the value at the lowest model level. `new_p`: the new
    levels' pressures, (n,) or (n × columns); `pressure`, `values`: the model
    levels (levels × columns); `ps`, `t_bot`, `phi_sfc`: (columns,)."""
    ncol = values.shape[1]
    cols = np.arange(ncol)
    # The lowest model level: the column's highest pressure (GeoCAT-comp takes
    # the level coordinate's largest value; the same for the usual hybrid levels).
    p_ok = np.where(np.isfinite(pressure), pressure, -np.inf)
    sfc = np.argmax(p_ok, axis=0)
    p_sfc = pressure[sfc, cols]
    lev = np.asarray(new_p, dtype=float)
    lev = np.broadcast_to(lev[:, None] if lev.ndim == 1 else lev, out.shape)
    below = lev > p_sfc[None, :]
    if variable == "temperature":
        fill = temp_extrapolate(np.asarray(t_bot)[None, :], lev, p_sfc[None, :],
                                np.asarray(ps)[None, :], np.asarray(phi_sfc)[None, :])
    elif variable == "geopotential":
        fill = geo_height_extrapolate(np.asarray(t_bot)[None, :], lev, p_sfc[None, :],
                                      np.asarray(ps)[None, :], np.asarray(phi_sfc)[None, :])
    else:
        fill = np.broadcast_to(values[sfc, cols][None, :], out.shape)
    return np.where(below, fill, out)


# ---------------------------------------------------------------------------
# The vertical coordinate of a dataset
# ---------------------------------------------------------------------------
@dataclass
class Levels:
    """How to get the pressure of a dataset's levels.

    kind "hybrid": p = a·p0 + b·ps (a CF "ap" coefficient: a = ap, p0 = 1);
    "pressure": `values` (Pa) the same everywhere."""
    kind: str
    a: Optional[np.ndarray] = None
    b: Optional[np.ndarray] = None
    p0: float = 100000.0
    ps_name: str = ""
    ps_log: bool = False                 # ECMWF's lnsp: ps = exp(lnsp)
    values: Optional[np.ndarray] = None  # the level coordinate (pressure: in Pa)
    name: str = ""                       # the level dimension
    attrs: Dict[str, Any] = field(default_factory=dict)
    notes: List[str] = field(default_factory=list)

    def describe(self) -> str:
        if self.kind == "pressure":
            return "pressure levels"
        return "hybrid sigma–pressure levels" if np.any(self.a) else "sigma levels"


HYBRID_STD = ("atmosphere_hybrid_sigma_pressure_coordinate",)
SIGMA_STD = ("atmosphere_sigma_coordinate",)
PS_NAMES = ("PS", "ps", "sp", "SP", "aps", "APS", "psfc", "PSFC", "surface_pressure",
            "lnsp", "LNSP")
A_NAMES = (("hyam", "a"), ("a", "a"), ("ap", "ap"), ("hyai", "a"), ("a_bnds", "a"))
B_NAMES = ("hybm", "b", "hybi")
PRESSURE_UNITS = {"pa": 1.0, "hpa": 100.0, "mb": 100.0, "mbar": 100.0, "millibar": 100.0,
                  "millibars": 100.0, "kpa": 1000.0, "bar": 1e5, "atm": 101325.0}


def _has(ds, name: str) -> bool:
    return bool(name) and name in getattr(ds, "variables", {})


def _attrs(ds, name: str) -> Dict[str, Any]:
    return dict(getattr(ds[name], "attrs", {}) or {}) if _has(ds, name) else {}


def _values(ds, name: str) -> np.ndarray:
    return np.asarray(ds[name].values, dtype=float)


def formula_terms(text: str) -> Dict[str, str]:
    """CF formula_terms ("a: hyam b: hybm p0: P0 ps: PS") as {term: variable}."""
    return {k: v for k, v in re.findall(r"(\w+)\s*:\s*(\S+)", str(text or ""))}


def pressure_scale(units: str) -> Optional[float]:
    """Pa per one of `units` (None when they aren't a pressure)."""
    return PRESSURE_UNITS.get(str(units or "").strip().lower().replace(" ", ""))


def detect_levels(ds, level_dim: str, kind: str = "auto", ps_name: str = "",
                  a_name: str = "", b_name: str = "", p0: Optional[float] = None
                  ) -> Levels:
    """The vertical coordinate of `level_dim` in dataset `ds`: hybrid (or
    sigma) coefficients from its CF formula_terms or the usual names (CAM's
    hyam/hybm/P0/PS, CMIP's a/b/p0/ps or ap/b/ps, ECMWF's lnsp), or pressure
    levels from its units. `kind` "auto", "hybrid", "sigma" or "pressure";
    the names and p0 override what is found."""
    lev_attrs = _attrs(ds, level_dim)
    lev_values = _values(ds, level_dim) if _has(ds, level_dim) else None
    std = str(lev_attrs.get("standard_name", ""))
    terms = formula_terms(lev_attrs.get("formula_terms", ""))
    scale = pressure_scale(lev_attrs.get("units", ""))
    notes: List[str] = []

    if kind == "auto":
        if std in HYBRID_STD or {"b", "ps"} <= set(terms) or _has(ds, b_name or "hybm") \
                or (_has(ds, "b") and not scale):
            kind = "hybrid"
        elif std in SIGMA_STD or "sigma" in terms:
            kind = "sigma"
        elif scale or std == "air_pressure":
            kind = "pressure"
        else:
            raise ValueError(f"can't tell what the levels of {level_dim} are: no hybrid "
                             "coefficients (hyam, hybm), sigma or pressure units; choose "
                             "the kind and the names under Options")

    if kind == "pressure":
        if lev_values is None:
            raise ValueError(f"{level_dim} has no values")
        if not scale:
            # Guess from the values: hPa when the largest is a few hundred.
            scale = 100.0 if np.nanmax(lev_values) <= 1100 else 1.0
            notes.append(f"{level_dim} has no pressure units: taken as "
                         f"{'hPa' if scale == 100 else 'Pa'}")
        return Levels("pressure", values=lev_values * scale, name=level_dim, attrs=lev_attrs,
                      notes=notes)

    def find_ps():
        for name in ([ps_name] if ps_name else []) + [terms.get("ps", "")] + list(PS_NAMES):
            if _has(ds, name):
                return name
        raise ValueError("no surface pressure (PS, ps, sp or lnsp) found: give its name "
                         "under Options")

    if kind == "sigma":
        sig = terms.get("sigma", level_dim)
        if not _has(ds, sig):
            raise ValueError(f"no sigma values ({sig})")
        b = _values(ds, sig)
        ptop = 0.0
        if terms.get("ptop") and _has(ds, terms["ptop"]):
            ptop = float(np.ravel(_values(ds, terms["ptop"]))[0])
            ptop *= pressure_scale(_attrs(ds, terms["ptop"]).get("units", "")) or 1.0
        # p = ptop + sigma (ps − ptop) = ptop (1 − sigma) + sigma ps: a hybrid
        # level with a·p0 = ptop (1 − sigma), b = sigma.
        name = find_ps()
        return Levels("hybrid", a=ptop * (1 - b), b=b, p0=1.0, ps_name=name,
                      ps_log=name.lower() == "lnsp", values=lev_values, name=level_dim,
                      attrs=lev_attrs, notes=notes)

    # Hybrid sigma–pressure.
    a = b = None
    form = "a"
    if a_name:
        a, form = _values(ds, a_name), "ap" if _attrs(ds, a_name).get("units") else "a"
    elif "a" in terms and _has(ds, terms["a"]):
        a, form = _values(ds, terms["a"]), "a"
    elif "ap" in terms and _has(ds, terms["ap"]):
        a, form = _values(ds, terms["ap"]), "ap"
    else:
        for name, f in A_NAMES:
            if _has(ds, name) and np.size(ds[name].values) == (np.size(lev_values)
                                                               if lev_values is not None
                                                               else np.size(ds[name].values)):
                a, form = _values(ds, name), f
                break
    bname = b_name or terms.get("b", "")
    if bname and _has(ds, bname):
        b = _values(ds, bname)
    else:
        for name in B_NAMES:
            if _has(ds, name) and (lev_values is None or
                                   np.size(ds[name].values) == np.size(lev_values)):
                b = _values(ds, name)
                break
    if a is None or b is None:
        raise ValueError("no hybrid coefficients found (hyam and hybm, a and b, or ap and "
                         "b): give their names under Options")
    if a.shape != b.shape:
        raise ValueError(f"dimension mismatch: a: {a.shape} b: {b.shape}")
    # "a" multiplies p0; "ap" is a pressure already. CDO's (and ECMWF's) hyam
    # is in Pa: the values tell.
    if form == "a" and np.nanmax(np.abs(a)) > 10:
        form = "ap"
        notes.append("the A coefficients are pressures (Pa): p = a + b·ps")
    if form == "ap":
        a = a * (pressure_scale(_attrs(ds, a_name or "ap").get("units", "")) or 1.0) \
            if _has(ds, a_name or "ap") else a
        p0v = 1.0
    elif p0 is not None:
        p0v = float(p0)
    else:
        p0name = terms.get("p0") or next((n for n in ("P0", "p0") if _has(ds, n)), "")
        if p0name and _has(ds, p0name):
            p0v = float(np.ravel(_values(ds, p0name))[0])
            p0v *= pressure_scale(_attrs(ds, p0name).get("units", "")) or 1.0
        else:
            p0v = 100000.0
            notes.append("no P0 in the file: 1000 hPa")
    name = find_ps()
    return Levels("hybrid", a=a, b=b, p0=p0v, ps_name=name, ps_log=name.lower() == "lnsp",
                  values=lev_values, name=level_dim, attrs=lev_attrs, notes=notes)


def ps_in_pa(values: np.ndarray, units: str, log: bool = False) -> Tuple[np.ndarray, str]:
    """Surface pressure in Pa (from hPa, or ECMWF's log of it)."""
    v = np.asarray(values, dtype=float)
    if log:
        return np.exp(v), "exp(lnsp)"
    scale = pressure_scale(units)
    if scale is None:
        scale = 100.0 if np.nanmax(v) < 2000 else 1.0
    return v * scale, ""


def guess_variable(name: str, standard_name: str, units: str) -> str:
    """"temperature", "geopotential" or "other", for the extrapolation."""
    n, std, u = name.lower(), standard_name.lower(), units.replace(" ", "").lower()
    if std == "air_temperature" or (n in ("t", "ta", "temp", "air", "tk") and u in ("k", "")):
        return "temperature"
    if std in ("geopotential_height", "geopotential") or n in ("z3", "zg", "z", "hgt", "gh",
                                                               "geopotential", "phi"):
        return "geopotential"
    return "other"


# ---------------------------------------------------------------------------
# The whole thing
# ---------------------------------------------------------------------------
@dataclass
class VerticalOptions:
    source: str = "auto"             # auto | hybrid | sigma | pressure
    target: str = "pressure"         # pressure | file
    levels: str = ""                 # hPa, separated by commas ("" the mandatory 21)
    method: str = "linear"           # linear | log
    extrapolate: bool = False
    variable: str = "auto"           # auto | temperature | geopotential | other
    ps_name: str = ""
    a_name: str = ""
    b_name: str = ""
    p0: float = 0.0                  # Pa; 0: from the file
    t_bot_name: str = ""             # temperature (for extrapolating geopotential)
    phis_name: str = ""              # surface geopotential (or orography)

    @classmethod
    def from_dict(cls, values) -> "VerticalOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.source = o.source if o.source in ("auto", "hybrid", "sigma", "pressure") else "auto"
        o.target = o.target if o.target in ("pressure", "file") else "pressure"
        o.method = o.method if o.method in METHODS else "linear"
        o.variable = o.variable if o.variable in VARIABLES else "auto"
        o.p0 = float(o.p0 or 0.0)
        for k in ("levels", "ps_name", "a_name", "b_name", "t_bot_name", "phis_name"):
            setattr(o, k, str(getattr(o, k) or "").strip())
        return o

    def new_levels_pa(self) -> np.ndarray:
        """The pressure levels asked for (Pa), in the order given."""
        if not self.levels:
            return MANDATORY_LEVELS_PA.copy()
        try:
            v = np.array([float(t) for t in re.split(r"[,\s;]+", self.levels) if t],
                         dtype=float)
        except ValueError:
            raise ValueError(f"the levels should be numbers in hPa: {self.levels!r}")
        if not v.size or np.any(v <= 0):
            raise ValueError("the levels should be pressures above 0 hPa")
        return v * 100.0


def interpolate(values: np.ndarray, pressure: np.ndarray, new_p: np.ndarray,
                method: str = "linear", extrapolate: bool = False, variable: str = "other",
                ps: Optional[np.ndarray] = None, t_bot: Optional[np.ndarray] = None,
                phi_sfc: Optional[np.ndarray] = None, progress=QUIET) -> np.ndarray:
    """`values` (steps × levels × columns) at `pressure` (the same shape, or
    levels) onto `new_p`: (n,) pressures, or steps × n × columns.

    What GeoCAT-comp's interp_hybrid_to_pressure does
    (https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/interpolation.py#L520)
    once it has the pressure at the hybrid levels: interpolate each column in
    pressure (linear) or log pressure (log), then, with `extrapolate`, fill
    below the lowest model level (extrapolate_below). Steps × columns go one
    step at a time here."""
    nt, nlev, ncol = values.shape
    pressure = np.asarray(pressure, dtype=float)
    new_p = np.asarray(new_p, dtype=float)
    per_step = new_p.ndim == 3
    n = new_p.shape[1] if per_step else new_p.size
    out = np.empty((nt, n, ncol))
    for k in range(nt):
        p = pressure[k] if pressure.ndim == 3 else pressure
        x = new_p[k] if per_step else new_p
        out[k] = interp_columns(x, p, values[k], log=(method == "log"))
        if extrapolate:
            pk = np.broadcast_to(p if p.ndim == 2 else p[:, None], (nlev, ncol))
            out[k] = extrapolate_below(
                out[k], x, pk, values[k], ps[k] if ps is not None else pk.max(axis=0),
                variable, None if t_bot is None else t_bot[k],
                None if phi_sfc is None else phi_sfc[k])
        if k % 5 == 0:
            progress.set(k / nt, f"Interpolating: step {k + 1} of {nt}")
    return out


def interp_hybrid_to_pressure(values: np.ndarray, ps: np.ndarray, hyam, hybm,
                              p0: float = 100000.0,
                              new_levels: np.ndarray = MANDATORY_LEVELS_PA,
                              method: str = "linear", extrapolate: bool = False,
                              variable: Optional[str] = None, t_bot=None, phi_sfc=None
                              ) -> np.ndarray:
    """Hybrid sigma–pressure levels to pressure levels (Pa), for numpy arrays:
    `values` (steps × levels × columns), `ps` (steps × columns).

    Borrowed from GeoCAT-comp's interp_hybrid_to_pressure
    (https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/interpolation.py#L520),
    with the same arguments, checks and defaults (NCL's vinth2p and
    vinth2p_ecmwf)."""
    if extrapolate and variable is None:
        raise ValueError("If `extrapolate` is True, `variable` must be provided.")
    if variable in ("geopotential", "temperature") and (t_bot is None or phi_sfc is None):
        raise ValueError("If `variable` is 'geopotential' or 'temperature', both `t_bot` "
                         "and `phi_sfc` must be provided")
    if variable not in ("geopotential", "temperature", "other", None):
        raise ValueError(f"The value of `variable` is {variable}, but the accepted values "
                         "are 'temperature', 'geopotential', 'other', or None.")
    if method not in METHODS:
        raise ValueError(f'Unknown interpolation method: {method}. '
                         f'Supported methods are: "log" and "linear".')
    ps = np.asarray(ps, dtype=float)
    pressure = np.moveaxis(pressure_at_hybrid_levels(ps, hyam, hybm, p0), 0, 1)
    return interpolate(np.asarray(values, dtype=float), pressure, new_levels, method,
                       extrapolate, variable or "other", ps,
                       None if t_bot is None else np.asarray(t_bot, dtype=float),
                       None if phi_sfc is None else np.asarray(phi_sfc, dtype=float))


def interp_sigma_to_hybrid(values: np.ndarray, sig_coords, ps: np.ndarray, hyam, hybm,
                           p0: float = 100000.0, method: str = "linear") -> np.ndarray:
    """Sigma levels to hybrid levels: `values` (steps × sigma levels ×
    columns), `ps` (steps × columns).

    Borrowed from GeoCAT-comp's interp_sigma_to_hybrid
    (https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/interpolation.py#L766;
    NCL's sigma2hybrid): each column interpolated from `sig_coords` to the
    hybrid levels' sigma, hyam·p0/ps + hybm."""
    if method not in METHODS:
        raise ValueError(f'Unknown interpolation method: {method}. '
                         f'Supported methods are: "log" and "linear".')
    ps = np.asarray(ps, dtype=float)
    sigma = np.moveaxis(sigma_from_hybrid(ps, hyam, hybm, p0), 0, 1)   # steps × lev × col
    sig = np.asarray(sig_coords, dtype=float)
    return np.stack([interp_columns(sigma[k], sig, values[k], log=(method == "log"))
                     for k in range(values.shape[0])])


def level_pressure(levels: Levels, ps: Optional[np.ndarray]) -> np.ndarray:
    """The pressure of `levels`: steps × levels × columns for hybrid levels
    (with `ps`, steps × columns), else the levels (Pa)."""
    if levels.kind == "pressure":
        return np.asarray(levels.values, dtype=float)
    if ps is None:
        raise ValueError("hybrid levels need the surface pressure")
    return np.moveaxis(pressure_at_hybrid_levels(ps, levels.a, levels.b, levels.p0), 0, 1)


def run(da, time_dim: Optional[str], level_dim: str, levels: Levels, opts: VerticalOptions,
        ps: Optional[np.ndarray] = None, target: Optional[Levels] = None,
        t_bot: Optional[np.ndarray] = None, phi_sfc: Optional[np.ndarray] = None,
        var_name: str = "", lat_name: str = "", lon_name: str = "", units: str = "",
        label: str = "", standard_name: str = "", source: str = "", target_name: str = "",
        xr=None, progress=QUIET):
    """DataArray `da` (time, `level_dim`, space) on other levels: (Dataset,
    FieldsResult). `ps`, `t_bot`, `phi_sfc`: steps × columns (Pa, K, J/kg)."""
    from esdtools.tools.analysis.compute.progress import read_values
    if xr is None:
        import xarray as xr
    if level_dim not in da.dims:
        raise ValueError("vertical interpolation needs a field with levels")
    has_time = bool(time_dim) and time_dim in da.dims
    space = [d for d in da.dims if d not in (time_dim, level_dim)]
    sizes = [int(da.sizes[d]) for d in space]
    if has_time:
        values = read_values(da, time_dim, [level_dim] + space, progress.part(0.0, 0.3),
                             "the data")
    else:
        values = np.asarray(da.transpose(level_dim, *space).values, dtype=float)[None]
    nt, nlev = values.shape[:2]
    ncol = int(np.prod(sizes)) if sizes else 1
    values = values.reshape(nt, nlev, ncol)
    if levels.a is not None and np.size(levels.a) != nlev:
        raise ValueError(f"{np.size(levels.a)} hybrid coefficients for {nlev} levels")
    notes = list(levels.notes)
    if ps is not None:
        ps = np.asarray(ps, dtype=float).reshape(nt, ncol)
    pressure = level_pressure(levels, ps)

    variable = opts.variable
    if variable == "auto":
        variable = guess_variable(var_name, standard_name, units)
    if opts.extrapolate:
        if ps is None:
            ps_use = None
            if levels.kind == "pressure":
                notes.append("no surface pressure: below the lowest level filled from it")
            variable_x = "other"
        else:
            ps_use = ps
            variable_x = variable
        if variable_x in ("temperature", "geopotential"):
            if phi_sfc is None:
                raise ValueError(f"extrapolating {variable} needs the surface geopotential "
                                 "(PHIS, or the orography): give its name under Options, "
                                 "or choose Other below ground")
            if variable_x == "temperature":
                # GeoCAT-comp's tests pass the lowest model level's temperature.
                p3 = pressure if pressure.ndim == 3 else np.broadcast_to(
                    pressure[None, :, None], values.shape)
                sfc = np.argmax(np.where(np.isfinite(p3), p3, -np.inf), axis=1)
                t_bot = np.take_along_axis(values, sfc[:, None, :], axis=1)[:, 0]
            elif t_bot is None:
                raise ValueError("extrapolating geopotential needs the temperature at the "
                                 "lowest model level: give the temperature's name under "
                                 "Options")
            phi_sfc = np.broadcast_to(np.asarray(phi_sfc, dtype=float).reshape(-1, ncol),
                                      (nt, ncol))
            t_bot = np.asarray(t_bot, dtype=float).reshape(nt, ncol)
    else:
        ps_use, variable_x = ps, "other"

    if target is None or target.kind == "pressure":
        new_p = opts.new_levels_pa() if target is None else np.asarray(target.values, float)
        out_dim, out_values = "plev", new_p
        out_attrs = {"units": "Pa", "standard_name": "air_pressure", "long_name": "pressure",
                     "positive": "down", "axis": "Z"}
        target_text = (f"{new_p.size} pressure levels" if target is None
                       else target_name or "the other dataset's pressure levels")
    else:
        if ps is None:
            raise ValueError("onto hybrid levels needs this field's surface pressure")
        new_p = level_pressure(target, ps)
        out_dim = target.name or "lev"
        out_values = target.values if target.values is not None else np.arange(new_p.shape[1])
        out_attrs = {k: v for k, v in target.attrs.items() if k != "formula_terms"}
        out_attrs["formula_terms"] = "a: hyam b: hybm p0: P0 ps: PS"
        out_attrs.setdefault("standard_name", HYBRID_STD[0])
        target_text = target_name or "the other dataset's levels"
    progress.set(0.3, "Interpolating")
    out = interpolate(values, pressure, new_p, opts.method,
                      opts.extrapolate,
                      variable_x, ps_use, t_bot, phi_sfc, progress.part(0.3, 0.9))
    if variable_x == "geopotential" and opts.extrapolate and \
            units.replace(" ", "").lower() in ("m2s-2", "m2/s2", "m**2s**-2", "jkg-1", "j/kg"):
        # Trenberth's equation 15 gives a height (m): the data is a geopotential.
        p_new = np.broadcast_to(new_p[None, :, None] if new_p.ndim == 1 else new_p, out.shape)
        p3 = pressure if pressure.ndim == 3 else np.broadcast_to(pressure[None, :, None],
                                                                  values.shape)
        below = p_new > np.nanmax(p3, axis=1)[:, None, :]
        out = np.where(below, out * G, out)
    if not opts.extrapolate:
        notes.append("missing below the ground and above the top")

    # The Dataset.
    shape_out = (nt, out.shape[1]) + tuple(sizes)
    data = out.reshape(shape_out)
    coords: Dict[str, Any] = {}
    for cname in getattr(da, "coords", {}):
        c = da[cname]
        cd = tuple(c.dims)
        if cname in (level_dim,) or level_dim in cd:
            continue
        if (has_time and cd == (time_dim,)) or (cd and set(cd) <= set(space)):
            coords[str(cname)] = (cd, np.asarray(c.values), dict(c.attrs))
    coords[out_dim] = (out_dim, np.asarray(out_values), out_attrs)
    name = var_name or "field"
    attrs = dict(getattr(da, "attrs", {}) or {})
    method = "linear in log pressure" if opts.method == "log" else "linear in pressure"
    attrs["long_name"] = f"{label or name} on {target_text}"
    dims = ((time_dim,) if has_time else ()) + (out_dim,) + tuple(space)
    data_vars: Dict[str, Any] = {name: (dims, data if has_time else data[0], attrs)}
    if target is not None and target.kind == "hybrid":
        data_vars["hyam"] = (out_dim, np.asarray(target.a), {"long_name": "hybrid A "
                                                             "coefficient"})
        data_vars["hybm"] = (out_dim, np.asarray(target.b), {"long_name": "hybrid B "
                                                             "coefficient"})
        data_vars["P0"] = ((), np.float64(target.p0), {"units": "Pa"})
        data_vars["PS"] = (((time_dim,) if has_time else ()) + tuple(space),
                           ps.reshape((nt,) + tuple(sizes)) if has_time
                           else ps.reshape(tuple(sizes)), {"units": "Pa",
                                                           "long_name": "surface pressure"})
    below = (f"; below the ground: {variable_x} (ECMWF, Trenberth et al. 1993)"
             if opts.extrapolate and variable_x != "other" else
             "; below the ground: the lowest level's value" if opts.extrapolate else "")
    summary = (f"{levels.describe().capitalize()} to {target_text}, {method}{below}")
    if notes:
        summary += "; " + "; ".join(notes)
    ds = xr.Dataset(data_vars, coords=coords, attrs={
        "title": f"{label or name} on {target_text}", "source": source,
        "history": "Climate Analysis (Plot Studio): vertical interpolation, method "
                   "borrowed from GeoCAT-comp (NSF NCAR) interp_hybrid_to_pressure",
        "references": "https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/"
                      "interpolation.py; Trenberth, Berry & Buja (1993), "
                      "doi:10.5065/D6HX19NH",
        "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
        "summary": summary})
    plots = profile_plots(values, pressure, out, new_p, ps, sizes, space, da, lat_name,
                          lon_name, has_time, time_dim, units, method, target_text)
    progress.set(1.0, "Vertical interpolation done")
    return ds, F.FieldsResult(plots, None, None, summary)


def _mean_over(v: np.ndarray, w: np.ndarray, axis: int) -> np.ndarray:
    ok = np.isfinite(v)
    ww = np.broadcast_to(w, v.shape)
    with np.errstate(invalid="ignore", divide="ignore"):
        return np.where(ok, v * ww, 0).sum(axis) / np.where(ok, ww, 0).sum(axis)


def profile_plots(values, pressure, out, new_p, ps, sizes, space, da, lat_name, lon_name,
                  has_time, time_dim, units, method, target_text) -> List[F.Plot]:
    """The quick look: the area-mean profile of the first step before and
    after, and, on a latitude–longitude grid, the zonal mean after."""
    nlev, ncol = values.shape[1], values.shape[2]
    lat = None
    if lat_name and lat_name in getattr(da, "coords", {}):
        c = da[lat_name]
        if set(c.dims) <= set(space):
            from esdtools.tools.analysis.compute.eof import on_space
            lat = on_space(np.asarray(c.values, float), tuple(c.dims), space,
                           tuple(sizes)).reshape(-1)
    w = np.cos(np.radians(lat)) if lat is not None else np.ones(ncol)
    p0 = pressure[0] if pressure.ndim == 3 else np.broadcast_to(pressure[:, None],
                                                                (nlev, ncol))
    before_v = _mean_over(values[0], w[None, :], 1)
    before_p = _mean_over(p0, w[None, :], 1)
    n = out.shape[1]
    after_p = (_mean_over(new_p[0], w[None, :], 1) if new_p.ndim == 3 else new_p)
    after_v = _mean_over(out[0], w[None, :], 1)
    plots = [F.Plot(f"Area mean, the first step: before (dashed) and after\n{method}",
                    "profile", after_v, label=units, y=after_p / 100.0,
                    lines=[(before_v, "before")], y_title="Pressure (hPa)",
                    extra_y=[before_p / 100.0])]
    lat_dim = next((d for d in space if lat is not None and da[lat_name].dims == (d,)), None)
    if lat_dim is not None and len(space) == 2 and new_p.ndim == 1:
        ia = space.index(lat_dim)
        grid = out[0].reshape((n,) + tuple(sizes))
        with F._quiet_nan():
            zon = np.nanmean(grid, axis=2 if ia == 0 else 1)
        lat1 = np.asarray(da[lat_name].values, float)
        plots.append(F.Plot(f"Zonal mean after, the first step ({target_text})", "section",
                            zon, label=units, x=lat1, y=new_p / 100.0,
                            x_title="Latitude", y_title="Pressure (hPa)"))
        lon_dim = next((d for d in space if d != lat_dim), None)
        if lon_name and lon_name in getattr(da, "coords", {}) and \
                tuple(da[lon_name].dims) == (lon_dim,):
            k = int(np.argmin(np.abs(new_p - 50000.0)))
            lon1 = np.asarray(da[lon_name].values, float)
            lon2, lat2 = (np.meshgrid(lon1, lat1) if ia == 0 else
                          [a.T for a in np.meshgrid(lon1, lat1)])
            plots.append(F.Plot(f"{new_p[k] / 100:g} hPa after, the first step", "map",
                                grid[k], label=units, lon=lon2, lat=lat2))
    return plots
