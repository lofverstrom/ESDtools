"""
analysis_page.py

One page per analysis, all built the same way from its catalog entry:

           Input (a dataset from the Data page), a second input where the
           analysis takes one (Correlation, Regression), the region (the EOF
           page's with the modes of variability), the options, the output;
    Preview (on the Input card) opens a quick look at the input.

Run works for the analyses whose calculation is in (catalog `ready`; runs.py):
it runs on a worker thread, with a busy bar and the time it's taking, and its
result goes to the Results page. For the others Run is off; everything else
on the page works, so the settings can be tried out and are kept.
"""
from __future__ import annotations

from typing import Any, Dict, Optional

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QComboBox, QDoubleSpinBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QProgressBar, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from esdtools.tools.analysis import catalog as cat
from esdtools.tools.analysis.region import RegionPicker
from esdtools.tools.analysis.session import Session
from esdtools.tools.analysis.widgets import BUTTON_GAP, ROW_GAP, ToggleRow
from esdtools.ui import theme as T
from esdtools.ui.pages import page_header
from esdtools.ui.widgets import (
    Card, DangerButton, GhostButton, PrimaryButton, SectionTitle, SegmentedControl,
)

#: The page's cards stop growing past this width.
BODY_MAX_W = 1040
#: How often the bar, the stage and the time a run has taken are updated (ms).
RUN_TICK_MS = 200


class _Worker(QObject):
    """Runs a job on a thread of its own; `done(result, error)` on the GUI
    thread (a queued signal, as the emitting thread isn't the GUI's)."""

    done = Signal(object, object, object)

    def start(self, job, token=None):
        """`token` comes back with the result: which run it was (a cancelled
        run's result arrives late, and is dropped)."""
        import threading

        from esdtools.tools.analysis.compute.progress import Cancelled

        def work():
            try:
                result, error = job(), None
            except Cancelled as exc:
                result, error = None, exc
            except Exception as exc:              # noqa: BLE001 - handed back
                if not isinstance(exc, ValueError):   # a ValueError says what's wrong
                    import traceback
                    traceback.print_exc()
                result, error = None, exc
            self.done.emit(result, error, token)

        threading.Thread(target=work, name="analysis-run", daemon=True).start()


def input_label(item) -> str:
    names = item.names()
    what = names[0] if len(names) == 1 else f"{len(names)} variables ({', '.join(names[:3])}"
    if len(names) > 1:
        what += ", …)" if len(names) > 3 else ")"
    return f"{item.name}  —  {what}"


