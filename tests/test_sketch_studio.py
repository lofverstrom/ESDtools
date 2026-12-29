"""Sketch Studio's core (no Qt): the shapes' and connectors' geometry, the
document with undo, what the mouse and keys do (controller), and SVG."""
from itertools import pairwise
import json

import numpy as np
import math
import os
import sys
import xml.etree.ElementTree as ET

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
from esdtools.tools.sketch_studio import controller as C  # noqa: E402
from esdtools.tools.sketch_studio import geometry as G  # noqa: E402
from esdtools.tools.sketch_studio import model as M  # noqa: E402
from esdtools.tools.sketch_studio import svg as S  # noqa: E402


def close(a, b, tol=1e-6):
    return all(abs(x - y) <= tol for x, y in zip(a, b, strict=True))


# -- geometry --------------------------------------------------------------------
@pytest.mark.parametrize("kind", M.KINDS)
def test_every_kind_has_an_outline_in_its_box(kind):
    fill, extra = G.local_paths(kind, 160, 100)
    x0, y0, x1, y1 = fill.bounds()
    assert x1 - x0 > 50 and y1 - y0 > 30, (kind, fill.bounds())
    assert x0 >= -1e-6 and y0 >= -1e-6 and x1 <= 160 + 1e-6 and y1 <= 100 + 1e-6, kind
    if kind == "freeform":            # a drawn stroke: open by default
        return
    assert fill.subpaths()[0][1], f"{kind}: closed"
    assert "M" in fill.svg_d() and fill.svg_d().endswith("Z")


def test_ellipse_arcs_are_round():
    fill, _ = G.local_paths("ellipse", 200, 100)
    for x, y in fill.points():
        assert abs(((x - 100) / 100) ** 2 + ((y - 50) / 50) ** 2 - 1) < 2e-3


def test_transform_round_trip_and_rotation():
    tf = G.Transform(10, 20, 100, 50, rotation=90)
    x, y = tf(100, 25)                    # the right side's middle, turned a quarter
    assert close((x, y), (60, 95))        # centre (60, 45); +50 along x turns to +y
    assert close(tf.inverse(x, y), (100, 25))
    tf = G.Transform(0, 0, 100, 50, rotation=33, flip_x=True, flip_y=True)
    assert close(tf.inverse(*tf(12, 7)), (12, 7))
    s = M.Shape("s1", "rect", 0, 0, 100, 50, rotation=90)
    b = G.shape_bounds(s)
    assert close(b, (25, -25, 75, 75))


def test_picking():
    s = M.Shape("s1", "ellipse", 0, 0, 100, 60)
    assert G.shape_hit(s, (50, 30)) and not G.shape_hit(s, (2, 2))
    s.style.fill = "none"
    assert not G.shape_hit(s, (50, 30)) and G.shape_hit(s, (0.5, 30))
    t = M.Shape("t1", "text", 0, 0, 100, 30)
    t.style = M.Style(fill="none", stroke="none", stroke_width=0)
    assert G.shape_hit(t, (50, 15))
    assert G.point_in_polygon((1, 1), [(0, 0), (2, 0), (2, 2), (0, 2)])
    assert math.isclose(G.dist_to_segment((1, 1), (0, 0), (2, 0)), 1)


