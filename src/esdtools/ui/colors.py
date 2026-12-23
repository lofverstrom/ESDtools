"""
colors.py

The shade-grid palette behind the color picker, and reading colors typed
as hex codes or names. Shared by every tool: the color picker here,
Projection Studio (its colors.py is this module) and Colormap Studio
(cmap_utils takes its shade grids from here).

Nine families (eight hues and a grayscale ramp); each opens a 5 x 5 block
that gets lighter going DOWN and darker going RIGHT, like a printer's
tint/shade chart. Nothing here touches Qt.
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

import matplotlib.colors as mcolors
import numpy as np

from esdtools.core import color_math as CM

#: Hue families in spectrum order, with the hue (0..1) each is built from.
HUE_FAMILIES = [
    ("Red", 0.000),
    ("Orange", 0.070),
    ("Yellow", 0.140),
    ("Green", 0.330),
    ("Teal", 0.480),
    ("Blue", 0.600),
    ("Purple", 0.760),
    ("Pink", 0.900),
]
GRAYSCALE_FAMILY = "Grayscale"

SHADE_GRID_ROWS = 5
SHADE_GRID_COLS = 5

#: How far the grid travels toward white (down) and black (right). Short of
#: 1.0 on purpose: a full sweep would put identical white and black cells in
#: every hue's grid, which the grayscale grid already covers properly.
MAX_TINT = 0.88
MAX_SHADE = 0.88

#: Which cell of a family's own grid stands in for it on its button: one step
#: in from the pure corner, so nine buttons do not shout at once.
FAMILY_PREVIEW_CELL = (1, 1)

_HEX = re.compile(r"^#?([0-9A-Fa-f]{6})$")


def _hex(rgb) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(int(round(float(v) * 255)) for v in rgb))


def _hsv_hex(h: float, s: float, v: float) -> str:
    return _hex(mcolors.hsv_to_rgb((h % 1.0, max(0.0, min(1.0, s)), max(0.0, min(1.0, v)))))


def normalize_hex(text: str) -> Optional[str]:
    """'#1a2b3c', '1A2B3C' or ' #1a2b3c ' -> '#1A2B3C'; anything else -> None."""
    m = _HEX.match((text or "").strip())
    return f"#{m.group(1).upper()}" if m else None


def _squash(name: str) -> str:
    return re.sub(r"[\s_\-']+", "", name.lower())


_NAMES: Optional[dict] = None


def _name_table() -> dict:
    """Matplotlib's named colors under a squashed key ("light red" ->
    "lightred"): the plain CSS names first, then Tableau's, then the xkcd
    survey's; each also under its own prefix ("xkcd:lightred")."""
    global _NAMES
    if _NAMES is None:
        table: dict = {}
        groups = (("", mcolors.CSS4_COLORS), ("tab:", mcolors.TABLEAU_COLORS),
                  ("xkcd:", mcolors.XKCD_COLORS))
        for prefix, colors in groups:
            for name, value in colors.items():
                bare = name.split(":", 1)[1] if ":" in name else name
                label = prefix + bare
                table.setdefault(prefix + _squash(bare), (label, value))
                table.setdefault(_squash(bare), (label, value))
        _NAMES = table
    return _NAMES


def color_names() -> List[str]:
    """Every named color, as it can be typed ("teal", "tab:blue", "xkcd:ultramarine")."""
    names = sorted(mcolors.CSS4_COLORS)
    names += sorted(mcolors.TABLEAU_COLORS)
    names += sorted(mcolors.XKCD_COLORS)
    return names


def parse_color(text: str) -> Optional[Tuple[str, str]]:
    """('#RRGGBB', what it was read as) for a hex code or a color name, or None.

    Takes '#3d5a80' and '3D5A80', '#abc', any name Matplotlib knows
    ('teal', 'tab:blue', 'xkcd:ultramarine', 'C0', a gray level like '0.4'),
    and forgives spaces, case and missing prefixes: 'Light Red' and
    'lightred' find xkcd's 'light red'.
    """
    raw = (text or "").strip()
    if not raw:
        return None
    hexed = normalize_hex(raw)
    if hexed:
        return hexed, hexed
    try:
        return _hex(mcolors.to_rgb(raw)), raw
    except (ValueError, TypeError):
        pass
    try:
        return _hex(mcolors.to_rgb(raw.lower())), raw.lower()
    except (ValueError, TypeError):
        pass
    key = raw.lower()
    prefix = ""
    for p in ("xkcd:", "tab:", "css:", "css4:"):
        if key.startswith(p):
            prefix, key = ("" if p.startswith("css") else p), key[len(p):]
    hit = _name_table().get(prefix + _squash(key))
    if hit is None:
        return None
    label, value = hit
    return _hex(mcolors.to_rgb(value)), label


