"""
pages.py

Plain pages an app's sidebar opens: a help page (HTML), a How to cite page,
an About page, each under the same page header. Plot Studio's help pages
(app/help_pages.py) and Projection Studio's are built from these.
"""
from __future__ import annotations

import html
from typing import Callable, Iterable, Sequence, Tuple

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont, QGuiApplication
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPlainTextEdit, QScrollArea, QTextBrowser, QVBoxLayout, QWidget,
)

from esdtools.ui import theme as T
from esdtools.ui.widgets import Card, GhostButton, icon_label


def page_header(icon_name: str, title: str, subtitle: str = "") -> Card:
    """The card at the top of a page: icon, title, a line under it."""
    card = Card()
    lay = QHBoxLayout(card)
    lay.setContentsMargins(18, 12, 18, 12)
    lay.setSpacing(12)
    lay.addWidget(icon_label(icon_name, T.TEXT, 28))
    col = QVBoxLayout()
    col.setSpacing(0)
    label = QLabel(title)
    label.setObjectName("PageTitle")
    col.addWidget(label)
    if subtitle:
        sub = QLabel(subtitle)
        sub.setObjectName("Muted")
        col.addWidget(sub)
    lay.addLayout(col, 1)
    return card


#: How long a copy button says "Copied" (ms).
COPIED_MS = 1800


def copy_button(get_text: Callable[[], str], label: str) -> GhostButton:
    """A button that copies to the clipboard, and says so ("✓ Copied") for a
    moment after each click."""
    btn = GhostButton(label)

    def copy():
        QGuiApplication.clipboard().setText(get_text())
        btn.setText("✓  Copied")
        QTimer.singleShot(COPIED_MS, lambda: btn.setText(label))
    btn.clicked.connect(lambda *_: copy())
    btn.setToolTip("Copy to the clipboard")
    # As wide as the longer of its two texts, so it doesn't jump when clicked.
    try:
        from PySide6.QtGui import QFontMetrics
        fm = QFontMetrics(btn.font())
        btn.setMinimumWidth(max(fm.horizontalAdvance(label),
                                fm.horizontalAdvance("✓  Copied")) + 40)
    except Exception:                          # noqa: BLE001 - its own width then
        pass
    return btn


class FitTextBox(QPlainTextEdit):
    """Read-only text exactly as tall as its text (wrapped lines too), so it
    never scrolls: the BibTeX entry on How to cite."""

    def __init__(self, text: str, font: QFont, parent=None):
        super().__init__(text, parent)
        self.setReadOnly(True)
        self.setFont(font)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self._fit()

    def needed_height(self) -> int:
        from PySide6.QtGui import QFontMetrics
        lines = max(1, self.toPlainText().count("\n") + 1)
        try:
            # Wrapped lines count too (QPlainTextEdit's layout counts in lines).
            lines = max(lines, int(round(self.document().documentLayout()
                                         .documentSize().height())))
        except Exception:                      # noqa: BLE001 - the text's own lines
            pass
        try:
            line = QFontMetrics(self.font()).lineSpacing()
            margins = int(2 * self.document().documentMargin()) + 2 * self.frameWidth() + 6
        except Exception:                      # noqa: BLE001 - a plain estimate
            line, margins = 16, 14
        return int(lines * line + margins)

    def _fit(self):
        self.setFixedHeight(self.needed_height())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._fit()                            # narrower: more wrapped lines


class HtmlHelper:
    """Pieces of a help page's HTML, in the theme's colors."""

    def __init__(self):
        self.mono = "font-family: Menlo, 'SF Mono', Consolas, monospace; font-size: 12px;"
        self.code_style = f"background:{T.INFO_BG}; {self.mono} padding: 8px; white-space: pre;"

    def section(self, title: str, body: str) -> str:
        return (f"<h3 style='color:{T.TEXT}; margin: 18px 0 6px 0;'>{html.escape(title)}</h3>"
                f"<div style='color:{T.INFO_TEXT}; line-height: 140%;'>{body}</div>")

    @staticmethod
    def ul(*items: str) -> str:
        return "<ul style='margin-top:2px; margin-bottom:2px;'>" + "".join(
            f"<li style='margin-bottom:4px;'>{i}</li>" for i in items) + "</ul>"

    def pre(self, text: str) -> str:
        return f"<pre style='{self.code_style}'>{html.escape(text)}</pre>"