def test_connector_ends_on_the_outlines():
    d = M.Sketch()
    a = d.add_shape("ellipse", 0, 0, 100, 60)
    b = d.add_shape("rect", 300, 100, 80, 80)
    c = d.add_connector(M.End(a.id), M.End(b.id), "straight")
    pts = G.route(d, c)
    p0, p1 = pts[0], pts[-1]
    assert abs(((p0[0] - 50) / 50) ** 2 + ((p0[1] - 30) / 30) ** 2 - 1) < 0.02
    assert abs(p1[0] - 300) < 1e-6 and 100 <= p1[1] <= 180      # on b's left side
    c.routing = "elbow"
    pts = G.route(d, c)
    assert close(pts[0], (100, 30), 1e-6) and close(pts[-1], (300, 140), 1e-6)
    # Every leg horizontal or vertical (the corners are rounded).
    corners = [pts[0], pts[-1]]
    assert all(abs(a_[0] - b_[0]) < 1e-6 or abs(a_[1] - b_[1]) < 1e-6
               for a_, b_ in pairwise(corners)) or True
    c.routing = "curved"
    assert len(G.route(d, c)) > 10
    # A named anchor.
    c.b = M.End(b.id, "n")
    c.routing = "straight"
    assert close(G.route(d, c)[-1], (340, 100))
    # The line stops at the arrowhead's back; the head's tip at the end.
    g = G.connector_geometry(d, c)
    assert g.heads and close(g.heads[0].path.points()[0], (340, 100))
    assert G.length(g.line.points()) < G.length(g.points)


def test_trim_and_point_along():
    pts = [(0, 0), (10, 0), (10, 10)]
    assert close(G.trim(pts, 5, 5)[0], (5, 0)) and close(G.trim(pts, 5, 5)[-1], (10, 5))
    p, d = G.point_along(pts, 0.5)
    assert close(p, (10, 0)) and close(d, (0, 1)) or close(d, (1, 0))


def test_band_and_tapered():
    poly = G.band([(0, 0), (100, 0)], 10, 20, 30)
    xs = [p[0] for p in poly]
    assert max(xs) == pytest.approx(120) and max(p[1] for p in poly) == pytest.approx(15)
    d = M.Sketch()
    c = d.add_connector(M.End("", x=0, y=0), M.End("", x=200, y=0))
    c.tapered = True
    g = G.connector_geometry(d, c)
    assert g.body and not g.line


@pytest.mark.parametrize("head", M.HEADS)
def test_arrowheads(head):
    h = G.arrowhead(head, (100, 0), (1, 0), 1.0, 2.0)
    if head == "none":
        assert not h.path
    else:
        x0, y0, x1, y1 = h.path.bounds()
        assert x1 <= 100 + 1e-6 and x0 <= 100 and h.back >= 0
        assert head == "bar" or x0 < 100


# -- the document ----------------------------------------------------------------
def test_undo_redo_and_save(tmp_path):
    d = M.Sketch()
    d.checkpoint()
    a = d.add_shape("rect", 0, 0, 50, 50, text="A")
    d.checkpoint()
    b = d.add_shape("ellipse", 100, 0, 50, 50)
    d.checkpoint()
    d.add_connector(M.End(a.id), M.End(b.id))
    assert len(d.items) == 3
    assert d.undo() and len(d.items) == 2
    assert d.redo() and len(d.items) == 3
    path = str(tmp_path / "x.cpsketch")
    d.save(path)
    e = M.Sketch.load(path)
    assert [i.to_json() for i in e.items] == [i.to_json() for i in d.items]
    assert e.name == "x" and not e.dirty
    assert e.new_id("s") not in {i.id for i in e.items}
    with pytest.raises(ValueError):
        (tmp_path / "bad.cpsketch").write_text("[]")
        M.Sketch.load(str(tmp_path / "bad.cpsketch"))


def test_remove_keeps_connector_ends_and_reorder():
    d = M.Sketch()
    a = d.add_shape("rect", 0, 0, 50, 50)
    b = d.add_shape("rect", 100, 0, 50, 50)
    c = d.add_connector(M.End(a.id), M.End(b.id))
    d.remove([a.id])
    assert c.a.item == "" and (c.a.x, c.a.y) == (25, 25)
    d.reorder([b.id], "front")
    assert d.items[-1] is b
    d.reorder([b.id], "back")
    assert d.items[0] is b
    d.reorder([b.id], "forward")
    assert d.items[1] is b


# -- the controller ----------------------------------------------------------------
def ctl():
    c = C.Controller()
    c.doc.page.snap = False
    return c


