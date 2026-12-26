"""The map's shape and frame (maps/codegen.py): a wedge (the lon/lat box as
the map's edge), an alternating frame (segments of two colors every `step`
degrees, whatever the map's shape) and gridline labels along a meridian and
a parallel. The statements are run here with stand-ins for Cartopy and
Shapely (a Plate Carree map: map coordinates are degrees)."""
from __future__ import annotations

import os
import sys
import types

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from esdtools.maps import codegen as cg  # noqa: E402


class _PC:
    """Plate Carree: degrees are the map's coordinates."""
    x_limits = (-180.0, 180.0)

    def transform_points(self, src, x, y):
        return np.column_stack([x, y, np.zeros_like(np.asarray(x, float))])

    def transform_point(self, x, y, src):
        return (x, y)


class _Box:
    def __init__(self, x0, y0, x1, y1):
        self.b = (x0, y0, x1, y1)
        self.area = (x1 - x0) * (y1 - y0)

    def intersection(self, other):
        a, b = self.b, other.b
        return _Box(max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3]))

    @property
    def exterior(self):
        x0, y0, x1, y1 = self.b
        return types.SimpleNamespace(coords=[(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)])


def _fakes():
    shapely = types.ModuleType("shapely")
    geom = types.ModuleType("shapely.geometry")
    geom.box = _Box
    shapely.geometry = geom
    ticker = types.ModuleType("cartopy.mpl.ticker")
    from matplotlib.ticker import MaxNLocator

    class Loc(MaxNLocator):
        def __init__(self):
            super().__init__(nbins=6, steps=[1, 2, 3, 5, 10])
    ticker.LongitudeLocator = ticker.LatitudeLocator = Loc
    ticker.LongitudeFormatter = ticker.LatitudeFormatter = lambda: (lambda v: f"{v:g}°")
    return {"shapely": shapely, "shapely.geometry": geom, "cartopy.mpl.ticker": ticker}


class _Ax:
    def __init__(self, xlim, ylim):
        from matplotlib.figure import Figure
        self.fig = Figure()
        self.real = self.fig.add_subplot()
        self.real.set_xlim(*xlim)
        self.real.set_ylim(*ylim)
        self.projection = _PC()
        self.projection.domain = _Box(-180, -90, 180, 90)
        self.spines = {"geo": types.SimpleNamespace(set_linewidth=lambda w: None,
                                                    set_edgecolor=lambda c: None)}
        self.boundary = None
        self.texts = []

    def __getattr__(self, name):
        return getattr(self.real, name)

    def set_extent(self, box, crs=None):
        self.real.set_xlim(box[0], box[1])
        self.real.set_ylim(box[2], box[3])

    def set_boundary(self, path, transform=None):
        self.boundary = path

    def text(self, x, y, words, **kw):
        assert kw.get("clip_on") is False      # (never cut by the frame or the edge)
        self.texts.append((x, y, words))


def _run(lines, ax, gl=None):
    saved = {k: sys.modules.get(k) for k in _fakes()}
    sys.modules.update(_fakes())
    try:
        ns = {"ax": ax, "ccrs": types.SimpleNamespace(PlateCarree=_PC), "np": np,
              "gl": gl or types.SimpleNamespace(xlocator=None, ylocator=None, xlabel_style={})}
        exec("\n".join(lines), ns)
        return ns
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def _state(**edge):
    return cg.normalize({"projection": "PlateCarree", "content": {"edge": edge}})


def test_edge_spec_checked():
    e = cg.edge_spec({"edge": {"shape": "wedge", "lon0": 170, "lon1": -150, "lat0": 80,
                               "lat1": 20, "colors": ["#ff0000", "red"], "width": 99}})
    assert (e["lon0"], e["lon1"], e["lat0"], e["lat1"]) == (170.0, 210.0, 20.0, 80.0)
    assert e["colors"] == ["#FF0000", "#FFFFFF"] and e["width"] == cg.EDGE_WIDTH_MAX
    assert cg.edge_spec({})["shape"] == "view", "the view by default"
    assert not cg.is_wedge(_state()) and cg.is_wedge(_state(shape="wedge"))


