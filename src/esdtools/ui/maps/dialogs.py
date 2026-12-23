"""
dialogs.py

The export dialog (pick what to export, preview the script, copy or save it),
the "How to cite" dialog, the Line styles & fills, Gridlines & labels, Cities,
Day & night, Shapes, Detail and Downloaded images windows, the color picker,
and the Save figure dialog.
"""
from __future__ import annotations

import copy
import datetime as _dt
import os
import threading
from typing import Any, Dict, List, Optional

from PySide6.QtCore import QObject, QSettings, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QFileDialog, QGridLayout,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)

from esdtools.maps import codegen as cg
from esdtools.ui.maps import controls as C
from esdtools.maps import projections as pj
from esdtools.ui import studio_theme as T
from esdtools.ui.color_picker import ColorPickerDialog  # noqa: F401  (shared)


class ExportDialog(QDialog):
    def __init__(self, current: Dict[str, Any], pins: List[Dict[str, Any]],
                 settings: QSettings, parent=None, prefer_pins: bool = False):
        super().__init__(parent)
        self.setWindowTitle("Export Python code")
        self.setModal(True)
        self.resize(860, 720)
        self.setStyleSheet(T.APP)
        self._current = current
        self._pins = pins
        self._settings = settings
        self._code = ""
        self.saved_path = None

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)
        root.addWidget(C.label("Export Python code", T.TITLE))
        root.addWidget(C.label(
            "A standalone script that redraws exactly what you see. It needs "
            "cartopy and matplotlib, nothing from this app.", wrap=True))

        options = QHBoxLayout()
        options.setSpacing(18)

        col = QVBoxLayout()
        col.setSpacing(6)
        col.addWidget(C.label("What to export", T.SECTION))
        n = len(pins)
        self.source = C.Segmented(
            [("Current view", "current"), (f"Saved views ({n})", "pins")],
            "pins" if (prefer_pins and n) else "current")
        self.source.button_for("pins").setEnabled(bool(n))
        if not n:
            self.source.button_for("pins").setToolTip("Save a view first (⌘/Ctrl+S)")
        self.source.changed.connect(self._refresh)
        col.addWidget(self.source)
        options.addLayout(col, 3)

        col = QVBoxLayout()
        col.setSpacing(6)
        self.layout_label = C.label("Figures", T.SECTION)
        col.addWidget(self.layout_label)
        self.layout_choice = C.Segmented(
            [("One per view", "separate"), ("All on one", "grid")], "separate")
        self.layout_choice.changed.connect(self._refresh)
        col.addWidget(self.layout_choice)
        options.addLayout(col, 3)

        col = QVBoxLayout()
        col.setSpacing(6)
        col.addWidget(C.label("Extras", T.SECTION))
        self.png = C.ToggleChip("Also save PNG",
                                bool(settings.value("export/png", False, type=bool)),
                                tip="Add a savefig() call to the script")
        self.png.toggled.connect(self._refresh)
        col.addWidget(self.png)
        options.addLayout(col, 2)
        root.addLayout(options)

        self.code_view = QPlainTextEdit()
        self.code_view.setReadOnly(True)
        self.code_view.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.code_view.setStyleSheet(T.CODE_VIEW)
        mono = QFont("Menlo")
        mono.setStyleHint(QFont.StyleHint.Monospace)
        mono.setPointSize(12)
        self.code_view.setFont(mono)
        self._hl = C.PythonHighlighter(self.code_view.document())
        root.addWidget(self.code_view, 1)

        footer = QHBoxLayout()
        footer.setSpacing(10)
        self.note = C.label("", T.LABEL_SMALL)
        footer.addWidget(self.note, 1)
        self.copy_btn = C.ghost_button("Copy", self._copy, "Copy the script to the clipboard")
        footer.addWidget(self.copy_btn)
        footer.addWidget(C.ghost_button("Close", self.reject))
        self.save_btn = C.primary_button("Save as .py", self._save)
        self.save_btn.setDefault(True)
        footer.addWidget(self.save_btn)
        root.addLayout(footer)

        self._refresh()

    # ------------------------------------------------------------------
    def _states(self) -> List[Dict[str, Any]]:
        if self.source.value() == "pins" and self._pins:
            return self._pins
        return [self._current]

    def _refresh(self, *_):
        many = self.source.value() == "pins" and len(self._pins) > 1
        self.layout_label.setEnabled(many)
        self.layout_choice.setEnabled(many)
        self._settings.setValue("export/png", self.png.isChecked())
        try:
            self._code = cg.script(self._states(), self.layout_choice.value(),
                                   self.png.isChecked())
            self.save_btn.setEnabled(True)
            self.copy_btn.setEnabled(True)
            lines = self._code.count("\n")
            self.note.setText(f"{lines} lines")
        except Exception as exc:  # noqa: BLE001
            self._code = ""
            self.save_btn.setEnabled(False)
            self.copy_btn.setEnabled(False)
            self.note.setText(f"Can't export: {exc}")
        self.code_view.setPlainText(self._code)

    def _copy(self):
        QGuiApplication.clipboard().setText(self._code)
        self.copy_btn.setText("Copied ✓")
        QTimer.singleShot(1400, lambda: self.copy_btn.setText("Copy"))

    def _default_name(self) -> str:
        states = self._states()
        if len(states) > 1:
            return "map_views.py"
        return cg.slug(states[0].get("name") or states[0]["projection"], "map") + "_map.py"

    def _save(self):
        folder = self._settings.value("export/dir", os.path.expanduser("~"))
        if not os.path.isdir(str(folder)):
            folder = os.path.expanduser("~")
        path, _ = QFileDialog.getSaveFileName(
            self, "Save Python script", os.path.join(str(folder), self._default_name()),
            "Python files (*.py)")
        if not path:
            return
        if not path.endswith(".py"):
            path += ".py"
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(self._code)
        except OSError as exc:
            QMessageBox.warning(self, "Couldn't save", str(exc))
            return
        self._settings.setValue("export/dir", os.path.dirname(path))
        self.saved_path = path
        self.accept()


# ---------------------------------------------------------------------------
# The color picker: shared, esdtools.ui.color_picker (imported above)
# ---------------------------------------------------------------------------

#: Buttons whose text starts with one of these reset, clear or delete: in red.
DANGER_WORDS = ("Reset", "Clear", "Delete")


def _small_button(text: str, slot, tip: str = "", height: int = 28) -> QPushButton:
    """A compact ghost button for rows inside the side windows."""
    btn = C.ghost_button(text, slot, tip, height=height, pad_x=10)
    btn.setStyleSheet(T.ghost_qss(font_size=T.UI_SMALL_FS, pad_x=10))
    if text.startswith(DANGER_WORDS):
        C.danger_style(btn)                  # resets, clears and deletes: in red
    return btn


def _labelled(title: str, widget, width: int = 60) -> QHBoxLayout:
    """A fixed-width label, then `widget` (a widget or a layout) filling the row."""
    row = QHBoxLayout()
    row.setSpacing(10)
    name = C.label(title, T.LABEL)
    name.setFixedWidth(width)
    row.addWidget(name)
    if isinstance(widget, QWidget):
        row.addWidget(widget, 1)
    else:
        row.addLayout(widget, 1)
    return row


def _swatch_with_reset(swatch, reset: QPushButton) -> QHBoxLayout:
    row = QHBoxLayout()
    row.setSpacing(8)
    row.addWidget(swatch, 1)
    row.addWidget(reset)
    return row


def _resize_list(lst, count: int):
    """Give a QListWidget exactly `count` rows, changing only the end of the list.

    The lists here are updated in place rather than cleared and refilled: a
    full reset while macOS accessibility is watching the list makes Qt log
    "QAccessibleList::child: Invalid index" warnings.
    """
    while lst.count() > count:
        lst.takeItem(lst.count() - 1)
    while lst.count() < count:
        lst.addItem(QListWidgetItem())


def _set_item(item, icon, text: str, tip: str, bold: bool = False) -> None:
    """Update a list row only where it differs (each change is an event)."""
    if item.text() != text:
        item.setText(text)
    if item.data(_ICON_ROLE) != icon[0]:
        item.setIcon(icon[1])
        item.setData(_ICON_ROLE, icon[0])
    if item.toolTip() != tip:
        item.setToolTip(tip)
    font = item.font()
    if font.bold() != bold:
        font.setBold(bold)
        item.setFont(font)


def _fit_height(dialog: QDialog):
    """Exactly as tall as the contents, and never squeezed below that."""
    dialog.adjustSize()
    dialog.setMinimumHeight(dialog.sizeHint().height())


#: Where each country list item keeps the text its search matches.
_SEARCH_ROLE = int(getattr(Qt.UserRole, "value", Qt.UserRole)) + 1
#: Which color a list row's icon shows, so an unchanged icon isn't set again.
_ICON_ROLE = _SEARCH_ROLE + 1


class _CountryLoader(QObject):
    """Carries the country list from the loading thread to the window."""
    done = Signal(object, str)


