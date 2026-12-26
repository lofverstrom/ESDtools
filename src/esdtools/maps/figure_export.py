"""
figure_export.py

Save the current view as an image or vector file.

The figure is built exactly as the exported script builds it (same figure
size, same drawing code), so a saved PNG matches what "Export code" would
produce. Nothing here touches Qt; the window runs it on a background thread.
"""
from __future__ import annotations

import copy
import urllib.error
from typing import Any, Dict, Tuple

from esdtools.maps import codegen as cg
from esdtools.maps import projections as pj

#: format key -> (label, file extension, is it a raster format)
FORMATS: Dict[str, Tuple[str, str, bool]] = {
    "png": ("PNG", "png", True),
    "pdf": ("PDF", "pdf", False),
    "svg": ("SVG", "svg", False),
    "jpg": ("JPEG", "jpg", True),
}
DPI_CHOICES = (150, 300, 600)
#: A resolution typed in (Save figure's "Custom"): within these.
DPI_MIN, DPI_MAX = 50, 2400
WIDTH_MIN, WIDTH_MAX = 3.0, 30.0
#: "Tight" margins: the white space around everything drawn trimmed off,
#: leaving this much (inches), titles, labels and colorbars included.
TIGHT_PAD_IN = 0.06
DEFAULT_OPTIONS: Dict[str, Any] = {
    "format": "png", "dpi": 300, "width": 10.0, "transparent": False, "tight": False,
}


def normalize_options(opts: Dict[str, Any]) -> Dict[str, Any]:
    out = dict(DEFAULT_OPTIONS)
    if opts.get("format") in FORMATS:
        out["format"] = opts["format"]
    try:
        dpi = int(round(float(opts.get("dpi", out["dpi"]))))
        out["dpi"] = min(DPI_MAX, max(DPI_MIN, dpi))
    except (TypeError, ValueError):
        pass
    out["tight"] = bool(opts.get("tight", False))
    try:
        out["width"] = round(pj.clamp(float(opts.get("width", out["width"])),
                                      WIDTH_MIN, WIDTH_MAX), 1)
    except (TypeError, ValueError):
        pass
    out["transparent"] = bool(opts.get("transparent")) and out["format"] != "jpg"
    return out


def figure_inches(state: Dict[str, Any], width: float) -> Tuple[float, float]:
    """(width, height) in inches, as the exported script would size it."""
    st = cg.normalize(state)
    crs = pj.build(st["projection"], st["params"])
    c = st["content"]
    return cg.figure_size(crs, c["gridlines"] and c["labels"], width)


def pixel_size(state: Dict[str, Any], opts: Dict[str, Any]) -> Tuple[int, int]:
    w, h = figure_inches(state, opts["width"])
    return int(round(w * opts["dpi"])), int(round(h * opts["dpi"]))


def _draw_and_save(state: Dict[str, Any], path: str, opts: Dict[str, Any]) -> None:
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    crs = pj.build(state["projection"], state["params"])
    c = state["content"]
    fw, fh = cg.figure_size(crs, c["gridlines"] and c["labels"], opts["width"])
    pal = cg.palette(c)
    fig = Figure(figsize=(fw, fh), facecolor=pal["figure"])
    FigureCanvasAgg(fig)
    # Fixed margins (as on screen) rather than a trimmed bounding box, so the
    # file is exactly the size the dialog promised.
    if c["gridlines"] and c["labels"]:
        fig.subplots_adjust(left=0.07, right=0.93, bottom=0.06, top=0.94)
    else:
        fig.subplots_adjust(left=0.02, right=0.98, bottom=0.02, top=0.98)
    ax = fig.add_subplot(1, 1, 1, projection=crs)
    ns = cg.exec_namespace(state)
    ns["ax"] = ax
    # Resample relief images to the output's own resolution (vector output
    # still embeds them as pictures, so give those 300 dpi).
    raster = FORMATS[opts["format"]][2]
    regrid = int(min(4000, max(800, fw * (opts["dpi"] if raster else 300))))
    code = "\n".join(cg.body_lines(state, crs, "ax", 0, regrid=regrid))
    exec(compile(code, "<save figure>", "exec"), ns)  # noqa: S102
    transparent = opts["transparent"]
    if transparent:
        # Only the paper around the map goes see-through. Matplotlib's own
        # transparent=True would also clear the map's background patch,
        # which is where the Solid ocean color lives.
        fig.patch.set_alpha(0.0)
        if c["background"] == "none":
            ax.patch.set_alpha(0.0)     # "None" really means no fill here
    extra = {"bbox_inches": "tight", "pad_inches": TIGHT_PAD_IN} if opts.get("tight") else {}
    fig.savefig(path, format=opts["format"] if opts["format"] != "jpg" else "jpeg",
                dpi=opts["dpi"],
                facecolor="none" if transparent else pal["figure"],
                transparent=False, **extra)


def save_figure(state: Dict[str, Any], path: str, opts: Dict[str, Any]) -> Dict[str, Any]:
    """Draw `state` and write it to `path`.

    Returns the state actually drawn: if Cartopy cannot label gridlines on
    this projection, the figure is saved without labels rather than not at
    all, and the caller can tell from the returned state.
    """
    opts = normalize_options(opts)
    st = cg.normalize(state)
    try:
        _draw_and_save(st, path, opts)
        return st
    except Exception as exc:  # noqa: BLE001
        c = st["content"]
        if not (c["gridlines"] and c["labels"]) or isinstance(
                exc, (OSError, urllib.error.URLError)):
            raise
    retry = copy.deepcopy(st)
    retry["content"]["labels"] = False
    _draw_and_save(retry, path, opts)
    return retry
