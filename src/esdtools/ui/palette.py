"""
palette.py

The Studios' colors, taken from the interface theme.

Projection Studio and Colormap Studio were designed with their own violet-on-
charcoal look. Their code names each of those design colors where it uses it
(`_pal("#3A3B42")`, `_tok("PRESSED", "#26272E")`), and this module answers
with the matching color of the theme chosen on the Settings page (see
theme.STUDIO_PALETTE / STUDIO_RECOLOR). So every tool, in Plot Studio's
window or in a Studio's own, has one look, and a new theme is a change to
theme.py only.
"""
from __future__ import annotations

import os
import tempfile
from typing import Callable, Dict, Optional, Tuple

from esdtools.ui import theme

_table: Dict[int, Dict[str, str]] = {}


def _colors() -> Dict[str, str]:
    src = theme.STUDIO_RECOLOR or {}
    if id(src) not in _table:                  # a new theme applied: a new table
        _table.clear()
        _table[id(src)] = {k.upper(): v for k, v in src.items()}
    return _table[id(src)]


def studio_color(literal: str) -> str:
    """The theme's color for one of the Studios' design colors ("#3A3B42", or an
    "rgba(32, 33, 38," opening); anything else comes back as it is."""
    return _colors().get(literal.upper(), literal)


def studio_token(name: str, default: str) -> str:
    """The theme's color for one of the Studios' named colors (BG, CARD,
    PRESSED, ...), or `default`."""
    return (theme.STUDIO_PALETTE or {}).get(name, default)


def hover_text() -> str:
    """Text color on a hovered outlined button: white suits a dark page only."""
    return getattr(theme, "STUDIO_HOVER_TEXT", "white") or "white"


# ---------------------------------------------------------------------------
# A surface of its own (Colormap Studio's dark page)
# ---------------------------------------------------------------------------
_request = {"dark": False}


def request_surface(dark: bool) -> None:
    """The surface the next modules to call surface() get: dark, or the
    theme's. Set before importing a Studio's modules, and set back after."""
    _request["dark"] = bool(dark)


def surface() -> Tuple[Callable[[str], str], Callable[[], str]]:
    """(color, hover_text) functions for the surface requested now.

    A Studio's module takes them once, at import:

        _pal, _hover = palette.surface()

    so that module keeps its surface for good (its style sheets and what it
    paints later), while other modules, and the rest of the window, keep the
    theme's colors. For the theme's surface they are studio_color and
    hover_text themselves."""
    # Its own light surface is the theme's, softened (theme._soften): a dark
    # theme is used as it is.
    _pal_dict, recolor, hover = theme.studio_tables(bool(_request["dark"]), soft=True)
    table = {k.upper(): v for k, v in recolor.items()}

    def color(literal: str) -> str:
        return table.get(literal.upper(), literal)

    def hover_color() -> str:
        return hover

    return color, hover_color


def is_light(color: str) -> bool:
    """Whether a #RRGGBB color is a light one (a light surface's page)."""
    try:
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
    except (TypeError, ValueError, IndexError):
        return False
    return 0.299 * r + 0.587 * g + 0.114 * b > 140


ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "assets")
_chevron: Optional[str] = None


def chevron() -> str:
    """The drop-down arrow, drawn in the theme's muted text color (made once,
    in a private temp folder), as a path Qt style sheets accept."""
    global _chevron
    if _chevron is None:
        src = os.path.join(ASSETS, "chevron-down.svg")
        _chevron = src
        muted = studio_token("MUTED", "#9C9CA8")
        try:
            with open(src, encoding="utf-8") as fh:
                svg = fh.read()
            svg = svg.replace("#9C9CA8", muted).replace("#9c9ca8", muted)
            out = os.path.join(tempfile.mkdtemp(prefix="esdtools_ui_"), "chevron-down.svg")
            with open(out, "w", encoding="utf-8") as fh:
                fh.write(svg)
            _chevron = out
        except OSError:
            pass
        _chevron = _chevron.replace(os.sep, "/")
    return _chevron
