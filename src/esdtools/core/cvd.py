"""
cvd.py

Color vision deficiency (no Qt): how colors look to people with color
blindness, how different two colors look (CIEDE2000), and a check of a
colormap for colors that can't be told apart.

Simulation: Machado, Oliveira & Fernandes, "A Physiologically-based Model
for Simulation of Color Vision Deficiency", IEEE TVCG 15(6), 2009. One 3x3
matrix per kind and severity, applied in linear RGB; the table is the
paper's (severity 0, 0.1, ... 1), in between is interpolated, as
colorspacious does. It models protan and deutan well; tritan less well
(it is also far rarer). Greyscale (no color at all, or a black-and-white
print) keeps each color's luminance.

Color difference: CIEDE2000 on CIELAB (D65), Sharma, Wu & Dalal, "The
CIEDE2000 color-difference formula", Color Res. Appl. 30(1), 2005.
Roughly: under 1 no one sees a difference, 2-3 side by side only, and it
takes 10 or more for colors apart from each other on a map or in a legend
to be matched with confidence.

A simulation is a good model of how things look to most people with a given
color blindness, but people differ: a warning means "likely a problem", and
a pass is not a guarantee.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple, Union

import numpy as np

from esdtools.core import color_math as CM

# ---------------------------------------------------------------------------
# The kinds of vision
# ---------------------------------------------------------------------------
VISIONS: Tuple[str, ...] = ("normal", "protan", "deutan", "tritan", "greyscale")

#: What each is called, in words (for full severity and for less).
VISION_NAMES: Dict[str, Tuple[str, str]] = {
    "normal": ("Normal vision", "Normal vision"),
    "protan": ("Protanopia (red-blind)", "Protanomaly (red-weak)"),
    "deutan": ("Deuteranopia (green-blind)", "Deuteranomaly (green-weak)"),
    "tritan": ("Tritanopia (blue-blind)", "Tritanomaly (blue-weak)"),
    "greyscale": ("Greyscale (no color, or a black-and-white print)",
                  "Greyscale (no color, or a black-and-white print)"),
}

#: How common, roughly (Northern European ancestry; similar elsewhere).
VISION_NOTES: Dict[str, str] = {
    "normal": "",
    "protan": "about 1 in 50 men",
    "deutan": "about 1 in 16 men, the most common",
    "tritan": "rare, about 1 in 10,000 people",
    "greyscale": "very rare as vision; common as printing",
}

#: Machado et al. (2009), Table: severity 0.0, 0.1, ..., 1.0.
_MACHADO: Dict[str, np.ndarray] = {
    "protan": np.array([
        [[1.000000, 0.000000, -0.000000], [0.000000, 1.000000, 0.000000], [-0.000000, -0.000000, 1.000000]],  # noqa: E501
        [[0.856167, 0.182038, -0.038205], [0.029342, 0.955115, 0.015544], [-0.002880, -0.001563, 1.004443]],  # noqa: E501
        [[0.734766, 0.334872, -0.069637], [0.051840, 0.919198, 0.028963], [-0.004928, -0.004209, 1.009137]],  # noqa: E501
        [[0.630323, 0.465641, -0.095964], [0.069181, 0.890046, 0.040773], [-0.006308, -0.007724, 1.014032]],  # noqa: E501
        [[0.539009, 0.579343, -0.118352], [0.082546, 0.866121, 0.051332], [-0.007136, -0.011959, 1.019095]],  # noqa: E501
        [[0.458064, 0.679578, -0.137642], [0.092785, 0.846313, 0.060902], [-0.007494, -0.016807, 1.024301]],  # noqa: E501
        [[0.385450, 0.769005, -0.154455], [0.100526, 0.829802, 0.069673], [-0.007442, -0.022190, 1.029632]],  # noqa: E501
        [[0.319627, 0.849633, -0.169261], [0.106241, 0.815969, 0.077790], [-0.007025, -0.028051, 1.035076]],  # noqa: E501
        [[0.259411, 0.923008, -0.182420], [0.110296, 0.804340, 0.085364], [-0.006276, -0.034346, 1.040622]],  # noqa: E501
        [[0.203876, 0.990338, -0.194214], [0.112975, 0.794542, 0.092483], [-0.005222, -0.041043, 1.046265]],  # noqa: E501
        [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],  # noqa: E501
    ]),
    "deutan": np.array([
        [[1.000000, 0.000000, -0.000000], [0.000000, 1.000000, 0.000000], [-0.000000, -0.000000, 1.000000]],  # noqa: E501
        [[0.866435, 0.177704, -0.044139], [0.049567, 0.939063, 0.011370], [-0.003453, 0.007233, 0.996220]],  # noqa: E501
        [[0.760729, 0.319078, -0.079807], [0.090568, 0.889315, 0.020117], [-0.006027, 0.013325, 0.992702]],  # noqa: E501
        [[0.675425, 0.433850, -0.109275], [0.125303, 0.847755, 0.026942], [-0.007950, 0.018572, 0.989378]],  # noqa: E501
        [[0.605511, 0.528560, -0.134071], [0.155318, 0.812366, 0.032316], [-0.009376, 0.023176, 0.986200]],  # noqa: E501
        [[0.547494, 0.607765, -0.155259], [0.181692, 0.781742, 0.036566], [-0.010410, 0.027275, 0.983136]],  # noqa: E501
        [[0.498864, 0.674741, -0.173604], [0.205199, 0.754872, 0.039929], [-0.011131, 0.030969, 0.980162]],  # noqa: E501
        [[0.457771, 0.731899, -0.189670], [0.226409, 0.731012, 0.042579], [-0.011595, 0.034333, 0.977261]],  # noqa: E501
        [[0.422823, 0.781057, -0.203881], [0.245752, 0.709602, 0.044646], [-0.011843, 0.037423, 0.974421]],  # noqa: E501
        [[0.392952, 0.823610, -0.216562], [0.263559, 0.690210, 0.046232], [-0.011910, 0.040281, 0.971630]],  # noqa: E501
        [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],  # noqa: E501
    ]),
    "tritan": np.array([
        [[1.000000, 0.000000, -0.000000], [0.000000, 1.000000, 0.000000], [-0.000000, -0.000000, 1.000000]],  # noqa: E501
        [[0.926670, 0.092514, -0.019184], [0.021191, 0.964503, 0.014306], [0.008437, 0.054813, 0.936750]],  # noqa: E501
        [[0.895720, 0.133330, -0.029050], [0.029997, 0.945400, 0.024603], [0.013027, 0.104707, 0.882266]],  # noqa: E501
        [[0.905871, 0.127791, -0.033662], [0.026856, 0.941251, 0.031893], [0.013410, 0.148296, 0.838294]],  # noqa: E501
        [[0.948035, 0.089490, -0.037526], [0.014364, 0.946792, 0.038844], [0.010853, 0.193991, 0.795156]],  # noqa: E501
        [[1.017277, 0.027029, -0.044306], [-0.006113, 0.958479, 0.047634], [0.006379, 0.248708, 0.744913]],  # noqa: E501
        [[1.104996, -0.046633, -0.058363], [-0.032137, 0.971635, 0.060503], [0.001336, 0.317922, 0.680742]],  # noqa: E501
        [[1.193214, -0.109812, -0.083402], [-0.058496, 0.979410, 0.079086], [-0.002346, 0.403492, 0.598854]],  # noqa: E501
        [[1.257728, -0.139648, -0.118081], [-0.078003, 0.975409, 0.102594], [-0.003316, 0.501214, 0.502102]],  # noqa: E501
        [[1.278864, -0.125333, -0.153531], [-0.084748, 0.957674, 0.127074], [-0.000989, 0.601151, 0.399838]],  # noqa: E501
        [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]],  # noqa: E501
    ]),
}

_LUMA = np.array([0.2126, 0.7152, 0.0722])          # linear RGB -> Y (sRGB, D65)


def vision_name(vision: str, severity: float = 1.0) -> str:
    full, partial = VISION_NAMES.get(vision, (vision, vision))
    return full if severity >= 1.0 else partial


def matrix(vision: str, severity: float = 1.0) -> np.ndarray:
    """The 3x3 linear-RGB matrix for `vision` at `severity` (0..1)."""
    if vision == "normal":
        return np.eye(3)
    if vision == "greyscale":
        m = np.tile(_LUMA, (3, 1))
        s = float(np.clip(severity, 0.0, 1.0))
        return (1 - s) * np.eye(3) + s * m
    if vision not in _MACHADO:
        raise ValueError(f"unknown vision {vision!r}; one of {', '.join(VISIONS)}")
    table = _MACHADO[vision]
    x = float(np.clip(severity, 0.0, 1.0)) * 10
    lo = int(np.floor(x))
    if lo >= 10:
        return table[10]
    t = x - lo
    return (1 - t) * table[lo] + t * table[lo + 1]


# ---------------------------------------------------------------------------
# Colors in: hex strings, or an (..., 3) / (..., 4) array of 0..1 values
# ---------------------------------------------------------------------------
Colors = Union[Sequence[str], np.ndarray]


def as_rgb(colors: Colors) -> np.ndarray:
    """(N, 3) sRGB, 0..1, from hex strings or an RGB(A) array (alpha dropped)."""
    if isinstance(colors, np.ndarray):
        arr = np.asarray(colors, dtype=float)
    else:
        seq = list(colors)
        if seq and isinstance(seq[0], str):
            arr = np.array([_hex(c) for c in seq], dtype=float)
        else:
            arr = np.asarray(seq, dtype=float)
    if arr.ndim == 1:
        arr = arr[None, :]
    if arr.shape[-1] not in (3, 4):
        raise ValueError("colors need 3 (RGB) or 4 (RGBA) values each")
    arr = arr[..., :3]
    if arr.size and arr.max() > 1.0 + 1e-9:       # 0..255
        arr = arr / 255.0
    return np.clip(arr, 0.0, 1.0)


def _hex(text: str) -> Tuple[float, float, float]:
    """#RGB, #RRGGBB or #RRGGBBAA as 0..1 (alpha dropped). Borrowed:
    matplotlib.colors.to_rgb."""
    from matplotlib.colors import to_rgb
    h = "#" + text.strip().lstrip("#")
    if len(h) not in (4, 7, 9):
        raise ValueError(f"not a #RRGGBB color: {text!r}")
    return to_rgb(h)


def to_hex(rgb: np.ndarray) -> List[str]:
    rgb = np.clip(np.atleast_2d(rgb)[..., :3], 0.0, 1.0)
    return ["#" + "".join(f"{int(round(c * 255)):02X}" for c in row) for row in rgb]


# sRGB <-> linear light: core/color_math's.
to_linear = CM.srgb_to_linear
from_linear = CM.linear_to_srgb


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------
def simulate(rgb: np.ndarray, vision: str, severity: float = 1.0) -> np.ndarray:
    """How sRGB colors look with `vision`: any array whose last axis is RGB
    or RGBA (0..1 floats, or 0..255 integers, as an image is); alpha and the
    array's type are kept, so a rendered figure can be passed as it is."""
    arr = np.asarray(rgb)
    if vision == "normal" or severity <= 0:
        return arr.copy()
    integer = np.issubdtype(arr.dtype, np.integer)
    f = arr.astype(float) / 255.0 if integer else arr.astype(float)
    out = f.copy()
    lin = to_linear(np.clip(f[..., :3], 0.0, 1.0))
    out[..., :3] = from_linear(lin @ matrix(vision, severity).T)
    if integer:
        return np.round(out * 255.0).astype(arr.dtype)
    return out


