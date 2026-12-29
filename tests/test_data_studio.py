"""Data Studio's logic (no Qt): tables (core/table_edit.py), netCDF files
(core/nc_edit.py) and the check of a whole file (core/file_check.py)."""
import os

import numpy as np
import pytest

pd = pytest.importorskip("pandas")
xr = pytest.importorskip("xarray")

from esdtools.core import file_check as FC  # noqa: E402
from esdtools.core import nc_edit as NE  # noqa: E402
from esdtools.core import table_edit as TE  # noqa: E402

MESSY = """# Weather stations, made up for a test
station,lat,lon,date,temp,pressure,rain
Alpha,60.1,10.5,2021-01-01,-3.5,999,0.0
Alpha,60.1,10.5,2021-02-01,-999,1003,NA
Bravo,45.2,-3.1,2021-01-01,8.1,1012,2.5
Bravo,45.2,-3.1,2021-02-01,9.0,-9999,n/a
Charlie,30.0,25.0,2021-01-01,22.5,1010,
Charlie,30.0,25.0,2021-02-01,23.1,1008,--
Delta,-20.5,130.2,2021-01-01,31.0,1001,1e20
Delta,-20.5,130.2,2021-02-01,-999,1000,4.0
"""


@pytest.fixture
def messy(tmp_path):
    path = tmp_path / "messy.csv"
    path.write_text(MESSY)
    return str(path)


# --- tables ----------------------------------------------------------------------------------

def test_a_table_as_written_and_its_roles(messy):
    doc = TE.TableDoc.load(messy)
    assert doc.frame.shape == (8, 7)
    assert doc.preamble == ["# Weather stations, made up for a test"]
    assert doc.frame.at[1, "rain"] == "NA"                  # as written, not NaN
    assert doc.roles() == {"station": "names", "lat": "lat", "lon": "lon", "date": "time",
                           "temp": "number", "pressure": "number", "rain": "number"}


def test_missing_values_are_found_and_999_hpa_is_not(messy):
    doc = TE.TableDoc.load(messy)
    found = {(m.text, m.why): m.columns for m in doc.missing()}
    assert found[("-999", "a fill number")] == {"temp": 2}
    assert found[("-9999", "a fill number")] == {"pressure": 1}
    assert found[("1e20", "a fill number")] == {"rain": 1}
    for word in ("NA", "n/a", "--"):
        assert found[(word, "a word for no value")] == {"rain": 1}
    assert found[("", "blank: missing already")] == {"rain": 1}
    assert not any(text == "999" for text, _ in found)      # an air pressure, not a fill


def test_mark_missing_then_plot_studio_reads_no_fill_numbers(messy):
    doc = TE.TableDoc.load(messy)
    n = doc.mark_missing([m.text for m in doc.missing() if not m.marked])
    assert n == 7
    ds = doc.dataset()
    assert np.nanmin(ds["temp"].values) > -100 and np.nanmax(ds["rain"].values) < 100
    assert int(np.isnan(ds["rain"].values).sum()) == 5
    assert doc.undo() and doc.frame.at[1, "temp"] == "-999"
    assert doc.redo() and doc.frame.at[1, "temp"] == ""


def test_find_and_replace(messy):
    doc = TE.TableDoc.load(messy)
    assert doc.find("alpha") == [(0, "station"), (1, "station")]
    assert doc.find("alpha", case=True) == []
    assert doc.find("-999", "temp", whole=True) == [(1, "temp"), (7, "temp")]
    assert len(doc.find("-999")) == 3                       # -9999 holds -999 too
    assert doc.replace("Alpha", "Oslo", "station", whole=True) == 2
    assert doc.frame.station.tolist()[:2] == ["Oslo", "Oslo"]
    assert doc.replace("o", "0", "station") == 4            # part of a cell, any capitals
    assert doc.frame.station.tolist()[:4] == ["0sl0", "0sl0", "Brav0", "Brav0"]
    assert doc.undo_text() == "Replace 'o'"
    doc.undo()
    doc.undo()
    assert doc.frame.station.tolist()[:2] == ["Alpha", "Alpha"]


