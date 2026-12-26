"""
derivatives.py

Horizontal derivatives on the sphere (no Qt): the gradient of a scalar (its
eastward and northward parts and size), ∂/∂x, ∂/∂y and the Laplacian; and of
a vector field (u eastward, v northward) its divergence, relative and
absolute vorticity and deformation. Distances are on a sphere of radius a
(the Earth's by default), so the grid spacing in metres changes with latitude.

Three kinds of grid, each with its own way of taking differences:

regular latitude–longitude (1-D latitude and longitude)
    Centred differences in grid-index space, divided by the derivative of the
    coordinate the same way (so uneven spacing is allowed), in the spherical
    forms (e.g. Holton, J. R. and G. J. Hakim, 2013: An Introduction to
    Dynamic Meteorology, 5th ed., Academic Press, appendix C; Washington, W. M.
    and C. L. Parkinson, 2005: An Introduction to Three-Dimensional Climate
    Modeling, 2nd ed., University Science Books, chapter 3):

        ∂f/∂x = 1/(a cos φ) ∂f/∂λ                 ∂f/∂y = 1/a ∂f/∂φ
        ∇²f   = 1/(a² cos² φ) ∂²f/∂λ² + 1/(a² cos φ) ∂/∂φ (cos φ ∂f/∂φ)

    The Laplacian is the compact flux form (half-step differences). Longitude
    wraps around when the grid covers the globe; at the edges of a regional
    grid, and next to missing values, the differences are one-sided (second
    order where three points have data). Vectors are done as on a curvilinear
    grid (below): the same as the spherical forms

        div V = 1/(a cos φ) [∂u/∂λ + ∂(v cos φ)/∂φ]
        ζ     = 1/(a cos φ) [∂v/∂λ − ∂(u cos φ)/∂φ]
        stretching deformation = 1/(a cos φ) ∂u/∂λ − 1/a ∂v/∂φ − (v/a) tan φ
        shearing deformation   = 1/(a cos φ) ∂v/∂λ + 1/a ∂u/∂φ + (u/a) tan φ

    to second order, but without their 1/cos φ next to the poles (where the
    spherical forms' one-sided differences lose an order).

curvilinear (2-D latitude and longitude: ocean and regional model grids)
    Each point's neighbours along the two grid directions as vectors in 3-D
    (points on the unit sphere); their differences projected on the local east
    and north unit vectors give the 2 × 2 Jacobian (metres per grid step), and
    its inverse turns differences along the grid into ∂/∂x and ∂/∂y. A vector
    field is carried as 3-D vectors (u ê + v n̂), so the divergence, vorticity
    and deformation come out of the projections of its 3-D derivatives on ê and
    n̂, with the curvature terms included and nothing singular away from the
    exact pole:

        div V = ê·∂V/∂x + n̂·∂V/∂y        ζ = n̂·∂V/∂x − ê·∂V/∂y

    Velocities along the grid's axes (as many ocean models write them) can be
    turned to east and north first, the grid's angle found from its geometry.

unstructured (one dimension of cells with their latitude and longitude), or
any grid by choice
    A least-squares fit over each point's nearest neighbours in its tangent
    plane (the nearest in each of eight directions first, so they surround
    it): a quadratic, f0 + gx·x + gy·y + c·x² + d·xy + e·y², weighted by
    1/distance (linear when too few neighbours have data, or when they lie on
    one curve, as on the ring of points round a pole): the gradient is
    (gx, gy), the Laplacian 2(c + e). See e.g. Mavriplis, D. J., 2003: Revisiting the
    least-squares procedure for gradient reconstruction on unstructured meshes.
    AIAA paper 2003-3986, https://doi.org/10.2514/6.2003-3986. Vectors as
    3-D vectors, as for curvilinear grids.

All of this is written for Plot Studio from the references above; no code
is borrowed.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.progress import QUIET, read_values

EARTH_RADIUS_KM = 6371.0
OMEGA = 7.2921159e-5            # the Earth's rotation (rad s-1)
#: Points closer to a pole than this (cos φ) get no east–west derivative.
POLE_COS = 1e-6
SCALAR_OPS = ("gradient", "ddx", "ddy", "laplacian")
PER = {"m": 1.0, "km": 1e3, "100km": 1e5}
PER_TEXT = {"m": "m", "km": "km", "100km": "100 km"}


@dataclass
class DerivOptions:
    operation: str = "gradient"      # scalar: gradient | ddx | ddy | laplacian
    method: str = "fd"               # fd (finite differences) | lsq (least squares)
    neighbours: int = 12             # lsq
    per: str = "m"                   # the distance unit of a gradient
    radius_km: float = EARTH_RADIUS_KM
    components: str = "earth"        # vectors: earth (east/north) | grid (along the grid)
    absolute: bool = False           # add the Coriolis parameter to the vorticity
    deformation: bool = False

    @classmethod
    def from_dict(cls, values) -> "DerivOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.operation = o.operation if o.operation in SCALAR_OPS else "gradient"
        o.method = o.method if o.method in ("fd", "lsq") else "fd"
        o.per = o.per if o.per in PER else "m"
        o.components = o.components if o.components in ("earth", "grid") else "earth"
        o.neighbours = max(6, int(o.neighbours))
        o.radius_km = float(o.radius_km)
        if not o.radius_km > 0:
            raise ValueError("the radius must be more than 0 km")
        return o

    @property
    def radius(self) -> float:
        return self.radius_km * 1000.0


# ---------------------------------------------------------------------------
# Differences along a grid axis
# ---------------------------------------------------------------------------
def d_index(f: np.ndarray, axis: int, periodic: bool = False) -> np.ndarray:
    """∂f/∂(grid index) along `axis`: centred; at the edges and next to
    missing values one-sided (second order from three points, else first
    order); NaN where neither neighbour has data."""
    f = np.moveaxis(np.asarray(f, dtype=float), axis, -1)
    n = f.shape[-1]
    out = np.full(f.shape, np.nan)
    if n < 2:
        return np.moveaxis(out, -1, axis)
    if periodic:
        fp, fm = np.roll(f, -1, axis=-1), np.roll(f, 1, axis=-1)
        c = (fp - fm) / 2
        fwd, bwd = fp - f, f - fm
    else:
        c = np.full(f.shape, np.nan)
        c[..., 1:-1] = (f[..., 2:] - f[..., :-2]) / 2
        fwd = np.full(f.shape, np.nan)
        bwd = np.full(f.shape, np.nan)
        fwd[..., :-1] = f[..., 1:] - f[..., :-1]
        bwd[..., 1:] = f[..., 1:] - f[..., :-1]
    # Second-order one-sided differences where three points have data.
    if periodic:
        fpp, fmm = np.roll(f, -2, axis=-1), np.roll(f, 2, axis=-1)
        fwd2 = (-3 * f + 4 * fp - fpp) / 2
        bwd2 = (3 * f - 4 * fm + fmm) / 2
    else:
        fwd2 = np.full(f.shape, np.nan)
        bwd2 = np.full(f.shape, np.nan)
        if n >= 3:
            fwd2[..., :-2] = (-3 * f[..., :-2] + 4 * f[..., 1:-1] - f[..., 2:]) / 2
            bwd2[..., 2:] = (3 * f[..., 2:] - 4 * f[..., 1:-1] + f[..., :-2]) / 2
    one = np.where(np.isfinite(fwd2), fwd2,
                   np.where(np.isfinite(bwd2), bwd2,
                            np.where(np.isfinite(fwd), fwd, bwd)))
    out = np.where(np.isfinite(c), c, one)
    out = np.where(np.isfinite(f), out, np.nan)          # none where f is missing
    return np.moveaxis(out, -1, axis)


def d_lon(lam: np.ndarray, periodic: bool) -> np.ndarray:
    """∂λ/∂(index) of a 1-D longitude (radians), across the wrap too."""
    lam = np.unwrap(np.asarray(lam, dtype=float))
    if not periodic:
        return d_index(lam, 0)
    d = (np.roll(lam, -1) - np.roll(lam, 1))
    d = (d + np.pi) % (2 * np.pi) - np.pi
    return d / 2


def is_periodic(lon_deg: np.ndarray) -> bool:
    """A 1-D longitude axis that goes all the way round."""
    lon = np.asarray(lon_deg, dtype=float)
    if lon.size < 3:
        return False
    step = float(np.median(np.abs(np.diff(np.unwrap(np.radians(lon))))))
    span = abs(float(np.unwrap(np.radians(lon))[-1] - np.radians(lon[0])))
    return abs(2 * np.pi - span - step) < 0.5 * step


# ---------------------------------------------------------------------------
# Regular latitude–longitude grids
# ---------------------------------------------------------------------------
@dataclass
class RegularGrid:
    lat: np.ndarray                  # degrees, 1-D
    lon: np.ndarray
    a: float
    periodic: bool = False

    def __post_init__(self):
        self.phi = np.radians(np.asarray(self.lat, dtype=float))
        self.lam = np.radians(np.asarray(self.lon, dtype=float))
        self.periodic = self.periodic or is_periodic(self.lon)
        self.dphi = d_index(self.phi, 0)[:, None]                # per index
        self.dlam = d_lon(self.lam, self.periodic)[None, :]
        cos = np.cos(self.phi)[:, None]
        self.cos = np.where(np.abs(cos) < POLE_COS, np.nan, cos)
        self.tan = np.sin(self.phi)[:, None] / self.cos

    # f: (..., lat, lon)
    def f_lam(self, f):
        return d_index(f, -1, self.periodic) / self.dlam

    def f_phi(self, f):
        return d_index(f, -2) / self.dphi

    def ddx(self, f):
        return self.f_lam(f) / (self.a * self.cos)

    def ddy(self, f):
        return self.f_phi(f) / self.a

    # The spherical forms for vectors: kept to check the 3-D route against
    # (Operator uses that, also on regular grids; see the top of the file).
    def divergence(self, u, v):
        return (self.f_lam(u) + self.f_phi(v * self.cos)) / (self.a * self.cos)

    def vorticity(self, u, v):
        return (self.f_lam(v) - self.f_phi(u * self.cos)) / (self.a * self.cos)

    def deformation(self, u, v):
        st = self.f_lam(u) / (self.a * self.cos) - self.f_phi(v) / self.a - v * self.tan / self.a
        sh = self.f_lam(v) / (self.a * self.cos) + self.f_phi(u) / self.a + u * self.tan / self.a
        return st, sh

    def laplacian(self, f):
        """The compact flux form, half-step differences."""
        f = np.asarray(f, dtype=float)
        lam, phi = np.unwrap(self.lam), self.phi
        # ∂²f/∂λ²
        if self.periodic:
            fp, fm = np.roll(f, -1, axis=-1), np.roll(f, 1, axis=-1)
            lp = (np.roll(lam, -1) - lam + np.pi) % (2 * np.pi) - np.pi
            lm = (lam - np.roll(lam, 1) + np.pi) % (2 * np.pi) - np.pi
            f_ll = 2 * ((fp - f) / lp - (f - fm) / lm) / (lp + lm)
        else:
            f_ll = np.full(f.shape, np.nan)
            lp = lam[2:] - lam[1:-1]
            lm = lam[1:-1] - lam[:-2]
            f_ll[..., 1:-1] = 2 * ((f[..., 2:] - f[..., 1:-1]) / lp
                                   - (f[..., 1:-1] - f[..., :-2]) / lm) / (lp + lm)
        # 1/cos φ ∂/∂φ (cos φ ∂f/∂φ)
        term = np.full(f.shape, np.nan)
        if phi.size >= 3:
            ph = (phi[1:] + phi[:-1]) / 2
            flux = np.cos(ph)[:, None] * (f[..., 1:, :] - f[..., :-1, :]) / \
                (phi[1:] - phi[:-1])[:, None]
            dphi2 = ((phi[2:] - phi[:-2]) / 2)[:, None]
            term[..., 1:-1, :] = (flux[..., 1:, :] - flux[..., :-1, :]) / dphi2 / \
                self.cos[1:-1]
        return f_ll / (self.a * self.cos) ** 2 + term / self.a ** 2


# ---------------------------------------------------------------------------
# Curvilinear grids: 3-D tangent vectors
# ---------------------------------------------------------------------------
def unit_vectors(lat_deg, lon_deg):
    """(r, ê, n̂): the position on the unit sphere and the east and north
    unit vectors, each (..., 3)."""
    phi, lam = np.radians(lat_deg), np.radians(lon_deg)
    cp, sp, cl, sl = np.cos(phi), np.sin(phi), np.cos(lam), np.sin(lam)
    r = np.stack([cp * cl, cp * sl, sp], axis=-1)
    e = np.stack([-sl, cl, np.zeros_like(lam)], axis=-1)
    n = np.stack([-sp * cl, -sp * sl, cp], axis=-1)
    return r, e, n


def _wraps(r: np.ndarray, axis: int) -> bool:
    """The grid joins up along `axis` (its first and last rows are neighbours)."""
    if r.shape[axis] < 3:
        return False
    first = np.take(r, 0, axis=axis)
    last = np.take(r, -1, axis=axis)
    step = np.linalg.norm(np.diff(r, axis=axis), axis=-1)
    gap = np.linalg.norm(first - last, axis=-1)
    return bool(np.nanmedian(gap) < 1.5 * np.nanmedian(step))


@dataclass
class CurvilinearGrid:
    lat: np.ndarray                  # (ny, nx) degrees
    lon: np.ndarray
    a: float

    def __post_init__(self):
        self.r, self.e, self.n = unit_vectors(self.lat, self.lon)
        self.wrap_j = _wraps(self.r, 1)
        self.wrap_i = _wraps(self.r, 0)
        ri = d_index(self.r, 1, self.wrap_j)        # along x (the second axis)
        rj = d_index(self.r, 0, self.wrap_i)
        # Jacobian (metres per step): [[x_i, x_j], [y_i, y_j]].
        self.xi = self.a * (ri * self.e).sum(-1)
        self.xj = self.a * (rj * self.e).sum(-1)
        self.yi = self.a * (ri * self.n).sum(-1)
        self.yj = self.a * (rj * self.n).sum(-1)
        det = self.xi * self.yj - self.xj * self.yi
        self.det = np.where(np.abs(det) > 0, det, np.nan)
        # The angle of the grid's first direction from east.
        self.angle = np.arctan2(self.yi, self.xi)

    def grad(self, f):
        """(∂f/∂x, ∂f/∂y) of f (..., ny, nx)."""
        fi = d_index(f, -1, self.wrap_j)
        fj = d_index(f, -2, self.wrap_i)
        # [f_i, f_j] = [[x_i, y_i], [x_j, y_j]] · [f_x, f_y]
        fx = (fi * self.yj - fj * self.yi) / self.det
        fy = (fj * self.xi - fi * self.xj) / self.det
        return fx, fy

    def to_earth(self, u, v):
        """Velocities along the grid's axes turned to east and north."""
        c, s = np.cos(self.angle), np.sin(self.angle)
        return u * c - v * s, u * s + v * c


