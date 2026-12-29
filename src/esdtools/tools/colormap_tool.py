"""
colormap_tool.py

Colormap Studio as a page of Plot Studio's window (a tool: see
registry.py). It is Colormap Studio's own window, menus and toolbar
included, with Apply and Apply & go back added (colormap_plugin.window_class).

It has no sidebar button: it opens from a layer's Colormap card on the Plot
page, on that layer's Colormap Studio project (or starting over for a layer
without one), and Apply sends the colormap to that layer. (On its own, it
is the colormap-studio program.)

It keeps its dark page on a light theme unless Settings > Appearance says
to follow the theme: its modules are imported with that surface requested
(palette.surface), so the rest of the window keeps the theme's colors.
"""
from __future__ import annotations

import os

from esdtools.tools import registry
from esdtools.tools.studio_page import StudioPage

_main = None


def _studio_main():
    """Colormap Studio's main.py, imported once as 'colormap_studio_main'
    (Projection Studio has a main.py too)."""
    global _main
    if _main is None:
        from esdtools.ui import palette, theme
        from esdtools.ui import studio as studio_ui
        if studio_ui.colormaps() is None:          # its folder on the path
            raise RuntimeError(studio_ui.colormaps_error())
        folder = studio_ui.colormap_studio_dir()
        palette.request_surface(theme.colormap_studio_dark())
        try:
            _main = studio_ui.load_file_as("colormap_studio_main",
                                           os.path.join(folder, "main.py"))
        finally:
            palette.request_surface(False)
    return _main


def _make(send, done):
    from esdtools.tools import colormap_plugin
    studio = _studio_main()
    window = colormap_plugin.window_class(studio, embedded=True)(None, send=None, done=done)
    window.setStyleSheet(studio.APP_QSS + getattr(window, "_embed_qss", ""))
    window._page_send = send
    return window


def _begin(window, payload, fresh: bool):
    payload = payload or {}
    window.load(payload, fresh=fresh)
    window.set_target(window._page_send, str(payload.get("layer") or ""))


def _build(_host):
    return StudioPage("Colormap Studio", _make, _begin)


def _show(_host, page: StudioPage, request) -> bool:
    if not page.ensure():
        return "payload" not in request
    if "payload" in request:
        page.start(request["payload"], request.get("reply"), request.get("context"))
    return True


registry.register(registry.Tool(
    key="colormap_studio", title="Colormap Studio", icon="palette", group="studios",
    order=20, build=_build, show=_show, lazy=True, own_shortcuts=True, fold=True,
    hidden=True,
    tip="Make colormaps: splice, rebalance, recolor, discretize, or build one from scratch"))
