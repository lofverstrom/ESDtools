"""
alt_text.py

Alt text for the figure on the Plot page (Export ▾ › Alt text for the
figure…): a short accessible description, worked out from what the figure
shows, for a reader who can't see it, e.g.

    Map of near-surface air temperature, anomaly from the monthly
    climatology, 2023-01-15. Warmest over Siberia (+6.2 °C), coldest over
    the Labrador Sea (−3.1 °C); area mean +0.8 °C.

and a longer description (every layer, where the extremes are by latitude
and longitude, the range, the dots, the projection and the data's source).
No Qt.

    alt_text(layers, specs, store, state=None, box=None, mean=None) -> str
    long_description(layers, specs, store, state=None, box=None, mean=None) -> str
    place_name(lon, lat) -> str          "over Siberia", or "near 62°N, 105°E"

What alt text should say follows the common guidance for complex images:
say what kind of figure it is and what it shows, then the main point (the
pattern, its extremes), briefly; put the detail in a longer description
(Diagram Center, "Image Description Guidelines",
http://diagramcenter.org/table-of-contents-2.html; W3C WAI, "Complex
Images", https://www.w3.org/WAI/tutorials/images/complex/). Many journals
ask for about 250 characters or fewer; ALT_GOOD is that length.

Places: the extremes are named by the smallest of a list of broad land and
ocean areas (PLACES, boxes for words only, not official limits) that holds
them; land or ocean is told apart by Natural Earth's 110 m land outline when
Cartopy already has it on disk (nothing is downloaded), else by the
smallest box. Outside every box, by latitude and longitude.
"""
from __future__ import annotations

import os
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

#: Alt text this long or shorter suits most journals' forms.
ALT_GOOD = 250

#: Broad areas for naming where something is: (words, (lon0, lon1, lat0, lat1),
#: "land" or "ocean"). Longitudes -180..180, or a box past 180 across the date line.
PLACES: List[Tuple[str, Tuple[float, float, float, float], str]] = [
    # Land
    ("Siberia", (60, 180, 50, 78), "land"),
    ("Central Asia", (46, 87, 35, 55), "land"),
    ("the Tibetan Plateau", (73, 104, 27, 40), "land"),
    ("India", (68, 90, 6, 30), "land"),
    ("eastern China", (100, 125, 20, 45), "land"),
    ("Mongolia", (88, 120, 41, 52), "land"),
    ("Japan", (129, 146, 30, 46), "land"),
    ("Southeast Asia", (92, 110, 5, 28), "land"),
    ("the Maritime Continent", (95, 150, -11, 8), "land"),
    ("the Middle East", (34, 63, 12, 38), "land"),
    ("Turkey", (26, 45, 36, 42), "land"),
    ("southwest Asia", (44, 77, 24, 40), "land"),
    ("the Caucasus", (38, 50, 39, 44), "land"),
    ("western Russia", (30, 60, 50, 70), "land"),
    ("the Sahara", (-17, 35, 18, 33), "land"),
    ("the Sahel", (-17, 38, 10, 18), "land"),
    ("Central Africa", (8, 32, -10, 10), "land"),
    ("East Africa", (32, 52, -12, 15), "land"),
    ("southern Africa", (10, 41, -35, -10), "land"),
    ("Scandinavia", (4, 32, 55, 72), "land"),
    ("western Europe", (-11, 15, 36, 60), "land"),
    ("eastern Europe", (15, 45, 42, 60), "land"),
    ("Alaska", (-168, -141, 55, 72), "land"),
    ("the Canadian Arctic", (-125, -60, 66, 84), "land"),
    ("Canada", (-141, -52, 49, 75), "land"),
    ("the United States", (-125, -67, 25, 49), "land"),
    ("Mexico", (-118, -86, 14, 32), "land"),
    ("Central America", (-92, -77, 7, 18), "land"),
    ("the Amazon", (-75, -45, -15, 5), "land"),
    ("Patagonia", (-76, -63, -56, -38), "land"),
    ("South America", (-82, -34, -56, 13), "land"),
    ("Australia", (112, 155, -44, -10), "land"),
    ("Greenland", (-74, -11, 59, 84), "land"),
    ("Antarctica", (-180, 180, -90, -63), "land"),
    # Ocean
    ("the Labrador Sea", (-66, -43, 50, 66), "ocean"),
    ("Hudson Bay", (-95, -77, 51, 64), "ocean"),
    ("the Gulf of Mexico", (-98, -80, 18, 31), "ocean"),
    ("the Caribbean", (-88, -60, 9, 22), "ocean"),
    ("the Mediterranean", (-6, 36, 30, 46), "ocean"),
    ("the Black Sea", (27, 42, 40, 47), "ocean"),
    ("the Caspian Sea", (46, 55, 36, 47), "ocean"),
    ("the Nordic Seas", (-25, 20, 60, 80), "ocean"),
    ("the Barents and Kara Seas", (20, 90, 68, 82), "ocean"),
    ("the Bering Sea", (162, 203, 52, 66), "ocean"),
    ("the Sea of Okhotsk", (135, 160, 44, 62), "ocean"),
    ("the Bay of Bengal", (80, 100, 5, 23), "ocean"),
    ("the Great Australian Bight", (115, 150, -50, -31), "ocean"),
    ("the Tasman Sea", (150, 172, -47, -28), "ocean"),
    ("the Arabian Sea", (50, 77, 5, 25), "ocean"),
    ("the Arctic Ocean", (-180, 180, 70, 90), "ocean"),
    ("the North Atlantic", (-80, 0, 20, 65), "ocean"),
    ("the tropical Atlantic", (-60, 15, -20, 20), "ocean"),
    ("the South Atlantic", (-65, 20, -60, -20), "ocean"),
    ("the North Pacific", (120, 260, 20, 65), "ocean"),
    ("the western tropical Pacific", (120, 180, -20, 20), "ocean"),
    ("the eastern tropical Pacific", (180, 285, -20, 20), "ocean"),
    ("the South Pacific", (150, 290, -60, -20), "ocean"),
    ("the Indian Ocean", (20, 120, -50, 25), "ocean"),
    ("the Southern Ocean", (-180, 180, -75, -50), "ocean"),
]

