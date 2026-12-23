"""Color vision deficiency: simulation, CIEDE2000 and the colormap check."""
from __future__ import annotations

import os
import sys

import numpy as np
import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

import matplotlib  # noqa: E402

from esdtools.core import cvd  # noqa: E402

X = np.linspace(0, 1, 256)
OKABE_ITO = ["#E69F00", "#56B4E9", "#009E73", "#F0E442",
             "#0072B2", "#D55E00", "#CC79A7", "#000000"]


def cmap(name, n=None):
    m = matplotlib.colormaps[name]
    return m.resampled(n)(np.arange(n)) if n else m(X)


# ---------------------------------------------------------------------------
# Simulation
# ---------------------------------------------------------------------------
def test_machado_table_keeps_white_white():
    for vision, table in cvd._MACHADO.items():
        assert table.shape == (11, 3, 3)
        np.testing.assert_allclose(table.sum(axis=2), 1.0, atol=2e-5, err_msg=vision)
        np.testing.assert_allclose(table[0], np.eye(3), atol=1e-9)


def test_matrix_interpolates_between_severities():
    lo, hi = cvd._MACHADO["deutan"][3], cvd._MACHADO["deutan"][4]
    np.testing.assert_allclose(cvd.matrix("deutan", 0.35), (lo + hi) / 2)
    np.testing.assert_allclose(cvd.matrix("protan", 1.0), cvd._MACHADO["protan"][10])
    np.testing.assert_allclose(cvd.matrix("tritan", 0.0), np.eye(3), atol=1e-9)
    with pytest.raises(ValueError):
        cvd.matrix("martian")


def test_greys_look_the_same_to_everyone():
    greys = ["#000000", "#404040", "#808080", "#FFFFFF"]
    for v in cvd.VISIONS:
        assert cvd.simulate_hex(greys, v) == greys


def test_red_and_green_meet_for_deuteranopia():
    red, green = ["#D62728"], ["#2CA02C"]
    assert cvd.difference(red, green)[0] > 40
    assert cvd.difference(red, green, "deutan")[0] < 10
    # Protanopes see red darker, so lightness still tells these two apart a little.
    assert cvd.difference(red, green, "protan")[0] < 0.6 * cvd.difference(red, green)[0]
    # Weaker (anomalous) vision loses less.
    assert cvd.difference(red, green, "deutan", 0.4)[0] > cvd.difference(red, green, "deutan")[0]


def test_greyscale_keeps_lightness():
    rgb = cvd.as_rgb(cmap("viridis", 9))
    L = cvd.lightness_profile(rgb)
    np.testing.assert_allclose(cvd.lightness_profile(rgb, "greyscale"), L, atol=0.5)
    grey = cvd.simulate(rgb, "greyscale")
    np.testing.assert_allclose(grey[:, 0], grey[:, 2], atol=1e-9)


def test_simulate_an_image_keeps_its_type_and_alpha():
    img = np.random.default_rng(1).integers(0, 256, (4, 5, 4), dtype=np.uint8)
    out = cvd.simulate(img, "protan")
    assert out.dtype == np.uint8 and out.shape == img.shape
    np.testing.assert_array_equal(out[..., 3], img[..., 3])
    assert np.array_equal(cvd.simulate(img, "normal"), img)


def test_colors_in_any_form():
    a = cvd.as_rgb(["#FF0000", "00ff00", "#00f"])
    np.testing.assert_allclose(a, np.eye(3))
    np.testing.assert_allclose(cvd.as_rgb(np.array([[255, 0, 0, 255]])), [[1, 0, 0]])
    assert cvd.to_hex(a) == ["#FF0000", "#00FF00", "#0000FF"]


# ---------------------------------------------------------------------------
# CIELAB, CIEDE2000, WCAG
# ---------------------------------------------------------------------------
def test_lab_of_white_and_black():
    np.testing.assert_allclose(cvd.to_lab(np.array([1.0, 1.0, 1.0])), [100, 0, 0], atol=1e-3)
    np.testing.assert_allclose(cvd.to_lab(np.array([0.0, 0.0, 0.0])), [0, 0, 0], atol=1e-6)


