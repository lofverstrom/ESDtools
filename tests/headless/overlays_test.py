"""The Overlays tab: shapes more than halfway round the globe and round a pole; a Section along any line."""
import common  # noqa: F401  (the stand-in Qt, the paths)
import os  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F


def check_shapes_round_the_globe():
    """Shapes more than halfway round the globe, and around a pole (headless)."""
    from esdtools.render import overlays as ov  # noqa: E402
    from esdtools.core import extremes as ex  # noqa: E402
    from esdtools.tools.map_workspace import canvas as plot_canvas  # noqa: E402
    Qt = F.QtCore.Qt
    K = plot_canvas.classes()
    view = K["PlotMapView"]()
    c = view.canvas


    def wrap(v):
        return (v + 180.0) % 360.0 - 180.0


    # A map 2 px per degree whose longitudes read -180..180, like a real one.
    c._to_screen = lambda lons, lats: (np.asarray(lons, float) * 2 + 500,
                                       500 - np.asarray(lats, float) * 2)
    c._lonlat = lambda pos: (wrap((pos.x() - 500) / 2.0), (500 - pos.y()) / 2.0)
    c._inside = lambda pos: True
    log = []
    for name in ("overlayEdited", "shapeDrawn"):
        getattr(c, name).connect(lambda *a, n=name: log.append((n,) + a))


    class Ev:
        def __init__(self, x, y, btn=Qt.LeftButton):
            self.p = F.QPointF(x, y); self.b = btn
        def position(self): return self.p
        def button(self): return self.b
        def modifiers(self): return F._Flags(set())
        def accept(self): pass
        def ignore(self): pass


    def P(lon, lat):
        return 500 + 2 * lon, 500 - 2 * lat


    def drag(a, b, steps=20):
        x0, y0 = P(*a); x1, y1 = P(*b)
        c.mousePressEvent(Ev(x0, y0))
        for t in np.linspace(0, 1, steps + 1)[1:]:
            c.mouseMoveEvent(Ev(x0 + (x1 - x0) * t, y0 + (y1 - y0) * t))
        c.mouseReleaseEvent(Ev(x1, y1))


    def last(name):
        return next(e for e in reversed(log) if e[0] == name)


    # -- (1) a rectangle corner dragged more than halfway round stays that wide ----------
    rect = ov.normalize({"kind": "rect", "points": [[-10, 0], [10, 20]]})
    c.set_overlays([rect], 0)
    drag((10, 0), (200, 0))                     # east corner, 190 degrees east
    pts = last("overlayEdited")[2]["points"]
    assert pts[0][0] == -10 and abs(pts[1][0] - 200) < 1e-6, pts
    assert abs(ov.normalize({"kind": "rect", "points": pts})["points"][1][0] - 200) < 1e-6
    # Moved 200 degrees east, it stays 210 wide.
    c.set_overlays([last("overlayEdited")[2]], 0)
    drag((95, 10), (295, 10), steps=40)
    pts = last("overlayEdited")[2]["points"]
    assert abs((pts[1][0] - pts[0][0]) - 210) < 1e-6, pts
    # The model alone: a corner past 180 degrees from where it was.
    r2 = ov.drag(rect, ("corner", 1), (10, 0), (250, 0))
    assert r2["points"] == [[-10, 0], [250, 20]], r2["points"]
    r3 = ov.drag(rect, ("corner", 1), (10, 0), (500, 0))
    assert r3["points"][1][0] - r3["points"][0][0] == 360, "at most all the way round"
    # An oval's half-width past 90 degrees (a 200-degree-wide oval).
    oval = ov.normalize({"kind": "ellipse", "points": [[0, 0]], "size": [20, 10]})
    assert ov.drag(oval, ("rx",), (20, 0), (100, 0))["size"] == [100.0, 10]
    print("wide drags ok")

    # -- drawing: a rectangle dragged out over 250 degrees ----------------------------
    c.set_overlays([], -1)
    c.set_draw_tool("rect")
    drag((-100, 0), (150, 30), steps=25)
    d = last("shapeDrawn")[1]
    assert d["kind"] == "rect" and d["points"] == [[-100.0, 0.0], [150.0, 30.0]], d
    item = ov.new_item("rect", d["points"], d["size"])
    assert item["points"][1][0] - item["points"][0][0] == 250, item["points"]
    # ... and the same the other way: from 150 west to -100 is also 250 wide.
    c.set_draw_tool("rect")
    drag((150, 0), (-100, 30), steps=25)
    d = last("shapeDrawn")[1]
    assert abs((d["points"][1][0] - d["points"][0][0]) - 250) < 1e-6, d
    c.set_draw_tool("ellipse")
    drag((-120, 0), (120, 30), steps=25)
    d = last("shapeDrawn")[1]
    assert d["kind"] == "ellipse" and abs(d["size"][0] - 120) < 1e-6, d
    print("wide drawing ok")

    # -- (2) around a pole: a box dragged around the North Pole is the polar cap -------
    pole_at = F.QPointF(500, 500)
    c._screen_point = lambda lon, lat: pole_at if lat == 90 else None
    c._lonlat = lambda pos: (wrap((pos.x() - 500) / 2.0), 60.0)   # the box's sides at 60N
    c.set_draw_tool("rect")
    c.mousePressEvent(Ev(420, 420))
    for x in (440, 480, 520, 560, 580):
        c.mouseMoveEvent(Ev(x, x))
    c.mouseReleaseEvent(Ev(580, 580))
    d = last("shapeDrawn")[1]
    assert d["kind"] == "rect" and d.get("cap"), d
    (lon0, lat0), (lon1, lat1) = d["points"]
    assert (lat0, lat1) == (60.0, 90.0) and lon1 - lon0 == 360, d
    cap = ov.new_item("rect", d["points"], d["size"])
    assert cap["points"][1][0] - cap["points"][0][0] == 360 and cap["points"][1][1] == 90
    c.set_draw_tool("ellipse")
    c.mousePressEvent(Ev(420, 420)); c.mouseMoveEvent(Ev(580, 580)); c.mouseReleaseEvent(Ev(580, 580))
    d = last("shapeDrawn")[1]
    assert d["kind"] == "circle" and d["points"] == [[0.0, 90.0]], d
    assert abs(d["size"][0] - 30 * np.pi / 180 * 6371.0088) < 1, d["size"]
    assert ov.new_item("circle", d["points"], d["size"]) is not None
    print("polar caps ok")

    # The cap and a polygon around the pole hold the right points (Find extremes).
    lat = np.linspace(-90, 90, 37)
    lon = np.linspace(-180, 175, 72)
    LON, LAT = np.meshgrid(lon, lat)
    m = ex.region_mask(cap, LON, LAT)
    assert m[LAT >= 60].all() and not m[LAT < 60].any()
    poly = {"kind": "polygon", "points": [[0, 70], [90, 70], [180, 70], [270, 70]]}
    m = ex.region_mask(poly, np.array([45.0, 45.0, -160.0, 0.0]), np.array([85.0, 60.0, 80.0, 90.0]))
    assert list(m) == [True, False, True, True], m
    south = {"kind": "polygon", "points": [[0, -70], [120, -70], [240, -70]]}
    assert ex.region_mask(south, np.array([10.0, 10.0]), np.array([-89.0, -50.0])).tolist() == \
        [True, False]
    print("pole regions ok")

    # -- the rectangle's editor: all the way round, to the pole -------------------------
    os.environ.setdefault("CP_TEST", "1")
    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel  # noqa: E402
    op = OverlaysPanel()
    op.set_items([{"kind": "rect", "points": [[10, 50], [40, 70]]}])
    op.select(0)
    assert op.rect_round_btn.isEnabled() and op.rect_pole_btn.text() == "To the North Pole"
    op.rect_round_btn.click()
    assert op.items()[0]["points"] == [[10.0, 50.0], [370.0, 70.0]], op.items()[0]["points"]
    assert not op.rect_round_btn.isEnabled()
    op.rect_pole_btn.click()
    assert op.items()[0]["points"] == [[10.0, 50.0], [370.0, 90.0]], op.items()[0]["points"]
    assert not op.rect_pole_btn.isEnabled()
    op.set_items([{"kind": "rect", "points": [[10, -70], [40, -50]]}])
    op.select(0)
    assert op.rect_pole_btn.text() == "To the South Pole"
    op.rect_pole_btn.click()
    assert op.items()[0]["points"] == [[10.0, -90.0], [370.0, -50.0]], op.items()[0]["points"]
    # Typed: -180 to 180 is all the way round.
    op.r_w.set_value(-180); op.r_e.set_value(180); op._edit_rect()
    assert op.items()[0]["points"][1][0] - op.items()[0]["points"][0][0] == 360