#: Words for the top and bottom of a field, by what it is.
_EXTREME_WORDS = {"temperature": ("warmest", "coldest"),
                  "precipitation": ("wettest", "driest")}
_KIND_WORDS = {"filled": "Colors", "gridded": "Colors", "contour": "Contours",
               "vector": "Arrows", "line": "The line"}


# ---------------------------------------------------------------------------
# Places
# ---------------------------------------------------------------------------
_LAND: Dict[str, Any] = {}


def _land_geometry():
    """Natural Earth's 110 m land, as a prepared shapely geometry, when
    Cartopy has it on disk already; else None (nothing is downloaded)."""
    if "geom" in _LAND:
        return _LAND["geom"]
    _LAND["geom"] = None
    try:
        import cartopy
        from shapely.ops import unary_union
        from shapely.prepared import prep
        from cartopy.io import shapereader
        rel = os.path.join("shapefiles", "natural_earth", "physical", "ne_110m_land.shp")
        for key in ("pre_existing_data_dir", "data_dir"):
            folder = cartopy.config.get(key) or ""
            path = os.path.join(folder, rel)
            if folder and os.path.exists(path):
                geoms = list(shapereader.Reader(path).geometries())
                _LAND["geom"] = prep(unary_union(geoms))
                break
    except Exception:                          # noqa: BLE001 - no outline: boxes only
        _LAND["geom"] = None
    return _LAND["geom"]


def on_land(lon: float, lat: float) -> Optional[bool]:
    """True on land, False at sea, None when that can't be told."""
    geom = _land_geometry()
    if geom is None:
        return None
    try:
        from shapely.geometry import Point
        lon = (float(lon) + 180.0) % 360.0 - 180.0
        return bool(geom.contains(Point(lon, float(lat))))
    except Exception:                          # noqa: BLE001
        return None


def _inside(lon: float, lat: float, box) -> bool:
    lon0, lon1, lat0, lat1 = box
    if not lat0 <= lat <= lat1:
        return False
    if lon1 - lon0 >= 360.0:
        return True
    return (lon - lon0) % 360.0 <= (lon1 - lon0)