class LineStyleDialog(QDialog):
    """Line colors and widths, lake fill, and country fills.

    A separate window that stays open beside the map: every change is drawn
    straight away and goes into the exported code. Gridline styling lives in
    the Gridlines & labels window.
    """

    #: (content path such as "lines.rivers", "fill.lakes" or "countries",
    #:  new value, commit)
    changed = Signal(str, object, bool)
    resetAll = Signal()

    LIST_HEIGHT = 190

    def __init__(self, content: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Line styles & fills")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        # Wide enough for every button's words (two columns: where, how).
        self.setMinimumWidth(820)
        self._content = content
        self._rows: Dict[str, Dict[str, Any]] = {}
        self._lake_mode = "line"
        self._countries: Optional[List[Dict[str, str]]] = None
        self._country_error = ""
        self._list_key = None
        self._icons: Dict[str, Any] = {}
        self._loading = False
        self._loader = _CountryLoader()
        self._loader.done.connect(self._on_countries_loaded, Qt.QueuedConnection)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)
        root.addWidget(C.label("Line styles & fills", T.TITLE))
        root.addWidget(C.label(
            "Changes show on the map right away and are included in exported code. "
            "Default colors follow the map style. Gridlines are styled in "
            "Gridlines.", T.LABEL_SMALL, wrap=True))

        # Two columns rather than a scroll area: lines on the left, countries
        # on the right, and the window sizes itself to fit both.
        cols = QHBoxLayout()
        cols.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(8)
        labels = {f: lab for f, lab, _r in cg.LINE_FEATURES}
        for feature in cg.LINE_STYLE_ROWS:
            left.addWidget(self._line_card(feature, labels[feature]))
        left.addStretch(1)
        cols.addLayout(left, 11)
        cols.addWidget(self._country_card(), 10)
        root.addLayout(cols, 1)

        footer = QHBoxLayout()
        self.reset_all_btn = C.ghost_button(
            "Reset all", lambda: self.resetAll.emit(),
            "Default lines and lake fill, and no country fills")
        C.danger_style(self.reset_all_btn)
        footer.addWidget(self.reset_all_btn)
        footer.addStretch(1)
        done = C.primary_button("Done", self.close)
        done.setDefault(True)
        footer.addWidget(done)
        root.addLayout(footer)
        self.sync(content)
        _fit_height(self)
        self._load_countries()

    # ------------------------------------------------------------ building
    def _line_card(self, feature: str, label: str) -> QWidget:
        card = C.Card()
        card.body.setContentsMargins(14, 10, 14, 10)
        card.body.setSpacing(8)
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(C.label(label, T.LABEL_STRONG), 1)
        if feature == "lakes":
            self.lake_mode = C.Segmented(
                [("Shore", "line"), ("Fill", "fill")], "line", height=30,
                tips=["Set the color and width of lake shores",
                      "Set the color that fills lakes"])
            self.lake_mode.setFixedWidth(132)
            self.lake_mode.changed.connect(self._on_lake_mode)
            head.addWidget(self.lake_mode)
        swatch = C.ColorSwatch(30)
        swatch.setFixedWidth(140)
        swatch.clicked.connect(lambda _=False, f=feature: self._pick_color(f))
        head.addWidget(swatch)
        reset = _small_button("Reset", lambda _=False, f=feature: self._reset(f),
                              f"Default color and width for {label.lower()}", height=30)
        head.addWidget(reset)
        card.body.addLayout(head)
        width = C.SliderField("Width", 1.0, cg.LINE_WIDTH_MIN, cg.LINE_WIDTH_MAX,
                              decimals=2, suffix=" pt", log=True,
                              tip="Line thickness in points", inline=True)
        width.name.setFixedWidth(44)
        width.valueChanged.connect(lambda v, f=feature: self._change(f, "width", v, False))
        width.committed.connect(lambda v, f=feature: self._change(f, "width", v, True))
        card.body.addWidget(width)
        self._rows[feature] = {"swatch": swatch, "reset": reset, "width": width}
        return card

    def _country_card(self) -> QWidget:
        card = C.Card("Country fills")
        card.body.setContentsMargins(14, 12, 14, 12)
        card.body.setSpacing(8)
        card.body.addWidget(C.label(
            "Color whole countries. Country colors are drawn over the land "
            "color and over any background.", T.LABEL_SMALL, wrap=True))

        self.country_mode = C.Segmented(
            list(cg.COUNTRY_MODES), "land", height=30,
            tips=["Countries keep the land color, except the ones you color below",
                  "Every country gets its own color, like an atlas; neighbors "
                  "never share one. Colors you pick below still win."])
        self.country_mode.changed.connect(self._on_country_mode)
        card.body.addLayout(_labelled("All", self.country_mode, 30))

        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.country_search = QLineEdit()
        self.country_search.setFixedHeight(30)
        self.country_search.setStyleSheet(T.EDIT)
        self.country_search.setPlaceholderText("Search countries…")
        self.country_search.setClearButtonEnabled(True)
        self.country_search.textChanged.connect(self._apply_filter)
        search_row.addWidget(self.country_search, 1)
        self.colored_only = C.ToggleChip("Colored only", False,
                                         "List only the countries you have colored", height=30)
        self.colored_only.setFixedWidth(118)
        self.colored_only.toggled.connect(lambda _on: self._apply_filter())
        search_row.addWidget(self.colored_only)
        card.body.addLayout(search_row)

        self.country_list = QListWidget()
        self.country_list.setStyleSheet(T.LIST)
        self.country_list.setFixedHeight(self.LIST_HEIGHT)
        self.country_list.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.country_list.setUniformItemSizes(True)
        self.country_list.setToolTip(
            "Double-click a country to color it. Shift- or ⌘/Ctrl-click to "
            "select several, then click Color…")
        self.country_list.itemDoubleClicked.connect(self._color_item)
        self.country_list.itemSelectionChanged.connect(self._sync_buttons)
        card.body.addWidget(self.country_list)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.color_btn = _small_button("Color", self._color_selected,
                                       "Choose a color for the selected countries")
        self.clear_btn = _small_button("Clear", self._clear_selected,
                                       "Selected countries go back to the land "
                                       "(or atlas) color")
        self.clear_all_btn = _small_button("Clear all", self._clear_all,
                                           "Remove every country color you picked")
        self.retry_btn = _small_button("Try again", self._load_countries,
                                       "Load the country list again")
        buttons.addWidget(self.color_btn)
        buttons.addWidget(self.clear_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.retry_btn)
        buttons.addWidget(self.clear_all_btn)
        card.body.addLayout(buttons)

        self.country_status = C.label("", T.LABEL_SMALL, wrap=True)
        self.country_status.setFixedHeight(3 * 18)
        card.body.addWidget(self.country_status)
        card.body.addStretch(1)
        return card

    # -------------------------------------------------------------- syncing
    def sync(self, content: Dict[str, Any]):
        """Show `content`'s styles; emits nothing."""
        self._content = content
        for feature, row in self._rows.items():
            spec = cg.line_spec(content, feature)
            color, w = cg.line_style(content, feature)
            row["swatch"].set_color(color, auto=not spec.get("color"))
            row["reset"].setEnabled(not cg.is_default_line(content, feature))
            row["width"].set_value(w)
            row["width"].setEnabled(True)
            on = bool(content.get(feature, True))
            row["swatch"].setToolTip("Choose a color" if on else
                                     "Choose a color (this line is switched off in Map content)")
        self._sync_lakes()
        spec = cg.country_spec(content)
        self.country_mode.set_value(spec["mode"])
        self._refresh_list()
        self.reset_all_btn.setEnabled(
            any(not cg.is_default_line(content, f) for f in cg.LINE_STYLE_ROWS)
            or bool((content.get("fill") or {}).get("lakes"))
            or spec != cg.DEFAULT_CONTENT["countries"])

    def _sync_lakes(self):
        if self._lake_mode != "fill":
            self._rows["lakes"]["reset"].setToolTip("Default color and width for lake shores")
            return
        row, c = self._rows["lakes"], self._content
        chosen = (c.get("fill") or {}).get("lakes")
        row["swatch"].set_color(cg.lake_face(c), auto=not chosen)
        row["reset"].setEnabled(bool(chosen))
        row["reset"].setToolTip("Default lake fill: the ocean color (Solid background), "
                                "or unfilled")
        row["width"].setEnabled(False)
        tip = "Lake fill color"
        if not c.get("lakes"):
            tip += " (lakes are switched off in Map content)"
        row["swatch"].setToolTip(tip)

    def _on_lake_mode(self, mode: str):
        self._lake_mode = mode
        self.sync(self._content)

    # ------------------------------------------------------------ lines
    def _pick_color(self, feature: str):
        if feature == "lakes" and self._lake_mode == "fill":
            face = cg.lake_face(self._content)
            chosen = ColorPickerDialog.get_color(face, "Lake fill", self,
                                                 allow_auto=True, allow_none=True)
            if chosen:
                value = None if chosen == ColorPickerDialog.AUTO else chosen
                self.changed.emit("fill.lakes", value, True)
            return
        label = dict((f, lab) for f, lab, _r in cg.LINE_FEATURES)[feature]
        start = cg.line_style(self._content, feature)[0]
        color = ColorPickerDialog.get_color(start, f"{label} color", self)
        if color:
            self._change(feature, "color", color, True)

    def _change(self, feature: str, key: str, value, commit: bool):
        spec = cg.line_spec(self._content, feature)
        spec[key] = float(value) if key == "width" else value
        self.changed.emit(f"lines.{feature}", spec, commit)

    def _reset(self, feature: str):
        if feature == "lakes" and self._lake_mode == "fill":
            self.changed.emit("fill.lakes", None, True)
            return
        self.changed.emit(f"lines.{feature}",
                          copy.deepcopy(cg.DEFAULT_CONTENT["lines"][feature]), True)

    # ------------------------------------------------------------ countries
    def _load_countries(self):
        """Read the country list in the background (the first time downloads it)."""
        if self._loading or self._countries is not None:
            return
        self._loading = True
        self._country_error = ""
        self._refresh_list(force=True)
        loader = self._loader

        def work():
            from esdtools.maps import naturalearth
            try:
                result, error = naturalearth.load_countries(), ""
            except Exception as exc:  # noqa: BLE001
                import traceback
                traceback.print_exc()
                text = str(getattr(exc, "reason", "") or exc).strip()
                result = None
                error = (text.splitlines()[0][:140] if text else type(exc).__name__)
            try:
                loader.done.emit(result, error)
            except RuntimeError:
                pass    # the window was closed and deleted meanwhile

        threading.Thread(target=work, name="country-list", daemon=True).start()

    def _on_countries_loaded(self, countries, error: str):
        self._loading = False
        self._countries = countries or None
        self._country_error = "" if countries else (error or "The list is empty.")
        self._refresh_list(force=True)

    def _entries(self) -> List[Dict[str, str]]:
        """The loaded list, plus colored countries it doesn't have."""
        spec = cg.country_spec(self._content)
        entries = list(self._countries or [])
        known = {e["code"] for e in entries}
        for code in spec["colors"]:
            if code not in known:
                name = spec["names"].get(code, code)
                entries.append({"code": code, "name": name, "short": name})
        entries.sort(key=lambda e: (e["name"].casefold(), e["code"]))
        return entries

    def _icon(self, hex_color: Optional[str]):
        key = hex_color or ""
        if key not in self._icons:
            pm = QPixmap(14, 14)
            if hex_color:
                pm.fill(QColor(hex_color))
            else:
                pm.fill(QColor(0, 0, 0, 0))
            self._icons[key] = QIcon(pm)
        return self._icons[key]

    def _refresh_list(self, force: bool = False):
        spec = cg.country_spec(self._content)
        key = (repr(sorted(spec["colors"].items())), self._countries is not None)
        if force or key != self._list_key:
            self._list_key = key
            entries = self._entries()
            lst = self.country_list
            blocked = lst.blockSignals(True)
            codes = [e["code"] for e in entries]
            rows_moved = codes != [lst.item(i).data(Qt.UserRole) for i in range(lst.count())]
            selected = set(self._selected_codes()) if rows_moved else set()
            _resize_list(lst, len(entries))
            for i, entry in enumerate(entries):
                item = lst.item(i)
                color = spec["colors"].get(entry["code"])
                if item.data(Qt.UserRole) != entry["code"]:
                    item.setData(Qt.UserRole, entry["code"])
                    search = " ".join((entry["name"], entry["short"], entry["code"])).casefold()
                    item.setData(_SEARCH_ROLE, search)
                tip = entry["name"]
                if entry["short"] != entry["name"]:
                    tip += f"  ({entry['short']})"
                _set_item(item, (color or "", self._icon(color)), entry["name"],
                          f"{tip}  ·  {color}" if color else tip, bold=bool(color))
                if rows_moved and item.isSelected() != (entry["code"] in selected):
                    item.setSelected(entry["code"] in selected)
            lst.blockSignals(blocked)
            self._apply_filter()
        self._sync_buttons()

    def _apply_filter(self, *_):
        text = self.country_search.text().strip().casefold()
        only = self.colored_only.isChecked()
        colors = cg.country_spec(self._content)["colors"]
        for i in range(self.country_list.count()):
            item = self.country_list.item(i)
            hide = bool(text) and text not in (item.data(_SEARCH_ROLE) or "")
            hide = hide or (only and item.data(Qt.UserRole) not in colors)
            if item.isHidden() != hide:
                item.setHidden(hide)

    def _selected_codes(self) -> List[str]:
        return [it.data(Qt.UserRole) for it in self.country_list.selectedItems()
                if not it.isHidden()]

    def _name_of(self, code: str) -> str:
        for entry in self._entries():
            if entry["code"] == code:
                return entry["name"]
        return code

    def _sync_buttons(self):
        spec = cg.country_spec(self._content)
        codes = self._selected_codes()
        loaded = self._countries is not None
        self.color_btn.setEnabled(bool(codes))
        self.clear_btn.setEnabled(any(c in spec["colors"] for c in codes))
        self.clear_all_btn.setEnabled(bool(spec["colors"]))
        self.retry_btn.setVisible(bool(self._country_error) and not self._loading)
        self.country_search.setEnabled(loaded)
        n = len(spec["colors"])
        if self._loading:
            text = "Loading the country list… (the first time downloads it from Natural Earth)"
        elif self._country_error:
            text = f"Couldn't load the country list: {self._country_error}"
        elif codes:
            text = (f"{len(codes)} selected. Click Color… to color "
                    f"{'it' if len(codes) == 1 else 'them'}.")
        elif n:
            text = (f"{n} {'country' if n == 1 else 'countries'} colored. "
                    "Double-click a country to change its color.")
        else:
            text = ("Double-click a country to color it, or select several "
                    "(Shift- or ⌘/Ctrl-click) and click Color…")
        if (loaded and self._content.get("scale") not in ("50m", "10m")
                and not self._country_error and not codes):
            text += " Small countries show at Medium or High detail."
        self.country_status.setText(text)

    def _color_item(self, item):
        self.country_list.clearSelection()
        item.setSelected(True)
        self._color_selected()

    def _color_selected(self):
        codes = self._selected_codes()
        if not codes:
            return
        spec = cg.country_spec(self._content)
        start = spec["colors"].get(codes[0])
        if not start:
            land = cg.fill_color(self._content, "land")
            start = land if land != cg.NO_FILL else cg.palette(self._content)["land"]
        title = (f"{self._name_of(codes[0])} color" if len(codes) == 1
                 else f"Color for {len(codes)} countries")
        color = ColorPickerDialog.get_color(start, title, self)
        if not color:
            return
        for code in codes:
            spec["colors"][code] = color
            spec["names"][code] = self._name_of(code)
        self.changed.emit("countries", spec, True)

    def _clear_selected(self):
        spec = cg.country_spec(self._content)
        codes = [c for c in self._selected_codes() if c in spec["colors"]]
        if not codes:
            return
        for code in codes:
            spec["colors"].pop(code, None)
            spec["names"].pop(code, None)
        self.changed.emit("countries", spec, True)

    def _clear_all(self):
        spec = cg.country_spec(self._content)
        if not spec["colors"]:
            return
        spec["colors"], spec["names"] = {}, {}
        self.changed.emit("countries", spec, True)

    def _on_country_mode(self, mode: str):
        spec = cg.country_spec(self._content)
        spec["mode"] = mode
        self.changed.emit("countries", spec, True)


