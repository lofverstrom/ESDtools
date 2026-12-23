"""
quick_render.py

Fast previews while the map is being dragged.

Rotating the map changes the projection, so each frame is a new map.
Drawn with Cartopy, every frame would re-project the land polygons (and
build a gridliner), which takes a few hundred milliseconds. This renderer
draws a close likeness in a few tens of milliseconds instead:

  * the background (solid land and ocean, shaded relief, or plain paper) is
    a raster sampled once per output pixel block: one vectorized inverse
    projection of a pixel grid, then an array lookup into a pre-made
    world image (a land mask rasterized once per session, Cartopy's stock
    image, or the cached Natural Earth relief);
  * coastlines, gridlines and shapes are pre-sampled longitude/latitude
    lines pushed through one vectorized forward projection each, and broken
    where they leave the map or jump across its edge;
  * night shading (and the night lights, when already downloaded) is worked
    out per pixel from the sun's position;
  * everything is clipped to the projection's outline, exactly where the
    full map would put it.

The full-quality map, drawn by the exported code, replaces the preview as
soon as the view settles. Nothing here downloads data: layers whose data
isn't on disk yet are simply left out of the preview. No Qt in this module.
"""
from __future__ import annotations

import math
import os
import threading
import time
import traceback
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from matplotlib.lines import Line2D
from matplotlib.patches import PathPatch
from matplotlib.path import Path

from esdtools.maps import codegen as cg
from esdtools.maps import projections as pj
from esdtools.maps import render_core as rc
from esdtools.maps import shapes as shp

#: The land mask covers the world at this many pixels (0.125 degree cells).
MASK_SIZE = (2880, 1440)
#: Output pixels per background sample, per preview level.
SAMPLE_STEP = {1: 2.0, 2: 4.0}
#: How long a missing data file is remembered before looking again.
RETRY_S = 5.0


class Unavailable(Exception):
    """This view can't be previewed here; draw it the regular way."""


# ---------------------------------------------------------------------------
# World data, loaded once per session (and never downloaded from here)
# ---------------------------------------------------------------------------
_lock = threading.Lock()
_data: Dict[str, Tuple[Any, float]] = {}


def natural_earth_file(category: str, name: str, resolution: str = "110m") -> Optional[str]:
    """The path of a Natural Earth shapefile that is already on disk, or None."""
    import cartopy.io.shapereader  # noqa: F401 - registers the Natural Earth downloader
    from cartopy import config
    downloader = (config.get("downloaders") or {}).get(("shapefile", "natural_earth"))
    if downloader is None:
        return None
    fmt = {"config": config, "category": category, "name": name, "resolution": resolution}
    for getter in ("pre_downloaded_path", "target_path"):
        try:
            path = getattr(downloader, getter)(fmt)
        except Exception:  # noqa: BLE001
            continue
        if path and os.path.exists(str(path)):
            return str(path)
    return None


def _polygons(geom):
    return list(getattr(geom, "geoms", [geom]))


def load_land_mask() -> Optional[np.ndarray]:
    """Land as a boolean world raster (rows north to south), or None."""
    path = natural_earth_file("physical", "land")
    if path is None:
        return None
    import cartopy.io.shapereader as shpreader
    from PIL import Image, ImageDraw
    w, h = MASK_SIZE
    img = Image.new("L", (w, h), 0)
    pen = ImageDraw.Draw(img)

    def pixels(coords):
        xy = np.asarray(coords, dtype=float)[:, :2]
        return list(zip((xy[:, 0] + 180.0) / 360.0 * w, (90.0 - xy[:, 1]) / 180.0 * h, strict=True))

    for geom in shpreader.Reader(path).geometries():
        for poly in _polygons(geom):
            pen.polygon(pixels(poly.exterior.coords), fill=255)
            for ring in poly.interiors:
                pen.polygon(pixels(ring.coords), fill=0)
    return np.asarray(img) > 127


def load_coastlines() -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """All 1:110m coastlines as (lons, lats), pieces separated by NaN."""
    path = natural_earth_file("physical", "coastline")
    if path is None:
        return None
    import cartopy.io.shapereader as shpreader
    pieces: List[np.ndarray] = []
    gap = np.array([[np.nan, np.nan]])
    for geom in shpreader.Reader(path).geometries():
        for line in getattr(geom, "geoms", [geom]):
            pieces.append(np.asarray(line.coords, dtype=float)[:, :2])
            pieces.append(gap)
    if not pieces:
        return None
    xy = np.vstack(pieces)
    return xy[:, 0].copy(), xy[:, 1].copy()


