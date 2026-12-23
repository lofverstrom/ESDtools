"""Levels, ranges and colormaps for the layer settings (matplotlib only, no map)."""
from __future__ import annotations

import copy
import os
import sys

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.render import map_render as mr  # noqa: E402

Z = np.linspace(-3.2, 7.9, 100).reshape(10, 10)


def test_defaults_are_overlaid():
    s = mr.settings_for("filled", {"n_levels": 8, "not_a_setting": 1})
    assert s["n_levels"] == 8 and s["cmap"] == "viridis" and "not_a_setting" not in s


def test_ranges():
    s = mr.settings_for("filled", {})
    assert mr.value_range(Z, s) == (-3.2, 7.9)
    assert mr.value_range(Z, dict(s, range="symmetric")) == (-7.9, 7.9)
    assert mr.value_range(Z, dict(s, range="manual", levels_text="0, 2.5, 5")) == (0.0, 5.0)


def test_levels():
    s = mr.settings_for("contour", {})
    manual = mr.levels_for(Z, dict(s, range="manual", levels_text="0:1:5"))
    assert list(manual) == [0, 1, 2, 3, 4, 5]
    interval = mr.levels_for(Z, dict(s, level_mode="interval", interval=2))
    assert list(interval) == [-4, -2, 0, 2, 4, 6, 8]
    symmetric = mr.levels_for(Z, dict(s, range="symmetric"))
    assert symmetric[0] == -symmetric[-1]


def test_extend():
    assert mr.auto_extend(Z, -2, 5) == "both"
    assert mr.auto_extend(Z, -4, 9) == "neither"


def test_colormaps():
    custom = mr.make_cmap({"name": "mine", "colors": ["#000000", "#FFFFFF"]}, reverse=True)
    assert custom.name == "mine_r"
    assert mr.make_cmap("RdBu").name == "RdBu"
    assert mr.make_cmap("no-such-map").name == "viridis"


def test_reverse_suffixed_default_normalizes_once():
    """A "_r"-suffixed default (from Settings, an old save, or a fallback
    list) should be split into base name + reverse flag exactly once, so a
    layer's own settings dict never keeps re-deriving "reverse" from the
    suffix on every redraw (that made clicking Reverse look like it did
    nothing, or took several clicks)."""
    saved = copy.deepcopy(mr.DEFAULTS)
    try:
        mr.DEFAULTS["filled"]["cmap"] = "RdBu_r"
        layer_settings: dict = {}
        # First read (as LayerPanel.__init__ and every redraw do): the
        # layer's stored settings should be normalized in place.
        s = mr.settings_for("filled", layer_settings)
        assert s["cmap"] == "RdBu" and s["reverse"] is True
        assert layer_settings == {"cmap": "RdBu", "reverse": True}

        # The user clicks Reverse once, turning it off: that must stick,
        # not flip back on the next redraw.
        layer_settings["reverse"] = False
        s = mr.settings_for("filled", layer_settings)
        assert s["cmap"] == "RdBu" and s["reverse"] is False
        s = mr.settings_for("filled", layer_settings)      # a second redraw
        assert s["reverse"] is False

        # Clicking it back on also sticks.
        layer_settings["reverse"] = True
        s = mr.settings_for("filled", layer_settings)
        assert s["reverse"] is True
    finally:
        mr.DEFAULTS.clear()
        mr.DEFAULTS.update(saved)


def test_parse_levels():
    assert mr.parse_levels("-10, -5 0 5,10") == ([-10, -5, 0, 5, 10], "")
    assert mr.parse_levels("0:5:20")[0] == [0, 5, 10, 15, 20]
    assert mr.parse_levels("3, 1, 2, 2")[0] == [1, 2, 3]
    assert mr.parse_levels("1, two")[1]
    assert mr.parse_levels("0:0:5")[1]


def test_centers_to_edges():
    assert list(mr.centers_to_edges([0, 10, 20])) == [-5, 5, 15, 25]
    edges, ticks = mr.manual_levels({"levels_text": "0, 10, 20", "levels_as": "centers"})
    assert list(edges) == [-5, 5, 15, 25] and list(ticks) == [0, 10, 20]


