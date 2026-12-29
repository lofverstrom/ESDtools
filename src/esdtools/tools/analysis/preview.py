"""
preview.py

A quick look at a dataset (or, later, a result), on request: a dialog with
what it is, and a map of its time mean or its area-mean series. Drawn with
matplotlib's Agg backend into an image, as Plot Studio's thumbnails are.
"""
from __future__ import annotations

import io
import traceback
from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from esdtools.tools.analysis.session import Input, Session
from esdtools.ui import theme as T
from esdtools.ui.widgets import InfoPanel, SegmentedControl

VIEWS = {"map": "Time mean", "series": "Area-mean series"}


class PreviewDialog(QDialog):
    def __init__(self, session: Session, item: Input, parent=None):
        super().__init__(parent)
        self.session, self.item = session, item
        self.setWindowTitle(f"Preview: {item.name}")
        self.resize(900, 640)
        col = QVBoxLayout(self)
        col.setContentsMargins(14, 12, 14, 12)
        col.setSpacing(10)
        self.info = InfoPanel("info")
        col.addWidget(self.info)
        row = QHBoxLayout()
        from esdtools.tools.analysis.widgets import BUTTON_GAP
        self.view = SegmentedControl(VIEWS, spacing=BUTTON_GAP)
        self.view.set_value("map")
        self.view.changed.connect(lambda _v: self.draw())
        row.addWidget(self.view)
        row.addStretch()
        col.addLayout(row)
        self.image = QLabel("")
        self.image.setAlignment(Qt.AlignCenter)
        self.image.setMinimumHeight(360)
        self.image.setWordWrap(True)
        col.addWidget(self.image, 1)
        close = QPushButton("Close")
        close.setObjectName("Ghost")
        close.setFixedHeight(T.CTRL_H)
        close.clicked.connect(self.accept)
        bottom = QHBoxLayout()
        bottom.addStretch()
        bottom.addWidget(close)
        col.addLayout(bottom)
        self.data = None
        try:
            self.data = session.subset(item)
            dims = " × ".join(f"{d} ({n})" for d, n in self.data.sizes.items())
            var = session.var_info(item)
            self.info.set_text(f"<b>{item.name}</b>: {var.long_name or var.name} "
                               f"({var.units or 'no units'})<br>{session.describe(item)}"
                               f"<br>As used: {dims}")
        except Exception as exc:              # noqa: BLE001 - shown in the dialog
            traceback.print_exc()
            self.info.set_text(f"Couldn't read it: {exc}", "error")
        self.draw()

    def draw(self):
        if self.data is None:
            self.image.setText("Nothing to show.")
            return
        try:
            png = render(self.session, self.item, self.data, self.view.value() or "map",
                         max(400, self.image.width()), max(300, self.image.height()))
            pix = QPixmap()
            pix.loadFromData(png)
            self.image.setPixmap(pix)
        except Exception as exc:              # noqa: BLE001
            traceback.print_exc()
            self.image.setText(f"Couldn't draw it: {exc}")


