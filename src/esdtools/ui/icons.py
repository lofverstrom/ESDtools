"""
icons.py

Line icons drawn as small inline SVGs (24x24, round caps, 1.8px stroke), so
the app ships no image files and any icon can be had in any color. Rendered
through QSvgRenderer into pixmaps at 2x, then cached.
"""
from __future__ import annotations

import math
import os
from typing import Dict, Tuple

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer


def _gear() -> str:
    """A gear outline, computed rather than hand-typed: eight teeth."""
    cx = cy = 12.0
    outer, inner, teeth = 9.6, 7.3, 8
    pts = []
    for i in range(teeth):
        a = 2 * math.pi * i / teeth
        for da, r in ((-0.30, inner), (-0.19, outer), (0.19, outer), (0.30, inner)):
            pts.append((cx + r * math.cos(a + da), cy + r * math.sin(a + da)))
    d = "M" + " L".join(f"{x:.2f} {y:.2f}" for x, y in pts) + " Z"
    return f'<path d="{d}"/><circle cx="12" cy="12" r="3"/>'


_BODIES: Dict[str, str] = {
    "database": '<ellipse cx="12" cy="5.5" rx="8" ry="3"/>'
                '<path d="M4 5.5v13c0 1.66 3.58 3 8 3s8-1.34 8-3v-13"/>'
                '<path d="M4 12c0 1.66 3.58 3 8 3s8-1.34 8-3"/>',
    "chart": '<rect x="3" y="3" width="18" height="18" rx="2.5"/>'
             '<path d="M7 15.5l3.5-4 3 2.5 4-5.5"/>',
    "histogram": '<path d="M3 20.5h18"/><rect x="4.5" y="12" width="3.4" height="8.5"/>'
                 '<rect x="10.3" y="5" width="3.4" height="15.5"/>'
                 '<rect x="16.1" y="9.5" width="3.4" height="11"/>',
    "settings": _gear(),
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5"/><path d="M12 7.6h.01"/>',
    "layers": '<path d="M12 3 3 7.5l9 4.5 9-4.5z"/><path d="M3 12l9 4.5 9-4.5"/>'
              '<path d="M3 16.5l9 4.5 9-4.5"/>',
    "file": '<path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
            '<path d="M14 3v5h5"/>',
    "datafile": '<path d="M6 3h9l4 4v12a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a1 1 0 0 1 1-1z"/>'
                '<path d="M5 14h14"/><path d="M9 17.5h6"/>',
    "folder": '<path d="M3 7a2 2 0 0 1 2-2h4l2 2.2h8a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>',
    "film": '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M7 4.5v15"/>'
            '<path d="M17 4.5v15"/><path d="M3 9h4"/><path d="M3 15h4"/><path d="M17 9h4"/>'
            '<path d="M17 15h4"/>',
    "export": '<path d="M12 3v11"/><path d="M7.5 9.5 12 14l4.5-4.5"/>'
              '<path d="M4 15.5V19a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3.5"/>',
    "code": '<path d="M8 7l-5 5 5 5"/><path d="M16 7l5 5-5 5"/><path d="M13.5 4.5l-3 15"/>',
    "clock": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3.2 2"/>',
    "calendar": '<rect x="3.5" y="5" width="17" height="15.5" rx="2"/><path d="M3.5 10h17"/>'
                '<path d="M8 3v4"/><path d="M16 3v4"/>',
    "palette": '<path d="M12 3a9 9 0 1 0 0 18c1.1 0 1.9-.8 1.9-1.9 0-.5-.2-.9-.5-1.3-.3-.3-.5-.8-.5-1.3'
               ' 0-1.1.9-1.9 1.9-1.9h2.3c2.7 0 4.9-2.2 4.9-4.9C21.9 6.9 17.5 3 12 3z"/>'
               '<circle cx="7.5" cy="11.5" r="1.1" fill="currentColor"/>'
               '<circle cx="10" cy="7.3" r="1.1" fill="currentColor"/>'
               '<circle cx="14.8" cy="7.3" r="1.1" fill="currentColor"/>'
               '<circle cx="17.4" cy="11" r="1.1" fill="currentColor"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M20 20l-4.3-4.3"/>',
    "plus": '<path d="M12 5v14"/><path d="M5 12h14"/>',
    # Borrowed: Feather Icons' "camera" (MIT, https://feathericons.com).
    "camera": '<path d="M23 19a2 2 0 0 1-2 2H3a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4l2-3h6l2 3h4a2 '
              '2 0 0 1 2 2z"/><circle cx="12" cy="13" r="4"/>',
    "swipe": '<rect x="3" y="5" width="18" height="14" rx="2"/><path d="M12 3v18"/>'
             '<path d="M5.5 12h3.5M5.5 12l1.6-1.6M5.5 12l1.6 1.6"/>'
             '<path d="M18.5 12H15M18.5 12l-1.6-1.6M18.5 12l-1.6 1.6"/>',
    "chevron_down": '<path d="M6 9l6 6 6-6"/>',
    "chevron_up": '<path d="M6 15l6-6 6 6"/>',
    "chevron_right": '<path d="M9 6l6 6-6 6"/>',
    "arrow_right": '<path d="M5 12h14"/><path d="M13 6l6 6-6 6"/>',
    "arrow_left": '<path d="M19 12H5"/><path d="M11 6l-6 6 6 6"/>',
    "waves": '<path d="M2 6.5c1.7-1.6 3.3-1.6 5 0s3.3 1.6 5 0 3.3-1.6 5 0 3.3 1.6 5 0"/>'
             '<path d="M2 12c1.7-1.6 3.3-1.6 5 0s3.3 1.6 5 0 3.3-1.6 5 0 3.3 1.6 5 0"/>'
             '<path d="M2 17.5c1.7-1.6 3.3-1.6 5 0s3.3 1.6 5 0 3.3-1.6 5 0 3.3 1.6 5 0"/>',
    "wind": '<path d="M3 8h10.5a2.5 2.5 0 1 0-2.5-2.5"/><path d="M3 12h15.5a2.5 2.5 0 1 1-2.5 2.5"/>'
            '<path d="M3 16h8"/>',
    "alert": '<path d="M12 3.5 2.5 20h19z"/><path d="M12 10v4.5"/><path d="M12 17.3h.01"/>',
    "check": '<path d="M5 12.5l4.5 4.5L19 7.5"/>',
    # Borrowed: Feather Icons' "x" (MIT, https://feathericons.com).
    "x": '<path d="M18 6L6 18"/><path d="M6 6l12 12"/>',
    "trash": '<path d="M4 7h16"/><path d="M9 7V4.5h6V7"/><path d="M6 7l1 13h10l1-13"/>',
    "book": '<path d="M5 4.5A1.5 1.5 0 0 1 6.5 3H19v15H6.5A1.5 1.5 0 0 0 5 19.5z"/>'
            '<path d="M5 19.5A1.5 1.5 0 0 0 6.5 21H19"/><path d="M9 7.5h6"/>',
    "quote": '<path d="M10 7H6.5A1.5 1.5 0 0 0 5 8.5V11a1.5 1.5 0 0 0 1.5 1.5H9v1'
             'c0 1.6-.9 2.8-2.5 3.4"/>'
             '<path d="M19 7h-3.5A1.5 1.5 0 0 0 14 8.5V11a1.5 1.5 0 0 0 1.5 1.5H18v1'
             'c0 1.6-.9 2.8-2.5 3.4"/>',
    "sliders": '<path d="M4 6h9"/><path d="M17 6h3"/><circle cx="15" cy="6" r="2"/>'
               '<path d="M4 12h3"/><path d="M11 12h9"/><circle cx="9" cy="12" r="2"/>'
               '<path d="M4 18h11"/><path d="M19 18h1"/><circle cx="17" cy="18" r="2"/>',
    "filter": '<path d="M3 5h18l-7 8.5V19l-4 1.5v-7z"/>',
    "sigma": '<path d="M18 5H6l6.5 7L6 19h12"/>',
    "spectrum": '<path d="M3 20h18"/><path d="M5 20V9"/><path d="M8.5 20V4.5"/>'
                '<path d="M12 20v-8"/><path d="M15.5 20v-5"/><path d="M19 20v-3"/>',
    "shuffle": '<path d="M3 7h3.5c4.5 0 6.5 10 11 10H21"/><path d="M3 17h3.5c1.8 0 3-1.5 4-3.2"/>'
               '<path d="M13.5 10.2c1-1.7 2.2-3.2 4-3.2H21"/><path d="M18.5 4.5 21 7l-2.5 2.5"/>'
               '<path d="M18.5 14.5 21 17l-2.5 2.5"/>',
    "home": '<path d="M3.5 11.5 12 4.5l8.5 7"/><path d="M6 10v9.5h4.5V14h3v5.5H18V10"/>',
    "trend": '<path d="M3 20h18"/><path d="M4 16l5-5 3.5 3L20 6"/><path d="M15 6h5v5"/>',
    "modes": '<path d="M3 12c1.5-5 3-5 4.5 0s3 5 4.5 0 3-5 4.5 0 3 5 4.5 0"/>'
             '<path d="M3 5h4"/><path d="M3 19h18"/>',
    "scatter": '<path d="M4 4v16h16"/><circle cx="8.5" cy="14.5" r="1.3"/>'
               '<circle cx="12" cy="11.5" r="1.3"/><circle cx="15.5" cy="12.5" r="1.3"/>'
               '<circle cx="17.5" cy="7.5" r="1.3"/><path d="M7 17 19 6"/>',
    "grid": '<rect x="3.5" y="3.5" width="17" height="17" rx="2"/><path d="M3.5 9.2h17"/>'
            '<path d="M3.5 14.8h17"/><path d="M9.2 3.5v17"/><path d="M14.8 3.5v17"/>',
    "inbox": '<path d="M3.5 13.5 6 5h12l2.5 8.5V19a1.5 1.5 0 0 1-1.5 1.5H5A1.5 1.5 0 0 1 3.5 19z"/>'
             '<path d="M3.5 13.5H8.5l1.2 2.5h4.6l1.2-2.5h5"/>',
    "tiles": '<rect x="3.5" y="3.5" width="7" height="7" rx="1.5"/>'
             '<rect x="13.5" y="3.5" width="7" height="7" rx="1.5"/>'
             '<rect x="3.5" y="13.5" width="7" height="7" rx="1.5"/>'
             '<rect x="13.5" y="13.5" width="7" height="7" rx="1.5"/>',
    "map": '<path d="M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20z"/><path d="M9 4v13.5"/>'
           '<path d="M15 6.5V20"/>',
    # Sketch Studio.
    "shapes": '<circle cx="7.5" cy="7.5" r="4.2"/><rect x="12.8" y="12.8" width="8" height="8" rx="1.2"/>'
              '<path d="M16.8 3.2l4 6.6h-8z"/><path d="M5 19.5h5.5M7.75 16.8v5.4"/>',
    "cursor": '<path d="M5 3.5l13.5 7.2-5.8 1.6-2.4 5.9z"/><path d="M12.7 12.3l5 5.2"/>',
    "connector": '<rect x="2.8" y="3.5" width="7" height="5.5" rx="1.2"/>'
                 '<rect x="14.2" y="15" width="7" height="5.5" rx="1.2"/>'
                 '<path d="M9.8 6.2h3.7a1.5 1.5 0 0 1 1.5 1.5V14"/><path d="M12.8 11.8 15 14.4l2.2-2.6"/>',
    "text": '<path d="M5 6V4.5h14V6"/><path d="M12 4.5v15"/><path d="M9 19.5h6"/>',
    "undo": '<path d="M9 14 4 9l5-5"/><path d="M4 9h10.5a5.5 5.5 0 0 1 0 11H11"/>',
    "redo": '<path d="m15 14 5-5-5-5"/><path d="M20 9H9.5a5.5 5.5 0 0 0 0 11H13"/>',
    "align": '<path d="M4 3v18"/><rect x="7" y="6" width="12" height="4" rx="1"/>'
             '<rect x="7" y="14" width="7" height="4" rx="1"/>',
    "arrange": '<rect x="3.5" y="3.5" width="11" height="11" rx="1.5"/>'
               '<path d="M18 9.5h1a1.5 1.5 0 0 1 1.5 1.5v8a1.5 1.5 0 0 1-1.5 1.5h-8A1.5 1.5 0 0 1 9.5 19v-1"/>',
    "zoom_in": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m20 20-4.8-4.8"/>'
               '<path d="M10.5 7.5v6M7.5 10.5h6"/>',
    "zoom_out": '<circle cx="10.5" cy="10.5" r="6.5"/><path d="m20 20-4.8-4.8"/><path d="M7.5 10.5h6"/>',
    "fit": '<path d="M4 9V5a1 1 0 0 1 1-1h4"/><path d="M15 4h4a1 1 0 0 1 1 1v4"/>'
           '<path d="M20 15v4a1 1 0 0 1-1 1h-4"/><path d="M9 20H5a1 1 0 0 1-1-1v-4"/>'
           '<rect x="8.5" y="8.5" width="7" height="7" rx="1"/>',
    "image": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><circle cx="9" cy="9.5" r="1.6"/>'
             '<path d="m20.5 16-5-5-9.5 8.5"/>',
    "flip_h": '<path d="M12 3v18"/><path d="M9 7 4 17h5z"/><path d="M15 7l5 10h-5z"/>',
    "flip_v": '<path d="M3 12h18"/><path d="M7 9 17 4v5z"/><path d="M7 15l10 5v-5z"/>',
    "rotate": '<path d="M20 11a8 8 0 1 0-2.3 5.7"/><path d="M20 4v7h-7"/>',
    "line": '<path d="M5.5 18.5 18.5 5.5"/><circle cx="5" cy="19" r="1.8"/>'
            '<circle cx="19" cy="5" r="1.8"/>',
    "pen": '<path d="M3 18c2.2-3.6 4.2-3.8 5.8-.8s3.6 2.6 5.4-.6"/>'
           '<path d="M14.3 10.2 18.5 6l2 2-4.2 4.2-2.8.8z"/>',
    "merge": '<path d="M14.2 9H21v6h-6.8A6 6 0 1 1 14.2 9z"/>',
    "lock": '<rect x="5" y="10.5" width="14" height="10" rx="2"/><path d="M8 10.5V7.5a4 4 0 0 1 8 0v3"/>',
    # The deck buttons' padlock: solid, so it reads at 12 px. Shut: the shackle
    # down in the body. Open: swung out to the left on its hinge, its free leg
    # off the body (our own drawing, after Feather's lock above).
    "lock_shut": '<rect x="8" y="11" width="12" height="10" rx="2" fill="currentColor"/>'
                 '<path d="M11 11V7.5a3 3 0 0 1 6 0V11"/>',
    "lock_open": '<rect x="8" y="11" width="12" height="10" rx="2" fill="currentColor"/>'
                 '<path d="M16.5 11V7.5a5.75 5.75 0 0 0-11.5 0v2"/>',
    # A hidden layer. Borrowed: Feather's eye-off (MIT, https://feathericons.com).
    # Borrowed: the eye of Feather Icons (MIT, https://feathericons.com), as eye_off is.
    "eye": '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/><circle cx="12" cy="12" r="3"/>',
    "to_top": '<path d="M5 4h14"/><path d="M12 20V9"/><path d="M7 13l5-5 5 5"/>',
    "eye_off": '<path d="M17.94 17.94A10.07 10.07 0 0 1 12 20c-7 0-11-8-11-8a18.45 18.45 0 0 1 '
               '5.06-5.94M9.9 4.24A9.12 9.12 0 0 1 12 4c7 0 11 8 11 8a18.5 18.5 0 0 1-2.16 '
               '3.19m-6.72-1.07a3 3 0 1 1-4.24-4.24"/><path d="M1 1l22 22"/>',
}