# ---------------------------------------------------------------------------
# Unstructured grids (or any): least squares over neighbours
# ---------------------------------------------------------------------------
def neighbours(r: np.ndarray, k: int, which: Optional[np.ndarray] = None) -> np.ndarray:
    """Indices (points × k) of each point's k nearest neighbours (itself left
    out), from unit vectors `r` (points × 3); for the points `which` only
    when given."""
    k = min(k, r.shape[0] - 1)
    q = r if which is None else r[which]
    from scipy.spatial import cKDTree
    _d, idx = cKDTree(r).query(q, k + 1)
    return idx[:, 1:]


@dataclass
class PointCloud:
    lat: np.ndarray                  # (points,)
    lon: np.ndarray
    a: float
    k: int = 12

    def __post_init__(self):
        self.r, self.e, self.n = unit_vectors(np.ravel(self.lat), np.ravel(self.lon))
        self.nb = self._spread(neighbours(self.r, 4 * self.k))
        # Where the neighbours lie on one curve (the ring of points round a
        # pole, say), look further for some off it.
        flat = ~self._spans(self.nb)
        if flat.any():
            idx = np.flatnonzero(flat)
            more = self._spread(neighbours(self.r, 16 * self.k, idx), idx)
            self.nb[idx] = more
        d = self.r[self.nb] - self.r[:, None, :]               # (p, k, 3)
        self.x = self.a * (d * self.e[:, None, :]).sum(-1)     # tangent-plane metres
        self.y = self.a * (d * self.n[:, None, :]).sum(-1)
        dist = np.hypot(self.x, self.y)
        self.w = 1.0 / np.where(dist > 0, dist, np.nan)
        x, y = self.x, self.y
        self.A = np.stack([x, y, x * x, x * y, y * y], axis=-1)  # (p, k, 5)

    def _spans(self, nb: np.ndarray) -> np.ndarray:
        """Whether each point's neighbours fix a quadratic (not all on one curve)."""
        d = self.r[nb] - self.r[:, None, :]
        x = (d * self.e[:, None, :]).sum(-1)
        y = (d * self.n[:, None, :]).sum(-1)
        s = np.abs(x).max(axis=1, keepdims=True) + 1e-300
        x, y = x / s, y / s
        A = np.stack([x, y, x * x, x * y, y * y], axis=-1)
        sv = np.linalg.svd(A, compute_uv=False)
        return sv[:, -1] > 1e-6 * sv[:, 0]

    def _spread(self, cand: np.ndarray, which: Optional[np.ndarray] = None,
                sectors: int = 8) -> np.ndarray:
        """k of the candidates (nearest first) around each point: the nearest
        in each of `sectors` directions first, then the nearest of the rest,
        so a row of points along one direction (a latitude circle next to a
        pole, say) doesn't make up all of them."""
        k = min(self.k, cand.shape[1])
        w = slice(None) if which is None else which
        d = self.r[cand] - self.r[w][:, None, :]
        ang = np.arctan2((d * self.n[w][:, None, :]).sum(-1),
                         (d * self.e[w][:, None, :]).sum(-1))
        sec = ((ang + np.pi) / (2 * np.pi) * sectors).astype(int) % sectors
        rank = np.arange(cand.shape[1])[None, :].repeat(cand.shape[0], 0)
        first = np.zeros(cand.shape, bool)
        for s in range(sectors):
            inside = sec == s
            has = inside.any(axis=1)
            j = np.argmax(inside, axis=1)
            first[np.flatnonzero(has), j[has]] = True
        # The sector picks first (nearest first among them), then the rest.
        key = np.where(first, rank, rank + cand.shape[1])
        order = np.argsort(key, axis=1, kind="stable")[:, :k]
        return np.take_along_axis(cand, order, axis=1)

    def _coefficients(self, df: np.ndarray, ok: np.ndarray, rows: np.ndarray) -> np.ndarray:
        """(len(rows) × 3): ∂/∂x, ∂/∂y and the Laplacian at points `rows` from
        the differences `df` to their neighbours (those with `ok` data)."""
        W = np.where(ok, self.w[rows], 0.0)
        df = np.where(ok, df, 0.0)
        count = ok.sum(axis=1)
        out = np.full((rows.size, 3), np.nan)
        x = self.x[rows]
        scale = np.nanmax(np.abs(x), axis=1)[:, None, None] + 1.0
        As = self.A[rows] / np.concatenate([scale, scale, scale ** 2, scale ** 2,
                                            scale ** 2], axis=2)
        M = np.einsum("pk,pki,pkj->pij", W, As, As)
        b = np.einsum("pk,pki,pk->pi", W, As, df)
        q = count >= 7
        if q.any():
            # Neighbours on one curve make the quadratic fit ill-posed: linear there.
            sv = np.linalg.svd(M[q], compute_uv=False)
            bad = sv[:, -1] < 1e-9 * sv[:, 0]
            q[np.flatnonzero(q)[bad]] = False
        if q.any():
            c = np.linalg.solve(M[q] + 1e-12 * np.eye(5), b[q][..., None])[..., 0]
            sc = scale[q, 0, 0]
            out[q, 0] = c[:, 0] / sc
            out[q, 1] = c[:, 1] / sc
            out[q, 2] = 2 * (c[:, 2] + c[:, 4]) / sc ** 2
        lin = ~q & (count >= 3)
        if lin.any():
            c = np.linalg.solve(M[lin][:, :2, :2] + 1e-12 * np.eye(2),
                                b[lin][:, :2, None])[..., 0]
            sc = scale[lin, 0, 0]
            out[lin, 0] = c[:, 0] / sc
            out[lin, 1] = c[:, 1] / sc
        return out

    def _full_operator(self) -> np.ndarray:
        """(points × 3 × k): the fit as weights on the differences, for points
        whose neighbours all have data (worked out once)."""
        if not hasattr(self, "_P"):
            p, k = self.nb.shape
            rows = np.arange(p)
            P = np.empty((p, 3, k))
            ok = np.isfinite(self.w)
            for j in range(k):                          # the response to each neighbour
                e = np.zeros((p, k))
                e[:, j] = 1.0
                P[:, :, j] = self._coefficients(e, ok, rows)
            self._P = P
        return self._P

    def fit(self, f: np.ndarray, second: bool = False):
        """(∂f/∂x, ∂f/∂y[, ∇²f]) at every point of f (points,) by weighted
        least squares over the neighbours (quadratic with 7 or more with
        data, else linear with 3 or more, else missing). Points whose
        neighbours all have data use the fit worked out once."""
        f = np.asarray(f, dtype=float)
        df = f[self.nb] - f[:, None]                            # (p, k)
        ok = np.isfinite(df) & np.isfinite(self.w)
        full = ok.all(axis=1)
        out = np.full((f.size, 3), np.nan)
        if full.any():
            P = self._full_operator()
            out[full] = np.einsum("pik,pk->pi", P[full], df[full])
        rest = np.flatnonzero(~full & np.isfinite(f))
        if rest.size:
            out[rest] = self._coefficients(df[rest], ok[rest], rest)
        out[~np.isfinite(f)] = np.nan
        return (out[:, 0], out[:, 1], out[:, 2]) if second else (out[:, 0], out[:, 1])


