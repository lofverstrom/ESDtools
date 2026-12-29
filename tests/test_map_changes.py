"""The Map and Overlays tabs' "2 changed": what differs from a new map, by box."""
import copy

from esdtools.maps import codegen as cg
from esdtools.render import map_render as mr
from esdtools.tools.map_workspace import map_changes as mc


def test_a_new_map_has_no_changes():
    start = cg.default_state()
    assert mc.changes(copy.deepcopy(start), start, copy.deepcopy(mr.DEFAULT_OPTIONS),
                      mr.DEFAULT_OPTIONS) == {}


def test_changes_go_to_their_boxes():
    start = cg.default_state()
    st = copy.deepcopy(start)
    c = st["content"]
    c["coastlines"] = not c["coastlines"]
    c["label_style"] = dict(c.get("label_style") or {}, halo_width=1.0)
    c["edge"] = dict(c["edge"], figure_color="#112233")
    c["grid"] = dict(c["grid"], marked=[{"lat": 60.0}])
    st["zoom"] = 2.0
    fig = copy.deepcopy(mr.DEFAULT_OPTIONS)
    fig["titles"] = dict(fig["titles"], left="Surface temperature")
    found = mc.changes(st, start, fig, mr.DEFAULT_OPTIONS,
                       [{"kind": "marker", "text": "Tucson"}, {"kind": "text", "grid": True}])
    assert found["MAP CONTENT"] == ["Coastlines"]
    assert found["GRIDLINES & LABELS"] == ["Label settings: halo width"]
    assert found["PLOT BACKGROUND"] == ["Background"]
    assert found["MARKED LINES"] == ["Marked lines"]
    assert found["VIEW"] == ["Zoom"] and found["TITLES"] == ["Left"]
    assert found["ON THE MAP"] == ["1. Marker: Tucson"]          # (grid labels aren't counted)


def test_a_drawn_map_against_the_one_it_started_as():
    """The map as drawn (normalized: night's worked-out "top", 8.0 for 8) is no
    change from the map a new plot starts with: Day & night said "1 changed"
    with the night side off."""
    from esdtools.core import map_bridge as mb
    start = mb.default_state()
    start["content"].setdefault("label_style", {})["size"] = 8
    drawn = cg.normalize(copy.deepcopy(start))
    assert "top" in drawn["content"]["night"] and "top" not in start["content"]["night"]
    drawn["content"]["label_style"]["size"] = 8.0
    assert mc.changes(drawn, start, copy.deepcopy(mr.DEFAULT_OPTIONS), mr.DEFAULT_OPTIONS) == {}
    drawn["content"]["night"]["layer"] = "arrows"
    assert mc.changes(drawn, start, None, None)["DAY & NIGHT"] == ["Night: layer"]


def test_the_inset_card():
    fig = copy.deepcopy(mr.DEFAULT_OPTIONS)
    fig["inset"] = dict(fig["inset"], dx=0.05, grid_color="#555555")
    found = mc.changes(cg.default_state(), cg.default_state(), fig, mr.DEFAULT_OPTIONS)
    assert found == {"MAP INSET": ["X", "Gridline color"]}
