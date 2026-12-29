"""
mode_common.py  (Colormap Studio; part of what was modes.py)

What every mode shares: the sizes and styles, small builders, keys for
boxes (BoxKeysMixin), filling blanks, picking a colormap, a colormap as
chips.
"""
from __future__ import annotations

from itertools import pairwise
import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from esdtools.ui import palette as _palette
from typing import List, Optional
from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox, QDialog, QFrame,
    QSlider, QSizePolicy, QApplication,
)
from PySide6.QtGui import QColor, QBrush, QKeyEvent, QKeySequence, QShortcut
import cmap_utils as cu
from widgets import (
    PercentRuler, ReverseToggle, ColorSwatch, PaletteChip, ghost_qss, CmapComboBox,
    COMBO_POPUP_STYLE, NumberField, link_slider_and_field, picker_names, sync_category_items,
    DISABLED_FG, style_combo_popup, parse_typed_color, LIGHT, selected_colors, card_shadow,
)

# The colors of its surface: dark, or the theme's (Settings > Appearance).
_pal, _hover = _palette.surface()


# A card groups the settings that belong to one colormap, so its edge has to
# be readable as an edge — at 1px in #3A3B42 against a #17181C page it was
# nearly invisible and the three splice cards ran together into one column of
# controls. 2px in a lighter grey reads as a container without shouting; it
# also matches the width of DROP_STYLE below, so a card no longer shifts by a
# pixel when a dragged card hovers over it.
CARD_STYLE = f"""
QFrame#card {{
    background: {_pal('#202126')};
    border: 2px solid {_pal('#4B4C58')};
    border-radius: 10px;
}}
"""
if LIGHT:
    # On the light surface a soft shadow (card_shadow) marks the card, as
    # Plot Studio's cards are marked, with a faint 2px edge (the same
    # width as DROP_STYLE's, so a card doesn't shift when a drag hovers it).
    CARD_STYLE = f"""
QFrame#card {{
    background: {_pal('#202126')};
    border: 2px solid {_pal('#2C2D33')};
    border-radius: 10px;
}}
"""
# --- Shared sizing for every tab -------------------------------------------
# One place to tune text size across all three modes. Controls use vertical
# padding of 0 plus a fixed height so glyphs stay centred and nothing gets
# clipped at the baseline (the old `padding: 10px` + `setFixedHeight(30)`
# combination is what cut the descenders off the Remove button).
UI_FS = 15          # body font size
UI_TITLE_FS = 20    # panel headings
UI_CTRL_H = 36      # uniform height for combos, toggles, buttons and fields
#: Swatch width in every colormap dropdown. Narrower than the 96 it was, to
#: leave room for the longest name in the list — which is now "From scratch
#: tab" rather than a matplotlib name, and was being elided to "From sc…".
CMAP_ICON_W = 72

UI_LABEL = f"color: {_pal('#9C9CA8')}; font-size: {UI_FS}px;"
UI_LABEL_STRONG = f"color: {_pal('#EDEDF2')}; font-size: {UI_FS}px; font-weight: 600;"

UI_COMBO_STYLE = f"""
QComboBox {{
    background: {_pal('#26272E')};
    border: 1px solid {_pal('#3A3B42')};
    border-radius: 8px;
    padding: 0 10px;
    font-size: {UI_FS}px;
    color: {_pal('#EDEDF2')};
}}
QComboBox:hover:enabled {{ border-color: {_pal('#7F77DD')}; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
/* A widget with any stylesheet stops painting its own disabled state, which
   is why a greyed-out Category dropdown still looked live — same trap the
   toolbar's Undo fell into. `:hover` needed the `:enabled` qualifier above
   for the same reason: without it a dead control lit up under the pointer. */
QComboBox:disabled {{
    color: {_pal('#5C5C66')}; background: {_pal('#202127')}; border-color: {_pal('#2C2D33')};
}}
QComboBox::drop-down:disabled {{ width: 0px; }}
""" + COMBO_POPUP_STYLE

# Zero vertical padding + fixed height == vertically centred, unclipped text.
#: Outline buttons. Generated from the same place as the checkable Reverse
#: controls (`widgets.ghost_qss`) so the two cannot drift apart again — that
#: drift is why Reverse used to be a pill on three tabs and a square button on
#: the fourth. It also now carries a `:disabled` rule: a widget with any
#: stylesheet stops painting its own disabled state, so every ghost button the
#: app greys out — Clear cell, Remove point, Delete box — looked identical
#: enabled or not until this was added.
UI_GHOST_BUTTON = ghost_qss("QPushButton", UI_FS)
#: The same, with less padding: for a line of small buttons that has to fit
#: beside From scratch's palette.
UI_GHOST_COMPACT = ghost_qss("QPushButton", UI_FS, pad_x=10)

WEIGHT_MIN, WEIGHT_MAX = 1, 100
#: The Splice weight locks (an open and a closed padlock).
UNLOCKED_GLYPH, LOCKED_GLYPH = "\U0001F513", "\U0001F512"

# Resolution = how many colors the *continuous* colormap is built from, i.e.
# matplotlib's N in LinearSegmentedColormap.from_list(..., N=n). It means the
# same thing on all three tabs: whatever colors a tab produces are the
# anchors, and the continuous colormap is interpolated between them at N.
# 256 is matplotlib's own default for from_list, so an exported colormap
# matches a built-in one unless you deliberately coarsen it.
DEFAULT_RESOLUTION = 256
RESOLUTION_MIN, RESOLUTION_MAX = 2, 1024
#: One-click values beside the field. 256 is the default; 128 is the common
#: choice when you want a visibly banded ramp or a smaller export.
RESOLUTION_PRESETS = (128, 256)

# Number of boxes on the discretize and scratch tabs (and the preview's
# discrete bar).
BOXES_MIN, BOXES_MAX = 2, 32
#: Bands the preview's discrete bar and Rebalance's Levels can have: as many
#: as a plot's levels give (only drawn, nothing to edit box by box, so they
#: are not held to BOXES_MAX).
LEVELS_MAX = 256
#: How many boxes Discretize, From scratch and the preview's discrete bar
#: start with.
BOXES_DEFAULT = 14

#: What a drag does on the discretize tab. Move slides a box to a new
#: position and shifts the rest; Swap exchanges two and disturbs nothing else.
#: What the discretize tab opens on. magma leads the Sequential list now, so
#: the tab that samples a sequential colormap opens on the same one the
#: dropdown would land you on — it used to open on plasma and disagree.
DISCRETIZE_DEFAULT_CMAP = "magma"

#: The two colormaps the splice tab opens with. magma leads the Sequential
#: list, so the top card starts there rather than on viridis — the same
#: reasoning as DISCRETIZE_DEFAULT_CMAP above, so no tab disagrees with its
#: own dropdown about what the obvious sequential colormap is.
SPLICE_DEFAULT_CMAPS = ("magma", "RdBu_r")   # ("_r": the row's Reverse on)

