"""Unstructured meshes drawn cell by cell: the cells' corners read from a
grid file or the data's own (SCRIP, ESMF mesh, UGRID, MPAS, CF bounds:
core/grid_file.py), and made into polygons on the map (render/cells.py):
sides along great circles, a cell across the seam cut in two, a cell round
a pole closed over it, cells behind the globe left out."""
import sys
import types

import numpy as np

from esdtools.core import grid_file as GF
from esdtools.render import cells as CE


class _Var:
    def __init__(self, dims, values, **attrs):
        self.values = np.asarray(values)
        self.dims, self.attrs = tuple(dims), attrs
        self.ndim, self.shape = self.values.ndim, self.values.shape


def _ds(**variables):
    return types.SimpleNamespace(variables=variables)


def _quads():
    """Four 10° cells along the Equator, from 0° to 40°E."""
    lon0 = np.arange(0.0, 40.0, 10.0)
    clon = np.stack([lon0, lon0 + 10, lon0 + 10, lon0], 1)
    clat = np.tile([-5.0, -5.0, 5.0, 5.0], (4, 1))
    return lon0 + 5, np.zeros(4), clon, clat


def test_scrip():
    cx, cy, clon, clat = _quads()
    cells = GF.cells_of(_ds(grid_center_lon=_Var(("grid_size",), cx, units="degrees"),
                            grid_center_lat=_Var(("grid_size",), cy, units="degrees"),
                            grid_corner_lon=_Var(("grid_size", "grid_corners"), clon,
                                                 units="degrees"),
                            grid_corner_lat=_Var(("grid_size", "grid_corners"), clat,
                                                 units="degrees")))
    assert cells.form == "SCRIP" and cells.size == 4 and cells.corners == 4
    assert np.allclose(cells.corner_lon, clon)
    rad = GF.cells_of(_ds(grid_corner_lon=_Var(("n", "k"), np.deg2rad(clon), units="radians"),
                          grid_corner_lat=_Var(("n", "k"), np.deg2rad(clat), units="radians")))
    assert np.allclose(rad.corner_lat, clat) and np.allclose(rad.center_lon, cx)


def test_esmf_mesh_ugrid_and_mpas():
    nodes = np.array([[0, -5], [10, -5], [10, 5], [0, 5], [20, -5], [20, 5]], float)
    conn = np.array([[1, 2, 3, 4], [2, 5, 6, 3]])                   # 1-based
    esmf = GF.cells_of(_ds(nodeCoords=_Var(("nodeCount", "coordDim"), nodes, units="degrees"),
                           elementConn=_Var(("elementCount", "maxNodePElement"), conn,
                                            start_index=1)))
    assert esmf.form == "ESMF mesh" and np.allclose(esmf.corner_lon[1], [10, 20, 20, 10])
    tri = np.array([[0, 1, 2, -1], [1, 4, 5, 2]])                   # a triangle, a quad
    ugrid = GF.cells_of(_ds(
        mesh=_Var((), 0, cf_role="mesh_topology", face_node_connectivity="faces",
                  node_coordinates="node_x node_y"),
        faces=_Var(("nFaces", "nMax"), tri, start_index=0, _FillValue=-1),
        node_x=_Var(("nNodes",), nodes[:, 0], units="degrees_east"),
        node_y=_Var(("nNodes",), nodes[:, 1], units="degrees_north")))
    assert ugrid.form == "UGRID"
    assert np.allclose(ugrid.corner_lon[0], [0, 10, 10, 10]), "the gap: its last corner"
    mpas = GF.cells_of(_ds(
        verticesOnCell=_Var(("nCells", "maxEdges"), np.array([[1, 2, 3, 4], [2, 5, 6, 0]])),
        nEdgesOnCell=_Var(("nCells",), np.array([4, 3])),
        lonVertex=_Var(("nVertices",), np.deg2rad(nodes[:, 0])),
        latVertex=_Var(("nVertices",), np.deg2rad(nodes[:, 1]))))
    assert mpas.form == "MPAS" and np.allclose(mpas.corner_lon[1], [10, 20, 20, 20])


