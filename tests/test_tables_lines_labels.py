"""Tables whose times are seasons (DJF 1100/01) and whose header
has one name too many; Line plot and Markers for a variable with one
dimension; a line's markers; gridline labels typed (60°N) and placed by
hand; contour labels by hand (matplotlib's own hidden, or kept; started
from where matplotlib puts them); Cartopy's own labels only round the
edge; Edges only draws every cell."""
import os
import tempfile

import numpy as np
import pandas as pd

from esdtools.core import data_model as dm
from esdtools.core import readers as R

DJF = """season,date,value,climatology,anomaly
DJF 1100/01,-37.8975,-36.9982,-0.899256
DJF 1101/02,-37.5091,-36.9982,-0.510926
DJF 1102/03,-38.1495,-36.9982,-1.15128
DJF 1199/00,-37.7886,-36.9982,-0.790383
}
"""


def _djf_path():
    path = os.path.join(tempfile.mkdtemp(), "DJF.csv")
    with open(path, "w") as f:
        f.write(DJF)
    return path


def test_header_with_one_name_too_many_and_a_stray_line():
    df = R.tidy_frame(R._read_frame(_djf_path()))
    assert list(df.columns) == ["date", "value", "climatology", "anomaly"]
    assert len(df) == 4                                  # (the "}" line left out)
    assert df["anomaly"].notna().all()
    assert df["value"].iloc[0] == -37.8975


def test_seasons_and_other_times_read():
    assert R._one_date("DJF 1100/01")[:3] == (1101, 1, 15)   # its middle month
    assert R._one_date("MAM 1990")[:2] == (1990, 4)
    assert R._one_date("SON 2000")[:2] == (2000, 10)
    assert R._one_date("NDJFM 1990/91")[:2] == (1991, 1)
    assert R._one_date("Jan 1100")[:2] == (1100, 1)
    assert R._one_date("1100-03-02")[:3] == (1100, 3, 2)
    assert R._one_date("ANN 1100")[:2] == (1100, 7)
    assert R._one_date("hello") is None
    times, _attrs, bad = R.parse_times(pd.Series(["DJF 1990/91", "DJF 1991/92"]))
    assert bad == 0 and str(times[0])[:10] == "1991-01-15"
    times, attrs, bad = R.parse_times(pd.Series(["DJF 1100/01", "DJF 1101/02"]))
    assert bad == 0 and len(times) == 2
    try:
        import cftime  # noqa: F401
        assert times[0].year == 1101 and times[0].month == 1
    except ImportError:                                  # decimal years then
        assert attrs["units"] == "years" and 1101 < times[0] < 1101.1


def test_the_table_read_as_a_time_series():
    try:
        import xarray  # noqa: F401
    except ImportError:
        return
    ds = R.read_table(_djf_path())
    assert set(ds.data_vars) == {"value", "climatology", "anomaly"}
    assert ds.sizes["time"] == 4


def _var(dims, shape):
    v = dm.VarInfo("x", dims=tuple(dims), shape=tuple(shape))
    v.section_ok = True
    return v


def test_line_plot_and_markers_for_one_dimension():
    one = _var(("time",), (100,))
    assert dm.series_dim(one) == "time"
    assert dm.series_dim(_var(("time", "lat"), (10, 5))) == ""
    assert dm.series_dim(_var(("time", "lat"), (10, 1))) == "time"
    lay = dm.LayerSpec()
    dm.set_series_view(lay, one, "markers")
    assert lay.view == "section" and lay.axes == {"x": "time", "y": ""}
    assert dm.shown_view(lay, one) == "markers"
    dm.set_series_view(lay, one, "line")
    assert dm.shown_view(lay, one) == "line"
    lay.axes = {"x": "time", "y": "lat"}
    assert dm.shown_view(lay, one) == "section"
    assert dm.section_problems(dm.LayerSpec(view="section", axes={"x": "time", "y": ""}),
                               one) == []


def test_a_line_its_markers_or_both():
    from esdtools.render.section_render import line_style
    kw = line_style({"series": "markers", "color": "#FF0000", "markersize": 7,
                     "marker_edge": "#000000", "marker_edge_width": 1.0})
    assert kw["linestyle"] == "none" and kw["marker"] == "o"
    assert kw["markerfacecolor"] == "#FF0000" and kw["markeredgecolor"] == "#000000"
    assert kw["markersize"] == 7.0
    kw = line_style({"series": "line"})
    assert kw["marker"] is None and kw["linestyle"] == "-"
    kw = line_style({"series": "both", "marker": "s", "marker_color": "#00FF00"})
    assert kw["marker"] == "s" and kw["linestyle"] == "-"
    assert kw["markerfacecolor"] == "#00FF00" and kw["markeredgewidth"] == 0.0