DRAG_MOVE, DRAG_SWAP = "move", "swap"

#: What "clear" does to a box on the discretize tab. Both readings are useful
#: and neither is guessable from the button, which is why it is a visible
#: control rather than a hidden preference — the same reasoning as Drag.
#:   CLEAR_TO_COLORMAP  undo your edit: the box goes back to the shade the
#:                      source colormap has at that position.
#:   CLEAR_TO_BLANK     punch a hole: the box empties, so you can put a color
#:                      in it that the source colormap never contained.
CLEAR_TO_COLORMAP, CLEAR_TO_BLANK = "colormap", "blank"
#: Empty boxes at the ends of the row: the colors that remain stretched over
#: the whole colormap (as Splice does with an end cut off), or the end color
#: held across them.
ENDS_STRETCH, ENDS_HOLD = "stretch", "hold"
ENDS_TIPS = {
    ENDS_STRETCH: "Leave out empty boxes at either end: the colors that remain are spread "
                  "over the whole colormap, each box weighing the same (as Splice does "
                  "when a colormap's end is cut off)",
    ENDS_HOLD: "Keep empty boxes at either end in place: the colormap holds its first "
               "(or last) color across them",
}

UI_EDIT_STYLE = f"""
QLineEdit {{
    background: {_pal('#26272E')};
    border: 1px solid {_pal('#3A3B42')};
    border-radius: 8px;
    padding: 0 8px;
    font-size: {UI_FS}px;
    color: {_pal('#EDEDF2')};
}}
QLineEdit:focus {{ border-color: {_pal('#7F77DD')}; }}
QLineEdit:disabled {{ color: {_pal('#7E7E8A')}; background: {_pal('#202127')}; border-color: {_pal('#2C2D33')}; }}
"""

UI_ADD_BUTTON = f"""
QPushButton {{
    background: transparent;
    color: {_pal('#A9A2EE')};
    border: 1px dashed {_pal('#4A4778')};
    border-radius: 10px;
    padding: 0 22px;
    font-size: {UI_FS}px;
    font-weight: 600;
    text-align: center;
}}
QPushButton:hover {{ background: {_pal('#23222E')}; border-color: {_pal('#7F77DD')}; color: {_hover()}; }}
QPushButton:pressed {{ background: {_pal('#2A2839')}; }}
"""

UI_UNDO_BUTTON = f"""
QPushButton {{
    background: {_pal('#2B2A33')};
    color: {_pal('#D6D6DE')};
    border: 1px solid {_pal('#4A4778')};
    border-radius: 10px;
    padding: 0 20px;
    font-size: {UI_FS}px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {_pal('#35333F')}; border-color: {_pal('#7F77DD')}; color: {_hover()}; }}
QPushButton:pressed {{ background: {_pal('#262530')}; }}
"""

UI_PRIMARY_BUTTON = f"""
QPushButton {{
    background: {_pal('#7F77DD')};
    color: white;
    border: none;
    border-radius: 8px;
    padding: 0 20px;
    font-size: {UI_FS}px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {_pal('#948CE6')}; }}
QPushButton:pressed {{ background: {_pal('#534AB7')}; }}
"""

#: Destructive actions — the ones that throw away a whole tab's worth of work
#: in one click. Outlined rather than filled, so they read as a warning
#: without shouting louder than the primary action next to them; the fill
#: arrives on hover, once the pointer is already on the button and the
#: warning has done its job. The disabled state stays grey: a greyed-out
#: red button looks broken rather than unavailable.
#: Checked against the app background: #E8626A is 5.4:1 on #17181C and
#: 5.1:1 on the cards, clear of the 4.5:1 floor for body text, and the
#: border is 3.1:1, the floor for a UI component's edge.
#: Width floor for the rebalance tab's "Point 2 of 4" label, so the fields
#: beside it do not shuffle sideways as the count changes.
REBALANCE_LABEL_MIN_W = 110

DANGER = _pal("#E8626A")
DANGER_DIM = _pal("#A34A50")
UI_DANGER_BUTTON = f"""
QPushButton {{
    background: transparent;
    color: {DANGER};
    border: 1px solid {DANGER_DIM};
    border-radius: 8px;
    padding: 0 18px;
    font-size: {UI_FS}px;
    font-weight: 600;
}}
QPushButton:hover {{ background: {DANGER}; border-color: {DANGER}; color: {_pal('#1B1B22')}; }}
QPushButton:pressed {{ background: {DANGER_DIM}; border-color: {DANGER_DIM}; color: #FFFFFF; }}
QPushButton:disabled {{ color: {_pal('#5C5C66')}; border-color: {_pal('#2C2D33')}; font-weight: 400; }}
"""

# A two-button segmented choice, narrower than a ghost button because the
# labels are one word and the pair reads as a single control.
UI_SEGMENT_IDLE = f"""
QPushButton {{
    background: transparent;
    color: {_pal('#B8B8C0')};
    border: 1px solid {_pal('#3A3B42')};
    border-radius: 8px;
    padding: 0 12px;
    font-size: {UI_FS}px;
}}
QPushButton:hover {{ border-color: {_pal('#7F77DD')}; color: {_hover()}; }}
"""
_SEL_FILL, _SEL_TEXT, _SEL_EDGE = selected_colors()
UI_SEGMENT_ACTIVE = f"""
QPushButton {{
    background: {_SEL_FILL};
    color: {_SEL_TEXT};
    border: 1px solid {_SEL_EDGE};
    border-radius: 8px;
    padding: 0 12px;
    font-size: {UI_FS}px;
    font-weight: 600;
}}
"""

UI_TITLE = f"font-size: {UI_TITLE_FS}px; font-weight: 600; color: {_pal('#EDEDF2')};"


def _flex_width(widget: QWidget, preferred: int, minimum: int = 110):
    """Cap a control's width without freezing it.

    setFixedWidth() makes a control incompressible, and a row of incompressible
    controls becomes a floor on the whole window's width — the same mechanism
    that let the box row blow the window up. Capping with a maximum lets the
    row give ground when space is tight instead.
    """
    widget.setMaximumWidth(preferred)
    widget.setMinimumWidth(min(minimum, preferred))


def _combo(items: List[str], current: Optional[str] = None,
           width: Optional[int] = None) -> QComboBox:
    box = QComboBox()
    box.addItems(items)
    if current and current in items:
        box.setCurrentIndex(items.index(current))
    box.setFixedHeight(UI_CTRL_H)
    if width:
        _flex_width(box, width)
    box.setStyleSheet(UI_COMBO_STYLE)
    style_combo_popup(box)
    return box


