# Changelog

What changed in each release of ESD tools. The newest is at the top.
(The format follows [Keep a Changelog](https://keepachangelog.com); version
numbers follow [Semantic Versioning](https://semver.org).)

## [1.1.0] - 2026-12-29

### Added
- Data Studio (`data-studio`; a tile in All apps): a look inside data files
  before plotting them, and tidied copies saved beside them (the original is
  never changed).
  - Tables: CSV, text and Excel files cell by cell, each column's role (as
    Plot Studio takes it) under its name; how Plot Studio reads the table
    (stations, a grid or a time series); missing values found for you (NA,
    n/a, --, and fill numbers such as -999 or 1e20 far from the rest of their
    column), ticked and emptied in one click; find and replace (a column or
    all, part of a cell or the whole cell); rename or delete a column; the
    dates and how they are read; Save as CSV, text, Excel or netCDF.
  - netCDF: the file's attributes, dimensions, coordinates and variables;
    edit, add, delete and rename attributes, rename or delete variables; a
    variable's type (float32, int16 packed with its largest error),
    fill value and compression, with the size before and after; the CF
    conventions' hints (missing units, standard names, misspellings such as
    flag_meaning), fixed in one click where the fix is certain; Save as (the
    history attribute says what was done, naming the file but not its
    folder); Copy as code (the same steps as an xarray script).
  - Check: every variable's numbers (range, mean, missing) and what Plot
    Studio's data check finds, for any file Plot Studio opens.
  - Subset: a smaller file cut from a netCDF file (variables, a region that
    can cross the date line, a span of time and every Nth step, levels),
    with a preview and the size before and after; a point's record or a
    region's area mean saved as CSV.
  - Join: files joined along time into one, in time order, a repeated step
    kept once, missing steps named, a file that doesn't fit left out with
    the reason.
- Colormap Studio › Recolor: a colormap given new colors at its start, middle
  and end, keeping the original's steps between them (RdBu with yellows for
  its blues climbs in lightness and colorfulness as the blues did). Lightness
  like the original (the same in grey) or like the colors picked; two sides
  or one way; Match the other side; or, from nothing, a smooth colormap
  through three colors. Grey bars show how light every color is.
