"""
eof.py

EOF analysis (empirical orthogonal functions): the leading patterns of a
field's variability, their principal components and the share of the
variance each explains.

    1. the steps of the chosen season (all months, DJF, ...);
    2. anomalies: from the monthly climatology (the seasonal cycle removed),
       from the time mean, or none (the data is anomalies already);
    3. optionally a linear trend removed at every point;
    4. points missing at any step left out (land in an SST field, say);
    5. the correlation matrix standardizes each point first; the covariance
       matrix doesn't;
    6. each point weighted by √cos(latitude), so a point's weight in the
       covariance goes with the area it stands for;
    7. the singular value decomposition of the (time × space) matrix:
       X = U S Vᵀ. Eigenvalues λ = s² / (n − 1); principal components are the
       columns of U, scaled to unit variance; the patterns are
         regression:  the anomalies regressed on the standardized PC, in the
                      data's units (the anomaly that goes with a PC of +1 σ);
         correlation: the correlation of each point with the PC;
         raw:         the unit-length eigenvectors (in the weighted space);
    8. optionally Varimax (Kaiser-normalized) rotation of the leading modes;
    9. North et al. (1982): the sampling error of each eigenvalue,
       δλ ≈ λ √(2 / n), and whether a mode is separated from its neighbours;
   10. optionally the whole field (beyond the EOF domain: the dataset's whole
       grid) regressed on the PCs, treated as the domain was (the same steps,
       anomalies and trend): the global pattern that goes with each mode
       (regress_field). The results are then on the whole grid, the EOFs
       themselves missing outside their domain.

Each mode's sign is chosen so its pattern's (area-weighted) mean is positive
(an EOF's sign is arbitrary: the PC flips with it).

`solve` is the calculation on numpy arrays; `run` takes an xarray DataArray
and gives back an xarray Dataset (eof, pc, variance_fraction, eigenvalue,
eigenvalue_error) ready to save, or to open in Plot Studio.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.tools.analysis.compute.progress import QUIET, read_values

SEASON_MONTHS = {"all": tuple(range(1, 13)), "DJF": (12, 1, 2), "MAM": (3, 4, 5),
                 "JJA": (6, 7, 8), "SON": (9, 10, 11)}
#: At least this many steps (after the season is picked) to work anything out.
MIN_STEPS = 3


@dataclass
class EOFOptions:
    modes: int = 3
    matrix: str = "cov"                  # cov | corr
    weight: bool = True                  # √cos(latitude)
    detrend: bool = False
    season: str = "all"
    scaling: str = "regression"          # regression | correlation | raw
    rotate: bool = False
    rotate_n: int = 4
    north: bool = True
    anomalies: str = "monthly"           # monthly | mean | none
    #: Also regress the whole field (beyond the domain) on the PCs.
    global_regression: bool = False

    @classmethod
    def from_dict(cls, values: Dict[str, Any]) -> "EOFOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        opts = cls(**known)
        opts.modes = max(1, int(opts.modes))
        opts.rotate_n = max(2, int(opts.rotate_n))
        return opts


@dataclass
class EOFResult:
    """The calculation's results, as plain arrays (see solve)."""
    patterns: np.ndarray                 # (modes, *space), NaN where left out
    pcs: np.ndarray                      # (modes, steps used): unit variance
    eigenvalues: np.ndarray              # (modes,)
    fraction: np.ndarray                 # (modes,): of the total variance, 0-1
    errors: np.ndarray                   # (modes,): North et al. δλ
    separated: np.ndarray                # (modes,) bool: apart from its neighbours
    steps: np.ndarray                    # (steps used,): indices into the input's steps
    points_used: int = 0
    points_total: int = 0
    rotated: int = 0                     # how many leading modes were rotated
    notes: List[str] = field(default_factory=list)
    #: Whether to say which modes aren't separated (North et al.; the option).
    north: bool = True
    #: For pictures (set by run): longitude and latitude on the spatial
    #: shape, and the dates of the steps used.
    lon: Optional[np.ndarray] = None
    lat: Optional[np.ndarray] = None
    time_labels: List[str] = field(default_factory=list)
    #: The whole field regressed on the PCs (regress_field), on the whole
    #: grid, with its longitude and latitude; None unless asked for.
    global_patterns: Optional[np.ndarray] = None
    global_lon: Optional[np.ndarray] = None
    global_lat: Optional[np.ndarray] = None

    @property
    def n_modes(self) -> int:
        return int(self.eigenvalues.size)

    def summary(self) -> str:
        parts = [f"EOF{i + 1} {100 * f:.1f}%" for i, f in enumerate(self.fraction[:6])]
        text = ", ".join(parts)
        if self.n_modes > 6:
            text += ", …"
        close = [i + 1 for i, ok in enumerate(self.separated) if not ok]
        if close and self.north:
            text += (". Not separated from a neighbour (North et al.): EOF"
                     + ", ".join(str(i) for i in close))
        return text