def shade_families() -> List[Tuple[str, str]]:
    """(name, base color) for each family button, grayscale last."""
    families = [(name, _hsv_hex(hue, 1.0, 1.0)) for name, hue in HUE_FAMILIES]
    families.append((GRAYSCALE_FAMILY, "#808080"))
    return families


def tint_shade_grid(base_hex: str, rows: int = SHADE_GRID_ROWS,
                    cols: int = SHADE_GRID_COLS) -> List[List[str]]:
    """A rows x cols block of one hue: lighter down, darker across.

    Top-left is the pure color. Each step right mixes toward black, each step
    down mixes toward white.
    """
    base = np.array(mcolors.to_rgb(base_hex), dtype=float)
    grid: List[List[str]] = []
    for r in range(rows):
        t = (r / (rows - 1) if rows > 1 else 0.0) * MAX_TINT
        tinted = base + (1.0 - base) * t              # toward white
        row = []
        for c in range(cols):
            s = (c / (cols - 1) if cols > 1 else 0.0) * MAX_SHADE
            row.append(_hex(tinted * (1.0 - s)))      # toward black
        grid.append(row)
    return grid


def grayscale_grid(rows: int = SHADE_GRID_ROWS,
                   cols: int = SHADE_GRID_COLS) -> List[List[str]]:
    """White to black as one even ramp, oriented like the hue grids.

    Filled bottom row first, left to right, so moving down lightens and
    moving right darkens, exactly as in every other family.
    """
    total = max(1, rows * cols - 1)
    out = [[""] * cols for _ in range(rows)]
    for i in range(rows * cols):
        v = 1.0 - i / total
        r, c = divmod(i, cols)
        out[rows - 1 - r][c] = _hex((v, v, v))
    return out


# ---------------------------------------------------------------------------
# The family grids, built in OKLab (a color space where equal steps look
# equal): lightness falls in even steps from the bottom-left (brightest) to
# the top-right (darkest), so no column runs into near-black. Two looks:
#   "vivid" (the default) — full color, the hue warming a little as it gets
#   lighter and cooling as it gets darker (red: coral -> crimson -> wine);
#   "muted" — the same lightness, giving up color for grey across each row
#   (red: brick, rosewood, taupe).
# ---------------------------------------------------------------------------
SHADE_VARIANTS = ("vivid", "muted")
#: OKLab lightness of the brightest cell, and the darkest the top-right gets.
GRID_L_MAX, GRID_L_MIN = 0.94, 0.30
#: The lightest the top-left (purest) cell may be.
GRID_L_TOP = 0.70


# (The conversions are core/color_math's.)
_srgb_to_linear = CM.srgb_to_linear
_linear_to_srgb = CM.linear_to_srgb
_linear_to_oklab = CM.linear_to_oklab


def _oklab_to_linear(L: float, a: float, b: float) -> np.ndarray:
    return CM.oklab_to_linear((L, a, b))


def _oklch_hex(L: float, C: float, h_deg: float) -> str:
    """'#RRGGBB' for an OKLCH color, its chroma cut back to fit sRGB."""
    ca, sa = np.cos(np.radians(h_deg)), np.sin(np.radians(h_deg))

    def fits(c):
        rgb = _oklab_to_linear(L, c * ca, c * sa)
        return bool(np.all(rgb >= -1e-6) and np.all(rgb <= 1 + 1e-6))

    if not fits(C):
        lo, hi = 0.0, C
        for _ in range(30):
            mid = (lo + hi) / 2
            lo, hi = (mid, hi) if fits(mid) else (lo, mid)
        C = lo
    return _hex(_linear_to_srgb(_oklab_to_linear(L, C * ca, C * sa)))


def _max_chroma(L: float, h_deg: float) -> float:
    ca, sa = np.cos(np.radians(h_deg)), np.sin(np.radians(h_deg))
    lo, hi = 0.0, 0.4
    for _ in range(30):
        mid = (lo + hi) / 2
        rgb = _oklab_to_linear(L, mid * ca, mid * sa)
        if np.all(rgb >= -1e-6) and np.all(rgb <= 1 + 1e-6):
            lo = mid
        else:
            hi = mid
    return lo


