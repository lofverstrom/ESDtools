"""
workspace_saving.py

MapWorkspace's saved views, the map's code (copy, export), Save figure and
the figure check before saving (a mixin).
"""
from __future__ import annotations

from esdtools import SETTINGS_ID as _SETTINGS_ID
import copy
import json
import os
from typing import Any, Dict, Optional, Tuple

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (
    QPushButton, QSizePolicy,
    QWidget,
)

from esdtools.core import settings as prefs

from esdtools.tools.map_workspace.save_dialog import SCREEN_PX_PER_IN, make_save_dialog, save_geometry


class WorkspaceSaving:
    """Saved views, the map's code, Save figure and its check."""

    # ======================================================================
    # Saved views and the map's code
    # ======================================================================
    def _build_views_card(self) -> QWidget:
        """Save current view, and the saved views to open or export: the
        bottom of the Map tab."""
        from PySide6.QtWidgets import QMenu
        C, T = self.S.C, self.S.T
        card = C.Card("Saved views")
        save = QPushButton("+   Save current view")
        save.setStyleSheet(T.ADD_BUTTON)
        save.setFixedHeight(40)
        save.setCursor(Qt.PointingHandCursor)
        from esdtools.tools.map_workspace import views as views_mod
        save.setToolTip("Keep the map as it is now: projection, view and map content. "
                        + views_mod.storage_tip())
        save.clicked.connect(self.save_current_view)
        card.body.addWidget(save)
        self.views_menu = QMenu(card)
        self.open_views_btn = C.ghost_button("Open a saved view  ▾", None,
                                             "Show one of the saved views")
        self.open_views_btn.setMenu(self.views_menu)
        self.export_views_btn = C.ghost_button("Export saved views",
                                               lambda: self.export_code(True),
                                               "All saved views as one Python script")
        # One under the other, each the card's whole width, so neither
        # text is ever cut short (side by side they had half each).
        for b in (self.open_views_btn, self.export_views_btn):
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            card.body.addWidget(b)
        self.views_panel.changed_views = self._update_views_card
        self._update_views_card()
        return card

    def _fill_views_menu(self):
        self.views_menu.clear()
        views = self.views_panel.views if self.views_panel is not None else []
        for i, st in enumerate(views):
            action = self.views_menu.addAction(str(st.get("name") or f"View {i + 1}"))
            action.triggered.connect(lambda _c=False, k=i: self.open_saved_view(k))
        if not views:
            self.views_menu.addAction("Nothing saved yet").setEnabled(False)
            return
        # Below them, Rename › each view.
        self.views_menu.addSeparator()
        rename = self.views_menu.addMenu("Rename")
        for i, st in enumerate(views):
            action = rename.addAction(str(st.get("name") or f"View {i + 1}"))
            action.triggered.connect(lambda _c=False, k=i: self.rename_saved_view(k))

    def _ask_view_name(self, title: str, name: str) -> Optional[str]:
        """A name typed for a saved view; None when cancelled."""
        from PySide6.QtWidgets import QInputDialog
        text, ok = QInputDialog.getText(self, title, "Name:", text=name)
        return text.strip() if ok else None

    def rename_saved_view(self, index: int):
        panel = self.views_panel
        if panel is None or not 0 <= index < len(panel.views):
            return
        old = str(panel.views[index].get("name") or "")
        name = self._ask_view_name("Rename saved view", old)
        if name and name != old and panel.rename_view(index, name):
            self._flash(f"Renamed to “{name}”.")

    def open_saved_view(self, index: int):
        panel = self.views_panel
        if panel is None or not 0 <= index < len(panel.views):
            return
        panel.active = index
        st = copy.deepcopy(panel.views[index])
        st.pop("name", None)
        self.open_view(st)
        panel.refresh()

    def _update_views_card(self):
        self._fill_views_menu()
        n = len(self.views_panel.views) if self.views_panel is not None else 0
        if getattr(self, "open_views_btn", None) is not None:
            self.open_views_btn.setText(f"Open a saved view ({n})  ▾" if n
                                        else "No saved views yet")
            self.open_views_btn.setEnabled(bool(n))
            self.export_views_btn.setEnabled(bool(n))

    def save_current_view(self):
        """Save the map as it is now, under a name you can change first."""
        if self.views_panel is None:
            return
        name = self._ask_view_name("Save current view", self.views_panel.default_name())
        if name is not None:                   # (Cancel: nothing saved)
            self.views_panel.save_current(name)

    def open_view(self, state: Dict[str, Any]):
        """Show a saved view (its shapes become Overlays items)."""
        if self.map_panel is None:
            return
        state = self._absorb_studio_shapes(self.S.cg.normalize(state))
        self._set_map_state(state)
        self._flash("Showing a saved view.")

    def _code_state(self) -> Dict[str, Any]:
        st = copy.deepcopy(self.map_panel.state())
        st["content"]["shapes"] = []
        return st

    def copy_code(self):
        """The map on its own, as a Python script, to the clipboard."""
        if self.map_panel is None:
            return
        try:
            code = self.S.cg.script([self._code_state()])
        except Exception as exc:                  # noqa: BLE001
            self._flash(f"Can't write this map as code: {exc}")
            return
        QGuiApplication.clipboard().setText(code)
        self._flash("Copied a script that draws this map to the clipboard.")

    def export_code(self, prefer_views: bool = False):
        """The export window: this map, or the saved views, as a Python script."""
        if self.map_panel is None:
            return
        views = self.views_panel.views if self.views_panel is not None else []
        dialog = self.S.D.ExportDialog(self._code_state(), views,
                                       QSettings(*_SETTINGS_ID), self,
                                       prefer_pins=bool(prefer_views))
        if dialog.exec() and dialog.saved_path:
            self._flash(f"Saved {dialog.saved_path}")

    # ======================================================================
    # Saving
    # ======================================================================
    def save_figure(self):
        """The Save figure window: format, resolution, width and background,
        then where. The figure is drawn and written in the background."""
        if not self._map_ok or self.map_panel is None:
            return
        screen = self.screen_figure_in()
        aspect = screen[1] / max(screen[0], 1e-6)
        check = (self.figure_findings, self.apply_check_fix) if prefs.get("save_check") else None
        dialog = make_save_dialog(self.S, self.map_panel.state(), aspect, self, screen,
                                  parts=self._has_colorbars(), shaded=self._has_shaded(),
                                  check=check)
        if not dialog.exec() or not dialog.path:
            return
        opts = dialog.options
        true = bool(getattr(dialog, "true_size", False))
        # (the check was beside the choices: looked at already, unless it has no window)
        if prefs.get("save_check") and getattr(dialog, "check_panel", None) is None:
            width = self.check_figure(float(opts["width"]), saving=True, true_size=true)
            if width is None:                        # Go back
                return
            opts = dict(opts, width=width)
        if true:
            # True size (Save figure › Text): drawn at the width it prints at.
            from esdtools.render import journals
            fig_w, fig_h = journals.true_size(screen, float(opts["width"]))
            dpi = float(opts["dpi"])
        else:
            # Drawn at the screen's size, so it looks exactly as it does there.
            fig_w, fig_h, dpi = save_geometry(screen, float(opts["width"]),
                                              float(opts["dpi"]), opts["format"])
        save_opts = self._save_options()
        alt = getattr(self, "alt_text_for_file", None)
        if callable(alt):
            save_opts["alt_text"] = alt()           # the file's own description
        self.saver.save(dialog.path, self.map_panel.state(), self._render_layers(), fig_w,
                        fig_h, dpi, save_opts,
                        transparent=bool(opts.get("transparent")), fmt=opts["format"],
                        part=getattr(dialog, "part", "all") if self._has_colorbars() else "all",
                        tight=bool(opts.get("tight")),
                        fields_as_image=bool(getattr(dialog, "fields_as_image", False)))
        self._saving.append(os.path.basename(dialog.path))
        self._show_saving()

    # -- the figure check (render/figure_check.py) ------------------------------------
    def figure_findings(self, width_in: float, true_size: bool = False) -> list:
        """What the figure check finds at `width_in` (Save figure's right column)."""
        from esdtools.render import figure_check as fc
        if not self._map_ok or self.map_panel is None:
            return []
        size = self.screen_figure_in()
        if true_size:                              # (drawn at the width it prints at)
            from esdtools.render import journals
            size = journals.true_size(size, width_in)
        own = getattr(self, "caption_state", None)
        sources = [os.path.basename(getattr(sp, "path", "") or "")
                   for sp in getattr(self, "_layers", []) or []]
        return fc.check(self.map_panel.state(), self._render_layers(), self._save_options(),
                        size, float(width_in), caption=own() if callable(own) else None,
                        sources=sources)

    def check_figure(self, width_in: Optional[float] = None,
                     saving: bool = False, true_size: bool = False) -> Optional[float]:
        """Look the figure over as it will print, `width_in` wide (Save figure's
        last width when not given). Saving: the window only when there is
        something to look at; the width to save at, or None to go back."""
        from PySide6.QtCore import Qt
        from PySide6.QtWidgets import QApplication

        from esdtools.ui.figure_check_dialog import FigureCheckDialog
        if not self._map_ok or self.map_panel is None:
            return width_in
        width = float(width_in or self._saved_width())
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            found = self.figure_findings(width, true_size)
        except Exception:                          # noqa: BLE001 - never stops saving
            found = []
        finally:
            QApplication.restoreOverrideCursor()
        if saving and not any(f.severity == "warning" for f in found):
            return width                    # (notes alone: Export ▾ › Check the figure shows them)
        dialog = FigureCheckDialog(found, width, self.apply_check_fix, saving, self)
        ok = dialog.exec()
        if not saving:
            return None
        return dialog.width_in if ok else None

    def apply_check_fix(self, finding) -> bool:
        """Make a figure check's fix: a layer's settings, the legend's, or the
        width Save figure starts at. True when made."""
        kind = finding.fix[0]
        if kind == "caption":                   # (written from the plot again)
            again = getattr(self, "write_caption_again", None)
            return bool(again(ask=False)) if callable(again) else False
        if kind == "width":
            self._remember_width(float(finding.fix[1]))
            return True
        if kind == "legend":
            op = getattr(self, "overlay_panel", None)
            if op is None or not hasattr(op, "_set_legend_many"):
                return False
            op._set_legend_many(dict(finding.fix[1]))
            return True
        if kind == "layer":
            index, values = int(finding.fix[1]), dict(finding.fix[2])
            layers = getattr(self, "_layers", []) or []
            if not 0 <= index < len(layers):
                return False
            panel = next((p for p in getattr(self, "_panels", []) or []
                          if getattr(p, "layer", None) is layers[index]), None)
            if panel is None:
                return False
            layers[index].settings.update(values)
            panel.reload()
            panel.changed.emit()
            return True
        return False

    def _saved_width(self) -> float:
        """The width Save figure last saved at (inches)."""

        from PySide6.QtCore import QSettings
        try:
            raw = QSettings(*_SETTINGS_ID).value("figure/options")
            return float((json.loads(raw) if raw else {}).get("width") or 10.0)
        except (TypeError, ValueError, AttributeError):
            return 10.0

    def _remember_width(self, width: float) -> None:
        """Save figure starts at this width next time."""

        from PySide6.QtCore import QSettings
        settings = QSettings(*_SETTINGS_ID)
        try:
            raw = settings.value("figure/options")
            data = json.loads(raw) if raw else {}
        except (TypeError, ValueError):
            data = {}
        if not isinstance(data, dict):
            data = {}
        data["width"] = float(width)
        settings.setValue("figure/options", json.dumps(data))

    def _has_colorbars(self) -> bool:
        """Whether the figure has a colorbar (Save figure then offers to save
        it alone, or the figure without it)."""
        try:
            layers = self._render_layers()
        except Exception:                          # noqa: BLE001 - none then
            return False
        return any(d.kind in ("filled", "gridded") and d.settings.get("colorbar", True)
                   and d.settings.get("shading", True) is not False for d in layers)

    def _has_shaded(self) -> bool:
        """Whether a filled or gridded layer is shaded (Save figure then offers
        its shading as an image in a PDF or SVG)."""
        try:
            layers = self._render_layers()
        except Exception:                          # noqa: BLE001 - none then
            return False
        return any(d.kind in ("filled", "gridded") and d.settings.get("shading", True)
                   is not False for d in layers)

    def screen_figure_in(self) -> Tuple[float, float]:
        """The on-screen figure's size in inches (see SCREEN_PX_PER_IN)."""
        size = self.view.canvas.size() if self.view is not None else None
        w = size.width() if size is not None else 0
        h = size.height() if size is not None else 0
        if w < 50 or h < 50:                    # not on screen: a usual shape
            return 10.0, 6.5
        return w / SCREEN_PX_PER_IN, h / SCREEN_PX_PER_IN

    def _show_saving(self):
        """Keep "Saving …" on the map (and the button) until every file is written."""
        if self._saving:
            more = f"  (+{len(self._saving) - 1} more)" if len(self._saving) > 1 else ""
            text = f"⤓  Saving {self._saving[0]}…{more}"
        else:
            text = ""
        if self.view is not None:
            self.view.set_saving(text)
        if self.save_btn is not None:
            self.save_btn.setText("⤓  Saving" if self._saving else "⤓  Save figure")
        if text:
            self.status.setText(text + "  Large figures and fine grids take a while.")

    def saving_started(self, name: str):
        """A file (e.g. a Python script) is being written: show "Saving …"."""
        self._saving.append(name)
        self._show_saving()

    def saving_done(self, name: str):
        if name in self._saving:
            self._saving.remove(name)
        self._show_saving()

    def _on_saved(self, path: str, error: str):
        name = os.path.basename(path)
        if name in self._saving:
            self._saving.remove(name)
        self._show_saving()
        self._flash(f"Couldn't save {path}: {error}" if error else f"Saved {path}")
