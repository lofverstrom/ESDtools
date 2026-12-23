"""
color_tables.py

Colors at data values, read from a text file (no Qt): GMT's .cpt color
palette tables, and plain lists of "value color" lines. Colormap Studio's
Import uses it, so a colormap made for particular values (rainfall in mm,
say, or a diverging map whose white is at 0) keeps them.

    parse_table(text) -> ColorTable        or raises ColorTableError
    ColorTable.values                      the values, low to high
    ColorTable.colors                      #RRGGBB at each value (continuous),
                                           or one per band (banded: len(values) - 1)
    ColorTable.banded                      True: flat bands between the values
    sample(table, n)                       n colors evenly across the values' range,
                                           each value's color where it falls

What is read:

* GMT .cpt (https://docs.generic-mapping-tools.org/latest/reference/cpts.html):
  a line per slice, "z0 color0 z1 color1 [;label]"; colors as "r g b",
  "r/g/b" (0-255), "#rrggbb" or a name; the same color at both ends of every
  slice makes flat bands, otherwise each slice is a ramp. "COLOR_MODEL = HSV"
  tables (h-s-v) are read too; the B, F and N lines (below, above, missing)
  and comments (#) are left out.
* a plain list: "value color" per line, the color as above, or three numbers
  from 0 to 1; values and colors may be separated by spaces, tabs or commas.

Borrowed: GMT's CPT layout (the GMT documentation above) and matplotlib's
color names (matplotlib.colors.to_hex).
"""
from __future__ import annotations

import colorsys
import re
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

import numpy as np


class ColorTableError(ValueError):
    pass


@dataclass
class ColorTable:
    values: List[float]
    colors: List[str]
    banded: bool = False
    #: Below, above and missing colors when the file says (GMT's B, F, N).
    under: Optional[str] = None
    over: Optional[str] = None
    bad: Optional[str] = None
    notes: List[str] = field(default_factory=list)

    @property
    def vmin(self) -> float:
        return float(self.values[0])

    @property
    def vmax(self) -> float:
        return float(self.values[-1])


_NUM = re.compile(r"^[+-]?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?$")


def _is_num(tok: str) -> bool:
    return bool(_NUM.match(tok))


def _hex(r: float, g: float, b: float) -> str:
    return "#{:02X}{:02X}{:02X}".format(*(int(round(max(0.0, min(1.0, c)) * 255))
                                          for c in (r, g, b)))


def _one_token_color(tok: str, hsv: bool) -> Optional[str]:
    """A color written as one token: #hex, r/g/b, h-s-v, or a name."""
    t = tok.strip()
    if re.fullmatch(r"#[0-9a-fA-F]{6}", t):
        return t.upper()
    if re.fullmatch(r"#[0-9a-fA-F]{3}", t):
        return "#" + "".join(ch * 2 for ch in t[1:]).upper()
    for sep in ("/", "-"):
        parts = t.split(sep)
        if len(parts) == 3 and all(_is_num(p) for p in parts):
            a, b, c = (float(p) for p in parts)
            if hsv or sep == "-":
                return _hex(*colorsys.hsv_to_rgb((a % 360.0) / 360.0, b, c))
            return _hex(a / 255.0, b / 255.0, c / 255.0)
    if _is_num(t):
        return None
    try:
        from matplotlib.colors import to_hex
        return to_hex(t.lower()).upper()
    except (ValueError, ImportError):
        return None


def _color_at(tokens: Sequence[str], i: int, hsv: bool, unit: Optional[bool]
              ) -> Tuple[Optional[str], int]:
    """(the color starting at tokens[i], tokens used). `unit`: three numbers
    are 0..1 (True), 0..255 (False), or decide (None)."""
    if i >= len(tokens):
        return None, 0
    one = _one_token_color(tokens[i], hsv)
    if one is not None:
        return one, 1
    if i + 2 < len(tokens) and all(_is_num(t) for t in tokens[i:i + 3]):
        a, b, c = (float(t) for t in tokens[i:i + 3])
        if hsv:
            return _hex(*colorsys.hsv_to_rgb((a % 360.0) / 360.0, b, c)), 3
        if unit is None:
            unit = max(a, b, c) <= 1.0
        return (_hex(a, b, c) if unit else _hex(a / 255.0, b / 255.0, c / 255.0)), 3
    return None, 0


