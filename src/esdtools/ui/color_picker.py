"""
color_picker.py

The color picker every tool opens: pick a family, then a shade (the same
grids as Colormap Studio), or type a hex code or any color name matplotlib
knows, or click any color on the screen (Pick from screen, ui/screen_picker.py),
or use the system picker. Projection Studio's dialogs import it from
here; Plot Studio opens it through studio.pick_color.
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QColorDialog, QDialog, QHBoxLayout, QLineEdit, QVBoxLayout, QWidget,
)

from esdtools.ui import colors as cl
from esdtools.ui import controls as C
from esdtools.ui import studio_theme as T


#: The window's margins and the gap between its rows.
MARGIN, GAP = 16, 10


def _text_height(lab, width: int, lines_min: int) -> int:
    """The height a wrapped label needs at `width` (at least `lines_min` lines)."""
    from PySide6.QtGui import QFontMetrics
    try:
        lab.ensurePolished()                   # its style sheet's font, not the default
        fm = QFontMetrics(lab.font())
        line = int(fm.lineSpacing())
        need = int(lab.heightForWidth(int(width)))
        return max(need, lines_min * line) + 4
    except Exception:                          # noqa: BLE001 - an estimate
        return lines_min * 20 + 2


def _fixed_height(widget) -> int:
    try:
        h = int(widget.maximumHeight())
        return h if 0 < h < 10000 else int(widget.sizeHint().height())
    except Exception:                          # noqa: BLE001
        return 300


# ---------------------------------------------------------------------------
# Line styles
# ---------------------------------------------------------------------------
class ColorPickerDialog(QDialog):
    """Pick a color from the shade grids, the way Colormap Studio does.

    Nine family buttons; each opens a 5 x 5 block of its tints and shades,
    and clicking a shade picks it. A hex field and the system picker are
    there for colors the grid does not have. The dialog opens on the family
    nearest the current color, with that color ringed if it is in the grid.
    """

    #: Everything in here is fixed-size: one width whatever is open, the same
    #: as Colormap Studio's color grid window (its palette column).
    WIDTH = 250
    MAX_WIDTH = WIDTH
    #: Returned by get_color() when "Use style color" is clicked.
    AUTO = "auto"

    #: Returned by get_color() when the dashed slot (transparent) is clicked:
    #: every grid has it (allow_none, on unless a color can't be transparent).
    NO_FILL = "none"

    def __init__(self, current: Optional[str] = None, title: str = "Choose a color",
                 parent=None, chip: int = 30, allow_auto: bool = False,
                 allow_none: bool = True):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setStyleSheet(T.APP)
        self.setFixedWidth(self.WIDTH)
        self._chosen: Optional[str] = None
        is_none = (current or "").lower() == self.NO_FILL
        current = cl.normalize_hex(current or "") or None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(MARGIN, MARGIN, MARGIN, MARGIN)
        layout.setSpacing(GAP)
        inner_w = self.WIDTH - 2 * MARGIN
        heights: list = []

        def add(widget, height=None, align=None):
            if height is not None:
                widget.setFixedHeight(int(height))
                heights.append(int(height))
            if align is None:
                layout.addWidget(widget)
            else:
                layout.addWidget(widget, 0, align)

        title_label = C.label(title, T.LABEL_STRONG, wrap=True)
        add(title_label, _text_height(title_label, inner_w, 1))
        hint = C.label("Pick a family, then click a shade."
                       + (" The dashed square: transparent." if allow_none else ""),
                       T.LABEL_SMALL, wrap=True)
        add(hint, _text_height(hint, inner_w, 2))

        self.picker = C.ShadeGridPicker(chip=chip, current="none" if is_none else (current or ""),
                                        allow_none=allow_none)
        self.picker.colorChosen.connect(self._choose)
        add(self.picker, None, Qt.AlignHCenter)
        heights.append(_fixed_height(self.picker))

        hex_box = QWidget()
        hex_row = QHBoxLayout(hex_box)
        hex_row.setContentsMargins(0, 0, 0, 0)
        hex_row.setSpacing(6)
        hex_row.addWidget(C.label("Color", T.LABEL_SMALL))
        self.hex_field = QLineEdit(current or "")
        self.hex_field.setPlaceholderText("#3D5A80, teal, xkcd:ultramarine")
        self.hex_field.setToolTip(
            "A hex code (#3D5A80) or any color name Matplotlib knows: CSS names "
            "(teal, lightcoral), Tableau's (tab:blue) and the xkcd survey's "
            "(xkcd:ultramarine, or just 'light red'). Press Enter to use it.")
        self.hex_field.setFixedHeight(30)
        self.hex_field.setStyleSheet(T.EDIT)
        self.hex_field.returnPressed.connect(self._use_hex)
        try:
            from PySide6.QtWidgets import QCompleter
            completer = QCompleter(cl.color_names(), self.hex_field)
            completer.setCaseSensitivity(Qt.CaseInsensitive)
            completer.setFilterMode(Qt.MatchContains)
            completer.setMaxVisibleItems(12)
            self.hex_field.setCompleter(completer)
            # Enter on a name in the list (or the one typed, the list open)
            # uses it, as Enter on a hex code does: the open list took the
            # key, so the box's own Enter never came.
            completer.activated.connect(self._use_name)
            self._completer = completer
            # Enter while the list is open but nothing in it is chosen: the
            # name as typed (the list would only close).
            completer.popup().installEventFilter(self)
        except Exception:                      # noqa: BLE001 - typing still works
            pass
        hex_row.addWidget(self.hex_field, 1)
        use = C.ghost_button("Use", self._use_hex, height=30, pad_x=10)
        use.setStyleSheet(T.ghost_qss(font_size=T.UI_SMALL_FS, pad_x=10))
        hex_row.addWidget(use)
        add(hex_box, 30)
        # What the typed text reads as (with a chip of the color), or what's
        # wrong with it: one place with room for two lines, always there.
        self.hex_note = C.label("", f"color: {T.DANGER}; font-size: 12px;", wrap=True)
        self.hex_match = self.hex_note
        self.hex_note.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        add(self.hex_note, 17 + 2)              # one line: the match, or what's wrong
        self.hex_field.textEdited.connect(self._show_match)

        if allow_auto:
            auto_box = QWidget()
            auto_row = QHBoxLayout(auto_box)
            auto_row.setContentsMargins(0, 0, 0, 0)
            auto = C.ghost_button("Reset to default", lambda: self._choose(self.AUTO),
                                  "Go back to the map style's color",
                                  height=30, pad_x=10)
            auto.setStyleSheet(T.ghost_qss(font_size=T.UI_SMALL_FS, pad_x=10))
            C.danger_style(auto)
            auto_row.addWidget(auto)
            auto_row.addStretch(1)
            add(auto_box, 30)
        foot_box = QWidget()
        footer = QHBoxLayout(foot_box)
        footer.setContentsMargins(0, 0, 0, 0)
        more = C.ghost_button("More colors\u2026", self._system_picker,
                              "Open the system color picker", height=30, pad_x=10)
        more.setStyleSheet(T.ghost_qss(font_size=T.UI_SMALL_FS, pad_x=10))
        footer.addWidget(more)
        footer.addStretch(1)
        self.close_btn = C.primary_button("Close", self.reject, "Close without choosing")
        self.close_btn.setFixedHeight(30)
        footer.addWidget(self.close_btn)
        # An eyedropper: click any color on the screen (ui/screen_picker.py),
        # on a row of its own (the window is narrow).
        pick_box = QWidget()
        pick_row = QHBoxLayout(pick_box)
        pick_row.setContentsMargins(0, 0, 0, 0)
        self.screen_btn = C.ghost_button(
            "Pick from screen", self._screen_pick,
            "Click anywhere on the screen to take that color: its hex code goes in the "
            "Color box (and is copied), ready to Use. Esc cancels. On a Mac, colors "
            "outside Plot Studio need the Screen Recording permission (System "
            "Settings > Privacy & Security).", height=30, pad_x=10)
        self.screen_btn.setStyleSheet(T.ghost_qss(font_size=T.UI_SMALL_FS, pad_x=10))
        pick_row.addWidget(self.screen_btn, 1)
        add(pick_box, 30)
        add(foot_box, 30)
        # One size, whatever is open or typed: nothing in the window moves.
        self.setFixedHeight(2 * MARGIN + sum(heights) + GAP * (len(heights) - 1) + 4)

        # Open on the family the current color already belongs to, or the
        # first family: the grid's place is never an empty gap above the
        # buttons.
        if current:
            self.picker.toggle(cl.nearest_shade_family(current))
        elif self.picker.buttons:
            self.picker.toggle(next(iter(self.picker.buttons)))

    def _choose(self, hex_color: str):
        if hex_color in (self.AUTO, self.NO_FILL):
            self._chosen = hex_color
        else:
            self._chosen = hex_color.upper()
        self.accept()

    def _show_match(self, text: str):
        hit = cl.parse_color(text)
        if hit is None or not text.strip():
            self.hex_note.setText("")
            return
        value, name = hit
        shown = value if name.upper() == value else f"{name}  =  {value}"
        self.hex_note.setText(f'<span style="color:{value}">\u25A0</span>&nbsp; '
                              f'<span style="color:{T.MUTED}">{shown}</span>')

    def eventFilter(self, obj, event):          # noqa: N802 (Qt's name)
        from PySide6.QtCore import QEvent
        completer = getattr(self, "_completer", None)
        if completer is not None and obj is completer.popup() \
                and event.type() == QEvent.KeyPress \
                and event.key() in (Qt.Key_Return, Qt.Key_Enter) \
                and not obj.currentIndex().isValid():
            obj.hide()
            self._use_hex()
            return True
        return super().eventFilter(obj, event)

    def _use_name(self, text: str):
        self.hex_field.setText(str(text))
        self._use_hex()

    def _use_hex(self):
        hit = cl.parse_color(self.hex_field.text())
        if hit is None:
            self.hex_note.setText("Not a color: try #3D5A80 or teal.")
            return
        self._choose(hit[0])

    def _screen_pick(self):
        """Hide this window, let the user click a color on the screen, then
        show its hex code in the Color box (and copy it), ready to Use."""
        from esdtools.ui.screen_picker import pick_screen_color
        # Not hide(): hiding a dialog that is running (exec) ends it, as if
        # Closed, and the color picked then had nowhere to go. See-through
        # instead, out of the photo of the screen, and back after.
        self.setWindowOpacity(0.0)
        try:
            from PySide6.QtWidgets import QApplication
            QApplication.processEvents()
        except Exception:                      # noqa: BLE001
            pass
        try:
            color = pick_screen_color(self)
        finally:
            self.setWindowOpacity(1.0)
            self.raise_()
            self.activateWindow()
        if not color:
            return
        self.hex_field.setText(color)
        self._show_match(color)
        try:                                   # copied too, for pasting elsewhere
            from PySide6.QtWidgets import QApplication
            QApplication.clipboard().setText(color)
        except Exception:                      # noqa: BLE001 - no clipboard: the box has it
            pass

    def _system_picker(self):
        hit = cl.parse_color(self.hex_field.text())
        start = QColor(hit[0] if hit else "#808080")
        color = QColorDialog.getColor(start, self, self.windowTitle())
        if color.isValid():
            self._choose(color.name())

    def chosen(self) -> Optional[str]:
        return self._chosen

    @staticmethod
    def get_color(current: Optional[str] = None, title: str = "Choose a color",
                  parent=None, allow_auto: bool = False,
                  allow_none: bool = True) -> Optional[str]:
        """Run the dialog: '#RRGGBB', AUTO, NO_FILL, or None if cancelled."""
        dlg = ColorPickerDialog(current, title, parent, allow_auto=allow_auto,
                                allow_none=allow_none)
        if dlg.exec() == QDialog.Accepted:
            return dlg.chosen()
        return None