# ---------------------------------------------------------------------------
# One interface for the three
# ---------------------------------------------------------------------------
class Operator:
    """The derivatives of fields on one grid: `values` (steps × the grid's
    shape, as `shape`)."""

    def __init__(self, kind: str, lat: np.ndarray, lon: np.ndarray, opts: DerivOptions):
        self.kind = kind
        self.opts = opts
        a = opts.radius
        if opts.method == "lsq" or kind == "mesh":
            self.how = "lsq"
            if kind == "regular":
                lat, lon = (a2.T for a2 in np.meshgrid(lat, lon))
            self.shape = np.shape(lat)
            self.cloud = PointCloud(np.ravel(lat), np.ravel(lon), a, opts.neighbours)
            self.lat = np.ravel(lat)
        elif kind == "regular":
            self.how = "regular"
            self.grid = RegularGrid(np.asarray(lat), np.asarray(lon), a)
            self.lat = np.asarray(lat)[:, None]
            self._lat2, self._lon2 = (x.T for x in np.meshgrid(lat, lon))
        else:
            self.how = "curvilinear"
            self.grid = CurvilinearGrid(np.asarray(lat), np.asarray(lon), a)
            self.lat = np.asarray(lat)

    @property
    def vector_grid(self) -> "CurvilinearGrid":
        """A regular grid seen as a curvilinear one, for vectors (second order
        up to the rows next to the poles, where the spherical forms' 1/cos φ
        makes one-sided differences first order)."""
        if not hasattr(self, "_vgrid"):
            self._vgrid = CurvilinearGrid(self._lat2, self._lon2, self.opts.radius)
        return self._vgrid

    # -- scalars -------------------------------------------------------------------
    def gradient(self, f) -> Tuple[np.ndarray, np.ndarray]:
        if self.how == "regular":
            return self.grid.ddx(f), self.grid.ddy(f)
        if self.how == "curvilinear":
            return self.grid.grad(f)
        gx, gy = self._per_step(f, lambda x: self.cloud.fit(x)[:2])
        return gx, gy

    def laplacian(self, f) -> np.ndarray:
        if self.how == "regular":
            return self.grid.laplacian(f)
        if self.how == "curvilinear":
            gx, gy = self.grid.grad(f)
            return self._div_earth(gx, gy)
        (lap,) = self._per_step(f, lambda x: (self.cloud.fit(x, second=True)[2],))
        return lap

    def _per_step(self, f, fn):
        f = np.asarray(f, dtype=float)
        flat = f.reshape(f.shape[0], -1)
        outs = None
        for t in range(flat.shape[0]):
            res = fn(flat[t])
            if outs is None:
                outs = [np.empty(flat.shape) for _ in res]
            for o, r in zip(outs, res, strict=True):
                o[t] = r
        return [o.reshape(f.shape) for o in outs]

    # -- vectors ---------------------------------------------------------------------
    def to_earth(self, u, v):
        if self.how == "curvilinear":
            return self.grid.to_earth(u, v)
        if self.how == "lsq" and self.kind == "curvilinear":
            g = CurvilinearGrid(self.cloud.lat.reshape(self.shape),
                                self.cloud.lon.reshape(self.shape), self.opts.radius)
            return g.to_earth(u, v)
        return u, v

    def _vector_derivs(self, u, v):
        """∂V/∂x and ∂V/∂y of V = u ê + v n̂, as 3-D vectors (..., 3)."""
        if self.how in ("curvilinear", "regular"):
            g = self.grid if self.how == "curvilinear" else self.vector_grid
            e, n = g.e, g.n
            V = u[..., None] * e + v[..., None] * n
            parts = [g.grad(V[..., c]) for c in range(3)]
            Vx = np.stack([p[0] for p in parts], axis=-1)
            Vy = np.stack([p[1] for p in parts], axis=-1)
            return Vx, Vy, e, n
        e, n = self.cloud.e, self.cloud.n
        uu = np.asarray(u, float).reshape(u.shape[0], -1)
        vv = np.asarray(v, float).reshape(v.shape[0], -1)
        V = uu[..., None] * e + vv[..., None] * n                # (t, p, 3)
        Vx = np.empty(V.shape)
        Vy = np.empty(V.shape)
        for t in range(V.shape[0]):
            for c in range(3):
                Vx[t, :, c], Vy[t, :, c] = self.cloud.fit(V[t, :, c])
        return Vx, Vy, e, n

    def _div_earth(self, u, v):
        Vx, Vy, e, n = self._vector_derivs(u, v)
        return self._shape((Vx * e).sum(-1) + (Vy * n).sum(-1), u)

    def _shape(self, x, like):
        return np.asarray(x).reshape(np.shape(like))

    def kinematics(self, u, v, deformation: bool = False) -> Dict[str, np.ndarray]:
        """divergence, vorticity (and stretching, shearing) of east/north u, v."""
        out: Dict[str, np.ndarray] = {}
        Vx, Vy, e, n = self._vector_derivs(u, v)
        dot = lambda A, B: self._shape((A * B).sum(-1), u)  # noqa: E731
        out["divergence"] = dot(Vx, e) + dot(Vy, n)
        out["vorticity"] = dot(Vx, n) - dot(Vy, e)
        if deformation:
            out["stretching"] = dot(Vx, e) - dot(Vy, n)
            out["shearing"] = dot(Vx, n) + dot(Vy, e)
        return out

    def coriolis(self) -> np.ndarray:
        return 2 * OMEGA * np.sin(np.radians(self.lat if self.how != "lsq"
                                             else self.cloud.lat)).reshape(
            self.lat.shape if self.how != "lsq" else self.shape)


