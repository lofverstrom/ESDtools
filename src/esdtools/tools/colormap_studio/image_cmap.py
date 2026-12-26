"""
image_cmap.py  (Colormap Studio; the From image tab's arithmetic, no Qt)

A colormap from a picture of a colorbar (a screenshot, a figure in a paper):
the colors along a line drawn from one end of the bar to the other, made
into a colormap like the one in the picture.

    rgb = sample_line(img, (x0, y0), (x1, y1))      # STEPS colors, 0..1, start to end
    rgb = trim_ends(rgb)                            # an outline at either end left out
    kind = guess_kind(rgb)                          # "smooth" or "banded"
    stops = smooth_stops(rgb, most=24)              # [(fraction, "#rrggbb"), ...]
    colors = stops_to_colors(stops)                 # 256 colors, evenly spaced
    bands = band_colors(rgb)                        # ["#rrggbb", ...], one per block
    p0, p1 = guess_line(img)                        # where the bar probably is
    name, rev, d = closest(colors, candidates)      # the nearest named colormap

`img`: an H x W x 3 (or 4) array, 0..255 or 0..1 (numpy only).

How it is done:
  * Sampling: STEPS points evenly along the line; at each, the pixels across
    the bar (perpendicular to the line, `across` pixels either side) are
    read and their median taken, so a tick mark, a label's edge or JPEG
    noise at one of them does not color the result.
  * Smooth: the fewest stops whose straight lines (in RGB, as matplotlib
    blends a colormap's colors) stay within `tol` of the samples, measured
    in OKLab (where equal distances look equally different): the
    Ramer-Douglas-Peucker way, splitting where the error is largest.
  * Banded: an edge wherever two neighbouring samples differ by far more
    than they usually do; each block's color is the median of its middle;
    blocks too thin to be a band (an edge's blur, a divider line) are left
    out, and neighbours of one color are joined.

Borrowed: matplotlib.colors for #rrggbb, scipy.ndimage.median_filter for
the running median, the Ramer-Douglas-Peucker simplification (Ramer 1972; Douglas &
Peucker 1973, https://en.wikipedia.org/wiki/Ramer%E2%80%93Douglas%E2%80%93Peucker_algorithm)
and Björn Ottosson's OKLab (https://bottosson.github.io/posts/oklab/), as in
core/color_math.py, here for whole arrays.
"""
from __future__ import annotations

from itertools import pairwise
from typing import Dict, List, Optional, Sequence, Tuple

import numpy as np
from matplotlib import colors as mcolors

from esdtools.core.color_math import srgb_to_oklab

#: Samples along the line.
STEPS = 256
#: Pixels read either side of the line (the bar's width, partly).
ACROSS = 3
#: The most stops a smooth colormap gets (and the fewest).
MOST_STOPS, FEWEST_STOPS = 32, 2
#: How far (OKLab) a smooth colormap may stray from the picture.
SMOOTH_TOL = 0.012
#: Colors this close (OKLab) are one band's.
SAME_BAND = 0.035
#: The most bands kept.
MOST_BANDS = 64


# -- colors -------------------------------------------------------------------
def as_rgb(img) -> np.ndarray:
    """An H x W x 3 float array 0..1 (alpha over white, as a screenshot shows it)."""
    a = np.asarray(img)
    if a.ndim == 2:
        a = np.stack([a, a, a], axis=-1)
    if np.issubdtype(a.dtype, np.integer):
        a = a.astype(float) / 255.0
    else:
        a = a.astype(float)
        if a.max(initial=0.0) > 1.0:
            a = a / 255.0
    if a.shape[-1] >= 4:
        alpha = a[..., 3:4]
        a = a[..., :3] * alpha + (1.0 - alpha)
    return np.clip(a[..., :3], 0.0, 1.0)


def oklab(rgb) -> np.ndarray:
    """N x 3 sRGB 0..1 -> N x 3 OKLab (core/color_math)."""
    return srgb_to_oklab(rgb)


def to_hex(rgb) -> str:
    """"#rrggbb". Borrowed: matplotlib.colors.to_hex (as the rest)."""
    return mcolors.to_hex(np.clip(np.asarray(rgb, float)[:3], 0, 1))


def from_hex(h: str) -> np.ndarray:
    return np.array(mcolors.to_rgb(h), float)


def hex_list(rgb) -> List[str]:
    return [to_hex(c) for c in np.asarray(rgb)]