def simulate_hex(colors: Colors, vision: str, severity: float = 1.0) -> List[str]:
    return to_hex(simulate(as_rgb(colors), vision, severity))


# ---------------------------------------------------------------------------
# CIELAB and CIEDE2000
# ---------------------------------------------------------------------------
_XYZ = np.array([[0.4124564, 0.3575761, 0.1804375],
                 [0.2126729, 0.7151522, 0.0721750],
                 [0.0193339, 0.1191920, 0.9503041]])
_WHITE = _XYZ.sum(axis=1)                            # D65, Y = 1


def to_lab(rgb: np.ndarray) -> np.ndarray:
    """CIELAB (D65) of sRGB colors, last axis RGB."""
    xyz = to_linear(np.asarray(rgb, dtype=float)[..., :3]) @ _XYZ.T / _WHITE
    e, k = 216 / 24389, 24389 / 27
    f = np.where(xyz > e, np.cbrt(xyz), (k * xyz + 16) / 116)
    return np.stack([116 * f[..., 1] - 16,
                     500 * (f[..., 0] - f[..., 1]),
                     200 * (f[..., 1] - f[..., 2])], axis=-1)


def delta_e(lab1: np.ndarray, lab2: np.ndarray) -> np.ndarray:
    """CIEDE2000 difference between CIELAB colors (broadcasts)."""
    lab1, lab2 = np.asarray(lab1, dtype=float), np.asarray(lab2, dtype=float)
    L1, a1, b1 = lab1[..., 0], lab1[..., 1], lab1[..., 2]
    L2, a2, b2 = lab2[..., 0], lab2[..., 1], lab2[..., 2]
    C7 = ((np.hypot(a1, b1) + np.hypot(a2, b2)) / 2) ** 7
    G = 0.5 * (1 - np.sqrt(C7 / (C7 + 25.0 ** 7)))
    a1p, a2p = (1 + G) * a1, (1 + G) * a2
    C1p, C2p = np.hypot(a1p, b1), np.hypot(a2p, b2)
    h1p = np.degrees(np.arctan2(b1, a1p)) % 360
    h2p = np.degrees(np.arctan2(b2, a2p)) % 360
    zero = (C1p * C2p) == 0

    dLp = L2 - L1
    dCp = C2p - C1p
    dh = h2p - h1p
    dh = np.where(dh > 180, dh - 360, np.where(dh < -180, dh + 360, dh))
    dh = np.where(zero, 0.0, dh)
    dHp = 2 * np.sqrt(C1p * C2p) * np.sin(np.radians(dh) / 2)

    Lbar = (L1 + L2) / 2
    Cbar = (C1p + C2p) / 2
    hsum = h1p + h2p
    hbar = np.where(np.abs(h1p - h2p) > 180,
                    np.where(hsum < 360, (hsum + 360) / 2, (hsum - 360) / 2),
                    hsum / 2)
    hbar = np.where(zero, hsum, hbar)
    T = (1 - 0.17 * np.cos(np.radians(hbar - 30)) + 0.24 * np.cos(np.radians(2 * hbar))
         + 0.32 * np.cos(np.radians(3 * hbar + 6)) - 0.20 * np.cos(np.radians(4 * hbar - 63)))
    dtheta = 30 * np.exp(-(((hbar - 275) / 25) ** 2))
    Cbar7 = Cbar ** 7
    RC = 2 * np.sqrt(Cbar7 / (Cbar7 + 25.0 ** 7))
    SL = 1 + 0.015 * (Lbar - 50) ** 2 / np.sqrt(20 + (Lbar - 50) ** 2)
    SC = 1 + 0.045 * Cbar
    SH = 1 + 0.015 * Cbar * T
    RT = -np.sin(np.radians(2 * dtheta)) * RC
    return np.sqrt((dLp / SL) ** 2 + (dCp / SC) ** 2 + (dHp / SH) ** 2
                   + RT * (dCp / SC) * (dHp / SH))


