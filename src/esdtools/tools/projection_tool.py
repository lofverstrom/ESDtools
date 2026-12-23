"""
projection_tool.py

Projection Studio as a page of Plot Studio's window (a tool: see
registry.py), the way Colormap Studio opens from a layer: the Map tab's
"Projection Studio…" button shows it on the Plot page's map (titles and
overlays too), and its sidebar has Apply and Apply & go back, which send the
projection, view and map content back to the Plot page. Plot Studio's
sidebar is hidden meanwhile (Projection Studio has its own); Back, or either
Apply & go back, returns to the Plot page.

It has no sidebar button of its own. With Settings > Studios open "In their
own window" it runs as a separate program instead (projection_plugin.py);
either way the Plot page hears back the same way (studio_link.py).
"""
from __future__ import annotations

from esdtools.tools import registry
from esdtools.tools.studio_page import StudioPage


def _make(send, done):
    from esdtools.tools.projection_studio.app import ProjectionStudio
    window = ProjectionStudio(None, send=send, done=done, embedded=True)
    return window


def _begin(window, payload, _fresh: bool):
    payload = payload or {}
    window.open_map(payload.get("map") or {}, payload.get("figure") or {})
    window.show_tool("map")


def _build(_host):
    return StudioPage("Projection Studio", _make, _begin)


def _show(_host, page: StudioPage, request) -> bool:
    if not page.ensure():
        return "payload" not in request
    if "payload" in request:
        page.start(request["payload"], request.get("reply"), request.get("context"))
    return True


registry.register(registry.Tool(
    key="projection_studio", title="Projection Studio", icon="map", group="studios",
    order=10, build=_build, show=_show, lazy=True, own_shortcuts=True,
    hidden=True, hide_sidebar=True, tip="Explore projections and views for the Plot page's map"))