def load_stock_image() -> Optional[np.ndarray]:
    """The picture behind Cartopy's ax.stock_img(), as an RGB array."""
    import cartopy
    from PIL import Image
    base = cartopy.config.get("repo_data_dir")
    if base is None:
        return None
    fname = os.path.join(str(base), "raster", "natural_earth",
                         "50-natural-earth-1-downsampled.png")
    if not os.path.exists(fname):
        return None
    with Image.open(fname) as im:
        return np.asarray(im.convert("RGB"))


def _cached(name: str, loader):
    """A loaded dataset; a missing one is looked for again after a few seconds."""
    with _lock:
        value, when = _data.get(name, (None, -1e9))
        if value is None and time.monotonic() - when > RETRY_S:
            try:
                value = loader()
            except Exception:  # noqa: BLE001
                traceback.print_exc()
                value = None
            _data[name] = (value, time.monotonic())
        return value


def forget() -> None:
    """Drop the loaded data (tests, or after new data arrived)."""
    with _lock:
        _data.clear()


def _npy(path: str) -> Optional[np.ndarray]:
    """A .npy file, memory-mapped (and kept open), or None when it isn't there."""
    if not os.path.exists(path):
        return None
    return _cached(f"npy:{path}", lambda: np.load(path, mmap_mode="r"))


def _raster(path_fn, key: str, lon=None, lat=None, ok=None) -> Optional[np.ndarray]:
    """A stored world image (relief, night lights), memory-mapped, or None.

    Given the sampled points, the overview whose pixels are closest to (but
    not coarser than) the sample spacing is used: smoother, and it reads
    less. The Images... detail setting caps it as it does full-quality maps.
    """
    from esdtools.maps import image_store
    from esdtools.maps import relief
    try:
        path = path_fn(key)
    except Exception:  # noqa: BLE001
        return None
    base = _npy(path)
    if base is None:
        return None
    step = float(relief.DETAILS.get(image_store.detail(), 1))
    if lon is not None and ok is not None and ok.any():
        h, w = base.shape[:2]
        lons, lats = lon[ok], lat[ok]
        span_lon = min(360.0, float(lons.max() - lons.min()))
        span_lat = min(180.0, float(lats.max() - lats.min()))
        pixels = span_lon / 360.0 * w * span_lat / 180.0 * h
        step = max(step, math.sqrt(pixels / max(1, int(ok.sum()))))
    level, image = 1, base
    while level * 2 <= step:
        smaller = _npy(relief.world_overview_path(path, level * 2))
        if smaller is None:
            break
        level, image = level * 2, smaller
    return image


# ---------------------------------------------------------------------------
# Geometry helpers
# ---------------------------------------------------------------------------
def _rgb(hex_color: str) -> np.ndarray:
    """0..255 (float32). Borrowed: matplotlib.colors.to_rgb."""
    from matplotlib.colors import to_rgb
    return np.array(to_rgb(hex_color), dtype=np.float32) * 255.0


def _sample(img: np.ndarray, lon: np.ndarray, lat: np.ndarray) -> np.ndarray:
    """Nearest pixels of a whole-world image (180W..180E, 90N..90S)."""
    h, w = img.shape[:2]
    col = np.floor((lon + 180.0) / 360.0 * w).astype(np.int64) % w
    row = np.clip(np.floor((90.0 - lat) / 180.0 * h).astype(np.int64), 0, h - 1)
    return np.asarray(img[row, col])


def _project(crs, pc, lons, lats, seam: Tuple[float, float]):
    """Lon/lat lines in map coordinates, with NaN wherever they break."""
    with np.errstate(all="ignore"):
        xyz = crs.transform_points(pc, np.asarray(lons, dtype=float),
                                   np.asarray(lats, dtype=float))
    x, y = xyz[:, 0].copy(), xyz[:, 1].copy()
    bad = ~(np.isfinite(x) & np.isfinite(y))
    x[bad] = np.nan
    y[bad] = np.nan
    with np.errstate(invalid="ignore"):
        jumps = np.flatnonzero((np.abs(np.diff(x)) > seam[0]) | (np.abs(np.diff(y)) > seam[1]))
    if jumps.size:
        x = np.insert(x, jumps + 1, np.nan)
        y = np.insert(y, jumps + 1, np.nan)
    return x, y


