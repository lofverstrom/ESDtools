"""Alt text for the figure (core/alt_text.py): a short description from what
the figure shows (what, when, the extremes and where, the area mean, the
other layers), a long one, place names, and the alt text in saved files."""
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
sys.path.insert(0, HERE)

from esdtools.core import alt_text as A  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402


def _anomaly_layer():
    lon = np.arange(-179.0, 180.0, 2.0)
    lat = np.arange(-89.0, 90.0, 2.0)
    z = np.zeros((lat.size, lon.size)) + 0.5
    z[np.argmin(abs(lat - 65)), np.argmin(abs(lon - 101))] = 6.2      # Siberia
    z[np.argmin(abs(lat - 57)), np.argmin(abs(lon - 55 + 110))] = -3.1   # (-55): Labrador Sea
    return mr.LayerData(0, "filled", "T", lon, lat, z=z, units="K",
                        long_name="near-surface air temperature", variable="tas",
                        when="2023-01-15", done="in K, anomaly from the monthly climatology",
                        settings=mr.settings_for("filled", {}))


def _no_land_outline():
    A._LAND["geom"] = None                     # boxes only, as without Cartopy's data


def test_place_names():
    _no_land_outline()
    assert A.place_name(101, 65) == "over Siberia"
    assert A.place_name(-55, 57) == "over the Labrador Sea"
    assert A.place_name(-150, 0) == "over the eastern tropical Pacific"
    saved = list(A.PLACES)
    A.PLACES[:] = []
    try:
        assert A.place_name(-150.4, 0.2) == "near 0°, 150°W"
    finally:
        A.PLACES[:] = saved
    assert A.place_name(190, 58) == "over the Bering Sea", "past 180°"
    assert A.place_name(-170, 58) == "over the Bering Sea"


def test_short_alt_text():
    _no_land_outline()
    d = _anomaly_layer()
    spec = dm.LayerSpec(name="T", path="/data/tas.nc", variable="tas")
    text = A.alt_text([d], [spec])
    assert text.startswith("Map of near-surface air temperature, anomaly from the monthly "
                           "climatology, 2023-01-15."), text
    assert "Warmest over Siberia (+6.2 K)" in text, text
    assert "coldest over the Labrador Sea (−3.1 K)" in text, text
    assert "area mean +0.5" in text, text
    assert "in K" not in text, "the units come with the values"
    assert len(text) <= A.ALT_GOOD, (len(text), text)
    # Only the view's part: the Siberian peak outside it.
    box = (-80.0, 0.0, 20.0, 70.0)
    text = A.alt_text([d], [spec], box=box)
    assert "Siberia" not in text and "Labrador Sea" in text, text


def test_other_layers_and_long_description():
    _no_land_outline()
    d = _anomaly_layer()
    lines = mr.LayerData(1, "contour", "P", d.lon, d.lat, z=np.full(d.z.shape, 1010.0),
                         units="hPa", long_name="sea-level pressure", variable="psl",
                         settings=mr.settings_for("contour", {}))
    specs = [dm.LayerSpec(name="T", path="/data/tas.nc", variable="tas"),
             dm.LayerSpec(name="P", path="/data/psl.nc", variable="psl")]
    short = A.alt_text([d, lines], specs)
    assert "Contours show sea-level pressure." in short, short
    long = A.long_description([d, lines], specs)
    assert "Values range from −3.1 to +6.2 K." in long, long
    assert "(65°N, 101°E)" in long and "(57°N, 55°W)" in long, long
    assert "Contours show sea-level pressure, from 1,010 to 1,010 hPa." in long, long
    assert "area-weighted mean over the whole field is +0.5 K" in long, long


def test_words_for_precipitation_and_wind():
    _no_land_outline()
    d = _anomaly_layer()
    d.units, d.variable, d.long_name, d.done = "mm/day", "pr", "precipitation", ""
    d.z = np.abs(d.z)
    text = A.alt_text([d], [dm.LayerSpec(name="P", path="/d/pr.nc", variable="pr")])
    assert "Wettest over Siberia" in text and "driest" in text, text
    assert "+6.2" not in text, "not an anomaly: no sign"


def test_metadata_for_formats():
    assert A.metadata_for("png", "x") == {"Description": "x"}
    assert A.metadata_for(".svg", "x") == {"Description": "x"}
    assert A.metadata_for("pdf", "x") == {"Subject": "x"}
    assert A.metadata_for("jpg", "x") == {} and A.metadata_for("png", "") == {}


def test_saved_png_carries_the_alt_text(tmp_path):
    import test_speed as TS
    from PIL import Image

    @TS.with_fakes
    def go():
        path = str(tmp_path / "fig.png")
        mr.save(path, TS.STATE, TS._layers(), 7.0, 4.2, 100,
                {"thin": False, "alt_text": "Map of T; warmest over Siberia."})
        assert Image.open(path).info.get("Description") == "Map of T; warmest over Siberia."
    go()
