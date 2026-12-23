"""Multi-panel figures (render/composer.py): the layout, and panels drawn
into one figure, each as it is alone (Cartopy replaced by test_speed's
stand-ins)."""
from __future__ import annotations

import os
import sys


sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import test_speed as TS  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.render import composer as cp  # noqa: E402
from esdtools.render import map_render as mr  # noqa: E402


def _panels(n=3):
    out = {}
    for i in range(n):
        spec = dm.LayerSpec(name=f"L{i}", plot_type="filled")
        p = cp.make_panel(f"Panel {i}", [spec], TS.STATE, {"thin": False,
                          "titles": {"left": f"T{i}"}}, held={0: (0.0, 1.0)}, aspect=0.5)
        out[p["id"]] = p
    return out


def test_layout_and_geometry():
    lay = cp.Layout(rows=2, cols=2, cells=["a", "b"], width_mm=183.0, gap_x_mm=3.0,
                    gap_y_mm=5.0)
    assert lay.cells == ["a", "b", "", ""]
    panels = {"a": {"aspect": 0.5}, "b": {"aspect": 0.8}}
    W, H, boxes = cp.geometry(lay, panels)
    assert abs(W - 183 / 25.4) < 1e-9
    cell_w = (W - 3 / 25.4) / 2
    assert abs(boxes[0][5] - cell_w * 0.8) < 1e-9, "a row as tall as its tallest panel"
    assert abs(boxes[2][5] - cell_w * 0.6) < 1e-9, "an empty row: the usual shape"
    assert abs(boxes[1][2] - (cell_w + 3 / 25.4)) < 1e-9
    # Down: the gap between rows, and room for the letters above each row.
    _left, top = cp.letter_room(lay)
    assert top > 0 and abs(boxes[0][3] - top) < 1e-9
    assert abs(boxes[2][3] - (boxes[0][3] + boxes[0][5] + 5 / 25.4 + top)) < 1e-9
    # Letters to the left: room beside each column instead.
    side = cp.Layout.from_dict(dict(lay.to_dict(), letter_place="left"))
    left, top = cp.letter_room(side)
    assert left > 0 and top == 0 and abs(cp.geometry(side, panels)[2][0][2] - left) < 1e-9
    # An old layout's single gap is both.
    old = cp.Layout.from_dict({"gap_mm": 4.0})
    assert old.gap_x_mm == old.gap_y_mm == 4.0
    assert [cp.letter(i, "paren") for i in range(3)] == ["(a)", "(b)", "(c)"]
    assert cp.letter(1, "upper") == "B" and cp.letter(27, "plain") == "bb"
    back = cp.Layout.from_dict(lay.to_dict())
    assert back == lay
    small = lay.resized(1, 3)
    assert small.cells == ["a", "b", ""]
    assert cp.Layout(rows=99, cols=0).rows == cp.MAX_ROWS and cp.Layout(cols=0).cols == 1
    p = _panels(1)
    q = cp.normalize_panel(list(p.values())[0])
    assert q["held"] == {"0": [0.0, 1.0]} and q["aspect"] == 0.5
    assert cp.normalize_panel({"x": 1}) is None


@TS.with_fakes
def test_compose_draws_each_panel_as_alone(tmp_path):
    from PIL import Image

    panels = _panels(3)
    ids = list(panels)
    lay = cp.Layout(rows=2, cols=2, cells=ids, width_mm=180.0, letters=True)
    layers = TS._layers()[:1]

    def draw(panel, sub, w_px, h_px, bars_out=None):
        from esdtools.render.figure import build_figure
        build_figure(panel["map"], layers, w_px, h_px, 100.0, panel["options"], into=sub,
                     bars_out=bars_out)

    fig, problems = cp.compose(lay, panels, None, draw_panel=draw)
    assert not problems
    subs = fig.subfigs
    assert len(subs) == 3
    for sub in subs:
        assert len(mr.colorbar_axes(sub)) == 1, "each panel keeps its own colorbar"
        pass
    # The letters, on the figure by each panel's drawn part.
    texts = [t.get_text() for t in fig.texts]
    assert sorted(texts) == ["(a)", "(b)", "(c)"], texts
    # Trimmed: each panel's empty margins measured and kept with it.
    assert all(len(p.get("trim", [])) == 4 for p in panels.values())
    assert all(max(p["trim"]) > 0 for p in panels.values())
    # Each panel: its map axes inside its own box.
    for sub in subs:
        ax = sub.axes[0]
        box = ax.get_window_extent()
        sb = sub.bbox
        assert sb.x0 - 1 <= box.x0 and box.x1 <= sb.x1 + 1, (box, sb)
    path = str(tmp_path / "multi.png")
    cp.save(path, lay, panels, None, fmt="png", dpi=100, draw_panel=draw)
    W, H, _ = cp.geometry(lay, panels)
    w, h = Image.open(path).size
    assert abs(w - W * 100) <= 1 and abs(h - H * 100) <= 1, ((w, h), (W, H))
    pdf = str(tmp_path / "multi.pdf")
    cp.save(pdf, lay, panels, None, fmt="pdf", draw_panel=draw)
    assert open(pdf, "rb").read(4) == b"%PDF"


