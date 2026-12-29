"""The figure check before saving (render/figure_check.py): text too small at
the printed width, with the width that makes it big enough; text cut off at
the edge; a colorbar without units, with a label that says them; rainbow
and red-green colormaps, with a safe one of the same kind; the legend over
lines or a shaded band, and not when it is clear of them; and a whole
figure, built as Save figure builds it."""
from __future__ import annotations

import os
import types

import numpy as np
import pytest

os.environ.setdefault("MPLBACKEND", "Agg")
import matplotlib  # noqa: E402

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from esdtools.render import figure_check as fc  # noqa: E402


def _layer(**kw):
    base = dict(kind="filled", index=0, name="tas", units="degC", label="",
                label_name="Temperature", variable="tas", long_name="temperature",
                settings={"cmap": "viridis", "colorbar": True}, view="map",
                z=np.linspace(10, 30, 50).reshape(5, 10), lon=np.arange(10.0),
                lat=np.arange(5.0))
    base.update(kw)
    return types.SimpleNamespace(**base)


def _drawn(fig):
    fig.canvas.draw()
    return fig


# -- text --------------------------------------------------------------------------------
def test_small_text_and_the_width_that_fixes_it():
    fig = _drawn(plt.figure(figsize=(10, 6)))
    ax = fig.add_subplot()
    ax.set_title("A title", fontsize=12)
    ax.plot([0, 1], [0, 1])
    for t in ax.get_xticklabels() + ax.get_yticklabels():
        t.set_fontsize(10)
    fig.canvas.draw()
    # 3.5 in from 10 in: 12 pt prints at 4.2, 10 pt at 3.5.
    found = fc._small_text(fig, 0.35, 3.5)
    assert len(found) == 1 and found[0].key == "small_text"
    assert "the axis numbers (3.5 pt)" in found[0].text and "the titles (4.2 pt)" in found[0].text
    kind, width = found[0].fix
    assert kind == "width" and width == pytest.approx(3.5 * 6 / 3.5, abs=0.1)
    assert fc._small_text(fig, 0.7, 7.0) == [], "7 in wide: all at 7 pt or more"
    plt.close(fig)


def test_text_cut_off_at_the_edge():
    fig = plt.figure(figsize=(6, 4))
    ax = fig.add_subplot()
    ax.plot([0, 1], [0, 1])
    fig.text(0.98, 0.5, "A long note that runs off the side")
    _drawn(fig)
    found = fc._cut_off(fig)
    assert found and "A long note" in found[0].text
    plt.close(fig)
    fig = plt.figure(figsize=(6, 4))
    fig.add_subplot().plot([0, 1], [0, 1])
    assert fc._cut_off(_drawn(fig)) == []
    plt.close(fig)


def test_roles_name_the_colorbar_and_titles():
    fig = plt.figure(figsize=(6, 4))
    ax = fig.add_subplot()
    m = ax.pcolormesh(np.arange(12).reshape(3, 4))
    ax.set_title("Map", loc="left")
    cax = fig.add_axes([0.2, 0.05, 0.6, 0.03])
    cax._cp_colorbar = True
    fig.colorbar(m, cax=cax, orientation="horizontal")
    _drawn(fig)
    known = fc.roles(fig)
    assert known[id(ax._left_title)] == "the titles"
    assert all(known[id(t)] == "the colorbar" for t in cax.get_xticklabels())
    plt.close(fig)


# -- units and colors --------------------------------------------------------------------
def test_a_colorbar_without_units():
    d = _layer(settings={"cmap": "viridis", "cbar_label": "Temperature"})
    found = fc._units([d])
    assert len(found) == 1 and "°C" in found[0].text
    assert found[0].fix == ("layer", 0, {"cbar_label": "Temperature ({unit})"})
    assert fc._units([_layer(settings={"cbar_label": "Temperature ({unit})"})]) == []
    assert fc._units([_layer(label="Temperature (°C)", settings={})]) == []
    assert fc._units([_layer(units="", settings={"cbar_label": "x"})]) == [], "no units"
    assert fc._units([_layer(settings={"cbar_label": "T", "colorbar": False})]) == []


def test_rainbow_and_red_green_colormaps():
    found = fc._colormaps([_layer(settings={"cmap": "jet"})])
    assert [f.key for f in found] == ["rainbow"] and found[0].severity == "warning"
    assert found[0].fix[2]["cmap"] == "viridis", "one-way data"
    two = _layer(settings={"cmap": "jet"}, z=np.linspace(-5, 5, 50).reshape(5, 10))
    assert fc._colormaps([two])[0].fix[2]["cmap"] == "RdBu_r", "both sides of zero"
    turbo = fc._colormaps([_layer(settings={"cmap": "turbo"})])
    assert turbo[0].severity == "note"
    rg = fc._colormaps([_layer(settings={"cmap": "RdYlGn"})])
    assert [f.key for f in rg] == ["red_green"] and rg[0].fix[2]["cmap"] == "RdYlBu"
    assert fc._colormaps([_layer(settings={"cmap": "viridis"})]) == []
    assert fc._colormaps([_layer(settings={"cmap": "RdBu_r"})]) == []


