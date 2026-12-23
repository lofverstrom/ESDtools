"""
groups.py

A netCDF-4 file whose variables are in groups (ISSM's model files: mesh,
geometry, friction ... each a group; CMIP's are flat), read as one dataset:
every group's variables side by side, so the Variable list shows them and a
layer can be drawn from them.

    ds = open_file(path)                            # one Dataset, or None (one handle)
    paths = group_paths(path)                       # ["/mesh", "/geometry", ...]
    ds = open_groups(path, open_one)                # the same, a reader of your own
          (open_one(group="/mesh") -> that group as an xarray Dataset)

What is kept: each group's variables that have at least one dimension and
hold numbers (a group's settings are single numbers and words: nothing to
draw; ISSM keeps hundreds of them). A variable keeps its own name, unless
two groups have one of that name: then the group's path goes in front
(radaroverlay_x beside mesh's x). Each keeps its group in its attributes
("group"). The groups share the file's dimensions (netCDF-4 defines them at
the top), so they line up.

ISSM (classtype mesh2d...): the mesh's lat and long (degrees, no units in
the file) are said to be latitude and longitude, so the fields on its
vertices are drawn there; its triangles (elements, 1-based) are the cells
(core/grid_file.py's "Node table").

Borrowed: netCDF4-python's Dataset.groups (https://unidata.github.io/netcdf4-python/)
and xarray's open_dataset(group=...) (https://docs.xarray.dev/en/stable/user-guide/io.html#groups).
"""
from __future__ import annotations

from typing import Callable, List, Optional

#: The most groups read (a file of thousands would be slow to list).
MAX_GROUPS = 400


def group_paths(path: str) -> List[str]:
    """Every group of a netCDF-4 file, nested ones too ("/solidearth/settings"),
    in the file's order; [] when there are none or it can't be told."""
    out: List[str] = []
    try:
        import netCDF4
    except ImportError:
        netCDF4 = None
    if netCDF4 is not None:
        try:
            with netCDF4.Dataset(path) as nc:
                def walk(g, prefix):
                    for name, sub in g.groups.items():
                        if len(out) >= MAX_GROUPS:
                            return
                        here = f"{prefix}/{name}"
                        out.append(here)
                        walk(sub, here)
                walk(nc, "")
            return out
        except Exception:                      # noqa: BLE001 - the other way then
            out = []
    try:
        import h5netcdf
        with h5netcdf.File(path, "r") as nc:
            def walk2(g, prefix):
                for name, sub in g.groups.items():
                    if len(out) >= MAX_GROUPS:
                        return
                    here = f"{prefix}/{name}"
                    out.append(here)
                    walk2(sub, here)
            walk2(nc, "")
    except Exception:                          # noqa: BLE001 - no groups known
        return []
    return out


def open_file(path: str, **kw):
    """The file's groups as one Dataset (open_groups), every group read
    through ONE handle on the file, kept open while the dataset is
    (Dataset.set_close); None when it has no groups, or neither h5netcdf nor
    netCDF4 is installed.

    h5netcdf (h5py) first, when installed: it reads the groups as they are
    asked for. netCDF4 otherwise, through one handle: opening the file again
    for each group (xr.open_dataset(path, group=...)) made the HDF5 library
    crash (a segmentation fault reading a string variable's fill value,
    H5T__vlen_disk_isnull) on ISSM's files, whose groups hold strings. Close
    any other handle on the file first. `kw`: open_dataset's decoding
    options (an `engine` is left out: the handle is the reader).

    Borrowed: xarray's H5NetCDFStore and NetCDF4DataStore over an open group,
    given to open_dataset
    (https://docs.xarray.dev/en/stable/generated/xarray.backends.NetCDF4DataStore.html)."""
    kw = {k: v for k, v in kw.items() if k != "engine"}
    try:
        import h5netcdf
        from xarray.backends import H5NetCDFStore
        return _one_handle(h5netcdf.File(path, "r"), H5NetCDFStore, path, kw)
    except ImportError:
        pass
    try:
        import netCDF4
        from xarray.backends import NetCDF4DataStore
    except ImportError:
        return None
    problem = netcdf4_crashes(path)
    if problem:
        raise OSError(problem)
    return _one_handle(netCDF4.Dataset(path), NetCDF4DataStore, path, kw)


#: Files netcdf4_crashes has tried: path -> what it found ("" fine).
_TRIED: dict = {}


