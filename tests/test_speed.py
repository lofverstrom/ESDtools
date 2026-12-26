"""Speed work: layered drawing must look the same as drawing in one go, the
quick contour/image paths must lay a grid out correctly, and the timing log
must record the steps.

Cartopy isn't needed: the map is a plain matplotlib Axes with a stand-in
projection, and Projection Studio's map code is replaced by a few artists
at different zorders (a fill under the data, lines over it, text on top).
"""
from __future__ import annotations

import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.core import map_bridge as mb  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402
from esdtools.core import perf  # noqa: E402


# --------------------------------------------------------------------------
# Stand-ins for Cartopy and Projection Studio
# --------------------------------------------------------------------------
class _PlateCarree:
    """Enough of cartopy.crs.PlateCarree: data in lon/lat on a plain Axes."""

    proj4_params = {"lon_0": 0.0}
    x_limits = (-180.0, 180.0)
    y_limits = (-90.0, 90.0)

    def __init__(self, central_longitude=0.0):
        self.proj4_params = {"lon_0": float(central_longitude)}

    def _as_mpl_transform(self, axes):
        return axes.transData

    def _as_mpl_axes(self):
        from matplotlib.axes import Axes

        crs = self

        class MapAxes(Axes):
            name = "stand-in map"

            def __init__(self, *a, **k):
                super().__init__(*a, **k)
                self.projection = crs
        return MapAxes, {}

    def transform_points(self, src, lon, lat):
        c = self.proj4_params["lon_0"]
        x = (np.asarray(lon, float) - c + 180.0) % 360.0 - 180.0
        # the right edge stays at +180 rather than wrapping to -180
        x = np.where(np.isclose(x, -180.0) & (np.asarray(lon, float) - c > 0), 180.0, x)
        return np.stack([x, np.asarray(lat, float), np.zeros_like(x)], axis=-1)


def _install_fakes():
    """Put the stand-ins in place; returns what to put back afterwards."""
    saved = {k: sys.modules.get(k) for k in ("cartopy", "cartopy.crs", "cartopy.util")}
    saved_modules = mb._modules
    ccrs = types.ModuleType("cartopy.crs")
    ccrs.PlateCarree = _PlateCarree
    util = types.ModuleType("cartopy.util")

    def add_cyclic_point(f, coord):
        return (np.concatenate([f, f[:, :1]], axis=1),
                np.append(coord, coord[0] + 360.0))
    util.add_cyclic_point = add_cyclic_point
    cartopy = types.ModuleType("cartopy")
    cartopy.crs, cartopy.util = ccrs, util
    sys.modules.update({"cartopy": cartopy, "cartopy.crs": ccrs, "cartopy.util": util})

    pj = types.SimpleNamespace(
        build=lambda proj, params: _PlateCarree(),
        build_cached=lambda proj, params: _PlateCarree(),
        is_default_view=lambda *a: True)
    lines = [
        "ax.set_facecolor('#f4f1ea')",
        "ax.fill_between([-180, 180], [-60, -60], [-20, -20], color='#c9dcb3', zorder=0)",
        "ax.plot([-180, 180], [10, 40], color='#223', linewidth=1.5, zorder=3)",
        "ax.plot([-100, 120], [-80, 70], color='#823', linewidth=1.0, zorder=1.7)",
        "ax.text(0, 0, 'MAP', fontsize=20, zorder=6)",
        "ax.set_xlim(-180, 180)",
        "ax.set_ylim(-90, 90)",
    ]
    cg = types.SimpleNamespace(
        normalize=lambda s: s,
        palette=lambda c: {"figure": "#ffffff", "label": "#111111", "outline": "#444444"},
        label_spec=lambda c: {"size": 8, "sides": {"left": True, "bottom": True}},
        exec_namespace=lambda s: {},
        body_lines=lambda state, crs, ax, fast: lines,
        fill_color=lambda content, which: "none",
    )
    mb._modules = (pj, cg)
    return saved, saved_modules


def _restore(saved):
    modules, saved_modules = saved
    for k, v in modules.items():
        if v is None:
            sys.modules.pop(k, None)
        else:
            sys.modules[k] = v
    mb._modules = saved_modules


def with_fakes(test):
    """Run a test with the stand-ins, then put the real modules back."""
    import functools

    @functools.wraps(test)
    def run(*args, **kwargs):
        saved = _install_fakes()
        try:
            return test(*args, **kwargs)
        finally:
            _restore(saved)
    return run

STATE = {"projection": "PlateCarree", "params": {}, "zoom": 1.0, "ox": 0.0, "oy": 0.0,
         "content": {"gridlines": True, "labels": True}}