- Time series of a region › Add as a line layer: the region's record as a
  layer of its own (a line along time, the same area mean as the window's),
  first on the Plot page with the map's layers kept below; another region
  adds another line on the same axes, in its own color, the legend naming
  the regions. Exported scripts write a region's area mean (regular grids),
  with the same numbers as the app.

- Dots (stations): sized by another variable of the file (the dot's area grows
  with the value) with a key of sizes; labels beside them, each station's name
  or the values, none covering another; show only where another variable is at
  least or at most a value. A station's time series (the time-series tool) has
  its name and its own place. Exported scripts and notebooks draw them the same.
- Check before saving: Save figure looks the figure over as it will print at
  the width chosen and lists what to look at, each with a fix in one click:
  text smaller than 6 pt (the width that makes it big enough), a colorbar
  without its units, a rainbow colormap (viridis, or RdBu_r for anomalies),
  colors red-green readers can't follow, a legend over the data, text cut
  off, titles running into each other. Go back, or Save anyway. Also Export ▾
  › Check the figure…; Settings › Plot page › Check before saving turns it off.
- Start from an example (Load ▾ › An example…, on the Plot page and on Load
  Data): the example plots as pictures by theme, each with its title and what
  it is (a map and its projection, a Section, a line plot …), a search box,
  and Open example; it loads as a saved plot does (the example file is never
  written to). Pictures are drawn in the background the first time and kept
  in the cache folder; an example whose data is missing says so. Choose
  folder… uses another examples folder.
- Swipe compare (a button on the map's toolbar): two versions of the plot on
  top of each other with a line to drag across. Each side is the plot as it
  is or one layer alone, at a time step of its own (January against July, one
  model against another); one color range for both sides; the same axes on
  both sides of a Section or a line plot; Swap sides.
- Richer line plots: a second y axis on the right (a line layer's Trend & y
  axis card, Y axis Right; its title on the Figure tab); a straight-line trend
  over all of a line or from one date to another, dashed in its color, its
  slope said in the card and the legend (+0.19 °C per decade); shaded periods
  and marked dates typed on the Figure tab (1991-2020 Reference period;
  1991-06-15 Pinatubo), with their colors. Exported scripts and notebooks
  draw them too.
- Standard regions: the IPCC AR6 WGI reference regions (the CMIP6 standard
  regions; Iturbide et al. 2020, CC BY 4.0, shipped with ESD tools) and the
  CMIP7 domains (global, the hemispheres, 30S-90S, Antarctica, Greenland).
  - Overlays › Standard regions: drawn on the map with their acronyms (all 58,
    land, ocean, the CMIP7 domains, or chosen ones), straight in longitude and
    latitude as defined and continuous across the date line.
  - Area means over a region's own outline (not its box): Time series of a
    region, Add as a line layer, and Data Studio › Subset's table; pick one by
    name or type its acronym (SAS).
  - Pre-process › Mask › Standard regions: keep inside (or outside) them.
  - Exported scripts and notebooks draw the outlines and use them for masks and
    area means.
- Movie › Camera: Still (the Plot page's view), Turning globe (how many turns,
  as the Earth turns or the other way, on an Orthographic globe or in the
  map's own projection; the last frame leads back into the first, so a
  looping GIF never jumps) or Keyframes (views set on the Plot page, each at
  a frame; the movie flies between them, the short way round in longitude,
  starting and stopping gently). Frames: through the time steps, or a set
  number on one step (a turning globe of data with no time). Keyframes are
  kept until the app closes.
- Overlays › Map inset: a small map in a corner of the main one. Locator
  globe: the whole Earth turned to where the map looks, the map's view
  outlined on it. Zoomed region: the layers drawn again over a box (typed,
  or a mode's or an AR6 region's box), the box outlined on the map. Corner,
  X (right) and Y (up), size; Frame (color, width) and Shade (color,
  opacity); its own Land, Ocean, Coastlines, Gridlines and Grid labels
  (Transparent leaves a part out; Reset to default gives the map style's
  colors). Saved with the plot and drawn in saved figures and movies;
  exported scripts leave it out.
- Save figure › Figure check, in a column beside the choices: checked again
  as the width, format and text change, with fixes in one click (Use True
  size for text too small to read). New checks: labels cut off at the
  figure's edge, a figure with no title, a caption that doesn't name its
  data's sources; a checklist of everything it looks at.
- Save figure › Journal: AMS (3.2, 5.5, 6.5 in) and Nature (89, 120,
  183 mm) column widths; Text: Scaled, or True size (the text's sizes in
  points at the printed width).
- Levels & range › Ends of the colorbar: Min–max, 2–98 % or 5–95 % of the
  values (for a symmetric range, of their size), so a few extreme points no
  longer wash out the rest.
- Movies: WebM (VP9) beside MP4 and GIF; Size for Slides (16 : 9), Square
  (1 : 1), Phone (9 : 16) or as on the Plot page; Keep a GIF under N MB
  (smaller frames, then every other frame, until it fits); Poster frame
  (the first, middle or last frame also saved as a PNG).
- Load Data › Find files: search a folder's netCDF files by variable name,
  long name, standard name or units, with synonyms (temperature finds tas,
  precipitation finds pr); click a facet to narrow the list. The index is
  kept in the cache folder with paths relative to the folder searched.
- Load Data's data check: no units, coordinates without units, longitudes
  out of order, latitudes running north to south, packed values
  (scale_factor, add_offset) not unpacked, monthly data stamped on the 1st
  with no time bounds, and notes on unusual calendars; Fix all applies
  every fix that is certain.
- Stations: a table (.csv, .txt, .xlsx) whose places don't make a grid
  (weather stations, buoys, rain gauges, or with a station or name column) is
  read as stations, one value per place (per time with a time column), and
  drawn as Dots on the map.
- Grid cells › Dots (Colormap card): a colored dot at each point, with Dot
  shape, Size and rim; in exported scripts too. The other choices are now
  Colors, Outlined and Edges.
- Error bars for line plots: ± a variable or low and high variables, as a
  shaded band, bars with caps, or both; names like temp_err or temp_lo and
  temp_hi are found for you. In exported scripts too.
- Examples with tables of synthetic data (examples/plots/tables): station
  anomalies as dots (CSV), global temperature with bands (CSV), buoys by month
  (tab-separated .txt), sea ice with bars and a band (.txt), rain gauge trends
  (Excel) and warming scenarios with ranges (Excel);
  `scripts/make_table_examples.py` writes them again.

- `scripts/run_tests.sh`: the whole test suite in one command, with a summary,
  in modes (`--quick`, the default; `--all`; `--lint`, `--pages`, `--real-qt`,
  `--calc`, `--real`; `--network`, `--stop`, `-k`).
- Snapshots to compare: the camera on the map keeps the plot as it is (its
  picture and settings). A strip under the map shows them: hover to see one
  in place of the map, click to bring it back (one step of Undo), right-click
  to rename. The × on each deletes it (Bring back undoes that); Delete all
  (asked first) deletes every one for good, and the strip goes until the next
  snapshot. Saved with the plot (.pstudio), not in exported scripts.
- A Caption box on the Map tab: what the figure shows, written for you and
  following the plot until you edit it (then kept, and saved with the plot);
  Copy, and Write it again. Export ▾ › A caption for the figure… goes to it.
- What did I change? Each box on a layer's tab says how many of its settings
  are not at their default ("2 changed", which in its tooltip); a click puts
  that box back (asked first), and a box with room gets a red Reset too.
- Draw order in the deck: each layer's button shows its place (1 on top);
  drag a layer's button onto another's to take its place; Bring to top and
  Send to bottom on the right-click menu.
- Copy style to… (a layer's right-click): other layers take its look, box by
  box, only what each has; and Duplicate layer.
- Find a setting: a search box at the top of each settings tab (Map, Overlays,
  Figure, each layer). Only the boxes with a match are shown, opened, the
  matching words lit; the settings' help counts too. Esc puts everything back.
- Plot page: the tab's notes (two filled layers covering each other) folded to
  one amber line ("1 note · overlapping fills"); opened, each note has buttons
  that fix it (Opacity 0.6, Drawing order).
- Undo says what it will undo ("Undo Opacity", the whole step in its tooltip),
  and ▾ beside it lists the last steps by name, to undo back several at once.
- Plot page: a padlock on every deck button, under the eye: swung open while
  the tab can be changed, shut with the gold stripe while locked; a click
  locks or unlocks it.
- Plot page: a smaller deck. One row of buttons (the Map, the Overlays and each
  layer): a click opens its settings, and the eye in its corner shows or hides
  it. A hidden tab is grey, its name struck through; a locked one has a gold
  stripe along its top and a lock under its eye, which unlocks it when
  clicked. LAYERS (with a round fold arrow, as the settings' boxes have) folds
  the deck to two short rows (the open layer as a menu, to pick another, and
  To top; then Show, the open tab's Lock and its Reset, each a toggle but
  Reset), and scrolling the settings down folds it too; it opens again back at the top.
- Plot page: a Show button beside each tab's Lock (Map, Overlays, each
  layer), lit while it is shown; the same as the eye on its button.
- Plot page: each layer's button says how it is drawn (Filled contour,
  Gridded, Contour lines, Vectors, Line plot) in small words under its name.
- Plot page: right-click a layer's button in Show layers or Settings for and
  choose Rename… to name it. Both buttons and its entry on Load Data change
  together. A name another layer has is refused, here and on Load Data, so
  two layers can always be told apart; typing "Layer 3" or the like makes the
  name automatic again.
- Map tab › Plot background (and the Figure tab's, for Section, Hovmöller and
  line plots): any color for the figure round the plot, under the titles,
  labels and colorbars. Reset goes back to the map style's (white in the
  light style).
- Titles (and saved figures' and frames' names) can show when the figure is
  made: `{now}`, `{date_now}`, `{time_now}`, `{today}`, `{year_now}`,
  `{now_utc}` (or `$now` ...), each with a format of its own after a colon:
  `{now:%d %b %Y}`.
- Section and Hovmöller plots: Figure › ⚙ Axis labels sets how a latitude or
  longitude axis' numbers read (30°S or -30; 120°W or 240), as the map's
  gridline labels do.
- A layer's colormap from Colormap Studio is shown as the named ones are:
  Source "Colormap Studio" (Colormap Studio's "This project"), the tabs'
  colormaps in the Colormap box and, under a line and "Loaded", the one the
  layer uses, with its swatch (no separate bar). A tab's colormap picked
  there is used as Apply would, with the Studio's project.
- A colormap loaded on a layer without a Studio project (a script, a list,
  a .cpt) opens in Colormap Studio on Discretize (boxes) or Rebalance (a
  ramp, as an imported colormap).

### Fixed
- The Figure tab was 32 pixels wider than its column (the Axes card's four
  range boxes in a row), so its right edge was cut off: the ranges are now a
  Min and Max column for each axis.
- A layer tab's heading with a long variable name (trend_pct_per_decade) made
  the settings scroll sideways: it now breaks after an underscore.
- Exported scripts of a Section, Hovmöller or line taken over a region of a
  regular grid failed (the region wasn't written, so the data had too many
  dimensions to draw): the region's area mean is written now.
- The Map tab could be 24 pixels wider than its column (a long fill label;
  the "N changed" chip), so it scrolled sideways.
- Simple scripts and notebooks exported from a table, GRIB or NumPy file
  failed with `open_other` not defined.
- The caption says "Made with ESD tools" (it said Plot Studio).
- A layer's right-click menu: Delete layer… last, after a divider; the
  "N changed" tooltip lists each setting on its own row, with its value.
- The padlock on Lock map, Lock overlays, Lock figure and Lock layer is the
  colour of the button's words: grey, white while locked, faint when greyed.
- A layer following another layer's levels keeps following it when that
  layer is renamed, or renumbered after a layer above it is removed: the
  link points at the layer itself, not at its name. Before, the link was
  lost. Plots saved before are converted when opened.
- Security: exported scripts (Section and Hovmöller scripts, the advanced
  script, multi-panel figures) write a layer's name, variable and units into
  a docstring safely. A name or a file's units attribute made to end the
  docstring could otherwise have put code of its own into the script.
- Hovmöller diagrams (and other plots with time along an axis): Pre-process ›
  Anomaly › Remove the time mean now takes each row's mean along time away.
  Before, it was left out, with only a note under the plot.
- Monthly climatologies made with `cdo ymonmean` keep their own dates
  (January to December). Their time bounds span the whole period averaged,
  so taking the middle of the bounds dated every month mid-period.
- A Section along a path with its levels cropped (Pre-process › Crop) no
  longer fails: the vertical axis is cropped with the data.
- A log axis on a Section reads in plain numbers (1000, 500, 100 hPa)
  instead of powers of ten, and every tick listed on the Figure tab is
  numbered.
- Cities listed by name show one place each, the largest with that name, as
  Connect cities already did. Before, every place with the name was shown
  (Sydney in Nova Scotia beside Sydney, Australia).
- Scripts: `ESD.map(region=...)` now zooms to the region (it was kept but
  not shown), and `ESD.layer()` warns about a Pre-process setting it doesn't
  know; the docs said `units_to` where the setting is `unit_to`.
- Settings › Tidy units and Units in didn't change the colorbar labels of
  layers already read (their labels were kept with their data), and the
  map's render processes drew with the defaults. The map now follows both
  at once.
- Load Data › From the web: the five NCEP/NCAR Reanalysis 1 datasets
  opened nothing (PSL moved them to `ncep.reanalysis.derived/`).
- Source "This project" on a layer listed matplotlib's colormaps, or the
  Studio's that couldn't be picked.
- Colormap Studio opened on a layer's project for the first time (a new
  layer, with no levels yet) kept that project instead of starting over.
- The Studio's own smoke checks (test_colormaps.py) run again.
- Colormap Studio: **From image**, a colormap from a picture of a colorbar
  (opened, pasted or dropped): continuous or banded, the nearest named
  colormap, and on to Discretize or Rebalance.
- netCDF-4 files whose variables are in groups (ISSM's model files), with
  their triangle mesh drawn on the map.
- Installation scripts (`scripts/install.sh`, `scripts/install.bat`), a
  conda environment (`environment.yml`) and an installation check
  (`scripts/check_install.py`); INSTALL.md.
- CITATION.cff, CONTRIBUTING.md, CODE_OF_CONDUCT.md, SECURITY.md.

### Changed
- Delete layer is no longer in the Plot page's top bar: right-click a layer's
  button in the deck, or its line under the map.
- How to cite: ESD tools (2026), Zenodo, https://doi.org/10.5281/zenodo.25507637
  (the apps' How to cite pages, CITATION.cff and the README): the project's
  DOI, which stands for every version and leads to the newest.
- Multi-panel figures are saved as `.esdfig`.
- Export ▾: the Plot Studio plot (.pstudio) first, then, under a line, the
  Python scripts and Jupyter notebooks (simple, then using ESD tools).
- About lists the Python version in use and the oldest that works, and every
  library needed (and the optional ones), each with its version.
- Set aside for 1.0.0, their code kept: the sidebar's Exercise button
  (`PLOTSTUDIO_EXERCISES=1` shows it) and the advanced Python script
  (`PLOTSTUDIO_ADVANCED_SCRIPT=1`).
- Settings tabs: card headings on a steel-blue band, fold arrows, Lock
  buttons; text styles and contour labels reorganised.
- scipy, numpy and matplotlib functions in place of hand-written ones
  (statistics, filters, tapers, colors), and unused code removed; Ruff checks every push. scipy, pandas, shapely and Pillow are listed as
  required (they always were, through other libraries).

### Security
- A projection's parameters from a plot or view file are checked to be
  numbers (or one of its choices) before the map's code is made from them.

## [1.0.0]

The first release of **ESD tools**: Plot Studio, Projection Studio, Colormap
Studio, Climate Analysis, Sketch Studio and Theme Builder in one package,
`esdtools`.