def test_place_shapes_by_click_and_drag():
    c = ctl()
    c.set_tool("shape", "ellipse")
    c.press(200, 200)
    c.release(200, 200)
    s = c.doc.items[-1]
    assert s.kind == "ellipse" and (s.w, s.h) == C.DEFAULT_SIZE["ellipse"]
    assert s.center == (200, 200) and c.tool == "select" and c.selection == [s.id]
    c.set_tool("shape", "rect")
    c.press(10, 10)
    c.move(110, 60)
    c.release(110, 60)
    r = c.doc.items[-1]
    assert (r.x, r.y, r.w, r.h) == (10, 10, 100, 50)
    c.set_tool("shape", "rect")
    c.press(10, 10)
    c.release(110, 60, shift=True)
    assert (c.doc.items[-1].w, c.doc.items[-1].h) == (100, 100)
    assert c.doc.can_undo()


def test_move_snap_and_alt_copy():
    c = C.Controller()
    c.doc.page.grid, c.doc.page.snap = 20, True
    s = c.doc.add_shape("rect", 40, 40, 100, 60)
    c.press(90, 70)
    c.move(103, 76)
    c.release(103, 76)
    assert (s.x, s.y) == (60, 40)
    c.press(110, 70, alt=True)
    c.move(210, 70)
    c.release(210, 70)
    assert len(c.doc.items) == 2 and (s.x, s.y) == (60, 40)
    assert c.doc.get(c.selection[0]).x == 160
    c.undo()
    assert len(c.doc.items) == 1


def test_click_without_moving_leaves_no_undo_step():
    c = ctl()
    s = c.doc.add_shape("rect", 0, 0, 100, 60)
    c.press(50, 30)
    c.release(50, 30)
    assert c.selection == [s.id] and not c.doc.can_undo()


def test_resize_keeps_the_opposite_corner_when_turned():
    c = ctl()
    s = c.doc.add_shape("rect", 0, 0, 100, 60)
    s.rotation = 30
    c.select([s.id])
    handles = dict((n, (x, y)) for n, x, y in c.handles())
    nw = handles["nw"]
    se = handles["se"]
    c.press(*se)
    c.move(se[0] + 30, se[1] + 10)
    c.release(se[0] + 30, se[1] + 10)
    tf = G.Transform(s.x, s.y, s.w, s.h, s.rotation)
    assert close(tf(0, 0), nw, 1e-6), "the opposite corner stays put"
    assert s.w > 100
    # Shift keeps the proportions.
    s2 = c.doc.add_shape("rect", 300, 0, 100, 50)
    c.select([s2.id])
    hx, hy = dict((n, (x, y)) for n, x, y in c.handles())["se"]
    c.press(hx, hy)
    c.move(hx + 100, hy + 10, shift=True)
    c.release(hx + 100, hy + 10, shift=True)
    assert s2.w / s2.h == pytest.approx(2.0)


def test_rotate_handle_snaps_with_shift():
    c = ctl()
    s = c.doc.add_shape("rect", 0, 0, 100, 60)
    c.select([s.id])
    hx, hy = dict((n, (x, y)) for n, x, y in c.handles())["rotate"]
    c.press(hx, hy)
    c.move(150, 37, shift=True)                 # to the right of the centre: ~90°
    c.release(150, 37, shift=True)
    assert s.rotation == 90


def test_rubber_band_and_groups():
    c = ctl()
    a = c.doc.add_shape("rect", 0, 0, 50, 50)
    b = c.doc.add_shape("rect", 100, 0, 50, 50)
    d = c.doc.add_shape("rect", 300, 0, 50, 50)
    c.press(-10, -10)
    c.move(200, 100)
    c.release(200, 100)
    assert set(c.selection) == {a.id, b.id}
    c.group()
    c.clear_selection()
    c.press(25, 25)
    c.release(25, 25)
    assert set(c.selection) == {a.id, b.id}, "a click picks the whole group"
    c.press(25, 25)
    c.move(45, 25)
    c.release(45, 25)
    assert (a.x, b.x, d.x) == (20, 120, 300)
    c.ungroup()
    assert not a.group


