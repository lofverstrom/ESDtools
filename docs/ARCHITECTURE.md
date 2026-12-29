# ESD tools: how the code is laid out

Read this first when changing something: it says where each thing lives, so
only the files that matter need opening.

```
esdtools/                  (the checkout's folder; the package is src/esdtools)
  main.py                  starts the app from a checkout (python main.py ...)
  pyproject.toml           pip install -e .  ->  plot-studio, esdtools (all apps), projection-studio, ...  (package: esdtools)
  docs/ARCHITECTURE.md     this page
  scripts/                 make_sample_data.py
  tests/                   pytest tests (no GUI); tests/headless: checks with a stand-in Qt
  sample_data/             your data (not part of the code)
  src/esdtools/
    core/      no Qt: files, variables, time, pre-processing, command line
    maps/      no Qt: the map engine (projections, the map's code, previews, relief, night)
    render/    no Qt: figures with matplotlib and Cartopy
    export/    no Qt: Python scripts, NetCDF export, movies
    ui/        the one shared look and set of controls (every tool uses it);
               ui/maps: the map's widgets (canvas, style windows, projection picker)
    app/       the main window and its pages
    tools/     one folder per tool, and the registry the sidebar is built from
      registry.py         every page of the window, registered as a Tool
      plotter/            the Plot page
      projection_studio/  Projection Studio: the map workspace in an app of its own
      map_workspace/      the map and its settings (the Plot page's, Projection Studio's)
      colormap_studio/    Colormap Studio (also runs on its own)
      colormap_tool.py    Colormap Studio as a page of the window
      colormap_plugin.py  Colormap Studio in a window of its own
```

## What comes next (the restructuring plan)

1. Package layout, pyproject, git (done)
2. One shared look and set of controls, `ui/` (done; the app pages' own
   `ui/widgets.py` still has a few controls of its own to fold into
   `ui/controls.py`)
3. Split `render/map_render.py` and `tools/plotter/layer_panel.py` into
   smaller modules (done)
4. Tools register themselves (name, icon, page, state), and the Studios run
   in-process as well as on their own (done)
5. Pre-processing steps register themselves (settings, what they do, their
   description and their exported code in one place) (done)

### Projection Studio as a standalone app built on the Plot page's map

Instead of the Plot page borrowing from Projection Studio, both are built on
one map workspace, and Projection Studio is that workspace in a window of its
own, with no data.

1. Map engine and widgets as packages, `maps/` and `ui/maps/` (done)
2. A map workspace, taken out of the Plot page: the canvas, the Map tab (the
   projection settings at its top) and the Overlays tab, undo, save figure,
   plus what only Projection Studio had (see the list below); the Plot
   page is rebuilt on it; the deck keeps its darker strip behind the tabs (done)
3. The window shell (the foldable sidebar built from the registry) taken out
   of the main window, for both apps (done: `ui/shell.py`)
4. The new Projection Studio: shell + workspace; sidebar with Map, Saved
   views, Copy code, Export code, Save figure, Save current view, Settings,
   How to, About, How to cite. The old window, projection_plugin.py,
   projection_tool.py and the Projection Studio link are gone; the Map tab's
   button is "Open this map in Projection Studio" (the app, on the current
   map, with its titles and overlays) (done)

What only the old Projection Studio window had, now in the workspace:

- Saved views (the Views tab): save the current view, open, update, rename,
  remove (and restore), export them together as one script
- Copy code and Export code… (the map on its own as a script; on the Plot
  page, under Export ▾)
- Background images: Images… (the relief and night images kept on disk:
  remove, tidy) and Detail per layer…
- Asking before a large night-lights download, as for relief
- A note when gridline labels had to be dropped, and the draw time in the status bar
- How to cite (Plot Studio: one reference for every tool)

What only the Plot page has, and Projection Studio gains: titles and axis
titles, fills drawn over the data, markers, text, arrows and tables (the
Overlays tab; Projection Studio's rectangles, ovals and lines are among
them), the figure font, and saving the whole plot (.pstudio) or as a Python
script. Both have: projection and parameters, regions, zoom, map content,
line styles, gridlines and labels, background and fills, detail, style,
cities, day and night, undo and redo, and save figure.

