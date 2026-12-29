"""
recolor.py

Colormap Studio's Recolor without Qt: a colormap given new colors at its
start, middle and end, keeping how the original steps from one to the next.
RdBu with its blues swapped for yellows climbs in lightness and colorfulness
just as the blues did, so the new colormap reads the same way. Or, from no
colormap at all, a smooth colormap through three colors.

    recolor(colors, start, end, middle=None, lightness="original") -> [hex]
    smooth(start, end, middle=None, n=256) -> [hex]
    ends(colors, two_sided) -> (start, middle, end)   the original's own colors
    two_sided(colors) -> bool         the middle lighter (or darker) than both ends
    other_side(color) -> hex          as light and as colorful, the opposite hue
    lightness_of(colors) -> [0..1]    what the colormap looks like in grey

How (in OKLab, where equal steps look equal: Ottosson 2020,
https://bottosson.github.io/posts/oklab/; core/color_math.py):

* The colormap is cut into arms that run from its middle out to each end (a
  two-sided colormap such as RdBu), or one arm from its start to its end.
* Along an arm, each color is measured as a step: how far it has gone from
  the arm's first color to its last in lightness (pL) and in colorfulness
  (chroma, pC), and how its hue drifts from the last color's.
* The new arm takes the same steps between the new colors. Lightness
  "original" keeps each color's lightness exactly (the picked colors give
  the hue and how colorful: the map looks the same in grey); "mine" stretches
  the original's lightness steps to run between the picked colors' own.
* A color a screen can't show (a dark, strong yellow) keeps its lightness and
  hue and loses only as much colorfulness as it must.

No Qt in here.
"""
from __future__ import annotations

from typing import List, Optional, Sequence, Tuple

import numpy as np

from esdtools.core import color_math as CM

#: Colors in a recolored colormap.
N = 256
#: The middle counts as lighter (or darker) than both ends by this much
#: (OKLab lightness, 0 to 1): a two-sided colormap.
TWO_SIDED_STEP = 0.08
#: An arm whose ends differ by less than this in lightness (or chroma) is
#: measured along its length instead.
FLAT_L = 0.03
FLAT_C = 0.02
#: Below this chroma an end color has no hue to speak of (white, grey, black).
GREY_C = 0.015
#: ... and below this one a color's hue isn't followed along an arm.
HUE_C = 0.003
#: Steps further beyond an arm's ends than this (viridis' chroma dips well
#: below both ends' in the middle) mean the arm isn't a climb from one end to
#: the other: its own ups and downs are kept and shifted instead.
STEP_RANGE = (-0.25, 1.75)


# ---------------------------------------------------------------------------
# Colors <-> OKLab
# ---------------------------------------------------------------------------
def _lab(colors: Sequence[str]) -> np.ndarray:
    rgb = np.array([CM.hex_to_rgb(c) for c in colors], dtype=float)
    return CM.srgb_to_oklab(rgb)


def _hex(lab: np.ndarray) -> List[str]:
    rgb = CM.linear_to_srgb(CM.oklab_to_linear(lab))
    return [CM.rgb_to_hex(tuple(float(v) for v in row)) for row in rgb]


def _in_gamut(lab: np.ndarray) -> np.ndarray:
    lin = CM.oklab_to_linear(lab)
    return np.all((lin >= -1e-4) & (lin <= 1 + 1e-4), axis=-1)


def _fit(lab: np.ndarray) -> np.ndarray:
    """Each color as colorful as it can be on a screen: lightness and hue kept,
    chroma cut until it fits (a bisection on each color's chroma)."""
    lab = np.array(lab, dtype=float)
    lab[:, 0] = np.clip(lab[:, 0], 0.0, 1.0)
    bad = ~_in_gamut(lab)
    if not bad.any():
        return lab
    lo = np.zeros(bad.sum())
    hi = np.ones(bad.sum())
    part = lab[bad]
    for _ in range(24):
        mid = (lo + hi) / 2
        trial = part.copy()
        trial[:, 1:] *= mid[:, None]
        ok = _in_gamut(trial)
        lo = np.where(ok, mid, lo)
        hi = np.where(ok, hi, mid)
    part[:, 1:] *= lo[:, None]
    lab[bad] = part
    return lab


def _lch(lab: np.ndarray):
    C = np.hypot(lab[..., 1], lab[..., 2])
    h = np.arctan2(lab[..., 2], lab[..., 1])
    return lab[..., 0], C, h