def test_grid_labels_typed():
    from esdtools.render import overlays as ov
    assert ov.parse_degrees("60°N") == ("lat", 60.0, "ns")
    assert ov.parse_degrees("120 W") == ("lon", -120.0, "ew")
    assert ov.parse_degrees("240°") == ("lon", 240.0, "360")
    assert ov.parse_degrees("-30°", "lat") == ("lat", -30.0, "signed")
    assert ov.parse_degrees("95N") is None and ov.parse_degrees("60") is None
    item = ov.grid_label(12.0, 58.0, [], 10.0, {"grid": "lat"})
    assert item["text"] == "60°N"
    moved = ov.set_grid_value(item, "40°S")
    assert moved["points"][0] == [12.0, -40.0] and moved["text"] == "40°S"
    odd = ov.set_grid_value(item, "65°N")        # off the gridlines: kept there
    assert odd["points"][0][1] == 65.0 and odd["grid_snap"] == "none"
    lon = ov.set_grid_value(item, "240°")
    assert lon["grid"] == "lon" and lon["text"] == "240°"
    assert ov.set_grid_value(item, "nonsense") is None


def test_cartopy_labels_only_round_the_edge():
    from esdtools.maps import codegen as cg
    from test_map_edge import _PC
    for place, drawn in (("edges", True), ("inside", False), ("along", False),
                         ("hand", False)):
        st = cg.normalize({"projection": "PlateCarree",
                           "content": {"gridlines": True, "labels": True,
                                       "label_style": {"place": place}}})
        assert cg.label_spec(st["content"])["zorder"] == 7.0
        lines = [ln for ln in cg.body_lines(st, _PC(), "ax") if "gridlines(draw_labels=" in ln]
        assert lines and f"draw_labels={drawn}" in lines[0], (place, lines)


def _contour_data(settings):
    from esdtools.render import map_render as mr
    lon = np.linspace(-180, 180, 73)
    lat = np.linspace(-80, 80, 33)
    z = np.cos(np.deg2rad(lat))[:, None] * np.sin(np.deg2rad(lon))[None, :] * 10
    return mr.LayerData(0, "contour", "Z", lon, lat, z=z, settings=dict(settings))


def test_contour_labels_by_hand():
    from matplotlib.figure import Figure
    from esdtools.render import fields as F
    opts = F.contour_label_options({"label_spots": [[10, 10]]})
    assert opts["spots"] == [[10.0, 10.0]] and "keep_auto" not in opts   # (as before)
    assert "spots" not in F.contour_label_options({"label_where": "auto",
                                                   "label_spots": [[10, 10]]})
    opts = F.contour_label_options({"label_where": "hand", "label_auto": True})
    assert opts["spots"] == [] and opts["keep_auto"] is True
    d = _contour_data({"labels": True})
    lon, lat = np.meshgrid(d.lon, d.lat)

    def count(**kw):
        ax = Figure().add_subplot()
        cs = ax.contour(lon, lat, d.z, levels=[-5, 0, 5])
        return len(F.label_contours(ax, cs, **kw) or [])
    auto = count()
    assert auto > 0
    assert count(spots=[]) == 0                         # by hand, none placed yet
    assert count(spots=[[90.0, 0.0]]) == 1
    assert count(spots=[[90.0, 0.0]], keep_auto=True) == auto + 1
    spots = F.auto_label_spots(d)
    assert len(spots) > 0
    assert all(-180 <= x <= 180 and -80 <= y <= 80 for x, y in spots)


def test_edges_only_draws_every_cell():
    from esdtools.render import outline as O
    lon = np.arange(0.0, 40.0, 10.0)
    lat = np.arange(0.0, 30.0, 10.0)
    z = np.ones((3, 4))
    z[1, 1] = np.nan
    some = O.cell_segments(lon, lat, z)
    every = O.cell_segments(lon, lat, z, every=True)
    assert len(every) > len(some) - 1 and len(every) == 3 * 5 + 4 * 4


def test_hand_labels_go_to_the_nearest_line_highlighted_too():
    """Contour labels placed by hand: each click to the line nearest it, a
    highlighted line too (render/fields._hand_spots)."""
    from matplotlib.figure import Figure
    from esdtools.render import fields as FL
    ax = Figure().add_subplot()
    x, y = np.meshgrid(np.linspace(0, 10, 50), np.linspace(0, 10, 50))
    main = ax.contour(x, y, x, levels=[2.0, 8.0])
    high = ax.contour(x, y, x, levels=[5.0])
    shares = FL._hand_spots(ax, [main, high], [[5.1, 3.0], [1.9, 6.0], [7.8, 1.0]])
    assert shares[1] == [[5.1, 3.0]] and len(shares[0]) == 2