Left over: the Plot page still imports three things from `app/` (the saved
preferences, the time bar, the frame-saving window); they belong in `ui/`.

## Adding things

- **A tool** (a page in the sidebar): a file `tools/<name>_tool.py` that calls
  `registry.register(Tool(key, title, icon, group, order, build, ...))`
  (or, for a button that does something rather than a page, `run=` instead
  of `build`; `fold=True` folds the sidebar while the page shows)
  (`tools/registry.py` says what each part does and what of the window a
  tool may use). Found by its name; nothing else changes. A package outside
  Plot Studio can add one under the `esdtools.tools` entry point.
- **A pre-processing step**: a file in `core/steps/` that calls
  `steps.register(Step(...))`: its settings and their "do nothing" values,
  its stage and order, `active`, `apply` (on a `Slice`), `description`,
  `code` (its lines in an exported script) and, for its card on the
  Pre-process page, `fields`. Found by being in the folder (or under the
  `esdtools.steps` entry point).

## Rules that keep it tidy

- **Imports go down, never up.** `core` imports nothing of ours but `core`.
  `render` and `export` import `core` (and `render`). `ui` imports `core` only
  for the Projection Studio link. `app` and `tools` may import anything below
  them. Nothing imports `app` except `main.py` / `__main__.py`.
- **No Qt in `core`, `render`, `export`.** They run in tests, in the command
  line, in worker threads and in exported scripts.
- **Inside `render/`, modules import only the ones listed above them** in the
  table below (so there are no import loops); the rest of the app goes
  through `map_render`.
- **Absolute imports**: `from esdtools.core import data_model as dm`.
- **One look.** Colors, sizes and styles come from `ui/` only: `ui/theme.py`
  (the palette and the app's own style sheet), `ui/studio_theme.py` (the
  cards, ghost buttons, segmented rows, sliders and fields of the Plot page
  and the Studios), `ui/palette.py` (the Studios' design colors mapped to the
  theme). A new theme is a change to `ui/theme.py` only.
- **The map engine is `maps/`**: no Qt, and it imports nothing of ours but
  `maps`; `core`, `render` and `export` may use it. Its widgets are `ui/maps/`.
- **Colormap Studio keeps its own flat imports** (`import widgets`, `import
  modes`) so it still runs on its own; its `_kit.py` puts `src/` on the path.

## core/ (no Qt)

