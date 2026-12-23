"""Find extremes (core/extremes.py, Overlays › Find extremes): on a Section
or Hovmöller, in a box or the whole plot, grid cells apart; the marks kept,
checked, drawn and cleared."""
import types

import common
import os  # noqa: E402
import tempfile  # noqa: E402
import numpy as np  # noqa: E402

HERE, ROOT, SRC, F = common.HERE, common.ROOT, common.SRC, common.F
from common import src

import matplotlib.pyplot as plt
from esdtools.core import extremes as ex
from esdtools.render import defaults as D


def _section():
    x = np.linspace(0, 1000, 41)                 # km along the section
    y = np.linspace(1000, 100, 19)               # hPa
    X, Y = np.meshgrid(x, y)
    z = (np.exp(-((X - 250) ** 2 / 8e3 + (Y - 500) ** 2 / 8e3))
         + 0.8 * np.exp(-((X - 750) ** 2 / 8e3 + (Y - 300) ** 2 / 8e3)))
    return x, y, z


def check_search_on_a_section():
    x, y, z = _section()
    found = ex.search_box(z, x, y, None, ex.ExtremeOptions(count=2))
    assert [round(e.lon) for e in found] == [250, 750], [e.lon for e in found]
    found = ex.search_box(z, x, y, (600, 1000, 100, 1000), ex.ExtremeOptions(count=2))
    assert len(found) == 1 and round(found[0].lon) == 750
    # Simply the highest values, side by side unless kept apart by grid cells.
    near = ex.search_box(z, x, y, None, ex.ExtremeOptions(count=2, local=False))
    assert max(abs(a - b) for a, b in zip(near[0].index, near[1].index, strict=True)) == 1
    apart = ex.search_box(z, x, y, None,
                          ex.ExtremeOptions(count=2, local=False, distance_cells=5))
    assert round(apart[1].lon) == 750
    assert ex.ExtremeOptions.from_dict({"distance_cells": "3"}).distance_cells == 3


def check_marks_on_the_plot():
    from esdtools.render import section_render as S
    from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel
    x, y, z = _section()
    sec = types.SimpleNamespace(index=0, view="section", z=z, lon=x, lat=y, units="K",
                                kind="filled")
    op = OverlaysPanel()
    op.set_field_provider(lambda: [("T", sec)])
    assert op.plot_mode()
    op.find_count.set_value(2)
    added = op.find_in_plot(None)
    assert [m["name"] for m in added] == ["Max 1", "Max 2"] and added[0]["label"].endswith("K")
    op.set_marks(op.marks() + [{"x": "bad"}])
    assert len(op.marks()) == 2, "bad marks dropped"
    opts = D.options_for({"marks": op.marks()})
    fig, ax = plt.subplots()
    S.draw_marks(ax, opts["marks"])
    assert len(ax.lines) == 2 and len(ax.texts) == 2
    op.clear_marks()
    assert op.marks() == []
    assert '"marks": self.marks_options()' in src("tools", "plotter", "plot_page.py")
    assert "canvas.sectionBoxDrawn.connect(op.find_in_plot)" in src(
        "tools", "map_workspace", "workspace.py")