def render(session: Session, item: Input, da, view: str, w: int, h: int) -> bytes:
    """The quick look as PNG bytes."""
    import numpy as np
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    var = session.var_info(item)
    tdim = var.time_dim if var.time_dim in da.dims else None
    ydim = var.y_dim if var.y_dim in da.dims else None
    xdim = var.x_dim if var.x_dim in da.dims else None
    fig = Figure(figsize=(w / 100, h / 100), dpi=100)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot(111)
    units = f" ({var.units})" if var.units else ""
    if view == "series" and tdim:
        field = da
        spatial = [d for d in (ydim, xdim) if d]
        if spatial:
            weights = None
            if var.lat_name in da.coords and da[var.lat_name].ndim >= 1:
                from esdtools.core.preprocess import lat_area_weights
                lat = da[var.lat_name]
                weights = lat.copy(data=np.nan_to_num(lat_area_weights(lat.values)))
            field = (da.weighted(weights).mean(spatial) if weights is not None
                     else da.mean(spatial))
        field = field.squeeze()
        values = np.asarray(field.values, dtype=float).reshape(-1)
        ax.plot(np.arange(values.size), values, lw=1.2, color=T.ACCENT)
        labels = session.info(item).time_labels(var.time_dim)[item.time_start:]
        ticks = np.linspace(0, values.size - 1, min(8, values.size)).astype(int)
        ax.set_xticks(ticks)
        ax.set_xticklabels([labels[i].text[:10] if i < len(labels) else str(i) for i in ticks],
                           rotation=30, ha="right", fontsize=8)
        ax.set_ylabel(f"{var.name}{units}")
        ax.grid(alpha=0.3)
        ax.set_title(f"{item.name}: area mean over {item.region_name}", fontsize=10)
    else:
        field = da.mean(tdim) if tdim else da
        field = field.squeeze()
        if field.ndim != 2:
            raise ValueError("not a map: " + " × ".join(field.dims))
        lon = da[var.lon_name] if var.lon_name in da.coords else None
        lat = da[var.lat_name] if var.lat_name in da.coords else None
        if lon is not None and lat is not None:
            mesh = ax.pcolormesh(np.asarray(lon), np.asarray(lat), np.asarray(field),
                                 shading="auto", cmap="RdBu_r")
            ax.set_xlabel("Longitude")
            ax.set_ylabel("Latitude")
        else:
            mesh = ax.pcolormesh(np.asarray(field), shading="auto", cmap="RdBu_r")
        fig.colorbar(mesh, ax=ax, label=f"{var.name}{units}", shrink=0.85)
        ax.set_title(f"{item.name}: mean over the time span" if tdim else item.name,
                     fontsize=10)
    fig.tight_layout()
    buf = io.BytesIO()
    fig.savefig(buf, format="png")
    return buf.getvalue()


#: Side by side: at most this many plots in a row.
PER_ROW = 3


#: A regression's plots, in order.
REGRESSION_PLOTS = ("Regression", "p-value", "Predictor")


def result_plots(result) -> int:
    """How many plots a result's quick look has (an EOF: one per mode; a
    regression: the regression, its p-values and the predictor)."""
    if result is None or result.arrays is None:
        return 0
    if result.analysis == "eof":
        return int(result.arrays.n_modes)
    if result.analysis == "regression":
        return len(REGRESSION_PLOTS)
    plots = getattr(result.arrays, "plots", None)
    return len(plots) if plots else 0


def plot_name(result, index: int) -> str:
    if result.analysis == "eof":
        return f"Mode {index + 1}"
    if result.analysis == "regression":
        return REGRESSION_PLOTS[index]
    plots = getattr(result.arrays, "plots", None)
    if plots and 0 <= index < len(plots):
        return plots[index].title.split("\n")[0][:40]
    return f"Plot {index + 1}"