| Module | What it holds |
|---|---|
| `data_model.py` | Every name of the five modules below, in one place (`from esdtools.core import data_model as dm`) |
| `layer_spec.py` | The plot types, `LayerSpec`, hatching only, one colorbar for several layers |
| `variables.py` | What each dimension is (CF attributes, then names), `VarInfo`, geographic, staggered and unstructured coordinates, vector pairing |
| `time_axis.py` | Time and level labels, time bounds, moving a time axis |
| `opening.py` | Opening files and file patterns (`tas_*.nc`, `{1990..1999}`, `re:`), reading in pieces, `DatasetInfo`, `DatasetStore`; the `IN_PIECES` setting |
| `layer_checks.py` | What stops a layer drawing, layer names, reading a layer's slice |
| `slicing.py` | Reading the slice a layer draws: picks, means and their weights |
| `step_dates.py` | Each time step's month, year, season and days in its month, from xarray's `.dt` accessor (every calendar alike); shared with the exported scripts' selections |
| `significance.py` | Is an anomaly in time significant: Welch's t-test on yearly means, or a t-test for one step; field significance (FDR) |
| `web_data.py` | Data from the web: the listed public datasets (NOAA PSL, OPeNDAP), THREDDS links turned into OPeNDAP addresses |
| `point_series.py` | Time series at a point: one grid point's record, climatology and anomaly |
| `caption.py` | A caption for the figure: each layer's data, steps, significance, projection, citation |
| `steps/` | The pre-processing steps, one registered `Step` each: `units`, `masks` (by value, region, another variable), `anomaly`, `averages`, `dims`; `__init__.py` is the registry |
| `preprocess.py`, `units.py` | Running the steps on a slice, and the arithmetic they share (area weights, means, regions); unit conversions |
| `timeline.py` | Stepping through time: which layers move, lining up different time steps, title/frame words |
| `mesh.py` | Triangle meshes for curvilinear and unstructured grids |
| `plot_state.py` | Saving and opening whole plots (`.pstudio`) |
| `cli.py` | The command line |
| `settings.py` | The preferences and their defaults (Qt's `QSettings`, imported only when read; without PySide6 every preference is its default) |
| `citation.py` | How to cite ESD tools: the one reference, for every tool's How to cite page |
| `history_words.py` | A plot's history in words (the History list, snapshots) |
| `map_bridge.py` | Loads the map engine (`maps/`); map-state helpers |
| `perf.py` | The timing log |
| `table_edit.py` | Data Studio's tables: every cell as written, roles, missing values, find and replace, undo, how Plot Studio reads it (`readers.read_table`), Save as |
| `nc_edit.py` | Data Studio's netCDF files: attributes, storage (type, packing, fill value, compression), CF hints, sizes, Save as with history, the steps as xarray code |
| `file_check.py` | Data Studio's Check: every variable's numbers and `data_check` findings |
| `nc_subset.py` | Data Studio's Subset and Join: a file cut by variables, region, time and levels; a point's record or a region's mean as a table; files joined along time (repeats, gaps) |

## render/ (no Qt)

| Module | What it holds |
|---|---|
| `map_render.py` | Layers into a map figure. The one name the rest of the app imports (`mr.render`, `mr.settings_for`, ...): it only lists what the modules below hold |
| `defaults.py` | Each plot type's settings (`DEFAULTS`, `settings_for`), the figure options (`DEFAULT_OPTIONS`, `options_for`), z-orders, title text parts, key and colorbar places |
| `layer_data.py` | Reading each layer's slice (`prepare_layers`, UI thread) into a `LayerData`; masks, blends, `probe` |
| `levels.py` | Levels, value range, colormaps, norms, tick labels |
| `grids.py` | A grid on the map: cyclic longitudes, the quick projected / Plate Carrée paths, meshes, `view_subset` |
| `recording.py` | Recording what is drawn, for Save plot as Python |
| `colorbars.py` | Colorbars: ticks, text sizes, placing them round the map |
| `fields.py` | Filled, gridded and contour layers, hatching, contour labels |
| `vectors.py` | Arrows, barbs, streamlines, the reference arrow |
| `vector_grid.py` | Arrows regridded to the map's grid quickly (Cartopy's steps; bilinear on regular grids, one triangulation otherwise) |
| `figure.py` | `build_figure`: map, layers, land/ocean fills, overlays, titles, axis titles, colorbars, centering |
| `layered.py` | Layered drawing (`LayerCache`): redraw only the layer that changed |
| `draw.py` | `render`, `render_view`, `save`: the worker-thread entry points |
| `section_render.py` | Sections, Hovmöllers and lines |
| `overlays.py` | Overlay items (markers, text, arrows, shapes): checking, handles, dragging, drawing, exported code |
| `thumbnails.py` | Small previews |

## export/ (no Qt)

| Module | What it holds |
|---|---|
| `export_code.py` | Plots as runnable Python scripts, and reading them back |
| `time_code.py` | The time steps a script averages, in xarray's words (`.dt.season`, `.dt.month`, `.dt.year`, `.dt.days_in_month`, `groupby`), checked against the app's own choice; a list of steps when they can't be said so |
| `data_export.py` | The plotted data to NetCDF |
| `movie.py` | MP4 / GIF movies and frame series |

## maps/ (no Qt: the map engine, shared by the Plot page and Projection Studio)