def test_wedge_sets_the_box_as_the_edge():
    st = _state(shape="wedge", lon0=-20, lon1=40, lat0=30, lat1=70)
    ax = _Ax((-180, 180), (-90, 90))
    ns = _run(cg.wedge_lines(st), ax)
    assert ax.get_xlim() == (-20, 40) and ax.get_ylim() == (30, 70)
    verts = ax.boundary.vertices
    assert verts[:, 0].min() == -20 and verts[:, 1].max() == 70
    assert "w_edge" in ns
    assert cg.lonlat_box(st, None) == (-20.0, 40.0, 30.0, 70.0)


def test_wedge_partly_off_the_map_never_stops_the_drawing():
    """A box reaching where the projection has no points (here: past 60°S,
    as a stand-in for past a pole or behind the globe): that part left out,
    the view round the rest; none of it: the view as it was."""
    st = _state(shape="wedge", lon0=0, lon1=60, lat0=-90, lat1=30)
    ax = _Ax((-180, 180), (-90, 90))

    def holes(src, x, y):
        y = np.asarray(y, float)
        return np.column_stack([x, np.where(y < -60, np.nan, y), np.zeros_like(y)])
    ax.projection.transform_points = holes
    ns = _run(cg.wedge_lines(st), ax)
    assert np.isfinite(ax.get_ylim()).all() and ax.get_ylim()[0] >= -60
    st = _state(shape="wedge", lon0=0, lon1=60, lat0=-89, lat1=-70)
    ax = _Ax((-180, 180), (-90, 90))
    ax.projection.transform_points = holes
    ns = _run(cg.wedge_lines(st), ax)
    assert ns["w_xy"] is None and ax.get_xlim() == (-180, 180) and ax.boundary is None


def test_alternating_frame_every_step():
    st = _state(frame="alternating", step=30, colors=["#000000", "#FFFFFF"])
    ax = _Ax((-180, 180), (-90, 90))
    ns = _run(cg.frame_lines(st), ax)
    segs, cols = ns["f_segs"], ns["f_cols"]
    # Round the whole map: 12 along each of top and bottom, 6 up each side
    # (a corner joins two pieces of the same color into one).
    assert 30 <= len(segs) <= 36, len(segs)
    assert set(cols) == {"#000000", "#FFFFFF"}
    assert all(a != b for a, b in zip(cols[:5], cols[1:6], strict=True)), "colors alternate"
    # The wedge's frame follows the wedge.
    st = _state(shape="wedge", frame="alternating", lon0=0, lon1=60, lat0=20, lat1=50, step=10)
    ax = _Ax((-180, 180), (-90, 90))
    ns = _run(cg.wedge_lines(st) + cg.frame_lines(st), ax)
    pts = np.concatenate(ns["f_segs"])
    assert pts[:, 0].min() >= -1e-6 and pts[:, 0].max() <= 60 + 1e-6
    assert 15 <= len(ns["f_segs"]) <= 21


def test_labels_along_lines():
    st = cg.normalize({"projection": "PlateCarree",
                       "content": {"label_style": {"place": "along", "along_lon": 30,
                                                   "along_lat": -10}}})
    ax = _Ax((-180, 180), (-90, 90))
    _run(cg.label_look_lines(st, True) + cg.along_label_lines(st), ax)
    lats = [y for x, y, _w in ax.texts if x == 30]
    lons = [x for x, y, _w in ax.texts if y == -10]
    assert len(lats) >= 3 and len(lons) >= 3
    assert all(-180 <= x <= 180 for x, _y, _w in ax.texts)


def test_body_lines_compile_with_every_option():
    for edge in ({"shape": "wedge", "frame": "alternating"}, {"frame": "alternating"},
                 {"shape": "wedge"}):
        for place in ("edges", "inside", "along", "hand"):
            st = cg.normalize({"projection": "PlateCarree",
                               "content": {"edge": edge, "label_style": {"place": place}}})
            compile("\n".join(cg.body_lines(st, _PC(), "ax")), "map", "exec")