def render_result(result, w: int, h: int, index: Optional[int] = None,
                  dpr: float = 1.0) -> bytes:
    """A result's quick look as PNG bytes, `w` × `h` (points; `dpr` pixels a
    point): every plot side by side (`index` None; rows of PER_ROW, `h` a
    row), or plot `index` alone. Laid out so no label or title is cut off."""
    n = result_plots(result)
    if n <= 0:
        raise ValueError("no picture for this kind of result yet")
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    shown = list(range(n)) if index is None else [min(max(int(index), 0), n - 1)]
    cols = min(PER_ROW, len(shown))
    rows = (len(shown) + cols - 1) // cols
    fig = Figure(figsize=(max(w, 300) / 100, max(h, 240) * rows / 100), dpi=100 * dpr,
                 layout="constrained")
    FigureCanvasAgg(fig)
    subs = fig.subfigures(rows, cols, squeeze=False)
    draw = (_draw_regression if result.analysis == "regression" else
            _draw_eof_mode if result.analysis == "eof" else _draw_plot)
    for k, i in enumerate(shown):
        draw(subs[k // cols][k % cols], result.arrays, i, compact=len(shown) > 1)
    for k in range(len(shown), rows * cols):
        subs[k // cols][k % cols].set_visible(False)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=100 * dpr)
    return buf.getvalue()


#: The world behind result maps, read once a session: (land, coastlines).
_WORLD: dict = {}
#: Why there is no map behind (said on the Results page), "" when there is.
WORLD_PROBLEM = ""


def world():
    """(land polygons, coastlines (lons, lats)) at 1:110m, or (None, None):
    Natural Earth through Cartopy (downloaded once, as Plot Studio's maps
    do; kept for the session)."""
    global WORLD_PROBLEM
    if "value" in _WORLD:
        return _WORLD["value"]
    import numpy as np
    land = coast = None
    try:
        import cartopy.io.shapereader as shp
    except Exception:                          # noqa: BLE001 - no Cartopy: no map
        WORLD_PROBLEM = "Cartopy isn't installed, so there's no map behind the fields."
        _WORLD["value"] = (None, None)
        return _WORLD["value"]
    try:
        reader = shp.Reader(shp.natural_earth(resolution="110m", category="physical",
                                              name="coastline"))
        pieces = []
        gap = np.array([[np.nan, np.nan]])
        for geom in reader.geometries():
            for line in getattr(geom, "geoms", [geom]):
                pieces += [np.asarray(line.coords, dtype=float)[:, :2], gap]
        if pieces:
            xy = np.vstack(pieces)
            coast = (xy[:, 0].copy(), xy[:, 1].copy())
    except Exception as exc:                   # noqa: BLE001 - offline, say
        WORLD_PROBLEM = f"The coastlines couldn't be read ({exc})."
    try:
        reader = shp.Reader(shp.natural_earth(resolution="110m", category="physical",
                                              name="land"))
        land = []
        for geom in reader.geometries():
            for poly in getattr(geom, "geoms", [geom]):
                land.append(np.asarray(poly.exterior.coords, dtype=float)[:, :2])
    except Exception:                          # noqa: BLE001 - the coastlines alone
        land = None
    _WORLD["value"] = (land, coast)
    return _WORLD["value"]


def _background(ax, lon, lat, land=None, coast=None):
    """The world behind and around a field on longitude/latitude: land in a
    light grey under the field (it shows where the field has no values) and
    the coastlines over it, on the field's own longitudes (0..360 or
    -180..180). `land`: polygons (lists of lon/lat rows) or a raster."""
    import numpy as np
    if land is None and coast is None:
        land, coast = world()
    if land is None and coast is None:
        return False
    lon = np.asarray(lon, dtype=float)
    lat = np.asarray(lat, dtype=float)
    x0, x1 = float(np.nanmin(lon)), float(np.nanmax(lon))
    y0, y1 = float(np.nanmin(lat)), float(np.nanmax(lat))
    shifts = [s for s in (-360.0, 0.0, 360.0) if s - 180 < x1 and s + 180 > x0]
    for sh in shifts:
        if isinstance(land, np.ndarray):
            ax.imshow(np.where(land, 1.0, np.nan), extent=(sh - 180, sh + 180, -90, 90),
                      origin="upper", cmap="Greys", vmin=0, vmax=4, zorder=0,
                      interpolation="nearest", aspect="auto")
        elif land:
            from matplotlib.collections import PolyCollection
            ax.add_collection(PolyCollection([p + [sh, 0.0] for p in land],
                                             facecolors="#D9D9D9", edgecolors="none",
                                             zorder=0))
        if coast is not None:
            ax.plot(np.asarray(coast[0]) + sh, coast[1], color="#1A1A1A", lw=0.7, zorder=4)
    dx = max(1e-6, (x1 - x0) * 0.01)
    ax.set_xlim(x0 - dx, x1 + dx)
    ax.set_ylim(max(-90.0, y0 - dx), min(90.0, y1 + dx))
    return True


def _map(fig, ax, pat, lon, lat, title: str, cmap: str = "RdBu_r", vmin=None, vmax=None,
         label: str = ""):
    import numpy as np
    lim = float(np.nanmax(np.abs(pat))) if np.isfinite(pat).any() else 1.0
    lim = lim or 1.0
    vmin = -lim if vmin is None else vmin
    vmax = lim if vmax is None else vmax
    if pat.ndim == 2:
        if lon is not None and lat is not None and np.shape(lon) == pat.shape:
            mesh = ax.pcolormesh(lon, lat, pat, shading="auto", cmap=cmap,
                                 vmin=vmin, vmax=vmax, zorder=1)
            _background(ax, lon, lat)
        else:
            mesh = ax.pcolormesh(pat, shading="auto", cmap=cmap, vmin=vmin, vmax=vmax)
        bar = fig.colorbar(mesh, ax=ax, shrink=0.9, pad=0.02)
        bar.ax.tick_params(labelsize=7)
        if label:
            bar.set_label(label, fontsize=7)
    elif pat.ndim == 1 and lon is not None and lat is not None:
        sc = ax.scatter(lon, lat, c=pat, s=4, cmap=cmap, vmin=vmin, vmax=vmax, zorder=1)
        _background(ax, lon, lat)
        fig.colorbar(sc, ax=ax, shrink=0.9, pad=0.02).ax.tick_params(labelsize=7)
    else:
        ax.plot(np.ravel(pat), lw=1, color=T.ACCENT)
    ax.set_title(title, fontsize=9)
    ax.tick_params(labelsize=7)


def _draw_regression(fig, res, i: int, compact: bool = False):
    """A regression's plot `i`: the regression (hatched where significant), its
    p-values, or the predictor."""
    import numpy as np
    ax = fig.subplots(1, 1)
    sig = float(res.significance)
    if i == 0:
        per = "per σ of the predictor" if res.per == "std" else "per unit of the predictor"
        units = f"{res.units} " if res.units else ""
        slope = np.asarray(res.slope, dtype=float)
        _map(fig, ax, slope, res.lon, res.lat,
             f"Regression on {res.predictor_name}\n(hatched: p < {sig:g})",
             label=f"{units}{per}")
        p = np.asarray(res.pvalue, dtype=float)
        if p.ndim == 2 and res.lon is not None and np.shape(res.lon) == p.shape \
                and np.any(p < sig):
            ax.contourf(res.lon, res.lat, np.where(np.isfinite(p), (p < sig) * 1.0, 0.0),
                        levels=[0.5, 1.5], colors="none", hatches=["...."], zorder=2)
    elif i == 1:
        p = np.asarray(res.pvalue, dtype=float)
        _map(fig, ax, p, res.lon, res.lat, f"p-value (significant: p < {sig:g})",
             cmap="viridis", vmin=0.0, vmax=max(0.1, min(1.0, 4 * sig)), label="p")
        if p.ndim == 2 and res.lon is not None and np.shape(res.lon) == p.shape \
                and np.isfinite(p).any():
            ax.contour(res.lon, res.lat, np.where(np.isfinite(p), p, 1.0), levels=[sig],
                       colors="white", linewidths=0.8, zorder=2)
    else:
        x = np.arange(res.predictor.size)
        ax.plot(x, res.predictor, lw=1.0, color=T.ACCENT)
        ax.axhline(0, color="#888888", lw=0.6)
        ax.set_title(f"Predictor: {res.predictor_name} (as used)", fontsize=9)
        if res.time_labels and x.size:
            ticks = np.linspace(0, x.size - 1, min(4 if compact else 7, x.size)).astype(int)
            ax.set_xticks(ticks)
            ax.set_xticklabels([res.time_labels[j][:7 if compact else 10] for j in ticks],
                               fontsize=7, rotation=25, ha="right")
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.3)


def _time_ticks(ax, labels, n, compact):
    import numpy as np
    if labels and n:
        ticks = np.linspace(0, n - 1, min(4 if compact else 7, n)).astype(int)
        ax.set_xticks(ticks)
        ax.set_xticklabels([labels[j][:7 if compact else 10] for j in ticks],
                           fontsize=7, rotation=25, ha="right")


def _draw_plot(fig, res, i: int, compact: bool = False):
    """Plot `i` of a FieldsResult (compute/fields.py): a map, a series, an
    image (time down), a histogram of resamples, or a line of text."""
    import numpy as np
    p = res.plots[i]
    ax = fig.subplots(1, 1)
    if p.kind == "text":
        ax.set_axis_off()
        ax.text(0.5, 0.5, p.text, ha="center", va="center", fontsize=11, wrap=True)
        ax.set_title(p.title, fontsize=9)
        return
    vals = np.asarray(p.values, dtype=float)
    if p.kind == "series":
        x = np.arange(vals.size)
        ax.plot(x, vals, lw=1.0, color=T.ACCENT)
        for extra, name in p.lines:
            ax.plot(x, np.asarray(extra, dtype=float), lw=1.6, color="#1A1A1A", ls="--",
                    label=name)
        if p.lines:
            ax.legend(fontsize=7, frameon=False)
        if np.nanmin(vals) < 0 < np.nanmax(vals):
            ax.axhline(0, color="#888888", lw=0.6)
        _time_ticks(ax, p.x_labels, x.size, compact)
        ax.set_title(p.title, fontsize=9)
        ax.set_ylabel(p.label, fontsize=7)
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.3)
        return
    if p.kind == "hist":
        v = vals[np.isfinite(vals)]
        ax.hist(v, bins=40, color=T.ACCENT, edgecolor=(0, 0, 0, 0.4), linewidth=0.5)
        for x, name in p.marks:
            ax.axvline(x, color="#000000", lw=2.0 if name == "estimate" else 1.4,
                       ls="-" if name == "estimate" else "--", label=f"{name} {x:.3g}")
        if p.marks:
            ax.legend(fontsize=7, frameon=False, loc="upper right")
        ax.set_title(p.title, fontsize=9)
        ax.set_xlabel(p.label, fontsize=7)
        ax.tick_params(labelsize=7)
        return
    if p.kind == "xy":
        # Values against x (a spectrum, a filter's response), lines on the same x.
        x = np.asarray(p.x, dtype=float)
        ok = np.isfinite(x) & np.isfinite(vals) & ((x > 0) if p.log_x else True) \
            & ((vals > 0) if p.log_y else True)
        ax.plot(x[ok], vals[ok], lw=1.3, color=T.ACCENT)
        styles = ("--", ":", "-.")
        for k, (extra, name) in enumerate(p.lines):
            e = np.asarray(extra, dtype=float)
            okk = np.isfinite(x) & np.isfinite(e) & ((x > 0) if p.log_x else True) \
                & ((e > 0) if p.log_y else True)
            ax.plot(x[okk], e[okk], lw=1.2, color="#1A1A1A", ls=styles[k % 3], label=name)
        for xm, name in p.marks:
            ax.axvline(xm, color="#888888", lw=0.8, ls=":")
        if p.lines:
            ax.legend(fontsize=7, frameon=False)
        if p.log_x and ok.any():
            ax.set_xscale("log")
        if p.log_y and ok.any():
            ax.set_yscale("log")
        ax.set_xlabel(p.x_title, fontsize=7)
        ax.set_ylabel(p.label, fontsize=7)
        ax.set_title(p.title, fontsize=9)
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.3, which="both" if p.log_x else "major")
        return
    if p.kind == "scalogram":
        # Wavelet power: time across, period down (log), the significant
        # regions outlined (hatch: power over the significant level) and the
        # cone of influence hatched.
        from matplotlib.colors import LogNorm
        y = np.asarray(p.y, dtype=float)
        x = np.arange(vals.shape[1])
        pos = vals[np.isfinite(vals) & (vals > 0)]
        norm = LogNorm(vmin=max(float(np.percentile(pos, 5)), 1e-30),
                       vmax=float(pos.max())) if pos.size else None
        mesh = ax.pcolormesh(x, y, np.where(vals > 0, vals, np.nan), shading="auto",
                             cmap="viridis", norm=norm)
        bar = fig.colorbar(mesh, ax=ax, shrink=0.9, pad=0.02)
        bar.ax.tick_params(labelsize=7)
        if p.label:
            bar.set_label(p.label, fontsize=7)
        if p.hatch is not None:
            r = np.asarray(p.hatch, dtype=float)
            if np.nanmax(r) > 1 > np.nanmin(r):
                ax.contour(x, y, r, levels=[1.0], colors="black", linewidths=0.9)
        for coi, _name in p.lines:
            c = np.clip(np.asarray(coi, dtype=float), y.min(), y.max())
            ax.fill_between(x, c, y.max(), facecolor="none", edgecolor="white",
                            hatch="xx", linewidth=0.0, alpha=0.6)
            ax.plot(x, c, color="white", lw=0.9)
        ax.set_yscale("log")
        ax.set_ylim(y.max(), y.min())
        _time_ticks(ax, p.x_labels, x.size, compact)
        ax.set_ylabel(p.y_title, fontsize=7)
        ax.set_title(p.title, fontsize=9)
        ax.tick_params(labelsize=7)
        return
    if p.kind == "profile":
        # Values across, pressure (or height) up: a vertical profile.
        y = np.asarray(p.y, dtype=float)
        ax.plot(vals, y, lw=1.4, color=T.ACCENT, marker="o", ms=2.5, label="after")
        for k, (extra, name) in enumerate(p.lines):
            ey = np.asarray(p.extra_y[k] if k < len(p.extra_y) else y, dtype=float)
            ax.plot(np.asarray(extra, dtype=float), ey, lw=1.2, color="#1A1A1A", ls="--",
                    label=name)
        if p.lines:
            ax.legend(fontsize=7, frameon=False)
        if "pressure" in p.y_title.lower():
            ax.invert_yaxis()
        ax.set_xlabel(p.label, fontsize=7)
        ax.set_ylabel(p.y_title, fontsize=7)
        ax.set_title(p.title, fontsize=9)
        ax.tick_params(labelsize=7)
        ax.grid(alpha=0.3)
        return
    if p.kind == "section":
        # Values on y × x (latitude–pressure, say).
        x, y = np.asarray(p.x, dtype=float), np.asarray(p.y, dtype=float)
        finite = vals[np.isfinite(vals)]
        lo, hi = (float(finite.min()), float(finite.max())) if finite.size else (0.0, 1.0)
        if p.vmin is not None and p.vmax is not None:
            lo, hi = float(p.vmin), float(p.vmax)
        elif p.diverging:                            # centred on zero
            hi = max(abs(lo), abs(hi)) or 1.0
            lo = -hi
        mesh = ax.pcolormesh(x, y, vals, shading="auto",
                             cmap="RdBu_r" if p.diverging else "viridis",
                             vmin=lo, vmax=max(hi, lo + 1e-12))
        bar = fig.colorbar(mesh, ax=ax, shrink=0.9, pad=0.02)
        bar.ax.tick_params(labelsize=7)
        if p.label:
            bar.set_label(p.label, fontsize=7)
        if p.arrows is not None:
            _arrows(ax, x, y, p.arrows, p.arrow_angles)
        _curves(ax, x, y, p.curves)
        if "pressure" in p.y_title.lower():
            ax.set_ylim(float(np.nanmax(y)), float(np.nanmin(y)))
        ax.set_xlabel(p.x_title, fontsize=7)
        ax.set_ylabel(p.y_title, fontsize=7)
        ax.set_title(p.title, fontsize=9)
        ax.tick_params(labelsize=7)
        return
    if p.kind == "image":
        lim = float(np.nanmax(np.abs(vals))) if np.isfinite(vals).any() else 1.0
        mesh = ax.pcolormesh(vals.T if vals.ndim == 2 else vals[None], shading="auto",
                             cmap="RdBu_r" if p.diverging else "viridis",
                             vmin=-lim if p.diverging else None, vmax=lim if p.diverging else None)
        fig.colorbar(mesh, ax=ax, shrink=0.9, pad=0.02).ax.tick_params(labelsize=7)
        _time_ticks(ax, p.x_labels, vals.shape[0], compact)
        ax.set_title(p.title, fontsize=9)
        ax.tick_params(labelsize=7)
        return
    finite = vals[np.isfinite(vals)]
    lon = getattr(p, "lon", None)
    lat = getattr(p, "lat", None)
    if lon is None or lat is None:
        lon, lat = res.lon, res.lat
    if p.diverging:
        vmin = vmax = None
        cmap = "RdBu_r"
    else:
        cmap = "viridis"
        vmin = float(np.nanmin(finite)) if finite.size else 0.0
        vmax = float(np.nanmax(finite)) if finite.size else 1.0
        if vmax <= vmin:
            vmax = vmin + 1.0
    if getattr(p, "vmin", None) is not None and getattr(p, "vmax", None) is not None:
        vmin, vmax = float(p.vmin), float(p.vmax)
    _map(fig, ax, vals, lon, lat, p.title, cmap=cmap, vmin=vmin, vmax=vmax,
         label=p.label)
    if p.arrows is not None and vals.ndim == 2 and lon is not None \
            and np.shape(lon) == vals.shape:
        _arrows(ax, np.asarray(lon), np.asarray(lat), p.arrows, p.arrow_angles)
    if p.hatch is not None and vals.ndim == 2 and lon is not None \
            and np.shape(lon) == vals.shape and np.any(p.hatch):
        ax.contourf(lon, lat, np.asarray(p.hatch, dtype=float), levels=[0.5, 1.5],
                    colors="none", hatches=["...."], zorder=2)