# -- sampling -----------------------------------------------------------------
def sample_line(img, p0: Sequence[float], p1: Sequence[float], steps: int = STEPS,
                across: int = ACROSS) -> np.ndarray:
    """The colors along p0 -> p1 (pixel x, y), `steps` of them, each the
    median of the pixels across the line there (see the module)."""
    a = np.asarray(img)              # (only the pixels read are made 0..1)
    if a.ndim == 2:
        a = a[..., None]
    h, w = a.shape[:2]
    p0 = np.asarray(p0, float)
    p1 = np.asarray(p1, float)
    d = p1 - p0
    length = float(np.hypot(*d))
    if length < 1e-9:
        y, x = int(np.clip(round(p0[1]), 0, h - 1)), int(np.clip(round(p0[0]), 0, w - 1))
        return np.repeat(_pixels(a, a[y, x][None, :]), max(2, steps), axis=0)
    unit = d / length
    normal = np.array([-unit[1], unit[0]])
    t = np.linspace(0.0, 1.0, max(2, int(steps)))
    centres = p0[None, :] + t[:, None] * d[None, :]
    offsets = np.arange(-int(across), int(across) + 1, dtype=float)
    pts = centres[:, None, :] + offsets[None, :, None] * normal[None, None, :]
    xs = np.clip(np.rint(pts[..., 0]).astype(int), 0, w - 1)
    ys = np.clip(np.rint(pts[..., 1]).astype(int), 0, h - 1)
    return np.median(_pixels(a, a[ys, xs]), axis=1)


def _pixels(_whole, some) -> np.ndarray:
    """Some pixels of an image (gathered, so of its type) made 0..1 RGB."""
    some = np.asarray(some)
    if some.shape[-1] == 1:
        some = np.repeat(some, 3, axis=-1)
    lead = some.shape[:-1]
    # (as a picture one pixel wide: as_rgb takes a 2-D array for gray)
    return as_rgb(some.reshape(-1, 1, some.shape[-1])).reshape(*lead, 3)


def trim_ends(rgb, most: float = 0.04) -> np.ndarray:
    """The samples without an outline (or the page) caught at either end:
    within `most` of an end, samples are dropped up to the last sharp step
    there, when what is inside is steady."""
    rgb = np.asarray(rgb, float)
    n = len(rgb)
    if n < 20:
        return rgb
    lab = oklab(rgb)
    step = np.linalg.norm(np.diff(lab, axis=0), axis=1)
    usual = float(np.median(step)) + 1e-6
    k = max(1, int(round(most * n)))
    sharp = max(0.06, 8 * usual)
    lo, hi = 0, n
    head = np.nonzero(step[:k] > sharp)[0]
    if head.size:
        lo = int(head[-1]) + 1
    tail = np.nonzero(step[n - 1 - k:] > sharp)[0]
    if tail.size:
        hi = n - 1 - k + int(tail[0]) + 1
    if hi - lo < n // 2:
        return rgb
    return rgb[lo:hi]


def guess_line(img) -> Tuple[Tuple[float, float], Tuple[float, float]]:
    """Where the bar probably is: along the picture's long side, through the
    middle of what differs from the page (its corners' color), short of the
    ends. A start for dragging the line, not more."""
    full = np.asarray(img)
    # (a big screenshot looked at every few pixels: enough to find a bar)
    k = max(1, int(np.ceil(max(full.shape[:2]) / 800)))
    if k > 1:
        (x0, y0), (x1, y1) = guess_line(full[::k, ::k])
        return (x0 * k, y0 * k), (x1 * k, y1 * k)
    a = as_rgb(full)
    h, w = a.shape[:2]
    corners = np.array([a[0, 0], a[0, -1], a[-1, 0], a[-1, -1]])
    page = np.median(corners, axis=0)
    differs = np.abs(a - page).max(axis=-1) > 0.08
    colorful = (a.max(axis=-1) - a.min(axis=-1)) > 0.12
    mask = differs & colorful
    if mask.sum() < 10:
        mask = differs
    if mask.sum() < 10:
        if w >= h:
            return (0.05 * w, h / 2.0), (0.95 * w - 1, h / 2.0)
        return (w / 2.0, 0.95 * h - 1), (w / 2.0, 0.05 * h)
    ys, xs = np.nonzero(mask)
    x0, x1 = np.percentile(xs, [1, 99])
    y0, y1 = np.percentile(ys, [1, 99])
    if (x1 - x0) >= (y1 - y0):
        # a band of rows: the one most filled
        rows = mask[:, int(x0):int(x1) + 1].sum(axis=1)
        y = float(np.median(np.nonzero(rows >= 0.8 * rows.max())[0]))
        x0, x1 = _run(differs[int(y)], mask[int(y)], x0, x1)
        pad = 0.01 * (x1 - x0)
        return (float(x0 + pad), y), (float(x1 - pad), y)
    cols = mask[int(y0):int(y1) + 1, :].sum(axis=0)
    x = float(np.median(np.nonzero(cols >= 0.8 * cols.max())[0]))
    y0, y1 = _run(differs[:, int(x)], mask[:, int(x)], y0, y1)
    pad = 0.01 * (y1 - y0)
    # a vertical bar starts at the bottom (where its low values are, as a
    # colorbar is drawn)
    return (x, float(y1 - pad)), (x, float(y0 + pad))


