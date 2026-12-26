"""
render_core.py

Drawing a view into an RGBA image, with no Qt involved, so that it can run
on a background thread or in a separate render process.

Two kinds of drawing:

  * full quality (level 0): runs exactly the code the exporter writes, on a
    Cartopy GeoAxes;
  * previews while the map moves (levels 1 and 2): the fast raster renderer
    in quick_render.py, falling back to the exported code with the heavy
    layers left out when that renderer can't be used.

Full-quality maps are drawn in layers (codegen.LAYERS): the background,
the features over it, gridlines and labels, coastlines, shapes, cities and
the map outline each go on their own transparent image, and the images are
stacked with `composite()`. The window keeps the layers it has drawn, so
changing one overlay (the labels, say) redraws only that layer and reuses the
others. `layer_plan()` says which layers a view needs and what identifies
each one.

`render()` and `render_layer()` take and return plain dicts so that requests
and results can be sent to another process.
"""
from __future__ import annotations

import copy
import json
import socket
import time
import traceback
import urllib.error
from typing import Any, Dict, List, Optional, Tuple

import numpy as np
from matplotlib.backends.backend_agg import FigureCanvasAgg
from matplotlib.figure import Figure

from esdtools.maps import codegen as cg
from esdtools.maps import projections as pj


#: Figure margins on screen. They always leave room for gridline labels, so the
#: map keeps the same size and place whether or not labels are shown.
MARGINS = {"left": 0.07, "right": 0.93, "bottom": 0.06, "top": 0.94}

#: Layers drawn even when they have no statements of their own: the
#: background paints the figure and the map's face, the frame its outline.
ALWAYS_DRAWN = ("background", "frame")


def friendly_error(exc: BaseException) -> str:
    if isinstance(exc, (socket.timeout, TimeoutError)):
        return ("Timed out downloading Natural Earth map data. "
                "Check your connection and try again.")
    if isinstance(exc, urllib.error.URLError):
        reason = getattr(exc, "reason", exc)
        if "CERTIFICATE" in str(reason).upper():
            return ("Couldn't download Natural Earth data: SSL certificates aren't set up "
                    "for this Python. On macOS, run 'Install Certificates.command' "
                    "from your Python folder, or use a conda environment.")
        return f"Couldn't download Natural Earth map data ({reason})."
    text = str(exc).strip()
    msg = text.splitlines()[0] if text else type(exc).__name__
    return msg if len(msg) <= 160 else msg[:157] + "..."


def new_figure(content: Dict[str, Any], width: int, height: int, dpr: float):
    """A figure the size of the map widget, with the same margins every time.

    Previews and full renders share this, so that the map sits in exactly
    the same place whichever drew it.
    """
    pal = cg.palette(content)
    dpi = 100.0 * dpr
    # Matplotlib rounds the pixel size down; a hair extra keeps e.g. 4.6 in
    # at 100 dpi from coming out 459 pixels tall.
    w_px, h_px = round(width * dpr) + 0.01, round(height * dpr) + 0.01
    fig = Figure(figsize=(w_px / dpi, h_px / dpi), dpi=dpi, facecolor=pal["figure"])
    canvas = FigureCanvasAgg(fig)
    # Always leave room for grid labels, so that the map keeps its size and
    # position whether or not labels are shown.
    fig.subplots_adjust(**MARGINS)
    return fig, canvas


def finish(canvas, ax, dpr: float):
    """(rgba array, axes rectangle in logical pixels, axis limits) after drawing."""
    buf = np.asarray(canvas.buffer_rgba())
    rgba = np.array(buf, copy=True)            # the figure's buffer dies with it
    h_px = rgba.shape[0]
    x0, y0, x1, y1 = ax.bbox.extents           # device pixels, origin bottom-left
    axes = (x0 / dpr, (h_px - y1) / dpr, (x1 - x0) / dpr, (y1 - y0) / dpr)
    limits = tuple(float(v) for v in (*ax.get_xlim(), *ax.get_ylim()))
    return rgba, tuple(float(v) for v in axes), limits