def difference(a: Colors, b: Colors, vision: str = "normal", severity: float = 1.0) -> np.ndarray:
    """CIEDE2000 between colors `a` and `b` as seen with `vision`."""
    la = to_lab(simulate(as_rgb(a), vision, severity))
    lb = to_lab(simulate(as_rgb(b), vision, severity))
    return delta_e(la, lb)


def lightness_profile(colors: Colors, vision: str = "normal", severity: float = 1.0) -> np.ndarray:
    """L* (0 black .. 100 white) of each color as seen with `vision`."""
    return to_lab(simulate(as_rgb(colors), vision, severity))[:, 0]


# ---------------------------------------------------------------------------
# WCAG contrast (lines and labels on top of the colors)
# ---------------------------------------------------------------------------
def wcag_contrast(colors: Colors, other: Union[str, Sequence[float]]) -> np.ndarray:
    """WCAG 2 contrast ratio (1..21) of each color with `other`."""
    y = to_linear(as_rgb(colors)) @ _LUMA
    yo = float(to_linear(as_rgb([other] if isinstance(other, str) else [other]))[0] @ _LUMA)
    hi, lo = np.maximum(y, yo), np.minimum(y, yo)
    return (hi + 0.05) / (lo + 0.05)


# ---------------------------------------------------------------------------
# Checking a colormap
# ---------------------------------------------------------------------------
#: CIEDE2000 limits. Colors next to each other (neighbouring levels):
#: under SAME they look the same, under CLOSE they are hard to tell apart.
SAME = 2.0
CLOSE = 3.0
#: Colors apart from each other (categories; the two sides of a diverging
#: map; a special color against the map), which have to be matched by eye.
APART_SAME = 6.0
APART_CLOSE = 10.0
#: A continuous map is looked at in tenths: over a tenth of it the color
#: should change by at least this much, or detail there disappears.
FLAT = 2.0