def _run(differs, colorful, lo, hi):
    """Along one row (or column): from the first colorful pixel to the last
    (a pale middle, RdBu's white, is inside), widened while the pixels still
    differ from the page (so a dark or pale end, not colorful, is kept);
    (lo, hi) when nothing there is colorful."""
    hits = np.nonzero(colorful)[0]
    if not hits.size:
        return lo, hi
    a, b = int(hits.min()), int(hits.max())
    while a > 0 and differs[a - 1]:
        a -= 1
    while b < len(differs) - 1 and differs[b + 1]:
        b += 1
    return a, b


# -- smooth -------------------------------------------------------------------
def _stop_error(lab_samples, rgb, i0: int, i1: int) -> Tuple[float, int]:
    """The worst OKLab distance between the samples i0..i1 and the straight
    RGB line between those two, and where it is."""
    if i1 - i0 < 2:
        return 0.0, i0
    t = np.linspace(0.0, 1.0, i1 - i0 + 1)[1:-1, None]
    line = rgb[i0] * (1 - t) + rgb[i1] * t
    err = np.linalg.norm(oklab(line) - lab_samples[i0 + 1:i1], axis=1)
    k = int(np.argmax(err))
    return float(err[k]), i0 + 1 + k


def _denoise(rgb, width: int = 5) -> np.ndarray:
    """A running median along the bar (each channel), for noise and ticks."""
    from scipy.ndimage import median_filter
    rgb = np.asarray(rgb, float)
    if len(rgb) < width * 3:
        return rgb
    return median_filter(rgb, size=(width, 1), mode="nearest")


def smooth_stops(rgb, most: int = 24, tol: float = SMOOTH_TOL) -> List[Tuple[float, str]]:
    """The fewest stops (fraction 0..1, color) that follow the samples
    within `tol`, `most` at most (see the module)."""
    rgb = _denoise(rgb)
    n = len(rgb)
    most = int(max(FEWEST_STOPS, min(MOST_STOPS, most)))
    lab = oklab(rgb)
    keep = {0, n - 1}
    spans = [(0, n - 1)]
    errs = {(0, n - 1): _stop_error(lab, rgb, 0, n - 1)}
    while len(keep) < most:
        span = max(spans, key=lambda s: errs[s][0])
        err, at = errs[span]
        if err <= tol:
            break
        spans.remove(span)
        keep.add(at)
        for s in ((span[0], at), (at, span[1])):
            spans.append(s)
            errs[s] = _stop_error(lab, rgb, *s)
    idx = sorted(keep)
    return [(i / (n - 1), to_hex(rgb[i])) for i in idx]


def stops_to_colors(stops: Sequence[Tuple[float, str]], n: int = 256) -> List[str]:
    """`n` colors evenly along the bar, blended (in RGB) between the stops."""
    pos = np.array([float(p) for p, _c in stops])
    cols = np.array([from_hex(c) for _p, c in stops])
    t = np.linspace(0.0, 1.0, n)
    out = np.stack([np.interp(t, pos, cols[:, k]) for k in range(3)], axis=1)
    return hex_list(out)


def worst_error(rgb, colors: Sequence[str]) -> float:
    """How far (OKLab, the worst place) `colors` is from the samples."""
    a = oklab(_denoise(rgb))
    b = oklab(np.array([from_hex(c) for c in resample(colors, len(a))]))
    return float(np.linalg.norm(a - b, axis=1).max())


def resample(colors: Sequence[str], n: int) -> List[str]:
    cols = np.array([from_hex(c) for c in colors])
    src = np.linspace(0, 1, len(cols))
    t = np.linspace(0, 1, n)
    return hex_list(np.stack([np.interp(t, src, cols[:, k]) for k in range(3)], 1))


# -- banded -------------------------------------------------------------------
def _edges(lab) -> np.ndarray:
    step = np.linalg.norm(np.diff(lab, axis=0), axis=1)
    usual = float(np.median(step))
    return step > max(SAME_BAND * 0.6, 6 * usual)


