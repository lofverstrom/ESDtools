"""
vision.py

Color vision in Colormap Studio: the live preview seen as a color-blind
reader sees it, a badge saying whether the colormap is color-blind safe,
and the "Color vision check" window with the details (the map as each kind
of vision sees it, its lightness, and every issue in words).

The work is done by esdtools.core.cvd; this is the Studio's face on
it. The top half has no Qt, so it can be checked on its own.

Only what is shown changes: the tabs, the project file and every export
keep the real colors.
"""
from __future__ import annotations

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from esdtools.ui import palette as _palette
_pal, _hover = _palette.surface()

from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np

from esdtools.core import cvd

import cmap_utils as cu

# ---------------------------------------------------------------------------
# No Qt: the vision choices, the check of both bars, the badge's words
# ---------------------------------------------------------------------------
VISIONS = cvd.VISIONS

#: Short names for the "Seen as" dropdown (full severity, and less).
SHORT_NAMES = {
    "normal": ("Normal vision", "Normal vision"),
    "protan": ("Red-blind (protan)", "Red-weak (protan)"),
    "deutan": ("Green-blind (deutan)", "Green-weak (deutan)"),
    "tritan": ("Blue-blind (tritan)", "Blue-weak (tritan)"),
    "greyscale": ("Greyscale", "Greyscale"),
}

#: The "Kind" dropdown: what the colormap is for, which decides the checks.
KINDS = (
    ("auto", "Automatic"),
    ("sequential", "Sequential (low to high)"),
    ("diverging", "Diverging (either side of a middle)"),
    ("cyclic", "Cyclic (the ends meet)"),
    ("qualitative", "Categories (every pair)"),
)
KIND_WORDS = {"sequential": "sequential", "diverging": "diverging", "cyclic": "cyclic",
              "rainbow": "rainbow-like", "qualitative": "categories"}

#: Severity choices, as fractions (the Machado table's steps).
SEVERITY_MIN = 0.1

RATING_WORDS = {
    "safe": ("✓", "Color-blind safe"),
    "caution": ("!", "Color-blind: use with care"),
    "problem": ("✕", "Not color-blind safe"),
    "none": ("–", "Color vision"),
}


def short_name(vision: str, severity: float = 1.0) -> str:
    full, partial = SHORT_NAMES.get(vision, (vision, vision))
    return full if severity >= 1.0 else partial


def vision_tooltip(vision: str, severity: float = 1.0) -> str:
    note = cvd.VISION_NOTES.get(vision, "")
    name = cvd.vision_name(vision, severity)
    return f"{name}: {note}." if note else name


def show(colors: List[str], vision: str, severity: float = 1.0) -> List[str]:
    """`colors` as seen with `vision` (unchanged for normal vision)."""
    if vision == "normal" or not colors:
        return list(colors)
    return cvd.simulate_hex(colors, vision, severity)


