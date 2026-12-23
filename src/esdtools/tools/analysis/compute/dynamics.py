"""
dynamics.py

The circulation and its waves (no Qt):

* the streamfunction ψ and velocity potential χ of a wind on the sphere
  (its rotational and divergent parts), and the geostrophic streamfunction
  of geopotential;
* the mass (meridional overturning) streamfunction of the atmosphere;
* the Eliassen–Palm flux in the latitude–pressure plane, and the
  three-dimensional wave-activity fluxes of Plumb (1985) and Takaya &
  Nakamura (2001), each with its divergence.

Everything here is written for Plot Studio from the papers and textbooks
cited at each function; no code is borrowed. The fluxes were checked against
the forms that the usual NCL scripts compute (Takaya–Nakamura: the same
prefactors and masks as S. Lubis's TN01_Flux_3D script,
https://github.com/sandrolubis/TN01-Wave-Activity-Flux, which was only read, not
copied).

Units: SI throughout (Pa, m, s); geopotential in m² s⁻² (a height in m is
multiplied by g).

Streamfunction and velocity potential
    u = −(1/a) ∂ψ/∂φ + 1/(a cos φ) ∂χ/∂λ        v = 1/(a cos φ) ∂ψ/∂λ + (1/a) ∂χ/∂φ
    so ∇²ψ = ζ (the relative vorticity) and ∇²χ = δ (the divergence)
    (e.g. Holton, J. R. and G. J. Hakim, 2013: An Introduction to Dynamic
    Meteorology, 5th ed., §11.2; the same split as NCL's uv2sfvpg and
    A. Dawson's windspharm, 2016, J. Open Res. Software 4, e31, which use
    spherical harmonics). Here: Fourier modes in longitude (exact on a
    periodic, evenly spaced grid) and finite volumes in latitude (the cells
    bounded half-way between latitudes and by the poles), so ζ, δ and the
    Laplacian are discretised alike and each zonal wavenumber is one
    tridiagonal system. The grid must be global with no missing values; ψ and
    χ are defined up to a constant and given with a global (area) mean of 0.

Geostrophic streamfunction
    ψg = Φ / f, f = 2Ω sin φ (missing near the equator, where f → 0), or
    Φ / f0 with one f0 (quasi-geostrophic), Holton & Hakim §6.2.

Mass streamfunction
    Ψ(φ, p) = (2π a cos φ / g) ∫₀ᵖ [v] dp′
    ([v] the zonal mean; positive: clockwise looking with the north to the
    right, i.e. northward flow above southward), e.g. Peixoto, J. P. and
    A. H. Oort, 1992: Physics of Climate, AIP, eq. 7.19.

Eliassen–Palm flux (pressure coordinates on the sphere; Edmon, H. J.,
B. J. Hoskins and M. E. McIntyre, 1980, J. Atmos. Sci., 37, 2600–2616;
Andrews, D. G., J. R. Holton and C. B. Leovy, 1987: Middle Atmosphere
Dynamics, Academic Press, §3.5)
    F_φ = a cos φ ( [u]_p [v′θ′]/[θ]_p − [u′v′] )
    F_p = a cos φ ( (f − (a cos φ)⁻¹ ∂([u] cos φ)/∂φ) [v′θ′]/[θ]_p − [u′ω′] )
    ∇·F = (a cos φ)⁻¹ ∂(F_φ cos φ)/∂φ + ∂F_p/∂p
    and the zonal-wind acceleration it drives, ∇·F / (a cos φ). The
    quasi-geostrophic form keeps −[u′v′] and f [v′θ′]/[θ]_p. Arrows for a
    latitude–pressure plot are scaled as Jucker, M., 2021: Scaling of
    Eliassen–Palm flux vectors. Atmos. Sci. Lett., 22, e1020
    (https://doi.org/10.1002/asl.1020): so they diverge where ∇·F > 0.

Takaya–Nakamura flux (Takaya, K. and H. Nakamura, 2001, J. Atmos. Sci., 58,
608–627, eq. 38; stationary waves, C_U = 0), with ψ′ = Φ′/f the anomaly from
the basic state and (U, V) the basic flow:
    W = (p/p0) cos φ / (2|U|) ×
        ( U/(a² cos² φ) [ψ′λ² − ψ′ψ′λλ] + V/(a² cos φ) [ψ′λψ′φ − ψ′ψ′λφ],
          U/(a² cos φ) [ψ′λψ′φ − ψ′ψ′λφ] + V/a² [ψ′φ² − ψ′ψ′φφ],
          f²/N² { U/(a cos φ) [ψ′λψ′z − ψ′ψ′λz] + V/a [ψ′φψ′z − ψ′ψ′φz] } )
Plumb flux (Plumb, R. A., 1985, J. Atmos. Sci., 42, 217–229, eq. 5.7): the
same with V = 0 (Takaya & Nakamura's flux reduces to it), ψ′ the departure
from the zonal mean:
    F = (p/p0) cos φ ×
        ( 1/(2a² cos² φ) [ψ′λ² − ψ′ψ′λλ],
          1/(2a² cos φ) [ψ′λψ′φ − ψ′ψ′λφ],
          f²/(2N² a cos φ) [ψ′λψ′z − ψ′ψ′λz] )
    z = −H ln(p/p0) (log-pressure height), N² from the basic state's
    temperature, T = −(p/R) ∂Φ/∂p (hydrostatic): N² = (R/H)(∂T/∂z + κT/H).
    Their divergence: horizontal (a cos φ)⁻¹ [∂F_x/∂λ + ∂(F_y cos φ)/∂φ],
    and with ∂F_z/∂z the full (three-dimensional) one.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.tools.analysis.compute.derivatives import (
    EARTH_RADIUS_KM, OMEGA, d_index, is_periodic,
)

G = 9.80616                    # gravity (m s-2), as vertical.py
R_D = 287.04                   # dry air (J kg-1 K-1)
CP_D = 1004.64
KAPPA = R_D / CP_D
P0 = 100000.0                  # Pa
SCALE_HEIGHT = 7000.0          # m
DAY = 86400.0


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def coriolis(lat_deg) -> np.ndarray:
    return 2.0 * OMEGA * np.sin(np.radians(np.asarray(lat_deg, dtype=float)))


def geopotential(values: np.ndarray, units: str, kind: str = "auto") -> Tuple[np.ndarray, str]:
    """Geopotential (m² s⁻²) from geopotential or geopotential height:
    `kind` "geopotential", "height" or "auto" (from the units, else the size)."""
    u = str(units or "").replace(" ", "").lower()
    if kind == "auto":
        if u in ("m", "gpm", "metre", "meter", "metres", "meters", "m(geopotential)", "gpdm",
                 "dam", "km"):
            kind = "height"
        elif "s-2" in u or "s**-2" in u or "s^-2" in u or "/s2" in u or "/s^2" in u:
            kind = "geopotential"
        else:
            finite = np.abs(values[np.isfinite(values)])
            kind = "height" if finite.size and np.nanmedian(finite) < 1e5 / 3 else "geopotential"
            # 500 hPa: ~5600 m or ~55000 m2 s-2; the surface ~100 m or ~1000 m2 s-2;
            # the 10 hPa ~31000 m (or 300000 m2 s-2).
    if kind == "height":
        scale = {"dam": 10.0, "gpdm": 10.0, "km": 1000.0}.get(u, 1.0)
        return values * (scale * G), f"height ({units or 'm'}) × g"
    return values, "geopotential"


def pressure_pa(values, units: str = "") -> np.ndarray:
    """A pressure axis in Pa, from its units (else: up to 1100 means hPa)."""
    from esdtools.tools.analysis.compute.vertical import pressure_scale
    p = np.asarray(values, dtype=float)
    scale = pressure_scale(units)
    if scale is None:
        if units and str(units).strip().lower() not in ("", "1", "level", "levels"):
            raise ValueError(f"the levels' units ({units}) aren't a pressure: interpolate "
                             "onto pressure levels first (Vertical interpolation)")
        scale = 100.0 if np.nanmax(p) <= 1100 else 1.0
    return p * scale


def _check_regular(lat, lon):
    lat = np.asarray(lat, dtype=float)
    lon = np.asarray(lon, dtype=float)
    if lat.ndim != 1 or lon.ndim != 1:
        raise ValueError("this needs a regular latitude–longitude grid (1-D latitude and "
                         "longitude): regrid it first (Regridding & interpolation)")
    if lat.size < 3 or not (np.all(np.diff(lat) > 0) or np.all(np.diff(lat) < 0)):
        raise ValueError("the latitudes should go one way, at least three of them")
    return lat, lon


class Sphere:
    """Derivatives on a regular latitude–longitude grid (fields: ..., lat, lon),
    centred differences (derivatives.d_index: one-sided at edges and next to
    missing values), longitude wrapping round when global."""

    def __init__(self, lat, lon, a: float):
        self.lat, self.lon = _check_regular(lat, lon)
        self.a = float(a)
        self.periodic = is_periodic(self.lon)
        self.phi = np.radians(self.lat)
        lam = np.unwrap(np.radians(self.lon))
        if self.periodic:
            d = (np.roll(lam, -1) - np.roll(lam, 1) + np.pi) % (2 * np.pi) - np.pi
            self.dlam = (d / 2)[None, :]
        else:
            self.dlam = d_index(lam, 0)[None, :]
        self.dphi = d_index(self.phi, 0)[:, None]
        cos = np.cos(self.phi)[:, None]
        self.cos = np.where(np.abs(cos) < 1e-6, np.nan, cos)

    def d_lam(self, f):
        return d_index(f, -1, self.periodic) / self.dlam

    def d_phi(self, f):
        return d_index(f, -2) / self.dphi

    def divergence(self, fx, fy):
        """(a cos φ)⁻¹ [∂F_x/∂λ + ∂(F_y cos φ)/∂φ]."""
        return (self.d_lam(fx) + self.d_phi(fy * self.cos)) / (self.a * self.cos)


# ---------------------------------------------------------------------------
# Streamfunction and velocity potential
# ---------------------------------------------------------------------------
class HelmholtzSolver:
    """ψ and χ of (u, v) on a global regular grid: Fourier in longitude,
    finite volumes in latitude (see the top of the file)."""

    def __init__(self, lat, lon, a: float):
        lat, lon = _check_regular(lat, lon)
        if not is_periodic(lon):
            raise ValueError("the streamfunction and velocity potential need a global grid "
                             "(longitudes all the way round): use the whole domain")
        lam = np.unwrap(np.radians(lon))
        step = np.diff(lam)
        if np.ptp(step) > 1e-6 * abs(step.mean()):
            raise ValueError("the longitudes should be evenly spaced (regrid first)")
        self.flip = lat[0] > lat[-1]
        self.lat = lat[::-1] if self.flip else lat
        phi = np.radians(self.lat)
        if phi[0] > -np.radians(60) or phi[-1] < np.radians(60):
            raise ValueError("the streamfunction and velocity potential need the whole "
                             "globe, pole to pole")
        self.a = float(a)
        self.nlon = lon.size
        self.sign = 1.0 if step.mean() > 0 else -1.0       # longitudes going west
        self.phi = phi
        self.pole = np.abs(np.abs(phi) - np.pi / 2) < 1e-9
        edges = np.concatenate([[-np.pi / 2], (phi[1:] + phi[:-1]) / 2, [np.pi / 2]])
        self.edges = edges
        self.area = np.sin(edges[1:]) - np.sin(edges[:-1])          # per unit a² dλ
        self.width = edges[1:] - edges[:-1]
        self.cos_e = np.cos(edges)
        self.cos_e[[0, -1]] = 0.0
        # ∫ sec φ dφ over each cell (the zonal part of the Laplacian), by the
        # midpoint rule (Δφ / cos φ at the cell's latitude); a point at a pole:
        # infinite (no zonal wavenumber there but 0).
        with np.errstate(divide="ignore"):
            self.sec_int = np.where(self.pole, np.inf, self.width / np.cos(phi))
        self.m = np.arange(self.nlon // 2 + 1) * self.sign
        self._systems = None

    # -- the Fourier side -------------------------------------------------------
    def _to(self, f):
        f = np.asarray(f, dtype=float)
        if self.flip:
            f = f[..., ::-1, :]
        if not np.isfinite(f).all():
            raise ValueError("the wind has missing values: the streamfunction needs them all "
                             "(fill them, or interpolate below the ground first)")
        return np.fft.rfft(f, axis=-1)

    def _back(self, F):
        f = np.fft.irfft(F, n=self.nlon, axis=-1)
        return f[..., ::-1, :] if self.flip else f

    # -- finite volumes in latitude -------------------------------------------
    def _div(self, U, V):
        """The divergence of (U, V) (Fourier coefficients, …, lat, m), cell means."""
        ce = self.cos_e
        Ve = np.zeros(V.shape[:-2] + (V.shape[-2] + 1, V.shape[-1]), dtype=complex)
        Ve[..., 1:-1, :] = (V[..., 1:, :] + V[..., :-1, :]) / 2
        flux = ce[:, None] * Ve
        merid = (flux[..., 1:, :] - flux[..., :-1, :]) / self.area[:, None]
        zonal = 1j * self.m[None, :] * U * (self.width / self.area)[:, None]
        return (merid + zonal) / self.a

    def _systems_for(self):
        """The tridiagonal Laplacian for every wavenumber: (lower, diag, upper), (m, lat)."""
        if self._systems is None:
            phi, n = self.phi, self.phi.size
            g = self.cos_e[1:-1] / (phi[1:] - phi[:-1])            # at inner edges
            lo = np.zeros(n)
            up = np.zeros(n)
            lo[1:] = g / self.area[1:]
            up[:-1] = g / self.area[:-1]
            base = -(lo + up)
            m2 = (self.m.astype(float) ** 2)[:, None]
            with np.errstate(invalid="ignore", over="ignore"):
                zonal = np.where(m2 > 0, m2 * (self.sec_int / self.area)[None, :], 0.0)
            diag = base[None, :] - zonal
            lower = np.broadcast_to(lo, diag.shape).copy()
            upper = np.broadcast_to(up, diag.shape).copy()
            # A cell at a pole: nothing but the zonal mean (m ≠ 0: ψ = 0).
            bad = ~np.isfinite(diag)
            diag[bad], lower[bad], upper[bad] = 1.0, 0.0, 0.0
            self._pole_rows = bad
            # m = 0: defined up to a constant: the first row fixes ψ there.
            diag[0, 0], upper[0, 0] = 1.0, 0.0
            self._systems = (lower, diag, upper)
        return self._systems

    def _solve(self, rhs):
        """∇⁻² of cell means `rhs` (…, lat, m), in units of a²."""
        lower, diag, upper = self._systems_for()
        r = np.moveaxis(rhs, -2, -1).copy()                       # (…, m, lat)
        r[..., self._pole_rows] = 0.0
        # m = 0: the right side must have a zero area mean (it does, up to
        # rounding: the flux form); then the first row is ψ = 0.
        w = self.area / self.area.sum()
        r[..., 0, :] -= (r[..., 0, :] * w).sum(axis=-1, keepdims=True)
        r[..., 0, 0] = 0.0
        x = _thomas(lower, diag, upper, r)
        x[..., 0, :] -= (x[..., 0, :] * w).sum(axis=-1, keepdims=True)
        return np.moveaxis(x, -1, -2)

    def solve(self, u, v) -> Dict[str, np.ndarray]:
        """ψ, χ (m² s⁻¹), the vorticity and divergence (s⁻¹) as discretised,
        and the rotational and divergent winds, each (…, lat, lon)."""
        U, V = self._to(u), self._to(v)
        delta = self._div(U, V)
        # ζ = (a cos φ)⁻¹ [∂v/∂λ − ∂(u cos φ)/∂φ] is the divergence of (v, −u).
        zeta = self._div(V, -U)
        psi = self._solve(zeta) * self.a ** 2
        chi = self._solve(delta) * self.a ** 2
        out = {"psi": psi, "chi": chi, "vorticity": zeta, "divergence": delta}
        # Winds back from ψ and χ (spectral in λ, centred in φ).
        cos = np.cos(self.phi)[:, None]
        cos = np.where(cos < 1e-9, np.inf, cos)              # a pole point: 0, then missing
        dphi = d_index(self.phi, 0)[:, None]

        def d_phi(F):
            return (d_index(F.real, -2) + 1j * d_index(F.imag, -2)) / dphi
        im = 1j * self.m[None, :]
        out["u_rot"] = -d_phi(psi) / self.a
        out["v_rot"] = im * psi / (self.a * cos)
        out["u_div"] = im * chi / (self.a * cos)
        out["v_div"] = d_phi(chi) / self.a
        res = {k: self._back(np.nan_to_num(val)) for k, val in out.items()}
        for k in ("v_rot", "u_div"):
            if self.pole.any():
                rows = np.flatnonzero(self.pole)
                rows = self.phi.size - 1 - rows if self.flip else rows
                res[k][..., rows, :] = np.nan
        return res


def _thomas(lower, diag, upper, rhs):
    """Tridiagonal solves along the last axis: coefficients (m, n), rhs (…, m, n)."""
    n = diag.shape[-1]
    c = np.zeros(diag.shape, dtype=float)
    d = np.zeros(rhs.shape, dtype=complex)
    c[:, 0] = upper[:, 0] / diag[:, 0]
    d[..., 0] = rhs[..., 0] / diag[:, 0]
    for i in range(1, n):
        den = diag[:, i] - lower[:, i] * c[:, i - 1]
        c[:, i] = upper[:, i] / den
        d[..., i] = (rhs[..., i] - lower[:, i] * d[..., i - 1]) / den
    x = np.zeros(rhs.shape, dtype=complex)
    x[..., -1] = d[..., -1]
    for i in range(n - 2, -1, -1):
        x[..., i] = d[..., i] - c[:, i] * x[..., i + 1]
    return x


def geostrophic_streamfunction(phi: np.ndarray, lat_deg, f0_lat: Optional[float] = None,
                               min_lat: float = 10.0) -> np.ndarray:
    """Φ/f (f at each latitude, missing within `min_lat` of the equator) or
    Φ/f0 (f0 at `f0_lat`). `lat_deg` broadcasts with `phi`."""
    if f0_lat is not None:
        f0 = float(coriolis(f0_lat))
        if abs(f0) < 1e-12:
            raise ValueError("f0 at the equator is 0: choose another latitude")
        return phi / f0
    lat = np.asarray(lat_deg, dtype=float)
    f = coriolis(lat)
    f = np.where(np.abs(lat) < min_lat, np.nan, f)
    return phi / f


# ---------------------------------------------------------------------------
# Mass streamfunction
# ---------------------------------------------------------------------------
def mass_streamfunction(v_zonal: np.ndarray, p: np.ndarray, lat_deg, a: float,
                        from_top: bool = True) -> np.ndarray:
    """Ψ (kg s⁻¹) from the zonal-mean v (…, lev, lat) on pressures `p` (Pa):
    integrated from the top (Ψ = 0 at p = 0; above the highest level [v] as
    there), or from the lowest level (Ψ = 0 there). Missing [v] (under the
    ground) adds nothing; Ψ is missing there."""
    p = np.asarray(p, dtype=float)
    order = np.argsort(p)                                  # top first
    v = np.take(np.asarray(v_zonal, dtype=float), order, axis=-2)
    ps = p[order]
    missing = ~np.isfinite(v)
    vz = np.where(missing, 0.0, v)
    layer = (vz[..., 1:, :] + vz[..., :-1, :]) / 2 * np.diff(ps)[:, None]
    cum = np.concatenate([vz[..., :1, :] * ps[0], layer], axis=-2)
    cum = np.cumsum(cum, axis=-2)
    if not from_top:
        cum = cum - cum[..., -1:, :]
    factor = 2 * np.pi * a * np.cos(np.radians(np.asarray(lat_deg, dtype=float))) / G
    out = cum * factor
    out[missing] = np.nan
    back = np.argsort(order)
    return np.take(out, back, axis=-2)


# ---------------------------------------------------------------------------
# Eliassen–Palm flux
# ---------------------------------------------------------------------------
def zonal_eddies(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """[x′y′]: the zonal mean (last axis) of the product of departures from
    the zonal means, missing values left out."""
    xd = x - np.nanmean(x, axis=-1, keepdims=True)
    yd = y - np.nanmean(y, axis=-1, keepdims=True)
    with np.errstate(invalid="ignore"):
        return np.nanmean(xd * yd, axis=-1)


def potential_temperature(t: np.ndarray, p: np.ndarray, axis: int = -3) -> np.ndarray:
    shape = [1] * t.ndim
    shape[axis] = -1
    return t * (P0 / np.asarray(p, dtype=float).reshape(shape)) ** KAPPA


def ep_flux(u, v, t, p, lat_deg, a: float, omega=None, form: str = "full"
            ) -> Dict[str, np.ndarray]:
    """The Eliassen–Palm flux of (u, v, T[, ω]) each (…, lev, lat, lon) on
    pressures `p` (Pa): F_φ, F_p, ∇·F and the acceleration (…, lev, lat)."""
    import warnings
    p = np.asarray(p, dtype=float)
    if p.size < 3:
        raise ValueError("the Eliassen–Palm flux needs three pressure levels or more")
    phi = np.radians(np.asarray(lat_deg, dtype=float))
    cos = np.cos(phi)
    cos_ok = np.where(np.abs(cos) < 1e-6, np.nan, cos)
    theta = potential_temperature(t, p)
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        ubar = np.nanmean(u, axis=-1)
        thbar = np.nanmean(theta, axis=-1)
        uv = zonal_eddies(u, v)
        vth = zonal_eddies(v, theta)
        uw = zonal_eddies(u, omega) if omega is not None else None
    dp = d_index(p, 0)[:, None]                               # per level index
    th_p = d_index(thbar, -2) / dp
    th_p = np.where(np.abs(th_p) < 1e-12, np.nan, th_p)
    f = 2 * OMEGA * np.sin(phi)
    acos = a * cos_ok
    if form == "qg":
        fphi = -acos * uv
        fp = acos * f * vth / th_p
    else:
        u_p = d_index(ubar, -2) / dp
        dphi = d_index(phi, 0)
        rel = d_index(ubar * cos, -1) / dphi / acos
        fphi = acos * (u_p * vth / th_p - uv)
        fp = acos * ((f - rel) * vth / th_p - (uw if uw is not None else 0.0))
    dphi = d_index(phi, 0)
    div = d_index(fphi * cos_ok, -1) / dphi / acos + d_index(fp, -2) / dp
    accel = div / acos
    # Arrows for a latitude (°) – pressure (hPa) plot (Jucker 2021).
    arrow_x = np.degrees(1.0) * fphi * cos_ok
    arrow_y = acos * fp / 100.0
    return {"fphi": fphi, "fp": fp, "div": div, "accel": accel, "ubar": ubar,
            "uv": uv, "vtheta": vth, "arrow_x": arrow_x, "arrow_y": arrow_y}


# ---------------------------------------------------------------------------
# Plumb and Takaya–Nakamura fluxes
# ---------------------------------------------------------------------------
def log_height(p, p0: float = P0, h: float = SCALE_HEIGHT) -> np.ndarray:
    return -h * np.log(np.asarray(p, dtype=float) / p0)


def buoyancy_frequency2(phi_basic: np.ndarray, p: np.ndarray, weights: np.ndarray,
                        h: float = SCALE_HEIGHT) -> np.ndarray:
    """N²(p) (s⁻²) of the area-mean temperature of the basic-state
    geopotential (lev, lat, lon), T = −(p/R) ∂Φ/∂p = −(1/R) ∂Φ/∂ln p."""
    p = np.asarray(p, dtype=float)
    if p.size < 3:
        raise ValueError("N² needs three pressure levels or more")
    # T = −(1/R) ∂Φ/∂ln p: differences in ln p (exact for an isothermal layer).
    dlnp = d_index(np.log(p), 0)[:, None, None]
    temp = -d_index(phi_basic, -3) / dlnp / R_D
    w = np.broadcast_to(weights, temp.shape)
    ok = np.isfinite(temp)
    tbar = np.where(ok, temp * w, 0).sum(axis=(1, 2)) / np.where(ok, w, 0).sum(axis=(1, 2))
    z = log_height(p, h=h)
    n2 = (R_D / h) * (d_index(tbar, 0) / d_index(z, 0) + KAPPA * tbar / h)
    return np.clip(n2, 1e-6, None)


def wave_activity_flux(psi: np.ndarray, sph: Sphere, p: Optional[np.ndarray],
                       n2: Optional[np.ndarray], basic_u=None, basic_v=None,
                       p0: float = P0, h: float = SCALE_HEIGHT) -> Dict[str, np.ndarray]:
    """W (Takaya–Nakamura, with basic_u/basic_v) or F (Plumb, without) of
    ψ′ (…, lev, lat, lon) on pressures `p` (Pa; None: one level, no vertical
    part), with N²(lev). Returns fx, fy, fz (z missing with one level) and
    the horizontal and full divergences."""
    a = sph.a
    cos = sph.cos
    lat = sph.lat[:, None]
    f = coriolis(lat)
    pl = psi
    x = sph.d_lam(pl)
    y = sph.d_phi(pl)
    xx = sph.d_lam(x)
    xy = sph.d_phi(x)
    yy = sph.d_phi(y)
    three = p is not None and np.size(p) >= 3 and pl.ndim >= 3
    if three:
        z = log_height(p, p0, h)
        dz = d_index(z, 0)[:, None, None]
        zd = d_index(pl, -3) / dz
        xz = d_index(x, -3) / dz
        yz = d_index(y, -3) / dz
        pfac = (np.asarray(p, dtype=float) / p0)[:, None, None]
        n2b = np.asarray(n2, dtype=float)[:, None, None]
    elif p is None:
        pfac = 1.0
    elif np.size(p) == 1:                                       # one level
        pfac = float(np.ravel(p)[0]) / p0
    else:
        pfac = (np.asarray(p, dtype=float) / p0)[:, None, None]
    ex = x * x - pl * xx
    exy = x * y - pl * xy
    ey = y * y - pl * yy
    if basic_u is None:                                         # Plumb
        fx = pfac * cos * ex / (2 * a * a * cos * cos)
        fy = pfac * cos * exy / (2 * a * a * cos)
        fz = (pfac * cos * f * f / (2 * n2b * a * cos) * (x * zd - pl * xz)) if three \
            else np.full(pl.shape, np.nan)
    else:
        U, V = basic_u, basic_v
        speed = np.hypot(U, V)
        speed = np.where(speed < 1e-6, np.nan, speed)
        k = pfac * cos / (2 * speed)
        fx = k * (U * ex / (a * a * cos * cos) + V * exy / (a * a * cos))
        fy = k * (U * exy / (a * a * cos) + V * ey / (a * a))
        if three:
            fz = k * f * f / n2b * (U * (x * zd - pl * xz) / (a * cos)
                                    + V * (y * zd - pl * yz) / a)
        else:
            fz = np.full(pl.shape, np.nan)
    div_h = sph.divergence(fx, fy)
    out = {"fx": fx, "fy": fy, "fz": fz, "div_h": div_h}
    if three:
        out["div"] = div_h + d_index(fz, -3) / dz
    return out


# ---------------------------------------------------------------------------
# Options
# ---------------------------------------------------------------------------
@dataclass
class DynOptions:
    # streamfunction
    source: str = "wind"            # wind (ψ, χ) | geopotential (geostrophic ψ)
    winds: bool = False             # also the rotational and divergent winds
    f_kind: str = "local"           # local f | constant f0
    f0_lat: float = 45.0
    min_lat: float = 10.0
    height: str = "auto"            # auto | geopotential | height
    # mass streamfunction
    integrate: str = "top"          # top | bottom
    # EP flux
    form: str = "full"              # full | qg
    # 3-D fluxes
    flux: str = "tn"                # tn | plumb
    of: str = "each"                # each step | mean (of the steps)
    basic: str = "monthly"          # monthly | mean (the basic state, TN)
    min_u: float = 5.0              # TN: masked where U is less (m/s)
    scale_height: float = SCALE_HEIGHT
    map_level: float = 250.0        # hPa, the maps shown
    level_hpa: float = 250.0        # one level without a level axis
    radius_km: float = EARTH_RADIUS_KM
    # companion fields (names in the file, or datasets)
    u_name: str = ""
    v_name: str = ""
    t_name: str = ""
    w_name: str = ""

    @classmethod
    def from_dict(cls, values) -> "DynOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.source = o.source if o.source in ("wind", "geopotential") else "wind"
        o.f_kind = o.f_kind if o.f_kind in ("local", "constant") else "local"
        o.height = o.height if o.height in ("auto", "geopotential", "height") else "auto"
        o.integrate = o.integrate if o.integrate in ("top", "bottom") else "top"
        o.form = o.form if o.form in ("full", "qg") else "full"
        o.flux = o.flux if o.flux in ("tn", "plumb") else "tn"
        o.of = o.of if o.of in ("each", "mean") else "each"
        o.basic = o.basic if o.basic in ("monthly", "mean") else "monthly"
        for k in ("f0_lat", "min_lat", "min_u", "scale_height", "map_level", "level_hpa",
                  "radius_km"):
            setattr(o, k, float(getattr(o, k)))
        if not o.radius_km > 0:
            raise ValueError("the radius must be more than 0 km")
        if not o.scale_height > 0:
            raise ValueError("the scale height must be more than 0 m")
        return o

    @property
    def radius(self) -> float:
        return self.radius_km * 1000.0


# ---------------------------------------------------------------------------
# xarray out: the fields as read (time, level, latitude, longitude roles)
# ---------------------------------------------------------------------------
@dataclass
class Grid:
    """The coordinates of the fields as read: values are (time, [level,] lat, lon)."""
    lat: np.ndarray
    lon: np.ndarray
    lat_dim: str
    lon_dim: str
    time_dim: str = ""
    times: Any = None                  # (values, attrs) or None
    lev_dim: str = ""
    lev: Any = None                    # (raw values, attrs) or None
    p: Optional[np.ndarray] = None     # Pa, on lev (or one value: a single level)
    lat_attrs: Dict[str, Any] = None
    lon_attrs: Dict[str, Any] = None

    @property
    def has_time(self) -> bool:
        return bool(self.time_dim) and self.times is not None

    def dims(self, roles: str) -> Tuple[str, ...]:
        """Dimension names for roles "tzyx" (time, level, latitude, longitude)."""
        names = {"t": self.time_dim, "z": self.lev_dim, "y": self.lat_dim, "x": self.lon_dim}
        return tuple(names[r] for r in roles if names[r] and (r != "t" or self.has_time))

    def coords(self, roles: str) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        if "t" in roles and self.has_time:
            out[self.time_dim] = (self.time_dim, self.times[0], self.times[1])
        if "z" in roles and self.lev_dim and self.lev is not None:
            out[self.lev_dim] = (self.lev_dim, self.lev[0], self.lev[1])
        if "y" in roles:
            out[self.lat_dim] = (self.lat_dim, self.lat, self.lat_attrs or
                                 {"units": "degrees_north", "standard_name": "latitude"})
        if "x" in roles:
            out[self.lon_dim] = (self.lon_dim, self.lon, self.lon_attrs or
                                 {"units": "degrees_east", "standard_name": "longitude"})
        return out


def _dataset(xr, grid: Grid, data: Dict[str, Tuple[str, np.ndarray, Dict]], attrs):
    """`data`: {name: (roles, values with a time axis first, attrs)}."""
    vars_ = {}
    coords: Dict[str, Any] = {}
    for name, (roles, values, a) in data.items():
        v = values if grid.has_time or "t" not in roles else values[0]
        vars_[name] = (grid.dims(roles), v, a)
        coords.update(grid.coords(roles))
    return xr.Dataset(vars_, coords=coords, attrs=attrs)


def _mean(x: np.ndarray) -> np.ndarray:
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        return np.nanmean(x, axis=0)


def _level_index(grid: Grid, hpa: float) -> int:
    if grid.p is None or np.size(grid.p) <= 1:
        return 0
    return int(np.nanargmin(np.abs(np.asarray(grid.p) / 100.0 - hpa)))


def _robust(x: np.ndarray, q: float = 98.0) -> Tuple[Optional[float], Optional[float]]:
    """± the q-th percentile of |x|: a colour range a few extreme points
    (next to the top level, say) don't take over."""
    finite = np.abs(x[np.isfinite(x)])
    if not finite.size:
        return None, None
    lim = float(np.percentile(finite, q)) or float(finite.max()) or 1.0
    return -lim, lim