def band_blocks(rgb) -> List[Tuple[int, int]]:
    """The blocks of steady color, (first, last+1) sample, thin ones left out."""
    rgb = np.asarray(rgb, float)
    n = len(rgb)
    lab = oklab(rgb)
    cut = np.nonzero(_edges(lab))[0] + 1
    bounds = [0] + [int(c) for c in cut] + [n]
    blocks = [(a, b) for a, b in pairwise(bounds) if b > a]
    if not blocks:
        return [(0, n)]
    widths = np.array([b - a for a, b in blocks])
    thin = max(2, int(0.25 * np.median(widths)), int(0.004 * n))
    kept = [blk for blk, wd in zip(blocks, widths, strict=True) if wd >= thin]
    return kept or blocks


def band_colors(rgb, blocks: Optional[List[Tuple[int, int]]] = None) -> List[str]:
    """One color per band (the median of its middle half), neighbours of
    one color joined (see the module)."""
    rgb = np.asarray(rgb, float)
    blocks = band_blocks(rgb) if blocks is None else blocks
    out: List[np.ndarray] = []
    for a, b in blocks:
        q = (b - a) // 4
        mid = rgb[a + q:b - q] if b - a - 2 * q >= 1 else rgb[a:b]
        c = np.median(mid, axis=0)
        if out and np.linalg.norm(oklab(c[None])[0] - oklab(out[-1][None])[0]) < SAME_BAND * 0.5:
            continue
        out.append(c)
    return hex_list(out[:MOST_BANDS])


def bands_uneven(rgb) -> bool:
    """Whether the bands differ much in width (their widths are not kept:
    each band gets the same share of the colormap)."""
    w = np.array([b - a for a, b in band_blocks(rgb)], float)
    if len(w) < 3:
        return False
    inner = w[1:-1] if len(w) > 3 else w      # (the end bands may be cut short)
    return bool(inner.max() > 1.5 * inner.min())


def guess_kind(rgb) -> str:
    """"banded" when the color changes in a few steps and holds between
    them, else "smooth"."""
    rgb = np.asarray(rgb, float)
    if len(rgb) < 8:
        return "smooth"
    lab = oklab(rgb)
    step = np.linalg.norm(np.diff(lab, axis=0), axis=1)
    total = float(step.sum())
    if total < 1e-6:
        return "smooth"
    edges = _edges(lab)
    n_edges = int(edges.sum())
    if n_edges < 1 or n_edges > MOST_BANDS:
        return "smooth"
    in_edges = float(step[edges].sum()) / total
    # (each edge counts as one step; a smooth bar's change is spread over
    # all of them)
    return "banded" if in_edges > 0.6 and n_edges < 0.4 * len(step) else "smooth"


# -- the nearest named colormap -----------------------------------------------
#: closest's candidates in OKLab, kept: id(candidates) -> (the dict, names, K x n x 3)
_LABS: Dict[int, tuple] = {}


def _candidate_labs(candidates: Dict[str, Sequence[str]], n: int):
    got = _LABS.get(id(candidates))
    if got is not None and got[0] is candidates and got[2].shape[1] == n:
        return got[1], got[2]
    names = [k for k, v in candidates.items() if len(v) >= 2]
    labs = np.array([oklab(np.array([from_hex(c) for c in resample(candidates[k], n)]))
                     for k in names]) if names else np.zeros((0, n, 3))
    _LABS.clear()
    _LABS[id(candidates)] = (candidates, names, labs)
    return names, labs


def closest(colors: Sequence[str], candidates: Dict[str, Sequence[str]],
            n: int = 64) -> Tuple[Optional[str], bool, float]:
    """The candidate (name -> its colors) nearest `colors`, forwards or
    reversed: (name, reversed, mean OKLab distance); (None, False, inf)
    when there are none. (The candidates' colors are worked out once for a
    dict: pass the same one again.)"""
    if not candidates or len(colors) < 2:
        return None, False, float("inf")
    names, labs = _candidate_labs(candidates, n)
    if not names:
        return None, False, float("inf")
    mine = oklab(np.array([from_hex(c) for c in resample(colors, n)]))
    fwd = np.linalg.norm(labs - mine[None], axis=-1).mean(axis=1)
    rev = np.linalg.norm(labs[:, ::-1] - mine[None], axis=-1).mean(axis=1)
    i, j = int(np.argmin(fwd)), int(np.argmin(rev))
    if rev[j] < fwd[i]:
        return names[j], True, float(rev[j])
    return names[i], False, float(fwd[i])


def likeness_words(d: float) -> str:
    """How alike, in words, for a mean OKLab distance."""
    if d < 0.02:
        return "nearly the same"
    if d < 0.05:
        return "close"
    if d < 0.10:
        return "somewhat like it"
    return "not much like it"