def _lines(values, fixed: str, step: float = 1.0, limit: float = 90.0):
    """Meridians (fixed="lon", from -limit to limit latitude) or parallels
    (fixed="lat") joined with NaN gaps."""
    lons: List[np.ndarray] = []
    lats: List[np.ndarray] = []
    if fixed == "lon":
        run = np.arange(-limit, limit + 1e-9, step)
        if run[-1] < limit:
            run = np.append(run, limit)
    else:
        run = np.arange(-180.0, 180.0 + 1e-9, step)
    for v in values:
        const = np.full(run.size, float(v))
        a, b = (const, run) if fixed == "lon" else (run, const)
        lons += [a, [np.nan]]
        lats += [b, [np.nan]]
    if not lons:
        return np.empty(0), np.empty(0)
    return np.concatenate(lons), np.concatenate(lats)


def _nice_step(span: float) -> float:
    for step in (1, 2, 3, 5, 10, 15, 20, 30, 45, 60, 90):
        if span / step <= 6:
            return float(step)
    return 90.0


def _sun_altitude(lon, lat, when) -> np.ndarray:
    from esdtools.maps import nightlights
    sun_lat, sun_lon = (math.radians(v) for v in nightlights.sun_position(when))
    la, lo = np.radians(lat), np.radians(lon)
    sin_alt = np.sin(la) * math.sin(sun_lat) + np.cos(la) * math.cos(sun_lat) * np.cos(lo - sun_lon)
    return np.degrees(np.arcsin(np.clip(sin_alt, -1.0, 1.0)))


# ---------------------------------------------------------------------------
# The preview
# ---------------------------------------------------------------------------
def _background(c: Dict[str, Any], lon, lat, ok) -> np.ndarray:
    """RGBA floats (0-255) for the sampled pixels."""
    ny, nx = lon.shape
    rgba = np.zeros((ny, nx, 4), dtype=np.float32)
    pal = cg.palette(c)
    safe_lon = np.where(ok, lon, 0.0)
    safe_lat = np.where(ok, lat, 0.0)
    background = c["background"]
    if background == "none":
        rgba[..., :3] = _rgb(pal["paper"])
        rgba[..., 3] = 255.0
    elif background == "relief":
        from esdtools.maps import relief
        scale = cg.relief_scale(c)
        img = (_raster(relief.relief_cache_path, scale, safe_lon, safe_lat, ok)
               if scale != "110m" else None)
        if img is None:
            img = _cached("stock", load_stock_image)
        if img is None:
            rgba[..., :3] = _rgb(pal["ocean"])
        else:
            rgba[..., :3] = _sample(img, safe_lon, safe_lat)[..., :3]
        rgba[..., 3] = 255.0
    else:
        ocean, land = cg.fill_color(c, "ocean"), cg.fill_color(c, "land")
        if ocean != cg.NO_FILL:
            rgba[..., :3] = _rgb(ocean)
            rgba[..., 3] = 255.0
        mask = _cached("land", load_land_mask) if land != cg.NO_FILL else None
        if mask is not None:
            on_land = _sample(mask, safe_lon, safe_lat)
            rgba[on_land, :3] = _rgb(land)
            rgba[on_land, 3] = 255.0
    return rgba