def parse_table(text: str) -> ColorTable:
    """The colors and values in a .cpt file or a "value color" list."""
    hsv = bool(re.search(r"COLOR_MODEL\s*=\s*\+?HSV", text or "", re.I))
    rows: List[List[str]] = []
    skipped: List[str] = []
    extras = {}
    for raw in (text or "").splitlines():
        line = raw.split(";")[0]               # a slice's label
        if line.lstrip().startswith("#"):
            continue
        tokens = [t for t in re.split(r"[\s,]+", line.strip()) if t]
        if not tokens:
            continue
        if tokens[0].upper() in ("B", "F", "N") and len(tokens) > 1:
            color, _n = _color_at(tokens, 1, hsv, None)
            if color is not None:
                extras[tokens[0].upper()] = color
            continue
        if not _is_num(tokens[0]):
            skipped.append(raw.strip())        # a header (COLOR_MODEL = RGB, ...)
            continue
        rows.append(tokens)
    if not rows:
        raise ColorTableError("no values and colors in it")
    def read(unit):
        out: List[Tuple[float, str, Optional[float], Optional[str]]] = []
        for n, tokens in enumerate(rows, start=1):
            if not _is_num(tokens[0]):
                raise ColorTableError(f"line {n}: “{tokens[0]}” isn't a value")
            z0 = float(tokens[0])
            c0, used = _color_at(tokens, 1, hsv, unit)
            if c0 is None:
                raise ColorTableError(f"line {n}: no color after {tokens[0]}")
            j = 1 + used
            z1 = c1 = None
            if j < len(tokens) and _is_num(tokens[j]):
                c1, _used = _color_at(tokens, j + 1, hsv, unit)
                if c1 is not None:
                    z1 = float(tokens[j])
            out.append((z0, c0, z1, c1))
        return out

    # Three numbers as a color: 0..1 when every color number is at most 1 in
    # a plain list; always 0..255 in a .cpt (two colors a line), as GMT has them.
    slices = read(None)
    cpt = all(s[2] is not None for s in slices)
    if cpt and not hsv:
        slices = read(False)
    table: ColorTable
    if cpt:
        slices.sort(key=lambda s: s[0])
        banded = all(s[1] == s[3] for s in slices)
        if banded:
            values = [slices[0][0]] + [s[2] for s in slices]
            colors = [s[1] for s in slices]
        else:
            values, colors = [], []
            for z0, c0, z1, c1 in slices:
                if values and abs(values[-1] - z0) <= 1e-12 * max(1.0, abs(z0)) \
                        and colors[-1] == c0:
                    pass                       # the same point as the last slice's end
                else:
                    values.append(z0)
                    colors.append(c0)
                values.append(z1)
                colors.append(c1)
        table = ColorTable(values, colors, banded)
    else:
        pairs = sorted((s[0], s[1]) for s in slices)
        table = ColorTable([p[0] for p in pairs], [p[1] for p in pairs], False)
    if len(table.values) < 2 or not table.vmax > table.vmin:
        raise ColorTableError("it needs at least two different values")
    table.under, table.over, table.bad = extras.get("B"), extras.get("F"), extras.get("N")
    if skipped and not all("=" in line for line in skipped):
        table.notes.append(f"{len(skipped)} line(s) without a value at the start left out")
    return table


def positions(table: ColorTable) -> np.ndarray:
    """Each value's place along the colormap, 0 to 1 (by value)."""
    v = np.asarray(table.values, float)
    return (v - v[0]) / (v[-1] - v[0])


def _rgb(colors: Sequence[str]) -> np.ndarray:
    """(N, 3) 0..1. Borrowed: matplotlib.colors.to_rgba_array."""
    from matplotlib.colors import to_rgba_array
    return to_rgba_array(list(colors))[:, :3]


def sample(table: ColorTable, n: int = 256) -> List[str]:
    """`n` colors evenly across the values' range: a band's color all across
    it (banded), or blended between the values' colors (a ramp; two colors
    at one value make a sharp step there)."""
    n = max(2, int(n))
    at = np.linspace(0.0, 1.0, n)
    pos = positions(table)
    if table.banded:
        rgb = _rgb(table.colors)
        # The band each position falls in (the top end in the last one).
        idx = np.clip(np.searchsorted(pos, at, side="right") - 1, 0, len(table.colors) - 1)
        out = rgb[idx]
    else:
        rgb = _rgb(table.colors)
        # A step: the same value twice, nudged apart so interp keeps both colors.
        p = pos.copy()
        for i in range(1, len(p)):
            if p[i] <= p[i - 1]:
                p[i] = p[i - 1] + 1e-9
        out = np.stack([np.interp(at, p, rgb[:, k]) for k in range(3)], -1)
    return [_hex(*c) for c in out]


def band_colors(table: ColorTable) -> List[str]:
    """One color per band between neighbouring values: a banded table's
    own, a ramp's at each band's middle."""
    if table.banded:
        return list(table.colors)
    v = np.asarray(table.values, float)
    mids = (v[:-1] + v[1:]) / 2.0
    rgb = _rgb(table.colors)
    out = np.stack([np.interp(mids, v, rgb[:, k]) for k in range(3)], -1)
    return [_hex(*c) for c in out]
