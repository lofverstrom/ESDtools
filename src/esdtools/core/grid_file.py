"""
grid_file.py

The cells of an unstructured mesh as they really are: each cell's corners
(a quadrilateral of a cubed sphere, a hexagon of MPAS, a triangle of ICON),
so a gridded layer is drawn cell by cell (render/cells.py) instead of as
triangles between the cells' centres.

The corners come from the data file itself, or from a grid file opened
beside it (Load Data › Grid file), in any of these forms:

    SCRIP          grid_center_lat/lon (n), grid_corner_lat/lon (n, k)
    ESMF mesh      nodeCoords (nodes, 2), elementConn (n, k) (1-based, -1 fill),
                   centerCoords (n, 2)
    UGRID          the mesh_topology variable's face_node_connectivity and
                   node_coordinates (face_coordinates for the centres)
    MPAS           latCell/lonCell, verticesOnCell (1-based), latVertex/lonVertex
    ISSM           elements (triangles, 1-based) over the vertices' lat and long
                   (its model files' "mesh" group: core/groups.py)
    Exodus         HOMME's meshes (.g): coord (3, nodes) on the sphere, connect1 (1-based)
    CF bounds      a latitude's and longitude's "bounds" (n, nv): lat_bnds,
                   ICON's clat_bnds/clon_bnds

in degrees or radians (as their units say). A cell with fewer corners than
the most any has repeats its last one. A grid file goes with the data's
dimension of as many cells (ncol 48600 and grid_size 48600); data without
latitudes and longitudes of its own takes the grid's centres as theirs.

    from esdtools.core import grid_file as GF
    cells = GF.read_grid("ne30pg3_scrip.nc")
    note = GF.attach(info, "ne30pg3_scrip.nc")       # info: a DatasetInfo
    corners = GF.corners_for(info, var)              # (lon (n, k), lat (n, k)) or None

Borrowed: the SCRIP grid format (Jones 1998, SCRIP user guide, Los Alamos);
ESMF's unstructured mesh file format (ESMF reference manual, "ESMFMESH");
the UGRID conventions (https://ugrid-conventions.github.io/ugrid-conventions/);
MPAS mesh specification (https://mpas-dev.github.io/files/documents/MPAS-MeshSpec.pdf);
CF cell boundaries (CF conventions 1.11, section 7.1).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

import numpy as np

from esdtools.core.geo import EARTH_KM, xyz as unit_xyz


class GridError(ValueError):
    """A grid file that couldn't be read (the message says why)."""


@dataclass
class Cells:
    """A mesh's cells: centres (n,) and corners (n, k), degrees."""
    center_lon: np.ndarray
    center_lat: np.ndarray
    corner_lon: np.ndarray
    corner_lat: np.ndarray
    #: What it is ("SCRIP", "ESMF mesh", "UGRID", "MPAS", "CF bounds").
    form: str = ""
    path: str = ""
    extra: Dict[str, Any] = field(default_factory=dict)

    @property
    def size(self) -> int:
        return int(self.corner_lon.shape[0])

    @property
    def corners(self) -> int:
        return int(self.corner_lon.shape[1])


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------
def _attr(var, key: str) -> str:
    try:
        return str(var.attrs.get(key, "")).strip()
    except AttributeError:
        return ""


def _deg(values, var=None, radians: Optional[bool] = None) -> np.ndarray:
    """Degrees, from radians when the units (or `radians`) say so."""
    out = np.asarray(values, dtype=float)
    if radians is None:
        radians = _attr(var, "units").lower().startswith("rad") if var is not None else False
    return np.rad2deg(out) if radians else out


