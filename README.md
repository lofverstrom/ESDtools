# ESD tools

**ESD tools** (Earth System Dynamics tools) is a set of apps for looking at climate and
Earth-system model data, in one Python package, `esdtools`. Its main app is **Plot Studio**:

A PySide6 app for mapping climate and Earth-system model data in layers: filled contours, gridded fields, line contours and vectors, drawn with matplotlib and cartopy. It reads NetCDF (and HDF5), GRIB, binary files with a GrADS descriptor (.ctl), NumPy arrays (.npy, .npz), and tables (CSV, text, Excel).

(Plots are saved as .pstudio. `import esdtools as ESD` gives the short script interface: see *Scripts* below.)

- **Load Data:** each layer gets a data file, a variable, a timestep, a level and a plot type.
- **Plot:** the map, with settings tabs in Projection Studio's style: **Map**, **Overlays** (markers, text, arrows, lines, polygons, rectangles, ovals and circles; cities; day and night), then one tab per layer.
- **Projection Studio** (`src/esdtools/tools/projection_studio`) is the Plot page's map on its own, as an app of its own (`projection-studio`); the Map tab's **Open this map in Projection Studio…** starts it on the current map.
- **Colormap Studio** (`src/esdtools/tools/colormap_studio`) opens from a filled or gridded layer's tab, or the sidebar, as a page of the window.
- **Data Studio** (`src/esdtools/tools/data_studio`, `data-studio`) looks inside data files before plotting them: tables (CSV, text, Excel) cell by cell with their missing values, find and replace and how Plot Studio reads them; netCDF attributes, types, fill values and compression with the CF conventions' hints; subsets (variables, a region, time, levels; a point's record or a region's mean as CSV) and files joined along time; a check of every variable. The original is never changed: tidied copies are saved beside it.
- **Sketch Studio** (`src/esdtools/tools/sketch_studio`, `sketch-studio`) draws flow diagrams, stylised arrows and shapes for figures and slides: connectors that stay attached to their shapes, block, curved and circular arrows, one-click styles, export to PNG, SVG and PDF.
- All of them share one look and one set of controls (`src/esdtools/ui`), themed from the Settings page. How the code is laid out: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).
- **How to** and **How to cite** are in the sidebar.
- **All apps**, at the top of every app's sidebar: a tile for each app of the project and what it is for (`src/esdtools/tools/apps`); on its own, `python -m esdtools.tools.launch apps` or `plot-studio-apps`.

## Install

With [conda](https://github.com/conda-forge/miniforge), in the ESD tools folder:

```bash
bash scripts/install.sh          # macOS, Linux   (Windows: scripts\install.bat)
conda activate esdtools
plot-studio                      # or: esdtools, for every app
```

Every way to install it (conda, pip only, by hand), the optional parts, and
what to do when something goes wrong: [INSTALL.md](INSTALL.md).

## How to cite

If you use ESD tools in your work, please cite it:

> Lofverstrom, M. (2026). ESD tools (Version 1.1.0) [Computer software]. Zenodo.
> https://doi.org/10.5281/zenodo.25507637

The reference is also in
[CITATION.cff](CITATION.cff) (GitHub's **Cite this repository** gives it as
APA or BibTeX), and in each app's **How to cite** page. Please also cite the
libraries, colormaps and data your figures use: [docs/CREDITS.md](docs/CREDITS.md).

## Scripts

Export saves the plot as a Python script or a Jupyter notebook, two ways: *simple*
(plain xarray, matplotlib and Cartopy calls, for learning) and *using ESD tools* (the
exact plot as a few calls to this package):

```python
import esdtools as ESD

m = ESD.map("Robinson", content={"style": "light", "background": "fill"})
tas = ESD.layer("sample_data/atm_sample.nc", "tas", time=3, settings={"cmap": "RdBu_r"})
fig = ESD.plot(m, [tas], options={"titles": {"left": "Surface temperature"}})
fig.savefig("figure.png", dpi=300)
ESD.show()
```

Each call takes only what differs from Plot Studio's defaults (`src/esdtools/api.py`).
`ESD.map(..., region="North Atlantic")` zooms to one of the Map tab's regions, and
`processing={"unit_to": "degC"}` on a layer converts its units (Pre-process).

## Credits

ESD tools stands on open-source libraries (NumPy, xarray, Matplotlib, Cartopy,
PySide6 ...), colormaps (cmocean, Scientific colour maps, colorcet, CMasher),
Natural Earth's and NASA's map data, and published methods (color vision:
Machado et al. 2009). All of them, with how each asks to be cited:
[docs/CREDITS.md](docs/CREDITS.md). Code adapted from other projects:
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).

