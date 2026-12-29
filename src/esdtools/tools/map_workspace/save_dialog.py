"""
save_dialog.py

Save figure's dialog: size, resolution, format, which part, and PDF and
SVG's shaded fields as vectors or one image.
"""
from __future__ import annotations

from esdtools import SETTINGS_ID as _SETTINGS_ID
from typing import Any, Dict, Optional, Tuple

from PySide6.QtCore import QSettings
from PySide6.QtWidgets import QLabel

from esdtools.render import map_render
from esdtools.ui import studio as studio_ui


#: The on-screen figure is drawn at this many logical pixels per inch
#: (map_render.render_view at 100 dpi), so its size in inches is the
#: canvas's size / SCREEN_PX_PER_IN.
SCREEN_PX_PER_IN = 100.0
#: See map_render.save_geometry (the figure is saved at the screen's size).
save_geometry = map_render.save_geometry


def make_save_dialog(S, state: Dict[str, Any], aspect: float, parent=None,
                     screen_in: Optional[Tuple[float, float]] = None, parts: bool = False,
                     shaded: bool = False, check=None):
    """Projection Studio's SaveFigureDialog, sized for this figure.

    Its own size note assumes Projection Studio's figure shape; here the
    height follows the map on screen (colorbars and titles included), so the
    note is worked out from that. Its choices are remembered with
    Plot Studio's settings.

    `check`: (run(width_in, true_size) -> findings, apply_fix(finding) -> made):
    the figure check in a right column (ui/figure_check_dialog.FigureCheckPanel),
    run again as the width, journal, text size and format change.
    """

    base = S.D.SaveFigureDialog

    class PlotSaveDialog(base):
        def _refresh(self, *_):
            aspect_now = self.__dict__.get("_aspect", aspect)
            fx = self._fx
            fmt = self.format_seg.value()
            _label, _ext, raster = fx.FORMATS[fmt]
            seg = self.__dict__.get("fields_seg")
            if seg is not None:
                seg.setEnabled(not raster)
            as_image = bool(seg is not None and not raster
                            and self.__dict__.get("fields_as_image"))
            # The resolution sets the picture's: the whole figure's, or in a
            # PDF or SVG the shaded fields' (Shaded fields: Image).
            self._sync_dpi(raster or as_image)
            jpeg = fmt == "jpg"
            self.bg_seg.setEnabled(not jpeg)
            if jpeg and self.bg_seg.value():
                self.bg_seg.set_value(False)
            opts = self.current_options()
            w_in = float(opts["width"])
            h_in = round(w_in * aspect_now, 2)
            screen = self.__dict__.get("_screen_in")
            # A vector file is the on-screen figure itself (see save_geometry):
            # its width is not a choice.
            field = self.__dict__.get("width_field")
            true = bool(self.__dict__.get("true_size"))
            if field is not None:
                field.setEnabled(raster or screen is None or true)
            if true:
                screen = None                  # (drawn at the width asked for)
                h_in = round(w_in * aspect_now, 2)
            if raster:
                text = (f"{int(round(w_in * opts['dpi'])):,} × "
                        f"{int(round(h_in * opts['dpi'])):,} pixels "
                        f"({w_in:g} × {h_in:g} in at {opts['dpi']} dpi): the figure exactly "
                        "as on screen, text and lines included, at this resolution.")
            elif as_image:
                size = (f"{screen[0]:.1f} × {screen[1]:.1f} in" if screen is not None
                        else f"{w_in:g} × {h_in:g} in")
                text = (f"{size}, vector: the map, lines, arrows and text stay sharp at any "
                        f"size; the shaded fields are one image at {opts['dpi']} dpi (a much "
                        "smaller file that opens faster).")
            elif screen is not None:
                text = (f"{screen[0]:.1f} × {screen[1]:.1f} in, vector: the figure exactly as "
                        "on screen. Scale it to any size (text and lines scale with it); "
                        "filled and gridded layers are embedded as they are drawn.")
            else:
                text = (f"{w_in:g} × {h_in:g} in, vector. Lines and text stay sharp at any "
                        "size; filled and gridded layers are embedded as they are drawn.")
            if true:
                text += (" True size: drawn at this width, so its text prints at its point "
                         "size; the map gets the room that is left.")
            if jpeg:
                text += " JPEG has no transparency."
            self.note.setText(text + self._tight_note(opts))

    dialog = PlotSaveDialog(state, QSettings(*_SETTINGS_ID), parent)
    dialog._aspect = aspect
    dialog._screen_in = screen_in
    for label in dialog.findChildren(QLabel):
        if label.text().startswith("Saves the map as it looks now"):
            label.setText("Saves the figure as it looks now: the map, the layers shown, "
                          "colorbars and titles, in the same shape as on screen.")
    dialog.part = "all"
    dialog.fields_as_image = False
    if parts:
        _add_part_choice(dialog)
    if shaded:
        _add_fields_choice(dialog)
    _add_journal_choice(dialog)
    dialog.check_panel = None
    if check is not None:
        _add_check_column(dialog, *check)
    dialog._refresh()
    return dialog