def _size(box) -> float:
    lon0, lon1, lat0, lat1 = box
    return (lon1 - lon0) * (np.sin(np.deg2rad(lat1)) - np.sin(np.deg2rad(lat0)))


def coords_text(lon: float, lat: float) -> str:
    """'62°N, 105°E' (whole degrees)."""
    from esdtools.core.regions import lat_text, lon_text
    return f"{lat_text(round(float(lat)))}, {lon_text(round(float(lon)))}"


def place_name(lon: float, lat: float) -> str:
    """'over Siberia' (the smallest area of PLACES holding the point, of the
    right kind when land and sea can be told apart), or 'near 62°N, 105°E'."""
    lon, lat = float(lon), float(lat)
    land = on_land(lon, lat)
    found = [(name, box, kind) for name, box, kind in PLACES if _inside(lon, lat, box)]
    if land is not None:
        found = [f for f in found if f[2] == ("land" if land else "ocean")]
    if not found:
        return f"near {coords_text(lon, lat)}"
    name = min(found, key=lambda f: _size(f[1]))[0]
    return f"over {name}"


# ---------------------------------------------------------------------------
# A layer in words
# ---------------------------------------------------------------------------
def _num(v: float, signed: bool) -> str:
    """A value with sensible digits; signed (+1.2, −3.4) for an anomaly."""
    v = float(v)
    a = abs(v)
    text = (f"{a:,.0f}" if a >= 1000 else f"{a:.3g}" if a < 1 else f"{a:.1f}"
            if a < 100 else f"{a:.0f}")
    if v < 0:
        return "−" + text
    return ("+" if signed and v > 0 else "") + text


def _units(d) -> str:
    from esdtools.core.unit_text import shown
    u = shown(getattr(d, "units", "") or "")
    return f" {u}" if u else ""


def _quantity(d) -> str:
    from esdtools.core import units as U
    if U.looks_like_precipitation(getattr(d, "variable", "") or "",
                                  getattr(d, "long_name", "") or ""):
        return "precipitation"
    key = U.recognise(getattr(d, "units", "") or "")
    unit = U.UNITS.get(key) if key else None
    return unit.quantity if unit is not None else ""


def _what(d, spec) -> str:
    """'near-surface air temperature, anomaly from the monthly climatology'."""
    what = (getattr(d, "long_name", "") or getattr(d, "variable", "")
            or getattr(spec, "variable", "") or "the data")
    done = getattr(d, "done", "") or ""
    # "in degC" says nothing a reader needs here: the units come with the values.
    done = ", ".join(p for p in (x.strip() for x in done.split(","))
                     if p and not re.match(r"^in \S+$", p))
    return what + (f", {done}" if done else "")


def _figure_kind(d, spec) -> str:
    view = getattr(d, "view", "map")
    if view == "line":
        return "Line graph"
    if view == "section":
        return "Hovmöller diagram" if getattr(spec, "view", "") == "hovmoller" \
            else "Cross-section"
    return "Map"


def _field(d, box) -> Optional[Tuple[np.ndarray, np.ndarray, np.ndarray]]:
    """(values, lon, lat) of the points shown (finite, inside `box`)."""
    whole = getattr(d, "whole", d)
    if getattr(d, "kind", "") == "vector":
        u, v = getattr(whole, "u", None), getattr(whole, "v", None)
        if u is None or v is None:
            return None
        z = np.hypot(np.asarray(u, float), np.asarray(v, float))
    else:
        if getattr(whole, "z", None) is None:
            return None
        z = np.ma.filled(np.ma.asarray(whole.z, dtype=float), np.nan)
    lon, lat = np.asarray(whole.lon, float), np.asarray(whole.lat, float)
    if lon.ndim == 1 and lat.ndim == 1 and z.ndim == 2 and (lat.size, lon.size) == z.shape:
        LON, LAT = np.meshgrid(lon, lat)
    else:
        try:
            LON, LAT = np.broadcast_to(lon, z.shape), np.broadcast_to(lat, z.shape)
        except ValueError:
            return None
    ok = np.isfinite(z)
    if box is not None and getattr(d, "view", "map") == "map":
        from esdtools.core.area_mean import in_box
        ok &= in_box(LON, LAT, box)
    if not ok.any():
        return None
    return z[ok], LON[ok], LAT[ok]