# Sharma, Wu & Dalal (2005), test data rows 1-10, 17, 18, 25, 34.
SHARMA = [
    ((50.0000, 2.6772, -79.7751), (50.0000, 0.0000, -82.7485), 2.0425),
    ((50.0000, 3.1571, -77.2803), (50.0000, 0.0000, -82.7485), 2.8615),
    ((50.0000, 2.8361, -74.0200), (50.0000, 0.0000, -82.7485), 3.4412),
    ((50.0000, -1.3802, -84.2814), (50.0000, 0.0000, -82.7485), 1.0000),
    ((50.0000, -1.1848, -84.8006), (50.0000, 0.0000, -82.7485), 1.0000),
    ((50.0000, -0.9009, -85.5211), (50.0000, 0.0000, -82.7485), 1.0000),
    ((50.0000, 0.0000, 0.0000), (50.0000, -1.0000, 2.0000), 2.3669),
    ((50.0000, -1.0000, 2.0000), (50.0000, 0.0000, 0.0000), 2.3669),
    ((50.0000, 2.4900, -0.0010), (50.0000, -2.4900, 0.0009), 7.1792),
    ((50.0000, 2.4900, -0.0010), (50.0000, -2.4900, 0.0010), 7.1792),
    ((50.0000, 2.5000, 0.0000), (73.0000, 25.0000, -18.0000), 27.1492),
    ((50.0000, 2.5000, 0.0000), (61.0000, -5.0000, 29.0000), 22.8977),
    ((90.8027, -2.0831, 1.4410), (91.1528, -1.6435, 0.0447), 1.4441),
    ((2.0776, 0.0795, -1.1350), (0.9033, -0.0636, -0.5514), 0.9082),
]


def test_ciede2000_matches_the_published_test_data():
    a = np.array([r[0] for r in SHARMA])
    b = np.array([r[1] for r in SHARMA])
    want = np.array([r[2] for r in SHARMA])
    np.testing.assert_allclose(cvd.delta_e(a, b), want, atol=1e-4)
    np.testing.assert_allclose(cvd.delta_e(b, a), want, atol=1e-4)     # symmetric


def test_wcag_contrast():
    np.testing.assert_allclose(cvd.wcag_contrast(["#FFFFFF", "#000000"], "#000000"), [21, 1])
    assert abs(cvd.wcag_contrast(["#777777"], "#FFFFFF")[0] - 4.48) < 0.01


# ---------------------------------------------------------------------------
# Checking colormaps
# ---------------------------------------------------------------------------
def test_classify():
    assert cvd.classify(cmap("viridis")) == "sequential"
    assert cvd.classify(cmap("Blues")) == "sequential"
    assert cvd.classify(cmap("RdBu")) == "diverging"
    assert cvd.classify(cmap("coolwarm")) == "diverging"
    assert cvd.classify(cmap("twilight")) == "cyclic"
    for name in ("jet", "turbo", "rainbow", "hsv"):
        assert cvd.classify(cmap(name)) == "rainbow", name


@pytest.mark.parametrize("name", ["viridis", "cividis", "magma", "gray", "Blues",
                                  "RdBu", "PuOr", "coolwarm"])
def test_maps_made_for_this_pass(name):
    r = cvd.check_colormap(cmap(name))
    assert r.rating == "safe", r.summary()


@pytest.mark.parametrize("name", ["RdYlGn", "Spectral", "jet", "turbo", "hsv"])
def test_red_green_and_rainbow_maps_fail(name):
    r = cvd.check_colormap(cmap(name))
    assert r.rating == "problem"
    assert r.rating_for("deutan") == "problem" or r.rating_for("protan") == "problem"


def test_rdylgn_sides_look_alike_to_deuteranopes():
    r = cvd.check_colormap(cmap("RdYlGn"))
    sides = [i for i in r.for_vision("deutan") if "two sides" in i.message]
    assert sides and sides[0].level == "problem"
    lo, hi = sides[0].where
    assert lo < 128 < hi
    assert not [i for i in r.for_vision("normal") if i.level == "problem"]


def test_rainbow_is_cautioned_even_for_normal_vision():
    r = cvd.check_colormap(cmap("jet"))
    assert any("lightness goes up and down" in i.message for i in r.for_vision("normal"))


def test_greyscale_cautions_but_does_not_decide_the_rating():
    r = cvd.check_colormap(cmap("RdBu"))
    assert r.rating == "safe"
    assert r.rating_for("greyscale") == "caution"
    assert len(r.for_vision("greyscale")) == 1          # one note, not one per step


