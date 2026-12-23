"""
analysis_tool.py

Climate Analysis as a page of Plot Studio's window (a tool: see
registry.py), the way Projection Studio is one (projection_tool.py, whose
pattern this borrows): Pre-process's Analyze, Load Data's Analyse… and a
layer's "Analyse in Climate Analysis" show it, with the layer's data on its
Data page. Plot Studio's sidebar is hidden meanwhile, so there is one
sidebar, Climate Analysis's own; its "Back to Plot Studio" button returns
to the page that was showing, and its results come back as new layers
straight away (no second program).

It has no sidebar button of its own. With Settings > Studios open "In their
own window" Climate Analysis runs as a separate program instead, as before
(core/bridge.py).
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from esdtools.tools import registry
from esdtools.tools.studio_page import StudioPage

KEY = "climate_analysis"


def _make(_send, done):
    from esdtools.tools.analysis.app import ClimateAnalysis
    return ClimateAnalysis(embedded=True, host=registry.host(), done=done)


def _begin(window, payload: Optional[Dict[str, Any]], _fresh: bool):
    """`payload`: a bridge message from Plot Studio (a layer's data, or
    "open"), handed over as if it had come over the bridge."""
    if payload:
        window.receive_message(payload)


def _build(_host):
    return StudioPage("Climate Analysis", _make, _begin)


def _show(host, page: StudioPage, request) -> bool:
    if not page.ensure():
        return "payload" not in request
    back = request.get("back") or getattr(host, "current_tool", lambda: "")() or "load"
    if back == KEY:
        back = page.back or "load"
    page.start(request.get("payload"), None, None, back=back)
    return True


def _close(_host, page: StudioPage):
    page.shutdown()


def embedded() -> bool:
    """True when Climate Analysis opens inside Plot Studio's window
    (Settings > Studios open: "In this window", and the page is there)."""
    from esdtools.tools import studio_link
    return studio_link.in_window() and registry.get(KEY) is not None \
        and registry.host() is not None


registry.register(registry.Tool(
    key=KEY, title="Climate Analysis", icon="modes", group="studios", order=30,
    build=_build, show=_show, close=_close, lazy=True, own_shortcuts=True, hidden=True,
    hide_sidebar=True,
    tip="Climatologies, trends, EOFs, spectra, regressions and more, on the layers' data"))
