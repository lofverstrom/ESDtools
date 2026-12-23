"""ESD.map(region=...) zooms to the region (as the Map tab's Jump to region);
ESD.layer() says when a Pre-process setting's name isn't one."""
import os
import sys
import warnings

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

import esdtools as ESD  # noqa: E402


def test_region_fits_the_view():
    plain = ESD.map("LambertConformal")
    m = ESD.map("LambertConformal", region="North America")
    assert m["region"] == "North America" and m["zoom"] > 1.0
    assert m["params"]["central_longitude"] != plain["params"]["central_longitude"]
    # a view given too is used as given
    assert ESD.map("LambertConformal", region="North America", zoom=1.5)["zoom"] == 1.5
    assert ESD.map("Robinson")["zoom"] == 1.0 and ESD.map("Robinson")["region"] is None


def test_unknown_region_is_an_error():
    with pytest.raises(ValueError, match="no region named"):
        ESD.map("Robinson", region="Atlantis")


def test_misspelled_processing_is_warned():
    with warnings.catch_warnings(record=True) as seen:
        warnings.simplefilter("always")
        ESD.layer("x.nc", "tas", processing={"units_to": "degC"})
        ESD.layer("x.nc", "tas", processing={"unit_to": "degC"})
    assert len(seen) == 1 and "'units_to'" in str(seen[0].message)