def _source_combo(current: str = cu.MATPLOTLIB_SOURCE, width: int = 150) -> QComboBox:
    """Package picker. Packages that aren't installed are listed but greyed
    out, with the pip command in the tooltip — so you can see what exists
    without the app pretending it's there."""
    box = QComboBox()
    box.setFixedHeight(UI_CTRL_H)
    _flex_width(box, width, 110)
    box.setStyleSheet(UI_COMBO_STYLE)
    style_combo_popup(box)

    for row, key in enumerate(cu.source_keys()):
        source = cu.SOURCE_BY_KEY[key]
        available = cu.source_available(key)
        label = source.label if available else f"{source.label}  (not installed)"
        box.addItem(label, key)
        item = box.model().item(row)
        if item is not None:
            if not available:
                item.setEnabled(False)
                # Belt and braces: the stylesheet dims :disabled rows, and this
                # sets the colour on the item itself in case a platform style
                # ignores that rule.
                item.setForeground(QBrush(QColor(DISABLED_FG)))
                item.setToolTip(f"{source.note}\n\nInstall with:  {cu.source_install_hint(key)}")
            else:
                n = len(cu.source_colormap_names(key))
                item.setToolTip(f"{source.note}\n\n{n} colormaps")

    index = box.findData(current)
    box.setCurrentIndex(index if index >= 0 else 0)
    return box


def _selected_source(box: QComboBox) -> str:
    """The source key behind the current entry (the label carries a suffix)."""
    data = box.currentData()
    return data if data else cu.MATPLOTLIB_SOURCE


def _field_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(UI_LABEL)
    return label


def _stretch_words(factor: float) -> str:
    """Say what a stretch multiplier means, in words and in the number.

    The multiplier alone is ambiguous at a glance — 0.6 could be read as a
    position — and "wider"/"narrower" alone throws away the amount. Both, so
    the sentence reads as English and still carries the figure.
    """
    if abs(factor - 1.0) < 0.005:
        return "unchanged"
    if factor > 1.0:
        return f"{factor:.2f}\u00D7 wider"
    return f"{factor:.2f}\u00D7 narrower"


def add_default_menu(widget, text: str, reset) -> None:
    """Right-click on `widget` (a slider): a menu with `text` ("Back to 0%"),
    which calls reset()."""
    def show(pos):
        from PySide6.QtWidgets import QMenu
        menu = QMenu(widget)
        menu.addAction(text).triggered.connect(lambda _c=False: reset())
        try:
            menu.exec(widget.mapToGlobal(pos))
        except Exception:                      # noqa: BLE001 - (no window system)
            pass
    widget.setContextMenuPolicy(Qt.CustomContextMenu)
    widget.customContextMenuRequested.connect(show)
    widget.default_menu = (text, reset)       # (for the tests)


def _add_match_switch(page, row, slider=None) -> None:
    """"Match levels" beside a tab's box count: one box per band between the
    plot's levels (main.py keeps every tab's switch, and the preview's, in
    step). Kept on the page as match_switch and match_label."""
    from widgets import PillSwitch
    page.match_switch = PillSwitch(False, "One box per band between the levels (data "
                                          "values): 25 levels in Plot Studio give 25 "
                                          "boxes. Changing the number by hand turns it off.")
    page.match_label = _field_label("Match levels")
    # To the left of the count (its label, slider and field at the row's end).
    try:
        at = max(0, int(row.indexOf(slider)) - 1)
    except (TypeError, ValueError):            # (a stand-in Qt)
        row.addWidget(page.match_switch)
        row.addWidget(page.match_label)
        return
    row.insertWidget(at, page.match_label)
    row.insertWidget(at, page.match_switch)
    row.insertSpacing(at + 2, 14)


def _add_percent_switch(page, row, before=None) -> None:
    """"Rulers: data values ◯ %" on a tab: the rulers under the bars
    the tab is working on read in percent along the colormap (the levels
    still marked) instead of in data values. The same setting as the live
    preview's switch, a click on a ruler, and the Values pop-up's: all stay
    in step (values.NOTIFY). Greyed while there are no data values. Kept on
    the page as percent_switch and percent_label."""
    import values as _values
    from widgets import PillSwitch, RULER_TIP, RULER_WORDS, SideLabel, style_sides
    page.percent_switch = PillSwitch(False, RULER_TIP)
    # Both sides said: "Rulers: data values ◯ %", the side it is on lit.
    page.percent_values_label = SideLabel(RULER_WORDS[0], page.percent_switch, False)
    page.percent_label = SideLabel(RULER_WORDS[1], page.percent_switch, True)
    for label in (page.percent_values_label, page.percent_label):
        label.setToolTip(RULER_TIP)

    def on_toggled(on: bool):
        _values.SCALE.rulers_percent = bool(on)
        _values.changed()

    def show():
        s = _values.SCALE
        try:
            page.percent_switch.set_checked_silent(bool(s.rulers_percent))
            page.percent_switch.setEnabled(s.active())
            page.percent_values_label.setEnabled(s.active())
            page.percent_label.setEnabled(s.active())
            style_sides(page.percent_values_label, page.percent_label,
                        bool(s.rulers_percent) or not s.active(), s.active(), UI_FS)
        except RuntimeError:                   # (deleted)
            pass

    page.percent_switch.toggled.connect(on_toggled)
    _values.NOTIFY.changed.connect(show)
    show()
    # Where the row has room (not beside Match levels: that row was full,
    # and the switch made the tab wider than the window): at the row's end,
    # or just before `before` (Rebalance: before Reset).
    at = -1
    if before is not None:
        try:
            at = int(row.indexOf(before))
        except (TypeError, ValueError):        # (a stand-in Qt)
            at = -1
    if at < 0:
        row.addSpacing(14)
        row.addWidget(page.percent_values_label)
        row.addWidget(page.percent_switch)
        row.addWidget(page.percent_label)
        return
    row.insertSpacing(at, 18)
    row.insertWidget(at, page.percent_label)
    row.insertWidget(at, page.percent_switch)
    row.insertWidget(at, page.percent_values_label)


def _title_row(title: str, text: str) -> QHBoxLayout:
    """A tab's title with what it does beside it, on one line (wrapping only
    when the window is too narrow): every word shown, at the usual size, and
    a row less to scroll past."""
    row = QHBoxLayout()
    row.setSpacing(16)
    row.addWidget(_title_label(title), 0, Qt.AlignVCenter)
    words = QLabel(text)
    words.setStyleSheet(UI_LABEL)
    words.setWordWrap(True)
    words.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Preferred)
    row.addWidget(words, 1, Qt.AlignVCenter)
    return row


def _title_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setStyleSheet(UI_TITLE)
    return label


def _ghost_button(text: str, slot=None, width: Optional[int] = None) -> QPushButton:
    """Outline button sized so its text can never clip."""
    btn = QPushButton(text)
    btn.setStyleSheet(UI_GHOST_BUTTON)
    btn.setFixedHeight(UI_CTRL_H)
    btn.setCursor(Qt.PointingHandCursor)
    if width:
        btn.setMinimumWidth(width)
    if slot:
        btn.clicked.connect(slot)
    return btn