def _steps_text(n: int) -> str:
    return "the step" if n == 1 else f"the mean of the {n} steps"


def _attrs(title: str, how: str, refs: str, opts, summary: str, source: str):
    return {"title": title, "source": source,
            "history": f"Climate Analysis (Plot Studio): {how}",
            "references": refs,
            "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()
                                  if not k.endswith("_name") or v),
            "summary": summary}


def run_streamfunction(grid: Grid, opts: DynOptions, u=None, v=None, phi=None,
                       phi_units: str = "", label: str = "", source: str = "", xr=None,
                       progress=None):
    """ψ and χ of (u, v), or the geostrophic ψ of geopotential `phi`; each
    (time, …, lat, lon). Returns (Dataset, FieldsResult)."""
    from esdtools.tools.analysis.compute import fields as F
    from esdtools.tools.analysis.compute.progress import QUIET
    progress = progress or QUIET
    if xr is None:
        import xarray as xr
    roles = "t" + ("z" if grid.lev_dim else "") + "yx"
    lo, la = np.meshgrid(grid.lon, grid.lat)
    plots: List[Any] = []
    data: Dict[str, Tuple[str, np.ndarray, Dict]] = {}
    show = (slice(None),) + ((_level_index(grid, opts.map_level),) if grid.lev_dim else ())
    where = (f" at {np.asarray(grid.p)[show[1]] / 100:g} hPa" if grid.lev_dim and
             grid.p is not None and np.size(grid.p) > 1 else "")
    n = (u if u is not None else phi).shape[0]
    if opts.source == "wind":
        progress.set(0.3, "The streamfunction and velocity potential")
        solver = HelmholtzSolver(grid.lat, grid.lon, opts.radius)
        r = solver.solve(u, v)
        data["psi"] = (roles, r["psi"], {"long_name": "Streamfunction", "units": "m2 s-1",
                                         "standard_name": "atmosphere_horizontal_streamfunction"})
        data["chi"] = (roles, r["chi"], {"long_name": "Velocity potential", "units": "m2 s-1",
                                         "standard_name": "atmosphere_horizontal_velocity_potential"})
        if opts.winds:
            for k, text in (("u_rot", "Rotational wind, eastward"),
                            ("v_rot", "Rotational wind, northward"),
                            ("u_div", "Divergent wind, eastward"),
                            ("v_div", "Divergent wind, northward")):
                data[k] = (roles, r[k], {"long_name": text, "units": "m s-1"})
        for key, text in (("psi", "Streamfunction ψ"), ("chi", "Velocity potential χ")):
            m = _mean(data[key][1][show])
            arrows = None
            if key == "chi":
                arrows = (_mean(r["u_div"][show]), _mean(r["v_div"][show]))
            plots.append(F.Plot(f"{text}{where}" + (", divergent wind" if arrows else "")
                                + f"\n({_steps_text(n)})",
                                "map", m / 1e6, label="10⁶ m² s⁻¹", diverging=True, lon=lo,
                                lat=la, arrows=arrows))
        # How well (u, v) is split: what's left over (missing values aside).
        rest = np.sqrt(np.nanmean((r["u_rot"] + r["u_div"] - u) ** 2
                                  + (r["v_rot"] + r["v_div"] - v) ** 2))
        size = np.sqrt(np.nanmean(u ** 2 + v ** 2))
        summary = (f"Streamfunction and velocity potential of {label} on a global "
                   f"{grid.lat.size} × {grid.lon.size} grid, a = {opts.radius_km:g} km; "
                   f"rms ψ {F.fmt(np.sqrt(np.nanmean(r['psi'] ** 2)), 3)} m² s⁻¹, rms χ "
                   f"{F.fmt(np.sqrt(np.nanmean(r['chi'] ** 2)), 3)} m² s⁻¹; the rotational "
                   f"and divergent winds give back the wind to {F.fmt(100 * rest / size, 2)}% "
                   "(rms)")
        how = ("ψ and χ by inverting ∇²ψ = ζ, ∇²χ = δ: Fourier modes in longitude, finite "
               "volumes in latitude")
        refs = ("Holton & Hakim (2013), An Introduction to Dynamic Meteorology, §11.2; "
                "written for Plot Studio (no code borrowed)")
        title = f"Streamfunction and velocity potential of {label}"
    else:
        progress.set(0.3, "The geostrophic streamfunction")
        geo, kind = geopotential(phi, phi_units, opts.height)
        lat = grid.lat[:, None]
        if opts.f_kind == "constant":
            psi = geostrophic_streamfunction(geo, lat, f0_lat=opts.f0_lat)
            fdesc = f"f0 = 2Ω sin({opts.f0_lat:g}°)"
        else:
            psi = geostrophic_streamfunction(geo, lat, min_lat=opts.min_lat)
            fdesc = f"f = 2Ω sin φ (missing within {opts.min_lat:g}° of the equator)"
        data["psi_g"] = (roles, psi, {"long_name": "Geostrophic streamfunction",
                                      "units": "m2 s-1", "comment": f"Φ/f, {fdesc}"})
        plots.append(F.Plot(f"Geostrophic streamfunction{where}\n({_steps_text(n)})", "map",
                            _mean(psi[show]) / 1e6, label="10⁶ m² s⁻¹", diverging=True,
                            lon=lo, lat=la))
        summary = (f"Geostrophic streamfunction Φ/f of {label} ({kind}), {fdesc}; rms "
                   f"{F.fmt(np.sqrt(np.nanmean(psi ** 2)), 3)} m² s⁻¹")
        how = "geostrophic streamfunction Φ/f"
        refs = "Holton & Hakim (2013), §6.2"
        title = f"Geostrophic streamfunction of {label}"
    ds = _dataset(xr, grid, data, _attrs(title, how, refs, opts, summary, source))
    progress.set(1.0, "Done")
    return ds, F.FieldsResult(plots, None, None, summary)