def _curves(ax, x, y, curves):
    """Thin labelled lines over a section, kept to its axes (the dispersion
    curves of equatorial waves over a wavenumber–frequency spectrum)."""
    import numpy as np
    if not curves:
        return
    x0, x1 = float(np.nanmin(x)), float(np.nanmax(x))
    y0, y1 = float(np.nanmin(y)), float(np.nanmax(y))
    seen = set()
    for cx, cy, name in curves:
        cx, cy = np.asarray(cx, dtype=float), np.asarray(cy, dtype=float)
        ok = np.isfinite(cx) & np.isfinite(cy) & (cy >= y0) & (cy <= y1) \
            & (cx >= x0) & (cx <= x1)
        if ok.sum() < 2:
            continue
        cy = np.where(ok, cy, np.nan)
        ax.plot(cx, cy, color="#1A1A1A", lw=0.7, alpha=0.8)
        family = name.rsplit(" ", 2)[0]               # "Kelvin 12 m": "Kelvin"
        if family not in seen:
            seen.add(family)
            last = np.flatnonzero(ok)[-1]
            ax.text(cx[last], cy[last], " " + family, fontsize=5, color="#1A1A1A",
                    va="center", clip_on=True)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)


def _arrows(ax, x, y, arrows, angles: str = "uv", across: int = 24):
    """Arrows (a quiver) over a map or section, thinned to about `across` a
    row. `x`, `y`: 1-D (a section's axes) or 2-D (a map's lon/lat)."""
    import numpy as np
    ax_, ay_ = (np.asarray(a, dtype=float) for a in arrows)
    if ax_.shape != ay_.shape or ax_.ndim != 2:
        return
    if np.ndim(x) == 1:
        X, Y = np.meshgrid(np.asarray(x, dtype=float), np.asarray(y, dtype=float))
    else:
        X, Y = np.asarray(x, dtype=float), np.asarray(y, dtype=float)
    sy = max(1, int(round(ax_.shape[0] / across * (0.6 if np.ndim(x) == 2 else 1.0))))
    sx = max(1, int(round(ax_.shape[1] / across)))
    sl = (slice(None, None, sy), slice(None, None, sx))
    U, V, X, Y = ax_[sl], ay_[sl], X[sl], Y[sl]
    ok = np.isfinite(U) & np.isfinite(V) & np.isfinite(X) & np.isfinite(Y)
    if not ok.any():
        return
    size = np.hypot(U, V)
    top = np.nanmax(size[ok]) if ok.any() else 0.0
    if not top > 0:
        return
    ok &= size > 0.02 * top                      # no dots where there's (next to) nothing
    ax.quiver(X[ok], Y[ok], U[ok], V[ok], angles=angles, pivot="middle", color="#1A1A1A",
              width=0.0035, headwidth=3.5, headlength=4.0, zorder=5)