def _extremes(d, box) -> Optional[Dict[str, Any]]:
    """The highest and lowest value shown and where: {"hi", "lo", "hi_at",
    "lo_at" ((lon, lat)), "signed", "words" (high, low)}."""
    got = _field(d, box)
    if got is None:
        return None
    z, lon, lat = got
    i, j = int(np.argmax(z)), int(np.argmin(z))
    kind = getattr(d, "kind", "")
    words = _EXTREME_WORDS.get(_quantity(d), ("highest", "lowest"))
    if kind == "vector":
        words = ("strongest", "weakest")
    return {"hi": float(z[i]), "lo": float(z[j]), "hi_at": (float(lon[i]), float(lat[i])),
            "lo_at": (float(lon[j]), float(lat[j])),
            "signed": bool(z[j] < 0 < z[i]), "words": words}


def _main_layer(layers: Sequence[Any]):
    """The layer the figure is about: the top shaded one, else the top one."""
    shown = [d for d in layers if (getattr(d, "settings", {}) or {}).get("visible", True)
             is not False]
    for kinds in (("filled", "gridded"), ("contour",), ("vector",), ("line",)):
        for d in reversed(shown):
            if getattr(d, "kind", "") in kinds:
                return d
    return shown[-1] if shown else None


def _spec_of(d, specs):
    i = getattr(d, "index", -1)
    return specs[i] if 0 <= i < len(specs) else None


def _mean(layers, box, mean):
    if mean is not None:
        return mean
    try:
        from esdtools.core import area_mean
        return area_mean.map_mean(layers, box)
    except Exception:                          # noqa: BLE001 - said without it
        return None


def _other_layers(layers, main, specs) -> List[str]:
    out = []
    for d in reversed(list(layers)):
        if d is main or (getattr(d, "settings", {}) or {}).get("visible", True) is False:
            continue
        role = _KIND_WORDS.get(getattr(d, "kind", ""), "A layer")
        verb = "shows" if role in ("The line", "A layer") else "show"
        out.append(f"{role} {verb} {_what(d, _spec_of(d, specs))}.")
    return out


def _sig_words(d, m) -> str:
    """'significant at 95 %' (or 'not significant at 95 %')."""
    sig = getattr(d, "sig", None)
    alpha = getattr(sig, "alpha", None)
    words = "significant" + (f" at {int(round((1.0 - alpha) * 100))} %"
                             if isinstance(alpha, (int, float)) else "")
    marked_not = (getattr(d, "settings", {}) or {}).get("sig_mark") == "not"
    return ("not " if marked_not else "") + words


def _sentence(text: str) -> str:
    text = text.strip()
    if not text:
        return ""
    return text[0].upper() + text[1:] + ("" if text.endswith((".", "?", "!")) else ".")


# ---------------------------------------------------------------------------
# The texts
# ---------------------------------------------------------------------------
def alt_text(layers: Sequence[Any], specs: Sequence[Any], store=None,
             state: Optional[Dict[str, Any]] = None, box=None, mean=None) -> str:
    """The short alt text (see the module); `box` the view's (lon0, lon1,
    lat0, lat1) or None; `mean` the area mean already worked out (AreaMean)."""
    main = _main_layer(layers)
    if main is None:
        return "An empty map."
    spec = _spec_of(main, specs)
    head = f"{_figure_kind(main, spec)} of {_what(main, spec)}"
    when = getattr(main, "when", "") or ""
    parts = [_sentence(head + (f", {when}" if when else ""))]
    ex = _extremes(main, box)
    u = _units(main)
    bits = []
    if ex is not None:
        hi_w, lo_w = ex["words"]
        if getattr(main, "view", "map") == "map":
            bits.append(f"{hi_w} {place_name(*ex['hi_at'])} ({_num(ex['hi'], ex['signed'])}{u}), "
                        f"{lo_w} {place_name(*ex['lo_at'])} ({_num(ex['lo'], ex['signed'])}{u})")
        else:
            bits.append(f"values from {_num(ex['lo'], ex['signed'])} to "
                        f"{_num(ex['hi'], ex['signed'])}{u}")
    m = _mean(layers, box, mean) if getattr(main, "view", "map") == "map" else None
    if m is not None and getattr(m, "index", -2) == getattr(main, "index", -1):
        bits.append(f"area mean {_num(m.value, ex['signed'] if ex else False)}{u}")
        if m.sig_fraction is not None:
            bits.append(f"dots ({_sig_words(main, m)}) on {100.0 * m.sig_fraction:.0f} % "
                        "of the area")
    if bits:
        parts.append(_sentence("; ".join(bits)))
    parts += _other_layers(layers, main, specs)
    return " ".join(p for p in parts if p)


