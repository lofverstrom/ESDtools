"""
requirements.py

What ESD tools needs to run, for the About page (app/window.py) and the
problem report: the Python version and the libraries, each with the oldest
version that works and what it is for. The same as pyproject.toml's
requires-python, dependencies and optional-dependencies (a test,
tests/test_requirements.py, checks that they agree).

    python_line()        "Python 3.14.2 (needs 3.11 or newer)"
    library_lines()      ["PySide6 6.10.1 (6.5 or newer): the windows", ...]

No Qt in here.
"""
from __future__ import annotations

import platform
from typing import List, Sequence, Tuple

#: The oldest Python that runs ESD tools (pyproject.toml: requires-python).
PYTHON_MIN: Tuple[int, int] = (3, 11)

#: The libraries every part needs: (distribution name, oldest version or "",
#: what it does here). In pyproject.toml's order.
CORE: Sequence[Tuple[str, str, str]] = (
    ("PySide6", "6.5", "the windows (Qt)"),
    ("numpy", "2.0", "the numbers"),
    ("xarray", "2023.1", "reading and slicing the data"),
    ("netCDF4", "", "NetCDF and HDF5 files"),
    ("cftime", "", "model calendars (noleap, 360_day)"),
    ("matplotlib", "3.6", "drawing"),
    ("cartopy", "", "map projections and coastlines"),
    ("scipy", "", "statistics, filters and regridding arrows"),
    ("pandas", "", "tables and time"),
    ("shapely", "", "map shapes (with cartopy)"),
    ("pillow", "", "pictures (with matplotlib)"),
)

#: The libraries some features need (pyproject.toml's optional-dependencies).
OPTIONAL: Sequence[Tuple[str, str, str]] = (
    ("dask", "", "many files opened as one, big files read in pieces"),
    ("imageio-ffmpeg", "", "MP4 movies"),
    ("h5netcdf", "", "netCDF-4 files with groups"),
    ("cfgrib", "", "GRIB files"),
    ("openpyxl", "", "Excel tables"),
    ("psutil", "", "Settings › CPU and memory"),
)


def installed(name: str) -> str:
    """The installed version of distribution `name`, or "" when it isn't.
    (Package metadata, not an import: cartopy alone takes a second to import.)"""
    from importlib import metadata
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return ""


def python_line() -> str:
    need = ".".join(str(n) for n in PYTHON_MIN)
    return f"Python {platform.python_version()} (needs {need} or newer)"


def library_lines(which: Sequence[Tuple[str, str, str]]) -> List[str]:
    out = []
    for name, oldest, what in which:
        have = installed(name)
        need = f" ({oldest} or newer)" if oldest else ""
        out.append(f"{name} {have or '— not installed'}{need}: {what}")
    return out


def about_text() -> str:
    """The About page's list: Python, the libraries needed, the optional ones."""
    return "\n".join([python_line(), "", "Needed:", *library_lines(CORE), "",
                      "Optional (for some features):", *library_lines(OPTIONAL)])