@dataclass
class Check:
    """The colormap checked twice, as the preview shows it: the continuous
    bar and the N boxes of the discrete one."""
    kind: str                                       # what was checked for
    continuous: Optional[cvd.Report] = None         # None for categories
    discrete: Optional[cvd.Report] = None
    n_boxes: int = 0
    #: (which bar, issue), most serious first.
    issues: List[Tuple[str, cvd.Issue]] = field(default_factory=list)
    #: Things worth knowing that are not about color vision (they don't
    #: change the rating), such as levels that repeat a color.
    notes: List[str] = field(default_factory=list)
    #: Installed color-blind safe colormaps of the same kind, most alike first
    #: (when this one isn't safe).
    suggestions: List[str] = field(default_factory=list)
    #: Colors drawn with the map (missing data, contour lines ...) that blend
    #: into it: advice beside the rating, which is the colormap's own.
    with_map: List[cvd.Issue] = field(default_factory=list)

    @property
    def rated(self) -> Optional[cvd.Report]:
        """The report the rating comes from: the smooth colormap (the same
        check as every picker's mark and the Plot page, cmap_utils.rating_report),
        or the colors themselves for categories. The levels are advice beside it."""
        return self.continuous if self.continuous is not None else self.discrete

    @property
    def rating(self) -> str:
        return self.rated.rating if self.rated is not None else "none"

    def rating_for(self, vision: str) -> str:
        return self.rated.rating_for(vision) if self.rated is not None else "safe"

    def levels_advice(self) -> str:
        """What the N levels add, when the smooth colormap has no such issue."""
        if self.continuous is None or self.discrete is None:
            return ""
        reason = cu.cvd_reason(self.discrete)
        if not reason or self.discrete.rating == "safe":
            return ""
        return f"Cut into {self.n_boxes} levels: {reason}."

    def badge(self) -> Tuple[str, str]:
        """(symbol, words) for the preview's badge."""
        return RATING_WORDS.get(self.rating, RATING_WORDS["none"])

    def summary(self) -> str:
        """One sentence for the top of the check window."""
        if self.rating == "none":
            return "Place at least two colors to check them."
        kind = KIND_WORDS.get(self.kind, self.kind)
        rated = "continuous" if self.continuous is not None else "discrete"
        worst = [(w, i) for w, i in self.issues if i.vision != "greyscale" and w == rated]
        if self.rating == "safe":
            text = (f"Checked as {kind}: no colors that color-blind readers "
                    "would confuse were found.")
            if self.levels_advice():
                text += " " + self.levels_advice()
            elif any(i.vision == "greyscale" for _w, i in self.issues):
                text += " See the note on printing in greyscale."
            return text
        who = sorted({cvd.vision_name(i.vision, self._severity()) for _w, i in worst
                      if i.level == self.rating})
        which = " and ".join(w.split(" (")[0].lower() for w in who) or "some readers"
        if self.rating == "problem":
            return f"Checked as {kind}: some colors look the same with {which}."
        return f"Checked as {kind}: some colors are hard to tell apart with {which}."

    def _severity(self) -> float:
        for r in (self.continuous, self.discrete):
            if r is not None:
                return r.severity
        return 1.0

    def tooltip(self) -> str:
        symbol, words = self.badge()
        lines = [f"{words}. {self.summary()}"] + [f"Note: {n}" for n in self.notes]
        if suggestion_words(self):
            lines.append(suggestion_words(self))
        for which, issue in self.issues[:4]:
            lines.append(f"• {issue.message}")
        if len(self.issues) > 4:
            lines.append(f"… and {len(self.issues) - 4} more.")
        for issue in self.with_map[:3]:
            lines.append(f"With the map: {issue.message}")
        lines.append("Click for the color vision check.")
        return "\n".join(lines)


#: A color drawn with the map: (what, "#RRGGBB", "fill" or "line"). "fill":
#: it must not look like part of the map (missing data); "line": it must
#: stand out over it (contour lines). A line drawn over only part of the map
#: (hatching) carries a fourth item, {"spans": [(start, end), ...] as
#: fractions along the map, "face": a shade under it or None, "alpha": its
#: opacity}.
Companion = Tuple


def with_map_issues(anchors: List[str], companions, severity: float = 1.0) -> List[cvd.Issue]:
    """What goes wrong with colors drawn with the map, as each kind of vision
    sees them (greyscale last)."""
    colors = [c for c in (anchors or []) if c]
    if len(colors) < 2 or not companions:
        return []
    ramp = cu.interpolate_hex_list(colors, cu.CHECK_N)
    out: List[cvd.Issue] = []
    for companion in companions:
        what, color, how = companion[:3]
        part = companion[3] if len(companion) > 3 and isinstance(companion[3], dict) else None
        if not (isinstance(color, str) and color.startswith("#") and len(color) in (7, 9)):
            continue                            # none / transparent: nothing drawn
        if how == "line" and part is not None:
            issue = cvd.check_hatching(ramp, color[:7], part.get("spans") or (), what,
                                       part.get("face"), float(part.get("alpha") or 0.0),
                                       severity)
            out.extend([issue] if issue is not None else [])
        elif how == "line":
            issue = cvd.check_line(ramp, color[:7], what, severity)
            out.extend([issue] if issue is not None else [])
        else:
            out.extend(cvd.check_against(ramp, color[:7], what, severity))
    order = {"problem": 0, "caution": 1}
    return sorted(out, key=lambda i: (i.vision == "greyscale", order.get(i.level, 2)))


