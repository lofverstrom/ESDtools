"""
pages.py

Data Studio's How to, About and How to cite.
"""
from __future__ import annotations

from PySide6.QtWidgets import QWidget

from esdtools.core import citation as cite
from esdtools.ui.pages import AboutPage, CitationPage, HtmlHelper, HtmlPage

APP_NAME = "Data Studio"


def how_to_html() -> str:
    h = HtmlHelper()
    s, ul = h.section, h.ul
    return "".join([
        s("What it is for", ul(
            "A look inside a data file before plotting it, and a tidied copy when it needs "
            "one. <b>The original file is never changed</b>: <b>Save as</b> always writes a "
            "new file beside it (its name ends in _tidy unless you choose another).",
            "Open a file with the button at the top of a page, or drop it on the window. A "
            "table opens on <b>Tables</b>, a netCDF file on <b>netCDF</b>; <b>Check</b> "
            "checks the last one opened.")),
        s("Tables", ul(
            "CSV, text (.txt, .tsv, .dat) and Excel files, cell by cell as they are written. "
            "Under each column's name: what Plot Studio takes it for (latitude, longitude, "
            "time, level, names, numbers, text). Double-click a cell to change it; "
            "right-click a column's name to <b>rename</b> it (Plot Studio finds its columns by "
            "name: lat, lon, time or year or date, level, station or name) or delete it.",
            "<b>How Plot Studio reads it</b>: stations (drawn as dots), a grid, or a time "
            "series, with its variables and times; or why it can't be read yet. It is Plot "
            "Studio's own reader, so the two always agree.",
            "<b>Missing values</b>: what stands for no value, found for you: words (NA, n/a, "
            "--) and fill numbers (-999, -9999, 1e20) that sit far outside the rest of their "
            "column (999 among air pressures is left alone). Tick them and <b>Mark as "
            "missing</b>: their cells are emptied, and an empty cell is missing when the "
            "table is read. Missing cells are tinted amber.",
            "<b>Find and replace</b>: in every column or one, part of a cell or the whole "
            "cell, capitals matching or not. <b>Find</b> lights the cells in yellow and "
            "says how many; <b>Next</b> goes from one to the next; <b>Replace all</b> says how "
            "many cells changed.",
            "<b>Dates</b>: a time column's first cells and what they are read as (a year "
            "alone is taken at the middle of the year), and how many can't be read.",
            "<b>Save as</b>: CSV, tab-separated text, Excel, or netCDF as Plot Studio reads "
            "it (stations with their names and times). The # lines at the top of a text "
            "file are kept. Undo and Redo: ⌘/Ctrl+Z and ⌘/Ctrl+Shift+Z.")),
        s("netCDF", ul(
            "On the left, what is in the file: its own attributes, dimensions, coordinates "
            "and variables. Pick one to see its attributes in the middle: double-click a name "
            "or a value to change it (numbers stay numbers; a list is written 1, 2, 3), "
            "<b>Add attribute</b>, <b>Delete attribute</b>. Right-click a variable to rename "
            "or delete it.",
            "<b>Storage</b> (a variable): its <b>type</b> in the file (float32 is half the "
            "size of float64 and keeps about 7 digits; <b>int16, packed</b> is half again, "
            "each value within half a step of its true value, and says how close), its "
            "<b>fill value</b> (the number that means no value), and <b>compression</b> "
            "(netCDF-4 zlib: the same values, a smaller file; level 4 is the usual). "
            "<b>Same for every variable</b> copies the type and compression to all.",
            "<b>CF conventions</b>: what the conventions ask for that the file doesn't have "
            "(units, long_name, standard_name, a calendar, Conventions), and misspellings "
            "(land_ice_thicknes, flag_meaning). <b>Fix</b> is offered only where the fix is "
            "certain; type the others in Attributes.",
            "<b>Size</b>: the data now and after the changes, compression estimated on a "
            "part of each variable.",
            "<b>Save as</b> writes a new file; its history attribute gets a line saying "
            "when, from which file (its name, not its folder) and what was changed. <b>Copy "
            "as code</b> puts the same steps on the clipboard as an xarray script.")),
        s("Subset", ul(
            "A smaller netCDF file cut from one: tick the <b>Variables</b> to keep (their "
            "coordinates and bounds go with them); a <b>Region</b>: the whole file or a "
            "box, picked from the named regions (Niño 3.4 …) or typed "
            "(<code>170W-120W, 5S-5N</code>; it can cross the date line); a span of "
            "<b>Time</b> (From, To, every Nth step); some <b>Levels</b>. The preview shows "
            "the first variable kept, with the box outlined; <b>Save</b> says how big the "
            "data is now and how much is kept.",
            "On a regular grid the box's rows and columns are kept, going east from the "
            "box's west edge; on a curvilinear grid (an ocean model's), the smallest block "
            "of the grid's own rows and columns that holds the box; on a mesh, the cells "
            "inside.",
            "<b>As a table</b>: a point's record (the grid cell nearest a latitude and "
            "longitude) or the region's area mean (each cell by its area), step by step, "
            "saved as CSV, with a line at the top saying where it came from.",
            "<b>Save as</b> writes a new file; its history says what was kept.")),
        s("Join", ul(
            "Several netCDF files (one per year, one per month …) joined along time into "
            "one. <b>Add files…</b> (several at once). They are put in time order; a step in "
            "more than one file is kept once (the first file's); the steps missing between "
            "them are named (<i>Missing: 2001-05 to 2001-06</i>); a file on another grid, "
            "without the first file's variables, or with no time is left out, the reason "
            "beside it. <b>Remove</b> takes the picked files out of the list; <b>Clear</b> "
            "empties it.",
            "With dask installed, the files are joined a piece at a time, whatever their "
            "size; without it, in memory, up to 2 GB.")),
        s("Check", ul(
            "Every variable at once: how many values were read (a sample of a few steps on a "
            "big file), how much is missing, the lowest, highest and mean; and what Plot "
            "Studio's data check finds: fill values left in the data, values the units "
            "don't allow (rain below zero, temperatures in K that look like °C), time steps "
            "that repeat, go backwards or are missing, calendars that can't be read, "
            "coordinates in radians. Where Plot Studio's Pre-process can fix it, it says "
            "where.",
            "<b>Look in Tables</b> or <b>Look in netCDF</b> opens the file there, to tidy "
            "it. <b>Check again</b> reads it again.")),
    ])


def how_to_page() -> QWidget:
    return HtmlPage("book", "How to", f"Using {APP_NAME}", how_to_html())


def about_page() -> QWidget:
    return AboutPage(
        "info", APP_NAME, cite.APP_VERSION,
        "A look inside data files before plotting them: tables (CSV, text, Excel) cell by "
        "cell, with their missing values, find and replace, and how Plot Studio reads them; "
        "netCDF files' attributes, types, fill values and compression, with the CF "
        "conventions' hints; smaller files cut from big ones, and files joined along time; "
        "and a check of every variable. The original file is never "
        "changed: tidied copies are saved beside it. Part of ESD tools.",
        ("pandas", "xarray", "netCDF4", "openpyxl", "PySide6"))


def cite_page() -> QWidget:
    return CitationPage(
        f"{APP_NAME} {cite.APP_VERSION}  ·  {cite.AUTHOR}, {cite.AFFILIATION}",
        cite.part_of(APP_NAME),
        [(cite.APP_NAME, cite.apa(), cite.bibtex())])
