"""
pages.py

The window's own pages, registered as tools (see tools/registry.py) so the
sidebar is built the same way for all of them: Load Data, Pre-process and
Plot (the steps from data to figure), Movie and Export data (what comes out
of it), Settings, and the help pages.

These pages are wired to the window itself (its layers, its sidebar, each
other), so their build and show functions call the window's own methods;
a tool from elsewhere uses only what registry.py lists.

Only Load Data is made when the window opens; every other page is made the
first time it is shown or asked for (lazy=True), so the window appears
without first importing matplotlib and Cartopy and drawing a map. The
window's plot_page, pre_page, settings_page ... make their page when first
used (MainWindow.__getattr__).
"""
from __future__ import annotations

from esdtools.tools.registry import Tool, register


# -- building -------------------------------------------------------------------
def _build_load(w):
    from PySide6.QtWidgets import QStackedWidget, QVBoxLayout, QWidget

    from esdtools.app.load_common import DetailBar
    w.editor_stack = QStackedWidget()
    # Detail (thin / stride) sits above the layer tabs: it isn't any one
    # layer's own setting, and it's the same one the Plot page's Show box has
    # (wired together below), so it stays put across layers.
    w.detail_bar = DetailBar()
    w.detail_bar.changed.connect(w._on_load_detail)
    w.load_container = QWidget()
    lay = QVBoxLayout(w.load_container)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(0)
    lay.addWidget(w.detail_bar)
    lay.addWidget(w.editor_stack, 1)
    return w.load_container


def _build_preprocess(w):
    from esdtools.app.preprocess_page import PreprocessPage
    w.pre_page = PreprocessPage(w.store)
    w.pre_page.changed.connect(w._on_processing_changed)
    w.pre_page.calculateRequested.connect(w._on_pre_calculate)
    w.pre_page.timeAxisChanged.connect(w._on_time_axis)
    w.pre_page.analyseRequested.connect(
        lambda i: w.show_opening(w.pre_page.plugin_btn, w.open_analysis(i)))
    w.pre_page.trendRequested.connect(
        lambda i: w.show_opening(w.pre_page.trend_btn, w.send_to_analysis(i, "trends")))
    # Whether a layer is already worked out: in the data the Plot page draws from.
    w.pre_page.is_calculated = lambda spec: (w.built("plot")
                                             and w.plot_page.has_data(spec))
    w.pre_page.layerChosen.connect(w._on_pre_layer)
    w.pre_page.hatchOnlyChanged.connect(w._on_hatch_only)
    w.pre_page.goToPlot.connect(w.go_to_plot)
    w.pre_page.copyStepsRequested.connect(w.copy_steps)
    # Detail: the same setting as Load Data's bar and the Plot page's Show box.
    w.pre_page.detail_bar.set_value(*w.detail_bar.value())
    w.pre_page.detail_bar.changed.connect(
        lambda thin, stride: (w.detail_bar.set_value(thin, stride),
                              w._on_load_detail(thin, stride)))
    return w.pre_page


def _build_plot(w):
    from esdtools.tools.plotter.plot_page import PlotPage
    page = w.plot_page = PlotPage()
    page.backRequested.connect(w.show_load)
    page.layerStyleChanged.connect(w._on_plot_style_changed)
    page.timeChanged.connect(w._on_plot_time_changed)
    page.detailChanged.connect(lambda thin, stride: (
        w.detail_bar.set_value(thin, stride),
        w.pre_page.detail_bar.set_value(thin, stride) if w.built("preprocess") else None))
    page.openStateRequested.connect(w.open_plot_state)
    page.saveStateRequested.connect(w.save_plot_state)
    page.mapStyleChanged.connect(
        lambda v: w.settings_page.show_value("map_style", v) if w.built("settings") else None)
    page.addToFigureRequested.connect(w.add_to_figure)
    page.analysisRegionRequested.connect(
        lambda index, region: w.send_to_analysis(index, "timeseries", region))
    page.makeSeriesRequested.connect(lambda: w.make_series())
    page.sectionAlongRequested.connect(w.section_along)
    page.regionLayerRequested.connect(w.region_line_layer)
    page.updatePanelRequested.connect(w.update_figure_panel)
    page.stopEditingRequested.connect(lambda: w.set_editing_panel(""))
    page.layerDeleteRequested.connect(w.delete_layer_from_plot)
    page.layerDuplicateRequested.connect(w.duplicate_layer_from_plot)
    page.renamer = w.rename_layer                # (Load Data's list follows)
    # Made late (the first time it's needed): it takes the Detail set meanwhile.
    page.set_detail(*w.detail_bar.value())
    return page


def _build_figure(w):
    from esdtools.app.figure_page import FigurePage
    w.figure_page = FigurePage()
    w.figure_page.set_context(w.store)
    w.figure_page.openPanelRequested.connect(w.open_panel)
    w.figure_page.editingEnded.connect(lambda: w.set_editing_panel(""))
    w.figure_page.editSeriesRequested.connect(w.open_series_template)
    w.figure_page.seriesMembersRequested.connect(lambda sid: w.edit_series_members(sid))
    w.figure_page.seriesFilesRequested.connect(lambda sid: w.save_series_files(sid))
    return w.figure_page