## Run from the folder, and test

Installed as above (or with `pip install -r requirements.txt`):

```bash
python scripts/check_install.py          # is every library there, and working?
python scripts/make_sample_data.py       # writes sample_data/atm_sample.nc
python main.py sample_data/atm_sample.nc -v tas
python -m pytest tests --ignore=tests/real   # the calculations, no GUI needed
python tests/headless/run_all.py         # the pages and Studios, with a stand-in Qt
python -m pytest -q tests/real           # the real stack: reading, maps with Cartopy, the
                                         # exported scripts run, the window off screen
CP_NETWORK=1 python -m pytest -q tests/real  # and the listed datasets read from the web
```

On GitHub, `.github/workflows/tests.yml` runs all of these on Linux, macOS and
Windows (Python 3.11 to 3.14) on every push, and reads the web datasets once a
week. What each kind of test checks, and how to run one file or one test:
[tests/README.md](tests/README.md).

Installed (`pip install -e .`, which the install scripts do), the code stays where it is, so edits apply at once:

```bash
pip install -e .                         # then: plot-studio, projection-studio, colormap-studio,
                                         # climate-analysis, theme-builder, sketch-studio,
                                         # data-studio,
                                         # plot-studio-apps, esdtools (all the apps)
python -m esdtools sample_data/atm_sample.nc -v tas
```

## Command line

Every option is optional. Layers are separated by `+`. A layer that doesn't name a file uses the previous layer's file.

```bash
python main.py FILE [layer options] [+ [FILE] [layer options] ...] [global options]
```

| Layer option | Meaning |
|---|---|
| `FILE` | A file, a pattern (`atm_*.nc`, `tas_{1990..1999}.nc`, or a regular expression on the file name: `re:tas_\d{4}\.nc`), or an OPeNDAP URL |
| `-v NAME` | Variable. For a vector, give both components: `-v u10,v10` |
| `-t STEP` | `15` is the 15th step and `-1` the last. A date such as `1995-06-15`, `1995-06` or `1995` picks the first step that starts with it |
| `-l LEVEL` | `12` is the 12th level. `@500` picks the level nearest 500, in the coordinate's own units |
| `-p TYPE` | `filled`, `gridded`, `contour` or `vector`. `contourf`, `pcolormesh`, `quiver`, `arrows`, `barbs` and `streamlines` work too |
| `-s STYLE` | For vectors: `arrows` (the default), `streamlines` or `barbs` |
| `-n NAME` | The layer's name in the sidebar |

| Global option | Meaning |
|---|---|
| `--plot` | Open the Plot page straight away |
| `--projection NAME` | For example `Robinson`, `Orthographic` or `"North Polar Stereo"` |
| `--region NAME` | For example `Europe` or `"North Atlantic"` |
| `--list` | Print the variables in each FILE, then exit |
| `--list-projections` | Print the projection and region names, then exit |
| `-h` | Show the help, with examples |

```bash
python main.py atm.nc -v tas
python main.py atm.nc -v T -l @500 -t 1995-06
python main.py atm.nc -v tas + -v psl -p contour + -v u10,v10 -s arrows --plot
python main.py atm.nc -v tas --projection Robinson --region "North Atlantic" --plot
```

A mistake in the syntax, such as an unknown plot type, stops with a message in the terminal. A mistake that depends on the data, such as a variable that isn't in the file, still opens the window with everything else filled in, and lists what couldn't be used.

## Layers

