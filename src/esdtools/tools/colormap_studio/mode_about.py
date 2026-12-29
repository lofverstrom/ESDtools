"""
mode_about.py  (Colormap Studio; part of what was modes.py)

How to and How to cite (HowToMode, CitationMode).
"""
from __future__ import annotations

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from esdtools.ui import palette as _palette
from typing import Optional
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QScrollArea, QFrame, QApplication,
)
from widgets import card_shadow
from mode_common import (
    CARD_STYLE, UI_FS, UI_LABEL, UI_LABEL_STRONG, _ghost_button, _title_label,
)

# The colors of its surface: dark, or the theme's (Settings > Appearance).
_pal, _hover = _palette.surface()


# ---------------------------------------------------------------------------
# How to
# ---------------------------------------------------------------------------
HOWTO_HTML = """
<h3>Six ways to make a colormap</h3>
<p><b>Splice</b>: put parts of several colormaps side by side. Each card takes a slice
of one colormap (drag the two handles on its bar) and a share of the finished bar
(its weight; the padlock keeps a weight while the others trade the rest). Smooth
joins blends the seams; drag a card by its grip to reorder.</p>
<p><b>Rebalance</b>: move where the colors of one colormap sit. Click either bar to put
a point on a color, then drag it along the lower bar: each side stretches to fit and
the ends stay put. Shift rolls the colormap along itself.</p>
<p><b>Recolor</b>: give a colormap new colors at its start, middle and end (click a swatch,
or type a hex code or a color name; ↺ goes back to the original's). The new colormap
steps between them as the original does: RdBu with its blues swapped for yellows climbs
in lightness and colorfulness just as the blues did. <b>Lightness: Like the original</b>
keeps every color's lightness, so the map looks the same in grey (a yellow end as dark as
RdBu's navy is brown); <b>Like my colors</b> ends at exactly the colors you picked.
<b>Two sides</b> has a middle (RdBu), <b>One way</b> runs from start to end (viridis).
<b>Match the other side</b> makes the start as light and as colorful as the end, in the
opposite hue. Start from <b>Nothing</b> for a smooth colormap through your colors. The
grey bars under each show how light every color is.</p>
<p><b>Discretize</b>: cut a colormap into boxes, then recolor, insert, delete or lock
boxes. Right-click a box for its menu; Interpolate fills between locked boxes.</p>
<p><b>From image</b>: open or paste a picture of a colorbar (a screenshot), and drag a
line along the bar from one end to the other (Rotate turns an upright one on its side).
Continuous blends between its colors (a banded picture's colors spread evenly from end to
end); Banded makes one color per band. Edit in Discretize or Rebalance to go on from
there. The picture is not kept in a saved project, only its colors.</p>
<p><b>From scratch</b>: drag colors from the palette (or type a name or a hex code)
into the boxes.</p>
<h3>The live preview</h3>
<p>The colormap of the tab you are on, continuous (Colors N) and in boxes (Boxes).
<b>On grey</b> shows the bars on a neutral grey, to judge a colormap away from the
page's own color. <b>Equal bands</b> (with data values that have levels) gives each band
between levels an equal share of the colorbar, as Plot Studio's discrete boxes do; off,
each value sits at its own place. Values from a plot show as the plot draws them: evenly
spaced levels are on (the two are then the same); uneven levels on a plain scale are off. <b>Seen as</b> shows it as people with a color-vision deficiency see
it, and the badge says whether it is safe. <b>Sample data</b> draws a field with it.</p>
<h3>Data values</h3>
<p>The chip in the preview's header holds the data values along the colormap (from
Plot Studio's layer, an imported color table, or typed): the rulers then read in
those values, handles snap to the levels (hold Alt to place one freely), and
<b>Match levels</b> gives one box per band between the levels.</p>
<h3>Save, Open, Export and Apply</h3>
<p><b>Save</b> writes the project, every tab as it is, to open again later; <b>Open ▾</b>
reopens one, or imports a color table (.cpt, or value and color lines).
<b>Export ▾</b> writes the finished colormap as Python code or a PNG. Opened from a
layer in Plot Studio, <b>Apply</b> sends it to that layer.</p>
<h3>Keys</h3>
<p>Ctrl/⌘+N new · Ctrl/⌘+O open · Ctrl/⌘+S save · Ctrl/⌘+Z undo · Ctrl/⌘+Shift+Z redo ·
Ctrl/⌘+Shift+L show or hide the live preview.</p>
"""