@TS.with_fakes
def test_a_panel_that_fails_is_said(tmp_path):
    panels = _panels(2)

    def draw(panel, sub, w_px, h_px, bars_out=None):
        if panel["name"] == "Panel 1":
            raise ValueError("no data")

    fig, problems = cp.compose(cp.Layout(rows=1, cols=2, cells=list(panels)), panels, None,
                               draw_panel=draw)
    assert problems == ["Panel 1: no data"]


@TS.with_fakes
def test_panel_layers_hold_their_colors():
    # prepare_layers replaced: the layers as read, then held and filtered.
    real = mr.prepare_layers
    a, b, c = TS._layers()
    specs_seen = []

    def fake(specs, store, cache=None, hidden=None, skip_hidden=False):
        specs_seen.extend(specs)
        return [a, b, c], ["note"]
    mr.prepare_layers = fake
    try:
        spec = [dm.LayerSpec(name=n, plot_type=k) for n, k in
                (("T", "filled"), ("P", "contour"), ("Q", "gridded"))]
        spec[1].visible = False
        p = cp.make_panel("x", spec, TS.STATE, {}, held={0: (-5.0, 5.0)})
        out, problems = cp.panel_layers(p, None)
    finally:
        mr.prepare_layers = real
    assert [d.name for d in out] == ["T", "Q"], "the hidden layer left out"
    assert out[0].settings["_held_range"] == (-5.0, 5.0)
    assert problems == ["note"]


def _draw_with(layers_for):
    def draw(panel, sub, w_px, h_px, bars_out=None):
        from esdtools.render.figure import build_figure
        build_figure(panel["map"], layers_for(panel), w_px, h_px, 100.0, panel["options"],
                     into=sub, bars_out=bars_out)
    return draw


@TS.with_fakes
def test_one_shared_colorbar(tmp_path):
    """Step 2: one colorbar for all panels, in its own strip, none in the
    panels; below or at the right."""
    panels = _panels(3)
    ids = list(panels)
    layers = TS._layers()[:1]
    draw = _draw_with(lambda p: layers)
    for where in ("bottom", "right"):
        lay = cp.Layout(rows=2, cols=2, cells=ids, width_mm=180.0, colorbars="shared",
                        shared_where=where)
        fig, problems = cp.compose(lay, panels, None, draw_panel=draw)
        assert not problems, problems
        subs = fig.subfigs
        assert len(subs) == 4, "three panels and the strip"
        for sub in subs[:3]:
            assert not mr.colorbar_axes(sub), "no colorbar in a panel"
        strip = subs[3]
        bars = mr.colorbar_axes(strip)
        assert len(bars) == 1
        fig.canvas.draw()
        sb = strip.bbox
        pb = subs[0].get_tightbbox(fig.canvas.get_renderer())   # what the panel drew
        if where == "bottom":
            assert sb.y1 <= pb.y0 + 1, "the strip is below the panels"
        else:
            assert sb.x0 >= pb.x1 - 1, "the strip is at the right"
        W, H, _ = cp.geometry(lay, panels)
        W0, H0, _ = cp.geometry(cp.Layout(rows=2, cols=2, cells=ids, width_mm=180.0), panels)
        if where == "bottom":
            assert H > H0 and abs(W - W0) < 1e-9, "a strip below adds height"
        else:
            assert abs(W - W0) < 1e-9, "the width stays the journal's"
    path = str(tmp_path / "shared.png")
    assert cp.save(path, lay, panels, None, fmt="png", dpi=80, draw_panel=draw,
                   strict=True) == []
    assert os.path.getsize(path) > 0


@TS.with_fakes
def test_shared_colorbar_needs_matching_colors(tmp_path):
    import copy as _copy
    panels = _panels(2)
    ids = list(panels)
    base = TS._layers()[0]
    other = _copy.copy(base)
    other.settings = dict(base.settings, cmap="viridis" if base.settings.get("cmap") != "viridis"
                          else "magma")
    draw = _draw_with(lambda p: [other] if p["name"] == "Panel 1" else [base])
    lay = cp.Layout(rows=1, cols=2, cells=ids, colorbars="shared")
    fig, problems = cp.compose(lay, panels, None, draw_panel=draw)
    assert len(problems) == 1 and problems[0].startswith("One shared colorbar")
    assert "Panel 1" in problems[0]
    assert all(not mr.colorbar_axes(s) for s in fig.subfigs), "no wrong colorbar drawn"
    try:
        cp.save(str(tmp_path / "x.png"), lay, panels, None, draw_panel=draw, strict=True)
    except cp.ColorsDiffer as exc:
        assert "Panel 1" in str(exc)
    else:
        raise AssertionError("a strict save stops")
    assert not os.path.exists(str(tmp_path / "x.png"))
    # Not strict (the preview): drawn without it, the problem said.
    assert cp.save(str(tmp_path / "y.png"), lay, panels, None, draw_panel=draw)