# ---------------------------------------------------------------------------
# Pieces
# ---------------------------------------------------------------------------
def remove_climatology(y: np.ndarray, months: Optional[np.ndarray], how: str) -> np.ndarray:
    """Anomalies of `y` (steps × points): from each calendar month's mean
    ("monthly"; the time mean when the months aren't known), from the time
    mean ("mean"), or `y` as it is ("none")."""
    if how == "none":
        return y
    out = np.array(y, dtype=float, copy=True)
    with np.errstate(invalid="ignore"), _quiet():
        if how == "monthly" and months is not None:
            for m in np.unique(months):
                rows = months == m
                out[rows] -= np.nanmean(out[rows], axis=0)
        else:
            out -= np.nanmean(out, axis=0)
    return out


def detrend(y: np.ndarray, t: np.ndarray) -> np.ndarray:
    """`y` (steps × points, no missing values) without its linear trend in `t`."""
    t = np.asarray(t, dtype=float)
    t = t - t.mean()
    design = np.column_stack([np.ones_like(t), t])
    coef, *_ = np.linalg.lstsq(design, y, rcond=None)
    return y - design @ coef


def varimax(loadings: np.ndarray, normalize: bool = True, iterations: int = 500,
            tol: float = 1e-8) -> Tuple[np.ndarray, np.ndarray]:
    """Varimax rotation of `loadings` (points × modes): (rotated, R), with
    rotated = loadings @ R. Kaiser normalization by default."""
    L = np.asarray(loadings, dtype=float)
    p, k = L.shape
    if k < 2:
        return L.copy(), np.eye(k)
    h = np.sqrt((L ** 2).sum(axis=1)) if normalize else np.ones(p)
    h = np.where(h > 0, h, 1.0)
    A = L / h[:, None]
    R = np.eye(k)
    d = 0.0
    for _ in range(iterations):
        B = A @ R
        u, s, vt = np.linalg.svd(A.T @ (B ** 3 - B @ np.diag((B ** 2).sum(axis=0)) / p))
        R = u @ vt
        d_old, d = d, s.sum()
        if d_old and d / d_old < 1 + tol:
            break
    return (A @ R) * h[:, None], R


class _quiet:
    """Mean of empty slices and the like: NaN, quietly."""

    def __enter__(self):
        import warnings
        self._w = warnings.catch_warnings()
        self._w.__enter__()
        warnings.simplefilter("ignore", RuntimeWarning)

    def __exit__(self, *exc):
        return self._w.__exit__(*exc)


