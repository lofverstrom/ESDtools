"""
theme_spec.py

Themes as data (no Qt): the base colors a theme is made of, a theme file
with a light and a dark version, where the user's themes are kept, and the
educated guess at the other version (complement): the dark theme that goes
with a light one, or the light one that goes with a dark one.

A spec is a dict of the BASE_KEYS below (plus "light": True for a light
theme, and "overrides": {TOKEN: color} for any color of the full palette set
by hand). ui/theme.py turns a spec into every color the apps use.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Tuple

from esdtools.core import color_math as cm

FORMAT = "esdtools-theme"
VERSION = 1
FILE_FILTER = "Themes (*.cptheme *.json);;All files (*)"
EXT = ".cptheme"

#: The colors a theme is made of, in the order Theme Builder lists them.
BASE_KEYS: Tuple[Tuple[str, str, str], ...] = (
    ("page", "Page background", "Behind the cards"),
    ("card", "Card", "The panels that hold the controls"),
    ("field", "Field", "Text fields, dropdowns and buttons"),
    ("border", "Border", "Outlines of fields and cards"),
    ("text", "Text", "Body text and titles"),
    ("muted", "Muted text", "Notes, captions and hints"),
    ("accent", "Accent", "Primary buttons, selected items, focus"),
    ("on_accent", "Text on accent", "Text on primary buttons and selected items"),
    ("sidebar_top", "Sidebar, top", "The sidebar's color at the top"),
    ("sidebar_bottom", "Sidebar, bottom", "... and at the bottom (the same color: one color, no gradient)"),
    ("sidebar_text", "Sidebar text", "The sidebar's buttons and headings"),
    ("danger", "Danger", "Errors and Remove buttons"),
    ("warning", "Warning", "Warnings"),
    ("success", "Success", "Things that went well"),
)
BASE_NAMES = {k: label for k, label, _note in BASE_KEYS}

LIGHT_DEFAULT: Dict[str, Any] = {
    "page": "#EEF2F8", "card": "#FFFFFF", "field": "#FFFFFF", "border": "#CCD5E2",
    "text": "#1B2638", "muted": "#66768F", "accent": "#2563EB", "on_accent": "#FFFFFF",
    "sidebar_top": "#101A30", "sidebar_bottom": "#101A30", "sidebar_text": "#E4EAF5",
    "danger": "#D64545", "warning": "#C47F17", "success": "#2E9D5B", "light": True,
}
DARK_DEFAULT: Dict[str, Any] = {
    "page": "#16181D", "card": "#1F2229", "field": "#262A32", "border": "#353A45",
    "text": "#E6E9EF", "muted": "#9AA3B2", "accent": "#2563EB", "on_accent": "#FFFFFF",
    "sidebar_top": "#101A30", "sidebar_bottom": "#101A30", "sidebar_text": "#E4EAF5",
    "danger": "#F26D6D", "warning": "#E0A33B", "success": "#4CC38A", "light": False,
}


def complete(spec: Dict[str, Any]) -> Dict[str, Any]:
    """`spec` with every base color (the missing ones from the default of
    its kind), colors normalized, overrides kept."""
    spec = dict(spec or {})
    light = bool(spec.get("light"))
    base = LIGHT_DEFAULT if light else DARK_DEFAULT
    out: Dict[str, Any] = {"light": light}
    for key, _label, _note in BASE_KEYS:
        value = spec.get(key)
        out[key] = cm.norm_hex(value) if cm.is_hex(value) else base[key]
    overrides = spec.get("overrides") or {}
    out["overrides"] = {str(k): cm.norm_hex(v) for k, v in overrides.items() if cm.is_hex(v)}
    return out


# ---------------------------------------------------------------------------
# The other version: dark from light, light from dark
# ---------------------------------------------------------------------------
#: How light (OKLab L) each base color usually is in a light and a dark
#: theme. The guess moves each color to the other kind's usual lightness,
#: keeping its hue (and some of how far it was from the usual), then checks
#: the contrasts that matter.
_L_LIGHT = {"page": 0.965, "card": 1.0, "field": 1.0, "border": 0.87, "text": 0.25,
            "muted": 0.53, "accent": 0.55, "sidebar_top": 0.28, "sidebar_bottom": 0.22,
            "sidebar_text": 0.93, "danger": 0.57, "warning": 0.62, "success": 0.58}
_L_DARK = {"page": 0.20, "card": 0.245, "field": 0.275, "border": 0.36, "text": 0.93,
           "muted": 0.72, "accent": 0.62, "sidebar_top": 0.20, "sidebar_bottom": 0.165,
           "sidebar_text": 0.92, "danger": 0.68, "warning": 0.78, "success": 0.74}
#: How much of a color's own departure from the usual lightness carries over.
#: Surfaces and text mirror it (a page a little further from black in a dark
#: theme is a little further from white in the light one); the accent and
#: the status colors keep its direction.
_CARRY = {"sidebar_top": 0.1, "sidebar_bottom": 0.1, "accent": 0.5, "danger": 0.3,
          "warning": 0.3, "success": 0.3}
_MIRRORED = ("page", "card", "field", "border", "text", "muted", "sidebar_text")
_SURFACES = ("page", "card", "field", "border", "sidebar_top", "sidebar_bottom")


def complement(spec: Dict[str, Any]) -> Dict[str, Any]:
    """The other version of a theme: a dark theme from a light one, or a
    light one from a dark one. An educated guess, meant to be adjusted."""
    src = complete(spec)
    to_dark = src["light"]
    l_src, l_dst = (_L_LIGHT, _L_DARK) if to_dark else (_L_DARK, _L_LIGHT)
    out: Dict[str, Any] = {"light": not to_dark}
    for key, L_dst in l_dst.items():
        L, C, H = cm.to_oklch(src[key])
        carry = _CARRY.get(key, 0.4) * (-1 if key in _MIRRORED else 1)
        new_L = L_dst + (L - l_src[key]) * carry
        if key in _SURFACES:
            # A tint carries over, a little softer on a dark page.
            C = min(C * (0.8 if to_dark else 1.0), 0.06)
        elif key in ("text", "muted", "sidebar_text"):
            C = min(C, 0.015 if key != "muted" else 0.03)
        out[key] = cm.from_oklch(new_L, C, H)
    if not to_dark:
        # A light theme's cards and fields read best as (near) white, on a
        # page a shade darker than them.
        for key in ("card", "field"):
            L, C, H = cm.to_oklch(out[key])
            out[key] = cm.from_oklch(max(L, 0.985), min(C, 0.012), H)
        L, C, H = cm.to_oklch(out["page"])
        out["page"] = cm.from_oklch(min(L, 0.975), C, H)
    # The contrasts that matter.
    out["text"] = cm.ensure_contrast(out["text"], out["card"], 7.0)
    out["muted"] = cm.ensure_contrast(out["muted"], out["card"], 4.5)
    out["sidebar_text"] = cm.ensure_contrast(out["sidebar_text"], out["sidebar_top"], 7.0)
    for key in ("danger", "warning", "success", "accent"):
        out[key] = cm.ensure_contrast(out[key], out["card"], 3.0)
    # White on the accent where it reads well enough (it usually looks best).
    out["on_accent"] = ("#FFFFFF" if cm.contrast("#FFFFFF", out["accent"]) >= 3.5
                        else cm.readable_on(out["accent"]))
    # Fine-tuned colors: the same idea, roughly (lightness turned around).
    overrides = {}
    for token, color in (src.get("overrides") or {}).items():
        L, C, H = cm.to_oklch(color)
        new_L = max(0.12, min(0.97, 1.12 - L)) if to_dark else max(0.2, min(0.99, 1.12 - L))
        overrides[token] = cm.from_oklch(new_L, C, H)
    out["overrides"] = overrides
    return out


#: The pairs that must read well: (what, text color, background, ratio to reach).
CONTRAST_PAIRS: Tuple[Tuple[str, str, str, float], ...] = (
    ("Text on cards", "text", "card", 7.0),
    ("Muted text on cards", "muted", "card", 4.5),
    ("Text on the accent", "on_accent", "accent", 3.5),
    ("Accent on cards", "accent", "card", 3.0),
    ("Sidebar text", "sidebar_text", "sidebar_top", 7.0),
    ("Danger on cards", "danger", "card", 3.0),
)


def contrast_pairs(spec: Dict[str, Any]) -> List[Tuple[str, str, str, float, float]]:
    """(what, text color, background color, ratio, the ratio it should reach)."""
    s = complete(spec)
    return [(what, s[fg], s[bg], cm.contrast(s[fg], s[bg]), need)
            for what, fg, bg, need in CONTRAST_PAIRS]


def contrast_report(spec: Dict[str, Any]) -> List[Tuple[str, float, float]]:
    """(what, ratio, the ratio it should reach) for the pairs that matter."""
    return [(what, ratio, need) for what, _f, _b, ratio, need in contrast_pairs(spec)]


# ---------------------------------------------------------------------------
# Theme files, and where the user's themes are kept
# ---------------------------------------------------------------------------
def new_theme(name: str = "My theme", light: Dict[str, Any] = None,
              dark: Dict[str, Any] = None) -> Dict[str, Any]:
    light = complete(light or LIGHT_DEFAULT)
    dark = complete(dark) if dark else complement(light)
    return {"format": FORMAT, "version": VERSION, "name": name, "light": light, "dark": dark}


def read_theme(path: str) -> Dict[str, Any]:
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("not a theme file (made with Theme Builder)")
    light, dark = data.get("light"), data.get("dark")
    if not isinstance(light, dict) and not isinstance(dark, dict):
        raise ValueError("the theme has neither a light nor a dark version")
    if not isinstance(light, dict):
        light = complement(dict(dark, light=False))
    if not isinstance(dark, dict):
        dark = complement(dict(light, light=True))
    return {"format": FORMAT, "version": VERSION,
            "name": str(data.get("name") or os.path.splitext(os.path.basename(path))[0]),
            "light": complete(dict(light, light=True)), "dark": complete(dict(dark, light=False))}


def write_theme(path: str, theme: Dict[str, Any]) -> str:
    data = {"format": FORMAT, "version": VERSION, "name": theme.get("name") or "My theme",
            "light": complete(dict(theme["light"], light=True)),
            "dark": complete(dict(theme["dark"], light=False))}
    folder = os.path.dirname(os.path.abspath(path))
    os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, indent=2)
    return path


def user_dir(*parts: str) -> str:
    """ESD tools' own folder in the home folder (~/.esdtools)."""
    return os.path.join(os.path.expanduser("~"), ".esdtools", *parts)


