"""
studio_theme.py

The Studio look (cards, ghost buttons, segmented rows, sliders, fields) that
the Plot page, Projection Studio and Colormap Studio all use: sizes and
styles defined once, its colors those of the interface theme (Settings >
Appearance, see palette.py). Projection Studio's own theme.py is this module.

The colors are named after the Studios' original violet-on-charcoal design
(BG, CARD, ACCENT, ...); each comes from the theme through _tok / _pal.
"""
from __future__ import annotations

from esdtools.ui.palette import chevron as _chevron
from esdtools.ui.palette import hover_text as _hover
from esdtools.ui.palette import studio_color as _pal
from esdtools.ui.palette import studio_token as _tok

CHEVRON = _chevron()

# -- palette ------------------------------------------------------------------
BG = _tok("BG", "#17181C")
CARD = _tok("CARD", "#202126")
FIELD = _tok("FIELD", "#26272E")
BORDER = _tok("BORDER", "#3A3B42")
BORDER_OFF = _tok("BORDER_OFF", "#2C2D33")
TEXT = _tok("TEXT", "#EDEDF2")
TEXT_SOFT = _tok("TEXT_SOFT", "#D6D6DE")
MUTED = _tok("MUTED", "#9C9CA8")
FAINT = _tok("FAINT", "#5C5C66")
ACCENT = _tok("ACCENT", "#7F77DD")
ACCENT_DARK = _tok("ACCENT_DARK", "#534AB7")
#: The ring round a chosen button: a deeper (or, on a dark page, lighter) shade.
ACCENT_RING = _tok("ACCENT_RING", "#B6B1F0")
ACCENT_LIGHT = _tok("ACCENT_LIGHT", "#A9A2EE")
ACCENT_HOVER = _tok("ACCENT_HOVER", "#948CE6")
PRESSED = _tok("PRESSED", "#26272E")
DANGER = _tok("DANGER", "#E8626A")
DANGER_DIM = _tok("DANGER_DIM", "#A34A50")
SUCCESS = _tok("SUCCESS", "#4DC48B")
WARNING = _tok("WARNING", "#E1A43C")

# A card's heading band: steel blue (a light, slightly grey blue, navy
# words), from the theme's card and accent; the Plot page's own (a white
# card, the blue accent) exactly as chosen. Tokens of their own, so a theme
# can set them: the band, it on hover (where it folds), the line under it,
# the heading's words.


def _band():
    try:
        from esdtools.ui import colors as cl
        from esdtools.ui.theme import mix
        if CARD.upper() == "#FFFFFF" and ACCENT.upper() == "#2563EB":
            return "#DCE6F6", "#CFDCF2", "#C3D2EC", "#17305E"
        if cl.is_light(CARD):
            band = mix(mix(CARD, ACCENT, 0.16), TEXT, 0.03)
            return (band, mix(band, ACCENT, 0.08), mix(band, TEXT, 0.08),
                    mix(TEXT, ACCENT, 0.25))
        band = mix(CARD, ACCENT, 0.18)          # (a dark page: the accent, deeper)
        return band, mix(band, ACCENT, 0.1), mix(band, "#000000", 0.25), TEXT
    except Exception:                          # noqa: BLE001 - (not hex colors)
        return CARD, CARD, BORDER, TEXT


_B = _band()
CARD_HEAD = _tok("CARD_HEAD", _B[0])
CARD_HEAD_HOVER = _tok("CARD_HEAD_HOVER", _B[1])
CARD_HEAD_LINE = _tok("CARD_HEAD_LINE", _B[2])
CARD_HEAD_TEXT = _tok("CARD_HEAD_TEXT", _B[3])

# -- sizing -------------------------------------------------------------------
UI_FS = 15          # body text
UI_SMALL_FS = 13    # hints
#: Every button's words (chips, ghost and settings buttons, segments) at
#: one size; smaller only where they wouldn't fit (controls.fit_text).
BUTTON_FS = UI_FS
BUTTON_MIN_FS = 12
UI_TITLE_FS = 20    # panel headings
UI_CTRL_H = 36      # combos, buttons, fields
GHOST_RADIUS = 8
GHOST_PAD_X = 18
#: Every drop-down's arrow, here and in the window's own style (ui/theme.py):
#: one size, one shape (the chevron of ui/icons), everywhere.
ARROW_PX = 16

LABEL = f"color: {MUTED}; font-size: {UI_FS}px;"
LABEL_SMALL = f"color: {MUTED}; font-size: {UI_SMALL_FS}px;"
LABEL_STRONG = f"color: {TEXT}; font-size: {UI_FS}px; font-weight: 600;"
TITLE = f"color: {TEXT}; font-size: {UI_TITLE_FS}px; font-weight: 600;"
SECTION = (f"color: {MUTED}; font-size: 12px; font-weight: 600; "
           "letter-spacing: 1px;")
