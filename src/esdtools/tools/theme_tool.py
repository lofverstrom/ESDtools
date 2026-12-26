"""
theme_tool.py

Theme Builder as a page of Plot Studio's window (a tool: see registry.py),
opened from Settings > Appearance, the way Colormap Studio opens from a
layer. It has Apply (install the theme and choose it), Apply & restart
(Plot Studio starts again in the new theme, with the plot as it was) and
Apply & go back (to Settings). Themes take effect at the next start: the
windows read their colors once, when they are made.

With Settings > Studios open "In their own window" it runs as a separate
program instead (theme_plugin.py).
"""
from __future__ import annotations

from esdtools.tools import registry
from esdtools.tools.studio_page import StudioPage


def _make(send, done):
    from esdtools.tools.theme_builder.app import build_window
    return build_window(None, send=send, embedded=True, done=done)


def _begin(window, payload, fresh: bool):
    if fresh:
        window.load_theme_key(str((payload or {}).get("theme") or ""))


def _build(_host):
    return StudioPage("Theme Builder", _make, _begin)


def _show(_host, page: StudioPage, request) -> bool:
    if not page.ensure():
        return "payload" not in request
    if "payload" in request:
        page.start(request["payload"], request.get("reply"), request.get("context"),
                   back=request.get("back", "settings"))
    return True


registry.register(registry.Tool(
    key="theme_builder", title="Theme Builder", icon="palette", group="app",
    order=20, build=_build, show=_show, lazy=True, own_shortcuts=True, fold=True,
    hidden=True, tip="Make a theme of your own, light and dark"))
