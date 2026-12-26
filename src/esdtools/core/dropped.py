"""
dropped.py

Files and folders dropped on the window (app/window.py): what each is.
No Qt.

    what_to_open(paths) -> [("plot", path) | ("data", path or pattern)]

  * a saved plot (.pstudio), or a Python script or notebook
    (plot_state.opens_as_plot: one ESD tools exported, or any other, read
    for the plot it makes): opened as the plot;
  * a data file (NetCDF, HDF5, GRIB, a GrADS descriptor, NumPy, a table):
    a layer each;
  * a folder: its data files as one dataset, a pattern of the kind Load
    Data takes (folder/*.nc), with the extension most of them share; a
    folder with one data file, that file. Anything else is left out.
"""
from __future__ import annotations

import collections
import os
from typing import List, Sequence, Tuple

#: What a data file's name can end with (Load Data's list, app/load_page.py).
DATA_EXTENSIONS = (".nc", ".nc4", ".netcdf", ".cdf", ".nc3", ".h5", ".hdf5", ".he5",
                   ".grib", ".grb", ".grib2", ".grb2", ".ctl", ".npy", ".npz", ".csv",
                   ".tsv", ".xlsx", ".xls", ".zarr",
                   # Exodus meshes (netCDF inside: TempestRemap's, HOMME's .g)
                   ".g", ".exo")


def is_data(path: str) -> bool:
    return path.lower().endswith(DATA_EXTENSIONS)


def _folder(path: str) -> str:
    """A folder's data files as one path: the file, a pattern, or ""."""
    try:
        names = sorted(n for n in os.listdir(path)
                       if not n.startswith(".") and is_data(n)
                       and os.path.isfile(os.path.join(path, n)))
    except OSError:
        return ""
    if not names:
        return ""
    if len(names) == 1:
        return os.path.join(path, names[0])
    ext = collections.Counter(os.path.splitext(n)[1].lower() for n in names).most_common(1)[0][0]
    return os.path.join(path, "*" + ext)


def what_to_open(paths: Sequence[str]) -> List[Tuple[str, str]]:
    from esdtools.core import plot_state
    out: List[Tuple[str, str]] = []
    for path in paths:
        if not path:
            continue
        if os.path.isdir(path) and not path.lower().endswith(".zarr"):
            found = _folder(path)
            if found:
                out.append(("data", found))
        elif plot_state.opens_as_plot(path):
            out.append(("plot", path))
        elif is_data(path) or path.lower().endswith(".zarr"):
            out.append(("data", path))
    return out
