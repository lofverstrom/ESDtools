"""
frame_dialog.py

Where and how the time bar's "Save frames" saves each frame: folder, name
pattern (with a live example), format, width and resolution, and the look of
the file as Save figure has it: background, margins, what is saved and, in a
PDF or SVG, the shaded fields as vectors or one image. Styled like the Plot
page. The choices are kept with the preferences (app_settings.py).
"""
from __future__ import annotations

import os
from typing import Dict

from PySide6.QtWidgets import (
    QDialog, QFileDialog, QGridLayout, QHBoxLayout, QLineEdit, QVBoxLayout,
)

from esdtools.app import app_settings as prefs
from esdtools.ui import studio as studio_ui
from esdtools.core import timeline

FORMATS = (("PNG", "png"), ("JPEG", "jpg"), ("PDF", "pdf"), ("SVG", "svg"))


class FrameSaveDialog(QDialog):
    """The settings; "Save this frame" also saves the frame shown now with
    them (`save_now` True when the dialog closes that way)."""

    def __init__(self, tokens: Dict[str, str], parent=None, can_save_now: bool = True):
        super().__init__(parent)
        #: Closed with "Save this frame": the caller saves the frame shown now.
        self.save_now = False
        S = studio_ui.studio()
        C, T = S.C, S.T
        self.tokens = dict(tokens) or {"var": "tas", "date": "1995-06-15 12:00",
                                       "step": "015", "layer": "Layer 1", "n": "0001"}
        self.setWindowTitle("Save frames")
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(520)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        col.addWidget(C.label("Every frame you step to or play is saved here, named after "
                              "the frame, so a folder of frames sorts in time order.",
                              T.LABEL, wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        self.folder = QLineEdit(str(prefs.get("frames_dir") or ""))
        self.folder.setStyleSheet(T.EDIT)
        self.folder.setFixedHeight(30)
        self.folder.setPlaceholderText("Choose a folder…")
        row = QHBoxLayout()
        row.addWidget(self.folder, 1)
        row.addWidget(C.ghost_button("Browse", self._browse, height=30, pad_x=10))
        grid.addWidget(C.label("Folder", T.LABEL), 0, 0)
        grid.addLayout(row, 0, 1)

        self.pattern = QLineEdit(str(prefs.get("frames_pattern") or timeline.DEFAULT_PATTERN))
        self.pattern.setStyleSheet(T.EDIT)
        self.pattern.setFixedHeight(30)
        self.pattern.textChanged.connect(self._preview)
        grid.addWidget(C.label("Name", T.LABEL), 1, 0)
        grid.addWidget(self.pattern, 1, 1)
        grid.addWidget(C.label("{var} variable · {date} time · {step} step number · "
                               "{layer} layer name · {n} frame count", T.LABEL_SMALL,
                               wrap=True), 2, 1)

        self.format = C.combo(list(FORMATS), str(prefs.get("frames_format") or "png"))
        self.format.currentIndexChanged.connect(self._preview)
        grid.addWidget(C.label("Format", T.LABEL), 3, 0)
        grid.addWidget(self.format, 3, 1)

        size = QHBoxLayout()
        self.width_in = C.FloatField(float(prefs.get("save_width_in") or 10.0), 2, 60,
                                     decimals=1, suffix=" in", width=90)
        self.dpi = C.FloatField(float(prefs.get("save_dpi") or 200), 50, 1200, decimals=0,
                                suffix=" dpi", width=100)
        size.addWidget(self.width_in)
        size.addWidget(self.dpi)
        size.addStretch(1)
        grid.addWidget(C.label("Size", T.LABEL), 4, 0)
        grid.addLayout(size, 4, 1)

        # As Save figure has them (render/draw.save).
        self.background = C.Segmented(
            [("Map style", False), ("Transparent", True)],
            bool(prefs.get("frames_transparent")), height=30,
            tips=["The figure color of the current map style",
                  "No background behind the map (PNG, PDF, SVG; not JPEG)"])
        self.background.changed.connect(self._preview)
        grid.addWidget(C.label("Background", T.LABEL), 5, 0)
        grid.addWidget(self.background, 5, 1)
        self.margins = C.Segmented(
            [("As on screen", False), ("Tight", True)], bool(prefs.get("frames_tight")),
            height=30, tips=["The figure's own margins, as on screen",
                             "The empty space around the figure trimmed off (nothing drawn "
                             "is cut); the frames may then differ a little in size"])
        grid.addWidget(C.label("Margins", T.LABEL), 6, 0)
        grid.addWidget(self.margins, 6, 1)
        part = str(prefs.get("frames_part") or "all")
        self.part = C.Segmented([("Whole figure", "all"), ("Without colorbars", "map")],
                                part if part in ("all", "map") else "all", height=30,
                                tips=["The map, layers, colorbars and titles",
                                      "No colorbar: the map takes their room"])
        grid.addWidget(C.label("What", T.LABEL), 7, 0)
        grid.addWidget(self.part, 7, 1)
        self.fields = C.Segmented(
            [("Vector", False), ("Image", True)], bool(prefs.get("frames_fields_image")),
            height=30, tips=["PDF and SVG: every contour band and grid cell a vector shape",
                             "PDF and SVG: the shaded fields as one image at the resolution "
                             "above; the map, lines, arrows and text stay vectors (much "
                             "smaller files)"])
        self.fields.changed.connect(self._preview)
        grid.addWidget(C.label("Shaded fields", T.LABEL), 8, 0)
        grid.addWidget(self.fields, 8, 1)
        col.addLayout(grid)

        self.example = C.label("", T.LABEL_SMALL, wrap=True)
        col.addWidget(self.example)
        col.addWidget(C.label("The height follows the map's shape on screen, as with Save "
                              "figure. Files with the same name are replaced.",
                              T.LABEL_SMALL, wrap=True))
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        buttons.addWidget(C.ghost_button("Cancel", self.reject, height=30, pad_x=12))
        # The frame on screen now, saved with these settings (stepping saves
        # only the frames stepped to after Save frames is on).
        self.save_now_btn = C.ghost_button("⤓ Save this frame", self._accept_and_save,
                                           height=30, pad_x=12)
        self.save_now_btn.setToolTip("Keep these settings and save the frame shown on the "
                                     "map now with them")
        self.save_now_btn.setEnabled(bool(can_save_now))
        buttons.addWidget(self.save_now_btn)
        buttons.addWidget(C.primary_button("Save these settings", self._accept))
        col.addLayout(buttons)
        self._preview()

    def _browse(self):
        start = self.folder.text().strip() or os.path.expanduser("~")
        path = QFileDialog.getExistingDirectory(self, "Folder for the frames", start)
        if path:
            self.folder.setText(path)

    def _preview(self, *_):
        fmt = self.format.currentData() or "png"
        name = timeline.frame_file_name(self.pattern.text(), self.tokens, fmt)
        self.example.setText(f"This frame would be:  {name}")
        vector = fmt in ("pdf", "svg")
        # Shaded fields only matter in a PDF or SVG; JPEG has no transparency.
        self.fields.setEnabled(vector)
        self.background.setEnabled(fmt != "jpg")
        self.dpi.setEnabled(not vector or bool(self.fields.value()))

    def _accept_and_save(self):
        self.save_now = True
        if not self._accept():
            self.save_now = False

    def _accept(self) -> bool:
        folder = self.folder.text().strip()
        if not folder:
            self.example.setText("Choose a folder first.")
            return False
        prefs.put("frames_dir", folder)
        prefs.put("frames_pattern", self.pattern.text().strip() or timeline.DEFAULT_PATTERN)
        prefs.put("frames_format", self.format.currentData() or "png")
        prefs.put("save_width_in", float(self.width_in.value()))
        prefs.put("save_dpi", int(self.dpi.value()))
        prefs.put("frames_transparent", bool(self.background.value()))
        prefs.put("frames_tight", bool(self.margins.value()))
        prefs.put("frames_part", str(self.part.value() or "all"))
        prefs.put("frames_fields_image", bool(self.fields.value()))
        self.accept()
        return True