def _night(c: Dict[str, Any], rgba: np.ndarray, lon, lat, level: int) -> None:
    """Darken the night side, and add the night lights if they are on disk."""
    spec = cg.night_spec(c)
    when = cg.night_time(c)
    altitude = _sun_altitude(np.where(np.isfinite(lon), lon, 0.0),
                             np.where(np.isfinite(lat), lat, 0.0), when)
    if spec["shade"] > 0:
        a = np.where(altitude < -0.83, spec["shade"], 0.0).astype(np.float32)
        # black at opacity a over the current pixel
        out_a = a * 255.0 + rgba[..., 3] * (1.0 - a)
        with np.errstate(invalid="ignore", divide="ignore"):
            keep = np.where(out_a > 0, rgba[..., 3] * (1.0 - a) / np.maximum(out_a, 1e-6), 0.0)
        rgba[..., :3] *= keep[..., None]
        rgba[..., 3] = out_a
    if spec["lights"] and level <= 1:
        from esdtools.maps import nightlights
        fin = np.isfinite(lon) & np.isfinite(lat)
        where = (np.where(fin, lon, 0.0), np.where(fin, lat, 0.0), fin)
        img = _raster(nightlights.night_lights_cache_path, cg.night_detail(c), *where)
        if img is None and cg.night_detail(c) != "low":
            img = _raster(nightlights.night_lights_cache_path, "low", *where)
        if img is None:
            return
        lights = _sample(img, np.where(np.isfinite(lon), lon, 0.0),
                         np.where(np.isfinite(lat), lat, 0.0))[..., :3].astype(np.float32)
        a = (np.clip((-0.83 - altitude) / (6.0 - 0.83), 0.0, 1.0)
             * spec["lights_opacity"]).astype(np.float32)
        out_a = a * 255.0 + rgba[..., 3] * (1.0 - a)
        with np.errstate(invalid="ignore", divide="ignore"):
            rgba[..., :3] = np.where(
                out_a[..., None] > 0,
                (lights * (a * 255.0)[..., None] + rgba[..., :3] * (rgba[..., 3] * (1.0 - a))[..., None])
                / np.maximum(out_a, 1e-6)[..., None], 0.0)
        rgba[..., 3] = out_a


def _grid_lines(c: Dict[str, Any], lon, lat, ok):
    grid = cg.grid_spec(c)
    if grid["mode"] == "manual":
        return grid["lons"], grid["lats"]
    if not ok.any():
        return [], []
    lon_ok, lat_ok = lon[ok], lat[ok]
    lon_span = float(lon_ok.max() - lon_ok.min())
    lat_span = float(lat_ok.max() - lat_ok.min())
    lon_step, lat_step = _nice_step(max(lon_span, 1.0)), _nice_step(max(lat_span, 1.0))
    return cg.every(lon_step, -180.0, 180.0), cg.preset_lats(lat_step)