def suggestions(anchors: List[str], kind: str, n: int = 3) -> List[str]:
    """Up to `n` color-blind safe colormaps of the same kind, those most like
    `anchors` first (cmap_utils.safe_alternatives). Rating every installed
    colormap takes a moment the first time: the layer tab runs this on a
    thread, after showing the check."""
    try:
        return cu.safe_alternatives(cu.interpolate_hex_list(list(anchors), cu.CHECK_N), kind, n)
    except Exception:                          # noqa: BLE001 - a check without suggestions
        return []


def run_check(anchors: List[str], n_boxes: int, kind: str = "auto",
              severity: float = 1.0, companions=(), suggest: bool = True) -> Check:
    """Check what the preview shows: the anchors interpolated to 256 (the
    continuous bar) and resampled to `n_boxes` (the discrete one); and the
    `companions` (Companion) drawn with it, as advice. `suggest` off: no
    safe colormaps looked for (the slow part: suggestions() does it, on
    its own, e.g. on a thread)."""
    colors = [c for c in (anchors or []) if c]
    if len(colors) < 2:
        return Check(kind=kind)
    ramp = cu.interpolate_hex_list(colors, cu.CHECK_N)
    boxes = cu.resample_hex_list(colors, n_boxes)
    if kind == "auto":
        kind = cvd.classify(ramp)
    check = Check(kind=kind, n_boxes=len(boxes))
    if kind != "qualitative":
        # The rating: the same check, on the same colors, as everywhere else.
        check.continuous = cu.rating_report(colors, _as_check_kind(kind), severity)
    if kind == "qualitative":
        # Categories: the colors themselves are what is rated (the levels
        # are the colors), however many boxes the preview shows.
        boxes = list(colors)
        check.n_boxes = len(boxes)
        check.discrete = cu.rating_report(colors, "qualitative", severity)
    else:
        check.discrete = cvd.check_colormap(boxes, kind=_as_check_kind(kind),
                                            discrete=True, severity=severity)
    # More levels than colors: some boxes repeat the one beside them. That
    # is true of the export too, and for everyone, so it is said once as a
    # note rather than as a "look the same" for every pair and every vision.
    repeats = {i for i in range(len(boxes) - 1) if boxes[i].upper() == boxes[i + 1].upper()}
    if repeats:
        check.discrete.issues = [
            i for i in check.discrete.issues
            if not (len(i.where) == 2 and min(i.where) in repeats
                    and max(i.where) == min(i.where) + 1)]
        check.notes.append(
            f"{len(boxes)} levels from {len(colors)} colors: {len(repeats)} "
            f"level{'s' if len(repeats) > 1 else ''} repeat the color beside "
            f"{'them' if len(repeats) > 1 else 'it'}, in the preview and in a "
            f"discrete export. Use {len(colors)} levels or fewer, or give the "
            "tab more colors.")
    order = {"problem": 0, "caution": 1}
    both = [("continuous", i) for i in (check.continuous.issues if check.continuous else [])]
    both += [("discrete", i) for i in check.discrete.issues]
    # The rated colormap's issues first, then the levels' (advice); greyscale
    # last: it is about printing, not color vision.
    rated = "continuous" if check.continuous is not None else "discrete"
    check.issues = sorted(both, key=lambda wi: (wi[1].vision == "greyscale", wi[0] != rated,
                                                order.get(wi[1].level, 2)))
    # A rainbow is checked as what it is; the report names it.
    for r in (check.continuous, check.discrete):
        if r is not None:
            r.kind = kind
    if suggest and check.rating in ("caution", "problem"):
        check.suggestions = suggestions(colors, kind)
    check.with_map = with_map_issues(colors, companions, severity)
    return check


def suggestion_words(check: Check) -> str:
    """"Color-blind safe diverging colormaps to start from: RdBu, PuOr." or ""."""
    if not check.suggestions:
        return ""
    kind = KIND_WORDS.get(check.kind, "")
    kind = "sequential" if kind == "rainbow-like" else kind
    return (f"Color-blind safe {kind} colormaps to start from: "
            f"{', '.join(check.suggestions)}.")


def _as_check_kind(kind: str) -> str:
    """cvd.check_colormap's kinds: a rainbow is checked as found ("auto")."""
    return kind if kind in cvd.KINDS else "auto"


Span = Tuple[float, float]