def _layers():
    lon = np.arange(0.0, 360.0, 2.0)
    lat = np.arange(-89.0, 90.0, 2.0)
    field_ = np.sin(np.deg2rad(lat))[:, None] * 20 + np.cos(np.deg2rad(lon))[None, :] * 10
    a = mr.LayerData(0, "filled", "T", lon, lat, z=field_, label="T [K]",
                     settings=mr.settings_for("filled", {"alpha": 0.8}))
    b = mr.LayerData(1, "contour", "P", lon, lat, z=field_[::-1] * 2,
                     settings=mr.settings_for("contour", {"above_fill": True}))
    c = mr.LayerData(2, "gridded", "Q", lon, lat, z=field_ + 5,
                     settings=mr.settings_for("gridded", {"alpha": 0.5,
                                                          "cbar_orientation": "vertical"}))
    return [a, b, c]


def _draw(layers, cache=None):
    return mr.render_view(STATE, layers, 700, 420, 100.0, {"thin": False}, 0, cache)[0]


def _diff(a, b) -> int:
    return int(np.max(np.abs(a.astype(int) - b.astype(int))))


# --------------------------------------------------------------------------
@with_fakes
def test_layered_drawing_matches_one_pass():
    layers = _layers()
    one_pass = _draw(layers)
    cache = mr.LayerCache()
    first = _draw(layers, cache)            # new layout: drawn in one go
    assert _diff(first, one_pass) == 0
    second = _draw(layers, cache)           # the parts are made
    assert _diff(second, one_pass) <= 3
    assert cache.images                     # and kept

    # Restyle one layer: only it is drawn again, and the picture is right.
    restyled = _layers()
    restyled[1].settings = mr.settings_for("contour", {"above_fill": True,
                                                       "color": "#ff0000", "linewidth": 2})
    for other, before in zip(restyled, layers, strict=True):
        if other is not restyled[1]:
            other.z, other.lon, other.lat = before.z, before.lon, before.lat
    restyled[1].lon, restyled[1].lat = layers[1].lon, layers[1].lat
    kept = dict(cache.images)
    got = _draw(restyled, cache)
    assert _diff(got, _draw(restyled)) <= 3
    reused = [k for k in cache.images if k in kept]
    assert reused, "the map and the other layers should come from the cache"
    # Again: now the reused parts come already stacked.
    restyled[1].settings = mr.settings_for("contour", {"above_fill": True, "color": "#0000ff"})
    assert _diff(_draw(restyled, cache), _draw(restyled)) <= 3
    assert cache.stacks


@with_fakes
def test_layered_drawing_with_a_layer_hidden_and_back():
    layers = _layers()
    cache = mr.LayerCache()
    _draw(layers, cache)
    _draw(layers, cache)
    shown = [layers[0], layers[2]]          # the contours switched off
    assert _diff(_draw(shown, cache), _draw(shown)) <= 3
    assert _diff(_draw(layers, cache), _draw(layers)) <= 3


def test_composite_numpy_matches_straight_alpha_over():
    rng = np.random.default_rng(1)
    a = rng.integers(0, 256, (20, 30, 4), dtype=np.uint8)
    a[..., 3] = 255
    b = rng.integers(0, 256, (20, 30, 4), dtype=np.uint8)
    out = a.copy()
    mr._over(out, b)
    sa = b[..., 3:4] / 255.0
    expect = b[..., :3] * sa + a[..., :3] * (1 - sa)
    assert np.max(np.abs(out[..., :3] - expect)) <= 1.0
    assert np.all(out[..., 3] == 255)


@with_fakes
def test_projected_grid_closes_the_seam():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    fig = Figure()
    ax = fig.add_subplot(projection=_PlateCarree(central_longitude=30.0))
    lon = np.arange(0.0, 360.0, 10.0)
    lat = np.array([-10.0, 0.0, 10.0])
    f = np.tile(lon, (3, 1))
    X, Y, F = mr._projected_grid(ax, _PlateCarree(), lon, lat, f, closed=True)
    assert X.shape == (3, 37)                            # 210 E is on the edge: repeated
    assert np.all(np.diff(X[0]) > 0)                     # left to right, no jump
    assert abs(X[0, 0] + 180) < 1e-3 and abs(X[0, -1] - 180) < 1e-3
    assert np.allclose(F[:, 0], F[:, -1])                # the same value at both edges
    # Off the edge, the edge columns carry the value between the last and the first.
    X2, _Y2, F2 = mr._projected_grid(ax, _PlateCarree(), lon + 5.0, lat, f, closed=True)
    assert X2.shape == (3, 38) and np.all(np.diff(X2[0]) > 0)
    # the edge (210 E) is halfway between the columns at 205 E (value 200) and 215 E (210)
    assert np.allclose(F2[:, 0], F2[:, -1]) and np.allclose(F2[0, 0], 205.0)
    # A regional grid crossing the map's edge isn't laid out (it needs cutting).
    lon_r = np.arange(190.0, 230.0, 5.0)                 # the edge is at 210
    assert mr._projected_grid(ax, _PlateCarree(), lon_r, lat, np.ones((3, lon_r.size)),
                              closed=False) is None