def netcdf4_crashes(path: str) -> str:
    """Whether opening `path` with netCDF4 crashes the HDF5 library (it does
    on some files of groups with strings: see open_file), tried first in a
    Python of its own so a crash takes only that one down. "" when it opens;
    else what to do, in words."""
    import os
    import subprocess
    import sys
    key = (os.path.abspath(path), os.path.getmtime(path) if os.path.exists(path) else 0)
    if key in _TRIED:
        return _TRIED[key]
    code = "import sys, netCDF4; netCDF4.Dataset(sys.argv[1]).close()"
    words = ""
    try:
        done = subprocess.run([sys.executable, "-c", code, path], capture_output=True,
                              timeout=120)
        if done.returncode < 0 or done.returncode in (139, 134, 11):
            words = ("The netCDF4 library crashes reading this file's groups (a known HDF5 "
                     "fault with strings in groups). Install h5netcdf (conda install -c "
                     "conda-forge h5netcdf) and open it again: it is then read with that.")
    except Exception:                          # noqa: BLE001 - (no Python to try in: as it is)
        words = ""
    _TRIED[key] = words
    return words


def _one_handle(handle, store_cls, path: str, kw):
    """open_file's work, given the open file (an h5netcdf.File or a
    netCDF4.Dataset) and xarray's store for it."""
    import xarray as xr
    found = []

    def walk(g, prefix):
        for name, sub in g.groups.items():
            if len(found) >= MAX_GROUPS:
                return
            here = f"{prefix}/{name}"
            found.append((here, sub))
            walk(sub, here)
    try:
        walk(handle, "")
        if not found:
            handle.close()
            return None
        groups = dict(found)
        out = open_groups(path, lambda group: xr.open_dataset(store_cls(groups[group]), **kw),
                          paths=[h for h, _g in found])
    except Exception:
        handle.close()
        raise
    if out is None:
        handle.close()
        return None
    out.set_close(handle.close)
    return out


def _drawable(var) -> bool:
    """A variable worth listing: at least one dimension, numbers."""
    try:
        return var.ndim >= 1 and var.dtype.kind in "fiub"
    except Exception:                          # noqa: BLE001
        return False


def open_groups(path: str, open_one: Callable, paths: Optional[List[str]] = None):
    """The file's groups as one Dataset (see the module), or None when it has
    none, or none with anything to list."""
    import xarray as xr
    paths = group_paths(path) if paths is None else list(paths)
    if not paths:
        return None
    pieces = []
    for g in paths:
        try:
            ds = open_one(group=g)
        except Exception:                      # noqa: BLE001 - that group left out
            continue
        keep = [str(n) for n in ds.data_vars if _drawable(ds[n])]
        if not keep:
            continue
        pieces.append((g, ds, keep, dict(ds.attrs)))
    if not pieces:
        return None
    seen = {}
    for g, _ds, keep, _a in pieces:
        for n in keep:
            seen[n] = seen.get(n, 0) + 1
    parts = []
    for g, ds, keep, gattrs in pieces:
        sub = ds[keep]
        rename = {}
        for n in keep:
            if seen[n] > 1:
                rename[n] = f"{g.strip('/').replace('/', '_')}_{n}"
        if rename:
            sub = sub.rename(rename)
        for n in sub.data_vars:
            sub[n].attrs = dict(sub[n].attrs, group=g)
            if gattrs.get("classtype"):
                sub[n].attrs.setdefault("classtype", str(gattrs["classtype"]))
        parts.append(sub)
    out = xr.merge(parts, compat="override", join="outer", combine_attrs="drop_conflicts")
    out.attrs["groups"] = ", ".join(g for g, *_r in pieces)
    return issm_mesh(out)


def issm_mesh(ds):
    """ISSM's mesh (see the module): lat and long, on the mesh's vertices,
    latitude and longitude in degrees; the rest as it is."""
    v = ds.variables
    if "elements" not in v or "lat" not in v or "long" not in v:
        return ds
    lat, lon = v["lat"], v["long"]
    if lat.ndim != 1 or lat.dims != lon.dims:
        return ds
    ds["lat"].attrs.update({"units": "degrees_north", "standard_name": "latitude",
                            "long_name": ds["lat"].attrs.get("long_name") or "latitude"})
    ds["long"].attrs.update({"units": "degrees_east", "standard_name": "longitude",
                             "long_name": ds["long"].attrs.get("long_name") or "longitude"})
    # (one fewer thing to read: these are said once, here)
    ds.attrs["mesh_kind"] = "ISSM"
    return ds
