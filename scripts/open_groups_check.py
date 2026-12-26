"""
open_groups_check.py

How Load Data reads a netCDF-4 file of groups (ISSM's), without the window:

    python scripts/open_groups_check.py sample_data/unstructured/Greenland.Mesh_generation.nc

Says the groups found, the variables listed (and each one's group, grid and
whether it can be drawn), what was made of the mesh, and the triangles a
field on its vertices is drawn on. Nothing is changed or written.
"""
from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "src"))


def main(argv) -> int:
    if not argv:
        print(__doc__)
        return 1
    from esdtools.core import data_model as dm
    from esdtools.core import grid_file as GF
    path = os.path.abspath(argv[0])
    for name in ("h5netcdf", "netCDF4"):
        try:
            __import__(name)
            print(f"reading the groups with {name}")
            break
        except ImportError:
            continue
    store = dm.DatasetStore()
    info = store.open(path)
    paths = str(info.dataset.attrs.get("groups", "")).split(", ")
    print(f"{len(paths)} groups with something to list:", ", ".join(
        p.strip("/") for p in paths[:12]), "..." if len(paths) > 12 else "")
    print("mesh:", info.mesh_note or "(none)")
    for name, v in sorted(info.variables.items()):
        group = info.dataset[name].attrs.get("group", "") if name in info.dataset else ""
        print(f"  {name:22s} {group:14s} {v.grid:13s} "
              f"{'drawable' if v.plottable else 'not drawable: ' + (v.reason or '')}")
        if v.plottable and v.grid == "unstructured" and name != "cell_area":
            tris = GF.node_triangles(info, v)
            if tris is not None:
                print(f"  {'':22s} drawn on the file's own {len(tris)} triangles")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
