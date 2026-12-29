"""
Colormap Studio
A PySide6 app for building custom matplotlib colormaps by splicing,
discretizing/editing, or dragging colors onto a blank grid from scratch.

Run with:  python main.py
Requires:  PySide6, matplotlib, numpy
"""
from __future__ import annotations

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from esdtools.ui import palette as _palette
if __name__ == "__main__":    # on its own: its dark surface unless Settings says otherwise
    from esdtools.ui import theme as _theme
    _palette.request_surface(_theme.colormap_studio_dark())
# The colors of its surface: dark, or the theme's (Settings > Appearance).
_pal, _hover = _palette.surface()
#: On a light surface the sidebar is the navy of Plot Studio's (and of
#: every other app's), with a thin light line down its left edge to part it
#: from Plot Studio's own when it shows inside that window.
LIGHT = _palette.is_light(_pal('#17181C'))


def _side() -> dict:
    """The sidebar's colors: Plot Studio's navy on a light surface, the
    dark surface's own charcoal otherwise."""
    if LIGHT:
        from esdtools.ui import theme as T
        return {"bg": f"qlineargradient(x1:0, y1:0, x2:0, y2:1, stop:0 {T.SIDEBAR_TOP},"
                      f" stop:1 {T.SIDEBAR_BOTTOM})",
                "edge": T.SIDEBAR_BORDER, "left": "rgba(255, 255, 255, 0.45)",
                "text": T.SIDEBAR_TEXT, "muted": T.SIDEBAR_MUTED, "hover": T.NAV_HOVER,
                "hover_text": T.SIDEBAR_BRIGHT,
                # The chosen tab a muted blue (the accent half-way to the navy),
                # so the colormaps, not the sidebar, catch the eye.
                "active": T.mix(T.NAV_ACTIVE_TOP, T.SIDEBAR_TOP, 0.45),
                "line": T.SIDEBAR_DIVIDER, "field": T.NAV_HOVER}
    return {"bg": _pal('#1D1E23'), "edge": _pal('#2C2D33'), "left": "",
            "text": _pal('#C7C7D1'), "muted": _pal('#6E6E7A'), "hover": _pal('#24252B'),
            "hover_text": _hover(), "active": _pal('#7F77DD'), "line": _pal('#2C2D33'),
            "field": ""}

import json
import sys
from typing import List

from PySide6.QtCore import Qt, QSize, Signal
from PySide6.QtGui import QAction, QFont, QKeySequence
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QLabel, QPushButton, QStackedWidget, QToolBar, QFileDialog,
    QMessageBox, QFrame, QLineEdit, QSizePolicy, QSlider, QToolButton, QMenu, QScrollArea,
)

from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg as FigureCanvas
from matplotlib.figure import Figure
import numpy as np

import cmap_utils as cu
from widgets import keep_wrapped_labels_whole  # noqa: E402
from widgets import (
    GradientBar, DiscreteBar, NumberField, PercentRuler, PillSwitch,
    link_slider_and_field, confirm, FoldRow, box_colors,
)
from mode_common import (
    DEFAULT_RESOLUTION, RESOLUTION_MIN, RESOLUTION_MAX, RESOLUTION_PRESETS,
    BOXES_MIN, BOXES_MAX, BOXES_DEFAULT, LEVELS_MAX,
    DANGER as M_DANGER, DANGER_DIM as M_DANGER_DIM,
)
from mode_splice import SpliceMode
from mode_discretize import DiscretizeMode
from mode_scratch import ScratchMode
from mode_rebalance import RebalanceMode
from mode_recolor import RecolorMode
from mode_image import FromImageMode
from mode_about import CitationMode, HowToMode
import vision
import values
# NOTE: the old "Make colorbar" tab was taken out of the interface, and its
# code since removed; git history has it (before "Remove unused code").

# Window chrome type. These three used to be missing entirely, which meant the
# menus and the sidebar's name box fell through to whatever Qt's platform
# default was — noticeably smaller than the 15px the tab bodies use, and on a
# Mac smaller again. Anything with a purpose-built style (UI_EDIT_STYLE,
# UI_COMBO_STYLE, PREVIEW_EDIT_STYLE) sets its own size and is unaffected;
# these cover the controls that have no style of their own.
MENU_FS = 15      # the menu bar and every dropdown under it, Export included
FIELD_FS = 15     # bare QLineEdit / QComboBox — the "Colormap name" box
TOOLBAR_FS = 15   # New / Open / Save / Export / Undo / Redo

# Written with $-placeholders and substituted below rather than as an f-string.
# A stylesheet is mostly braces, and an f-string here would need every one of
# them doubled — get a single pair wrong and Qt discards the whole sheet in
# silence rather than raising.
#: Tooltips: white on a dark navy in every theme (the preview's own style
#: sheet once gave them its light surface and grey text).
TOOLTIP_QSS = ("QToolTip { background: #1B2638; color: #FFFFFF; border: 1px solid #2E3B55;"
               " padding: 6px 8px; font-size: 13px; }")

def _tooltip_palette() -> None:
    """The tooltips' own colors (QToolTip's palette) as TOOLTIP_QSS's, for
    where a style sheet doesn't reach them (macOS draws some natively)."""
    try:
        from PySide6.QtGui import QColor, QPalette
        from PySide6.QtWidgets import QToolTip
        pal = QPalette(QToolTip.palette())
        for group in (QPalette.Active, QPalette.Inactive, QPalette.Disabled):
            pal.setColor(group, QPalette.ToolTipBase, QColor("#1B2638"))
            pal.setColor(group, QPalette.ToolTipText, QColor("#FFFFFF"))
        QToolTip.setPalette(pal)
    except Exception:                          # noqa: BLE001 - (a stand-in Qt)
        pass


APP_QSS = f"""
QMainWindow, QDialog {{ background: {_pal('#17181C')}; }}
QWidget {{ color: {_pal('#EDEDF2')}; font-family: 'Segoe UI', 'Inter', sans-serif; }}
QLabel, QCheckBox, QRadioButton {{ background: transparent; }}
QAbstractItemView, QTextEdit, QPlainTextEdit, QTextBrowser {{ background: {_pal('#26272E')}; border: 1px solid {_pal('#3A3B42')}; }}
QScrollArea, QScrollArea > QWidget#qt_scrollarea_viewport, QScrollArea > QWidget > QWidget {{ background: transparent; }}
QTabWidget::pane, QStackedWidget {{ background: transparent; }}
QMenuBar {{ background: {_pal('#1D1E23')}; border-bottom: 1px solid {_pal('#2C2D33')}; padding: 4px; }}
QMenuBar::item {{ padding: 6px 12px; border-radius: 6px; font-size: $MENU_FSpx; }}
QMenuBar::item:selected {{ background: {_pal('#2C2D33')}; }}
QMenu {{ background: {_pal('#1D1E23')}; border: 1px solid {_pal('#2C2D33')}; padding: 6px; }}
QMenu::item {{ padding: 8px 24px; border-radius: 4px; font-size: $MENU_FSpx; }}
QMenu::item:selected {{ background: {_pal('#3A3B42')}; }}
QMenu::separator {{ height: 1px; background: {_pal('#2C2D33')}; margin: 5px 8px; }}
QToolBar {{ background: {_pal('#1D1E23')}; border: none; padding: 8px; spacing: 8px; }}
QComboBox, QLineEdit {{
    background: {_pal('#26272E')}; border: 1px solid {_pal('#3A3B42')}; border-radius: 6px;
    padding: 4px 8px; color: {_pal('#EDEDF2')}; font-size: $FIELD_FSpx;
}}
QComboBox::drop-down {{ border: none; width: 20px; }}
QSlider:horizontal {{ min-height: 24px; }}
QSlider::groove:horizontal {{ background: {_pal('#3A3B42')}; height: 4px; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: #F5F5F7; border: 1px solid {_pal('#1C1C20')};
    width: 14px; height: 14px; margin: -6px 0; border-radius: 8px;
}}
QSlider::sub-page:horizontal {{ background: {_pal('#7F77DD')}; border-radius: 2px; }}
QScrollArea {{ border: none; }}
QScrollBar:vertical {{ background: {_pal('#1D1E23')}; width: 10px; }}
QScrollBar::handle:vertical {{ background: {_pal('#3A3B42')}; border-radius: 5px; min-height: 20px; }}
"""
APP_QSS = (APP_QSS
           .replace("$MENU_FS", str(MENU_FS))
           .replace("$FIELD_FS", str(FIELD_FS))) + TOOLTIP_QSS

# Dialogs get their own, larger type. They inherit the app font otherwise,
# which is sized for dense controls in the main window and leaves a confirm
# box — the one place you have to actually read something before committing
# to it — in the smallest text on screen. The min-width stops Qt shrink-
# wrapping the box around one short line.
DIALOG_FS = 15
DIALOG_BUTTON_FS = 14
# Scoped to QMessageBox and to named buttons, NOT to "QDialog <anything>".
# A descendant selector reaches every widget in the dialog, including custom
# ones: `QDialog QLabel` also matched PaletteChip (which is a QLabel), and Qt
# pushes a stylesheet min-width down onto the widget's minimum size, so each
# 30px color chip demanded 380px and the color-grid dialog came out five
# times wider than the screen. Message boxes contain only stock labels and
# buttons, so a descendant selector is safe there and nowhere else.
DIALOG_QSS = f"""
QMessageBox, QDialog {{ background: {_pal('#1D1E23')}; }}
QMessageBox QLabel {{
    font-size: {DIALOG_FS}px;
    color: {_pal('#EDEDF2')};
    padding: 8px 4px;
}}
/* The width floor belongs to the TEXT label only. A message box's icon is
   also a QLabel, so the blanket rule stretched the icon to 380px too — a
   huge question mark taking up most of the dialog. Qt names its internals,
   so aim at the one that holds the message and neutralise the other. */
QMessageBox QLabel#qt_msgbox_label {{ min-width: 380px; }}
QMessageBox QLabel#qt_msgbox_informativelabel {{ min-width: 380px; }}
QMessageBox QLabel#qt_msgbox_icon_label {{
    min-width: 0px; max-width: 48px; padding: 0px;
}}
QMessageBox QPushButton, QPushButton#dialogButton {{
    font-size: {DIALOG_BUTTON_FS}px;
    min-width: 96px;
    padding: 9px 18px;
    border-radius: 8px;
    background: {_pal('#26272E')};
    border: 1px solid {_pal('#3A3B42')};
    color: {_pal('#EDEDF2')};
}}
QMessageBox QPushButton:hover, QPushButton#dialogButton:hover {{
    border-color: {_pal('#7F77DD')}; color: {_hover()};
}}
QMessageBox QPushButton:default {{
    background: {_pal('#7F77DD')}; border-color: {_pal('#7F77DD')}; color: white; font-weight: 600;
}}
QLabel#dialogText {{ font-size: {DIALOG_FS}px; color: {_pal('#EDEDF2')}; }}
QFileDialog QLabel, QFileDialog QPushButton, QFileDialog QComboBox,
QFileDialog QLineEdit, QFileDialog QTreeView, QFileDialog QListView,
QColorDialog QLabel, QColorDialog QPushButton, QColorDialog QLineEdit {{
    font-size: {DIALOG_FS}px;
}}
"""
APP_QSS = APP_QSS + DIALOG_QSS