def _draw_eof_mode(fig, res, i: int, compact: bool = False):
    """Mode `i`: its pattern (and the whole field regressed on its PC), above
    its principal component."""
    import numpy as np
    has_global = res.global_patterns is not None
    ratios = [1.6] + ([1.6] if has_global else []) + [1.0]
    axes = fig.subplots(len(ratios), 1, gridspec_kw={"height_ratios": ratios})
    title = f"EOF{i + 1}  ({100 * res.fraction[i]:.1f}% of the variance)"
    if not res.separated[i] and res.north:
        title += "\nnot separated from a neighbour"
    _map(fig, axes[0], np.asarray(res.patterns[i], dtype=float), res.lon, res.lat, title)
    if has_global:
        _map(fig, axes[1], np.asarray(res.global_patterns[i], dtype=float), res.global_lon,
             res.global_lat, f"The whole field on PC{i + 1}")
    ax = axes[-1]
    x = np.arange(res.pcs.shape[1])
    ax.plot(x, res.pcs[i], lw=1.0, color=T.ACCENT)
    ax.axhline(0, color="#888888", lw=0.6)
    ax.set_title(f"PC{i + 1} (standardized)", fontsize=9)
    if res.time_labels and x.size:
        ticks = np.linspace(0, x.size - 1, min(4 if compact else 7, x.size)).astype(int)
        ax.set_xticks(ticks)
        ax.set_xticklabels([res.time_labels[j][:7 if compact else 10] for j in ticks],
                           fontsize=7, rotation=25, ha="right")
    ax.tick_params(labelsize=7)
    ax.grid(alpha=0.3)


def preview(session: Session, item: Optional[Input], parent=None) -> None:
    if item is None:
        return
    PreviewDialog(session, item, parent).exec()