# ---------------------------------------------------------------------------
# Save figure
# ---------------------------------------------------------------------------
def _dpi_box_width(widget) -> int:
    """Wide enough for "2400 dpi" in the field's font, with its padding."""
    from PySide6.QtGui import QFont, QFontMetrics
    font = QFont(widget.font())
    font.setPixelSize(T.UI_FS)
    w = QFontMetrics(font).horizontalAdvance("2400 dpi")
    if not isinstance(w, (int, float)):
        w = 72
    return max(116, int(w) + 40)


def _four_digits(field) -> None:
    """Only a number of up to 4 digits (and the " dpi" the box shows)."""
    try:
        from PySide6.QtCore import QRegularExpression
        from PySide6.QtGui import QRegularExpressionValidator
        field.setValidator(QRegularExpressionValidator(
            QRegularExpression(r"\s*\d{0,4}\s*(d|dp|dpi)?\s*"), field))
    except Exception:                                  # noqa: BLE001 - clamped anyway
        pass


class SaveFigureDialog(QDialog):
    """Format, resolution, size and background, then where to save it.

    After exec(), `path` and `options` describe the save the user asked for.
    The drawing itself happens in the window, in the background.
    """

    def __init__(self, state: Dict[str, Any], settings: QSettings, parent=None):
        super().__init__(parent)
        from esdtools.maps import figure_export as fx
        self._fx = fx
        self.setWindowTitle("Save figure")
        self.setModal(True)
        self.setStyleSheet(T.APP)
        self._state = state
        self._settings = settings
        self.path: Optional[str] = None
        saved = self._load_options()
        self.options = saved

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(10)
        root.addWidget(C.label("Save figure", T.TITLE))
        root.addWidget(C.label(
            "Saves the map as it looks now, with the same shape, colors and "
            "lines as the exported code.", T.LABEL_SMALL, wrap=True))

        def section(title: str):
            root.addSpacing(4)
            root.addWidget(C.label(title, T.SECTION))

        section("FORMAT")
        self.format_seg = C.Segmented(
            [(label, key) for key, (label, _ext, _r) in fx.FORMATS.items()], saved["format"],
            tips=["Image, lossless", "Vector, for papers and slides",
                  "Vector, editable in Illustrator or Inkscape", "Image, smaller file"])
        self.format_seg.changed.connect(self._refresh)
        root.addWidget(self.format_seg)

        section("RESOLUTION")
        # The dpi buttons and Custom, one width, across the row, then a box
        # for any resolution (at most 4 digits: up to DPI_MAX).
        res = QHBoxLayout()
        res.setSpacing(8)
        choice = saved["dpi"] if saved["dpi"] in fx.DPI_CHOICES else "custom"
        self.dpi_seg = C.Segmented([(str(d), d) for d in fx.DPI_CHOICES] + [("Custom", "custom")],
                                   choice, height=30, equal=True,
                                   tips=["150 dpi: screen and drafts", "300 dpi: print",
                                         "600 dpi: high-quality print",
                                         "Type the resolution in the box"])
        self.dpi_seg.changed.connect(self._on_dpi_choice)
        res.addWidget(self.dpi_seg, 1)
        self.dpi_field = C.FloatField(float(saved["dpi"]), fx.DPI_MIN, fx.DPI_MAX, decimals=0,
                                      suffix=" dpi", width=_dpi_box_width(self))
        self.dpi_field.setToolTip(f"Any resolution from {fx.DPI_MIN} to {fx.DPI_MAX} dpi")
        _four_digits(self.dpi_field)
        self.dpi_field.valueEdited.connect(lambda _v: self._refresh())
        res.addWidget(self.dpi_field)
        root.addLayout(res)

        section("SIZE")
        self.width_field = C.SliderField(
            "Width", saved["width"], fx.WIDTH_MIN, fx.WIDTH_MAX, decimals=1,
            suffix=" in", inline=True,
            tip="Figure width in inches. The height follows the map's shape.")
        self.width_field.valueChanged.connect(lambda _v: self._refresh())
        root.addWidget(self.width_field)

        section("BACKGROUND")
        self.bg_seg = C.Segmented([("Map style", False), ("Transparent", True)],
                                  saved["transparent"],
                                  tips=["The figure color of the current map style",
                                        "No background behind the map (PNG, PDF, SVG)"])
        self.bg_seg.changed.connect(self._refresh)
        root.addWidget(self.bg_seg)

        section("MARGINS")
        self.margin_seg = C.Segmented(
            [("As on screen", False), ("Tight", True)], bool(saved.get("tight", False)),
            tips=["The figure's own margins, the same size as on screen",
                  "The empty space around the figure trimmed off: titles, gridline labels, "
                  "colorbars and reference arrows outside the map are kept whole"])
        self.margin_seg.changed.connect(self._refresh)
        root.addWidget(self.margin_seg)

        root.addSpacing(4)
        self.note = C.label("", T.LABEL_SMALL, wrap=True)
        self.note.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        # Room for the longest note (three lines), whichever format is
        # picked, so switching formats never resizes the window or squeezes
        # the controls above.
        self.note.ensurePolished()
        line = max(18, self.note.fontMetrics().lineSpacing())
        self.note.setFixedHeight(4 * line + 4)
        root.addWidget(self.note)

        footer = QHBoxLayout()
        # Cancel in the danger color, as Reset elsewhere, at the left: well away
        # from Save at the right.
        self.cancel_btn = C.ghost_button("Cancel", self.reject)
        C.danger_style(self.cancel_btn)
        footer.addWidget(self.cancel_btn)
        footer.addStretch(1)
        self.save_btn = C.primary_button("Save", self._choose_path)
        self.save_btn.setDefault(True)
        footer.addWidget(self.save_btn)
        root.addLayout(footer)
        self._refresh()
        self.setFixedWidth(self.NATURAL_WIDTH)
        self.adjustSize()
        self.setFixedSize(self.sizeHint())

    #: Wide enough for four format buttons and a two-line vector note.
    NATURAL_WIDTH = 500

    # ------------------------------------------------------------------
    def _load_options(self) -> Dict[str, Any]:
        raw = self._settings.value("figure/options")
        try:
            import json
            data = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            data = {}
        return self._fx.normalize_options(data if isinstance(data, dict) else {})

    def dpi_value(self) -> int:
        """The resolution chosen: a button's, or the box's with Custom."""
        choice = self.dpi_seg.value()
        if choice == "custom":
            return int(round(self.dpi_field.value()))
        return int(choice)

    def _on_dpi_choice(self, choice):
        if choice != "custom":
            self.dpi_field.set_value(float(choice))   # Custom starts from it
        self._refresh()

    def _sync_dpi(self, raster: bool):
        """Resolution only for PNG and JPEG; the box only with Custom."""
        self.dpi_seg.setEnabled(raster)
        self.dpi_field.setEnabled(raster and self.dpi_seg.value() == "custom")

    def current_options(self) -> Dict[str, Any]:
        return self._fx.normalize_options({
            "format": self.format_seg.value(),
            "dpi": self.dpi_value(),
            "width": self.width_field.value(),
            "transparent": self.bg_seg.value(),
            "tight": bool(self.margin_seg.value()),
        })

    def _tight_note(self, opts: Dict[str, Any]) -> str:
        return (" Tight: the empty margins trimmed, so the file is a little smaller than "
                "this (nothing drawn is cut)." if opts.get("tight") else "")

    def _refresh(self, *_):
        fx = self._fx
        fmt = self.format_seg.value()
        _label, _ext, raster = fx.FORMATS[fmt]
        self._sync_dpi(raster)
        jpeg = fmt == "jpg"
        self.bg_seg.setEnabled(not jpeg)
        if jpeg and self.bg_seg.value():
            self.bg_seg.set_value(False)
        opts = self.current_options()
        try:
            w_in, h_in = fx.figure_inches(self._state, opts["width"])
            if raster:
                w_px, h_px = fx.pixel_size(self._state, opts)
                text = (f"{w_px:,} × {h_px:,} pixels "
                        f"({w_in:g} × {h_in:g} in at {opts['dpi']} dpi).")
            else:
                text = (f"{w_in:g} × {h_in:g} in, vector. Lines and text stay sharp "
                        "at any size; a relief background is embedded as an image.")
        except Exception as exc:  # noqa: BLE001
            text = f"This view can't be saved: {exc}"
        if jpeg:
            text += " JPEG has no transparency."
        self.note.setText(text + self._tight_note(opts))

    def _choose_path(self):
        import json
        fx = self._fx
        opts = self.current_options()
        ext = fx.FORMATS[opts["format"]][1]
        folder = str(self._settings.value("figure/dir", os.path.expanduser("~")))
        if not os.path.isdir(folder):
            folder = os.path.expanduser("~")
        st = self._state
        stem = cg.slug(st.get("name") or pj.spec_for(st["projection"]).label, "map")
        label = fx.FORMATS[opts["format"]][0]
        path, _ = QFileDialog.getSaveFileName(
            self, "Save figure", os.path.join(folder, f"{stem}.{ext}"),
            f"{label} files (*.{ext})")
        if not path:
            return
        if not path.lower().endswith("." + ext):
            path += "." + ext
        self._settings.setValue("figure/dir", os.path.dirname(path))
        self._settings.setValue("figure/options", json.dumps(opts))
        self.path, self.options = path, opts
        self.accept()