def test_match_colors_copies_the_colors():
    panels = _panels(3)
    ids = list(panels)
    src = panels[ids[0]]
    s = src["layers"][0].setdefault("settings", {})
    s.update(cmap="RdBu_r", reverse=True)
    panels[ids[1]]["layers"][0].setdefault("settings", {})["cmap"] = "viridis"
    panels[ids[1]]["layers"][0]["settings"]["cbar_label"] = "kept"
    src["held"] = {"0": [-3.0, 3.0]}
    changed = cp.match_colors(panels, ids[0])
    assert sorted(changed) == sorted(ids[1:])
    for pid in ids[1:]:
        got = panels[pid]["layers"][0]["settings"]
        assert got["cmap"] == "RdBu_r" and got["reverse"] is True
        assert panels[pid]["held"]["0"] == [-3.0, 3.0]
    assert panels[ids[1]]["layers"][0]["settings"]["cbar_label"] == "kept", \
        "only the colors are copied"
    assert cp.match_colors(panels, "nope") == []


def test_source_and_outer_sides():
    panels = {"a": {"aspect": 0.5}, "b": {"aspect": 0.5}, "c": {"aspect": 0.5}}
    lay = cp.Layout(rows=2, cols=2, cells=["a", "b", "c", ""])
    assert cp.source_id(lay, panels) == "a"
    lay.shared_source = "c"
    assert cp.source_id(lay, panels) == "c"
    lay.shared_source = "gone"
    assert cp.source_id(lay, panels) == "a"
    a = cp.outer_sides(lay, panels, 0, 0)
    assert a["left"] and a["top"] and not a["right"] and not a["bottom"], a
    b = cp.outer_sides(lay, panels, 0, 1)
    assert b["right"] and b["top"] and not b["left"], b
    assert b["bottom"], "nothing below b: its bottom is an outer edge"
    c = cp.outer_sides(lay, panels, 1, 0)
    assert c["left"] and c["bottom"] and not c["top"], c
    back = cp.Layout.from_dict(cp.Layout(colorbars="shared", shared_where="right",
                                         outer_labels=True).to_dict())
    assert back.colorbars == "shared" and back.shared_where == "right" and back.outer_labels
    assert cp.Layout(colorbars="x", shared_where="y").colorbars == "each"


@TS.with_fakes
def test_preview_panels_are_pictures_drawn_once(tmp_path):
    """The preview (stand_ins): each panel drawn once as a picture, its margins
    measured then; moving a panel places the pictures and draws none again."""
    panels = _panels(2)
    ids = list(panels)
    layers = TS._layers()[:1]
    cp.forget_stand_ins()
    real_layers, real_render = cp.panel_layers, cp.render_stand_in
    drawn = []

    def counted(*a, **k):
        drawn.append(a[0]["id"])
        return real_render(*a, **k)
    cp.panel_layers = lambda panel, store: (layers, [])
    cp.render_stand_in = counted
    try:
        lay = cp.Layout(rows=1, cols=2, cells=ids, width_mm=180.0)
        path = str(tmp_path / "preview.png")
        problems = cp.save(path, lay, panels, None, fmt="png", dpi=60, stand_ins=True)
        assert problems == [], problems
        assert sorted(drawn) == sorted(ids), "each panel drawn once"
        assert all(max(p["trim"]) > 0 for p in panels.values()), "margins measured"
        W, H, items = cp.placement(lay, panels)
        moved = cp.place(lay, panels, items[0]["key"], [items[0]["x"] + 0.2, items[0]["y"],
                                                         items[0]["w"], items[0]["h"]])
        cp.save(path, moved, panels, None, fmt="png", dpi=60, stand_ins=True)
        assert len(drawn) == 2, "moved: the pictures placed, nothing drawn again"
        assert cp.stand_in_dpi(60, 0.5) == 50 and cp.stand_in_dpi(1000, 1.0) == cp.STAND_IN_DPI_MAX
    finally:
        cp.panel_layers, cp.render_stand_in = real_layers, real_render
        cp.forget_stand_ins()


@TS.with_fakes
def test_shaded_fields_as_an_image_in_a_multipanel_pdf(tmp_path):
    panels = _panels(2)
    ids = list(panels)
    layers = TS._layers()[:1]

    def draw(panel, sub, w_px, h_px, bars_out=None):
        from esdtools.render.figure import build_figure
        build_figure(panel["map"], layers, w_px, h_px, 100.0, panel["options"], into=sub,
                     bars_out=bars_out)
    lay = cp.Layout(rows=1, cols=2, cells=ids, width_mm=180.0)
    vec, img = str(tmp_path / "v.pdf"), str(tmp_path / "i.pdf")
    cp.save(vec, lay, panels, None, fmt="pdf", dpi=150, draw_panel=draw)
    cp.save(img, lay, panels, None, fmt="pdf", dpi=150, draw_panel=draw, fields_as_image=True)
    assert b"/Subtype /Image" in open(img, "rb").read()
    assert b"/Subtype /Image" not in open(vec, "rb").read()
