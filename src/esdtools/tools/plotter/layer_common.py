"""
layer_common.py

What the parts of a layer's settings tab share: row widths, the choices
of the dropdowns and segmented rows, and two small text helpers.
"""
from __future__ import annotations


ROW_LABEL_W = 92

RANGE_MODES = (("Automatic", "auto"), ("Symmetric", "symmetric"), ("Manual", "manual"))

SYM_MODES = (("Larger side", "absmax"), ("Positive (max)", "max"),
             ("Negative (min)", "min"), ("Set value", "value"))

SYM_COMBO_W = 150

#: Ends (Automatic and Symmetric): the data's minimum and maximum, or the
#: percentiles, so a few extreme values don't stretch the colorbar.
TAIL_CHOICES = (("Min–max", 0.0), ("2–98 %", 2.0), ("5–95 %", 5.0))

#: Outside: arrows (end flags) at both ends of the colorbar, over the last
#: level, under the first, or none (values past the levels left out).
EXTENDS = (("Both", "both"), ("Over", "max"), ("Under", "min"), ("None", "neither"))

LINE_PATTERNS = (("Solid", "-"), ("Dashed", "--"), ("Dotted", ":"), ("Dash-dot", "-."))

#: Width of the number beside a color swatch (edge width, text size).
PAIR_W = 84

KEY_POSITIONS = (("Top right", "top right"), ("Top left", "top left"),
                 ("Bottom right", "bottom right"), ("Bottom left", "bottom left"),
                 ("Custom", "custom"))

NORM_NOTES = {
    "midpoint": "Two linear ranges: from the lowest level to the center value, and from "
                "there to the highest. “at” is where the center falls on the colormap "
                "(0.5 is its middle), so an uneven range can still put, say, zero on white.",
    "boundary": "matplotlib's BoundaryNorm: the levels are the color boundaries, and each "
                "band gets an equal step of the colormap however wide it is. Type uneven "
                "levels under Manual to make the most of it. Always stepped.",
    "log": "Values at or below zero aren't shown. Automatic levels are spaced by "
           "orders of magnitude.",
    "symlog": "Linear between minus and plus the “linear ±” value (0: a hundredth of the "
              "range), logarithmic beyond.",
    "power": "γ below 1 spreads the low values out; above 1, the high values.",
    "twoslope": "The center value sits in the middle of the colormap, whatever the range.",
}

FALLBACK_CMAPS = ("viridis", "magma", "plasma", "cividis", "RdBu_r", "coolwarm", "Spectral_r",
                  "turbo", "Blues", "Reds", "BrBG", "PuOr", "twilight")


def _fmt(v: float) -> str:
    return f"{v:.6g}"


def _amp(text: str) -> str:
    """A button's text with '&' shown as itself (Qt reads a single '&' as a
    keyboard shortcut marker and underlines the next letter)."""
    return text.replace("&", "&&")
