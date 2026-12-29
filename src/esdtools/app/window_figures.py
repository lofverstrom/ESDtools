"""
window_figures.py

MainWindow's Figure page (a mixin): its panels, and figures in bulk
(series of plots, core/series.py).
"""
from __future__ import annotations

import os

from PySide6.QtCore import Qt

from esdtools import __version__ as APP_VERSION  # (window.APP_VERSION)

from esdtools.core import plot_state


class WindowFigures:
    """The Figure page's panels, and figures in bulk (series)."""

    # -- the Figure page: panels ------------------------------------------------------
    def add_to_figure(self):
        """The Plot page's "＋ Add to figure": keep the plot as a panel."""
        panel = self.plot_page.panel_snapshot()
        if panel is None:
            self.statusBar().showMessage("Nothing to add yet: plot some data first.", 6000)
            return
        page = getattr(self, "figure_page", None) or self.page("figure")
        n = page.add_panel(panel)
        text = (f"Added to the multi-panel figure "
                f"({n} panel{'s' if n != 1 else ''})")
        view = getattr(self.plot_page, "view", None)
        if view is not None and hasattr(view, "show_toast"):
            view.show_toast("✓  " + text, 1800)     # over the map, for a moment
        self.plot_page._flash(f"“{panel['name']}”: {text.lower()}.")

    def open_panel(self, panel):
        """A panel back on the Plot page (to change it): its layers, map and
        figure, as a saved plot opens (Load plot asks first if layers would go).
        Until another is opened, the Plot page's "⟳ Update panel" puts the
        plot back in its place (update_figure_panel)."""
        if not isinstance(panel, dict):
            return
        if self._load_panel(panel):
            self.set_editing_panel(panel.get("id", ""))
            if panel.get("minus"):
                label = (panel.get("minus") or {}).get("label", "") or "its reference"
                self.plot_page._flash(f"This panel shows a difference: here it is the member "
                                      f"itself; ⟳ Update panel keeps it minus {label}.")

    def _load_panel(self, panel) -> bool:
        """A panel's layers, map and figure on the Plot page (True if loaded)."""
        import tempfile
        from esdtools.core import data_model as _dm
        layers = [_dm.LayerSpec.from_dict(d) for d in panel.get("layers") or []]
        fd, path = tempfile.mkstemp(prefix="esdtools_panel_",
                                    suffix="." + plot_state.EXTENSION)
        os.close(fd)
        try:
            doc = plot_state.make(layers, panel.get("map") or {}, panel.get("options") or {},
                                  path, APP_VERSION)
            plot_state.write(path, doc)
            loaded = self.load_plot_state(path)
        finally:
            try:
                os.remove(path)
            except OSError:
                pass
        return bool(loaded)

    def set_editing_panel(self, pid: str = "") -> None:
        """The panel of the multi-panel figure open on the Plot page ("": none;
        that also ends editing a series' template)."""
        page = getattr(self, "figure_page", None) or self.page("figure")
        if pid and (page is None or pid not in page.panels):
            pid = ""
        self._editing_panel = pid
        self._editing_series = ""
        if page is not None:
            page.set_editing(pid)
            if page.editing_series:
                page.set_editing_series("")
        label = page.panel_label(pid) if (page is not None and pid) else ""
        self.plot_page.set_panel_editing(label)

    def update_figure_panel(self):
        """The Plot page's "⟳ Update panel": the plot as it is now, in place of
        the panel it was opened from (its place, letter and name kept)."""
        if getattr(self, "_editing_series", ""):
            self.update_series_template()
            return
        pid = getattr(self, "_editing_panel", "")
        page = getattr(self, "figure_page", None) or self.page("figure")
        panel = self.plot_page.panel_snapshot()
        if panel is None:
            self.statusBar().showMessage("Nothing to put back yet: plot some data first.", 6000)
            return
        if page is None or not pid or pid not in page.panels:
            self.set_editing_panel("")
            self.add_to_figure()
            return
        page.replace_panel(pid, panel)
        label = page.panel_label(pid)
        text = f"Panel {label} updated in the multi-panel figure".replace("  ", " ")
        view = getattr(self.plot_page, "view", None)
        if view is not None and hasattr(view, "show_toast"):
            view.show_toast("✓  " + text, 1800)
        self.plot_page._flash(text + ".")

    # -- figures in bulk: series (core/series.py) ------------------------------------
    # A series' slow part (reading every member once for one color range, and
    # saving a file per member) runs on a thread with progress and Cancel, as
    # the Movie page's frames do: ui/task_runner.TaskRunner, borrowed from
    # there, with app/series_dialog.SeriesProgress as its window. `wait`
    # runs it here instead (tests).
    def _series_job(self, title: str, fn, done, wait: bool = False) -> None:
        """fn(progress, cancelled) on a thread, a progress window with
        Cancel meanwhile; then done(result, error) here."""
        if wait:
            try:
                result, error = fn(lambda *a: None, lambda: False), None
            except Exception as exc:                  # noqa: BLE001 - said by done
                result, error = None, exc
            done(result, error)
            return
        from esdtools.app.series_dialog import SeriesProgress
        from esdtools.ui.task_runner import TaskRunner
        runner = TaskRunner(self)
        box = SeriesProgress(title, self, cancel=runner.cancel)
        # Queued: the runner's signals come from its thread; these run here.
        runner.progress.connect(box.show_progress, Qt.QueuedConnection)

        def finished(result, error):
            box.close()
            box.deleteLater()
            runner.deleteLater()
            self._series_runner = None
            done(result, error)

        runner.finished.connect(finished, Qt.QueuedConnection)
        self._series_runner = runner                 # kept while it runs
        box.show()
        runner.start(fn)

    def _series_say(self, text: str, error: bool = False) -> None:
        """A series' outcome: over the Plot page's map and on the Multi-panel
        page; an error also in the status bar."""
        page = getattr(self, "figure_page", None) or self.page("figure")
        if page is not None:
            page._say(text, "error" if error else "normal")
        if error:
            self.statusBar().showMessage(text, 9000)
            return
        view = getattr(self.plot_page, "view", None)
        if view is not None and hasattr(view, "show_toast"):
            view.show_toast("✓  " + text, 2200)
        self.plot_page._flash(text)

    @staticmethod
    def _series_work(series, store, files=None):
        """The job of making a series: one color range (and arrow scale) for
        all, read from every member, when the series wants it; then a file
        per member when `files` (FilesBox.value()) is given."""
        from esdtools.core import series as SR

        def work(progress, cancelled):
            out = series
            if SR.needs_shared(out):
                held, held_vectors = SR.shared_ranges(out, store, progress, cancelled)
                out = SR.with_shared(out, held, held_vectors)
            written = []
            if files and not cancelled():
                written = SR.save_members(out, store, files["folder"], files["pattern"],
                                          files["format"], files["dpi"],
                                          progress=progress, cancelled=cancelled)
            return {"series": out, "written": written, "cancelled": bool(cancelled())}
        return work

    def make_series(self, spec=None, wait: bool = False):
        """The Plot page's "Make a series…": the plot as the template of a
        series (SeriesDialog asks what varies, which members, how they share
        colors, where names go, and what comes out), its members' panels on
        the Multi-panel page and/or a file each. `spec` (SeriesDialog.collect)
        skips the window (tests)."""
        from esdtools.core import series as SR
        template = self.plot_page.panel_snapshot()
        if template is None:
            self.statusBar().showMessage("Nothing to make a series of yet: plot some data first.",
                                         6000)
            return None
        if spec is None:
            from esdtools.app.series_dialog import SeriesDialog
            dialog = SeriesDialog(template, self.store, self)
            if not dialog.exec() or dialog.spec is None:
                return None
            spec = dialog.spec
        try:
            row_kind = spec.get("row_kind", "") if spec.get("rows") else ""
            series = SR.make_series(template, spec["kind"], spec["members"],
                                    spec.get("colors", "span"), spec.get("arrows", "span"),
                                    spec.get("label", "right"),
                                    name=spec.get("name") or SR.default_name(
                                        template, spec["kind"], row_kind),
                                    rows=spec.get("rows") or [], row_kind=row_kind,
                                    minus=spec.get("minus") or None,
                                    diff_colors=spec.get("diff_colors", "diverging"),
                                    show_reference=spec.get("show_reference", True))
        except SR.SeriesError as exc:
            self._series_say(f"Couldn't make the series: {exc}", error=True)
            return None
        output = spec.get("output", "figure")
        files = spec.get("files") if output in ("files", "both") else None
        made = {}

        def done(result, error):
            if error is not None:
                self._series_say(f"Couldn't make the series: {error}", error=True)
                return
            out = result["series"]
            made["series"] = out
            n = len(SR.cells(out))
            words = []
            if output in ("figure", "both") and not result["cancelled"]:
                page = getattr(self, "figure_page", None) or self.page("figure")
                page.add_series(out)
                words.append(f"{n} panel{'s' if n != 1 else ''} added to the multi-panel figure")
            if result["written"]:
                k = len(result["written"])
                words.append(f"{k} file{'s' if k != 1 else ''} saved in "
                             f"{os.path.dirname(result['written'][0])}")
            if result["cancelled"]:
                words.append("stopped before the end")
            self._series_say(f"Series “{out['name']}”: " + "; ".join(words or ["nothing made"])
                             + ".")

        self._series_job("Making the series", self._series_work(series, self.store, files),
                         done, wait)
        return made.get("series")

    def open_series_template(self, sid: str) -> None:
        """A series' "Edit template": its template on the Plot page; there
        "⟳ Update all" makes every member again from it."""
        page = getattr(self, "figure_page", None) or self.page("figure")
        series = page.series.get(sid) if page is not None else None
        if series is None:
            return
        if not self._load_panel(series["template"]):
            return
        self._editing_panel = ""
        self._editing_series = sid
        page.set_editing("")
        page.set_editing_series(sid)
        from esdtools.core import series as SR
        self.plot_page.set_panel_editing(f"“{series.get('name', 'Series')}”",
                                         series_count=len(SR.cells(series)))

    def update_series_template(self, wait: bool = False):
        """The Plot page's "⟳ Update all": the plot as it is now becomes the
        series' template, and every member is made again from it (a member
        changed on its own is left as it is)."""
        from esdtools.core import series as SR
        sid = getattr(self, "_editing_series", "")
        page = getattr(self, "figure_page", None) or self.page("figure")
        old = page.series.get(sid) if (page is not None and sid) else None
        if old is None:
            self.set_editing_panel("")
            return None
        template = self.plot_page.panel_snapshot()
        if template is None:
            self.statusBar().showMessage("Nothing to put back yet: plot some data first.", 6000)
            return None
        series = SR.rebuild(old, template)
        made = {}

        def done(result, error):
            if error is not None:
                self._series_say(f"Couldn't update the series: {error}", error=True)
                return
            if result["cancelled"]:
                self._series_say("Not updated: stopped before the end.", error=True)
                return
            out = result["series"]
            made["series"] = out
            ids = page.update_series(out)
            self._series_say(f"Updated {len(ids)} panel{'s' if len(ids) != 1 else ''} of "
                             f"“{out['name']}”.")

        self._series_job("Updating the series", self._series_work(series, self.store),
                         done, wait)
        return made.get("series")

    def edit_series_members(self, sid: str, spec=None, wait: bool = False):
        """A series' "Members…": add members or take some out (and change how
        they share colors and show their names). `spec` skips the window."""
        from esdtools.core import series as SR
        page = getattr(self, "figure_page", None) or self.page("figure")
        old = page.series.get(sid) if page is not None else None
        if old is None:
            return None
        if spec is None:
            from esdtools.app.series_dialog import SeriesDialog
            dialog = SeriesDialog(old["template"], self.store, self, series=old)
            if not dialog.exec() or dialog.spec is None:
                return None
            spec = dialog.spec
        try:
            series = SR.with_members(old, spec["members"], spec.get("colors", ""),
                                     spec.get("arrows", ""), spec.get("label", ""),
                                     rows=spec.get("rows") if "rows" in spec else None,
                                     row_kind=spec.get("row_kind", ""),
                                     minus=spec.get("minus") if "minus" in spec else None,
                                     diff_colors=spec.get("diff_colors", ""),
                                     show_reference=spec.get("show_reference"))
        except SR.SeriesError as exc:
            self._series_say(f"Couldn't change the members: {exc}", error=True)
            return None
        made = {}

        def done(result, error):
            if error is not None:
                self._series_say(f"Couldn't change the members: {error}", error=True)
                return
            if result["cancelled"]:
                self._series_say("Members not changed: stopped before the end.", error=True)
                return
            out = result["series"]
            made["series"] = out
            page.set_series_members(out)
            n = len(SR.cells(out))
            self._series_say(f"“{out['name']}” has {n} panel{'s' if n != 1 else ''} now.")

        self._series_job("Changing the members", self._series_work(series, self.store),
                         done, wait)
        return made.get("series")

    def save_series_files(self, sid: str, files=None, wait: bool = False):
        """A series' "Save each as a file…": every member as a figure file
        of its own. `files` (FilesBox.value()) skips the window."""
        page = getattr(self, "figure_page", None) or self.page("figure")
        series = page.series.get(sid) if page is not None else None
        if series is None:
            return None
        if files is None:
            from esdtools.app.series_dialog import FilesDialog
            dialog = FilesDialog(series, self)
            if not dialog.exec() or dialog.spec is None:
                return None
            files = dialog.spec
        from esdtools.core import series as SR
        made = {}

        def work(progress, cancelled):
            return SR.save_members(series, self.store, files["folder"], files["pattern"],
                                   files["format"], files["dpi"], progress=progress,
                                   cancelled=cancelled)

        def done(result, error):
            if error is not None:
                self._series_say(f"Couldn't save the files: {error}", error=True)
                return
            made["written"] = result or []
            k = len(made["written"])
            n = len(SR.cells(series))
            text = (f"“{series.get('name', 'Series')}”: {k} file{'s' if k != 1 else ''} saved "
                    f"in {files['folder']}")
            self._series_say(text + ("." if k == n else " (stopped before the end)."))

        self._series_job("Saving the files", work, done, wait)
        return made.get("written")
