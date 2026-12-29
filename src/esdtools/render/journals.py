"""
journals.py

Figure widths for journals (Save figure › Journal), and the figure drawn at
its true size: at the width it prints at, so its text prints at its point
size (a 9 pt label prints at 9 pt), the map taking what room is left. No Qt.

    JOURNALS                     (key, words, width in inches or None)
    width_of("nature1")          3.50 (89 mm)
    true_size(screen_in, width_in) -> (width, height) in inches, the screen's shape

The widths, as each publisher gives them:

* AMS journals: one column 19 picas (3.2 in, 8 cm); two columns 33 picas
  (5.5 in, 14 cm); more than two columns 39 picas (6.5 in, 16.5 cm).
  https://ametsoc.org/index.cfm/ams/publications/author-information/figure-information-for-authors/figure-sizing
* Nature: 89 mm (single column), 183 mm (double column), and 120 to 136 mm
  (a column and a half) where necessary; text 5 to 7 pt.
  https://research-figure-guide.nature.com/figures/building-and-exporting-figure-panels/
  https://www.nature.com/nature/for-authors/final-submission

AGU's graphics guide gives no standard widths (it asks for files at a
readable size), so AGU is not listed: Any width covers it.
https://agu.org/Publish-with-AGU/Publish/Author-Resources/Graphic-Requirements
"""
from __future__ import annotations

from typing import Optional, Tuple

MM = 1.0 / 25.4

#: (key, words, width in inches; None: any width)
JOURNALS = (
    ("custom", "Any width", None),
    ("ams1", "AMS, one column (3.2 in)", 3.2),
    ("ams2", "AMS, two columns (5.5 in)", 5.5),
    ("ams3", "AMS, full width (6.5 in)", 6.5),
    ("nature1", "Nature, one column (89 mm)", round(89 * MM, 2)),
    ("nature15", "Nature, 1.5 columns (120 mm)", round(120 * MM, 2)),
    ("nature2", "Nature, two columns (183 mm)", round(183 * MM, 2)),
)


def width_of(key: str) -> Optional[float]:
    """A journal's width in inches (None: Any width, or not one of them)."""
    return next((w for k, _words, w in JOURNALS if k == key), None)


def journal_for(width_in: float) -> str:
    """The journal whose width this is (to 0.01 in), else "custom"."""
    for key, _words, w in JOURNALS:
        if w is not None and abs(float(width_in) - w) < 0.011:
            return key
    return "custom"


def true_size(screen_in: Tuple[float, float], width_in: float) -> Tuple[float, float]:
    """The figure at `width_in` inches wide, in the shape it has on screen."""
    sw, sh = screen_in
    w = float(width_in)
    return w, round(w * float(sh) / max(float(sw), 1e-6), 3)