def issue_spans(which: str, issue: cvd.Issue, check: Check) -> List[Span]:
    """Where along the bar (0..1) an issue is, for highlighting it: one
    stretch, or each of the colors when they are apart (the two sides of a
    diverging map, two categories)."""
    if not issue.where:
        return []
    if which == "discrete":
        n = max(1, check.n_boxes)
        if issue.stretch:
            return [(min(issue.where) / n, (max(issue.where) + 1) / n)]
        return [(i / n, (i + 1) / n) for i in issue.where]
    last = 255

    def point(i: int) -> Span:
        return max(0.0, i / last - 0.012), min(1.0, i / last + 0.012)

    lo, hi = min(issue.where), max(issue.where)
    if lo == hi or not issue.stretch:
        return [point(i) for i in issue.where]
    return [(lo / last, hi / last)]


def issue_label(which: str, issue: cvd.Issue, severity: float = 1.0) -> str:
    """An issue as a line in the check window's list."""
    symbol = "✕" if issue.level == "problem" else "!"
    who = short_name(issue.vision, severity)
    bar = "smooth bar" if which == "continuous" else "levels"
    return f"{symbol}  {who} · {bar}:  {issue.message}"


# ---------------------------------------------------------------------------
# Qt: the badge and the check window
# ---------------------------------------------------------------------------
from PySide6.QtCore import Qt, Signal  # noqa: E402
from PySide6.QtWidgets import (  # noqa: E402
    QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QPushButton, QSlider, QVBoxLayout, QWidget,
)
from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas  # noqa: E402
from matplotlib.figure import Figure  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

#: Type size in the window (Colormap Studio's dialogs use 15). Not imported
#: from its widgets.py: the Plot page loads this module too, on its own
#: surface, and must not pull in the Studio's widgets under the wrong one.
DIALOG_FS = 15


def style_combo_popup(combo: QComboBox):
    """The popup list in this surface's colors."""
    combo.view().setStyleSheet(
        f"QAbstractItemView {{ background: {_pal('#26272E')}; border: 1px solid "
        f"{_pal('#3A3B42')}; outline: none; padding: 4px;"
        f" selection-background-color: {_pal('#7F77DD')}; selection-color: white; }}"
        f"QAbstractItemView::item {{ color: {_pal('#EDEDF2')}; min-height: 26px;"
        " padding: 2px 6px; }")


SUCCESS = _pal("#4DC48B")
WARNING = _pal("#E1A43C")
DANGER = _pal("#E8626A")
RATING_COLORS = {"safe": SUCCESS, "caution": WARNING, "problem": DANGER}

BADGE_FS = 14
BADGE_H = 30

#: The check window's summary keeps room for this many lines of text.
SUMMARY_LINES = 3
SUMMARY_LINE_H = 22
#: The Severity slider: the groove, and a handle that stands clear of it.
SLIDER_H = 32
SLIDER_STYLE = f"""
QSlider {{ background: transparent; min-height: {SLIDER_H}px; }}
QSlider::groove:horizontal {{ background: {_pal('#3A3B42')}; height: 4px; border-radius: 2px;
    margin: 0 8px; }}
QSlider::sub-page:horizontal {{ background: {_pal('#7F77DD')}; border-radius: 2px;
    margin: 0 0 0 8px; }}
QSlider::handle:horizontal {{ background: #F5F5F7; border: 1px solid {_pal('#3A3B42')};
    width: 14px; height: 14px; margin: -6px -8px; border-radius: 8px; }}
"""


def badge_width() -> int:
    """Wide enough for the longest badge text (bold, BADGE_FS, padding 12)."""
    try:
        from PySide6.QtGui import QFont, QFontMetrics
        font = QFont()
        font.setPixelSize(BADGE_FS)
        font.setBold(True)
        fm = QFontMetrics(font)
        widest = max(int(fm.horizontalAdvance(f"{sym}  {words}"))
                     for sym, words in RATING_WORDS.values())
        # Padding, border and some air; never less than the words need at 14 px.
        return max(widest + 2 * 12 + 16, 230)
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        return 260