| Module | What it holds |
|---|---|
| `projections.py` | The projections, their parameters and regions |
| `codegen.py` | The view state (projection, zoom, content) and the code that draws it, for the figure and for exported scripts |
| `render_core.py`, `quick_render.py` | Drawing the map for the canvas, and fast previews while dragging |
| `naturalearth.py`, `relief.py`, `nightlights.py`, `image_store.py` | Natural Earth data, shaded relief, night lights, and the images kept on disk |
| `shapes.py` | Rectangles, ovals and lines on the map |
| `figure_export.py` | Saving the map as a figure |
| `citation.py` | Projection Studio's name and version; its citation is Plot Studio's (core/citation.py) |

## ui/ (shared by every tool)

| Module | What it holds |
|---|---|
| `theme.py` | The themes (Settings > Appearance), the app's style sheet, and the Studios' palette (`STUDIO_PALETTE`, `STUDIO_RECOLOR`, `studio_tables` for a dark surface) |
| `palette.py` | `studio_color` / `studio_token`: the Studios' design colors -> the theme's; `surface()`: a module's colors for a surface of its own (Colormap Studio's dark page) |
| `studio_theme.py` | Sizes and style sheets of the Studio-style controls |
| `controls.py` | Labels, buttons, dropdowns, cards, number and slider fields, segmented rows, chips, swatches, shade-grid picker, `fit_segmented` |
| `colors.py` | Shade grids and reading typed colors (hex or names) |
| `color_picker.py` | The color picker dialog |
| `widgets.py`, `icons.py`, `fonts.py` | The app pages' widgets, icons, font families |
| `text_styles.py` | The Advanced… windows for titles and axis titles |
| `task_runner.py` | A long job on a worker thread, with progress |
| `maps/` | The map's widgets: `map_canvas.py` (the interactive map), `dialogs.py` (line styles, gridlines and labels, cities, day and night, images, save figure, how to cite), `controls.py` (the shared controls plus the projection picker) |
| `shell.py` | `AppShell`: a window with a foldable sidebar of pages and actions, built from a list of tools (Plot Studio's main window, Projection Studio) |
| `studio.py` | The map engine and widgets, and Colormap Studio's colormap list and picker, gathered for the Plot page |

## app/ (the window)

| Module | What it holds |
|---|---|
| `window.py` | Main window: an `AppShell` with Plot Studio's tools, the layer list under the sidebar's buttons, start-up (`main()`); its other parts are mixins, one file each |
| `window_plots.py`, `window_layers.py`, `window_figures.py`, `window_exercises.py` | The main window's parts: saving and opening plots; the layer list's menu (rename, duplicate, move, delete, layers made from the plot); the Figure page and series; exercises |
| `loading_plot.py` | The small window shown while a saved plot is restored |
| `pages.py` | Registers the window's own pages as tools (Load Data, Pre-process, Plot, Movie, Export data, Settings, help) |
| `load_page.py`, `dims_panel.py` | Load Data: the layer form (`LayerEditor`: building it, Plot type, vectors, Add layer) and its Dimensions section; the form's other parts are mixins, one file each |
| `load_common.py` | Load Data's helpers: the path box's Tab completion, the detail bar, the time-bounds row |
| `load_datafile.py`, `load_variable.py`, `load_view.py`, `load_time_level.py` | Load Data's parts: Data file (opening, grid file); Variable (and formulas); Plot as (coordinates, dimensions, the data check); Timestep and Level |
| `preprocess_page.py` | Pre-process: `PreprocessPage` builds the cards, picks the layer, `_sync`, `_put`, Reset and the check; its parts are mixins, one file each |
| `preprocess_common.py` | Pre-process's lists of choices and notes, and its small widgets (`MonthPicker`, `RowsChoice`, `FileCombo`) |
| `preprocess_calendar.py`, `preprocess_dims.py`, `preprocess_averages.py`, `preprocess_reference.py`, `preprocess_mask.py`, `preprocess_units.py` | Pre-process's parts: Calendar and Calculate; step cards and dimensions; Averages and Anomaly; the reference field; Mask and Hide values; Units |
| `movie_page.py`, `export_page.py`, `frame_dialog.py`, `time_bar.py` | Movie, Export data, frame saving, the time bar |
| `settings_page.py` | The Settings page (the preferences are in `core/settings.py`, the scroll guard in `ui/scroll_guard.py`) |
| `help_pages.py` | How to, How to cite (the reference is in `core/citation.py`) |

## tools/ (the tools and their registry)

| Module | What it holds |
|---|---|
| `registry.py` | `Tool` (title, icon, group, order; a page: build, show, save/restore with a plot, close, fold; or an action: run) and `Registry`; Plot Studio's own registry finds `*_tool.py` and the `esdtools.tools` entry point |
| `colormap_tool.py` | Colormap Studio as a page of the window (built the first time it shows) |
| `studio_page.py` | A page holding a Studio's own window, with Apply going back to whoever opened it |
| `studio_link.py` | How the Plot page opens Colormap Studio: as a page, or (Settings) as a separate program |
| `colormap_plugin.py` | Colormap Studio's window with Apply buttons (`window_class`), and running it as a separate program |
| `plugin_host.py` | Starts a Studio as a separate program and reads what it sends back |
| `launch.py` | `projection-studio`, `colormap-studio`: a Studio on its own |
| `projection_studio/` | Projection Studio: `app.py` (an `AppShell` whose main page is a `MapWorkspace`; its sidebar tools; opening a map sent by Plot Studio), `pages.py` (Saved views, Settings, How to, About, How to cite), `main.py` (starts it from its folder), `selfcheck.py` |

## tools/map_workspace/ (the map and its settings: the Plot page and Projection Studio)

| Module | What it holds |
|---|---|
| `workspace.py` | `MapWorkspace`: the map, the deck over the Map, Overlays and Views tabs, the hooks a subclass fills in; its other parts are mixins, one file each |
| `workspace_history.py`, `workspace_saving.py` | `MapWorkspace`'s parts: undo and redo; saved views, the map's code, Save figure and its check |
| `deck.py` | The deck's buttons and tabs (on the sidebar's darker colors), dragging them into a new order, the menus' style |
| `jobs.py`, `save_dialog.py` | Work on worker threads (reading, writing scripts, saving figures); Save figure's dialog |
| `canvas.py` | The interactive map (`ui/maps/map_canvas.py`) drawing the whole figure, and overlay editing |
| `map_panel.py` | The Map tab: projection at the top, view, map content, fills, detail, lines, titles, axis titles; the Images and Detail per layer windows; asking before large downloads |
| `overlay_panel.py` | The Overlays tab: markers, text, arrows, shapes, tables; cities; day and night |
| `views.py` | The Views tab: saved views, shared with Projection Studio |