ICON_NAMES = tuple(_BODIES)
_CACHE: Dict[Tuple, QPixmap] = {}
#: Icons are rendered at this multiple and downscaled by Qt as needed, so they
#: stay crisp on a Retina / 4K display without asking the screen for its ratio.
RENDER_SCALE = 2


def svg_markup(name: str, color: str, stroke: float = 1.8) -> str:
    body = _BODIES[name].replace("currentColor", color)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
            f'stroke="{color}" stroke-width="{stroke}" stroke-linecap="round" '
            f'stroke-linejoin="round">{body}</svg>')


def _render(name: str, color: str, size: int, stroke: float) -> QImage:
    px = int(size * RENDER_SCALE)
    image = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    renderer = QSvgRenderer(QByteArray(svg_markup(name, color, stroke).encode("utf-8")))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.Antialiasing)
    renderer.render(painter, QRectF(0, 0, px, px))
    painter.end()
    return image


def pixmap(name: str, color: str, size: int = 20, stroke: float = 1.8) -> QPixmap:
    key = (name, color, size, stroke)
    cached = _CACHE.get(key)
    if cached is None:
        cached = QPixmap.fromImage(_render(name, color, size, stroke))
        cached.setDevicePixelRatio(RENDER_SCALE)
        _CACHE[key] = cached
    return cached