def run_mass_streamfunction(grid: Grid, opts: DynOptions, v: np.ndarray, label: str = "",
                            source: str = "", xr=None, progress=None):
    """Ψ (time, lev, lat) of the meridional wind v (time, lev, lat, lon)."""
    import warnings
    from esdtools.tools.analysis.compute import fields as F
    from esdtools.tools.analysis.compute.progress import QUIET
    progress = progress or QUIET
    if xr is None:
        import xarray as xr
    if not grid.lev_dim or grid.p is None or np.size(grid.p) < 2:
        raise ValueError("the mass streamfunction needs v on pressure levels (two or more)")
    progress.set(0.3, "The zonal mean")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        vbar = np.nanmean(v, axis=-1)
    psi = mass_streamfunction(vbar, grid.p, grid.lat[None, :], opts.radius,
                              from_top=opts.integrate == "top")
    data = {"mpsi": ("tzy", psi, {"long_name": "Mass streamfunction", "units": "kg s-1",
                                  "comment": "2π a cos φ / g ∫ [v] dp from the "
                                             + ("top" if opts.integrate == "top" else
                                                "lowest level")
                                             + "; positive: clockwise with the north to the "
                                             "right (northward above, southward below)"}),
            "v_zonal_mean": ("tzy", vbar, {"long_name": "Zonal-mean northward wind",
                                           "units": "m s-1"})}
    n = v.shape[0]
    hpa = np.asarray(grid.p) / 100.0
    m = _mean(psi)
    plots = [F.Plot(f"Mass streamfunction\n({_steps_text(n)})", "section", m / 1e10,
                    label="10¹⁰ kg s⁻¹", diverging=True, x=grid.lat, y=hpa,
                    x_title="Latitude (°)", y_title="Pressure (hPa)")]
    regional = not is_periodic(grid.lon)
    lim = np.nanmax(np.abs(m)) if np.isfinite(m).any() else np.nan
    summary = (f"Mass streamfunction of {label}, integrated from the "
               f"{'top' if opts.integrate == 'top' else 'lowest level'}; largest |Ψ| of "
               f"{_steps_text(n)}: {F.fmt(lim / 1e10, 3)} × 10¹⁰ kg s⁻¹")
    if regional:
        summary += ("; the longitudes don't go all the way round: [v] is the mean over the "
                    "region's longitudes (a regional overturning, not a streamfunction)")
    attrs = _attrs(f"Mass streamfunction of {label}", "mass streamfunction",
                   "Peixoto & Oort (1992), Physics of Climate, eq. 7.19", opts, summary, source)
    ds = _dataset(xr, grid, data, attrs)
    progress.set(1.0, "Done")
    return ds, F.FieldsResult(plots, None, None, summary)


