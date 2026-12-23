"""
vectors.py

Vector layers: arrows, barbs and streamlines, thinning, turning earth
components to map components, and the reference arrow (key).

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import math
import threading as _threading
import warnings
from typing import Dict, Tuple

import numpy as np

from esdtools.render.defaults import key_place
from esdtools.render.layer_data import LayerData
from esdtools.render.levels import key_label
from esdtools.render.grids import _Axes, _lon_pm180
from esdtools.render.recording import _rec
from esdtools.render.fields import layer_zorder


# Cartopy warns on every redraw that regrid_shape does nothing on a map in
# the data's own projection; arrows and barbs there are regridded here
# instead (see _thin_same_crs), so the warning is only noise.
warnings.filterwarnings("ignore", message="ignoring regrid_shape", category=UserWarning)


_KEYS: Dict[Tuple[int, int], tuple] = {}


def nice_key(u: np.ndarray, v: np.ndarray) -> float:
    """A round reference speed near the 90th percentile: 1, 2, 5 x 10^n.
    Remembered per pair of arrays (a percentile of a big field isn't free)."""
    import weakref

    key = (id(u), id(v))
    hit = _KEYS.get(key)
    if hit is not None and hit[0]() is u and hit[1]() is v:
        return hit[2]
    value = _nice_key_now(u, v)
    try:
        _KEYS[key] = (weakref.ref(u), weakref.ref(v), value)
    except TypeError:
        pass
    return value


#: Points enough for the 90th percentile of the speeds: a larger field is
#: sampled evenly (every k-th point), which gives the same round key length.
KEY_SAMPLE = 1_000_000


def _nice_key_now(u: np.ndarray, v: np.ndarray) -> float:
    u = np.ma.filled(np.ma.asarray(u, dtype=float), np.nan).ravel()
    v = np.ma.filled(np.ma.asarray(v, dtype=float), np.nan).ravel()
    if u.size > KEY_SAMPLE:
        k = -(-u.size // KEY_SAMPLE)
        u, v = u[::k], v[::k]
    speed = np.hypot(u, v)
    speed = speed[np.isfinite(speed)]
    if not speed.size:
        return 1.0
    ref = float(np.percentile(speed, 90))
    if ref <= 0:
        return 1.0
    power = 10 ** math.floor(math.log10(ref))
    for step in (1, 2, 5, 10):
        if step * power >= ref * 0.8:
            return step * power
    return ref


_nice_key = nice_key


def earth_to_map_components(u, v, lat):
    """East/north components (e.g. m/s) as Plate Carree components, for Cartopy.

    Cartopy takes vectors given with transform=PlateCarree() as steps in
    longitude and latitude. A degree of longitude shrinks towards the poles,
    so an eastward speed has to be stretched by 1 / cos(latitude) to point the
    right way; the length is then put back to the original speed:

        u_crs = u / cos(lat);  v_crs = v
        urot = u_crs * |(u, v)| / |(u_crs, v_crs)|,  vrot likewise

    Without this, arrows (and barbs and streamlines) lean toward the meridians
    more and more away from the equator, and on projections where meridians
    converge the error shows plainly.
    """
    u = np.asarray(np.ma.filled(np.ma.asarray(u, dtype=float), np.nan), dtype=float)
    v = np.asarray(np.ma.filled(np.ma.asarray(v, dtype=float), np.nan), dtype=float)
    lat = np.asarray(lat, dtype=float)
    if lat.ndim == 1 and u.ndim == 2 and lat.shape != u.shape:
        lat = lat[:, None]
    coslat = np.clip(np.cos(np.deg2rad(lat)), 1e-6, None)
    u_crs = u / coslat
    v_crs = v
    magnitude = np.hypot(u, v)
    magn_crs = np.hypot(u_crs, v_crs)
    with np.errstate(invalid="ignore", divide="ignore"):
        ratio = np.where(magn_crs > 0, magnitude / magn_crs, 0.0)
    return u_crs * ratio, v_crs * ratio


PIVOTS = {"tail": "Tail", "middle": "Middle", "tip": "Tip"}

#: matplotlib quiver's `angles`: "uv" points each arrow by its components on
#: the screen (the usual choice for winds and currents); "xy" by the map's own
#: x/y coordinates, which on a stretched map follows the map's shape.
ANGLES = {"uv": "uv (screen)", "xy": "xy (map)"}

#: While set (see capture_vector_scale), _draw_vector notes each vector
#: layer's quiver object and reference-arrow value here, keyed by layer
#: index, so a movie can hold both fixed across every frame instead of each
#: frame auto-scaling (and auto-labeling the reference arrow) on its own.
_VECTOR_CAPTURE = _threading.local()


def _same_crs(ax, tr) -> bool:
    try:
        return bool(ax.projection == tr)
    except Exception:                          # noqa: BLE001
        return False


def _thin_same_crs(ax, tr, lon, lat, u, v, density: int):
    """Arrows or barbs on a map in their own projection (Plate Carrée data on
    a Plate Carrée map): Cartopy skips `regrid_shape` there (with a warning
    each time), so the density setting did nothing. Regrid them here the
    way Cartopy does on other maps. Returns (x, y, u, v, crs), or None to
    draw as given."""
    try:
        from esdtools.render.vector_grid import to_grid
        x0, x1, y0, y1 = ax.get_extent(ax.projection)
        nx = max(2, int(density))
        ny = max(2, int(round(nx * abs(y1 - y0) / max(abs(x1 - x0), 1e-9))))
        if abs(y1 - y0) > abs(x1 - x0):
            ny = max(2, int(density))
            nx = max(2, int(round(ny * abs(x1 - x0) / max(abs(y1 - y0), 1e-9))))
        x, y, ug, vg = to_grid(
            tr, ax.projection, (nx, ny), np.asarray(lon, dtype=float),
            np.asarray(lat, dtype=float), np.ma.filled(u, np.nan), np.ma.filled(v, np.nan),
            target_extent=(x0, x1, y0, y1))
        return x, y, np.ma.masked_invalid(ug), np.ma.masked_invalid(vg), ax.projection
    except Exception:                          # noqa: BLE001 - Cartopy's way then
        return None


def _regrid_other_crs(ax, tr, lon, lat, u, v, density: int):
    """Arrows or barbs on a map in another projection: regridded here, as
    Cartopy's quiver/barbs with regrid_shape=density would, but quickly
    (render/vector_grid.py; Cartopy's way took ~14 s for a 0.25-degree field
    in a full-resolution save). Returns (x, y, u, v, crs), or None to leave
    it to Cartopy."""
    try:
        from esdtools.render.vector_grid import quiver_shape, to_grid
        extent = ax.get_extent(ax.projection)
        x, y, ug, vg = to_grid(tr, ax.projection, quiver_shape(ax, density, extent),
                               lon, lat, u, v, extent)
        return x, y, np.ma.masked_invalid(ug), np.ma.masked_invalid(vg), ax.projection
    except Exception:                          # noqa: BLE001 - Cartopy's way then
        return None


def _nothing_shown(q) -> bool:
    """Whether a quiver has no arrow to show (all masked, or none at all)."""
    # matplotlib keeps the mask apart (Quiver.Umask; U itself is filled in).
    try:
        n = int(np.size(q.U))
        mask = getattr(q, "Umask", np.ma.nomask)
    except Exception:                          # noqa: BLE001 - a stand-in quiver
        return False
    if n == 0:
        return True
    return mask is not np.ma.nomask and bool(np.all(mask))


def _draw_vector(ax, d: LayerData, tr, text_color: str = "#1B2638", correct: bool = True):
    from esdtools.core import perf
    s = d.settings
    with perf.step("vectors: prepare the field"):
        lon, lat, u, v = _lon_pm180(d.lon, d.lat, d.u, d.v)
        if correct:
            u, v = earth_to_map_components(u, v, lat)
        u, v = np.ma.masked_invalid(u), np.ma.masked_invalid(v)
    color = s.get("color", "#1B2638")
    alpha = float(s.get("alpha", 1.0))
    z = layer_zorder("vector", s)
    if d.vector_style == "streamlines":
        _draw_streamlines(ax, d, tr, lon, lat, u, v, color, alpha, z)
    elif d.vector_style == "barbs":
        kw = dict(regrid_shape=int(s["barb_density"]), length=float(s["barb_length"]),
                  linewidth=float(s["barb_width"]), color=color,
                  flagcolor=s.get("flag_color") or color, alpha=alpha, zorder=z)
        thin = _thin_same_crs(ax, tr, lon, lat, u, v, kw["regrid_shape"]) \
            if _same_crs(ax, tr) else None
        if thin is None:
            thin = _regrid_other_crs(ax, tr, lon, lat, u, v, kw["regrid_shape"])
        if thin is not None:
            bx, by, bu, bv, bcrs = thin
            ax.barbs(bx, by, bu, bv, transform=bcrs,
                     **{k: val for k, val in kw.items() if k != "regrid_shape"})
        else:
            ax.barbs(lon, lat, u, v, transform=tr, **kw)
        _rec({"call": "barbs", "layer": d, "kw": kw})
    else:
        scale = s.get("arrow_scale")
        edge = s.get("edge_color")
        edge_width = float(s.get("edge_width") or 0)
        explicit_scale = float(scale) if scale else None
        empty = False
        if explicit_scale is None and np.ma.getmaskarray(u).all():
            # Every arrow here is missing (e.g. a regional dataset like CARRA
            # viewed outside its own domain): matplotlib's own auto-scaling
            # averages the visible arrows' lengths to pick one, and an empty
            # average is a RuntimeWarning followed by a NaN scale that then
            # breaks the reference arrow too. Nothing is drawn either way, so
            # any scale does; skip matplotlib's own computation.
            explicit_scale = 1.0
            empty = True
        kw = dict(regrid_shape=int(s["arrow_density"]), color=color, alpha=alpha,
                  width=float(s["arrow_width"]) / 1000.0,
                  headwidth=float(s.get("head_width", 3)),
                  headlength=float(s.get("head_length", 5)),
                  headaxislength=float(s.get("head_length", 5)) * 0.9,
                  edgecolor=edge if (edge and edge_width > 0) else "none",
                  linewidth=edge_width, scale=explicit_scale,
                  pivot=s.get("arrow_pivot", "tail") if s.get("arrow_pivot") in PIVOTS
                  else "tail",
                  angles=s.get("arrow_angles") if s.get("arrow_angles") in ANGLES else "uv",
                  zorder=z)
        thin = _thin_same_crs(ax, tr, lon, lat, u, v, kw["regrid_shape"]) \
            if _same_crs(ax, tr) else None
        if thin is None:
            thin = _regrid_other_crs(ax, tr, lon, lat, u, v, kw["regrid_shape"])
        if thin is not None:
            qx, qy, qu, qv, qcrs = thin
            q = ax.quiver(qx, qy, qu, qv, transform=qcrs,
                          **{k: val for k, val in kw.items() if k != "regrid_shape"})
        else:
            q = ax.quiver(lon, lat, u, v, transform=tr, **kw)
        if explicit_scale is None and _nothing_shown(q):
            # The same as above, after the arrows were thinned to the visible
            # part of the map (Cartopy's regrid_shape, or _thin_same_crs): a
            # zoom onto a part with no data, or a regional dataset outside
            # its domain, leaves every arrow masked, and matplotlib's
            # auto-scale would warn "Mean of empty slice" on every redraw.
            q.scale = 1.0
            empty = True
        entry = _rec({"call": "quiver", "layer": d, "kw": kw, "key": None})
        sink = getattr(_VECTOR_CAPTURE, "sink", None)
        if sink is not None:
            sink[d.index] = {"q": q, "key_value": None, "empty": empty}
        if s.get("key", True):
            value = float(s.get("key_value") or nice_key(d.whole.u, d.whole.v))
            if sink is not None:
                sink[d.index]["key_value"] = value
            x, y, side = key_place(ax, s)
            # The reference arrow matches the plotted arrows' own formatting
            # (fill, edge color, edge width) by default: quiverkey already
            # inherits all three straight from Q's own polykw as long as no
            # "color" override is passed — passing one (even the arrows' own
            # fill) makes matplotlib recolor both the fill AND the edge to
            # that single color, which is what silently ate any edge color
            # the plotted arrows had. So "key_color" is left out entirely
            # unless the user has actually picked a reference-arrow color of
            # its own. Its label defaults to black, not the arrow's color,
            # so it stays legible against the map or the figure's background
            # either way; "key_text_color" overrides that.
            key_text = s.get("key_text_color") or "#000000"
            key_kw = dict(labelpos=side, coordinates="axes", labelcolor=key_text,
                          fontproperties={"size": float(s.get("key_size", 8))})
            key_color = s.get("key_color")
            if key_color:
                key_kw["color"] = key_color
            from esdtools.core.unit_text import shown as shown_units
            label = key_label(value, shown_units(d.units), s)
            # Over the titles, which it may share its row with.
            key_kw["zorder"] = 50
            key = ax.quiverkey(q, x, y, value, label, **key_kw)
            from esdtools.render.label_box import box_behind_key, box_style
            box = box_style(s, "key")
            if box is not None:
                box_behind_key(ax, key, **box)
            if entry is not None:
                entry["key"] = {"x": x, "y": y, "value": value, "label": label, "kw": key_kw,
                                "box": box}


def _draw_streamlines(ax, d: LayerData, tr, lon, lat, u, v, color, alpha, z):
    """Streamlines on any grid: the vectors are regridded onto a regular grid
    in the map's own coordinates (Cartopy's vector_scalar_to_grid, which also
    turns them into the map's frame), then drawn by matplotlib. Curvilinear
    grids and meshes need this; before, they fell back to arrows."""
    from esdtools.render.vector_grid import to_grid

    s = d.settings
    density = float(s["stream_density"])
    n = int(max(20, min(400, 40 * density)))
    x0, x1 = ax.get_xlim()
    y0, y1 = ax.get_ylim()
    uu = np.ma.filled(np.ma.asarray(u, dtype=float), np.nan)
    vv = np.ma.filled(np.ma.asarray(v, dtype=float), np.nan)
    xg, yg, ug, vg = to_grid(tr, ax.projection, (n, n), np.asarray(lon, float),
                             np.asarray(lat, float), uu, vv, (x0, x1, y0, y1))
    kw = dict(density=density, color=color, linewidth=float(s["stream_width"]),
              arrowsize=float(s["stream_arrow"]), zorder=z)
    sp = _Axes.streamplot(ax, xg, yg, np.ma.masked_invalid(ug), np.ma.masked_invalid(vg), **kw)
    if alpha < 1:
        sp.lines.set_alpha(alpha)
        sp.arrows.set_alpha(alpha)
    _rec({"call": "streamplot", "layer": d, "kw": kw, "n": n, "alpha": alpha})
