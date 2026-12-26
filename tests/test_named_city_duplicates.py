"""A city listed by name is one place: the most populous of those sharing the
name (Sydney, Australia, not also Sydney, Nova Scotia), as Connect cities
picks it."""
import types
import unicodedata

from esdtools.maps import codegen as cg


class _Point:
    def __init__(self, x, y):
        self.x, self.y = x, y


class _Place:
    def __init__(self, name, lon, lat, pop, cla="Populated place"):
        self.attributes = {"NAME": name, "NAMEASCII": name, "POP_MAX": pop,
                           "FEATURECLA": cla}
        self.geometry = _Point(lon, lat)


PLACES = [
    _Place("Sydney", 151.2, -33.9, 4_630_000),
    _Place("Sydney", -60.2, 46.1, 30_000),                     # Nova Scotia
    _Place("Santiago", -70.7, -33.4, 5_720_000, "Admin-0 capital"),
    _Place("Santiago", -70.7, 19.5, 1_200_000),                # Dominican Republic
    _Place("Tokyo", 139.7, 35.7, 35_000_000, "Admin-0 capital"),
    _Place("Smalltown", 0.0, 0.0, 1_000),
]


def _chosen(**content):
    c = dict(cg.normalize({})["content"], **content)
    lines = cg._city_lines(c, "light", "ax")
    code = "\n".join(lines[:next(i for i, l in enumerate(lines) if l.startswith("city_xyz"))])
    reader = types.SimpleNamespace(records=lambda: iter(PLACES))
    ns = {"shpreader": types.SimpleNamespace(Reader=lambda path: reader,
                                             natural_earth=lambda *a: ""),
          "unicodedata": unicodedata}
    exec(code, ns)
    return sorted(zip(ns["city_name"], ns["city_lat"], strict=True))


def test_a_listed_name_is_the_most_populous_place():
    got = _chosen(named_cities=True, city_style={"names": ["Sydney", "Santiago"]})
    assert got == [("Santiago", -33.4), ("Sydney", -33.9)]


def test_a_listed_capital_is_not_drawn_twice_or_joined_by_its_namesake():
    got = _chosen(named_cities=True, capitals=True, city_style={"names": ["Santiago"]})
    assert got == [("Santiago", -33.4), ("Tokyo", 35.7)]


def test_large_cities_still_show_every_place_over_the_limit():
    got = _chosen(cities=True, city_style={"min_pop": 1_000_000})
    assert got == [("Santiago", -33.4), ("Santiago", 19.5), ("Sydney", -33.9),
                   ("Tokyo", 35.7)]
