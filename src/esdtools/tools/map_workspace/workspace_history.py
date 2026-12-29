"""
workspace_history.py

MapWorkspace's undo and redo (a mixin): each change a snapshot, changes
close together one step, and the list of steps to go back to.
"""
from __future__ import annotations

import copy
import json
from typing import Any, Dict, List

from PySide6.QtCore import Qt, QTimer


#: Changes this close together are one step of undo (typing, dragging a slider).
HISTORY_DELAY_MS = 600
#: How many steps back Undo can go.
HISTORY_MAX = 100


class WorkspaceHistory:
    """Undo, redo and the list of steps: snapshots of what the page edits."""

    # ======================================================================
    # Undo and redo
    # ======================================================================
    def _snapshot(self) -> Dict[str, Any]:
        """What this page edits: the map and the figure options (a subclass
        adds its own)."""
        # (map_panel.state() is a copy already: not copied twice)
        return {"map": self.map_panel.state() if self.map_panel else {},
                "figure": copy.deepcopy(self.figure_state())}

    @staticmethod
    def _snapshot_key(snap: Dict[str, Any]) -> str:
        """The snapshot as text, to compare; worked out once per snapshot
        kept (its "_key"), not again on every change."""
        key = snap.get("_key")
        if key is None:
            key = json.dumps({k: v for k, v in snap.items() if not k.startswith("_")},
                             sort_keys=True, default=str)
        return key

    def _note_change(self):
        """Something changed: keep a step for Undo once things settle (and say
        what each Map and Overlays box has changed, soon)."""
        timer = self.__dict__.get("_changes_timer")
        if timer is not None:
            timer.start()
        if self._restoring or not hasattr(self, "_history_timer"):
            return
        self._history_timer.start()
        self._update_history_buttons()

    def _record_history(self):
        self._history_timer.stop()
        if self._restoring or self._history_ids is None:
            return
        snap = self._snapshot()
        key = self._snapshot_key(snap)
        if (0 <= self._history_pos < len(self._history)
                and self._snapshot_key(self._history[self._history_pos]) == key):
            return
        snap["_key"] = key
        if 0 <= self._history_pos < len(self._history):    # what this step did, in words
            try:
                from esdtools.core.history_words import step_words
                snap["_step"] = step_words(self._history[self._history_pos], snap,
                                           self._history_layer_names())
            except Exception:                  # noqa: BLE001 - (no words: plain Undo)
                pass
        del self._history[self._history_pos + 1:]          # a new change ends redo
        self._history.append(snap)
        if len(self._history) > HISTORY_MAX:
            del self._history[:len(self._history) - HISTORY_MAX]
        self._history_pos = len(self._history) - 1
        self._update_history_buttons()

    #: Undo's and Redo's one width, whatever step they name.
    UNDO_W = 176
    #: The most steps ▾ lists.
    STEPS_SHOWN = 12
    #: The size of ▾'s chevron, in pixels.
    STEPS_ICON = 20

    def _history_layer_names(self) -> List[str]:
        """hook: the layers' names, in order, for naming undo steps."""
        return []

    def _step_of(self, pos: int):
        """What the step that made snapshot `pos` did (StepWords), or None."""
        if 0 < pos < len(self._history):
            return self._history[pos].get("_step")
        return None

    def _update_history_buttons(self):
        if getattr(self, "undo_btn", None) is None:
            return
        settling = self._history_timer.isActive()
        can_undo = self._history_pos > 0 or settling
        can_redo = 0 <= self._history_pos < len(self._history) - 1 and not settling
        self.undo_btn.setEnabled(can_undo)
        self.redo_btn.setEnabled(can_redo)
        undo = None if settling else self._step_of(self._history_pos)
        redo = self._step_of(self._history_pos + 1) if can_redo else None
        self._name_button(self.undo_btn, "↶  Undo", undo, "Undo",
                          "Undo the last change on this page  (Ctrl/⌘+Z)", can_undo)
        self._name_button(self.redo_btn, "↷  Redo", redo, "Redo",
                          "Redo what was undone  (Ctrl/⌘+Shift+Z)", can_redo)
        steps = getattr(self, "steps_btn", None)
        if steps is not None:
            steps.setEnabled(self._history_pos > 1 or (self._history_pos > 0 and not settling))

    def _name_button(self, btn, plain: str, step, verb: str, tip: str, on: bool) -> None:
        """`btn` saying its step ("↶  Undo Opacity", shortened to fit), and the
        step in full in its tooltip. (Another page's Undo, as Projection Studio's
        in its toolbar, keeps its words: only its tooltip names the step.)"""
        plain = getattr(btn, "_esd_plain", None)
        if plain is not None:
            text = plain if step is None or not on else f"{plain} {step.short}"
            try:
                from PySide6.QtGui import QFontMetrics
                short = QFontMetrics(btn.font()).elidedText(text, Qt.ElideRight,
                                                            self.UNDO_W - 26)
                if isinstance(short, str) and short:
                    text = short
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                pass
            btn.setText(text)
        keys = tip[tip.index("("):] if "(" in tip else ""
        btn.setToolTip(f"{verb}: {step.full} ({step.where})  {keys}" if step is not None
                       and on and step.where else
                       (f"{verb}: {step.full}  {keys}" if step is not None and on else tip))

    def _make_steps_button(self, C):
        """▾ beside Undo: the last steps by name; a click goes back to before it."""
        try:
            from PySide6.QtWidgets import QMenu, QToolButton
            btn = QToolButton()
            # A drawn chevron, large enough to read (a ▾ in the text was tiny),
            # in the buttons' colours: soft, faint while there is nothing to list.
            try:
                from PySide6.QtCore import QSize
                from esdtools.ui import icons
                btn.setIcon(icons.chip_icon("chevron_down", self.STEPS_ICON, stroke=2.0))
                btn.setIconSize(QSize(self.STEPS_ICON, self.STEPS_ICON))
                btn.setToolButtonStyle(Qt.ToolButtonIconOnly)
            except Exception:                  # noqa: BLE001 - (a stand-in Qt)
                btn.setText("\u25BE")
            btn.setToolTip("The last changes on this page, by name: pick one to undo back to "
                           "before it")
            btn.setCursor(Qt.PointingHandCursor)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.setPopupMode(QToolButton.InstantPopup)
            T = self.S.T if self.S is not None else None
            if T is not None:
                # (its own ▾: no menu arrow of Qt's beside it)
                btn.setStyleSheet(T.ghost_qss("QToolButton", font_size=T.BUTTON_FS, pad_x=8)
                                  + "QToolButton::menu-indicator { image: none; width: 0; }")
                btn.setFixedHeight(self.undo_btn.height() if self.undo_btn.height() > 0
                                   else int(T.UI_CTRL_H))
            menu = QMenu(btn)
            menu.aboutToShow.connect(lambda m=menu: self._fill_steps(m))
            btn.setMenu(menu)
            return btn
        except Exception:                      # noqa: BLE001 - (a stand-in Qt): none
            return None

    def step_list(self) -> list:
        """(position, StepWords) for the steps Undo can go back over, the last
        first (at most STEPS_SHOWN)."""
        out = []
        pos = self._history_pos
        while pos > 0 and len(out) < self.STEPS_SHOWN:
            step = self._step_of(pos)
            if step is not None:
                out.append((pos, step))
            pos -= 1
        return out

    def _fill_steps(self, menu) -> None:
        if self._history_timer.isActive():     # (a change still settling: a step first)
            self._record_history()
        menu.clear()
        steps = self.step_list()
        if not steps:
            act = menu.addAction("Nothing to undo")
            act.setEnabled(False)
            return
        for k, (pos, step) in enumerate(steps):
            words = step.menu_text() + (f"   ({k + 1} steps)" if k else "")
            act = menu.addAction(words)
            act.triggered.connect(lambda _c=False, p=pos: self.undo_to(p - 1))

    def undo_to(self, pos: int) -> None:
        """Back to snapshot `pos` at once (▾'s list: every step after it undone)."""
        if self._history_timer.isActive():
            self._record_history()
        if not 0 <= pos < self._history_pos:
            return
        self._history_pos = pos
        self._restore(self._history[pos])

    def undo(self):
        if self._history_timer.isActive():   # a change still settling counts as a step
            self._record_history()
        if self._history_pos <= 0:
            return
        self._history_pos -= 1
        self._restore(self._history[self._history_pos])

    def redo(self):
        if self._history_timer.isActive():
            self._record_history()
        if not 0 <= self._history_pos < len(self._history) - 1:
            return
        self._history_pos += 1
        self._restore(self._history[self._history_pos])

    def _restore(self, snap: Dict[str, Any]):
        self._restoring = True
        try:
            self._restore_extra(snap)
            self.apply_state(copy.deepcopy(snap["map"]), copy.deepcopy(snap["figure"]))
        finally:
            # Let the widgets settle, then take what they show as this step.
            QTimer.singleShot(0, self._restored)

    def _restored(self):
        self._restoring = False
        timer = self.__dict__.get("_changes_timer")
        if timer is not None:
            timer.start()
        self._history_timer.stop()
        if 0 <= self._history_pos < len(self._history):
            step = self._history[self._history_pos].get("_step")
            snap = self._snapshot()
            if step is not None:
                snap["_step"] = step
            self._history[self._history_pos] = snap