class BoxKeysMixin:
    """Selection, keyboard navigation and range editing for a row of boxes.

    Shared by the two tabs that show an editable row so they behave
    identically. The host supplies the box count, a rebuild, and what
    "clear" means for one of its boxes.

    A selection is always a *contiguous range*, because the row represents a
    colormap from one end to the other: a scattered set of boxes is not a
    thing you can reason about as a gradient, whereas "boxes 3 to 7" is. Shift
    -click and Shift+arrow both extend from the anchor — the box you last
    picked without Shift — so the range grows and shrinks from a fixed end,
    the way it does in a list or a spreadsheet.

    Left/Right step one box and stop at the ends rather than wrapping; in a
    row that runs from one end of a colormap to the other, wrapping would be
    a jump across the whole gradient. Home/End go to the ends.
    """

    #: Keys handled here, for the tests and for anyone wondering what is bound.
    NAV_KEYS = ("Left", "Right", "Home", "End", "Backspace", "Delete", "Escape")

    # -- the host provides these ------------------------------------------
    def box_count(self) -> int:
        raise NotImplementedError

    def clear_box(self, index: int):
        """Clear one box's color. Called once per box in the selection."""
        raise NotImplementedError

    def set_box_color(self, index: int, hex_color: str):
        """Put a color in one box. Called once per box in the selection."""
        raise NotImplementedError

    def refresh_after_selection(self, select: Optional[int] = None):
        """Rebuild the row from scratch. For edits that changed the colors."""
        raise NotImplementedError

    def refresh_selection_only(self):
        """Re-draw which boxes look selected, WITHOUT rebuilding the row.

        Selecting must never destroy the swatches. A drag begins with a mouse
        press, and a press is also what selects a box — so a rebuild here
        deletes the very widget Qt is about to send the move events to, and
        no drag can ever start. That is not a hypothetical: routing clicks
        through here is exactly what broke drag-and-drop on both tabs.
        """
        raise NotImplementedError

    # -- selection state ---------------------------------------------------
    def init_selection(self):
        #: Locked boxes (Interpolate's anchors), one flag per box.
        self.box_locks: List[bool] = []
        self.selected_index: Optional[int] = None
        #: Where a Shift-extended range starts. Set by every plain click.
        self.anchor_index: Optional[int] = None
        #: Every selected box, sorted. Always contains selected_index.
        self.selection: List[int] = []

    def selected_boxes(self) -> List[int]:
        """The selection, clamped to boxes that actually exist."""
        n = self.box_count()
        live = [i for i in self.selection if 0 <= i < n]
        if live:
            return live
        return [self.selected_index] if (
            self.selected_index is not None and 0 <= self.selected_index < n) else []


    def set_selection(self, indices, current: Optional[int] = None,
                      anchor: Optional[int] = None):
        """Replace the selection outright. `current` is the active box."""
        n = self.box_count()
        live = sorted({i for i in indices if 0 <= i < n})
        self.selection = live
        if current is not None and current in live:
            self.selected_index = current
        else:
            self.selected_index = live[-1] if live else None
        if anchor is not None:
            self.anchor_index = anchor
        elif self.anchor_index is None or self.anchor_index >= n:
            self.anchor_index = self.selected_index

    def select_box(self, index: int, extend: bool = False):
        """Select one box, or extend the range from the anchor to it."""
        n = self.box_count()
        if not (0 <= index < n):
            return
        if extend and self.anchor_index is not None and 0 <= self.anchor_index < n:
            lo, hi = sorted((self.anchor_index, index))
            self.set_selection(range(lo, hi + 1), current=index)
        else:
            self.set_selection([index], current=index, anchor=index)
        # Selection only: the colors did not change, and rebuilding would
        # destroy the swatch the user is pressing on.
        self.refresh_selection_only()

    def flip_selection(self, last: int):
        """Mirror the selection when the row is flipped end to end.

        The selection names positions, so it has to travel with the colors it
        was on — otherwise reversing silently leaves you holding different
        boxes. Both tabs reverse, so both need this; it lives here so they
        cannot drift apart.
        """
        boxes = self.selected_boxes()
        if not boxes:
            return None
        current = last - self.selected_index if self.selected_index is not None else None
        anchor = last - self.anchor_index if self.anchor_index is not None else None
        self.set_selection([last - i for i in boxes], current=current, anchor=anchor)
        return current

    def clear_selection(self):
        self.selection = []
        self.selected_index = None
        self.anchor_index = None

    # -- keyboard ----------------------------------------------------------
    def move_selection(self, step: int, extend: bool = False) -> bool:
        """Step the selection; returns False if it had nowhere to go."""
        n = self.box_count()
        if n <= 0:
            return False
        current = self.selected_index
        if current is None:
            # Nothing selected yet: the first arrow press lands on an end, so
            # both directions start you somewhere sensible.
            self.select_box(0 if step > 0 else n - 1)
            return True
        target = max(0, min(n - 1, current + step))
        if target == current:
            return False
        self.select_box(target, extend=extend)
        return True

    def select_edge(self, last: bool, extend: bool = False) -> bool:
        n = self.box_count()
        if n <= 0:
            return False
        self.select_box(n - 1 if last else 0, extend=extend)
        return True


    def handle_box_key(self, key, extend: bool = False) -> bool:
        """True when the key was ours, so the caller can stop propagating."""
        if key == Qt.Key_Left:
            return self.move_selection(-1, extend)
        if key == Qt.Key_Right:
            return self.move_selection(1, extend)
        if key == Qt.Key_Home:
            return self.select_edge(False, extend)
        if key == Qt.Key_End:
            return self.select_edge(True, extend)
        if key in (Qt.Key_Backspace, Qt.Key_Delete):
            if not self.selected_boxes():
                return False
            self.clear_selected_boxes()
            return True
        if key == Qt.Key_Escape:
            if not self.selected_boxes():
                return False
            self.set_selection([])
            self.refresh_selection_only()
            return True
        return False

    def keyPressEvent(self, event: QKeyEvent):
        # Only reached when the page itself has focus: a focused QLineEdit
        # consumes arrows and Backspace for text editing, which is right.
        extend = bool(event.modifiers() & Qt.ShiftModifier) \
            if hasattr(event, "modifiers") else False
        if self.handle_box_key(event.key(), extend):
            event.accept()
            return
        super().keyPressEvent(event)

    # -- locks: Interpolate's anchors ---------------------------------------
    # A locked box keeps its color when Interpolate runs, and with two or
    # more locked, the boxes between them are blended from them. Locks travel
    # with their boxes: inserting, deleting, moving and reversing keep each
    # lock on its box; anything that recolors the whole row clears them.
    def locks(self) -> List[bool]:
        n = self.box_count()
        locks = list(getattr(self, "box_locks", []))[:n]
        locks += [False] * (n - len(locks))
        self.box_locks = locks
        return locks

    def locked_indices(self) -> List[int]:
        return [i for i, on in enumerate(self.locks()) if on]

    def clear_locks(self):
        self.box_locks = []

    def toggle_lock(self, index: int):
        """Lock or unlock one box (double-click)."""
        locks = self.locks()
        if 0 <= index < len(locks):
            locks[index] = not locks[index]
            self.refresh_after_selection(self.selected_index)

    def toggle_lock_selection(self):
        """The Lock button: lock every selected box, or unlock them all when
        they all are already."""
        boxes = self.selected_boxes()
        if not boxes:
            return
        locks = self.locks()
        lock = not all(locks[i] for i in boxes)
        for i in boxes:
            locks[i] = lock
        self.refresh_after_selection(self.selected_index)

    def unlock_all(self):
        """Unlock every locked box."""
        if not self.locked_indices():
            return
        self.clear_locks()
        self.refresh_after_selection(self.selected_index)

    def is_locked(self, index: int) -> bool:
        locks = self.locks()
        return 0 <= index < len(locks) and locks[index]

    def move_blocked(self, source: int, dest: int, swap: bool) -> bool:
        """A locked box stays where it is: it can't be dragged, swapped with,
        or shifted along by a Move that passes over it."""
        if self.is_locked(source) or self.is_locked(dest):
            return True
        if not swap:
            lo, hi = sorted((source, dest))
            return any(self.is_locked(i) for i in range(lo, hi + 1))
        return False

    def selection_locked(self) -> bool:
        boxes = self.selected_boxes()
        locks = self.locks()
        return bool(boxes) and all(locks[i] for i in boxes)

    def _locks_insert(self, index: int, locked: bool = False):
        locks = self.locks()
        locks.insert(max(0, min(index, len(locks))), locked)

    def _locks_delete(self, indices):
        locks = self.locks()
        for i in sorted(indices, reverse=True):
            if 0 <= i < len(locks):
                del locks[i]

    def _locks_move(self, source: int, dest: int, swap: bool):
        locks = self.locks()
        if not (0 <= source < len(locks) and 0 <= dest < len(locks)):
            return
        if swap:
            locks[source], locks[dest] = locks[dest], locks[source]
        else:
            locks.insert(dest, locks.pop(source))

    def _locks_reverse(self):
        self.box_locks = self.locks()[::-1]

    def _load_locks(self, indices):
        """Locks from a saved project (a list of box indices)."""
        if not indices:
            return
        locks = self.locks()
        for i in indices:
            if isinstance(i, int) and 0 <= i < len(locks):
                locks[i] = True
        self.refresh_after_selection(self.selected_index)

    def interpolate_row(self) -> bool:
        """Interpolate: between locked boxes when two or more colored ones are
        locked (every box between two locks is blended from them, by
        position); otherwise fill the blanks between colors. True when
        anything changed."""
        anchors = [i for i in self.locked_indices() if self.hex_colors[i]]
        if len(anchors) >= 2:
            return fill_between_locks(self.hex_colors, anchors)
        return fill_interior_gaps(self.hex_colors)

    def can_interpolate(self) -> bool:
        anchors = [i for i in self.locked_indices() if self.hex_colors[i]]
        if len(anchors) >= 2:
            return any(b - a > 1 for a, b in pairwise(anchors))
        return bool(interior_gaps(self.hex_colors))

    # -- copy and paste ----------------------------------------------------
    def install_copy_paste(self):
        """Ctrl/Cmd+C copies the selected boxes' colors, Ctrl/Cmd+V pastes —
        anywhere on the tab except in a text field, which keeps its own."""
        for keys, slot in ((QKeySequence.Copy, self.copy_selection),
                           (QKeySequence.Paste, self.paste_into_selection)):
            shortcut = QShortcut(QKeySequence(keys), self)
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(slot)

    def copy_selection(self) -> str:
        """The selected boxes' colors to the clipboard as hex codes, one per
        box in order (blank boxes are left out). Returns what was copied."""
        colors = [c for c in self.selection_colors() if c]
        if not colors:
            return ""
        text = "\n".join(colors)
        clipboard_set_text(text)
        return text

    def paste_into_selection(self, text: Optional[str] = None) -> bool:
        """Colors from the clipboard (hex codes or color names, one per line or
        separated by commas or spaces) into the selection: one color fills
        every selected box; several fill the boxes from the first selected one
        on, one each. Nothing selected, or nothing readable: nothing changes."""
        boxes = self.selected_boxes()
        if not boxes:
            return False
        text = clipboard_text() if text is None else text
        colors = parse_color_list(text)
        if not colors:
            return False
        if len(colors) == 1:
            return self.apply_color_to_selection(colors[0])
        start = boxes[0]
        for k, color in enumerate(colors):
            if start + k >= self.box_count():
                break
            if not self.is_locked(start + k):
                self.set_box_color(start + k, color)
        self.refresh_after_selection(self.selected_index)
        return True

    # -- range edits -------------------------------------------------------
    def _on_box_menu(self, index: int, action):
        """A box's right-click menu: the box itself, or the selection it is
        part of, then the action (Clear color, Delete box)."""
        if index not in self.selected_boxes():
            self.set_selection([index], current=index, anchor=index)
        action()

    def clear_selected_boxes(self):
        """Clear every selected box, then rebuild once."""
        boxes = [i for i in self.selected_boxes() if not self.is_locked(i)]
        if not boxes:
            return                          # locked boxes keep their color
        for index in boxes:
            self.clear_box(index)
        self.refresh_after_selection(self.selected_index)

    def apply_color_to_selection(self, hex_color: str) -> bool:
        """Paint every selected box the same color. False if nothing selected."""
        boxes = self.selected_boxes()
        if not boxes:
            return False
        for index in boxes:
            if not self.is_locked(index):   # locked boxes keep their color
                self.set_box_color(index, hex_color)
        self.refresh_after_selection(self.selected_index)
        return True

    def selection_label(self, total: Optional[int] = None) -> str:
        """'Box 4 of 12' for one, 'Boxes 3-7 (5 of 12)' for a range."""
        boxes = self.selected_boxes()
        total = self.box_count() if total is None else total
        if not boxes:
            return ""
        if len(boxes) == 1:
            return f"Box {boxes[0] + 1} of {total}"
        return (f"Boxes {boxes[0] + 1}\u2013{boxes[-1] + 1} "
                f"({len(boxes)} of {total})")

    def selection_colors(self) -> List[Optional[str]]:
        return [self.hex_colors[i] for i in self.selected_boxes()]

    def common_color(self) -> Optional[str]:
        """The one color the whole selection shares, or None if it varies."""
        colors = self.selection_colors()
        if not colors:
            return None
        first = colors[0]
        return first if all(c == first for c in colors) else None

    # -- shared by both tabs' controls -----------------------------------------
    def set_ends_mode(self, mode: str):
        """Empty boxes at the ends: stretch the colors that remain over the
        whole colormap, or hold the end color across them (ends_row)."""
        self.ends_mode = ENDS_HOLD if mode == ENDS_HOLD else ENDS_STRETCH
        show_ends_mode(self)
        self._emit()

    def set_drag_mode(self, mode: str):
        """Choose what a drag does, and show which is active."""
        self.drag_mode = DRAG_SWAP if mode == DRAG_SWAP else DRAG_MOVE
        for btn, value in ((self.drag_move_btn, DRAG_MOVE),
                           (self.drag_swap_btn, DRAG_SWAP)):
            active = value == self.drag_mode
            btn.setChecked(active)
            btn.setStyleSheet(UI_SEGMENT_ACTIVE if active else UI_SEGMENT_IDLE)

    def _nearest_color(self, start: int, step: int) -> Optional[str]:
        """The first real color at or beyond `start`, walking in `step`: an
        empty box is a hole, so an insert next to one blends with whatever
        lies past it rather than treating "no color" as a color."""
        i = start
        while 0 <= i < len(self.hex_colors):
            if self.hex_colors[i]:
                return self.hex_colors[i]
            i += step
        return None

    def _select_index_factory(self, index: int):
        def _select(_swatch):
            # Shift extends the range from the anchor; a plain click starts a
            # new one there. The tab takes the keyboard, so arrows, Backspace
            # and Ctrl/Cmd+C / V act on the boxes rather than a text field.
            self.setFocus()
            self.select_box(index, extend=selection_modifier_held())
        return _select