def regrid_for(width: int, dpr: float) -> int:
    """How many pixels across images are resampled to for a map this wide."""
    return int(min(2400, max(600, width * dpr)))


def draw_exported(state: Dict[str, Any], level: int, width: int, height: int, dpr: float):
    """Draw by running the exported code (`level` leaves out heavy layers)."""
    crs = pj.build_cached(state["projection"], state["params"])
    fig, canvas = new_figure(state["content"], width, height, dpr)
    ax = fig.add_subplot(1, 1, 1, projection=crs)
    ns = cg.exec_namespace(state)
    ns["ax"] = ax
    code = "\n".join(cg.body_lines(state, crs, "ax", level, regrid=regrid_for(width, dpr)))
    exec(compile(code, "<map view>", "exec"), ns)  # noqa: S102
    canvas.draw()
    return finish(canvas, ax, dpr)


def draw(state: Dict[str, Any], level: int, width: int, height: int, dpr: float):
    """(rgba, axes, limits) for one view at one level of detail."""
    if level > 0:
        from esdtools.maps import quick_render
        try:
            return quick_render.render(state, level, width, height, dpr)
        except quick_render.Unavailable:
            pass
        except Exception:  # noqa: BLE001 - a preview must never take the map down
            traceback.print_exc()
    return draw_exported(state, level, width, height, dpr)


def render(req: Dict[str, Any]) -> Dict[str, Any]:
    """Draw a request {seq, state, level, width, height, dpr} into a result dict."""
    t0 = time.perf_counter()
    state, level = req["state"], req["level"]
    res: Dict[str, Any] = {"seq": req["seq"], "state": state, "level": level,
                           "seconds": 0.0, "rgba": None, "axes": (0, 0, 1, 1),
                           "limits": (0, 1, 0, 1), "error": "", "labels_dropped": False}
    args: Tuple = (req["width"], req["height"], req["dpr"])
    try:
        res["rgba"], res["axes"], res["limits"] = draw(state, level, *args)
    except Exception as exc:  # noqa: BLE001
        c = state["content"]
        retried = False
        # Some Cartopy versions cannot label gridlines on some projections.
        # Only worth retrying for errors that aren't about downloading data.
        if (level == 0 and c["gridlines"] and c["labels"]
                and not isinstance(exc, (OSError, urllib.error.URLError))):
            retry = copy.deepcopy(state)
            retry["content"]["labels"] = False
            try:
                res["rgba"], res["axes"], res["limits"] = draw(retry, 0, *args)
                res["state"] = retry
                res["labels_dropped"] = True
                retried = True
            except Exception as exc2:  # noqa: BLE001
                exc = exc2
        if not retried:
            traceback.print_exception(type(exc), exc, exc.__traceback__)
            res["error"] = friendly_error(exc)
    res["seconds"] = time.perf_counter() - t0
    return res


# ---------------------------------------------------------------------------
# Layers
# ---------------------------------------------------------------------------
def slow_background(state: Dict[str, Any]) -> bool:
    """True when this view's background is one of the slow ones.

    Those are worth showing the rest of the map over while they draw: the
    shaded relief, the night lights, and the High-detail land fill.
    """
    c = state["content"]
    if cg.needs_relief_helper(state):
        return True
    if c.get("daynight") and cg.night_spec(c)["lights"]:
        return True
    return (c["background"] == "fill" and cg.fill_scale(c) == "10m"
            and cg.fill_color(c, "land") != cg.NO_FILL)


def background_stand_in(state: Dict[str, Any], width: int, height: int, dpr: float):
    """A quick raster background to show until the real one is drawn, or None.

    It sits in exactly the same place as the real background, so the sharp
    layers drawn over it line up either way.
    """
    from esdtools.maps import quick_render
    try:
        return quick_render.render(state, 1, width, height, dpr, only_background=True)
    except Exception:  # noqa: BLE001 - a stand-in must never take the map down
        traceback.print_exc()
        return None