class HtmlPage(QWidget):
    """A page of text: a header, then HTML in a card."""

    def __init__(self, icon_name: str, title: str, subtitle: str, body_html: str,
                 parent=None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(page_header(icon_name, title, subtitle))
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(6, 6, 6, 6)
        self.text = QTextBrowser()
        self.text.setObjectName("HelpText")
        self.text.setOpenExternalLinks(True)
        self.text.setHtml(body_html)
        lay.addWidget(self.text)
        col.addWidget(card, 1)


class CitationPage(QWidget):
    """How to cite: one card per entry (APA and BibTeX, each with a copy
    button), and what it is built on: the libraries one by one (name,
    reference), or `built_on` in a sentence; `note` (muted) under them."""

    def __init__(self, subtitle: str, intro: str,
                 entries: Iterable[Tuple[str, str, str]],
                 libraries: Sequence[Tuple[str, str]] = (), built_on: str = "",
                 note: str = "", parent=None):
        super().__init__(parent)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        col = QVBoxLayout(body)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(page_header("quote", "How to cite", subtitle))
        if intro:
            label = QLabel(intro)
            label.setObjectName("SectionNote")
            label.setWordWrap(True)
            col.addWidget(label)
        mono = QFont("Menlo")
        mono.setStyleHint(QFont.Monospace)
        mono.setPixelSize(12)
        for title, apa, bib in entries:
            card = Card()
            lay = QVBoxLayout(card)
            lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 12)
            lay.setSpacing(8)
            head = QLabel(title)
            head.setObjectName("SectionTitle")
            lay.addWidget(head)
            apa_label = QLabel(apa)
            apa_label.setWordWrap(True)
            apa_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
            lay.addWidget(apa_label)
            bib_box = FitTextBox(bib, mono)
            bib_box.setObjectName("BibTeX")
            lay.addWidget(bib_box)
            buttons = QHBoxLayout()
            buttons.addWidget(copy_button(lambda a=apa: a, "Copy APA"))
            buttons.addWidget(copy_button(lambda b=bib: b, "Copy BibTeX"))
            buttons.addStretch()
            lay.addLayout(buttons)
            col.addWidget(card)
        if libraries or built_on:
            card = Card()
            lay = QVBoxLayout(card)
            lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 12)
            lay.setSpacing(8)
            head = QLabel("Built on")
            head.setObjectName("SectionTitle")
            lay.addWidget(head)
            for name, ref in libraries:
                ref_label = QLabel(f"<b>{html.escape(name)}</b>: {html.escape(ref)}")
                ref_label.setWordWrap(True)
                ref_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
                lay.addWidget(ref_label)
            if built_on:
                built = QLabel(built_on)
                built.setWordWrap(True)
                lay.addWidget(built)
            col.addWidget(card)
        if note:
            muted = QLabel(note)
            muted.setObjectName("Muted")
            muted.setWordWrap(True)
            col.addWidget(muted)
        col.addStretch()
        scroll.setWidget(body)
        outer.addWidget(scroll)


def package_versions(packages: Sequence[str]) -> str:
    """'name version' per line, read from the installed packages' metadata
    (not by importing them: Cartopy alone takes a second to import)."""
    from importlib import metadata
    lines = []
    for package in packages:
        try:
            lines.append(f"{package} {metadata.version(package)}")
        except metadata.PackageNotFoundError:
            lines.append(f"{package} — not installed")
    return "\n".join(lines)


class AboutPage(QWidget):
    """The app's name and version, what it does, and what it runs on."""

    def __init__(self, icon_name: str, name: str, version: str, text: str,
                 packages: Sequence[str] = (), parent=None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(18, 16, 22, 22)
        col.setSpacing(14)
        col.addWidget(page_header(icon_name, "About", f"{name} {version}"))
        body = Card()
        bl = QVBoxLayout(body)
        bl.setContentsMargins(22, 20, 22, 22)
        msg = QLabel(text + ("\n\n" + package_versions(packages) if packages else ""))
        msg.setWordWrap(True)
        msg.setObjectName("SectionNote")
        msg.setTextInteractionFlags(Qt.TextSelectableByMouse)
        bl.addWidget(msg)
        col.addWidget(body)
        col.addStretch()