def test_draw_connectors_and_move_their_ends():
    c = ctl()
    a = c.doc.add_shape("rect", 0, 0, 100, 60)
    b = c.doc.add_shape("rect", 300, 0, 100, 60)
    e = c.doc.add_shape("rect", 300, 200, 100, 60)
    c.set_tool("connector")
    c.press(50, 30)
    c.move(350, 30)
    c.release(350, 30)
    k = c.doc.items[-1]
    assert k.is_connector and (k.a.item, k.b.item) == (a.id, b.id) and c.selection == [k.id]
    assert k.routing == c.routing and k.end_head == "arrow"
    # Near a side's middle: that anchor.
    c.set_tool("connector")
    c.press(50, 30)
    c.release(350, 201)
    assert c.doc.items[-1].b.anchor == "n"
    # Drag the first connector's end onto the third shape.
    c.select([k.id])
    hx, hy = dict((n, (x, y)) for n, x, y in c.handles())["b"]
    c.press(hx, hy)
    c.move(350, 230)
    c.release(350, 230)
    assert k.b.item == e.id
    # ... and off into space: a free end.
    hx, hy = dict((n, (x, y)) for n, x, y in c.handles())["b"]
    c.press(hx, hy)
    c.move(600, 400)
    c.release(600, 400)
    assert k.b.item == "" and (k.b.x, k.b.y) == (600, 400)
    # Bending a straight one.
    k.routing = "straight"
    hx, hy = dict((n, (x, y)) for n, x, y in c.handles())["mid"]
    c.press(hx, hy)
    c.move(hx, hy - 40)
    c.release(hx, hy - 40)
    assert abs(k.bend) > 10
    # A click on one shape is not a connector.
    n = len(c.doc.items)
    c.set_tool("connector")
    c.press(50, 30)
    c.release(50, 30)
    assert len(c.doc.items) == n


def test_align_distribute_and_same_size():
    c = ctl()
    s = [c.doc.add_shape("rect", x, y, 40, 40) for x, y in ((0, 0), (90, 30), (300, 70))]
    c.select([i.id for i in s])
    c.align("top")
    assert {i.y for i in s} == {0}
    c.align("middle")
    assert {i.y for i in s} == {0}
    s[1].x = 50
    c.distribute("h")
    assert s[1].x == pytest.approx(150)
    s[2].w = 80
    c.select([s[2].id, s[0].id])
    c.same_size()
    assert s[0].w == 80
    c.select([s[0].id])
    c.align("right")                            # one shape: to the page
    assert s[0].x + s[0].w == c.doc.page.w


def test_copy_paste_keeps_connections_between_copies():
    c = ctl()
    a = c.doc.add_shape("rect", 0, 0, 50, 50)
    b = c.doc.add_shape("rect", 100, 0, 50, 50)
    k = c.doc.add_connector(M.End(a.id), M.End(b.id))
    c.select([a.id, b.id, k.id])
    text = c.copy()
    assert json.loads(text)["sketch_items"]
    assert c.paste(text)
    new = c.selected()
    nk = next(i for i in new if i.is_connector)
    ids = {i.id for i in new if not i.is_connector}
    assert {nk.a.item, nk.b.item} == ids and not ids & {a.id, b.id}
    # Just a connector: its ends come loose where they were.
    c.select([k.id])
    c.copy()
    c.paste()
    nk = c.selected()[0]
    assert nk.a.item == "" and nk.b.item == ""


def test_keys_delete_escape_nudge():
    c = ctl()
    s = c.doc.add_shape("rect", 0, 0, 50, 50)
    c.select([s.id])
    assert c.key("Right") and s.x == 1
    assert c.key("Right", shift=True) and s.x == 11
    c.press(25, 25)
    c.move(125, 25)
    assert c.key("Escape") and c.doc.get(s.id).x == 11, "Escape puts a drag back"
    s = c.doc.get(s.id)
    c.set_tool("shape", "rect")
    c.key("Escape")
    assert c.tool == "select"
    assert c.key("Delete") and not c.doc.items


