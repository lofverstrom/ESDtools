"""
theme.py

Every color, size and stylesheet rule in one place. The palette follows the
mockup: a deep navy sidebar, a pale blue-grey page, white cards and a single
blue accent. Nothing else in the app writes a hex color of its own, so a
restyle (or a dark variant of the page) is an edit to this file only.
"""
from __future__ import annotations

from esdtools import SETTINGS_ID as _SETTINGS_ID
import atexit
import os
import shutil
import tempfile
from typing import Optional

# ---------------------------------------------------------------------------
# Palette
# ---------------------------------------------------------------------------
# Sidebar
SIDEBAR_TOP = "#101A30"           # one color (top = bottom): no gradient
SIDEBAR_BOTTOM = "#101A30"
SIDEBAR_BORDER = "#23324F"
SIDEBAR_TEXT = "#E4EAF5"
SIDEBAR_MUTED = "#8E9CB8"
SIDEBAR_DIVIDER = "#2A3A5A"
NAV_HOVER = "#223356"
# The chosen page, layer and deck button: the one accent blue (ACCENT), flat
# (they were three shades, two with a gradient).
NAV_ACTIVE = "#2563EB"
NAV_ACTIVE_TOP = "#2563EB"
LAYER_ACTIVE = "#2563EB"
LAYER_ACTIVE_EDGE = "#2563EB"
LAYER_HOVER = "#1F2E4E"
LOGO_ACCENT = "#5B9BFF"

# Page
PAGE_BG = "#EEF2F8"
CARD_BG = "#FFFFFF"
CARD_BORDER = "#DCE3EE"
CARD_BORDER_STRONG = "#B9C6DC"      # a section's own outline: more visible than CARD_BORDER,
                                    # so one card is easy to tell from the next
DIVIDER = "#E4E9F1"
TEXT = "#1B2638"
TEXT_MUTED = "#66768F"
TEXT_FAINT = "#9AA6B8"
INFO_BG = "#EEF3FA"
INFO_TEXT = "#4B5B73"

# Fields
FIELD_BG = "#FFFFFF"
FIELD_BORDER = "#CCD5E2"
FIELD_BORDER_HOVER = "#AFBDD2"
FIELD_DISABLED_BG = "#F5F7FA"

# Accent
ACCENT = "#2563EB"
ACCENT_HOVER = "#1D55D6"
ACCENT_PRESSED = "#1848B8"
ACCENT_SOFT = "#F3F7FF"             # selected card fill
ACCENT_ROW = "#E6EEFD"              # hovered row in a dropdown
#: The ring round a chosen button (between the accent and the text color).
ACCENT_RING = "#20489A"
ADD_BG = "#E9F0FB"
ADD_BORDER = "#CCDAF0"

# Status
DANGER = "#D64545"
DANGER_BG = "#FDF0F0"
WARNING = "#C47F17"
WARNING_BG = "#FDF6EA"
SUCCESS = "#2E9D5B"

# Details the stylesheet needs (see THEMES for the other looks).
ON_ACCENT = "#FFFFFF"               # text on the accent color
ACCENT_DISABLED = "#A9BEE8"
SCROLL = "#C3CDDC"
SCROLL_HOVER = "#A9B6CA"
#: "Go to Plot", "Analyze" ... (QPushButton#Dark): one navy, white text.
DARK_BUTTON = "#142543"
DARK_BUTTON_TEXT = "#FFFFFF"
#: ... and disabled: pale and greyed.
DARK_BUTTON_DISABLED = "#9BA4B3"
DARK_BUTTON_DISABLED_TEXT = "#EEF2F8"
SIDEBAR_BRIGHT = "#FFFFFF"          # hovered and active sidebar text
TOOLTIP_BG = "#1B2638"
TOOLTIP_TEXT = "#FFFFFF"
SWITCH_OFF = "#C9D2DF"              # a switch's track when it is off

# ---------------------------------------------------------------------------
# Sizes
# ---------------------------------------------------------------------------
# The Load Data page is budgeted to fit a laptop screen without scrolling
# (see load_page.py for the arithmetic). Everything below scales together.
FS = 14                 # body / field text
FS_SMALL = 12           # info panels, subtitles
FS_SECTION = 15         # "Variable", "Timestep"...
FS_TITLE = 22           # "Layer 1"
FS_NAV = 15
FS_LOGO = 21
#: Buttons' text (Primary, Ghost, Danger) and segmented choices' text. The
#: defaults are the body and small sizes; Plot Studio's window sets them a
#: step larger to read easily (app/window.py: BUTTON_LOOK); every button that
#: sizes itself to its text measures at these.
BUTTON_FS = FS
SEGMENT_FS = FS_SMALL
CTRL_H = 36             # every field, combo and spin box
BUTTON_H = 38           # primary buttons
RADIUS = 10             # cards
FIELD_RADIUS = 6        # fields ($FIELD_RADIUS in the stylesheet below)
SIDEBAR_W = 252
FORM_LABEL_W = 116
CARD_PAD = 16
INFO_W = 280            # the info panels on the right of the Load Data form

FONT_CANDIDATES = ("Inter", "Segoe UI", "SF Pro Text", ".AppleSystemUIFont",
                   "Helvetica Neue", "Roboto", "Noto Sans", "Arial")

# ---------------------------------------------------------------------------
# Icon files for the stylesheet
# ---------------------------------------------------------------------------
# A stylesheet can only take an image by file path, so the chevrons the combo
# and spin boxes need are rendered once into a private temp folder (at 1x and
# @2x, which Qt picks between by itself on a high-DPI screen).
_ICON_DIR = None


