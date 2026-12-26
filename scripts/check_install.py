#!/usr/bin/env python3
"""
check_install.py: is everything ESD tools needs installed, and does it work?

    python scripts/check_install.py          (from the ESD tools folder)

Lists each library with its version (or what is missing, and how to get it),
then tries the parts that most often go wrong: ESD tools itself imported,
a Qt window made (off screen), a map drawn with Cartopy, a small netCDF
file written and read back. Ends with "All set." or what to do; the exit
code is 0 when everything needed is there (optional ones may be missing).

Nothing is downloaded and nothing outside a temporary folder is written.
"""
from __future__ import annotations

import importlib
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

#: (import name, what it is for, required)
LIBRARIES = [
    ("PySide6", "the window (Qt)", True),
    ("numpy", "arrays", True),
    ("scipy", "regridding, statistics", True),
    ("pandas", "tables, dates", True),
    ("xarray", "reading data", True),
    ("netCDF4", "netCDF files", True),
    ("cftime", "model calendars (noleap, 360_day)", True),
    ("matplotlib", "drawing", True),
    ("cartopy", "maps", True),
    ("shapely", "map shapes", True),
    ("PIL", "pictures (Pillow)", True),
    ("h5netcdf", "netCDF-4 files with groups (ISSM)", False),
    ("dask", "many files as one dataset", False),
    ("imageio_ffmpeg", "MP4 movies", False),
    ("openpyxl", "Excel tables", False),
    ("psutil", "CPU and memory readout", False),
    ("cfgrib", "GRIB files", False),
    ("xesmf", "every regridding method", False),
]


def _version(mod) -> str:
    return str(getattr(mod, "__version__", getattr(mod, "VERSION", "")) or "?")


def check_libraries() -> list:
    missing = []
    print(f"Python {sys.version.split()[0]} ({sys.executable})\n")
    for name, what, needed in LIBRARIES:
        try:
            mod = importlib.import_module(name)
            print(f"  ok       {name:<15} {_version(mod):<12} {what}")
        except Exception as exc:                       # noqa: BLE001 - reported
            tag = "MISSING " if needed else "optional"
            print(f"  {tag} {name:<15} {'-':<12} {what}  ({type(exc).__name__})")
            if needed:
                missing.append(name)
    return missing


def check(name: str, fn) -> bool:
    try:
        fn()
        print(f"  ok       {name}")
        return True
    except Exception as exc:                           # noqa: BLE001 - reported
        print(f"  FAILED   {name}: {type(exc).__name__}: {exc}")
        return False


def _esdtools():
    import esdtools  # noqa: F401
    from esdtools.app import window  # noqa: F401


def _qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QLabel
    app = QApplication.instance() or QApplication([])
    w = QLabel("ESD tools")
    w.show()
    app.processEvents()
    w.close()


def _map():
    import matplotlib
    matplotlib.use("Agg")
    import cartopy.crs as ccrs
    import matplotlib.pyplot as plt
    import numpy as np
    fig = plt.figure(figsize=(3, 2))
    ax = fig.add_subplot(projection=ccrs.Robinson())
    lon, lat = np.meshgrid(np.linspace(-180, 180, 37), np.linspace(-90, 90, 19))
    ax.pcolormesh(lon, lat, np.cos(np.radians(lat)), transform=ccrs.PlateCarree())
    fig.canvas.draw()
    plt.close(fig)


def _netcdf():
    import numpy as np
    import xarray as xr
    with tempfile.TemporaryDirectory() as tmp:
        path = os.path.join(tmp, "check.nc")
        xr.Dataset({"t": (("y", "x"), np.arange(6.0).reshape(2, 3))}).to_netcdf(path)
        with xr.open_dataset(path) as ds:
            assert float(ds["t"].sum()) == 15.0


def main() -> int:
    print("ESD tools: checking the installation\n")
    missing = check_libraries()
    print()
    works = [check("ESD tools imported", _esdtools)]
    if "PySide6" not in missing:
        works.append(check("a Qt window (off screen)", _qt))
    if not {"cartopy", "matplotlib"} & set(missing):
        works.append(check("a map drawn with Cartopy", _map))
    if not {"xarray", "netCDF4"} & set(missing):
        works.append(check("a netCDF file written and read", _netcdf))
    print()
    if missing or not all(works):
        if missing:
            print("Missing: " + ", ".join(missing) + ".")
        print("Install them with conda (see INSTALL.md):\n"
              "    conda env update -n esdtools -f environment.yml")
        return 1
    print("All set. Start Plot Studio with:  plot-studio   (or: python main.py)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
