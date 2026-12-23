"""Geopotential (m²/s²) to geopotential height (m, dam) on the Pre-process
page's Units; a variable's units read from other attribute spellings (a
file converted from GRIB may have only GRIB_units)."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from esdtools.core import units as U  # noqa: E402
from esdtools.core import unit_text  # noqa: E402


def test_geopotential_to_height():
    for text in ("m**2 s**-2", "m2 s-2", "m2/s2", "m^2/s^2", "J kg-1", "J/kg"):
        assert U.recognise(text) == "m2/s2", text
    scale, offset = U.conversion("m2/s2", "m")
    assert np.isclose(scale, 1 / 9.80665) and offset == 0.0
    assert np.isclose(55000.0 * scale, 5608.5, atol=0.1), "500 hPa: about 5600 m"
    assert np.isclose(U.conversion("m2/s2", "dam")[0], 0.1 / 9.80665)
    assert {"m", "dam"} <= set(U.targets("m2/s2"))
    assert U.label("m2/s2") == "m²/s²" and "geopotential" in U.quantities()
    assert unit_text.shown("m**2 s**-2") == "m²/s²"


def test_units_from_other_attributes():
    import test_slicing as TS
    from esdtools.core import data_model as dm

    @TS.with_xr
    def run():
        t = np.array(["2000-01-01"], dtype="datetime64[ns]")
        coords = {"time": TS.DA(t, ("time",), {"axis": "T"}),
                  "lat": TS.DA(np.array([0.0, 10.0]), ("lat",), {"units": "degrees_north"}),
                  "lon": TS.DA(np.array([0.0, 10.0]), ("lon",), {"units": "degrees_east"})}
        data = {"ws": TS.DA(np.ones((1, 2, 2)), ("time", "lat", "lon"),
                            {"GRIB_units": "m s**-1", "long_name": "wind speed"}),
                "t": TS.DA(np.ones((1, 2, 2)), ("time", "lat", "lon"), {"units": "K",
                                                                           "GRIB_units": "x"})}
        ds = TS.DS({**coords, **data}) if TS.REAL else TS.fake_xr.Dataset(data, coords=coords)
        assert dm.describe_variable(ds, "ws").units == "m s**-1", "GRIB's own"
        assert dm.describe_variable(ds, "t").units == "K", "the CF name first"
    run()
