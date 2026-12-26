"""
plot_time.py

The Plot page's time bar: stepping and jumping through time, playing, and
saving each frame.
"""
from __future__ import annotations

import html
import os
from typing import List

from PySide6.QtCore import Qt, QTimer

from esdtools.app import app_settings as prefs
from esdtools.core import timeline


class TimePart:
    """PlotPage's time bar, playing and saving frames."""

    # ======================================================================
    # Time
    # ======================================================================
    def _times(self) -> List[timeline.LayerTime]:
        if self._store is None:
            return []
        return timeline.layer_times(self._layers, self._store)

    def _update_time_bar(self):
        bar = getattr(self, "time_bar", None)
        if bar is None:
            return
        times = self._times()
        if not any(t.count > 0 for t in times):
            bar.setVisible(False)                 # nothing has a time axis
            if bar.is_playing():
                self._stop_playing()
            return
        bar.setVisible(True)
        t = timeline.lead(times)
        if t is None:
            bar.show_position(None, 0, 0, 0, "")
            return
        lo, hi = timeline.step_range(times)
        n_moving = len(timeline.moving(times))
        notes = []
        if n_moving > 1:
            notes.append(f"{n_moving} layers move together")
        if timeline.by_time(times):
            notes.append("lined up by date (" + ("interpolated" if timeline.ALIGN == "interp"
                                                 else "coarser steps held") + ")")
        if timeline.dates_differ(times):
            notes.append("at different dates")
        if len(times) > n_moving:
            notes.append(f"{len(times) - n_moving} without time stay")
        bar.show_position(t.index, t.index + lo, t.index + hi, t.count,
                          timeline.date_text(times), "  ·  ".join(notes))

    def step_time(self, delta: int):
        """Move every layer with a time axis `delta` steps (see timeline.py),
        read the new step (pre-processed as set) and draw it."""
        if not delta or self._store is None:
            return
        if self._read_pending:
            self._queued_steps += int(delta)      # taken once the step being read is in
            return
        times = self._times()
        self._capture_held()
        self._capture_held_vectors()
        moved = timeline.apply_delta(self._layers, times, delta)
        if not moved:
            loops = self.time_bar is not None and self.time_bar.loops()
            if loops and timeline.lead(times) is not None:
                # Loop: past the last step comes the first (and before the
                # first, going back, the last), playing or stepping by hand.
                lo, hi = timeline.step_range(times)
                self.jump_time(timeline.lead(times).index + (lo if delta > 0 else hi))
            elif self.time_bar is not None and self.time_bar.is_playing():
                self._stop_playing()
                self._flash("Played to the last step every layer has.")
            else:
                self._flash("That's as far as every moving layer has data.")
            return
        self.timeChanged.emit()
        self._save_this_frame = self._autosave
        self._last_step = int(moved)
        self.set_layers(self._layers, self._store)

    def jump_time(self, lead_index: int):
        """Go to step `lead_index` (0-based) of the first moving layer; the
        other moving layers move by as many steps."""
        t = timeline.lead(self._times())
        if t is not None:
            self.step_time(int(lead_index) - t.index)

    def _after_frame(self):
        """A step was read and shown: the time bar, saving the frame, and any
        steps asked for while it was being read."""
        self._update_time_bar()
        self._sync_series_windows()
        if self._save_this_frame:
            self._save_this_frame = False
            self._save_frame()
        step, self._last_step = self._last_step, 0
        if self._queued_steps:
            steps, self._queued_steps = self._queued_steps, 0
            QTimer.singleShot(0, lambda: self.step_time(steps))
        elif step:
            # Most likely next: another step the same way (the arrow key
            # again, or the next frame while playing).
            self._read_ahead(self.time_bar.step_size() if self.time_bar is not None
                             and self.time_bar.is_playing() else step)

    # -- playing ---------------------------------------------------------------------
    def _on_speed(self, fps: float):
        self._play_timer.setInterval(max(20, int(1000.0 / max(fps, 0.1))))

    def _on_play(self, on: bool):
        if on:
            self._play_timer.start()
        else:
            self._play_timer.stop()

    def _stop_playing(self):
        self._play_timer.stop()
        if self.time_bar is not None:
            self.time_bar.set_playing(False)

    def _play_tick(self):
        # A frame waits for the one before it to be read and drawn.
        if self._read_pending or (self.view is not None and not self.view.canvas.is_idle()):
            return
        self.step_time(self.time_bar.step_size())

    # -- saving each frame ---------------------------------------------------------
    def _on_autosave(self, on: bool):
        if on and not prefs.get("frames_dir"):
            if not self.setup_frame_saving():
                self.time_bar.set_autosave(False)
                return
        self._autosave = bool(on)
        if on:
            self._flash(f"Every frame you step to is saved in {prefs.get('frames_dir')}.")

    def setup_frame_saving(self) -> bool:
        """The folder, name and format frames are saved with. True if set.
        The dialog's "Save this frame" also saves the frame shown now."""
        from esdtools.app.frame_dialog import FrameSaveDialog
        tokens = self._frame_words() if self._store is not None else {}
        dialog = FrameSaveDialog(tokens, self, can_save_now=bool(self._data))
        ok = bool(dialog.exec())
        if ok and dialog.save_now:
            self._save_frame()
        return ok

    def _save_frame(self):
        """Save the step just shown, named after it (Save frames)."""
        if self.map_panel is None:
            return
        folder = str(prefs.get("frames_dir") or "")
        if not folder:
            return
        fmt = str(prefs.get("frames_format") or "png")
        name = timeline.frame_file_name(str(prefs.get("frames_pattern") or ""),
                                        self._frame_words(), fmt)
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as exc:
            self._flash(f"Couldn't make {folder}: {exc}")
            return
        from esdtools.tools.map_workspace.workspace import save_geometry
        width_in = float(prefs.get("save_width_in") or 10.0)
        # As Save figure: drawn at the screen's size, so it looks as it does there.
        fig_w, fig_h, dpi = save_geometry(self.screen_figure_in(), width_in,
                                          float(prefs.get("save_dpi") or 200), fmt)
        path = os.path.join(folder, name)
        part = str(prefs.get("frames_part") or "all")
        opts = dict(self._save_options(), alt_text=self.alt_text_for_file())
        self.saver.save(path, self.map_panel.state(), self._render_layers(), fig_w, fig_h,
                        dpi, opts, fmt=fmt,
                        transparent=bool(prefs.get("frames_transparent")) and fmt != "jpg",
                        tight=bool(prefs.get("frames_tight")),
                        part=part if part in ("all", "map") else "all",
                        fields_as_image=bool(prefs.get("frames_fields_image")))
        self._saving.append(os.path.basename(path))
        self._show_saving()

    def show_time_info(self):
        """What stepping does to each layer, masks and anomalies included."""
        from PySide6.QtWidgets import QMessageBox
        if self._store is None:
            return
        lines = timeline.describe(self._layers, self._store)
        items = "".join(f"<li>{html.escape(line.strip())}</li>" if not line.startswith("    ")
                        else f"<ul><li>{html.escape(line.strip())}</li></ul>" for line in lines)
        box = QMessageBox(self)
        box.setWindowTitle("Stepping through time")
        box.setTextFormat(Qt.RichText)
        box.setText("<p><b>How stepping through time works here</b></p><ul>" + items + "</ul>"
                    "<p>Each step is read and pre-processed as set on the Pre-process page, "
                    "then drawn with the same settings. <b>Hold colors</b> keeps the color "
                    "range of the step you started from. Titles can show the step with "
                    "{date}, {step} and {var} (Map tab, Titles).</p>")
        box.exec()
