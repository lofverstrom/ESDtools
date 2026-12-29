"""core/web_data.py: THREDDS links turned into OPeNDAP addresses, the listed
datasets; and data_model._in_pieces: big files and web data read in pieces
with dask (a stand-in dask and dataset here)."""
from __future__ import annotations

import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))

from esdtools.core import data_model as dm  # noqa: E402

from esdtools.core import opening
from esdtools.core import web_data as W  # noqa: E402

BASE = "https://psl.noaa.gov/thredds"
DODS = BASE + "/dodsC/Datasets/noaa.ersst.v5/sst.mnmean.nc"


def test_links_become_opendap():
    for link in (DODS, DODS + ".html", DODS + ".dds",
                 BASE + "/fileServer/Datasets/noaa.ersst.v5/sst.mnmean.nc",
                 BASE + "/ncss/grid/Datasets/noaa.ersst.v5/sst.mnmean.nc/dataset.html",
                 BASE + "/catalog/Datasets/noaa.ersst.v5/catalog.html?dataset="
                        "Datasets/noaa.ersst.v5/sst.mnmean.nc"):
        assert W.web_address(link) == DODS, (link, W.web_address(link))
    assert W.web_address("https://example.org/data/x.nc") == "https://example.org/data/x.nc"
    assert W.web_address("/home/me/x.nc") == "/home/me/x.nc"
    assert dm.normalize_path("  " + DODS + ".html ") == DODS
    assert W.is_web(DODS) and W.is_web("dap4://x/y") and not W.is_web("/tmp/x.nc")


def test_listed_datasets():
    assert len(W.DATASETS) >= 6
    for group, title, url, about in W.DATASETS:
        assert url.startswith(W.PSL) and url.endswith(".nc") and title and about, url
        assert W.web_address(url) == url
    assert "dodsC" in W.problem_hint("") or "netCDF4" in W.problem_hint("")


class _DS:
    """A stand-in dataset: its time size, and chunk() noting what it was asked."""

    def __init__(self, n=100, chunked=False):
        self.sizes = {"time": n, "lat": 2}
        self.dims = self.sizes
        self.variables = {"time": types.SimpleNamespace(dtype="datetime64[ns]")}
        self.data_vars = {"t": types.SimpleNamespace(chunks=((24,),) if chunked else None)}
        self.asked = None

    def chunk(self, spec):
        out = _DS(self.sizes["time"], chunked=True)
        out.asked = spec
        return out


def test_in_pieces(tmp_path):
    big = tmp_path / "big.nc"
    big.write_bytes(b"x" * 2000)
    small = tmp_path / "small.nc"
    small.write_bytes(b"x" * 10)
    before = (opening.BIG_FILE_BYTES, opening.IN_PIECES, sys.modules.get("dask"))
    sys.modules["dask"] = types.ModuleType("dask")
    opening.BIG_FILE_BYTES = 1000
    try:
        got = dm._in_pieces(_DS(), [str(big)], str(big))
        assert got.asked == {"time": dm.PIECE_STEPS} and dm.in_pieces(got)
        assert dm._in_pieces(_DS(), [str(small)], str(small)).asked is None
        assert dm._in_pieces(_DS(), [], DODS).asked == {"time": dm.PIECE_STEPS}   # the web
        assert dm._in_pieces(_DS(n=10), [], DODS).asked is None        # fewer steps than a piece
        already = _DS(chunked=True)
        assert dm._in_pieces(already, [str(big)], str(big)) is already
        opening.IN_PIECES = False
        assert dm._in_pieces(_DS(), [str(big)], str(big)).asked is None
        opening.IN_PIECES = True
        del sys.modules["dask"]
        sys.modules["dask"] = None                                      # not installed
        assert dm._in_pieces(_DS(), [str(big)], str(big)).asked is None
    finally:
        opening.BIG_FILE_BYTES, opening.IN_PIECES = before[0], before[1]
        if before[2] is None:
            sys.modules.pop("dask", None)
        else:
            sys.modules["dask"] = before[2]