def badge_style(rating: str) -> str:
    """The badge: the rating's color as its outline and text, a symbol and
    words as well, so the color is never the only sign."""
    color = RATING_COLORS.get(rating, _pal("#9C9CA8"))
    return (
        f"QPushButton {{ background: transparent; color: {color};"
        f" border: 1px solid {color}; border-radius: 8px; padding: 0 12px;"
        f" font-size: {BADGE_FS}px; font-weight: 600; }}"
        f"QPushButton:hover:enabled {{ background: {_pal('#24252B')}; }}"
        f"QPushButton:disabled {{ color: {_pal('#5C5C66')}; border-color: {_pal('#2C2D33')}; }}"
    )


COMBO_STYLE = f"""
QComboBox {{
    background: {_pal('#26272E')}; border: 1px solid {_pal('#3A3B42')};
    border-radius: 8px; padding: 0 10px; font-size: {BADGE_FS}px; color: {_pal('#EDEDF2')};
}}
QComboBox:hover:enabled {{ border-color: {_pal('#7F77DD')}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
"""


class VisionCombo(QComboBox):
    """"Seen as": normal vision or one of the color blindnesses."""

    def __init__(self, parent=None):
        super().__init__(parent)
        for v in VISIONS:
            self.addItem(short_name(v), v)
        self.setFixedHeight(BADGE_H)
        self.setStyleSheet(COMBO_STYLE)
        style_combo_popup(self)
        self.setToolTip(
            "Show the preview as a color-blind reader sees it. Only the preview "
            "changes: the tabs and every export keep the real colors.")
        self.set_severity(1.0)

    def vision(self) -> str:
        return self.currentData() or "normal"

    def set_vision(self, vision: str):
        i = self.findData(vision)
        if i >= 0 and i != self.currentIndex():
            self.setCurrentIndex(i)

    def set_severity(self, severity: float):
        for i, v in enumerate(VISIONS):
            self.setItemText(i, short_name(v, severity))
            self.setItemData(i, vision_tooltip(v, severity), Qt.ToolTipRole)


class VisionBadge(QPushButton):
    """Safe / use with care / not safe, from the latest check. `wide`: as
    wide as its longest words, so none of them is ever cut off (and it
    doesn't change width as the rating changes)."""

    def __init__(self, parent=None, wide: bool = False):
        super().__init__(parent)
        self.setFixedHeight(BADGE_H)
        self.setCursor(Qt.PointingHandCursor)
        if wide:
            self.setMinimumWidth(badge_width())
        self.show_check(Check(kind="auto"))

    def show_check(self, check: Check):
        symbol, words = check.badge()
        self.setText(f"{symbol}  {words}")
        self.setStyleSheet(badge_style(check.rating))
        self.setEnabled(check.rating != "none")
        self.setToolTip(check.tooltip())