def test_symmetric_extremes():
    s = dict(mr.settings_for("filled", {}), range="symmetric")
    assert mr.value_range(Z, dict(s, sym_mode="absmax")) == (-7.9, 7.9)
    assert mr.value_range(Z, dict(s, sym_mode="min")) == (-3.2, 3.2)
    assert mr.value_range(Z, dict(s, sym_mode="max")) == (-7.9, 7.9)
    assert mr.value_range(Z, dict(s, sym_mode="value", sym_value=4)) == (-4.0, 4.0)
    levels = mr.levels_for(Z, dict(s, sym_mode="min"))
    assert np.isclose(levels[0], -3.2) and np.isclose(levels[-1], 3.2)
    assert np.isclose(levels[len(levels) // 2], 0.0)


def test_vectors_wrap_to_pm180():
    lon = np.arange(0, 360, 90.0)            # 0, 90, 180, 270
    lat = np.array([10.0, 0.0, -10.0])       # north to south
    u = np.tile(lon, (3, 1))
    v = np.tile(lat[:, None], (1, 4))
    lon2, lat2, u2, v2 = mr._lon_pm180(lon, lat, u, v)
    assert list(lon2) == [-180, -90, 0, 90]
    assert list(u2[0]) == [180, 270, 0, 90]  # the values travel with their longitudes
    assert list(lat2) == [-10, 0, 10] and list(v2[:, 0]) == [-10, 0, 10]


def test_key_label():
    assert mr.key_label(5, "m/s", {}) == "5 m/s"
    assert mr.key_label(5, "m/s", {"key_label": "{value} {units} wind"}) == "5 m/s wind"
    assert mr.key_label(5, "m/s", {"key_label": "Reference"}) == "Reference"


def test_colorbar_geometry():
    s = mr.settings_for("filled", {})
    assert mr.cbar_geometry(s) == mr.CBAR_DEFAULTS["horizontal"]
    s = dict(s, cbar_orientation="vertical", cbar_width=0.05)
    assert mr.cbar_geometry(s)[0] == 0.05


def test_midpoint_and_boundary_norms():
    s = mr.settings_for("filled", {"norm": "midpoint", "norm_center": 0.0, "norm_at": 0.25})
    norm = mr.make_norm(s, -2.0, 6.0)
    assert np.allclose(norm(np.array([-2.0, 0.0, 6.0])), [0.0, 0.25, 1.0])
    assert np.allclose(norm.inverse(np.array([0.0, 0.25, 1.0])), [-2.0, 0.0, 6.0])
    assert mr.typed_ticks({"cbar_ticks": "0:5:15"}).tolist() == [0, 5, 10, 15]
    assert mr.typed_ticks({"cbar_ticks": ""}) is None


def test_view_subset_crops_and_thins():
    lon = np.arange(0, 360, 1.0)
    lat = np.arange(-89.5, 90, 1.0)
    d = mr.LayerData(0, "filled", "L", lon, lat, z=np.add.outer(lat, lon),
                     settings=mr.settings_for("filled", {}))
    part = mr.view_subset(d, (-30.0, 30.0, 0.0, 40.0), 1000, 1000)
    assert part.z.shape[0] < 50 and part.z.shape[1] < 70
    assert np.all(np.diff(part.lon) > 0)                  # increasing across 0 E
    assert part.whole is d and part.settings["cyclic"] == "off"
    thin = mr.view_subset(d, None, 90, 45)
    assert thin.z.shape == (45, 90) and thin.settings["cyclic"] == "on"
    assert mr.view_subset(d, None, 10000, 10000) is d
    assert mr.view_subset(d, None, 10000, 10000, stride=4).z.shape == (45, 90)


def test_vectors_turned_into_plate_carree_components():
    lat = np.array([0.0, 60.0])
    u = np.array([[1.0, 1.0], [1.0, 1.0]])
    v = np.array([[0.0, 1.0], [0.0, 1.0]])
    ur, vr = mr.earth_to_map_components(u, v, lat)
    assert np.allclose(np.hypot(ur, vr), np.hypot(u, v))          # speeds kept
    assert np.allclose([ur[0, 0], vr[0, 0]], [1.0, 0.0])          # due east stays east
    assert np.allclose([ur[0, 1], vr[0, 1]], [1.0, 1.0])          # the equator is unchanged
    # At 60°N a degree of longitude is half as long: north-east leans east.
    assert np.isclose(ur[1, 1] / vr[1, 1], 2.0)


def test_norms_listed_in_menu_order():
    assert list(mr.NORMS) == ["linear", "boundary", "midpoint", "twoslope", "log",
                              "symlog", "power"]


def test_cmap_package():
    assert mr.cmap_package("viridis") is None
    assert mr.cmap_package("rocket_r") == "seaborn"
    assert mr.cmap_package("cmo.thermal") == "cmocean.cm"
    assert mr.cmap_package("cmc.batlow") == "cmcrameri.cm"


def test_colorbar_title_stays_inside_the_figure():
    """The room kept under the map fits the tick labels and the title."""
    import matplotlib.cm as cm
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    for width, height, scale, orient in [(1200, 800, 0.5, "horizontal"), (800, 500, 1, "horizontal"),
                                         (500, 300, 2, "horizontal"), (1600, 500, 1, "vertical")]:
        st = {"cbar_orientation": orient, "cbar_scale": scale, "cbar_label": "Wind (m s-1)"}
        W_pt, H_pt = width * 0.72, height * 0.72
        left, right, top, bottom = 30 / W_pt, 1 - 36 / W_pt, 1 - 10 / H_pt, 22 / H_pt
        g = mr.cbar_geometry(st)
        if orient == "horizontal":
            a = scale * (g[1] + g[2])
            bottom = (bottom + a * top + mr.cbar_text_room(st, orient) / H_pt) / (1 + a)
        else:
            a = scale * (g[0] + g[2])
            right = (right + a * left - mr.cbar_text_room(st, orient) / W_pt) / (1 + a)
        fig = Figure(figsize=(width / 100, height / 100), dpi=100)
        FigureCanvasAgg(fig)
        ax = fig.add_axes([left, bottom, right - left, top - bottom])
        m = cm.ScalarMappable(cmap="viridis")
        m.set_clim(-1234.5, 1234.5)
        bar = mr._Bar(m, st["cbar_label"], orient, "both", np.linspace(-1200, 1200, 7),
                      g[0], g[1], g[2], scale, {})
        mr._place_colorbars(fig, ax.get_position(), [bar], {"label": "k", "outline": "k"},
                            18 / H_pt, 32 / W_pt)
        fig.canvas.draw()
        box = fig.axes[-1].get_tightbbox(fig.canvas.get_renderer())
        assert box.y0 >= 0 and box.x1 <= width, (width, height, scale, orient)


def test_spacing_that_no_longer_fits_is_set_aside():
    """A Spacing typed for one set of units, after the units change."""
    from esdtools.render import levels as lv
    z = np.linspace(0.0, 2.3e-4, 50)                    # kg m-2 s-1
    s = {"range": "auto", "level_mode": "interval", "interval": 2e-5}
    lev, _ = lv.levels_and_ticks(z, s)
    assert np.allclose(np.diff(lev), 2e-5) and lev[-1] >= z.max() - 1e-5
    assert not lv.spacing_set_aside(z, s)
    mm_day = z * 86400                                   # now mm/day: 0 .. 19.9
    lev, _ = lv.levels_and_ticks(mm_day, s)
    assert 3 <= len(lev) <= 30 and lev[0] <= 0 and lev[-1] >= mm_day.max() - 1e-9
    assert lv.spacing_set_aside(mm_day, s)
    tiny = z / 1000                                      # a spacing far too wide
    lev, _ = lv.levels_and_ticks(tiny, s)
    assert len(lev) >= 3 and lv.spacing_set_aside(tiny, s)


def test_hold_key_follows_preprocessing_not_time():
    from esdtools.core import data_model as dm
    layer = dm.LayerSpec(name="L", path="f.nc", variable="t", time_index=0)
    k0 = mr.hold_key(layer)
    layer.time_index = 5
    assert mr.hold_key(layer) == k0
    layer.processing = {"units": {"to": "degC"}}
    assert mr.hold_key(layer) != k0


def test_a_saved_figure_looks_as_it_does_on_screen():
    """Text is sized in points: a figure saved at another size in inches than
    the screen's had its text smaller. save_geometry draws it at the screen's
    size and gets the pixels from the resolution instead."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    def title_share(w_in, h_in, dpi):
        fig = Figure(figsize=(w_in, h_in), dpi=dpi)
        FigureCanvasAgg(fig)
        ax = fig.add_axes([0.1, 0.1, 0.8, 0.7])
        t = ax.set_title("Surface temperature", fontsize=14)
        fig.canvas.draw()
        box = t.get_window_extent()
        px_w, px_h = fig.canvas.get_width_height()
        return box.height / px_h, box.width / px_w, (px_w, px_h)

    screen_in = (8.0, 5.0)                    # an 800 x 500 canvas
    on_screen = title_share(*screen_in, 100 * 2)          # drawn at dpr 2
    w, h, dpi = mr.save_geometry(screen_in, 10.0, 300, "png")
    assert (w, h) == screen_in and abs(dpi - 375.0) < 1e-9
    saved = title_share(w, h, dpi)
    assert saved[2] == (3000, 1875), "10 in at 300 dpi, the shape on screen"
    assert abs(saved[0] - on_screen[0]) < 0.004 and abs(saved[1] - on_screen[1]) < 0.004
    # The old way: drawn 10 in wide, the title came out 80% as big.
    old = title_share(10.0, 6.25, 300)
    assert old[1] < 0.85 * on_screen[1]
    # A vector file is the on-screen figure itself.
    assert mr.save_geometry(screen_in, 10.0, 300, "pdf") == (8.0, 5.0, 300.0)


def test_shading_off_draws_only_the_hatching():
    """A filled or gridded layer with its shading off: no colors and no
    colorbar, but its hatching (a p-value layer hatched where p < 0.05)."""
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.collections import QuadMesh
    from matplotlib.figure import Figure
    from esdtools.render import fields
    lon = np.linspace(0, 350, 36)
    lat = np.linspace(-80, 80, 17)
    p = np.where(lat[:, None] > 0, 0.01, 0.5) + 0 * lon[None, :]
    for kind in ("filled", "gridded"):
        base = {"hatch": True, "hatch_rule": "below", "hatch_value": 0.05}
        shown = mr.LayerData(index=0, kind=kind, name="p", lon=lon, lat=lat, z=p,
                             settings=mr.settings_for(kind, base))
        ax = Figure().add_subplot(111)
        assert fields._draw_field(ax, shown, None) is not None, "shaded: a colorbar"
        n_shaded = len(ax.collections) + len(ax.images)
        off = mr.LayerData(index=0, kind=kind, name="p", lon=lon, lat=lat, z=p,
                           settings=mr.settings_for(kind, dict(base, shading=False)))
        ax = Figure().add_subplot(111)
        assert fields._draw_field(ax, off, None) is None, "no colorbar"
        drawn = list(ax.collections) + list(ax.images)
        assert drawn and len(drawn) < n_shaded, (kind, drawn)
        assert not any(isinstance(c, QuadMesh) for c in drawn), "no colors"
        assert any(any(getattr(c, "hatches", None) or [None]) or
                   (hasattr(c, "get_hatch") and c.get_hatch()) for c in drawn), "the hatching"
        from esdtools.render.colorbars import _bar_for
        assert _bar_for(off, None) is None
    assert mr.settings_for("filled", {})["shading"] is True
