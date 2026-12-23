"""
script_import_dialog.py

Load… of a Python script or notebook made outside ESD tools: what was read
from it (core/script_import.py: read, never run), what was left out and
why, each with its line, and the files it will open. Nothing is built
until "Build the plot" is clicked.
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPushButton, QTextBrowser, QVBoxLayout,
)

from esdtools.core import htmltext as html
from esdtools.ui import theme as T


def report_html(reading, name: str) -> str:
    """The report: what will be built, the files, then what was left out."""
    esc = html.escape
    parts = []
    if reading.layers:
        parts.append("<h3>What will be built</h3><ul>")
        for i, layer in enumerate(reading.layers, 1):
            parts.append(f"<li><b>Layer {i}</b>: {esc(layer.describe())}"
                         + (f" <span style='color:{T.TEXT_MUTED}'>(line {esc(layer.line)})</span>"
                            if layer.line else "") + "</li>")
        if reading.projection:
            parts.append(f"<li><b>Map</b>: {esc(reading.projection)}"
                         + (", its extent" if reading.extent else "") + "</li>")
        if reading.titles:
            parts.append("<li><b>Titles</b>: "
                         + esc(", ".join(f"{k}: {v}" for k, v in reading.titles.items()))
                         + "</li>")
        parts.append("</ul>")
        files = sorted({layer.file for layer in reading.layers if layer.file})
        if files:
            parts.append("<h3>Files it opens</h3><ul>")
            for f in files:
                here = "://" in f or "*" in f or os.path.exists(f)
                parts.append(f"<li>{esc(f)}" + ("" if here else
                             f" <span style='color:{T.DANGER}'>(not found)</span>") + "</li>")
            parts.append("</ul>")
    else:
        parts.append(f"<p><b>No map layer was found in {esc(name)}.</b> It may draw "
                     "something Plot Studio doesn't make (a line plot, several panels), or "
                     "work the data out in ways that can't be read without running it.</p>")
    used = reading.understood
    if used:
        parts.append("<h3>Read from the script</h3><ul>")
        for n in used:
            parts.append(f"<li><span style='color:{T.TEXT_MUTED}'>{esc(_where(n.line))}</span> "
                         f"{esc(n.text)}</li>")
        parts.append("</ul>")
    left = reading.left_out
    if left:
        parts.append("<h3>Left out</h3><ul>")
        for n in left:
            parts.append(f"<li><span style='color:{T.TEXT_MUTED}'>{esc(_where(n.line))}</span> "
                         f"{esc(n.text)}</li>")
        parts.append("</ul>")
    return "".join(parts)


def _where(line: str) -> str:
    if not line:
        return ""
    return f"{line}:" if line.startswith("cell") else f"line {line}:"


class ScriptImportDialog(QDialog):
    """What a script draws, before building it (accept: build)."""

    def __init__(self, reading, name: str, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"Read {name}")
        self.setModal(True)
        self.resize(620, 560)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(18, 16, 18, 16)
        lay.setSpacing(10)
        head = QLabel(f"<b>{html.escape(name)}</b> wasn't made by ESD tools. It was read "
                      "(not run) to find the plot it makes: what is understood is built "
                      "as layers you can then change; the rest is listed below.")
        head.setWordWrap(True)
        lay.addWidget(head)
        self.report = QTextBrowser()
        self.report.setOpenExternalLinks(False)
        self.report.setHtml(report_html(reading, name))
        lay.addWidget(self.report, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("Ghost")
        cancel.setCursor(Qt.PointingHandCursor)
        cancel.setFixedHeight(T.CTRL_H)
        cancel.clicked.connect(self.reject)
        row.addWidget(cancel)
        self.build_btn = QPushButton("Build the plot")
        self.build_btn.setObjectName("Primary")
        self.build_btn.setCursor(Qt.PointingHandCursor)
        self.build_btn.setFixedHeight(T.CTRL_H)
        self.build_btn.setEnabled(bool(reading.layers))
        self.build_btn.clicked.connect(self.accept)
        row.addWidget(self.build_btn)
        lay.addLayout(row)