#: A card's own heading, on its band (Card): the text color, bold.
CARD_TITLE = (f"color: {CARD_HEAD_TEXT}; font-size: 12.5px; font-weight: 700; "
              "letter-spacing: 1px; background: transparent;")


def card_head_qss(folded: bool = False, foldable: bool = False) -> str:
    """A card's heading band (QFrame#cardHead): the wash over the card's top,
    a line under it; folded, the band is the whole card (all four corners
    round, no line). Where it folds, deeper on hover."""
    radius = ("border-radius: 9px;" if folded else
              "border-top-left-radius: 9px; border-top-right-radius: 9px; "
              "border-bottom-left-radius: 0; border-bottom-right-radius: 0;")
    line = ("border: none;" if folded else
            f"border: none; border-bottom: 1px solid {CARD_HEAD_LINE};")
    hover = (f"QFrame#cardHead:hover {{ background: {CARD_HEAD_HOVER}; }}" if foldable
             else "")
    return f"QFrame#cardHead {{ background: {CARD_HEAD}; {line} {radius} }}{hover}"


#: The fold arrow's round button on a card's heading band.
FOLD_BTN = 24
FOLD_QSS = (f"QPushButton {{ background: {CARD}; border: 1px solid {CARD_HEAD_LINE}; "
            f"border-radius: {FOLD_BTN // 2}px; padding: 0; }}"
            f"QPushButton:hover {{ background: {CARD_HEAD_HOVER}; border-color: {ACCENT}; }}")


def ghost_qss(selector: str = "QPushButton", font_size: int = UI_FS,
              checked: bool = False, radius: int = GHOST_RADIUS,
              pad_x: int = GHOST_PAD_X) -> str:
    """Outlined button that fills with the accent when it is on.

    `:hover:enabled` rather than `:hover`, because a styled widget no longer
    paints its own disabled state and a bare hover rule lights up buttons
    that cannot be clicked.
    """
    if checked:
        return (
            f"{selector} {{ background: {ACCENT}; color: white;"
            f" border: 1px solid {ACCENT_RING}; border-radius: {radius}px;"
            f" padding: 0 {pad_x}px; font-size: {font_size}px; }}"
            f"{selector}:hover:enabled {{ background: {ACCENT_DARK};"
            f" border-color: {ACCENT_RING}; }}"
            f"{selector}:disabled {{ background: {BORDER_OFF};"
            f" color: {FAINT}; border-color: {BORDER_OFF}; }}"
        )
    return (
        f"{selector} {{ background: transparent; color: {TEXT_SOFT};"
        f" border: 1px solid {BORDER}; border-radius: {radius}px;"
        f" padding: 0 {pad_x}px; font-size: {font_size}px; }}"
        f"{selector}:hover:enabled {{ border-color: {ACCENT}; color: {_hover()}; }}"
        f"{selector}:pressed {{ background: {PRESSED}; }}"
        f"{selector}:disabled {{ color: {FAINT}; border-color: {BORDER_OFF}; }}"
    )


GHOST_BUTTON = ghost_qss()

PRIMARY_BUTTON = f"""
QPushButton {{
    background: {ACCENT}; color: white; border: none; border-radius: 8px;
    padding: 0 20px; font-size: {UI_FS}px; font-weight: 600;
}}
QPushButton:hover:enabled {{ background: {ACCENT_HOVER}; }}
QPushButton:pressed {{ background: {ACCENT_DARK}; }}
QPushButton:disabled {{ background: {BORDER_OFF}; color: {FAINT}; }}
"""

ADD_BUTTON = f"""
QPushButton {{
    background: transparent; color: {ACCENT_LIGHT};
    border: 1px dashed {_pal('#4A4778')}; border-radius: 10px;
    padding: 0 22px; font-size: {UI_FS}px; font-weight: 600;
}}
QPushButton:hover {{ background: {_pal('#23222E')}; border-color: {ACCENT}; color: {_hover()}; }}
QPushButton:pressed {{ background: {_pal('#2A2839')}; }}
"""

DANGER_BUTTON = f"""
QPushButton {{
    background: transparent; color: {DANGER};
    border: 1px solid {DANGER_DIM}; border-radius: 8px;
    padding: 0 12px; font-size: {UI_SMALL_FS}px; font-weight: 600;
}}
QPushButton:hover {{ background: {DANGER}; border-color: {DANGER}; color: {_pal('#1B1B22')}; }}
QPushButton:pressed {{ background: {DANGER_DIM}; border-color: {DANGER_DIM}; color: white; }}
QPushButton:disabled {{ color: {FAINT}; border-color: {BORDER_OFF}; font-weight: 400; }}
"""

