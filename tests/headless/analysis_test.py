"""Climate Analysis: its sidebar and pages, the Home tiles, the Data page, the
region picker (presets, typed boxes, edges) and settings kept between sessions."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from esdtools.tools.analysis import app as A  # noqa: E402
from esdtools.tools.analysis import catalog as cat  # noqa: E402

# -- the catalog's region parser ---------------------------------------------------
assert cat.parse_box("Niño 3.4")[0] == (-170, -120, -5, 5)
assert cat.parse_box("nao")[0] == (-90, 40, 20, 80)
assert cat.parse_box("5S-5N, 170W-120W")[0] == (-170, -120, -5, 5)
assert cat.parse_box("-170, -120, -5, 5")[0] == (-170, -120, -5, 5)
assert cat.parse_box("nowhere")[0] is None
assert cat.parse_box("0, 10, 50, 100")[0] is None, "latitude out of range"
assert cat.box_text((110, 260, 20, 70)) == "110°E–100°W, 20°N–70°N"

# -- the window --------------------------------------------------------------------
w = A.ClimateAnalysis(grouped=False)   # one by one (analysis_topics_test: by topic)
raw = [b.full_text.strip() for b in w.nav_buttons]
assert "Trends && detrending" in raw, "a single & would underline the next letter"
titles = [t.replace("&&", "&") for t in raw]
print("sidebar:", titles)
assert titles == ["All apps", "Home", "Data", *[a.title for a in sorted(cat.ANALYSES, key=lambda a: a.order)],
                  "Results", "Settings", "How to", "About", "How to cite"], titles
assert w.current_tool() == "home"
assert not w.home_btn.isVisible(), "no Home button on Home"
home = w.home_page
assert len(home.tiles) == len(cat.ANALYSES)

# A tile opens its page.
home.tiles[6].clicked.emit()
assert w.current_tool() == "eof", w.current_tool()
assert w.home_btn.isVisible(), "the Home button on every other page"
w.home_btn.clicked.emit()
assert w.current_tool() == "home"
w.show_tool("eof")
eof = w.page("eof")
# Switches, not checkboxes; options that depend on another show only with it.
from esdtools.tools.analysis.analysis_page import ToggleRow  # noqa: E402
assert isinstance(eof.options.controls["weight"], ToggleRow)
assert not eof.options.is_shown("rotate_n")
eof.options.controls["rotate"].setChecked(True)
assert eof.options.is_shown("rotate_n")
w.show_tool("bootstrap")
boot = w.page("bootstrap").options
assert not boot.is_shown("block"), "block length follows the autocorrelation"
boot.controls["auto_block"].setChecked(False)
assert boot.is_shown("block")
boot.controls["scheme"].set_value("iid")
assert not boot.is_shown("block") and not boot.is_shown("auto_block")
eof.region.edit.setText("PDO")
eof.region._on_typed()
assert eof.region.value() == ((110, 260, 20, 70), "Pacific Decadal Oscillation (PDO)")
eof.region.edges.north.setValue(65)
eof.region._on_edges()
assert eof.region.value() == ((110, 260, 20, 65), "Custom")
assert not eof.run_btn.isEnabled(), "not implemented yet"

# Every page builds.
for tool in A.analysis_tools(False).tools():
    assert w.show_tool(tool.key), tool.key
    assert w.page(tool.key) is not None, tool.key

# The Data page: datasets come and go.
data = w.data_page
assert len(data.editors) == 1 and len(w.session.inputs) == 1
data.add_dataset()
assert [i.name for i in w.session.inputs] == ["Dataset 1", "Dataset 2"]
data._remove(data.editors[0])
assert [i.name for i in w.session.inputs] == ["Dataset 2"]

# Settings are kept between sessions.
states = w.tool_states()
assert states["eof"]["region"]["box"] == (110, 260, 20, 65), states["eof"]
w2 = A.ClimateAnalysis(grouped=False)
w2.saved_pages = {"eof": states["eof"]}
page = w2.page("eof")
assert page.region.value()[0] == (110, 260, 20, 65)
assert page.options.values()["modes"] == 3
print("ANALYSIS OK")
os._exit(0)