# ---------------------------------------------------------------------------
# The calculation
# ---------------------------------------------------------------------------
def solve(values: np.ndarray, opts: EOFOptions, months: Optional[Sequence[int]] = None,
          times: Optional[Sequence[float]] = None, lat: Optional[np.ndarray] = None,
          progress=QUIET) -> EOFResult:
    """EOFs of `values` (steps × any spatial shape). `months` (1-12) of each
    step, for the season and the monthly climatology; `times` of each step
    (any unit), for the trend; `lat`: the latitude of each point (the spatial
    shape, or broadcastable to it), for the weights."""
    values = np.asarray(values, dtype=float)
    if values.ndim < 2:
        raise ValueError("an EOF needs a field: time and at least one other dimension")
    nt_all = values.shape[0]
    space = values.shape[1:]
    y = values.reshape(nt_all, -1)
    notes: List[str] = []
    m = None if months is None else np.asarray(months, dtype=int)
    if m is not None and m.shape != (nt_all,):
        raise ValueError("one month per step")

    # 1. The season's steps.
    steps = np.arange(nt_all)
    if opts.season != "all":
        if m is None:
            raise ValueError("the season needs dates (the months of the steps)")
        steps = steps[np.isin(m, SEASON_MONTHS[opts.season])]
    # Steps with no data at all (a missing month) are left out.
    with _quiet():
        steps = steps[np.isfinite(y[steps]).any(axis=1)]
    if steps.size < MIN_STEPS:
        raise ValueError(f"only {steps.size} steps to work with (at least {MIN_STEPS})")
    y = y[steps]
    ms = m[steps] if m is not None else None

    # 2. Anomalies.
    progress.set(0.05, "Taking the anomalies")
    if opts.anomalies == "monthly" and ms is None:
        notes.append("the months aren't known: anomalies from the time mean")
    a = remove_climatology(y, ms, opts.anomalies)

    # 4. Points with a value at every step.
    good = np.isfinite(a).all(axis=0)
    a = a[:, good]

    # 3. The trend.
    if opts.detrend and a.size:
        progress.set(0.15, "Removing the trend at each point")
        t = np.asarray(times, dtype=float)[steps] if times is not None else steps.astype(float)
        if not np.all(np.isfinite(t)):
            t = steps.astype(float)
        a = detrend(a, t)

    # 5. Correlation: each point standardized (constant points left out).
    nt = a.shape[0]
    std = a.std(axis=0, ddof=1) if nt > 1 else np.zeros(a.shape[1])
    if opts.matrix == "corr" or opts.scaling == "correlation":
        keep = std > 0
        if not keep.all():
            idx = np.flatnonzero(good)
            good[idx[~keep]] = False
            a, std = a[:, keep], std[keep]
    if a.shape[1] < 1:
        raise ValueError("no point has a value at every step")
    z = a / std if opts.matrix == "corr" else a

    # 6. Weights.
    w = np.ones(a.shape[1])
    if opts.weight:
        if lat is None:
            notes.append("no latitudes: not weighted")
        else:
            latp = np.broadcast_to(np.asarray(lat, dtype=float), space).reshape(-1)[good]
            w = np.sqrt(np.clip(np.cos(np.deg2rad(latp)), 0.0, None))
    x = z * w

    # 7. The decomposition (one step: the bar waits here on a big field).
    progress.set(0.25, f"Decomposing: the SVD of {x.shape[0]} steps × {x.shape[1]} points "
                       "(the longest step)")
    u, s, vt = np.linalg.svd(x, full_matrices=False)
    progress.set(0.8, "Principal components and variances")
    lam_all = s ** 2 / (nt - 1)
    total = lam_all.sum()
    if not total > 0:
        raise ValueError("the anomalies are all zero: nothing varies")
    k = min(int(opts.modes), s.size)
    pcs = u[:, :k] * np.sqrt(nt - 1)                 # unit variance (ddof 1)
    lam = lam_all[:k].copy()
    loadings = vt[:k].T * (s[:k] / np.sqrt(nt - 1))
    raw = vt[:k].T.copy()
    rotated = 0

    # 8. Varimax.
    if opts.rotate and k >= 2:
        progress.set(0.85, "Varimax rotation")
        r = min(int(opts.rotate_n), k)
        lr, rot = varimax(loadings[:, :r])
        pcs[:, :r] = pcs[:, :r] @ rot
        lam[:r] = (lr ** 2).sum(axis=0)
        norms = np.sqrt((lr ** 2).sum(axis=0))
        raw[:, :r] = lr / np.where(norms > 0, norms, 1.0)
        order = np.argsort(-lam[:r])
        pcs[:, :r], lam[:r], raw[:, :r] = pcs[:, order], lam[order], raw[:, order]
        rotated = r
        notes.append(f"the first {r} modes Varimax-rotated (Kaiser-normalized)")

    # The patterns.
    progress.set(0.9, "The patterns")
    if opts.scaling == "regression":
        pat = a.T @ pcs / (nt - 1)
    elif opts.scaling == "correlation":
        ac = a - a.mean(axis=0)
        pat = (ac.T @ pcs / (nt - 1)) / std[:, None]
    else:
        pat = raw

    # Signs: each pattern's (area-weighted) mean positive.
    wa = w ** 2
    for i in range(k):
        if np.sum(pat[:, i] * wa) < 0:
            pat[:, i] *= -1
            pcs[:, i] *= -1

    # 9. North et al. (1982).
    err = lam * np.sqrt(2.0 / nt)
    sep = np.ones(k, dtype=bool)
    full = np.concatenate([lam, lam_all[k:k + 1]])
    for i in range(k):
        if i > 0 and abs(full[i - 1] - full[i]) < err[i]:
            sep[i] = False
        if i + 1 < full.size and abs(full[i] - full[i + 1]) < err[i]:
            sep[i] = False

    progress.set(1.0, "EOFs done")
    patterns = np.full((k, int(np.prod(space))), np.nan)
    patterns[:, good] = pat.T
    return EOFResult(patterns=patterns.reshape((k,) + space), pcs=pcs.T, eigenvalues=lam,
                     fraction=lam / total, errors=err, separated=sep, steps=steps,
                     points_used=int(good.sum()), points_total=int(np.prod(space)),
                     rotated=rotated, notes=notes, north=bool(opts.north))