## tools/plotter/ (the Plot page)

| Module | What it holds |
|---|---|
| `plot_page.py` | The page: a map workspace with the data layers, the deck's Show layers, the Figure tab, Load and Export; its other parts are mixins, one file each |
| `plot_common.py` | The Export menu and the page's small helpers |
| `plot_time.py`, `plot_held.py`, `plot_series.py`, `plot_text.py`, `plot_panels.py` | The Plot page's parts: the time bar, playing and saving frames; colors and arrows held across time steps; time series at a point or of a region, statistics; caption and alt text; as a Multi-panel panel, and the Studios |
| `layer_panel.py` | A layer's tab: `LayerPanel` builds the cards its plot type needs, stores settings, opacity, drawing order, the cyclic edge, `_sync` |
| `layer_colormap.py`, `layer_levels.py`, `layer_colorbar.py`, `layer_hatch.py`, `layer_significance.py`, `layer_lines.py`, `layer_vectors.py` | One card each (a mixin of `LayerPanel`), with its own windows (levels list, tick and text styles, hatching) |
| `layer_common.py` | What those share: row widths and the dropdowns' choices |
| `figure_panel.py` | The Figure tab (sections and lines) |

## tools/analysis/ (Climate Analysis, a separate app)

Plot Studio's window shell (ui/shell.py) and data loading (DatasetStore,
PathTabCompleter), with pages for calculations. Start it with
`climate-analysis` or `python -m esdtools.tools.analysis`.

    catalog.py        no Qt: the analyses (title, icon, options) and the modes
                      of variability / regions, with the region text parser
    session.py        the datasets (Input) and results (Result) every page shares
    app.py            the window, its sidebar registry, starting it
    home.py           Home: a tile per analysis (opens the same page as the sidebar)
    data_page.py      Data: datasets (file, variable, time span, level, region)
    analysis_page.py  one page per catalog entry: input, region, options, output.
                      Options with `when` show only with the option they depend on.
                      Run is off until the entry is `ready`
    region.py         RegionPicker (presets + typed box + edges) and the
                      "Draw on map" dialog (MapView with the rectangle tool)
    timesteps.py      no Qt: a step from a number (19) or a date (1996-01-15)
    memory.py         what's kept between sessions (only with Remember on)
    widgets.py        ToggleRow (a switch with its label)
    preview.py        the Preview dialog (time-mean map or area-mean series)
    pages.py          Results, Settings, How to, About, How to cite