- **Reorder:** drag a layer up or down the sidebar. Layer 1 is drawn at the bottom.
- **Remove:** click **Remove layer** at the top of the Load Data page (or right-click the layer). You'll be asked to confirm. Removing the only layer leaves an empty one.
- **Map first:** **Go to Plot** works with no data loaded. Layers without a file are left out. If a layer is started but unfinished, you can plot the ready ones or go back and fix it.
- **Show or hide:** on the Plot page, **Show layers** has an on/off chip for the map itself and for each layer, plus All and None. Hidden layers keep their settings and are left out of saved figures too. The tabs under **Settings for** only choose whose settings you edit.
- **Variable list:** when a file mixes shapes, **All · 2-D · 3-D · 4-D+** filters the list; All shows it grouped under headings.
- **Grids:** regular, curvilinear (2-D lat/lon) and unstructured meshes (one cell dimension with 1-D lat/lon, e.g. ICON, MPAS, CAM-SE, FESOM; radians are converted).

## Pre-process

A page between Load Data and Plot (`preprocess_page.py`; the steps are in `preprocess.py`, the conversions in `units.py`, none of them Qt-bound). Per layer:

- **Units**, both ways: K ↔ °C ↔ °F; cm/s ↔ m/s ↔ km/h ↔ kt; g/g ↔ g/kg ↔ kg/kg ↔ ppm; Sv ↔ m³/s ↔ kg/s (density adjustable); m/s of water ↔ mm/day ↔ mm/h; kg m⁻² s⁻¹ ↔ mm/day; Pa ↔ hPa; m ↔ km ↔ cm. Units are recognised from the usual spellings (`m s-1`, `m/s`, `m s**-1` …); unrecognised ones can be set by hand.
- **Scale and offset** with a custom units label.
- **Masks**: by value (below/above cutoffs) and/or by another variable, from this or another file (keep where ≥ or < a threshold, or where present; the mask's timestep follows the layer's with Sync time, or is chosen); regular grids are matched to the nearest points.
- **Anomalies**: zonal, meridional, area-weighted global, or time mean removed.
- **Show the numbers**: min/mean/max before and after.

The steps live in `LayerSpec.processing`. Each step is registered in `src/esdtools/core/steps/` (its settings, what it does, its description and its lines in an exported script), so a new step, or a plug-in's, is one new file there and gets its own card on the page.

## The map

The map is the map's own interactive canvas (`tools/map_workspace/canvas.py`): drag to rotate or pan, scroll to zoom, Ctrl/⌘-drag to zoom to a box, double-click to centre, and the floating **map tools** (zoom in and out, box zoom, reset view, save figure). Under the pointer it shows latitude and longitude (±180 E/W and 0–360), the projection's x / y, and the value of the top visible layer with its grid index.

- **Sidebar:** the « button (Ctrl/⌘+B) folds the sidebar to its icons to give the map more room.
- **Background** (under the data) is None by default. **Fill land** and **Fill ocean** on the Map tab cover land or ocean over the data. Each layer's **Drawing order** puts it over or under the fills (contours and vectors start over, fields under); buttons on the Map tab switch whole groups. Coastlines and borders stay on top.
- **Axis titles** (Map tab) with size and weight; the figure font is a setting.
- **Norm** (filled and gridded): matplotlib's Linear and BoundaryNorm, the two-linear-range Midpoint norm from matplotlib's docs, then TwoSlope, Log, SymLog and Power. Colorbar ticks can be typed, separately from the range.
- **Titles**: left, center and right (none by default). The layers' descriptions are listed under the map.

## Maps, sections, Hovmöllers and lines