def render(state: Dict[str, Any], level: int, width: int, height: int, dpr: float,
           only_background: bool = False):
    """(rgba, axes, limits) for a preview of `state`; see the module notes.

    With `only_background`, just the background (land, ocean, relief, night)
    is drawn: the full-quality renderer uses that as a stand-in while the
    real background layer is still drawing, and puts its own sharp lines and
    labels on top.
    """
    c = state["content"]
    crs = pj.build_cached(state["projection"], state["params"])
    pc = pj.plate_carree()
    try:
        ring = np.asarray(crs.boundary.coords, dtype=float)[:, :2]
    except Exception as exc:  # noqa: BLE001
        raise Unavailable(f"no outline: {exc}") from None
    outline = Path(ring, closed=True)

    fig, canvas = rc.new_figure(c, width, height, dpr)
    ax = fig.add_subplot(1, 1, 1)
    ax.set_axis_off()
    ax.set_aspect("equal", adjustable="box")
    x0, x1, y0, y1 = pj.view_limits(crs, state["zoom"], state["ox"], state["oy"])
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    ax.apply_aspect()
    pos = ax.get_position()
    ax_w = pos.width * width * dpr
    ax_h = pos.height * height * dpr
    fx0, fx1, fy0, fy1 = pj.full_limits(crs)
    seam = (0.5 * (fx1 - fx0), 0.5 * (fy1 - fy0))

    # -- the background raster -------------------------------------------
    step = SAMPLE_STEP.get(level, 4.0) * dpr
    nx = int(np.clip(ax_w / step, 16, 1600))
    ny = int(np.clip(ax_h / step, 16, 1200))
    xs = x0 + (np.arange(nx) + 0.5) * (x1 - x0) / nx
    ys = y1 - (np.arange(ny) + 0.5) * (y1 - y0) / ny
    gx, gy = np.meshgrid(xs, ys)
    with np.errstate(all="ignore"):
        ll = pc.transform_points(crs, gx.ravel(), gy.ravel())
    lon = ll[:, 0].reshape(ny, nx)
    lat = ll[:, 1].reshape(ny, nx)
    with np.errstate(invalid="ignore"):
        ok = np.isfinite(lon) & np.isfinite(lat) & (np.abs(lat) <= 90.0001)
    rgba = _background(c, lon, lat, ok)
    if c.get("daynight"):
        _night(c, rgba, lon, lat, level)
    rgba[~ok, 3] = 0.0
    image = np.clip(rgba, 0, 255).astype(np.uint8)
    # Scale the samples to the map's exact pixel size once (Pillow is quick at
    # that) and pin them to the figure, so Matplotlib has nothing to resample.
    from PIL import Image
    fig_w, fig_h = width * dpr, height * dpr
    left, bottom = pos.x0 * fig_w, pos.y0 * fig_h
    out_w = max(1, int(round(pos.x1 * fig_w)) - int(round(left)))
    out_h = max(1, int(round(pos.y1 * fig_h)) - int(round(bottom)))
    scaled = np.asarray(Image.fromarray(image, "RGBA").resize((out_w, out_h), Image.BILINEAR))
    im = fig.figimage(scaled, xo=int(round(left)), yo=int(round(bottom)),
                      origin="upper", zorder=-1)
    im.set_clip_path(outline, ax.transData)

    if only_background:
        ax.set_xlim(x0, x1)
        ax.set_ylim(y0, y1)
        canvas.draw()
        return rc.finish(canvas, ax, dpr)

    # -- lines --------------------------------------------------------------
    def add_line(lons, lats, zorder, **style):
        if len(lons) == 0:
            return
        x, y = _project(crs, pc, lons, lats, seam)
        line = Line2D(x, y, zorder=zorder, **style)
        ax.add_line(line)
        line.set_clip_path(outline, ax.transData)

    if c["gridlines"]:
        spec = cg.line_spec(c, "gridlines")
        color, width_pt = cg.line_style(c, "gridlines")
        alpha = cg.GRID_ALPHA[cg.resolve_style(c["style"])] if not spec.get("color") else 1.0
        lons, lats = _grid_lines(c, lon, lat, ok)
        grid = cg.grid_spec(c)
        top = grid["max_lat"]
        mlon, mlat = _lines(lons, "lon", limit=top)
        plon, plat = _lines([v for v in lats if abs(v) <= top + 1e-9], "lat")
        add_line(np.concatenate([mlon, plon]), np.concatenate([mlat, plat]),
                 cg.GRID_TOP_ZORDER if grid["top"] else 2.5,
                 color=color, alpha=alpha, linewidth=width_pt, linestyle=spec["style"])
    for m in cg.marked_on(c):
        # Marked latitude / longitude lines (codegen.marked_lines), on top.
        mlon, mlat = _lines([m["value"]], m["axis"])
        add_line(mlon, mlat, cg.GRID_TOP_ZORDER, color=m["color"], linewidth=m["width"],
                 linestyle=m["style"])
    if c["coastlines"]:
        coast = _cached("coast", load_coastlines)
        if coast is not None:
            color, width_pt = cg.line_style(c, "coastlines")
            add_line(coast[0], coast[1], 3, color=color, linewidth=width_pt)

    great = bool(c.get("shapes_great_circle"))
    for s in cg.visible_shapes(c):
        gc = great and s["kind"] in shp.NODE_KINDS
        lons, lats = shp.shape_outline(s["kind"], s["points"], s["size"], gc)
        x, y = _project(crs, pc, lons, lats, seam)
        if s["kind"] != "line" and s["fill"] != "none" and np.isfinite(x).all():
            patch = PathPatch(Path(np.column_stack([x, y]), closed=True),
                              facecolor=shp.rgba(s["fill"], s["fill_alpha"]),
                              edgecolor="none", zorder=4)
            ax.add_patch(patch)
            patch.set_clip_path(outline, ax.transData)
        if s["width"] > 0 and s["edge"] != "none":
            # The edge alone: no line out to a pole the shape goes round.
            lons, lats = shp.shape_outline(s["kind"], s["points"], s["size"], gc,
                                           over_pole=False)
            x, y = _project(crs, pc, lons, lats, seam)
            line = Line2D(x, y, color=s["edge"], linewidth=s["width"],
                          linestyle=s["style"], zorder=4.1)
            ax.add_line(line)
            line.set_clip_path(outline, ax.transData)

    pal = cg.palette(c)
    edge = Line2D(ring[:, 0], ring[:, 1], color=pal["outline"], linewidth=0.8, zorder=10)
    edge.set_clip_on(False)                 # like Cartopy's outline, drawn in full
    ax.add_line(edge)
    ax.set_xlim(x0, x1)
    ax.set_ylim(y0, y1)
    canvas.draw()
    return rc.finish(canvas, ax, dpr)
