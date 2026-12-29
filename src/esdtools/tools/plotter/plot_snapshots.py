"""
plot_snapshots.py

The Plot page's snapshots (core/snapshots.py): the camera on the map's
toolbar keeps the plot as it is now, its picture and its settings. A strip
under the map shows them (once there is one): hovering one shows its picture
in place of the map, a click brings its settings back (one step of Undo),
its × deletes it (Bring back undoes that), Delete all deletes every one
for good (the strip goes until the next snapshot), and a right-click
renames it. They are kept with the plot file.

The strip never scrolls sideways: it shows the newest that fit, and "+N"
lists the others.
"""
from __future__ import annotations

import time
from typing import List, Optional

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QIcon, QImage, QPixmap
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMenu, QSizePolicy, QToolButton, QVBoxLayout, QWidget,
)

from esdtools.core import snapshots as S

#: A picture's widest side when kept (pixels): sharp enough to compare.
KEEP_W = 1000
#: The strip's pictures.
THUMB_W, THUMB_H = 104, 58
#: A button's room in the strip, with its name under the picture.
CELL_W, CELL_H = 116, 88
#: The × on each (a circle).
CLOSE = 18
#: How long after the strip appears its first picture is taken again (seconds).
RECAPTURE_S = 3.0


def jpeg_of(pixmap: QPixmap, width: int = KEEP_W, quality: int = 85) -> bytes:
    """`pixmap` as JPEG bytes, no wider than `width`."""
    from PySide6.QtCore import QBuffer, QByteArray, QIODevice
    image = pixmap.toImage()
    if image.isNull():
        return b""
    if image.width() > width:
        image = image.scaledToWidth(width, Qt.SmoothTransformation)
    data = QByteArray()
    buf = QBuffer(data)
    buf.open(QIODevice.WriteOnly)
    image.save(buf, "JPEG", quality)
    buf.close()
    return bytes(data)


def pixmap_of(data: bytes) -> QPixmap:
    """A snapshot's picture (checked first: core/snapshots.picture_ok)."""
    if not S.picture_ok(data):
        return QPixmap()
    image = QImage.fromData(data)
    return QPixmap.fromImage(image) if not image.isNull() else QPixmap()


class _Thumb(QToolButton):
    """A snapshot in the strip: its picture and name; hovering shows it."""

    def __init__(self, page, snap: S.Snapshot):
        super().__init__()
        self._page, self.sid = page, snap.sid
        self.setFixedSize(CELL_W, CELL_H)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setToolButtonStyle(Qt.ToolButtonTextUnderIcon)
        self.setIconSize(QSize(THUMB_W, THUMB_H))
        pic = pixmap_of(snap.picture)
        if not pic.isNull():
            self.setIcon(QIcon(pic.scaled(THUMB_W, THUMB_H, Qt.KeepAspectRatio,
                                          Qt.SmoothTransformation)))
        self.setText(self.fontMetrics().elidedText(snap.name, Qt.ElideRight, CELL_W - 10))
        when = snap.when.replace("T", " ")[:16]
        self.setToolTip(f"<b>{_esc(snap.name)}</b><br>Kept {when}<br><br>"
                        "Hover: see it in place of the map. Click: bring it back (Undo "
                        "puts the plot as it was). ×: delete it. Right-click: rename it.")
        self.clicked.connect(lambda _c=False: page.restore_snapshot(self.sid))
        # × in a circle at the top right: delete it (Bring back undoes that).
        from esdtools.tools.map_workspace.workspace import PS
        close = self.close_btn = QToolButton(self)
        close.setFixedSize(CLOSE, CLOSE)
        close.setCursor(Qt.PointingHandCursor)
        close.setFocusPolicy(Qt.NoFocus)
        close.setToolTip("Delete this snapshot (Bring back, at the left, undoes it)")
        close.setStyleSheet(
            f"QToolButton {{ background: rgba(0, 0, 0, 0.55); border: 1px solid "
            f"rgba(255, 255, 255, 0.7); border-radius: {CLOSE // 2}px; padding: 0; }}"
            f"QToolButton:hover {{ background: {PS['DANGER']}; border-color: {PS['DANGER']}; }}")
        try:
            from esdtools.ui import icons
            close.setIcon(icons.icon("x", "#FFFFFF", 10, stroke=2.6))
            close.setIconSize(QSize(10, 10))
        except Exception:                      # noqa: BLE001 - (a stand-in Qt)
            close.setText("\u00d7")
        close.move(CELL_W - CLOSE - 4, 4)
        close.clicked.connect(lambda _c=False: page.delete_snapshot(self.sid))
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda pos: page._snapshot_menu(self, pos))

    def enterEvent(self, event):               # noqa: N802
        self._page.preview_snapshot(self.sid)
        super().enterEvent(event)

    def leaveEvent(self, event):               # noqa: N802
        self._page.preview_snapshot(None)
        super().leaveEvent(event)