def layer_plan(state: Dict[str, Any], width: int, height: int,
               dpr: float) -> List[Tuple[str, tuple]]:
    """[(layer, key)] for the layers a full-quality view needs, bottom first.

    A layer's key holds everything its image depends on: the projection, the
    image size, the color style and the layer's own statements (which carry
    the view, colors, widths and data). Two views whose layer has the same
    key have the same image, so it can be reused. Layers with nothing to
    draw are left out.
    """
    crs = pj.build_cached(state["projection"], state["params"])
    sections = cg.body_sections(state, crs, "ax", 0, regrid_for(width, dpr))
    view = tuple(line for name, line in sections if name == "view")
    base = (state["projection"], json.dumps(state["params"], sort_keys=True, default=float),
            cg.resolve_style(state["content"]["style"]), int(width), int(height),
            round(float(dpr), 4), view)
    plan = []
    for layer in cg.LAYERS:
        code = tuple(line for name, line in sections if name == layer)
        if code or layer in ALWAYS_DRAWN:
            plan.append((layer, base + (layer, code)))
    return plan


def _crop(rgba: np.ndarray) -> Tuple[np.ndarray, Tuple[int, int]]:
    """The part of a transparent image that has anything on it, and where it goes."""
    alpha = rgba[..., 3]
    rows = np.flatnonzero(alpha.any(axis=1))
    if not rows.size:
        return np.zeros((0, 0, 4), dtype=np.uint8), (0, 0)
    cols = np.flatnonzero(alpha.any(axis=0))
    y0, y1 = int(rows[0]), int(rows[-1]) + 1
    x0, x1 = int(cols[0]), int(cols[-1]) + 1
    if (x0, y0, x1, y1) == (0, 0, rgba.shape[1], rgba.shape[0]):
        return rgba, (0, 0)
    return np.ascontiguousarray(rgba[y0:y1, x0:x1]), (x0, y0)


def draw_layer(state: Dict[str, Any], layer: str, width: int, height: int, dpr: float):
    """(rgba, (x, y), axes, limits) for one layer of a full-quality view.

    Every layer but the background is drawn on a transparent figure and
    cropped to what it covers; (x, y) is where the crop goes, in device
    pixels.
    """
    crs = pj.build_cached(state["projection"], state["params"])
    fig, canvas = new_figure(state["content"], width, height, dpr)
    ax = fig.add_subplot(1, 1, 1, projection=crs)
    if layer != "background":
        fig.patch.set_visible(False)
        ax.patch.set_visible(False)
    if layer != "frame":
        try:
            ax.spines["geo"].set_visible(False)
        except (KeyError, AttributeError):
            pass
    ns = cg.exec_namespace(state)
    ns["ax"] = ax
    code = "\n".join(cg.body_lines(state, crs, "ax", 0, regrid=regrid_for(width, dpr),
                                   layers=[layer]))
    exec(compile(code, f"<map layer {layer}>", "exec"), ns)  # noqa: S102
    canvas.draw()
    rgba, axes, limits = finish(canvas, ax, dpr)
    if layer == "background":
        return rgba, (0, 0), axes, limits
    crop, offset = _crop(rgba)
    return crop, offset, axes, limits


def render_layer(req: Dict[str, Any], layer: str) -> Dict[str, Any]:
    """Draw one layer of a request {seq, state, width, height, dpr} into a dict.

    If the gridlines fail with labels (some Cartopy versions can't label
    some projections), they are drawn again without, and the result says so
    and carries the state without labels.
    """
    t0 = time.perf_counter()
    state = req["state"]
    res: Dict[str, Any] = {"layer": layer, "state": state, "rgba": None, "offset": (0, 0),
                           "axes": (0, 0, 1, 1), "limits": (0, 1, 0, 1), "error": "",
                           "labels_dropped": False, "seconds": 0.0}
    args = (req["width"], req["height"], req["dpr"])

    def run(st):
        res["rgba"], res["offset"], res["axes"], res["limits"] = draw_layer(st, layer, *args)

    try:
        run(state)
    except Exception as exc:  # noqa: BLE001
        c = state["content"]
        retried = False
        if (layer == "grid" and c["gridlines"] and c["labels"]
                and not isinstance(exc, (OSError, urllib.error.URLError))):
            retry = copy.deepcopy(state)
            retry["content"]["labels"] = False
            try:
                run(retry)
                res["state"] = retry
                res["labels_dropped"] = True
                retried = True
            except Exception as exc2:  # noqa: BLE001
                exc = exc2
        if not retried:
            traceback.print_exception(type(exc), exc, exc.__traceback__)
            res["error"] = friendly_error(exc)
    res["seconds"] = time.perf_counter() - t0
    return res