KINDS = ("auto", "sequential", "diverging", "cyclic", "qualitative")
_LEVELS = {"safe": 0, "caution": 1, "problem": 2}


@dataclass
class Issue:
    level: str                       # "problem" or "caution"
    vision: str                      # one of VISIONS
    message: str                     # in words, for the Studio
    where: Tuple[int, ...] = ()      # indices into the colors checked
    #: True: `where` is a stretch from its first to its last index; False:
    #: separate colors (two that look alike though far apart).
    stretch: bool = True
    #: What kind of issue: "neighbours", "flat", "sides", "pairs", "lightness",
    #: "against" (a color that blends into the map) or "contrast" (a line).
    code: str = ""


@dataclass
class Report:
    kind: str               # sequential, diverging, cyclic, rainbow or qualitative
    discrete: bool
    severity: float
    issues: List[Issue] = field(default_factory=list)
    #: Per vision: the smallest difference between neighbouring colors
    #: (discrete) or across a tenth of the map (continuous).
    smallest_step: Dict[str, float] = field(default_factory=dict)
    #: Per vision: the summed difference along the map (how many steps can
    #: be told apart, roughly, times SAME).
    length: Dict[str, float] = field(default_factory=dict)

    @property
    def rating(self) -> str:
        """safe, caution or problem: the worst for any color vision
        (greyscale, which is about printing, is left out; see rating_for)."""
        worst = max((_LEVELS[i.level] for i in self.issues if i.vision != "greyscale"),
                    default=0)
        return {v: k for k, v in _LEVELS.items()}[worst]

    def rating_for(self, vision: str) -> str:
        worst = max((_LEVELS[i.level] for i in self.issues if i.vision == vision), default=0)
        return {v: k for k, v in _LEVELS.items()}[worst]

    def for_vision(self, vision: str) -> List[Issue]:
        return [i for i in self.issues if i.vision == vision]

    def summary(self) -> str:
        if not self.issues:
            return "No problems found for any kind of color vision checked."
        return "\n".join(f"{i.level.title()}: {i.message}" for i in self.issues)


