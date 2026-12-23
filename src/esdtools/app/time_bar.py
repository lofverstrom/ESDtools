"""
time_bar.py

The Plot page's time bar, under the map: step through time one step at a
time, jump a number of steps, or play the steps as a movie; hold the colors
while doing so; save every frame shown. The Plot page does the work (see
PlotPage.step_time); this is the controls. Styled like the rest of the Plot
page (Projection Studio's controls).
"""
from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout

from esdtools.ui import studio as studio_ui

#: Frames per second offered for playing.
SPEEDS = (0.5, 1, 2, 4, 6, 8, 12, 24)


class TimeBar(QFrame):
    stepRequested = Signal(int)          # steps to move (+ forward, - back)
    jumpRequested = Signal(int)          # the lead layer's step to go to (0-based)
    playToggled = Signal(bool)
    speedChanged = Signal(float)         # frames per second
    holdToggled = Signal(bool)
    autosaveToggled = Signal(bool)
    autosaveSetupRequested = Signal()
    infoRequested = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        S = studio_ui.studio()
        C, T = S.C, S.T
        self.C, self.T = C, T
        self.setObjectName("timebar")
        self.setStyleSheet(f"QFrame#timebar {{ background: {T.CARD}; border: 1px solid "
                           f"{T.BORDER}; border-radius: 10px; }}")
        col = QVBoxLayout(self)
        col.setContentsMargins(10, 8, 10, 8)
        col.setSpacing(6)

        # Row 1: where we are, and single steps.
        row = QHBoxLayout()
        row.setSpacing(6)

        def btn(text, tip, slot, width=40):
            b = C.ghost_button(text, slot, tip, width=width, height=30, pad_x=4)
            return b

        self.first_btn = btn("⏮", "Go to the first step every layer has", lambda: self._jump_end(-1))
        self.back_n_btn = btn("⏪", "Back by the step size  (Ctrl/⌘+Shift+←)", lambda: self._step(-self.step_size()))
        self.back_btn = btn("◀", "One step back  (Ctrl/⌘+←)", lambda: self._step(-1))
        self.fwd_btn = btn("▶", "One step forward  (Ctrl/⌘+→)", lambda: self._step(1))
        self.fwd_n_btn = btn("⏩", "Forward by the step size  (Ctrl/⌘+Shift+→)", lambda: self._step(self.step_size()))
        self.last_btn = btn("⏭", "Go to the last step every layer has", lambda: self._jump_end(1))
        self.step_field = C.FloatField(1, 1, 1, decimals=0, width=74)
        self.step_field.setToolTip("The step shown (of the first layer that moves in time). "
                                   "Type one to go there.")
        self.step_field.valueEdited.connect(lambda v: self.jumpRequested.emit(int(v) - 1))
        self.of_label = C.label("/ 1", T.LABEL)
        for w in (self.first_btn, self.back_n_btn, self.back_btn, self.step_field,
                  self.of_label, self.fwd_btn, self.fwd_n_btn, self.last_btn):
            row.addWidget(w)
        row.addSpacing(8)
        self.date_label = QLabel("")
        self.date_label.setStyleSheet(f"color: {T.TEXT}; font-size: 15px; font-weight: 600;")
        self.date_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        row.addWidget(self.date_label)
        self.note_label = QLabel("")
        self.note_label.setStyleSheet(f"color: {T.MUTED}; font-size: 12px;")
        self.note_label.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        row.addWidget(self.note_label, 1)
        self.info_btn = btn("ⓘ", "How stepping through time works for these layers "
                                  "(what moves, and what happens to masks and anomalies)",
                            self.infoRequested.emit)
        row.addWidget(self.info_btn)
        col.addLayout(row)

        # Row 2: step size, play, and what happens alongside.
        row = QHBoxLayout()
        row.setSpacing(6)
        row.addWidget(C.label("Step size", T.LABEL_SMALL))
        self.size_field = C.FloatField(1, 1, 100000, decimals=0, width=64)
        self.size_field.setToolTip("How many steps ⏪ / ⏩ jump, and how many each played "
                                   "frame moves on (e.g. 6 for every 6th step)")
        row.addWidget(self.size_field)
        row.addSpacing(8)
        self.play_btn = C.ToggleChip("▶  Play", False, "Play the steps as a movie (Ctrl/⌘+P). "
                                     "Frames wait for the one before to be drawn.", height=30)
        self.play_btn.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.play_btn.setFixedWidth(96)
        self.play_btn.toggled.connect(self._on_play)
        row.addWidget(self.play_btn)
        self.speed = C.combo([(f"{s:g} / s", s) for s in SPEEDS], 4)
        self.speed.setToolTip("Frames per second while playing (at most: a frame is only "
                              "shown once it is read and drawn)")
        self.speed.setFixedWidth(92)
        self.speed.currentIndexChanged.connect(
            lambda _i: self.speedChanged.emit(float(self.speed.currentData())))
        row.addWidget(self.speed)
        self.loop_chip = C.ToggleChip("⟲ Loop", False, "Start again from the first step "
                                      "after the last, playing or stepping (◀ at the first "
                                      "step goes to the last)", height=30)
        self.loop_chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.loop_chip.setFixedWidth(78)
        self.loop_chip.toggled.connect(lambda *_: self._sync_step_buttons())
        row.addWidget(self.loop_chip)
        row.addStretch(1)
        self.hold_chip = C.ToggleChip("Hold colors", True,
                                      "On: every step keeps the color range of the step you "
                                      "started from, so colors mean the same thing in every "
                                      "frame (layers with a Manual range keep their own). "
                                      "Switch off and on again to take the range of the step "
                                      "shown now.", height=30)
        self.hold_chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.hold_chip.setFixedWidth(104)
        self.hold_chip.toggled.connect(self.holdToggled.emit)
        row.addWidget(self.hold_chip)
        self.save_chip = C.ToggleChip("⤓ Save frames", False,
                                      "Save every frame you step to or play, as a figure "
                                      "file with a self-describing name (⚙ sets the folder, "
                                      "name and format)", height=30)
        self.save_chip.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.save_chip.setFixedWidth(118)
        self.save_chip.toggled.connect(self.autosaveToggled.emit)
        row.addWidget(self.save_chip)
        # The cog drawn (icons.py) at a readable size: the "⚙" glyph is tiny.
        self.setup_btn = C.icon_button("settings", lambda *_: self.autosaveSetupRequested.emit(),
                                       "Where and how frames are saved", width=40, height=30,
                                       icon_px=20)
        row.addWidget(self.setup_btn)
        col.addLayout(row)
        self._lo = self._hi = 0
        self._index: Optional[int] = None

    # ------------------------------------------------------------------------------
    def step_size(self) -> int:
        return max(1, int(self.size_field.value()))

    def speed_fps(self) -> float:
        return float(self.speed.currentData() or 4)

    def _step(self, delta: int):
        self.stepRequested.emit(int(delta))

    def _sync_step_buttons(self):
        """The step buttons: at the last step ▶ and ⏩ go on only with Loop on
        (to the first step), and at the first ◀ and ⏪ (to the last)."""
        index, lo, hi = getattr(self, "_index", None), self._lo, self._hi
        movable = index is not None and hi > lo
        loop = self.loops()
        self.back_btn.setEnabled(movable and (index > lo or loop))
        self.back_n_btn.setEnabled(movable and (index > lo or loop))
        self.first_btn.setEnabled(movable and index > lo)
        self.fwd_btn.setEnabled(movable and (index < hi or loop))
        self.fwd_n_btn.setEnabled(movable and (index < hi or loop))
        self.last_btn.setEnabled(movable and index < hi)

    def _jump_end(self, direction: int):
        self.jumpRequested.emit(self._lo if direction < 0 else self._hi)

    def _on_play(self, on: bool):
        self.play_btn.setText("⏸  Pause" if on else "▶  Play")
        self.playToggled.emit(bool(on))

    def set_playing(self, on: bool):
        self.play_btn.set_checked_silent(bool(on))
        self.play_btn.setText("⏸  Pause" if on else "▶  Play")

    def is_playing(self) -> bool:
        return self.play_btn.isChecked()

    def loops(self) -> bool:
        return self.loop_chip.isChecked()

    def set_autosave(self, on: bool):
        self.save_chip.set_checked_silent(bool(on))


    def show_position(self, index: Optional[int], lo: int, hi: int, count: int, date: str,
                      note: str = ""):
        """The lead layer is at step `index` (0-based) of `count`; steps lo..hi
        can be reached by every moving layer. `index` None: nothing moves."""
        self._lo, self._hi = lo, hi
        self._index = index
        movable = index is not None and hi > lo
        for w in (self.first_btn, self.back_n_btn, self.back_btn, self.fwd_btn, self.fwd_n_btn,
                  self.last_btn, self.step_field, self.play_btn, self.save_chip):
            w.setEnabled(movable)
        if index is None:
            self.date_label.setText("")
            self.of_label.setText("")
            self.note_label.setText("No layer has more than one timestep.")
            return
        self.step_field._lo, self.step_field._hi = lo + 1, hi + 1
        self.step_field.set_value(index + 1)
        self.of_label.setText(f"/ {count}")
        self._sync_step_buttons()
        self.date_label.setText(date)
        self.note_label.setText(note)
