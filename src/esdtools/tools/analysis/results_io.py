"""
results_io.py

A result out of Climate Analysis: saved as NetCDF, and sent to Plot Studio
(core/bridge.py) as a new layer. No Qt.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, Optional

from esdtools.tools.analysis.session_core import Result


def results_folder() -> str:
    """Where a result goes on its way to Plot Studio when it hasn't been
    saved anywhere: a hand-over folder in the system's temporary files (not
    one of the user's: Save as NetCDF… keeps a result for good)."""
    from esdtools.core import bridge
    return bridge.handover_folder()


def file_name(result: Result) -> str:
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", result.name).strip("_") or "result"
    return f"{stem}.nc"


def save(result: Result, path: str) -> str:
    """The result's data as a NetCDF file at `path`; remembered on the result."""
    if result.data is None or not hasattr(result.data, "to_netcdf"):
        raise ValueError("this result has no data to save")
    path = os.path.abspath(os.path.expanduser(path))
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    _write(result.data, path)
    result.path = path
    return path


def _write(data, path: str) -> None:
    """`data` as NetCDF at `path`, without the harmless HDF5-DIAG lines a new
    file can print (core/quiet_hdf5.py; netCDF-C 4.9.3, see
    https://github.com/Unidata/netCDF-C/issues/3193)."""
    from esdtools.core.quiet_hdf5 import quiet_hdf5
    with quiet_hdf5():
        data.to_netcdf(path)


def main_variable(result: Result) -> str:
    """The variable Plot Studio opens first: the result's own choice, else
    the first with two dimensions or more."""
    data = result.data
    names = list(getattr(data, "data_vars", {}) or {})
    if result.main and result.main in names:
        return result.main
    for name in names:
        if len(data[name].dims) >= 2:
            return name
    return names[0] if names else ""


def handover(result: Result) -> str:
    """The result written for Plot Studio to read (a separate program: it
    can't share this one's memory), in the temporary hand-over folder; not
    remembered as the result's own file."""
    if result.data is None or not hasattr(result.data, "to_netcdf"):
        raise ValueError("this result has no data to hand over")
    import uuid
    stem = os.path.splitext(file_name(result))[0]
    path = os.path.join(results_folder(), f"{stem}-{uuid.uuid4().hex[:8]}.nc")
    _write(result.data, path)
    return path


def plotter_message(result: Result, path: Optional[str] = None) -> Dict[str, Any]:
    """The message that opens the result in Plot Studio: its own file when
    it was saved (Save as NetCDF…), else a hand-over copy in the temporary
    files."""
    from esdtools.core import bridge
    if path is None:
        path = result.path if result.path and os.path.exists(result.path) else \
            handover(result)
    temporary = not (result.path and os.path.abspath(path) == os.path.abspath(result.path))
    note = result.summary + (" (a temporary copy: Save as NetCDF… in Climate Analysis keeps "
                             "it for good)" if temporary else "")
    return bridge.layer_message(
        [{"path": path, "variable": main_variable(result), "name": result.name,
          "temporary": temporary}], note=note)