def classify(colors: Colors) -> str:
    """"sequential", "diverging", "cyclic" or "rainbow", from how the
    lightness runs (and whether the ends meet)."""
    rgb = as_rgb(colors)
    L = lightness_profile(rgb)
    if len(L) < 3:
        return "sequential"
    if _monotone(L):
        return "sequential"
    if len(L) >= 8 and float(delta_e(to_lab(rgb[0]), to_lab(rgb[-1]))) < SAME:
        return "cyclic"
    i = _turn(L)
    # A diverging map turns at a near-grey (white, black or grey) middle; a
    # rainbow's lightest color (yellow, green) is a strong one.
    if i is not None and _monotone(L[:i + 1]) and _monotone(L[i:]) \
            and _chroma(rgb[i]) < 40:
        return "diverging"
    return "rainbow"


def _chroma(rgb: np.ndarray) -> float:
    lab = to_lab(rgb)
    return float(np.hypot(lab[..., 1], lab[..., 2]))


def _monotone(L: np.ndarray) -> bool:
    """Lightness only goes one way (a little back is allowed)."""
    d = np.diff(L)
    up, down = d[d > 0].sum(), -d[d < 0].sum()
    return min(up, down) <= max(2.0, 0.08 * (up + down))


def _turn(L: np.ndarray) -> Optional[int]:
    """The index of a lightest or darkest color in the middle half, if one."""
    n = len(L)
    for i in (int(np.argmax(L)), int(np.argmin(L))):
        if 0.25 * (n - 1) <= i <= 0.75 * (n - 1):
            return i
    return None


def _thin(rgb: np.ndarray, most: int = 256) -> np.ndarray:
    if len(rgb) <= most:
        return rgb
    return rgb[np.round(np.linspace(0, len(rgb) - 1, most)).astype(int)]


def check_colormap(colors: Colors, kind: str = "auto", discrete: Optional[bool] = None,
                   severity: float = 1.0,
                   visions: Iterable[str] = VISIONS) -> Report:
    """Check a colormap (a continuous one as, say, 256 samples; or the colors
    of a colorbar's levels) for colors that can't be told apart, for each
    kind of vision. `kind`: "auto" works it out from the lightness;
    "qualitative" checks every pair (categories)."""
    rgb = _thin(as_rgb(colors))
    n = len(rgb)
    if discrete is None:
        discrete = n <= 32
    kind = kind if kind in KINDS else "auto"
    if kind == "auto":
        kind = classify(rgb)
    report = Report(kind=kind, discrete=bool(discrete), severity=float(severity))
    if n < 2:
        return report

    L0 = lightness_profile(rgb)
    labs = {v: to_lab(simulate(rgb, v, severity)) for v in visions}
    normal = labs.get("normal", to_lab(rgb))

    if kind in ("sequential", "diverging") or (kind == "rainbow" and "normal" in labs):
        _check_lightness(report, kind, L0)

    for v, lab in labs.items():
        steps = delta_e(lab[:-1], lab[1:])
        report.length[v] = float(steps.sum())
        # Greyscale is rare as vision: it can caution, not fail.
        cap = "caution" if v == "greyscale" else "problem"
        if v == "greyscale" and kind == "diverging":
            # Both sides go the same way in lightness: true of any diverging map.
            _add(report, "sides", "caution", cap, v,
                 "In greyscale the two sides look alike, as with any diverging map: "
                 "fine on screen, but use a sequential map for a black-and-white print.")
            report.smallest_step[v] = float(steps.min())
            continue
        if kind == "qualitative":
            _check_pairs(report, v, lab, normal, cap)
            report.smallest_step[v] = float(steps.min())
            continue
        if discrete:
            _check_neighbours(report, v, steps, delta_e(normal[:-1], normal[1:]), cap)
            report.smallest_step[v] = float(steps.min())
        else:
            w = max(1, int(round((n - 1) / 10)))
            span = delta_e(lab[:-w], lab[w:])
            report.smallest_step[v] = float(span.min())
            _check_flat(report, v, span, w, n, cap)
        if kind == "diverging":
            _check_sides(report, v, lab, L0, cap)
    return report


def _add(report: Report, code: str, level: str, cap: str, vision: str, message: str,
         where=(), stretch: bool = True):
    if _LEVELS[level] > _LEVELS[cap]:
        level = cap
    report.issues.append(Issue(level, vision, message, tuple(int(i) for i in where),
                               stretch, code))