def long_description(layers: Sequence[Any], specs: Sequence[Any], store=None,
                     state: Optional[Dict[str, Any]] = None, box=None, mean=None) -> str:
    """A fuller description: the alt text's points with where by latitude and
    longitude, the range of each layer, the dots, the view, the projection and
    the data's source (the figure's caption sentences)."""
    from esdtools.core import caption
    main = _main_layer(layers)
    if main is None:
        return "An empty map."
    spec = _spec_of(main, specs)
    kind = _figure_kind(main, spec)
    proj = caption.projection_label(state) if kind == "Map" and state else ""
    where = "" if box is None else f", showing {_box_words(box)}"
    head = f"{kind}{f' ({proj} projection)' if proj else ''}{where}"
    when = getattr(main, "when", "") or ""
    parts = [_sentence(f"{head} of {_what(main, spec)}" + (f", {when}" if when else ""))]
    ex = _extremes(main, box)
    u = _units(main)
    if ex is not None:
        hi_w, lo_w = ex["words"]
        parts.append(_sentence(f"Values range from {_num(ex['lo'], ex['signed'])} to "
                               f"{_num(ex['hi'], ex['signed'])}{u}"))
        if kind == "Map":
            parts.append(_sentence(
                f"The {hi_w} is {place_name(*ex['hi_at'])} ({coords_text(*ex['hi_at'])}), "
                f"the {lo_w} {place_name(*ex['lo_at'])} ({coords_text(*ex['lo_at'])})"))
    m = _mean(layers, box, mean) if kind == "Map" else None
    if m is not None and getattr(m, "index", -2) == getattr(main, "index", -1):
        parts.append(_sentence(f"The area-weighted mean over {m.region} is "
                               f"{_num(m.value, ex['signed'] if ex else False)}{u}"))
        if m.sig_fraction is not None:
            parts.append(_sentence(f"Dots mark where it is {_sig_words(main, m)}: "
                                   f"{100.0 * m.sig_fraction:.0f} % of the area"))
    for d in reversed(list(layers)):
        if d is main or (getattr(d, "settings", {}) or {}).get("visible", True) is False:
            continue
        role = _KIND_WORDS.get(getattr(d, "kind", ""), "A layer")
        verb = "shows" if role in ("The line", "A layer") else "show"
        text = f"{role} {verb} {_what(d, _spec_of(d, specs))}"
        e = _extremes(d, box)
        if e is not None:
            text += (f", from {_num(e['lo'], e['signed'])} to "
                     f"{_num(e['hi'], e['signed'])}{_units(d)}")
        parts.append(_sentence(text))
    # Where the data come from: the caption's sentences.
    sources = []
    for d in layers:
        s = _spec_of(d, specs)
        if s is None or store is None:
            continue
        try:
            sources.append(caption.layer_sentence(d, s, store))
        except Exception:                      # noqa: BLE001 - said without it
            pass
    if sources:
        parts.append("Data: " + " ".join(sources))
    return " ".join(p for p in parts if p)


def _box_words(box) -> str:
    from esdtools.core.area_mean import lon_lat_words
    return lon_lat_words(box)


def metadata_for(fmt: str, text: str) -> Dict[str, str]:
    """The figure file's own description field for `text` (matplotlib's
    savefig metadata): PNG and SVG "Description", PDF "Subject"; none for
    other formats."""
    if not text:
        return {}
    fmt = (fmt or "").lower().lstrip(".")
    if fmt in ("png", "svg"):
        return {"Description": text}
    if fmt == "pdf":
        return {"Subject": text}
    return {}
