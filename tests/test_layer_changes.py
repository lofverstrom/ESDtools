"""What did I change? Every layer setting has a box; changes are counted by box."""
import pytest

from esdtools.tools.plotter import layer_changes as lc

#: The boxes each kind's tab shows (headless layer_cards_test lists them too).
BOXES = {
    "filled": {"COLORMAP", "LEVELS & RANGE", "COLORBAR", "HATCHING", "SIGNIFICANCE", "LEGEND",
               "EDGE OF THE DATA", "DRAWING ORDER"},
    "contour": {"LEVELS & RANGE", "LINES", "HIGHLIGHT", "LABELS", "LEGEND", "EDGE OF THE DATA",
                "DRAWING ORDER"},
    "vector": {"COLORS", "ARROWS", "REFERENCE ARROW", "STREAMLINES", "BARBS", "LEGEND",
               "DRAWING ORDER"},
    "line": {"LINE AND MARKERS", "ERROR BARS", "TREND & Y AXIS", "LEGEND", "DRAWING ORDER"},
}


@pytest.mark.parametrize("kind", sorted(BOXES) + ["gridded"])
def test_every_setting_has_a_box_the_tab_shows(kind):
    boxes = BOXES.get(kind, BOXES["filled"])
    for key in lc.defaults(kind):
        if key in lc.BOOKKEEPING:
            continue
        assert lc.card_of(kind, key) in boxes, (kind, key, lc.card_of(kind, key))


def test_counted_by_box_and_defaults_left_out():
    base = lc.defaults("filled")
    settings = {"cmap": "RdBu", "reverse": True, "alpha": 0.6, "n_levels": 20,
                "cbar_orientation": "vertical" if base["cbar_orientation"] != "vertical"
                else "horizontal",
                "legend_label": base["legend_label"],        # (set, but the default)
                "cbar_auto": True}                           # (bookkeeping)
    by = lc.changed_by_card("filled", settings)
    assert sorted(by["COLORMAP"]) == ["alpha", "cmap", "reverse"]
    assert by["LEVELS & RANGE"] == ["n_levels"] and by["COLORBAR"] == ["cbar_orientation"]
    assert "LEGEND" not in by
    assert lc.names(["alpha", "cmap"]) == "Opacity, Colormap"


def test_a_contour_layers_color_is_its_lines():
    assert lc.card_of("contour", "color") == "LINES"
    assert lc.card_of("vector", "color") == "COLORS"
    assert set(lc.keys_of("vector", "Reference arrow")) >= {"key", "key_value"}


def test_copy_style_takes_the_boxes_chosen():
    src = {"cmap": "RdBu", "reverse": True, "n_levels": 20, "legend_label": "SST",
           "cbar_orientation": "vertical"}
    dst = {"cmap": "viridis", "alpha": 0.5, "levels_link": "abc", "legend_label": "Mine"}
    done = lc.copy_style("filled", src, "gridded", dst, ["COLORMAP", "LEVELS & RANGE"])
    assert dst["cmap"] == "RdBu" and dst["reverse"] is True and dst["n_levels"] == 20
    assert "alpha" not in dst, "at its default in the layer copied from: the default here too"
    assert dst["legend_label"] == "Mine" and "cbar_orientation" not in dst, "boxes not chosen"
    assert "levels_link" not in dst and "cmap" in done


def test_copy_style_only_what_the_other_kind_has():
    dst = {}
    lc.copy_style("filled", {"cmap": "RdBu", "n_levels": 15}, "contour", dst,
                  ["COLORMAP", "LEVELS & RANGE"])
    assert dst == {"n_levels": 15}, dst
    assert "cmap" not in lc.shared_keys("filled", "contour", "COLORMAP")
    assert lc.parts("contour")[0] == "LEVELS & RANGE"


def test_names_with_their_values():
    rows = lc.name_values(["alpha", "cmap", "reverse", "levels_text"],
                          {"alpha": 0.7, "cmap": "RdBu", "reverse": True,
                           "levels_text": "-30, -25, -20, -15, -10, -5, 0, 5, 10"})
    assert rows == ["Opacity: 0.7", "Colormap: RdBu", "Reverse colormap: on", "Levels"], rows


def test_switching_the_colorbar_round_and_back_is_no_change():
    # Horizontal → vertical → horizontal remembers each orientation's sizes
    # (cbar_sizes); with every size at its default, nothing has changed.
    unset = {"cbar_width": None, "cbar_height": None, "cbar_pad": None}
    s = {"colorbar": True, "cbar_orientation": "horizontal", **unset,
         "cbar_sizes": {"horizontal": dict(unset), "vertical": dict(unset)}}
    assert lc.changed_keys("filled", s) == []