def _icon_dir() -> str:
    global _ICON_DIR
    if _ICON_DIR is None:
        _ICON_DIR = tempfile.mkdtemp(prefix="esdtools_icons_")
        atexit.register(shutil.rmtree, _ICON_DIR, True)
    return _ICON_DIR


def _qss_url(path: str) -> str:
    # Forward slashes: a Windows backslash inside url() is an escape.
    return path.replace(os.sep, "/")


def build_qss(tokens: Optional[dict] = None) -> str:
    """The application stylesheet (with `tokens`: for those colors instead of
    the current theme's, as Theme Builder's preview does). Needs a
    QApplication (it renders icons)."""
    from esdtools.ui import icons
    names = {k: v for k, v in globals().items() if k.isupper() and isinstance(v, (str, int))}
    names.update(tokens or {})
    folder = _icon_dir()
    tag = "" if not tokens else "_" + "".join(c for c in names["TEXT_MUTED"] if c.isalnum())
    chevron = _qss_url(icons.write_png("chevron_down", names["TEXT_MUTED"], 16, folder, tag))
    chevron_off = _qss_url(icons.write_png("chevron_down", names["TEXT_FAINT"], 16, folder,
                                           "off" + tag))
    spin_up = _qss_url(icons.write_png("chevron_up", names["TEXT_MUTED"], 11, folder, tag))
    spin_down = _qss_url(icons.write_png("chevron_down", names["TEXT_MUTED"], 11, folder,
                                         "small" + tag))

    qss = """
QWidget { color: $TEXT; font-size: $FSpx; }
QMainWindow, QWidget#Page, QWidget#PageBody { background: $PAGE_BG; }
QScrollArea, QScrollArea > QWidget > QWidget#PageBody { background: $PAGE_BG; border: none; }
QLabel { background: transparent; }
QLabel:disabled { color: $TEXT_FAINT; }

/* ---- sidebar -------------------------------------------------------- */
QFrame#Sidebar {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1,
                                stop:0 $SIDEBAR_TOP, stop:1 $SIDEBAR_BOTTOM);
    border-right: 1px solid $SIDEBAR_BORDER;
}
QFrame#Sidebar QLabel { color: $SIDEBAR_TEXT; }
QLabel#Logo { font-size: $FS_LOGOpx; font-weight: 700; color: $SIDEBAR_BRIGHT; }
QLabel#SidebarHeading { color: $SIDEBAR_MUTED; font-size: 12px; font-weight: 600; letter-spacing: 1px; }
QFrame#SidebarDivider { background: $SIDEBAR_DIVIDER; border: none; }
/* The window's status bar (shown only with a message or the zoom note): in
   the sidebar's colors, so it reads as the window's, apart from the tools. */
QStatusBar { background: $SIDEBAR_BOTTOM; color: $SIDEBAR_TEXT;
             border-top: 1px solid $SIDEBAR_BORDER; }
QStatusBar::item { border: none; }
QStatusBar QLabel { color: $SIDEBAR_TEXT; }
QStatusBar QPushButton { background: transparent; color: $SIDEBAR_TEXT;
                         border: 1px solid $SIDEBAR_DIVIDER; border-radius: 6px;
                         padding: 2px 10px; }
QStatusBar QPushButton:hover { background: $NAV_HOVER; color: $SIDEBAR_BRIGHT; }
QPushButton#Nav {
    background: transparent; color: $SIDEBAR_TEXT; border: none; border-radius: 8px;
    text-align: left; padding-left: 16px; font-size: $FS_NAVpx;
}
QPushButton#Nav:hover { background: $NAV_HOVER; color: $SIDEBAR_BRIGHT; }
QPushButton#Nav:checked {
    background: qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 $NAV_ACTIVE_TOP, stop:1 $NAV_ACTIVE);
    color: $SIDEBAR_BRIGHT; font-weight: 600;
}
QPushButton#Nav[collapsed="true"] { padding-left: 11px; }
QToolButton#SidebarToggle {
    background: transparent; color: $SIDEBAR_TEXT; border: none; border-radius: 6px;
    font-size: 17px; font-weight: 600;
}
QToolButton#SidebarToggle:hover { background: $NAV_HOVER; color: $SIDEBAR_BRIGHT; }
QScrollArea#LayerScroll, QWidget#LayerList { background: transparent; border: none; }

/* ---- cards ------------------------------------------------------------ */
QFrame#Card { background: $CARD_BG; border: 1px solid $CARD_BORDER_STRONG; border-radius: $RADIUSpx; }
QFrame#SubCard { background: $CARD_BG; border: 1px solid $CARD_BORDER; border-radius: 8px; }
QFrame#AddCard { background: $ADD_BG; border: 1px solid $ADD_BORDER; border-radius: $RADIUSpx; }
QFrame#InfoPanel { background: $INFO_BG; border: none; border-radius: 8px; }
QFrame#InfoPanel[state="error"] { background: $DANGER_BG; }
QFrame#InfoPanel[state="warning"] { background: $WARNING_BG; }
QFrame#Divider { background: $DIVIDER; border: none; }
QLabel#PageTitle { font-size: $FS_TITLEpx; font-weight: 700; color: $TEXT; }
QLabel#SectionTitle { font-size: $FS_SECTIONpx; font-weight: 700; color: $TEXT; }
QLabel#SectionNote { font-size: $FSpx; color: $TEXT_MUTED; }
QLabel#FieldLabel { font-size: $FSpx; color: $TEXT; }
QLabel#Muted { color: $TEXT_MUTED; font-size: $FS_SMALLpx; }
QLabel#InfoText { color: $INFO_TEXT; font-size: $FS_SMALLpx; }
QLabel#AddTitle { font-size: $FS_SECTIONpx; font-weight: 700; color: $TEXT; }
QLabel#FormLabel { font-size: $FS_SECTIONpx; font-weight: 600; color: $TEXT; }
QLabel#Caption { font-size: $FS_SMALLpx; color: $TEXT_MUTED; }
QLabel#Caption[state="warning"] { color: $WARNING; }
QLabel#Caption[state="error"] { color: $DANGER; }
QLabel#PanelHeading { font-size: $FS_SMALLpx; font-weight: 700; color: $TEXT_MUTED; letter-spacing: 1px; }
QLabel#CanvasNote { color: $TEXT_MUTED; font-size: $FSpx; }
QLabel#UBadge, QLabel#VBadge {
    background: $ACCENT_ROW; color: $ACCENT; border-radius: 4px; font-size: 12px;
    font-weight: 700; padding: 0 6px;
}
QLabel#Hint { color: $TEXT_MUTED; font-size: $FS_SMALLpx; }
QLabel#Hint[state="warning"] { color: $WARNING; }
QLabel#Hint[state="error"] { color: $DANGER; }
QLabel#Chip {
    background: $INFO_BG; border-radius: 6px; padding: 0 12px; color: $TEXT; font-size: $FSpx;
}

QTextBrowser#HelpText { background: $CARD_BG; border: none; font-size: $FSpx; color: $TEXT; }
QPlainTextEdit#BibTeX {
    background: $INFO_BG; border: 1px solid $CARD_BORDER; border-radius: 6px; padding: 6px; color: $TEXT;
}

/* A formula's box: several lines tall, in a typewriter font. */
QPlainTextEdit#Formula {
    background: $FIELD_BG; border: 1px solid $FIELD_BORDER; border-radius: $FIELD_RADIUSpx;
    padding: 6px 8px; color: $TEXT; selection-background-color: $ACCENT; selection-color: white;
}
QPlainTextEdit#Formula:focus { border-color: $ACCENT; }

/* ---- fields ----------------------------------------------------------- */
QLineEdit, QComboBox, QAbstractSpinBox {
    background: $FIELD_BG; border: 1px solid $FIELD_BORDER; border-radius: $FIELD_RADIUSpx;
    padding: 0 10px; color: $TEXT; font-size: $FSpx;
    selection-background-color: $ACCENT; selection-color: white;
}
QLineEdit:hover, QComboBox:hover, QAbstractSpinBox:hover { border-color: $FIELD_BORDER_HOVER; }
QLineEdit:focus, QComboBox:focus, QAbstractSpinBox:focus { border-color: $ACCENT; }
QLineEdit[invalid="true"], QComboBox[invalid="true"] { border-color: $DANGER; }
QLineEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled {
    background: $FIELD_DISABLED_BG; color: $TEXT_FAINT; border-color: $CARD_BORDER;
}
QComboBox#WithIcon { padding-left: 36px; }
QComboBox::drop-down {
    subcontrol-origin: padding; subcontrol-position: center right;
    width: 30px; border: none; background: transparent;
}
QComboBox::down-arrow { image: url($CHEVRON); width: 16px; height: 16px; }   /* = studio_theme.ARROW_PX */
QComboBox::down-arrow:disabled { image: url($CHEVRON_OFF); }
QComboBox QAbstractItemView {
    background: $FIELD_BG; border: 1px solid $FIELD_BORDER; border-radius: 6px;
    padding: 4px; outline: none;
    selection-background-color: $ACCENT_ROW; selection-color: $TEXT;
}
QComboBox QAbstractItemView::item { min-height: 26px; padding: 0 8px; color: $TEXT; }
QComboBox QAbstractItemView::item:disabled { color: $TEXT_FAINT; }
QAbstractSpinBox { padding-right: 26px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    subcontrol-origin: border; width: 24px; border: none; background: transparent;
}
QAbstractSpinBox::up-button { subcontrol-position: top right; margin-top: 3px; }
QAbstractSpinBox::down-button { subcontrol-position: bottom right; margin-bottom: 3px; }
QAbstractSpinBox::up-arrow { image: url($SPIN_UP); width: 11px; height: 11px; }
QAbstractSpinBox::down-arrow { image: url($SPIN_DOWN); width: 11px; height: 11px; }
QAbstractSpinBox::up-arrow:disabled, QAbstractSpinBox::down-arrow:disabled { image: none; }

/* ---- buttons ---------------------------------------------------------- */
QPushButton#Primary {
    background: $ACCENT; color: $ON_ACCENT; border: none; border-radius: 6px;
    font-size: $BUTTON_FSpx; font-weight: 600; padding: 0 14px;
}
QPushButton#Primary:hover { background: $ACCENT_HOVER; }
QPushButton#Primary:pressed { background: $ACCENT_PRESSED; }
QPushButton#Primary:disabled { background: $ACCENT_DISABLED; }
QPushButton#Primary QLabel { color: $ON_ACCENT; font-size: $BUTTON_FSpx; font-weight: 600; }
/* Buttons in the sidebar's dark colors ("Go to Plot", "Back to layers", the
   Studios' buttons): they lead somewhere else, as the sidebar does. */
/* One flat navy and one text color (a gradient was seen as two colors: where it
   was sampled, and on a button with its text drawn by Qt or by labels). */
QPushButton#Dark {
    background: $DARK_BUTTON; color: $DARK_BUTTON_TEXT; border: 1px solid $SIDEBAR_BORDER;
    border-radius: 6px; font-size: $BUTTON_FSpx; font-weight: 600; padding: 0 14px;
}
QPushButton#Dark:hover { background: $NAV_HOVER; border-color: $NAV_ACTIVE_TOP; }
QPushButton#Dark:pressed { background: $SIDEBAR_BOTTOM; }
/* Disabled: a pale greyed navy with faded text, plainly off. (The labels of
   "Go to Plot" are disabled with their button, so their own :disabled is used:
   Qt doesn't match a pseudo-state written on an ancestor in a descendant
   selector, and applies such a rule always.) */
QPushButton#Dark:disabled {
    background: $DARK_BUTTON_DISABLED; color: $DARK_BUTTON_DISABLED_TEXT;
    border-color: $DARK_BUTTON_DISABLED;
}
QPushButton#Dark QLabel { color: $DARK_BUTTON_TEXT; font-size: $BUTTON_FSpx; font-weight: 600; }
QPushButton#Dark QLabel:disabled { color: $DARK_BUTTON_DISABLED_TEXT; }
QPushButton#Ghost {
    background: $FIELD_BG; color: $TEXT; border: 1px solid $FIELD_BORDER; border-radius: 6px;
    padding: 0 16px; font-size: $SEGMENT_FSpx;
}
QPushButton#Ghost:hover { border-color: $ACCENT; color: $ACCENT; }
QPushButton#Ghost:pressed { background: $ACCENT_SOFT; }
/* Disabled: grey words and box, so it plainly can't be clicked now. */
QPushButton#Ghost:disabled { background: $FIELD_DISABLED_BG; color: $TEXT_FAINT; border-color: $FIELD_BORDER; }
/* On (chosen, toggled): the accent fill with a thin ring of a deeper shade, so
   it reads as on without the color alone (color-blind readers, greyscale, a
   projector). The same width as the off border: nothing moves. */
QPushButton#Ghost:checked { background: $ACCENT; border-color: $ACCENT_RING; color: $ON_ACCENT; font-weight: 600; }
QPushButton#Danger {
    background: $FIELD_BG; color: $DANGER; border: 1px solid $FIELD_BORDER; border-radius: 6px;
    padding: 0 14px; font-size: $SEGMENT_FSpx;
}
QPushButton#Danger:hover { border-color: $DANGER; background: $DANGER; color: #FFFFFF; }
QPushButton#Danger:pressed { background: $DANGER; color: #FFFFFF; }
QPushButton#IconButton, QToolButton#IconButton {
    background: $FIELD_BG; border: 1px solid $FIELD_BORDER; border-radius: 6px;
}
QPushButton#IconButton:hover, QToolButton#IconButton:hover { border-color: $ACCENT; background: $ACCENT_SOFT; }
QToolButton#Flat { background: transparent; border: none; border-radius: 6px; }
QToolButton#Flat:hover { background: $ACCENT_SOFT; }
QPushButton#RoundAdd { background: $ACCENT; border: none; border-radius: 15px; }
QPushButton#RoundAdd:hover { background: $ACCENT_HOVER; }
QPushButton#RoundAdd:pressed { background: $ACCENT_PRESSED; }
QPushButton#Segment {
    background: $FIELD_BG; color: $TEXT; border: 1px solid $FIELD_BORDER; border-radius: 0;
    padding: 0 12px; font-size: $SEGMENT_FSpx;
}
QPushButton#Segment[pos="first"] { border-top-left-radius: 6px; border-bottom-left-radius: 6px; }
QPushButton#Segment[pos="last"] { border-top-right-radius: 6px; border-bottom-right-radius: 6px; }
QPushButton#Segment[pos="mid"], QPushButton#Segment[pos="last"] { border-left: none; }
QPushButton#Segment[pos="single"] { border-radius: 6px; }
QPushButton#Segment:hover { background: $ACCENT_SOFT; }
QPushButton#Segment:checked { background: $ACCENT; border-color: $ACCENT_RING; color: $ON_ACCENT; font-weight: 600; }
QPushButton#Segment:disabled { background: $FIELD_DISABLED_BG; color: $TEXT_FAINT; }
QPushButton#Segment:checked:disabled { background: $ACCENT_DISABLED; color: $ON_ACCENT; }

/* ---- sliders ----------------------------------------------------------- */
QSlider::groove:horizontal { background: $FIELD_BORDER; height: 4px; border-radius: 2px; }
QSlider::sub-page:horizontal { background: $ACCENT; border-radius: 2px; }
QSlider::handle:horizontal {
    background: $CARD_BG; border: 2px solid $ACCENT; width: 12px; height: 12px;
    margin: -6px 0; border-radius: 8px;
}
QSlider::handle:horizontal:hover { background: $ACCENT_SOFT; }
QCheckBox, QRadioButton { color: $TEXT; }

/* ---- tabs (plot page placeholder) ------------------------------------ */
QTabWidget::pane { border: 1px solid $CARD_BORDER; border-radius: 8px; background: $CARD_BG; top: -1px; }
QTabBar::tab {
    background: transparent; color: $TEXT_MUTED; padding: 8px 14px; margin-right: 2px;
    border: 1px solid transparent; border-top-left-radius: 6px; border-top-right-radius: 6px;
}
QTabBar::tab:selected { background: $CARD_BG; color: $TEXT; border-color: $CARD_BORDER; border-bottom-color: $CARD_BG; font-weight: 600; }
QTabBar::tab:hover:!selected { color: $ACCENT; }

/* ---- scrollbars, menus, tooltips, dialogs ----------------------------- */
QScrollBar:vertical { background: transparent; width: 10px; margin: 2px; }
QScrollBar::handle:vertical { background: $SCROLL; border-radius: 4px; min-height: 32px; }
QScrollBar::handle:vertical:hover { background: $SCROLL_HOVER; }
QFrame#Sidebar QScrollBar::handle:vertical { background: $SIDEBAR_DIVIDER; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical { background: transparent; }
QScrollBar:horizontal { height: 0; }
QMenuBar { background: $CARD_BG; color: $TEXT; border-bottom: 1px solid $CARD_BORDER; }
QMenuBar::item { background: transparent; color: $TEXT; padding: 5px 10px; border-radius: 4px; }
QMenuBar::item:selected, QMenuBar::item:pressed { background: $ACCENT_ROW; }
QMenu { background: $CARD_BG; border: 1px solid $FIELD_BORDER; border-radius: 8px; padding: 6px; }
QMenu::item { padding: 7px 26px 7px 14px; border-radius: 4px; color: $TEXT; }
QMenu::item:selected { background: $ACCENT_ROW; }
QMenu::item:disabled { color: $TEXT_FAINT; }
QMenu::separator { height: 1px; background: $DIVIDER; margin: 5px 8px; }
QToolTip { background: $TOOLTIP_BG; color: $TOOLTIP_TEXT; border: none; padding: 6px 8px; font-size: $FS_SMALLpx; }
QMessageBox, QInputDialog, QDialog { background: $CARD_BG; }
QMessageBox QLabel { font-size: $FSpx; color: $TEXT; }
QMessageBox QPushButton, QInputDialog QPushButton, QDialogButtonBox QPushButton {
    background: $FIELD_BG; border: 1px solid $FIELD_BORDER; border-radius: 6px;
    min-width: 84px; min-height: 32px; padding: 0 14px; color: $TEXT;
}
QMessageBox QPushButton:default, QDialogButtonBox QPushButton:default {
    background: $ACCENT; border-color: $ACCENT; color: $ON_ACCENT; font-weight: 600;
}
"""
    subs = {
        "CHEVRON_OFF": chevron_off, "CHEVRON": chevron,
        "SPIN_UP": spin_up, "SPIN_DOWN": spin_down,
    }
    # Longest names first, so $CHEVRON never eats the start of $CHEVRON_OFF.
    names.update(subs)
    for key in sorted(names, key=len, reverse=True):
        qss = qss.replace(f"${key}", str(names[key]))
    return qss


