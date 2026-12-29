"""
color_math.py

Colors for themes (no Qt): hex <-> RGB, the OKLab / OKLCh color space (whose
lightness L matches how light a color looks, so a color can be made lighter
or darker without its hue drifting), WCAG contrast ratios, and mixing.

OKLab: Björn Ottosson, "A perceptual color space for image processing"
(2020), https://bottosson.github.io/posts/oklab/.
"""
from __future__ import annotations

import math
import re
from typing import Tuple

RGB = Tuple[float, float, float]           # 0..1 each
_HEX = re.compile(r"^#?([0-9a-fA-F]{6})$")


def is_hex(text) -> bool:
    return isinstance(text, str) and bool(_HEX.match(text.strip()))


def norm_hex(text: str) -> str:
    m = _HEX.match((text or "").strip())
    if not m:
        raise ValueError(f"not a #RRGGBB color: {text!r}")
    return "#" + m.group(1).upper()


def hex_to_rgb(h: str) -> RGB:
    """'#RRGGBB' as 0..1. Borrowed: matplotlib.colors.to_rgb."""
    from matplotlib.colors import to_rgb
    return to_rgb(norm_hex(h))


def rgb_to_hex(rgb: RGB) -> str:
    """0..1 (clipped) as '#RRGGBB', upper case. Borrowed: matplotlib.colors.to_hex."""
    from matplotlib.colors import to_hex
    return to_hex(tuple(max(0.0, min(1.0, float(c))) for c in list(rgb)[:3])).upper()


def mix(a: str, b: str, t: float) -> str:
    """`a` blended `t` of the way to `b` (in sRGB, as the stylesheets do)."""
    ra, rb = hex_to_rgb(a), hex_to_rgb(b)
    return rgb_to_hex(tuple(x + (y - x) * t for x, y in zip(ra, rb, strict=True)))


# ---------------------------------------------------------------------------
# sRGB <-> linear <-> OKLab <-> OKLCh (numpy: one color or many; the one
# copy of these in the package, used by ui/colors, core/cvd and Colormap
# Studio's From image too)
# ---------------------------------------------------------------------------
#: OKLab's matrices (Ottosson 2020): linear sRGB -> LMS, cube-rooted LMS -> Lab,
#: and back. Plain tuples: the window starts without numpy (it is imported by
#: the array functions below, when first used).
_M1 = ((0.4122214708, 0.5363325363, 0.0514459929),
       (0.2119034982, 0.6806995451, 0.1073969566),
       (0.0883024619, 0.2817188376, 0.6299787005))
_M2 = ((0.2104542553, 0.7936177850, -0.0040720468),
       (1.9779984951, -2.4285922050, 0.4505937099),
       (0.0259040371, 0.7827717662, -0.8086757660))
_M2_INV = ((1.0, 0.3963377774, 0.2158037573),
           (1.0, -0.1055613458, -0.0638541728),
           (1.0, -0.0894841775, -1.2914855480))
_M1_INV = ((4.0767416621, -3.3077115913, 0.2309699292),
           (-1.2684380046, 2.6097574011, -0.3413193965),
           (-0.0041960863, -0.7034186147, 1.7076147010))


def _mul(m, v) -> Tuple[float, float, float]:
    return tuple(r[0] * v[0] + r[1] * v[1] + r[2] * v[2] for r in m)  # type: ignore[return-value]


# -- one color (plain Python) -------------------------------------------------
def _lin(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _gam(c: float) -> float:
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055


def to_oklab(h: str) -> Tuple[float, float, float]:
    lms = _mul(_M1, [_lin(c) for c in hex_to_rgb(h)])
    return _mul(_M2, [math.copysign(abs(v) ** (1 / 3), v) for v in lms])


def _oklab_to_linear(L: float, a: float, b: float) -> RGB:
    return _mul(_M1_INV, [v ** 3 for v in _mul(_M2_INV, (L, a, b))])


# -- many colors (numpy arrays, any shape; last axis the 3 channels) ---------
def srgb_to_linear(x):
    """sRGB 0..1 to linear light."""
    import numpy as np
    x = np.asarray(x, dtype=float)
    return np.where(x <= 0.04045, x / 12.92, ((x + 0.055) / 1.055) ** 2.4)


def linear_to_srgb(x):
    """Linear light to sRGB 0..1 (clipped to 0..1 first)."""
    import numpy as np
    x = np.clip(np.asarray(x, dtype=float), 0.0, 1.0)
    return np.where(x <= 0.0031308, 12.92 * x, 1.055 * np.power(x, 1 / 2.4) - 0.055)


def linear_to_oklab(rgb):
    """Linear sRGB (..., 3) to OKLab (..., 3)."""
    import numpy as np
    return np.cbrt(np.asarray(rgb, dtype=float) @ np.asarray(_M1).T) @ np.asarray(_M2).T


def oklab_to_linear(lab):
    """OKLab (..., 3) to linear sRGB (..., 3), not clipped (out of gamut: < 0 or > 1)."""
    import numpy as np
    return (np.asarray(lab, dtype=float) @ np.asarray(_M2_INV).T) ** 3 @ np.asarray(_M1_INV).T


def srgb_to_oklab(rgb):
    """sRGB 0..1 (..., 3) to OKLab (..., 3)."""
    return linear_to_oklab(srgb_to_linear(rgb))


def to_oklch(h: str) -> Tuple[float, float, float]:
    """(L 0..1, chroma, hue in degrees)."""
    L, a, b = to_oklab(h)
    return L, math.hypot(a, b), math.degrees(math.atan2(b, a)) % 360


def from_oklch(L: float, C: float, H: float) -> str:
    """The color, its chroma reduced until it fits in sRGB (hue and lightness kept)."""
    L = max(0.0, min(1.0, L))
    hr = math.radians(H)
    for _ in range(24):
        rgb = _oklab_to_linear(L, C * math.cos(hr), C * math.sin(hr))
        if all(-1e-4 <= c <= 1 + 1e-4 for c in rgb):
            break
        C *= 0.85
    else:
        rgb = _oklab_to_linear(L, 0.0, 0.0)
    return rgb_to_hex(tuple(_gam(max(0.0, min(1.0, c))) for c in rgb))


def lightness(h: str) -> float:
    return to_oklch(h)[0]


# ---------------------------------------------------------------------------
# Contrast (WCAG 2)
# ---------------------------------------------------------------------------
def luminance(h: str) -> float:
    r, g, b = (_lin(c) for c in hex_to_rgb(h))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def contrast(a: str, b: str) -> float:
    """WCAG contrast ratio, 1 (none) to 21 (black on white)."""
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def is_light(h: str) -> bool:
    return lightness(h) >= 0.6


def readable_on(bg: str, light: str = "#FFFFFF", dark: str = "#111111") -> str:
    """White or near-black, whichever reads better on `bg`."""
    return light if contrast(bg, light) >= contrast(bg, dark) else dark


def ensure_contrast(fg: str, bg: str, ratio: float) -> str:
    """`fg`, made lighter or darker (hue kept) until it reaches `ratio`
    against `bg`, moving away from bg's lightness."""
    if contrast(fg, bg) >= ratio:
        return fg
    L, C, H = to_oklch(fg)
    direction = 1.0 if lightness(bg) < 0.6 else -1.0
    for _ in range(60):
        L = max(0.0, min(1.0, L + 0.015 * direction))
        cand = from_oklch(L, C, H)
        if contrast(cand, bg) >= ratio or L in (0.0, 1.0):
            return cand
    return fg