class SourceListMixin:
    """The colormap-to-start-from dropdowns (package, category, colormap)
    shared by Rebalance and Discretize. The host supplies source_key,
    source_name, the three combos, _available_names and _on_source_changed."""

    def _populate_sources(self, prefer: Optional[str] = None) -> str:
        names = self._available_names()
        if not names:
            self.source_key = cu.MATPLOTLIB_SOURCE
            names = cu.all_colormap_names()
        keep = prefer if prefer in names else None
        selected = self.source_combo.set_names(names, keep)
        sync_category_items(self.cat_combo, self.source_key)
        return selected

    def refresh_sources(self):
        """Re-read the source list, for when this tab comes back into view.

        The other tabs have been publishing while this one was hidden, so
        both the list of this project's colormaps and the swatches beside
        them may be out of date. Keeps the current selection if it is still
        there. (Discretize's boxes are left alone: they hold your edits, and
        importing again is a thing you ask for, not something that happens
        because you changed tabs.)
        """
        if self.source_key == cu.STUDIO_SOURCE:
            self._populate_sources(prefer=self.source_name)
        self.source_combo.refresh_studio_icons()

    def _on_package_changed(self, _index: int):
        key = _selected_source(self.package_combo)
        if key == self.source_key:
            return
        self.source_key = key
        selected = self._populate_sources(prefer=self.source_name)
        if selected and selected != self.source_name:
            self._on_source_changed(selected)


