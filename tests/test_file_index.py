"""Open by search (core/file_index.py): the netCDF files in a folder found by
what their headers say (CMIP's global attributes, the variables' names and
long names), typed words standing for CMIP's values (monthly for mon), the
index kept between times (a file read again only when it changed) and kept
with no folder names in it."""
from __future__ import annotations

import json
import os

import numpy as np
import pytest

xr = pytest.importorskip("xarray")
pytest.importorskip("netCDF4")

from esdtools.core import file_index as FI  # noqa: E402


def _write(path, var, long_name, **attrs):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    ds = xr.Dataset({var: (("time", "lat", "lon"), np.zeros((2, 3, 4), "f4"),
                           {"long_name": long_name, "units": "K"})},
                    coords={"lat": [-1.0, 0.0, 1.0], "lon": [0.0, 1.0, 2.0, 3.0]})
    ds.attrs.update(attrs)
    ds.to_netcdf(path)


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setattr(FI, "index_dir", lambda: str(tmp_path / "cache" / "file_index"))
    root = tmp_path / "data"
    _write(str(root / "a" / "x1.nc"), "tas", "Near-Surface Air Temperature",
           variable_id="tas", frequency="mon", experiment_id="ssp585", mip_era="CMIP6",
           source_id="CESM2", table_id="Amon")
    _write(str(root / "a" / "x2.nc"), "tas", "Near-Surface Air Temperature",
           variable_id="tas", frequency="day", experiment_id="historical", mip_era="CMIP6",
           source_id="CESM2", table_id="day")
    _write(str(root / "b" / "x3.nc"), "pr", "Precipitation", variable_id="pr",
           frequency="mon", experiment_id="ssp585", mip_era="CMIP6", source_id="MIROC6")
    (root / "b" / "notes.txt").write_text("not data")
    (root / "b" / "broken.nc").write_text("not a netCDF file")
    return str(root)


def _names(hits):
    return [h.name for h in hits]


def test_found_by_what_the_files_hold(folder):
    idx = FI.build(folder)
    assert len(idx.files) == 4 and len(FI.unreadable(idx)) == 1
    assert _names(FI.search(idx, "tas monthly CMIP6 ssp585")) == ["x1.nc"]
    assert _names(FI.search(idx, "tas daily")) == ["x2.nc"]
    assert _names(FI.search(idx, "precipitation")) == ["x3.nc"]
    assert sorted(_names(FI.search(idx, "temperature"))) == ["x1.nc", "x2.nc"]
    assert _names(FI.search(idx, "ssp5 mon")) == ["x1.nc", "x3.nc"] or \
        sorted(_names(FI.search(idx, "ssp5 mon"))) == ["x1.nc", "x3.nc"], "a word's beginning"
    assert FI.search(idx, "tas MIROC6") == [], "every word must match"
    assert len(FI.search(idx, "")) == 3, "no words: every readable file"


def test_what_a_hit_says_and_the_folder_facets(folder):
    idx = FI.build(folder)
    hit = FI.search(idx, "tas monthly")[0]
    assert hit.summary() == "tas  ·  Amon  ·  mon  ·  ssp585  ·  CESM2"
    assert hit.path == os.path.join(os.path.abspath(folder), "a", "x1.nc")
    facets = FI.facets(idx)
    assert facets["variable_id"] == [("tas", 2), ("pr", 1)]


def test_the_index_is_kept_and_read_again_only_when_changed(folder, monkeypatch):
    FI.build(folder)
    with open(FI.index_file(folder), encoding="utf-8") as fh:
        text = fh.read()
    assert os.path.abspath(folder) not in text and "data" + os.sep not in text, \
        "no folder names in the index: only places relative to the folder"
    assert os.path.basename(FI.index_file(folder)) != os.path.basename(folder) + ".json"
    reads = []
    real = FI.read_header
    monkeypatch.setattr(FI, "read_header", lambda p, rel="": reads.append(rel) or real(p, rel))
    FI.build(folder)
    assert reads == [], "unchanged files come from the index, not read again"
    with open(os.path.join(folder, "a", "x1.nc"), "ab") as fh:
        fh.write(b"\0")                                   # (changed: read again)
    os.utime(os.path.join(folder, "a", "x1.nc"), (1, 1))
    FI.build(folder)
    assert reads == [os.path.join("a", "x1.nc")]
    doc = json.loads(text)
    assert doc["version"] == FI.INDEX_VERSION