- **Plot as** (Load Data): **Map** (lon × lat), **Section** (any two dimensions, e.g. latitude × depth, or CESM's 5-D `MOC(time, transport_reg, moc_comp, moc_z, lat_aux_grid)`), **Hovmöller** (time × one dimension). One axis only draws a **line** (profile or time series). Sections are drawn on plain axes (`section_render.py`) with the layers' usual settings; the Map tab is switched off and a **Figure** tab (titles, axis titles, direction, log scales, ranges, grid) takes its place.
- **Dimensions**: for each dimension not on an axis, one value, the mean over a range, or the mean over all. **On the map**: pick by index, at the point nearest a latitude/longitude, or averaged over a latitude/longitude box (area-weighted). All reading is in `slicing.py`.
- **Weights**: time by step length (bounds, else days per month in the file's calendar); latitude by cos(lat) × row width; regions by cell area (the file's cell areas, else worked out); other dimensions by cell width (bounds or spacing).
- **Pre-process** adds a latitude/longitude **region mask**, a **time mean** (all, a range, or chosen months such as DJF; weighted by days per month) and a **zonal mean** (sections/Hovmöllers).
- The **global mean** is area-weighted: cos(lat) × row width on regular grids, cell areas on curvilinear grids and meshes (from the file, or worked out from a curvilinear grid).
- **Figure size** (Settings → Plot page): automatic, or a fixed width × height in pixels.
- **Interface themes** (Settings → Appearance, from the next start): Light, Dark, Monokai, Predawn, Afterglow, Nord, Solarized Light (`ui/theme.py`; every theme, light or dark, colors every tool: the Plot page and both Studios, through `ui/palette.py`).
- **Dimension units** (Pre-process → Dimensions): e.g. depth cm → m/km, Pa → hPa, or a custom factor; axes and level lists only. Every Pre-process card has a Reset.
- Level and index choices only ever offer the variable's own values (a singleton depth has nothing to choose). Typed colorbar ticks outside a narrower range are dropped.

## Stepping through time, movies and data

- **Time bar** (Plot page, under the map): one step, a chosen step size, first/last, type a step, or **Play** (with speed and Loop). Layers line up by their dates (Settings, *Line up time*: hold the coarser layer's step, interpolate between its steps, or step by step); layers without a time axis stay; you can go as far as every moving layer has data (`timeline.py`). Each step is read and pre-processed exactly as set (unit changes, scale/offset, cutoffs, per-step zonal/meridional/global anomalies, the time-mean anomaly's mean over all steps; a mask with Sync on and a matching time axis takes each step). The ⓘ button says what happens to each layer. **Hold colors** keeps the starting step's color range. Titles can use `{date}`, `{step}`, `{var}`.
- **Save frames** (time bar): every frame stepped to or played is saved with a self-describing name, e.g. `tas_1995-06-15T12-00_step015.png` (folder, name pattern, format and size under ⚙).
- **Movie** page: a range of steps (From, To, Every) as MP4 (needs ffmpeg; `pip install imageio-ffmpeg`) or GIF, drawn as on the Plot page; colors held, spanning all frames, or per frame; optionally every frame as PNG too (`movie.py`).
- **Export data** page: the plotted data after pre-processing, full resolution, for this step or a range, to NetCDF: one variable per layer (two for vectors) with units, long name, source, level and the pre-processing as attributes, and the source's times and coordinates (`data_export.py`).

## Speed

Following Projection Studio (background drawing, newest request only, instant previews by moving the last image, light previews while dragging, rasters cropped and thinned to the view):

- **Fit to screen** (default on): each layer is cropped to the visible lon/lat box and thinned to about 1.5 points per pixel before drawing (`map_render.view_subset`); previews while dragging use half that. Levels and colors still come from the whole field, so nothing shifts as you pan.
- **Every N-th point**: a manual thinning for trying settings on big fields. Saved figures use every point by default.
- Layers already read are kept (`prepare_layers` cache): going back and forth between pages or restyling doesn't read the file again. Field ranges, reference speeds, triangle meshes and cut-outs are remembered too.
- **Redraw only what changed** (Settings, on by default): the map is kept as pictures of its parts: the background, each run of map features between two data layers, each layer, each colorbar (`map_render.LayerCache`). Restyling a layer (colormap, levels, opacity, lines, arrows) builds and draws only that layer; the coastlines, fills, gridlines and other layers are reused and the parts are stacked (Qt paints them together; stacking pictures drawn on transparent backgrounds gives the same result as drawing in one go). A new view, size, title or colorbar layout moves everything, so that drawing is made in one go and the parts are made from the next change on.
- **Quicker drawing calls**: filled contours and contour lines on regular grids are contoured on the map's own coordinates (Cartopy's `transform_first`, with the seam of a global grid closed by hand), which is much quicker than contouring in longitude/latitude and projecting every line after. It is used only where every point lands on the map and nothing jumps across it; otherwise the usual way. Gridded layers on a Plate Carrée map, on an evenly spaced grid, are drawn as an image (the cells are exact rectangles there), several times quicker than `pcolormesh`.
- **Reading off the GUI thread**: the layers' data is read on a worker thread when the Plot page opens (a "Reading data…" sign shows on the map), and exported Python scripts are written there too, so the window stays responsive with big files.
- **Timing log** (Settings, or `python main.py --timing`): each drawing, reading, save and export writes how long each step took, to the terminal and `~/PlotStudio-timing.log`: building the map features and each layer (contouring happens here), drawing the map (Cartopy projects coastlines and places gridline labels here), each layer and the colorbars, and stacking the parts. Use it to see what is slow on your data.
- Threads can't speed up the drawing itself: Python runs one thread at a time and matplotlib keeps it while contouring and drawing (measured: four figures took 3.5 s one after another and 3.9 s on four threads, 2.0 s in four processes on two cores). Drawing in separate processes is possible, if the timing log shows it is needed.
- **Edge of the data** (layer tabs): Auto, Join or Leave open. Regular grids repeat the first column; curvilinear grids get a column of cells joining the last column to the first; unstructured meshes copy points across the edge before triangulating. Curvilinear and unstructured fields are drawn as triangle meshes in the map's own coordinates, cut at the projection's seam (`mesh.py`), so nothing is smeared across the map.