def pick_font_family(available) -> str:
    """The first family from FONT_CANDIDATES this machine has."""
    have = set(available)
    for name in FONT_CANDIDATES:
        if name in have:
            return name
    return ""


# ---------------------------------------------------------------------------
# Interface themes (Settings > Appearance; used from the next start)
# ---------------------------------------------------------------------------
#: key -> (name, note, spec). A spec gives a handful of colors; the rest of
#: the palette is worked out from them (_derive). None is the module's own
#: palette above. The Plot page (Projection Studio's widgets) follows every
#: theme, light or dark (_studio_palette).
#: Every theme keeps the Load Data page's own navy sidebar and blue accent
#: (see NAVY_TOP / NAVY_BOTTOM / BRAND_ACCENT below, used by _derive and
#: _studio_palette): only the page, card and text colors change between
#: them, so the app looks like the same app in every theme.
NAVY_TOP = "#101A30"              # the sidebar: one navy, top to bottom
NAVY_BOTTOM = "#101A30"
BRAND_ACCENT = "#2563EB"

#: The Light theme's palette (the module's own colors above), kept before
#: apply_theme replaces them: Theme Builder shows it (tokens_for(None)).
_DEFAULT_TOKENS = {k: v for k, v in dict(globals()).items()
                   if k.isupper() and isinstance(v, str) and v.startswith("#")}