def clipboard_set_text(text: str):
    app = QApplication.instance()
    if app is not None:
        QApplication.clipboard().setText(text)


def clipboard_text() -> str:
    app = QApplication.instance()
    if app is None:
        return ""
    try:
        return str(QApplication.clipboard().text() or "")
    except Exception:                       # noqa: BLE001 - nothing to paste
        return ""


def parse_color_list(text: str) -> List[str]:
    """Hex codes or color names from pasted text: the whole text as one
    color name first ("light red"), else split on new lines, commas,
    semicolons and spaces. What can't be read is skipped."""
    text = (text or "").strip()
    if not text:
        return []
    whole = parse_typed_color(text)
    if whole:
        return [whole]
    import re as _re
    parts = [p for p in _re.split(r"[\n,;\t]+", text) if p.strip()]
    out: List[str] = []
    for part in parts:
        color = parse_typed_color(part)
        if color:
            out.append(color)
        else:
            out.extend(c for c in (parse_typed_color(w) for w in part.split()) if c)
    return out


def selection_modifier_held() -> bool:
    """True while Shift is down, for click handlers that want to extend.

    Read from the application rather than threaded through the click signal:
    a ColorSwatch emits itself and nothing else, and every caller here wants
    the same answer at the same moment.
    """
    app = QApplication.instance()
    if app is None:
        return False
    return bool(app.keyboardModifiers() & Qt.ShiftModifier)


def segment_pair(a_text: str, b_text: str, a_tip: str = "", b_tip: str = ""):
    """Two checkable buttons that read as one control.

    The pattern was written out by hand on three tabs before this existed,
    with slightly different numbers each time. One generator, so a segmented
    control looks the same wherever it appears.
    """
    out = []
    for text, tip in ((a_text, a_tip), (b_text, b_tip)):
        btn = QPushButton(text)
        btn.setCheckable(True)
        btn.setFixedHeight(UI_CTRL_H)
        btn.setCursor(Qt.PointingHandCursor)
        if tip:
            btn.setToolTip(tip)
        out.append(btn)
    return out


def style_segment(buttons, active_index: int):
    """Light the active half of a segmented pair and dim the rest."""
    for i, btn in enumerate(buttons):
        on = i == active_index
        btn.setChecked(on)
        btn.setStyleSheet(UI_SEGMENT_ACTIVE if on else UI_SEGMENT_IDLE)


def _danger_button(text: str, slot=None, width: Optional[int] = None) -> QPushButton:
    """Same shape as a ghost button, in the destructive colour.

    For actions that throw away a whole tab's work in one click — the ones
    worth hesitating over.
    """
    btn = _ghost_button(text, slot, width)
    btn.setStyleSheet(UI_DANGER_BUTTON)
    return btn


def _primary_button(text: str, slot=None) -> QPushButton:
    btn = QPushButton(text)
    btn.setStyleSheet(UI_PRIMARY_BUTTON)
    btn.setFixedHeight(UI_CTRL_H)
    btn.setCursor(Qt.PointingHandCursor)
    if slot:
        btn.clicked.connect(slot)
    return btn


def _number_field(value: int, lo: int, hi: int, suffix: str = "",
                  width: int = 64, tooltip: str = "") -> NumberField:
    field = NumberField(value, lo, hi, suffix=suffix, width=width)
    field.setFixedHeight(UI_CTRL_H - 4)
    field.setStyleSheet(UI_EDIT_STYLE)
    if tooltip:
        field.setToolTip(tooltip)
    return field


