"""
filtering.py

Time filtering of a field at every point, or of its area mean (no Qt):
low-pass, high-pass, band-pass and band-stop with

    Butterworth     scipy.signal.butter (second-order sections), run forward
                    and backward (zero phase, twice the order) or forward only
    Lanczos         Duchon, C. E., 1979: Lanczos filtering in one and two
                    dimensions. J. Appl. Meteor., 18, 1016–1022,
                    https://doi.org/10.1175/1520-0450(1979)018<1016:LFIOAT>2.0.CO;2
                    (weights: eq. 21; the sigma factor damps Gibbs ringing)
    running mean    a box as long as the cutoff period (its first zero there)
    FFT             the Fourier coefficients outside the band set to zero
    Savitzky–Golay  a local polynomial fit; the window from the cutoff by
                    Schafer, R. W., 2011: What is a Savitzky–Golay filter?
                    IEEE Signal Processing Magazine, 28(4), 111–117,
                    https://doi.org/10.1109/MSP.2011.941097 (eq. 11)

The low-pass filters give the others: high-pass = x − low-pass, band-pass =
the difference of two low-passes, band-stop = x − band-pass (Butterworth is
designed as each kind directly). Periods are in steps, days, months or years
(from the dates). The ends: the series reflected about its first and last
values for the filter, then kept, left missing or trimmed where the filter
reaches past them (found from its impulse response). Gaps inside a series are
filled by linear interpolation for the filter and missing again after.

The filters are written for Plot Studio from the references above, with
scipy.signal's butter, sosfiltfilt, savgol_coeffs and oaconvolve.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import numpy as np

from esdtools.tools.analysis.compute import fields as F
from esdtools.tools.analysis.compute.progress import QUIET, read_values

KINDS = ("lowpass", "highpass", "bandpass", "bandstop")
METHODS = ("butterworth", "lanczos", "running", "fft", "savgol")
UNITS = ("steps", "days", "months", "years")
#: Steps whose filter weight is below this share of the largest are "unaffected".
IMPULSE_TAIL = 0.01
#: Columns filtered at a time (memory).
CHUNK = 20000


@dataclass
class FilterOptions:
    kind: str = "lowpass"
    method: str = "butterworth"
    units: str = "years"
    cutoff: float = 8.0            # low-pass and high-pass
    short: float = 2.0             # band: its short end
    long: float = 8.0              # band: its long end
    order: int = 4                 # Butterworth
    weights: int = 121             # Lanczos
    polyorder: int = 2             # Savitzky–Golay
    zero_phase: bool = True
    edges: str = "reflect"         # reflect | nan | trim
    deseason: bool = True
    of: str = "field"              # field | mean
    area_weight: bool = True

    @classmethod
    def from_dict(cls, values) -> "FilterOptions":
        known = {k: v for k, v in (values or {}).items() if k in cls.__dataclass_fields__}
        o = cls(**known)
        o.kind = o.kind if o.kind in KINDS else "lowpass"
        o.method = o.method if o.method in METHODS else "butterworth"
        o.units = o.units if o.units in UNITS else "years"
        o.edges = o.edges if o.edges in ("reflect", "nan", "trim") else "reflect"
        o.of = o.of if o.of in ("field", "mean") else "field"
        o.cutoff, o.short, o.long = float(o.cutoff), float(o.short), float(o.long)
        o.order, o.weights, o.polyorder = int(o.order), int(o.weights), int(o.polyorder)
        return o

    def periods(self) -> Tuple[float, float]:
        """(short, long) ends in the chosen units; one is inf or 0 for low/high-pass."""
        if self.kind == "lowpass":
            return self.cutoff, np.inf
        if self.kind == "highpass":
            return 0.0, self.cutoff
        return self.short, self.long


# ---------------------------------------------------------------------------
# Time steps
# ---------------------------------------------------------------------------
def step_years(cal: Optional[F.Calendar], n: int) -> Tuple[float, str]:
    """The typical step in years (from the dates), and a note when guessed."""
    if cal is None or n < 2:
        return 1.0, "the dates aren't known: periods in steps"
    t = cal.years + (cal.months - 1) / 12.0 + (cal.days - 1) / 365.25
    d = np.diff(t)
    d = d[d > 0]
    if not d.size:
        return 1.0, "the dates don't advance: periods in steps"
    return float(np.median(d)), ""


def to_steps(period: float, units: str, dt_years: float) -> float:
    """A period in `units` as a number of steps."""
    if units == "steps" or not np.isfinite(period) or period == 0:
        return float(period)
    years = {"days": period / 365.25, "months": period / 12.0, "years": period}[units]
    return years / dt_years


def step_name(dt_years: float) -> str:
    if abs(dt_years - 1 / 12) < 0.02:
        return "month"
    if abs(dt_years - 1) < 0.05:
        return "year"
    if abs(dt_years * 365.25 - 1) < 0.1:
        return "day"
    if abs(dt_years - 0.25) < 0.03:
        return "season"
    return f"{dt_years * 365.25:.3g} days"


# ---------------------------------------------------------------------------
# The filters (along the first axis)
# ---------------------------------------------------------------------------
def lanczos_weights(fc: float, n: int) -> np.ndarray:
    """Low-pass Lanczos weights for cutoff `fc` (cycles per step), `n` of
    them (odd). Duchon (1979), eq. 21: w_k = 2fc·sinc(2fc·k) · σ_k with the
    sigma factor σ_k = sinc(k / (half + 1))."""
    n = int(n) | 1
    half = (n - 1) // 2
    k = np.arange(-half, half + 1, dtype=float)
    return 2 * fc * np.sinc(2 * fc * k) * np.sinc(k / (half + 1))


def savgol_weights(window: int, polyorder: int) -> np.ndarray:
    """Savitzky–Golay smoothing weights: the value at the centre of a
    least-squares polynomial of `polyorder` over `window` steps (odd).
    Borrowed: scipy.signal.savgol_coeffs."""
    from scipy.signal import savgol_coeffs
    return savgol_coeffs(int(window) | 1, int(polyorder))


def savgol_window(fc: float, polyorder: int) -> int:
    """The window (odd, steps) whose −3 dB cutoff is about `fc` (cycles per
    step): Schafer (2011), eq. 11, fc ≈ (N + 1) / (3.2 M − 4.6) with M the
    window length and N the polynomial order."""
    m = ((polyorder + 1) / max(fc, 1e-9) + 4.6) / 3.2
    return max(polyorder + 2, int(round(m))) | 1


def _convolve(x: np.ndarray, w: np.ndarray) -> np.ndarray:
    """`x` (steps × columns) convolved with symmetric weights `w` (odd in
    number; "same"; zero beyond the ends). Borrowed: scipy.signal.oaconvolve
    (overlap-add: the FFT in pieces, quick for a long series)."""
    from scipy.signal import oaconvolve
    return oaconvolve(x, np.asarray(w, float)[:, None], mode="same", axes=0)


def _lowpass(x: np.ndarray, fc: float, opts: FilterOptions) -> np.ndarray:
    """The low-pass part of `x` (steps × columns, no NaN) at `fc` cycles per step."""
    if fc >= 0.5:
        return x.copy()
    if fc <= 0:
        return np.broadcast_to(x.mean(axis=0), x.shape).copy()
    if opts.method == "lanczos":
        return _convolve(x, lanczos_weights(fc, opts.weights))
    if opts.method == "running":
        width = max(1, int(round(1.0 / fc)))
        if width % 2 == 0:                  # an even box: half weights at the ends
            w = np.ones(width + 1)
            w[0] = w[-1] = 0.5
        else:
            w = np.ones(width)
        return _convolve(x, w / w.sum())
    if opts.method == "savgol":
        return _convolve(x, savgol_weights(savgol_window(fc, opts.polyorder), opts.polyorder))
    if opts.method == "fft":
        X = np.fft.rfft(x, axis=0)
        f = np.fft.rfftfreq(x.shape[0])
        X[f > fc] = 0
        return np.fft.irfft(X, x.shape[0], axis=0)
    raise ValueError(f"unknown method {opts.method}")


def _butterworth(x: np.ndarray, f_lo: float, f_hi: float, opts: FilterOptions) -> np.ndarray:
    from scipy import signal
    nyq = 0.5
    if opts.kind == "lowpass":
        sos = signal.butter(opts.order, f_hi / nyq, "lowpass", output="sos")
    elif opts.kind == "highpass":
        sos = signal.butter(opts.order, f_lo / nyq, "highpass", output="sos")
    else:
        sos = signal.butter(opts.order, [f_lo / nyq, f_hi / nyq],
                            "bandpass" if opts.kind == "bandpass" else "bandstop",
                            output="sos")
    if opts.zero_phase:
        return signal.sosfiltfilt(sos, x, axis=0, padlen=0)
    return signal.sosfilt(sos, x, axis=0)


def apply_filter(x: np.ndarray, f_lo: float, f_hi: float, opts: FilterOptions) -> np.ndarray:
    """`x` (steps × columns, no NaN) filtered: low-pass keeps frequencies
    below `f_hi`, high-pass above `f_lo`, band-pass between them, band-stop
    outside (cycles per step)."""
    if opts.method == "butterworth":
        return _butterworth(x, f_lo, f_hi, opts)
    if opts.method == "fft":
        X = np.fft.rfft(x, axis=0)
        f = np.fft.rfftfreq(x.shape[0])
        keep = {"lowpass": f <= f_hi, "highpass": f >= f_lo,
                "bandpass": (f >= f_lo) & (f <= f_hi),
                "bandstop": (f < f_lo) | (f > f_hi)}[opts.kind]
        X[~keep] = 0
        return np.fft.irfft(X, x.shape[0], axis=0)
    if opts.kind == "lowpass":
        return _lowpass(x, f_hi, opts)
    if opts.kind == "highpass":
        return x - _lowpass(x, f_lo, opts)
    band = _lowpass(x, f_hi, opts) - _lowpass(x, f_lo, opts)
    return band if opts.kind == "bandpass" else x - band


def frequencies(opts: FilterOptions, dt_years: float) -> Tuple[float, float, float, float]:
    """(f_lo, f_hi) in cycles per step, and the periods (short, long) in steps."""
    short, long_ = opts.periods()
    s = to_steps(short, opts.units, dt_years)
    lg = to_steps(long_, opts.units, dt_years)
    if opts.kind in ("bandpass", "bandstop"):
        if not (0 < s < lg):
            raise ValueError("the band's shortest period must be shorter than its longest")
    cut = s if opts.kind == "lowpass" else lg
    if opts.kind in ("lowpass", "highpass") and cut <= 0:
        raise ValueError("the cutoff period must be more than 0")
    for p in ((s,) if opts.kind == "lowpass" else (lg,) if opts.kind == "highpass"
              else (s, lg)):
        if p < 2:
            raise ValueError(f"a period of {p:.3g} steps is shorter than two steps "
                             "(the shortest the data can show)")
    f_hi = 1.0 / s if opts.kind != "highpass" else 0.5
    f_lo = 1.0 / lg if opts.kind != "lowpass" else 0.0
    return f_lo, f_hi, s, lg


def impulse_response(n: int, f_lo: float, f_hi: float, opts: FilterOptions) -> np.ndarray:
    """The filter's response to a single step of 1 in the middle of `n` zeros."""
    x = np.zeros((n, 1))
    x[n // 2, 0] = 1.0
    return apply_filter(x, f_lo, f_hi, opts)[:, 0]


def reach(n: int, f_lo: float, f_hi: float, opts: FilterOptions) -> int:
    """How many steps the filter reaches to either side (where its impulse
    response, the centre left out, is above IMPULSE_TAIL of its largest)."""
    length = max(4 * n + 1, 257)
    h = impulse_response(length, f_lo, f_hi, opts)
    c = length // 2
    h[c] = 0.0 if opts.kind in ("highpass", "bandstop") else h[c]
    a = np.abs(h)
    if not a.max() > 0:
        return 0
    far = np.flatnonzero(a > IMPULSE_TAIL * a.max())
    return int(min(n, np.max(np.abs(far - c)))) if far.size else 0


def gain(f_lo: float, f_hi: float, opts: FilterOptions, n: int = 4096
         ) -> Tuple[np.ndarray, np.ndarray]:
    """(frequency in cycles per step, |gain|): the filter's response as used."""
    h = impulse_response(n, f_lo, f_hi, opts)
    H = np.abs(np.fft.rfft(np.fft.ifftshift(h)))
    return np.fft.rfftfreq(n), H


def _fill_gaps(x: np.ndarray) -> Tuple[np.ndarray, np.ndarray, int]:
    """Gaps inside each column filled linearly (and its ends with the nearest
    value), for the filter: (filled, missing mask, columns with gaps)."""
    miss = ~np.isfinite(x)
    out = np.array(x, dtype=float, copy=True)
    gappy = 0
    idx = np.arange(x.shape[0])
    for j in np.flatnonzero(miss.any(axis=0) & ~miss.all(axis=0)):
        ok = ~miss[:, j]
        out[:, j] = np.interp(idx, idx[ok], x[ok, j])
        gappy += 1
    out[:, miss.all(axis=0)] = 0.0
    return out, miss, gappy


def filter_columns(x: np.ndarray, f_lo: float, f_hi: float, opts: FilterOptions,
                   progress=QUIET) -> Tuple[np.ndarray, int, int]:
    """`x` (steps × columns) filtered with its ends handled as `opts.edges`:
    (filtered, steps affected at each end, columns with gaps)."""
    n = x.shape[0]
    r = reach(n, f_lo, f_hi, opts)
    pad = min(r, n - 1)
    out = np.empty_like(x, dtype=float)
    gappy = 0
    ncol = x.shape[1]
    for a in range(0, ncol, CHUNK):
        b = min(ncol, a + CHUNK)
        filled, miss, g = _fill_gaps(x[:, a:b])
        gappy += g
        padded = np.pad(filled, ((pad, pad), (0, 0)), mode="reflect") if pad else filled
        y = apply_filter(padded, f_lo, f_hi, opts)[pad:pad + n]
        out[:, a:b] = np.where(miss, np.nan, y)
        progress.set(b / ncol, f"Filtering: {b} of {ncol} points")
    if opts.edges in ("nan", "trim") and r:
        cut = min(r, n // 2)
        out[:cut] = np.nan
        out[n - cut:] = np.nan
    return out, r, gappy


# ---------------------------------------------------------------------------
# xarray in, xarray out
# ---------------------------------------------------------------------------
def run(da, time_dim: str, opts: FilterOptions, var_name: str = "", lat_name: str = "",
        lon_name: str = "", units: str = "", label: str = "", source: str = "", xr=None,
        progress=QUIET):
    """DataArray `da` filtered in time: (Dataset, FieldsResult)."""
    from esdtools.core import slicing
    from esdtools.tools.analysis.compute.eof import remove_climatology
    if xr is None:
        import xarray as xr
    if time_dim not in da.dims:
        raise ValueError("a time filter needs a time axis")
    sp = F.space_of(da, time_dim, lat_name, lon_name)
    values = read_values(da, time_dim, sp.dims, progress.part(0.0, 0.4), "the data")
    nt = values.shape[0]
    if nt < 8:
        raise ValueError(f"only {nt} steps: too few to filter")
    times = np.asarray(da[time_dim].values) if time_dim in getattr(da, "coords", {}) else None
    cal = F.calendar_of(times)
    dt, dnote = step_years(cal, nt)
    if dnote and opts.units != "steps":
        raise ValueError(dnote.replace(": periods in steps", "") + ": give the periods in steps")
    notes: List[str] = []
    w = sp.weights() if opts.area_weight else np.ones(sp.shape)
    y = values.reshape(nt, -1)
    if opts.of == "mean" and sp.dims:
        y = F.area_mean(values, w)[:, None]
    if opts.deseason:
        months = slicing._months(times) if times is not None else None
        if months is not None and dt < 0.9:
            y = remove_climatology(y, months, "monthly")
            notes.append("the seasonal cycle (each month's mean) removed first")
        else:
            y = remove_climatology(y, None, "mean")
            notes.append("the time mean removed first" + ("" if dt < 0.9 else
                                                          " (no seasonal cycle in yearly "
                                                          "data)"))
    f_lo, f_hi, s_steps, l_steps = frequencies(opts, dt)
    if opts.method == "lanczos":
        longest = s_steps if opts.kind == "lowpass" else l_steps
        if (int(opts.weights) | 1) < 1.3 * longest:
            notes.append(f"{int(opts.weights) | 1} weights for a {longest:.0f}-step period: "
                         "a gentle cut (more weights sharpen it)")
    progress.set(0.45, "Filtering")
    out, r, gappy = filter_columns(y, f_lo, f_hi, opts, progress.part(0.45, 0.9))
    if gappy:
        notes.append(f"gaps filled linearly for the filter at {gappy} point(s), missing "
                     "again after")
    if r:
        edge = {"reflect": "the series reflected at its ends",
                "nan": "missing", "trim": "trimmed"}[opts.edges]
        notes.append(f"the filter reaches {r} steps: the ends {edge}")
    keep = np.arange(nt)
    if opts.edges == "trim" and r:
        cut = min(r, nt // 2)
        keep = keep[cut:nt - cut]
        if not keep.size:
            raise ValueError("the filter is longer than the series: nothing left after "
                             "trimming")
        out = out[keep]
        y = y[keep]

    # Text.
    unit_word = {"steps": "steps", "days": "days", "months": "months", "years": "years"}
    u = unit_word[opts.units]
    short, long_ = opts.periods()
    what = {"lowpass": f"low-pass: periods longer than {short:g} {u} kept",
            "highpass": f"high-pass: periods shorter than {long_:g} {u} kept",
            "bandpass": f"band-pass: periods of {short:g} to {long_:g} {u} kept",
            "bandstop": f"band-stop: periods of {short:g} to {long_:g} {u} removed"}[opts.kind]
    sg_window = savgol_window(f_hi if opts.kind != "highpass" else f_lo, opts.polyorder)
    method = {"butterworth": f"Butterworth (order {opts.order}"
                             + (", zero phase)" if opts.zero_phase else ", forward only)"),
              "lanczos": f"Lanczos ({int(opts.weights) | 1} weights)",
              "running": "running mean", "fft": "FFT cut",
              "savgol": f"Savitzky–Golay (order {opts.polyorder}, "
                        f"{sg_window}-step window)"}[opts.method]
    sname = step_name(dt) if not dnote else "step"
    summary = f"{method.capitalize()}, {what} (one step: a {sname})"
    if notes:
        summary += "; " + "; ".join(notes)

    # The Dataset.
    name = var_name or "field"
    coords: Dict[str, Any] = {}
    tc = F.time_coord(da, time_dim, keep)
    if tc is not None:
        coords[time_dim] = tc
    if opts.of == "mean" or not sp.dims:
        dims: Tuple[str, ...] = (time_dim,)
        data = out[:, 0]
        vname = f"{name}_mean_{opts.kind}"
        long_name = f"{label or name}: area mean, {what}"
    else:
        coords.update(sp.coords)
        dims = (time_dim,) + tuple(sp.dims)
        data = out.reshape((out.shape[0],) + sp.shape)
        vname = f"{name}_{opts.kind}"
        long_name = f"{label or name}, {what}"
    ds = xr.Dataset({vname: (dims, data, {"long_name": long_name, "units": units})},
                    coords=coords,
                    attrs={"title": f"{label or name}, {what}", "source": source,
                           "history": f"Climate Analysis (Plot Studio): time filter, "
                                      f"{method}",
                           "references": {"lanczos": "Duchon (1979), J. Appl. Meteor. 18, "
                                                     "1016-1022",
                                          "savgol": "Schafer (2011), IEEE Signal Process. "
                                                    "Mag. 28(4), 111-117"}.get(opts.method,
                                                                               ""),
                           "settings": ", ".join(f"{k}={v}" for k, v in vars(opts).items()),
                           "summary": summary})

    # The quick look.
    from esdtools.core import data_model as dm
    labels = F.short_labels([t.text for t in dm.format_time_values(times[keep])]) \
        if times is not None else []
    if y.shape[1] == 1:
        before, after = y[:, 0], out[:, 0]
    else:
        before, after = F.area_mean(y.reshape((-1,) + sp.shape), w), \
            F.area_mean(out.reshape((-1,) + sp.shape), w)
    f, g = gain(f_lo, f_hi, opts)
    ok = f > 0
    period = 1.0 / f[ok] * {"steps": 1.0, "days": dt * 365.25, "months": dt * 12,
                            "years": dt}[opts.units]
    plots = [F.Plot(f"Area mean: before{' (anomalies)' if opts.deseason else ''} and "
                    "after (dashed)", "series", before, label=units, x_labels=labels,
                    lines=[(after, "filtered")]),
             F.Plot("The filter's response (1: kept, 0: removed)", "xy", g[ok],
                    label="Gain", x=period, x_title=f"Period ({u})", log_x=True,
                    marks=[(p, "") for p in (short, long_) if 0 < p < np.inf])]
    if y.shape[1] > 1 and len(sp.dims) == 2:
        with np.errstate(invalid="ignore"), F._quiet_nan():
            std = np.nanstd(out, axis=0).reshape(sp.shape)
        plots.append(F.Plot("Standard deviation after filtering", "map", std, label=units))
    progress.set(1.0, "Filtering done")
    return ds, F.FieldsResult(plots, sp.lon, sp.lat, summary)