## Settings

Saved between sessions: map style (Auto, Dark, Light), background and detail; the starting colormap and vector style; scroll protection (controls only take the scroll wheel once clicked, or after the pointer rests on them); folding the sidebar on the Plot page; whether saved figures use every point; redrawing only what changed; and the timing log. The map Style lives here only.

## Vectors

- East/north components are turned into Plate Carrée components before drawing (u / cos(lat), speed restored), so directions are right away from the equator.
- Streamlines work on curvilinear grids and meshes (regridded in the map's coordinates with Cartopy's `vector_scalar_to_grid`).
- Arrows have a **Pivot** (tail, middle, tip) and **Angles** (uv, xy).
- The direction correction is a Settings switch (**Correct directions**, on by default).

## Saving

- **Undo / Redo** (Ctrl/⌘+Z, Ctrl/⌘+Shift+Z) step through changes made on the Plot page (layer styles, shown layers, map, figure settings).
- **Save figure…** (top bar or the map tools) uses Projection Studio's Save figure window: format, resolution, width, transparent background.
- **Views** (a tab beside Map and Overlays) keeps the maps you like between sessions: save the current view, open, update, rename or remove one, and export them all as one Python script. They are shared with Projection Studio.
- **Export ▾** also writes the map on its own (no data) as a Python script: copy it, or export it with a preview.
- The Map tab's **Images…** (beside Background) lists the relief and night-lights images kept on disk, how much of them maps read, and deletes them; **Per layer…** (beside Detail) sets a different detail for each kind of line. Large relief and night-lights downloads are asked about first.
- **Export ▾** (a menu naming each format) writes, and **Load…** reads, a `.pstudio` file (JSON, `plot_state.py`), or a runnable **Python script** (`export_code.py`: xarray + matplotlib + Cartopy, with the exact levels, colormaps, norms and colorbar positions recorded from the figure; the plot state sits in a `ESDTOOLS_STATE` block at the top, which Load… reads back): layers with their data choices, pre-processing and styles, the map, and the figure settings. Data paths are stored absolute and relative to the `.pstudio`. `python main.py figure1.pstudio` opens one.
- **Sync time** (Load Data, on by default): layers from the same file share their timestep.

## Layer settings