class VisionCheckDialog(QDialog):
    """The details: the map as each kind of vision sees it, its lightness,
    and the issues. Not modal, and live: it follows the preview."""

    #: Emitted when a row of the picture is clicked: see the preview that way.
    visionPicked = Signal(str)
    kindChanged = Signal(str)
    severityChanged = Signal(float)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Color vision check")
        self.setModal(False)
        # Its own look, so it is the same on the Plot page as in Colormap
        # Studio (whose application style sheet would otherwise supply it).
        self.setStyleSheet(
            f"QDialog {{ background: {_pal('#1D1E23')}; }}"
            f"QLabel {{ background: transparent; color: {_pal('#EDEDF2')}; }}"
            f"QLabel#dialogText {{ font-size: {DIALOG_FS}px; }}"
            f"QListWidget {{ background: {_pal('#26272E')}; color: {_pal('#EDEDF2')};"
            f" border: 1px solid {_pal('#3A3B42')}; border-radius: 6px; }}"
            f"QPushButton#dialogButton {{ font-size: 14px; min-width: 96px; padding: 9px 18px;"
            f" border-radius: 8px; background: {_pal('#26272E')};"
            f" border: 1px solid {_pal('#3A3B42')}; color: {_pal('#EDEDF2')}; }}"
            f"QPushButton#dialogButton:hover {{ border-color: {_pal('#7F77DD')}; }}")
        self.resize(860, 900)
        self._check: Check = Check(kind="auto")
        self._anchors: List[str] = []
        self._severity = 1.0
        self._highlight: Optional[Tuple[str, List[Span]]] = None
        self._rows: List[Tuple[object, str]] = []      # (axes, vision)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(16)

        self.summary = QLabel("")
        self.summary.setObjectName("dialogText")
        self.summary.setWordWrap(True)
        # Room for three lines whatever it says, so the controls below don't
        # jump when the text (it changes with Severity) takes another line.
        self.summary.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.summary.setMinimumHeight(SUMMARY_LINES * SUMMARY_LINE_H)
        layout.addWidget(self.summary)

        controls = QHBoxLayout()
        controls.setSpacing(8)
        label = QLabel("Check as")
        label.setObjectName("dialogText")
        controls.addWidget(label)
        self.kind_combo = QComboBox()
        for key, words in KINDS:
            self.kind_combo.addItem(words, key)
        self.kind_combo.setFixedHeight(BADGE_H)
        self.kind_combo.setStyleSheet(COMBO_STYLE)
        style_combo_popup(self.kind_combo)
        self.kind_combo.setToolTip(
            "What the colormap is for, which decides what is checked. Automatic "
            "works it out from how the lightness runs.")
        self.kind_combo.currentIndexChanged.connect(
            lambda _i: self.kindChanged.emit(self.kind_combo.currentData() or "auto"))
        controls.addWidget(self.kind_combo)
        controls.addSpacing(18)

        sev_label = QLabel("Severity")
        sev_label.setObjectName("dialogText")
        controls.addWidget(sev_label)
        self.severity_slider = QSlider(Qt.Horizontal)
        self.severity_slider.setRange(int(SEVERITY_MIN * 10), 10)
        self.severity_slider.setValue(10)
        self.severity_slider.setFixedWidth(160)
        # Tall enough for the whole handle: in a row of 30px controls the
        # style's handle, which reaches above the groove, was cut off at the top.
        self.severity_slider.setFixedHeight(SLIDER_H)
        self.severity_slider.setStyleSheet(SLIDER_STYLE)
        self.severity_slider.setToolTip(
            "How strong the color blindness is. 100% is full color blindness "
            "(protanopia, deuteranopia, tritanopia), the strictest check; less "
            "is the milder, more common forms (protanomaly, deuteranomaly, ...).")
        self.severity_slider.valueChanged.connect(self._on_severity)
        controls.addWidget(self.severity_slider)
        self.severity_value = QLabel("100%")
        self.severity_value.setObjectName("dialogText")
        self.severity_value.setMinimumWidth(48)
        controls.addWidget(self.severity_value)
        controls.addStretch()
        layout.addLayout(controls)

        self.figure = Figure(figsize=(8, 5.6), facecolor=_pal("#1D1E23"))
        self.canvas = FigureCanvas(self.figure)
        self.canvas.setMinimumHeight(430)
        self.canvas.mpl_connect("button_press_event", self._on_click)
        layout.addWidget(self.canvas, 1)

        issues_label = QLabel("Issues (click one to see where it is)")
        issues_label.setObjectName("dialogText")
        layout.addWidget(issues_label)
        layout.addSpacing(-8)                   # the heading sits with its list
        self.issue_list = QListWidget()
        self.issue_list.setWordWrap(True)
        self.issue_list.setSpacing(3)
        self.issue_list.setMinimumHeight(150)
        self.issue_list.setStyleSheet(f"font-size: {DIALOG_FS - 1}px;")
        self.issue_list.currentRowChanged.connect(self._on_issue)
        layout.addWidget(self.issue_list)

        note = QLabel(
            "A simulation shows how most people with each color blindness see "
            "the colors, but people differ: a warning means “likely a "
            "problem”, and passing is not a guarantee. Only the preview "
            "changes: exports keep the real colors.")
        note.setWordWrap(True)
        note.setStyleSheet(f"color: {_pal('#9C9CA8')}; font-size: {DIALOG_FS - 2}px;")
        layout.addWidget(note)

        footer = QHBoxLayout()
        footer.addStretch()
        self.close_btn = QPushButton("Close")
        self.close_btn.setObjectName("dialogButton")
        self.close_btn.setCursor(Qt.PointingHandCursor)
        self.close_btn.clicked.connect(self.close)
        footer.addWidget(self.close_btn)
        layout.addLayout(footer)

    # -- state from the preview ---------------------------------------------
    def set_kind(self, kind: str):
        i = self.kind_combo.findData(kind)
        if i >= 0 and i != self.kind_combo.currentIndex():
            self.kind_combo.blockSignals(True)
            self.kind_combo.setCurrentIndex(i)
            self.kind_combo.blockSignals(False)

    def set_severity(self, severity: float):
        self._severity = severity
        value = int(round(severity * 10))
        if value != self.severity_slider.value():
            self.severity_slider.blockSignals(True)
            self.severity_slider.setValue(value)
            self.severity_slider.blockSignals(False)
        self.severity_value.setText(f"{value * 10}%")

    def _on_severity(self, value: int):
        self.severity_value.setText(f"{value * 10}%")
        self.severityChanged.emit(value / 10.0)

    def show_check(self, anchors: List[str], check: Check):
        """Show a new check (the preview's colors, or how they are checked, changed)."""
        self._anchors = [c for c in anchors if c]
        self._check = check
        self._highlight = None
        auto = self.kind_combo.findData("auto")
        if auto >= 0 and check.kind in KIND_WORDS:
            self.kind_combo.setItemText(auto, f"Automatic ({KIND_WORDS[check.kind]})"
                                        if self.kind_combo.currentData() == "auto"
                                        else "Automatic")
        symbol, words = check.badge()
        color = RATING_COLORS.get(check.rating, _pal("#9C9CA8"))
        self.summary.setText(
            f"<span style='color:{color}; font-weight:600'>{symbol}&nbsp; {words}.</span>"
            f"&nbsp; {check.summary()}"
            + (f"<br>{suggestion_words(check)}" if suggestion_words(check) else ""))
        self.issue_list.blockSignals(True)
        self.issue_list.clear()
        for which, issue in check.issues:
            item = QListWidgetItem(issue_label(which, issue, self._severity))
            item.setForeground(_qcolor(RATING_COLORS.get(issue.level, _pal("#EDEDF2"))))
            self.issue_list.addItem(item)
        # Rows after the colormap's own issues: the colors drawn with it.
        for issue in check.with_map:
            symbol = "\u2715" if issue.level == "problem" else "!"
            item = QListWidgetItem(f"{symbol}  With the map:  {issue.message}")
            item.setForeground(_qcolor(RATING_COLORS.get(issue.level, _pal("#EDEDF2"))))
            self.issue_list.addItem(item)
        for note in check.notes:
            item = QListWidgetItem(f"i  Note: {note}")
            item.setForeground(_qcolor(_pal("#9C9CA8")))
            self.issue_list.addItem(item)
        if not check.issues and not check.with_map and not check.notes \
                and check.rating != "none":
            self.issue_list.addItem(QListWidgetItem("✓  Nothing to report."))
        self.issue_list.blockSignals(False)
        self.draw()

    def _on_issue(self, row: int):
        rows = list(self._check.issues) + [("continuous", i) for i in self._check.with_map]
        if 0 <= row < len(rows):
            which, issue = rows[row]
            spans = issue_spans(which, issue, self._check)
            self._highlight = (which, spans) if spans else None
        else:
            self._highlight = None
        self.draw()

    def _on_click(self, event):
        for ax, vision in self._rows:
            if event.inaxes is ax:
                self.visionPicked.emit(vision)
                return

    # -- the picture ----------------------------------------------------------
    def draw(self):
        fig = self.figure
        fig.clear()
        self._rows = []
        text = _pal("#EDEDF2")
        muted = _pal("#9C9CA8")
        if len(self._anchors) < 2:
            fig.text(0.5, 0.5, "Place at least two colors to check them.",
                     ha="center", va="center", color=muted, fontsize=11)
            self.canvas.draw_idle()
            return
        check = self._check
        ramp = cu.interpolate_hex_list(self._anchors, 256)
        boxes = cu.resample_hex_list(self._anchors, max(2, check.n_boxes or 10))
        n_rows = len(VISIONS)
        # Constrained layout: room for the row names, the legend and the axis
        # labels is worked out at every draw, whatever size the window is, so
        # nothing is covered after a resize.
        fig.set_layout_engine("constrained")
        fig.get_layout_engine().set(w_pad=6 / 72, h_pad=5 / 72, hspace=0.02, wspace=0.02)
        gs = fig.add_gridspec(n_rows + 1, 2, width_ratios=[3, 2],
                              height_ratios=[1] * n_rows + [n_rows * 1.15])
        for r, vision in enumerate(VISIONS):
            for c, (which, colors) in enumerate((("continuous", ramp), ("discrete", boxes))):
                ax = fig.add_subplot(gs[r, c])
                seen = cvd.simulate(cvd.as_rgb(colors), vision, self._severity)
                ax.imshow(seen[None, :, :], aspect="auto", extent=(0, 1, 0, 1),
                          interpolation="nearest")
                ax.set_xlim(0, 1)
                ax.set_xticks([])
                ax.set_yticks([])
                for s in ax.spines.values():
                    s.set_color(_pal("#0E0F12"))
                if self._highlight and self._highlight[0] == which:
                    for lo, hi in self._highlight[1]:
                        ax.add_patch(Rectangle((lo, -0.05), max(hi - lo, 0.01), 1.1,
                                               fill=False, lw=2, ec=text, clip_on=False))
                if r == 0:
                    ax.set_title("smooth" if which == "continuous"
                                 else f"{len(boxes)} levels", color=muted, fontsize=9, pad=3)
                self._rows.append((ax, vision))
            rating = check.rating_for(vision)
            mark = {"safe": "✓", "caution": "!", "problem": "✕"}[rating]
            # The row's name as the smooth strip's label (the layout makes room).
            first = self._rows[-2][0]
            first.set_ylabel(f"{short_name(vision, self._severity)}  {mark}",
                             rotation=0, ha="right", va="center", fontsize=9, labelpad=8,
                             color=RATING_COLORS.get(rating, text) if rating != "safe" else text)

        # Lightness along the map, for each kind of vision.
        ax = fig.add_subplot(gs[n_rows, :])
        x = np.linspace(0, 1, len(ramp))
        rgb = cvd.as_rgb(ramp)
        L = cvd.lightness_profile(rgb)
        for vision, style in (("protan", (0, (4, 2))), ("deutan", (0, (1, 1.5))),
                              ("tritan", (0, (6, 2, 1, 2)))):
            Lv = cvd.lightness_profile(rgb, vision, self._severity)
            ax.plot(x, Lv, color=muted, lw=1, ls=style,
                    label=short_name(vision, self._severity).split(" (")[0])
        ax.scatter(x, L, c=rgb, s=10, lw=0, zorder=3)
        ax.plot(x, L, color=text, lw=0.6, alpha=0.5, zorder=2)
        # Above the plot, beside the title, so it never covers a line.
        legend = ax.legend(loc="lower right", bbox_to_anchor=(1.0, 1.0), ncol=3,
                           fontsize=8, frameon=False, handlelength=2.5,
                           borderaxespad=0.0)
        for t in legend.get_texts():
            t.set_color(muted)
        ax.set_xlim(0, 1)
        ax.set_ylim(0, 100)
        ax.set_ylabel("Lightness (L*)", color=muted, fontsize=9)
        ax.set_xlabel("Position along the colormap", color=muted, fontsize=9)
        ax.set_title("Lightness (dots: normal vision)",
                     color=muted, fontsize=9, pad=4, loc="left")
        ax.tick_params(colors=muted, labelsize=8)
        ax.set_facecolor(_pal("#1D1E23"))
        for s in ax.spines.values():
            s.set_color(_pal("#3A3B42"))
        if self._highlight and self._highlight[0] == "continuous":
            for lo, hi in self._highlight[1]:
                ax.axvspan(lo, hi, color=text, alpha=0.12, lw=0)
        self.canvas.draw_idle()


def _qcolor(hex_color: str):
    from PySide6.QtGui import QColor
    return QColor(hex_color)


class VisionControls(QWidget):
    """"Seen as [..]" and the badge, for the preview's header row."""

    def __init__(self, parent=None):
        super().__init__(parent)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(6)
        self.label = QLabel("Seen as")
        self.label.setStyleSheet(f"font-size: {BADGE_FS}px; color: {_pal('#9C9CA8')};")
        row.addWidget(self.label)
        self.combo = VisionCombo()
        row.addWidget(self.combo)
        row.addSpacing(6)
        self.badge = VisionBadge(wide=True)
        row.addWidget(self.badge)
