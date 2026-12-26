"""
app.py

Sketch Studio: flow diagrams, stylised arrows and shapes, in the look of
Plot Studio's other apps. One page to draw on (the palette on the left,
the canvas, the inspector on the right, a bar of the common actions above),
and Settings, How to, About and How to cite.

    sketch-studio [file.cpsketch]              (after pip install -e .)
    python -m esdtools.tools.sketch_studio [file.cpsketch]
"""
from __future__ import annotations

import os
import sys
from typing import List, Optional

from esdtools.tools.sketch_studio import model as M
from esdtools.tools.sketch_studio import prefs

APP_NAME = "Sketch Studio"
GROUPS = ("work", "app", "help")
#: Combining the selected shapes into one: (menu text, operation, tip).
COMBINE = (
    ("Merge into one shape", "union", "One shape, outlined round all of them"),
    ("Keep only the overlap", "intersect", "Just the part they all cover"),
    ("Cut the front ones out", "subtract",
     "The shapes in front cut out of the one at the back"),
    ("Exclude the overlap", "xor", "Everything but where they overlap"),
)


def new_sketch() -> M.Sketch:
    """A new sketch with the page Settings asks for."""
    doc = M.Sketch()
    doc.page.w = float(prefs.get("page_w"))
    doc.page.h = float(prefs.get("page_h"))
    doc.page.grid = float(prefs.get("grid"))
    doc.page.snap = bool(prefs.get("snap"))
    doc.page.show_grid = bool(prefs.get("show_grid"))
    return doc