def _who(vision: str, severity: float, word: str = "to") -> str:
    """"to anyone", "for people with deuteranopia (...)", "in greyscale"."""
    if vision == "normal":
        return f"{word} anyone"
    if vision == "greyscale":
        return "in greyscale"
    return f"{word} people with " + vision_name(vision, severity).lower()


def _pct(i: float, n: int) -> str:
    return f"{100 * i / max(1, n - 1):.0f}%"


def _check_lightness(report: Report, kind: str, L: np.ndarray):
    if kind == "rainbow":
        _add(report, "lightness", "caution", "caution", "normal",
             "The lightness goes up and down along the map, so smooth data can show "
             "bands that aren't there, and which end is high is hard to read. It also "
             "loses its order in a black-and-white print.")
    elif kind == "sequential" and np.ptp(L) < 30:
        _add(report, "lightness", "caution", "caution", "normal",
             f"The lightness changes little from end to end ({np.ptp(L):.0f} of 100), so "
             "the map relies on hue, which color-blind readers see less of.")
    elif kind == "diverging":
        i = _turn(L)
        if i is not None:
            ends = abs(L[0] - L[-1])
            if ends > 25:
                _add(report, "lightness", "caution", "caution", "normal",
                     f"The two ends differ in lightness by {ends:.0f} of 100, so one side "
                     "looks stronger than the other.", (0, len(L) - 1))


def _check_neighbours(report: Report, vision: str, steps: np.ndarray,
                      normal_steps: np.ndarray, cap: str):
    who = _who(vision, report.severity)
    who_for = _who(vision, report.severity, "for")
    for i, (d, d0) in enumerate(zip(steps, normal_steps, strict=True)):
        # Many levels are close for everyone; blame the vision only for
        # what it loses.
        if vision != "normal" and d >= 0.6 * d0:
            continue
        if d < SAME:
            _add(report, "neighbours", "problem", cap, vision,
                 f"Levels {i + 1} and {i + 2} look the same {who} "
                 f"(difference {d:.1f}).", (i, i + 1))
        elif d < CLOSE:
            _add(report, "neighbours", "caution", cap, vision,
                 f"Levels {i + 1} and {i + 2} are hard to tell apart {who_for} "
                 f"(difference {d:.1f}).", (i, i + 1))


def _check_flat(report: Report, vision: str, span: np.ndarray, w: int, n: int, cap: str):
    """Stretches of a continuous map over which the color hardly changes."""
    flat = span < FLAT
    if not flat.any():
        return
    who_for = _who(vision, report.severity, "for")
    # One issue per run of flat windows.
    idx = np.flatnonzero(flat)
    runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
    for run in runs:
        a, b = int(run[0]), int(run[-1]) + w
        _add(report, "flat", "problem", cap, vision,
             f"From {_pct(a, n)} to {_pct(b, n)} of the map the color hardly changes "
             f"{who_for}, so detail there disappears.", (a, b))


def _check_sides(report: Report, vision: str, lab: np.ndarray, L: np.ndarray, cap: str):
    """A diverging map's two sides must not look alike."""
    n = len(lab)
    mid = _turn(L)
    mid = (n - 1) / 2 if mid is None else mid
    lo = np.arange(0, int(np.floor(mid)))
    hi = np.round(2 * mid - lo).astype(int)
    keep = (hi < n) & (hi - lo >= max(2, 0.3 * n))    # well away from the middle
    lo, hi = lo[keep], hi[keep]
    if not len(lo):
        return
    d = delta_e(lab[lo], lab[hi])
    k = int(np.argmin(d))
    who = _who(vision, report.severity)
    who_for = _who(vision, report.severity, "for")
    if d[k] < APART_SAME:
        _add(report, "sides", "problem", cap, vision,
             f"The two sides of the map look alike {who}: colors at {_pct(lo[k], n)} "
             f"and {_pct(hi[k], n)} differ by only {d[k]:.1f}, so above and below the "
             "middle can't be told apart.", (lo[k], hi[k]), stretch=False)
    elif d[k] < APART_CLOSE:
        _add(report, "sides", "caution", cap, vision,
             f"The two sides of the map are hard to tell apart {who_for} "
             f"(colors at {_pct(lo[k], n)} and {_pct(hi[k], n)} differ by {d[k]:.1f}).",
             (lo[k], hi[k]), stretch=False)


def _check_pairs(report: Report, vision: str, lab: np.ndarray, normal: np.ndarray, cap: str):
    n = len(lab)
    i, j = np.triu_indices(n, 1)
    d = delta_e(lab[i], lab[j])
    d0 = delta_e(normal[i], normal[j])
    who = _who(vision, report.severity)
    who_for = _who(vision, report.severity, "for")
    for a, b, x, x0 in zip(i, j, d, d0, strict=True):
        if vision != "normal" and x >= 0.6 * x0:
            continue
        if x < APART_SAME:
            _add(report, "pairs", "problem", cap, vision,
                 f"Colors {a + 1} and {b + 1} look the same {who} (difference {x:.1f}).",
                 (a, b), stretch=False)
        elif x < APART_CLOSE:
            _add(report, "pairs", "caution", cap, vision,
                 f"Colors {a + 1} and {b + 1} are hard to tell apart {who_for} "
                 f"(difference {x:.1f}).", (a, b), stretch=False)


