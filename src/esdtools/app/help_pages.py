"""
help_pages.py

The "How to" and "How to cite" pages in the sidebar.
"""
from __future__ import annotations

import html

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QTextBrowser, QVBoxLayout,
    QWidget,
)

from esdtools.core import cli
from esdtools.core import features as _features
from esdtools.ui import theme as T
from esdtools.ui.pages import page_header
from esdtools.ui.widgets import Card, GhostButton


_header = page_header


# ---------------------------------------------------------------------------
# How to
# ---------------------------------------------------------------------------
def _how_to_html() -> str:
    e = html.escape
    mono = "font-family: Menlo, 'SF Mono', Consolas, monospace; font-size: 12px;"
    code = f"background:{T.INFO_BG}; {mono} padding: 8px; white-space: pre;"

    titles: list = []

    def section(title: str, body: str) -> str:
        # Each heading an anchor (s1, s2 ...) the contents link to, with a
        # small link back up to the contents.
        titles.append(title)
        anchor = f"s{len(titles)}"
        return (f"<a name='{anchor}'></a>"
                f"<h3 style='color:{T.TEXT}; margin: 18px 0 6px 0;'>{e(title)}"
                f"&nbsp;&nbsp;<a href='#contents' style='color:{T.ACCENT}; "
                f"font-size: 11px; font-weight: normal; text-decoration: none;'>"
                f"\u2191 Contents</a></h3>"
                f"<div style='color:{T.INFO_TEXT}; line-height: 140%;'>{body}</div>")

    def ul(*items: str) -> str:
        return "<ul style='margin-top:2px; margin-bottom:2px;'>" + "".join(
            f"<li style='margin-bottom:4px;'>{i}</li>" for i in items) + "</ul>"

    def pre(text: str) -> str:
        return f"<pre style='{code}'>{e(text)}</pre>"

    parts = [
        f"<p style='color:{T.INFO_TEXT};'>Plot Studio is part of <b>ESD tools</b> "
        "(Earth System Dynamics tools), with Projection Studio, Colormap Studio, Sketch "
        "Studio, Theme Builder and Climate Analysis (All apps, at the top of the "
        "sidebar). Plot Studio draws maps from climate and "
        "Earth-system model data (NetCDF and more: see below) in "
        "<b>layers</b>: a filled field, contour lines over it, vectors on top. You set up "
        "the layers on the <b>Load Data</b> page, then style the map and each layer on the "
        "<b>Plot</b> page.</p>",
        section("1. Load a file", ul(
            "Type a path and press <b>Enter</b>, or click <b>Browse</b> under it. Or drag "
            "files or a folder onto the window: each data file becomes a layer (the empty "
            "one first), a folder's files open as one dataset, and a saved plot opens as "
            "the plot.",
            "<b>Tab</b> in the path box completes a file or folder name as a terminal "
            "does: as far as every matching name agrees (and a <code>/</code> once one "
            "folder is left). When it can't go further, the names that still match are "
            "listed under the box.",
            "<b>Several files as one dataset</b> (a time series split into files): "
            "<code>tas_*.nc</code> (wildcards: <code>*</code> any text, <code>?</code> one "
            "character, <code>[0-9]</code> a set), <code>tas_{1990..1999}.nc</code> (a range "
            "of numbers) or <code>tas_{1990,1995}.nc</code> (a list), or a regular "
            "expression on the file name after <code>re:</code>, e.g. "
            "<code>~/data/re:tas_\\d{4}\\.nc</code>. While you type, the box says how many "
            "files match. They are joined by their coordinates (usually time); with dask "
            "installed they are read as needed, without it all at once. An OPeNDAP URL "
            "opens a remote dataset.",
            "<b>Other formats</b> open the same way: <b>GRIB</b> (.grib, .grb2; needs "
            "cfgrib), <b>binary</b> files with a GrADS descriptor (.ctl: open the .ctl, or "
            "the data file with its .ctl beside it; a raw binary file with none is "
            "described once in a short form, which saves the .ctl), <b>NumPy</b> arrays "
            "(.npy, .npz: arrays named lat, lon, time or lev are the axes; without lat and "
            "lon a global grid is assumed, and the file box says so), and <b>tables</b> "
            "(.csv, .txt, .tsv, Excel .xlsx: columns lat, lon (time, level) and values; or "
            "longitudes across the first row and latitudes down the first column; or a "
            "time column and values). Exported scripts read them the same way. A table "
            "whose places don't make a grid (weather stations, buoys, rain gauges; or any "
            "table with a station, name or site column) is read as <b>stations</b>: one "
            "value per place (per time, with a time column), drawn as <b>Dots</b> on the "
            "map. The examples folder has some: Load › examples/plots/tables.",
            "<b>Find files</b> (beside Browse) finds netCDF files in a folder by what they "
            "hold, not by their names: type <i>tas monthly CMIP6 ssp585</i> and the files "
            "whose variable is tas, monthly, CMIP6 and ssp585 are listed (every word must "
            "match: a variable, how often, an experiment, a model, a member, words of the "
            "long name). Under the box, the variables, frequencies, experiments and models "
            "in the folder: click one to add it. Only the files' headers are read (its "
            "subfolders too), and what was read is kept on this computer, so the next "
            "search there is quick; the folder is shown by its name only.",
            "<b>From the web</b> (beside Browse…) lists public datasets you can open "
            "without an account (GISTEMP, ERSST, OISST, GPCP, the NCEP/NCAR reanalysis), "
            "read over OPeNDAP: only the parts you plot are downloaded. Any OPeNDAP address "
            "works too, and a THREDDS catalog, download or form link is turned into one. A "
            "time mean over a long record still reads every step it covers, so it takes "
            "a while over the internet. While a file is being opened, a turning sign at the "
            "right of the Data file title says so, with the seconds so far; then "
            "<b>✓ Loaded</b> (green) or <b>✕ Not opened</b> (red). Please cite each dataset as "
            "its provider asks.",
            "<b>From a layer ▾</b> (beside From the web…) lists each other layer that has "
            "a file, with three choices: <b>Open its file</b> (choose the variable "
            "yourself; this layer's stays if the file has it), <b>Open its file and "
            "variable</b> (picked the same way: Plot as, axes, level, other dimensions), or "
            "the same <b>with its pre-processing and plot style</b> (an exact copy of that "
            "layer). Each one starts at that layer's timestep and keeps in step with it "
            "(Sync time). The button is greyed until another layer has a file open.",
            "<b>Data on a remote server</b>: From the web… › <b>Through an SSH tunnel</b> "
            "reads from a data server (THREDDS, Hyrax, xpublish …) that runs on the remote "
            "machine and listens only there, through a tunnel your computer's own ssh "
            "opens: type the server (or a Host from ~/.ssh/config), the data server's port "
            "there and the data's path, then Connect and Use this data. Plot Studio "
            "never asks for or keeps a password: load your key into the SSH agent first "
            "(ssh-add) and connect once in a terminal to check the server's fingerprint. "
            "Only this computer can use the tunnel (127.0.0.1), nothing on the server is "
            "opened to the network, and tunnels close with Plot Studio. Keep the port "
            "on this computer the same so saved plots open again (Connect first).",
            "Files on a network drive or an SSHFS mount that won't open (\u201cunable to "
            "lock file\u201d): turn off Settings › Speed › <b>Lock files while reading</b>.",
            "The panel on the right lists the variables, dimensions and file format.",
            "You don't need a file to start: <b>Go to Plot</b> with nothing loaded opens the "
            "map on its own, so you can set up the projection and map features first.")),
        section("2. Choose what to plot", ul(
            "<b>Variable:</b> pick from the list or type the name. Variables that can't be "
            "drawn as a map (bounds, 1-D weights, unstructured grids) are greyed out, with "
            "the reason on the right.",
            "The panel beside the variable shows its units, long name, and each dimension "
            "with its size and role (time, level, lat, lon).",
            "When a file has variables of different shapes, the <b>All · 2-D · 3-D · 4-D+</b> "
            "buttons above the list show one kind at a time (with how many there are). "
            "<b>All</b> lists them grouped, with a heading for each kind.",
            "Curvilinear grids (2-D latitude and longitude, as in ocean models) and "
            "unstructured meshes (ICON, MPAS, CAM-SE, FESOM: one dimension of cells with "
            "latitude and longitude on it) can be plotted too. <b>Grid file</b> (under the "
            "path, for such a file): a file with the mesh's cells, so a gridded layer draws "
            "each cell as itself (a cubed sphere's squares, MPAS's hexagons) instead of "
            "triangles between their centres: SCRIP (grid_corner_lat/lon), an ESMF mesh, "
            "UGRID, MPAS, Exodus (.g) or latitude and longitude bounds. It goes with the "
            "data's dimension of as many cells (ncol and grid_size); data without latitudes "
            "and longitudes takes the grid's centres. Corners in the data file itself (lat "
            "bounds, SCRIP names) are used without one. <b>No grid file</b> goes back. "
            "A mesh file opened on its own (an Exodus .g of TempestRemap or HOMME, a SCRIP "
            "grid) has nothing else to draw: its cells get their centres as latitude and "
            "longitude and their area as a variable, <b>cell_area</b> (km²), so the mesh can "
            "be drawn; Colormap › Grid cells: Edges shows the cells alone.",
            "<b>Timestep:</b> the list shows each step's date. Or type a step number.",
            "<b>Time axis from time_bnds</b> (in the Timestep box, on by default, shown for "
            "files that have time bounds): each step's time is the middle of its interval, the mean of each "
            "row of time_bnds (monthly means stamped at the end of the month show as the "
            "15th). Off: the times as stored in the time variable.",
            "<b>Sync time</b> (on by default): every layer from the same file with it on "
            "shows the same timestep; change it on one and the others follow. Switch it "
            "off to give a layer a timestep of its own.",
            "<b>Level:</b> needed only for variables with a vertical axis. Choose one "
            "explicitly, because level 1 is the top of the atmosphere in some models and "
            "the surface in others.",
            "<b>Plot type:</b> Filled contour, Gridded (pcolormesh), Contour lines, or "
            "Vector.",
            "<b>Plot as</b> (top of the form): <b>Map</b> (longitude × latitude, the "
            "default), <b>Section</b> (any two dimensions: latitude × depth, an "
            "overturning streamfunction, longitude × time...) or <b>Hovmöller</b> (time "
            "across, one dimension up). A Section or Hovmöller with nothing up draws a "
            "<b>line</b> (a profile, a time series). The Plot page then shows plain axes "
            "instead of a map, and the Map tab gives way to a <b>Figure</b> tab (titles, "
            "axis labels, which way the vertical runs, log scales, ranges, and the grid: "
            "its lines' color, width, style and opacity, and the spacing of the ticks and "
            "lines along each axis). <b>Stretch top to</b> gives the top of the plot more "
            "room: e.g. 2000 and 50% draws an ocean's upper 2000 m as tall as the 4000 m "
            "below, with a dashed line where the stretch changes. A filled or gridded layer's <b>Missing data</b> color "
            "and <b>Outline</b> (Colormap card) work there too: below the sea floor of a "
            "section, say.",
            "<b>A Section along any path</b>: across the Andes, along a ship track, "
            "through a hurricane. Draw a <b>Line</b> on the map (Plot page, Overlays), "
            "pick it and click <b>Section along this line</b>: a new first layer shows the "
            "map's data along it, its levels up (or a line, for a surface field), the "
            "distance across and the corners named along the top. Or on Load Data, Plot "
            "as Section, choose <b>Distance along a path</b> for the horizontal axis and "
            "type the points (<code>75W 10S; 60W 15S</code>). The path follows great "
            "circles between the points; a regular grid is interpolated from the four "
            "points around each sample, other grids take the nearest point.",
            "For a Section or Hovmöller, <b>Dimensions</b> replaces Timestep and Level: "
            "choose the dimension along each axis, then how every other dimension is "
            "taken: <b>One value</b>, <b>Mean over a range</b> or <b>Mean over all</b>. "
            "Five-dimensional fields such as CESM's MOC (time, transport_reg, moc_comp, "
            "moc_z, lat_aux_grid) work this way: latitude across, depth up, a region and a "
            "component picked, time at one step (it moves with the time bar).",
            "<b>On the map</b> (when latitude and longitude aren't both axes): "
            "<b>Pick each dimension</b> by index, <b>At a point</b> (the grid point "
            "nearest a latitude and longitude) or <b>Averaged over a region</b> (a "
            "latitude/longitude box, area-weighted; the whole globe gives a zonal mean for "
            "a latitude section, a global mean for a Hovmöller). Works on regular, "
            "curvilinear and unstructured grids.",
            "Every mean is weighted: time by the length of each step (bounds, or days per "
            "month), latitude by each row's band area, a region by cell area, depth "
            "and other dimensions by cell width (a depth mean is thickness-weighted). "
            "Missing values are left out. The layer's line under the plot says what was "
            "done.",
            "A map with dimensions besides time and level (an ensemble member, a basin) "
            "shows them under <b>Dimensions</b> too.")),
        section("3. Vectors", ul(
            "Choosing <b>Vector</b> turns the Variable section into two boxes: the zonal "
            "(<b>U</b>, eastward) component on the left and the meridional (<b>V</b>, "
            "northward) one on the right.",
            "The V box is filled in automatically when the names make it obvious "
            "(u10/v10, U/V, UBOT/VBOT, TAUX/TAUY, or CF standard names).",
            "<b>Draw as</b> picks arrows (the default), streamlines or barbs; on the "
            "Plot page, the chips at the top of the layer's tab switch it too.",
            "A layer of one variable can also switch between <b>Filled</b>, <b>Gridded</b> "
            "and <b>Contour</b> with the chips at the top of its tab on the Plot page (the "
            "one chosen is filled in navy); its colormap and range carry over. Plot as (Map, "
            "Section, Hovmöller), and one variable or a vector, are chosen here.")),
        section("4. Layers", ul(
            "<b>Add another layer</b> (the + button) adds one from the same file or from a "
            "new file. A layer added from the same file starts as contour lines, ready to "
            "go over a filled field, and follows that layer's file: open another file in "
            "the first layer and it opens there too (choose a file of its own to let go).",
            "Layers are drawn in sidebar order, with Layer 1 at the bottom. <b>Drag</b> a "
            "layer up or down the sidebar to change the order; a blue line shows where it "
            "will land.",
            "<b>Delete layer</b> (at the top of the Load Data page; on the Plot page, a "
            "right-click on the layer's button or on its line under the map) deletes the "
            "layer after asking you to confirm. Removing the only layer leaves an empty one.",
            "<b>Copy pre-processing…</b> (at the top of the Load Data page) takes another "
            "layer's Pre-process steps for this one: the same variable drawn as a line, "
            "say, with the units, masks and time mean it already has. Pick the layer, then "
            "tick the steps to copy; each replaces the same step here. Not every step suits "
            "another variable or file: units set for another variable's units, cutoffs that "
            "are another variable's values, a mask read from the layer's own file when this "
            "one is another file, time steps counted in another file. Those say why in red "
            "and start unticked.",
            "Right-click a layer in the sidebar to rename, duplicate, move or remove it.",
            "An amber dot means the layer isn't ready yet. Hover over it to see why.",
            "<b>Data check</b>: when a variable is picked, a few of its steps are checked "
            "for what most often makes a map look wrong, and an amber box under it says "
            "what was found: a fill value left in the data (−999, 1e20) that isn't marked "
            "as missing; values outside what is sensible for their units (a temperature "
            "below 150 K, negative rain, humidity over 105 %), or values that look like "
            "other units (°C in a file that says K); time steps that repeat, go backwards "
            "or are missing; monthly means stamped at the start of the next month; dates "
            "that couldn't be read (a noleap or 360-day calendar needs cftime); latitude "
            "and longitude in radians. <b>Fix</b> sets the fix on Pre-process (Mask, "
            "Units, Calendar or Coordinates), where it can be changed or undone; <b>Fix "
            "all</b> makes every fix at once. Notes (in grey) say what the file doesn't "
            "describe as it should: a variable with no units, latitude or longitude with "
            "none (read as degrees), longitudes that go back and forth, latitudes from "
            "north to south, values still packed (scale_factor, add_offset: <b>Unpack "
            "them</b>), a Julian or all-leap calendar, months all stamped on the 1st with "
            "no time bounds. Only a sample is checked, so a value wrong at one step can be "
            "missed.",
            "<b>Formula</b> (beside Variable) makes a new variable of the file from its "
            "variables: <code>speed = sqrt(u**2 + v**2)</code>, <code>tas_C = tas - "
            "273.15</code>, <code>pr_day = pr * 86400</code>, <code>where(sic &gt; 15, sst, "
            "nan)</code>. Numbers, + − × ÷ (+ - * /), powers (**), brackets and numpy's "
            "point-by-point functions, written plainly or the numpy way (<code>where</code> "
            "or <code>np.where</code>, <code>sqrt</code> or <code>np.sqrt</code>): sqrt, abs, "
            "exp, log, sin, minimum, maximum, clip, isnan, where(…) … Conditions combine "
            "with &amp; | ~ (or and, or, not), each comparison in brackets: "
            "<code>mask = where((m &gt; 0) &amp; (m &lt; 4), 1, 0)</code>; "
            "<code>0 &lt; m &lt; 4</code> works too. The variables "
            "need the same dimensions, or some of them: one with fewer (a land mask on "
            "lat and lon) is spread over the others' (every time step of ice on time, lat "
            "and lon), so <code>ice * mask</code> works. Variables on grids a little "
            "apart (a staggered grid: velocities on x0, y0 between the x1, y1 of the "
            "rest) are put on one grid, the one with latitudes and longitudes: linearly, "
            "or by the nearest point for categories (an integer, flags, interpolation "
            "\"nearest\" in the file), so <code>usfc * thk</code> works; a mask by another "
            "variable, or a field to subtract, on such a grid is put on the data's the "
            "same way. Its units are worked out where they can be (K − "
            "273.15 is °C; kg m⁻² s⁻¹ × 86400 is mm/day; the square root of m² s⁻² is m/s), "
            "or typed. It is read a piece at a time, like the file's own variables, and "
            "used like them: Pre-process, time series, the rank map, Climate Analysis, and "
            "the exported scripts and notebook, which make it the same way. It is saved "
            "with the plot. <b>Change formula</b> changes or removes the one chosen.",
            "<b>From other layers</b> (Add another layer) adds a layer worked out from "
            "other layers as their maps show them: each after its own Pre-process, at its "
            "own time step. Each layer has a letter (A, B, C …) that stays with it when "
            "it is renamed or moved: <code>A - B</code> (a change between two periods or "
            "two runs), <code>(A + B) / 2</code>, <code>A / B * 100</code>. They need the "
            "same grid. Its time follows theirs; hide them on the Plot page to show only "
            "the result. The scripts work it out from their readers.")),
        section("5. Pre-process", ul(
            "<b>Pre-process</b> (between Load Data and Plot in the sidebar) changes a "
            "layer's data before it is drawn. Pick the layer at the top, or in the sidebar.",
            "<b>Units</b>: K ↔ °C (and °F), cm/s ↔ m/s (and km/h, knots), g/g ↔ g/kg "
            "(and kg/kg, ppm), Sv ↔ m³/s ↔ kg/s (with a density: sea water, 1025 kg/m³, "
            "unless <b>Fresh water</b> is switched on for 1000), m/s of water ↔ mm/day, kg m⁻² s⁻¹ ↔ mm/day "
            "(1 kg of water over 1 m² is 1 mm deep), Pa ↔ hPa, m ↔ km. Every conversion "
            "works both ways. If the file's units aren't recognised, say what they are "
            "under <b>The data is in</b>.",
            "<b>Anything else</b>: value × scale + offset, with a units label of your own.",
            "<b>Mask</b>: <b>Keep only</b> a range of values (e.g. from 0 to 50; leave an "
            "end empty for no limit there) or <b>Hide</b> a range (e.g. from -1 to 1), "
            "and <b>Hide values "
            "equal to</b> one or more values (a fill value such as <code>-999</code>, or "
            "<code>0</code>; several separated by commas; a value matches to within a "
            "millionth of itself, 0 exactly), in the converted units (for vectors, the "
            "speed), and/or mask by another variable from this or "
            "another file, e.g. a land-sea fraction: keep where it is ≥, &lt; or = a "
            "threshold, or where it has a value. Its <b>File</b> list has every file "
            "open in Plot Studio (other layers' files too; Browse… for another), and "
            "<b>Variable</b> that file's variables. A mask on another regular grid is matched "
            "to the nearest points. A mask with a time axis follows the layer's timestep "
            "(<b>Sync time</b>, on by default) or uses the <b>Timestep</b> chosen for it. "
            "Masking comes before the anomaly.",
            "<b>Mask by a region</b>: keep inside (or outside) a latitude/longitude box; "
            "longitudes go east from the first to the second, so 150 to −120 crosses the "
            "date line. Or <b>Standard regions</b>: type their acronyms (<code>MED, "
            "WCE</code>) or tick them in <b>Choose ▾</b>: the IPCC AR6 reference regions, "
            "the CMIP6 standard regions (Iturbide et al. 2020), and the CMIP7 domains "
            "(global, the hemispheres, south of 30°S, Antarctica, Greenland). Each keeps "
            "what is inside its own outline. AR6 land regions reach into the sea, as the "
            "paper draws them: for land only, add a land mask too.",
            "<b>Or as another layer's filter</b> (Mask card): <b>Filter from Layer 1</b> "
            "keeps this layer's data where Layer 1's own masks keep Layer 1's: its value "
            "range, mask variable and region, worked out on Layer 1's data at its own time "
            "step. Change Layer 1's masks and this layer follows. The layers need the same "
            "grid. On maps (and the time series of a box); an exported script notes it but "
            "doesn't write it.",
            "<b>Calendar</b>: move every date of a layer's file by a number of days. Many "
            "models stamp a monthly mean when the month is over (January's mean on 1 "
            "February): <b>−15 days: to mid-month</b> puts each date in its own month, and "
            "the months, seasons and climatologies follow. Mostly for files without "
            "time_bnds. Every layer of the file moves with it, and it's kept with a saved "
            "plot and in exported scripts.",
            "<b>Coordinates</b>: <b>In radians</b> says the file's latitude and longitude "
            "are radians (some grids store them so without saying), so they are turned "
            "into degrees. Every layer of the file follows, and exported scripts too. "
            "<b>Draw against</b>: the <b>Latitude</b> and <b>Longitude</b> the variable is "
            "drawn against, each picked on its own from the file's variables on the same "
            "grid that can be one (its own first): a staggered grid's other points (CESM's "
            "ocean and sea ice: TLAT, TLONG and ULAT, ULONG), or the right ones when the "
            "automatic choice took the wrong (it prefers what the file's units and names "
            "say: lat over LANDM_COSLAT). Every layer of that "
            "variable follows; Reset goes back to its own. A variable with no latitude and "
            "longitude found for it (only its grid's numbers) gets the same two lists, with "
            "<b>Choose…</b> first, on <b>Load Data</b> too (under the variable): any of the "
            "file's variables on its grid can be picked. Fields on a staggered grid's other "
            "points (an ice-sheet model's velocities on x0, y0 beside lat and lon on x1, "
            "y1) get a latitude and longitude of their own when the file is opened: "
            "between the file's, worked out on the sphere.",
                        "<b>Dimensions</b>: show a depth, height or pressure in other units (cm as m "
            "or km, Pa as hPa...), or any dimension scaled by a factor with a label of "
            "your own (latitude and longitude too, on a Section's axes). It changes the "
            "axes and level lists, not the data. <b>Flip</b> puts a dimension's values "
            "and the data along it in the opposite order, so a Section, Hovmöller or "
            "line plot runs the other way along that axis (a depth stored bottom first, "
            "say). <b>Crop</b> keeps only a dimension's values from .. to .. (in the units "
            "shown): a Section of 30°S to 60°N over the top 1000 m, say. Flip and Crop are "
            "for Sections, Hovmöllers and lines; a map is drawn by its degrees, and its "
            "view is set on the Plot page.",
            "Every card has its own red <b>Reset</b>, which puts that card back as it was "
            "for this layer.",
            "<b>Averages</b>: a <b>time mean</b> over every step, a range of steps, or "
            "<b>months/seasons</b> (a season button — DJF, MAM, JJA, SON, ANN — sets the "
            "months, and stays lit while they match; or pick months one by one), weighted by the length of "
            "each step (the time bounds, or the days in each month in the file's own "
            "calendar; or equally); and a <b>zonal mean</b> (along longitude) for a "
            "Section or Hovmöller (the <b>Zonal mean</b> button). With a time mean on, the "
            "time bar has nothing to step.",
            "<b>Averages: Monthly climatology</b> makes a <b>monthly climatology</b>: each month's mean "
            "over the years from … to (the base period), one step per month, and the time "
            "bar steps through the months. ANN gives all 12 months; a season gives its "
            "months, each still a month of its own (DJF: December, January, February) — "
            "unlike Seasonal climatology, which averages them into one field (over its from … to). On maps, and "
            "Sections whose axes don't include time.",
            "<b>Anomaly: Monthly climatology</b> (In time) takes from each step the mean of its own "
            "month over the base period (every January minus the January mean, and so on), "
            "each year counting the same. With a season's months chosen under Show, the "
            "time bar goes through the steps in those months only (a time series or "
            "Hovmöller leaves the other months out). Each month's mean is worked out once. "
            "For a climatology you want to keep, or share between files, use <b>Field</b> "
            "with a climatology file instead.",
            "<b>Anomaly: Seasonal climatology</b> (In time) takes from each step the mean of "
            "its own season over the base period: every December, January and February minus "
            "the mean of all the DJF months, and likewise MAM, JJA and SON.",
            "<b>Anomaly: Field</b> (From a file) subtracts a variable from a file (a climatology, another "
            "run). <b>Its own steps</b> pre-processes that field as a layer is, on a "
            "Pre-process page of its own: its units, scale and offset, masks, a time mean "
            "(e.g. the 1981–2010 mean of a long run) ... It is then subtracted as it comes "
            "out, so its units should match the layer's (said under the plot when they "
            "don't). Without steps of its own it takes the layer's units step. On a "
            "Section or Hovmöller, the list shows the variables that have the plot's "
            "axes, of any number of dimensions (the MOC's five, say): the field is read "
            "along the same axes, its other dimensions picked as the layer's are.",
            "<b>Averages and Anomaly together</b>: with a time mean on, <b>Monthly climatology</b> "
            "takes away the climatology of the months chosen under <b>Climatology of</b> (the same with <b>Seasonal climatology</b>) "
            "over the base period: e.g. Seasonal climatology DJF (or ANN) minus the JJA "
            "climatology. <b>Time mean</b> takes away the mean of the whole record.",
            "<b>Year by year</b> (Averages, In time): each year's chosen months on their "
            "own, from … to. One month (Jan) gives only the Januaries, one step per year; a "
            "season (DJF) gives each winter's mean of December, January and February, one "
            "per year (a winter belongs to the year it starts in: DJF 1990/91 is December "
            "1990 to February 1991). The time bar steps through the years. <b>Part "
            "seasons</b>: a season the record has only some months of (a first winter with "
            "no December) is left out, or averaged over the months there are. With an anomaly "
            "from the monthly or seasonal climatology, each year is compared with the "
            "climatology of the same months.",
            "<b>Rank among the years</b> (Averages, with no time mean or Year by year) "
            "colours each point by where the step on the map ranks among the same time of "
            "every year: 1 is the highest on record. Year by year ranks the year's season "
            "mean among every year's; one step ranks that month among the same month of "
            "every year. The legend says how much of the map is a record high or low. "
            "An anomaly or a change of units doesn't change the order. <b>Record "
            "colours</b> (on at first) draws the ranks in their own colours: the record "
            "high, the next five, the rest, the next five from the bottom and the record "
            "low, red to blue (blue to brown for rain), with words on the colorbar; off, "
            "the layer's own colours. <b>Records only</b> shows just the points where the "
            "step is the highest or the lowest of all the years: where was this year "
            "record-breaking? Exported scripts and notebooks work the ranks out too.",
            "<b>Trend map</b> (Averages) opens Climate Analysis's <b>Trends</b> page with "
            "this layer (its level, units, region and time span): the linear trend per "
            "decade at every point and where it is significant, allowing for "
            "autocorrelation. <b>Send to Plot Studio</b> there brings the map back as a "
            "layer.",
            "<b>Significance</b> (Anomaly, in time): 90%, 95% or 99% marks with dots, on "
            "the Plot page, where the anomaly is unlikely to be chance. With a time mean on "
            "Averages, its years are compared with the climatology's years (each year "
            "averaged first) by <b>Welch's t-test</b>; without, the step is compared with "
            "the spread of the climatology's steps (the same month, the same season, or "
            "every step) by the <b>t-test for one new value</b>. Both assume the years are "
            "independent: a trend or year-to-year persistence makes them too generous. "
            "<b>Field significance</b> allows for testing every point of the map at once "
            "(the false discovery rate, Wilks 2016), so fewer points pass by chance alone. "
            "The Plot page's <b>Significance</b> card shows the share of points that pass "
            "and sets the dots' look, or marks where it is <i>not</i> significant instead.",
            "<b>Calculate</b> (in Averages and in Anomaly) works out the layers' averages "
            "and anomalies now, for their step and level: a bar and the time taken show it's "
            "busy, and the Plot page then shows them at once. Going to Plot without it works "
            "them out too (“Calculating averages and anomalies…” on the map); <b>Go to "
            "Plot</b> sits at the top right, as on Load Data. "
            "Every option has a tooltip of its own.",
            "<b>Anomaly</b>: remove the zonal mean, the meridional mean, the "
            "area-weighted global mean, or the time mean (at each point, over every "
            "timestep). The global mean is area-weighted: each row's latitude band area on a "
            "regular grid (exact for uneven rows too), the file's cell areas or areas "
            "worked out from the grid on a curvilinear one, the file's cell areas (else "
            "cos latitude) on a mesh.",
            "<b>Anomaly: a field</b> subtracts a variable read from a file, for example "
            "a monthly climatology or another run. A 12-step reference is matched by "
            "month, another time series by the nearest date, a single field is used for "
            "every step (or choose how). <b>Make a monthly climatology from this "
            "data…</b> works one out once and saves it as a NetCDF file beside the data, "
            "so it is read, not worked out again, on every draw. Maps only for now.",
            "<b>Statistics &amp; histogram</b> gives the minimum, mean and maximum before and after, "
            "for the layer's timestep and level, and opens the numbers window (the same as "
            "the Plot page's Levels &amp; range card): values and % missing, minimum, "
            "maximum, mean, standard deviation, median, percentiles and skewness (the mean "
            "and spread area-weighted too, by cos latitude, on a map), after and before the "
            "steps side by side; and a histogram, with the number of bins (slider, box or "
            "Auto), a fitted curve (normal, or smoothed), the mean with ±1 and ±2 standard "
            "deviations, the layer's levels, the values before the steps as an outline, "
            "and counts on a log scale. On a map, the <b>Area-weighted</b> switch counts "
            "each value by the area it stands for (cos latitude): each bar is then the % "
            "of the area, and the mean ± σ and the levels' percentages are area-weighted "
            "too. <b>Copy the numbers</b> copies the table as text. "
            "A layer with steps has a * after its variable in the sidebar, and the colorbar "
            "label says what was done.")),
        section("6. The Plot page", ul(
            "The <b>«</b> button at the top of the sidebar (or <b>Ctrl/⌘+B</b>) folds the "
            "sidebar down to its icons, with the layers as L1, L2 … (click, drag and "
            "right-click still work), to make the map bigger. <b>»</b> opens it again. "
            "Settings can fold it automatically whenever the Plot page opens.",
            "<b>Climate Analysis is still being developed and checked</b>, so its buttons "
            "(Analyze on Load Data and Pre-process, Trend map…, the layer menu's item, "
            "Open in Climate Analysis…) are greyed for now, and its tile in All apps says "
            "so. What follows describes it as it will be.",
            "<b>Analyse…</b> (a layer's header on Load Data, in the navy of Go to Plot, or its "
            "menu in the sidebar) "
            "sends the layer's file and variable to <b>Climate Analysis</b>, filled in on "
            "its Data page with the level, units, region, time span and dates. It opens as "
            "a page of this window (its own sidebar in place of this one; <b>Back to "
            "Plot Studio</b> returns), or with Settings > Studios open \u201cIn its own "
            "window\u201d as a program of its own (started if it isn't open). Its "
            "<b>Results</b> come back with <b>Open in Plot Studio</b>, as a new layer.",
                        "<b>Go to Plot</b> leaves out layers with no file. If a layer is started but "
            "not finished, it lists what's missing and lets you plot the rest or go back "
            "and fix it.",
            "<b>Detail</b> (the end of the LAYERS row): <b>Fit to view</b> draws only the "
            "part of each layer that is on screen, no finer than the screen shows: much "
            "faster zoomed in or on fine grids, and it looks the same. <b>1/N</b> (every "
            "N-th point) thins "
            "the data further while you try settings; set it back to 1 for the real thing. "
            "Saved figures use every point unless you change that in Settings.",
            "<b>Aspect</b> (under the layers' buttons): the figure's width to height. "
            "<b>Auto</b> fills the space beside the panel, and the boxes show (grey) the "
            "ratio that gives; two numbers (16 : 9, 2 : 1, 1 : 1.5) give "
            "that shape, centred, for any plot, and saved figures and movies take it too. "
            "Handy for a tall Section or a long Hovmöller. It's kept with a saved plot.",
            "The layers' variables, units, dates and levels are listed under the map, not "
            "in the figure. <b>Titles</b> on the Map tab adds up to three titles (left, "
            "center, right; none by default); <b>Fill from the layers</b> starts them "
            "from that list (with a time axis, the right one is <code>{date} ({time})</code>, "
            "which follows the time bar). The <b>Insert</b> buttons under them add the step's "
            "<code>{date}</code>, <code>{time}</code>, <code>{date} ({time})</code> or "
            "<code>{var}</code>, the variable's <code>{long_name}</code> (from the file's "
            "metadata) or <code>{unit}</code> at the cursor of the title you last clicked in; <code>$date</code>, <code>$time</code> and "
            "<code>$date ($time)</code> work too, and follow the time bar. The titles sit "
            "just over the map (and its gridline labels); <b>Gap</b> sets how far. A "
            "reference arrow above the map is drawn over them and never moves them. "
            "<b>Text</b> sets their size, and <b>Bold</b> and <b>Italic</b> (each on or "
            "off).",
            "The map is kept in the middle of the window, both ways, as far as the room "
            "its titles, labels and colorbars need allows.",
            "The top of the right-hand panel, in the navigation sidebar's own colors, is "
            "the <b>deck</b>: what is drawn, and whose settings are open. It stays put; "
            "the settings below it scroll. Its buttons are all the same width, four to a "
            "row, lit when on; a long name is shortened with … (hover for all of it).",
            "Under <b>LAYERS</b> (in the deck) is one button for the <b>Map</b> (coastlines, "
            "fills, gridlines), the <b>Overlays</b> (markers, shapes, cities, day &amp; "
            "night) and each layer. Click a button to open its settings below (the lit one "
            "is open). The <b>eye</b> in its corner shows or hides it. A hidden tab is grey, its name struck "
            "through. Under the eye is a <b>padlock</b>: open while the tab can be changed, "
            "shut (with a gold stripe along the top) while it is locked; click it to lock "
            "or unlock the tab. A hidden layer is "
            "dimmed, keeps its settings, and is left out of saved figures. <b>All</b> and "
            "<b>None</b> show or hide every layer. At the top of each tab's settings, "
            "<b>Show</b> beside its Lock does the same as the eye (lit while it is shown).",
            "<b>Find a setting</b>: the search box at the top of each tab's settings. Type a "
            "word (<i>levels</i>, <i>opacity</i>, <i>title</i>) and only the boxes with a "
            "match are shown, opened, with the matching words lit; the line under the box "
            "says which boxes were left out. The settings' help counts too, so "
            "<i>transparent</i> finds Opacity. Esc or ✕ brings every box back as it was.",
            "<b>Notes</b>: when something on a tab needs your attention (two filled layers "
            "covering each other, say), an amber line says how many notes there are. Click "
            "it to read them; each has buttons that fix it (<b>Opacity 0.6</b>, "
            "<b>Drawing order</b>).",
            "Each layer's button says how it is drawn, in small words under its name: "
            "<i>Filled contour</i>, <i>Gridded</i>, <i>Contour lines</i>, <i>Vectors</i> or "
            "<i>Line plot</i>.",
            "Click <b>LAYERS</b> (or the round arrow before it) to fold the deck, for more "
            "room for the settings, or to open it again. Open, its first row has All and "
            "None and the detail (Fit to view, 1/N); then a button for each tab (two rows at "
            "most: then <b>+N more</b> lists the rest) and the aspect ratio with Reset. "
            "Folded, its first row is the open tab (click it to pick another, the deck "
            "staying folded), and a second row has <b>Show</b> (lit while it is shown: click "
            "to hide it, and again to show it), its <b>Lock</b> (Lock map, Lock layer ...; "
            "lit while locked) and its <b>Reset</b> (Reset map, Reset Layer 1 ...), which "
            "puts every setting of the open tab back (after asking). The last row, open or "
            "folded, is the search box (Find a setting) and <b>To top</b>, which scrolls the "
            "settings back up (and opens the deck, if folded). The deck folds and opens only "
            "when you click: scrolling the settings leaves it as it is.",
            "Right-click a layer's button (or its line under the map) for: <b>Rename…</b> "
            "to give it a name of its own, such as <i>Sea surface temperature</i> instead of "
            "<i>Layer 1</i> (its button and its entry on Load Data change with it, "
            "and a layer following its levels keeps following it; each layer needs a name "
            "of its own, and typing <i>Layer 3</i>, any number, makes it automatic again); "
            "<b>Bring to top</b> and <b>Send to bottom</b>; <b>Copy style to…</b>, which "
            "gives other layers its look box by box (Colormap, Levels &amp; range, Colorbar "
            "...: only what each has, a contour layer has no colormap); <b>Duplicate "
            "layer</b> (the same data again, with its style, after it); and, last and set "
            "apart, <b>Delete layer…</b>.",
            "<b>Snapshots</b>: the camera on the map's toolbar keeps the plot as it is now, "
            "its picture and its settings, to compare versions (which colormap was better?). "
            "They show in a strip under the map, named by what changed (<i>2 · Colormap → "
            "magma</i>). Hover one to see it in place of the map; click it to bring its "
            "settings back (Undo puts the plot as it was); right-click to rename it. The "
            "<b>×</b> in its corner deletes it (<b>Bring back</b> undoes that); <b>Delete "
            "all</b> (at the left, asked first) deletes every one for good, and the strip "
            "goes until your next snapshot. A strip too full shows the "
            "newest, and <b>+N</b> lists the others. They are "
            "saved with the plot (.pstudio), so you can hand in the versions you tried; a "
            "layer added since is left as it is.",
            "<b>Draw order</b>: the small number at the top left of each layer's button is "
            "its place in the drawing, <b>1</b> on top. Drag a layer's button onto another's "
            "to give it that one's place.",
            "<b>What did I change?</b> A box with settings that are not at their default "
            "says how many beside its title (<i>2 changed</i>; hover to see which, one a "
            "row, with what each is now). Click "
            "that to put the box back to its defaults (you are asked first); a box with "
            "room also gets a red <b>Reset</b> while it has changes.",
            "The <b>Map</b> tab, card by card, each with its own <b>Reset</b>: "
            "<b>Projection</b> and its <b>Parameters</b>; <b>View</b>: the region, the zoom, "
            "the <b>Shape</b> (As the view, <b>Circle</b>, the circle that fits the view, "
            "for any projection, Wedge, or <b>As the data</b>: the outer edge of the top "
            "layer's grid as the map's edge, a regional model's domain, say, following the "
            "layers as they change) and the <b>Frame</b> round it (click the lit one "
            "again for no frame); <b>Lock map</b> (the top of the Map tab) keeps the view "
            "as it is: dragging, the wheel, a double-click and the arrow keys leave it "
            "alone, and a padlock shows on Map above; <b>Map content</b>: "
            "what is drawn, the coastlines' color and width, the "
            "background, the land and ocean colors and the detail; <b>Gridlines &amp; "
            "labels</b> (one Reset for both): the gridlines' color, width and pattern and "
            "where they go (<b>⚙ Gridlines</b>: automatic or chosen, how far "
            "to the poles, on top or not), then the <b>Labels</b>: their color and size, "
            "where they go (Edges, Inside, On lines, By hand), and <b>⚙ Labels</b> at its "
            "bottom with every other setting of theirs, in one place; then Marked lines, "
            "Titles, Axis labels and, last, <b>Plot background</b>: the color round the map, "
            "under the titles, labels and colorbars (Reset: the map style's, white in the "
            "light style; a Section's or Hovmöller's is on its Figure tab). Every color opens the shade-grid picker "
            "(a family's vivid shades; click the family again, or right-click it, for its "
            "muted ones), "
            "where you can also type a hex code or any color name Matplotlib knows "
            "(<code>teal</code>, <code>tab:blue</code>, <code>xkcd:ultramarine</code>, or "
            "just <code>light red</code>). "
            "In <b>⚙ Gridlines</b>, "
            "<b>Draw on top</b> puts the gridlines over every layer (contour lines "
            "included), and <b>Lon. to</b> stops the longitude lines at a latitude of "
            "your choice, 85° say, so they don't crowd together at the poles. The shape and "
            "frame (in View) and the labels: nothing changes until you choose, "
            "and nothing is kept for the next session (only in a saved plot or view). "
            "<b>Shape</b>: <b>As the view</b>, or <b>Wedge</b>, the map cut to a box of "
            "longitudes and latitudes (a wedge on a conic or polar projection: Lambert "
            "conformal, Albers, polar stereographic). The box starts as what the view shows; "
            "move <b>West</b>, <b>East</b>, <b>South</b> and <b>North</b> with their sliders "
            "or type them. The box then sets the view (zooming and panning don't move it); "
            "a part of it the projection can't show is left out. <b>Frame</b>: <b>Plain</b>, "
            "a line in a <b>Line color</b> and <b>Width</b> of your choice, or "
            "<b>Alternating</b>, the map's edge in segments of two colors (pick each), a new "
            "one <b>Every</b> so many degrees, as on a printed atlas map, round any shape "
            "(rectangle, circle, wedge); switching it on or off redraws the frame alone. "
            "<b>Background round the map</b>: the figure's color around the map. "
            "<b>Gridline labels</b>: round the <b>Edges</b> (the sides chosen in "
            "⚙ Gridlines), <b>Inside</b> the map just within its edge, where each gridline "
            "meets it, <b>On lines</b>: <b>Latitude labels</b> along the meridians you "
            "list (50W, -50, 20E) and <b>Longitude labels</b> along the parallels (60N, "
            "30S), each <b>From</b>, <b>To</b> and <b>Every</b> so many degrees (empty: as "
            "the gridlines); the first time, lines in the middle of what the map shows. Or "
            "<b>By hand</b>: a table of the labels (<b>Latitude</b>, <b>Longitude</b>, "
            "<b>Label</b>). <b>Place labels on the map</b>, then click where each goes (it "
            "keeps to the nearest gridline and says its value; one a click until you switch "
            "it off or press Esc), or <b>+ Add</b> one in the middle of the map. Type a "
            "number to move one (kept exactly there), or in Label a latitude or longitude "
            "(60°N, 120°W, 240°: it moves to that line); drag one on the map and its row "
            "follows. <b>Line</b>: a latitude or a longitude label. <b>Free</b>: the label "
            "stays where you put it and says whatever you type (65°W at 70°W, say); off, it "
            "keeps to its line and says its value. Shift or Ctrl/⌘ chooses several rows: "
            "<b>Remove chosen</b>, <b>Remove all</b>. Placing stops when you click anywhere "
            "but the map, or choose another Where. <b>Move labels</b> and <b>Remove "
            "labels</b> (for every Where): drag a label on the map, or click one to take it "
            "away; labels round the edge, inside it or on lines first become labels placed "
            "by hand, where they are (round the edge: just inside it). They show only while "
            "By hand is chosen. <b>⚙ Labels</b> under the labels: every setting of the labels, "
            "in groups: <b>Numbers</b> (120°W or 240°, 30°S or -30°), <b>Text</b> (size, "
            "color, bold, italic, font), <b>Behind each label</b> (a box or halo, its "
            "fill, edge, edge width, opacity), <b>Round the edge</b> (the sides and the "
            "gap; Edges only), <b>Placed by hand</b> (a latitude, a longitude or the "
            "nearest; kept to a gridline, a crossing or anywhere; the gridlines' spacing; "
            "By hand only), <b>Drawing order</b> (<b>Layer order</b>, a number, decimals "
            "allowed: higher is drawn on top; 7, the usual, is over everything, a frame "
            "too) and the figure's <b>Background</b>; <b>Reset labels</b> puts them back. "
            "Labels are never cut off by the frame or the map's edge; one whose place is "
            "outside the map isn't drawn. The card's own <b>Reset</b> (top right) puts its "
            "shape, frame and every label setting back. The "
            "<b>Marked lines</b> card, just below, draws a latitude or longitude of your "
            "choice in a color, width and pattern of its own, over the data, with "
            "gridlines on or off: pick one from <b>Add a preset line</b> (the Equator, "
            "the tropics, the Arctic and Antarctic Circles, the prime meridian, the date "
            "line) or type your own (Lat or Lon, the degrees, <b>Add line</b>). Each "
            "marked line has a framed box of its own with its color, width and pattern; "
            "click its name to switch it off (it is kept, style and all, but not drawn) "
            "or on again, and <b>Remove</b> to take it away. "
            "They go to Projection Studio with the map, and into exported scripts.",
            "<b>Background</b> is what lies under the data: None (the default), Solid or "
            "Relief. <b>Fill land</b> and <b>Fill ocean</b> cover the land or the ocean "
            "<i>over</i> filled and gridded layers, for example to show a field over the "
            "ocean only. Coastlines and borders stay on top.",
            "Which layers the fills cover is up to you. Each layer tab's <b>Drawing "
            "order</b> puts that layer over or under the fills; the <b>Over the fills</b> / "
            "<b>Under the fills</b> buttons next to Fill land and Fill ocean do it for every "
            "contour and vector layer, or every filled and gridded one, at once; the one "
            "that applies to all of them is highlighted. "
            "Contours and vectors start over the fills, filled and gridded layers under. "
            "Drawing order (Automatic, On top, At the bottom, and ▲ / ▼ in the list of "
            "layers) works the same on a Section or Hovmöller plot, e.g. to put shading "
            "over contour lines.",
            "<b>Axis labels</b> (Map tab): a label under the map and one to its left, "
            "each with its own size (above its box, at the right), <b>No label</b> beside it "
            "(no label at all: the box says <code>{none}</code>; on a Section an empty box "
            "means the automatic label), and <b>Bold</b> and <b>Italic</b> for both. The font of the whole figure is on the Settings page. <b>⚙ Titles</b> "
            "and <b>⚙ Axis labels</b> set each text on its own: the text itself (the same "
            "as its box on the tab), size, weight, slant, font family, color, a nudge "
            "right/left and up/down in points, and for the vertical label which way it "
            "reads.",
            "The <b>Overlays</b> tab puts markers, text, arrows, lines, polygons, "
            "rectangles, ovals and circles on the map, over the data. Pick a tool under "
            "<b>Add to the map</b>: click the map to place a marker or a text; drag an "
            "arrow from its tail to its head, or a circle from its center outward; drag "
            "out a rectangle or an oval; click corner by corner for a line or a polygon "
            "(double-click or Enter finishes). Or pick a kind and click <b>Add at the "
            "middle</b>, then type its coordinates.",
            "Shapes can go <b>more than halfway round</b> the globe: the map follows the "
            "pointer's longitude as you drag, so a rectangle (or a corner, or the whole "
            "shape) dragged 250° east stays 250° wide, up to all the way round. Around a "
            "<b>pole</b>: on a polar view (orthographic, polar stereographic, ...) drag a "
            "rectangle around the pole to get the <b>polar cap</b> (every longitude, from "
            "the box's sides to the pole), or an oval for the circle around the pole; a "
            "polygon whose corners go round the pole encloses it too (filled over the "
            "pole; its edge is only the line round it, with no line out to the pole). "
            "A selected "
            "rectangle has <b>All the way round</b> and <b>To the North/South Pole</b> to "
            "turn it into a band or a cap; typing longitudes -180 to 180 does the same.",
            "The selected item shows <b>handles</b> on the map: drag a square to move a "
            "corner or an end, drag a <b>+</b> on an edge to add a corner there, drag a "
            "round handle to resize an oval or a circle, and drag the large round handle "
            "(or the item itself) to move all of it. Click a corner that is already picked "
            "(or tick <b>Round</b> in the table) to round it off into a smooth curve, and "
            "again to make it sharp; <b>All round</b> / <b>All sharp</b> do every corner. "
            "Right-click a corner, or select it and "
            "press Delete, to remove it; Delete with no corner selected removes the item; "
            "Esc lets go. Click an item on the map to pick it; click the empty map to let "
            "go.",
            "Below the list, the selected item's <b>position</b> can be typed instead "
            "(latitude and longitude; N/S/E/W work too), with a table of points for lines "
            "and polygons (<b>Paste list</b> takes them all at once). Lines, polygons and "
            "arrows follow a <b>straight</b> path in longitude/latitude or the <b>great "
            "circle</b>, the shortest path on the globe. Each item has its own look: "
            "marker symbol, size, fill, edge and label; text size, color, weight, "
            "alignment, rotation and a halo or box behind it; edge color, width and "
            "pattern; fill color and opacity. Later items in the list are drawn over "
            "earlier ones.",
            "<b>Find extremes</b> (Overlays tab) marks the highest or lowest values of a "
            "plotted layer (filled, gridded or contour, on a map) inside a region: pick "
            "the <b>Layer</b>, then a region tool (rectangle, oval, circle or polygon) and "
            "draw it on the map. The region isn't kept; a marker goes on each extreme "
            "found (▲ maxima, ▼ minima), named Max 1, Min 1, ... Settings: <b>Find</b> "
            "maxima, minima or both; <b>How many</b> (the strongest first; of each with "
            "Both); <b>Apart by</b>: at least this many km from a stronger one already "
            "marked, so one feature gets one marker; <b>Height</b>: only maxima above "
            "(minima below) this value; <b>Prominence</b>: how far a peak stands above the "
            "highest saddle joining it to a higher peak in the region (a trough: below the "
            "lowest saddle to a deeper one), which leaves out small bumps on the side of a "
            "big feature (a 1030 hPa high joined to a 1036 hPa high by a ridge at 1024 hPa has "
            "a prominence of 6 hPa: 4 keeps it, 10 leaves it out; 10–20% of the field's "
            "range is a start, and the card works it out for the chosen layer); <b>Peaks and troughs only</b>: local extremes, no neighbouring "
            "grid cell higher (lower), or off for simply the highest values; <b>Leave out "
            "the edge</b>: values on the region's edge, often only high because the "
            "region cuts a bigger feature. Each marker keeps its value, units and layer: "
            "<b>Label with the value</b> writes it beside the marker (or later, from the "
            "selected marker's <b>Value here</b>).",
            "<b>Find extremes on a Section or Hovmöller</b>: the same card, with "
            "<b>Box</b> (drag a box on the plot; a click searches all of it) or <b>Whole "
            "plot</b>. There is no distance along the Earth, so <b>Apart by</b> counts grid "
            "cells instead (across or up). The marks show on the plot and are saved with "
            "it; <b>Clear marks</b> removes them.",
            "<b>Regions</b> under Add to the map: <b>Modes</b> (at first) lists the modes of "
            "variability; <b>Add its region</b> adds a mode's usual box (Niño 3.4, NAO, ...) "
            "as a rectangle. <b>CMIP</b> lists the standard regions instead: <b>Which</b> "
            "(all AR6 regions, the land or the ocean ones, or the CMIP7 domains) and "
            "<b>Continent or ocean</b> (Europe, South America, Pacific Ocean, ...) narrow "
            "the list; <b>Add</b> adds the region picked, or all of them, as outlined "
            "polygons named after them. Or type them: acronyms (MED, WCE), names written "
            "out (Northwestern North America, Eastern Europe) or a continent or an ocean "
            "for all of its regions (Africa), apart by commas, then <b>Add these</b>. The "
            "same box under Standard regions understands names and continents too. "
            "<b>Color</b>, <b>Width</b> and <b>Style</b> (solid, dashed, dotted, dash-dot) "
            "under Modes and CMIP set how the regions added look; each can still be changed "
            "afterwards, as any overlay.",
            "<b>Standard regions</b> (Overlays tab): the IPCC AR6 WGI reference regions, "
            "the CMIP6 standard regions (Iturbide et al. 2020, "
            "doi:10.5194/essd-12-2959-2020: 46 land and 15 ocean regions), drawn on the map "
            "with their acronyms: <b>Show</b> all 58, the land or the ocean ones, the "
            "<b>CMIP7 domains</b> (global, the hemispheres, south of 30°S; Antarctica and "
            "Greenland, which CMIP7 gives no outline for, drawn as AR6's EAN + WAN and "
            "GIC, with Iceland), or <b>Chosen regions</b> (type acronyms, or tick them in "
            "<b>Choose ▾</b>). Each side is straight in longitude and latitude, as the "
            "regions are defined, so it curves on other projections. The color, width, "
            "acronyms and their size are below. They are saved with the plot, and exported "
            "scripts draw them too. The regions' corners come with ESD tools (nothing is "
            "downloaded).",
            "<b>Map inset</b> (Overlays tab): a small map in a corner of the main one. "
            "<b>Locator globe</b> shows the whole Earth turned to where the map looks, "
            "with the map's view outlined, to say where a regional map is. "
            "<b>Zoomed region</b> draws the layers again over a box (<b>West</b>, "
            "<b>East</b>, <b>South</b>, <b>North</b>, or <b>Or a region's box</b>: a "
            "mode of variability's box or an AR6 region's) and outlines the box on the "
            "main map. <b>Corner</b> and <b>Size</b> (a share of the map's shorter side) "
            "place it; <b>X (right)</b> and <b>Y (up)</b> move it from its corner, as a "
            "share of the map's width and height (below 0: left or down). <b>Frame</b> "
            "(a color and a width) is its outline; <b>Shade</b> (a color and an opacity) fills the map's view on "
            "the globe or the region's box on the main map. "
            "<b>The inset's map</b>: <b>Land</b>, <b>Ocean</b>, <b>Coastlines</b>, "
            "<b>Gridlines</b> and <b>Grid labels</b> (left and bottom), each a color with "
            "its width or size. Transparent leaves a part out (gridlines and labels start "
            "so); <b>Reset to default</b> in the color window puts back the map style's "
            "own color, as a new map with Solid land and ocean has it. The inset is "
            "saved with the plot and drawn in saved figures and movies; exported scripts "
            "leave it out.",
            "<b>Cities</b> and <b>Day &amp; night</b> (also on the Overlays tab): "
            "capitals, big cities or cities by name, and the night "
            "side of the Earth at a chosen time, with <b>⚙ Cities</b> and <b>⚙ Day &amp; "
            "night</b> for the details. <b>Draw over</b> says what the night side covers: "
            "<b>None</b> (under every data layer), <b>Shading</b> (the filled and gridded "
            "layers, under contour lines and arrows: the default), <b>Lines</b> (contour "
            "lines too) or <b>Arrows</b> (every layer, and the coastlines). <b>Connect cities</b> draws a line from city to "
            "city in the order they are listed by name, along a <b>Great circle</b> "
            "(switch it off for a straight line); it becomes a Line on the Overlays tab, to restyle or edit.",
            "Throughout the Plot page, a button with a cog and a name (<b>⚙ Label</b>, "
            "<b>⚙ Marks</b>, <b>⚙ Hatching</b> ...) opens the more detailed settings of that "
            "one thing, in a window of its own.")),
        section("7. Working on the map", ul(
            "<b>Drag</b> to rotate the globe (or to pan, on projections that can't rotate). "
            "<b>Shift-drag</b> or right-drag pans. <b>Scroll</b> zooms around the pointer. "
            "<b>Ctrl/⌘-drag</b> zooms to a box. <b>Double-click</b> centres the map there. "
            "Arrow keys nudge, <b>+</b> and <b>−</b> zoom, <b>0</b> resets, <b>C</b> "
            "recentres.",
            "The <b>map tools</b> at the top right of the map: zoom in, zoom out, box zoom, "
            "<b>◎ recenter</b> (a map dragged off to one side back in the middle, the zoom "
            "kept), reset the view, and save the figure. The small arrow folds them away.",
            "Under the pointer, the readouts at the bottom left show latitude and "
            "longitude twice (−180…180 as E/W, and 0…360) and, on the same row, the value "
            "of the top layer there, with its grid index "
            "(<code>[j, i]</code>, or <code>[k]</code> on a mesh). The value is that of "
            "the nearest grid point.",
            "<b>Open projection studio</b> (at the top of the Map tab's Projection card, "
            "beside <b>Load ▾</b>) opens this map, "
            "with its titles and overlays, in Projection Studio: the map with the whole "
            "window. Find the projection and view you want, then <b>Apply to "
            "Plot Studio</b> (or <b>Apply &amp; close</b>) sends the projection, the "
            "view and the map content back; the plot's titles, overlays and layers stay.",
            "<b>Load ▾</b>, next to it, shows one of your <b>saved views</b>, or reads a "
            "<b>projection from a file</b>: a map saved with Projection Studio's "
            "<b>Save map</b>, or the map of a saved plot (.pstudio).",
            "A title or label whose LaTeX can't be read (a misspelled command, say) is "
            "shown as typed, with a note under the map; the rest of the figure still "
            "draws.",
            "<b>A new line</b> in a title, label, legend entry or text on the map: type "
            "<b>\\n</b> where it breaks (Sea surface\\ntemperature). Inside LaTeX "
            "($...$) it is left alone, so \\nu stays the Greek letter.",
            "<b>Symbols</b>, beside the boxes for titles, axis labels, legend entries, the "
            "colorbar's label and text on the map (and in their settings windows): click "
            "a symbol, unit or bit of math (°N, W m⁻², α, ∂T/∂t ...) to put it in the "
            "box last typed in, as LaTeX; a preview shows how the figure will draw it.",
            "<b>Saved views</b>, at the bottom of the Map tab, keeps maps you like between "
            "sessions (shared with Projection Studio): <b>Save current view</b> (give it "
            "a name), then <b>Open a saved view ▾</b> to go back to one, or "
            "<b>Rename</b> at the bottom of that list; <b>Export saved views</b> "
            "writes them all as one Python script. They are kept in Projection Studio's "
            "settings (on a Mac ~/Library/Preferences/com.projectionstudio."
            "ProjectionStudio.plist; on Windows the registry; on Linux "
            "~/.config/ProjectionStudio/ProjectionStudio.conf), under session/pins: hover "
            "over <b>Save current view</b> to see the exact file. Projection Studio's Saved "
            "views page also renames, updates and removes them. <b>Export ▾</b> also has "
            "the map on its own as code.",
            "On the Map tab, Map content's <b>⚙ Line styles</b> (under Rivers) sets the "
            "lines' colors and widths and the lake and country fills; <b>⚙ Background</b> "
            "(under Relief) lists the relief and night-lights images kept on disk and "
            "deletes them; <b>⚙ Detail</b> (under High) sets a detail for each kind of "
            "line. Every card of the Map tab has a <b>Reset</b> "
            "at the top right (asked first; Undo brings it back). Resets carry ↺; removing "
            "and deleting carry the bin. The Gridlines window's <b>Numbers</b>: 20°W or "
            "340°, 20°S or -20°.",
            "Each layer has its own tab. Filled and gridded layers get a colormap, levels "
            "and range, and a colorbar. Contour layers get levels, line color, width, "
            "pattern and labels. Vector layers get the drawing style, fill and edge colors, "
            "edge width, head size, density and a reference arrow. <b>Colors</b>, "
            "<b>Arrows</b> and <b>Reference arrow</b> each have a <b>Reset</b> at the top "
            "right for their own settings. In Reference arrow, <b>Show</b> it and set its "
            "<b>Length</b>; its <b>Label</b>; its <b>Position</b> (or x and y); the arrow's "
            "and text's colors and the text size; and <b>Box behind</b> it, with its "
            "padding, fill, edge and line width.",
            "<b>Source</b> picks the package the colormaps come from, as in Colormap "
            "Studio: matplotlib, seaborn, cmocean, cmcrameri, colorcet or cmasher "
            "(ones not installed are greyed out; hover for the pip command). "
            "Changing the colormap <b>Category</b> switches to that category's first "
            "colormap straight away, unless the current one is in it.")),
        section("8. Levels, range and the colorbar", ul(
            "<b>Auto</b> spans the data. Set <b>Number of levels</b> (rounded to tidy "
            "values) or <b>Spacing</b> (a level every so many units). A spacing that no "
            "longer fits the data (say the units changed on the Pre-process page, and it "
            "would now take thousands of levels, or only one) is set aside and the "
            "automatic levels are used, with a note under it, until it fits again. A "
            "contour layer's levels can go down to 0: <b>No contours</b> (the card's lower "
            "right) draws no lines but the highlighted ones.",
            "<b>Symmetric</b> centres the levels on zero. <b>Extremes</b> picks what sets "
            "the ends: the larger side, the positive side (max), the negative side (min), "
            "or <b>Set value</b>, typed in the box beside it.",
            "<b>Ends of the colorbar</b> (Automatic and Symmetric): <b>Min–max</b> runs the "
            "colorbar from the data's minimum to its maximum; <b>2–98 %</b> and <b>5–95 %</b> "
            "leave out that share of the highest and lowest values (grid points), so a few "
            "extreme values don't stretch it, and the colorbar's arrows take the rest. With "
            "Symmetric they use the size of the values: 5–95 % runs from minus to plus the "
            "95th percentile of |value|, as is usual for anomalies.",
            "<b>Norm</b> (filled and gridded) is matplotlib's norm: Linear, Boundary "
            "(matplotlib's BoundaryNorm: each level band gets an equal step of the "
            "colormap, however wide), Midpoint (two linear ranges: the center value can sit "
            "anywhere on the colormap), Two-slope (with a center value), Log, Symmetric log "
            "(with its linear range) or Power (with γ). With Log, automatic levels are "
            "spaced by orders of magnitude.",
            "<b>Levels used</b> (Levels &amp; range) sums up the levels the layer is drawn "
            "with; <b>Show levels</b> lists them: copy them, edit them there and send the "
            "list to the Manual levels; <b>Use as Manual levels</b>, beside it, makes the "
            "levels drawn now the Manual levels at once (greyed while the range is Manual). "
            "Switching to <b>Spacing</b> starts from a tidy spacing across the range in "
            "use, so the levels change at once. <b>No contours</b> "
            "(contour layers) is highlighted while the number of levels is 0; click it "
            "again for the number there was before.",
            "<b>Levels of</b> (Levels &amp; range, filled, gridded and contour layers): "
            "pick another layer and switch on <b>Copy levels</b> to draw this one with "
            "the same levels, for example contour lines over the filled contours of the same "
            "field. They become this layer's Manual levels, and follow that layer's levels "
            "when they change there (a new range, more levels, another time step); the "
            "button stays highlighted while they do. <b>Box centers</b> keeps the link (the "
            "same numbers, as the middles of the color boxes). Editing this layer's levels, "
            "or a click on the button, lets go; the levels stay as they are. It works "
            "either way round. <b>Take every N level, from level k</b> takes some of them: "
            "every 2 from level 1 draws lines at every second level of the filled layer "
            "under them (its 1st, 3rd, 5th …); from level 2 starts at its second.",
            "<b>Legend</b>: give a layer a <b>Label</b> on its tab (Legend card; a contour "
            "layer's highlighted lines can have their own), and the figure gets a legend "
            "(typing the first label switches it on: Overlays › Legend › <b>Show</b>, off "
            "at first) "
            "with an entry for it: a strip of the colormap for a filled or gridded layer, "
            "the line for contours and line plots, an arrow for vectors. A layer without a "
            "label isn't in it. Where it goes (inside the plot, or outside to the right or "
            "below: leave room for it there, it is kept in a saved figure's tight margins; or "
            "<b>At x, y</b>, its top-left corner as a share of the plot, 0 to 1: x and y "
            "always show where it is now, and typing one puts it there), its title, text "
            "size and color, columns, the frame (on or off), its fill, edge and line "
            "<b>Width</b>, <b>Box width</b> (a share of the plot's width: 100 % for the "
            "plot's width, its entries spread across it; Auto: as wide as they need), "
            "<b>Padding</b> (room inside the box), <b>Between</b> (room between entries), "
            "<b>Key length</b> and <b>Key height</b> (each entry's line, arrow or colormap "
            "strip, in text heights), and opacity: the <b>Overlays</b> tab › Legend (at the "
            "top; Where, x and y first; the frame's fill, edge and width while the frame is "
            "on; a <b>Reset</b> at its top right; the title, Box width, Padding, Between and "
            "the keys' sizes in <b>⚙ Legend</b> at its bottom right, with everything else), or <b>⚙ Legend</b> on a "
            "layer's Legend card (the same settings, in a window). "
            "The Overlays tab's Legend card also has a box for each layer's label, the "
            "same as the one on its tab, and each layer's Legend card a <b>Show</b> button, "
            "the same as the Overlays tab's.",
            "<b>Opacity</b> sits at the end of the Colormap card (filled, gridded) or the "
            "Lines card (contours): it fades what that card draws.",
            "<b>Ticks</b> (Colorbar card) puts the colorbar's ticks exactly where you type "
            "them, like levels (<code>-10, 0, 10</code> or <code>0:5:50</code>), whatever "
            "the colors' range. Type <code>levels</code> (or click <b>Every level</b>) for a "
            "tick and its number at every level, the edge of every box; they follow the "
            "Levels when those change.",
            "<b>Marks</b> (Colorbar card) points the ticks <b>Out</b> (the default), "
            "<b>In</b> or <b>In &amp; out</b>. <b>⚙ Marks</b> by its title sets their length, "
            "width and color; <b>words for numbers</b> such as "
            "<code>0 = dry, 10 = wet</code> (one pair per line or comma); the "
            "<b>angle</b> of the numbers; and <b>minor ticks</b> (off, automatic, or so "
            "many between two ticks) with their own direction, length and width. Minor "
            "ticks stop at the first and last numbered ticks (with ticks at the box "
            "centers, none past the middle of the end boxes); <b>Past the end ticks</b> "
            "lets them run on to the ends of the bar.",
            "<b>Manual</b> opens a box for the levels: <code>-10, -5, 0, 5, 10</code>, or "
            "<code>0:5:50</code> for 0, 5 … 50, or numpy: <code>np.linspace(1, 10, 10)</code>, "
            "<code>np.arange(1, 11, 1)</code>, <code>np.logspace(-2, 2, 5)</code>, "
            "<code>np.arange(-10, 11, 2) * 0.5</code>; they mix, e.g. "
            "<code>-5, np.arange(0, 50, 10), 100</code> (Ticks take the same). Press Enter "
            "to use them. For filled and "
            "gridded layers, choose whether they are the <b>box edges</b> (the boundaries "
            "between colors) or the <b>box centers</b> (the middle of each color, with "
            "ticks there).",
            "<b>Missing data</b> (Colormap card, filled and gridded layers): the color "
            "wherever the layer has no data: missing values, and the parts of the map its "
            "grid doesn't reach at all (the hole round a displaced pole, as in an ocean "
            "model whose grid north pole sits over Greenland, or everything beyond a "
            "regional model's domain). It is painted over the whole map just under the "
            "layer, so it meets the data's edge with no gap, and it hides what lies under "
            "the layer there (land colors, a layer below). For a see-through layer "
            "(opacity below 1) only the missing cells are colored. The dashed square "
            "leaves a gap (the default).",
            "<b>One color</b> (Colormap card, filled and gridded layers): every value in "
            "one color instead of the colormap, and no colorbar. With a model's land-sea "
            "mask, hide the sea on the Pre-process page (e.g. keep only values from 0.5) and "
            "draw the land in grey. Switch it on with <b>Use one color</b> (under One color, no colormap) "
            "(off by default), then pick the color beside it; switching it off brings the "
            "colormap back, and on again the last color.",
            "<b>Outline</b> (Colormap card, filled and gridded layers): a line along the "
            "data's outer edge, between where there is data and where there isn't (missing "
            "or hidden), not round every cell; with the land mask above, it is the model's "
            "own coastline. On a gridded layer it runs round the cells; on a filled layer "
            "along the filled area's edge, through the grid points. Pick its color (the "
            "dashed square: no line) and width. Missing data, Outline and Width share a "
            "row, One color has the next, each with their names above. Unstructured meshes "
            "have no cell sides to follow, so they get no outline.",
            "<b>Grid cells</b> (Colormap card, gridded map layers): <b>Colors</b> (the "
            "usual), <b>Outlined</b> (each cell outlined over its color), <b>Edges</b> "
            "(the outlines alone, no colors and no colorbar: a picture of the grid "
            "itself, the cells without data, such as land on an ocean model's grid, too) "
            "or <b>Dots</b> (a colored dot at each point: stations from a table start as "
            "Dots; <b>Dot shape</b> and <b>Size</b> set them, the edge color and width "
            "draw their rim, Transparent for none). With Dots: <b>Size by</b> <b>This "
            "layer's values</b> (what it draws) or another variable of the file (a "
            "station's record length, its elevation): the dot's "
            "area grows with the value, From and To its smallest and biggest across, a "
            "<b>Key of sizes</b> in the map's lower left corner. <b>Labels</b>: each "
            "station's <b>Names</b> (or the dots' <b>Values</b>) beside it, the biggest "
            "dots first, a label left out where it would cover another. <b>Show only "
            "where</b> another variable is at least (≥) or at most (≤) a value: stations "
            "with 30 years of record, say. With the time-series tool, a click on a station "
            "shows its record, with its name. "
            "<b>Edge color</b> and <b>Edge width</b> set the lines. Round a grid's own pole "
            "(the North Pole of a displaced-pole ocean grid, in Greenland) there are no "
            "cells: the grid's last row circles it, so a hole is left there. On an "
            "unstructured mesh each cell is drawn as itself when its corners are known (a "
            "Grid file on Load Data, or the file's own); otherwise the triangles between "
            "the points are drawn. Zoomed far out, cells smaller than the screen "
            "can show are merged: zoom in (or Detail › Full) to see every one.",
            "<b>Contour labels</b> (a contour layer's Labels card): <b>Lines</b> labels "
            "only the lines at the values you type (empty: all of them); <b>Angle</b>: "
            "<b>Along</b> the line, or <b>Fixed</b> at the angle in the box; <b>Where</b>: "
            "<b>Automatic</b> (matplotlib's places) or <b>By hand</b>: <b>Place on the "
            "map</b>, then click where each label goes (Esc stops); matplotlib's own are "
            "left out unless <b>Keep automatic too</b> is on. <b>Start from automatic</b> "
            "puts one where matplotlib puts each, to keep, move or take away: <b>Remove by "
            "clicking</b> takes the one nearest each click; the list shows them all, to "
            "<b>Remove</b> one or <b>Remove all</b>. The Colorbar window's <b>Place</b> rows move the label and the numbers "
            "further from the bar (<b>Gap</b>) and along it (<b>Along</b>). A Section's "
            "Figure tab › Grid › <b>⚙ Ticks</b>: which way the marks point, their size, "
            "ticks on the top and right too, minor ticks and grid lines on them. "
            "<b>Grid lines</b> on each axis: <b>Every</b> so much, counted <b>From</b> a "
            "value, or <b>Or at</b> the values you list (0, 500, 1000). Titles, Axis labels "
            "and Grid each have a <b>Reset</b> at the top right; which way the axes run, "
            "log scales and a stretched vertical axis are in the <b>Axes</b> card.",
            "The deck's red Reset (beside <b>Aspect</b>, in the dark box above the "
            "tabs) names the open tab: <b>Reset Layer 1</b> puts every setting of that "
            "layer back to its default, after asking; <b>Reset map</b>, <b>Reset "
            "overlays</b> and <b>Reset figure</b> do the same for theirs (the gridline labels placed by hand stay, hidden until By hand is "
            "chosen again), and <b>Reset plot</b>, beside the page's name, for every tab "
            "at once: the map, the overlays, the figure and each layer. The data stays "
            "loaded, and Undo brings the settings back.",
            "<b>Pick from screen</b> (in every color picker): click any color on the "
            "screen; its hex code goes in the Color box, ready to <b>Use</b>, and is "
            "copied. A magnified view shows the pixels under the pointer; Esc cancels. On a "
            "Mac, colors outside Plot Studio need the <b>Screen Recording</b> "
            "permission (System Settings › Privacy &amp; Security).",
            "<b>Hatching</b> (filled and gridded layers): switch on <b>Hatch where the data "
            "is…</b>, then pick the rule: <b>Above</b> or <b>Below</b> a value, "
            "<b>Between</b> or <b>Outside</b> two, or <b>Missing</b>. The card itself sets the "
            "pattern (/, \\, ×, +, lines, dots, rings, stars), the color, how close the "
            "lines are (Density) and their width; <b>⚙ Hatching</b> (its lower right corner) "
            "has these too, and a shade under the lines. It is drawn just over the "
            "layer, and saved scripts draw it too. Under it, <b>Hatching color</b> says how "
            "well the hatching shows over the colors it lies on (only the part of the "
            "colormap the rule covers, with the shade under it), for every kind of color "
            "vision: good, limited or poor, as for contour lines. When it is hard to see, "
            "a shaded box says why and offers a color that does better: click it to see "
            "it on the figure, then <b>Apply</b> keeps it and <b>Back</b> puts the old one back. The colormap's check window lists it too.",
            "<b>Hide colormap</b> (beside Hatch where the data is…) draws only the "
            "layer's hatching, with no colors and no colorbar. For significance: load the "
            "p-values as a second layer from the same file, switch it on and hatch it "
            "<b>Below</b> 0.05 over the first layer's colors. A filled or gridded layer of a "
            "variable named like a p-value or t-value (p_value, pval, tvalue, …) gets it "
            "switched on by itself. The same switch is on Load Data (under the plot types, "
            "whose filled and gridded pictures then show hatching) and on Pre-process (in "
            "its header), so the colormap can be off before the layer is ever drawn.",
            "<b>Colors</b>: <b>Discrete</b> gives one flat color per level; "
            "<b>Continuous</b> blends them smoothly.",
            "<b>Outside</b> sets what happens past the first and last level: arrows "
            "at <b>Both</b> ends of the colorbar (the default), only <b>Over</b> the last "
            "level or <b>Under</b> the first, or <b>None</b> (clipped). Beside "
            "it: the colors of those arrows (<b>Under</b>, below the first level, and "
            "<b>Over</b>, above the last), in the drawing as in the colorbar. The dashed "
            "square: automatic, the colormap's own end colors.",
            "<b>Horizontal</b> / <b>Vertical</b> place the colorbar. Click the selected one "
            "again to hide the colorbar, and click either to bring it back. <b>Show</b>, at the "
            "card's top right, does the same: off hides it, on brings it back "
            "(Horizontal).",
            "<b>Width</b>, <b>Height</b> and <b>Pad</b> are percentages of the map; a "
            "negative Pad pulls the colorbar over the map. "
            "<b>Scale</b> enlarges or shrinks the whole colorbar, text included. "
            "<b>Default size</b> resets all four.",
            "<b>Label</b> is the colorbar's title (empty: the variable's name and units). "
            "The box beside the word <b>Label</b> sets the label's size, and the one "
            "beside <b>Ticks</b> the numbers' size (grey: the default, which follows the "
            "Scale). <b>⚙ Label</b>, <b>⚙ Ticks</b> and <b>⚙ Marks</b> all open one "
            "window: on the left the text (size, weight, slant, font and color of the "
            "label and of the numbers), on the right the ticks (the marks' direction, "
            "length, width and color, words for numbers and their angle, minor ticks). "
            "Under the label, <b>Ticks</b> (typed like levels) and <b>Marks</b>: which way "
            "the tick marks point (Out, In, In &amp; out).",
            "Contour lines are not labelled unless you switch <b>Label the lines</b> on. "
            "Then set the labels' size, <b>Bold</b> and <b>Italic</b> (each on or off), "
            "color (the dashed square: each line's own), <b>Decimals</b> (Auto writes each "
            "value as briefly as it can), which levels get one (every level, every other, "
            "...), and <b>Break line under labels</b>. <b>Dashed &lt; 0</b> (next to the "
            "pattern) draws negative levels dashed.",
            "<b>Highlight</b> (contour layers): lines at values of your own, the zero line "
            "say. Type a value and <b>Add line</b>: each line gets a box of its own, as the "
            "Map tab's Marked lines do, with its color, width and pattern, <b>Label</b> "
            "(its value written on it, in the Labels card's font), <b>Break line</b> (a gap "
            "under its label), its label's size (grey: the Labels card's), and "
            "<b>Remove</b>.",
            "<b>Edge of the data</b> (filled, gridded and contour layers): <b>Join</b> "
            "closes the gap where the data's first and last columns meet, <b>Leave "
            "open</b> leaves it there (wherever it falls on the map: the prime meridian "
            "for data on 0 to 360, say; the map's own edge is filled), and <b>Auto</b> joins when the data goes all the way round "
            "the globe. Zoomed in, a view that still takes in every longitude (a pole in "
            "sight) stays joined. On a regular grid the first column is repeated; on a curvilinear "
            "grid a column of cells joins the last column to the first (halo columns that "
            "repeat the first ones, as on NEMO's ORCA grids, are left out first, and "
            "longitudes that jump from 360 to 0 inside a row are made continuous, like "
            "pop_add_cyclic for POP); on an unstructured "
            "mesh the points near one edge are copied across before the mesh is "
            "triangulated. Either way the map's own edge is handled too, so no triangle is "
            "drawn across the map.")),
        section("9. Vectors on the Plot page", ul(
            "Arrows have a fill color, an edge color and width (0 for no edge), shaft "
            "width, head width and length, density, and a scale (0 lets matplotlib choose).",
            "Labels can use <code>{unit}</code>: the colorbar label, the axis titles and "
            "the reference arrow's label fill it in with the layer's units as they are "
            "after the Pre-process page (a change to degC shows degC); titles take "
            "<code>{unit}</code> too. The colorbar label also takes <code>{var}</code>, the "
            "variable's name (<code>tas</code>), and <code>{long_name}</code>, its long name "
            "(Near-Surface Air Temperature): <code>{long_name} ({unit})</code>. The reference arrow's label is "
            "<code>{length} {unit}</code> by default: <code>{length}</code> is the Length "
            "box (or the length picked for it).",
            "The <b>reference arrow</b> starts at the top right. Pick another corner, or "
            "choose <b>Custom</b> and type x and y as fractions of the map (0,0 is bottom "
            "left, 1,1 top right). Above 1 or below 0 puts it in a strip of its own above "
            "or below the map; a larger y is always higher, and moving it never moves the "
            "map or its arrows. Its <b>Label</b> defaults to "
            "the length and units, such as “5 m/s”; <code>{value}</code> and "
            "<code>{units}</code> in your own text are filled in.",
            "Data on 0–360° longitudes is wrapped to −180–180° before drawing, so arrows "
            "and barbs show on both halves of the map whatever its centre.",
            "Eastward and northward components are turned into the map's frame (u is "
            "stretched by 1/cos(latitude), then the speed is put back), so arrows, barbs "
            "and streamlines point the right way away from the equator too.",
            "<b>Pivot</b> (Arrows): each arrow starts at, is centred on, or ends at its "
            "grid point. <b>Angles</b>: <i>uv</i> points arrows by their components on the "
            "screen (usual for winds and currents); <i>xy</i> by the map's own "
            "coordinates.",
            "The direction correction can be switched off on the Settings page "
            "(<b>Correct directions</b>).",
            "<b>Streamlines</b> work on every kind of grid: the vectors are regridded onto "
            "a regular grid in the map's coordinates first.")),
        section("10. Saving and plug-ins", ul(
            "<b>Open colormap studio</b> (on a filled or gridded layer's tab) opens "
            "Colormap Studio on that layer's colormap project. Build a colormap there and "
            "click <b>Apply</b> or <b>Apply &amp; go back</b>. Opening it again from the "
            "same layer carries on where you left off. (To make, save and export "
            "colormaps on their own, run Colormap Studio by itself: colormap-studio.)",
            "<b>Data values</b> (Colormap Studio): opened from a layer, the bars and "
            "rulers of the finished colormap show the layer's values, its levels as faint "
            "lines across the bars, as the plot will place them; point anywhere for the "
            "value and percent there, and click a ruler to switch it between values and "
            "percent. The chip in the preview's header says what the values are "
            "(“Values: −10 … 30 Sv · 9 levels”); click it to type a range and "
            "levels, import a color table or clear them. <b>Match levels</b> (beside "
            "Boxes) gives one box per band: 25 levels in the plot, 25 boxes. On "
            "Rebalance, handles snap to the levels (hold Alt/⌥ to place one freely), "
            "the selected handle shows its value (double-click it to type one), and a "
            "right-click on the result bar puts a point, the middle color or the selected "
            "point at the level there. <b>Open ▾ › Import color table</b> reads GMT's .cpt "
            "or “value color” lines: its colors become a colormap at its values (flat "
            "bands go to Discretize, a ramp to Rebalance), and Apply sets the layer's "
            "levels to the table's. A layer's <b>Load colormap</b> reads .cpt files too.",
            "<b>Color vision</b> (Colormap Studio's preview): <b>Seen as</b> shows the "
            "colormap as a red-, green- or blue-blind reader, or a greyscale print, sees "
            "it (the colors you apply and export stay the real ones), and the badge beside "
            "it says whether the colormap is color-blind safe. Click the badge for the "
            "details: the map as each kind of vision sees it, its lightness, and which "
            "colors could be confused.",
            "<b>Color-blind safe colormaps</b>: in the Colormap list each colormap is "
            "marked ✓ safe, ! use with care or ✕ not safe for color-blind readers "
            "(hover a row for why), and <b>Category</b> > <b>Color-blind safe</b> lists only "
            "the safe ones, for any source. Under the colormap, the same badge as Colormap "
            "Studio's says whether the one in use is safe; click it for the Color vision "
            "check (the map as each kind of vision sees it, its lightness, every issue). "
            "When it isn't safe, safe ones of the same kind are offered to switch to with "
            "one click. A colormap is rated the same everywhere: as a smooth colormap (a "
            "categorical one by its own colors); how many levels it is cut into is advice "
            "in the check window, not part of the rating.",
            "<b>Seen as</b> (on a filled or gridded layer's Colormap card, under the "
            "badge) shows the whole figure as a red-, green- or blue-blind reader sees it "
            "(\u201c-weak\u201d: the milder, more common forms), or in greyscale; "
            "<b>Normal vision</b> beside it goes straight back to the real colors. Every "
            "layer's card shows the same setting. A note on the map says so while it is on; "
            "only the screen changes: saved figures, frames and exports keep the real colors.",
            "<b>Swipe compare</b> (the split-frame button on the map's toolbar) opens a "
            "window with two versions of the plot on top of each other and a line to drag "
            "across (or move with ← →): the left side shows on its left, the right side "
            "on its right. Each side is <b>The plot as it is</b> or one layer alone, at a "
            "time step of its own: January against July, one model against another, a "
            "field against its anomaly. It starts with the plot now on the left and half "
            "a year on (in a climatology) or the next step on the right. <b>Same colors on "
            "both sides</b> (on at first) gives the two one color range, so a color means "
            "the same value on each (typed levels already agree). A Section or a line "
            "plot has the same axes on both sides. <b>Swap sides</b> swaps them. Nothing "
            "on the page changes.",
            "<b>Statistics &amp; histogram</b> (at the top of the Levels &amp; range card, "
            "and the histogram button left of + on the map's toolbar) opens the numbers "
            "window for the layer: its numbers, in shaded groups (how many, the range, the "
            "mean and spread, percentiles, the shape), and a histogram of its values (as many "
            "bins as <b>Auto</b> picks, until you set them) with "
            "the bars in the "
            "layer's colors and its levels marked, with how much of the data falls below "
            "the first level and above the last, and where 96% of it lies (2% – 98%): a "
            "guide to choosing levels. Under the histogram, the value, the height and the "
            "bar under the cursor (its range, how many values and the share below). It follows the layer as its levels change.",
            "The histogram's <b>Range</b>: the data's <b>Full range</b> (the default), "
            "between two percentiles (<b>1% – 99%</b>, <b>2% – 98%</b>, <b>5% – 95%</b>), "
            "the <b>Mean ± 1σ, 2σ or 3σ</b> (area-weighted when the histogram is), or "
            "<b>Manual</b>: type the ends in <b>From</b> and <b>To</b> (typing one makes the "
            "range Manual; an empty box is the data's own end). A few far outliers then "
            "no longer squeeze the rest into a couple of bars. Values outside are left out "
            "of the bars (a note says how many); the numbers on the left still count all.",
            "<b>Contour line colors</b>: a contour layer's Lines card rates its line color "
            "over the colormap of each filled or gridded layer shown on the same map, for "
            "every kind of color vision: <b>good</b> (hard to see over 10% of the colormap "
            "or less), <b>limited</b> (up to 30%) or <b>poor</b> (more), where hard to see "
            "is a contrast under 2:1. When another color would do better, <b>Try …</b> "
            "uses it.",
            "<b>Colors drawn with the map</b>: under a layer's colormap badge, and in its "
            "check window, Plot Studio says when the missing-data color looks like part "
            "of the colormap, or when the lines of a contour layer shown on the same map "
            "are hard to see over much of it (contrast under 3:1), for any kind of vision. "
            "This is advice beside the colormap's own rating.",
            "<b>Load colormap</b>, next to it, reads a colormap saved from Colormap "
            "Studio: a project (.json), an exported script (.py), or a plain list of "
            "#RRGGBB colors.",
            "<b>Check before saving</b>: Save figure's right column looks the figure "
            "over as it will print at the width chosen, again a moment after the width, "
            "journal, text size or format change. It lists what to look at, each with a "
            "fix (text too small also offers <b>Use True size</b>): text smaller than 6 pt (a wider width), a colorbar that doesn't say its "
            "units (a label with them), a rainbow colormap such as jet (viridis, or RdBu_r "
            "for data on both sides of zero), colors red-green readers can't follow (a "
            "safe one of the same kind), a legend over the data (outside, to the right), "
            "text cut off at the edge, titles running into each other, colors cut off with "
            "no arrow on the colorbar to say so (arrows at both ends). Two notes: no title "
            "(fine for a paper, where the caption says it), and a caption you edited that "
            "no longer says where the data is from or how to cite ESD tools (write it "
            "again). A checklist at the top shows every check, ✓ when it passed. "
            "<b>Export ▾ › Check the figure…</b> looks it over at any time, in a window of "
            "its own; Settings › Plot page › <b>Check before saving</b> turns it off.",
            "<b>Save figure</b> (top right, or the map tools) opens Projection Studio's "
            "Save figure window: format (PNG, PDF, SVG, JPEG), resolution, width and "
            "background (the map style's, or transparent), with the size it will come "
            "out at. <b>Resolution</b>: 150, 300 or 600 dpi, or <b>Custom</b> for any "
            "from 50 to 2400. <b>Margins</b>: <b>As on screen</b>, or <b>Tight</b>, which "
            "trims the empty space around the figure while keeping titles, gridline labels, "
            "colorbars and reference arrows whole. <b>Journal</b> fills the width with a "
            "journal's column (AMS: 3.2, 5.5 or 6.5 in; Nature: 89, 120 or 183 mm). "
            "<b>Text</b>: <b>Scaled with the figure</b> draws it as on screen and scales it "
            "to the width (text shrinks with it); <b>True size</b> draws it at that width, "
            "so its text prints at its point size and the map takes the room left (a PDF "
            "or SVG then takes the width too). <b>What</b> (when there is a colorbar): the <b>Whole figure</b>, the "
            "figure <b>Without colorbars</b> (the map takes their room), or the "
            "<b>Colorbars only</b>, cut out at the size they have in the figure. <b>Shaded "
            "fields</b> (PDF and SVG, with a filled or gridded layer): <b>Vector</b> keeps "
            "every contour band and grid cell a shape; <b>Image</b> embeds the shading as one "
            "picture at the resolution chosen, while the map, lines, arrows and text stay "
            "vectors (a much smaller file that opens faster). It remembers your choices. "
            "Only the layers shown are saved. The file "
            "looks exactly like the figure on screen, text sizes and lines included: a PNG "
            "or JPEG is the on-screen figure at the width and resolution chosen; a PDF or "
            "SVG is the on-screen figure itself (its size is the window's; it scales "
            "freely). Saved frames work the same way. To change how big the text is "
            "relative to the map, make the window (the map area) smaller or larger.",
            "A <b>Saving …</b> sign stays on the map until the file is written.",
            "<b>Area mean</b> (on its layer's line under the map): the area-weighted mean of the top "
            "filled or gridded layer (else contour lines), so “how much warmer on "
            "average?” has an answer. Each grid point counts by the area of its cell, so "
            "the many small cells near the poles don't outweigh the big ones at the "
            "equator. Over the whole field, or, zoomed in, over the longitudes and "
            "latitudes the view shows (its box, which the line names); missing and masked "
            "points are left out, so a region kept with Pre-process › Mask gives that "
            "region's mean. With significance dots, it also says how much of that area "
            "they cover. Hover over the list for how it is worked out; Settings › Plot page "
            "switches it off.",
            "<b>Time series at a point</b> (the map's tools, the line-chart button): click "
            "the map and a window shows that grid point's whole record, its climatology "
            "(each calendar month's mean over the base period, with the spread of one "
            "standard deviation) and its anomaly, with the step on the map marked and a "
            "sentence on how unusual it is. It uses the top layer with a value there; "
            "<b>Copy as CSV</b> puts the numbers on the clipboard. Esc switches it off.",
            "<b>Time series of a region</b>: with the same tool on, drag a box over the map "
            "instead of clicking (it can cross the date line), or pick a region in the "
            "window: index boxes that are area means (Niño 3.4, Niño 3, Niño 4, Niño 1+2, "
            "ATL3, the AMO's), the land and ocean regions, and the standard regions (the "
            "AR6 reference regions and the CMIP7 domains, each averaged over its own "
            "outline, not its box), or type one (<code>170W-120W, 5S-5N</code>, or an AR6 "
            "acronym: <code>SAS</code>). The window shows the area-weighted mean over "
            "the box of what the map shows, at every step (each grid point counts by the "
            "area of its cell; the Pre-process masks, units, Year by year and anomaly "
            "followed as on the map), its climatology, its anomaly and its trend per decade "
            "(least squares, its significance allowing for year-to-year persistence). The "
            "box stays outlined on the map. <b>Add as a line layer</b> makes the region's "
            "record a layer of its own: a line along time, the same area mean, named after "
            "the region (<i>tas over Niño 3.4</i>). It goes first, so the Plot page shows "
            "it, and the map's layers stay below it (switch the line off to see the map "
            "again). Pick or drag another region in the window and add it too: the lines "
            "share the axes, each in its own color, and the legend names the regions. A "
            "line layer is saved with the plot, and exported scripts write the region "
            "(regular grids). <b>Open in Climate Analysis</b> takes the "
            "layer and the region to Climate Analysis's Time series page, for monthly, "
            "seasonal or annual means, smoothing, saving the series and relating it to "
            "fields. A long record over a big region is read in the file's own pieces and, "
            "from one local NetCDF file, by several processes at once.",
            "In both time-series windows, hover over the record or the anomaly to read "
            "that value, its date and its anomaly under the plots. Tick <b>Click to show on "
            "the map</b> and a click there takes the map to that step (Year by year: that "
            "year); stepping the map by any means marks the step shown in the window. "
            "Click a bar of the years' histogram (Year by year), or a month of the "
            "climatology, for a table of what goes into it (when, value, anomaly, "
            "timestep, highest first); click a row to show that step on the map.",
            "<b>Return periods</b>: under the sentence, both windows say what a "
            "once-in-100-years high is at the point (or over the region), with its likely "
            "range, and how often the map's year comes (\u201cabout once every 12 "
            "years\u201d). <b>Return periods</b> shows how that is estimated: each year's "
            "highest value (or lowest: Highest / Lowest), a generalized extreme value "
            "(GEV) curve fitted to them, and the value for any return period read off it; "
            "the shading is how far the curve could be off. \u201cOnce in 100 years\u201d "
            "is a 1 % chance in any one year. It needs at least 15 years; with fewer than "
            "30, take it as a rough guide.",
            "<b>Caption</b> (a box on the Map tab, after Axis labels; Export ▾ › A caption "
            "for the figure… takes you there) writes what the figure shows in sentences to "
            "paste under it: each layer's variable, file and time, what was done to it "
            "(units, time mean, the anomaly with its base period and weights), what the "
            "significance dots mean, the projection, and the citation. It follows your "
            "changes until you edit it; then it stays as you wrote it (and is saved with the "
            "plot), and <b>Write it again</b> starts afresh. <b>Copy</b> puts it on the "
            "clipboard.",
            "<b>Export ▾ › Alt text for the figure…</b> describes the figure for readers "
            "who can't see it, as journals and universities ask for: what it shows and "
            "when, where it is highest and lowest (\u201cwarmest over Siberia, +6.2 °C\u201d), "
            "the area mean and the dots, and the other layers, in about 250 characters (it "
            "counts them); and a longer description with the places by latitude and "
            "longitude, the ranges, the projection and the data. Places are broad areas "
            "(boxes, not borders): check them. Saved PNG, SVG and PDF figures carry the alt "
            "text in their description.",
            "<b>Export ▾</b> saves the whole plot (Ctrl/⌘+S saves a .pstudio): the layers "
            "(files, variables, timesteps, pre-processing, styles), the map and the figure "
            "settings. First a <b>.pstudio</b> file (the plot, to open again here); then, "
            "under a line, <b>Python scripts</b> and <b>Jupyter notebooks</b> that read "
            "the data and draw the figure, each simple (xarray, matplotlib and Cartopy) "
            "or using ESD tools:",
            "<b>Python script, simple</b>: short and plain, for learning. "
            "<code>main()</code> goes step by step: a figure with a map, each layer read "
            "and drawn with the usual calls (<code>contourf</code>, <code>pcolormesh</code>, "
            "<code>contour</code>, <code>quiver</code>), a colorbar, the titles. The data, "
            "levels and colors are the plot's; the map's details, the colorbar's place and "
            "Cartopy's drawing of curved grids may differ a little. It can't be opened "
            "again in Plot Studio.",
            "<b>Jupyter notebook</b>: the simple script in cells, in the app's order, each "
            "with a sentence on what it does: <b>Load</b> (each layer's file read), "
            "<b>Pre-process</b> (a cell for each step that is on: Averages, Units, Mask, "
            "Anomaly …, in the Pre-process page's words), then <b>Plot</b> (the map, each "
            "layer, the titles; the figure shown after each). Run the cells one at a time "
            "and change them to see what each does.",
            "A <b>Section, Hovmöller or line plot</b>: the simple script (and notebook) "
            "read each layer with xarray, reduced to the plot's axes (the step, the level, "
            "the means), and draw it with matplotlib: its levels and colormap, the colorbar, "
            "the Figure tab's axis labels, log axes, ranges and direction, the titles. Close "
            "to the plot: comments say what is left out (most Pre-process steps, points or "
            "regions picked on the map). <b>Python script, using ESD tools</b> draws the "
            "exact plot.",
            # (The advanced script is set aside for 1.0.0: core/features.py.)
            *(["<b>Python script, advanced</b>: an exact copy of the plot (levels, "
               "colormaps, colorbar and title positions written out as used here, and Plot "
               "Studio's own drawing of curved and irregular grids). <code>main()</code> "
               "comes first, then only the helpers this plot needs; the plot's settings are "
               "kept at the end, so <b>Load</b> opens the script again."]
              if _features.advanced_script_enabled() else []),
            "<b>Python script, using ESD tools</b> (and its <b>Jupyter notebook</b>): the "
            "same exact plot as a few calls to ESD tools itself: "
            "<code>import esdtools as ESD</code>, then <code>ESD.map(…)</code> (the Map "
            "tab), <code>ESD.layer(…)</code> for each layer (Load Data, Pre-process, the "
            "layer's tab) and <code>ESD.plot(…)</code> (titles, colorbars, legend, "
            "overlays), each with only what differs from the defaults. Short, and drawn by "
            "the app's own code; it needs ESD tools to run (installed, or the folder it was "
            "saved from). <b>Load</b> opens it again.",
            "A result sent from <b>Climate Analysis</b> arrives as a <b>temporary copy</b>, "
            "which the system may delete. Saving a plot or a script that uses one asks "
            "first: <b>Save data as NetCDF, then plot</b> (or script) saves the data where "
            "you choose and the layers use that file from then on; <b>Save plot only</b> "
            "saves it pointing at the temporary copy (fine for now, but it may stop "
            "finding its data later); <b>Cancel</b> saves nothing.",
            "<b>Load ▾</b> (Plot page; <b>Load plot ▾</b> on Load Data; Ctrl/⌘+Shift+O "
            "for a plot file) › <b>A plot file…</b> reads a .pstudio or a script using "
            "ESD tools back; from a script it reads the "
            "settings block at its end, not later edits to the code. Data files are found again if the folder "
            "moves with the .pstudio. <code>python main.py figure1.pstudio</code> opens one "
            "directly, and so does <code>python main.py figure1.py</code> (a script "
            "using ESD tools). A window says what is being restored while a plot "
            "loads.",
            "<b>Start from an example</b> (Load ▾ › <b>An example…</b>): the example "
            "plots as pictures, by theme (atmosphere, ocean, sections, tables, map "
            "backgrounds …), each with what it is. Type in <b>Search</b> to narrow them "
            "(a word from a title, a theme or a file). Double-click one, or choose it and "
            "<b>Open example</b>: it loads as a saved plot does, and is then yours to "
            "change; the example itself is never written to. An example whose data files "
            "aren't there says so and can't be opened. The first time, the pictures are "
            "drawn one by one (they are kept, so after that the gallery opens at once). "
            "<b>Choose folder…</b> uses the examples in another folder (one with plots/ "
            "and data/ inside).",
            "<b>A script or notebook made elsewhere</b> (your own, or a course's): Load "
            "reads it, without running it, for the plot it makes: the files and "
            "variables it opens, the time, level and average it picks, how each is drawn "
            "(contourf, pcolormesh, contour, quiver, or xarray's .plot) with its colormap "
            "and levels, the map's projection and extent, coastlines, borders, gridlines, "
            "the colorbar and the titles. A window lists what will be built and what was "
            "left out (with its line); <b>Build the plot</b> makes it, as layers you can "
            "change. Loops, functions and arithmetic on the data are listed, not "
            "followed.",
            "<b>Undo</b> and <b>Redo</b> (Ctrl/⌘+Z, Ctrl/⌘+Shift+Z) step through what you "
            "changed on the Plot page: layer styles, which layers are shown, the map and "
            "the figure settings. Changes made within about half a second (typing, "
            "dragging) are one step. Going to another set of layers starts afresh. Undo "
            "says what it will undo (<i>Undo Opacity</i>; hover for the whole step), and "
            "<b>▾</b> beside it lists the last steps by name: pick one to undo back to "
            "before it, several steps at once.",
            "<b>Back to layers</b> (the colored button at the end) returns to Load Data.",
            "<b>Ctrl/⌘+Q</b> quits, after asking, from any window or Studio; so it does in "
            "Climate Analysis, Colormap Studio, Projection Studio and Theme Builder.")),
        section("11. Stepping through time", ul(
            "The <b>time bar</b> under the map (shown when a layer has a time axis): "
            "<b>◀ ▶</b> one step, <b>⏪ ⏩</b> the <b>Step size</b>, <b>⏮ ⏭</b> the first and "
            "last step, or type a step. <b>Play</b> shows the steps as a movie at the chosen "
            "speed (by the step size each frame); each frame waits for the one before to be "
            "read and drawn. <b>Loop</b> starts again at the end, playing or stepping by "
            "hand (and ◀ at the first step goes to the last). The ⚙ beside <b>Save "
            "frames</b> sets where and how frames are saved.",
            "<b>Layers line up by their dates</b> (Settings, <b>Line up time</b>). The layer "
            "with the shortest time step sets the pace (the time bar counts its steps). "
            "<b>Hold</b> (the default): every other layer shows its latest step at or "
            "before that time, so a 6-hourly field stays for two 3-hourly steps; what you "
            "see is always real data. <b>Interpolate</b>: in between, a blend of its two "
            "steps around that time (linear in time), noted under the map; smooth for "
            "temperature or pressure, but it can smear moving features and accumulated "
            "fields such as precipitation. <b>Step by step</b>: every layer moves by the "
            "same number of steps, whatever the dates (also used when a layer's times "
            "can't be read as dates). You can go as far as every moving layer has data. "
            "Layers without a time axis stay. The Load Data page follows the new steps. "
            "ⓘ lists what happens to each of your layers.",
            "Each step is <b>read and pre-processed as set</b> on the Pre-process page: "
            "units, scale and offset, value cutoffs, and zonal / meridional / global "
            "anomalies from that step's own field; an anomaly from the time mean uses the "
            "mean over all steps (the same for every step). A mask variable with "
            "<b>Sync</b> on and a time axis as long as the layer's takes each new step; "
            "otherwise it stays at its own chosen step.",
            "<b>Hold colors</b> (on by default) keeps the color range of the step you "
            "started from, so a color means the same value in every frame. Switch it off "
            "and on to take the range of the step shown. Layers with a Manual range keep "
            "theirs. A held range is let go when the layer's data changes other than by "
            "stepping (its units, anomaly or other pre-processing, its variable or level), "
            "so the colors always follow what is plotted.",
            "Arrows: <b>Lock across time steps</b> (beside Scale in a vector layer's Arrows card) "
            "keeps the arrow scale and the reference arrow's length of the step shown when "
            "it was switched on, so an arrow of a given length means the same speed in every "
            "step; the other arrows scale with it. A Scale or Length typed in is kept as "
            "typed. Movies use the locked lengths too.",
            "<b>Save frames</b> saves every frame you step to or play as a figure, named "
            "after it (e.g. <code>tas_1995-06-15T12-00_step015.png</code>); ⚙ sets the "
            "folder, the name pattern ({var}, {date}, {time}, {step}, {layer}, {n}), format, "
            "size, and the look as Save figure has it: background, margins, what is saved "
            "(with or without colorbars) and, in a PDF or SVG, the shaded fields as vectors "
            "or one image.",
            "Titles can show the step: put <code>{date}</code>, <code>{time}</code>, "
            "<code>{date} ({time})</code>, <code>{step}</code> or <code>{var}</code> in a "
            "title (Map tab, Titles), or use the <b>Insert</b> buttons.",
            "Titles can also show when the figure was made, from the computer's clock: "
            "<code>{now}</code> (2026-12-21 15:42), <code>{date_now}</code>, "
            "<code>{time_now}</code>, <code>{today}</code> (21 December 2026), "
            "<code>{year_now}</code> and <code>{now_utc}</code>. Any of them takes a format "
            "of its own after a colon, in Python's strftime codes: "
            "<code>{now:%d %b %Y, %H:%M}</code> gives 21 Dec 2026, 15:42. They work in "
            "saved figures' and frames' names too.",
            "Shortcuts: <b>Ctrl/⌘+← →</b> one step, <b>Ctrl/⌘+Shift+← →</b> the step size, "
            "<b>Ctrl/⌘+P</b> play or pause.")),
        # (Exercises are set aside for 1.0.0: core/features.py.)
        *([section("11d. Exercises", ul(
            "The sidebar's <b>Exercise</b> button (a section of its own) opens an exercise "
            "file (<i>.exercise</i>) in a window beside your work: its steps, in order, "
            "which can't be changed. Move it aside or close it; the button opens it again.",
            "<b>Show a hint</b> gives a step's next hint. Hints are counted: the window says "
            "how many you have used, of how many the exercise allows. Closing the exercise "
            "(or Plot Studio) doesn't give them back.",
            "Switch on <b>Done</b> on a step when you have finished it (for yourself: it "
            "isn't checked). <b>My notes</b> under a step, and the <b>My notes</b> box at the end, "
            "are yours to write in; they are kept with your plot and on this computer.",
            "<b>Submit</b> saves your plot (as Save plot does), with the exercise, the hints "
            "you used and your notes kept in it. Opening that plot later brings the exercise "
            "back. Once submitted, <b>Show solution</b> opens the solution's plot in place of "
            "yours (yours is saved).",
            "<b>For instructors</b>, the Exercise button (with no exercise open, or Open "
            "another) also offers <b>Write an exercise</b>, <b>Change an exercise</b> and "
            "<b>Check submissions</b>. Write the steps and their hints (one per line); <b>Use "
            "the plot on screen</b> saves it as the solution, beside the exercise; then tick, "
            "for each step, what grading checks (the layer's variable, colormap, levels, the "
            "map's projection...). <b>Check submissions</b> compares students' plots with the "
            "solution, step by step, with the hints each used. To try an exercise out, "
            "start Plot Studio with <code>python main.py --teacher</code> (or "
            "<code>--testmode</code>): no limit on hints, <b>Start over</b> to hide them "
            "again, the solution before submitting, and nothing kept on the computer.",
            "Hints are written scrambled in the file, so they aren't read at a glance; "
            "anyone determined can still read them, and the solution is a plot like any "
            "other: keep it to yourself for graded work.",
            "More: docs/EXERCISES.md in the code's folder."))] if _features.exercises_enabled() else []),
        section("11b. Multi-panel: several plots in one figure", ul(
            "<b>Being developed:</b> the Multi-panel page, and the Plot page's ＋ Add to "
            "figure and Make a series…, are set aside for now. What follows describes "
            "them as they will be.",
            "On the Plot page, <b>＋ Add to figure</b> keeps the plot as a <b>panel</b>: its "
            "data, step, map, titles and colors as they are (not a picture: it is drawn "
            "again when the figure is made, so text and lines are the same size in every "
            "panel and a PDF stays vector).",
            "The <b>Multi-panel</b> page shows the figure in a large area on the left, drawn "
            "again by itself a moment after each change, and its settings on the right. "
            "The panels: rename one, <b>Remove</b> it or <b>Remove all</b>, or <b>Open on the "
            "Plot page</b> to change it; there, <b>⟳ Update panel (b)</b> puts it back in "
            "its place (same place, letter and name; ✕ next to it stops editing). "
            "The layout: <b>Rows</b> and <b>Columns</b>, which panel goes in each cell, the "
            "figure's <b>Width</b> (a journal's single column, 1.5 or two columns, or any).",
            "Each panel is <b>trimmed</b> of its empty margins, so <b>Spacing</b> ↔ (across) "
            "and ↕ (down) is the space between what the panels draw. The panel "
            "<b>Letters</b>, (a), a or A at their size in points, go <b>Above</b> each "
            "panel's top-left corner, to its <b>Left</b>, or <b>Inside</b> it, close to the "
            "panel; room is kept for them.",
            "<b>Save the figure</b> writes it as PNG, PDF, SVG or JPEG. The panels and the "
            "layout are kept with a saved plot (.pstudio).",
            "<b>Colorbars</b>: <b>Each panel</b> keeps its own, or <b>One, shared</b> puts a "
            "single colorbar <b>Below</b> the figure or <b>At the right</b>. It shows the "
            "colors of the panel chosen in <b>Colors from</b> (the first panel in the grid "
            "by default), and is drawn only when every panel's colormap, levels and scaling "
            "are the same; otherwise the preview says which panels differ and the figure "
            "isn't saved. <b>Use these colors for all</b> gives every panel's first filled "
            "or gridded layer the chosen panel's colors, range and levels.",
            "<b>Grid labels: Outer edges only</b> keeps the gridline labels only on the "
            "figure's outside: a side that faces another panel has none (a side switched "
            "off in the panel's own gridline settings stays off).",
            "<b>Placing panels</b>: pick up a panel (or the shared colorbar) and put it "
            "anywhere; drag its bottom-right corner to make it bigger or smaller (a panel "
            "keeps its shape), or its right or bottom edge to stretch it. With <b>Grid</b> "
            "on, a grid is drawn over the figure (every 5 mm, or as set) and panels snap to "
            "its lines; edges near another panel's snap onto it, so they line up. The "
            "figure keeps its width and is as tall as what is in it. <b>Back to the grid</b> "
            "puts everything back in its cell. Click a panel (or the colorbar) to select it, "
            "then nudge it with the <b>arrow keys</b>: 0.5 mm a press, 5 mm with Shift; "
            "<b>Esc</b> lets go.",
            "The preview draws each panel once, as a picture at the preview's size from "
            "data thinned to it (as the Plot page does), and keeps it: moving, resizing or "
            "nudging panels only places the pictures, so it is quick even for big grids. "
            "Saving draws every panel anew at full quality. <b>Shaded fields as image</b> "
            "(PDF, SVG) puts the filled and gridded layers in as one picture at the "
            "resolution chosen, the rest staying vectors: a much smaller file.",
            "<b>Text and lines: As on the Plot page</b> (the default) draws each panel exactly "
            "as it looks on the Plot page (titles, gridline labels and their gaps, colorbar "
            "text, line widths), then makes it as small as its place in the figure, like a "
            "picture. <b>Real size (points)</b> keeps text at its size in points instead "
            "(the same size in every panel, whatever its size). Panel letters are always "
            "their size in points.",
            "<b>Save project</b> keeps the panels and the layout as a file of their own "
            "(<code>.esdfig</code>); <b>Open project</b> opens one again (the data files are "
            "found again as for a .pstudio: where they were, or relative to the project). "
            "<b>Export as Python script</b> writes a runnable script that reads the data and "
            "draws the whole figure: each panel in a function of its own "
            "(<code>panel_a(fig)</code>, ...) drawing into a matplotlib SubFigure, and "
            "<code>main()</code> laying them out (it comes first; only the helpers the "
            "figure needs follow it). The script carries the project at its end, so "
            "<b>Open project</b> reads it back.")),
        section("11c. Series: many figures from one plot", ul(
            "On the Plot page, <b>Make a series</b> makes many figures from the plot "
            "(the <b>template</b>), each the template with one thing changed: <b>each month</b> "
            "of a monthly climatology (Pre-process, Averages: Monthly climatology), the <b>seasons</b> "
            "DJF, MAM, JJA, SON and the <b>annual</b> mean (within the template's base "
            "period), <b>chosen time steps</b> (From, To, Every), the same variable from "
            "<b>other files</b> (runs, experiments, observations) or <b>levels</b>. What this "
            "plot can't do is listed, with the reason.",
            "Every member takes everything else from the template: colormap, levels, map, "
            "titles, gridlines, arrows. <b>Colors</b>: <b>One range for all</b> (the default: "
            "every member is read once first, so the panels can be compared and one "
            "colorbar serves them all), <b>The template's range</b>, or <b>Each its own</b>. "
            "With arrows, <b>One arrow scale for all</b> keeps the same length for the same "
            "speed. <b>Member's name</b>: in the right, left or centre title (the title's "
            "own words stay, the name after them), beside the panel letter as (a) DJF, or "
            "not shown; titles can also use <code>{member}</code>, <code>{month}</code>, "
            "<code>{mon}</code> and <code>{season}</code>.",
            "<b>Make</b>: a <b>Multi-panel figure</b> (the members as panels in a grid that "
            "fits them: 12 months 3 × 4, the seasons and the annual mean 2 × 3), <b>A file "
            "per member</b> (a folder, file names from <code>{var}</code>, <code>{member}</code>, "
            "<code>{season}</code>, <code>{month}</code>, <code>{series}</code>, PNG, PDF, SVG or "
            "JPEG, each saved as Save figure saves the plot), or <b>Both</b>. A small window "
            "shows the progress, with <b>Cancel</b>.",
            "On the Multi-panel page a series' members are listed together under its name: "
            "<b>Edit template</b> opens the template on the Plot page, where <b>⟳ Update all "
            "(n)</b> makes every member again from it, each in its place (a member opened "
            "and updated on its own is marked, and left as it is); <b>Members</b> adds "
            "members or takes some out; <b>Save each as a file</b> writes a file per "
            "member; <b>Remove series</b> takes them all out. A series is kept with the "
            "figure (.pstudio, .esdfig, the exported script).",
            "<b>And down the rows</b>: a second thing that varies, one row each (seasons × "
            "runs, months × levels; two kinds that both change the time shown can't be "
            "combined). The panels are then the cells of a grid, named “DJF · run2”; titles "
            "can use <code>{row}</code> and <code>{column}</code>, and <b>Member's name: Rows "
            "and columns at the edges</b> puts the columns' names over the top row and the "
            "rows' names in the first column's left title.",
            "<b>Differences</b>: every panel minus a reference, a column (each season minus "
            "the annual mean) or a row (each run minus the observations, season by season). "
            "The reference is shown as it is (<b>Show the reference itself</b>) or left out. "
            "Differences get a diverging colormap centred on zero (or keep the template's "
            "colors) and, with One range for all, a range of their own, the same on both "
            "sides of zero. The reference is read and worked out as the panel is; on another "
            "regular grid it is matched by its nearest point.",
            "A member changed on its own (opened on the Plot page and updated) is marked; "
            "<b>Follow the template again</b> makes it from the template once more, in its "
            "place. A difference opened on the Plot page shows the member itself; ⟳ Update "
            "panel keeps it a difference.",
            "<b>Export as Python script</b> draws a series' members with one function, in a "
            "loop: what differs between them (a time step, a file, a title, levels) is in a "
            "table of values per member. Differences are a loop of their own, each reading "
            "its reference too and subtracting it.")),
        section("11e. Line plot and Markers", ul(
            "A variable with one dimension (a time series, a profile; a table of a time "
            "column and values) can be drawn as a <b>Line plot</b> or as <b>Markers</b>: "
            "Load Data shows both beside Hovmöller when such a variable is chosen (and "
            "switches to Line plot when it can't be a map).",
            "Its look is on the Plot page, in the layer's <b>Line and markers</b> card: "
            "<b>Show</b> a line, markers or both; the line's color, pattern and width; the "
            "marker's shape, size, fill and edge (and the edge's width); opacity. Several "
            "line layers share the axes, with a legend; the axes' ticks and grid are under "
            "Figure › ⚙ Ticks.",
            "<b>Error bars</b> (the card under it): <b>From</b> <b>± error</b> (the line "
            "± another variable: an error, a standard deviation) or <b>Low, high</b> (two "
            "variables give the low and high values: a range, percentiles). Names such as "
            "temp_err, temp_sd or temp_lo and temp_hi are picked for you. <b>Show as</b> "
            "a shaded <b>Band</b>, <b>Bars</b> (with caps) or <b>Both</b>; the color (the "
            "line's by default), the band's opacity and the caps' size. They follow the "
            "line's units, and an anomaly moves them with the line. Exported scripts draw "
            "them too.",
            "<b>Trend &amp; y axis</b> (the card under Error bars): <b>Y axis</b> "
            "<b>Right</b> reads the line on a second axis on the right, for a line in other "
            "units or of another size (its title: Figure tab › Axis labels › <b>Right "
            "axis</b>; empty, the line's name and units). <b>Trend</b> <b>Straight line</b> "
            "draws the line that fits the values best (least squares), dashed in the "
            "line's color, over all of it or <b>From</b> a date <b>to</b> another (a "
            "year, 1979; a month, 1979-01; a day; an end counts whole: 2023 is to the end "
            "of 2023). Its slope is said under the card (+0.19 °C per decade) and, with "
            "<b>In the legend</b> on, after the line's name in the legend.",
            "<b>Periods &amp; dates</b> (Figure tab): <b>Shaded periods</b>, one per line, "
            "two dates and a label: 1991-2020 Reference period, 1940 to 1945 War years; "
            "<b>Marked dates</b>, one per line, a date and a label: 1991-06-15 Pinatubo. "
            "Periods are shaded behind the data, dates are dashed lines, each with its "
            "label at the top; their colors are below the boxes. Along an axis that isn't "
            "time, type numbers (-30 to 30 Tropics). A line that can't be read is named "
            "under the boxes and left out; a period outside the data doesn't widen the "
            "axis. Exported scripts draw the trend, the second axis, the periods and the "
            "dates too.",
            "Tables: the times can be dates, years, months (Jan 1100) or seasons "
            "(DJF 1100/01 is taken at its middle month, January 1101); years before 1678 "
            "need cftime (installed with xarray's usual extras). A header with one name "
            "too many and lines with no numbers (a stray } at the end) are taken care "
            "of.")),
        section("12. Movie", ul(
            "Step through a range of steps (<b>From</b>, <b>To</b>, <b>Every</b>) and save "
            "it as an <b>MP4</b> or <b>WebM</b> video or an animated <b>GIF</b>, drawn exactly as on the "
            "Plot page (map, titles, layer settings). Each frame is the figure as it is on "
            "screen, text and lines the same size relative to it, at the <b>Width</b> "
            "chosen (the height follows the map's shape). MP4 and WebM need ffmpeg: "
            "<code>pip install imageio-ffmpeg</code> brings it.",
            "<b>Size for</b>: Slides (16 : 9, 1920 px), Square (1 : 1, 1080 px) or Phone "
            "(9 : 16, 1080 px) draws the movie in that shape and width (text keeps its "
            "size); As on the Plot page keeps the figure's own shape. <b>Keep a GIF "
            "under</b> N MB: a bigger GIF gets smaller frames (down to half the width), then "
            "every other frame left out (the same length in time), until it fits; the page "
            "says what was done. <b>Poster frame</b>: the first, middle or last frame also "
            "saved as a PNG beside the movie (<i>name</i>_poster.png).",
            "<b>Colors</b>: Held (the Plot page's range), Span all frames (the range over "
            "the whole movie; every frame is read twice), or Each frame. The frame's date "
            "can go in the right-hand title. Every frame can also be kept as a PNG.",
            "<b>Keep detail at every N point</b> (on by default) draws each frame with "
            "every N-th grid point: N starts at Detail on Load Data or the Plot page's Show "
            "box (fewer arrows or grid boxes, as on screen), and a number typed here is for "
            "the movie only; off, each frame uses every point. "
            "Arrows keep one scale through the whole movie.",
            "<b>Camera</b>: <b>Still</b> keeps the Plot page's view. <b>Turning globe</b> "
            "turns the map round the Earth: <b>Turns</b> over the movie, <b>As the Earth "
            "turns</b> (eastward, the way the planet spins) or <b>The other way</b>, and "
            "<b>On a globe</b> to show a flat map on an Orthographic globe instead. The "
            "last frame leads back into the first, so a looping GIF never jumps. "
            "<b>Keyframes</b> flies between views: set up a view on the Plot page (pan, "
            "zoom, turn), pick the frame (<b>At frame</b>) and <b>Add the Plot page's view</b>; the "
            "movie moves smoothly from each keyframe to the next (the short way round in "
            "longitude, the zoom at an even pace, starting and stopping "
            "gently if you like) and holds the first and last views before and after. "
            "<b>Show it on the Plot page</b> puts a keyframe's view back; <b>Remove</b> "
            "takes it away. Keyframes need the same projection and are kept until the "
            "app closes (not in the plot file).",
            "<b>Frames</b>: <b>Through the time steps</b> moves through the time steps above while "
            "the camera moves; <b>On this step only</b> makes a movie of a set number of "
            "frames from one step, for a turning globe or a flight over data with no "
            "time.")),
        section("13. Export data", ul(
            "Write the data being plotted to a <b>NetCDF</b> file: the chosen layers after "
            "all of the pre-processing, at the file's full resolution, for this step or a "
            "range of steps.",
            "One variable per layer (two for a vector layer), named after its variable, "
            "with its units after conversion, its long name, source file, level and the "
            "pre-processing done as attributes; the source's times and latitude / "
            "longitude as coordinates (layers on different grids or times get their own).")),
        section("14. Settings", ul(
            "<b>Show tooltips</b> (Session) switches off the notes that appear when the "
            "pointer rests on a button; long ones wrap onto a few lines.",
            "<b>Appearance</b>: the interface theme: a <b>Built-in</b> one, or one of "
            "<b>Yours</b> (made with Theme Builder; <b>Delete…</b> removes one, and "
            "<b>Show folder</b> opens where they are kept, ~/.esdtools/themes). Used "
            "from the next start. <b>Theme Builder</b> (navy) and <b>Restart now</b> "
            "(red) sit at the left under it; Restart now starts Plot Studio again with your plot as it is.",
            "<b>Interface zoom</b> (Appearance) makes every button, menu, text and icon "
            "larger or smaller, 80 % to 200 %: for low vision, or when showing the tool to a "
            "room. <b>Ctrl/⌘ +</b> and <b>Ctrl/⌘ −</b> change it from anywhere, "
            "<b>Ctrl/⌘ 0</b> goes back to 100 %. It is used from the next start: a note at "
            "the bottom of the window offers <b>Restart now</b>, which keeps your plot.",
            "<b>Theme Builder</b> opens a page for making a theme of your own: click any "
            "part of its preview to change its colors; it makes the dark version from the "
            "light one (or the other way round). <b>Apply</b> installs and chooses it; "
            "<b>Apply &amp; restart</b> also restarts, keeping your plot; <b>Apply &amp; go "
            "back</b> returns here.",
            "<b>Private paths</b> (Session, on by default): saved plots, scripts and "
            "notebooks name their data files relative to themselves when the data is in "
            "the same folder or one beside it (data/tas.nc), elsewhere in your home folder "
            "as ~/..., so your user name and folders aren't in the files you share; files "
            "outside your home folder (a shared server's) and web addresses as they are. "
            "Off: full paths.",
            "<b>Problem log</b> (Session, on by default): when something goes wrong, ESD "
            "tools writes what happened to a small log on this computer (never sent "
            "anywhere). <b>About › Report a problem…</b> shows it with the versions, ready "
            "to copy into an e-mail or an issue; your home folder is written as ~.",
            "<b>Studios open</b>: Colormap Studio, Projection Studio and Theme Builder as "
            "pages of this window, or each in a window of its own.",
            "<b>Map</b>: background (Auto, Dark, Light), fill, detail, and the "
            "<b>Figure font</b> used for every text in the figure.",
            "<b>New layers</b>: the starting colormap and vector style.",
            "<b>Scrolling</b>: with <b>Protect controls</b> on, scrolling a panel scrolls "
            "the panel. A dropdown, number box, slider or tab bar only takes the scroll "
            "once it has been clicked, or once the pointer has rested on it for the "
            "<b>Rest delay</b> without the panel scrolling.",
            "<b>Plot page</b>: fold the sidebar automatically, whether saved figures "
            "use every point, and the <b>Figure size</b>: Automatic (fills the page) or "
            "Fixed (a width and height in pixels; the page scrolls if it's smaller). Saved "
            "figures and movies keep its shape.",
            "<b>Cards</b> (Plot page): <b>Open</b> shows every box on the Map, Overlays, "
            "Figure and layer tabs in full. <b>Foldable</b>: click a box's heading to fold "
            "it to one line: its title and a short summary (its Reset and Show buttons "
            "come back when it is opened), and "
            "<b>Fold all</b> (then <b>Unfold all</b>) at the top of each tab. Which boxes are "
            "folded is kept for each kind of tab.",
            "<b>Tidy units</b> (Plot page, on by default) shows units as people write "
            "them: <code>m s-1</code> as m/s, <code>W m-2</code> as W/m², "
            "<code>kg m-2 s-1</code> as kg m⁻² s⁻¹, <code>degC</code> as °C, "
            "<code>degrees_north</code> as °N. Only how they are shown (colorbars, titles' "
            "{units}, the layer list, Load Data); the data, the files and what Pre-process "
            "converts from are not changed, and units it doesn't fully recognise are shown "
            "exactly as written. A colorbar label typed on the Colorbar card is used as "
            "typed (only a {units} in it is filled in tidied).",
            "<b>Read big files in pieces</b> (Speed): with dask installed, a file (or set of "
            "files) of 1 GB or more, and data on the web, is read a few timesteps at a time: "
            "time means then use several cores and never hold the whole record, and a web "
            "server is never asked for more than it gives in one go. For files opened after "
            "the switch.",
            "<b>Speed</b>: <b>Redraw only what changed</b> keeps the map in parts (map "
            "features, each layer, each colorbar), so restyling one layer redraws only that "
            "layer. <b>Finer detail on screen</b>: with Detail at Fit to view, the Plot "
            "page draws about one data point per screen pixel; on a Retina screen this uses "
            "one and a half per device pixel instead (much slower with fine grids; saved "
            "figures aren't affected). <b>Read ahead</b>: while you step through time or "
            "play, the next few steps (up to three, at most about 750 MB) are read in the "
            "background, so they show at once; a read you ask for always goes first. "
            "<b>Timing log</b> writes how long reading, building and drawing each part, "
            "and saving take, to the terminal and to PlotStudio-timing.log in "
            "your home folder (<code>python main.py --timing</code> does the same for one "
            "session).")),
        section("15. From the terminal",
                "<p>Every option is optional. Layers are separated by <b>+</b>, and a layer "
                "without a file uses the previous layer's file.</p>"
                + pre(cli.USAGE) + pre(cli.EPILOG)
                + ul("<code>python main.py --help</code> lists every option.",
                     "<code>python main.py --list FILE</code> prints the variables and exits.",
                     "<code>python main.py --list-projections</code> prints the projection "
                     "and region names.",
                     *(["<code>python main.py --teacher</code> (or <code>--testmode</code>): "
                        "exercises without their limits, to try them out: every hint, as "
                        "often as you like (<b>Start over</b> hides them again), the "
                        "solution before submitting, and nothing kept on the computer."]
                       if _features.exercises_enabled() else []),
                     "<code>python main.py --timing</code> logs how long reading, drawing "
                     "and saving take (also to ~/PlotStudio-timing.log): send it along when "
                     "something feels slow.",
                     "<code>ESDTOOLS_STARTUP=report python main.py</code> prints how "
                     "long the window took to appear (<code>=quit</code>: and quits; add "
                     "<code>-X importtime</code> after <code>python</code> to see what each "
                     "import costs). The pages besides Load Data are made the first time "
                     "you open them, and the data and map libraries load in the background "
                     "once the window is up (<code>ESDTOOLS_NO_WARMUP=1</code> turns "
                     "that off).",
                     "A typo in the options stops in the terminal. Something that depends "
                     "on the data, such as a variable that isn't in the file, still opens "
                     "the window with the rest filled in, and says what was skipped.")),
        section("16. Shortcuts", ul(
            "<b>Ctrl/⌘+O</b>: open a file for the current layer.",
            "<b>Ctrl/⌘+Enter</b>: go to the Plot page.",
            "<b>Ctrl/⌘+B</b>: fold or open the sidebar.",
            "<b>Ctrl/⌘+← →</b>, <b>Ctrl/⌘+Shift+← →</b>, <b>Ctrl/⌘+P</b>: step through "
            "time and play (Plot page).",
            "<b>Ctrl/⌘+Z</b>, <b>Ctrl/⌘+Shift+Z</b>: undo, redo (Plot page).")),
        section("Where the companion tools live", ul(
            "<b>All apps</b>, at the top of the sidebar in Plot Studio and every "
            "Studio (in Theme Builder, the Apps menu): a tile for each app of the project "
            "and what it is for; a click opens it in a window of its own. It runs on its "
            "own too: <code>python -m esdtools.tools.launch apps</code> "
            "(<code>esdtools-apps</code> once installed).",
            "Every tool is a folder of its own under <code>src/esdtools/tools</code>: "
            "the Plot page in <code>plotter</code>, Projection Studio in "
            "<code>projection_studio</code>, Colormap Studio in <code>colormap_studio</code>, "
            "Data Studio (tables and netCDF files looked at and tidied) in "
            "<code>data_studio</code>. "
            "The map engine they draw with is <code>src/esdtools/maps</code>. "
            "<code>ESDTOOLS_COLORMAP_STUDIO</code> can point at another copy of "
            "Colormap Studio.",
            "They all share one look (<code>src/esdtools/ui</code>): the theme chosen "
            "on the Settings page applies to the Studios too.",
            "Each page in the sidebar is a registered tool "
            "(<code>tools/registry.py</code>): a new tool is one file, "
            "<code>tools/&lt;name&gt;_tool.py</code>, that registers its title, icon, "
            "page and, if it has any, what it keeps in a saved plot.")),
    ]
    # The contents after the opening paragraph: every heading, a link to it.
    return parts[0] + contents_html(titles) + "".join(parts[1:])


