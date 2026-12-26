"""
studio.py

What the Plot page uses of the map and of Colormap Studio: the map engine
(esdtools.maps) and its widgets (esdtools.ui.maps: the dialogs,
Line styles, Gridlines & labels, Cities, Day & night; the interactive map
canvas; the projection picker), and Colormap Studio's colormap list and
picker.

The look itself is not theirs to decide any more: their theme, controls,
colors and color picker are Plot Studio's shared kit (studio_theme,
controls, colors, color_picker in this package), colored by the interface
theme through palette.py. So they are simply imported: no swapping of
modules or re-coloring of their source at load time.
"""
from __future__ import annotations

import importlib
import importlib.util
import os
import sys
import types
from typing import Optional

from esdtools.core import map_bridge as mb
from esdtools.ui import colors as kit_colors
from esdtools.ui import studio_theme
from esdtools.ui.color_picker import ColorPickerDialog

TOOLS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools")
CMAP_ENV_VAR = "ESDTOOLS_COLORMAP_STUDIO"
CMAP_CANDIDATES = (
    os.environ.get(CMAP_ENV_VAR, ""),
    os.path.join(TOOLS, "colormap_studio"),
)

_studio: Optional[types.SimpleNamespace] = None
_cmap: Optional[types.SimpleNamespace] = None
_cmap_error = ""


def load_file_as(name: str, path: str):
    """Import the file at `path` as module `name` (a name of its own, so two
    tools' same-named files never meet in sys.modules)."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except Exception:
        sys.modules.pop(name, None)
        raise
    return module


def studio() -> types.SimpleNamespace:
    """T (the shared Studio look), C (controls, with Projection Studio's
    projection picker), D (Projection Studio's dialogs), cl (colors), pj and
    cg (projections, code generator), MC (map_canvas: the interactive map).

    Raises RuntimeError when Projection Studio can't be found or loaded.
    """
    global _studio
    if _studio is not None:
        return _studio
    pj, cg = mb.load()
    try:
        from esdtools.ui.maps import controls, dialogs, map_canvas
    except Exception as exc:                  # noqa: BLE001
        raise RuntimeError(f"Couldn't load the map widgets: {exc}") from exc
    _studio = types.SimpleNamespace(T=studio_theme, C=controls, D=dialogs, cl=kit_colors,
                                    pj=pj, cg=cg, MC=map_canvas)
    return _studio


def pick_color(current: Optional[str], title: str, parent=None, allow_auto: bool = False,
               allow_none: bool = True) -> Optional[str]:
    """The shared shade-grid color picker (color_picker.py). Returns
    '#RRGGBB', 'auto', 'none', or None if cancelled."""
    return ColorPickerDialog.get_color(current, title, parent,
                                       allow_auto=allow_auto, allow_none=allow_none)


# ---------------------------------------------------------------------------
# Colormap Studio
# ---------------------------------------------------------------------------
def colormap_studio_dir() -> Optional[str]:
    for path in CMAP_CANDIDATES:
        if path and os.path.isfile(os.path.join(path, "cmap_utils.py")) \
                and os.path.isfile(os.path.join(path, "main.py")):
            return os.path.abspath(path)
    return None


def colormaps() -> Optional[types.SimpleNamespace]:
    """Colormap Studio's cmap_utils (cu) and widgets (W), or None.

    Its widgets module is loaded as 'colormap_studio_widgets', a name of its
    own, so it is never mistaken for another tool's."""
    global _cmap, _cmap_error
    if _cmap is not None or _cmap_error:
        return _cmap
    folder = colormap_studio_dir()
    if folder is None:
        _cmap_error = ("Colormap Studio wasn't found: it belongs in "
                       f"src/esdtools/tools/colormap_studio (or set {CMAP_ENV_VAR}).")
        return None
    if folder not in sys.path:
        sys.path.append(folder)
    try:
        cu = importlib.import_module("cmap_utils")
        widgets = load_file_as("colormap_studio_widgets", os.path.join(folder, "widgets.py"))
    except Exception as exc:                  # noqa: BLE001
        _cmap_error = f"Couldn't load Colormap Studio from {folder}: {exc}"
        return None
    _cmap = types.SimpleNamespace(cu=cu, W=widgets, folder=folder)
    return _cmap


_vision = None


def colormap_vision():
    """Colormap Studio's color vision module (the check window and badge),
    loaded as 'colormap_studio_vision' on the theme's surface, or None."""
    global _vision
    if _vision is None:
        cm = colormaps()
        if cm is None:
            return None
        try:
            _vision = load_file_as("colormap_studio_vision",
                                   os.path.join(cm.folder, "vision.py"))
        except Exception:                      # noqa: BLE001 - the card works without it
            import traceback
            traceback.print_exc()
            _vision = False
    return _vision or None


def colormaps_error() -> str:
    colormaps()
    return _cmap_error