def _build_movie(w):
    from esdtools.app.movie_page import MoviePage
    w.movie_page = MoviePage()
    return w.movie_page


def _build_export(w):
    from esdtools.app.export_page import ExportPage
    w.export_page = ExportPage(w.APP_VERSION)
    return w.export_page


def _build_settings(w):
    from esdtools.app.settings_page import SettingsPage
    w.settings_page = SettingsPage()
    w.settings_page.changed.connect(w._on_preference)
    return w.settings_page


def _build_howto(w):
    from esdtools.app.help_pages import HowToPage
    w.howto_page = HowToPage()
    return w.howto_page


def _build_cite(w):
    from esdtools.core import citation as cite
    from esdtools.ui.pages import CitationPage
    placeholders = cite.CITE_YEAR == "YEAR" or cite.CITE_URL == "URL"
    w.cite_page = CitationPage(
        f"{cite.APP_NAME} {cite.APP_VERSION}  ·  {cite.AUTHOR}, {cite.AFFILIATION}",
        "If Plot Studio helped with work you publish, please cite ESD tools. This one "
        "reference covers everything in it: Projection Studio, Colormap Studio, Climate "
        "Analysis, Data Studio and Sketch Studio are all part of it.",
        cite.all_entries(), built_on=cite.BUILT_ON,
        note="The year, URL and DOI aren't set yet: see cp_citation.py."
             if placeholders else "")
    return w.cite_page


def _build_about(w):
    w.about_page = w._about_page()
    return w.about_page


# -- showing --------------------------------------------------------------------
def _show_load(w, _page, _request):
    w._unfold_if_auto()


def _show_preprocess(w, page, _request):
    page.set_layers(w.layers, max(0, w.current))
    w._unfold_if_auto()


def _show_plot(w, _page, _request):
    return w._ready_to_plot()


def _show_movie(w, page, _request):
    page.set_context(w.layers, w.store, w.plot_page)
    page.refresh()


def _show_export(w, page, _request):
    page.set_context(w.layers, w.store)
    page.refresh()


def _show_figure(w, page, _request):
    page.set_context(w.store)


def _save_figure(_w, page):
    return page.state()


def _restore_figure(_w, page, value):
    page.set_state(value)


def _close_plot(_w, page):
    page.shutdown()


from esdtools.core import features as _features  # noqa: E402

for _tool in (
    Tool("load", "Load Data", "database", "data", 10, _build_load, _show_load,
         tip="Open data files and choose each layer's variable, time and level"),
    Tool("preprocess", "Pre-process", "sliders", "data", 20, _build_preprocess,
         _show_preprocess, lazy=True,
         tip="Work out each layer before plotting: anomalies, means, units, masks, "
             "statistics and histogram"),
    Tool("plot", "Plot", "chart", "data", 30, _build_plot, _show_plot, close=_close_plot,
         lazy=True,
         tip="Draw the layers on a map, style it, step through time and save the figure"),
    # UNDER DEVELOPMENT (core/features.py): kept, but without a sidebar button
    # unless PLOTSTUDIO_MULTIPANEL=1. Please don't remove it in a clean-up.
    Tool("figure", "Multi-panel", "tiles", "output", 5, _build_figure, _show_figure,
         save=_save_figure, restore=_restore_figure, lazy=True,
         hidden=not _features.multipanel_enabled(),
         tip="Several plots in one figure: panels from the Plot page, laid out and "
             "saved together"),
    Tool("movie", "Movie", "film", "output", 10, _build_movie, _show_movie, lazy=True,
         tip="Step through time and save the plot as an MP4 video or animated GIF"),
    Tool("export", "Export data", "export", "output", 20, _build_export, _show_export,
         lazy=True,
         tip="Write the layers' data, as plotted, to NetCDF, CSV or other files"),
    # Exercises: a section of their own (ui/exercise_window.py, core/exercise.py).
    # SET ASIDE FOR 1.0.0 (core/features.py): kept and tested, but without a
    # sidebar button unless PLOTSTUDIO_EXERCISES=1. Please don't remove it in a
    # clean-up: it is coming back.
    Tool("exercise", "Exercise", "check", "learn", 10, run=lambda w: w.open_exercise(),
         hidden=not _features.exercises_enabled(),
         tip="An exercise's instructions, in a window beside your work: tasks, hints, "
             "and Submit"),
    Tool("settings", "Settings", "settings", "app", 10, _build_settings, lazy=True,
         tip="Appearance, map and layer defaults, the Plot page, and speed"),
    Tool("howto", "How to", "book", "help", 10, _build_howto, lazy=True,
         tip="A guide to every page, step by step"),
    Tool("about", "About", "info", "help", 20, _build_about, lazy=True,
         tip="Version, the packages in use, and the licence"),
    Tool("cite", "How to cite", "quote", "help", 30, _build_cite, lazy=True,
         tip="How to cite Plot Studio and the data it reads"),
):
    register(_tool)