def test_exodus():
    lon = np.deg2rad([0.0, 10.0, 10.0, 0.0])
    lat = np.deg2rad([-5.0, -5.0, 5.0, 5.0])
    xyz = np.stack([np.cos(lat) * np.cos(lon), np.cos(lat) * np.sin(lon), np.sin(lat)])
    cells = GF.cells_of(_ds(coord=_Var(("num_dim", "num_nodes"), xyz),
                            connect1=_Var(("num_el_in_blk1", "num_nod_per_el1"),
                                          np.array([[1, 2, 3, 4]]))))
    assert cells.form == "Exodus" and np.allclose(cells.corner_lon[0], [0, 10, 10, 0])
    assert np.isclose(cells.center_lat[0], 0.0, atol=1e-9)


def test_cf_bounds_on_the_datas_own_dimension():
    cx, cy, clon, clat = _quads()
    ds = _ds(lat=_Var(("ncol",), cy, units="degrees_north", bounds="lat_bnds"),
             lon=_Var(("ncol",), cx, units="degrees_east", bounds="lon_bnds"),
             lat_bnds=_Var(("ncol", "nv"), clat), lon_bnds=_Var(("ncol", "nv"), clon))
    cells = GF.cells_of(ds, "ncol")
    assert cells.form == "CF bounds" and np.allclose(cells.corner_lat, clat)
    assert GF.cells_of(ds, "other") is None


class _PC:
    """Plate Carrée, centred on 0°: longitudes wrapped to -180..180."""
    def transform_points(self, src, x, y):
        x = (np.asarray(x, float) + 180.0) % 360.0 - 180.0
        return np.stack([x, np.asarray(y, float), np.zeros_like(x)], -1)


class _Ortho:
    """A globe seen from (0°, 0°): the far side not shown (NaN)."""
    def transform_points(self, src, x, y):
        lo, la = np.deg2rad(np.asarray(x, float)), np.deg2rad(np.asarray(y, float))
        X, Y = np.cos(la) * np.sin(lo), np.sin(la)
        back = np.cos(la) * np.cos(lo) < 0
        X, Y = np.where(back, np.nan, X), np.where(back, np.nan, Y)
        return np.stack([X, Y, np.zeros_like(X)], -1)


def _with_cartopy(fn):
    fake = types.ModuleType("cartopy")
    fake.crs = types.SimpleNamespace(PlateCarree=lambda: None)
    saved = {k: sys.modules.get(k) for k in ("cartopy", "cartopy.crs")}
    sys.modules.update({"cartopy": fake, "cartopy.crs": fake.crs})
    try:
        return fn()
    finally:
        for k, v in saved.items():
            if v is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = v