def test_labels_inside_where_gridlines_meet_the_edge():
    st = cg.normalize({"projection": "PlateCarree",
                       "content": {"label_style": {"place": "inside"}}})
    ax = _Ax((-60, 60), (-30, 30))
    ns = _run(cg.label_look_lines(st, True) + cg.inside_label_lines(st), ax)
    assert "part_error" not in ns, "drawn without a problem"
    xs = [x for x, _y, w in ax.texts if w[-1] in "°EW" and abs(_y + 30) < 6]
    ys = [y for x, y, w in ax.texts if abs(x + 60) < 10]
    assert len(xs) >= 3, ax.texts               # longitudes along the bottom, inside
    assert len(ys) >= 2, ax.texts               # latitudes along the left, inside
    assert all(-60 < x < 60 and -30 < y < 30 for x, y, _w in ax.texts)


def test_labels_along_several_lines():
    st = cg.normalize({"projection": "PlateCarree",
                       "content": {"label_style": {"place": "along",
                                                   "along_lons": [-90, 90],
                                                   "along_lats": [0, 45]}}})
    assert cg.label_spec(st["content"])["along_lons"] == [-90.0, 90.0]
    ax = _Ax((-180, 180), (-90, 90))
    _run(cg.label_look_lines(st, True) + cg.along_label_lines(st), ax)
    assert {x for x, _y, _w in ax.texts if x in (-90, 90)} == {-90, 90}
    assert {y for _x, y, _w in ax.texts if y in (0, 45)} == {0, 45}


def test_frame_lines_carry_their_gid():
    st = _state(frame="alternating")
    assert any(cg.FRAME_GID in ln for ln in cg.frame_lines(st))


def test_label_numbers_and_look():
    st = cg.normalize({"projection": "PlateCarree",
                       "content": {"label_style": {"lon_format": "360", "lat_format": "signed",
                                                   "box": "halo", "zorder": 3}}})
    ns = _run(cg.label_look_lines(st, False), _Ax((-180, 180), (-90, 90)))
    assert ns["lbl_lon"](-120) == "240°" and ns["lbl_lat"](-30) == "-30°"
    assert ns["lbl_kw"]["zorder"] == 3 and "path_effects" in ns["lbl_kw"]
    st = _state()
    ns = _run(cg.label_look_lines(st, True), _Ax((-180, 180), (-90, 90)))
    assert ns["lbl_lon"](-120) == "120°W" and ns["lbl_lon"](180) == "180°"
    assert ns["lbl_lat"](0) == "0°" and ns["lbl_lat"](45) == "45°N"
    assert "bbox" in ns["lbl_kw"], "on the map: a box by default"
    ns = _run(cg.label_look_lines(st, False), _Ax((-180, 180), (-90, 90)))
    assert set(ns["lbl_kw"]) == {"zorder"}, "round the edge: nothing behind by default"


def test_cut_to_the_data():
    """View › Shape › As the data: the outer edge of the data's grid (its
    cells' outer corners, render/outline.data_ring) as the map's edge, the
    view round it; a global grid or a mesh gives none (the map as the view)."""
    from esdtools.render.outline import data_ring
    lon, lat = np.meshgrid(np.linspace(-60, 20, 30), np.linspace(50, 85, 20))
    ring = data_ring(lon + 0.2 * (lat - 50), lat)          # (a sheared, curvilinear grid)
    assert len(ring) == 2 * (31 + 21) - 4, len(ring)
    st = _state(shape="data", ring=ring)
    assert cg.is_data_shaped(st) and cg.is_cut(st) and not cg.is_wedge(st)
    ax = _Ax((-180, 180), (-90, 90))
    _run(cg.wedge_lines(st), ax)
    x0, x1 = ax.get_xlim()
    assert x0 < -60 and x1 > 20 and ax.get_ylim()[1] > 85
    assert len(ax.boundary.vertices) == len(ring) + 1
    lon0, lon1, lat0, lat1 = cg.lonlat_box(st, None)
    assert lat0 < 50 and lat1 > 85
    assert data_ring(np.arange(0, 360, 2.5), np.linspace(-89, 89, 72)) == []
    assert data_ring(np.zeros(10), np.zeros(10), "unstructured") == []
    # No outline (no data yet): the map as the view shows it.
    assert not cg.is_data_shaped(_state(shape="data", ring=[]))
