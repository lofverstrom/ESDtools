"""
map_bridge.py

Plot Studio's connection to the map engine (esdtools.maps, which
Projection Studio is built on too). No Qt in here.

The map settings are *Projection Studio's own view state*: a plain dict with
the projection, its parameters, the zoom, and the map content (coastlines,
gridlines, fills...). Using that exact format means:

* the Map tab and Projection Studio edit the same thing, so a map can go to
  the plug-in and come back without translation or loss;
* the map is drawn by Projection Studio's code generator (`codegen.body_lines`),
  the same statements its exported scripts contain, so a Plot Studio map
  and a Projection Studio export agree line for line.

The engine (`projections`, `codegen`, and the Natural Earth, relief and
night helpers they use) is a package of its own, esdtools.maps; the
map's widgets (canvas, dialogs, projection picker) are esdtools.ui.maps.
"""
from __future__ import annotations

import copy
import os
import socket
from typing import Any, Dict, List, Optional, Tuple

#: The package's tools folder (src/esdtools/tools).
TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
#: Where Projection Studio's window is looked for.
CANDIDATES = (os.path.join(TOOLS, "projection_studio"),)
#: Cartopy downloads Natural Earth data with no timeout of its own.
NETWORK_TIMEOUT_S = 45

#: Plot Studio's pages are light, so the map starts in the light style.
DEFAULT_STYLE = "light"
#: No fill under the data: land and ocean fills go over it (Map tab) if wanted.
DEFAULT_BACKGROUND = "none"
#: Gridline spacing presets offered on the Map tab (degrees). 0 = automatic.
GRID_STEPS = (0, 5, 10, 15, 20, 30, 45, 60, 90)

_modules: Optional[Tuple[Any, Any]] = None
_load_error: str = ""


def studio_dir() -> Optional[str]:
    """Projection Studio's own folder (its window, main.py), if it is there."""
    for path in CANDIDATES:
        if path and os.path.isfile(os.path.join(path, "main.py")):
            return os.path.abspath(path)
    return None


def load():
    """(projections, codegen): the map engine (esdtools.maps), or raise
    RuntimeError."""
    global _modules, _load_error
    if _modules is not None:
        return _modules
    try:
        from esdtools.maps import codegen as cg
        from esdtools.maps import projections as pj
    except Exception as exc:                  # noqa: BLE001
        _load_error = f"Couldn't load the map engine (esdtools.maps): {exc}"
        raise RuntimeError(_load_error) from exc
    cg.set_auto_style(DEFAULT_STYLE)
    socket.setdefaulttimeout(NETWORK_TIMEOUT_S)
    _modules = (pj, cg)
    return _modules


def available() -> Tuple[bool, str]:
    """(True, "") when maps can be drawn; otherwise (False, why not)."""
    try:
        pj, _cg = load()
    except RuntimeError as exc:
        return False, str(exc)
    if getattr(pj, "ccrs", None) is None:
        return False, "Cartopy isn't installed (conda install -c conda-forge cartopy)."
    return True, ""


# ---------------------------------------------------------------------------
# The map state
# ---------------------------------------------------------------------------
def default_state(style: str = "", background: str = "", scale: str = "") -> Dict[str, Any]:
    """Plot Studio's starting map: Plate Carree, no fill under the data
    (so the data is what shows), light colors. The Settings page can change
    the style, background and detail."""
    _pj, cg = load()
    state = cg.default_state("PlateCarree")
    c = state["content"]
    c["style"] = style if style in cg.STYLES else DEFAULT_STYLE
    c["background"] = background if background in ("none", "fill", "relief") else DEFAULT_BACKGROUND
    if scale in ("110m", "50m", "10m"):
        c["scale"] = scale
    # Gridline labels on the left and bottom only (not also on top and right).
    sides = c.setdefault("label_style", {}).setdefault("sides", {})
    sides.update(left=True, bottom=True, top=False, right=False)
    return state


def normalize(state: Dict[str, Any]) -> Dict[str, Any]:
    _pj, cg = load()
    return cg.normalize(state)


def _key(text: str) -> str:
    return "".join(ch for ch in text.lower() if ch.isalnum())


def find_projection(name: str) -> Optional[str]:
    """A projection key from a key or label, ignoring case and spaces."""
    pj, _cg = load()
    wanted = _key(name)
    for spec in pj.SPECS:
        if wanted in (_key(spec.key), _key(spec.label)):
            return spec.key
    return None


def find_region(name: str) -> Optional[str]:
    pj, _cg = load()
    wanted = _key(name)
    for region in pj.REGIONS:
        if _key(region) == wanted:
            return region
    return None


def projection_names() -> List[Tuple[str, str, str]]:
    """(category, key, label) for every projection this Cartopy offers."""
    pj, _cg = load()
    return [(cat, s.key, s.label) for cat, specs in pj.grouped() for s in specs]


def with_projection(state: Dict[str, Any], key: str) -> Dict[str, Any]:
    """The state switched to another projection, as Projection Studio does it:
    carry the center across, reset the zoom, and refit the region if any."""
    pj, _cg = load()
    if key == state["projection"]:
        return state
    st = copy.deepcopy(state)
    st["projection"] = key
    st["params"] = pj.carry_params(state["projection"], state["params"], key)
    st["zoom"], st["ox"], st["oy"] = 1.0, 0.0, 0.0
    region = state.get("region")
    if region:
        try:
            params, zoom, ox, oy = pj.fit_region(key, st["params"], region)
            st.update(params=params, zoom=zoom, ox=ox, oy=oy)
        except Exception:                     # noqa: BLE001
            st["region"] = None
    return st


def with_region(state: Dict[str, Any], name: str) -> Dict[str, Any]:
    """Point the projection at a region and zoom so it fills the view."""
    pj, _cg = load()
    st = copy.deepcopy(state)
    params, zoom, ox, oy = pj.fit_region(st["projection"], st["params"], name)
    st.update(params=params, zoom=zoom, ox=ox, oy=oy,
              region=None if name == "Global" else name)
    return st


def with_zoom(state: Dict[str, Any], zoom: float) -> Dict[str, Any]:
    pj, _cg = load()
    st = copy.deepcopy(state)
    st["zoom"] = pj.clamp(float(zoom), pj.ZOOM_MIN, pj.ZOOM_MAX)
    if st["zoom"] <= 1.0:
        st["ox"] = st["oy"] = 0.0
    st["region"] = None
    return st


def grid_step(state: Dict[str, Any]) -> Optional[float]:
    """0 for automatic gridlines, the spacing for an even preset, None if custom."""
    _pj, cg = load()
    grid = cg.grid_spec(state["content"])
    if grid["mode"] != "manual":
        return 0
    for step in GRID_STEPS[1:]:
        if grid["lons"] == cg.preset_lons(step) and grid["lats"] == cg.preset_lats(step):
            return step
    return None


def with_grid_step(state: Dict[str, Any], step: float) -> Dict[str, Any]:
    _pj, cg = load()
    st = copy.deepcopy(state)
    grid = cg.grid_spec(st["content"])      # keeps "on top" and "longitude lines to"
    if not step:
        grid.update(mode="auto", lons=[], lats=[])
    else:
        grid.update(mode="manual", lons=cg.preset_lons(step), lats=cg.preset_lats(step))
    st["content"]["grid"] = grid
    return st


def summary(state: Dict[str, Any]) -> str:
    pj, _cg = load()
    text = pj.summary(state["projection"], state["params"], state["zoom"])
    if state.get("region"):
        text += f"  ·  {state['region']}"
    return text
