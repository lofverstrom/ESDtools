"""core/readers.py: GRIB (when cfgrib is there), GrADS binary through its
descriptor, NumPy, tables and Excel, opened as any file (data_model), and
the exported script reading them the same way."""
import os
import sys
import tempfile

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

xr = pytest.importorskip("xarray")
pd = pytest.importorskip("pandas")
from esdtools.core import readers as R  # noqa: E402

LAT = np.linspace(-80, 80, 9)
LON = np.arange(0.0, 360.0, 30.0)


def _tmp(name):
    return os.path.join(tempfile.mkdtemp(), name)


def test_numpy_with_and_without_axes():
    p = _tmp("a.npz")
    np.savez(p, sst=np.random.rand(4, 9, 12), lat=LAT, lon=LON, time=np.arange(4))
    ds = R.open_other(p)
    assert ds.sst.dims == ("time", "lat", "lon") and "reader_note" not in ds.attrs
    p = _tmp("b.npy")
    np.save(p, np.random.rand(90, 180))
    ds = R.open_other(p)
    assert ds["b"].dims == ("lat", "lon") and "global grid" in ds.attrs["reader_note"]
    assert np.isclose(float(ds.lat[0]), -89.0)


def test_tables():
    p = _tmp("p.csv")
    rows = [(la, lo, la + lo) for la in LAT for lo in LON]
    pd.DataFrame(rows, columns=["Latitude", "Longitude", "tas"]).to_csv(p, index=False)
    assert R.open_other(p).tas.dims == ("lat", "lon")
    p = _tmp("g.csv")
    g = pd.DataFrame(np.random.rand(9, 12), columns=[str(x) for x in LON])
    g.insert(0, "lat", LAT)
    g.to_csv(p, index=False)
    ds = R.open_other(p)
    assert ds["g"].shape == (9, 12) and float(ds.lon[1]) == 30.0
    p = _tmp("ts.txt")
    with open(p, "w") as fh:
        fh.write("# indices\ndate nino34 amo\n2000-01-01 0.1 0.2\n2000-02-01 0.3 0.1\n")
    ds = R.open_other(p)
    assert list(ds.data_vars) == ["nino34", "amo"] and ds.sizes["time"] == 2
    p = _tmp("bad.csv")
    with open(p, "w") as fh:
        fh.write("name,colour\na,red\n")
    with pytest.raises(R.ReaderError):
        R.open_other(p)


def test_grads_binary():
    folder = tempfile.mkdtemp()
    data = os.path.join(folder, "d.bin")
    np.arange(2 * 3 * 4 * 5, dtype=">f4").reshape(2, 3, 4, 5).tofile(data)
    with open(os.path.join(folder, "d.ctl"), "w") as fh:
        fh.write(R.ctl_text(data, "temp", 5, 4, 0, 72, -60, 40, nt=2, step="1mo", nz=3,
                            levels=(10, 50, 100), big_endian=True))
    ds = R.open_other(data)                       # (the .ctl beside it)
    assert ds.temp.dims == ("time", "lev", "lat", "lon")
    assert float(ds.temp[1, 2, 3, 4]) == 119.0 and list(ds.lev.values) == [10, 50, 100]
    assert str(ds.time.values[1])[:10] == "2000-02-01"
    raw = os.path.join(folder, "x.bin")
    with open(raw, "wb") as fh:
        fh.write(b"\0" * 16)
    with pytest.raises(R.ReaderError, match="GrADS descriptor"):
        R.open_other(raw)
    assert list(R.grads_times("12Z15JAN1999", "1mo", 2).astype(str)) == \
        ["1999-01-15T12:00", "1999-02-15T12:00"]


def test_opened_as_any_file_and_in_scripts():
    from esdtools.core import data_model as dm
    from esdtools.export import export_code as ec
    p = _tmp("z.npz")
    np.savez(p, sst=np.random.rand(3, 9, 12), lat=LAT, lon=LON)
    info = dm.DatasetStore().open(p)
    assert info.variables["sst"].plottable
    assert ec._open_line(p).startswith("open_other(")
    src = ec._readers_source()
    assert "def open_other" in src and "from __future__" not in src
    compile(src, "readers", "exec")


def test_grib_needs_cfgrib():
    p = _tmp("m.grib")
    with open(p, "wb") as fh:
        fh.write(b"GRIB" + b"\0" * 12)
    try:
        import cfgrib  # noqa: F401
    except ImportError:
        with pytest.raises(R.ReaderError, match="cfgrib"):
            R.open_other(p)
