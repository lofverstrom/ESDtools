"""
registry.py

The pages of Plot Studio's window, by name: the sidebar is built from
what registers here, so a new tool is one new file and no change to the
window.

A page registers itself with `register(Tool(...))` when its module is
imported. The window's own pages (Load Data, Pre-process, Plot, Movie,
Export data, Settings, How to, About, How to cite) are registered by
app/pages.py, which the window imports; `discover()` then imports

* every module in this folder whose name ends in `_tool` (colormap_tool.py,
  ...);
* any installed package that names a module under the entry point group
  "esdtools.tools" (a tool that lives outside Plot Studio).

A Tool says what the sidebar shows (title, icon, group, order) and how its
page is made and shown (the window, ui/shell.py, does the rest):

    build(host) -> QWidget            makes the page (once; `lazy` tools the
                                      first time they are shown)
    show(host, page, request) -> bool called before the page is shown;
                                      False keeps the page that was showing.
                                      `request` is what the caller passed to
                                      host.show_tool(key, **request)
    save(host, page) -> JSON          kept in a saved plot (.pstudio), under
    restore(host, page, value)        "tools" -> key, and handed back on load
    close(host, page)                 when the window closes

`host` is the main window. What a tool may use of it:

    host.layers, host.store           the layers (LayerSpec) and open files
    host.show_tool(key, **request)    show a page (returns False if it didn't)
    host.page(key)                    a page, built if need be (None if unknown)
    host.statusBar().showMessage(text, ms)

No Qt in here: the registry is only names and functions.
"""
from __future__ import annotations

import importlib
import pkgutil
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional

#: Sidebar groups, top to bottom, with a thin line between them.
GROUPS = ("data", "studios", "output", "learn", "app", "help")
#: The entry point group an outside package registers its tools under.
ENTRY_POINT_GROUP = "esdtools.tools"


@dataclass
class Tool:
    key: str
    title: str
    icon: str = "layers"                  # a name from ui/icons.py
    group: str = "studios"                # one of GROUPS
    order: int = 100                      # within the group, smallest first
    build: Optional[Callable[[Any], Any]] = None
    show: Optional[Callable[[Any, Any, Dict[str, Any]], Optional[bool]]] = None
    save: Optional[Callable[[Any, Any], Any]] = None
    restore: Optional[Callable[[Any, Any, Any], None]] = None
    close: Optional[Callable[[Any, Any], None]] = None
    lazy: bool = False
    #: The sidebar button's tooltip (its title is shown anyway).
    tip: str = ""
    #: True for pages that take the keyboard for themselves (the Studios):
    #: the window's own shortcuts (Ctrl+S, Ctrl+O, ...) are off while they show.
    own_shortcuts: bool = False
    #: True for pages that want the whole width: the sidebar folds while they show.
    fold: bool = False
    #: An action instead of a page: run(host) when its button is clicked
    #: (e.g. Copy code); it has no `build`.
    run: Optional[Callable[[Any], None]] = None
    #: A page with no sidebar button: shown only when something asks for it
    #: (Colormap Studio, from a layer's Colormap card).
    hidden: bool = False
    #: The window's sidebar goes away while this page shows (a page with a
    #: sidebar of its own: Projection Studio inside Plot Studio).
    hide_sidebar: bool = False


class Registry:
    """A set of tools, for one app's sidebar (Plot Studio's is the
    module-level one below; Projection Studio has its own)."""

    def __init__(self, groups=GROUPS):
        self.groups = tuple(groups)
        self._tools: Dict[str, Tool] = {}

    def register(self, tool: Tool, replace: bool = False) -> Tool:
        """Add a tool. A second tool with the same key is refused unless `replace`."""
        if not tool.key or (tool.build is None) == (tool.run is None):
            raise ValueError("a tool needs a key, and a build function (a page) or a "
                             "run function (an action)")
        if tool.group not in self.groups:
            raise ValueError(f"{tool.key}: group must be one of {', '.join(self.groups)}")
        if tool.key in self._tools and not replace:
            raise ValueError(f"a tool called {tool.key!r} is registered already")
        self._tools[tool.key] = tool
        return tool

    def unregister(self, key: str) -> None:
        self._tools.pop(key, None)

    def get(self, key: str) -> Optional[Tool]:
        return self._tools.get(key)

    def tools(self) -> List[Tool]:
        """Every registered tool, in sidebar order."""
        return sorted(self._tools.values(),
                      key=lambda t: (self.groups.index(t.group), t.order, t.title))


#: Plot Studio's own tools (the main window's sidebar).
_default = Registry()
_host: Any = None
_discovered = False
_problems: List[str] = []


def register(tool: Tool, replace: bool = False) -> Tool:
    """Add a tool to Plot Studio's sidebar (see Registry.register)."""
    return _default.register(tool, replace)


def unregister(key: str) -> None:
    _default.unregister(key)


def get(key: str) -> Optional[Tool]:
    return _default.get(key)


def tools() -> List[Tool]:
    """Every tool of Plot Studio's sidebar, in order."""
    return _default.tools()


def discover() -> List[str]:
    """Import the modules that register tools (see the module docstring), once.
    Returns what couldn't be loaded, as messages; a broken tool never stops
    the window from opening."""
    global _discovered
    if _discovered:
        return list(_problems)
    _discovered = True
    from esdtools import tools as pkg
    names = [f"{pkg.__name__}.{m.name}" for m in pkgutil.iter_modules(pkg.__path__)
              if m.name.endswith("_tool")]
    for name in names:
        try:
            importlib.import_module(name)
        except Exception as exc:              # noqa: BLE001 - reported, not fatal
            _problems.append(f"{name}: {exc}")
    try:
        from esdtools.core import plugins   # importlib.metadata only when some package offers any
        found = ()
        if plugins.declared(ENTRY_POINT_GROUP):
            from importlib.metadata import entry_points
            found = entry_points(group=ENTRY_POINT_GROUP)
        for ep in found:
            try:
                ep.load()
            except Exception as exc:          # noqa: BLE001
                _problems.append(f"{ep.name}: {exc}")
    except Exception:                         # noqa: BLE001 - no metadata: no outside tools
        pass
    return list(_problems)


def set_host(host: Any) -> None:
    """The window tells the registry it is up, so tools can ask for each other."""
    global _host
    _host = host


def host() -> Any:
    """The main window, or None (a Studio on its own, the tests)."""
    return _host


def show(key: str, **request) -> bool:
    """Show tool `key` in the main window; False if there is no window, no such
    tool, or its show hook said no."""
    if _host is None or _default.get(key) is None:
        return False
    return bool(_host.show_tool(key, **request))