def _oklch_of(hex_color: str) -> Tuple[float, float, float]:
    L, a, b = _linear_to_oklab(_srgb_to_linear(mcolors.to_rgb(hex_color)))
    return float(L), float(np.hypot(a, b)), float(np.degrees(np.arctan2(b, a)) % 360)


def oklch_grid(base_hex: str, variant: str = "vivid", rows: int = SHADE_GRID_ROWS,
               cols: int = SHADE_GRID_COLS) -> List[List[str]]:
    """A family's grid (see above): the top-left cell at the pure color's own
    lightness (at most GRID_L_TOP), lighter going down to GRID_L_MAX at the bottom-left, darker
    going right to the top-right; vivid or muted."""
    L0, _c, h0 = _oklch_of(base_hex)
    # The top-left cell starts at the pure color's lightness, but no lighter
    # than GRID_L_TOP: a very light hue (yellow, green, teal) would otherwise
    # leave no room to lighten going down, and every column would run the
    # same narrow range.
    L0 = min(L0, GRID_L_TOP)
    L_max = min(0.985, max(GRID_L_MAX, L0 + 0.03))
    L_min = max(0.18, min(GRID_L_MIN, L0 - 0.32))
    # Which way the hue drifts as it lightens: toward yellow (hue ~110), the
    # lightest hue there is; and back the other way as it darkens.
    diff = (110.0 - h0 + 180.0) % 360.0 - 180.0
    toward = 1.0 if diff > 0 else -1.0
    drift = 15.0 if abs(diff) > 10 else 8.0
    out: List[List[str]] = []
    for r in range(rows):
        down = r / (rows - 1) if rows > 1 else 0.0           # 0 top .. 1 bottom
        row = []
        for c in range(cols):
            across = c / (cols - 1) if cols > 1 else 0.0     # 0 left .. 1 right
            L = L0 + (L_max - L0) * down - (L0 - L_min) * across
            darkness = ((1 - down) + across) / 2              # 0 brightest .. 1 darkest
            if variant == "muted":
                h = h0 + toward * 4.0 * c
                sat = (1.0, 0.78, 0.58, 0.40, 0.24)[min(c, 4)] if cols == 5 else \
                    1.0 - 0.76 * across
            else:
                h = h0 + toward * drift * (1.0 - 2.0 * darkness)
                sat = 0.95 - 0.40 * down
            row.append(_oklch_hex(L, _max_chroma(L, h) * sat, h))
        out.append(row)
    return out


_GRID_CACHE: dict = {}


def shade_grid_for(family: str, rows: int = SHADE_GRID_ROWS,
                   cols: int = SHADE_GRID_COLS, variant: str = "vivid") -> List[List[str]]:
    """The grid behind a family button: "vivid" (the default) or "muted"."""
    if family == GRAYSCALE_FAMILY:
        return grayscale_grid(rows, cols)
    variant = variant if variant in SHADE_VARIANTS else "vivid"
    key = (family, rows, cols, variant)
    if key not in _GRID_CACHE:
        grid: List[List[str]] = []
        for name, base in shade_families():
            if name == family:
                grid = oklch_grid(base, variant, rows, cols)
        _GRID_CACHE[key] = grid
    return [list(row) for row in _GRID_CACHE[key]]


def family_preview_color(family: str, rows: int = SHADE_GRID_ROWS,
                         cols: int = SHADE_GRID_COLS) -> str:
    """The muted swatch shown on a family's button: a real cell of its grid."""
    grid = shade_grid_for(family, rows, cols)
    if not grid:
        return "#808080"
    if family == GRAYSCALE_FAMILY:
        r, c = len(grid) // 2, len(grid[0]) // 2
    else:
        r, c = FAMILY_PREVIEW_CELL
    return grid[min(r, len(grid) - 1)][min(c, len(grid[0]) - 1)]


def nearest_shade_family(hex_color: str) -> str:
    """Which family's grid a color sits closest to (plain RGB distance).

    Used to open the picker on the family you are already working in. Hue
    alone would send near-greys to a saturated grid.
    """
    try:
        target = np.array(mcolors.to_rgb(hex_color), dtype=float)
    except (ValueError, TypeError):
        return shade_families()[0][0]
    best, best_d = shade_families()[0][0], None
    for name, _base in shade_families():
        for row in shade_grid_for(name):
            for cell in row:
                d = float(np.sum((np.array(mcolors.to_rgb(cell)) - target) ** 2))
                if best_d is None or d < best_d:
                    best, best_d = name, d
    return best


def is_light(hex_color: str) -> bool:
    """Whether dark text reads better than light text on this color."""
    r, g, b = mcolors.to_rgb(hex_color)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.55
