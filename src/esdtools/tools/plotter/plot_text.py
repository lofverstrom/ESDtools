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

    # -- the Caption box (the Map tab): written for you, kept up to date ---------------
    #: Words under the box while it follows the plot, and once edited by hand.
    CAPTION_AUTO = "Written from the plot: it follows your changes."
    CAPTION_OWN = "Edited by you: it stays as you wrote it. Write it again starts afresh."
    #: How long after a change the caption is written again (changes gathered).
    CAPTION_DELAY_MS = 500

    def _add_caption_card(self) -> None:
        """The Caption box on the Map tab, after Titles and Axis labels: what the
        figure shows, in sentences to paste under it in a report (core/caption.py)."""
        mp = self.map_panel
        if mp is None or self.S is None or "caption_card" in self.__dict__:
            return
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QPlainTextEdit
        from esdtools.ui import folding
        C, T = self.S.C, self.S.T
        card = C.Card("Caption")
        card.body.addWidget(C.label(
            "What the figure shows, in words: each layer's variable, file and time, what was "
            "done to it, the projection and the citation. Paste it under the figure in your "
            "report; edit it here as you like.", T.LABEL_SMALL, wrap=True))
        edit = QPlainTextEdit()
        edit.setMinimumHeight(120)
        edit.setPlaceholderText("Add a layer: its caption is written here.")
        edit.textChanged.connect(self._caption_typed)
        card.body.addWidget(edit)
        row = QHBoxLayout()
        row.setSpacing(8)
        copy_btn = C.ghost_button("Copy", lambda _c=False: self.copy_caption(),
                                  "Put the caption on the clipboard, to paste under the figure",
                                  height=28, pad_x=12)
        again = C.ghost_button("Write it again", lambda _c=False: self.write_caption_again(),
                               "Write the caption from the plot again (your edits are "
                               "replaced, after asking)", height=28, pad_x=12)
        for btn in (copy_btn, again):
            btn.setStyleSheet(T.ghost_qss(font_size=T.BUTTON_FS, pad_x=12))
            C.fit_text(btn, 12)
            row.addWidget(btn, 0)               # (as wide as their words)
        row.addStretch(1)
        card.body.addLayout(row)
        status = C.label(self.CAPTION_AUTO, T.LABEL_SMALL, wrap=True)
        card.body.addWidget(status)
        # After Axis labels (the figure's words together); else at the end.
        col = mp.__dict__.get("_col") or mp.col
        cards = folding.find_cards(col)
        after = next((c for c in cards if c.title().upper() == "AXIS LABELS"), None)
        at = col.indexOf(after) + 1 if after is not None else max(0, col.count() - 1)
        col.insertWidget(at, card)
        folds = mp.__dict__.get("folds")
        if folds is not None:
            folds.add(card)
        card.summary_fn = lambda: ("Edited by you" if self._caption_own else "Written for you")
        self.caption_card, self.caption_edit = card, edit
        self._caption_status, self._caption_again = status, again
        self._caption_copy = copy_btn
        self._caption_own = ""                 # (edited by hand: kept with the plot)
        self._caption_writing = False
        self._caption_timer = QTimer(self)
        self._caption_timer.setSingleShot(True)
        self._caption_timer.setInterval(self.CAPTION_DELAY_MS)
        self._caption_timer.timeout.connect(self.refresh_caption)
        self._show_caption_state()

    def caption_soon(self) -> None:
        """The plot changed: the caption written again shortly (if not edited)."""
        timer = self.__dict__.get("_caption_timer")
        if timer is not None and not self._caption_own:
            timer.start()

    def refresh_caption(self) -> None:
        """The caption written from the plot as it is (unless edited by hand)."""
        edit = self.__dict__.get("caption_edit")
        if edit is None or self._caption_own:
            return
        text = self.caption_text() if self._data else ""
        if text != edit.toPlainText():
            self._caption_writing = True
            try:
                edit.setPlainText(text)
            finally:
                self._caption_writing = False

    def _caption_typed(self) -> None:
        if self._caption_writing:
            return
        self._caption_own = self.caption_edit.toPlainText()
        self._show_caption_state()
        self._note_change()                    # (Undo, and the plot file, keep it)

    def _show_caption_state(self) -> None:
        own = bool(self._caption_own)
        self._caption_status.setText(self.CAPTION_OWN if own else self.CAPTION_AUTO)
        self._caption_again.setEnabled(own)
        self.caption_card.refresh_summary()

    def write_caption_again(self, ask: bool = True) -> bool:
        """Write it again: the caption from the plot, the edits dropped (asked)."""
        if self._caption_own and ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Write the caption again",
                           "Replace your edited caption with one written from the plot?",
                           yes="Write it again"):
                return False
        self._caption_own = ""
        self.refresh_caption()
        self._show_caption_state()
        self._note_change()
        return True

    def copy_caption(self) -> str:
        from PySide6.QtWidgets import QApplication
        text = self.caption_edit.toPlainText()
        QApplication.clipboard().setText(text)
        self._flash("Caption copied: paste it under the figure")
        return text

    def caption_state(self) -> str:
        """The caption kept with the plot: the edited one ("" when written for you)."""
        return self.__dict__.get("_caption_own", "")

    def set_caption_state(self, text: str) -> None:
        """A plot opened, or Undo: its edited caption, or one written for you."""
        if "caption_edit" not in self.__dict__:
            return
        self._caption_own = str(text or "")
        if self._caption_own:
            self._caption_writing = True
            try:
                if self.caption_edit.toPlainText() != self._caption_own:
                    self.caption_edit.setPlainText(self._caption_own)
            finally:
                self._caption_writing = False
        else:
            self.refresh_caption()
        self._show_caption_state()

    def go_to_caption(self) -> None:
        """Export ▾ › A caption for the figure: the Map tab, at its Caption box."""
        card = self.__dict__.get("caption_card")
        if card is None:
            self.show_caption()
            return
        self.tabs.setCurrentWidget(self.map_panel)
        finder = getattr(getattr(self.map_panel, "folds", None), "finder", None)
        if finder is not None and finder.searching():
            finder.clear()
        if card.is_foldable() and card.is_folded():
            card.set_folded(False)
        self.refresh_caption()
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QScrollArea

        def scroll():
            area = card.parentWidget()
            while area is not None and not isinstance(area, QScrollArea):
                area = area.parentWidget()
            if area is not None:
                area.ensureWidgetVisible(card, 0, 40)
            self.caption_edit.setFocus()
        QTimer.singleShot(0, scroll)

    def show_caption(self) -> None:
        """The caption in a window of its own, to edit and copy (where the page
        has no Caption box)."""
        from PySide6.QtWidgets import QApplication, QDialog, QPlainTextEdit
        if not self._data:
            text = "There's nothing on the map yet: add a layer first."
        else:
            text = self.caption_state() or self.caption_text()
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
