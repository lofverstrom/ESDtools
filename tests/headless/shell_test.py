"""The window shell on its own, with a registry of its own (as Projection
Studio will have): pages and actions in groups, lazy pages, folding."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)

from PySide6.QtWidgets import QLabel  # noqa: E402

from esdtools.tools.registry import Registry, Tool  # noqa: E402
from esdtools.ui.shell import AppShell  # noqa: E402

reg = Registry(groups=("work", "actions", "help"))
built, ran = [], []


def page(name):
    def build(host):
        built.append(name)
        return QLabel(name)
    return build


reg.register(Tool("map", "Map", "map", "work", 10, page("map")))
reg.register(Tool("big", "Big page", "chart", "work", 20, page("big"), lazy=True, fold=True))
reg.register(Tool("copy", "Copy code", "file", "actions", 10, run=lambda host: ran.append(host)))
reg.register(Tool("about", "About", "info", "help", 10, page("about"),
                  show=lambda host, p, req: req.get("ok", True)))
for bad in (Tool("x", "x", group="work"),                                   # neither
            Tool("y", "y", group="work", build=page("y"), run=print),        # both
            Tool("z", "z", group="nowhere", build=page("z"))):              # no such group
    try:
        reg.register(bad)
        raise SystemExit(f"{bad.key} should have been refused")
    except ValueError:
        pass


class Window(AppShell):
    def __init__(self):
        super().__init__()
        self.build_shell("Test app", reg.tools(), logo="map")


w = Window()
print("buttons:", [b.full_text.strip() for b in w.nav_buttons])
assert [b.full_text.strip() for b in w.nav_buttons] == ["All apps", "Map", "Big page", "Copy code", "About"]
assert len(w.nav_rules) == 2 and set(w.actions_nav) == {"copy"}
assert built == ["map", "about"], "lazy pages wait"

assert w.show_tool("map") and w.current_tool() == "map" and not w.is_folded()
assert w.show_tool("big") and built[-1] == "big" and w.is_folded(), "built when shown; folds"
assert w.show_tool("about") and not w.is_folded(), "opens again after"
assert not w.show_tool("about", ok=False) and w.current_tool() == "about"
w.actions_nav["copy"].click()
assert ran == [w], "an action runs with the window, and isn't a page"
assert w.page("copy") is None
w.set_sidebar_folded(True)
w.show_tool("big")
w.show_tool("map")
assert w.is_folded(), "folded by hand stays folded"
print("SHELL OK")