A page with settings has `reset_settings()`: the Reset button at the top right
shows for it, and Reset everything (Settings) calls it on every page.

Adding an analysis: an entry in catalog.ANALYSES; its calculation goes in
core/ (no Qt), and the page's run() calls it.

## tools/data_studio/ (Data Studio, a separate app)

A look inside data files before plotting them, and tidied copies (never the
original). Start it with `data-studio` or `python -m esdtools.tools.data_studio`.
The work is in core/ (table_edit.py, nc_edit.py, file_check.py: no Qt).

    app.py            the window (ui/shell.AppShell), its pages, files dropped on it
    common.py         the top bar, the settings column, labels above fields, dialogs
    tables_page.py    Tables: the cells (a model over the DataFrame), how Plot
                      Studio reads it, missing values, find and replace, dates
    netcdf_page.py    netCDF: the file's tree, attributes, storage, CF hints, size
    subset_page.py    Subset: a preview with the box, variables, region, time, levels,
                      size, a point's record or a region's mean as CSV
    join_page.py      Join: the files, what is joined and what is left out, the result
    check_page.py     Check: every variable, read on a thread of its own
    pages.py          How to, About, How to cite

## tools/theme_builder/ (Theme Builder, a separate app and a plug-in)

Makes a theme with a light and a dark version, for every app. Start it with
`theme-builder` or `python -m esdtools.tools.theme_builder`; the apps'
Settings pages open it as a plug-in (theme_plugin.py, link.py).

    core/color_math.py   no Qt: OKLab/OKLCh, contrast, mixing
    core/theme_spec.py   no Qt: a theme's base colors, theme files, installed
                         themes (~/.esdtools/themes, or
                         $ESDTOOLS_THEME_DIR), complement() (the dark
                         version from the light one, and back)
    ui/theme.py          tokens_for(spec) (every color from a spec, overrides
                         last), build_qss(tokens), load_user_themes()
    roles.py             which colors each part of the preview wears
    doc.py               the theme being edited: undo, linked versions
    preview.py           the apps in miniature, in the theme's colors; Pick mode
    inspector.py         the picked part's colors, the base colors, contrast
    app.py               the window; main(); plug-in mode (--state)
    link.py              for the apps' Settings pages: the button's plumbing

Themes are used from an app's next start: the apps read their colors once,
when they start.

## Checking a change

```bash
python -m pytest tests                  # core / render / export, no GUI
python tests/headless/run_all.py        # the pages and both Studios, with a stand-in Qt
python src/esdtools/tools/colormap_studio/test_colormaps.py      # Colormap Studio's own
python src/esdtools/tools/projection_studio/selfcheck.py         # Projection Studio's own (needs Cartopy)
```

The project is a git repository: `git log` shows each round of changes, and
`git diff HEAD~1` what the last one changed.

Then run the app for anything visual; the stand-in Qt checks wiring, not looks.