def check_section_along_a_path():
    """a Section along any path. Overlays: a Line selected offers "Section along this line", which sends its points; the window adds a Section layer along them, first; Load Data's Dimensions offer "Distance along a path", with the path typed."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    import test_slicing as SL  # noqa: E402
    import test_path_section as TP  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402

    # -- Overlays: a Line's "Section along this line" ------------------------------------------
    from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel  # noqa: E402
    op = OverlaysPanel()
    sent = []
    op.sectionRequested.connect(sent.append)
    op.add_drawn({"kind": "marker", "points": [[0.0, 0.0]], "size": []})
    assert not op.section_btn.isVisible(), "a marker: no section"
    op.add_drawn({"kind": "line", "points": [[-75.0, -10.0], [-60.0, -15.0]], "size": []})
    op.select(1)
    assert op.section_btn.isVisible()
    op.section_btn.clicked[bool].emit(False)
    assert sent == [[[-75.0, -10.0], [-60.0, -15.0]]], sent


    def _store(store):
        ds = TP._field()
        info = dm.DatasetInfo("f.nc", ds, "netcdf")
        for name in ds.variables:
            info.variables[name] = dm.describe_variable(ds, name)
        store._open[dm.normalize_path("f.nc")] = info
        return info


    @SL.with_xr
    def window():
        from esdtools.app import window as W
        cw = W.MainWindow()
        _store(cw.store)
        cw.go_to_plot = lambda: None
        cw.layers[0].path, cw.layers[0].variable = "f.nc", "ta"
        assert cw.section_along([[30.0, -40.0]]) is None, "one point: nothing"
        assert cw.section_along([[30.0, -40.0], [30.0, 40.0]]) == 0
        spec = cw.layers[0]
        assert spec.view == "section" and spec.axes == {"x": "path", "y": "plev"}, spec.axes
        assert spec.where == {"mode": "path", "points": [[30.0, -40.0], [30.0, 40.0]]}
        assert spec.name.endswith("along the line") and len(cw.layers) == 2
        assert cw.layers[1].view == "map", "the map's layer kept"
        spec.variable = "ta"          # (the stand-in combo box chooses nothing: set by hand)
        assert dm.layer_problems(spec, cw.store) == [], dm.layer_problems(spec, cw.store)


    @SL.with_xr
    def dims():
        from esdtools.app.dims_panel import DimsPanel
        store = dm.DatasetStore()
        info = _store(store)
        var = info.variables["ta"]
        layer = dm.LayerSpec(name="T", path="f.nc", variable="ta", view="section")
        panel = DimsPanel()
        panel.set_context(info, var, layer)
        panel.rebuild()
        panel._set_axis("x", "path")
        assert layer.axes == {"x": "path", "y": "plev"}, layer.axes
        assert layer.where == {"mode": "path", "points": []}
        panel.path_edit.setText("30E 40S; 30E 40N")
        panel._on_path_typed()
        assert layer.where["points"] == [[30.0, -40.0], [30.0, 40.0]]
        assert panel.path_edit.text() == "30°E 40°S; 30°E 40°N"
        assert dm.section_problems(layer, var) == []
        panel.path_edit.setText("30E 40S")
        panel._on_path_typed()
        assert "two points" in panel.path_note.text()
        assert layer.where["points"] == [[30.0, -40.0], [30.0, 40.0]], "kept"
        panel._set_axis("x", "lat")
        assert layer.where.get("mode") != "path", "back to latitude: the path goes"


    window()
    dims()


common.checks(check_shapes_round_the_globe, check_section_along_a_path, name="overlays")