def build_window(path: str = ""):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QGuiApplication, QIcon, QKeySequence
    from PySide6.QtWidgets import (
        QFileDialog, QHBoxLayout, QLabel, QLineEdit, QMenu, QMessageBox, QVBoxLayout, QWidget,
    )

    from esdtools.tools.registry import Registry, Tool
    from esdtools.tools.sketch_studio import painter as P
    from esdtools.tools.sketch_studio import svg as S
    from esdtools.tools.sketch_studio.canvas import Canvas
    from esdtools.tools.sketch_studio.controller import Controller
    from esdtools.tools.sketch_studio.panels import Inspector, ToolPalette
    from esdtools.ui import icons
    from esdtools.ui import theme as T
    from esdtools.ui.shell import AppShell
    from esdtools.ui.widgets import Card, GhostButton, IconButton, PrimaryButton, Switch, \
        show_toast

    class SketchStudio(AppShell):
        APP_KEY = "sketch_studio"

        def __init__(self, path: str = ""):
            super().__init__()
            self.setWindowTitle(APP_NAME)
            self.setWindowIcon(QIcon(icons.pixmap("shapes", T.ACCENT, 64)))
            self.setMinimumSize(1080, 680)
            self.ctl = Controller(new_sketch())
            self.ctl.message = self.say
            self.ctl.selection_changed = self._on_selection
            self.canvas = None
            self.inspector = None
            self.settings_page = None
            reg = Registry(GROUPS)
            reg.register(Tool("sketch", "Sketch", "shapes", "work", 10, self._build_sketch,
                              fold=True, tip="Draw  (the sidebar folds away for room: "
                                             "Ctrl/⌘+B brings it back)"))
            reg.register(Tool("settings", "Settings", "settings", "app", 10,
                              self._build_settings, lazy=True))
            reg.register(Tool("howto", "How to", "book", "help", 10, self._build_howto,
                              lazy=True))
            reg.register(Tool("about", "About", "info", "help", 20, self._build_about,
                              lazy=True))
            reg.register(Tool("cite", "How to cite", "quote", "help", 30, self._build_cite,
                              lazy=True))
            self.build_shell(APP_NAME, reg.tools(), logo="shapes")
            self._build_menus()
            self.resize(1500, 920)
            self.show_tool("sketch")
            start = path or (prefs.recent()[0] if prefs.get("reopen_last") and prefs.recent()
                             else "")
            if start and os.path.exists(start):
                self.open(start)
            self._refresh()

        # ==================================================================
        # The drawing page
        # ==================================================================
        def _build_sketch(self, _host):
            page = QWidget()
            page.setObjectName("Page")
            col = QVBoxLayout(page)
            col.setContentsMargins(12, 10, 12, 10)
            col.setSpacing(10)
            col.addWidget(self._build_bar())
            row = QHBoxLayout()
            row.setSpacing(10)
            self.tool_palette = ToolPalette(self.ctl)
            self.tool_palette.toolChosen.connect(self._tool_chosen)
            row.addWidget(self.tool_palette)
            frame = Card()
            # No drop shadow on this card: it would be redrawn with every move.
            frame.setGraphicsEffect(None)
            fl = QVBoxLayout(frame)
            fl.setContentsMargins(1, 1, 1, 1)
            fl.setSpacing(0)
            self.canvas = Canvas(self.ctl)
            self.canvas.family = QGuiApplication.font().family()
            self.canvas.changed.connect(self._on_change)
            self.canvas.zoomChanged.connect(self._on_zoom)
            self.canvas.status.connect(self._status)
            self.canvas.contextMenuAt.connect(self._show_context_menu)
            fl.addWidget(self.canvas, 1)
            self.status_line = QLabel("")
            self.status_line.setObjectName("Muted")
            self.status_line.setContentsMargins(12, 6, 12, 6)
            fl.addWidget(self.status_line)
            row.addWidget(frame, 1)
            self.inspector = Inspector(self.ctl)
            self.inspector.pageChanged.connect(self.canvas.update)
            self.inspector.fitPageRequested.connect(self.fit_page)
            row.addWidget(self.inspector)
            col.addLayout(row, 1)
            return page

        def _build_bar(self):
            card = Card()
            row = QHBoxLayout(card)
            row.setContentsMargins(12, 8, 12, 8)
            row.setSpacing(8)
            logo = QLabel()
            logo.setPixmap(icons.pixmap("shapes", T.ACCENT, 24))
            row.addWidget(logo)
            self.name_edit = QLineEdit()
            self.name_edit.setFixedHeight(32)
            self.name_edit.setMinimumWidth(150)
            self.name_edit.setMaximumWidth(260)
            self.name_edit.setToolTip("The sketch's name (also the file's, when saved)")
            self.name_edit.editingFinished.connect(self._rename)
            row.addWidget(self.name_edit, 1)
            row.addSpacing(6)
            self.undo_btn = IconButton("undo", "Undo  (⌘/Ctrl+Z)", 34)
            self.undo_btn.clicked.connect(self.ctl.undo)
            self.redo_btn = IconButton("redo", "Redo  (⌘/Ctrl+Shift+Z)", 34)
            self.redo_btn.clicked.connect(self.ctl.redo)
            row.addWidget(self.undo_btn)
            row.addWidget(self.redo_btn)
            row.addSpacing(6)
            align = GhostButton("Align", "align")
            align.setMenu(self.align_menu())
            row.addWidget(align)
            arrange = GhostButton("Arrange", "arrange")
            arrange.setMenu(self.arrange_menu())
            row.addWidget(arrange)
            row.addSpacing(10)
            for text, key, tip in (("Grid", "show_grid", "Show the grid's dots"),
                                   ("Snap", "snap", "Shapes and ends land on the grid")):
                sw = Switch(True, tip)
                sw.toggled.connect(lambda on, k=key: self._page_flag(k, on))
                lab = QLabel(text)
                lab.setObjectName("FieldLabel")
                row.addWidget(sw)
                row.addWidget(lab)
                setattr(self, f"{key}_switch", sw)
            row.addSpacing(10)
            out = IconButton("zoom_out", "Zoom out  (⌘/Ctrl+−)", 34)
            out.clicked.connect(lambda: self.canvas.zoom_by(1 / 1.25))
            row.addWidget(out)
            self.zoom_label = QLabel("100%")
            self.zoom_label.setObjectName("FieldLabel")
            self.zoom_label.setFixedWidth(46)
            self.zoom_label.setAlignment(Qt.AlignCenter)
            self.zoom_label.setToolTip("Click a zoom button; ⌘/Ctrl+1 for 100%")
            row.addWidget(self.zoom_label)
            zin = IconButton("zoom_in", "Zoom in  (⌘/Ctrl+=)", 34)
            zin.clicked.connect(lambda: self.canvas.zoom_by(1.25))
            row.addWidget(zin)
            fit = IconButton("fit", "Fit the page in view  (⌘/Ctrl+0)", 34)
            fit.clicked.connect(lambda: self.canvas.fit())
            row.addWidget(fit)
            row.addStretch()
            open_btn = GhostButton("Open", "folder")
            open_btn.clicked.connect(lambda: self.open())
            row.addWidget(open_btn)
            save_btn = GhostButton("Save", "file")
            save_btn.clicked.connect(lambda: self.save())
            row.addWidget(save_btn)
            self.export_btn = PrimaryButton("Export", "export", "chevron_down")
            self.export_btn.setToolTip("PNG, SVG or PDF; or copy as an image")
            menu = self.export_menu()
            self.export_btn.clicked.connect(
                lambda: menu.exec(self.export_btn.mapToGlobal(self.export_btn.rect().bottomLeft())))
            row.addWidget(self.export_btn)
            return card

        # -- menus ------------------------------------------------------------------
        def _add(self, menu, text, slot, keys: str = "", tip: str = ""):
            act = menu.addAction(text)
            if keys:
                act.setShortcut(QKeySequence(keys))
            if tip:
                act.setToolTip(tip)
            act.triggered.connect(lambda _c=False: slot())
            return act

        def align_menu(self) -> QMenu:
            m = QMenu(self)
            for text, how in (("Left edges", "left"), ("Centres across", "center"),
                              ("Right edges", "right"), ("Top edges", "top"),
                              ("Middles down", "middle"), ("Bottom edges", "bottom")):
                self._add(m, text, lambda h=how: self.ctl.align(h))
            m.addSeparator()
            self._add(m, "Spread evenly across", lambda: self.ctl.distribute("h"))
            self._add(m, "Spread evenly down", lambda: self.ctl.distribute("v"))
            m.addSeparator()
            self._add(m, "Same size as the first", lambda: self.ctl.same_size("both"))
            self._add(m, "Same width", lambda: self.ctl.same_size("w"))
            self._add(m, "Same height", lambda: self.ctl.same_size("h"))
            return m

        def arrange_menu(self, shortcuts: bool = False) -> QMenu:
            m = QMenu("&Arrange", self)
            k = (lambda s: s) if shortcuts else (lambda s: "")
            self._add(m, "Bring to front", lambda: self.ctl.reorder("front"), k("Ctrl+Shift+]"))
            self._add(m, "Bring forward", lambda: self.ctl.reorder("forward"), k("Ctrl+]"))
            self._add(m, "Send backward", lambda: self.ctl.reorder("backward"), k("Ctrl+["))
            self._add(m, "Send to back", lambda: self.ctl.reorder("back"), k("Ctrl+Shift+["))
            m.addSeparator()
            self._add(m, "Group", self.ctl.group, k("Ctrl+G"))
            self._add(m, "Ungroup", self.ctl.ungroup, k("Ctrl+Shift+G"))
            m.addSeparator()
            self._add(m, "Lock", lambda: self.ctl.lock(True), k("Ctrl+L"))
            self._add(m, "Unlock", lambda: self.ctl.lock(False), k("Ctrl+Shift+L"))
            m.addSeparator()
            self._add(m, "Turn 90°", lambda: self.ctl.rotate_by(90))
            self._add(m, "Flip left to right", lambda: self.ctl.flip("h"))
            self._add(m, "Flip upside down", lambda: self.ctl.flip("v"))
            return m

        def shape_menu(self) -> QMenu:
            """Combining the selected shapes (the menu bar's Shape menu)."""
            m = QMenu("S&hape", self)
            for k, (text, op, tip) in enumerate(COMBINE):
                act = self._add(m, text, lambda o=op: self.combine(o),
                                "Ctrl+Shift+M" if op == "union" else "", tip)
                if op == "union":
                    act.setIcon(icons.icon("merge", T.TEXT, 16))
            m.addSeparator()
            self._add(m, "Line tool", lambda: self.tool_palette.choose("line", ""))
            self._add(m, "Freeform tool", lambda: self.tool_palette.choose("freeform", ""))
            return m

        def context_menu(self) -> QMenu:
            """The right-click menu, for what is selected (or the page)."""
            m = QMenu(self)
            ctl = self.ctl
            if ctl.selection:
                n = len(ctl.combinable())
                for text, op, tip in COMBINE:
                    act = self._add(m, text, lambda o=op: self.combine(o), tip=tip)
                    act.setEnabled(n >= 2)
                    if op == "union":
                        act.setIcon(icons.icon("merge", T.TEXT, 16))
                        if n < 2:
                            act.setToolTip("Select two shapes or more (Shift-click) to merge "
                                           "them")
                m.addSeparator()
                self._add(m, "Cut", self.cut)
                self._add(m, "Copy", self.copy)
                self._add(m, "Paste", self.paste)
                self._add(m, "Duplicate", ctl.duplicate)
                self._add(m, "Delete", ctl.delete)
                m.addSeparator()
                if len(ctl.selection) > 1:
                    self._add(m, "Group", ctl.group)
                if any(i.group for i in ctl.selected()):
                    self._add(m, "Ungroup", ctl.ungroup)
                self._add(m, "Bring to front", lambda: ctl.reorder("front"))
                self._add(m, "Send to back", lambda: ctl.reorder("back"))
                m.addSeparator()
                locked = any(i.locked for i in ctl.selected())
                self._add(m, "Unlock" if locked else "Lock", lambda: ctl.lock(not locked))
            else:
                self._add(m, "Paste", self.paste)
                self._add(m, "Select all", ctl.select_all)
                m.addSeparator()
                self._add(m, "Fit the page to the drawing", self.fit_page)
            return m

        def _show_context_menu(self, pos):
            self.context_menu().exec(pos)

        def combine(self, op: str):
            if self.canvas is not None:
                self.canvas.commit_edit()
            self.ctl.combine(op)

        def _tool_chosen(self, *_a):
            if self.canvas is not None:
                self.canvas.setFocus()
                self.canvas.status.emit(self.canvas._tool_hint())

        def export_menu(self) -> QMenu:
            m = QMenu(self)
            self._add(m, "PNG image…", lambda: self.export("png"))
            self._add(m, "SVG (vector)…", lambda: self.export("svg"))
            self._add(m, "PDF (vector)…", lambda: self.export("pdf"))
            m.addSeparator()
            self._add(m, "Copy as image", self.copy_image)
            return m

        def _build_menus(self):
            from PySide6.QtWidgets import QMenuBar
            bar = QMenuBar(self)
            self.setMenuBar(bar)
            m = bar.addMenu("&File")
            self._add(m, "New sketch", self.new, "Ctrl+N")
            self._add(m, "Open…", self.open, "Ctrl+O")
            self.recent_menu = m.addMenu("Open recent")
            self.recent_menu.aboutToShow.connect(self._fill_recent)
            m.addSeparator()
            self._add(m, "Save", self.save, "Ctrl+S")
            self._add(m, "Save as…", lambda: self.save(as_new=True), "Ctrl+Shift+S")
            m.addSeparator()
            self._add(m, "Export PNG…", lambda: self.export("png"), "Ctrl+E")
            self._add(m, "Export SVG…", lambda: self.export("svg"))
            self._add(m, "Export PDF…", lambda: self.export("pdf"))
            self._add(m, "Copy as image", self.copy_image, "Ctrl+Shift+C")
            m = bar.addMenu("&Edit")
            self._add(m, "Undo", self.ctl.undo, "Ctrl+Z")
            self._add(m, "Redo", self.ctl.redo, "Ctrl+Shift+Z")
            m.addSeparator()
            self._add(m, "Cut", self.cut, "Ctrl+X")
            self._add(m, "Copy", self.copy, "Ctrl+C")
            self._add(m, "Paste", self.paste, "Ctrl+V")
            self._add(m, "Duplicate", self.ctl.duplicate, "Ctrl+D")
            self._add(m, "Delete  (Del)", self.ctl.delete)
            m.addSeparator()
            self._add(m, "Select all", self.ctl.select_all, "Ctrl+A")
            bar.addMenu(self.arrange_menu(shortcuts=True))
            al = self.align_menu()
            al.setTitle("A&lign")
            bar.addMenu(al)
            bar.addMenu(self.shape_menu())
            m = bar.addMenu("&View")
            self._add(m, "Zoom in", lambda: self.canvas.zoom_by(1.25), "Ctrl+=")
            self._add(m, "Zoom out", lambda: self.canvas.zoom_by(1 / 1.25), "Ctrl+-")
            self._add(m, "Actual size (100%)", lambda: self.canvas.set_zoom(1.0), "Ctrl+1")
            self._add(m, "Fit the page", lambda: self.canvas.fit(), "Ctrl+0")
            self._add(m, "Fit the drawing", lambda: self.canvas.fit_drawing(), "Ctrl+Shift+0")
            self._add(m, "Fit the page to the drawing", self.fit_page)

        def _fill_recent(self):
            self.recent_menu.clear()
            paths = [p for p in prefs.recent() if os.path.exists(p)]
            if not paths:
                act = self.recent_menu.addAction("Nothing yet")
                act.setEnabled(False)
            for p in paths:
                self._add(self.recent_menu, os.path.basename(p), lambda q=p: self.open(q))

        # ==================================================================
        # Keeping things in step
        # ==================================================================
        def _on_change(self):
            self._refresh()

        def _on_selection(self):
            if self.inspector is not None:
                self.inspector.sync()
            if getattr(self, "tool_palette", None) is not None:
                self.tool_palette.sync()

        def _on_zoom(self, zoom: float):
            self.zoom_label.setText(f"{zoom * 100:.0f}%")

        def _status(self, text: str):
            if getattr(self, "status_line", None) is not None:
                self.status_line.setText(text)

        def say(self, text: str):
            self._status(text)
            if self.canvas is not None:
                show_toast(self.canvas, text)

        def _refresh(self):
            doc = self.ctl.doc
            self.setWindowTitle(f"{APP_NAME} — {doc.name}" + (" •" if doc.dirty else ""))
            if getattr(self, "undo_btn", None) is not None:
                self.undo_btn.setEnabled(doc.can_undo())
                self.redo_btn.setEnabled(doc.can_redo())
                if not self.name_edit.hasFocus():
                    self.name_edit.setText(doc.name)
                for key in ("show_grid", "snap"):
                    sw = getattr(self, f"{key}_switch")
                    blocked = sw.blockSignals(True)
                    sw.setChecked(bool(getattr(doc.page, key)))
                    sw.blockSignals(blocked)
            if getattr(self, "tool_palette", None) is not None:
                self.tool_palette.sync()

        def _rename(self):
            name = self.name_edit.text().strip()
            if name and name != self.ctl.doc.name:
                self.ctl.doc.checkpoint()
                self.ctl.doc.name = name
                self._refresh()

        def _page_flag(self, key: str, on: bool):
            setattr(self.ctl.doc.page, key, bool(on))
            self.canvas.update()

        def on_preference(self, key: str):
            """A setting changed: the page as it is takes the drawing ones."""
            page = self.ctl.doc.page
            if key in ("grid", "snap", "show_grid", ""):
                page.grid = float(prefs.get("grid"))
                page.snap = bool(prefs.get("snap"))
                page.show_grid = bool(prefs.get("show_grid"))
                self._refresh()
                if self.canvas is not None:
                    self.canvas.update()

        # ==================================================================
        # Files
        # ==================================================================
        def _folder(self) -> str:
            folder = prefs.get("last_folder") or ""
            return folder if folder and os.path.isdir(folder) else os.path.expanduser("~")

        def _keep_changes(self) -> bool:
            if not self.ctl.doc.dirty:
                return True
            answer = QMessageBox.question(
                self, APP_NAME, f"Save the changes to “{self.ctl.doc.name}” first?",
                QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel)
            if answer == QMessageBox.Save:
                return bool(self.save())
            return answer == QMessageBox.Discard

        def new(self):
            if self._keep_changes():
                self.canvas.commit_edit()
                self.ctl.set_doc(new_sketch())
                self.canvas.fit()
                self._refresh()

        def open(self, path: str = ""):
            if not path:
                if not self._keep_changes():
                    return
                path, _ = QFileDialog.getOpenFileName(self, "Open a sketch", self._folder(),
                                                      M.FILE_FILTER)
                if not path:
                    return
            if self.canvas is not None:
                self.canvas.commit_edit()
            try:
                doc = M.Sketch.load(path)
            except (OSError, ValueError) as exc:
                QMessageBox.warning(self, APP_NAME, f"Couldn't open that sketch: {exc}")
                return
            self.ctl.set_doc(doc)
            prefs.add_recent(path)
            prefs.put("last_folder", os.path.dirname(path))
            if self.canvas is not None:
                self.canvas.fit()
            self._refresh()
            self._status(f"Opened {os.path.basename(path)}.")

        def save(self, as_new: bool = False) -> str:
            doc = self.ctl.doc
            self.canvas.commit_edit()
            path = doc.path
            if as_new or not path:
                start = os.path.join(os.path.dirname(path) if path else self._folder(),
                                     _slug(doc.name) + M.EXT)
                path, _ = QFileDialog.getSaveFileName(self, "Save the sketch", start,
                                                      M.FILE_FILTER)
                if not path:
                    return ""
                if not path.endswith(M.EXT):
                    path += M.EXT
            try:
                doc.save(path)
            except OSError as exc:
                QMessageBox.warning(self, APP_NAME, f"Couldn't save: {exc}")
                return ""
            prefs.add_recent(path)
            prefs.put("last_folder", os.path.dirname(path))
            self._refresh()
            self.say(f"Saved as {os.path.basename(path)}")
            return path

        def _region(self):
            return P.region_of(self.ctl.doc, prefs.get("export_region"))

        def export(self, kind: str, path: str = "") -> str:
            doc = self.ctl.doc
            self.canvas.commit_edit()
            if not doc.items:
                self.say("Nothing to export yet: draw something first.")
                return ""
            filters = {"png": "PNG image (*.png)", "svg": "SVG (*.svg)", "pdf": "PDF (*.pdf)"}
            if not path:
                start = os.path.join(self._folder(), _slug(doc.name) + "." + kind)
                path, _ = QFileDialog.getSaveFileName(self, f"Export {kind.upper()}", start,
                                                      filters[kind])
                if not path:
                    return ""
            if not path.lower().endswith("." + kind):
                path += "." + kind
            region = self._region()
            try:
                if kind == "png":
                    img = P.render_image(doc, region, float(prefs.get("export_scale")),
                                         doc.page.transparent, self.canvas.family)
                    if not img.save(path):
                        raise OSError("the image couldn't be written")
                elif kind == "svg":
                    with open(path, "w", encoding="utf-8") as fh:
                        fh.write(S.to_svg(doc, region))
                else:
                    P.write_pdf(doc, path, region, doc.page.transparent, self.canvas.family)
            except OSError as exc:
                QMessageBox.warning(self, APP_NAME, f"Couldn't export: {exc}")
                return ""
            prefs.put("last_folder", os.path.dirname(path))
            self.say(f"Exported {os.path.basename(path)}")
            return path

        def copy_image(self):
            doc = self.ctl.doc
            if not doc.items:
                self.say("Nothing to copy yet.")
                return
            items = self.ctl.selected()
            region = self._region()
            if items:
                from esdtools.tools.sketch_studio import geometry as G
                b = G.union_bounds(G.item_bounds(doc, i) for i in items)
                region = (b[0] - 12, b[1] - 12, b[2] + 12, b[3] + 12)
            img = P.render_image(doc, region, float(prefs.get("export_scale")),
                                 doc.page.transparent, self.canvas.family)
            QGuiApplication.clipboard().setImage(img)
            self.say("Copied as an image: paste it into slides or a document")

        # -- the clipboard ------------------------------------------------------------
        def copy(self):
            text = self.ctl.copy()
            if self.ctl.selection:
                QGuiApplication.clipboard().setText(text)

        def cut(self):
            text = self.ctl.cut()
            QGuiApplication.clipboard().setText(text)

        def paste(self):
            self.ctl.paste(QGuiApplication.clipboard().text() or "")

        def fit_page(self):
            self.ctl.fit_page_to_drawing()
            self.inspector.sync()
            self.canvas.fit()

        # ==================================================================
        # Other pages
        # ==================================================================
        def _build_settings(self, _host):
            from esdtools.tools.sketch_studio.pages import SettingsPage
            self.settings_page = SettingsPage()
            self.settings_page.changed.connect(self.on_preference)
            return self.settings_page

        def _build_howto(self, _host):
            from esdtools.tools.sketch_studio.pages import how_to_page
            return how_to_page()

        def _build_about(self, _host):
            from esdtools.tools.sketch_studio.pages import about_page
            return about_page()

        def _build_cite(self, _host):
            from esdtools.tools.sketch_studio.pages import cite_page
            return cite_page()

        def closeEvent(self, event):
            if self.canvas is not None:
                self.canvas.commit_edit()
            if self._keep_changes():
                if self.ctl.doc.path:
                    prefs.add_recent(self.ctl.doc.path)
                event.accept()
            else:
                event.ignore()

    return SketchStudio(path)


def _slug(name: str) -> str:
    keep = "".join(c if c.isalnum() or c in " -_" else " " for c in name).strip()
    return "_".join(keep.split()) or "sketch"


def main(argv: Optional[List[str]] = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        print("sketch-studio [file.cpsketch]")
        return 0
    from PySide6.QtWidgets import QApplication

    from esdtools.app import app_settings as app_prefs
    from esdtools.app import cp_citation as cite
    from esdtools.ui.shell import prepare_application
    QApplication.setApplicationName(APP_NAME)
    QApplication.setApplicationVersion(cite.APP_VERSION)
    from esdtools import SETTINGS_ORG
    QApplication.setOrganizationName(SETTINGS_ORG)
    app = QApplication(sys.argv[:1])
    prepare_application(app)
    app_prefs.ScrollGuard.install(app)
    window = build_window(os.path.abspath(args[0]) if args else "")
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