def test_rename_and_delete_columns(tmp_path):
    path = tmp_path / "gauges.csv"
    path.write_text("gauge,latitude,longitude,years,trend\nA,50,5,40,1.0\nB,51,7,35,-2.0\n"
                    "C,47,12,60,3.0\nD,44,-1,51,-4.0\nE,59,18,45,2.0\n")
    doc = TE.TableDoc.load(str(path))
    assert doc.roles()["years"] == "time"                   # read as a time axis
    assert doc.rename("years", "record_length")
    assert doc.roles()["record_length"] == "number"
    reading = doc.reading()
    assert reading.ok and reading.kind == "stations" and "5 stations" in reading.title
    assert not doc.rename("trend", "gauge")                 # a name taken
    assert doc.drop("trend") and "trend" not in doc.frame.columns
    doc.undo()
    assert "trend" in doc.frame.columns


def test_reading_a_series_a_grid_and_a_table_that_cant_be_read(tmp_path):
    series = tmp_path / "s.csv"
    series.write_text("year,global\n1880,-0.2\n1881,-0.1\n1882,0.0\n")
    r = TE.TableDoc.load(str(series)).reading()
    assert r.ok and r.kind == "series" and r.variables == ["global"]
    assert any("1880" in t for t in r.lines)
    grid = tmp_path / "g.csv"
    grid.write_text("lat,0,90,180,270\n-45,1,2,3,4\n0,5,6,7,8\n45,9,10,11,12\n")
    r = TE.TableDoc.load(str(grid)).reading()
    assert r.ok and r.kind == "grid" and "3 latitudes" in r.title
    words = tmp_path / "w.csv"
    words.write_text("name,colour\nA,red\nB,blue\n")
    r = TE.TableDoc.load(str(words)).reading()
    assert not r.ok and "layout" in r.error


def test_dates_say_how_they_are_read(tmp_path):
    path = tmp_path / "d.csv"
    days = "".join(f"2021-{m:02d}-15,{m}\n" for m in range(1, 13))
    path.write_text("date,v\n" + days + "not a date,13\n")
    rows, bad = TE.TableDoc.load(str(path)).dates("date")
    assert rows[0] == ("2021-01-15", "2021-01-15") and bad == 1
    worse = tmp_path / "e.csv"                              # too many: none are read
    worse.write_text("date,v\n2021-01-15,1\n2021-02-15,2\nnot a date,3\n")
    rows, bad = TE.TableDoc.load(str(worse)).dates("date")
    assert rows[0] == ("2021-01-15", "can't be read") and bad == 3
    years = tmp_path / "y.csv"
    years.write_text("year,v\n1979,1\n1980,2\n")
    rows, bad = TE.TableDoc.load(str(years)).dates("year")
    assert rows[0] == ("1979", "1979-07-01") and bad == 0   # a year: its middle


def test_save_as_every_kind_never_the_original(messy, tmp_path):
    doc = TE.TableDoc.load(messy)
    doc.mark_missing(["-999", "-9999", "1e20", "NA", "n/a", "--"])
    with pytest.raises(ValueError):
        doc.save(messy)
    csv = str(tmp_path / "out.csv")
    assert doc.save(csv) == "CSV"
    text = (tmp_path / "out.csv").read_text()
    assert text.startswith("# Weather stations") and "-999" not in text
    assert doc.save(str(tmp_path / "out.txt")) == "tab-separated text"
    assert "\t" in (tmp_path / "out.txt").read_text()
    pytest.importorskip("openpyxl")
    assert doc.save(str(tmp_path / "out.xlsx")) == "Excel"
    assert TE.TableDoc.load(str(tmp_path / "out.xlsx")).frame.shape == (8, 7)
    assert doc.save(str(tmp_path / "out.nc")) == "netCDF"
    ds = xr.open_dataset(tmp_path / "out.nc")
    assert ds.attrs["featureType"] == "timeSeries" and ds.sizes["station"] == 4
    assert ds.attrs["history"] == "Made with ESD tools Data Studio from messy.csv"
    assert str(tmp_path) not in ds.attrs["history"]          # no folders in the file
    ds.close()


# --- netCDF ----------------------------------------------------------------------------------