def check_against(colors: Colors, other: str, what: str = "This color",
                  severity: float = 1.0, visions: Iterable[str] = VISIONS,
                  line: bool = False) -> List[Issue]:
    """Issues with a color used with the map: the missing-data or land color
    (it must not look like part of the map), or with line=True a contour or
    coastline color drawn on top (see check_line)."""
    if line:
        issue = check_line(colors, other, what, severity)
        return [issue] if issue is not None else []
    rgb = _thin(as_rgb(colors))
    out: List[Issue] = []
    n = len(rgb)
    d0 = difference(rgb, [other], "normal", severity)
    for v in visions:
        d = d0 if v == "normal" else difference(rgb, [other], v, severity)
        k = int(np.argmin(d))
        # What looks alike to everyone is said once, for normal vision.
        if v != "normal" and d[k] >= 0.6 * float(d0.min()):
            continue
        who = _who(v, severity)
        cap = "caution" if v == "greyscale" else "problem"
        level = "problem" if d[k] < APART_SAME else "caution" if d[k] < APART_CLOSE else None
        if level is not None:
            if _LEVELS[level] > _LEVELS[cap]:
                level = cap
            out.append(Issue(level, v,
                             f"{what} ({other.upper()}) looks like the map's color at "
                             f"{_pct(k, n)} {who} (difference {d[k]:.1f}).", (k,),
                             code="against"))
    return out


#: Lines over a map (contours over a filled layer): how much of the colormap
#: they may be hard to see over (contrast under LINE_HARD, as seen with the
#: worst kind of vision) and still be "good", or still "limited".
LINE_HARD = 2.0
LINE_GOOD_SHARE = 0.10
LINE_POOR_SHARE = 0.30
#: The words for each rating.
LINE_WORDS = {"good": "Good", "limited": "Limited", "poor": "Poor"}
#: Line colors worth suggesting instead (dark and light, neutral).
LINE_CANDIDATES = ("#000000", "#1B2638", "#404040", "#FFFFFF", "#D9D9D9")


@dataclass
class LineRating:
    rating: str                 # "good", "limited" or "poor"
    share: float                # of the colormap where the lines are hard to see
    vision: str                 # the kind of vision that share is for (the worst)
    span: Tuple[int, int]       # the longest such stretch, as indices
    n: int                      # how many colors were checked

    def where(self) -> str:
        a, b = self.span
        return f"{_pct(a, self.n)} to {_pct(b, self.n)}"


def line_rating(colors: Colors, line: str, severity: float = 1.0,
                visions: Iterable[str] = ("normal", "protan", "deutan", "tritan")) -> LineRating:
    """How well lines of color `line` stand out over a map colored with
    `colors`: good, limited or poor, from the share of the colormap over which
    their contrast is under LINE_HARD for the worst kind of vision. (A single
    line color never has 3:1 against every color of a map running from dark
    to light; under 2:1 is where lines really get lost.)"""
    rgb = _thin(as_rgb(colors))
    n = len(rgb)
    worst = None
    for v in visions:
        seen = simulate(rgb, v, severity)
        seen_line = simulate(as_rgb([line]), v, severity)[0]
        low = wcag_contrast(seen, seen_line) < LINE_HARD
        share = float(low.mean())
        if worst is None or share > worst[0] + 1e-9:
            worst = (share, v, low)
    share, v, low = worst
    span = (0, 0)
    if low.any():
        idx = np.flatnonzero(low)
        runs = np.split(idx, np.flatnonzero(np.diff(idx) > 1) + 1)
        longest = max(runs, key=len)
        span = (int(longest[0]), int(longest[-1]))
    rating = ("good" if share <= LINE_GOOD_SHARE else
              "limited" if share <= LINE_POOR_SHARE else "poor")
    return LineRating(rating, share, v, span, n)


def check_line(colors: Colors, line: str, what: str = "Lines", severity: float = 1.0,
               visions: Iterable[str] = ("normal", "protan", "deutan", "tritan")
               ) -> Optional[Issue]:
    """Lines drawn over the map (contours, say), as an issue for the map's
    check: None when they are good (line_rating), a caution when limited or
    poor. Advice, never a failure: a line's shape still shows where its color
    doesn't."""
    r = line_rating(colors, line, severity, visions)
    if r.rating == "good":
        return None
    who = _who(r.vision, severity, "for")
    return Issue("caution", r.vision,
                 f"{what} ({line.upper()}): {LINE_WORDS[r.rating].lower()} \u2014 hard to see "
                 f"over {r.share:.0%} of the map {who}, most of all from {r.where()} "
                 f"(contrast under {LINE_HARD:.0f}:1).", r.span, code="contrast")