# ---------------------------------------------------------------------------
# Gridlines & labels
# ---------------------------------------------------------------------------
class _AxisEditor(QWidget):
    """One axis of manual gridlines: presets, clickable values, and a free list."""

    #: The axis' new list of positions, when the user changes it.
    valuesChanged = Signal(object)

    PER_ROW = 7

    def __init__(self, kind: str, parent=None):
        super().__init__(parent)
        self.kind = kind                      # "lon" | "lat"
        self._values: List[float] = []
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(C.label("Longitudes" if kind == "lon" else "Latitudes",
                               T.LABEL_STRONG), 1)
        self.preset = C.combo([("Every…", None)] +
                              [(f"Every {s}°", s) for s in cg.GRID_PRESETS])
        self.preset.setFixedHeight(28)
        self.preset.setFixedWidth(130)
        self.preset.setToolTip("Fill in evenly spaced gridlines")
        self.preset.activated.connect(self._apply_preset)
        head.addWidget(self.preset)
        clear = C.ghost_button("None", lambda: self._set([]),
                               "No gridlines in this direction", height=28, pad_x=10)
        clear.setStyleSheet(T.ghost_qss(font_size=T.UI_SMALL_FS, pad_x=10))
        head.addWidget(clear)
        lay.addLayout(head)

        # Common positions as toggles: every 30 degrees of longitude, every
        # 15 of latitude. Anything else goes in the text field below.
        grid = QGridLayout()
        grid.setSpacing(4)
        self.chips: Dict[float, Any] = {}
        common = cg.preset_lons(30) if kind == "lon" else cg.preset_lats(15)
        for i, v in enumerate(common):
            text = pj.fmt_lon(v) if kind == "lon" else pj.fmt_lat(v)
            if kind == "lon" and v == -180:
                text = "180°W"
            chip = C.ToggleChip(text, False, f"Gridline at {text}", height=26)
            chip.setMinimumWidth(48)
            chip.clicked.connect(lambda _=False, val=v: self._toggle(val))
            grid.addWidget(chip, i // self.PER_ROW, i % self.PER_ROW)
            self.chips[v] = chip
        lay.addLayout(grid)

        self.field = QLineEdit()
        self.field.setFixedHeight(30)
        self.field.setStyleSheet(T.EDIT)
        self.field.setPlaceholderText(
            "e.g. -150, -100, -50, 0, 50" if kind == "lon" else "e.g. -66.5, -23.5, 0, 23.5, 66.5")
        self.field.setToolTip(
            "Any positions, separated by commas. "
            + ("Longitudes may be written 0–360 or with E/W." if kind == "lon"
               else "Latitudes may be written with N/S."))
        self.field.editingFinished.connect(self._from_field)
        lay.addWidget(self.field)
        self.error = C.label("", f"color: {T.DANGER}; font-size: 12px;")
        self.error.setVisible(False)
        lay.addWidget(self.error)

    def values(self) -> List[float]:
        return list(self._values)

    def set_values(self, values: List[float]):
        """Show `values`; emits nothing."""
        self._values = list(values)
        self._sync_preset()
        for v, chip in self.chips.items():
            chip.set_checked_silent(any(abs(v - x) < 1e-6 for x in self._values))
        if not self.field.hasFocus() or self.error.isVisible():
            self.field.setText(cg.format_values(self._values))
        self.error.setVisible(False)

    def _set(self, values: List[float]):
        values = cg.clean_values(values, self.kind)
        self.set_values(values)
        self.valuesChanged.emit(values)

    def _toggle(self, value: float):
        present = [x for x in self._values if abs(x - value) < 1e-6]
        if present:
            self._set([x for x in self._values if abs(x - value) >= 1e-6])
        else:
            self._set(self._values + [value])

    def _preset_values(self, step: float) -> List[float]:
        return cg.preset_lons(step) if self.kind == "lon" else cg.preset_lats(step)

    def _sync_preset(self):
        """The menu names the preset the positions match, or reads "Every…"."""
        index = 0
        for i in range(1, self.preset.count()):
            step = self.preset.itemData(i)
            if step and self._preset_values(step) == self._values:
                index = i
                break
        blocked = self.preset.blockSignals(True)
        self.preset.setCurrentIndex(index)
        self.preset.blockSignals(blocked)

    def _apply_preset(self, _index: int):
        step = self.preset.currentData()
        if step:
            self._set(self._preset_values(step))
        else:
            self._sync_preset()

    def _from_field(self):
        text = self.field.text()
        if text.strip() == cg.format_values(self._values):
            self.error.setVisible(False)
            return
        try:
            values = cg.parse_values(text, self.kind)
        except ValueError as exc:
            self.error.setText(str(exc))
            self.error.setVisible(True)
            return
        self.error.setVisible(False)
        self._set(values)


class GridLabelDialog(QDialog):
    """Where gridlines go, how they look, and how their labels look.

    Placement is Automatic (Cartopy picks) or Manual (you pick). A separate
    window that stays open beside the map, laid out in two columns so that
    it never needs to scroll.
    """

    #: (content path "grid" | "label_style" | "lines.gridlines", value, commit)
    changed = Signal(str, object, bool)
    resetAll = Signal()

    def __init__(self, content: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Gridlines")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        # Wide enough for every button's words (two columns: where, how).
        self.setMinimumWidth(820)
        self._content = content

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)
        root.addWidget(C.label("Gridlines", T.TITLE))
        root.addWidget(C.label(
            "Changes show on the map right away and are included in exported code.",
            T.LABEL_SMALL, wrap=True))

        cols = QHBoxLayout()
        cols.setSpacing(14)

        # -- placement (left) --------------------------------------------------
        place = C.Card("Placement")
        place.body.setContentsMargins(14, 12, 14, 12)
        place.body.setSpacing(8)
        self.mode_seg = C.Segmented([("Automatic", "auto"), ("Manual", "manual")], "auto",
                                    height=30,
                                    tips=["Cartopy chooses sensible gridlines for the view",
                                          "Choose exactly which gridlines to draw"])
        self.mode_seg.changed.connect(self._on_mode)
        place.body.addWidget(self.mode_seg)
        self.lon_editor = _AxisEditor("lon")
        self.lat_editor = _AxisEditor("lat")
        self.lon_editor.valuesChanged.connect(lambda v: self._on_values("lons", v))
        self.lat_editor.valuesChanged.connect(lambda v: self._on_values("lats", v))
        place.body.addWidget(self.lon_editor)
        # (A clear gap and a line between the longitudes and the latitudes.)
        place.body.addSpacing(10)
        from esdtools.ui.widgets import divider
        place.body.addWidget(divider())
        place.body.addSpacing(8)
        place.body.addWidget(self.lat_editor)
        place.body.addStretch(1)
        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(place, 1)
        cols.addLayout(left, 1)

        right = QVBoxLayout()
        right.setSpacing(10)

        # -- line appearance (right, top) ------------------------------------
        lines = C.Card("Lines")
        lines.body.setContentsMargins(14, 12, 14, 12)
        lines.body.setSpacing(8)
        self.line_color = C.ColorSwatch(28)
        self.line_color.setToolTip("Gridline color")
        self.line_color.clicked.connect(self._pick_line_color)
        self.line_reset = _small_button(
            "Reset", self._reset_line, "Default gridline color, width, pattern and layer, and lines to the poles")
        lines.body.addLayout(_labelled("Color", _swatch_with_reset(self.line_color,
                                                                   self.line_reset), 62))
        self.line_width = C.SliderField("Width", 0.6, cg.LINE_WIDTH_MIN, cg.LINE_WIDTH_MAX,
                                        decimals=2, suffix=" pt", log=True,
                                        tip="Gridline thickness in points", inline=True)
        self.line_width.name.setFixedWidth(62)
        self.line_width.valueChanged.connect(lambda v: self._on_line("width", v, False))
        self.line_width.committed.connect(lambda v: self._on_line("width", v, True))
        lines.body.addWidget(self.line_width)
        self.pattern = C.Segmented(list(cg.LINE_PATTERNS), "--", height=28)
        self.pattern.changed.connect(lambda v: self._on_line("style", v, True))
        lines.body.addLayout(_labelled("Pattern", self.pattern, 62))
        # On top: gridlines above every layer (contours, vectors, coastlines).
        self.top_chip = C.ToggleChip(
            "Draw on top", False,
            "Draw gridlines above every layer, contour lines and coastlines included "
            "(off: filled layers and contour lines cover them)", height=28)
        self.top_chip.clicked.connect(self._on_top)
        lines.body.addLayout(_labelled("Layer", self.top_chip, 62))
        # How far toward the poles the longitude lines (meridians) run.
        self.max_lat = C.SliderField(
            "Lon. to", cg.GRID_MAX_LAT_MAX, cg.GRID_MAX_LAT_MIN, cg.GRID_MAX_LAT_MAX,
            decimals=0, suffix="° N/S", inline=True,
            tip="Longitude lines stop at this latitude in both hemispheres, so they "
                "don't crowd together at the poles (90 = all the way to the poles). "
                "Latitude lines beyond it are left out too. On a map that reaches past "
                "this latitude, longitude labels along the top and bottom edges need the "
                "lines to reach the edge, so they are not drawn there.")
        self.max_lat.name.setFixedWidth(62)
        self.max_lat.committed.connect(self._on_max_lat)
        lines.body.addWidget(self.max_lat)
        self.alpha_note = C.label(
            "The style's own gridline color is drawn slightly see-through; a color "
            "you pick is drawn solid.", T.LABEL_SMALL, wrap=True)
        lines.body.addWidget(self.alpha_note)
        right.addWidget(lines)

        # -- labels (right, bottom) --------------------------------------------
        text = C.Card("Labels")
        text.body.setContentsMargins(14, 12, 14, 12)
        text.body.setSpacing(8)
        self.labels_off = C.label("Labels are switched off in Map content, so these "
                                  "settings apply once you turn them on.",
                                  f"color: {T.ACCENT_LIGHT}; font-size: 12px;", wrap=True)
        text.body.addWidget(self.labels_off)
        self.label_size = C.SliderField("Size", 8.0, cg.LABEL_SIZE_MIN, cg.LABEL_SIZE_MAX,
                                  decimals=1, suffix=" pt", inline=True,
                                  tip="Label font size in points")
        self.label_size.name.setFixedWidth(62)
        self.label_size.valueChanged.connect(lambda v: self._on_label("size", v, False))
        self.label_size.committed.connect(lambda v: self._on_label("size", v, True))
        text.body.addWidget(self.label_size)

        self.weight = C.Segmented(list(cg.LABEL_WEIGHTS), "normal", height=28)
        self.weight.changed.connect(lambda v: self._on_label("weight", v, True))
        self.slant = C.Segmented(list(cg.LABEL_SLANTS), "normal", height=28)
        self.slant.changed.connect(lambda v: self._on_label("style", v, True))
        both = QHBoxLayout()
        both.setSpacing(10)
        both.addWidget(self.weight, 1)
        both.addWidget(self.slant, 1)
        text.body.addLayout(_labelled("Style", both, 62))
        self.family = C.Segmented(list(cg.LABEL_FAMILIES), "sans-serif", height=28)
        self.family.changed.connect(lambda v: self._on_label("family", v, True))
        text.body.addLayout(_labelled("Font", self.family, 62))
        # How the numbers read: 20°W or 340°; 20°S or -20° (the same as ⚙ Labels
        # in the Map tab's Gridlines & labels card).
        self.lon_format = C.Segmented([("20°W", "ew"), ("340°", "360")], "ew", height=28,
                                      equal=True,
                                      tips=["Longitudes east and west of Greenwich, to 180°",
                                            "Longitudes from 0° to 360° east"])
        self.lon_format.changed.connect(lambda v: self._on_label("lon_format", v, True))
        self.lat_format = C.Segmented([("20°S", "ns"), ("-20°", "signed")], "ns", height=28,
                                      equal=True,
                                      tips=["Latitudes north and south of the Equator",
                                            "Latitudes as numbers, south negative"])
        self.lat_format.changed.connect(lambda v: self._on_label("lat_format", v, True))
        nums = QHBoxLayout()
        nums.setSpacing(10)
        nums.addWidget(self.lon_format, 1)
        nums.addWidget(self.lat_format, 1)
        text.body.addLayout(_labelled("Numbers", nums, 62))

        self.color = C.ColorSwatch(28)
        self.color.clicked.connect(self._pick_color)
        self.color_reset = _small_button("Reset", lambda: self._on_label("color", None, True),
                                         "Label color from the map style")
        text.body.addLayout(_labelled("Color", _swatch_with_reset(self.color,
                                                                  self.color_reset), 62))

        sides = QHBoxLayout()
        sides.setSpacing(6)
        self.sides: Dict[str, Any] = {}
        for side, title in cg.LABEL_SIDES:
            chip = C.ToggleChip(title, True, f"Labels along the {side} edge", height=28)
            chip.clicked.connect(lambda on, sd=side: self._on_side(sd, on))
            sides.addWidget(chip, 1)
            self.sides[side] = chip
        text.body.addLayout(_labelled("Sides", sides, 62))
        # The gaps between the map and its labels, one for each axis.
        self.pad_lon = C.SliderField(
            "Gap ↕", 5.0, cg.LABEL_PAD_MIN, cg.LABEL_PAD_MAX, decimals=1, suffix=" pt",
            inline=True, tip="Horizontal axis: the gap between the map and the longitude "
                             "labels along its top and bottom edges, in points")
        self.pad_lat = C.SliderField(
            "Gap ↔", 6.0, cg.LABEL_PAD_MIN, cg.LABEL_PAD_MAX, decimals=1, suffix=" pt",
            inline=True, tip="Vertical axis: the gap between the map and the latitude "
                             "labels along its left and right edges, in points")
        for key, field in (("pad_lon", self.pad_lon), ("pad_lat", self.pad_lat)):
            field.name.setFixedWidth(62)
            field.valueChanged.connect(lambda v, k=key: self._on_label(k, v, False))
            field.committed.connect(lambda v, k=key: self._on_label(k, v, True))
            text.body.addWidget(field)
        # (The labels' settings are in the Map tab's Gridline labels card ›
        # ⚙ Labels, all in one place: this card is kept, unshown, for its
        # settings' sync.)
        self._labels_card = text
        text.setVisible(False)
        right.addStretch(1)
        cols.addLayout(right, 1)
        root.addLayout(cols, 1)

        footer = QHBoxLayout()
        self.reset_all_btn = C.ghost_button(
            "Reset all", lambda: self.resetAll.emit(),
            "Automatic gridlines and the default line style (the labels: Reset in the "
            "Gridline labels card)")
        C.danger_style(self.reset_all_btn)
        footer.addWidget(self.reset_all_btn)
        footer.addStretch(1)
        done = C.primary_button("Done", self.close)
        done.setDefault(True)
        footer.addWidget(done)
        root.addLayout(footer)
        self.sync(content)
        _fit_height(self)

    # ------------------------------------------------------------------
    def sync(self, content: Dict[str, Any]):
        """Show `content`'s grid, line and label settings; emits nothing."""
        self._content = content
        grid = cg.grid_spec(content)
        ls = cg.label_spec(content)
        manual = grid["mode"] == "manual"
        self.mode_seg.set_value(grid["mode"])
        for editor, key in ((self.lon_editor, "lons"), (self.lat_editor, "lats")):
            editor.set_values(grid[key])
            editor.setEnabled(manual)

        spec = cg.line_spec(content, "gridlines")
        color, width = cg.line_style(content, "gridlines")
        self.line_color.set_color(color, auto=not spec.get("color"))
        self.line_width.set_value(width)
        self.pattern.set_value(spec["style"])
        self.top_chip.set_checked_silent(grid["top"])
        self.max_lat.set_value(grid["max_lat"])
        line_custom = not cg.is_default_line(content, "gridlines")
        self.line_reset.setEnabled(line_custom or grid["top"]
                                   or grid["max_lat"] != cg.GRID_MAX_LAT_MAX)

        self.label_size.set_value(ls["size"])
        self.weight.set_value(ls["weight"])
        self.slant.set_value(ls["style"])
        self.family.set_value(ls["family"])
        self.lon_format.set_value(ls["lon_format"])
        self.lat_format.set_value(ls["lat_format"])
        self.color.set_color(ls["color"] or cg.palette(content)["label"],
                             auto=not ls["color"])
        self.color_reset.setEnabled(bool(ls["color"]))
        for side, chip in self.sides.items():
            chip.set_checked_silent(ls["sides"][side])
        self.pad_lon.set_value(ls["pad_lon"])
        self.pad_lat.set_value(ls["pad_lat"])
        self.labels_off.setVisible(not (content.get("gridlines") and content.get("labels")))
        self.reset_all_btn.setEnabled(
            dict(grid, marked=[]) != cg.DEFAULT_CONTENT["grid"] or line_custom)

    def _grid(self) -> Dict[str, Any]:
        return cg.grid_spec(self._content)

    def _on_mode(self, mode: str):
        grid = self._grid()
        grid["mode"] = mode
        if mode == "manual" and not grid["lons"] and not grid["lats"]:
            # Start from something visible rather than an empty map.
            grid["lons"], grid["lats"] = cg.preset_lons(30), cg.preset_lats(30)
        self.changed.emit("grid", grid, True)

    def _on_values(self, key: str, values: List[float]):
        grid = self._grid()
        grid["mode"] = "manual"
        grid[key] = values
        self.changed.emit("grid", grid, True)

    def _on_line(self, key: str, value, commit: bool):
        spec = cg.line_spec(self._content, "gridlines")
        spec[key] = float(value) if key == "width" else value
        self.changed.emit("lines.gridlines", spec, commit)

    def _on_top(self, on: bool):
        grid = self._grid()
        grid["top"] = bool(on)
        self.changed.emit("grid", grid, True)

    def _on_max_lat(self, value: float):
        grid = self._grid()
        grid["max_lat"] = float(value)
        self.changed.emit("grid", grid, True)

    def _reset_line(self):
        grid = self._grid()
        if grid["top"] or grid["max_lat"] != cg.GRID_MAX_LAT_MAX:
            grid["top"], grid["max_lat"] = False, cg.GRID_MAX_LAT_MAX
            self.changed.emit("grid", grid, True)
        self.changed.emit("lines.gridlines",
                          copy.deepcopy(cg.DEFAULT_CONTENT["lines"]["gridlines"]), True)

    def _pick_line_color(self):
        start = cg.line_style(self._content, "gridlines")[0]
        color = ColorPickerDialog.get_color(start, "Gridline color", self)
        if color:
            self._on_line("color", color, True)

    def _on_label(self, key: str, value, commit: bool):
        ls = cg.label_spec(self._content)
        ls[key] = float(value) if key in ("size", "pad_lon", "pad_lat") else value
        self.changed.emit("label_style", ls, commit)

    def _on_side(self, side: str, on: bool):
        ls = cg.label_spec(self._content)
        ls["sides"][side] = bool(on)
        self.changed.emit("label_style", ls, True)

    def _pick_color(self):
        ls = cg.label_spec(self._content)
        start = ls["color"] or cg.palette(self._content)["label"]
        color = ColorPickerDialog.get_color(start, "Label color", self)
        if color:
            self._on_label("color", color, True)


# ---------------------------------------------------------------------------
# Cities
# ---------------------------------------------------------------------------
class _Loader(QObject):
    """Carries a background result (value, error text) to the window."""
    done = Signal(object, str)


def _load_in_background(loader: "_Loader", work, name: str):
    def run():
        try:
            result, error = work(), ""
        except Exception as exc:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            text = str(getattr(exc, "reason", "") or exc).strip()
            result, error = None, (text.splitlines()[0][:140] if text else type(exc).__name__)
        try:
            loader.done.emit(result, error)
        except RuntimeError:
            pass    # the window was closed and deleted meanwhile
    threading.Thread(target=run, name=name, daemon=True).start()


class CityDialog(QDialog):
    """Which cities to mark, and how the markers and names look."""

    #: (content path "capitals" | "cities" | "named_cities" | "city_style", value, commit),
    #: or ("content", {key: value, ...}, commit) for several at once.
    changed = Signal(str, object, bool)
    resetAll = Signal()

    #: Marker buttons show the shape itself; the tooltip names it.
    MARKER_GLYPHS = {"o": "●", "s": "■", "^": "▲", "D": "◆", "*": "★"}
    CHECK_MS = 400

    def __init__(self, content: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Cities")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(1080)
        self._content = content
        self._places: Dict[str, Any] = {}          # scale -> [(name, keys)]
        self._place_errors: Dict[str, str] = {}
        self._loading_scale: Optional[str] = None
        self._loader = _Loader()
        self._loader.done.connect(self._on_places, Qt.QueuedConnection)
        self._check_timer = QTimer(self)
        self._check_timer.setSingleShot(True)
        self._check_timer.setInterval(self.CHECK_MS)
        self._check_timer.timeout.connect(self._check_names)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)
        root.addWidget(C.label("Cities", T.TITLE))
        root.addWidget(C.label(
            "Places come from Natural Earth. Low and Medium detail use its 1:50m set "
            "(about 1,250 places); High uses the 1:10m set (about 7,300), which "
            "finds more cities and smaller towns.", T.LABEL_SMALL, wrap=True))

        cols = QHBoxLayout()
        cols.setSpacing(14)
        left = QVBoxLayout()
        left.setSpacing(10)

        # -- what to show ------------------------------------------------------
        show = C.Card("Show")
        show.body.setContentsMargins(14, 12, 14, 12)
        show.body.setSpacing(8)
        chips = QHBoxLayout()
        chips.setSpacing(8)
        self.capitals_chip = C.ToggleChip("Capitals", False, "National capitals", height=30)
        self.capitals_chip.clicked.connect(lambda on: self.changed.emit("capitals", bool(on), True))
        self.cities_chip = C.ToggleChip("Cities", False,
                                        "Cities with at least the population below", height=30)
        self.cities_chip.clicked.connect(lambda on: self.changed.emit("cities", bool(on), True))
        self.named_chip = C.ToggleChip("By name", False,
                                       "The cities listed under By name", height=30)
        self.named_chip.clicked.connect(
            lambda on: self.changed.emit("named_cities", bool(on), True))
        for chip in (self.capitals_chip, self.cities_chip, self.named_chip):
            chips.addWidget(chip, 1)
        show.body.addLayout(chips)
        show.body.addWidget(C.label("Cities with at least", T.LABEL))
        self.min_pop = C.Segmented(
            [(text, n) for n, text in cg.CITY_POPULATIONS], 1000000, height=28,
            tips=[f"Cities with {n:,} people or more" for n, _t in cg.CITY_POPULATIONS])
        self.min_pop.changed.connect(lambda v: self._set_city_style("min_pop", v, True))
        show.body.addWidget(self.min_pop)
        left.addWidget(show)

        # -- by name -------------------------------------------------------------
        named = C.Card("By name")
        named.body.setContentsMargins(14, 12, 14, 12)
        named.body.setSpacing(8)
        self.names_edit = QPlainTextEdit()
        self.names_edit.setStyleSheet(T.EDIT.replace("QLineEdit", "QPlainTextEdit"))
        self.names_edit.setFixedHeight(64)
        self.names_edit.setPlaceholderText("New York, London, São Paulo")
        self.names_edit.setToolTip(
            "City names, separated by commas or new lines. Case and accents "
            "don't matter; 'Washington, D.C.' is recognized as one name. When "
            "several places share a name, the largest is shown (Sydney, "
            "Australia, not Sydney, Nova Scotia).")
        self.names_edit.textChanged.connect(self._on_names_typed)
        named.body.addWidget(self.names_edit)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self.only_btn = _small_button(
            "Show only these", self._show_only_names,
            "Show just these cities: switches Capitals and Cities off")
        self.add_btn = _small_button(
            "Add to map", self._add_names,
            "Show these cities as well as the capitals and cities already shown")
        self.clear_names_btn = _small_button("Clear", self._clear_names,
                                             "Remove every name from the list")
        buttons.addWidget(self.only_btn)
        buttons.addWidget(self.add_btn)
        buttons.addStretch(1)
        buttons.addWidget(self.clear_names_btn)
        named.body.addLayout(buttons)
        self.names_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.names_note.setFixedHeight(3 * 18)
        named.body.addWidget(self.names_note)
        left.addWidget(named)
        left.addStretch(1)
        cols.addLayout(left, 1)

        # -- markers -----------------------------------------------------------
        marks = C.Card("Markers")
        marks.body.setContentsMargins(14, 12, 14, 12)
        marks.body.setSpacing(8)
        self.marker = C.Segmented(
            [(self.MARKER_GLYPHS[m], m) for _n, m in cg.CITY_MARKERS], "o", height=28,
            tips=[name for name, _m in cg.CITY_MARKERS])
        self.marker.changed.connect(lambda v: self._set_city_style("marker", v, True))
        marks.body.addLayout(_labelled("Shape", self.marker, 64))
        self.marker_size = C.SliderField("Size", 5.0, cg.CITY_SIZE_MIN, cg.CITY_SIZE_MAX,
                                         decimals=1, suffix=" pt", log=True, inline=True,
                                         tip="Marker size in points. With Scale by population, "
                                             "this is the size of a city of 1 million.")
        self.marker_size.name.setFixedWidth(64)
        self.marker_size.valueChanged.connect(lambda v: self._set_city_style("size", v, False))
        self.marker_size.committed.connect(lambda v: self._set_city_style("size", v, True))
        marks.body.addWidget(self.marker_size)
        self.scale_chip = C.ToggleChip(
            "Scale by population", False,
            "Marker area grows with population: a city of 4 million gets twice the "
            "width of a city of 1 million (from half to four times the size)", height=28)
        self.scale_chip.clicked.connect(lambda on: self._set_city_style("scale", bool(on), True))
        marks.body.addLayout(_labelled("", self.scale_chip, 64))
        self.face = C.ColorSwatch(28)
        self.face.clicked.connect(lambda: self._pick("color", "Marker color"))
        self.face_reset = _small_button("Reset", lambda: self._set_city_style("color", None, True),
                                        "Marker color from the map style")
        marks.body.addLayout(_labelled("Fill", _swatch_with_reset(self.face, self.face_reset), 64))
        self.edge = C.ColorSwatch(28)
        self.edge.clicked.connect(lambda: self._pick("edge", "Marker edge color", allow_none=True))
        self.edge_reset = _small_button("Reset", lambda: self._set_city_style("edge", None, True),
                                        "Edge color from the map style")
        marks.body.addLayout(_labelled("Edge", _swatch_with_reset(self.edge, self.edge_reset), 64))
        self.edge_width = C.SliderField("Edge", 0.5, cg.CITY_EDGE_MIN, cg.CITY_EDGE_MAX,
                                        decimals=2, suffix=" pt", inline=True,
                                        tip="Edge line width in points")
        self.edge_width.name.setFixedWidth(64)
        self.edge_width.valueChanged.connect(lambda v: self._set_city_style("edge_width", v, False))
        self.edge_width.committed.connect(lambda v: self._set_city_style("edge_width", v, True))
        marks.body.addWidget(self.edge_width)
        self.alpha = C.SliderField("Opacity", 0.9, cg.CITY_ALPHA_MIN, cg.CITY_ALPHA_MAX,
                                   decimals=2, inline=True,
                                   tip="1 is solid; lower values let the map show through")
        self.alpha.name.setFixedWidth(64)
        self.alpha.valueChanged.connect(lambda v: self._set_city_style("alpha", v, False))
        self.alpha.committed.connect(lambda v: self._set_city_style("alpha", v, True))
        marks.body.addWidget(self.alpha)
        marks.body.addStretch(1)
        cols.addWidget(marks, 1)

        # -- names on the map --------------------------------------------------------
        names = C.Card("Names on the map")
        names.body.setContentsMargins(14, 12, 14, 12)
        names.body.setSpacing(8)
        self.labels_chip = C.ToggleChip("Show city names", False,
                                        "Write each city's name beside its marker", height=30)
        self.labels_chip.clicked.connect(lambda on: self._set_city_style("labels", bool(on), True))
        names.body.addWidget(self.labels_chip)
        self.label_size = C.SliderField("Size", 7.0, cg.CITY_LABEL_MIN, cg.CITY_LABEL_MAX,
                                        decimals=1, suffix=" pt", inline=True,
                                        tip="Name size in points")
        self.label_size.name.setFixedWidth(84)
        self.label_size.valueChanged.connect(lambda v: self._set_city_style("label_size", v, False))
        self.label_size.committed.connect(lambda v: self._set_city_style("label_size", v, True))
        names.body.addWidget(self.label_size)
        self.label_color = C.ColorSwatch(28)
        self.label_color.clicked.connect(lambda: self._pick("label_color", "Name color"))
        self.label_color_reset = _small_button(
            "Reset", lambda: self._set_city_style("label_color", None, True),
            "Name color from the map style")
        names.body.addLayout(_labelled("Color", _swatch_with_reset(
            self.label_color, self.label_color_reset), 84))
        self.label_bg = C.Segmented(
            list(cg.CITY_LABEL_BGS), "none", height=28,
            tips=["Names straight on the map",
                  "A rounded box behind each name",
                  "An outline around the letters, like most printed maps"])
        self.label_bg.changed.connect(lambda v: self._set_city_style("label_bg", v, True))
        names.body.addLayout(_labelled("Background", self.label_bg, 84))
        self.label_bg_color = C.ColorSwatch(28)
        self.label_bg_color.clicked.connect(
            lambda: self._pick("label_bg_color", "Name background color"))
        self.label_bg_reset = _small_button(
            "Reset", lambda: self._set_city_style("label_bg_color", None, True),
            "Background color from the map style")
        names.body.addLayout(_labelled("Bg color", _swatch_with_reset(
            self.label_bg_color, self.label_bg_reset), 84))
        self.label_bg_alpha = C.SliderField("Bg opacity", 0.8, 0.0, 1.0, decimals=2, inline=True,
                                            tip="Opacity of the box or outline behind names")
        self.label_bg_alpha.name.setFixedWidth(84)
        self.label_bg_alpha.valueChanged.connect(
            lambda v: self._set_city_style("label_bg_alpha", v, False))
        self.label_bg_alpha.committed.connect(
            lambda v: self._set_city_style("label_bg_alpha", v, True))
        names.body.addWidget(self.label_bg_alpha)
        names.body.addStretch(1)
        cols.addWidget(names, 1)
        root.addLayout(cols, 1)

        self.off_note = C.label("Switch on Capitals, Cities or By name to see markers on the map.",
                                f"color: {T.ACCENT_LIGHT}; font-size: 12px;", wrap=True)
        root.addWidget(self.off_note)
        footer = QHBoxLayout()
        self.reset_all_btn = C.ghost_button(
            "Reset all", lambda: self.resetAll.emit(),
            "Default marker and name style (which cities are shown doesn't change)")
        C.danger_style(self.reset_all_btn)
        footer.addWidget(self.reset_all_btn)
        footer.addStretch(1)
        done = C.primary_button("Done", self.close)
        done.setDefault(True)
        footer.addWidget(done)
        root.addLayout(footer)
        self._names_shown: List[str] = []
        self.sync(content)
        _fit_height(self)

    # ------------------------------------------------------------------ sync
    def sync(self, content: Dict[str, Any]):
        """Show `content`'s city settings; emits nothing."""
        self._content = content
        cs = cg.city_spec(content)
        colors = cg.city_colors(content)
        self.capitals_chip.set_checked_silent(bool(content.get("capitals")))
        self.cities_chip.set_checked_silent(bool(content.get("cities")))
        self.named_chip.set_checked_silent(bool(content.get("named_cities")))
        self.named_chip.setEnabled(bool(cs["names"]) or bool(content.get("named_cities")))
        self.min_pop.set_value(cs["min_pop"])
        self.min_pop.setEnabled(bool(content.get("cities")))
        if cs["names"] != self._names_shown:
            # Only replace the text when the list really changed (e.g. undo), so
            # typing isn't disturbed.
            self._names_shown = list(cs["names"])
            if [n.casefold() for n in self._typed_names()] != [n.casefold() for n in cs["names"]]:
                blocked = self.names_edit.blockSignals(True)
                self.names_edit.setPlainText(", ".join(cs["names"]))
                self.names_edit.blockSignals(blocked)
        self.clear_names_btn.setEnabled(bool(cs["names"]) or bool(self._typed_names()))
        labels = cs["labels"]
        self.labels_chip.set_checked_silent(labels)
        self.label_size.set_value(cs["label_size"])
        self.label_color.set_color(colors["label"], auto=not cs["label_color"])
        self.label_color_reset.setEnabled(labels and bool(cs["label_color"]))
        self.label_bg.set_value(cs["label_bg"])
        self.label_bg_color.set_color(colors["label_bg"], auto=not cs["label_bg_color"])
        self.label_bg_alpha.set_value(cs["label_bg_alpha"])
        has_bg = labels and cs["label_bg"] != "none"
        for w in (self.label_size, self.label_color, self.label_bg):
            w.setEnabled(labels)
        for w in (self.label_bg_color, self.label_bg_alpha):
            w.setEnabled(has_bg)
        self.label_bg_reset.setEnabled(has_bg and bool(cs["label_bg_color"]))
        self.marker.set_value(cs["marker"])
        self.marker_size.set_value(cs["size"])
        self.scale_chip.set_checked_silent(cs["scale"])
        self.face.set_color(colors["color"], auto=not cs["color"])
        self.face_reset.setEnabled(bool(cs["color"]))
        self.edge.set_color(colors["edge"], auto=not cs["edge"])
        self.edge_reset.setEnabled(bool(cs["edge"]))
        self.edge_width.set_value(cs["edge_width"])
        self.edge_width.setEnabled(colors["edge"] != cg.NO_FILL)
        self.alpha.set_value(cs["alpha"])
        self.off_note.setVisible(not cg.any_cities(content))
        # Reset all is about looks: the names and the population limit stay.
        kept = ("names", "min_pop")
        style = {k: v for k, v in cs.items() if k not in kept}
        default = {k: v for k, v in cg.DEFAULT_CONTENT["city_style"].items() if k not in kept}
        self.reset_all_btn.setEnabled(style != default)
        self._check_names()

    # --------------------------------------------------------------- styling
    def _set_city_style(self, key: str, value, commit: bool):
        cs = cg.city_spec(self._content)
        if key in ("size", "edge_width", "alpha", "label_size", "label_bg_alpha"):
            value = float(value)
        cs[key] = value
        self.changed.emit("city_style", cs, commit)

    def _pick(self, key: str, title: str, allow_none: bool = False):
        role = {"color": "color", "edge": "edge", "label_color": "label",
                "label_bg_color": "label_bg"}[key]
        start = cg.city_colors(self._content)[role]
        color = ColorPickerDialog.get_color(start, title, self, allow_none=allow_none)
        if color:
            self._set_city_style(key, color, True)

    # ------------------------------------------------------------------ names
    def _scale(self) -> str:
        return cg.city_scale(self._content)

    def _known(self) -> set:
        places = self._places.get(self._scale()) or []
        return {k for _name, keys in places for k in keys}

    def _typed_names(self) -> List[str]:
        from esdtools.maps import naturalearth
        return naturalearth.split_names(self.names_edit.toPlainText(), self._known())

    def _apply_names(self, only: bool):
        names = self._typed_names()
        cs = cg.city_spec(self._content)
        cs["names"] = names
        update = {"city_style": cs, "named_cities": bool(names)}
        if only:
            update.update(capitals=False, cities=False)
        self.changed.emit("content", update, True)       # one undo step

    def _show_only_names(self):
        self._apply_names(only=True)

    def _add_names(self):
        self._apply_names(only=False)

    def _clear_names(self):
        blocked = self.names_edit.blockSignals(True)
        self.names_edit.setPlainText("")
        self.names_edit.blockSignals(blocked)
        self._apply_names(only=False)

    def _on_names_typed(self):
        self._place_errors.clear()        # a failed look-up is tried again
        self._check_timer.start()

    def _load_places(self, scale: str):
        if self._loading_scale or scale in self._places:
            return
        self._loading_scale = scale
        from esdtools.maps import naturalearth
        _load_in_background(self._loader, lambda: naturalearth.load_places(scale),
                            "city-names")

    def _on_places(self, places, error: str):
        scale, self._loading_scale = self._loading_scale, None
        if places is None:
            self._place_errors[scale] = error or "no places"
        else:
            self._places[scale] = places
            self._place_errors.pop(scale, None)
        self._check_names()

    def _check_names(self):
        """Say which typed names were found (loads the place list if needed)."""
        from esdtools.maps import naturalearth
        self._check_timer.stop()
        typed = self._typed_names()
        applied = cg.city_spec(self._content)["names"]
        pending = [n.casefold() for n in typed] != [n.casefold() for n in applied]
        for btn in (self.only_btn, self.add_btn):
            btn.setEnabled(bool(typed) or bool(applied))
        self.clear_names_btn.setEnabled(bool(typed) or bool(applied))
        if not typed:
            self.names_note.setText("Type city names, then click Show only these or Add to map.")
            return
        scale = self._scale()
        if scale not in self._places:
            if scale in self._place_errors:
                text = f"Couldn't check the names: {self._place_errors[scale]}"
            else:
                self._load_places(scale)
                text = "Checking the names…"
        else:
            found, missing = naturalearth.match_names(typed, self._places[scale])
            extra = sum(len(v) - 1 for v in found.values())
            text = f"Found {len(found)} of {len(typed)}"
            if extra:
                text += f" ({extra} more place{'s' if extra != 1 else ''} share a name)"
            text += "." if not missing else ". Not found: " + ", ".join(missing[:6]) + (
                "…" if len(missing) > 6 else "") + "."
            if missing and scale == "50m":
                text += " High detail knows more places."
        if pending:
            text += " Not applied yet."
        self.names_note.setText(text)


# ---------------------------------------------------------------------------
# Day & night
# ---------------------------------------------------------------------------
class DayNightDialog(QDialog):
    """The time the map shows, and how night is drawn."""

    #: ("night", new night settings, commit)
    changed = Signal(str, object, bool)
    #: Day and night switched on or off.
    showToggled = Signal(bool)
    #: "local" or "utc": which zone times are typed in.
    zoneChanged = Signal(str)

    #: (label, hours, tooltip)
    STEPS = (("−1 d", -24, "One day earlier"), ("−1 h", -1, "One hour earlier"),
             ("Now", 0, "The current time"), ("+1 h", 1, "One hour later"),
             ("+1 d", 24, "One day later"))

    def __init__(self, content: Dict[str, Any], zone: str = "local", parent=None):
        super().__init__(parent)
        self.setWindowTitle("Day & night")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(440)
        self._content = content
        self._zone = zone if zone in ("local", "utc") else "local"

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)
        head = QHBoxLayout()
        head.addWidget(C.label("Day & night", T.TITLE), 1)
        self.show_chip = C.ToggleChip("Show", False, "Shade the part of the Earth where "
                                      "it is night at the chosen time", height=30)
        self.show_chip.setFixedWidth(90)
        self.show_chip.clicked.connect(lambda on: self.showToggled.emit(bool(on)))
        head.addWidget(self.show_chip)
        root.addLayout(head)

        when = C.Card("Time")
        when.body.setContentsMargins(14, 12, 14, 12)
        when.body.setSpacing(8)
        self.zone_seg = C.Segmented([("Local", "local"), ("UTC", "utc")], self._zone,
                                    height=30,
                                    tips=["Enter the time in this computer's time zone",
                                          "Enter the time in UTC"])
        self.zone_seg.changed.connect(self._on_zone)
        when.body.addWidget(self.zone_seg)
        self.night_time = C.DateTimeField(32)
        self.night_time.changed.connect(self._on_time)
        when.body.addWidget(self.night_time)
        steps = QHBoxLayout()
        steps.setSpacing(6)
        self.steps: Dict[int, Any] = {}
        for text, hours, tip in self.STEPS:
            btn = C.ghost_button(text, lambda _=False, h=hours: self._step(h), tip,
                                 height=28, pad_x=4)
            btn.setStyleSheet(T.ghost_qss(font_size=12, pad_x=4))
            btn.setMinimumWidth(44)
            steps.addWidget(btn, 1)
            self.steps[hours] = btn
        when.body.addLayout(steps)
        self.note = C.label("", T.LABEL_SMALL, wrap=True)
        self.note.setFixedHeight(2 * 18)
        when.body.addWidget(self.note)
        root.addWidget(when)

        look = C.Card("Look")
        look.body.setContentsMargins(14, 12, 14, 12)
        look.body.setSpacing(8)
        self.shade = C.SliderField("Shade", 0.4, 0.0, cg.SHADE_MAX, decimals=2, inline=True,
                                   tip="How dark the night side is drawn (0 for none)")
        self.shade.name.setFixedWidth(52)
        self.shade.valueChanged.connect(lambda v: self._set("shade", v, False))
        self.shade.committed.connect(lambda v: self._set("shade", v, True))
        look.body.addWidget(self.shade)
        self.lights_chip = C.ToggleChip(
            "Night lights (NASA)", False,
            "NASA's Earth at Night (Black Marble 2016) on the night side, fading in "
            "through twilight. Downloaded on first use; High detail uses a larger image.",
            height=30)
        self.lights_chip.clicked.connect(lambda on: self._set("lights", bool(on), True))
        look.body.addWidget(self.lights_chip)
        self.lights = C.SliderField("Lights", 1.0, 0.1, 1.0, decimals=2, inline=True,
                                    tip="Opacity of the night-lights image; below 1 "
                                        "the map shows through")
        self.lights.name.setFixedWidth(52)
        self.lights.valueChanged.connect(lambda v: self._set("lights_opacity", v, False))
        self.lights.committed.connect(lambda v: self._set("lights_opacity", v, True))
        look.body.addWidget(self.lights)
        self.lights_note = C.label("", T.LABEL_SMALL, wrap=True)
        look.body.addWidget(self.lights_note)
        root.addWidget(look)
        root.addStretch(1)

        footer = QHBoxLayout()
        self.reset_btn = C.ghost_button(
            "Reset look", self._reset_look,
            "Default shade, night lights off and fully opaque (the time is kept)")
        C.danger_style(self.reset_btn)
        footer.addWidget(self.reset_btn)
        footer.addStretch(1)
        done = C.primary_button("Done", self.close)
        done.setDefault(True)
        footer.addWidget(done)
        root.addLayout(footer)
        self.sync(content)
        _fit_height(self)

    @staticmethod
    def utc_offset(local: _dt.datetime) -> str:
        minutes = int((local.utcoffset() or _dt.timedelta()).total_seconds() // 60)
        sign = "+" if minutes >= 0 else "−"
        h, m = divmod(abs(minutes), 60)
        return f"UTC{sign}{h}" + (f":{m:02d}" if m else "")

    def zone(self) -> str:
        return self._zone

    def sync(self, content: Dict[str, Any]):
        """Show `content`'s day-and-night settings; emits nothing."""
        from esdtools.maps import nightlights
        self._content = content
        on = bool(content.get("daynight"))
        spec = cg.night_spec(content)
        self.show_chip.set_checked_silent(on)
        when = cg.night_time(content)                       # aware, UTC
        local = when.astimezone()
        shown = local if self._zone == "local" else when
        self.night_time.set_value(shown.replace(tzinfo=None))
        self.zone_seg.set_value(self._zone)
        self.zone_seg.button_for("local").setText(f"Local ({self.utc_offset(local)})")
        sun_lat, sun_lon = nightlights.sun_position(when)
        other = (f"{when:%Y-%m-%d %H:%M} UTC" if self._zone == "local"
                 else f"{local:%Y-%m-%d %H:%M} local")
        self.note.setText(f"= {other}. The sun is overhead at "
                          f"{pj.fmt_lat(round(sun_lat, 1))}, {pj.fmt_lon(round(sun_lon, 1))}.")
        self.shade.set_value(spec["shade"])
        self.lights_chip.set_checked_silent(spec["lights"])
        self.lights.set_value(spec["lights_opacity"])
        from esdtools.maps import image_store
        self.lights_note.setText(
            f"Low and Medium detail use NASA's 3,600 \u00D7 1,800 image; High detail "
            f"uses the 13,500 \u00D7 6,750 one and asks before downloading it. Maps "
            f"draw it from up to "
            f"{nightlights.pixels_text('high', image_store.detail())} pixels "
            f"(Images\u2026).")
        for w in (self.zone_seg, self.night_time, self.note, self.shade, self.lights_chip,
                  *self.steps.values()):
            w.setEnabled(on)
        self.lights.setEnabled(on and spec["lights"])
        d = cg.DEFAULT_CONTENT["night"]
        self.reset_btn.setEnabled(any(spec[k] != d[k]
                                      for k in ("shade", "lights", "lights_opacity")))

    def _reset_look(self):
        night = cg.night_spec(self._content)
        d = cg.DEFAULT_CONTENT["night"]
        for key in ("shade", "lights", "lights_opacity"):
            night[key] = d[key]
        self.changed.emit("night", night, True)

    def _set(self, key: str, value, commit: bool):
        night = cg.night_spec(self._content)
        night[key] = value
        if key == "lights" and value:
            night["lights_detail"] = None       # ask about a large download afresh
        self.changed.emit("night", night, commit)

    def _set_time(self, when: _dt.datetime):
        self._set("when", cg.format_night_time(when), True)

    def _on_time(self, wall: _dt.datetime):
        """A wall-clock time from the field, in the chosen zone."""
        if self._zone == "utc":
            self._set_time(wall.replace(tzinfo=_dt.timezone.utc))
        else:
            self._set_time(wall.astimezone())      # a naive time is taken as local

    def _step(self, hours: int):
        if hours == 0:
            self._set_time(_dt.datetime.now(_dt.timezone.utc))
        else:
            self._set_time(cg.night_time(self._content) + _dt.timedelta(hours=hours))

    def _on_zone(self, zone: str):
        self._zone = zone
        self.zoneChanged.emit(zone)
        self.sync(self._content)


# ---------------------------------------------------------------------------
# Downloaded images
# ---------------------------------------------------------------------------
class ImagesDialog(QDialog):
    """How much of the downloaded images maps draw, and what is on disk."""

    #: "full", "half" or "quarter"
    detailChanged = Signal(str)
    #: An image the user asked to delete ("relief:50m", ...).
    removeRequested = Signal(str)

    def __init__(self, detail: str, parent=None):
        from esdtools.maps import image_store
        from esdtools.maps import relief
        super().__init__(parent)
        self.setWindowTitle("Downloaded images")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(560)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)
        root.addWidget(C.label("Downloaded images", T.TITLE))
        root.addWidget(C.label(
            "Medium and High relief and NASA's night lights are downloaded once and "
            "kept whole in Cartopy's data folder. How much of that detail a map "
            "draws is up to you: less is quicker to draw, and only looks different "
            "when you zoom in a long way.", T.LABEL_SMALL, wrap=True))

        card = C.Card("Detail used when drawing")
        card.body.setContentsMargins(14, 12, 14, 12)
        card.body.setSpacing(8)
        self.detail_seg = C.Segmented(
            [("Full", "full"), ("Half", "half"), ("Quarter", "quarter")], detail,
            height=30, tips=[image_store.DETAIL_NOTES[k] for k in relief.DETAILS])
        self.detail_seg.changed.connect(self.detailChanged.emit)
        card.body.addWidget(self.detail_seg)
        self.detail_note = C.label("", T.LABEL_SMALL, wrap=True)
        self.detail_note.setFixedHeight(3 * 18)
        card.body.addWidget(self.detail_note)
        root.addWidget(card)

        disk = C.Card("On this computer")
        disk.body.setContentsMargins(14, 12, 14, 12)
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        self.rows: Dict[str, QLabel] = {}
        self.buttons: Dict[str, QPushButton] = {}
        for i, img in enumerate(image_store.images()):
            grid.addWidget(C.label(img.name, T.LABEL), i, 0)
            status = C.label("", T.LABEL_SMALL)
            grid.addWidget(status, i, 1)
            self.rows[img.key] = status
            btn = C.ghost_button("Delete", lambda _=False, k=img.key: self._remove(k),
                                 "Delete this image; it downloads again when next used",
                                 height=24, pad_x=8)
            btn.setStyleSheet(T.ghost_qss(font_size=12, pad_x=8))
            C.danger_style(btn)
            grid.addWidget(btn, i, 2)
            self.buttons[img.key] = btn
        grid.setColumnStretch(1, 1)
        disk.body.addLayout(grid)
        self.total = C.label("", T.LABEL_SMALL, wrap=True)
        disk.body.addWidget(self.total)
        root.addWidget(disk)
        root.addStretch(1)

        footer = QHBoxLayout()
        self.reset_btn = C.ghost_button(
            "Reset", lambda: self._reset_detail(),
            "The default detail (downloaded images are kept)")
        C.danger_style(self.reset_btn)
        footer.addWidget(self.reset_btn)
        footer.addStretch(1)
        done = C.primary_button("Done", self.close)
        done.setDefault(True)
        footer.addWidget(done)
        root.addLayout(footer)
        self._busy = ""
        self.refresh()
        _fit_height(self)

    def _reset_detail(self):
        from esdtools.maps import relief
        self.detail_seg.set_value(relief.DEFAULT_DETAIL)
        self.detailChanged.emit(relief.DEFAULT_DETAIL)

    def sync(self, _content: Dict[str, Any] = None):
        """Like the other side windows: show the current state (what is drawn
        from the images is an app setting, not part of the map's content)."""
        self.refresh()

    def set_busy(self, text: str):
        """A note about work in progress ("" when there is none)."""
        self._busy = text
        self.refresh()

    def _remove(self, key: str):
        from esdtools.maps import image_store
        img = next((i for i in image_store.images() if i.key == key), None)
        if img is None or not img.on_disk():
            return
        mb = max(1, round(img.bytes_on_disk() / 1e6))
        box = QMessageBox(self)
        box.setWindowTitle("Delete image")
        box.setIcon(QMessageBox.NoIcon)
        box.setText(f"Delete the stored {img.name.lower()} image?")
        box.setInformativeText(f"This frees about {mb} MB. The image is downloaded "
                               f"again the next time a map needs it.")
        box.setStandardButtons(QMessageBox.Ok | QMessageBox.Cancel)
        box.setDefaultButton(QMessageBox.Cancel)
        box.exec()
        if box.clickedButton() is box.button(QMessageBox.Ok):
            self.removeRequested.emit(key)

    def refresh(self):
        """Show the current setting and what is on disk; emits nothing."""
        from esdtools.maps import image_store
        from esdtools.maps import relief
        detail = image_store.detail()
        self.detail_seg.set_value(detail)
        note = image_store.DETAIL_NOTES[detail]
        medium = image_store.images()[0]
        size = medium.stored_size()
        if size is not None:
            w, h = relief.drawn_pixels(size[0], size[1], detail)
            note += f" Medium relief draws from {w:,} \u00D7 {h:,} pixels."
        self.detail_note.setText(note)
        for img in image_store.images():
            self.rows[img.key].setText(img.status())
            self.buttons[img.key].setEnabled(img.on_disk())
        total = max(0, round(image_store.total_bytes() / 1e6))
        try:
            folder = os.path.dirname(os.path.dirname(relief.relief_folder()))
        except Exception:  # noqa: BLE001
            folder = "Cartopy's data folder"
        self.total.setText(self._busy or f"{total} MB in total, in {folder}")


