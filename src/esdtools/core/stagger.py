"""
stagger.py

Variables on grids a little apart (a staggered grid: velocities on the
cell edges x0, y0, everything else on the centres x1, y1, half a cell away;
ISMIP6, CISM, MOM, ROMS ...) put on one grid, so a formula can combine them
(speed = sqrt(usfc**2 + vsfc**2) / thk) and one can mask another.

    plan = pairs(src_dims, src_coords, dst_dims, dst_coords)
        -> {src_dim: dst_dim} for the dimensions the source has and the
           target hasn't, matched in order (y0 -> y1, x0 -> x1) when their
           coordinates cover about the same stretch; None if they don't
    regrid(values, axis_coords, targets, nearest=False)
        -> values along each paired axis at the target coordinates

How a value is found at a target point, axis by axis (separable):

* linear between the two source points on either side (bilinear on a
  2-D grid), for a quantity that varies smoothly (a velocity, a thickness);
* the nearest source point, for categories (a mask, a basin number: an
  integer variable, or one with flag_values or interpolation "nearest"),
  which mustn't be averaged into numbers they never are;
* a target point beyond the source's ends by up to one source spacing (the
  outer half cell of a staggered grid) takes the end value; further out it
  is missing (NaN).

No Qt, no xarray (numpy only).

Borrowed: numpy.interp's way of finding where each target falls among
the source points (https://numpy.org/doc/stable/reference/generated/numpy.interp.html).
"""
from __future__ import annotations

from typing import Any, Dict, Optional, Sequence

import numpy as np

#: Two axes are the same one, a little apart, when their spacings are alike
#: (within this factor) and their ends at most one spacing apart.
SPACING_RATIO = 2.0


def _span(c) -> Optional[tuple]:
    try:
        c = np.asarray(c, dtype=float).ravel()
    except (TypeError, ValueError):            # (dates, words: not a length)
        return None
    c = c[np.isfinite(c)]
    if c.size < 2:
        return None
    return float(c.min()), float(c.max())


def _step(c) -> float:
    c = np.asarray(c, dtype=float).ravel()
    c = c[np.isfinite(c)]
    return float(np.median(np.abs(np.diff(c)))) if c.size >= 2 else 0.0


def same_axis(a, b) -> bool:
    """Whether coordinates `a` and `b` are one axis, a little apart: spaced
    alike, their ends no more than a spacing apart (x0 between the x1)."""
    sa, sb = _span(a), _span(b)
    if sa is None or sb is None:
        return False
    da, db = _step(a), _step(b)
    if da <= 0 or db <= 0 or max(da, db) / min(da, db) > SPACING_RATIO:
        return False
    reach = 1.01 * max(da, db)
    return abs(sa[0] - sb[0]) <= reach and abs(sa[1] - sb[1]) <= reach


def pairs(src_dims: Sequence[str], src_coords: Dict[str, Any], dst_dims: Sequence[str],
          dst_coords: Dict[str, Any]) -> Optional[Dict[str, str]]:
    """{source dim: target dim} for the source's dimensions the target
    hasn't (in order: y0 -> y1, x0 -> x1), each pair one axis a little apart
    (same_axis); {} when the source's dimensions are all the target's; None
    when they can't be matched."""
    own = [d for d in src_dims if d not in dst_dims]
    if not own:
        return {}
    # Each in turn to the next of the target's own that is the same axis (in
    # the order they come in: y before x in both, as files write them; a
    # time the source hasn't is passed over: it is spread over it).
    free = [d for d in dst_dims if d not in src_dims]
    out: Dict[str, str] = {}
    at = 0
    for s in own:
        if s not in src_coords:
            return None
        while at < len(free) and not (free[at] in dst_coords
                                      and same_axis(src_coords[s], dst_coords[free[at]])):
            at += 1
        if at >= len(free):
            return None
        out[s] = free[at]
        at += 1
    return out


def categorical(dtype=None, attrs: Optional[Dict[str, Any]] = None) -> bool:
    """Whether a variable holds categories (nearest point, never averaged):
    integers, flags, or its file says interpolation "nearest ..."."""
    attrs = attrs or {}
    if dtype is not None and np.issubdtype(np.dtype(dtype), np.integer):
        return True
    if any(k in attrs for k in ("flag_values", "flag_meanings", "flag_meaning",
                                "flag_masks")):
        return True
    return "nearest" in str(attrs.get("interpolation", "")).lower()


def _weights(src, dst, nearest: bool):
    """(lo, hi, w, ok): for each target, the source indices on either side,
    the weight of hi, and whether it is within reach (see the module)."""
    src = np.asarray(src, dtype=float).ravel()
    dst = np.asarray(dst, dtype=float).ravel()
    n = src.size
    if n == 1:
        z = np.zeros(dst.size, dtype=int)
        return z, z, np.zeros(dst.size), np.ones(dst.size, dtype=bool)
    flip = src[-1] < src[0]
    s = src[::-1] if flip else src
    step = float(np.median(np.abs(np.diff(s))))
    pos = np.interp(dst, s, np.arange(n, dtype=float))   # (clamped at the ends)
    ok = (dst >= s[0] - step * (1 + 1e-9)) & (dst <= s[-1] + step * (1 + 1e-9))
    if nearest:
        lo = hi = np.rint(pos).astype(int)
        w = np.zeros(dst.size)
    else:
        lo = np.clip(np.floor(pos).astype(int), 0, n - 1)
        hi = np.clip(lo + 1, 0, n - 1)
        w = pos - lo
    if flip:
        lo, hi = n - 1 - lo, n - 1 - hi
    return lo, hi, w, ok


def regrid(values, axis_coords: Dict[int, tuple], nearest: bool = False) -> np.ndarray:
    """`values` (an array) with each axis in `axis_coords` ({axis: (source
    coordinates, target coordinates)}) taken to the target coordinates, one
    axis after another (see the module). Floats; NaN beyond reach."""
    out = np.asarray(values, dtype=float)
    for axis, (src, dst) in sorted(axis_coords.items()):
        lo, hi, w, ok = _weights(src, dst, nearest)
        a = np.take(out, lo, axis=axis)
        if not nearest:
            b = np.take(out, hi, axis=axis)
            shape = [1] * out.ndim
            shape[axis] = -1
            ww = w.reshape(shape)
            a = a * (1.0 - ww) + b * ww
        shape = [1] * out.ndim
        shape[axis] = -1
        out = np.where(ok.reshape(shape), a, np.nan)
    return out


def describe(plan: Dict[str, str], nearest: bool = False) -> str:
    """The regridding in words: "x0 -> x1, y0 -> y1 (linear)"."""
    if not plan:
        return ""
    how = "the nearest point" if nearest else "linear"
    return ", ".join(f"{s} -> {t}" for s, t in plan.items()) + f" ({how})"