def composite(layers: List[Tuple[np.ndarray, Tuple[int, int]]]) -> Optional[np.ndarray]:
    """Stack layer images, bottom first, into one RGBA image.

    The first layer is the full-size background; the others are placed at
    their offsets. Matplotlib's images have straight (not premultiplied)
    alpha, which is what Pillow's compositing expects.
    """
    from PIL import Image
    if not layers:
        return None
    base = Image.fromarray(np.array(layers[0][0], dtype=np.uint8, copy=True), "RGBA")
    for rgba, (x, y) in layers[1:]:
        if rgba is None or rgba.size == 0:
            continue
        base.alpha_composite(Image.fromarray(np.ascontiguousarray(rgba), "RGBA"),
                             dest=(int(x), int(y)))
    return np.asarray(base)


# ---------------------------------------------------------------------------
# Render processes
# ---------------------------------------------------------------------------
def process_init(timeout: float) -> None:
    """Runs once in each render process."""
    import matplotlib
    matplotlib.use("Agg")
    socket.setdefaulttimeout(timeout)


def process_warm_up() -> bool:
    """Import the heavy libraries ahead of the first real render."""
    import cartopy.crs  # noqa: F401
    import cartopy.feature  # noqa: F401
    import matplotlib.pyplot  # noqa: F401
    return True


def prefs() -> Dict[str, Any]:
    """The app preferences a render process needs to draw like the window."""
    from esdtools.maps import image_store
    from esdtools.core import unit_text
    return {"style": cg.resolve_style("auto"), "image_detail": image_store.detail(),
            # Settings > Tidy units and Units in: a render process is started
            # fresh (with the defaults), so they travel with each drawing
            "tidy_units": unit_text.ENABLED, "unit_brackets": unit_text.BRACKETS}


def apply_prefs(given) -> None:
    """Use preferences from prefs() (or just an automatic style name)."""
    from esdtools.maps import image_store
    if isinstance(given, str):
        given = {"style": given}
    if given.get("style"):
        cg.set_auto_style(given["style"])
    if given.get("image_detail"):
        image_store.set_detail(given["image_detail"])
    if "tidy_units" in given or "unit_brackets" in given:
        from esdtools.core import unit_text
        unit_text.ENABLED = bool(given.get("tidy_units", unit_text.ENABLED))
        unit_text.BRACKETS = str(given.get("unit_brackets", unit_text.BRACKETS))


def process_render(req: Dict[str, Any], given) -> Dict[str, Any]:
    """render() in a render process; the image travels back as bytes."""
    apply_prefs(given)
    res = render(req)
    rgba = res.pop("rgba")
    res["rgba_bytes"] = None if rgba is None else (rgba.tobytes(), rgba.shape)
    return res


def process_render_layer(req: Dict[str, Any], layer: str, given) -> Dict[str, Any]:
    """render_layer() in a render process; the image travels back as bytes."""
    apply_prefs(given)
    res = render_layer(req, layer)
    rgba = res.pop("rgba")
    res["rgba_bytes"] = None if rgba is None else (rgba.tobytes(), rgba.shape)
    return res


def from_bytes(data) -> Optional[np.ndarray]:
    """The image a render process sent back (see process_render)."""
    if data is None:
        return None
    raw, shape = data
    return np.frombuffer(raw, dtype=np.uint8).reshape(shape)
