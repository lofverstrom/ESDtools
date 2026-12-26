# Changelog

What changed in each release of ESD tools. The newest is at the top.
(The format follows [Keep a Changelog](https://keepachangelog.com); version
numbers follow [Semantic Versioning](https://semver.org).)

## [unreleased]
## [1.0.0]

### Added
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
- How to cite: ESD tools (2026), Zenodo, https://doi.org/10.5281/zenodo.25507638
  (the apps' How to cite pages, CITATION.cff and the README).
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
