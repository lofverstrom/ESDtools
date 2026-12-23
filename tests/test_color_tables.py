"""core/color_tables.py: GMT .cpt files and "value color" lists read into
colors at values (Colormap Studio's Import, Load Colormap)."""
from __future__ import annotations

import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import color_tables as CT  # noqa: E402


def test_cpt_ramps_and_extras():
    t = CT.parse_table("# a diverging map\nCOLOR_MODEL = RGB\n"
                       "-10 0 0 255 0 255 255 255\n0 255 255 255 10 255 0 0\n"
                       "B black\nF 255/0/0\nN 128 128 128\n")
    assert t.values == [-10.0, 0.0, 10.0] and not t.banded
    assert t.colors == ["#0000FF", "#FFFFFF", "#FF0000"]
    assert (t.under, t.over, t.bad) == ("#000000", "#FF0000", "#808080")
    assert CT.sample(t, 5) == ["#0000FF", "#8080FF", "#FFFFFF", "#FF8080", "#FF0000"]


def test_cpt_bands_keep_their_widths():
    t = CT.parse_table("0 white 1 white\n1 0/0/255 5 0/0/255\n5 #ff0000 20 #ff0000")
    assert t.banded and t.values == [0.0, 1.0, 5.0, 20.0]
    assert CT.band_colors(t) == ["#FFFFFF", "#0000FF", "#FF0000"]
    s = CT.sample(t, 21)                       # one color per unit
    assert s[0] == "#FFFFFF" and s[3] == "#0000FF" and s[10] == "#FF0000"


def test_plain_lists_and_hsv():
    t = CT.parse_table("-2, 0.0 0.0 1.0\n0 white\n3 1 0 0")
    assert t.values == [-2.0, 0.0, 3.0] and t.colors == ["#0000FF", "#FFFFFF", "#FF0000"]
    t = CT.parse_table("0 255 0 0\n10 0 0 255")
    assert t.colors == ["#FF0000", "#0000FF"]
    t = CT.parse_table("COLOR_MODEL = HSV\n0 0-1-1 1 120-1-1")
    assert t.colors == ["#FF0000", "#00FF00"]


def test_bad_tables_say_why():
    with pytest.raises(CT.ColorTableError):
        CT.parse_table("")
    with pytest.raises(CT.ColorTableError):
        CT.parse_table("0 white")
    with pytest.raises(CT.ColorTableError):
        CT.parse_table("0 notacolor\n1 white")