class DetailDialog(QDialog):
    """Detail (1:110m, 1:50m, 1:10m) for each group of map features."""

    #: (content path such as "line_scale", new value, commit)
    changed = Signal(str, object, bool)

    CHOICES = (("Auto", None), ("Low", "110m"), ("Medium", "50m"), ("High", "10m"))

    def __init__(self, content: Dict[str, Any], parent=None):
        super().__init__(parent)
        self.setWindowTitle("Detail")
        self.setModal(False)
        self.setStyleSheet(T.APP)
        self.setMinimumWidth(460)
        self._content = content

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(10)
        root.addWidget(C.label("Detail", T.TITLE))
        root.addWidget(C.label(
            "Which Natural Earth data each part of the map uses. Auto follows the "
            "Detail setting beside the map, so you can keep sharp coastlines over a "
            "coarser land fill, or the other way around.", T.LABEL_SMALL, wrap=True))

        self.segs: Dict[str, Any] = {}
        for key, name, tip in cg.SCALE_GROUPS:
            card = C.Card(name)
            card.body.setContentsMargins(14, 10, 14, 12)
            card.body.setSpacing(6)
            card.body.addWidget(C.label(tip, T.LABEL_SMALL, wrap=True))
            seg = C.Segmented(list(self.CHOICES), None, height=28,
                              tips=["Follow the Detail setting", "Natural Earth 1:110m",
                                    "Natural Earth 1:50m", "Natural Earth 1:10m"])
            seg.changed.connect(lambda v, k=key: self.changed.emit(k, v, True))
            card.body.addWidget(seg)
            self.segs[key] = seg
            root.addWidget(card)

        self.note = C.label("", T.LABEL_SMALL, wrap=True)
        self.note.setFixedHeight(2 * 18)
        root.addWidget(self.note)
        root.addStretch(1)
        footer = QHBoxLayout()
        self.reset_btn = C.ghost_button("All auto", self._reset,
                                        "Let every group follow the Detail setting")
        C.danger_style(self.reset_btn)
        footer.addWidget(self.reset_btn)
        footer.addStretch(1)
        done = C.primary_button("Done", self.close)
        done.setDefault(True)
        footer.addWidget(done)
        root.addLayout(footer)
        self.sync(content)
        _fit_height(self)

    def _reset(self):
        for key, _name, _tip in cg.SCALE_GROUPS:
            self.changed.emit(key, None, True)

    def sync(self, content: Dict[str, Any]):
        """Show `content`'s detail settings; emits nothing."""
        self._content = content
        names = {"110m": "Low", "50m": "Medium", "10m": "High"}
        for key, _name, _tip in cg.SCALE_GROUPS:
            self.segs[key].set_value(content.get(key))
        main = names.get(content.get("scale"), "Low")
        used = {"line_scale": cg.line_scale(content), "fill_scale": cg.fill_scale(content),
                "relief_scale": cg.relief_scale(content)}
        parts = ", ".join(f"{name.lower()} {names.get(used[key], '?').lower()}"
                          for key, name, _tip in cg.SCALE_GROUPS)
        self.note.setText(f"Detail is {main}. In use: {parts}.")
        self.reset_btn.setEnabled(any(content.get(k) for k, _n, _t in cg.SCALE_GROUPS))