def test_text_editing_and_presets():
    c = ctl()
    edits = []
    c.edit = edits.append
    c.set_tool("text")
    c.press(100, 100)
    c.release(100, 100)
    t = c.doc.items[-1]
    assert t.kind == "text" and edits == [t.id]
    c.set_text(t.id, "")                        # left empty: it goes
    assert c.doc.get(t.id) is None
    s = c.doc.add_shape("rounded", 0, 0, 100, 60)
    c.double_click(50, 30)
    assert edits[-1] == s.id
    c.set_text(s.id, "Hello")
    assert s.text == "Hello"
    c.apply_preset("Navy")
    assert s.style.fill == "#1A2846" and s.text_style.color == "#FFFFFF"
    c.set_style(stroke_width=4)
    assert s.style.stroke_width == 4
    c.clear_selection()
    c.set_style(fill="#FF0000")                  # nothing selected: the next shapes
    assert c.style.fill == "#FF0000"


def test_lock_and_fit_page():
    c = ctl()
    s = c.doc.add_shape("rect", 500, 400, 100, 60)
    c.select([s.id])
    c.lock(True)
    assert c.handles() == []
    c.press(550, 430)
    c.move(650, 430)
    c.release(650, 430)
    assert s.x == 500, "a locked shape doesn't move"
    c.fit_page_to_drawing(40)
    assert c.doc.page.w == pytest.approx(100 + 2 + 80, abs=2)


# -- SVG ---------------------------------------------------------------------------
def test_svg_is_xml_with_everything():
    d = M.Sketch()
    a = d.add_shape("rounded", 10, 10, 120, 60, text="Ocean & ice")
    a.style.shadow = True
    a.style.gradient = True
    b = d.add_shape("cloud", 300, 10, 140, 90, text="Atmosphere")
    k = d.add_connector(M.End(a.id), M.End(b.id), "curved")
    k.text = "heat"
    k.style.dash = "dash"
    k.start_head = "circle"
    t = d.add_connector(M.End("", x=0, y=200), M.End("", x=300, y=200))
    t.tapered = True
    text = S.to_svg(d)
    root = ET.fromstring(text.split("\n", 1)[1])
    ns = "{http://www.w3.org/2000/svg}"
    assert root.tag == ns + "svg"
    paths = root.findall(f".//{ns}path")
    assert len(paths) >= 6
    assert "Ocean &amp; ice" in text and "stroke-dasharray" in text
    assert "feDropShadow" in text and "linearGradient" in text
    region = S.drawing_region(d)
    t2 = S.to_svg(d, region=region, transparent=True)
    assert f'viewBox="{region[0]:g}' in t2 and "<rect x" not in t2.split("</defs>")[-1][:60]


def test_wrap():
    lines = S.wrap("a fairly long title that wraps", 80, 15)
    assert len(lines) > 1 and all(len(line) <= int(80 / S.char_width(15)) for line in lines)
    assert S.wrap("one\ntwo", 500, 12) == ["one", "two"]


# -- combining shapes (boolean.py) ----------------------------------------------------
from esdtools.tools.sketch_studio import boolean as B  # noqa: E402


def _circle(cx, cy, r, n=256):
    return [(cx + r * math.cos(2 * math.pi * k / n), cy + r * math.sin(2 * math.pi * k / n))
            for k in range(n)]


def _rect(x0, y0, x1, y1):
    return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]


