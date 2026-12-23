"""Tools register themselves: the window's sidebar comes from the registry, a tool
added from outside shows up with its page and its saved state, and Projection
Studio opens as a page of the window and sends its map back to the Plot page."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from esdtools.core import map_bridge as mb  # noqa: E402
mb.available = lambda: (True, "")
from esdtools.tools import registry  # noqa: E402
from PySide6.QtWidgets import QLabel  # noqa: E402

# A tool from "outside", registered before the window opens.
built, restored = [], {}


def build_demo(host):
    built.append(host)
    return QLabel("demo page")


registry.register(registry.Tool(
    key="demo", title="Demo tool", icon="wind", group="studios", order=50, build=build_demo,
    save=lambda host, page: {"answer": 42},
    restore=lambda host, page, value: restored.update(value)))

from esdtools.app import window  # noqa: E402
w = window.MainWindow()
titles = [b.full_text.strip() for b in w.nav_buttons]
print("sidebar:", titles)
assert titles == ["All apps", "Load Data", "Pre-process", "Plot",
                  "Demo tool", "Multi-panel", "Movie", "Export data", "Exercise", "Settings", "How to", "About",
                  "How to cite"], titles
assert len(w.nav_rules) == 5, "a line between each of the six groups (Exercise: its own)"
assert built == [w], "a tool that isn't lazy is built with the window"
assert registry.host() is w

# Pages switch through the registry; the sidebar follows.
assert w.show_tool("settings") and w.current_tool() == "settings"
# (Settings is made when first shown, in the place kept for it: its holder.)
assert w.pages.currentWidget() in (w.settings_page, w._holders.get("settings")) \
    and w.nav["settings"].isChecked()
w.show_load()
assert w.current_tool() == "load"
assert not w.show_tool("no such tool")

# Saved with the plot, and handed back.
states = w.tool_states()
print("tool states:", states)
assert states == {"demo": {"answer": 42}}
notes = w.restore_tool_states({"demo": {"answer": 7}, "gone": {}})
assert restored == {"answer": 7} and len(notes) == 1, (restored, notes)

# Colormap Studio: a lazy page, made the first time it shows (here it can't
# build, with no real Qt for its matplotlib canvas: the page says why), and
# the sidebar folds while it shows.
assert "colormap_studio" not in w._tool_pages
assert "colormap_studio" not in w.nav, "no sidebar button: a layer opens it"
assert w.show_tool("colormap_studio"), "shown when asked for"
assert "colormap_studio" in w._tool_pages
assert w.current_tool() == "colormap_studio"
assert not any(sc.isEnabled() for sc in w._shortcuts), "the Studio's shortcuts win"
assert w._folded, "the sidebar folds for a Studio"
w.show_tool("settings")
assert not w._folded, "... and opens again after"
assert all(sc.isEnabled() for sc in w._shortcuts)

# Projection Studio opens on this map in a window of its own; its Apply sends
# the map back (projection and view; the plot's overlays and titles stay).
sent = []
plot = w.plot_page
plot.projection_host.launch = lambda folder, payload, *a, **k: sent.append(payload) or True
plot.open_projection_studio()
assert sent and sent[0]["map"]["projection"] == plot.map_panel.state()["projection"]
assert "annotations" in sent[0]["figure"] and "titles" in sent[0]["figure"], "overlays go too"
from esdtools.core import map_bridge as mb2  # noqa: E402
back = mb2.with_projection(plot.map_panel.state(), "Robinson")
plot.projection_host.received.emit({"map": back})
assert plot.map_panel.state()["projection"] == "Robinson", "Apply came back"

# Load projection: a map saved from Projection Studio.
import json, tempfile  # noqa: E401,E402
from esdtools.tools.projection_studio import app as studio_app  # noqa: E402
path = os.path.join(tempfile.mkdtemp(), "map.json")
with open(path, "w") as fh:
    json.dump({"format": studio_app.MAP_FORMAT,
               "map": mb2.with_projection(plot.map_panel.state(), "Mollweide"), "figure": {}}, fh)
assert plot.load_map_file(path) and plot.map_panel.state()["projection"] == "Mollweide"
with open(path, "w") as fh:
    fh.write("[]")
assert not plot.load_map_file(path)
# Projection Studio and Theme Builder open as pages of this window, with no
# sidebar buttons of their own.
assert "projection_studio" not in w.nav and "theme_builder" not in w.nav
replies = []
assert w.show_tool("projection_studio", payload={"map": plot.map_panel.state(), "figure": {}},
                   reply=lambda d, c=None: replies.append(d))
studio = w.page("projection_studio").window
assert studio is not None and studio.embedded
assert not w.sidebar.isVisible(), "Plot Studio's sidebar hides: Projection Studio has one"
studio.topbar_actions()["apply"]()
assert replies and "map" in replies[0]
studio.topbar_actions()["apply_close"]()
assert w.current_tool() == "plot", "Apply & go back"
assert w.sidebar.isVisible(), "and it comes back"

os.environ["ESDTOOLS_THEME_DIR"] = tempfile.mkdtemp()
w.show_tool("settings")
w.settings_page.open_theme_builder()
assert w.current_tool() == "theme_builder"
builder = w.page("theme_builder").window
restarted = []
w.restart_keeping_plot = lambda: restarted.append(1) or True
builder.doc.set_name("Harbor")
builder.use_theme()
assert w.settings_page._controls["ui_theme"].currentData() == "user:harbor:" + builder.doc.mode
assert "next start" in w.settings_page.theme_note.text() and not restarted
builder.use_theme(restart=True)
assert restarted == [1], "Apply & restart"
builder.apply_and_go_back()
assert w.current_tool() == "settings"
print("TOOLS OK")
os._exit(0)