def regress_field(values: np.ndarray, res: EOFResult, opts: EOFOptions,
                  months: Optional[Sequence[int]] = None,
                  times: Optional[Sequence[float]] = None, progress=QUIET) -> np.ndarray:
    """Another field on the same steps as the EOFs (the whole field, say)
    regressed on their PCs, after the same anomalies and trend removal:
    (modes, *its spatial shape), in its units per standard deviation of the PC
    (correlations with "correlation" patterns). Points missing at any of the
    steps are left out."""
    values = np.asarray(values, dtype=float)
    shape = values.shape[1:]
    y = values.reshape(values.shape[0], -1)[res.steps]
    m = np.asarray(months, dtype=int)[res.steps] if months is not None else None
    progress.set(0.1, "The whole field: anomalies")
    a = remove_climatology(y, m, opts.anomalies)
    good = np.isfinite(a).all(axis=0)
    a = a[:, good]
    nt = a.shape[0]
    if opts.detrend and a.size:
        t = np.asarray(times, dtype=float)[res.steps] if times is not None \
            else res.steps.astype(float)
        if not np.all(np.isfinite(t)):
            t = res.steps.astype(float)
        a = detrend(a, t)
    progress.set(0.6, "The whole field regressed on the PCs")
    pcs = res.pcs.T                                   # (steps, modes), unit variance
    if opts.scaling == "correlation":
        ac = a - a.mean(axis=0)
        sd = ac.std(axis=0, ddof=1)
        pat = (ac.T @ pcs / (nt - 1)) / np.where(sd > 0, sd, np.nan)[:, None]
    else:
        pat = a.T @ pcs / (nt - 1)
    out = np.full((res.n_modes, int(np.prod(shape))), np.nan)
    out[:, good] = pat.T
    return out.reshape((res.n_modes,) + shape)


def embed(patterns: np.ndarray, small: Dict[str, np.ndarray], big: Dict[str, np.ndarray],
          dims: Sequence[str], big_shape: Sequence[int]) -> Optional[np.ndarray]:
    """Patterns on a part of a grid (the EOF domain) put on the whole grid,
    missing elsewhere, by matching each dimension's coordinate values; None
    when they can't be matched. `small`/`big`: {dim: 1-D coordinate}."""
    if tuple(patterns.shape[1:]) == tuple(big_shape):
        return patterns                                # the same grid (a masked domain)
    index = []
    for dim in dims:
        sv, bv = small.get(dim), big.get(dim)
        if sv is None or bv is None:
            return None
        sv, bv = np.asarray(sv, dtype=float), np.asarray(bv, dtype=float)
        j = np.abs(bv[None, :] - sv[:, None]).argmin(axis=1)
        tol = 1e-6 * max(1.0, float(np.nanmax(np.abs(bv))) if bv.size else 1.0)
        if np.any(np.abs(bv[j] - sv) > tol):
            return None
        index.append(j)
    out = np.full((patterns.shape[0],) + tuple(big_shape), np.nan)
    out[(slice(None),) + np.ix_(*index)] = patterns
    return out