# ---------------------------------------------------------------------------
# Hatching over a map: lines drawn over part of it
# ---------------------------------------------------------------------------
#: Where hatching lies along a colormap: (start, end) fractions, 0 to 1.
Spans = Sequence[Tuple[float, float]]


def hatched_part(colors: Colors, spans: Spans, face: Optional[str] = None,
                 alpha: float = 0.0) -> Tuple[np.ndarray, np.ndarray]:
    """(indices, rgb): the colors of `colors` the hatching lies over — those
    whose place along the map (0 to 1) falls in one of `spans` — as they show
    under it: mixed with the shade `face` at opacity `alpha`, when there is
    one. Empty when the hatching covers none of the map."""
    rgb = as_rgb(colors)
    n = len(rgb)
    if n == 0:
        return np.zeros(0, int), np.zeros((0, 3))
    t = np.linspace(0.0, 1.0, n) if n > 1 else np.zeros(1)
    inside = np.zeros(n, bool)
    for a, b in spans or ():
        lo, hi = sorted((float(a), float(b)))
        inside |= (t >= lo - 1e-9) & (t <= hi + 1e-9)
    idx = np.flatnonzero(inside)
    part = rgb[idx]
    if face and alpha > 0 and len(part):
        a = min(max(float(alpha), 0.0), 1.0)
        part = part * (1.0 - a) + as_rgb([face])[0] * a
    return idx, part


def hatch_rating(colors: Colors, line: str, spans: Spans, face: Optional[str] = None,
                 alpha: float = 0.0, severity: float = 1.0) -> Optional[LineRating]:
    """How well hatching lines of color `line` stand out over the part of a
    map they lie on (hatched_part): the same rating as contour lines get
    (line_rating), with its share counted over the hatched part only and its
    stretch given in places along the whole map. None: no part is hatched."""
    idx, part = hatched_part(colors, spans, face, alpha)
    if len(idx) == 0:
        return None
    r = line_rating(part, line, severity)
    # Back to places along the whole map (part was thinned to r.n colors).
    scale = (len(idx) - 1) / max(r.n - 1, 1)
    a, b = (int(idx[int(round(k * scale))]) for k in r.span)
    return LineRating(r.rating, r.share, r.vision, (a, b), len(as_rgb(colors)))


def check_hatching(colors: Colors, line: str, spans: Spans, what: str = "Hatching",
                   face: Optional[str] = None, alpha: float = 0.0,
                   severity: float = 1.0) -> Optional[Issue]:
    """Hatching drawn over part of the map, as an issue for the map's check:
    None when it is good (or covers none of the map), a caution when limited
    or poor. Advice, as for lines: the pattern still shows its outline."""
    r = hatch_rating(colors, line, spans, face, alpha, severity)
    if r is None or r.rating == "good":
        return None
    who = _who(r.vision, severity, "for")
    return Issue("caution", r.vision,
                 f"{what} ({line.upper()}): {LINE_WORDS[r.rating].lower()} — hard to see "
                 f"over {r.share:.0%} of the part of the map it covers {who}, most of all "
                 f"from {r.where()} (contrast under {LINE_HARD:.0f}:1).", r.span,
                 code="contrast")


def better_hatch_colors(colors: Colors, line: str, spans: Spans, face: Optional[str] = None,
                        alpha: float = 0.0, severity: float = 1.0, n: int = 3) -> List[str]:
    """Up to `n` hatching colors (LINE_CANDIDATES) rated better than `line`,
    the best first; [] when none does better."""
    order = {"good": 0, "limited": 1, "poor": 2}
    now = hatch_rating(colors, line, spans, face, alpha, severity)
    if now is None:
        return []
    found = []
    for c in LINE_CANDIDATES:
        if c.upper() == line.upper():
            continue
        r = hatch_rating(colors, c, spans, face, alpha, severity)
        if order[r.rating] < order[now.rating]:
            found.append(((order[r.rating], r.share), c))
    found.sort(key=lambda kc: kc[0])          # (stable: ties keep LINE_CANDIDATES' order)
    return [c for _key, c in found[:max(0, int(n))]]


def better_hatch_color(colors: Colors, line: str, spans: Spans, face: Optional[str] = None,
                       alpha: float = 0.0, severity: float = 1.0) -> Optional[str]:
    """A hatching color (LINE_CANDIDATES) rated better than `line`, the best
    there is, or None when none does better."""
    best = better_hatch_colors(colors, line, spans, face, alpha, severity, n=1)
    return best[0] if best else None