def _wrap(angle):
    """An angle (radians) to -pi..pi."""
    return (angle + np.pi) % (2 * np.pi) - np.pi


# ---------------------------------------------------------------------------
# What a colormap is like
# ---------------------------------------------------------------------------
def lightness_of(colors: Sequence[str]) -> List[float]:
    """Each color's OKLab lightness (0 black to 1 white): the colormap in grey."""
    return [float(v) for v in _lab(colors)[:, 0]]


def two_sided(colors: Sequence[str]) -> bool:
    """A diverging colormap: its middle lighter (or darker) than both ends."""
    if len(colors) < 3:
        return False
    L = _lab([colors[0], colors[len(colors) // 2], colors[-1]])[:, 0]
    return bool(L[1] > max(L[0], L[2]) + TWO_SIDED_STEP or
                L[1] < min(L[0], L[2]) - TWO_SIDED_STEP)


def ends(colors: Sequence[str], two: bool) -> Tuple[str, Optional[str], str]:
    """The original's start, middle (two-sided only) and end colors."""
    mid = colors[len(colors) // 2] if two else None
    return CM.norm_hex(colors[0]), (CM.norm_hex(mid) if mid else None), \
        CM.norm_hex(colors[-1])


def other_side(color: str) -> str:
    """As light and as colorful, the opposite hue (for a balanced two-sided map)."""
    L, C, H = CM.to_oklch(color)
    return CM.from_oklch(L, C, (H + 180.0) % 360.0)


# ---------------------------------------------------------------------------
# One arm
# ---------------------------------------------------------------------------
def _climb(old: np.ndarray, flat: float) -> Optional[np.ndarray]:
    """How far each value has gone from the arm's first to its last (0 to 1,
    a little beyond for a bulge), or None when the arm isn't a climb from one
    end to the other in this measure (flat, or dipping well below both ends)."""
    span = old[-1] - old[0]
    if abs(span) < flat:
        return None
    step = (old - old[0]) / span
    if step.min() < STEP_RANGE[0] or step.max() > STEP_RANGE[1]:
        return None
    return step


def _follow(old: np.ndarray, new1: float, new2: float, flat: float) -> np.ndarray:
    """The original's values moved to run from new1 to new2: each takes the
    same step between the ends (how far it has gone from the first value to
    the last) as before. An arm flat in this measure (viridis' chroma, about
    the same at both ends) keeps its own ups and downs, shifted from the old
    ends to the new ones along its length."""
    step = _climb(old, flat)
    if step is None:
        along = np.linspace(0.0, 1.0, len(old))
        return old + (new1 - old[0]) * (1 - along) + (new2 - old[-1]) * along
    return new1 + step * (new2 - new1)


def _faded(ab1: np.ndarray, C: np.ndarray, h2: float, fade: np.ndarray) -> np.ndarray:
    """The hue (radians) of the first color's tint fading out as the colors
    climb to the last's: (1 - fade) of the first color's a, b plus `fade` of
    each color's own colorfulness in the last color's hue."""
    a = (1 - fade) * ab1[0] + fade * C * np.cos(h2)
    b = (1 - fade) * ab1[1] + fade * C * np.sin(h2)
    return np.arctan2(b, a)


def _hue_path(h1: float, C1: float, h2: float, C2: float, along: np.ndarray,
              fallback: float = 0.0) -> np.ndarray:
    """The hue going straight from one end's to the other's (the short way
    round), as far along as `along` (0 to 1). A grey end has no hue of its
    own: the other end's is used throughout."""
    if C1 < GREY_C and C2 < GREY_C:
        return np.full_like(along, fallback)
    if C1 < GREY_C:
        return np.full_like(along, h2)
    if C2 < GREY_C:
        return np.full_like(along, h1)
    return h1 + along * _wrap(h2 - h1)


def _arm(old: Optional[np.ndarray], first: np.ndarray, last: np.ndarray, k: int,
         keep_lightness: bool) -> np.ndarray:
    """k colors from `first` to `last` (OKLab), stepping as `old` does (an
    arm of the original, first to last), or evenly when `old` is None."""
    along = np.linspace(0.0, 1.0, k)
    L1, C1, h1 = (float(v[0]) for v in _lch(first[None]))
    L2, C2, h2 = (float(v[0]) for v in _lch(last[None]))
    turn = along                  # how far the hue has turned from the first to the last
    if old is None:
        L = L1 + along * (L2 - L1)
        C = C1 + along * (C2 - C1)
        drift = np.zeros(k)
    else:
        L_old, C_old, h_old = _lch(old)
        L = L_old.copy() if keep_lightness else _follow(L_old, L1, L2, FLAT_L)
        C = _follow(C_old, C1, C2, FLAT_C)
        # Where the colorfulness climbs from one end to the other (RdBu's
        # arms, from the white middle out), the first color is a tint that
        # fades as the colors grow stronger: a cream middle tints the pale
        # colors and is gone from the strong ones, rather than the hue passing
        # through orange on its way to red. Otherwise (viridis) the hue turns
        # along the arm's length.
        step = _climb(C_old, FLAT_C)
        climbs = step is not None
        if climbs:
            fade = np.clip(step, 0.0, 1.0)
        # The hue's drift: how far each color's hue strays from that path
        # between the arm's own end hues (viridis bends through green on its
        # way from purple to yellow), where there is hue to speak of.
        strongest = float(h_old[int(np.argmax(C_old))])
        if climbs:
            path = _faded(old[0, 1:], C_old, float(h_old[-1]), fade)
        else:
            path = _hue_path(float(h_old[0]), float(C_old[0]), float(h_old[-1]),
                             float(C_old[-1]), turn, strongest)
        drift = np.where(C_old >= HUE_C, _wrap(h_old - path), 0.0)
    C = np.maximum(C, 0.0)
    if old is not None and climbs:
        last_h = h2 if C2 >= GREY_C else h1
        # The original's drift belongs to its own hue: carried whole when the
        # new end's hue is the old one's (RdBu given its own colors back),
        # less the further round the wheel the new end is (the light blues'
        # lean toward cyan would make a green arm olive); and less where the
        # original was nearly grey and the new color isn't (a white middle's
        # hue is noise, which a cream middle would show as a stripe).
        turned = _wrap(last_h - float(h_old[-1]))
        keep = ((1.0 + np.cos(turned)) / 2.0) ** 2
        sure = np.clip(C_old / np.maximum(C, 1e-9), 0.0, 1.0)
        h = _faded(first[1:], C, last_h, fade) + drift * keep * sure
    else:
        h = _hue_path(h1, C1, h2, C2, turn) + drift
    lab = np.stack([L, C * np.cos(h), C * np.sin(h)], axis=-1)
    return _fit(lab)


def _resampled(colors: Sequence[str], n: int) -> np.ndarray:
    """The colormap as n colors (OKLab), linearly between the given ones."""
    lab = _lab(colors)
    if len(lab) == n:
        return lab
    x_old = np.linspace(0.0, 1.0, len(lab))
    x_new = np.linspace(0.0, 1.0, n)
    return np.stack([np.interp(x_new, x_old, lab[:, i]) for i in range(3)], axis=-1)


# ---------------------------------------------------------------------------
# The whole colormap
# ---------------------------------------------------------------------------
def recolor(colors: Optional[Sequence[str]], start: str, end: str,
            middle: Optional[str] = None, lightness: str = "original",
            n: int = N) -> List[str]:
    """The colormap with new colors at its start, middle (two-sided: give
    `middle`) and end, stepping between them as the original does. With
    `colors` None (or empty): a smooth colormap through the three colors."""
    keep = lightness == "original" and bool(colors)
    old = _resampled(colors, n) if colors else None
    s, e = _lab([start])[0], _lab([end])[0]
    if middle is None:
        return _hex(_arm(old, s, e, n, keep))
    m = _lab([middle])[0]
    half = n // 2
    # Two arms out from the middle: middle -> start (read backwards) and
    # middle -> end. An odd n shares the middle color.
    left_n = half + 1
    right_n = n - half
    left_old = old[half::-1] if old is not None else None
    right_old = old[half:] if old is not None else None
    left = _arm(left_old, m, s, left_n, keep)[::-1]
    right = _arm(right_old, m, e, right_n, keep)
    return _hex(np.concatenate([left[:-1], right]) if left_n + right_n > n else
                np.concatenate([left, right]))


def smooth(start: str, end: str, middle: Optional[str] = None, n: int = N) -> List[str]:
    """A smooth colormap through two or three colors (even steps in OKLab)."""
    return recolor(None, start, end, middle, "mine", n)


def picked_as_drawn(colors: Sequence[str], two: bool) -> Tuple[str, Optional[str], str]:
    """The recolored map's own start, middle and end: with lightness
    "original", a picked color's lightness gives way to the original's, so
    the map's end can differ from the swatch picked."""
    return ends(colors, two)