@with_fakes
def test_plate_carree_image_covers_the_cells():
    from matplotlib.figure import Figure

    fig = Figure()
    ax = fig.add_subplot(projection=_PlateCarree())
    lon = np.arange(0.5, 360.0, 1.0)
    lat = np.arange(89.5, -90.0, -1.0)                    # north to south
    f = np.add.outer(lat, lon)
    got = mr._plate_carree_image(ax, lon, lat, f, closed=True)
    assert got is not None
    img, (x0, x1, y0, y1) = got
    assert img.shape == (180, 361)
    assert (y0, y1) == (-90.0, 90.0)
    assert abs(x0 + 180.0) < 1e-9 and x1 >= 180.0
    assert img[0, 0] == f[-1, 180]                         # south row first, from -179.5
    # Uneven spacing: not an image.
    assert mr._plate_carree_image(ax, np.array([0, 1, 3.0]), np.array([0, 1.0]),
                                  np.ones((2, 3)), closed=False) is None


@with_fakes
def test_timing_log(tmp_path):
    perf.enable(True)
    perf.LOG_PATH = str(tmp_path / "timing.log")
    try:
        _draw(_layers())
    finally:
        perf.enable(False)
    text = open(perf.LOG_PATH, encoding="utf-8").read()
    assert "draw full" in text and "build: map features" in text
    assert "draw: map" in text and "layer 1 T (filled)" in text


# --------------------------------------------------------------------------
# Save figure's "What": the whole figure, without colorbars, colorbars only
@with_fakes
def test_save_parts(tmp_path):
    from PIL import Image

    layers = _layers()
    sizes = {}
    for part in ("all", "map", "colorbar"):
        path = str(tmp_path / f"{part}.png")
        mr.save(path, STATE, layers, 7.0, 4.2, 100, {"thin": False}, part=part)
        sizes[part] = Image.open(path).size
    assert sizes["all"] == sizes["map"] == (700, 420), sizes
    w, h = sizes["colorbar"]
    assert w < 700 and h < 420, "only the colorbars, cut out"
    # Without colorbars: the map takes their room (no colorbar axes at all).
    from esdtools.render.figure import build_figure
    import dataclasses
    plain = [dataclasses.replace(d, settings=dict(d.settings, colorbar=False)) for d in layers]
    assert not mr.colorbar_axes(build_figure(STATE, plain, 700, 420, 100.0, {"thin": False}))
    assert len(mr.colorbar_axes(build_figure(STATE, layers, 700, 420, 100.0,
                                             {"thin": False}))) == 2
    # A figure with no colorbar: "Colorbars only" says so.
    try:
        mr.save(str(tmp_path / "none.png"), STATE, plain, 7.0, 4.2, 100, {"thin": False},
                part="colorbar")
    except ValueError as exc:
        assert "no colorbar" in str(exc)
    else:
        raise AssertionError("no colorbar: an error")
    assert set(mr.SAVE_PARTS) == {"all", "map", "colorbar"}


@with_fakes
def test_save_tight(tmp_path):
    """Tight margins: the empty space trimmed, everything drawn kept."""
    from PIL import Image

    layers = _layers()
    full, tight = str(tmp_path / "full.png"), str(tmp_path / "tight.png")
    mr.save(full, STATE, layers, 7.0, 4.2, 100, {"thin": False})
    mr.save(tight, STATE, layers, 7.0, 4.2, 100, {"thin": False}, tight=True)
    (fw, fh), (tw, th) = Image.open(full).size, Image.open(tight).size
    assert (fw, fh) == (700, 420)
    assert tw <= fw and th <= fh and (tw < fw or th < fh), ((fw, fh), (tw, th))
    # Nothing cut: the trimmed picture's ink is the full one's ink, cropped.
    a = np.asarray(Image.open(full).convert("L"), dtype=int)
    b = np.asarray(Image.open(tight).convert("L"), dtype=int)
    assert (a < 250).sum() <= (b < 250).sum() * 1.05 + 50