def _esc(text: str) -> str:
    import html
    return html.escape(str(text or ""))


class SnapshotPart:
    """PlotPage's snapshots (see the module)."""

    #: Words for the camera button.
    SNAP_TIP = ("Keep a snapshot: the plot as it is now (its picture and its settings), to "
                "compare with or bring back later. They show under the map.")

    # -- building ----------------------------------------------------------------------
    def _build_snapshot_strip(self, col) -> None:
        """The strip under the map (hidden until there is a snapshot)."""
        from esdtools.tools.map_workspace.workspace import PS
        self._snaps: List[S.Snapshot] = []
        self._snap_current: Optional[str] = None
        strip = self.snapshot_strip = QFrame()
        strip.setObjectName("snapStrip")
        strip.setStyleSheet(f"QFrame#snapStrip {{ background: transparent; border: none; }}"
                            f"QToolButton {{ background: {PS['CARD']}; color: {PS['TEXT']}; "
                            f"border: 1px solid {PS['BORDER']}; border-radius: 6px; "
                            f"font-size: 11px; padding: 3px; }}"
                            f"QToolButton:hover {{ border-color: {PS['ACCENT']}; }}"
                            f"QToolButton[current=\"true\"] {{ border: 2px solid {PS['ACCENT']}; }}")
        row = self._snap_row = QHBoxLayout(strip)
        row.setContentsMargins(0, 4, 0, 4)
        row.setSpacing(8)
        head = QLabel("SNAPSHOTS")
        head.setStyleSheet(f"color: {PS['MUTED']}; font-size: 11px; font-weight: 700; "
                           "letter-spacing: 1px;")
        head.setToolTip("The plot as it was when kept (the camera on the map). Hover to "
                        "see one, click to bring it back.")
        # The left column: the title, Delete all (red, asked first) and Bring back
        # (the last deleted, while there are some).
        side = self._snap_side = QWidget()
        side_col = QVBoxLayout(side)
        side_col.setContentsMargins(0, 0, 0, 0)
        side_col.setSpacing(6)
        side_col.addWidget(head)
        self._snap_clear = self._snap_button("Delete all", "trash",
                                             "Delete every snapshot for good (you are asked "
                                             "first); the strip goes until the next one",
                                             lambda: self.delete_all_snapshots(), danger=True)
        self._snap_back = self._snap_button("Bring back", "",
                                            "Bring back the snapshots deleted last",
                                            lambda: self.bring_back_snapshots())
        side_col.addWidget(self._snap_clear, 0, Qt.AlignLeft)
        side_col.addWidget(self._snap_back, 0, Qt.AlignLeft)
        side_col.addStretch(1)
        self._snap_head = side
        #: What was deleted, last first: lists of (place, snapshot).
        self._snap_bin: List[list] = []
        strip.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        strip.setFixedHeight(CELL_H + 8)
        strip.setVisible(False)
        col.addWidget(strip)
        self._snap_more = None
        strip.resizeEvent = lambda ev, f=strip.resizeEvent: (f(ev), self._fill_strip_soon())

    def _snap_button(self, words: str, icon: str, tip: str, slot, danger: bool = False):
        """A small button in the strip's left column, as wide as its words."""
        S_ = getattr(self, "S", None)
        if S_ is not None:
            btn = S_.C.ghost_button(words, lambda _c=False: slot(), tip, height=24, pad_x=8)
            btn.setStyleSheet(S_.T.ghost_qss(font_size=12, pad_x=8))
            if danger:
                S_.C.danger_style(btn)
            if icon:
                try:
                    from esdtools.ui import icons
                    btn.setIcon(icons.icon(icon, S_.T.DANGER if danger else S_.T.TEXT_SOFT, 13))
                    btn.setIconSize(QSize(13, 13))
                except Exception:              # noqa: BLE001 - (a stand-in Qt)
                    pass
            S_.C.fit_text(btn, 8)
        else:
            from PySide6.QtWidgets import QPushButton
            btn = QPushButton(words)
            btn.setToolTip(tip)
            btn.clicked.connect(lambda _c=False: slot())
        btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        return btn

    def _hook_snapshot_button(self) -> None:
        """The camera on the map's toolbar (canvas.PlotView.snap_btn)."""
        btn = getattr(getattr(self, "view", None), "snap_btn", None)
        if btn is not None:
            btn.setToolTip(self.SNAP_TIP)
            btn.clicked.connect(lambda _c=False: self.take_snapshot())
        # The first snapshot's picture taken again once the map, made shorter by
        # the strip appearing, has been drawn at its new size (_recapture).
        canvas = getattr(getattr(self, "view", None), "canvas", None)
        if canvas is not None:
            try:
                canvas.rendered.connect(lambda _s, preview: None if preview
                                        else self._recapture())
                canvas.busyChanged.connect(lambda text: None if text else self._recapture())
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                pass

    # -- keeping, bringing back --------------------------------------------------------
    def snapshots(self) -> List[S.Snapshot]:
        return list(self.__dict__.get("_snaps", []))

    def _page_state(self) -> dict:
        snap = self._snapshot()
        for key in ("_key", "_step"):
            snap.pop(key, None)
        return snap

    def _picture_now(self) -> bytes:
        view = getattr(self, "view", None)
        if view is None:
            return b""
        try:
            return jpeg_of(view.canvas.grab())
        except Exception:                      # noqa: BLE001 - (kept without a picture)
            return b""

    def take_snapshot(self, name: str = "") -> Optional[S.Snapshot]:
        """The plot as it is now, kept (the oldest go past MAX_SNAPSHOTS)."""
        if "_snaps" not in self.__dict__ or not self._layers:
            return None
        state = self._page_state()
        before = self._snaps[-1] if self._snaps else None
        number = (int(before.name.split(" ")[0]) + 1 if before is not None
                  and before.name.split(" ")[0].isdigit() else len(self._snaps) + 1)
        name = name or S.auto_name(number, before, state, self._layers)
        snap = S.make(state, self._layers, self._picture_now(), name)
        appearing = not self.snapshot_strip.isVisible()
        self._snaps.append(snap)
        del self._snaps[:-S.MAX_SNAPSHOTS]
        self._snap_current = snap.sid
        self._fill_strip()
        if appearing:
            # The strip makes the map shorter: its picture again once redrawn, or
            # it shows smaller than the others when hovered.
            self._recapture_for = (snap.sid, self._snapshot_key(state),
                                   time.monotonic() + RECAPTURE_S)
            QTimer.singleShot(int(RECAPTURE_S * 1000), lambda: self._recapture(last=True))
        self._flash(f"Snapshot kept: {snap.name}. Hover it under the map to compare.")
        return snap

    def _recapture(self, last: bool = False) -> None:
        """A snapshot taken as the strip appeared: its picture taken again, at the
        map's new size, while the plot is still as it was then (for RECAPTURE_S)."""
        pending = self.__dict__.get("_recapture_for")
        if not pending:
            return
        sid, key, until = pending
        snap = self._find_snap(sid)
        if snap is None or time.monotonic() > until + 0.5 or \
                self._snapshot_key(self._page_state()) != key:
            self._recapture_for = None
            return
        picture = self._picture_now()
        if S.picture_ok(picture):
            snap.picture = picture
            self._fill_strip()
        if last:
            self._recapture_for = None

    def _find_snap(self, sid: str) -> Optional[S.Snapshot]:
        return next((s for s in self.__dict__.get("_snaps", []) if s.sid == sid), None)

    def restore_snapshot(self, sid: str) -> bool:
        """A snapshot's settings back (the layers it knew; a step of Undo)."""
        snap = self._find_snap(sid)
        if snap is None:
            return False
        if S.known_layers(snap, self._layers) == 0 and self._layers:
            self._flash("That snapshot was of other layers: only its map and figure "
                        "settings came back.")
        state = S.restored(snap, self._page_state(), self._layers)
        self.preview_snapshot(None)
        self._restore_extra(state)
        self.apply_state(state["map"], state["figure"])
        self._push_content()
        self._note_change()
        self._snap_current = sid
        self._mark_current()
        if S.known_layers(snap, self._layers):
            self._flash(f"Back to {snap.name}. Undo puts the plot as it was.")
        return True

    def rename_snapshot(self, sid: str, name: str) -> bool:
        snap = self._find_snap(sid)
        name = S.clean_name(name)
        if snap is None or not name:
            return False
        snap.name = name
        self._fill_strip()
        return True

    def delete_snapshot(self, sid: str, ask: bool = False) -> bool:
        """Its ×: the snapshot gone (Bring back undoes it; `ask` asks first)."""
        snap = self._find_snap(sid)
        if snap is None:
            return False
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Delete snapshot",
                           f"Delete the snapshot “{snap.name}”? Its picture and settings go; "
                           "the plot itself doesn't change.", yes="Delete snapshot"):
                return False
        self._drop([sid])
        self._flash(f"Snapshot deleted: {snap.name}. Bring back (under the map) undoes it.")
        return True

    def delete_all_snapshots(self, ask: bool = True) -> bool:
        """Delete all: every snapshot gone for good (asked first), and the strip
        with them, until the next snapshot. Nothing to bring back."""
        if not self._snaps:
            return False
        n = len(self._snaps)
        if ask:
            from esdtools.ui.widgets import confirm
            if not confirm(self, "Delete all snapshots",
                           f"Delete all {n} snapshot{'s' if n != 1 else ''}, pictures and "
                           "settings? This can't be undone. The plot itself doesn't change.",
                           yes="Delete all"):
                return False
        self._snaps = []
        self._snap_bin = []
        self._snap_current = None
        self._recapture_for = None
        self.preview_snapshot(None)
        self._fill_strip()
        self._flash(f"{n} snapshot{'s' if n != 1 else ''} deleted. The camera on the map "
                    "starts again.")
        return True

    def _drop(self, sids) -> None:
        """Snapshots out of the strip, into the bin (one batch: one Bring back)."""
        batch = [(i, s) for i, s in enumerate(self._snaps) if s.sid in set(sids)]
        if not batch:
            return
        self._snap_bin.append(batch)
        del self._snap_bin[:-S.MAX_SNAPSHOTS]
        self._snaps = [s for s in self._snaps if s.sid not in set(sids)]
        if self._snap_current in set(sids):
            self._snap_current = None
        self.preview_snapshot(None)
        self._fill_strip()

    def bring_back_snapshots(self) -> int:
        """Bring back: the snapshots deleted last, in their places. How many."""
        if not self._snap_bin:
            return 0
        batch = self._snap_bin.pop()
        for i, snap in sorted(batch, key=lambda b: b[0]):
            self._snaps.insert(min(i, len(self._snaps)), snap)
        del self._snaps[:-S.MAX_SNAPSHOTS]
        self._fill_strip()
        self._flash(f"Brought back: {', '.join(s.name for _i, s in batch[:3])}"
                    + (" …" if len(batch) > 3 else ""))
        return len(batch)

    # -- the plot file ------------------------------------------------------------------
    def snapshots_doc(self) -> list:
        return S.to_doc(self.snapshots())

    def set_snapshots_doc(self, rows) -> None:
        if "_snaps" not in self.__dict__:
            return
        self._snaps = S.from_doc(rows)
        self._snap_current = None
        self._snap_bin = []                     # (another plot: nothing to bring back)
        self._fill_strip()

    # -- hovering: its picture in place of the map ---------------------------------------
    def preview_snapshot(self, sid: Optional[str]) -> None:
        view = getattr(self, "view", None)
        if view is None:
            return
        cover = self.__dict__.get("_snap_cover")
        snap = self._find_snap(sid) if sid else None
        pic = pixmap_of(snap.picture) if snap is not None else QPixmap()
        if snap is None or pic.isNull():
            if cover is not None:
                cover.hide()
            return
        from esdtools.tools.map_workspace.workspace import PS
        if cover is None:
            cover = self._snap_cover = QLabel(view)
            cover.setAlignment(Qt.AlignCenter)
            cover.setAttribute(Qt.WA_TransparentForMouseEvents, True)
            cover.setStyleSheet(f"QLabel {{ background: {PS['CARD']}; border-radius: 8px; }}")
            self._snap_pill = QLabel(cover)
            self._snap_pill.setStyleSheet(
                f"QLabel {{ background: {PS['ACCENT']}; color: white; border-radius: 6px; "
                "padding: 3px 8px; font-size: 12px; font-weight: 600; }")
        area = view.canvas.geometry()
        cover.setGeometry(area)
        cover.setPixmap(pic.scaled(area.size(), Qt.KeepAspectRatio, Qt.SmoothTransformation))
        self._snap_pill.setText(f"Snapshot: {snap.name}")
        self._snap_pill.adjustSize()
        self._snap_pill.move(10, 10)
        cover.show()
        cover.raise_()

    # -- the strip ------------------------------------------------------------------------
    def _fill_strip_soon(self) -> None:
        if "_snaps" in self.__dict__:
            QTimer.singleShot(0, self._fill_strip)

    def _fill_strip(self) -> None:
        """The newest snapshots that fit, the newest at the right; "+N" lists
        the others."""
        row = self.__dict__.get("_snap_row")
        if row is None:
            return
        while row.count():
            item = row.takeAt(0)
            w = item.widget()
            if w is not None and w is not self._snap_head:
                w.setParent(None)
                w.deleteLater()
        snaps = self._snaps
        if not snaps:
            self._snap_bin = []                 # (the strip off: nothing left to bring back)
        self.snapshot_strip.setVisible(bool(snaps))
        self._snap_clear.setVisible(bool(snaps))
        self._snap_back.setVisible(bool(self._snap_bin))
        if self._snap_bin:
            n = len(self._snap_bin[-1])
            self._snap_back.setText(f"Bring back {n}" if n > 1 else "Bring back")
            self._snap_back.setToolTip("Bring back the snapshot" + ("s" if n > 1 else "")
                                       + " deleted last: " + ", ".join(
                                           s.name for _i, s in self._snap_bin[-1][:6]))
        row.addWidget(self._snap_head, 0, Qt.AlignTop)
        if not snaps:
            row.addStretch(1)
            return
        room = max(CELL_W, self.snapshot_strip.width() - self._snap_head.sizeHint().width()
                   - 16)
        fit = max(1, room // (CELL_W + 8))
        if len(snaps) > fit:
            fit = max(1, (room - 56) // (CELL_W + 8))  # (room for "+N")
        older, shown = snaps[:-fit] if len(snaps) > fit else [], snaps[-fit:]
        if older:
            more = QToolButton()
            more.setText(f"+{len(older)}")
            more.setToolTip("The older snapshots: pick one to bring it back")
            more.setFixedSize(48, CELL_H)
            more.setPopupMode(QToolButton.InstantPopup)
            menu = QMenu(more)
            for snap in reversed(older):
                act = menu.addAction(snap.name)
                act.triggered.connect(lambda _c=False, s=snap.sid: self.restore_snapshot(s))
            more.setMenu(menu)
            row.addWidget(more, 0, Qt.AlignVCenter)
        for snap in shown:
            row.addWidget(_Thumb(self, snap), 0, Qt.AlignVCenter)
        row.addStretch(1)
        self._mark_current()

    def _mark_current(self) -> None:
        """The snapshot last kept or brought back: outlined in the accent."""
        strip = self.__dict__.get("snapshot_strip")
        if strip is None:
            return
        for thumb in strip.findChildren(_Thumb):
            on = thumb.sid == self._snap_current
            if thumb.property("current") != on:
                thumb.setProperty("current", on)
                thumb.style().unpolish(thumb)
                thumb.style().polish(thumb)

    def _snapshot_menu(self, thumb, pos) -> None:
        sid = thumb.sid
        menu = QMenu(thumb)
        menu.addAction("Bring it back").triggered.connect(
            lambda _c=False: self.restore_snapshot(sid))
        menu.addAction("Rename…").triggered.connect(lambda _c=False: self._ask_rename_snap(sid))
        menu.addSeparator()
        menu.addAction("Delete snapshot").triggered.connect(
            lambda _c=False: self.delete_snapshot(sid))
        menu.exec(thumb.mapToGlobal(pos))

    def _ask_rename_snap(self, sid: str) -> None:
        from PySide6.QtWidgets import QInputDialog
        snap = self._find_snap(sid)
        if snap is None:
            return
        text, ok = QInputDialog.getText(self, "Rename snapshot", "Snapshot name:",
                                        text=snap.name)
        if ok:
            self.rename_snapshot(sid, text)