def _nc(tmp_path, name="f.nc"):
    rng = np.random.default_rng(3)
    lat = np.linspace(-80, 80, 17)
    lon = np.arange(0, 360, 20.0)
    t = rng.normal(280, 10, (4, lat.size, lon.size)).astype("float64")
    ds = xr.Dataset(
        {"tas": (("time", "lat", "lon"), t, {"units": "K", "long_name": "air temperature"}),
         "thk": (("lat", "lon"), np.abs(t[0]) * 3, {"standard_name": "land_ice_thicknes",
                                                    "units": "m", "long_name": "ice"}),
         "mask": (("lat", "lon"), (t[0] > 280).astype("int8"),
                  {"flag_values": "0, 1", "flag_meaning": "no yes", "long_name": "mask"}),
         "speed": (("lat", "lon"), t[1], {"standard_name": "Wind_Speed"})},
        coords={"time": ("time", np.arange(4.0), {"units": "days since 2000-01-01"}),
                "lat": ("lat", lat, {"units": "degreeN"}),
                "lon": ("lon", lon, {})})
    path = str(tmp_path / name)
    ds.to_netcdf(path)
    return path


def test_cf_hints(tmp_path):
    doc = NE.NcDoc.load(_nc(tmp_path))
    hints = {(h.var, h.attr): h for h in doc.hints()}
    assert hints[("", "Conventions")].value == NE.CF_VERSION
    assert ("lat", "units") not in hints                      # degreeN is CF's too
    assert hints[("lon", "units")].value == "degrees_east"
    assert hints[("time", "calendar")].value == "standard"
    assert hints[("thk", "standard_name")].value == "land_ice_thickness"
    assert hints[("speed", "standard_name")].value == "wind_speed"   # lower case
    assert hints[("speed", "units")].value is None            # no one-click fix
    assert hints[("mask", "flag_meaning")].rename == "flag_meanings"
    assert ("mask", "units") not in hints                     # flags have no units
    assert hints[("tas", "standard_name")].value == "air_temperature"
    doc.close()


def test_no_far_fetched_standard_names(tmp_path):
    path = str(tmp_path / "n.nc")
    xr.Dataset({"artm": (("x",), np.arange(3.0),
                         {"standard_name": "Near_surface_air_temperature", "units": "K"})}
               ).to_netcdf(path)
    doc = NE.NcDoc.load(path)
    (h,) = [h for h in doc.hints() if h.attr == "standard_name"]
    assert h.value is None and "lower case" in h.text        # not sea_surface_temperature
    doc.close()


def test_attributes_rename_drop_and_undo(tmp_path):
    doc = NE.NcDoc.load(_nc(tmp_path))
    assert doc.set_attr("tas", "units", "K") is False         # the same: no step
    assert doc.set_attr("tas", "units", "degC")
    assert doc.set_attr("", "title", "A test")
    assert doc.rename_attr("mask", "flag_meaning", "flag_meanings")
    assert doc.delete_attr("tas", "long_name")
    assert doc.rename("tas", "t2m") and "t2m" in doc.ds.data_vars
    assert doc.drop("speed") and "speed" not in doc.ds
    assert not doc.set_attr("tas", "_FillValue", 1)           # storage, not an attribute
    assert doc.undo_text() == "delete speed"
    for _ in range(6):
        assert doc.undo()
    assert not doc.undo()
    assert doc.attrs("tas")["units"] == "K" and "title" not in doc.attrs("")
    assert doc.redo() and doc.attrs("tas")["units"] == "degC"
    doc.close()