# ---------------------------------------------------------------------------
# xarray in, xarray out
# ---------------------------------------------------------------------------
def grid_kind(sp: F.Space, lat_name: str, lon_name: str, da) -> Tuple[str, Any, Any, List[str]]:
    """(kind, lat, lon, space dims in the order used): "regular" (lat, lon
    1-D, dims ordered latitude then longitude), "curvilinear" (2-D) or "mesh"."""
    coords = getattr(da, "coords", {})
    if not lat_name or not lon_name or lat_name not in coords or lon_name not in coords:
        raise ValueError("derivatives need latitude and longitude coordinates")
    la, lo = da[lat_name], da[lon_name]
    dims = list(sp.dims)
    if la.ndim == 1 and lo.ndim == 1 and la.dims != lo.dims:
        order = [la.dims[0], lo.dims[0]]
        if sorted(order) != sorted(dims):
            raise ValueError("the field should be on latitude and longitude only "
                             "(choose one level or member on the Data page)")
        return "regular", np.asarray(la.values, float), np.asarray(lo.values, float), order
    if la.ndim == 2:
        if sorted(la.dims) != sorted(dims):
            raise ValueError("the field should be on its horizontal grid only")
        order = list(la.dims)
        return "curvilinear", np.asarray(la.values, float), np.asarray(lo.values, float), order
    if la.ndim == 1 and list(la.dims) == dims:
        return "mesh", np.asarray(la.values, float), np.asarray(lo.values, float), dims
    raise ValueError("the latitudes and longitudes don't make a grid")