#: Sidebar type. The nav is read at a glance from across the window, so it
#: does not want to be the smallest text on screen — it used to be 14px, two
#: below the tab bodies. These three are the whole sidebar's sizing.
NAV_FS = 16          # the tab names
NAV_LABEL_FS = 13    # "Colormap name"
NAV_H = 54           # row height, up with the type so the text keeps its air
NAV_FIELD_H = 34     # the "Colormap name" box


#: The sidebar's icons' size (px).
NAV_ICON = 20


def _glyph_icon(glyph: str, color: str, active_color: str):
    """A character (a mark such as ⧉) as an icon NAV_ICON square, centred,
    in `color` (checked: `active_color`); drawn at twice the size, so it is
    sharp on a high-resolution screen.

    Borrowed: QIcon's per-state pixmaps (https://doc.qt.io/qt-6/qicon.html#addPixmap)."""
    from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
    icon = QIcon()
    for col, state in ((color, QIcon.Off), (active_color, QIcon.On)):
        pm = QPixmap(NAV_ICON * 2, NAV_ICON * 2)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.TextAntialiasing)
        f = QFont()
        f.setPixelSize(int(NAV_ICON * 2 * 0.85))
        p.setFont(f)
        p.setPen(QColor(col))
        p.drawText(pm.rect(), Qt.AlignCenter, glyph)
        p.end()
        pm.setDevicePixelRatio(2.0)
        icon.addPixmap(pm, QIcon.Normal, state)
        icon.addPixmap(pm, QIcon.Active, state)
    return icon