def check_copy_levels_modes_find():
    """Copy levels, modes default, layer info scroll, Find extremes, temporary data (headless)."""

    from esdtools.core import map_bridge as mb  # noqa: E402
    mb.available = lambda: (True, "")
    from esdtools.core import bridge  # noqa: E402
    from esdtools.core import data_model as dm  # noqa: E402
    from esdtools.render import map_render as mr  # noqa: E402
    from esdtools.render import overlays as ov  # noqa: E402
    from esdtools.tools.plotter import plot_page  # noqa: E402
    from esdtools.tools.plotter import layer_panel as lp  # noqa: E402

    lat = np.linspace(-80, 80, 33)
    lon = np.linspace(0, 355, 72)
    LON, LAT = np.meshgrid(lon, lat)
    # Two warm bumps (a big one at 60E 10N, a small one at 120E -20S) and a cold one.
    z = (30 * np.exp(-(((LON - 60) / 15) ** 2 + ((LAT - 10) / 10) ** 2))
         + 12 * np.exp(-(((LON - 120) / 10) ** 2 + ((LAT + 20) / 8) ** 2))
         - 20 * np.exp(-(((LON - 250) / 15) ** 2 + ((LAT - 40) / 10) ** 2)) + 280)


    def layer_data(i, kind, name):
        spec = dm.LayerSpec(name=name, variable="tas", plot_type=kind)
        d = mr.LayerData(index=i, kind=kind, name=name, lon=lon, lat=lat,
                         z=np.ma.masked_array(z.copy()), units="K", label=f"{name} label",
                         when="", settings=mr.settings_for(kind, spec.settings))
        return spec, d


    # -- (1) Copy levels: filled -> contour and back ------------------------------------
    s1, d1 = layer_data(0, "filled", "Fill")
    s2, d2 = layer_data(1, "contour", "Lines")
    p1 = lp.LayerPanel(s1, "fill", data=d1)
    p2 = lp.LayerPanel(s2, "lines", data=d2)
    assert hasattr(p1, "copy_levels_combo") and hasattr(p2, "copy_levels_combo")
    assert not p1.copy_levels_row.isVisible(), "nothing to copy from yet"
    p1.level_sources = lambda: [("Lines", p2)]
    p2.level_sources = lambda: [("Fill", p1)]
    p1.refresh_level_sources(); p2.refresh_level_sources()
    assert p1.copy_levels_row.isVisible() and p2.copy_levels_combo.currentText() == "Fill"
    p1._set_many(range="manual", levels_text="270, 275, 280, 285, 290, 295, 300, 305, 310",
                 levels_as="edges")
    want = [float(v) for v in p1.current_levels()[0]]
    assert p2.copy_levels() is True
    assert p2.s["range"] == "manual", p2.s["range"]
    got = [float(v) for v in p2.current_levels()[0]]
    assert np.allclose(got, want), (got, want)
    assert "copied from Fill" in p2.copy_levels_note.text(), p2.copy_levels_note.text()
    # ... and back: contour levels into the filled layer.
    p2._set_many(levels_text="272, 282, 292, 302")
    assert p1.copy_levels() is True
    assert np.allclose([float(v) for v in p1.current_levels()[0]], [272, 282, 292, 302]), \
        p1.current_levels()
    print("copy levels ok")

    # -- the page: modes default, layer info scroll, Find extremes ---------------------
    page = plot_page.PlotPage()
    op = page.overlay_panel
    assert op.mode_combo.currentData() == "" and op.mode_combo.currentText() == "None"
    assert not op.mode_add_btn.isEnabled()
    assert op._add_mode_box() is None and op.items() == []
    op.mode_combo.setCurrentIndex(1)
    assert op.mode_add_btn.isEnabled()
    op.mode_combo.setCurrentIndex(0)
    print("modes default ok")

    specs, datas = [], []
    for i in range(7):
        s, d = layer_data(i, "filled" if i == 0 else "contour", f"L{i + 1}")
        specs.append(s); datas.append(d)
    page._show_layers(specs, None, datas, [])
    page._update_layer_info()
    assert page.layer_info_rows == 7
    cap = plot_page.LAYER_INFO_LINES * plot_page.LAYER_INFO_LINE_H + 6
    assert page.layer_info_scroll.maximumHeight() <= cap, page.layer_info_scroll.maximumHeight()
    # Each layer panel offers the others' levels.
    names = [page._panels[0].copy_levels_combo.itemText(i)
             for i in range(page._panels[0].copy_levels_combo.count())]
    assert names == [f"L{i}" for i in range(2, 8)], names
    print("layer info + level sources ok")

    # Find extremes: the layers on the map.
    assert [n for n, _d in page.find_fields()] == [f"L{i}" for i in range(1, 8)]
    assert op.find_layer.count() == 7 and op.find_layer.isEnabled()
    c = page.view.canvas
    op.find_count.set_value(3)
    op.find_chips["rect"].click()
    assert op._find_tool == "rect" and "rect" in (c._ov_tool, c.draw_tool)
    # The map switches the tool off just before it hands over the region.
    c.set_overlay_tool("")
    assert op._find_tool == "rect", "stays armed for the region"
    c.shapeDrawn.emit({"kind": "rect", "points": [[20, -60], [180, 60]], "size": []})
    items = op.items()
    assert [it["name"] for it in items] == ["Max 1", "Max 2"], [it["name"] for it in items]
    big, small = items
    assert abs(big["points"][0][0] - 60) < 6 and abs(big["points"][0][1] - 10) < 6, big["points"]
    assert abs(small["points"][0][0] - 120) < 6 and abs(small["points"][0][1] + 20) < 6
    assert big["value_kind"] == "max" and big["value_units"] == "K" and big["value_layer"] == "L1"
    assert abs(big["value"] - z.max()) < 1e-6 and big["label"].endswith(" K"), big["label"]
    assert big["marker"] == "^" and "value_prominence" in big
    assert op._find_tool == "" and not op.find_chips["rect"].isChecked()
    # The values ride along with the markers (undo, saving a plot).
    assert page._annotations[0]["value"] == big["value"]
    assert ov.normalize(big)["value"] == big["value"]
    assert "value" not in ov.normalize(ov.starter("marker", 0, 0)), "ordinary markers: none"
    # The selected marker shows its value and can label itself with it.
    op.select(0)
    assert "Maximum: " in op.value_note.text() and "L1" in op.value_note.text()
    op.value_number_btn.click()
    assert op.items()[0]["label"] == big["label"].replace(" K", ""), op.items()[0]["label"]
    # Prominence leaves out the small bump; minima; no labels; a circle.
    op._delete_all()
    op.find_prom.setText("20")
    op.find_chips["rect"].click()
    c.shapeDrawn.emit({"kind": "rect", "points": [[20, -60], [180, 60]], "size": []})
    assert [it["name"] for it in op.items()] == ["Max 1"], [it["name"] for it in op.items()]
    op.find_prom.setText("")
    op.find_kind.set_value("min")
    op.find_label.setChecked(False)
    op.find_count.set_value(1)
    op.find_chips["circle"].click()
    c.overlayPlaced.emit({"kind": "circle", "points": [[250, 40]], "size": [2500.0],
                          "tool": "circle"})
    mins = [it for it in op.items() if it.get("value_kind") == "min"]
    assert len(mins) == 1 and mins[0]["label"] == "" and mins[0]["marker"] == "v"
    assert abs(mins[0]["value"] - z.min()) < 1e-6
    assert abs(mins[0]["points"][0][1] - 40) < 6
    # Height: no minimum below 200 K in there.
    msgs = []
    op.message.connect(msgs.append)
    op.find_height.setText("200")
    op.find_chips["ellipse"].click()
    c.shapeDrawn.emit({"kind": "ellipse", "points": [[250, 40]], "size": [20, 15]})
    assert len(op.items()) == 2 and "No extremes" in msgs[-1], msgs
    op.find_height.setText("")
    # An ordinary rectangle afterwards is a rectangle again.
    op.tool_chips["rect"].click()
    c.shapeDrawn.emit({"kind": "rect", "points": [[0, 0], [10, 10]], "size": []})
    assert op.items()[-1]["kind"] == "rect"
    # No data: the tool says so and doesn't switch on.
    page._show_layers([], None, [], [])
    assert op.find_layer.count() == 1 and not op.find_layer.isEnabled()
    op._pick_find("rect")
    assert op._find_tool == "" and "Plot some data" in msgs[-1]
    print("find extremes ok")

    # -- (5) Saving a plot whose data is a temporary hand-over copy ---------------------
    from esdtools.app import window  # noqa: E402
    temp = os.path.join(bridge.handover_folder(), "EOF_of_T-1a2b3c4d.nc")
    with open(temp, "wb") as f:
        f.write(b"CDF\x01 fake")
    assert bridge.is_handover(temp) and not bridge.is_handover(os.path.join(ROOT, "x.nc"))
    assert bridge.keep_name(temp) == "EOF_of_T.nc"
    cp = window.MainWindow()
    cp.layers[0].path = temp
    cp.layers[0].name = "EOF of T"
    assert cp.temporary_layers() == {temp: [0]}
    loaded = []
    cp.editors[0].load_file = lambda path: loaded.append(path)
    cp._refresh_item = lambda editor: None
    answers = []
    cp.ask_temporary = lambda what, names: answers.append((what, names)) or answers_next.pop(0)
    answers_next = ["cancel"]
    assert cp.keep_temporary_data("plot") is False and answers[-1][0] == "plot"
    assert "EOF of T (EOF_of_T-1a2b3c4d.nc)" in answers[-1][1]
    answers_next = ["anyway"]
    assert cp.keep_temporary_data("script") is True and cp.layers[0].path == temp
    out = tempfile.mkdtemp()
    answers_next = ["keep"]
    assert cp.keep_temporary_data("plot", choose=lambda t: "") is False, "save dialog cancelled"
    answers_next = ["keep"]
    target = os.path.join(out, "mine")
    assert cp.keep_temporary_data("plot", choose=lambda t: target) is True
    assert cp.layers[0].path == target + ".nc" and os.path.isfile(target + ".nc")
    assert loaded == [target + ".nc"] and cp.temporary_layers() == {}
    answers_next = []
    assert cp.keep_temporary_data("plot") is True, "nothing temporary: no question"
    os.remove(temp)
    print("temporary data ok")


common.checks(check_search_on_a_section, check_marks_on_the_plot, check_copy_levels_modes_find, name="find extremes")