#: Appended to an outlined button's own style: the same size and shape, in the
#: danger color, for buttons that reset, clear or delete (controls.danger_style).
DANGER_OUTLINE = (
    f"QPushButton {{ color: {DANGER}; border: 1px solid {DANGER_DIM}; }}"
    f"QPushButton:hover:enabled {{ background: {DANGER}; border-color: {DANGER};"
    f" color: {_pal('#1B1B22')}; }}"
    f"QPushButton:pressed {{ background: {DANGER_DIM}; border-color: {DANGER_DIM};"
    f" color: white; }}"
    f"QPushButton:disabled {{ color: {FAINT}; border-color: {BORDER_OFF}; }}"
)

SEGMENT_IDLE = f"""
QPushButton {{
    background: transparent; color: {_pal('#B8B8C0')};
    border: 1px solid {BORDER}; border-radius: 8px;
    padding: 0 12px; font-size: {UI_FS}px;
}}
QPushButton:hover:enabled {{ border-color: {ACCENT}; color: {_hover()}; }}
QPushButton:disabled {{ color: {FAINT}; border-color: {BORDER_OFF}; }}
"""
SEGMENT_ACTIVE = f"""
QPushButton {{
    background: {ACCENT}; color: white;
    border: 1px solid {ACCENT_RING}; border-radius: 8px;
    padding: 0 12px; font-size: {UI_FS}px; font-weight: 600;
}}
QPushButton:disabled {{ background: {BORDER_OFF}; color: {FAINT}; border-color: {BORDER_OFF}; }}
"""

# Round floating buttons that sit on the map.
MAP_BUTTON = f"""
QPushButton {{
    background: {_pal('rgba(32, 33, 38,')} 225); color: {TEXT_SOFT};
    border: 1px solid {BORDER}; border-radius: 10px;
    font-size: 18px; font-weight: 600; padding: 0;
}}
QPushButton:hover {{ border-color: {ACCENT}; color: {_hover()}; background: {_pal('rgba(38, 39, 46,')} 240); }}
QPushButton:pressed {{ background: {ACCENT_DARK}; }}
QPushButton:checked {{ background: {ACCENT}; border-color: {ACCENT_RING}; color: white; }}
"""

MAP_PILL = f"""
QLabel {{
    background: {_pal('rgba(23, 24, 28,')} 215); color: {MUTED};
    border: 1px solid {BORDER}; border-radius: 10px;
    padding: 5px 10px; font-size: {UI_SMALL_FS}px;
}}
"""

COMBO_POPUP = f"""
QComboBox QAbstractItemView {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 8px;
    outline: none; padding: 4px;
    selection-background-color: {ACCENT}; selection-color: white;
}}
QComboBox QAbstractItemView::item {{ color: {TEXT}; min-height: 26px; padding: 2px 6px; }}
QComboBox QAbstractItemView::item:disabled {{ color: {MUTED}; }}
"""

VIEW_POPUP = f"""
QAbstractItemView {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 8px;
    outline: none; padding: 4px;
    selection-background-color: {ACCENT}; selection-color: white;
}}
QAbstractItemView::item {{ color: {TEXT}; min-height: 26px; padding: 2px 6px; }}
QAbstractItemView::item:disabled {{ color: {MUTED}; }}
"""

COMBO = f"""
QComboBox {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 0 10px; font-size: {UI_FS}px; color: {TEXT};
}}
QComboBox:hover {{ border-color: {ACCENT}; }}
QComboBox:disabled {{ color: {FAINT}; border-color: {BORDER_OFF}; }}
QComboBox::drop-down {{ border: none; width: 30px; }}
QComboBox::down-arrow {{ image: url("{CHEVRON}"); width: {ARROW_PX}px; height: {ARROW_PX}px; }}
""" + COMBO_POPUP

DATE_TIME = f"""
QDateEdit, QTimeEdit {{
    background: {FIELD}; color: {TEXT}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 0 8px; font-size: {UI_FS}px; selection-background-color: {ACCENT_DARK};
}}
QDateEdit:hover, QTimeEdit:hover, QDateEdit:focus, QTimeEdit:focus {{ border-color: {ACCENT}; }}
QDateEdit:disabled, QTimeEdit:disabled {{
    color: {FAINT}; background: {_pal('#202127')}; border-color: {BORDER_OFF};
}}
QDateEdit::drop-down {{ border: none; width: 24px; }}
QDateEdit::down-arrow {{ image: url("{CHEVRON}"); width: {ARROW_PX}px; height: {ARROW_PX}px; }}
QCalendarWidget QWidget {{
    background: {CARD}; color: {TEXT}; alternate-background-color: {FIELD};
}}
QCalendarWidget QWidget#qt_calendar_navigationbar {{ background: {FIELD}; }}
QCalendarWidget QToolButton {{
    background: transparent; color: {TEXT}; border: none; border-radius: 6px;
    padding: 4px 8px; font-size: {UI_SMALL_FS + 1}px; font-weight: 600;
}}
QCalendarWidget QToolButton:hover {{ background: {PRESSED}; color: {ACCENT_LIGHT}; }}
QCalendarWidget QMenu {{ background: {FIELD}; color: {TEXT}; }}
QCalendarWidget QSpinBox {{ background: {FIELD}; color: {TEXT}; border: 1px solid {BORDER}; }}
QCalendarWidget QAbstractItemView {{
    background: {CARD}; color: {TEXT}; outline: none;
    selection-background-color: {ACCENT}; selection-color: white;
}}
QCalendarWidget QAbstractItemView:disabled {{ color: {FAINT}; }}
"""