class NavButton(QPushButton):
    def __init__(self, icon_text: str, label: str, parent=None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setText(f"  {icon_text}   {label}")
        if icon_text:
            # The mark drawn as a 20 px icon, as the buttons with drawn icons
            # have (How to, From image): every name then starts at the same
            # place. As text, each mark was as wide as its font made it (the
            # hand of From scratch the widest), and the names after them
            # did not line up.
            try:
                self.setIcon(_glyph_icon(icon_text, _side()['text'], "#FFFFFF"))
                from PySide6.QtCore import QSize as _QSize
                self.setIconSize(_QSize(NAV_ICON, NAV_ICON))
                self.setText(f"  {label}")
            except Exception:                  # noqa: BLE001 - (a stand-in Qt: the text)
                pass
        self.setFixedHeight(NAV_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(self._nav_qss(False))
        self.toggled.connect(lambda checked: self.setStyleSheet(self._nav_qss(checked)))

    @staticmethod
    def _nav_qss(active: bool) -> str:
        side = _side()
        if active:
            return (
                f"QPushButton {{ background: {side['active']}; color: white; border: none;"
                " border-radius: 10px; text-align: left; padding-left: 14px;"
                f" font-size: {NAV_FS}px; font-weight: 600; }}"
            )
        return (
            f"QPushButton {{ background: transparent; color: {side['text']}; border: none;"
            " border-radius: 10px; text-align: left; padding-left: 14px;"
            f" font-size: {NAV_FS}px; }}"
            f"QPushButton:hover {{ background: {side['hover']}; color: {side['hover_text']}; }}"
        )


PREVIEW_FS = 14          # body text in the preview dock
PREVIEW_TITLE_FS = 16    # "Live preview"
PREVIEW_CAPTION_FS = 13  # the CONTINUOUS / DISCRETE captions

CAPTION_STYLE = (
    f"font-size: {PREVIEW_CAPTION_FS}px; font-weight: 600;"
    f" color: {_pal('#A6A6B2')}; letter-spacing: 1px;"
)
PREVIEW_LABEL = f"font-size: {PREVIEW_FS}px; color: {_pal('#9C9CA8')};"
PREVIEW_CTRL_H = 30
PREVIEW_EDIT_STYLE = f"""
QLineEdit {{
    background: {_pal('#26272E')};
    border: 1px solid {_pal('#3A3B42')};
    border-radius: 8px;
    padding: 0 8px;
    font-size: {PREVIEW_FS}px;
    color: {_pal('#EDEDF2')};
}}
QLineEdit:focus {{ border-color: {_pal('#7F77DD')}; }}
QLineEdit:disabled {{ color: {_pal('#7E7E8A')}; background: {_pal('#202127')}; border-color: {_pal('#2C2D33')}; }}
"""

# Segmented view switch. Zero vertical padding + fixed height, same rule as the
# tab buttons, so the labels can't clip.
VIEW_BUTTON_IDLE = f"""
QPushButton {{
    background: transparent;
    color: {_pal('#B8B8C0')};
    border: 1px solid {_pal('#3A3B42')};
    border-radius: 8px;
    padding: 0 16px;
    font-size: {PREVIEW_FS}px;
}}
QPushButton:hover {{ border-color: {_pal('#7F77DD')}; color: {_hover()}; }}
"""
from widgets import selected_colors as _selected_colors  # noqa: E402
_SEL_FILL, _SEL_TEXT, _SEL_EDGE = _selected_colors()
VIEW_BUTTON_ACTIVE = f"""
QPushButton {{
    background: {_SEL_FILL};
    color: {_SEL_TEXT};
    border: 1px solid {_SEL_EDGE};
    border-radius: 8px;
    padding: 0 16px;
    font-size: {PREVIEW_FS}px;
    font-weight: 600;
}}
"""
# Same two styles, narrower: these sit beside a field rather than in a row of
# their own, and "128" doesn't need 16px of padding either side.
PRESET_IDLE = VIEW_BUTTON_IDLE.replace("padding: 0 16px", "padding: 0 10px")
PRESET_ACTIVE = VIEW_BUTTON_ACTIVE.replace("padding: 0 16px", "padding: 0 10px")

# The toolbar's own version of the destructive style, matching the one the
# tabs use (modes.UI_DANGER_BUTTON) but shaped for a QToolButton.
TOOLBAR_DANGER = f"""
QToolButton {{
    color: {M_DANGER};
    font-size: {TOOLBAR_FS}px;
    font-weight: 600;
    padding: 8px 14px;
    border: 1px solid {M_DANGER_DIM};
    border-radius: 8px;
}}
QToolButton:hover {{ background: {M_DANGER}; color: {_pal('#1B1B22')}; }}
QToolButton:pressed {{ background: {M_DANGER_DIM}; color: #FFFFFF; }}
"""

SAVE_TOOLTIP = (
    "Save the project as .json — every tab's working state, including the "
    "splice recipe. Reopen it to carry on editing. To use the colormap in "
    "code or as an image, use Export instead."
)
EXPORT_TOOLTIP = (
    "Write the finished colormap for use elsewhere: a Python snippet, or a "
    "PNG swatch. Exports can't be reopened for editing — use Save for that."
)

RES_TOOLTIP = (
    f"How many colors the continuous colormap is built from — matplotlib's N "
    f"in LinearSegmentedColormap.from_list(..., N). The colors on the current "
    f"tab are the anchors; this is how finely they're interpolated between. "
    f"Range {RESOLUTION_MIN}–{RESOLUTION_MAX}; type a value and press Enter."
)


class PreviewPanel(QFrame):
    """Bottom dock: the colormap as a continuous bar and as N discrete boxes,
    with an optional preview-on-sample-data view."""

    resolutionChanged = Signal(int)

    def __init__(self, parent=None):
        super().__init__(parent)
        # With a selector: rules without one reach every child, the tooltips
        # too (they came out in this dock's light grey, their words near white).
        self.setObjectName("previewDock")
        self.setStyleSheet(f"QFrame#previewDock {{ background: {_pal('#1D1E23')};"
                           f" border-top: 1px solid {_pal('#2C2D33')}; }}" + TOOLTIP_QSS)
        _tooltip_palette()
        # Let the layout decide the height rather than hard-coding one: the dock
        # now holds two bars that swap for a taller canvas, and a fixed height
        # would clip on a different font size or DPI.
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._colors: List[str] = ["#333333", "#999999"]
        self._placeholder = True
        # Color vision: how the preview is shown (only the preview: the tabs
        # and exports keep the real colors), and what the check found.
        self.vision = "normal"
        self.severity = 1.0
        self.check_kind = "auto"
        self.check = vision.Check(kind="auto")
        self._check_dialog = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 10, 20, 14)
        layout.setSpacing(6)

        header = QHBoxLayout()
        label = QLabel("Live preview")
        label.setStyleSheet(
            f"font-size: {PREVIEW_TITLE_FS}px; font-weight: 600; color: {_pal('#C7C7D1')};"
        )
        header.addWidget(label)
        self.hint_label = QLabel("")
        self.hint_label.setStyleSheet(PREVIEW_LABEL)
        # Data values along the colormap (value_bar.py, values.py): one chip that
        # says what they are, a click away from changing them. Here, beside the
        # rulers it changes (the toolbar keeps its room for Apply and Exit).
        from value_bar import ValueChip
        self.value_chip = ValueChip()
        header.addSpacing(12)
        header.addWidget(self.value_chip)
        # Rulers in percent instead of data values (the levels stay marked);
        # the same as the chip's pop-up switch, or a click on a ruler.
        header.addSpacing(10)
        # Both sides said ("Rulers: data values ◯ %"), the side it is on lit.
        from widgets import RULER_TIP, RULER_WORDS, SideLabel
        self.percent_switch = PillSwitch(False, RULER_TIP)
        self.percent_switch.toggled.connect(self._on_percent)
        self.percent_values_label = SideLabel(RULER_WORDS[0], self.percent_switch, False)
        self.percent_label = SideLabel(RULER_WORDS[1], self.percent_switch, True)
        for label in (self.percent_values_label, self.percent_label):
            label.setToolTip(RULER_TIP)
        header.addWidget(self.percent_values_label)
        header.addWidget(self.percent_switch)
        header.addWidget(self.percent_label)
        values.NOTIFY.changed.connect(self._show_percent)
        self._show_percent()
        header.addStretch(1)
        # (The hint, "as seen with …", is on the CONTINUOUS row, in the middle.)
        self.hint_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.hint_label.setMinimumWidth(0)
        self.hint_label.setAlignment(Qt.AlignCenter)

        # Two explicit buttons rather than a checkbox: "go to sample data" and
        # "come back" are each one labelled click, and the active view is
        # readable at a glance instead of from a tick box.
        self.colorbar_btn = QPushButton("Colorbars")
        self.sample_btn = QPushButton("Sample data")
        for btn, tip in ((self.colorbar_btn, "Show the colormap as bars (default view)"),
                         (self.sample_btn, "Render sample data with this colormap")):
            btn.setCheckable(True)
            btn.setFixedHeight(PREVIEW_CTRL_H)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(tip)
        self.colorbar_btn.setChecked(True)
        self._style_view_buttons()

        seg = QHBoxLayout()
        seg.setSpacing(6)
        seg.addWidget(self.colorbar_btn)
        seg.addWidget(self.sample_btn)
        header.addLayout(seg)
        layout.addLayout(header)

        # The controls that matter in both views (Colorbars and Sample data),
        # on one row that stays put when the view changes: "Seen as" and the
        # color-blind badge (click it for the details) at the left; Match
        # levels and Boxes at the right. A FoldRow: the right-hand group goes
        # under the left-hand one when the window is narrow.
        self.controls_row = FoldRow()
        self.vision_controls = vision.VisionControls()
        self.vision_combo = self.vision_controls.combo
        self.vision_badge = self.vision_controls.badge
        self.controls_row.first.addWidget(self.vision_controls)
        layout.addWidget(self.controls_row)

        # The two views (the bars, the sample data) are pages of one stack: it
        # is as tall as the bars' page whichever shows, so switching between
        # Colorbars and Sample data moves nothing on the screen.
        self.bars_view = QWidget()
        bars_lay = QVBoxLayout(self.bars_view)
        bars_lay.setContentsMargins(0, 0, 0, 0)
        bars_lay.setSpacing(6)

        # -- continuous ----------------------------------------------------
        cont_header = QHBoxLayout()
        cont_header.setSpacing(8)
        self.continuous_caption = QLabel("CONTINUOUS")
        self.continuous_caption.setStyleSheet(CAPTION_STYLE)
        cont_header.addWidget(self.continuous_caption)
        # On grey: both bars on a neutral mid grey, to judge the colormap
        # away from the page's own color (as the vision switch shows it as
        # others see it, this shows it against nothing in particular).
        cont_header.addSpacing(18)
        self.grey_switch = PillSwitch(False, "Show the bars on a neutral grey, to judge "
                                             "the colormap away from the page's color")
        self.grey_switch.toggled.connect(self.set_on_grey)
        cont_header.addWidget(self.grey_switch)
        self.grey_label = QLabel("On grey")
        self.grey_label.setStyleSheet(PREVIEW_LABEL)
        cont_header.addWidget(self.grey_label)
        # Equal bands: each band between the data values' levels an equal
        # share of the colorbar (Plot Studio's discrete boxes, matplotlib's
        # BoundaryNorm), as the Data values box's switch of the same name.
        cont_header.addSpacing(12)
        self.band_switch = PillSwitch(True, "Each band an equal share of the colorbar: "
                                            "however wide a band is (0 to 1, 1 to 5, 5 to "
                                            "20), it gets the same length of the colormap. "
                                            "Off: each value at its own place. (Data values "
                                            "with levels only.)")
        self.band_switch.toggled.connect(self._on_bands)
        cont_header.addWidget(self.band_switch)
        self.band_label = QLabel("Equal bands")
        self.band_label.setStyleSheet(PREVIEW_LABEL)
        self.band_label.setToolTip(self.band_switch.toolTip())
        cont_header.addWidget(self.band_label)
        values.NOTIFY.changed.connect(self._show_bands)
        self._show_bands()
        # What the bars show when it isn't plain (as seen with a color
        # blindness; not enough colors yet), centred between On grey and
        # Colors N, clear of every control. (It gives way rather than widen
        # the window.)
        cont_header.addSpacing(12)
        cont_header.addWidget(self.hint_label, 1)
        cont_header.addSpacing(12)

        # This is matplotlib's N: how many colors the continuous colormap is
        # built from. It means the same thing on every tab — the tab supplies
        # the anchor colors, this says how finely they are interpolated.
        self.res_label = QLabel("Colors N")
        self.res_label.setStyleSheet(PREVIEW_LABEL)
        cont_header.addWidget(self.res_label)
        self.res_field = NumberField(
            DEFAULT_RESOLUTION, RESOLUTION_MIN, RESOLUTION_MAX, width=74
        )
        self.res_field.setFixedHeight(PREVIEW_CTRL_H)
        self.res_field.setStyleSheet(PREVIEW_EDIT_STYLE)
        self.res_field.setToolTip(RES_TOOLTIP)
        cont_header.addWidget(self.res_field)

        # The field takes any value in range; these are just the two worth a
        # single click, and they light up when the field is sitting on them.
        self.res_presets = []
        for value in RESOLUTION_PRESETS:
            btn = QPushButton(str(value))
            btn.setFixedHeight(PREVIEW_CTRL_H)
            btn.setCheckable(True)
            btn.setCursor(Qt.PointingHandCursor)
            btn.setToolTip(f"Build the continuous colormap from {value} colors")
            btn.clicked.connect(lambda _c=False, v=value: self.set_resolution(v))
            cont_header.addWidget(btn)
            self.res_presets.append((value, btn))
        self._style_res_presets()
        bars_lay.addLayout(cont_header)

        self.bar = GradientBar(self._colors, height=30, values=True)
        self.bar_stage = self._stage(self.bar)
        bars_lay.addWidget(self.bar_stage)
        # The dock is shared by every tab, so one ruler here answers "where
        # along the bar is that?" for whatever any of them is building.
        self.bar_ruler = PercentRuler(values=True)
        self.bar_ruler.setToolTip(
            "Distance from the left-hand end of the colormap: labelled every 10% "
            "(20% when narrow), with half-steps between. The caret marks the midpoint."
        )
        bars_lay.addLayout(self._ruler_row(self.bar_ruler))

        # -- discrete ------------------------------------------------------
        discrete_header = QHBoxLayout()
        discrete_header.setSpacing(8)
        self.discrete_caption = QLabel("DISCRETE")
        self.discrete_caption.setStyleSheet(CAPTION_STYLE)
        discrete_header.addWidget(self.discrete_caption)
        discrete_header.addStretch()
        # Match levels and Boxes: on the controls row (they set the sample
        # data's levels too, so they stay where they are in both views).
        boxes_row = self.boxes_row = self.controls_row.second

        self.boxes_label = QLabel("Boxes")
        self.boxes_label.setStyleSheet(PREVIEW_LABEL)
        boxes_row.addWidget(self.boxes_label)

        # Slider for sweeping, field for an exact value; kept in lockstep.
        self.boxes_slider = QSlider(Qt.Horizontal)
        self.boxes_slider.setRange(BOXES_MIN, LEVELS_MAX)
        self.boxes_slider.setValue(BOXES_DEFAULT)
        self.boxes_slider.setFixedWidth(170)
        boxes_row.addWidget(self.boxes_slider)

        self.boxes_field = NumberField(BOXES_DEFAULT, BOXES_MIN, LEVELS_MAX, width=62)
        self.boxes_field.setFixedHeight(PREVIEW_CTRL_H)
        self.boxes_field.setStyleSheet(PREVIEW_EDIT_STYLE)
        self.boxes_field.setToolTip(
            f"Levels in the discrete preview ({BOXES_MIN}–{LEVELS_MAX}) "
            "— the same as plt.get_cmap(name, N)"
        )
        boxes_row.addWidget(self.boxes_field)
        # One box per band between the plot's levels (25 levels in Plot Studio:
        # 25 boxes), kept so while it is on; changing Boxes turns it off. To the
        # left of Boxes, which stays at the row's end.
        self.match_switch = PillSwitch(True, "One box per band between the levels (data "
                                             "values): 25 levels in Plot Studio give 25 "
                                             "boxes. Changing Boxes turns it off.")
        self.match_label = QLabel("Match levels")
        self.match_label.setStyleSheet(PREVIEW_LABEL)
        try:
            at = max(0, int(boxes_row.indexOf(self.boxes_label)))
            boxes_row.insertWidget(at, self.match_label)
            boxes_row.insertWidget(at, self.match_switch)
            boxes_row.insertSpacing(at + 2, 14)
        except (TypeError, ValueError):        # (a stand-in Qt)
            boxes_row.addWidget(self.match_switch)
            boxes_row.addWidget(self.match_label)
        bars_lay.addLayout(discrete_header)

        self.discrete_bar = DiscreteBar(self._colors, n_boxes=BOXES_DEFAULT, height=30,
                                        values=True)
        self.discrete_stage = self._stage(self.discrete_bar)
        bars_lay.addWidget(self.discrete_stage)
        self.discrete_ruler = PercentRuler(values=True)
        self.discrete_ruler.setToolTip(
            "Distance from the left-hand end of the colormap. The caret marks "
            "the midpoint."
        )
        self.discrete_ruler.show_midpoint(True)
        bars_lay.addLayout(self._ruler_row(self.discrete_ruler))
        self.set_on_grey(False)

        self.figure = Figure(figsize=(6, 1.3), facecolor=_pal("#1D1E23"))
        self.canvas = FigureCanvas(self.figure)
        # Its height is the stack's (the bars' page), not its own.
        self.canvas.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.canvas.setMinimumHeight(self.SAMPLE_H)
        self.canvas.setVisible(False)
        self.view_stack = QStackedWidget()
        self.view_stack.addWidget(self.bars_view)
        self.view_stack.addWidget(self.canvas)
        layout.addWidget(self.view_stack)

        self.colorbar_btn.clicked.connect(lambda: self.show_data_view(False))
        self.sample_btn.clicked.connect(lambda: self.show_data_view(True))
        link_slider_and_field(self.boxes_slider, self.boxes_field,
                              self._on_boxes_changed)
        self.res_field.valueEdited.connect(self._on_resolution_edited)
        self.vision_combo.currentIndexChanged.connect(
            lambda _i: self.set_vision(self.vision_combo.vision()))
        self.vision_badge.clicked.connect(self.open_check)

    #: Room round a bar on its stage (the grey shows there); its ruler is
    #: inset as much, so the ticks stay under the bar.
    STAGE_PAD = 6
    #: The neutral grey (50%) the bars are shown on with On grey.
    STAGE_GREY = "#808080"

    def _stage(self, bar) -> QFrame:
        stage = QFrame()
        stage.setObjectName("barStage")
        lay = QVBoxLayout(stage)
        p = self.STAGE_PAD
        lay.setContentsMargins(p, p, p, p)
        lay.addWidget(bar)
        return stage

    def _ruler_row(self, ruler) -> QHBoxLayout:
        row = QHBoxLayout()
        row.setContentsMargins(self.STAGE_PAD, 0, self.STAGE_PAD, 0)
        row.addWidget(ruler)
        return row

    def set_on_grey(self, on: bool):
        """The bars on a neutral grey (On grey), or on the dock as it is."""
        self.on_grey = bool(on)
        back = self.STAGE_GREY if self.on_grey else "transparent"
        for stage in (self.bar_stage, self.discrete_stage):
            stage.setStyleSheet(f"QFrame#barStage {{ background: {back}; border: none;"
                                " border-radius: 8px; }")
        if self.grey_switch.isChecked() != self.on_grey:
            self.grey_switch.set_checked_silent(self.on_grey)

    def _on_bands(self, on: bool):
        """Equal bands on: the levels as equal shares (by band); off: by value."""
        s = values.SCALE
        if not s.active() or len(s.levels) < 2 or s.how not in ("by value", "by band"):
            return
        levels = list(s.levels)
        if on:
            s.set_by_band(levels, s.origin, s.units)
        else:
            s.set_linear(levels[0], levels[-1], levels, s.origin, s.units)
        values.changed()

    def _show_bands(self):
        """The switch as the scale is: on by band; greyed without levels (or
        with a mapping of another shape from the plot: log, two slopes)."""
        s = values.SCALE
        try:
            usable = s.active() and len(s.levels) >= 2 and s.how in ("by value", "by band")
            self.band_switch.set_checked_silent(s.how == "by band" if usable
                                                else self.band_switch.isChecked())
            self.band_switch.setEnabled(usable)
            self.band_label.setEnabled(usable)
        except RuntimeError:                   # (deleted)
            pass

    def _on_percent(self, on: bool):
        values.SCALE.rulers_percent = bool(on)
        values.changed()

    def _show_percent(self):
        """The switch as the scale is: on in percent, greyed with no values."""
        s = values.SCALE
        try:
            self.percent_switch.set_checked_silent(bool(s.rulers_percent))
            self.percent_switch.setEnabled(s.active())
            self.percent_values_label.setEnabled(s.active())
            self.percent_label.setEnabled(s.active())
            from widgets import style_sides
            style_sides(self.percent_values_label, self.percent_label,
                        bool(s.rulers_percent) or not s.active(), s.active(), PREVIEW_FS)
        except RuntimeError:                   # (deleted)
            pass

    def _style_view_buttons(self):
        for btn in (self.colorbar_btn, self.sample_btn):
            btn.setStyleSheet(
                VIEW_BUTTON_ACTIVE if btn.isChecked() else VIEW_BUTTON_IDLE
            )

    def show_data_view(self, on_data: bool):
        """Switch between the colorbar view and the sample-data view."""
        # Checkable buttons would let you un-check the active one and leave
        # neither selected; drive both from the requested state instead.
        self.colorbar_btn.setChecked(not on_data)
        self.sample_btn.setChecked(on_data)
        self._style_view_buttons()
        self._toggle_data_view(on_data)


    def _on_boxes_changed(self, n: int):
        self.discrete_bar.set_n_boxes(n)
        self._run_check()
        if self.canvas.isVisible():
            self._draw_data_preview()

    def n_boxes(self) -> int:
        return self.boxes_field.value()

    def discrete_colors(self) -> List[str]:
        """The N colors currently shown as boxes (used by export and Apply):
        with data values, each band's middle color (widgets.box_colors)."""
        from widgets import box_colors
        return box_colors(self._colors, self.n_boxes())

    # -- resolution --------------------------------------------------------
    def resolution(self) -> int:
        return self.res_field.value()

    def set_resolution(self, n: int, notify: bool = True):
        """Set N from anywhere (a preset button, a loaded project, a tab)."""
        n = max(RESOLUTION_MIN, min(RESOLUTION_MAX, int(n)))
        if n != self.res_field.value():
            self.res_field.set_value(n)
        self._apply_resolution()
        if notify:
            self.resolutionChanged.emit(n)

    def _style_res_presets(self):
        current = self.res_field.value()
        for value, btn in self.res_presets:
            btn.setChecked(value == current)
            btn.setStyleSheet(PRESET_ACTIVE if value == current else PRESET_IDLE)

    def continuous_colors(self) -> List[str]:
        """The tab's colors interpolated up (or down) to N — what gets
        exported as the continuous colormap, and what the top bar shows.

        Interpolated, not resampled: the discretize tab hands over ten
        anchors, and picking 256 nearest neighbours out of ten would give a
        staircase rather than the smooth ramp the bar is meant to show.
        """
        return cu.interpolate_hex_list(self._colors, self.resolution())

    def _apply_resolution(self):
        """Repaint the continuous bar at the current N and re-light the presets.

        Only the continuous half moves: the discrete bar samples the tab's own
        colors so that the boxes on the discretize tab stay exactly the boxes
        you placed, rather than a round trip through an interpolated ramp.
        """
        self._style_res_presets()
        self.bar.set_colors(self._shown(self.continuous_colors()))
        if self.canvas.isVisible():
            self._draw_data_preview()

    def _on_resolution_edited(self, n: int):
        self._apply_resolution()
        self.resolutionChanged.emit(n)

    def set_marks(self, marks: List[float]):
        """Positions the visible tab wants called out on both rulers."""
        self.bar_ruler.set_marks(marks)
        self.discrete_ruler.set_marks(marks)

    #: The sample data's least height (it fills the bars' room, which is
    #: more, so the dock keeps its height when the view changes).
    SAMPLE_H = 140

    def _toggle_data_view(self, checked: bool):
        # The stack shows one page: the bars with everything that belongs to
        # them (Colors N, On grey, the rulers) or the sample data. Nothing is
        # hidden inside the bars' page, so the stack keeps its height.
        self.view_stack.setCurrentWidget(self.canvas if checked else self.bars_view)
        self.canvas.setVisible(checked)
        if checked:
            self._draw_data_preview()

    def set_colors(self, colors: List[str]):
        usable = [c for c in (colors or []) if c]
        if len(usable) >= 2:
            self._colors = usable
            self._placeholder = False
        else:
            # Nothing to show yet (e.g. an empty "from scratch" grid).
            self._colors = ["#333333", "#999999"]
            self._placeholder = True
        self._repaint()
        self._run_check()

    # -- color vision --------------------------------------------------------
    def _shown(self, colors: List[str]) -> List[str]:
        """`colors` as the preview shows them: as seen with the chosen vision."""
        return vision.show(colors, self.vision, self.severity)

    def _repaint(self):
        """Both bars (and the sample data) from the colors, as seen."""
        # The tab's colors are the anchors; the continuous bar is those
        # interpolated at N, the discrete bar samples them directly.
        self.bar.set_colors(self._shown(self.continuous_colors()))
        self.discrete_bar.set_colors(self._shown(self._colors))
        self._update_hint()
        if self.canvas.isVisible():
            self._draw_data_preview()

    def _update_hint(self):
        if self._placeholder:
            self.hint_label.setStyleSheet(PREVIEW_LABEL)
            self.hint_label.setText("place at least two colors to preview")
        elif self.vision != "normal":
            # Said in the warning color: the bars are not the real colors.
            self.hint_label.setStyleSheet(
                f"font-size: {PREVIEW_FS}px; color: {vision.WARNING};")
            self.hint_label.setText(
                f"as seen with {vision.short_name(self.vision, self.severity).lower()}"
                " — exports keep the real colors")
        else:
            self.hint_label.setStyleSheet(PREVIEW_LABEL)
            self.hint_label.setText("")

    def set_vision(self, which: str):
        """Show the preview as seen with `which` (one of vision.VISIONS)."""
        which = which if which in vision.VISIONS else "normal"
        self.vision_combo.set_vision(which)
        if which != self.vision:
            self.vision = which
            self._repaint()

    def set_severity(self, severity: float):
        """How strong the color blindness is (0.1..1), for the preview and the check."""
        severity = max(vision.SEVERITY_MIN, min(1.0, float(severity)))
        if abs(severity - self.severity) < 1e-9:
            return
        self.severity = severity
        self.vision_combo.set_severity(severity)
        self._repaint()
        self._run_check()

    def set_check_kind(self, kind: str):
        """What the colormap is checked as ("auto", "sequential", ...)."""
        self.check_kind = kind if kind in dict(vision.KINDS) else "auto"
        self._run_check()

    def _run_check(self):
        anchors = [] if self._placeholder else self._colors
        self.check = vision.run_check(anchors, self.n_boxes(), self.check_kind, self.severity)
        # The badge always rates at full severity, as the pickers' marks and
        # the Plot page do; the window's Severity is for exploring.
        badge = (self.check if self.severity >= 1.0 else
                 vision.run_check(anchors, self.n_boxes(), self.check_kind, 1.0))
        self.vision_badge.show_check(badge)
        if self._check_dialog is not None:
            self._check_dialog.show_check(anchors, self.check)

    def vision_state(self) -> dict:
        """What the colormap is checked as, for the project file (so the Plot
        page, and this window next time, check it the same way)."""
        return {"kind": self.check_kind}

    def load_vision_state(self, data):
        """Check a newly opened colormap as its project says (Automatic when
        it says nothing): a choice made for one colormap is not carried over
        to the next."""
        kind = data.get("kind") if isinstance(data, dict) else None
        self.check_kind = kind if kind in dict(vision.KINDS) else "auto"
        if self._check_dialog is not None:
            self._check_dialog.set_kind(self.check_kind)
        self._run_check()

    def open_check(self):
        """The color vision check window (made once, then brought back)."""
        if self._check_dialog is None:
            dlg = vision.VisionCheckDialog(self.window())
            dlg.visionPicked.connect(self.set_vision)
            dlg.kindChanged.connect(self.set_check_kind)
            dlg.severityChanged.connect(self.set_severity)
            self._check_dialog = dlg
        self._check_dialog.set_kind(self.check_kind)
        self._check_dialog.set_severity(self.severity)
        self._check_dialog.show_check([] if self._placeholder else self._colors, self.check)
        self._check_dialog.show()
        self._check_dialog.raise_()
        self._check_dialog.activateWindow()
        return self._check_dialog

    def _draw_data_preview(self):
        """Sample data rendered twice: continuous, then at N levels."""
        shown = self._shown(self._colors)
        cmap = cu.colormap_from_hex_list(shown)
        n = self.n_boxes()
        discrete = cu.colormap_from_hex_list(box_colors(shown, n))
        discrete = discrete.resampled(n) if hasattr(discrete, "resampled") else discrete

        self.figure.clear()
        yy, xx = np.mgrid[0:60, 0:220]
        data = np.sin(xx / 26.0) + np.cos(yy / 16.0) + xx / 220.0
        # np.ptp(), not data.ptp(): the ndarray method is gone in NumPy 2.
        data = (data - data.min()) / (np.ptp(data) or 1.0)

        for i, (cm_, title) in enumerate(((cmap, "continuous"), (discrete, f"{n} levels"))):
            ax = self.figure.add_subplot(1, 2, i + 1)
            ax.imshow(data, aspect="auto", cmap=cm_)
            ax.set_title(title, color=_pal("#8A8A96"), fontsize=9, pad=3)
            ax.set_xticks([])
            ax.set_yticks([])
            for spine in ax.spines.values():
                spine.set_visible(False)
        self.figure.subplots_adjust(left=0.01, right=0.99, top=0.89, bottom=0.02, wspace=0.04)
        self.canvas.draw_idle()


def studio_name_label(text: str = "Colormap Studio"):
    """"Colormap Studio" at the far left of the toolbar, in the accent: its
    own width, always shown (it was given no width at all before, so it never
    showed)."""
    label = QLabel(text)
    label.setObjectName("studioName")
    label.setAlignment(Qt.AlignVCenter | Qt.AlignLeft)
    label.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Preferred)
    label.setContentsMargins(6, 0, 14, 0)
    label.setStyleSheet(f"QLabel#studioName {{ color: {_pal('#A9A2EE')}; font-size: 17px;"
                        " font-weight: 700; letter-spacing: 0.5px; background: transparent; }")
    label.setToolTip("Colormap Studio: make and edit colormaps")
    return label