def run_ep_flux(grid: Grid, opts: DynOptions, u, v, t, omega=None, label: str = "",
                source: str = "", xr=None, progress=None):
    from esdtools.tools.analysis.compute import fields as F
    from esdtools.tools.analysis.compute.progress import QUIET
    progress = progress or QUIET
    if xr is None:
        import xarray as xr
    if not grid.lev_dim or grid.p is None or np.size(grid.p) < 3:
        raise ValueError("the Eliassen–Palm flux needs the fields on three pressure levels "
                         "or more")
    progress.set(0.3, "Eddy fluxes")
    r = ep_flux(u, v, t, grid.p, grid.lat, opts.radius, omega=omega, form=opts.form)
    data = {
        "ep_fphi": ("tzy", r["fphi"], {"long_name": "Eliassen–Palm flux, northward part",
                                       "units": "m3 s-2"}),
        "ep_fp": ("tzy", r["fp"], {"long_name": "Eliassen–Palm flux, pressure part "
                                                "(positive downward)", "units": "m2 s-2 Pa"}),
        "ep_div": ("tzy", r["div"], {"long_name": "Eliassen–Palm flux divergence",
                                     "units": "m2 s-2"}),
        "ep_accel": ("tzy", r["accel"] * DAY, {
            "long_name": "Zonal-wind acceleration by the EP flux divergence, ∇·F/(a cos φ)",
            "units": "m s-1 day-1"}),
        "u_zonal_mean": ("tzy", r["ubar"], {"long_name": "Zonal-mean eastward wind",
                                            "units": "m s-1"}),
        "uv_eddy": ("tzy", r["uv"], {"long_name": "Eddy momentum flux [u′v′]",
                                     "units": "m2 s-2"}),
        "vtheta_eddy": ("tzy", r["vtheta"], {"long_name": "Eddy heat flux [v′θ′]",
                                             "units": "K m s-1"}),
    }
    n = u.shape[0]
    hpa = np.asarray(grid.p) / 100.0
    acc = _mean(r["accel"] * DAY)
    ax, ay = _mean(r["arrow_x"]), _mean(r["arrow_y"])
    lo, hi = _robust(acc)
    plots = [F.Plot(f"EP flux and ∇·F/(a cos φ)\n({_steps_text(n)})", "section", acc,
                    label="m s⁻¹ day⁻¹", diverging=True, x=grid.lat, y=hpa,
                    x_title="Latitude (°)", y_title="Pressure (hPa)", arrows=(ax, ay),
                    arrow_angles="xy", vmin=lo, vmax=hi),
             F.Plot(f"Zonal-mean eastward wind\n({_steps_text(n)})", "section",
                    _mean(r["ubar"]), label="m s⁻¹", diverging=True, x=grid.lat, y=hpa,
                    x_title="Latitude (°)", y_title="Pressure (hPa)")]
    notes = []
    if opts.form == "full" and omega is None:
        notes.append("no ω: the [u′ω′] term left out")
    if not is_periodic(grid.lon):
        notes.append("the longitudes don't go all the way round: the eddies are departures "
                     "from the region's mean")
    form = "primitive-equation" if opts.form == "full" else "quasi-geostrophic"
    summary = (f"Eliassen–Palm flux ({form}) of {label}; largest |acceleration| of "
               f"{_steps_text(n)}: {F.fmt(np.nanmax(np.abs(acc)), 3)} m s⁻¹ day⁻¹")
    if notes:
        summary += "; " + "; ".join(notes)
    refs = ("Edmon, Hoskins & McIntyre (1980), J. Atmos. Sci. 37, 2600–2616; Andrews, Holton "
            "& Leovy (1987), Middle Atmosphere Dynamics, §3.5; arrows: Jucker (2021), Atmos. "
            "Sci. Lett. 22, e1020")
    ds = _dataset(xr, grid, data, _attrs(f"Eliassen–Palm flux of {label}", f"EP flux, {form}",
                                         refs, opts, summary, source))
    progress.set(1.0, "Done")
    return ds, F.FieldsResult(plots, None, None, summary)


