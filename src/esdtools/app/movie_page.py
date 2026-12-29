"""
movie_page.py

The Movie page: step through time and save it as a movie (MP4, WebM or GIF),
and/or as one image per frame. Each frame is read, pre-processed and drawn
as the Plot page draws it (movie.py does the work, on a worker thread).
Also holds StepRange, the From / To / Every picker the Export data page
uses too.
"""
from __future__ import annotations

import copy
import os
from typing import Any, List, Optional

from PySide6.QtCore import QSettings, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QFileDialog, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QListWidgetItem, QProgressBar, QScrollArea,
    QSpinBox, QVBoxLayout, QWidget,
)

from esdtools.core import data_model as dm
from esdtools.export import camera, movie
from esdtools.render import map_render
from esdtools.ui import theme as T
from esdtools.core import timeline
from esdtools.ui.task_runner import TaskRunner
from esdtools.ui.widgets import (
    flexible_combo, Card, DangerButton, GhostButton, InfoPanel, PrimaryButton, SectionTitle, SegmentedControl, Switch,
    SwitchedNote, fit_fields, icon_label,
)

from esdtools import SETTINGS_ID as SETTINGS  # noqa: E402

PROGRESS_QSS = (f"QProgressBar {{ border: 1px solid #C9D2DE; border-radius: 6px; "
                f"background: #F3F5F8; height: 14px; text-align: center; color: {T.TEXT}; }}"
                f"QProgressBar::chunk {{ background: {T.ACCENT}; border-radius: 5px; }}")


def page_scaffold(owner: QWidget, icon_name: str, title: str, note: str) -> QVBoxLayout:
    """The Settings page's look: a scrolling column with a header card."""
    outer = QVBoxLayout(owner)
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
    scroll.setWidget(body)
    outer.addWidget(scroll)
    header = Card()
    hl = QHBoxLayout(header)
    hl.setContentsMargins(18, 12, 12, 12)
    hl.setSpacing(12)
    hl.addWidget(icon_label(icon_name, T.TEXT, 28))
    heading = QLabel(title)
    heading.setObjectName("PageTitle")
    hl.addWidget(heading)
    sub = QLabel(note)
    sub.setObjectName("Muted")
    sub.setWordWrap(True)
    hl.addWidget(sub, 1)
    col.addWidget(header)
    return col


def card(col: QVBoxLayout, icon_name: str, title: str, note: str = "") -> QVBoxLayout:
    box = Card()
    lay = QVBoxLayout(box)
    lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
    lay.setSpacing(10)
    lay.addWidget(SectionTitle(icon_name, title, note))
    col.addWidget(box)
    return lay


def muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Muted")
    label.setWordWrap(True)
    return label


def spin(lo: int, hi: int, value: int, width: int = 110, prefix: str = "") -> QSpinBox:
    box = QSpinBox()
    box.setRange(lo, hi)
    box.setValue(value)
    box.setPrefix(prefix)
    box.setFixedHeight(T.CTRL_H)
    box.setFixedWidth(width)
    box.setKeyboardTracking(False)
    return box


class StepRange(QWidget):
    """From / To / Every, in the steps of the first layer that moves in time,
    each with its date, and how many frames that makes."""

    changed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        grid = QGridLayout(self)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(6)
        self.first = spin(1, 1, 1)
        self.last = spin(1, 1, 1)
        self.every = spin(1, 100000, 1, width=90)
        self.first_date, self.last_date = muted(""), muted("")
        for r, (text, box, date) in enumerate((("From step", self.first, self.first_date),
                                               ("To step", self.last, self.last_date),
                                               ("Every", self.every, None))):
            label = QLabel(text)
            label.setObjectName("FieldLabel")
            grid.addWidget(label, r, 0)
            grid.addWidget(box, r, 1)
            if date is not None:
                grid.addWidget(date, r, 2)
            box.valueChanged.connect(self._changed)
        self.count = muted("")
        grid.addWidget(self.count, 2, 2)
        grid.setColumnStretch(2, 1)
        self.lead: Optional[timeline.LayerTime] = None

    def set_lead(self, lead: Optional[timeline.LayerTime], first: int, last: int):
        """The lead layer, and the steps (0-based) every moving layer can reach."""
        self.lead = lead
        for box in (self.first, self.last):
            box.blockSignals(True)
            box.setRange(first + 1, last + 1)
        if lead is not None and (self.first.value() - 1 < first or self.first.value() == 1):
            self.first.setValue(lead.index + 1)
        if lead is not None and self.last.value() <= self.first.value():
            self.last.setValue(last + 1)
        for box in (self.first, self.last):
            box.blockSignals(False)
        self._changed()

    def _changed(self, *_):
        if self.lead is not None:
            labels = self.lead.labels
            f, l_ = self.first.value() - 1, self.last.value() - 1
            self.first_date.setText(labels[f] if 0 <= f < len(labels) else "")
            self.last_date.setText(labels[l_] if 0 <= l_ < len(labels) else "")
            n = len(self.deltas())
            self.count.setText(f"{n} frame{'s' if n != 1 else ''}"
                               + ("  (backwards)" if l_ < f else ""))
        self.changed.emit()

    def deltas(self) -> List[int]:
        if self.lead is None:
            return [0]
        return movie.deltas_for(self.lead.index, self.first.value() - 1,
                                self.last.value() - 1, self.every.value())


