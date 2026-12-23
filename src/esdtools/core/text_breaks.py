"""
text_breaks.py

A line break typed in a one-line box: \\n (a backslash and n) starts a new
line in titles, axis labels, colorbar and legend labels, gridline labels
placed by hand and text on the map:

    Sea surface\\ntemperature      ->  Sea surface
                                       temperature

Inside LaTeX ($...$) it is left alone: \\nu, \\nabla and \\neq stay as they are,
and two backslashes before the n make no break. The boxes
keep what was typed; the break is made where the text is drawn (figure.py's
guard_text) and where it is written into exported code (repr then writes
the break as \\n in the string, which Python reads back as one).

No Qt, no matplotlib.
"""
from __future__ import annotations

import re
from typing import Any

#: What is typed for a new line.
TYPED = "\\n"
#: Said in the boxes' tooltips.
TIP = "\\n starts a new line."

# $...$ (not \$), or a backslash and n, or two backslashes.
_PARTS = re.compile(r"(?<!\\)\$(?:[^$\\]|\\.)*(?<!\\)\$|\\\\|\\n")


def breaks(text: Any) -> Any:
    """`text` with each typed \\n outside $...$ made a line break."""
    if not isinstance(text, str) or TYPED not in text:
        return text

    def one(m):
        part = m.group(0)
        if part == "\\n":
            return "\n"
        return part                            # ($...$ or \\: as typed)
    return _PARTS.sub(one, text)


def typed(text: Any) -> Any:
    """A text with line breaks as a one-line box shows it (each break \\n)."""
    if not isinstance(text, str) or "\n" not in text:
        return text
    return text.replace("\r\n", "\n").replace("\n", TYPED)
