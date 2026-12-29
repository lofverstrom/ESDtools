"""Undo, with names: what one step changed, in words (map_workspace/history_words)."""
import copy

from esdtools.core.history_words import step_words

BASE = {"map": {"projection": "PlateCarree", "zoom": 1.0, "ox": 0.0, "oy": 0.0,
                "content": {"coastlines": True,
                            "lines": {"coastlines": {"color": None, "width": 0.7}}}},
        "figure": {"titles": {"center": "", "left_size": None}, "legend": {"show": "off"},
                   "marks": []},
        "layers": [{"settings": {}, "visible": True}, {"settings": {}, "visible": True}]}
NAMES = ["Layer 1", "Layer 2"]


def words(change):
    after = copy.deepcopy(BASE)
    change(after)
    return step_words(BASE, after, NAMES)


def test_a_layer_setting():
    w = words(lambda a: a["layers"][0]["settings"].update(alpha=0.6))
    assert (w.short, w.full, w.where) == ("Opacity", "Opacity \u2192 0.6", "Layer 1")


def test_a_colormap_and_its_reverse_are_one_change():
    w = words(lambda a: a["layers"][1]["settings"].update(cmap="RdBu", reverse=True))
    assert w.short == "Colormap" and "more" not in w.full and w.where == "Layer 2"


def test_on_and_off_and_nested_names():
    w = words(lambda a: a["map"]["content"].update(coastlines=False))
    assert w.full == "Coastlines off" and w.where == "Map"
    w = words(lambda a: a["map"]["content"]["lines"]["coastlines"].update(width=1.2))
    assert w.full == "Coastlines width 0.7 \u2192 1.2"


def test_view_moves_are_pan_and_zoom():
    assert words(lambda a: a["map"].update(zoom=2.0, ox=3.0)).short == "Pan and zoom"


def test_shown_and_hidden_name_the_layers():
    w = words(lambda a: a["layers"][1].update(visible=False))
    assert w.short == "hiding" and w.full == "Layer 2 hidden"


def test_titles_and_long_text():
    assert words(lambda a: a["figure"]["titles"].update(left_size=14.0)).full == \
        "Left title size \u2192 14"
    w = words(lambda a: a["figure"]["titles"].update(center="Air temperature in January"))
    assert (w.short, w.full, w.where) == ("Title", "Title added", "Figure")
    assert words(lambda a: a["figure"]["legend"].update(show="on")).short == "Legend"


def test_several_things_and_overlays():
    w = words(lambda a: (a["layers"][0]["settings"].update(alpha=0.6),
                         a["map"].update(projection="Robinson")))
    assert w.full == "Opacity and 1 more" and w.where == "Layer 1, Map"
    assert words(lambda a: a["figure"].update(marks=[{"x": 1}])).where == "Overlays"
    assert step_words(BASE, copy.deepcopy(BASE), NAMES).full == "A change"