#: The gap between buttons in a row on this page (segments included).
BUTTON_GAP = 6


def _ordinal(n: int) -> str:
    """2nd, 3rd, 4th, 11th, 21st, ..."""
    n = int(n)
    if 10 <= n % 100 <= 20:
        return f"{n}th"
    return f"{n}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


class MoviePage(QWidget):
    """Frames from the Plot page's current plot, one per step, into a movie."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.layers: List[dm.LayerSpec] = []
        self.store: Optional[dm.DatasetStore] = None
        self.plot_page = None
        self.runner = TaskRunner(self)
        self.runner.progress.connect(self._on_progress)
        self.runner.finished.connect(self._on_finished)
        settings = QSettings(*SETTINGS)

        col = page_scaffold(self, "film", "Movie",
                            "Step through time and save it as a movie, drawn exactly as "
                            "on the Plot page.")

        # -- frames -------------------------------------------------------------
        lay = card(col, "clock", "Frames")
        self.lead_note = muted("")
        lay.addWidget(self.lead_note)
        self.range = StepRange()
        self.range.changed.connect(self._update_summary)
        lay.addWidget(self.range)
        lay.addWidget(muted("Steps are those of the first layer that moves in time. Every "
                            "other layer with a time axis moves by as many steps; layers "
                            "without one stay. Each step is pre-processed as set on the "
                            "Pre-process page (masks with Sync on take each step)."))

        # -- look ---------------------------------------------------------------
        lay = card(col, "palette", "Look")
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        self.fps = spin(1, 60, int(settings.value("movie/fps", 6)), width=100)
        self.fps.setSuffix(" / s")
        self.width_px = spin(320, 7680, int(settings.value("movie/width", 1600)), width=120)
        self.width_px.setSuffix(" px wide")
        self.size_note = muted("")
        # No "Text size": every frame is the figure as it is on the Plot page,
        # text and lines included, at the width asked for (movie_geometry).
        for r, (text, w, tip) in enumerate((
                ("Frame rate", self.fps, "Frames per second"),
                ("Movie resolution", self.width_px,
                 "The movie's frames (MP4 or GIF), in pixels across (or in dpi: Resolution "
                 "in); the height follows the map's shape on the Plot page, and text and "
                 "lines keep their size relative to the figure, as on screen. More "
                 "pixels: sharper, bigger files"))):
            label = QLabel(text)
            label.setObjectName("FieldLabel")
            grid.addWidget(label, r, 0)
            grid.addWidget(w, r, 1)
            w.setToolTip(tip)
            w.valueChanged.connect(self._update_summary)
        # The same resolution in dots per inch of the figure as it is on the
        # Plot page (as Save figure measures it): shown instead of the pixels
        # when "Resolution in" is DPI; the two are kept in step.
        self.movie_dpi = spin(20, 2400, 150, width=120)
        self.movie_dpi.setSuffix(" dpi")
        self.movie_dpi.setToolTip("The movie's resolution in dots per inch of the figure at "
                                  "its size on the Plot page (as Save figure measures it); "
                                  "the pixels follow")
        self.movie_dpi.valueChanged.connect(lambda v: self._from_dpi(self.movie_dpi,
                                                                     self.width_px))
        self.width_px.valueChanged.connect(lambda v: self._to_dpi(self.width_px, self.movie_dpi))
        grid.addWidget(self.movie_dpi, 1, 1)
        self.res_unit = SegmentedControl({"px": "Pixels", "dpi": "DPI"}, spacing=BUTTON_GAP)
        self.res_unit.set_value(str(settings.value("movie/res_unit", "px")))
        self.res_unit.setToolTip("Set the resolution (the movie's and the PNG frames') in "
                                 "pixels across, or in dots per inch of the figure")
        self.res_unit.changed.connect(lambda _v: self._show_res_unit())
        label = QLabel("Resolution in")
        label.setObjectName("FieldLabel")
        grid.addWidget(label, 2, 0)
        grid.addWidget(self.res_unit, 2, 1, 1, 2, Qt.AlignLeft)
        grid.addWidget(self.size_note, 1, 2)
        # Size for: a shape and width made for slides, social media or a phone
        # (export/movie.SIZE_TARGETS), or the Plot page's own shape.
        self.size_for = QComboBox()
        self.size_for.addItem("As on the Plot page", "")
        for key, (words, px, _shape) in movie.SIZE_TARGETS.items():
            self.size_for.addItem(f"{words}, {px} px", key)
        self.size_for.setToolTip("A shape and width for where the movie will be shown. The "
                                 "map is drawn in that shape (text keeps its size); As on "
                                 "the Plot page keeps the figure's own shape")
        flexible_combo(self.size_for, min_w=260)
        saved_for = str(settings.value("movie/size_for", "") or "")
        self.size_for.setCurrentIndex(max(0, self.size_for.findData(saved_for)))
        self.size_for.currentIndexChanged.connect(lambda _i: self._on_size_for())
        label = QLabel("Size for")
        label.setObjectName("FieldLabel")
        grid.addWidget(label, 3, 0)
        grid.addWidget(self.size_for, 3, 1, 1, 2, Qt.AlignLeft)
        grid.setColumnStretch(2, 1)
        lay.addLayout(grid)
        self.colors = SegmentedControl({"held": "Held", "span": "Span all frames",
                                        "each": "Each frame"}, spacing=BUTTON_GAP)
        self.colors.set_value(str(settings.value("movie/colors", "held")))
        row = QHBoxLayout()
        label = QLabel("Colors")
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        row.addWidget(self.colors)
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(SwitchedNote({
            "held": "Every frame uses the color range of the step shown on the Plot page "
                    "(or the one held by its time bar). Layers with a Manual range always "
                    "keep theirs.",
            "span": "The range over all frames, so nothing goes off the scale (every frame "
                    "is read twice). Layers with a Manual range always keep theirs.",
            "each": "The range of that frame (the colorbar changes). Layers with a Manual "
                    "range always keep theirs.",
        }, control=self.colors))
        row = QHBoxLayout()
        self.date_title = Switch(settings.value("movie/date_title", "true") in (True, "true"))
        row.addWidget(self.date_title)
        row.addWidget(QLabel("Show each frame's date in the right-hand title, if it's empty"))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(muted("Any title can carry the frame's time: put {date}, {time}, {step} or "
                            "{var} in it (Plot page → Map tab → Titles)."))
        row = QHBoxLayout()
        row.setSpacing(8)
        self.keep_stride = Switch(settings.value("movie/keep_stride", "true") in (True, "true"))
        row.addWidget(self.keep_stride)
        row.addWidget(QLabel("Keep detail at every"))
        # N: Detail's "every N-th point" to start with (Load Data, the Plot
        # page's Show box); typed here, it is the movie's own.
        self.stride_spin = spin(1, 1000, 1, width=80)
        self.stride_spin.setToolTip("Use every N-th grid point, in both directions, in each "
                                    "frame. Starts at the Plot page's Detail; a number set "
                                    "here is for the movie only.")
        self._stride_edited = False
        self.stride_spin.valueChanged.connect(self._on_stride_edited)
        row.addWidget(self.stride_spin)
        self.keep_stride_label = QLabel("point")
        row.addWidget(self.keep_stride_label)
        row.addStretch(1)
        lay.addLayout(row)
        self.keep_stride_note = muted("")
        lay.addWidget(self.keep_stride_note)
        self.keep_stride.toggled.connect(lambda *_: self._update_stride_note())

        # -- camera ---------------------------------------------------------------
        self._build_camera(col, settings)

        # -- output ---------------------------------------------------------------
        lay = card(col, "file", "Output")
        self.format = SegmentedControl({k: v[0] for k, v in movie.FORMATS.items()},
                                       spacing=BUTTON_GAP)
        whys = {}
        for fmt in movie.ENCODERS:
            ok_f, why_f = movie.available(fmt)
            self.format.set_option_enabled(fmt, ok_f, why_f)
            if not ok_f:
                # Greyed out, and saying why on the button itself.
                self.format.set_option_text(fmt, movie.FORMATS[fmt][0].split(" (")[0]
                                            + " (needs ffmpeg)")
                whys[fmt] = why_f
        ok, why = "mp4" not in whys, whys.get("mp4", "")
        wanted = str(settings.value("movie/format", "mp4"))
        self.format.set_value(wanted if wanted in movie.FORMATS and wanted not in whys
                              else ("mp4" if ok else "gif"))
        self.format.changed.connect(self._on_format)
        row = QHBoxLayout()
        label = QLabel("Format")
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        row.addWidget(self.format)
        row.addStretch(1)
        lay.addLayout(row)
        # A GIF kept under a size (for e-mail, chat and slides): smaller frames,
        # then fewer, until it fits.
        row = QHBoxLayout()
        row.setSpacing(8)
        self.gif_cap = Switch(settings.value("movie/gif_cap", "false") in (True, "true"))
        row.addWidget(self.gif_cap)
        self.gif_cap_label = QLabel("Keep a GIF under")
        row.addWidget(self.gif_cap_label)
        self.gif_mb = spin(1, 100, int(settings.value("movie/gif_mb", 8)), width=100)
        self.gif_mb.setSuffix(" MB")
        self.gif_mb.setToolTip("If the GIF comes out bigger, its frames are made smaller "
                               "(down to half the width), then every other frame is left "
                               "out (the same length in time), until it fits")
        row.addWidget(self.gif_mb)
        row.addStretch(1)
        self.gif_cap_row = row
        lay.addLayout(row)
        # A still beside the movie: for a slide, a web page or a video's cover.
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel("Poster frame")
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        self.poster = SegmentedControl(dict(movie.POSTERS), spacing=BUTTON_GAP,
                                       tips={"": "No still",
                                             "first": "Also save the first frame as a PNG, "
                                                      "beside the movie (<name>_poster.png)",
                                             "middle": "Also save the middle frame as a PNG, "
                                                       "beside the movie (<name>_poster.png)",
                                             "last": "Also save the last frame as a PNG, "
                                                     "beside the movie (<name>_poster.png)"})
        self.poster.set_value(str(settings.value("movie/poster", "") or ""))
        row.addWidget(self.poster)
        row.addStretch(1)
        lay.addLayout(row)
        self.format_note = muted("" if ok else why + ". GIF works without it.")
        # Only when there is something to say (empty, it still took a line).
        self.format_note.setVisible(not ok)
        lay.addWidget(self.format_note)
        # Not filled in from an earlier movie, and not remembered (a path
        # names folders on this computer; see export_page).
        settings.remove("movie/path")
        self.path = QLineEdit("")
        self.path.setPlaceholderText("Where to save the movie…")
        self.path.setFixedHeight(T.CTRL_H)
        row = QHBoxLayout()
        row.addWidget(self.path, 1)
        browse = GhostButton("Browse", "folder")
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        lay.addLayout(row)
        row = QHBoxLayout()
        self.keep_frames = Switch(False)
        row.addWidget(self.keep_frames)
        row.addWidget(QLabel("Also keep every frame as a PNG, in a folder beside the movie, at"))
        # The PNGs' own resolution (for print or slides, say), apart from the movie's.
        self.frames_width = spin(320, 12000, int(settings.value("movie/frames_width", 1600)),
                                 width=130)
        self.frames_width.setSuffix(" px wide")
        self.frames_width.setToolTip("The PNG frames' resolution, in pixels across (the "
                                     "height follows the map's shape). Independent of the "
                                     "movie's: e.g. a small GIF and large PNGs for print")
        self.frames_width.valueChanged.connect(self._update_summary)
        self.keep_frames.toggled.connect(self._update_summary)
        row.addWidget(self.frames_width)
        self.frames_dpi = spin(20, 4800, 300, width=120)
        self.frames_dpi.setSuffix(" dpi")
        self.frames_dpi.setToolTip("The PNG frames' resolution in dots per inch of the "
                                   "figure at its size on the Plot page")
        self.frames_dpi.valueChanged.connect(lambda v: self._from_dpi(self.frames_dpi,
                                                                      self.frames_width))
        self.frames_width.valueChanged.connect(
            lambda v: self._to_dpi(self.frames_width, self.frames_dpi))
        row.addWidget(self.frames_dpi)
        row.addStretch(1)
        lay.addLayout(row)
        self.frames_note = muted("")
        lay.addWidget(self.frames_note)

        # -- go -------------------------------------------------------------------
        lay = card(col, "chart", "Make it")
        row = QHBoxLayout()
        row.setSpacing(BUTTON_GAP + 4)
        self.go_btn = PrimaryButton("Make movie", "film", "")
        self.go_btn.clicked.connect(self.start)
        row.addWidget(self.go_btn)
        # Cancel in the danger color (as Reset elsewhere), and both buttons
        # one height.
        self.cancel_btn = DangerButton("Cancel")
        self.cancel_btn.clicked.connect(self.runner.cancel)
        for b in (self.go_btn, self.cancel_btn):
            b.setFixedHeight(T.CTRL_H)
        self.cancel_btn.setEnabled(False)
        row.addWidget(self.cancel_btn)
        row.addStretch(1)
        lay.addLayout(row)
        self.progress = QProgressBar()
        self.progress.setStyleSheet(PROGRESS_QSS)
        self.progress.setVisible(False)
        lay.addWidget(self.progress)
        self.status = InfoPanel()
        self.status.setVisible(False)
        lay.addWidget(self.status)
        col.addStretch(1)
        fit_fields(self)
        self._sync_dpi()
        self._show_res_unit()
        self.gif_cap.toggled.connect(self._show_gif_cap)
        self._show_gif_cap()

    # -- the camera: a still view, a turning globe or keyframes (export/camera.py) -----
    def _build_camera(self, col, settings):
        lay = card(col, "map", "Camera")
        row = QHBoxLayout()
        label = QLabel("Camera")
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        self.camera = SegmentedControl({"still": "Still", "spin": "Turning globe",
                                        "keys": "Keyframes"}, spacing=BUTTON_GAP,
                                       tips={"still": "The map's view as on the Plot page, "
                                                      "in every frame",
                                             "spin": "The globe turns round as the movie "
                                                     "plays",
                                             "keys": "The view flies between views you "
                                                     "set on the Plot page"})
        self.camera.set_value(str(settings.value("movie/camera", "still") or "still"))
        self.camera.changed.connect(lambda _v: self._show_camera())
        row.addWidget(self.camera)
        row.addStretch(1)
        lay.addLayout(row)
        # Frames: through the time steps, or this step only (a still field turning).
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel("Frames")
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        self.frames_mode = SegmentedControl({"time": "Through the time steps",
                                             "still": "On this step only"},
                                            spacing=BUTTON_GAP)
        self.frames_mode.set_value(str(settings.value("movie/frames_mode", "time") or "time"))
        self.frames_mode.changed.connect(lambda _v: self._show_camera())
        row.addWidget(self.frames_mode)
        self.still_frames = spin(2, 3600, int(settings.value("movie/still_frames", 120)),
                                 width=110)
        self.still_frames.setSuffix(" frames")
        self.still_frames.setToolTip("How many frames, all of the step shown on the Plot "
                                     "page (at 24 / s, 120 frames last 5 s)")
        self.still_frames.valueChanged.connect(lambda _v: self._show_camera())
        row.addWidget(self.still_frames)
        row.addStretch(1)
        self.frames_row = row
        lay.addLayout(row)
        # A turning globe.
        self.spin_box = QWidget()
        sl = QVBoxLayout(self.spin_box)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(8)
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel("Turns")
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        self.turns = spin(1, 20, int(settings.value("movie/turns", 1)), width=80)
        self.turns.setToolTip("How many times the globe turns round over the movie")
        row.addWidget(self.turns)
        self.turn_way = SegmentedControl({"east": "As the Earth turns",
                                          "west": "The other way"}, spacing=BUTTON_GAP)
        self.turn_way.set_value(str(settings.value("movie/turn_way", "east") or "east"))
        row.addWidget(self.turn_way)
        row.addStretch(1)
        sl.addLayout(row)
        row = QHBoxLayout()
        self.as_globe = Switch(settings.value("movie/as_globe", "true") in (True, "true"))
        row.addWidget(self.as_globe)
        row.addWidget(QLabel("On a globe (Orthographic), centred where the map looks"))
        row.addStretch(1)
        sl.addLayout(row)
        self.spin_note = muted("")
        sl.addWidget(self.spin_note)
        lay.addWidget(self.spin_box)
        # Keyframes: views set on the Plot page, each at a frame.
        self.keys_box = QWidget()
        kl = QVBoxLayout(self.keys_box)
        kl.setContentsMargins(0, 0, 0, 0)
        kl.setSpacing(8)
        kl.addWidget(muted("Set the view on the Plot page (drag, zoom, turn the globe), "
                           "then add it here at a frame. The movie flies from each view to "
                           "the next; before the first and after the last it holds still."))
        self.keyframes: List = []              # [(frame from 0, view)]
        self.keys_list = QListWidget()
        self.keys_list.setFixedHeight(120)
        self.keys_list.setMaximumWidth(560)        # never the card's whole width
        self.keys_list.currentRowChanged.connect(lambda _r: self._show_keys_buttons())
        kl.addWidget(self.keys_list)
        row = QHBoxLayout()
        row.setSpacing(8)
        label = QLabel("At frame")
        label.setObjectName("FieldLabel")
        row.addWidget(label)
        self.key_frame = spin(1, 100000, 1, width=100)
        row.addWidget(self.key_frame)
        self.add_key_btn = GhostButton("Add the Plot page's view")
        self.add_key_btn.setToolTip("The map's view on the Plot page now, as a keyframe at "
                                    "this frame (one there already is replaced)")
        self.add_key_btn.clicked.connect(self._add_keyframe)
        row.addWidget(self.add_key_btn)
        self.show_key_btn = GhostButton("Show it on the Plot page")
        self.show_key_btn.setToolTip("Put the Plot page's map in this keyframe's view, to "
                                     "look at it or change it")
        self.show_key_btn.clicked.connect(self._show_keyframe)
        row.addWidget(self.show_key_btn)
        self.remove_key_btn = DangerButton("Remove")
        self.remove_key_btn.clicked.connect(self._remove_keyframe)
        row.addWidget(self.remove_key_btn)
        row.addStretch(1)
        kl.addLayout(row)
        row = QHBoxLayout()
        self.ease = Switch(settings.value("movie/ease", "true") in (True, "true"))
        row.addWidget(self.ease)
        row.addWidget(QLabel("Start and stop each move gently"))
        row.addStretch(1)
        kl.addLayout(row)
        self.keys_note = muted("")
        kl.addWidget(self.keys_note)
        lay.addWidget(self.keys_box)
        self._show_camera()

    def frame_count(self) -> int:
        if self.frames_mode.value() == "still":
            return int(self.still_frames.value())
        return len(self.range.deltas())

    def movie_deltas(self) -> List[int]:
        """Each frame's step from the current one (On this step only: 0s)."""
        if self.frames_mode.value() == "still":
            return [0] * int(self.still_frames.value())
        return self.range.deltas()

    def camera_states(self, state) -> List:
        """Each frame's map, or [] for the Plot page's view in all of them."""
        mode, n = self.camera.value(), self.frame_count()
        if mode == "spin":
            return camera.spin(state, n, float(self.turns.value()),
                               westward=self.turn_way.value() == "west",
                               globe=self.as_globe.isChecked())
        if mode == "keys" and self.keyframes:
            return camera.flight(state, self.keyframes, n, ease=self.ease.isChecked())
        return []

    def _show_camera(self):
        mode = self.camera.value()
        self.spin_box.setVisible(mode == "spin")
        self.keys_box.setVisible(mode == "keys")
        self.still_frames.setVisible(self.frames_mode.value() == "still")
        page = self.plot_page
        proj = ""
        if page is not None and getattr(page, "map_panel", None) is not None:
            proj = page.map_panel.state().get("projection") or ""
        globe = proj in camera.GLOBES
        self.as_globe.setEnabled(not globe)
        self.spin_note.setText(
            f"The map is a globe already ({proj}): it turns as it is." if globe else
            "Off, the map turns in its own projection (round its centre longitude)."
            if not self.as_globe.isChecked() else "")
        self.spin_note.setVisible(bool(self.spin_note.text()))
        self.key_frame.setMaximum(max(1, self.frame_count()))
        self._fill_keys()
        self._update_summary()
        # Through time needs a layer that moves in time; this step only doesn't.
        if hasattr(self, "go_btn") and not self.runner.running:
            self.go_btn.setEnabled(bool(getattr(self, "_plotted", False)) and (
                self.frames_mode.value() == "still" or bool(getattr(self, "_lead_ok", False))))

    def _fill_keys(self):
        row = self.keys_list.currentRow()
        self.keys_list.clear()
        for f, view in self.keyframes:
            item = QListWidgetItem(f"Frame {f + 1}  ·  {camera.describe(view)}")
            self.keys_list.addItem(item)
        if self.keyframes:
            self.keys_list.setCurrentRow(min(max(0, row), len(self.keyframes) - 1))
        page = self.plot_page
        state = page.map_panel.state() if page is not None and \
            getattr(page, "map_panel", None) is not None else {}
        why = camera.why_not(state, self.keyframes)
        late = [f + 1 for f, _v in self.keyframes if f >= self.frame_count()]
        note = why or (f"Frames past the movie's {self.frame_count()} ({', '.join(map(str, late))}) "
                       "are taken as its last." if late else
                       "" if len(self.keyframes) != 1 else
                       "One keyframe: the whole movie in that view. Add another to fly.")
        self.keys_note.setText(note)
        self.keys_note.setVisible(bool(note))
        self._show_keys_buttons()

    def _show_keys_buttons(self):
        picked = self.keys_list.currentRow() >= 0
        self.show_key_btn.setEnabled(picked)
        self.remove_key_btn.setEnabled(picked)
        page = self.plot_page
        self.add_key_btn.setEnabled(page is not None and
                                    getattr(page, "map_panel", None) is not None)

    def _add_keyframe(self):
        page = self.plot_page
        if page is None or getattr(page, "map_panel", None) is None:
            return
        frame = int(self.key_frame.value()) - 1
        view = camera.view_of(page.map_panel.state())
        self.keyframes = sorted([k for k in self.keyframes if k[0] != frame] + [(frame, view)],
                                key=lambda kv: kv[0])
        # The next keyframe's frame: a little further on, to save a step.
        self.key_frame.setValue(min(self.key_frame.maximum(),
                                    frame + 1 + max(1, self.frame_count() // 4)))
        self._fill_keys()
        self.keys_list.setCurrentRow([k[0] for k in self.keyframes].index(frame))

    def _show_keyframe(self):
        row = self.keys_list.currentRow()
        page = self.plot_page
        if not 0 <= row < len(self.keyframes) or page is None or page.map_panel is None:
            return
        page._set_map_state(camera.with_view(page.map_panel.state(), self.keyframes[row][1]))

    def _remove_keyframe(self):
        row = self.keys_list.currentRow()
        if 0 <= row < len(self.keyframes):
            del self.keyframes[row]
            self._fill_keys()

    # -- resolution: pixels or dpi -------------------------------------------------------
    def _screen_width_in(self) -> float:
        return max(1e-6, float(self._screen_in()[0]))

    def _to_dpi(self, px_box, dpi_box):
        """The pixels set: the dpi box follows (without its own event)."""
        dpi_box.blockSignals(True)
        dpi_box.setValue(int(round(px_box.value() / self._screen_width_in())))
        dpi_box.blockSignals(False)

    def _from_dpi(self, dpi_box, px_box):
        """The dpi set: the pixels follow (and the summary with them)."""
        px_box.setValue(int(round(dpi_box.value() * self._screen_width_in())))

    def _sync_dpi(self):
        """The dpi boxes from the pixels (the Plot page's figure size may have
        changed since)."""
        self._to_dpi(self.width_px, self.movie_dpi)
        self._to_dpi(self.frames_width, self.frames_dpi)

    def _show_res_unit(self):
        """Pixels or DPI: which boxes are shown (the other unit in the notes)."""
        dpi = self.res_unit.value() == "dpi"
        self.width_px.setVisible(not dpi)
        self.movie_dpi.setVisible(dpi)
        self.frames_width.setVisible(not dpi)
        self.frames_dpi.setVisible(dpi)
        self._update_summary()

    # ----------------------------------------------------------------------------
    def set_context(self, layers: List[dm.LayerSpec], store: dm.DatasetStore, plot_page):
        self.layers, self.store, self.plot_page = layers, store, plot_page

    def refresh(self):
        """Show the steps the current layers allow."""
        if self.store is None:
            return
        lead, first, last = movie.lead_steps(self.layers, self.store)
        if lead is None:
            self.lead_note.setText("No layer has more than one timestep: a movie through "
                                   "time would have one frame. Choose a variable with a time "
                                   "axis on Load Data, or make one on this step (Camera › "
                                   "Frames › On this step only: a turning globe, say).")
        else:
            spec = self.layers[lead.pos]
            times = timeline.layer_times(self.layers, self.store)
            others = len(timeline.moving(times)) - 1
            self.lead_note.setText(
                f"Steps of {spec.name} ({spec.variable}, {lead.count} steps), now at step "
                f"{lead.index + 1}." + (f" {others} other layer{'s' if others != 1 else ''} "
                                        "move along." if others > 0 else ""))
        self.range.set_lead(lead, first, last)
        plotted = self.plot_page is not None and getattr(self.plot_page, "_store", None) is not None
        if not plotted:
            self.lead_note.setText(self.lead_note.text() + "  Open the Plot page first: the "
                                   "movie uses its map, titles and layer settings.")
        self._lead_ok, self._plotted = lead is not None, plotted
        self._show_camera()
        self._sync_dpi()
        self._update_summary()
        self._update_stride_note()

    def page_stride(self) -> int:
        """Detail's "every N-th point" (Load Data / the Plot page's Show box)."""
        return max(1, int(getattr(self.plot_page, "_stride", 1) or 1))

    def movie_stride(self) -> int:
        """Every how many points each frame uses: N (switch on), else 1."""
        return max(1, int(self.stride_spin.value())) if self.keep_stride.isChecked() else 1

    def _on_stride_edited(self, *_):
        if not getattr(self, "_syncing_stride", False):
            self._stride_edited = True
        self._update_stride_note()

    def _update_stride_note(self):
        page = self.page_stride()
        if not self._stride_edited:               # follows the Plot page until typed in
            self._syncing_stride = True
            try:
                self.stride_spin.setValue(page)
            finally:
                self._syncing_stride = False
        n = max(1, int(self.stride_spin.value()))
        self.stride_spin.setEnabled(self.keep_stride.isChecked())
        every = "every point" if n == 1 else f"every {_ordinal(n)} point"
        on_page = "every point" if page == 1 else f"every {_ordinal(page)} point"
        if not self.keep_stride.isChecked():
            text = "Each frame uses every point, however Detail is set."
        else:
            text = f"Each frame uses {every}" + (
                f": arrows and grid boxes thinned as on the Plot page ({on_page})."
                if n == page else f" (the Plot page uses {on_page}; this is for the movie "
                                  "only).")
            if n > 1:
                text += " Fewer points are also quicker to draw."
        self.keep_stride_note.setText(text)

    def _shape(self):
        """Size for's shape (w, h), or None: the Plot page's own."""
        key = self.size_for.currentData() if hasattr(self, "size_for") else ""
        target = movie.SIZE_TARGETS.get(key or "")
        return target[2] if target else None

    def _on_size_for(self):
        """A shape picked: its width too (the pixels can still be changed)."""
        target = movie.SIZE_TARGETS.get(self.size_for.currentData() or "")
        if target is not None:
            self.width_px.setValue(int(target[1]))
        self._sync_dpi()
        self._update_summary()

    def _screen_in(self):
        """The figure's size in inches (as saved figures use it): the Plot
        page's, or as wide in Size for's shape."""
        page = self.plot_page
        if page is not None and hasattr(page, "screen_figure_in"):
            w, h = page.screen_figure_in()
        else:
            w, h = 10.0, 6.5
        shape = self._shape()
        if shape:
            return w, w * shape[1] / shape[0]
        return w, h

    def _aspect(self) -> float:
        w_in, h_in = self._screen_in()
        return h_in / max(w_in, 1e-6)

    def _dpi_for(self, width_px: int) -> float:
        """The resolution in dots per inch of the figure at its size on screen
        (as Save figure measures it) for a width in pixels."""
        w_in, _h_in = self._screen_in()
        return width_px / max(w_in, 1e-6)

    def _update_summary(self, *_):
        w = self.width_px.value()
        h = int(round(w * self._aspect()))
        n = self.frame_count() if hasattr(self, "frames_mode") else len(self.range.deltas())
        secs = n / max(1, self.fps.value())
        self.size_note.setText(f"{w} × {h} px (≈ {self._dpi_for(w):.0f} dpi)  ·  {n} frames"
                               f"  ·  {secs:.1f} s")
        frames = getattr(self, "frames_width", None)
        if frames is not None:
            on = self.keep_frames.isChecked()
            frames.setEnabled(on)
            if hasattr(self, "frames_dpi"):
                self.frames_dpi.setEnabled(on)
            fw = frames.value()
            self.frames_note.setText(
                f"PNG frames: {fw} × {int(round(fw * self._aspect()))} px (≈ "
                f"{self._dpi_for(fw):.0f} dpi)" + ("" if fw == w else
                                                   ", each frame drawn a second time")
                if on else "")
            # (empty, it still took a line at the card's foot)
            self.frames_note.setVisible(on)

    def _show_gif_cap(self, *_):
        gif = self.format.value() == "gif"
        for w in (self.gif_cap, self.gif_cap_label, self.gif_mb):
            w.setEnabled(gif)
        self.gif_mb.setEnabled(gif and self.gif_cap.isChecked())

    def _on_format(self, fmt: str):
        self._show_gif_cap()
        path = self.path.text().strip()
        if path:
            base, _ext = os.path.splitext(path)
            self.path.setText(base + "." + movie.FORMATS[fmt][1])

    def _browse(self):
        fmt = self.format.value()
        label, ext = movie.FORMATS[fmt]
        start = self.path.text().strip() or os.path.join(os.path.expanduser("~"), f"movie.{ext}")
        path, _ = QFileDialog.getSaveFileName(self, "Save the movie as", start,
                                              f"{label} (*.{ext})")
        if path:
            if not path.lower().endswith("." + ext):
                path += "." + ext
            self.path.setText(path)

    # ----------------------------------------------------------------------------
    def start(self):
        page = self.plot_page
        if self.runner.running or self.store is None or page is None:
            return
        if page.map_panel is None:
            self._say("The map isn't available (Cartopy or Projection Studio missing).",
                      "error")
            return
        fmt = self.format.value()
        path = self.path.text().strip()
        if not path:
            self._browse()
            path = self.path.text().strip()
            if not path:
                return
        ok, why = movie.available(fmt)
        if not ok:
            self._say(why, "error")
            return
        ext = movie.FORMATS[fmt][1]
        if not path.lower().endswith("." + ext):
            path += "." + ext
            self.path.setText(path)
        opts = copy.deepcopy(page._save_options())
        opts.pop("frame", None)
        # Detail's "every N-th point": kept (Settings' Save every point would
        # drop it), or every point.
        opts["stride"] = self.movie_stride()
        if self.date_title.isChecked() and not (opts.get("titles") or {}).get("right"):
            opts.setdefault("titles", {})["right"] = "{datetime}"
        w = self.width_px.value()
        # The figure drawn at the screen's size in inches, so its text and lines
        # are the same share of it as on screen; the width asked for comes from
        # the resolution (as for a saved PNG: map_render.save_geometry).
        _w_in, _h_in, dpi = map_render.save_geometry(self._screen_in(), w / 100.0, 100.0, "png")
        frames_dir = (os.path.splitext(path)[0] + "_frames") if self.keep_frames.isChecked() else ""
        state = copy.deepcopy(page.map_panel.state())
        job = movie.MovieJob(
            layers=copy.deepcopy(self.layers), store=self.store,
            state=state, opts=opts, states=self.camera_states(state),
            deltas=self.movie_deltas(), path=path, fmt=fmt, fps=float(self.fps.value()),
            width_px=w, height_px=int(round(w * self._aspect())), dpi=dpi,
            colors=self.colors.value(), held=page.held_ranges(), frames_dir=frames_dir,
            held_vectors=page.held_vectors() if hasattr(page, "held_vectors") else {},
            frames_width_px=int(self.frames_width.value()),
            gif_max_mb=float(self.gif_mb.value()) if (fmt == "gif" and self.gif_cap.isChecked())
            else 0.0,
            poster=str(self.poster.value() or ""))
        self._remember(path)
        self.go_btn.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(job.deltas))
        self.progress.setValue(0)
        self._say(f"Making {os.path.basename(path)}…")
        self.runner.start(lambda progress, cancelled: movie.make_movie(job, progress, cancelled))

    def _remember(self, path: str):
        s = QSettings(*SETTINGS)
        s.setValue("movie/fps", self.fps.value())
        s.setValue("movie/width", self.width_px.value())
        s.setValue("movie/frames_width", self.frames_width.value())
        s.setValue("movie/res_unit", self.res_unit.value())
        s.setValue("movie/colors", self.colors.value())
        s.setValue("movie/format", self.format.value())
        s.setValue("movie/gif_cap", "true" if self.gif_cap.isChecked() else "false")
        s.setValue("movie/gif_mb", self.gif_mb.value())
        s.setValue("movie/poster", self.poster.value() or "")
        s.setValue("movie/size_for", self.size_for.currentData() or "")
        s.setValue("movie/camera", self.camera.value())
        s.setValue("movie/frames_mode", self.frames_mode.value())
        s.setValue("movie/still_frames", self.still_frames.value())
        s.setValue("movie/turns", self.turns.value())
        s.setValue("movie/turn_way", self.turn_way.value())
        s.setValue("movie/as_globe", "true" if self.as_globe.isChecked() else "false")
        s.setValue("movie/ease", "true" if self.ease.isChecked() else "false")
        s.setValue("movie/date_title", "true" if self.date_title.isChecked() else "false")
        s.setValue("movie/keep_stride", "true" if self.keep_stride.isChecked() else "false")

    def _on_progress(self, done: int, total: int, what: str):
        self.progress.setRange(0, max(1, total))
        self.progress.setValue(done)
        self._say(what)

    def _on_finished(self, result: Any, error: Any):
        self.go_btn.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.progress.setVisible(False)
        if error is not None:
            self._say(f"Couldn't make the movie: {error}", "error")
            return
        if result.get("cancelled"):
            self._say("Stopped. Nothing was saved"
                      + (f" (the {len(result['frames'])} frames already written are kept)."
                         if result.get("frames") else "."), "warning")
            return
        parts = []
        if result.get("path"):
            parts.append(f"Saved <b>{result['path']}</b>")
        if result.get("poster"):
            parts.append(f"its poster frame as <b>{os.path.basename(result['poster'])}</b>")
        if result.get("frames"):
            parts.append(f"{len(result['frames'])} frames in "
                         f"{os.path.dirname(result['frames'][0])}")
        text = ". ".join(parts) + "."
        if result.get("shrunk"):
            text += f" {result['shrunk']}."
        if result.get("problems"):
            text += "<br>Notes: " + "; ".join(result["problems"][:4])
        self._say(text, "warning" if result.get("problems") else "normal")

    def _say(self, html: str, state: str = "normal"):
        self.status.set_text(html, state)
        self.status.setVisible(bool(html))