def _label(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("FieldLabel")
    return label


class OptionsForm(QWidget):
    """The analysis's options (catalog.Option), as a grid of controls."""

    changed = Signal()

    def __init__(self, options, parent=None):
        super().__init__(parent)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setHorizontalSpacing(12)
        self.grid.setVerticalSpacing(8)
        self.grid.setColumnMinimumWidth(0, 150)
        self.grid.setColumnStretch(1, 1)
        self.controls: Dict[str, QWidget] = {}
        #: Each option's widgets (label and control), to show and hide together.
        self.rows: Dict[str, list] = {}
        self.options = {o.key: o for o in options}
        for o in options:
            self._add(o)
        self.changed.connect(self._update_visible)
        self._update_visible()

    def _add(self, o: cat.Option):
        row = self.grid.rowCount()
        if o.kind == "check":
            w = ToggleRow(o.label, bool(o.default), o.tip)
            w.toggled.connect(lambda _v: self.changed.emit())
            self.grid.addWidget(w, row, 0, 1, 2)
            self.rows[o.key] = [w]
        else:
            if o.kind == "segment":
                w = SegmentedControl(o.choices, spacing=BUTTON_GAP)
                w.set_value(str(o.default))
                w.changed.connect(lambda _v: self.changed.emit())
            elif o.kind == "choice":
                w = QComboBox()
                w.setFixedHeight(T.CTRL_H)
                for value, text in o.choices.items():
                    w.addItem(text, value)
                w.setCurrentIndex(max(0, w.findData(o.default)))
                w.currentIndexChanged.connect(lambda _i: self.changed.emit())
            elif o.kind == "int":
                w = QSpinBox()
                w.setRange(int(o.minimum), int(o.maximum))
                w.setValue(int(o.default or 0))
                w.setSuffix(o.suffix)
                w.setFixedHeight(T.CTRL_H)
                w.setMinimumWidth(110)
                w.valueChanged.connect(lambda _v: self.changed.emit())
            elif o.kind == "float":
                w = QDoubleSpinBox()
                w.setRange(float(o.minimum), float(o.maximum))
                w.setDecimals(3 if o.maximum <= 1 else 2)
                w.setSingleStep(0.01 if o.maximum <= 1 else 0.25)
                w.setValue(float(o.default or 0))
                w.setSuffix(o.suffix)
                w.setFixedHeight(T.CTRL_H)
                w.setMinimumWidth(110)
                w.valueChanged.connect(lambda _v: self.changed.emit())
            else:
                w = QLineEdit(str(o.default or ""))
                w.setFixedHeight(T.CTRL_H)
                if o.suffix and hasattr(w, "setPlaceholderText"):
                    w.setPlaceholderText(o.suffix)
                w.editingFinished.connect(self.changed.emit)
            label = _label(o.label)
            self.grid.addWidget(label, row, 0, Qt.AlignLeft | Qt.AlignVCenter)
            self.grid.addWidget(w, row, 1, Qt.AlignLeft | Qt.AlignVCenter)
            self.rows[o.key] = [label, w]
            if o.tip:
                w.setToolTip(o.tip)
        self.controls[o.key] = w

    def is_shown(self, key: str, values: Optional[Dict[str, Any]] = None, depth: int = 0) -> bool:
        """An option shows while the option it depends on (catalog `when`)
        shows and has one of the values it names."""
        o = self.options.get(key)
        if o is None or not o.when or depth > 8:
            return True
        values = self.values() if values is None else values
        other, allowed = o.when
        return values.get(other) in allowed and self.is_shown(other, values, depth + 1)

    def _update_visible(self):
        values = self.values()
        for key, widgets in self.rows.items():
            shown = self.is_shown(key, values)
            for w in widgets:
                w.setVisible(shown)

    def values(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for key, w in self.controls.items():
            if isinstance(w, ToggleRow):
                out[key] = w.isChecked()
            elif isinstance(w, SegmentedControl):
                out[key] = w.value()
            elif isinstance(w, QComboBox):
                out[key] = w.currentData()
            elif isinstance(w, (QSpinBox, QDoubleSpinBox)):
                out[key] = w.value()
            else:
                out[key] = w.text()
        return out

    def set_values(self, values: Dict[str, Any]) -> None:
        for key, value in (values or {}).items():
            w = self.controls.get(key)
            if w is None or value is None:
                continue
            try:
                if isinstance(w, ToggleRow):
                    w.setChecked(bool(value))
                elif isinstance(w, SegmentedControl):
                    w.set_value(str(value))
                elif isinstance(w, QComboBox):
                    w.setCurrentIndex(max(0, w.findData(value)))
                elif isinstance(w, QDoubleSpinBox):
                    w.setValue(float(value))
                elif isinstance(w, QSpinBox):
                    w.setValue(int(value))
                else:
                    w.setText(str(value))
            except (TypeError, ValueError):
                pass
        self.changed.emit()                  # (shows and hides the rows that depend)


class AnalysisPage(QWidget):
    """`dataRequested`: the user wants the Data page (to load something);
    `resultsRequested`: the Results page (to see what Run made)."""

    dataRequested = Signal()
    resultsRequested = Signal()
    #: Send to Plot Studio: the page's last result.
    plotterRequested = Signal(object)

    def __init__(self, analysis: cat.Analysis, session: Session, parent=None,
                 header: bool = True):
        """`header`: the page's own title card (off on a topic's tab, where the
        topic page shows the title)."""
        super().__init__(parent)
        self.analysis = analysis
        self.session = session
        self._running = False
        self._run_started = 0.0
        self._progress = None
        self._token = 0
        #: The result of this page's last run (Send to Plot Studio).
        self.last_result = None
        self._worker = _Worker(self)
        self._worker.done.connect(self._run_done)
        self._run_timer = QTimer(self)
        self._run_timer.timeout.connect(self._tick)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        if header:
            col.addWidget(page_header(analysis.icon, analysis.title, analysis.about))
        else:
            col.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.NoFrame)
        body = QWidget()
        body.setObjectName("PageBody")
        outer = QHBoxLayout(body)
        outer.setContentsMargins(0, 0, 8, 0)
        column = QWidget()
        column.setMaximumWidth(BODY_MAX_W)
        left = QVBoxLayout(column)
        left.setContentsMargins(0, 0, 0, 0)
        left.setSpacing(10)
        left.addWidget(self._input_card())
        if analysis.second:
            left.addWidget(self._second_card())
        if analysis.region:
            left.addWidget(self._region_card())
        left.addWidget(self._options_card())
        left.addWidget(self._output_card())
        if analysis.second and analysis.second_when:
            self.options.changed.connect(self._update_second_card)
            self._update_second_card()
        left.addStretch()
        outer.addWidget(column, 1)
        outer.addStretch(0)
        scroll.setWidget(body)
        col.addWidget(scroll, 1)

        session.datasetsChanged.connect(self.refresh_inputs)
        session.resultsChanged.connect(self.refresh_inputs)
        self.refresh_inputs()

    # -- cards --------------------------------------------------------------------
    def _card(self, icon_name: str, title: str, note: str = ""):
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 14)
        lay.setSpacing(10)
        lay.addWidget(SectionTitle(icon_name, title, note))
        return card, lay

    def _input_card(self) -> QWidget:
        card, lay = self._card("database", "Input")
        row = QHBoxLayout()
        row.setSpacing(ROW_GAP)
        self.input_combo = QComboBox()
        self.input_combo.setFixedHeight(T.CTRL_H)
        self.input_combo.currentIndexChanged.connect(self._on_input)
        row.addWidget(self.input_combo, 1)
        self.preview_btn = GhostButton("Preview", "chart")
        self.preview_btn.setToolTip("A quick look at the input: its time mean, or its "
                                    "area-mean series")
        self.preview_btn.clicked.connect(self.preview_input)
        row.addWidget(self.preview_btn)
        load = GhostButton("Load", "folder")
        load.setToolTip("The Data page, to load a file or change what is used of it")
        load.clicked.connect(self.dataRequested.emit)
        row.addWidget(load)
        lay.addLayout(row)
        self.input_note = QLabel("")
        self.input_note.setObjectName("Muted")
        self.input_note.setWordWrap(True)
        lay.addWidget(self.input_note)
        return card

    def _second_card(self) -> QWidget:
        card, lay = self._card("scatter", self.analysis.second,
                               self.analysis.second_note or
                               "a dataset, a result (an index or PC), or a region's mean")
        self.second_card = card
        self.second_combo = QComboBox()
        self.second_combo.setFixedHeight(T.CTRL_H)
        lay.addWidget(self.second_combo)
        self.second_region = RegionPicker("eof")
        self.second_region.setVisible(False)
        self.second_combo.currentIndexChanged.connect(
            lambda _i: self.second_region.setVisible(
                self.second_combo.currentData() == "__box__"))
        lay.addWidget(self.second_region)
        return card

    def _update_second_card(self):
        """The second card shows while the option it goes with says so
        (catalog `second_when`: Target grid while regridding onto a dataset's)."""
        key, allowed = self.analysis.second_when
        self.second_card.setVisible(self.options.values().get(key) in allowed)

    def _region_card(self) -> QWidget:
        """The region: a switch to use the dataset's own (Data page), and the
        picker, folded away while the switch is on."""
        eof = self.analysis.region == "eof"
        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(T.CARD_PAD, 12, T.CARD_PAD, 12)
        lay.setSpacing(10)
        head = QHBoxLayout()
        head.setSpacing(ROW_GAP)
        head.addWidget(SectionTitle("map", "Domain" if eof else "Region",
                                    "a mode of variability, a region, or your own box"
                                    if eof else ""), 1)
        self.use_dataset_region = ToggleRow(
            "Use the dataset's region (Data page)", not eof,
            "On: the region set for the dataset on the Data page. Off: a region of this "
            "page's own (a mode of variability, a region, or a box), shown below.")
        head.addWidget(self.use_dataset_region)
        lay.addLayout(head)
        self.region = RegionPicker("eof" if eof else "region")
        self.region.setVisible(eof)
        self.use_dataset_region.toggled.connect(lambda on: self.region.setVisible(not on))
        lay.addWidget(self.region)
        return card

    def _options_card(self) -> QWidget:
        card, lay = self._card("sliders", "Options")
        self.options = OptionsForm(self.analysis.options)
        lay.addWidget(self.options)
        return card

    def _output_card(self) -> QWidget:
        card, lay = self._card("inbox", "Output")
        row = QHBoxLayout()
        row.addWidget(_label("Name"))
        self.output_name = QLineEdit()
        self.output_name.setFixedHeight(T.CTRL_H)
        self.output_name.setPlaceholderText(f"{self.analysis.title} of …")
        row.addWidget(self.output_name, 1)
        lay.addLayout(row)
        self.run_btn = PrimaryButton("Run", "check")
        self.run_btn.setEnabled(False)
        self.run_btn.clicked.connect(lambda: self.run())
        buttons = QHBoxLayout()
        buttons.setSpacing(10)
        self.run_bar = QProgressBar()
        self.run_bar.setRange(0, 100)
        self.run_bar.setValue(0)
        self.run_bar.setTextVisible(True)
        self.run_bar.setFormat("%p%")
        self.run_bar.setAlignment(Qt.AlignCenter)
        self.run_bar.setFixedSize(170, 20)
        self.run_bar.setToolTip("How far the calculation is")
        self.run_bar.setStyleSheet(
            f"QProgressBar {{ border: 1px solid {T.FIELD_BORDER}; border-radius: 6px; "
            f"background: {T.FIELD_BG}; color: {T.TEXT}; font-weight: 600; }} "
            f"QProgressBar::chunk {{ background: {T.ACCENT}; border-radius: 5px; }}")
        self.run_bar.setVisible(False)
        buttons.addWidget(self.run_bar)
        self.run_note = QLabel("" if self.analysis.ready
                               else "The calculation comes in the next step: this page "
                                    "is here to try out the settings.")
        self.run_note.setObjectName("Muted")
        self.run_note.setWordWrap(True)
        buttons.addWidget(self.run_note, 1)
        self.results_btn = GhostButton("See it in Results", "inbox")
        self.results_btn.setToolTip("The Results page: a preview, Open in Plot Studio, "
                                    "Save as NetCDF")
        self.results_btn.clicked.connect(self.resultsRequested.emit)
        self.results_btn.setVisible(False)
        buttons.addWidget(self.results_btn)
        self.code_btn = GhostButton("Code", "code")
        self.code_btn.setToolTip("The code of this analysis with these settings: a Python "
                                 "script that does what Run does, or (expert) everything that "
                                 "runs, every function in full. To read, copy or save")
        self.code_btn.clicked.connect(lambda: self.show_code())
        self.code_btn.setVisible(self.analysis.ready)
        buttons.addWidget(self.code_btn)
        self.plotter_btn = GhostButton("Send to Plot Studio", "waves")
        self.plotter_btn.setToolTip("This page's last result as a new layer in "
                                    "Plot Studio (started if it isn't open). Run first.")
        self.plotter_btn.clicked.connect(lambda: self.plotterRequested.emit(self.last_result))
        self.plotter_btn.setEnabled(False)
        self.plotter_btn.setVisible(self.analysis.ready)
        buttons.addWidget(self.plotter_btn)
        self.cancel_btn = DangerButton("Cancel")
        self.cancel_btn.setToolTip("Stop the calculation. Nothing is kept from it.")
        self.cancel_btn.clicked.connect(self.cancel)
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.setVisible(self.analysis.ready)
        buttons.addWidget(self.cancel_btn)
        buttons.addWidget(self.run_btn)
        lay.addLayout(buttons)
        return card

    # -- inputs ---------------------------------------------------------------------
    def refresh_inputs(self):
        current = self.input_combo.currentData()
        self.input_combo.blockSignals(True)
        self.input_combo.clear()
        for item in self.session.ready_inputs():
            self.input_combo.addItem(input_label(item), item.name)
        for r in self.session.results:
            self.input_combo.addItem(f"Result: {r.name}", f"result:{r.name}")
        if self.input_combo.count() == 0:
            self.input_combo.addItem("No data yet: load a file on the Data page", None)
        i = self.input_combo.findData(current)
        self.input_combo.setCurrentIndex(max(0, i))
        self.input_combo.blockSignals(False)
        if self.analysis.second:
            cur2 = self.second_combo.currentData()
            self.second_combo.blockSignals(True)
            self.second_combo.clear()
            if self.analysis.second_box:
                self.second_combo.addItem("The mean over a region or mode (below)",
                                          "__box__")
            for item in self.session.ready_inputs():
                self.second_combo.addItem(input_label(item), item.name)
            for r in self.session.results:
                self.second_combo.addItem(f"Result: {r.name}", f"result:{r.name}")
            if self.second_combo.count() == 0:
                self.second_combo.addItem("No data yet: load a file on the Data page", None)
            self.second_combo.setCurrentIndex(max(0, self.second_combo.findData(cur2)))
            self.second_combo.blockSignals(False)
            self.second_region.setVisible(self.second_combo.currentData() == "__box__")
        self._on_input()

    def select_input(self, name: str) -> None:
        i = self.input_combo.findData(name)
        if i >= 0:
            self.input_combo.setCurrentIndex(i)

    def _on_input(self, _index: int = -1):
        name = self.input_combo.currentData()
        item = self.session.find(name) if isinstance(name, str) else None
        self.preview_btn.setEnabled(item is not None)
        if item is None:
            self.input_note.setText("" if name else
                                    "Load a file and choose a variable on the Data page.")
        else:
            note = self.session.describe(item)
            var = self.session.var_info(item)
            if var is not None:
                dims = " × ".join(f"{d} ({n})" for d, n in zip(var.dims, var.shape, strict=True))
                note = f"{var.long_name or var.name} ({var.units or 'no units'}), {dims}\n{note}"
            self.input_note.setText(note)
            if not self.output_name.text():
                self.output_name.setPlaceholderText(f"{self.analysis.title} of {item.name}")
        self.run_btn.setEnabled(self.analysis.ready and item is not None and not self._running)

    # -- state -----------------------------------------------------------------------
    def settings(self) -> Dict[str, Any]:
        """What the page is set to (kept between sessions; what Run will use)."""
        out: Dict[str, Any] = {"options": self.options.values(),
                               "input": self.input_combo.currentData()}
        if self.analysis.region:
            box, name = self.region.value()
            out["region"] = {"box": box, "name": name,
                             "from_dataset": self.use_dataset_region.isChecked()}
        if self.analysis.second:
            box, name = self.second_region.value()
            out["second"] = {"source": self.second_combo.currentData(),
                             "box": box, "name": name}
        return out

    def restore(self, value: Optional[Dict[str, Any]]) -> None:
        if not isinstance(value, dict):
            return
        self.options.set_values(value.get("options") or {})
        region = value.get("region")
        if self.analysis.region and isinstance(region, dict):
            box = region.get("box")
            self.region.set_value(tuple(box) if box else None, region.get("name") or "")
            self.use_dataset_region.setChecked(bool(region.get("from_dataset")))
        second = value.get("second")
        if self.analysis.second and isinstance(second, dict):
            box = second.get("box")
            self.second_region.set_value(tuple(box) if box else None, second.get("name") or "")
        if self.analysis.second and self.analysis.second_when:
            self._update_second_card()

    def current_input(self):
        name = self.input_combo.currentData()
        return self.session.find(name) if isinstance(name, str) else None

    def preview_input(self):
        from esdtools.tools.analysis.preview import preview
        preview(self.session, self.current_input(), self)

    def reset_settings(self):
        """Every setting on this page back to its default (the input stays)."""
        self.options.set_values(cat.defaults(self.analysis))
        if self.analysis.region:
            self.region.set_value(None, "")
            self.use_dataset_region.setChecked(self.analysis.region != "eof")
        if self.analysis.second:
            self.second_combo.setCurrentIndex(0)
            self.second_region.set_value(None, "")
            self.second_region.setVisible(self.second_combo.currentData() == "__box__")
            if self.analysis.second_when:
                self._update_second_card()
        self.output_name.clear()

    def run(self, wait: bool = False):
        """Run the analysis on the input (on a worker thread; with `wait`,
        here and now). Its result goes to the session (the Results page)."""
        from esdtools.tools.analysis import runs
        job_fn = runs.runner(self.analysis.key) if self.analysis.ready else None
        if job_fn is None:
            self._say(f"{self.analysis.title}: the calculation isn't in yet.")
            return
        if self._running:
            return
        item = self.current_input()
        if item is None:
            self._note("Choose a dataset from the Data page, or a result, first.",
                       "warning")
            return
        settings = self.settings()
        region = settings.get("region") or {}
        if self.analysis.region and not region.get("from_dataset") and region.get("box"):
            item = runs.with_domain(item, region["box"], region.get("name") or "")
        name = self.output_name.text().strip() or f"{self.analysis.title} of {item.name}"
        options = dict(settings.get("options") or {})

        from esdtools.tools.analysis.compute.progress import Progress
        progress = self._progress = Progress()
        self._token += 1
        token = self._token

        snapshot = [i.to_json() for i in self.session.inputs]

        def job():
            result = job_fn(self.session, item, options, name, settings, progress=progress)
            if result is not None and not getattr(result, "inputs", None):
                result.inputs = snapshot
            return result

        self._set_running(True, f"{self.analysis.title} of {item.name}")
        if wait:
            from esdtools.tools.analysis.compute.progress import Cancelled
            try:
                result, error = job(), None
            except Cancelled as exc:
                result, error = None, exc
            except Exception as exc:              # noqa: BLE001 - said on the page
                if not isinstance(exc, ValueError):   # a ValueError says what's wrong
                    import traceback
                    traceback.print_exc()
                result, error = None, exc
            self._run_done(result, error, token)
        else:
            self._worker.start(job, token)

    def show_code(self):
        """Code…: the code dialog (code_view.py) for this page as it is set now."""
        from esdtools.tools.analysis import code_export
        if self.current_input() is None:
            self._note("Choose a dataset from the Data page, or a result, first.", "warning")
            return None
        self.code_dialog = code_export.dialog(self.session, code_export.page_code(self),
                                              parent=self)
        self.code_dialog.show()
        return self.code_dialog

    def save_code(self, path: str = "") -> str:
        """A Python script of this page's analysis as it is set now
        (code_export.py); results it reads go next to it as NetCDF."""
        from esdtools.tools.analysis import code_export, memory
        if self.current_input() is None:
            self._note("Choose a dataset from the Data page, or a result, first.", "warning")
            return ""
        if not path:
            import os

            from PySide6.QtWidgets import QFileDialog
            start = os.path.join(memory.last_dir(), code_export.file_name(
                self.analysis.title, self.output_name.text().strip()))
            path, _ = QFileDialog.getSaveFileName(self, "Save the Python code", start,
                                                  "Python (*.py)")
        if not path:
            return ""
        if not path.endswith(".py"):
            path += ".py"
        try:
            text, to_save = code_export.for_page(self, path)
            made = code_export.write(text, to_save, path)
        except Exception as exc:                  # noqa: BLE001 - said on the page
            self._note(f"Couldn't write the code: {exc}", "error")
            return ""
        extra = f" (and {len(made) - 1} result file(s) it reads)" if len(made) > 1 else ""
        self._note(f"Saved the Python code: {made[0]}{extra}", "done")
        self._say(f"Saved {made[0]}")
        return made[0]

    def cancel(self):
        """Stop the run: the page is free at once; the calculation stops at its
        next step (a decomposition under way finishes first) and is dropped."""
        if not self._running or self._progress is None:
            return
        self._progress.cancel()
        self._token += 1                          # its result, if it comes, is dropped
        self._set_running(False)
        self.run_bar.setVisible(False)
        self._note("Cancelled: nothing was kept.", "warning")
        self._say(f"{self.analysis.title}: cancelled.")

    def _set_running(self, on: bool, what: str = ""):
        import time
        self._running = on
        self.run_btn.setEnabled(not on and self.current_input() is not None)
        self.run_btn.setText("Running" if on else "Run")
        self.run_bar.setVisible(on)
        self.cancel_btn.setEnabled(on)
        if on:
            self.run_bar.setValue(0)
            self._what = what
            self.results_btn.setVisible(False)
            self._run_started = time.monotonic()
            self._tick()
            self._run_timer.start(RUN_TICK_MS)
        else:
            self._run_timer.stop()

    def _tick(self):
        """The bar (% done), what it is doing, and the time so far and left."""
        import time
        if not self._running:
            return
        spent = time.monotonic() - self._run_started
        fraction, text = self._progress.snapshot() if self._progress is not None else (0, "")
        self.run_bar.setValue(int(round(100 * fraction)))
        left = ""
        if 0.05 < fraction < 1.0 and spent > 2:
            left = f", about {max(1, round(spent * (1 - fraction) / fraction))} s to go"
        self._note(f"{getattr(self, '_what', '')}: {text or 'starting'}… "
                   f"{100 * fraction:.0f}% · {spent:.0f} s{left}")

    def _run_done(self, result, error, token=None):
        import html
        import time

        from esdtools.tools.analysis.compute.progress import Cancelled
        if token is not None and token != self._token:
            return                                # a cancelled run, finishing late
        spent = time.monotonic() - self._run_started
        self._set_running(False)
        if isinstance(error, Cancelled):
            self._note("Cancelled: nothing was kept.", "warning")
            return
        if error is not None:
            self._note(f"Couldn't run it: {html.escape(str(error))}", "error")
            self._say(f"{self.analysis.title}: {error}")
            return
        result = self.session.add_result(result)
        self.last_result = result
        self.plotter_btn.setEnabled(True)
        self.plotter_btn.setToolTip(f"“{result.name}” as a new layer in Plot Studio "
                                    "(started if it isn't open)")
        self._note(f"Done in {spent:.1f} s: “{html.escape(result.name)}”. "
                   f"{html.escape(result.summary)}", "done")
        self.results_btn.setVisible(True)
        self._say(f"{result.name}: done. {result.summary}")

    def _note(self, text: str, state: str = ""):
        color = {"error": T.DANGER, "warning": getattr(T, "WARNING", T.DANGER),
                 "done": getattr(T, "SUCCESS", T.ACCENT)}.get(state)
        self.run_note.setText(text)
        self.run_note.setStyleSheet(f"color: {color};" if color else "")

    def _say(self, text: str):
        window = self.window()
        bar = getattr(window, "statusBar", None)
        if callable(bar):
            try:
                bar().showMessage(text, 8000)
            except Exception:                     # noqa: BLE001 - no status bar
                pass