def test_polygons_on_the_map():
    _cx, _cy, clon, clat = _quads()
    polys, owner = _with_cartopy(lambda: CE.polygons(_PC(), clon, clat, 0.0))
    assert list(owner) == [0, 1, 2, 3] and len(polys) == 4
    assert np.isclose(polys[0][:, 0].min(), 0) and np.isclose(polys[0][:, 0].max(), 10)
    # A cell across the seam (175°E to 185°E): cut there, a piece each side.
    seam_lon = np.array([[175.0, 185.0, 185.0, 175.0]])
    seam_lat = np.array([[-5.0, -5.0, 5.0, 5.0]])
    polys, owner = _with_cartopy(lambda: CE.polygons(_PC(), seam_lon, seam_lat, 0.0))
    assert list(owner) == [0, 0] and len(polys) == 2
    xs = sorted((p[:, 0].min(), p[:, 0].max()) for p in polys)
    assert np.allclose(xs[0], (-180, -175), atol=1e-4) and np.allclose(xs[1], (175, 180),
                                                                          atol=1e-4)
    # Round the North Pole: four corners at 80°N all the way round, closed at 90°.
    pole_lon = np.array([[0.0, 90.0, 180.0, 270.0]])
    pole_lat = np.full((1, 4), 80.0)
    polys, owner = _with_cartopy(lambda: CE.polygons(_PC(), pole_lon, pole_lat, 0.0))
    assert len(polys) == 1 and np.isclose(polys[0][:, 1].max(), 90.0)
    # Big cells: their sides bent along great circles (points added).
    big_lon = np.array([[0.0, 60.0, 60.0, 0.0]])
    big_lat = np.array([[0.0, 0.0, 60.0, 60.0]])
    polys, _o = _with_cartopy(lambda: CE.polygons(_PC(), big_lon, big_lat, 0.0))
    assert len(polys[0]) > 4
    # Behind the globe: left out.
    far = np.array([[170.0, 175.0, 175.0, 170.0], [0.0, 5.0, 5.0, 0.0]])
    flat = np.array([[0.0, 0.0, 5.0, 5.0], [0.0, 0.0, 5.0, 5.0]])
    _p, owner = _with_cartopy(lambda: CE.polygons(_Ortho(), far, flat, 0.0))
    assert list(owner) == [1]


class Orthographic:
    """A globe seen from (65°W, 56°N), named as Cartopy's: a map with no seam."""
    def transform_points(self, src, x, y):
        lo = np.deg2rad(np.asarray(x, float) + 65.0)
        la = np.deg2rad(np.asarray(y, float))
        p0 = np.deg2rad(56.0)
        X = np.cos(la) * np.sin(lo)
        Y = np.cos(p0) * np.sin(la) - np.sin(p0) * np.cos(la) * np.cos(lo)
        back = np.sin(p0) * np.sin(la) + np.cos(p0) * np.cos(la) * np.cos(lo) < 0
        X, Y = np.where(back, np.nan, X), np.where(back, np.nan, Y)
        return np.stack([X, Y, np.zeros_like(X)], -1)


def test_no_cut_on_a_globe():
    """A tilted globe shows the meridian opposite its middle (115°E, over
    the pole): cells there and at the pole aren't cut along it (the line
    that ran from the pole along that meridian)."""
    assert not CE.has_seam(Orthographic()) and CE.has_seam(_PC())
    # Across 115°E near the pole, and one with a corner on the pole.
    lon = np.array([[110.0, 120.0, 120.0, 110.0], [100.0, 130.0, 0.0, 0.0]])
    lat = np.array([[80.0, 80.0, 85.0, 85.0], [87.0, 87.0, 90.0, 90.0]])
    polys, owner = _with_cartopy(lambda: CE.polygons(Orthographic(), lon, lat, -65.0))
    assert sorted(owner) == [0, 1], "one polygon each, not cut in two"
    plain_polys, plain_owner = _with_cartopy(lambda: CE.polygons(_PC(), lon, lat, -65.0))
    assert len(plain_owner) > 2, "(a map with a seam still cuts them there)"


def test_drawn_with_matplotlib():
    from matplotlib.figure import Figure
    _cx, _cy, clon, clat = _quads()
    ax = Figure().add_subplot()
    ax.projection = _PC()
    d = types.SimpleNamespace(lon=np.arange(4.0), z=np.array([1.0, np.nan, 3.0, 4.0]),
                              corners=(clon, clat))
    assert CE.has_corners(d)
    coll = _with_cartopy(lambda: CE.draw(ax, d, "viridis", None, 1.0, 1.0))
    assert len(coll.get_paths()) == 3, "the cell with no value left out"
    edges = _with_cartopy(lambda: CE.draw_edges(ax, d, "#000000", 0.5, 2.0, every=True))
    assert len(edges.get_paths()) == 4