def test_storage_packing_compression_and_size(tmp_path):
    src = _nc(tmp_path)
    doc = NE.NcDoc.load(src)
    st = doc.storage("tas")
    assert (st.dtype, st.fill, st.compress) == ("keep", None, False)
    assert not doc.set_storage("tas", st)                    # nothing changed: no step
    doc.set_storage("tas", NE.Storage("int16 packed", None, True, 6, True))
    doc.set_storage("thk", NE.Storage("float32", -1.0, True, 4, True))
    before, after, per = doc.sizes()
    assert after < before / 2
    err = doc.pack_error("tas")
    out = str(tmp_path / "small.nc")
    doc.save(out)
    a, b = xr.open_dataset(src), xr.open_dataset(out)
    assert b["tas"].encoding["dtype"] == np.dtype("int16")
    assert float(np.abs(a["tas"] - b["tas"]).max()) <= err * 1.0001
    assert b["thk"].encoding["dtype"] == np.dtype("float32")
    assert float(b["thk"].encoding["_FillValue"]) == -1.0
    assert b["thk"].encoding.get("zlib") and b["thk"].encoding.get("complevel") == 4
    assert np.allclose(a["thk"], b["thk"], rtol=1e-6)
    real = os.path.getsize(out)
    assert real < os.path.getsize(src)
    a.close()
    b.close()
    doc.close()


def test_save_history_names_the_file_not_its_folder(tmp_path):
    src = _nc(tmp_path)
    doc = NE.NcDoc.load(src)
    with pytest.raises(ValueError):
        doc.save(src)
    doc.set_attr("tas", "units", "degC")
    out = str(tmp_path / "out.nc")
    doc.save(out)
    hist = xr.open_dataset(out).attrs["history"]
    assert "ESD tools Data Studio from f.nc: units of tas" in hist
    assert str(tmp_path) not in hist
    doc.close()


def test_copied_code_does_the_same(tmp_path):
    src = _nc(tmp_path)
    doc = NE.NcDoc.load(src)
    doc.set_attr("", "title", "Tidied")
    doc.set_attr("thk", "standard_name", "land_ice_thickness")
    doc.rename("tas", "t2m")
    doc.drop("speed")
    doc.set_storage("t2m", NE.Storage("float32", None, True, 4, True))
    code = doc.code(dst="by_code.nc")
    assert str(tmp_path) not in code
    here = os.getcwd()
    os.chdir(tmp_path)
    try:
        exec(compile(code, "code", "exec"), {})
    finally:
        os.chdir(here)
    ds = xr.open_dataset(tmp_path / "by_code.nc", decode_times=False)
    assert ds.attrs["title"] == "Tidied" and "speed" not in ds
    assert ds["thk"].attrs["standard_name"] == "land_ice_thickness"
    assert ds["t2m"].encoding["dtype"] == np.dtype("float32")
    ds.close()
    doc.close()


def test_human_bytes():
    assert NE.human_bytes(512) == "512 bytes"
    assert NE.human_bytes(15.6 * 1024 ** 2) == "15.6 MB"


# --- the check -------------------------------------------------------------------------------

def test_check_a_short_table_finds_its_fill_numbers(messy):
    report = FC.check_file(messy)
    assert not report.error and len(report.variables) == 3
    found = {v.name: [f.text for f in v.findings] for v in report.variables}
    assert any(t.startswith("-999 looks like a fill value") for t in found["temp"])
    assert any(t.startswith("-9999 ") for t in found["pressure"])
    assert any(t.startswith("1e+20 ") for t in found["rain"])
    assert FC.summary(report) == "3 variables, 3 things to look at"
    assert not any("north to south" in n for n in report.notes)   # stations: no order


def test_check_a_netcdf_file(tmp_path):
    path = str(tmp_path / "c.nc")
    z = np.full((3, 5, 6), 15.0)
    z[:, 0, 0] = 9.969209968386869e36
    xr.Dataset({"ts": (("time", "lat", "lon"), z, {"units": "K"})},
               coords={"time": [0, 1, 2], "lat": np.linspace(60, -60, 5),
                       "lon": np.arange(0, 360, 60.0)}).to_netcdf(path)
    report = FC.check_file(path)
    (v,) = report.variables
    keys = {f.key for f in v.findings}
    assert "fill" in keys
    assert v.values == 90 and not v.sampled
    assert any("north to south" in n for n in report.notes)
    assert any("0 to 360" in n for n in report.notes)


def test_check_a_file_that_cant_be_read(tmp_path):
    path = tmp_path / "bad.nc"
    path.write_text("not netcdf")
    report = FC.check_file(str(path))
    assert report.error and FC.summary(report) == "Couldn't be read"