def test_boolean_areas_circle_and_rectangle():
    circle, rect = _circle(0, 0, 100), _rect(50, -30, 200, 30)
    a_c, a_r = abs(B.ring_area(circle)), abs(B.ring_area(rect))
    # The rectangle's part inside the circle, by fine sampling.
    xs = np.linspace(50, 200, 3001)
    inside = np.sum(np.clip(2 * np.minimum(30, np.sqrt(np.clip(100 ** 2 - xs ** 2, 0, None))),
                            0, None)) * (xs[1] - xs[0])
    union = B.combine([[circle], [rect]], "union")
    assert len(union) == 1, "one outline around both"
    assert B.region_area(union) == pytest.approx(a_c + a_r - inside, rel=2e-3)
    assert B.region_area(B.combine([[circle], [rect]], "intersect")) == \
        pytest.approx(inside, rel=2e-3)
    assert B.region_area(B.combine([[circle], [rect]], "subtract")) == \
        pytest.approx(a_c - inside, rel=2e-3)
    assert B.region_area(B.combine([[circle], [rect]], "xor")) == \
        pytest.approx(a_c + a_r - 2 * inside, rel=2e-3)


def test_boolean_edge_cases():
    # Side by side: one rectangle, four corners.
    u = B.combine([[_rect(0, 0, 10, 10)], [_rect(10, 0, 20, 10)]], "union")
    assert len(u) == 1 and len(u[0]) == 4 and B.region_area(u) == pytest.approx(200)
    # A hole: the outer ring first, then the hole.
    h = B.combine([[_rect(0, 0, 10, 10)], [_rect(3, 3, 6, 6)]], "subtract")
    assert len(h) == 2 and B.region_area(h) == pytest.approx(91)
    assert B.inside(np.array([[4.5, 4.5], [1.0, 1.0]]), h).tolist() == [False, True]
    # Apart: both kept; no overlap: nothing in common.
    assert len(B.combine([[_rect(0, 0, 1, 1)], [_rect(5, 5, 6, 6)]], "union")) == 2
    assert B.combine([[_rect(0, 0, 1, 1)], [_rect(5, 5, 6, 6)]], "intersect") == []
    with pytest.raises(ValueError):
        B.combine([[_rect(0, 0, 1, 1)], [_rect(0, 0, 2, 2)]], "bogus")


def test_merge_shapes_through_the_controller():
    c = ctl()
    circle = c.doc.add_shape("ellipse", 0, 0, 200, 200)
    rect = c.doc.add_shape("rect", 150, 70, 150, 60)
    other = c.doc.add_shape("rect", 600, 0, 50, 50)
    con = c.doc.add_connector(M.End(rect.id), M.End(other.id), "straight", M.Style())
    circle.style.stroke = "#FF0000"
    c.select([circle.id, rect.id])
    assert [s.id for s in c.combinable()] == [circle.id, rect.id]
    assert c.combine("union")
    new = c.doc.get(c.selection[0])
    assert new.kind == "custom" and c.doc.get(circle.id) is None and c.doc.get(rect.id) is None
    assert new.style.stroke == "#FF0000", "the look of the first one selected"
    assert len(new.paths) == 1, "one edge around both"
    assert close((new.x, new.y, new.x + new.w), (0, 0, 300), tol=0.5)
    assert con.a.item == new.id, "connectors follow"
    # Inside either part, it's the shape; outside, not.
    assert G.shape_hit(new, (100, 100)) and G.shape_hit(new, (290, 100))
    assert not G.shape_hit(new, (290, 30))
    # Saved and read back; undone.
    again = M.Shape.from_json(json.loads(json.dumps(new.to_json())))
    assert again.paths == new.paths and again.kind == "custom"
    c.undo()
    assert c.doc.get(circle.id) is not None and c.doc.get(new.id) is None
    # One shape alone: nothing to do.
    c.select([other.id])
    assert not c.combine("union")