def test_one_array_and_tiny_cells_drawn_plain():
    """A large mesh: the polygons are one array (the shorter ones padded with
    their last point, the same shape), matplotlib's quick way; cells smaller
    than a few pixels in view are drawn without edges or smoothing, and as
    made again when zoomed in."""
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    seam_lon = np.array([[0.0, 10.0, 10.0, 0.0], [175.0, 185.0, 185.0, 175.0]])
    seam_lat = np.array([[-5.0, -5.0, 5.0, 5.0], [-5.0, -5.0, 5.0, 5.0]])
    polys, owner = _with_cartopy(lambda: CE.polygons(_PC(), seam_lon, seam_lat, 0.0))
    assert isinstance(polys, np.ndarray) and polys.ndim == 3 and len(polys) == 3
    assert list(owner) == [0, 1, 1]
    piece = polys[1]
    assert np.allclose(piece[-1], piece[len(np.unique(piece, axis=0)) - 1]), "padded"
    # 200 x 200 cells, 2 by 1 degree, on a 300 x 150 pixel map: tiny.
    lon0, lat0 = np.meshgrid(np.arange(-200.0, 200.0, 2.0) / 1.12, np.arange(-100.0, 100.0))
    lon0, lat0 = lon0.ravel(), lat0.ravel() * 0.85
    clon = np.stack([lon0, lon0 + 1.7, lon0 + 1.7, lon0], 1)
    clat = np.stack([lat0, lat0, lat0 + 0.85, lat0 + 0.85], 1)
    fig = Figure(figsize=(3, 1.5), dpi=100)
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    ax.projection = _PC()
    d = types.SimpleNamespace(lon=lon0, z=np.random.default_rng(1).random(lon0.size),
                              corners=(clon, clat))
    coll = _with_cartopy(lambda: CE.draw(ax, d, "viridis", None, 1.0, 1.0))
    fig.canvas.draw()
    assert coll._plain and not coll.get_antialiased().any() and coll.get_linewidth()[0] == 0
    lo, hi = ax.dataLim.min, ax.dataLim.max
    assert lo[0] < -170 and hi[0] > 170, "the map's extent from the cells' box"
    ax.set_xlim(0, 10)
    ax.set_ylim(0, 5)
    fig.canvas.draw()
    assert coll._plain is False and coll.get_antialiased().all(), "zoomed in: as made"
    assert np.isclose(coll.get_linewidth()[0], 0.15)


def test_a_grid_file_with_the_data(tmp_path=None):
    """(With xarray.) A SCRIP file beside data on ncol without latitudes and
    longitudes: its centres become theirs, its corners the cells'."""
    import pytest
    xr = pytest.importorskip("xarray")
    import os
    import tempfile
    from esdtools.core import data_model as dm
    folder = tempfile.mkdtemp()
    cx, cy, clon, clat = _quads()
    grid = xr.Dataset({"grid_center_lon": ("grid_size", cx), "grid_center_lat": ("grid_size", cy),
                       "grid_corner_lon": (("grid_size", "grid_corners"), clon),
                       "grid_corner_lat": (("grid_size", "grid_corners"), clat)})
    for v in grid.data_vars:
        grid[v].attrs["units"] = "degrees"
    gpath = os.path.join(folder, "grid.nc")
    grid.to_netcdf(gpath)
    data = xr.Dataset({"PHIS": ("ncol", np.arange(4.0))})
    dpath = os.path.join(folder, "data.nc")
    data.to_netcdf(dpath)
    store = dm.DatasetStore()
    info = store.open(dpath)
    assert not info.variables["PHIS"].plottable
    words = GF.attach(info, gpath)
    assert "SCRIP" in words and info.variables["PHIS"].plottable
    lon_c, lat_c = GF.corners_for(info, info.variables["PHIS"])
    assert np.allclose(lon_c, clon)
    GF.detach(info)
    assert not info.variables["PHIS"].plottable and info.grid_file == ""
