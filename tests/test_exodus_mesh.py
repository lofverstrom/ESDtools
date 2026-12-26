"""An Exodus mesh (.g: TempestRemap's and HOMME's cubed spheres) opened as
data: nothing else in it to draw, so its cells' centres become the
latitude and longitude of their dimension and their area a variable
(cell_area, km²), drawn cell by cell from the file's own corners. The
areas add up to the Earth's."""
import math

import numpy as np
import pytest

xr = pytest.importorskip("xarray")

from esdtools.core import data_model as dm
from esdtools.core import grid_file as GF


def _cube():
    """The six faces of a cube on the unit sphere, as an Exodus file has them."""
    s = 1.0 / math.sqrt(3.0)
    nodes = np.array([[x, y, z] for z in (-s, s) for y in (-s, s) for x in (-s, s)])
    faces = [[1, 3, 4, 2], [5, 6, 8, 7], [1, 2, 6, 5], [3, 7, 8, 4], [1, 5, 7, 3],
             [2, 4, 8, 6]]
    return xr.Dataset({
        "coord": (("num_dim", "num_nodes"), nodes.T),
        "connect1": (("num_el_in_blk1", "num_nod_per_el1"), np.array(faces, np.int32),
                     {"elem_type": "SHELL4"}),
        "global_id1": (("num_el_in_blk1",), np.arange(1, 7, dtype=np.int32)),
        "eb_status": (("num_el_blk",), np.array([1], np.int32)),
    })


def test_a_mesh_alone_gets_its_cells_to_draw():
    ds = _cube()
    cells = GF.cells_of(ds)
    assert cells.form == "Exodus" and cells.size == 6 and cells.corners == 4
    total = GF.cell_areas(cells).sum()
    earth = 4 * math.pi * GF.EARTH_RADIUS_KM ** 2
    assert abs(total - earth) / earth < 1e-9, (total, earth)
    out, words = GF.mesh_variables(ds)
    assert "Exodus mesh, 6 cells" in words
    assert out["cell_area"].dims == ("num_el_in_blk1",) and out["cell_area"].attrs["units"] == "km2"
    assert out["lat"].dims == ("num_el_in_blk1",)
    assert list(out.data_vars)[0] == "cell_area", "offered first"
    var = dm.describe_variable(out, "cell_area")
    assert var.plottable, var.reason
    info = dm.DatasetInfo(path="cube.g", dataset=out, format="netCDF")
    lon_c, lat_c = GF.corners_for(info, var)
    assert lon_c.shape == (6, 4)
    assert not dm._anything_to_draw(ds) and dm._anything_to_draw(out)


def test_a_file_with_data_is_left_as_it_is():
    ds = _cube()
    assert GF.mesh_variables(ds.drop_vars(["connect1"]))[0] is None, "no mesh: nothing made"
