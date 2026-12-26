"""Data from the web (core/web_data.py), read for real: only with
CP_NETWORK=1 (the GitHub workflow sets it on its weekly run)."""
from __future__ import annotations

import pytest

from real_helpers import network

pytest.importorskip("xarray")
pytest.importorskip("netCDF4")
if not network():
    pytest.skip("set CP_NETWORK=1 to read data from the web", allow_module_level=True)


def _open(store, url):
    """The dataset at `url`; skipped (not failed) while the server is down: a
    DAP server error with an HTML page (e.g. 503, maintenance) is the
    server's, not ours."""
    from esdtools.core import data_model as dm
    try:
        return store.open(url)
    except dm.DataError as exc:
        if "DAP server error" in str(exc) or "503" in str(exc):
            pytest.skip(f"the server didn't answer: {exc}")
        raise


def test_listed_dataset_opens(store):
    from esdtools.core import data_model as dm
    from esdtools.core import web_data as W
    from esdtools.render import map_render as mr
    url = next(u for _g, _t, u, _a in W.DATASETS if "ersst" in u)
    link = url.replace("/dodsC/", "/fileServer/")          # a download link: turned round
    info = _open(store, dm.normalize_path(link))
    assert "sst" in info.variables
    layer = dm.LayerSpec(name="SST", path=info.path, variable="sst", time_index=0)
    (d,), problems = mr.prepare_layers([layer], store)
    assert not problems, problems
    assert d.z.ndim == 2 and d.z.size > 1000


@pytest.mark.parametrize("entry", __import__("esdtools.core.web_data",
                                             fromlist=["DATASETS"]).DATASETS,
                         ids=lambda e: e[2].rsplit("/", 1)[-1])
def test_every_listed_address_answers(entry, store):
    info = _open(store, entry[2])
    assert info.variables, entry[2]