def _coords_1d(da, dims: Sequence[str]) -> Dict[str, np.ndarray]:
    out = {}
    coords = getattr(da, "coords", {})
    for d in dims:
        if d in coords and tuple(da[d].dims) == (d,):
            try:
                out[d] = np.asarray(da[d].values, dtype=float)
            except (TypeError, ValueError):
                pass
    return out


# ---------------------------------------------------------------------------
# xarray in, xarray out
# ---------------------------------------------------------------------------
def on_space(values, dims: Sequence[str], space_dims: Sequence[str],
             shape: Sequence[int]) -> np.ndarray:
    """A coordinate on some of the spatial dimensions (latitude on (lat,) or
    (y, x)) spread over all of them."""
    v = np.asarray(values, dtype=float)
    dims = list(dims)
    order = [d for d in space_dims if d in dims]
    v = np.transpose(v, [dims.index(d) for d in order])
    expand = [slice(None) if d in dims else None for d in space_dims]
    return np.broadcast_to(v[tuple(expand)], tuple(shape))


def run(da, time_dim: str, opts: EOFOptions, lat_name: str = "", units: str = "",
        name: str = "", source: str = "", xr=None, lon_name: str = "", whole=None,
        progress=QUIET) -> Tuple[Any, EOFResult]:
    """EOFs of DataArray `da` along `time_dim`: (Dataset, EOFResult). With
    `whole` (the same variable over the dataset's whole grid, the same steps)
    and opts.global_regression, the whole field regressed on the PCs too."""
    from esdtools.core import data_model as dm
    from esdtools.core import slicing
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("an EOF needs a time axis")
    space_dims = [d for d in da.dims if d != time_dim]
    both = whole is not None and opts.global_regression
    # Where the bar is at each stage (reading is most of the time for big files).
    stages = ((0.0, 0.3), (0.3, 0.6), (0.6, 0.88), (0.88, 0.97)) if both else \
        ((0.0, 0.5), (0.5, 0.97), None, None)
    values = read_values(da, time_dim, space_dims, progress.part(*stages[0]),
                         "the domain" if both else "the data")
    tvals = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    months = slicing._months(tvals) if tvals is not None else None
    times = None
    if tvals is not None:
        nums = dm.time_numbers(tvals)
        if nums and all(v is not None for v in nums):
            times = np.asarray(nums, dtype=float)
    lat = None
    if lat_name and lat_name in getattr(da, "coords", {}):
        c = da[lat_name]
        if set(c.dims) <= set(space_dims):
            lat = on_space(c.values, c.dims, space_dims, values.shape[1:])
    res = solve(values, opts, months, times, lat, progress.part(*stages[1]))
    res.lat = lat
    if lon_name and lon_name in getattr(da, "coords", {}):
        c = da[lon_name]
        if set(c.dims) <= set(space_dims):
            res.lon = on_space(c.values, c.dims, space_dims, values.shape[1:])
    if tvals is not None:
        res.time_labels = [t.text for t in dm.format_time_values(tvals[res.steps])]
    if both:
        wdims = [d for d in whole.dims if d != time_dim]
        wvals = read_values(whole, time_dim, wdims, progress.part(*stages[2]),
                            "the whole field")
        if wvals.shape[0] != values.shape[0]:
            raise ValueError("the whole field doesn't have the same steps")
        res.global_patterns = regress_field(wvals, res, opts, months, times,
                                            progress.part(*stages[3]))
        for attr, cname in (("global_lat", lat_name), ("global_lon", lon_name)):
            if cname and cname in getattr(whole, "coords", {}):
                c = whole[cname]
                if set(c.dims) <= set(wdims):
                    setattr(res, attr, on_space(c.values, c.dims, wdims, wvals.shape[1:]))
        return to_dataset(res, da, time_dim, space_dims, opts, units, name, source, xr,
                          whole=whole), res
    return to_dataset(res, da, time_dim, space_dims, opts, units, name, source, xr), res