def _units_per(units: str, per: str) -> str:
    if not units:
        return f"{PER_TEXT[per]}-1"
    return f"{units} {PER_TEXT[per]}-1" if per != "100km" else f"{units} per 100 km"


def _per_second(units: str) -> str:
    u = units.replace(" ", "").lower()
    if u in ("ms-1", "m/s", "ms**-1", "m.s-1", "meterspersecond", "metres/second"):
        return "s-1"
    return f"{units} m-1" if units else "m-1"


def _read(da, time_dim, order, progress, what):
    has_time = bool(time_dim) and time_dim in da.dims
    if has_time:
        return read_values(da, time_dim, order, progress, what), True
    return np.asarray(da.transpose(*order).values, dtype=float)[None], False


def _dataset(xr, da, time_dim, order, has_time, data: Dict[str, Tuple[np.ndarray, Dict]],
             attrs: Dict[str, Any]):
    coords: Dict[str, Any] = {}
    for cname in getattr(da, "coords", {}):
        c = da[cname]
        cd = tuple(c.dims)
        if (has_time and cd == (time_dim,)) or (cd and set(cd) <= set(order)):
            coords[str(cname)] = (cd, np.asarray(c.values), dict(c.attrs))
    dims = ((time_dim,) if has_time else ()) + tuple(order)
    vars_ = {k: (dims, v if has_time else v[0], a) for k, (v, a) in data.items()}
    return xr.Dataset(vars_, coords=coords, attrs=attrs)