# -- the legend --------------------------------------------------------------------------
def _legend_fig(loc, band=False):
    fig = plt.figure(figsize=(8, 5))
    ax = fig.add_subplot()
    x = np.linspace(0, 10, 200)
    ax.plot(x, np.full_like(x, 9.2), label="high")     # (well inside an upper legend)
    ax.plot(x, np.full_like(x, 1.5), label="low")
    if band:
        ax.fill_between(x, 0, 10, alpha=0.2)
    ax.set_ylim(0, 10)
    ax.legend(loc=loc)
    return _drawn(fig)


def test_the_legend_over_lines_and_bands():
    fig = _legend_fig("upper right")
    found = fc._legend_over(fig, [])
    assert found and found[0].fix == ("legend", {"loc": "outside right"})
    plt.close(fig)
    fig = _legend_fig("center")
    assert fc._legend_over(fig, []) == [], "between the lines: clear"
    plt.close(fig)
    fig = _legend_fig("center", band=True)
    found = fc._legend_over(fig, [])
    assert found and "shaded band" in found[0].text
    plt.close(fig)


# -- a whole figure ----------------------------------------------------------------------
def test_a_whole_figure(tmp_path):
    xr = pytest.importorskip("xarray")
    pytest.importorskip("cartopy")
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge
    from esdtools.render import layer_data as LD
    from esdtools.render import map_render as mr
    _pj, cg = map_bridge.load()
    lat, lon = np.linspace(-80, 80, 17), np.arange(0, 360, 20.0)
    z = 15 + 10 * np.cos(np.radians(lat))[:, None] + 0 * lon[None, :]
    path = str(tmp_path / "t.nc")
    xr.Dataset({"tas": (("lat", "lon"), z, {"units": "degC"})},
               coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(path)
    store = dm.DatasetStore()
    store.open(path)
    spec = dm.LayerSpec(path=path, variable="tas", plot_type="filled")
    spec.settings.update({"cmap": "jet", "cbar_label": "Temperature"})
    data, problems = LD.prepare_layers([spec], store)
    assert not problems
    state = cg.normalize(cg.default_state() if hasattr(cg, "default_state") else {})
    opts = mr.options_for({})
    found = fc.check(state, data, opts, (10.0, 6.5), 3.0)
    keys = [f.key for f in found]
    assert "small_text" in keys and "rainbow" in keys and "units" in keys
    found = fc.check(state, data, opts, (10.0, 6.5), 10.0)
    assert "small_text" not in [f.key for f in found], "at the screen's own width"
    assert fc.summary([]) == "Nothing to look at" and fc.summary(found[:1]) == "1 thing to look at"


# -- colors cut off, a title, the caption, the checklist ----------------------------------
def test_colors_cut_off_without_an_arrow():
    z = np.linspace(0, 100, 101).reshape(1, 101)
    cut = {"cmap": "viridis", "colorbar": True, "range": "manual",
           "levels_text": "10:10:90", "extend": "neither"}
    found = fc._clipped([_layer(z=z, settings=cut)])
    assert len(found) == 1 and "both ends" in found[0].text
    assert found[0].fix == ("layer", 0, {"extend": "both"})
    found = fc._clipped([_layer(z=z, settings=dict(cut, extend="min"))])
    assert found and "the high end" in found[0].text
    assert fc._clipped([_layer(z=z, settings=dict(cut, extend="both"))]) == []
    assert fc._clipped([_layer(z=z, settings={"cmap": "viridis", "colorbar": True,
                                               "extend": "neither"})]) == [], \
        "automatic levels hold the whole range: nothing cut off"


def test_a_title_and_the_caption_are_notes():
    assert fc._no_title({"titles": {"left": "", "center": "", "right": ""}})[0].severity == "note"
    assert fc._no_title({"titles": {"center": "July temperature"}}) == []
    from esdtools.core import citation as cp
    assert fc._caption("", ["tas.nc"]) == [], "written from the plot: says both"
    own = fc._caption("July mean temperature.", ["/data/tas_Amon.nc"])
    assert own and "where the data is from" in own[0].text and f"how to cite {cp.CITED}" in own[0].text
    assert own[0].fix == ("caption", "")
    assert fc._caption(f"From tas_Amon.nc. Made with {cp.CITED}.", ["/data/tas_Amon.nc"]) == []


def test_the_checklist_says_every_check():
    found = [fc.Finding("units", "x", "warning"), fc.Finding("no_title", "y", "note")]
    rows = dict(fc.checklist(found))
    assert len(rows) == len(fc.CHECKS)
    assert rows["Colorbars say their units"] == "warning"
    assert rows["A title"] == "note"
    assert rows["Text big enough when printed"] == "ok"