EDIT = f"""
QLineEdit {{
    background: {FIELD}; border: 1px solid {BORDER}; border-radius: 8px;
    padding: 0 8px; font-size: {UI_FS}px; color: {TEXT};
}}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QLineEdit:disabled {{ color: {_pal('#7E7E8A')}; background: {_pal('#202127')}; border-color: {BORDER_OFF}; }}
"""

LIST = f"""
QListWidget {{
    background: {FIELD}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 4px; font-size: {UI_SMALL_FS + 1}px; outline: none;
}}
QListWidget:focus {{ border-color: {ACCENT}; }}
QListWidget::item {{ padding: 3px 6px; border-radius: 5px; }}
QListWidget::item:hover {{ background: {_pal('#2E2F37')}; }}
QListWidget::item:selected {{ background: {ACCENT_DARK}; color: white; }}
QListWidget:disabled {{ color: {FAINT}; border-color: {BORDER_OFF}; }}
"""

CARD_STYLE = f"""
QFrame#card {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px;
}}
"""

PIN_CARD = f"""
QFrame#pin {{
    background: {CARD}; border: 1px solid {BORDER}; border-radius: 10px;
}}
QFrame#pin:hover {{ border-color: {ACCENT}; }}
QFrame#pin[active="true"] {{ border: 1px solid {ACCENT}; background: {_pal('#25243A')}; }}
"""

# The code on the theme's field color (light on a light theme, with its
# dark text; not a fixed near-black, which left dark text unreadable).
CODE_VIEW = f"""
QPlainTextEdit {{
    background: {FIELD}; color: {TEXT}; border: 1px solid {BORDER};
    border-radius: 10px; padding: 10px;
    font-family: "SF Mono", "Menlo", "JetBrains Mono", "Consolas", monospace;
    font-size: 13px; selection-background-color: {ACCENT_DARK};
}}
"""

#: Window-wide rules: background, scrollbars, sliders, tooltips, dialogs.
APP = f"""
QMainWindow, QDialog {{ background: {BG}; }}
QWidget {{ color: {TEXT}; }}
QWidget#page, QWidget#sidebar, QWidget#pins {{ background: {BG}; }}
QScrollArea {{ background: transparent; border: none; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QToolTip {{
    background: {FIELD}; color: {TEXT}; border: 1px solid {BORDER};
    padding: 6px 8px; border-radius: 6px; font-size: {UI_SMALL_FS}px;
}}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {_pal('#34353D')}; border-radius: 3px; min-height: 30px; }}
QScrollBar::handle:vertical:hover {{ background: {ACCENT_DARK}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ height: 0; width: 0; }}
QScrollBar::add-page, QScrollBar::sub-page {{ background: none; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {_pal('#34353D')}; border-radius: 3px; min-width: 30px; }}
QSlider {{ min-height: 22px; background: transparent; }}
QSlider::groove:horizontal {{ height: 4px; background: {BORDER}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {ACCENT}; border-radius: 2px; }}
QSlider::add-page:horizontal {{ background: {BORDER}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: #F5F5F7; border: 1px solid {_pal('#1C1C20')};
    width: 14px; height: 14px; margin: -6px 0; border-radius: 8px;
}}
QSlider::handle:horizontal:hover {{ background: white; border-color: {ACCENT}; }}
QSlider::sub-page:horizontal:disabled {{ background: {BORDER_OFF}; }}
QSlider::handle:horizontal:disabled {{ background: {FAINT}; }}
QStatusBar {{ background: {BG}; color: {MUTED}; font-size: {UI_SMALL_FS}px; }}
QMessageBox QLabel {{ color: {TEXT}; font-size: {UI_FS}px; }}
QMessageBox QPushButton {{
    background: transparent; color: {TEXT_SOFT}; border: 1px solid {BORDER};
    border-radius: 8px; padding: 6px 18px; font-size: {UI_FS}px; min-width: 70px;
}}
QMessageBox QPushButton:hover {{ border-color: {ACCENT}; color: {_hover()}; }}
QSplitter::handle {{ background: {BG}; }}
"""