def _plot_coords(kind, lat, lon, order, sp):
    """(lon, lat) for the maps, on the field's shape in `order`."""
    if kind == "regular":
        lo, la = np.meshgrid(lon, lat)
        return lo, la
    return lon, lat


def run_scalar(da, time_dim: Optional[str], opts: DerivOptions, var_name: str = "",
               lat_name: str = "", lon_name: str = "", units: str = "", label: str = "",
               source: str = "", xr=None, progress=QUIET):
    """Gradient, ∂/∂x, ∂/∂y or Laplacian of DataArray `da`: (Dataset, FieldsResult)."""
    if xr is None:
        import xarray as xr
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    kind, lat, lon, order = grid_kind(sp, lat_name, lon_name, da)
    values, has_time = _read(da, time_dim, order, progress.part(0.0, 0.3), "the data")
    progress.set(0.35, "The grid")
    op = Operator(kind, lat, lon, opts)
    progress.set(0.45, "Derivatives")
    name = var_name or "field"
    scale = PER[opts.per]
    gu = _units_per(units, opts.per)
    data: Dict[str, Tuple[np.ndarray, Dict]] = {}
    if opts.operation == "laplacian":
        lap = op.laplacian(values) * scale * scale
        lu = (f"{units} {PER_TEXT[opts.per]}-2" if units else f"{PER_TEXT[opts.per]}-2") \
            if opts.per != "100km" else f"{units} per (100 km)²".strip()
        data[f"{name}_laplacian"] = (lap, {"long_name": f"Laplacian of {label or name}",
                                           "units": lu})
        main = f"{name}_laplacian"
    else:
        gx, gy = op.gradient(values)
        gx, gy = gx * scale, gy * scale
        if opts.operation in ("gradient", "ddx"):
            data[f"d{name}_dx"] = (gx, {"long_name": f"Eastward derivative of "
                                                     f"{label or name}", "units": gu})
        if opts.operation in ("gradient", "ddy"):
            data[f"d{name}_dy"] = (gy, {"long_name": f"Northward derivative of "
                                                     f"{label or name}", "units": gu})
        if opts.operation == "gradient":
            data[f"{name}_grad_mag"] = (np.hypot(gx, gy), {
                "long_name": f"Size of the gradient of {label or name}", "units": gu})
            data[f"{name}_grad_dir"] = (np.degrees(np.arctan2(gx, gy)) % 360, {
                "long_name": "Direction the gradient points to (degrees clockwise from "
                             "north)", "units": "degree"})
        main = next(iter(data))
        if opts.operation == "gradient":
            main = f"{name}_grad_mag"
    how = {"regular": "centred differences on the sphere",
           "curvilinear": "centred differences along the curvilinear grid (3-D tangent "
                          "vectors)",
           "lsq": f"least squares over {opts.neighbours} neighbours"}[op.how]
    what = {"gradient": "Gradient", "ddx": "Eastward derivative", "ddy": "Northward "
            "derivative", "laplacian": "Laplacian"}[opts.operation]
    first = data[main][0][0]
    summary = (f"{what} of {label or name} on a {kind} grid, {how}, a = "
               f"{opts.radius_km:g} km; first step: mean |value| "
               f"{F.fmt(np.nanmean(np.abs(first)))} {data[main][1]['units']}")
    attrs = {"title": f"{what} of {label or name}", "source": source,
             "history": f"Climate Analysis (Plot Studio): {what.lower()}, {how}",
             "references": "spherical forms: Holton & Hakim (2013), appendix C" +
                           ("; least squares: Mavriplis (2003), AIAA 2003-3986"
                            if op.how == "lsq" else ""),
             "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
             "summary": summary}
    ds = _dataset(xr, da, time_dim, order, has_time, data, attrs)
    plon, plat = _plot_coords(kind, lat, lon, order, sp)
    plots = []
    for key, (arr, a) in data.items():
        if key.endswith("_grad_dir"):
            continue
        plots.append(F.Plot(f"{a['long_name']} (the first step)", "map", arr[0],
                            label=a["units"], diverging=not key.endswith("_grad_mag"),
                            lon=plon, lat=plat))
    progress.set(1.0, "Derivatives done")
    return ds, F.FieldsResult(plots, None, None, summary)


