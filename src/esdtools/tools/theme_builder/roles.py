"""
roles.py

What each part of Theme Builder's preview is, and which colors it wears
(no Qt). Clicking a part in the preview picks its role; the inspector then
lists the role's colors.

A color is one of the palette's tokens (ui/theme.py: PAGE_BG, ACCENT, ...).
Most are worked out from a theme's base colors (core/theme_spec.py); the
ones in TOKEN_BASE *are* a base color, so changing them there changes
everything worked out from them too. Any other token is set on its own (an
override) and can be put back.
"""
from __future__ import annotations

from typing import Dict, List, Tuple

#: token -> the base color it is (changing it changes the base color).
TOKEN_BASE: Dict[str, str] = {
    "PAGE_BG": "page", "CARD_BG": "card", "FIELD_BG": "field", "FIELD_BORDER": "border",
    "CARD_BORDER": "border", "TEXT": "text", "TEXT_MUTED": "muted", "ACCENT": "accent",
    "ON_ACCENT": "on_accent", "SIDEBAR_TOP": "sidebar_top",
    "SIDEBAR_BOTTOM": "sidebar_bottom", "SIDEBAR_TEXT": "sidebar_text",
    "DANGER": "danger", "WARNING": "warning", "SUCCESS": "success",
    "NAV_ACTIVE_TOP": "accent", "LAYER_ACTIVE_EDGE": "accent", "LOGO_ACCENT": "accent",
}

Color = Tuple[str, str]            # (what, token)
#: role -> (name, what it is, [(which color, token)])
ROLES: Dict[str, Tuple[str, str, List[Color]]] = {
    "sidebar": ("Sidebar", "The bar on the left of Plot Studio and Climate Analysis", [
        ("Background, top", "SIDEBAR_TOP"), ("Background, bottom", "SIDEBAR_BOTTOM"),
        ("Right edge", "SIDEBAR_BORDER"), ("Dividers", "SIDEBAR_DIVIDER"),
        ("Headings", "SIDEBAR_MUTED")]),
    "nav": ("Sidebar button", "A page in the sidebar", [
        ("Text and icon", "SIDEBAR_TEXT"), ("Hover background", "NAV_HOVER"),
        ("Hover text", "SIDEBAR_BRIGHT")]),
    "nav_active": ("Selected sidebar button", "The page that is showing", [
        ("Background, top", "NAV_ACTIVE_TOP"), ("Background, bottom", "NAV_ACTIVE"),
        ("Text", "SIDEBAR_BRIGHT")]),
    "logo": ("App name", "The name and logo at the top of the sidebar", [
        ("Logo", "LOGO_ACCENT"), ("Name", "SIDEBAR_BRIGHT")]),
    "page": ("Page", "Behind the cards", [("Background", "PAGE_BG")]),
    "card": ("Card", "A panel of controls", [
        ("Background", "CARD_BG"), ("Border", "CARD_BORDER_STRONG"),
        ("Inner borders, tabs", "CARD_BORDER"), ("Dividers", "DIVIDER")]),
    "title": ("Text", "Titles, labels and body text", [("Text", "TEXT")]),
    "muted": ("Muted text", "Notes and captions", [
        ("Muted", "TEXT_MUTED"), ("Faint", "TEXT_FAINT")]),
    "info": ("Info panel", "The boxes that describe a file or a variable", [
        ("Background", "INFO_BG"), ("Text", "INFO_TEXT")]),
    "primary": ("Primary button", "The main action on a page", [
        ("Background", "ACCENT"), ("Text", "ON_ACCENT"), ("Hover", "ACCENT_HOVER"),
        ("Pressed", "ACCENT_PRESSED"), ("Disabled", "ACCENT_DISABLED")]),
    "ghost": ("Button", "An ordinary button", [
        ("Background", "FIELD_BG"), ("Text", "TEXT"), ("Border", "FIELD_BORDER"),
        ("Hover border and text", "ACCENT"), ("Pressed", "ACCENT_SOFT")]),
    "danger": ("Remove button", "Buttons that delete something, and errors", [
        ("Text and hover border", "DANGER"), ("Hover background", "DANGER_BG")]),
    "field": ("Text field and dropdown", "Where you type or pick", [
        ("Background", "FIELD_BG"), ("Border", "FIELD_BORDER"),
        ("Hover border", "FIELD_BORDER_HOVER"), ("Focus border", "ACCENT"),
        ("Text", "TEXT"), ("Disabled background", "FIELD_DISABLED_BG"),
        ("Hovered row in a list", "ACCENT_ROW")]),
    "segment": ("Segmented control", "A row of choices, one picked", [
        ("Background", "FIELD_BG"), ("Picked", "ACCENT"), ("Picked text", "ON_ACCENT"),
        ("Picked ring", "ACCENT_RING"),
        ("Hover", "ACCENT_SOFT"), ("Border", "FIELD_BORDER")]),
    "switch": ("Toggle switch", "On and off", [("On", "ACCENT"), ("Off", "SWITCH_OFF")]),
    "slider": ("Slider", "A value along a track", [
        ("Filled part and handle ring", "ACCENT"), ("Track", "FIELD_BORDER"),
        ("Handle", "CARD_BG")]),
    "tabs": ("Tabs", "Pages of a panel", [
        ("Tab text", "TEXT_MUTED"), ("Selected tab text", "TEXT"),
        ("Hovered tab text", "ACCENT"), ("Pane and selected tab", "CARD_BG"),
        ("Border", "CARD_BORDER")]),
    "add": ("Add card", "“Add another layer”", [
        ("Background", "ADD_BG"), ("Border", "ADD_BORDER"), ("Button", "ACCENT")]),
    "warning": ("Warning", "A note that something needs a look", [
        ("Text", "WARNING"), ("Background", "WARNING_BG")]),
    "error": ("Error", "Something went wrong", [
        ("Text", "DANGER"), ("Background", "DANGER_BG")]),
    "success": ("Success", "Something went well", [("Text", "SUCCESS")]),
    "tooltip": ("Tooltip", "The hint that shows on hover", [
        ("Background", "TOOLTIP_BG"), ("Text", "TOOLTIP_TEXT")]),
    "menu": ("Menu", "A dropdown's or a menu's list", [
        ("Background", "CARD_BG"), ("Border", "FIELD_BORDER"),
        ("Hovered row", "ACCENT_ROW"), ("Text", "TEXT")]),
    "scroll": ("Scroll bar", "", [("Handle", "SCROLL"), ("Handle, hovered", "SCROLL_HOVER")]),
}


def shared_note(token: str) -> str:
    """What else changes with this color, when it is a base color."""
    base = TOKEN_BASE.get(token)
    if not base:
        return ""
    others = sorted({t for t, b in TOKEN_BASE.items() if b == base and t != token})
    return (f"A base color ({base.replace('_', ' ')}): the colors worked out from it follow"
            + (f", and so does {', '.join(others)}" if others else ""))


#: The Readability panel's pairs (theme_spec.CONTRAST_PAIRS) -> the part to show.
CONTRAST_ROLES: Dict[str, str] = {
    "Text on cards": "title", "Muted text on cards": "muted",
    "Text on the accent": "primary", "Accent on cards": "segment",
    "Sidebar text": "nav", "Danger on cards": "danger",
}
