"""
unit_text.py

Units as they are shown: the way a file writes them (CF and UDUNITS style,
"m s-1", "W m-2", "degC") turned into the way people write them ("m/s",
"W/m²", "°C"). Only for showing: the data, the file and the units that
Pre-process converts from are never changed. No Qt.

    shown(text)     the units to show (the text itself when tidying is off,
                    or when it isn't fully understood)
    labelled(n, u)  "name (units)" (or "name [units]": BRACKETS)
    tidy(text)      the tidy form, whatever ENABLED says
    ENABLED         Settings > Tidy units (the window sets it at the start)

Conservative: a string is tidied only when every part of it is a known unit
symbol with an optional whole-number power ("m", "s-1", "m^2", "m**2",
"kg"), or a whole known spelling ("degC", "degrees_north", "1"). Anything
else (a "/" already, numbers, brackets, words) is shown exactly as written.

    m s-1        -> m/s           W m-2       -> W/m²
    kg m-2 s-1   -> kg m⁻² s⁻¹    s-1         -> s⁻¹
    m2 s-1       -> m²/s          degC        -> °C
    degrees_north-> °N            1           -> (nothing: no units)

At most one "/" (m/s, W/m²): with two or more powers below, all of them are
written as negative powers (kg m⁻² s⁻¹), which reads unambiguously, as the
SI brochure recommends (BIPM, The International System of Units, 9th ed.,
section 5.4.6: https://www.bipm.org/en/publications/si-brochure). The
symbols and spellings recognised are UDUNITS-2's common ones
(https://docs.unidata.ucar.edu/udunits/current/).
"""
from __future__ import annotations

import re
from typing import List, Optional, Tuple

#: Settings > Tidy units. The window sets it from the preferences.
ENABLED = True
#: Settings > Units in: "parens" (m/s) or "brackets" [m/s] after a name. The
#: window sets it from the preferences.
BRACKETS = "parens"


def wrapped(units: str) -> str:
    """The units (as given) in parentheses, or in square brackets as set
    (Settings > Units in); "" for none."""
    if not units:
        return ""
    return f"[{units}]" if BRACKETS == "brackets" else f"({units})"


def labelled(name: str, units: str) -> str:
    """"Name (units)", the units as shown (tidied, in the brackets set)."""
    u = shown(units)
    return f"{name} {wrapped(u)}" if u else name


def without_units(label: str, units: str) -> str:
    """The name from a labelled() label: its units taken off the end, in
    either kind of brackets, tidied or not."""
    label = str(label or "")
    for u in dict.fromkeys(x for x in (shown(units), tidy(units) if units else "",
                                       str(units or "")) if x):
        for tail in (f" ({u})", f" [{u}]"):
            if label.endswith(tail):
                return label[:-len(tail)]
    return label

#: Whole spellings (lower case, without spaces) and how they are shown.
WHOLE = {
    "degc": "°C", "deg_c": "°C", "degreescelsius": "°C", "degreecelsius": "°C", "degreec": "°C", "degreesc": "°C", "degree_c": "°C",
    "degrees_c": "°C", "degree_celsius": "°C", "degrees_celsius": "°C", "celsius": "°C",
    "°c": "°C",
    "degk": "K", "deg_k": "K", "degree_k": "K", "degrees_k": "K", "degreek": "K",
    "degreesk": "K", "kelvin": "K",
    "degf": "°F", "deg_f": "°F", "degree_f": "°F", "degrees_f": "°F", "fahrenheit": "°F",
    "degrees_north": "°N", "degree_north": "°N", "degrees_n": "°N", "degree_n": "°N",
    "degreesn": "°N", "degreen": "°N",
    "degrees_south": "°S", "degree_south": "°S", "degrees_s": "°S", "degree_s": "°S",
    "degrees_east": "°E", "degree_east": "°E", "degrees_e": "°E", "degree_e": "°E",
    "degreese": "°E", "degreee": "°E",
    "degrees_west": "°W", "degree_west": "°W", "degrees_w": "°W", "degree_w": "°W",
    "degrees": "°", "degree": "°", "deg": "°",
    "1": "", "-": "", "none": "", "dimensionless": "", "unitless": "",
    "percent": "%",
    # (POP's MOC and transports: "Sverdrups")
    "sverdrup": "Sv", "sverdrups": "Sv",
}

#: Symbols a part of a product may be (with a power), as they are shown.
SYMBOLS = {s: s for s in (
    "m", "km", "cm", "mm", "um", "nm", "s", "ms", "min", "h", "hr", "d", "day", "days",
    "yr", "year", "years", "a", "kg", "g", "mg", "t", "K", "W", "kW", "MW", "GW", "TW",
    "J", "kJ", "MJ", "GJ", "N", "Pa", "hPa", "kPa", "MPa", "mb", "mbar", "bar", "Sv",
    "mol", "mmol", "umol", "L", "l", "Hz", "V", "A", "rad", "sr", "ppm", "ppb", "ppt",
    "psu", "dB", "gpm", "month", "months", "W", "%",
)}
SYMBOLS.update({"um": "µm", "umol": "µmol", "degC": "°C", "deg_C": "°C", "degK": "K",
                "sec": "s"})

_SUPER = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")
#: A part: a symbol and an optional power (m, m2, m-2, m^2, m^-2, m**2, m**-2).
_PART = re.compile(r"^([A-Za-z%_]+?)(?:(?:\^|\*\*)?([+-]?\d+))?$")


def _parts(text: str) -> Optional[List[Tuple[str, int]]]:
    """(shown symbol, power) of each part of a product, or None when a part
    isn't a known symbol with a whole-number power."""
    # Parts are joined by spaces, "." or "·" or "*" (not "**", a power).
    tokens = [t for t in re.split(r"(?:\s|\.|·|(?<!\*)\*(?!\*))+", text.strip()) if t]
    out = []
    for tok in tokens:
        m = _PART.match(tok)
        if not m:
            return None
        sym, power = m.group(1), m.group(2)
        if sym not in SYMBOLS:
            return None
        n = int(power) if power is not None else 1
        if n == 0:
            return None
        out.append((SYMBOLS[sym], n))
    return out or None


def _power(sym: str, n: int) -> str:
    return sym if n == 1 else sym + str(n).translate(_SUPER)


def tidy(text: str) -> str:
    """The tidy form of `text` (see the module); `text` itself when it
    isn't fully understood."""
    if text is None:
        return ""
    raw = str(text)
    key = re.sub(r"\s+", "", raw).lower()
    if key in WHOLE:
        return WHOLE[key]
    if "/" in raw or not raw.strip():
        return raw
    parts = _parts(raw)
    if parts is None:
        return raw
    up = [(s, n) for s, n in parts if n > 0]
    down = [(s, n) for s, n in parts if n < 0]
    if len(down) == 1 and up:
        s, n = down[0]
        return " ".join(_power(a, b) for a, b in up) + "/" + _power(s, -n)
    return " ".join(_power(a, b) for a, b in up + down)


def shown(text: str) -> str:
    """The units as shown: tidied, unless Settings > Tidy units is off."""
    if text is None:
        return ""
    return tidy(text) if ENABLED else str(text)