def _add_check_column(dialog, run, apply_fix) -> None:
    """The figure check beside the choices: the window wider, the choices in
    a left column, the check in a right one; the buttons stay along the foot."""
    from PySide6.QtWidgets import QHBoxLayout, QVBoxLayout, QWidget
    from esdtools.ui.figure_check_dialog import FigureCheckPanel
    root = dialog.layout()
    left = QWidget()
    lcol = QVBoxLayout(left)
    lcol.setContentsMargins(0, 0, 0, 0)
    lcol.setSpacing(root.spacing())
    # Everything but the last row (Cancel and Save) goes into the left column.
    while root.count() > 1:
        item = root.takeAt(0)
        if item.widget() is not None:
            lcol.addWidget(item.widget())
        elif item.layout() is not None:
            lay = item.layout()
            lay.setParent(None)
            lcol.addLayout(lay)
        elif item.spacerItem() is not None:
            lcol.addItem(item)
    lcol.addStretch(1)

    def set_width(inches: float) -> None:
        dialog.width_field.set_value(float(inches))
        dialog.width_field.valueChanged.emit(float(inches))

    def set_true_size() -> None:
        seg = getattr(dialog, "text_size_seg", None)
        if seg is not None:
            seg.set_value(True)
            seg.changed.emit(True)

    panel = FigureCheckPanel(run, apply_fix, set_width, set_true_size)
    panel.setFixedWidth(360)
    from PySide6.QtWidgets import QFrame
    T = studio_ui.studio().T
    rule = QFrame()                            # (a thin line between the two columns)
    rule.setFixedWidth(1)
    rule.setStyleSheet(f"background: {T.BORDER}; border: none;")
    row = QHBoxLayout()
    row.setSpacing(20)
    row.addWidget(left, 1)
    row.addWidget(rule)
    row.addWidget(panel)
    dialog.check_rule = rule
    root.insertLayout(0, row, 1)
    dialog.check_panel = panel

    def again(*_):
        panel.schedule(dialog.width_field.value(), bool(getattr(dialog, "true_size", False)))

    dialog.width_field.valueChanged.connect(again)
    dialog.format_seg.changed.connect(again)
    seg = getattr(dialog, "text_size_seg", None)
    if seg is not None:
        seg.changed.connect(again)
    dialog.setMinimumSize(0, 0)
    dialog.setMaximumSize(16777215, 16777215)
    dialog.adjustSize()
    dialog.setFixedSize(dialog.sizeHint())
    again()


def _add_journal_choice(dialog) -> None:
    """Save figure's Journal (its column widths: render/journals.py) and Text:
    scaled with the figure (drawn as on screen, then scaled to the width), or
    its true size (drawn at that width: text prints at its point size).
    Under Width; remembered."""
    from esdtools.render import journals as J
    C, T = studio_ui.studio().C, studio_ui.studio().T
    settings = QSettings(*_SETTINGS_ID)
    true = str(settings.value("figure/true_size", "false")).lower() in ("1", "true")
    dialog.true_size = true
    combo = C.combo([(words, key) for key, words, _w in J.JOURNALS],
                    J.journal_for(dialog.width_field.value()))
    combo.setFixedHeight(28)
    combo.setToolTip("A journal's column width (from its figure guide): the figure saved "
                     "that wide. Any width: the Width above, as you set it")
    seg = C.Segmented([("Scaled with the figure", False), ("True size", True)], true,
                      height=28, equal=True,
                      tips=["Drawn as on screen and scaled to the width: text and lines "
                            "shrink or grow with it",
                            "Drawn at the width: text prints at its point size (a 9 pt "
                            "label prints at 9 pt); the map takes the room that is left"])

    def pick_journal(_i=0):
        w = J.width_of(combo.currentData() or "custom")
        if w is not None:
            dialog.width_field.set_value(w)
            dialog.width_field.valueChanged.emit(w)     # (as typed: the check follows)
        dialog._refresh()

    def width_moved(_v=0.0):
        key = J.journal_for(dialog.width_field.value())
        if (combo.currentData() or "custom") != key:
            blocked = combo.blockSignals(True)
            combo.setCurrentIndex(max(0, combo.findData(key)))
            combo.blockSignals(blocked)

    def pick_text(value):
        dialog.true_size = bool(value)
        settings.setValue("figure/true_size", "true" if value else "false")
        dialog._refresh()

    combo.currentIndexChanged.connect(pick_journal)
    dialog.width_field.valueChanged.connect(width_moved)
    seg.changed.connect(pick_text)
    dialog.journal_combo, dialog.text_size_seg = combo, seg
    root = dialog.layout()
    at = root.indexOf(dialog.width_field) + 1
    root.insertWidget(at, C.label("Journal", T.LABEL_SMALL))
    root.insertWidget(at + 1, combo)
    root.insertWidget(at + 2, C.label("Text", T.LABEL_SMALL))
    root.insertWidget(at + 3, seg)
    dialog.setMinimumSize(0, 0)
    dialog.setMaximumSize(16777215, 16777215)
    dialog.adjustSize()
    dialog.setFixedSize(dialog.sizeHint())