THEMES = {
    "light": ("Light", "Pale blue-grey page, white cards, navy sidebar", None),
    "solarized": ("Solarized Light", "Cream page, easy on the eyes in daylight", {
        "page": "#FDF6E3", "card": "#FFFBEF", "field": "#FFFDF6", "border": "#E4DCC6",
        "text": "#3F535B", "muted": "#7B8B8F",
        "danger": "#DC322F", "warning": "#B58900", "success": "#859900", "light": True}),
    "dark": ("Dark", "Charcoal page and cards", {
        "page": "#16181D", "card": "#1F2229", "field": "#262A32", "border": "#353A45",
        "text": "#E6E9EF", "muted": "#9AA3B2",
        "danger": "#F26D6D", "warning": "#E0A33B", "success": "#4CC38A"}),
    "afterglow": ("Afterglow", "Near-black page, amber and olive touches", {
        "page": "#1C1C1C", "card": "#262626", "field": "#2F2F2F", "border": "#3D3D3D",
        "text": "#D6D6D6", "muted": "#8F8F8F",
        "danger": "#AC4142", "warning": "#E5B567", "success": "#B4C973"}),
    "nord": ("Nord", "Arctic blue-grey page: calm and low contrast", {
        "page": "#2E3440", "card": "#3B4252", "field": "#434C5E", "border": "#4C566A",
        "text": "#ECEFF4", "muted": "#AEB6C4",
        "danger": "#BF616A", "warning": "#EBCB8B", "success": "#A3BE8C"}),
}
CURRENT_THEME = "afterglow"
#: The Plot page's palette for the current theme (Projection Studio's names).
#: studio_ui applies it when it loads Projection Studio.
STUDIO_PALETTE: dict = {}


