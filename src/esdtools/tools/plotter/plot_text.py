"""
plot_text.py

The Plot page's words about the figure: its caption (core/caption.py) and
alt text (core/alt_text.py).
"""
from __future__ import annotations

from typing import Tuple

from PySide6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout

from esdtools.core import map_bridge as mb


class FigureTextPart:
    """PlotPage's caption and alt text."""

    # -- a caption for the figure (core/caption.py) -------------------------------------
    def caption_text(self) -> str:
        """The figure's caption: the shown layers, the projection, the citation."""
        from esdtools.core import caption
        shown = self._shown() or list(self._data)
        state = self.map_panel.state() if self.map_panel is not None else None
        return caption.caption(shown, self._layers, self._store,
                               caption.projection_label(state))

    def show_caption(self) -> None:
        """Export ▾ › A caption for the figure…: the caption, to edit and copy."""
        from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit
        if not self._data:
            text = "There's nothing on the map yet: add a layer first."
        else:
            text = self.caption_text()
        S = self.S
        dlg = QDialog(self)
        dlg.setWindowTitle("A caption for the figure")
        dlg.setMinimumWidth(560)
        if S is not None:
            dlg.setStyleSheet(S.T.APP)
        col = QVBoxLayout(dlg)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(10)
        note = QLabel("What the figure shows, worked out from its layers and steps. Edit it "
                      "as you like before pasting it under the figure.")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        col.addWidget(note)
        edit = QPlainTextEdit()
        edit.setPlainText(text)
        edit.setMinimumHeight(180)
        col.addWidget(edit, 1)
        self._caption_edit = edit
        row = QHBoxLayout()
        row.addStretch(1)

        def copy():
            QApplication.clipboard().setText(edit.toPlainText())
            copy_btn.setText("✓  Copied")

        if S is not None:
            copy_btn = S.C.ghost_button("Copy", copy, "Put the caption on the clipboard")
            done = S.C.primary_button("Done", dlg.accept)
        else:
            from esdtools.ui.widgets import GhostButton, PrimaryButton
            copy_btn, done = GhostButton("Copy"), PrimaryButton("Done")
            copy_btn.clicked.connect(copy)
            done.clicked.connect(dlg.accept)
        row.addWidget(copy_btn)
        row.addWidget(done)
        col.addLayout(row)
        self._caption_dialog = dlg
        dlg.show()

    # -- alt text for the figure (core/alt_text.py) -------------------------------------
    def _view_box(self):
        """The view's (lon0, lon1, lat0, lat1), or None for the whole globe."""
        if self.map_panel is None:
            return None
        try:
            from esdtools.render.grids import view_box
            state = self.map_panel.state()
            pj, _cg = mb.load()
            return view_box(state, pj.build_cached(state["projection"], state["params"]))
        except Exception:                          # noqa: BLE001 - the whole field
            return None

    def alt_texts(self) -> Tuple[str, str]:
        """(the short alt text, the long description) of the figure as shown."""
        from esdtools.core import alt_text
        shown = self._shown() or list(self._data)
        state = self.map_panel.state() if self.map_panel is not None else None
        box = self._view_box()
        mean = getattr(self, "_mean", None)
        args = (shown, self._layers, self._store, state, box, mean)
        return alt_text.alt_text(*args), alt_text.long_description(*args)

    def alt_text_for_file(self) -> str:
        """The alt text a saved figure carries in its description ("" if none)."""
        if not self._data:
            return ""
        try:
            return self.alt_texts()[0]
        except Exception:                          # noqa: BLE001 - saved without it
            return ""

    def show_alt_text(self) -> None:
        """Export ▾ › Alt text for the figure…: the short alt text and a long
        description, worked out from the figure, to edit and copy."""
        from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit
        from esdtools.core import alt_text
        if not self._data:
            short = long = "There's nothing on the map yet: add a layer first."
        else:
            short, long = self.alt_texts()
        S = self.S
        dlg = QDialog(self)
        dlg.setWindowTitle("Alt text for the figure")
        dlg.setMinimumWidth(580)
        if S is not None:
            dlg.setStyleSheet(S.T.APP)
        col = QVBoxLayout(dlg)
        col.setContentsMargins(16, 14, 16, 14)
        col.setSpacing(8)
        note = QLabel("A description for readers who can't see the figure, worked out from "
                      "what it shows. Check it and edit it: you know what the figure is "
                      "meant to say. Saved PNG, SVG and PDF figures carry the alt text in "
                      "their description.")
        note.setWordWrap(True)
        note.setObjectName("Muted")
        col.addWidget(note)
        self._alt_edits = {}

        def section(key: str, title: str, text: str, height: int, counted: bool):
            head = QHBoxLayout()
            label = QLabel(f"<b>{title}</b>")
            head.addWidget(label)
            head.addStretch(1)
            count = QLabel("")
            count.setObjectName("Muted")
            head.addWidget(count)
            edit = QPlainTextEdit()
            edit.setPlainText(text)
            edit.setMinimumHeight(height)

            def recount():
                n = len(edit.toPlainText())
                tail = (f"  (many journals ask for {alt_text.ALT_GOOD} or fewer)"
                        if counted and n > alt_text.ALT_GOOD else "")
                count.setText(f"{n} characters{tail}")
            edit.textChanged.connect(recount)
            recount()

            def copy():
                QApplication.clipboard().setText(edit.toPlainText())
                btn.setText("✓  Copied")
            if S is not None:
                btn = S.C.ghost_button("Copy", copy, f"Put the {title.lower()} on the clipboard")
            else:
                from esdtools.ui.widgets import GhostButton
                btn = GhostButton("Copy")
                btn.clicked.connect(copy)
            head.addWidget(btn)
            col.addLayout(head)
            col.addWidget(edit, 1 if not counted else 0)
            self._alt_edits[key] = (edit, count, btn)

        section("short", "Alt text", short, 90, True)
        section("long", "Long description", long, 170, False)
        row = QHBoxLayout()
        row.addStretch(1)
        if S is not None:
            done = S.C.primary_button("Done", dlg.accept)
        else:
            from esdtools.ui.widgets import PrimaryButton
            done = PrimaryButton("Done")
            done.clicked.connect(dlg.accept)
        row.addWidget(done)
        col.addLayout(row)
        self._alt_dialog = dlg
        dlg.show()