def test_discrete_levels():
    r = cvd.check_colormap(cmap("RdYlGn", 11))
    assert r.discrete and r.kind == "diverging" and r.rating == "problem"
    assert cvd.check_colormap(cmap("viridis", 8)).rating == "safe"
    # viridis' yellow end closes up for protanopes when cut finely.
    fine = cvd.check_colormap(cmap("viridis", 16))
    assert any(i.where == (14, 15) for i in fine.for_vision("protan"))
    assert not fine.for_vision("normal")


def test_qualitative_palettes():
    assert cvd.check_colormap(OKABE_ITO, kind="qualitative").rating == "safe"
    tab10 = cvd.check_colormap(matplotlib.colormaps["tab10"].colors, kind="qualitative")
    assert tab10.rating == "problem"
    # Blue (1) and purple (5) look alike without red.
    assert any(set(i.where) == {0, 4} for i in tab10.for_vision("protan"))


def test_check_against_a_special_color():
    v = cmap("viridis")
    in_map = cvd.to_hex(cvd.as_rgb(v)[128])[0]
    issues = cvd.check_against(v, in_map, "Missing data")
    assert any(i.level == "problem" and i.vision == "normal" for i in issues)
    assert not [i for i in cvd.check_against(v, "#FF00FF", "Missing data")
                if i.vision in ("normal", "deutan")]
    lines = cvd.check_against(v, "#000000", "Contours", line=True)
    assert len(lines) == 1 and "contrast" in lines[0].message
    assert not cvd.check_against(cmap("Blues")[:128], "#000000", "Contours", line=True)


def test_report_basics():
    r = cvd.check_colormap(cmap("viridis"))
    assert set(r.smallest_step) == set(cvd.VISIONS) == set(r.length)
    assert r.length["normal"] > r.length["greyscale"] > 0
    assert r.summary().startswith("No problems")
    assert cvd.check_colormap(["#FF0000"]).issues == []


def test_a_missing_data_color_that_blends_in_is_said_once():
    rdbu = cmap("RdBu")
    issues = cvd.check_against(rdbu, "#FFFFFF", "Missing data")
    assert len(issues) == 1 and issues[0].vision == "normal" and issues[0].level == "problem"
    assert "50%" in issues[0].message
    # One that only color-blind readers confuse is said for them.
    grey = cvd.check_against(cmap("viridis"), "#808080", "Missing data")
    assert {i.vision for i in grey} >= {"protan", "deutan"} and "normal" not in {
        i.vision for i in grey}


def test_lines_over_the_map():
    # Dark lines vanish over viridis's dark half; white ones over its light end.
    dark = cvd.check_line(cmap("viridis"), "#1B2638", "Contour lines")
    assert dark is not None and dark.level == "caution" and dark.code == "contrast"
    assert dark.where[0] == 0
    light = cvd.check_line(cmap("viridis"), "#FFFFFF", "Contour lines")
    assert light is not None and light.where[1] == 255
    # Black lines over a pale map are fine.
    assert cvd.check_line(cmap("Blues")[:128], "#000000") is None
    assert cvd.check_against(cmap("viridis"), "#000000", "Lines", line=True) == \
        [cvd.check_line(cmap("viridis"), "#000000", "Lines")] or \
        cvd.check_line(cmap("viridis"), "#000000", "Lines") is None


def test_hatching_counts_only_what_it_covers():
    from esdtools.core import cvd as _cvd
    ramp = ["#000000", "#444444", "#888888", "#CCCCCC", "#FFFFFF"]
    idx, part = _cvd.hatched_part(ramp, [(0.5, 1.0)])
    assert list(idx) == [2, 3, 4]
    idx, part = _cvd.hatched_part(ramp, [(0.0, 0.25), (0.75, 1.0)])
    assert list(idx) == [0, 1, 3, 4]
    _i, shaded = _cvd.hatched_part(ramp, [(0.0, 0.0)], face="#FFFFFF", alpha=0.5)
    assert abs(shaded[0][0] - 0.5) < 1e-6
    # Black hatching over the dark half is poor; over the light half, good.
    long = [c for c in ramp for _ in range(50)]
    assert _cvd.hatch_rating(long, "#000000", [(0.0, 0.3)]).rating == "poor"
    assert _cvd.hatch_rating(ramp, "#000000", [(0.6, 1.0)]).rating == "good"