def _mix(a: str, b: str, t: float) -> str:
    """a blended t of the way to b (hex colors)."""
    ca = [int(a[i:i + 2], 16) for i in (1, 3, 5)]
    cb = [int(b[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(x + (y - x) * t):02X}" for x, y in zip(ca, cb, strict=True))


def mix(a: str, b: str, t: float) -> str:
    """a blended t of the way to b (hex colors): _mix, for other modules."""
    return _mix(a, b, t)


def _derive(spec: dict) -> dict:
    page, card, field, border = spec["page"], spec["card"], spec["field"], spec["border"]
    text, muted = spec["text"], spec["muted"]
    light = bool(spec.get("light"))
    # The built-in themes share the same sidebar and accent (the Load Data
    # page's own navy and blue) so only the page around them changes; a theme
    # made in Theme Builder can set them too.
    top = spec.get("sidebar_top") or NAVY_TOP
    bottom = spec.get("sidebar_bottom") or NAVY_BOTTOM
    accent = spec.get("accent") or BRAND_ACCENT
    on_accent = spec.get("on_accent") or "#FFFFFF"
    side_text = spec.get("sidebar_text") or "#E4EAF5"
    tokens = {
        "SIDEBAR_TOP": top, "SIDEBAR_BOTTOM": bottom, "SIDEBAR_BORDER": _mix(top, "#FFFFFF", 0.08),
        "SIDEBAR_TEXT": side_text, "SIDEBAR_MUTED": _mix(side_text, top, 0.4),
        "SIDEBAR_DIVIDER": _mix(top, "#FFFFFF", 0.12), "NAV_HOVER": _mix(top, "#FFFFFF", 0.07),
        # One blue for everything chosen: the accent itself, flat.
        "NAV_ACTIVE": accent, "NAV_ACTIVE_TOP": accent,
        "LAYER_ACTIVE": accent, "LAYER_ACTIVE_EDGE": accent,
        "LAYER_HOVER": _mix(top, "#FFFFFF", 0.06), "LOGO_ACCENT": accent,
        "SIDEBAR_BRIGHT": "#FFFFFF",
        "DARK_BUTTON": "#142543" if (top, bottom) == (NAVY_TOP, NAVY_BOTTOM)
        else _mix(top, bottom, 0.4),
        "DARK_BUTTON_TEXT": "#FFFFFF",
        "DARK_BUTTON_DISABLED": _mix("#142543" if (top, bottom) == (NAVY_TOP, NAVY_BOTTOM)
                                     else _mix(top, bottom, 0.4), page, 0.62),
        "DARK_BUTTON_DISABLED_TEXT": _mix(page, "#FFFFFF", 0.5) if light
        else _mix(text, page, 0.45),
        "PAGE_BG": page, "CARD_BG": card, "CARD_BORDER": border,
        "CARD_BORDER_STRONG": _mix(border, text, 0.22 if light else 0.3),
        "DIVIDER": _mix(border, card, 0.4), "TEXT": text, "TEXT_MUTED": muted,
        "TEXT_FAINT": _mix(muted, page, 0.4), "INFO_BG": _mix(card, accent, 0.07),
        "INFO_TEXT": _mix(text, muted, 0.4),
        "FIELD_BG": field, "FIELD_BORDER": border,
        "FIELD_BORDER_HOVER": _mix(border, text, 0.25), "FIELD_DISABLED_BG": _mix(field, page, 0.5),
        "ACCENT": accent, "ACCENT_RING": _mix(accent, text, 0.45), "ACCENT_HOVER": _mix(accent, text if not light else "#000000", 0.12),
        "ACCENT_PRESSED": _mix(accent, "#000000", 0.2), "ACCENT_SOFT": _mix(card, accent, 0.12),
        "ACCENT_ROW": _mix(field, accent, 0.22), "ADD_BG": _mix(card, accent, 0.08),
        "ADD_BORDER": _mix(border, accent, 0.3), "ON_ACCENT": on_accent,
        "ACCENT_DISABLED": _mix(accent, page, 0.55),
        "DANGER": spec["danger"], "DANGER_BG": _mix(card, spec["danger"], 0.14),
        "WARNING": spec["warning"], "WARNING_BG": _mix(card, spec["warning"], 0.14),
        "SUCCESS": spec["success"],
        "SCROLL": _mix(border, text, 0.15), "SCROLL_HOVER": _mix(border, text, 0.35),
        "TOOLTIP_BG": text if light else _mix(field, "#000000", 0.2),
        "TOOLTIP_TEXT": "#FFFFFF" if light else text,
        "SWITCH_OFF": _mix(border, text, 0.2 if light else 0.25),
    }
    # Colors set one by one in Theme Builder win over the worked-out ones.
    for token, color in (spec.get("overrides") or {}).items():
        if token in tokens and isinstance(color, str):
            tokens[token] = color
    return tokens


def tokens_for(spec: Optional[dict]) -> dict:
    """Every color of the palette for a theme spec (None: the Light theme's
    own), without changing the current theme. Theme Builder's preview."""
    if spec is None:
        base = {k: v for k, v in _DEFAULT_TOKENS.items()}
        return base
    return _derive(spec)


#: The "Light" theme's colors in the same terms as the others' specs (its
#: palette is the module's own defaults above).
_LIGHT_SPEC = {"page": "#EEF2F8", "card": "#FFFFFF", "field": "#FFFFFF", "border": "#CCD5E2",
               "text": "#1B2638", "muted": "#66768F", "danger": "#D64545",
               "warning": "#C47F17", "success": "#2E9D5B", "light": True}

#: The Studios' original design colors (Projection Studio, Colormap Studio),
#: by the names their code uses. Their code asks palette.py for each one and
#: gets the interface theme's color instead (STUDIO_PALETTE, STUDIO_RECOLOR),
#: so every tool shares this theme.
STUDIO_BASE = {
    "BG": "#17181C", "CARD": "#202126", "FIELD": "#26272E", "BORDER": "#3A3B42",
    "BORDER_OFF": "#2C2D33", "TEXT": "#EDEDF2", "TEXT_SOFT": "#D6D6DE", "MUTED": "#9C9CA8",
    "FAINT": "#5C5C66", "ACCENT": "#7F77DD", "ACCENT_DARK": "#534AB7", "ACCENT_RING": "#B6B1F0",
    "ACCENT_LIGHT": "#A9A2EE", "ACCENT_HOVER": "#948CE6", "PRESSED": "#26272E",
    "DANGER": "#E8626A", "DANGER_DIM": "#A34A50",
    "SUCCESS": "#4DC48B", "WARNING": "#E1A43C",
}
#: Their design colors (and rgba() openings), as written in their code, ->
#: the current theme's (palette.studio_color). Filled in by apply_theme.
STUDIO_RECOLOR: dict = {}
#: Text color on a hovered outlined button (white only suits a dark page).
STUDIO_HOVER_TEXT = "white"


def _rgb(hex_color: str) -> str:
    return ", ".join(str(int(hex_color[i:i + 2], 16)) for i in (1, 3, 5))


def _studio_palette(spec: dict) -> dict:
    """The Plot page's colors for a theme (Projection Studio's names)."""
    light = bool(spec.get("light"))
    accent = spec.get("accent") or BRAND_ACCENT
    page, card, field, border = spec["page"], spec["card"], spec["field"], spec["border"]
    text, muted = spec["text"], spec["muted"]
    return {"BG": page, "CARD": card, "FIELD": field,
            "BORDER": border, "BORDER_OFF": _mix(border, page, 0.5),
            "TEXT": text, "TEXT_SOFT": _mix(text, muted, 0.3),
            "MUTED": muted, "FAINT": _mix(muted, page, 0.45 if not light else 0.3),
            "ACCENT": accent, "ACCENT_DARK": _mix(accent, "#000000", 0.3 if not light else 0.2),
            "ACCENT_RING": _mix(accent, text, 0.45),     # the ring round a chosen button
            "ACCENT_LIGHT": (_mix(accent, "#FFFFFF", 0.3) if not light
                             else _mix(accent, "#000000", 0.1)),
            "ACCENT_HOVER": (_mix(accent, "#FFFFFF", 0.15) if not light
                             else _mix(accent, "#000000", 0.12)),
            "PRESSED": field if not light else _mix(field, accent, 0.12),
            "DANGER": spec["danger"], "DANGER_DIM": _mix(spec["danger"], page, 0.35),
            "SUCCESS": spec["success"], "WARNING": spec["warning"]}


def _studio_recolor(pal: dict, light: bool) -> dict:
    """{design color as written in the Studios' code: the theme's color}."""
    out = {STUDIO_BASE[name]: pal[name] for name in STUDIO_BASE if name != "PRESSED"}
    card, field, bg, border = pal["CARD"], pal["FIELD"], pal["BG"], pal["BORDER"]
    text, accent = pal["TEXT"], pal["ACCENT"]
    out.update({
        "#B8B8C0": pal["TEXT_SOFT"],                 # segment text
        "#4A4778": _mix(border, accent, 0.5),        # the dashed "add" outline
        "#23222E": _mix(card, accent, 0.12), "#2A2839": _mix(card, accent, 0.2),
        "#25243A": _mix(card, accent, 0.12), "#24232E": _mix(card, accent, 0.12),
        "#35333F": _mix(card, accent, 0.18),
        "#2E2F37": _mix(field, text, 0.07),          # a hovered list row
        "#34353D": _mix(border, text, 0.15),         # scrollbars
        "#202127": _mix(field, bg, 0.5),             # disabled fields
        "#7E7E8A": pal["FAINT"], "#63636E": pal["FAINT"], "#1B1B22": card,
        "#2A2B31": field, "#6E6E7A": pal["MUTED"], "#C7C7D1": text,
        "rgba(32, 33, 38,": f"rgba({_rgb(card)},",   # map buttons
        "rgba(38, 39, 46,": f"rgba({_rgb(field)},",
        "rgba(23, 24, 28,": f"rgba({_rgb(card if light else bg)},",   # map pills
        "rgba(127, 119, 221,": f"rgba({_rgb(accent)},",
        # Colormap Studio's own: its window chrome (menu bar, toolbar, sidebar,
        # dialogs), hovers, captions and the accent-tinted panels.
        "#1D1E23": _mix(bg, card, 0.5),
        "#24252B": _mix(card, text, 0.07),
        "#14151A": _mix(bg, text, 0.06) if light else _mix(bg, "#000000", 0.25),
        "#262530": _mix(card, accent, 0.10), "#2B2A33": _mix(card, accent, 0.16),
        "#4B4C58": _mix(border, text, 0.2),
        "#A6A6B2": pal["MUTED"], "#8A8A96": _mix(pal["MUTED"], bg, 0.2),
        "#55555F": pal["FAINT"],
        # colorbars' outline: near-black on the dark surface, a firm grey on a light one
        "#0E0F12": _mix(text, bg, 0.45) if light else "#0E0F12",
    })
    if light:
        out["#1C1C20"] = _mix(border, text, 0.3)     # slider handles' outline
    return out


def studio_tables(dark: bool, soft: bool = False):
    """(STUDIO_PALETTE, STUDIO_RECOLOR, STUDIO_HOVER_TEXT) for a dark surface
    (dark=True) or the theme's own, without changing the current ones.

    Colormap Studio was designed on a dark page, where colormaps and small
    controls have the most contrast. With dark=True a light theme lends it
    the Dark theme's page, cards and text (the accent stays the same); a
    dark theme is used as it is. palette.surface() hands these to Colormap
    Studio's modules, so the rest of the app keeps the theme's colors."""
    spec = THEMES.get(CURRENT_THEME, THEMES["light"])[2] or _LIGHT_SPEC
    if dark and spec.get("light"):
        spec = THEMES["dark"][2]
    light = bool(spec.get("light"))
    pal = _studio_palette(spec)
    if soft and light:
        pal = _soften(pal, spec)
    recolor = _studio_recolor(pal, light)
    if soft and light:
        page, text, border = spec["page"], spec["text"], spec["border"]
        recolor.update({
            # Outlines round colorbars and the slider handles: firm enough to
            # hold a pale color against a pale page.
            "#0E0F12": _mix(text, page, 0.3),
            "#1C1C20": _mix(border, text, 0.45),
            # The page a step darker than the other apps' (cards stand off it),
            # and the window's chrome and the preview dock a neutral grey
            # under that, so a colormap shown there sits on grey, not white.
            "#17181C": _mix(page, border, 0.3),
            "#1D1E23": _mix(page, border, 0.45),
            "#14151A": _mix(page, border, 0.6),
        })
    return pal, recolor, (pal["ACCENT"] if light else "white")


def _soften(pal: dict, spec: dict) -> dict:
    """Colormap Studio's light surface: off-white cards (not paper white),
    firmer borders, and its muted text a step darker, so small text and pale
    colors keep their contrast."""
    out = dict(pal)
    page, card, text, border = spec["page"], spec["card"], spec["text"], spec["border"]
    out["BG"] = _mix(page, border, 0.3)
    out["CARD"] = _mix(card, page, 0.45)
    out["FIELD"] = _mix(spec["field"], page, 0.2)
    out["BORDER"] = _mix(border, text, 0.12)
    out["BORDER_OFF"] = _mix(border, page, 0.2)
    out["MUTED"] = _mix(pal["MUTED"], text, 0.25)
    out["FAINT"] = _mix(pal["FAINT"], text, 0.25)
    out["TEXT_SOFT"] = _mix(pal["TEXT_SOFT"], text, 0.4)
    return out


def colormap_studio_dark() -> bool:
    """Settings > Appearance: Colormap Studio on a dark surface (the default)
    rather than following the theme."""
    try:
        from PySide6.QtCore import QSettings
        value = QSettings(*_SETTINGS_ID).value(
            "prefs/colormap_studio_surface", "dark")
    except Exception:                          # noqa: BLE001 - no Qt: the default
        value = "dark"
    return str(value or "dark") != "theme"


def sidebar_button_qss(selector: str = "QPushButton", font_size: int = 15,
                       radius: int = 8, pad_x: int = 20) -> str:
    """A button in the sidebar's dark colors (its gradient, text and border;
    lighter when hovered, as a sidebar row is), for buttons built outside
    the window's stylesheet (the Plot page's, ui/controls.dark_button). The
    colors are the theme's in use, read when the button is made."""
    # The one navy of every navy button (QPushButton#Dark), flat, and greyed
    # when off.
    return (
        f"{selector} {{ background: {DARK_BUTTON}; color: {DARK_BUTTON_TEXT};"
        f" border: 1px solid {SIDEBAR_BORDER}; border-radius: {radius}px;"
        f" padding: 0 {pad_x}px; font-size: {font_size}px; font-weight: 600; }}"
        f"{selector}:hover:enabled {{ background: {NAV_HOVER}; color: {SIDEBAR_BRIGHT};"
        f" border-color: {NAV_ACTIVE_TOP}; }}"
        f"{selector}:pressed {{ background: {SIDEBAR_BOTTOM}; }}"
        f"{selector}:disabled {{ background: {DARK_BUTTON_DISABLED};"
        f" color: {DARK_BUTTON_DISABLED_TEXT}; border-color: {DARK_BUTTON_DISABLED}; }}"
    )


def apply_theme(key: str) -> str:
    """Use theme `key` for everything built from now on. Returns the key used."""
    global CURRENT_THEME, STUDIO_PALETTE, STUDIO_RECOLOR, STUDIO_HOVER_TEXT
    if key not in THEMES:
        key = "afterglow"
    CURRENT_THEME = key
    spec = THEMES[key][2]
    if spec is not None:
        globals().update(_derive(spec))
    spec = spec or _LIGHT_SPEC
    STUDIO_PALETTE = _studio_palette(spec)
    STUDIO_RECOLOR = _studio_recolor(STUDIO_PALETTE, bool(spec.get("light")))
    STUDIO_HOVER_TEXT = STUDIO_PALETTE["ACCENT"] if spec.get("light") else "white"
    return key


def load_user_themes() -> list:
    """The themes installed with Theme Builder, added to THEMES (a light and
    a dark version each, "Name · light" and "Name · dark"). Returns their keys."""
    keys = []
    try:
        from esdtools.core import theme_spec as ts
        themes = ts.installed_themes()
    except Exception:                          # noqa: BLE001 - a bad file: none
        return keys
    for key in [k for k in THEMES if k.startswith("user:")]:
        del THEMES[key]
    for theme in themes:
        for mode in ("light", "dark"):
            key = ts.theme_key(theme["name"], mode)
            THEMES[key] = (f"{theme['name']} · {mode}", "Made with Theme Builder", theme[mode])
            keys.append(key)
    return keys


def _apply_saved_theme():
    """The theme chosen on the Settings page, read before any widget is built."""
    try:
        from PySide6.QtCore import QSettings
        key = QSettings(*_SETTINGS_ID).value("prefs/ui_theme", "afterglow")
    except Exception:                          # noqa: BLE001 - no Qt: the default
        key = "afterglow"
    apply_theme(str(key or "afterglow"))


load_user_themes()
_apply_saved_theme()