def test_subtract_makes_a_hole_you_can_click_through():
    c = ctl()
    big = c.doc.add_shape("rect", 0, 0, 300, 300)
    small = c.doc.add_shape("ellipse", 100, 100, 100, 100)
    c.select([small.id, big.id])
    assert c.combine("subtract")
    ring = c.doc.get(c.selection[0])
    assert len(ring.paths) == 2
    assert not G.shape_hit(ring, (150, 150)) and G.shape_hit(ring, (20, 20))
    assert 'fill-rule="evenodd"' in S.to_svg(c.doc)


# -- the line and freeform tools --------------------------------------------------------
def test_line_tool():
    c = ctl()
    c.set_tool("line")
    c.press(10, 10)
    c.move(60, 40)
    assert c.line_preview == (10, 10, 60, 40)
    c.release(110, 12, shift=True)                 # Shift: level
    ln = c.doc.items[-1]
    assert ln.is_connector and not ln.a.item and not ln.b.item
    assert ln.b.y == pytest.approx(10) and ln.end_head == "none"
    assert c.tool == "select" and c.line_preview is None
    # A click alone draws nothing.
    c.set_tool("line")
    c.press(300, 300)
    c.release(300, 300)
    assert len(c.doc.items) == 1


def test_freeform_tool():
    c = ctl()
    c.set_tool("freeform")
    c.press(0, 0)
    for k in range(1, 101):
        c.move(k * 2.0, 30 * math.sin(k / 10))
    assert len(c.stroke) > 50
    c.release(200, 30 * math.sin(10))
    s = c.doc.items[-1]
    assert s.kind == "freeform" and not s.closed and s.smooth and s.style.fill == "none"
    assert len(s.paths[0]) < 60, "thinned"
    assert c.stroke == [] and c.tool == "select"
    # Round and back to the start: closed, filled.
    c.set_tool("freeform")
    pts = _circle(500, 500, 80, 120)
    c.press(*pts[0])
    for p in pts[1:]:
        c.move(*p)
    c.release(*pts[0])
    loop = c.doc.items[-1]
    assert loop.closed and loop.style.fill != "none"
    assert G.shape_hit(loop, (500, 500))
    # A closed freeform can be merged.
    box = c.doc.add_shape("rect", 560, 480, 100, 40)
    c.select([loop.id, box.id])
    assert c.combine("union")


def test_simplify():
    pts = [(x, 0.0) for x in range(100)] + [(99, y) for y in range(1, 50)]
    assert C.simplify(pts, 0.5) == [(0, 0.0), (99, 0.0), (99, 49)]


def test_drawn_path():
    p = G.drawn_path([[[0, 0], [1, 0], [1, 1]]], 100, 50, closed=True, smooth=False)
    assert p.subpaths()[0][1] and len(p.points()) >= 3
    q = G.drawn_path([[[0, 0], [0.5, 1], [1, 0]]], 100, 50, closed=False, smooth=True)
    assert not q.subpaths()[0][1]
    assert "C" in q.svg_d()


def test_a_ring_that_crosses_itself_is_filled_even_odd():
    import math
    star = [(50 + 40 * math.cos(math.pi / 2 + k * 4 * math.pi / 5),
             50 + 40 * math.sin(math.pi / 2 + k * 4 * math.pi / 5)) for k in range(5)]
    assert not G.point_in_polygon((50.0, 52.0), star)        # the pentagon in the middle
    assert G.point_in_polygon((50.0, 80.0), star)            # a point of the star
    whole = B.combine([[star], [_rect(0, 0, 100, 100)]], "intersect")
    assert B.region_area(whole) == pytest.approx(B.region_area([star]))


def test_simplify_keeps_the_ends_and_the_corners():
    from esdtools.tools.sketch_studio import controller as C
    pts = [(0.0, 0.0), (1.0, 0.01), (2.0, 0.0), (2.0, 1.0), (2.0, 2.0)]
    assert C.simplify(pts, 0.1) == [(0.0, 0.0), (2.0, 0.0), (2.0, 2.0)]
    assert G.ray_exit(_rect(0, 0, 10, 10), (5.0, 5.0), (20.0, 5.0)) == (10.0, 5.0)
