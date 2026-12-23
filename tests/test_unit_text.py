"""Units shown tidied (core/unit_text.py): file-style units as people write
them; anything not fully recognised shown exactly as written."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.core import unit_text as UT  # noqa: E402

CASES = {
    "m s-1": "m/s", "m s^-1": "m/s", "m s**-1": "m/s", "m.s-1": "m/s", "m*s-1": "m/s",
    "W m-2": "W/m²", "m2 s-1": "m²/s", "m s-2": "m/s²", "kg kg-1": "kg/kg",
    "g kg-1": "g/kg", "Pa s-1": "Pa/s", "degC s-1": "°C/s",
    "kg m-2 s-1": "kg m⁻² s⁻¹", "J kg-1 K-1": "J kg⁻¹ K⁻¹", "s-1": "s⁻¹",
    "W m^-2 sr^-1 um^-1": "W m⁻² sr⁻¹ µm⁻¹",
    "degC": "°C", "deg_C": "°C", "degrees Celsius": "°C", "degK": "K",
    "degrees_north": "°N", "degrees_east": "°E", "degree_N": "°N", "1": "",
    "K": "K", "m": "m", "hPa": "hPa", "%": "%",
}
UNCHANGED = ("mm/day", "10^-6 s-1", "CO2", "fraction", "kg m-2 (per month)", "",
             "m s-1 foo", "1e-3 kg")


def test_tidied():
    for raw, want in CASES.items():
        assert UT.tidy(raw) == want, (raw, UT.tidy(raw), want)


def test_not_understood_is_as_written():
    for raw in UNCHANGED:
        assert UT.tidy(raw) == raw, (raw, UT.tidy(raw))


def test_switch_and_labels():
    from esdtools.render import layer_data as LD
    try:
        UT.ENABLED = True
        assert UT.shown("m s-1") == "m/s"
        assert LD._labelled("Wind", "m s-1") == "Wind (m/s)", "parentheses by default"
        assert LD._labelled("Fraction", "1") == "Fraction", "no units: no brackets"
        UT.ENABLED = False
        assert UT.shown("m s-1") == "m s-1"
        assert LD._labelled("Wind", "m s-1") == "Wind (m s-1)"
        UT.BRACKETS = "brackets"                     # Settings > Units in > Brackets
        assert LD._labelled("Wind", "m s-1") == "Wind [m s-1]"
        assert UT.wrapped("K") == "[K]" and UT.wrapped("") == ""
    finally:
        UT.ENABLED = True
        UT.BRACKETS = "parens"
    # The name back from a label, whichever brackets (the data export's long_name).
    assert UT.without_units("Wind (m/s)", "m s-1") == "Wind"
    assert UT.without_units("Wind [m s-1]", "m s-1") == "Wind"
    assert UT.without_units("Speed (fast)", "") == "Speed (fast)"
    assert UT.shown(None) == ""