class MainWindow(QMainWindow):
    #: The app's name at the far left of the toolbar (both on its own and
    #: inside Plot Studio).
    NAME_IN_TOOLBAR = True
    #: Inside Plot Studio's window (colormap_plugin.py sets it): its
    #: sidebar has All apps already, so this one doesn't.
    EMBEDDED = False

    def _show_all_apps(self):
        """All apps (tools/apps): Plot Studio's page when inside it, else a window."""
        try:
            from esdtools.tools.apps.app import show_overview
            show_overview("colormap_studio", self)
        except Exception as exc:               # noqa: BLE001 - said, not fatal
            QMessageBox.information(self, "All apps", f"The overview couldn't open: {exc}")

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Colormap Studio")
        # Height is budgeted, not guessed: the splice list has to show two
        # colormap cards *and* the "Add colormap" footer without scrolling.
        # See test_layout.py, which checks the arithmetic.
        self.resize(1180, 880)
        # State the floor explicitly. A QMainWindow silently grows to satisfy
        # its central widget's minimum, so if a child ever demands more than
        # this the window jumps instead of the child shrinking — keeping the
        # floor low and the children flexible is what prevents that.
        # 1100 is what the widest fixed row actually needs (the scratch tab's
        # action buttons); claiming less would be a floor the app can't honour.
        self.setMinimumSize(1100, 620)

        self.current_colors: List[str] = []
        #: What the View menu asked for, before the current page gets a say.
        self._preview_wanted = True

        self._build_menu()
        self._build_toolbar()
        self._build_central()

    # -- shortcuts (no menu bar) -------------------------------------------
    def _build_menu(self):
        """The keyboard shortcuts, on the window itself. There is no menu bar:
        everything it held is on the toolbar (New, Open ▾ with Import color
        table, Save, Export ▾, Undo, Redo), the sidebar (How to) or the
        preview dock; Ctrl/⌘+Shift+L shows or hides the live preview."""
        from PySide6.QtGui import QShortcut

        def shortcut(keys, slot, text):
            sc = QShortcut(QKeySequence(keys), self)
            sc.setWhatsThis(text)
            sc.activated.connect(lambda f=slot: f())
            return sc

        shortcut(QKeySequence.New, self._new_colormap, "New colormap")
        shortcut(QKeySequence.Open, self._open_project, "Open project…")
        shortcut(QKeySequence.Save, self._save_project, "Save project…")
        self.menu_undo_action = shortcut(QKeySequence.Undo, self._undo, "Undo")
        self.menu_redo_action = shortcut(QKeySequence.Redo, self._redo, "Redo")
        self.toggle_preview_action = shortcut(
            "Ctrl+Shift+L", lambda: self._toggle_preview_dock(not self._preview_wanted),
            "Show or hide the live preview")

    # -- toolbar ------------------------------------------------------------
    def _build_toolbar(self):
        toolbar = QToolBar("Main toolbar")
        toolbar.setMovable(False)
        toolbar.setIconSize(QSize(22, 22))
        self.addToolBar(toolbar)

        def big_action(text: str, slot=None) -> QAction:
            action = QAction(text, self)
            if slot:
                action.triggered.connect(slot)
            return action

        # New resets the whole visible tab, so it wears the same destructive
        # colour as Clear all and Reset colors. The toolbar hands out its own
        # QToolButtons, so the style goes on the widget rather than the action.
        self.new_action = big_action("New", self._new_colormap)
        self.new_action.setToolTip(
            "Reset the visible tab to its starting state. This can't be undone."
        )
        # Which app this is, first, at the far left (then a rule, then New).
        self.name_label = studio_name_label()
        toolbar.addWidget(self.name_label)
        toolbar.addSeparator()
        toolbar.addAction(self.new_action)
        new_widget = toolbar.widgetForAction(self.new_action)
        if new_widget is not None:
            new_widget.setStyleSheet(TOOLBAR_DANGER)

        # Open: a project (the default), or a color table (values and colors).
        self.open_menu = QMenu("Open", self)
        self.open_menu.addAction("Open project…").triggered.connect(self._open_project)
        imp = self.open_menu.addAction("Import color table (.cpt, values and colors)…")
        imp.setToolTip("A colormap at its data values, from GMT's .cpt or a list of "
                       "\u201cvalue color\u201d lines")
        imp.triggered.connect(lambda: self.value_chip.import_file())
        self.open_btn = QToolButton()
        self.open_btn.setText("Open ▾")
        self.open_btn.setToolTip("Reopen a saved project and carry on editing, or import "
                                 "a color table")
        self.open_btn.setMenu(self.open_menu)
        self.open_btn.setPopupMode(QToolButton.InstantPopup)
        toolbar.addWidget(self.open_btn)
        self.save_action = big_action("Save", self._save_project)
        self.save_action.setToolTip(SAVE_TOOLTIP)
        toolbar.addAction(self.save_action)

        # Export offers four shapes of the same colormap, so it gets a menu
        # rather than guessing which one you wanted.
        self.export_menu = QMenu("Export", self)
        act_cont = self.export_menu.addAction("Continuous colormap (.py)…")
        act_cont.triggered.connect(self._export_continuous)
        act_disc = self.export_menu.addAction("Discrete colormap (.py)…")
        act_disc.triggered.connect(self._export_discrete)
        self.export_menu.addSeparator()
        # Labelled with the live box count, so it is clear before you click
        # how many bands you are about to get.
        self.png_cont_action = self.export_menu.addAction("PNG swatch — continuous…")
        self.png_cont_action.triggered.connect(self._export_png_continuous)
        self.png_disc_action = self.export_menu.addAction("PNG swatch — discrete…")
        self.png_disc_action.triggered.connect(self._export_png_discrete)

        self.export_btn = QToolButton()
        self.export_btn.setText("Export ▾")
        self.export_btn.setToolTip(EXPORT_TOOLTIP)
        self.export_btn.setMenu(self.export_menu)
        self.export_btn.setPopupMode(QToolButton.InstantPopup)
        toolbar.addWidget(self.export_btn)

        toolbar.addSeparator()
        self.undo_action = big_action("Undo", self._undo)
        toolbar.addAction(self.undo_action)
        self.redo_action = big_action("Redo", self._redo)
        toolbar.addAction(self.redo_action)

        # Both start disabled and are re-gated from the visible tab's history,
        # so they are never offered when there is nothing behind them.
        self._update_history_actions()
        # :disabled and :hover:enabled both matter. Once a QToolButton has any
        # stylesheet, Qt stops painting the disabled state from the palette, so
        # without an explicit rule Undo and Redo looked identical whether or
        # not they could be clicked — and the bare :hover lit them up anyway.
        toolbar.setStyleSheet(
            f"QToolButton {{ font-size: {TOOLBAR_FS}px; padding: 8px 14px;"
            f" border-radius: 8px; color: {_pal('#EDEDF2')}; }}"
            f"QToolButton:hover:enabled {{ background: {_pal('#2C2D33')}; }}"
            f"QToolButton:disabled {{ color: {_pal('#55555F')}; background: transparent; }}"
            # Open ▾ and Export ▾ carry their arrow in the text: no second one.
            "QToolButton::menu-indicator { image: none; width: 0px; }"
        )

    # -- central layout -------------------------------------------------
    def _build_central(self):
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)

        # sidebar
        sidebar = QFrame()
        sidebar.setObjectName("CmSidebar")
        sidebar.setFixedWidth(230)
        side = _side()
        sidebar.setStyleSheet(
            f"QFrame#CmSidebar {{ background: {side['bg']};"
            f" border-right: 1px solid {side['edge']};"
            + (f" border-left: 1px solid {side['left']};" if side['left'] else "") + " }"
            + (f"QLineEdit {{ background: {side['field']}; color: {side['hover_text']};"
               f" border: 1px solid {side['line']}; border-radius: 6px; padding: 0 8px; }}"
               if side['field'] else ""))
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 20, 14, 20)
        side_layout.setSpacing(8)

        # All apps: the project's overview, at the top of every app's sidebar
        # (a window of its own). Not inside Plot Studio's window, whose
        # sidebar beside this one has it already.
        self.nav_apps = NavButton("", "All apps")
        self.nav_apps.setVisible(not self.EMBEDDED)
        self.nav_apps.setCheckable(False)
        self.nav_apps.setToolTip("Every app of the project, and what each is for")
        try:
            from PySide6.QtCore import QSize as _QSize

            from esdtools.ui import icons as _icons
            self.nav_apps.setText("  All apps")
            self.nav_apps.setIcon(_icons.icon("tiles", side['text'], 20,
                                              active_color="#FFFFFF"))
            self.nav_apps.setIconSize(_QSize(20, 20))
        except Exception:                      # noqa: BLE001 - no shared icons: a mark
            self.nav_apps.setText("  \u229E   All apps")
        self.nav_apps.clicked.connect(self._show_all_apps)
        if not self.EMBEDDED:
            side_layout.addWidget(self.nav_apps)
            side_layout.addSpacing(10)

        # No "Create" and "About" headings (there was not room for them and
        # From image without the sidebar growing taller): a line between the
        # two groups instead.
        self.nav_splice = NavButton("\u29C9", "Splice")
        self.nav_rebalance = NavButton("\u25D1", "Rebalance")
        self.nav_recolor = NavButton("", "Recolor")
        try:
            from PySide6.QtCore import QSize as _QSize

            from esdtools.ui import icons as _icons
            self.nav_recolor.setText("  Recolor")
            self.nav_recolor.setIcon(_icons.icon("palette", side['text'], 20,
                                                 active_color="#FFFFFF"))
            self.nav_recolor.setIconSize(_QSize(20, 20))
        except Exception:                      # noqa: BLE001 - no shared icons: a mark
            self.nav_recolor.setText("  \u25D2   Recolor")
        self.nav_recolor.setToolTip("New colors at a colormap's start, middle and end, "
                                    "keeping its steps; or a smooth one through 3 colors")
        self.nav_discretize = NavButton("\u25A6", "Discretize")
        self.nav_scratch = NavButton("\u270B", "From scratch")
        self.nav_image = NavButton("", "From image")
        try:
            from PySide6.QtCore import QSize as _QSize

            from esdtools.ui import icons as _icons
            self.nav_image.setText("  From image")
            self.nav_image.setIcon(_icons.icon("image", side['text'], 20,
                                               active_color="#FFFFFF"))
            self.nav_image.setIconSize(_QSize(20, 20))
        except Exception:                      # noqa: BLE001 - no shared icons: a mark
            self.nav_image.setText("  \u25A3   From image")
        self.nav_image.setToolTip("A colormap like the one in a picture of a colorbar")
        for btn in (self.nav_splice, self.nav_rebalance, self.nav_recolor,
                    self.nav_discretize, self.nav_image, self.nav_scratch):
            side_layout.addWidget(btn)
        self.nav_splice.setChecked(True)
        side_layout.addStretch()

        # The line between the ways to build a colormap and the pages about
        # the tool (citing it is not one of the ways).
        self.nav_line = QFrame()
        self.nav_line.setObjectName("CmNavLine")
        self.nav_line.setFixedHeight(1)
        self.nav_line.setStyleSheet(
            f"QFrame#CmNavLine {{ background: {side['line'] or side['edge']}; border: none; }}")
        side_layout.addWidget(self.nav_line)
        # How to: the tabs, the preview, values, saving and the keys, in short.
        self.nav_howto = NavButton("", "How to")
        try:
            from PySide6.QtCore import QSize as _QSize

            from esdtools.ui import icons as _icons
            self.nav_howto.setText("  How to")
            self.nav_howto.setIcon(_icons.icon("book", side['text'], 20,
                                               active_color="#FFFFFF"))
            self.nav_howto.setIconSize(_QSize(20, 20))
        except Exception:                      # noqa: BLE001 - no shared icons: a mark
            self.nav_howto.setText("  ?   How to")
        side_layout.addWidget(self.nav_howto)
        # The quotation-mark icon of Plot Studio's How to cite page, so the
        # two tools mark citing the same way.
        self.nav_cite = NavButton("", "How to cite")
        try:
            from PySide6.QtCore import QSize as _QSize

            from esdtools.ui import icons as _icons
            self.nav_cite.setText("  How to cite")
            self.nav_cite.setIcon(_icons.icon("quote", side['text'], 20,
                                              active_color="#FFFFFF"))
            self.nav_cite.setIconSize(_QSize(20, 20))
        except Exception:                      # noqa: BLE001 - no shared icons: the marks
            self.nav_cite.setText("  \u201C\u201D   How to cite")
        side_layout.addWidget(self.nav_cite)

        rename_label = QLabel("Colormap name")
        rename_label.setStyleSheet(f"color: {side['muted']}; font-size: {NAV_LABEL_FS}px;")
        side_layout.addWidget(rename_label)
        self.name_edit = QLineEdit("my_colormap")
        # The bigger text needs somewhere to sit, or the padding alone decides
        # the height and the descenders crowd the border.
        self.name_edit.setFixedHeight(NAV_FIELD_H)
        self.name_edit.setToolTip(
            "The colormap's name. It becomes the variable name in an exported "
            "snippet and the file name the save dialog offers."
        )
        side_layout.addWidget(self.name_edit)

        body.addWidget(sidebar)

        # stacked mode pages
        self.stack = QStackedWidget()
        self.splice_mode = SpliceMode()
        self.rebalance_mode = RebalanceMode()
        self.recolor_mode = RecolorMode()
        self.discretize_mode = DiscretizeMode()
        self.scratch_mode = ScratchMode()
        self.image_mode = FromImageMode()
        self.howto_mode = HowToMode()
        self.citation_mode = CitationMode()
        # One list, used for the stack order, the nav buttons, the project
        # file and the preview wiring — so adding a tab cannot leave one of
        # them out of step with the others.
        for page in (self.splice_mode, self.rebalance_mode, self.recolor_mode,
                     self.discretize_mode, self.image_mode, self.scratch_mode,
                     self.howto_mode, self.citation_mode):
            self.stack.addWidget(page)
            keep_wrapped_labels_whole(page)
        # In a scroll area, so a short window (Colormap Studio inside
        # Plot Studio) scrolls the tab rather than squeezing it.
        self.stack_scroll = QScrollArea()
        self.stack_scroll.setWidgetResizable(True)
        self.stack_scroll.setFrameShape(QFrame.NoFrame)
        self.stack_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.stack_scroll.setWidget(self.stack)
        body.addWidget(self.stack_scroll, 1)
        self._fit_stack_to_page()

        outer.addLayout(body, 1)

        self.preview_panel = PreviewPanel()
        outer.addWidget(self.preview_panel)

        # The discrete boxes follow the data values' levels (one box per band)
        # until their number is changed by hand.
        self._boxes_follow = True
        self._boxes_setting = False
        self._levels_seen = None
        self.preview_panel.boxes_slider.valueChanged.connect(self._boxes_changed)
        values.NOTIFY.changed.connect(self._follow_levels)
        self.preview_panel.match_switch.toggled.connect(self._on_match_switch)
        # Each tab's own Match levels (beside its box count), and its box count
        # changed by hand turning them all off.
        for page, slider in ((self.discretize_mode, "n_slider"),
                             (self.scratch_mode, "boxes_slider"),
                             (self.rebalance_mode, "levels_slider")):
            switch = getattr(page, "match_switch", None)
            if switch is not None:
                switch.toggled.connect(self._on_match_switch)
            if getattr(page, slider, None) is not None:
                getattr(page, slider).valueChanged.connect(self._boxes_changed)
        # (The chip lives in the preview dock's header: PreviewPanel makes it.)
        self.value_chip = self.preview_panel.value_chip
        self.value_chip.imported.connect(self._on_import)
        self.value_chip.message.connect(self._say)
        values.NOTIFY.changed.connect(self._show_match)
        self._show_match()

        self.setCentralWidget(central)

        # nav wiring
        for index, btn in enumerate(self._nav_buttons()):
            btn.toggled.connect(
                lambda checked, i=index, b=btn: checked and self._switch_page(i, b))

        # Tagged with the page each signal comes from. A tab that isn't on
        # screen can still emit — changing N makes the splice tab resample
        # wherever you are — and an untagged connection would let it paint
        # over the preview of the tab you are actually looking at.
        for page in (self.splice_mode, self.rebalance_mode, self.recolor_mode,
                     self.discretize_mode, self.scratch_mode, self.image_mode):
            page.colormapChanged.connect(self._colors_changed_from(page))
        self.image_mode.sendTo.connect(self._from_image_to)
        self.image_mode.message.connect(self._say)
        self.splice_mode.historyChanged.connect(self._update_history_actions)

        # Every building tab publishes its colors to cmap_utils' studio
        # registry, whether or not it is on screen — the connection above is
        # deliberately filtered to the visible page, and this one deliberately
        # is not. From there they are colormaps like any other, which is how
        # each tab can use the others' work through its ordinary Source
        # dropdown rather than through an import path of its own.
        for key, page in self._tab_pages():
            page.colormapChanged.connect(self._publish_tab_colors(key))
        # Plot Studio's layers read the whole project from here when they take
        # a tab's colormap from the Source "Colormap Studio" (cmap_utils).
        cu.set_project_reader(self._project_data)
        # The discrete PNG entry names the box count it will use, so you know
        # what you are about to get before the file dialog opens.
        self.preview_panel.boxes_slider.valueChanged.connect(
            lambda _v: self._update_export_labels())
        self._update_export_labels()

        self.preview_panel.resolutionChanged.connect(self.splice_mode.set_resolution)

        # The modes build (and emit) their first colormap inside __init__, which
        # happens before the connections above exist — so that first emission is
        # dropped and the preview would sit on its placeholder gray. Ask every
        # mode to broadcast again now that we are listening: the visible one to
        # seed the preview, the rest so every tab's "This project" list is
        # live from the first click rather than after you visit each tab.
        for _key, page in self._tab_pages():
            emit = getattr(page, "emit_current", None)
            if callable(emit):
                emit()
        self._sync_preview_to_page()

    def _publish_tab_colors(self, key: str):
        """Put one tab's colormap into the registry the others read from."""
        def _changed(colors: List[str]):
            cu.set_studio_colors(key, colors)
        return _changed

    def _sync_preview_to_page(self):
        """Pull the live preview from whichever mode page is currently shown."""
        page = self.stack.currentWidget()

        # N means the same thing on every tab now, so it stays put when you
        # switch. The splice tab samples its own spliced colormap, so it is
        # told the value rather than being read for it.
        self._apply_preview_visibility()
        if page in (self.citation_mode, self.howto_mode):
            self._update_history_actions()
            return

        self.splice_mode.set_resolution(self.preview_panel.resolution())
        self._update_history_actions()

        # The other tabs have been publishing while this one was hidden, so
        # its Source dropdown may be listing a stale set of this project's
        # colormaps, with stale swatches beside them.
        refresh_sources = getattr(page, "refresh_sources", None)
        if callable(refresh_sources):
            refresh_sources()

        emit_current = getattr(page, "emit_current", None)
        if callable(emit_current):
            emit_current()

    def _nav_buttons(self) -> List[NavButton]:
        """The sidebar buttons, in the same order as the pages they show."""
        return [self.nav_splice, self.nav_rebalance, self.nav_recolor, self.nav_discretize,
                self.nav_image, self.nav_scratch, self.nav_howto, self.nav_cite]

    def _fit_stack_to_page(self):
        """Size the stack by the tab on show alone. A QStackedWidget is as tall
        as its tallest page, so one long tab (Splice with many rows) would make
        every other tab scroll too; pages set to Ignored are left out of that."""
        current = self.stack.currentWidget()
        for i in range(self.stack.count()):
            page = self.stack.widget(i)
            # Heights only: the widest tab still sets the window's width, so
            # switching tabs never makes the window jump sideways.
            page.setSizePolicy(QSizePolicy.Preferred,
                               QSizePolicy.Preferred if page is current
                               else QSizePolicy.Ignored)
        self.stack.updateGeometry()

    def _switch_page(self, index: int, active_btn: NavButton):
        self.stack.setCurrentIndex(index)
        self._fit_stack_to_page()
        for btn in self._nav_buttons():
            if btn is not active_btn:
                btn.setChecked(False)
        # Keep the preview showing the colormap the visible tab is building.
        self._sync_preview_to_page()

    def _colors_changed_from(self, page):
        """Only the visible tab drives the preview."""
        def _changed(colors: List[str]):
            if self.stack.currentWidget() is page:
                self._on_colors_changed(colors)
                # Anything the tab wants pointed at on the dock's rulers —
                # splice seams, rebalance points. Tabs that have nothing to
                # add simply do not define it.
                marks = getattr(page, "preview_marks", lambda: [])()
                self.preview_panel.set_marks(marks)
        return _changed

    def _on_colors_changed(self, colors: List[str]):
        self.current_colors = colors
        self.preview_panel.set_colors(colors)

    def _undo(self):
        """Ctrl+Z / toolbar Undo — hand off to the visible tab if it can undo."""
        page = self.stack.currentWidget()
        if getattr(page, "can_undo", lambda: False)():
            page.undo_remove()
        self._update_history_actions()

    def _redo(self):
        """Ctrl+Shift+Z / toolbar Redo — the exact inverse of _undo."""
        page = self.stack.currentWidget()
        if getattr(page, "can_redo", lambda: False)():
            page.redo_remove()
        self._update_history_actions()

    def _update_export_labels(self):
        """Keep the discrete-PNG entries showing the live box count."""
        n = self.preview_panel.n_boxes()
        self.png_disc_action.setText(f"PNG swatch — discrete ({n} levels)…")

    def _update_history_actions(self):
        """Gate Undo/Redo on what the visible tab can actually do.

        Only the splice tab has a history, so on the other two both are off
        rather than present-but-inert — which is what made Redo look broken.
        """
        # The toolbar is built before the stack, so look the stack up without
        # hasattr: a QWidget answers to any attribute name.
        stack = self.__dict__.get("stack")
        page = stack.currentWidget() if stack is not None else None
        can_undo = bool(getattr(page, "can_undo", lambda: False)())
        can_redo = bool(getattr(page, "can_redo", lambda: False)())
        undo_name = getattr(page, "undo_label", lambda: "")()
        redo_name = getattr(page, "redo_label", lambda: "")()

        # (The toolbar's are actions, with a tooltip; the window's shortcuts
        # are QShortcuts, which have none.)
        for action in (self.undo_action, getattr(self, "menu_undo_action", None)):
            if action is not None:
                action.setEnabled(can_undo)
                if isinstance(action, QAction):
                    action.setToolTip(
                        f"Bring back “{undo_name}”" if can_undo
                        else "Nothing to undo on this tab"
                    )
        for action in (self.redo_action, getattr(self, "menu_redo_action", None)):
            if action is not None:
                action.setEnabled(can_redo)
                if isinstance(action, QAction):
                    action.setToolTip(
                        f"Remove “{redo_name}” again" if can_redo
                        else "Nothing to redo on this tab"
                    )

    def _toggle_preview_dock(self, checked: bool):
        self._preview_wanted = bool(checked)
        self._apply_preview_visibility()

    def _apply_preview_visibility(self):
        """Honour the View menu, but never show the dock on a page that
        doesn't build a colormap — an idle preview of whatever tab you were
        on last is just a stale picture.

        """
        has_preview = self.stack.currentWidget() not in (self.citation_mode,
                                                         self.howto_mode)
        self.preview_panel.setVisible(self._preview_wanted and has_preview)

    # -- file actions -------------------------------------------------------
    def colormap_name(self) -> str:
        return self.name_edit.text().strip() or "my_cmap"

    def _require_colors(self) -> bool:
        if not self.current_colors or len(self.current_colors) < 2:
            QMessageBox.information(
                self, "Nothing to export",
                "Build a colormap first — this tab doesn't have two colors yet."
            )
            return False
        return True

    def _new_colormap(self):
        """Reset the visible tab to its starting state."""
        page = self.stack.currentWidget()
        reset = getattr(page, "reset", None)
        if not callable(reset):
            return
        if not confirm(
            self, "New colormap",
            "Reset this tab to its starting state?\n\nThe colors you have "
            "built here will be lost, and this can't be undone.",
        ):
            return
        reset()
        self.name_edit.setText("my_colormap")
        self._sync_preview_to_page()

    # -- save / open -------------------------------------------------------
    # Save and Export answer different questions. Save writes the *project*:
    # every tab's working state, so you can reopen it and carry on editing —
    # the splice recipe, not just the colors it produced. Export writes the
    # *result* for use elsewhere: a Python snippet or a PNG, neither of which
    # can be opened back into the app. Before this, Save wrote most of a
    # project but Open read only the flat color list, which is what made the
    # two look redundant.
    PROJECT_VERSION = 4

    #: Which page each key means, in sidebar order. Version 3 writes the tab
    #: by *name* rather than by index, because inserting Rebalance in the
    #: middle shifted every index below it — a stored 3 used to mean "How to
    #: cite" and would now mean "From scratch". A name cannot drift like that,
    #: so adding a tab in future costs nothing — which is exactly what
    #: version 4 did when "colorbar" went in ahead of "cite".
    #: "colorbar" is retired but still listed: a project saved while that tab
    #: existed names it, and dropping the key would silently land such a file
    #: on Splice. Reading one now puts you on From scratch instead, which is
    #: the nearest tab that exists, and its stored state is ignored.
    TAB_KEYS = ("splice", "rebalance", "recolor", "discretize", "image", "scratch", "howto",
                "cite")
    RETIRED_TAB_KEYS = {"colorbar": "scratch"}
    #: The order version-2 files were written in, for reading them back.
    V2_TAB_KEYS = ("splice", "discretize", "scratch", "cite")

    def _tab_pages(self):
        """The editable pages by project key (everything but How to cite)."""
        return (("splice", self.splice_mode),
                ("rebalance", self.rebalance_mode),
                ("recolor", self.recolor_mode),
                ("discretize", self.discretize_mode),
                ("image", self.image_mode),
                ("scratch", self.scratch_mode))

    def _project_data(self) -> dict:
        return {
            "format": "colormap-studio",
            "version": self.PROJECT_VERSION,
            "name": self.colormap_name(),
            "tab": self.TAB_KEYS[self.stack.currentIndex()],
            "n_levels": self.preview_panel.n_boxes(),
            "resolution": self.preview_panel.resolution(),
            # The colors of the visible tab, so other tools (and version-1
            # readers) still find something useful at the top level.
            "colors": list(self.current_colors),
            "tabs": {key: page.project_state() for key, page in self._tab_pages()},
            "vision": self.preview_panel.vision_state(),
            # Data values (the Scale bar) and imported color tables' colormaps.
            "values": values.SCALE.to_dict(),
            "imported": cu.imported_colormaps(),
            "boxes_follow": bool(getattr(self, "_boxes_follow", True)),
        }

    def load_extras(self, data: dict):
        """A project's data values and imported colormaps, before its tabs
        (a Rebalance tab may start from an imported colormap)."""
        imported = data.get("imported")
        if isinstance(imported, dict):
            for name, colors in imported.items():
                if isinstance(colors, list) and len(colors) >= 2:
                    cu.set_imported(str(name), [str(c) for c in colors])
        self._boxes_follow = bool(data.get("boxes_follow", True))
        self._levels_seen = None
        if "values" in data:
            values.SCALE.load(data.get("values"))
            values.changed()

    # -- data values and imported color tables ----------------------------------
    def _say(self, text: str):
        try:
            self.statusBar().showMessage(text, 8000)
        except Exception:                      # noqa: BLE001 - no status bar
            QMessageBox.information(self, "Colormap Studio", text)

    def _on_import(self, table, name: str):
        """A color table read (value_bar.py): its colormap kept with this
        project's ("Imported: name"), the scale set to its values, and a tab
        to work on it opened: Discretize for flat bands (one box each), else
        Rebalance (its colors where the table puts them, to move further)."""
        from esdtools.core import color_tables as CT
        label = cu.set_imported(name, CT.sample(table, cu.REBALANCE_N))
        self._boxes_follow = True              # (a new start: boxes as its bands)
        if table.banded:
            values.SCALE.set_by_band(table.values, origin="import")
            bands = CT.band_colors(table)
            self._boxes_setting = True
            try:
                self.discretize_mode.load_colors(bands)
            finally:
                self._boxes_setting = False
            self._boxes_to_levels(len(bands))
            self.nav_discretize.setChecked(True)
            where = f"{len(bands)} boxes on the Discretize tab"
        else:
            values.SCALE.set_linear(table.vmin, table.vmax, table.values, origin="import")
            self.rebalance_mode.use_source(cu.STUDIO_SOURCE, label)
            self.nav_rebalance.setChecked(True)
            where = "the Rebalance tab (and every tab's This project list)"
        values.changed()
        if self.name_edit.text().strip() in ("", "my_colormap"):
            self.name_edit.setText(cu._safe_var_name(name) or "my_colormap")
        notes = f" ({'; '.join(table.notes)})" if table.notes else ""
        self._say(f"Imported {name}: {len(table.values)} values from "
                  f"{values.SCALE.fmt(table.vmin)} to {values.SCALE.fmt(table.vmax)}, "
                  f"on {where}{notes}")
        self._sync_preview_to_page()

    def _from_image_to(self, where: str, colors: List[str]):
        """From image's Edit in ...: its colormap on that tab (Discretize: as
        boxes, as many as it has bands, or BOXES_MAX of it; Rebalance: its
        "From image tab", from the This project list)."""
        if where == "discretize":
            self.discretize_mode.load_colors(colors)
            self.nav_discretize.setChecked(True)
        else:
            cu.set_studio_colors("image", colors)
            self.rebalance_mode.use_source(cu.STUDIO_SOURCE, cu.STUDIO_NAMES["image"])
            self.nav_rebalance.setChecked(True)
        self._sync_preview_to_page()

    def _boxes_changed(self, _n: int):
        """The preview's box count changed by hand: it stops following the levels."""
        if not self._boxes_setting:
            self._boxes_follow = False
            self._show_match()

    def _bands(self) -> int:
        """Bands between the scale's levels (0: none known)."""
        s = values.SCALE
        if not s.active():
            return 0
        levels = [v for v in s.levels if s.vmin <= v <= s.vmax]
        return len(levels) - 1 if len(levels) >= 3 else 0

    def _on_match_switch(self, on: bool):
        """Match levels: one box per band (on), or the boxes left as they are."""
        self._boxes_follow = bool(on)
        if on and self._bands():
            self._boxes_to_levels(self._bands())
        self._show_match()

    def _show_match(self):
        """The Match levels switch: on while the boxes follow the levels, off
        (greyed) with no levels to match."""
        dock = getattr(self, "preview_panel", None)
        if dock is None or not hasattr(dock, "match_switch"):
            return
        n = self._bands()
        for holder in (dock, getattr(self, "discretize_mode", None),
                       getattr(self, "scratch_mode", None), getattr(self, "rebalance_mode", None)):
            switch = getattr(holder, "match_switch", None)
            label = getattr(holder, "match_label", None)
            if switch is None or label is None:
                continue
            # Discretize and From scratch hold BOXES_MAX boxes at most: with
            # more bands they can't match, and say so (in the warning color).
            over = holder in (getattr(self, "discretize_mode", None),
                              getattr(self, "scratch_mode", None)) and n > BOXES_MAX
            if getattr(label, "base_qss", None) is None:
                label.base_qss = label.styleSheet()       # (its own look, kept)
            switch.set_checked_silent(bool(n) and self._boxes_follow and not over)
            switch.setEnabled(bool(n) and not over)
            label.setEnabled(bool(n))
            if over:
                label.setText(f"{n} levels: {BOXES_MAX} boxes at most here")
                label.setStyleSheet(f"font-size: {PREVIEW_FS - 1}px; color: {vision.WARNING};"
                                    " font-weight: 600;")
                label.setToolTip(
                    f"The plot has {n} bands between its levels, and this tab holds "
                    f"{BOXES_MAX} boxes at most, so its boxes can't match them. The live "
                    f"preview, Rebalance and the exports use all {n}; or set fewer levels "
                    "on the Plot page to edit them box by box here.")
            else:
                label.setText(f"Match levels ({n})" if n else "Match levels")
                label.setStyleSheet(label.base_qss)
                label.setToolTip("")

    def _follow_levels(self):
        """New levels (from the plot, an import, typed): as many boxes as
        bands, in the preview, on Discretize and on Rebalance's bands, unless
        the box count was changed by hand since."""
        s = values.SCALE
        levels = [v for v in s.levels if s.vmin <= v <= s.vmax] if s.active() else []
        key = tuple(levels)
        if key == self._levels_seen:
            return
        self._levels_seen = key
        if len(levels) < 3:
            return
        if not self._boxes_follow:
            self._say(f"{len(levels) - 1} bands between the levels; the boxes keep the "
                      "number you set (Match levels puts one per band)")
            return
        self._boxes_to_levels(len(levels) - 1)
        self._show_match()
        if len(levels) - 1 > BOXES_MAX:
            self._say(f"{len(levels) - 1} bands between the levels: the preview and Rebalance "
                      f"follow them; Discretize and From scratch hold {BOXES_MAX} boxes at most")

    def _boxes_to_levels(self, n: int):
        """n boxes: the discrete preview, Discretize's and From scratch's boxes,
        and Rebalance's bands."""
        self._boxes_setting = True
        try:
            # (Discretize and From scratch hold BOXES_MAX boxes at most: with
            # more bands they keep theirs, and say so: _show_match.)
            box_tabs = [getattr(self.discretize_mode, "n_slider", None),
                        getattr(getattr(self, "scratch_mode", None), "boxes_slider", None)]
            sliders = [(self.preview_panel.boxes_slider, LEVELS_MAX),
                       (getattr(self.rebalance_mode, "levels_slider", None), LEVELS_MAX)] + \
                [(slider, BOXES_MAX) for slider in box_tabs]
            for slider, most in sliders:
                if slider is not None and BOXES_MIN <= n <= most:
                    slider.setValue(n)
        finally:
            self._boxes_setting = False

    def _save_project(self):
        """Write a .json project — every tab's state, reopenable for editing."""
        if not self._require_colors():
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Save project", f"{cu._safe_var_name(self.colormap_name())}.json",
            "Colormap Studio project (*.json)")
        if not path:
            return
        try:
            with open(path, "w") as f:
                json.dump(self._project_data(), f, indent=2)
        except OSError as exc:
            QMessageBox.warning(self, "Could not save", str(exc))
            return
        QMessageBox.information(
            self, "Saved",
            f"Saved the project to {path}\n\n"
            "Reopen it with Open to carry on editing. To use the "
            "colormap in code or as an image, use Export."
        )

    def _open_project(self):
        """Restore a saved project: every tab, on the tab you left off on."""
        path, _ = QFileDialog.getOpenFileName(
            self, "Open project", "", "Colormap Studio project (*.json);;All files (*)")
        if not path:
            return
        try:
            with open(path) as f:
                data = json.load(f)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Could not open", str(exc))
            return
        if not isinstance(data, dict):
            QMessageBox.warning(self, "Could not open",
                                "That file doesn't contain a colormap.")
            return

        tabs = data.get("tabs")
        colors = [c for c in data.get("colors", []) if isinstance(c, str)]
        if not isinstance(tabs, dict) and len(colors) < 2:
            QMessageBox.warning(self, "Could not open",
                                "That file doesn't contain a colormap.")
            return

        self.name_edit.setText(str(data.get("name", "my_colormap")))
        if "n_levels" in data:
            try:
                self.preview_panel.boxes_slider.setValue(int(data["n_levels"]))
            except (TypeError, ValueError):
                pass
        if "resolution" in data:
            try:
                self.preview_panel.set_resolution(int(data["resolution"]))
            except (TypeError, ValueError):
                pass

        self.preview_panel.load_vision_state(data.get("vision"))
        self.load_extras(data)
        if isinstance(tabs, dict):
            for key, page in self._tab_pages():
                state = tabs.get(key)
                if isinstance(state, dict):
                    # (a project's own box counts: not "changed by hand")
                    self._boxes_setting = True
                    try:
                        page.load_project_state(state)
                    finally:
                        self._boxes_setting = False
            # A Rebalance built on another tab of this project reads it again,
            # now that every tab is loaded.
            self.rebalance_mode.reload_if_from_project()
            self._nav_buttons()[self._tab_index_from(data)].setChecked(True)
        else:
            # A version-1 file holds only the flat color list. Discretize is
            # the tab that edits exactly that, so land there.
            self.discretize_mode.load_colors(colors)
            self.nav_discretize.setChecked(True)
        # Checking a button that is already checked changes nothing, so the
        # preview is pulled from the tab explicitly.
        self._sync_preview_to_page()

    def _tab_index_from(self, data: dict) -> int:
        """Which tab a project file wants to land on.

        Accepts a version-3 name and a version-2 index, and falls back to the
        first tab rather than raising — a project whose tab we cannot place is
        still a project worth opening.
        """
        tab = data.get("tab", 0)
        if isinstance(tab, str) and tab in self.RETIRED_TAB_KEYS:
            tab = self.RETIRED_TAB_KEYS[tab]
        if isinstance(tab, str) and tab in self.TAB_KEYS:
            return self.TAB_KEYS.index(tab)
        if isinstance(tab, int) and 0 <= tab < len(self.V2_TAB_KEYS):
            return self.TAB_KEYS.index(self.V2_TAB_KEYS[tab])
        return 0

    def _export_continuous(self):
        """The full colormap, interpolated between every color."""
        if not self._require_colors():
            return
        name = self.colormap_name()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export continuous colormap", f"{cu._safe_var_name(name)}.py", "Python files (*.py)")
        if not path:
            return
        # Export at the preview's N, so the file matches the bar on screen
        # rather than however many anchors the tab happened to emit.
        colors = self.preview_panel.continuous_colors()
        snippet = cu.export_matplotlib_snippet(colors, name, n=len(colors))
        self._write_text(path, snippet, f"{len(colors)} colors, continuous")

    def _export_discrete(self):
        """N flat levels — the same N as the preview's discrete bar."""
        if not self._require_colors():
            return
        name = self.colormap_name()
        n = self.preview_panel.n_boxes()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export discrete colormap", f"{cu._safe_var_name(name)}_{n}.py", "Python files (*.py)")
        if not path:
            return
        colors = cu.discrete_export_colors(self.current_colors, n)
        self._write_text(path, cu.export_discrete_snippet(colors, name),
                         f"{len(colors)} levels, discrete")

    def _export_png_continuous(self):
        """A smooth swatch, the colormap as the top preview bar shows it."""
        if not self._require_colors():
            return
        name = self.colormap_name()
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PNG swatch (continuous)",
            f"{cu._safe_var_name(name)}_swatch_continuous.png", "PNG image (*.png)")
        if not path:
            return
        colors = self.preview_panel.continuous_colors()
        cmap = cu.colormap_from_hex_list(colors, name)
        fig = Figure(figsize=(8, 1.0), dpi=200)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.imshow(np.linspace(0, 1, 512)[None, :], aspect="auto", cmap=cmap)
        ax.set_xticks([]); ax.set_yticks([])
        self._save_figure(fig, path, f"continuous swatch ({len(colors)} colors)")

    def _export_png_discrete(self):
        """N flat bands, matching the preview's discrete bar exactly."""
        if not self._require_colors():
            return
        name = self.colormap_name()
        n = self.preview_panel.n_boxes()
        path, _ = QFileDialog.getSaveFileName(
            self, f"Export PNG swatch (discrete, {n})",
            f"{cu._safe_var_name(name)}_swatch_discrete_{n}.png", "PNG image (*.png)")
        if not path:
            return
        colors = self.preview_panel.discrete_colors()
        fig = Figure(figsize=(8, 1.0), dpi=200)
        ax = fig.add_axes([0, 0, 1, 1])
        # Drawn as N bands rather than resampled through an interpolated
        # colormap, so each band is exactly the color the preview shows.
        for i, hex_color in enumerate(colors):
            ax.axvspan(i, i + 1, color=hex_color, linewidth=0)
        ax.set_xlim(0, len(colors)); ax.set_ylim(0, 1)
        ax.set_xticks([]); ax.set_yticks([])
        for spine in ax.spines.values():
            spine.set_visible(False)
        self._save_figure(fig, path, f"discrete swatch ({n} levels)")

    def _save_figure(self, fig, path: str, summary: str):
        try:
            fig.savefig(path, dpi=200)
        except OSError as exc:
            QMessageBox.warning(self, "Could not export", str(exc))
            return
        QMessageBox.information(self, "Exported", f"Saved {summary} to {path}")

    def _write_text(self, path: str, text: str, summary: str):
        try:
            with open(path, "w") as f:
                f.write(text)
        except OSError as exc:
            QMessageBox.warning(self, "Could not export", str(exc))
            return
        QMessageBox.information(self, "Exported", f"Saved {summary} to {path}")

def main():
    app = QApplication(sys.argv)
    app.setApplicationName("Colormap Studio")
    try:                                       # Ctrl/⌘+Q quits (as every app here)
        from esdtools.ui.shell import install_quit_key
        install_quit_key(app)
    except Exception:                          # noqa: BLE001 - run on its own
        pass
    app.setStyleSheet(APP_QSS)
    app.setFont(QFont("Segoe UI", 10))
    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