class HowToMode(QWidget):
    """How to use Colormap Studio, in short. No colormap of its own (the live
    preview is hidden while it shows)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        from PySide6.QtWidgets import QTextBrowser
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)
        root.addWidget(_title_label("How to"))
        self.text = QTextBrowser()
        self.text.setOpenExternalLinks(True)
        self.text.setFrameShape(QFrame.NoFrame)
        self.text.setStyleSheet(
            f"QTextBrowser {{ background: transparent; border: none;"
            f" color: {_pal('#EDEDF2')}; font-size: {UI_FS}px; }}")
        self.text.document().setDefaultStyleSheet(
            f"h3 {{ color: {_pal('#EDEDF2')}; margin-top: 14px; }}"
            f"p {{ color: {_pal('#D6D6DE')}; line-height: 140%; }}")
        self.text.setHtml(HOWTO_HTML)
        root.addWidget(self.text, 1)
        about = QLabel(f"{APP_NAME} {APP_VERSION}, part of Plot Studio. "
                       "How to cite: the page under this one.")
        about.setStyleSheet(UI_LABEL)
        about.setWordWrap(True)
        root.addWidget(about)


# ---------------------------------------------------------------------------
# Mode 4 — How to cite
# ---------------------------------------------------------------------------
#: The citation is Plot Studio's, defined once (core/citation.py):
#: Colormap Studio is part of it, and cited with it.
APP_NAME = "Colormap Studio"
from esdtools import __version__ as _release  # noqa: E402
APP_VERSION = _release


def _cp():
    from esdtools.core import citation
    return citation


def citation_apa() -> str:
    return _cp().apa()


def citation_bibtex() -> str:
    return _cp().bibtex()


class CitationMode(QWidget):
    """How to cite the tool, and who wrote it.

    No colormap of its own: it is a reference page, so it emits nothing and
    the live preview is hidden while it is open.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 20, 20, 20)
        root.setSpacing(12)

        root.addWidget(_title_label("How to cite"))
        intro = QLabel(
            _cp().part_of(APP_NAME) + " The fields in capitals are placeholders "
            "until it is published (core/citation.py)."
        )
        intro.setStyleSheet(UI_LABEL)
        intro.setWordWrap(True)
        root.addWidget(intro)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        inner = QWidget()
        body = QVBoxLayout(inner)
        body.setContentsMargins(0, 0, 8, 0)
        body.setSpacing(12)

        body.addWidget(self._card("Author", [
            (_cp().AUTHOR, True),
            (_cp().AFFILIATION, False),
        ]))
        body.addWidget(self._card("Software", [
            (f"{_cp().APP_NAME} {_cp().APP_VERSION}  (with {APP_NAME} {APP_VERSION})", True),
            ("Built on matplotlib, NumPy and PySide6.", False),
        ]))

        self.apa_box = self._text_block(citation_apa())
        body.addWidget(self._card("Reference (APA)", [], self.apa_box,
                                  copy_text=citation_apa()))
        self.bibtex_box = self._text_block(citation_bibtex(), mono=True)
        body.addWidget(self._card("BibTeX", [], self.bibtex_box,
                                  copy_text=citation_bibtex()))

        body.addStretch()
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

    # -- construction helpers ----------------------------------------------
    def _text_block(self, text: str, mono: bool = False) -> QLabel:
        label = QLabel(text)
        label.setWordWrap(True)
        # Selectable, so the citation can be copied by hand as well as by
        # the button — some people want only one line of it.
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        family = "'SF Mono', 'Consolas', monospace" if mono else "inherit"
        label.setStyleSheet(
            f"font-size: {UI_FS}px; color: {_pal('#EDEDF2')}; font-family: {family};"
            f" background: {_pal('#14151A')}; border: 1px solid {_pal('#2C2D33')};"
            f" border-radius: 8px; padding: 12px;"
        )
        return label

    def _card(self, heading: str, lines, extra: Optional[QLabel] = None,
              copy_text: str = "") -> QFrame:
        card = QFrame()
        card.setObjectName("card")
        card.setStyleSheet(CARD_STYLE)
        card_shadow(card)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 14, 14, 14)
        layout.setSpacing(8)

        head = QHBoxLayout()
        title = QLabel(heading)
        title.setStyleSheet(UI_LABEL_STRONG)
        head.addWidget(title)
        head.addStretch()
        if copy_text:
            btn = _ghost_button("Copy", lambda _=False, s=copy_text: self._copy(s))
            btn.setToolTip("Copy this to the clipboard")
            head.addWidget(btn)
        layout.addLayout(head)

        for text, strong in lines:
            label = QLabel(text)
            label.setWordWrap(True)
            label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            label.setStyleSheet(
                f"font-size: {UI_FS}px; color: "
                f"{_pal('#EDEDF2') if strong else _pal('#9C9CA8')};"
                + (" font-weight: 600;" if strong else "")
            )
            layout.addWidget(label)
        if extra is not None:
            layout.addWidget(extra)
        return card

    def _copy(self, text: str):
        clipboard = QApplication.clipboard()
        if clipboard is not None:
            clipboard.setText(text)