def _filled(lon: np.ndarray, lat: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Corners with gaps (NaN: a cell with fewer than the most) filled with
    each cell's last real corner, so every cell has k of them."""
    lon, lat = np.array(lon, float), np.array(lat, float)
    bad = ~(np.isfinite(lon) & np.isfinite(lat))
    if bad.any():
        k = lon.shape[1]
        for j in range(1, k):
            fix = bad[:, j]
            lon[fix, j], lat[fix, j] = lon[fix, j - 1], lat[fix, j - 1]
            bad[fix, j] = bad[fix, j - 1]
    return lon, lat


def _from_nodes(node_lon, node_lat, conn, start: int = 0, fill=None):
    """Corners from a connectivity table (n, k) of node numbers (from
    `start`; `fill` or negative: none)."""
    conn = np.asarray(conn)
    if np.ma.isMaskedArray(conn):
        conn = conn.filled(-1)
    conn = np.asarray(conn, dtype=float)
    bad = ~np.isfinite(conn)
    if fill is not None:
        bad |= conn == float(fill)
    idx = np.where(bad, 0, conn).astype(np.int64) - int(start)
    bad |= (idx < 0) | (idx >= len(node_lon))
    idx = np.clip(idx, 0, len(node_lon) - 1)
    lon = np.where(bad, np.nan, np.asarray(node_lon, float)[idx])
    lat = np.where(bad, np.nan, np.asarray(node_lat, float)[idx])
    return _filled(lon, lat)


def _centres(lon_c: np.ndarray, lat_c: np.ndarray) -> Tuple[np.ndarray, np.ndarray]:
    """Each cell's middle: the mean of its corners as points on the sphere."""
    lo, la = np.deg2rad(lon_c), np.deg2rad(lat_c)
    x = np.nanmean(np.cos(la) * np.cos(lo), axis=1)
    y = np.nanmean(np.cos(la) * np.sin(lo), axis=1)
    z = np.nanmean(np.sin(la), axis=1)
    return np.rad2deg(np.arctan2(y, x)), np.rad2deg(np.arctan2(z, np.hypot(x, y)))


# ---------------------------------------------------------------------------
# Reading the cells of a dataset (a grid file, or the data file itself)
# ---------------------------------------------------------------------------
def cells_of(ds, dim: Optional[str] = None) -> Optional[Cells]:
    """The cells a dataset describes (see the module), or None. `dim`: only
    cells along that dimension (the data's)."""
    v = ds.variables

    def on(name, first=None):
        return name in v and (first is None or str(v[name].dims[0]) == first)

    # SCRIP
    if on("grid_corner_lat", dim) and on("grid_corner_lon", dim):
        lon_c = _deg(v["grid_corner_lon"].values, v["grid_corner_lon"])
        lat_c = _deg(v["grid_corner_lat"].values, v["grid_corner_lat"])
        lon_c, lat_c = _filled(lon_c, lat_c)
        if on("grid_center_lat") and on("grid_center_lon"):
            clon = _deg(v["grid_center_lon"].values, v["grid_center_lon"])
            clat = _deg(v["grid_center_lat"].values, v["grid_center_lat"])
        else:
            clon, clat = _centres(lon_c, lat_c)
        extra = {}
        if "grid_imask" in v:
            extra["mask"] = np.asarray(v["grid_imask"].values) != 0
        return Cells(clon, clat, lon_c, lat_c, "SCRIP", extra=extra)
    # ESMF mesh
    if "nodeCoords" in v and "elementConn" in v and on("elementConn", dim):
        nodes = v["nodeCoords"]
        rad = _attr(nodes, "units").lower().startswith("rad")
        nlon, nlat = _deg(nodes.values[:, 0], radians=rad), _deg(nodes.values[:, 1], radians=rad)
        conn = v["elementConn"]
        start = int(float(_attr(conn, "start_index") or 1))
        lon_c, lat_c = _from_nodes(nlon, nlat, conn.values, start, -1)
        if "centerCoords" in v:
            cc = v["centerCoords"]
            crad = _attr(cc, "units").lower().startswith("rad") if _attr(cc, "units") else rad
            clon, clat = _deg(cc.values[:, 0], radians=crad), _deg(cc.values[:, 1], radians=crad)
        else:
            clon, clat = _centres(lon_c, lat_c)
        return Cells(clon, clat, lon_c, lat_c, "ESMF mesh")
    # UGRID
    for name in v:
        topo = v[name]
        if _attr(topo, "cf_role") != "mesh_topology":
            continue
        faces = _attr(topo, "face_node_connectivity")
        nodes = _attr(topo, "node_coordinates").split()
        if not faces or faces not in v or len(nodes) != 2 or not on(faces, dim):
            continue
        xs = [n for n in nodes if n in v]
        if len(xs) != 2:
            continue
        nx, ny = (v[n] for n in xs)
        if "lat" in _attr(nx, "standard_name") or "lat" in xs[0].lower()[-4:]:
            nx, ny = ny, nx
        conn = v[faces]
        fill = conn.attrs.get("_FillValue", conn.encoding.get("_FillValue")
                              if hasattr(conn, "encoding") else None)
        lon_c, lat_c = _from_nodes(_deg(nx.values, nx), _deg(ny.values, ny), conn.values,
                                   int(float(_attr(conn, "start_index") or 0)), fill)
        centre = _attr(topo, "face_coordinates").split()
        if len(centre) == 2 and all(c in v for c in centre):
            cx, cy = (v[c] for c in centre)
            if "lat" in _attr(cx, "standard_name") or centre[0].lower().endswith("lat"):
                cx, cy = cy, cx
            clon, clat = _deg(cx.values, cx), _deg(cy.values, cy)
        else:
            clon, clat = _centres(lon_c, lat_c)
        return Cells(clon, clat, lon_c, lat_c, "UGRID")
    # MPAS
    if all(n in v for n in ("verticesOnCell", "latVertex", "lonVertex")) \
            and on("verticesOnCell", dim):
        lon_c, lat_c = _from_nodes(_deg(v["lonVertex"].values, radians=True),
                                   _deg(v["latVertex"].values, radians=True),
                                   v["verticesOnCell"].values, 1, 0)
        if "nEdgesOnCell" in v:
            n_edges = np.asarray(v["nEdgesOnCell"].values, int)
            k = lon_c.shape[1]
            for j in range(1, k):
                fix = n_edges <= j
                lon_c[fix, j], lat_c[fix, j] = lon_c[fix, j - 1], lat_c[fix, j - 1]
        if "latCell" in v and "lonCell" in v:
            clon = _deg(v["lonCell"].values, radians=True)
            clat = _deg(v["latCell"].values, radians=True)
        else:
            clon, clat = _centres(lon_c, lat_c)
        return Cells(clon, clat, lon_c, lat_c, "MPAS")
    # Exodus (HOMME's .g meshes): nodes in x, y, z on the sphere, cells in
    # connect1 (1-based)
    if "connect1" in v and on("connect1", dim) and ("coord" in v or "coordx" in v):
        if "coord" in v:
            xyz = np.asarray(v["coord"].values, float)
        else:
            xyz = np.stack([np.asarray(v[n].values, float) for n in ("coordx", "coordy", "coordz")
                            if n in v])
        if xyz.shape[0] == 3:
            r = np.linalg.norm(xyz, axis=0)
            r[r == 0] = 1.0
            nlon = np.rad2deg(np.arctan2(xyz[1], xyz[0]))
            nlat = np.rad2deg(np.arcsin(np.clip(xyz[2] / r, -1.0, 1.0)))
            lon_c, lat_c = _from_nodes(nlon, nlat, v["connect1"].values, 1, 0)
            clon, clat = _centres(lon_c, lat_c)
            return Cells(clon, clat, lon_c, lat_c, "Exodus")
    # ISSM (a node table): the triangles' vertex numbers in elements (n, 3),
    # from 1, the vertices' lat and long (core/groups.issm_mesh)
    if "elements" in v and on("elements", dim) and v["elements"].ndim == 2 \
            and "lat" in v and "long" in v and v["lat"].ndim == 1 \
            and v["lat"].dims == v["long"].dims:
        conn = np.asarray(v["elements"].values)
        if conn.size and conn.shape[1] >= 3:
            start = 1 if np.nanmin(conn) >= 1 else 0
            lon_c, lat_c = _from_nodes(_deg(v["long"].values, v["long"]),
                                       _deg(v["lat"].values, v["lat"]), conn, start)
            clon, clat = _centres(lon_c, lat_c)
            return Cells(clon, clat, lon_c, lat_c, "ISSM")
    # CF bounds (and ICON's): a latitude's and a longitude's on one dimension
    lat_b = lon_b = None
    for name in v:
        var = v[name]
        bnds = _attr(var, "bounds")
        if var.ndim != 1 or not bnds or bnds not in v or v[bnds].ndim != 2:
            continue
        if dim is not None and str(var.dims[0]) != dim:
            continue
        units = _attr(var, "units").lower()
        std = _attr(var, "standard_name").lower()
        low = str(name).lower()
        is_lat = std == "latitude" or "north" in units or low.endswith("lat")
        is_lon = std == "longitude" or "east" in units or low.endswith(("lon", "long"))
        if is_lat and lat_b is None:
            lat_b = (name, bnds)
        elif is_lon and lon_b is None:
            lon_b = (name, bnds)
    if lat_b and lon_b and v[lat_b[0]].dims == v[lon_b[0]].dims and \
            v[lat_b[1]].shape[1] >= 3:
        clat = _deg(v[lat_b[0]].values, v[lat_b[0]])
        clon = _deg(v[lon_b[0]].values, v[lon_b[0]])
        rad = _attr(v[lat_b[0]], "units").lower().startswith("rad")
        lat_c = _deg(v[lat_b[1]].values, v[lat_b[1]], radians=rad or None)
        lon_c = _deg(v[lon_b[1]].values, v[lon_b[1]], radians=rad or None)
        lon_c, lat_c = _filled(lon_c, lat_c)
        return Cells(clon, clat, lon_c, lat_c, "CF bounds",
                     extra={"lat": lat_b[0], "lon": lon_b[0]})
    return None


def read_grid(path: str) -> Cells:
    """The cells in a grid file (see the module)."""
    if not path or not os.path.exists(path):
        raise GridError("The grid file isn't there")
    import xarray as xr
    ds, first = None, None
    # (Any netCDF reader: a .g or .grid isn't known by its name.)
    for engine in (None, "netcdf4", "h5netcdf", "scipy"):
        try:
            ds = xr.open_dataset(path, engine=engine, decode_times=False,
                                 mask_and_scale=True)
            break
        except Exception as exc:               # noqa: BLE001 - the next reader
            first = first or exc
    if ds is None:
        raise GridError(f"The grid file couldn't be opened ({first})")
    try:
        cells = cells_of(ds)
    finally:
        try:
            ds.close()
        except Exception:                      # noqa: BLE001
            pass
    if cells is None:
        raise GridError("No cell corners found in the grid file: it isn't SCRIP "
                        "(grid_corner_lat/lon), an ESMF mesh, UGRID, MPAS, Exodus (.g), or a "
                        "file with latitude and longitude bounds")
    cells.path = path
    return cells


# ---------------------------------------------------------------------------
# A grid file with a data file (Load Data › Grid file)
# ---------------------------------------------------------------------------
_KEPT = "_grid_kept"                           # what the file was before it


def cell_dims(ds, n: int):
    """The data's dimensions of `n` cells."""
    return [str(d) for d, size in ds.sizes.items() if int(size) == int(n)]


def attach(info, grid_path: str) -> str:
    """Read `grid_path` and put it with the data file `info` (a DatasetInfo):
    its corners for the variables on a dimension of as many cells, and its
    centres as their latitude and longitude where they have none. Returns
    what was done, in words. Raises GridError."""
    from esdtools.core import data_model as dm
    cells = read_grid(grid_path)
    ds = info.dataset
    dims = cell_dims(ds, cells.size)
    if not dims:
        sizes = ", ".join(f"{d} {n}" for d, n in ds.sizes.items())
        raise GridError(f"The grid has {cells.size} cells, but no dimension of the data "
                        f"has as many ({sizes})")
    detach(info)
    setattr(info, _KEPT, (info.dataset, getattr(info, "raw_dataset", None),
                          dict(info.variables)))
    added = []

    def with_centres(d):
        if d is None:
            return d
        for dim in dims:
            has = [n for n in d.variables if d.variables[n].dims == (dim,)
                   and dm._coord_role(d, str(n)) in ("lat", "lon")]
            roles = {dm._coord_role(d, str(n)) for n in has}
            if {"lat", "lon"} <= roles:
                continue
            lat = "lat" if "lat" not in d.variables else f"{dim}_lat"
            lon = "lon" if "lon" not in d.variables else f"{dim}_lon"
            d = d.assign_coords({
                lat: (dim, np.asarray(cells.center_lat, float),
                      {"units": "degrees_north", "long_name": "latitude (grid file)"}),
                lon: (dim, np.asarray(cells.center_lon, float),
                      {"units": "degrees_east", "long_name": "longitude (grid file)"})})
            if (lat, dim) not in added:
                added.append((lat, dim))
        return d

    info.dataset = with_centres(info.dataset)
    if getattr(info, "raw_dataset", None) is not None:
        info.raw_dataset = with_centres(info.raw_dataset)
    for name in list(info.variables):
        try:
            info.variables[name] = dm.describe_variable(info.dataset, name)
        except Exception:                      # noqa: BLE001 - as it was
            pass
    info.grid_file = grid_path
    info.grid_cells = {d: cells for d in dims}
    _forget(info)
    words = f"{os.path.basename(grid_path)}: {cells.form}, {cells.size} cells of up to " \
            f"{cells.corners} corners, on {', '.join(dims)}"
    if added:
        words += " (its centres used as the data's latitude and longitude)"
    return words


def detach(info) -> None:
    """The data file as it was, without its grid file."""
    kept = getattr(info, _KEPT, None)
    if kept is not None:
        info.dataset, raw, variables = kept
        if raw is not None:
            info.raw_dataset = raw
        info.variables.clear()
        info.variables.update(variables)
        setattr(info, _KEPT, None)
    info.grid_file = ""
    info.grid_cells = {}
    _forget(info)


def _forget(info) -> None:
    info.__dict__.pop("_own_cells", None)
    try:
        from esdtools.core import lru
        lru.forget_path(getattr(info, "path", ""))
    except Exception:                          # noqa: BLE001
        pass


def corners_for(info, var) -> Optional[Tuple[np.ndarray, np.ndarray]]:
    """(lon (n, k), lat (n, k)) of the cells of `var` (an unstructured
    variable), from its grid file or its own file, or None."""
    if var is None or getattr(var, "grid", "") != "unstructured" or not var.x_dim:
        return None
    dim = var.x_dim
    cells = (getattr(info, "grid_cells", None) or {}).get(dim)
    if cells is None:
        own = info.__dict__.setdefault("_own_cells", {})
        if dim not in own:
            try:
                own[dim] = cells_of(info.dataset, dim)
            except Exception:                  # noqa: BLE001 - none then
                own[dim] = None
        cells = own[dim]
    if cells is None or cells.size != var.size_of(dim):
        return None
    return cells.corner_lon, cells.corner_lat


def node_triangles(info, var) -> Optional[np.ndarray]:
    """The triangles (n, 3), vertex numbers from 0, of a mesh whose fields are
    on its vertices (ISSM: elements, from 1, over the dimension of lat and
    long), for `var` on those vertices; None otherwise."""
    if var is None or getattr(var, "grid", "") != "unstructured" or not var.x_dim:
        return None
    ds = info.dataset
    v = ds.variables
    if "elements" not in v or "lat" not in v or v["lat"].ndim != 1 \
            or str(v["lat"].dims[0]) != var.x_dim:
        return None
    own = info.__dict__.setdefault("_node_tris", {})
    if var.x_dim not in own:
        try:
            conn = np.asarray(v["elements"].values)
            tris = None
            if conn.ndim == 2 and conn.shape[1] == 3 and conn.size:
                start = 1 if np.nanmin(conn) >= 1 else 0
                tris = conn.astype(np.int64) - start
                n = int(v["lat"].shape[0])
                tris = tris[((tris >= 0) & (tris < n)).all(axis=1)]
            own[var.x_dim] = tris if tris is not None and len(tris) else None
        except Exception:                      # noqa: BLE001 - Delaunay then
            own[var.x_dim] = None
    return own[var.x_dim]


#: Each mesh form's connectivity (or corners): its first dimension is the cells'.
_CELL_VARS = ("connect1", "elementConn", "grid_corner_lat", "verticesOnCell", "elements")
EARTH_RADIUS_KM = EARTH_KM


def cell_areas(cells: Cells) -> np.ndarray:
    """Each cell's area (km²) on the sphere: its polygon cut into triangles
    from its first corner, each triangle's spherical excess.

    Borrowed: the triangle's solid angle, tan(E/2) = |a·(b×c)| /
    (1 + a·b + b·c + c·a) (Van Oosterom & Strackee 1983, IEEE Trans.
    Biomed. Eng. 30, 125-126)."""
    xyz = unit_xyz(cells.corner_lon, cells.corner_lat)
    a = xyz[:, 0]
    total = np.zeros(xyz.shape[0])
    for j in range(1, xyz.shape[1] - 1):
        b, c = xyz[:, j], xyz[:, j + 1]
        num = np.abs(np.einsum("ij,ij->i", a, np.cross(b, c)))
        den = 1.0 + np.einsum("ij,ij->i", a, b) + np.einsum("ij,ij->i", b, c) \
            + np.einsum("ij,ij->i", c, a)
        total += 2.0 * np.arctan2(num, den)
    return np.nan_to_num(total) * EARTH_RADIUS_KM ** 2


def mesh_variables(ds):
    """A mesh file with nothing of its own to draw (an Exodus .g of
    TempestRemap or HOMME, a SCRIP or ESMF grid): its cells' centres as the
    latitude and longitude of their dimension, and their area as a variable
    (cell_area, km²), so the mesh itself can be drawn (Grid cells: Outlines
    only shows the cells). Returns (dataset, words) or (None, "")."""
    cells = cells_of(ds)
    if cells is None:
        return None, ""
    dims = cell_dims(ds, cells.size)
    if not dims:
        return None, ""
    v = ds.variables
    first = [str(v[n].dims[0]) for n in _CELL_VARS if n in v and v[n].dims]
    dim = next((d for d in first if d in dims), dims[0])
    if cells_of(ds, dim) is None:              # (its corners along that dimension)
        return None, ""
    coords = {}
    # The cells' centres as their dimension's latitude and longitude: "lat"
    # and "lon", or (those taken: ISSM's lat is its vertices') lat_<dim>.
    if not any(str(n) in v and v[str(n)].dims == (dim,) and str(n).lower() in (
            "lat", "lon", f"lat_{dim}".lower()) for n in list(v)):
        free = "lat" not in v and "lon" not in v
        la, lo = ("lat", "lon") if free else (f"lat_{dim}", f"lon_{dim}")
        coords = {la: (dim, np.asarray(cells.center_lat, float),
                       {"units": "degrees_north", "standard_name": "latitude",
                        "long_name": "latitude (cell centre)"}),
                  lo: (dim, np.asarray(cells.center_lon, float),
                       {"units": "degrees_east", "standard_name": "longitude",
                        "long_name": "longitude (cell centre)"})}
    out = ds.assign_coords(coords) if coords else ds
    out = out.assign(cell_area=(dim, cell_areas(cells),
                                {"units": "km2", "long_name": "Cell area",
                                 "description": "The mesh's cells, each one's area"}))
    # cell_area first: the variable Load Data offers first.
    out = out[["cell_area"] + [str(n) for n in out.data_vars if str(n) != "cell_area"]]
    words = (f"{cells.form} mesh, {cells.size} cells of up to {cells.corners} corners: "
             "cell_area draws it (Grid cells: Outlines only shows the cells alone)")
    return out, words


def describe(info) -> str:
    """Where the cells come from, in words, for Load Data."""
    gf = getattr(info, "grid_file", "")
    if gf:
        cells = next(iter((getattr(info, "grid_cells", None) or {}).values()), None)
        if cells is not None:
            return (f"Cells from {os.path.basename(gf)} ({cells.form}, {cells.size} cells)")
        return f"Cells from {os.path.basename(gf)}"
    return ""