def theme_dir() -> str:
    """Where installed themes live (every app lists them on its Settings page)."""
    return os.environ.get("ESDTOOLS_THEME_DIR") or user_dir("themes")


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s or "theme"


def installed_path(name: str) -> str:
    return os.path.join(theme_dir(), slug(name) + EXT)


def install(theme: Dict[str, Any]) -> str:
    """Save `theme` among the installed ones. Returns its path."""
    return write_theme(installed_path(theme.get("name") or "My theme"), theme)


def theme_key(name: str, mode: str) -> str:
    """The Settings pages' key for an installed theme's light or dark version."""
    return f"user:{slug(name)}:{mode}"


def uninstall(key_or_name: str) -> bool:
    """Delete an installed theme (by its Settings key, "user:slug:mode", or
    its name). True if a file was removed."""
    text = key_or_name or ""
    name_slug = text.split(":")[1] if text.startswith("user:") else slug(text)
    removed = False
    for ext in (EXT, ".json"):
        path = os.path.join(theme_dir(), name_slug + ext)
        if os.path.exists(path):
            os.remove(path)
            removed = True
    return removed


def installed_themes() -> List[Dict[str, Any]]:
    """Every installed theme that reads, by name."""
    folder = theme_dir()
    out = []
    try:
        names = sorted(os.listdir(folder))
    except OSError:
        return out
    for fn in names:
        if not fn.endswith((EXT, ".json")):
            continue
        try:
            out.append(read_theme(os.path.join(folder, fn)))
        except (OSError, ValueError):
            continue
    return out


