"""A netCDF-4 file of groups (ISSM's model files) read as one dataset
(core/groups.py): the groups' variables with dimensions side by side, names
kept unless two groups share one; ISSM's mesh: lat and long its vertices'
places, its triangles (elements, from 1) the cells (grid_file "ISSM") and
the triangles fields on the vertices are drawn on (grid_file.node_triangles)."""
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

xr = pytest.importorskip("xarray")
if not hasattr(xr, "merge") or not hasattr(xr, "__version__"):
    pytest.skip("needs xarray itself (not the tests' stand-in)", allow_module_level=True)

from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import grid_file as GF  # noqa: E402
from esdtools.core import groups as GR  # noqa: E402


def _issm():
    lat1, lon1 = np.linspace(60, 80, 6), np.linspace(-60, -20, 8)
    LO, LA = np.meshgrid(lon1, lat1)
    ny, nx = LA.shape
    tris = []
    for j in range(ny - 1):
        for i in range(nx - 1):
            a = j * nx + i
            tris += [[a, a + 1, a + nx], [a + 1, a + nx + 1, a + nx]]
    el = np.array(tris, dtype="int64") + 1
    return {
        "/mesh": xr.Dataset({"x": ("VertNum", LO.ravel() * 1e4),
                             "lat": ("VertNum", LA.ravel()), "long": ("VertNum", LO.ravel()),
                             "elements": (("EltNum", "VertPerElt"), el),
                             "vertexonboundary": ("VertNum", (LA.ravel() == 60).astype("int64")),
                             "numberofelements": ((), len(el))},
                            attrs={"classtype": "mesh2d.mesh2d"}),
        "/geometry": xr.Dataset({"surface": ((), np.nan)}),
        "/radaroverlay": xr.Dataset({"x": ((), np.nan)}),
        "/solidearth/lovenumbers": xr.Dataset({"h": ("DimNum11", np.arange(5.0))}),
        "/other": xr.Dataset({"x": ("DimNum11", np.arange(5.0))}),
    }, el


def test_groups_read_as_one():
    groups, el = _issm()
    ds = GR.open_groups("f.nc", lambda group: groups[group], paths=list(groups))
    names = set(ds.data_vars)
    assert "surface" not in names and "numberofelements" not in names, "single numbers left out"
    assert {"mesh_x", "other_x", "h", "elements", "vertexonboundary"} <= names, names
    assert ds["mesh_x"].attrs["group"] == "/mesh" and ds.attrs["mesh_kind"] == "ISSM"
    assert ds["lat"].attrs["units"] == "degrees_north"
    assert GR.open_groups("f.nc", lambda group: groups[group], paths=[]) is None


def test_issm_mesh_drawn():
    groups, el = _issm()
    groups.pop("/other")
    ds = GR.open_groups("f.nc", lambda group: groups[group], paths=list(groups))
    ds, _geo = dm.geographic_coords(ds)
    meshed, note = GF.mesh_variables(ds)
    assert meshed is not None and "ISSM mesh" in note
    assert "lat_EltNum" in meshed.coords, "the cells' centres apart from the vertices' lat"
    cells = GF.cells_of(meshed, "EltNum")
    assert cells.form == "ISSM" and cells.size == len(el)
    info = dm.DatasetInfo("f.nc", meshed, "netcdf")
    for n in meshed.data_vars:
        info.variables[str(n)] = dm.describe_variable(meshed, str(n))
    v = info.variables["vertexonboundary"]
    assert v.grid == "unstructured" and v.plottable
    tris = GF.node_triangles(info, v)
    assert tris.shape == el.shape and tris.min() == 0, "from 0"
    assert info.variables["cell_area"].plottable
    from esdtools.core import mesh as M
    lat = np.asarray(meshed["lat"].values)
    lon = np.asarray(meshed["long"].values)
    m = M.build_mesh(lon, lat, 0.0, False, tris)
    assert m.triangles.shape == el.shape, "the file's own triangles, not Delaunay's"


def test_one_handle_for_every_group(monkeypatch):
    """open_file: every group through the one open handle (a second open of
    the same file crashed HDF5), closed with the dataset."""
    groups, _el = _issm()
    groups["/solidearth"] = xr.Dataset()        # (the nested group's parent)

    class Handle:
        def __init__(self, tree, name=""):
            self.tree, self.name = tree, name
            self.groups = {k.split("/")[-1]: Handle(tree, k) for k in tree
                           if k.rsplit("/", 1)[0] == name}
            self.closed = False

        def close(self):
            top.closed = True

    top = Handle(groups)
    opened = []
    monkeypatch.setattr(xr, "open_dataset", lambda store, **kw: (opened.append(store.name),
                                                                 groups[store.name])[1])
    ds = GR._one_handle(top, lambda g: g, "f.nc", {})
    assert "/solidearth/lovenumbers" in opened and "/mesh" in opened, opened
    assert not top.closed
    ds.close()
    assert top.closed, "closed with the dataset"