def run_vector(u_da, v_values: np.ndarray, time_dim: Optional[str], opts: DerivOptions,
               u_name: str = "u", v_name: str = "v", lat_name: str = "", lon_name: str = "",
               units: str = "", source: str = "", xr=None, progress=QUIET):
    """Divergence, vorticity (and deformation) of (u, v): `u_da` a DataArray,
    `v_values` the v component already read (steps × the same space, in the
    order of `u_da`'s dimensions)."""
    if xr is None:
        import xarray as xr
    sp = F.space_of(u_da, time_dim, lat_name, lon_name)
    kind, lat, lon, order = grid_kind(sp, lat_name, lon_name, u_da)
    u, has_time = _read(u_da, time_dim, order, progress.part(0.0, 0.3), "u")
    v = np.asarray(v_values, dtype=float)
    natural = list(sp.dims)
    if v.shape[1:] != tuple(int(u_da.sizes[d]) for d in natural):
        raise ValueError("the two components aren't on the same grid")
    v = np.transpose(v, [0] + [1 + natural.index(d) for d in order])
    if v.shape[0] != u.shape[0]:
        raise ValueError(f"u has {u.shape[0]} steps and v {v.shape[0]}")
    progress.set(0.35, "The grid")
    op = Operator(kind, lat, lon, opts)
    notes: List[str] = []
    if opts.components == "grid":
        if op.how == "regular":
            notes.append("on a regular grid the axes are east and north already")
        u, v = op.to_earth(u, v)
        notes.append("the components turned from the grid's axes to east and north")
    progress.set(0.45, "Divergence and vorticity")
    k = op.kinematics(u, v, opts.deformation)
    du = _per_second(units)
    data: Dict[str, Tuple[np.ndarray, Dict]] = {
        "divergence": (k["divergence"], {"long_name": "Horizontal divergence",
                                         "units": du}),
        "vorticity": (k["vorticity"], {"long_name": "Relative vorticity", "units": du}),
    }
    if opts.absolute:
        f = np.broadcast_to(op.coriolis(), k["vorticity"].shape[1:])
        data["absolute_vorticity"] = (k["vorticity"] + f[None], {
            "long_name": "Absolute vorticity (relative + Coriolis)", "units": du})
    if opts.deformation:
        data["stretching_deformation"] = (k["stretching"], {"long_name": "Stretching "
                                                                         "deformation",
                                                            "units": du})
        data["shearing_deformation"] = (k["shearing"], {"long_name": "Shearing "
                                                                     "deformation",
                                                        "units": du})
        data["total_deformation"] = (np.hypot(k["stretching"], k["shearing"]), {
            "long_name": "Total deformation", "units": du})
    how = {"regular": "centred differences on the sphere",
           "curvilinear": "centred differences along the curvilinear grid (3-D tangent "
                          "vectors)",
           "lsq": f"least squares over {opts.neighbours} neighbours"}[op.how]
    d0, z0 = data["divergence"][0][0], data["vorticity"][0][0]
    summary = (f"Divergence and vorticity of ({u_name}, {v_name}) on a {kind} grid, {how}, "
               f"a = {opts.radius_km:g} km; first step: rms divergence "
               f"{F.fmt(np.sqrt(np.nanmean(d0 ** 2)), 3)}, rms vorticity "
               f"{F.fmt(np.sqrt(np.nanmean(z0 ** 2)), 3)} {du}")
    if notes:
        summary += "; " + "; ".join(notes)
    attrs = {"title": f"Divergence and vorticity of ({u_name}, {v_name})", "source": source,
             "history": f"Climate Analysis (Plot Studio): kinematics, {how}",
             "references": "spherical forms: Holton & Hakim (2013), appendix C" +
                           ("; least squares: Mavriplis (2003), AIAA 2003-3986"
                            if op.how == "lsq" else ""),
             "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
             "summary": summary}
    ds = _dataset(xr, u_da, time_dim, order, has_time, data, attrs)
    plon, plat = _plot_coords(kind, lat, lon, order, sp)
    plots = [F.Plot(f"{a['long_name']} (the first step)", "map", arr[0], label=a["units"],
                    diverging=key not in ("total_deformation", "absolute_vorticity"),
                    lon=plon, lat=plat)
             for key, (arr, a) in data.items()]
    progress.set(1.0, "Divergence and vorticity done")
    return ds, F.FieldsResult(plots, None, None, summary)