| Plot type | Settings |
|---|---|
| Filled contour, Gridded | Colormap (source package, category and name as in Colormap Studio, or Colormap Studio itself); levels and range; discrete or continuous colors; out-of-range arrows; colorbar orientation, width, height, pad and scale; opacity |
| Contour | Levels and range, line color, width and pattern, dashed negatives, labels, opacity |
| Vector | Arrows, streamlines or barbs. Fill and edge colors, edge width, shaft width, head size, density and scale. A reference arrow with its own length, label and position |

**Levels and range** has three modes:

- **Auto** spans the data, with a **Number of levels** or a **Spacing** between them.
- **Symmetric** centres the levels on zero. Its limits come from the larger side, the positive side, the negative side, or a typed value.
- **Manual** takes typed levels, such as `-10, -5, 0, 5, 10` or `0:5:50`. For filled and gridded layers they can be the colorbar's box edges or box centers.

**Colorbar:** clicking the selected orientation (Horizontal or Vertical) again hides the colorbar.

**Reference arrow:** it starts at the top right, labelled like `5 m/s`. Custom positions are fractions of the map. `{value}` and `{units}` in a typed label are filled in.

**Vectors on 0–360° grids** are wrapped to −180–180° before drawing, so no half of the map loses its arrows.

Every color opens Projection Studio's shade-grid picker, which is the same grid Colormap Studio uses. The defaults are in `map_render.DEFAULTS`.

## The map, and Projection Studio

The map is Plot Studio's map workspace (`tools/map_workspace`): the canvas, the Map, Overlays and Views tabs, undo, Save figure and the map's code. Projection Studio is the same workspace in an app of its own, without the data, so the two always have the same map features, and the same saved views.

The map's state is a plain dict (projection, parameters, zoom, content), drawn by the map engine's code generator (`maps/codegen.py`), the same statements an exported script contains.

**Open this map in Projection Studio…**, at the top of the Map tab, starts Projection Studio on the current map, with its titles and overlays. Nothing comes back: it is a separate program, for exploring projections and exporting the map on its own.

**Open in Colormap Studio…** on a filled or gridded layer's tab opens Colormap Studio as a page of the window (the sidebar folds while it shows), with **Apply** and **Apply & go back** at the end of its toolbar. The whole Colormap Studio project is kept with the layer, so opening it again from that layer carries on where you left off.

**Settings > Studios: Colormap Studio opens: In its own window** runs it as a separate program instead (`tools/colormap_plugin.py`; the buttons are then Apply and Apply & close). Either way it uses Plot Studio's shared look, and keeps a dark page on a light theme unless Settings > Studios says to follow the theme.

Every page in the sidebar is a registered tool (`tools/registry.py`). A new tool is one file, `tools/<name>_tool.py`, that registers a title, an icon, a function that makes its page and, if it has any, what it keeps in a saved plot; an installed package can add one under the `esdtools.tools` entry point.

The Map tab and the layer tabs use the shared Studio-style controls (`ui/controls.py`, `ui/studio_theme.py`) and the map's canvas and dialogs (`ui/maps`, gathered in `ui/studio.py`). The map engine is `src/esdtools/maps` and its widgets `src/esdtools/ui/maps`; to use another copy of Colormap Studio, set `ESDTOOLS_COLORMAP_STUDIO` to its folder.

## Files

Where everything lives, and the rules that keep the layers apart: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Third-party code

Some functions are borrowed or adapted from other open-source projects:
vertical interpolation in Climate Analysis comes from
[GeoCAT-comp](https://github.com/NCAR/geocat-comp) (NSF NCAR, Apache License
2.0), and its column interpolation follows
[MetPy](https://github.com/Unidata/MetPy) (BSD 3-Clause). Each one is named in
a comment where it is used; [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
lists the sources, versions and changes, and `licenses/` holds their licenses.

## Contributing

Problems, ideas and changes are welcome: [CONTRIBUTING.md](CONTRIBUTING.md).
Security problems: [SECURITY.md](SECURITY.md). What changed in each release:
[CHANGELOG.md](CHANGELOG.md).

## License

ESD tools is licensed under the [Apache License 2.0](LICENSE). [NOTICE](NOTICE)
holds the copyright line and the attributions that must travel with copies.
