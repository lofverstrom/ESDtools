import sys
import os
import traceback
sys.path.insert(0, os.path.dirname(__file__))
import fake_pyside6 as F; F.install()
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)
from esdtools.ui import theme; theme.apply_theme("light")
from esdtools.render import overlays as ov
from esdtools.tools.map_workspace.overlay_panel import OverlaysPanel
events = []
p = OverlaysPanel()
p.changed.connect(lambda: events.append("changed"))
p.selectionChanged.connect(lambda: events.append("sel"))
p.toolRequested.connect(lambda k: events.append(("tool", k)))
p.contentChanged.connect(lambda a, b, c: events.append(("content", a, b, c)))
p.message.connect(lambda m: events.append(("msg", m)))
p.set_center_provider(lambda: (10.0, 45.0))
# 1. click every tool chip (the old KeyError: False)
from esdtools.tools.map_workspace.overlay_panel import CANVAS_TOOL  # noqa: E402
for k, chip in p.tool_chips.items():
    chip.click()
    assert events[-1] == ("tool", CANVAS_TOOL.get(k, k)), events[-1]
    assert p._tool == k
    chip.click()
    assert events[-1] == ("tool", ""), events[-1]
print("tool chips ok")
# 2. add at center every kind
for i in range(p.add_kind.count()):
    p.add_kind.setCurrentIndex(i)
    kind = p.add_kind.currentData()
    if kind == "circle":
        # circle outline needs cartopy only for drawing; normalize ok
        pass
    before = len(p.items())
    # click the "Add at the middle" button: find it
    p._add_at_center()
    assert len(p.items()) == before + 1, kind
    assert p.selected_index() == before
    it = p.items()[-1]
    if kind == "gridlabel":                    # (a text item keeping to a gridline)
        assert it["kind"] == "text" and it["grid"] in ("lat", "lon"), it
        continue
    assert it["kind"] == kind, (it, kind)
print("add at center ok:", [it["name"] for it in p.items()])
# 3. drawn geoms from canvas
p.add_drawn({"kind": "rect", "points": [[0, 0], [10, 10]], "size": [], "tool": "rect"})
p.add_drawn({"kind": "polygon", "points": [[0, 0], [10, 0], [5, 5]], "size": []})
p.add_drawn({"kind": "text", "points": [[1, 2]], "size": [], "tool": "text"})
p.add_drawn({"kind": "arrow", "points": [[1, 2], [3, 4]], "size": []})
p.add_drawn({"kind": "rect", "points": [[0, 0], [0.0001, 0.0001]], "size": []})
print("drawn ok; last msg:", [e for e in events if isinstance(e, tuple) and e[0] == "msg"][-1:])
# 4. select each and rebuild editor; poke every widget type
def walk(layout, out):
    for i in range(layout.count()):
        it = layout.itemAt(i)
        if it.widget() is not None:
            out.append(it.widget())
            lay = it.widget().layout()
            if lay is not None: walk(lay, out)
        elif it.layout() is not None:
            walk(it.layout(), out)
    return out
C = p.C
for i in range(len(p.items())):
    p.select(i)
    it = p.items()[i]
    ws = walk(p.editor_box, [])
    n0 = len(events)
    for w in ws:
        if w._deleted if hasattr(w, "_deleted") else False: continue
        try:
            if isinstance(w, C.FloatField):
                w.setText("12.5"); w._commit()
            elif isinstance(w, C.SliderField):
                w.slider.setValue(700); w.slider.sliderReleased.emit()
            elif isinstance(w, C.Segmented):
                if w._buttons: w._buttons[-1][0].click()
            elif isinstance(w, C.ToggleChip):
                w.click()
            elif isinstance(w, F.QLineEdit):
                w.type_and_finish("Hello")
            elif isinstance(w, F.QTableWidget):
                w.item(0, 0).setText("33N")
                w.item(1, 1).setText("bogus")
                w.selectRow(1)
        except Exception:
            print("FAILED on", ov.KIND_NAMES[it["kind"]], type(w).__name__); traceback.print_exc(); raise
    print(ov.KIND_NAMES[it["kind"]], "edits ok,", len(events) - n0, "events; now", {k: v for k, v in p.items()[i].items() if k in ("points","size","great_circle","marker","box","style","label","text")})
# table buttons on polygon
for i, it in enumerate(p.items()):
    if it["kind"] == "polygon":
        p.select(i); break
n = len(p.items()[p.selected_index()]["points"])
p.table.selectRow(0); p._add_point()
assert len(p.items()[p.selected_index()]["points"]) == n + 1
p.table.selectRow(0); p._remove_point()
assert len(p.items()[p.selected_index()]["points"]) == n
for _ in range(5): p.table.selectRow(0); p._remove_point()
print("min points kept:", len(p.items()[p.selected_index()]["points"]), [e for e in events if isinstance(e, tuple) and e[0]=="msg"][-1])
F.QInputDialog.next_multiline = "10, 20\n11N 21E\n12, 22\n13, 23"
p._paste_points(); print("pasted:", p.items()[p.selected_index()]["points"])
F.QInputDialog.next_multiline = "10, 20\nfoo"
p._paste_points(); print("bad paste msg:", events[-1])
# list buttons
p.hide_btn.click(); assert not p.items()[p.selected_index()]["visible"]
p.hide_btn.click(); assert p.items()[p.selected_index()]["visible"]
k = len(p.items()); p.dup_btn.click(); assert len(p.items()) == k + 1
s0 = p.selected_index(); p.down_btn.click(); assert p.selected_index() == s0 - 1
p.up_btn.click(); assert p.selected_index() == s0
p.del_btn.click(); assert len(p.items()) == k and p.selected_index() == -1
# list row selection
p.list.setCurrentRow(2); assert p.selected_index() == 2
# replace from canvas
it = p.items()[2]; p.replace_item(2, ov.moved(it, 5, 5))
# set_items (undo)
saved = p.items(); p.set_items(saved[:3]); assert len(p.items()) == 3
p.set_items([]); p.set_items(saved)
# great default
p.great_chip.click(); assert p.great_default
p._add_at_center(); print("great default applied:", p.items()[-1].get("great_circle"), p.items()[-1]["kind"])
# content sync, cities, daynight
import copy
content = copy.deepcopy(p.cg.default_state()["content"])
p.sync_content(content)
p.city_chips["capitals"].click(); print("city:", events[-1])
p.city_chips["named_cities"].click(); print("named:", events[-1], "dialog:", type(p.city_dialog).__name__)
p.night_chip.click(); print("night:", events[-1])
p._clear_cities(); print("clear:", events[-1][0], sorted(events[-1][2].keys()))
p._reset_cities(); print("reset:", events[-1][:2])
# DayNightDialog is Projection Studio's own (needs a real date widget)
p.delete_all = p._delete_all(); print("after delete all:", len(p.items()))
print("ALL PANEL TESTS PASSED")
