"""Colormap Studio's Recolor (core/recolor.py, no Qt): new colors at a
colormap's start, middle and end, the original's steps kept."""
import math

import numpy as np
import pytest

matplotlib = pytest.importorskip("matplotlib")

from esdtools.core import color_math as CM  # noqa: E402
from esdtools.core import recolor as R  # noqa: E402

MAPS = ("RdBu", "viridis", "coolwarm", "BrBG", "magma", "turbo", "PuOr", "Blues",
        "cividis", "Spectral", "RdYlBu", "plasma", "Greys", "bwr", "seismic", "PiYG")


def _colors(name, n=256):
    from matplotlib import colormaps
    rgba = colormaps[name](np.linspace(0, 1, n))
    return ["#%02X%02X%02X" % tuple(int(round(v * 255)) for v in c[:3]) for c in rgba]


def _rgb(colors):
    return np.array([CM.hex_to_rgb(c) for c in colors])


def _lch(color):
    return CM.to_oklch(color)


@pytest.mark.parametrize("name", MAPS)
def test_its_own_colors_give_it_back(name):
    c = _colors(name)
    two = R.two_sided(c)
    start, middle, end = R.ends(c, two)
    out = R.recolor(c, start, end, middle)
    assert len(out) == R.N
    assert np.abs(_rgb(out) - _rgb(c)).max() * 255 <= 4.0      # can't be seen


def test_two_sided_is_guessed():
    assert R.two_sided(_colors("RdBu")) and R.two_sided(_colors("coolwarm"))
    assert not R.two_sided(_colors("viridis")) and not R.two_sided(_colors("Blues"))


def test_blues_to_yellow_keeps_the_lightness_of_every_step():
    c = _colors("RdBu")
    start, middle, _end = R.ends(c, True)
    out = R.recolor(c, start, "#F2C200", middle)              # lightness like the original
    before, after = R.lightness_of(c), R.lightness_of(out)
    assert max(abs(a - b) for a, b in zip(before, after, strict=True)) < 0.01
    assert out[:100] == R.recolor(c, start, R.ends(c, True)[2], middle)[:100]  # red side kept
    L, C, H = _lch(out[-1])
    assert 70 <= H <= 110 and L < 0.4                         # a dark yellow: brown
    L, C, H = _lch(out[200])
    assert 60 <= H <= 110 and C > 0.08                        # yellow-orange, colorful


def test_like_my_colors_ends_at_the_colors_picked():
    c = _colors("RdBu")
    start, middle, _end = R.ends(c, True)
    out = R.recolor(c, "#6A1B9A", "#F2C200", "#F4EBD0", lightness="mine")
    for got, want in ((out[0], "#6A1B9A"), (out[-1], "#F2C200"), (out[128], "#F4EBD0")):
        assert np.abs(_rgb([got]) - _rgb([want])).max() * 255 <= 2


def test_a_cream_middle_keeps_the_ends_hues_and_no_rainbow():
    c = _colors("RdBu")
    start, _middle, end = R.ends(c, True)
    out = R.recolor(c, start, end, "#F4EBD0")
    # the strong colors keep RdBu's own hues: red stays red, blue stays blue
    for i in range(0, 60):
        assert _lch(out[i])[2] < 45 or _lch(out[i])[2] > 340, (i, out[i])
    for i in range(200, 256):
        assert 220 <= _lch(out[i])[2] <= 275, (i, out[i])
    # and the middle is cream (as light as RdBu's white: Lightness like the original)
    L, C, H = _lch(out[128])
    Lc, Cc, Hc = _lch("#F4EBD0")
    assert abs(H - Hc) < 10 and abs(C - Cc) < 0.01
    assert abs(L - R.lightness_of([c[128]])[0]) < 0.01


def test_a_green_arm_from_blues_is_green_not_olive():
    c = _colors("Blues")
    start, _m, _e = R.ends(c, False)
    out = R.recolor(c, start, "#1B5E20")
    green = _lch("#1B5E20")[2]
    for color in out:
        L, C, H = _lch(color)
        if C > 0.06:
            assert abs((H - green + 180) % 360 - 180) < 30, color


def test_smooth_through_three_colors():
    out = R.smooth("#2B5D8A", "#C2452D", "#F4F1EA")
    assert len(out) == R.N
    assert out[0] == "#2B5D8A" and out[-1] == "#C2452D"
    L = R.lightness_of(out)
    left, right = L[:129], L[128:]
    assert all(b >= a - 1e-3 for a, b in zip(left, left[1:], strict=False))   # up to the middle
    assert all(b <= a + 1e-3 for a, b in zip(right, right[1:], strict=False))  # then down
    one = R.smooth("#FFFFCC", "#800026")
    assert one[0] == "#FFFFCC" and one[-1] == "#800026"


def test_colors_a_screen_cant_show_keep_their_lightness():
    # A very colorful yellow at a dark lightness can't be shown: only the
    # colorfulness gives way.
    c = _colors("RdBu")
    out = R.recolor(c, R.ends(c, True)[0], "#FFFF00", R.ends(c, True)[1])
    for color in out:
        assert CM.is_hex(color)
    assert abs(R.lightness_of([out[-1]])[0] - R.lightness_of([c[-1]])[0]) < 0.01


def test_the_other_side_is_as_light_and_as_colorful():
    L1, C1, H1 = _lch("#00796B")
    L2, C2, H2 = _lch(R.other_side("#00796B"))
    assert abs(L1 - L2) < 0.01
    assert abs((H2 - H1) % 360 - 180) < 2
    assert C2 <= C1 + 1e-3 and C2 > 0.5 * C1


def test_lightness_of_black_and_white():
    assert R.lightness_of(["#000000", "#FFFFFF"]) == pytest.approx([0.0, 1.0], abs=1e-6)
    assert math.isclose(R.lightness_of(["#777777"])[0], CM.lightness("#777777"), abs_tol=1e-9)