def _add_fields_choice(dialog) -> None:
    """Save figure's "Shaded fields" (PDF and SVG): every contour band and
    cell a vector, or the shading embedded as one image at the chosen
    resolution (map_render.save, fields_as_image); remembered."""
    C, T = studio_ui.studio().C, studio_ui.studio().T
    settings = QSettings(*_SETTINGS_ID)
    saved = str(settings.value("figure/fields_as_image", "false")).lower() in ("1", "true")
    seg = C.Segmented([("Vector", False), ("Image", True)], saved, equal=True,
                      tips=["PDF and SVG: every contour band and grid cell a vector shape "
                            "(full quality at any zoom; big files for big grids)",
                            "PDF and SVG: the filled and gridded layers' shading as one image "
                            "at the resolution above; the map, lines, arrows and text stay "
                            "vectors (much smaller files)"])
    dialog.fields_as_image = saved

    def pick(value):
        dialog.fields_as_image = bool(value)
        settings.setValue("figure/fields_as_image", "true" if value else "false")
        dialog._refresh()

    seg.changed.connect(pick)
    dialog.fields_seg = seg
    root = dialog.layout()
    at = root.indexOf(dialog.note)
    at = at - 1 if at > 0 else root.count()
    root.insertSpacing(at, 4)
    root.insertWidget(at + 1, C.label("SHADED FIELDS (PDF, SVG)", T.SECTION))
    root.insertWidget(at + 2, seg)
    dialog.setMinimumSize(0, 0)
    dialog.setMaximumSize(16777215, 16777215)
    dialog.adjustSize()
    dialog.setFixedSize(dialog.sizeHint())


def _add_part_choice(dialog) -> None:
    """Save figure's "What": the whole figure, without its colorbars, or only
    the colorbars (map_render.SAVE_PARTS), above the size note; remembered."""
    C, T = studio_ui.studio().C, studio_ui.studio().T
    settings = QSettings(*_SETTINGS_ID)
    saved = str(settings.value("figure/part", "all") or "all")
    if saved not in map_render.SAVE_PARTS:
        saved = "all"
    seg = C.Segmented([(label, key) for key, label in map_render.SAVE_PARTS.items()], saved,
                      tips=["The figure as on screen: map, layers, colorbars and titles",
                            "The figure with no colorbar: the map takes their room",
                            "Only the colorbars, with their ticks and labels, at the size "
                            "they have in the figure"], equal=True)
    dialog.part = saved

    def pick(value):
        dialog.part = str(value)
        settings.setValue("figure/part", dialog.part)

    seg.changed.connect(pick)
    dialog.part_seg = seg
    root = dialog.layout()
    at = root.indexOf(dialog.note)
    at = at - 1 if at > 0 else root.count()       # before the spacing over the note
    root.insertSpacing(at, 4)
    root.insertWidget(at + 1, C.label("WHAT", T.SECTION))
    root.insertWidget(at + 2, seg)
    # The window was sized for its first contents: size it again.
    dialog.setMinimumSize(0, 0)
    dialog.setMaximumSize(16777215, 16777215)
    dialog.adjustSize()
    dialog.setFixedSize(dialog.sizeHint())