#: How many columns the contents of the How to take.
CONTENTS_COLUMNS = 3
#: Search matches in the How to: a highlighter's yellow.
FIND_HIGHLIGHT = "#FFE066"


def contents_html(titles, columns: int = CONTENTS_COLUMNS) -> str:
    """The How to's contents: each heading a link to its anchor (s1, s2 ...),
    in `columns` columns read top to bottom, then left to right."""
    e = html.escape
    rows = -(-len(titles) // columns) if titles else 0
    width = 100 // max(1, columns)
    link = (f"color:{T.ACCENT}; text-decoration: none;")
    cells = []
    for r in range(rows):
        row = []
        for c in range(columns):
            i = c * rows + r
            if i < len(titles):
                row.append(f"<td width='{width}%' style='padding: 2px 14px 2px 0;'>"
                           f"<a href='#s{i + 1}' style='{link}'>{e(titles[i])}</a></td>")
            else:
                row.append(f"<td width='{width}%'></td>")
        cells.append("<tr>" + "".join(row) + "</tr>")
    return (f"<a name='contents'></a><h3 style='color:{T.TEXT}; margin: 12px 0 4px 0;'>"
            f"Contents</h3><table width='100%' cellspacing='0' cellpadding='0'>"
            + "".join(cells) + "</table>")


def find_all(document, query: str):
    """Every place `query` is found in the QTextDocument `document` (case
    doesn't matter), as QTextCursors selecting it, in order."""
    if not query:
        return []
    found = []
    cursor = document.find(query, 0)
    while cursor is not None and not cursor.isNull():
        found.append(cursor)
        nxt = document.find(query, cursor)
        if nxt.isNull() or nxt.position() <= cursor.position():
            break
        cursor = nxt
    return found


class HowToPage(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        col = QVBoxLayout(self)
        col.setContentsMargins(16, 12, 18, 12)
        col.setSpacing(10)
        col.addWidget(_header("book", "How to", "Using Plot Studio, in the window and "
                                                "from the terminal"))
        # Search: every match highlighted, the current one brighter; Enter
        # (or ›) goes to the next, Shift+Enter (or ‹) to the one before.
        find = QHBoxLayout()
        find.setSpacing(8)
        self.find_edit = QLineEdit()
        self.find_edit.setFixedHeight(T.CTRL_H)
        self.find_edit.setPlaceholderText("Search the How to (e.g. colorbar, mask, movie)")
        self.find_edit.setToolTip("Every match is highlighted. Enter: the next one; "
                                  "Shift+Enter: the one before.")
        self.find_edit.setClearButtonEnabled(True)
        self.find_edit.textChanged.connect(self._on_query)
        self.find_edit.returnPressed.connect(lambda: self._step(1))
        find.addWidget(self.find_edit, 1)
        self.prev_btn = GhostButton("\u2039")
        self.prev_btn.setToolTip("The match before (Shift+Enter)")
        self.prev_btn.setFixedWidth(40)
        self.prev_btn.clicked.connect(lambda: self._step(-1))
        self.next_btn = GhostButton("\u203A")
        self.next_btn.setToolTip("The next match (Enter)")
        self.next_btn.setFixedWidth(40)
        self.next_btn.clicked.connect(lambda: self._step(1))
        find.addWidget(self.prev_btn)
        find.addWidget(self.next_btn)
        self.find_note = QLabel("")
        self.find_note.setObjectName("Muted")
        self.find_note.setMinimumWidth(110)
        find.addWidget(self.find_note)
        col.addLayout(find)
        try:                                      # Shift+Enter: the match before
            from PySide6.QtGui import QKeySequence, QShortcut
            back = QShortcut(QKeySequence("Shift+Return"), self.find_edit)
            back.setContext(Qt.WidgetShortcut)    # only while typing in the box
            back.activated.connect(lambda: self._step(-1))
        except Exception:                         # noqa: BLE001 - Enter still works
            pass

        card = Card()
        lay = QVBoxLayout(card)
        lay.setContentsMargins(6, 6, 6, 6)
        text = QTextBrowser()
        text.setObjectName("HelpText")
        text.setOpenExternalLinks(True)
        text.setHtml(_how_to_html())
        lay.addWidget(text)
        col.addWidget(card, 1)
        self.text = text
        self._matches = []
        self._at = -1
        self._update_buttons()

    # -- search ----------------------------------------------------------------------
    def _on_query(self, query: str) -> None:
        self._matches = find_all(self.text.document(), query.strip())
        self._at = 0 if self._matches else -1
        self._show()

    def _step(self, delta: int) -> None:
        if not self._matches:
            if self.find_edit.text().strip():
                self._on_query(self.find_edit.text())
            return
        self._at = (self._at + delta) % len(self._matches)
        self._show()

    def _show(self) -> None:
        """Highlight every match, the current one brighter, and scroll to it."""
        from PySide6.QtGui import QColor, QTextCharFormat
        from PySide6.QtWidgets import QTextEdit
        marks = []
        for i, cursor in enumerate(self._matches):
            sel = QTextEdit.ExtraSelection()
            fmt = QTextCharFormat()
            # A highlighter's yellow for every match (readable in either
            # theme), the accent color for the current one.
            fmt.setBackground(QColor(T.ACCENT if i == self._at else FIND_HIGHLIGHT))
            fmt.setForeground(QColor(T.ON_ACCENT if i == self._at else "#1A1A1A"))
            sel.format = fmt
            sel.cursor = cursor
            marks.append(sel)
        self.text.setExtraSelections(marks)
        if self._matches:
            self.text.setTextCursor(self._matches[self._at])
            self.text.ensureCursorVisible()
        query = self.find_edit.text().strip()
        if not query:
            self.find_note.setText("")
        elif self._matches:
            self.find_note.setText(f"{self._at + 1} of {len(self._matches)}")
        else:
            self.find_note.setText("No matches")
        self._update_buttons()

    def _update_buttons(self) -> None:
        many = len(self._matches) > 1
        self.prev_btn.setEnabled(many)
        self.next_btn.setEnabled(many)