def icon(name: str, color: str, size: int = 20, active_color: str = "",
         stroke: float = 1.8) -> QIcon:
    """A QIcon; `active_color` (optional) is used for the checked state."""
    ic = QIcon()
    ic.addPixmap(pixmap(name, color, size, stroke), QIcon.Normal, QIcon.Off)
    if active_color:
        ic.addPixmap(pixmap(name, active_color, size, stroke), QIcon.Normal, QIcon.On)
        ic.addPixmap(pixmap(name, active_color, size, stroke), QIcon.Active, QIcon.On)
    return ic


def chip_icon(name: str, size: int = 15, stroke: float = 1.8) -> QIcon:
    """An icon in the colour of a ghost button's words (studio_theme.ghost_qss):
    soft text while off, white while on (lit), faint while it can't be clicked."""
    from esdtools.ui import studio_theme as T
    ic = QIcon()
    off = pixmap(name, T.TEXT_SOFT, size, stroke)
    on = pixmap(name, "#FFFFFF", size, stroke)
    faint = pixmap(name, T.FAINT, size, stroke)
    for mode in (QIcon.Normal, QIcon.Active, QIcon.Selected):
        ic.addPixmap(off, mode, QIcon.Off)
        ic.addPixmap(on, mode, QIcon.On)
    ic.addPixmap(faint, QIcon.Disabled, QIcon.Off)
    ic.addPixmap(faint, QIcon.Disabled, QIcon.On)
    return ic


def write_png(name: str, color: str, size: int, folder: str, tag: str = "") -> str:
    """Write `name` as name.png and name@2x.png, for use in a stylesheet."""
    stem = f"{name}_{tag}" if tag else name
    path = os.path.join(folder, f"{stem}.png")
    _render(name, color, size, 1.8).scaled(
        size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation).save(path)
    _render(name, color, size, 1.8).save(os.path.join(folder, f"{stem}@2x.png"))
    return path