# ---------------------------------------------------------------------------
# Shared: filling blanks, picking a colormap, a colormap as chips
# ---------------------------------------------------------------------------
def interior_gaps(colors: List[Optional[str]]) -> List[int]:
    """Indices of the empty boxes that have a colored box on both sides —
    the ones Interpolate can fill."""
    filled = [i for i, c in enumerate(colors) if c]
    if len(filled) < 2:
        return []
    return [i for i in range(filled[0] + 1, filled[-1]) if not colors[i]]


def fill_interior_gaps(colors: List[Optional[str]]) -> bool:
    """Fill those boxes in place, each with a blend of the nearest colors
    either side by position. True when anything changed."""
    filled = [(i, c) for i, c in enumerate(colors) if c]
    changed = False
    for (i1, c1), (i2, c2) in pairwise(filled):
        span = i2 - i1
        for k in range(1, span):
            colors[i1 + k] = cu.interpolate_hex(c1, c2, k / span)
            changed = True
    return changed


def fill_between_locks(colors: List[Optional[str]], anchors: List[int]) -> bool:
    """Blend every box between two consecutive anchors (indices of colored,
    locked boxes) from their colors, by position, in place. Boxes before the
    first anchor and after the last are left alone. True when anything
    changed."""
    anchors = sorted(i for i in anchors if 0 <= i < len(colors) and colors[i])
    changed = False
    for a, b in pairwise(anchors):
        span = b - a
        for k in range(1, span):
            blended = cu.interpolate_hex(colors[a], colors[b], k / span)
            if colors[a + k] != blended:
                colors[a + k] = blended
                changed = True
    return changed


def ends_row(owner) -> QHBoxLayout:
    """"Empty ends:  Stretch the colors | Hold the end color" under a row of
    boxes (Discretize, From scratch): what the colormap does with empty boxes
    at its ends. Sets owner.ends_mode, owner.ends_stretch_btn and
    owner.ends_hold_btn; owner.set_ends_mode switches them."""
    row = QHBoxLayout()
    row.setContentsMargins(0, 4, 0, 0)
    row.setSpacing(8)
    row.addWidget(_field_label("Empty ends"))
    owner.ends_stretch_btn = QPushButton("Stretch the colors")
    owner.ends_hold_btn = QPushButton("Hold the end color")
    for btn, mode in ((owner.ends_stretch_btn, ENDS_STRETCH), (owner.ends_hold_btn, ENDS_HOLD)):
        btn.setCheckable(True)
        btn.setFixedHeight(UI_CTRL_H - 4)
        btn.setCursor(Qt.PointingHandCursor)
        btn.setToolTip(ENDS_TIPS[mode])
        btn.clicked.connect(lambda _c=False, m=mode: owner.set_ends_mode(m))
        row.addWidget(btn)
    row.addStretch()
    owner.ends_mode = ENDS_STRETCH
    return row


def show_ends_mode(owner) -> None:
    for btn, value in ((owner.ends_stretch_btn, ENDS_STRETCH), (owner.ends_hold_btn, ENDS_HOLD)):
        active = value == owner.ends_mode
        btn.setChecked(active)
        btn.setStyleSheet(UI_SEGMENT_ACTIVE if active else UI_SEGMENT_IDLE)


class CmapPicker:
    """The Package / Category / Colormap dropdowns every tab picks a colormap
    with, as one unit: the widgets are its attributes, for the caller to lay
    out, and `on_change(name)` hears about a new pick. `exclude` is the tab's
    own studio key, so a tab is never offered itself."""

    def __init__(self, on_change=None, exclude: Optional[str] = None,
                 current: str = DISCRETIZE_DEFAULT_CMAP):
        self.on_change = on_change
        self.exclude = exclude
        self.source_key = cu.MATPLOTLIB_SOURCE
        self.name = current
        self.package_combo = _source_combo(self.source_key, width=145)
        self.package_combo.setToolTip(
            "Which package the colormaps come from. Packages you don't have "
            "installed are greyed out.")
        self.cat_combo = _combo(cu.category_names(), cu.category_of(current), width=170)
        self.source_combo = CmapComboBox(icon_width=CMAP_ICON_W, icon_height=14)
        self.source_combo.setFixedHeight(UI_CTRL_H)
        _flex_width(self.source_combo, 240, 150)
        self.source_combo.setStyleSheet(UI_COMBO_STYLE)
        self.package_combo.currentIndexChanged.connect(self._on_package)
        self.cat_combo.currentTextChanged.connect(lambda _c: self._repopulate())
        self.source_combo.currentIndexChanged.connect(
            lambda _i: self._on_name(self.source_combo.currentText()))
        self._populate(current)

    def _populate(self, prefer: Optional[str] = None) -> str:
        names = picker_names(self.cat_combo, self.source_key, exclude=self.exclude)
        if not names:
            self.source_key = cu.MATPLOTLIB_SOURCE
            names = cu.all_colormap_names()
        keep = prefer if prefer in names else None
        blocked = self.source_combo.blockSignals(True)
        selected = self.source_combo.set_names(names, keep)
        self.source_combo.blockSignals(blocked)
        sync_category_items(self.cat_combo, self.source_key)
        if isinstance(selected, str) and selected:
            self.name = selected
        return self.name

    def _repopulate(self):
        before = self.name
        self._populate(prefer=before)
        if self.name != before and self.on_change:
            self.on_change(self.name)

    def _on_package(self, _index: int):
        key = _selected_source(self.package_combo)
        if key == self.source_key:
            return
        self.source_key = key
        self._repopulate()

    def _on_name(self, name: str):
        if not name or name == self.name:
            return
        self.name = name
        if self.on_change:
            self.on_change(name)

    def refresh(self):
        """Re-read the lists (another tab published a colormap meanwhile)."""
        if self.source_key == cu.STUDIO_SOURCE:
            self._populate(prefer=self.name)
        self.source_combo.refresh_studio_icons()

    def set_reversed(self, on: bool):
        self.source_combo.set_reversed(on)


#: The destructive buttons stack at the right of the tools card, one under
#: another, the same width so they read as one column.
DANGER_COLUMN_W = 140
INTERPOLATE_TIP = ("With two or more boxes locked (\U0001F512, or double-click a box): "
                   "blend every box between two locked ones from their colors. "
                   "Otherwise: fill each blank box with a blend of the nearest colored "
                   "boxes on either side (blanks at an end have one side, and stay).")
#: The Lock button: it names what a click will do to the selection.
LOCK_LABEL, UNLOCK_LABEL = "\U0001F512 Lock", "\U0001F513 Unlock"
UNLOCK_ALL_LABEL = "Unlock all"
UNLOCK_ALL_TIP = "Unlock every locked box (greyed out when none is locked)"
LOCK_TIP = ("Lock the selected boxes (or double-click a box). A locked box keeps its "
            "color, framed in amber with a padlock; with two or more locked, "
            "Interpolate blends every box between them from their colors. Click "
            "again (or double-click) to unlock.")