def monthly_climatology(x: np.ndarray, months: Optional[np.ndarray]) -> np.ndarray:
    """Each step's calendar month's mean (the time mean when months is None)."""
    if months is None:
        return np.broadcast_to(_mean(x), x.shape)
    out = np.empty_like(x)
    for mth in np.unique(months):
        sel = months == mth
        out[sel] = _mean(x[sel])
    return out


def run_wave_activity(grid: Grid, opts: DynOptions, phi, phi_units: str = "", u=None, v=None,
                      months: Optional[np.ndarray] = None, label: str = "",
                      source: str = "", xr=None, progress=None):
    """The Plumb or Takaya–Nakamura flux of geopotential `phi` (time, lev, lat, lon)
    (TN: with the basic flow from u, v)."""
    from esdtools.tools.analysis.compute import fields as F
    from esdtools.tools.analysis.compute.progress import QUIET
    progress = progress or QUIET
    if xr is None:
        import xarray as xr
    geo, kind = geopotential(phi, phi_units, opts.height)
    sph = Sphere(grid.lat, grid.lon, opts.radius)
    has_lev = bool(grid.lev_dim)
    p = None if grid.p is None else np.asarray(grid.p, dtype=float)
    three = has_lev and p is not None and p.size >= 3
    lat = grid.lat[:, None]
    f = coriolis(lat)
    f = np.where(np.abs(lat) < opts.min_lat, np.nan, f)
    notes: List[str] = []
    progress.set(0.2, "The basic state")
    if opts.flux == "plumb":
        field = geo if opts.of == "each" else _mean(geo)[None]
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)
            anom = field - np.nanmean(field, axis=-1, keepdims=True)
        basic_geo = _mean(geo)
        bu = bv = None
        if not sph.periodic:
            notes.append("the longitudes don't go all the way round: ψ′ is the departure "
                         "from the region's mean")
    else:
        if u is None or v is None:
            raise ValueError("the Takaya–Nakamura flux needs the wind (u and v) for its "
                             "basic flow")
        use_months = months if opts.basic == "monthly" else None
        if opts.basic == "monthly" and months is None:
            notes.append("the dates aren't known: the basic state is the time mean")
        clim_geo = monthly_climatology(geo, use_months)
        bu_all = monthly_climatology(u, use_months)
        bv_all = monthly_climatology(v, use_months)
        anom = geo - clim_geo
        basic_geo = _mean(geo)
        if opts.of == "mean":
            anom = _mean(anom)[None]
            bu_all, bv_all = _mean(bu_all)[None], _mean(bv_all)[None]
        bu, bv = bu_all, bv_all
    psi = anom / f
    n2 = None
    if three:
        w = np.cos(np.radians(grid.lat))[:, None] * np.ones((1, grid.lon.size))
        n2 = buoyancy_frequency2(basic_geo, p, w, opts.scale_height)
    progress.set(0.5, "The flux")
    r = wave_activity_flux(psi, sph, p, n2,
                           basic_u=bu, basic_v=bv, h=opts.scale_height)
    if opts.flux == "tn":
        mask = ~(bu >= opts.min_u)
        for k in r:
            r[k] = np.where(mask, np.nan, r[k])
        notes.append(f"missing where the basic eastward wind is under {opts.min_u:g} m s⁻¹")
    name = "Takaya–Nakamura" if opts.flux == "tn" else "Plumb"
    roles = "t" + ("z" if has_lev else "") + "yx"
    data = {
        "fx": (roles, r["fx"], {"long_name": f"{name} flux, eastward part", "units": "m2 s-2"}),
        "fy": (roles, r["fy"], {"long_name": f"{name} flux, northward part",
                                "units": "m2 s-2"}),
        "div_h": (roles, r["div_h"], {"long_name": f"{name} flux, horizontal divergence",
                                      "units": "m s-2"}),
        "psi_prime": (roles, psi, {"long_name": "ψ′ = Φ′/f (the waves' streamfunction)",
                                   "units": "m2 s-1"}),
    }
    if three:
        data["fz"] = (roles, r["fz"], {"long_name": f"{name} flux, upward part "
                                                    "(log-pressure height)",
                                       "units": "m2 s-2"})
        data["div"] = (roles, r["div"], {"long_name": f"{name} flux, full (3-D) divergence",
                                         "units": "m s-2"})
        data["n2"] = ("z", n2, {"long_name": "Buoyancy frequency squared (basic state, area "
                                             "mean)", "units": "s-2"})
    ntime = psi.shape[0]
    if opts.of == "mean":
        # One step: the time axis kept with the first date.
        grid = Grid(**{**vars(grid), "times": None if grid.times is None else
                       (np.asarray(grid.times[0])[:1], grid.times[1])})
    k = _level_index(grid, opts.map_level)
    sel = (slice(None), k) if has_lev else (slice(None),)
    where = (f" at {p[k] / 100:g} hPa" if has_lev and p is not None and p.size > 1 else "")
    lo, la = np.meshgrid(grid.lon, grid.lat)
    steps = _steps_text(ntime) if opts.of == "each" else (
        "the mean anomaly" if opts.flux == "tn" else "the time-mean field")
    def shown(x, scale):
        m = _mean(x[sel]) * scale
        a_, b_ = _robust(m)
        return dict(values=m, vmin=a_, vmax=b_)
    plots = [F.Plot(f"{name} flux{where}, horizontal divergence\n({steps})", "map",
                    label="10⁻⁶ m s⁻²", diverging=True, lon=lo, lat=la,
                    arrows=(_mean(r["fx"][sel]), _mean(r["fy"][sel])),
                    **shown(r["div_h"], 1e6))]
    if three:
        plots.append(F.Plot(f"{name} flux{where}, upward part\n({steps})", "map",
                            label="10⁻³ m² s⁻²", diverging=True, lon=lo, lat=la,
                            **shown(r["fz"], 1e3)))
        plots.append(F.Plot(f"{name} flux{where}, full divergence\n({steps})", "map",
                            label="10⁻⁶ m s⁻²", diverging=True, lon=lo, lat=la,
                            **shown(r["div"], 1e6)))
    else:
        notes.append("one level: the horizontal flux and divergence only")
    size = np.sqrt(_mean((r["fx"][sel] ** 2 + r["fy"][sel] ** 2).reshape(-1)))
    summary = (f"{name} wave-activity flux of {label} ({kind}); ψ′ = Φ′/f, missing within "
               f"{opts.min_lat:g}° of the equator; rms |F_h|{where}: {F.fmt(size, 3)} m² s⁻²")
    if notes:
        summary += "; " + "; ".join(notes)
    refs = ("Takaya & Nakamura (2001), J. Atmos. Sci. 58, 608–627, eq. 38"
            if opts.flux == "tn" else "Plumb (1985), J. Atmos. Sci. 42, 217–229, eq. 5.7")
    ds = _dataset(xr, grid, data, _attrs(f"{name} flux of {label}", f"{name} flux", refs,
                                         opts, summary, source))
    progress.set(1.0, "Done")
    return ds, F.FieldsResult(plots, None, None, summary)
