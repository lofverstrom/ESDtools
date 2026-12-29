"""Start from an example (core/gallery.py): the examples found in a folder
(its plots/), by theme in order, each titled from its plot (or its file's
name when the plot's title is only {date} words), with what it is and its
data files (a missing one said); search by words; a picture drawn into the
cache, named so a changed plot or data file is drawn again."""
from __future__ import annotations

import os
import time

import numpy as np
import pytest

os.environ.setdefault("MPLBACKEND", "Agg")

from esdtools.core import gallery as G  # noqa: E402


def _examples(tmp_path, xr):
    """examples/{data,plots/ocean,plots/tables} with three plots."""
    from esdtools.core import data_model as dm
    from esdtools.core import plot_state
    root = tmp_path / "examples"
    (root / "data").mkdir(parents=True)
    lat, lon = np.linspace(-80, 80, 9), np.arange(0, 360, 30.0)
    nc = str(root / "data" / "sst.nc")
    xr.Dataset({"tos": (("lat", "lon"), 15 + 10 * np.cos(np.radians(lat))[:, None]
                        + 0 * lon[None, :], {"units": "degC"})},
               coords={"lat": ("lat", lat, {"units": "degrees_north"}),
                       "lon": ("lon", lon, {"units": "degrees_east"})}).to_netcdf(nc)

    def plot(rel, title, path=nc, line=False):
        p = root / "plots" / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        spec = dm.LayerSpec(path=path, variable="tos", plot_type="filled")
        if line:
            spec.view, spec.axes = "section", {"x": "lon", "y": ""}
        figure = {"titles": {"center": title}, "section_titles": {"center": title}}
        plot_state.write(str(p), plot_state.make([spec], {"projection": "Robinson"},
                                                 figure, str(p)))
        return str(p)

    plot("ocean/ocean_2_warm_seas.pstudio", "Warm seas")
    plot("ocean/ocean_1_sst.pstudio", "{date} {hour}:00")
    plot("tables/tables_1_csv_line.pstudio", "A line", line=True)
    plot("atmosphere/atmosphere_1_gone.pstudio", "Gone", path=str(root / "data" / "no.nc"))
    (root / "plots" / "ocean" / "notes.txt").write_text("not a plot")
    return str(root), nc


def test_finding_and_listing(tmp_path, monkeypatch):
    xr = pytest.importorskip("xarray")
    root, _nc = _examples(tmp_path, xr)
    monkeypatch.delenv("ESDTOOLS_EXAMPLES", raising=False)
    assert G.find_examples(root) == os.path.join(root, "plots")
    assert G.find_examples(os.path.join(root, "plots")) == os.path.join(root, "plots")
    assert G.plots_of(str(tmp_path / "nothing")) is None
    monkeypatch.setenv("ESDTOOLS_EXAMPLES", root)
    assert G.find_examples("") == os.path.join(root, "plots")

    groups = G.list_examples(G.find_examples(root))
    assert [g.name for g in groups] == ["atmosphere", "ocean", "tables"], "the themes' order"
    ocean = groups[1]
    assert ocean.title == "Ocean"
    assert [e.number for e in ocean.examples] == [1, 2], "by their numbers"
    sst, warm = ocean.examples
    assert sst.title == "Sst", "{date} words alone: the file's name"
    assert warm.title == "Warm seas" and warm.what == "Map · Robinson · filled contours"
    assert warm.files == ["sst.nc"] and warm.ready
    line = groups[2].examples[0]
    assert line.what == "Line plot" and groups[2].title.startswith("Tables")
    gone = groups[0].examples[0]
    assert gone.missing == ["no.nc"] and not gone.ready

    found = G.search(groups, "warm map")
    assert [e.title for g in found for e in g.examples] == ["Warm seas"]
    assert [e.title for g in G.search(groups, "csv") for e in g.examples] == ["A line"]
    assert G.search(groups, "") == groups and G.search(groups, "zzz") == []


def test_titles_from_names():
    assert G._name_title("atmosphere_1_jet_streams_in_january", "atmosphere") == \
        (1, "Jet streams in january")
    assert G._name_title("grid_2_displaced_pole", "grids") == (2, "Displaced pole")
    assert G._name_title("plot_unstructured_topography", "unstructured") == \
        (0, "Unstructured topography")
    assert G._clean("The world\\n Drawn {date}") == "The world"
    assert G._clean("{date} {hour}:00 UTC") == ""


def test_pictures_and_the_cache(tmp_path):
    xr = pytest.importorskip("xarray")
    pytest.importorskip("cartopy")
    root, nc = _examples(tmp_path, xr)
    ex = G.list_examples(G.find_examples(root))[1].examples[1]
    cache = str(tmp_path / "cache")
    assert G.preview_path(ex, cache) is None
    out = G.render_preview(ex, cache)
    assert out == G.preview_path(ex, cache) and os.path.getsize(out) > 2000
    from PIL import Image
    w, _h = Image.open(out).size
    assert 0.6 * G.PREVIEW_W <= w <= G.PREVIEW_W + 2, "about the picture's width (trimmed)"
    key = G.preview_key(ex)
    time.sleep(1.1)
    os.utime(nc)                               # the data changed: drawn again
    assert G.preview_key(ex) != key and G.preview_path(ex, cache) is None
    line = G.list_examples(G.find_examples(root))[2].examples[0]
    assert os.path.exists(G.render_preview(line, cache)), "a line plot too"


def test_figure_options_for_a_line_plot():
    opts = G.options_for_file({"titles": {"center": "Map title"},
                               "section_titles": {"center": "Line title"},
                               "aspect": [4, 3]}, "section")
    assert opts["titles"]["center"] == "Line title"
    assert opts.get("box_aspect") == pytest.approx(0.75)
    opts = G.options_for_file({"titles": {"center": "Map title"}}, "map")
    assert opts["titles"]["center"] == "Map title"