def _danger_column(*buttons):
    for b in buttons:
        b.setMinimumWidth(DANGER_COLUMN_W)


def light_button(button, on: bool):
    """Fill a ghost button with the accent while what it opened is open."""
    if button is None:
        return
    try:
        button.setStyleSheet(ghost_qss("QPushButton", UI_FS, checked=bool(on)))
        button._lit = bool(on)
    except RuntimeError:
        pass                                # the button is gone


class button_lit:
    """`with button_lit(btn):` — the button is lit for as long as the block
    runs (a modal window it opened)."""

    def __init__(self, button):
        self.button = button

    def __enter__(self):
        light_button(self.button, True)
        return self.button

    def __exit__(self, *exc):
        light_button(self.button, False)
        return False


#: How many chips the Colormap colors window cuts a colormap into.
CHIPS_DEFAULT, CHIPS_MIN, CHIPS_MAX = 14, 2, 32
#: The window's width. The chips share one row, as tall as From scratch's
#: boxes whatever their number, and as wide as the row allows.
CHIPS_DIALOG_W = 1100
CHIP_MIN_SIZE = 12


class ColormapChipsDialog(QDialog):
    """A colormap cut into a row of chips, to take single colors from. Stays
    open beside the window: each chip clicked (or dragged onto a box) is used
    straight away, so a run of colors can be taken one after another."""

    colorChosen = Signal(str)
    #: Shown (True) or hidden (False): the button that opened it lights up.
    shownChanged = Signal(bool)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Colormap colors")
        self.setModal(False)
        self.setMinimumWidth(CHIPS_DIALOG_W)
        self.reversed_ = False
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)
        hint = QLabel("Pick a colormap and how many boxes to cut it into, then click "
                      "a chip to use it (or drag it onto a box).")
        hint.setStyleSheet(UI_LABEL)
        hint.setWordWrap(True)
        layout.addWidget(hint)

        # Laid out as Discretize: Package, Category and Colormap at the left
        # and Reverse at the far right; under them the Boxes slider, right.
        self.picker = CmapPicker(on_change=lambda _n: self._rebuild())
        row = self.picker_row = QHBoxLayout()
        row.setSpacing(8)
        row.addWidget(_field_label("Package"))
        row.addWidget(self.picker.package_combo)
        row.addSpacing(6)
        row.addWidget(_field_label("Category"))
        row.addWidget(self.picker.cat_combo)
        row.addSpacing(6)
        row.addWidget(_field_label("Colormap"))
        row.addWidget(self.picker.source_combo)
        row.addStretch()
        self.reverse_toggle = ReverseToggle(height=UI_CTRL_H, font_size=UI_FS)
        self.reverse_toggle.toggledState.connect(self._on_reverse)
        row.addWidget(self.reverse_toggle)
        layout.addLayout(row)

        row = self.count_row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        row.addWidget(_field_label("Boxes"))
        self.count_slider = QSlider(Qt.Horizontal)
        self.count_slider.setRange(CHIPS_MIN, CHIPS_MAX)
        self.count_slider.setValue(CHIPS_DEFAULT)
        _flex_width(self.count_slider, 130, 80)
        row.addWidget(self.count_slider)
        self.count_field = _number_field(
            CHIPS_DEFAULT, CHIPS_MIN, CHIPS_MAX, width=60,
            tooltip=f"How many boxes to cut the colormap into ({CHIPS_MIN}\u2013"
                    f"{CHIPS_MAX}), evenly from end to end \u2014 type one and press Enter")
        row.addWidget(self.count_field)
        layout.addLayout(row)

        # The colors in a card with their ruler, as Discretize's boxes are: one
        # row from end to end, the same height and the same gaps.
        self.grid_frame = QFrame()
        self.grid_frame.setObjectName("card")
        self.grid_frame.setStyleSheet(CARD_STYLE)
        card_shadow(self.grid_frame)
        grid_outer = QVBoxLayout(self.grid_frame)
        grid_outer.setContentsMargins(12, 12, 12, 10)
        grid_outer.setSpacing(4)
        self.chip_row = QHBoxLayout()
        self.chip_row.setContentsMargins(0, 0, 0, 0)
        self.chip_row.setSpacing(2)
        grid_outer.addLayout(self.chip_row)
        self.ruler = PercentRuler()
        self.ruler.show_midpoint(True)
        self.ruler.setToolTip(
            "Distance from the left-hand end of the colormap: labelled every 10% "
            "(20% when narrow), with half-steps between. The caret marks the midpoint.")
        grid_outer.addWidget(self.ruler)
        layout.addWidget(self.grid_frame)
        layout.addStretch()
        footer = QHBoxLayout()
        footer.addStretch()
        close = _ghost_button("Close", self.close)
        footer.addWidget(close)
        layout.addLayout(footer)
        link_slider_and_field(self.count_slider, self.count_field,
                              lambda _v: self._rebuild())
        self.chips: List[PaletteChip] = []
        self._rebuild()

    def showEvent(self, event):
        super().showEvent(event)
        self.shownChanged.emit(True)

    def hideEvent(self, event):
        super().hideEvent(event)
        self.shownChanged.emit(False)

    def _on_reverse(self, on: bool):
        self.reversed_ = bool(on)
        self.picker.set_reversed(self.reversed_)
        self._rebuild()

    def count(self) -> int:
        return max(CHIPS_MIN, min(CHIPS_MAX, int(self.count_slider.value() or CHIPS_DEFAULT)))

    def colors(self) -> List[str]:
        try:
            return cu.discretize_colormap(self.picker.name, self.count(), self.reversed_)
        except Exception:                      # noqa: BLE001 - nothing to show
            return []

    def _rebuild(self):
        while self.chip_row.count():
            item = self.chip_row.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        self.chips = []
        for i, color in enumerate(self.colors()):
            chip = PaletteChip(color, size=CHIP_MIN_SIZE, height=ColorSwatch.HEIGHT,
                               name=f"{self.picker.name} {i + 1}")
            chip.clicked.connect(self.colorChosen.emit)
            self.chip_row.addWidget(chip)
            self.chips.append(chip)

    def refresh(self):
        self.picker.refresh()


def open_colormap_chips(page, use, button=None) -> "ColormapChipsDialog":
    """Show `page`'s Colormap colors window (one per tab, kept between uses),
    with each chip clicked going to `use(color)`; `button` stays lit while
    the window is open."""
    dlg = getattr(page, "_cmap_chips_dialog", None)
    if dlg is None:
        dlg = ColormapChipsDialog(page)
        dlg.colorChosen.connect(use)
        dlg.shownChanged.connect(lambda on: light_button(button, on))
        page._cmap_chips_dialog = dlg
    light_button(button, True)
    dlg.refresh()
    dlg.show()
    dlg.raise_()
    dlg.activateWindow()
    return dlg