def to_dataset(res: EOFResult, da, time_dim: str, space_dims: Sequence[str],
               opts: EOFOptions, units: str = "", name: str = "", source: str = "", xr=None,
               whole=None):
    """The results as an xarray Dataset: on the EOF domain's grid, or, with
    `whole` (a global regression), on the whole grid, the EOFs missing outside
    their domain (on a grid of their own when they can't be placed on it)."""
    if xr is None:
        import xarray as xr
    modes = np.arange(1, res.n_modes + 1)
    coords: Dict[str, Any] = {"mode": ("mode", modes, {"long_name": "EOF mode (1: the most "
                                                                    "variance)",
                                                       "units": "1"})}
    patterns, pattern_dims, grid = res.patterns, tuple(space_dims), da
    extra: Dict[str, Any] = {}
    if whole is not None and res.global_patterns is not None:
        wdims = [d for d in whole.dims if d != time_dim]
        placed = embed(res.patterns, _coords_1d(da, space_dims), _coords_1d(whole, wdims),
                       space_dims, res.global_patterns.shape[1:]) \
            if list(space_dims) == wdims else None
        if placed is not None:
            patterns, pattern_dims, grid = placed, tuple(wdims), whole
        else:
            # The domain on a grid of its own: its dimensions renamed.
            pattern_dims = tuple(f"{d}_domain" for d in space_dims)
            for cname in da.coords:
                c = da[cname]
                if cname != time_dim and len(c.dims) and set(c.dims) <= set(space_dims):
                    extra[f"{cname}_domain"] = (tuple(f"{d}_domain" for d in c.dims),
                                                np.asarray(c.values), dict(c.attrs))
            grid = whole
        space_dims = wdims
    coords.update(extra)
    if time_dim in da.coords:
        tc = da[time_dim]
        tattrs = {k: v for k, v in dict(tc.attrs).items() if k != "bounds"}   # not saved
        coords[time_dim] = (time_dim, np.asarray(tc.values)[res.steps], tattrs)
    for cname in grid.coords:
        c = grid[cname]
        if cname != time_dim and len(c.dims) and set(c.dims) <= set(space_dims):
            coords[str(cname)] = (tuple(c.dims), np.asarray(c.values), dict(c.attrs))
    pattern_units = {"regression": units, "correlation": "1", "raw": "1"}[opts.scaling]
    # Of the covariance matrix: the data's units squared (area-weighted); of the
    # correlation matrix: none.
    eig_units = "1" if opts.matrix == "corr" or not units else f"({units})2"
    what = {"regression": "regression on the standardized PC",
            "correlation": "correlation with the PC",
            "raw": "unit-length eigenvector"}[opts.scaling]
    label = name or "the field"
    data_vars = {
        "eof": (("mode", *pattern_dims), patterns,
                {"long_name": f"EOF of {label} ({what})", "units": pattern_units}),
        "pc": (("mode", time_dim), res.pcs,
               {"long_name": f"Principal component of {label} (standardized)", "units": "1"}),
        "variance_fraction": (("mode",), 100.0 * res.fraction,
                              {"long_name": "Share of the variance explained", "units": "%"}),
        "eigenvalue": (("mode",), res.eigenvalues, {"long_name": "Eigenvalue",
                                                    "units": eig_units}),
        "eigenvalue_error": (("mode",), res.errors,
                             {"long_name": "Sampling error of the eigenvalue (North et al. "
                                           "1982)", "units": eig_units}),
    }
    if res.global_patterns is not None and whole is not None:
        gwhat = "correlation with the PC" if opts.scaling == "correlation" else \
            "regression on the standardized PC"
        data_vars["eof_global"] = (
            ("mode", *space_dims), res.global_patterns,
            {"long_name": f"The whole field regressed on the PCs of {label} ({gwhat})",
             "units": "1" if opts.scaling == "correlation" else units})
    attrs = {"title": f"EOF analysis of {label}",
             "source": source,
             "history": "Climate Analysis (Plot Studio): EOF analysis",
             "eof_settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
             "eof_points": f"{res.points_used} of {res.points_total} points used",
             "eof_summary": res.summary()}
    if res.notes:
        attrs["eof_notes"] = "; ".join(res.notes)
    return xr.Dataset(data_vars, coords=coords, attrs=attrs)
