"""Renaming layers (data_model): by hand on Load Data or the Plot page, or
"Layer N" renumbered after a layer is removed. Nothing refers to a layer by
its name: a layer following another's levels points at its uid (files from
before held the name, and are converted), and two layers can't share a name."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from esdtools.core import data_model as dm  # noqa: E402


def _layers():
    a = dm.LayerSpec(name="Layer 1")
    b = dm.LayerSpec(name="Layer 2")
    c = dm.LayerSpec(name="Layer 3", settings={"levels_link": b.uid, "levels_link_text": "1"})
    return [a, b, c]


def test_renamed_by_hand_keeps_the_link():
    layers = _layers()
    assert dm.rename_layers(layers, {1: "Wind"}) == {"Layer 2": "Wind"}
    assert layers[1].name == "Wind" and not layers[1].auto_named
    assert layers[2].settings["levels_link"] == layers[1].uid, "a uid: renaming can't break it"
    assert layers[0].auto_named and layers[0].name == "Layer 1"


def test_renumbered_after_a_removal_keeps_the_link():
    layers = _layers()[1:]
    dm.rename_layers(layers, {0: "Layer 1", 1: "Layer 2"}, by_hand=False)
    assert [s.name for s in layers] == ["Layer 1", "Layer 2"] and all(s.auto_named for s in layers)
    assert layers[1].settings["levels_link"] == layers[0].uid


def test_links_by_name_from_older_files():
    a = dm.LayerSpec(name="Sea surface temperature")
    b = dm.LayerSpec(name="Lines", settings={"levels_link": "sea surface  temperature",
                                             "levels_link_text": "1, 2"})
    lost = dm.LayerSpec(name="Lost", settings={"levels_link": "Nobody", "levels_link_text": "1"})
    assert dm.link_levels_by_uid([a, b, lost]) == 2
    assert b.settings["levels_link"] == a.uid
    assert "levels_link" not in lost.settings and "levels_link_text" not in lost.settings
    assert dm.link_levels_by_uid([a, b, lost]) == 0, "done once"
    # Two layers of the name: which one is meant isn't known, so no link.
    twin = dm.LayerSpec(name="Sea surface temperature")
    c = dm.LayerSpec(name="C", settings={"levels_link": "Sea surface temperature"})
    dm.link_levels_by_uid([a, twin, c])
    assert "levels_link" not in c.settings


def test_names_in_use_and_automatic_names():
    layers = _layers()
    layers[0].name, layers[0].auto_named = "Wind", False
    assert dm.name_taken(layers, 1, "  wind ")
    assert not dm.name_taken(layers, 0, "Wind"), "its own name is fine"
    assert "Another layer is called Wind" in dm.rename_problem(layers, 1, "WIND")
    assert dm.rename_problem(layers, 1, "   ") == "A layer needs a name."
    assert dm.rename_problem(layers, 1, "Pressure") == ""
    # "Layer 3" typed: automatic again, even where a layer is called that now.
    assert dm.AUTO_NAME.match("layer 3") and not dm.AUTO_NAME.match("Layer 3 copy")
    assert dm.rename_problem(layers, 0, "Layer 3") == ""
    assert dm.rename_problem(layers, 9, "X") == "There's no such layer."


def test_plot_type_words():
    assert dm.plot_type_words(dm.LayerSpec(plot_type="filled")) == "Filled contour"
    assert dm.plot_type_words(dm.LayerSpec(plot_type="gridded")) == "Gridded"
    assert dm.plot_type_words(dm.LayerSpec(plot_type="contour")) == "Contour lines"
    assert dm.plot_type_words(dm.LayerSpec(plot_type="vector")) == "Vectors"
    assert dm.plot_type_words(dm.LayerSpec(plot_type="filled"), "line") == "Line plot"
    assert dm.plot_type_words(dm.LayerSpec(plot_type="vector"), "section") == "Filled contour"
    assert dm.plot_type_words(dm.LayerSpec(plot_type="nonsense")) == ""
