# Projection Studio

An interactive explorer for Cartopy map projections, built with PySide6. Pick a
projection, spin and zoom it with the mouse, style the map, and export a
standalone Python script that redraws exactly what you see.

It is Plot Studio's map on its own: the same map, Map and Overlays tabs and
saved views as Plot Studio's Plot page (both are built on
`src/esdtools/tools/map_workspace`), in a window of its own without the
data. Plot Studio's Map tab has **Open this map in Projection Studio…**,
which starts it on that map, titles and overlays included.

## Install

With conda (recommended, because Cartopy's geospatial libraries come prebuilt):

```bash
conda create -n projstudio -c conda-forge python=3.12 cartopy pyside6 matplotlib
conda activate projstudio
```

Or with pip:

```bash
pip install -r requirements.txt
```

## Run

```bash
projection-studio                  # after pip install -e . in the code's folder
projection-studio figure1.pstudio    # on the map of a Plot Studio plot
python main.py                     # from this folder
python -m esdtools.tools.projection_studio
```

The first map downloads Natural Earth data (coastlines, land, borders), so you
need an internet connection the first time. The High detail setting, country
fills and cities download a little more the first time you use them. Maps are drawn on a background thread, so the window stays usable while
this happens. A "Drawing…" note appears on the map, and a stalled download
gives up after 45 seconds with a message.

**Speed.** Five things keep the map quick:

- **Fast previews:** while you drag, the map is drawn by a fast preview
  renderer instead of Cartopy.
  - Land, ocean and relief come from world images, looked up through one
    vectorized projection of the map's pixels.
  - Coastlines, gridlines and shapes are projected as ready-made point lists.
  - Night shading is worked out per pixel.
  - The full-quality map (drawn by the exported code) replaces the preview as
    soon as you let go. Previews leave out borders, rivers, lakes, country
    fills and cities, and are drawn at standard (not Retina) resolution.
    Previews never download anything; a layer whose data isn't on disk yet is
    left out until it is.
- **Layers:** a full-quality map is drawn as separate see-through layers,
  stacked bottom to top:
  1. background: ocean, land, relief and country fills;
  2. features: lakes, rivers, borders, day and night;
  3. gridlines and their labels;
  4. coastlines;
  5. shapes;
  6. cities;
  7. the map outline.

  The app keeps the layers it has drawn (up to about 400 MB; set
  `PROJSTUDIO_LAYER_CACHE_MB` to change that). Changing an overlay redraws
  only its own layer. For example, turning labels off on a Medium-detail
  relief map redraws just the gridlines, and turning them back on (or
  turning coastlines off) redraws nothing. Changing the projection, the
  view, the window size or the color style redraws all the layers.
- **Parallel drawing:** full-quality maps are drawn in up to three separate
  render processes, in parallel with the previews. The missing layers of a
  map are drawn at the same time, one per process. A slow map never holds up
  the next preview or the window.
  - Until those processes have started (about a second), full maps are drawn
    in the app itself.
  - Each process uses its own memory (a few hundred MB).
  - To choose the number, set `PROJSTUDIO_RENDER_PROCESSES` (for example
    `1`, or `0` to draw everything inside the app).
- **The slow background comes last:** shaded relief, the night lights and a
  High-detail land fill take much longer than everything else. They are drawn
  on their own, in parallel with the rest, and the map appears as soon as the
  rest is ready: sharp coastlines, gridlines, labels, shapes and cities over
  a quick raster stand-in for the background, which is replaced by the real
  one a moment later. The pill on the map says what is still drawing. While
  you drag, only the fast preview renderer is used, so the heavy background
  is never drawn for a view you are about to leave.
- **Only what is on screen:** the relief and night-lights images are cropped
  to the visible longitude/latitude box before anything is drawn, and thinned
  to about what the map can show (roughly a quarter of the map's pixels,
  never more than 1.5 million). Zooming in reads a small part of the image at
  full resolution; zooming out reads a small overview of the whole world.
- **Less repeated work:** projections are built once and reused, and the
  side windows are only refreshed when the map's content changes, not on
  every mouse move.

`python selfcheck.py --speed` prints preview and full-map times for a few
projections on your machine, before and after the fast previews. It also
compares redrawing a whole map with redrawing only the gridline layer, and
the stand-in background with the real one.

**Map size.** The map always leaves room for gridline labels, so it keeps
the same size and place when you turn labels, or gridlines, on or off.
Previews and full-quality maps use the same margins, so the map doesn't jump
when one replaces the other. Saved figures are sized as before.

If the window ever stops responding, look at the terminal. Projection Studio
prints what the interface was busy with after 4 seconds.

On macOS, Qt sometimes prints accessibility warnings such as
`QAccessibleList::child: Invalid index` while a list changes. They are
harmless, and Projection Studio hides them; other Qt messages are still
printed.

To check the tool against your installed Cartopy without opening a window:

```bash
python selfcheck.py          # every projection renders, every export and shape runs, countries, cities and night lights load, layered maps match, figures save
python selfcheck.py --gui    # also checks Qt's layer stacking, starts the window off-screen and saves a screenshot
python selfcheck.py --relief # also checks Medium-detail shaded relief (downloads 84 MB once), how it's stored, and what each detail setting reads
python selfcheck.py --speed  # also times the drag previews and full maps
```

## Using it

The window has a sidebar on the left (**«** or ⌘/Ctrl+B folds it down to its
icons), the map in the middle, and the map's settings on the right:

- **Sidebar:** **Map** and **Saved views** (pages); **Copy code**, **Export
  code…**, **Save figure…** and **Save current view** (buttons that act on
  the map); **Settings**; **How to**, **About** and **How to cite**.
- **Right:** the dark deck picks whose settings show below it. **Map** holds
  the projection and its parameters at the top, then the view and regions,
  what the map is made of (features, background, detail, lines, gridlines),
  titles and axis titles. **Overlays** holds what is drawn on top: markers,
  text, arrows, shapes and tables, cities, and day and night.

(Some of what follows describes the map's features as they were first built:
the controls are the same, now on the Map and Overlays tabs.)

Every session starts with the same plain map: Plate Carrée at low detail, with
solid land and ocean, coastlines, gridlines and labels. Borders, lakes,
rivers, day and night, capitals and cities start off, there are no shapes,
and the style starts on **Auto**, which follows your system's light/dark
appearance. Saved views are kept between sessions.

The map's Settings page sets what a new map starts with (style, background,
detail), shared with Plot Studio.

**Regions** are all in the **Jump to region** menu under View, and they work
with whichever projection you've picked. The **Land / Ocean** switch next to
the menu changes the list between land regions and ocean regions. Land
regions include the continents, Greenland, the Arctic, and Southeast Asia,
which also covers India and southern China. The ocean regions are:

- North, Tropical and South Atlantic
- North, Tropical and South Pacific
- Indian Ocean, Warm Pool, Southern Ocean and Arctic Ocean
- Gulf of Mexico and Caribbean, Mediterranean, Labrador Sea and GIN Seas

The ocean boxes are broad outlines for framing a map, not official basin
limits. Adjust them in `OCEAN_REGIONS` in `maps/projections.py`. For
Greenland data on the common EPSG:3413 grid, choose **North Polar Stereo**, set
the center longitude to −45° and the true-scale latitude to 70°, and then jump
to Greenland.

| On the map | Does |
|---|---|
| Drag | Rotate: moves the center longitude/latitude |
| Shift-drag, or right-/middle-drag | Pan the visible window |
| Scroll | Zoom around the cursor |
| ⌘-drag (Ctrl-drag), or the ⬚ button | Zoom to a box |
| Double-click | Center the map on that point |
| Arrow keys (Shift for fine steps) | Nudge the center |
| `+` / `-` / `0` | Zoom in / zoom out / reset the view |

A row of buttons at the top right of the map does zoom in, zoom out, box
zoom, reset view, and **save figure**. The narrow **›** button at the right end
of the row folds the others away, and **‹** brings them back. The buttons are
always shown when the app starts.

While the pointer is over the map, two readouts sit side by side at the
bottom left and show its position:

- **±180:** longitude from −180° to 180°, for example `25°N  40°W`.
- **0–360:** longitude from 0° to 360° east, for example `25°N  320°E`.

The gesture hint at the bottom right shows when the pointer isn't over the
map. While you hover, it also stays if there's room beside the readouts.

| Anywhere | Does |
|---|---|
| ⌘/Ctrl+Z, ⌘/Ctrl+Shift+Z | Undo / redo |
| ⌘/Ctrl+[ and ⌘/Ctrl+] | Previous / next projection |
| ⌘/Ctrl+S | Save the current view to the Saved views list |
| ⌘/Ctrl+Shift+U | Restore the saved view you last removed |
| ⌘/Ctrl+E | Export code |
| ⌘/Ctrl+Shift+S | Save figure |
| ⌘/Ctrl+Shift+C | Copy a script for the current view |

Projections with a fixed center, such as Rotated Pole, pan when dragged.
Cylindrical and pseudo-cylindrical maps rotate sideways, and a vertical drag
pans them.

**Jump to region** centers the projection on a region and zooms to fit it. For
conic projections, it also moves the standard parallels into the region. If
you switch projections afterward, the new projection is fitted to the same
region.

**Land and ocean colors:** the two swatches under Background set the colors
for the **Solid** background, and **Reset both** (above them) restores the
default land and ocean colors together. Lakes use the ocean color unless you
give them their own fill in **Line styles** (Reset both leaves that alone). The
swatches and Reset are grayed out when the background is Relief or None,
because those don't use them.

**Gridlines & labels:** the **Edit…** button on the Gridlines row (in Map
content) opens a separate window with two columns: placement on the left,
line and label appearance on the right. The row itself summarizes the current
choice, for example "Automatic" or "Every 30°".

- **Placement:** **Automatic** lets Cartopy choose. **Manual** draws only the
  gridlines you pick, and starts from every 30°.
- **Choosing gridlines:** for each direction you can:
  - pick evenly spaced lines from the **Every…** menu. The menu then shows
    your choice (for example "Every 45°"), and goes back to "Every…" once
    you add or remove a line;
  - click the 30° longitude and 15° latitude buttons to add or remove lines;
  - type any positions, such as `23.5S, 0, 23.5N`;
  - click **None** to draw no lines in that direction.
- **Typed positions:** longitudes can be written from 0 to 360 or with E/W,
  and latitudes with N/S.
- **Lines:** color (**Reset** returns the style's color, width and pattern),
  width, and pattern: Solid, Dashed, Dotted or Dash-dot. The style's own
  gridline color is drawn slightly see-through; a color you pick is drawn
  solid, exactly as its swatch shows.
- **Labels:**
  - size in points;
  - Regular or Bold;
  - Upright or Italic;
  - font (Sans, Serif or Mono);
  - color (Reset returns it to the style's color);
  - which sides to label (left, right, top, bottom).
- **Reset all** returns placement, lines and labels to their defaults.
- **Older saved views:** the old Grid spacing setting converts to the matching
  manual gridlines.

**Line styles…** (in the Map content header) opens the **Line styles & fills**
window. Lines are on the left, country fills on the right. Changes show on the
map right away and go into exported code.

- **Lines:** a color and thickness for coastlines, borders, lakes and rivers.
  Default colors follow the map style. **Reset** on a row returns that line to
  its default.
- **Lake fill:** the Lakes row has a **Shore / Fill** switch. On **Fill**, the
  swatch sets the color inside lakes (or **No fill**), and **Reset** returns
  the default: the ocean color with a Solid background, and unfilled
  otherwise. A lake color you pick is used with every background.
- **Country fills:**
  - **All: Land color** leaves countries alone except the ones you color.
    **Atlas colors** gives every country a color, like an old atlas, and
    neighbors never share one (this uses Natural Earth's MAPCOLOR7
    attribute). The atlas colors follow the map style.
  - **Coloring countries:** find a country with the search box (long names,
    short names and three-letter codes all work), then double-click it. To
    give several the same color, Shift- or ⌘/Ctrl-click them and click
    **Color…**.
  - **Colored countries** are shown in bold with their color. **Colored only**
    lists just those. **Clear** removes the color from the selected
    countries, and **Clear all** from every country.
  - **Colors you pick** win over the land color and the atlas colors, and are
    drawn over any background.
  - **The list** comes from Natural Earth 1:50m countries, and is downloaded
    the first time the window opens. The map uses the Detail setting, so a
    few very small countries only show at Medium or High detail.
- **Reset all** resets the lines, the lake fill and the country fills. The
  gridlines are styled in Gridlines & labels.

**Shapes** (Overlays tab, at the top): the card has three drawing tools,
**Rectangle**, **Oval** and **Line**; a **Great-circle edges** switch; **Clear
all**; and **Edit…** for the Shapes window.

- **Rectangle and Oval:** pick one and drag on the map; hold ⇧ for a round
  oval. While you drag, the map shows the shape as it will be drawn, already
  bent by the projection.
- **Line** (and **Polygon**, in the Shapes window): click on the map to add
  points. To finish, double-click, press Enter or right-click; a polygon also
  closes when you click its first corner. ⌫ removes the last point. A line
  needs at least 2 points, a polygon 3.
- **While a tool is on:** right- or middle-drag still pans, **Esc** cancels,
  and the tool switches off once the shape is drawn.
- **Great-circle edges:** one switch for every line and polygon. On, their
  sides follow great circles, the shortest path on the globe. Off, they are
  straight lines in longitude/latitude, like the sides of a rectangle. The
  drawing preview follows the switch. (Views saved with the older
  per-polygon setting open with the switch on.)
- **Clear all** deletes every shape in one step; **Undo** brings them back.
- **Editing corners:** double-click a polygon or a line on the map (or click
  **Drag on map** in the Shapes window) to show its corners as small squares.
  - Drag a corner to move it. The map follows while you drag, and the move is
    one undo step.
  - Double-click an edge to add a corner there.
  - Click a corner to select it, then press ⌫ or Delete to remove it.
  - **Esc**, Enter, or a double-click away from the shape finishes. So does
    picking a drawing tool or the box zoom.
  - Double-clicking a rectangle, oval or circle opens it in the Shapes window
    instead, where its limits can be typed.
  - A double-click on empty map still centers the map, as before, except
    while you are editing corners.
- **Defined on the globe:** every shape is stored in longitude and latitude,
  so it bends with the projection and moves with the map when you rotate it
  or switch projections. Shapes can cross the date line, and a polygon or
  circle drawn around a pole is closed over the pole.
- **The Shapes window:**
  - **Draw:** Rectangle, Oval, Polygon and Line, and the same
    **Great-circle edges** switch.
  - **Add by coordinates:** **Circle (km)** (a true circle on the Earth's
    surface, 1 to 10,000 km), **Typed polygon**, **Typed line** and **Box**.
    New shapes appear in the middle of the map. For polygons and lines, type
    the points as `latitude, longitude`, one per line (N/S/E/W work too, in
    either order, e.g. `55.5N 10E`), then click **Apply**; a line that can't
    be read is named.
  - **The list:** select a shape to edit it. **Hide** keeps a shape but
    leaves it off the map and out of exported code. **Duplicate** and
    **Delete** act on the selected shape; **Delete all** removes every shape.
  - **Selected shape:** its name; its geometry (latitude and longitude limits
    for rectangles, where longitudes run east from the first to the second,
    so 170°E to 170°W crosses the date line; center and half-size in degrees
    for ovals; center and radius for circles; the point list for polygons and
    lines); edge color (or none), width (0 for no edge) and pattern; fill
    color (or none) and opacity. Lines have no fill.
  - **New shapes** look like the last shape in the list.
- **Exported code** includes a small `shape_geometry()` helper and one
  `ax.add_geometries(...)` call per visible shape (a shapely `LineString` for
  lines). Shapes are drawn above coastlines and below cities.

**Cities** (Overlays tab): **Capitals** shows national capitals, **Cities**
shows cities with at least 1 million people, and **By name** shows the
cities you list. They can be combined. **Clear all** (on the card's heading)
switches all three off and empties the name list in one step; Undo brings
them back. **Edit…** opens the Cities window, in three columns:

- **Population:** 500 k, 1 M, 2 M, 5 M or 10 M.
- **By name:** type city names separated by commas or new lines, for example
  `New York, London`.
  - **Show only these** shows just those cities (it switches Capitals and
    Cities off), and **Add to map** shows them as well. Either way it is one
    undo step. **Clear** empties the list.
  - Case and accents don't matter (`sao paulo` finds São Paulo), and a city
    can be found by the part of its name before a comma (`Washington` finds
    Washington, D.C.). `Washington, D.C.` itself is kept as one name.
  - Below the box, the window says how many names were found, lists any that
    weren't, and notes when several places share a name (all of them are
    shown). Names you haven't applied yet are marked as such.
  - Clicking **By name** on the Overlays tab with an empty list opens this
    window instead.
- **Markers:**
  - shape (circle, square, triangle, diamond or star) and size;
  - **Scale by population:** marker area grows with population, so a city of
    4 million is twice as wide as one of 1 million. The size you set is the
    size for 1 million, and markers stay between half and four times that.
    Big markers are drawn first, so small ones stay visible;
  - fill color, edge color (or no edge), edge width, and opacity.
- **Names on the map:** show them beside the markers, with a size and color.
  **Background** can be **None**, **Box** (a rounded box behind each name) or
  **Halo** (an outline around the letters, like most printed maps), with its
  own color (the map style's background by default) and opacity.
- **Reset all** resets the marker and name style. Which cities are shown,
  the name list and the population limit stay.
- **Data:** Natural Earth populated places, downloaded on first use. Low and
  Medium detail use the 1:50m set (about 1,250 places), and High uses the
  1:10m set (about 7,300 places), which finds more cities over the population
  limit.

**Day & night** (Overlays tab): **Show** shades the part of the Earth where it
is night, using Cartopy's `Nightshade`. It starts at the current time, and
the card shows the time the map uses. **Edit…** opens the Day & night window,
which has its own **Show** switch and:

- **Time:** a date (with a calendar) and a time of day, to the minute.
  **Local** means your computer's time zone, and its button shows the offset
  for the chosen date, for example "Local (UTC+2)". **UTC** enters the time
  in UTC. Switching between them changes only how the time is shown, not the
  moment on the map. The app remembers which one you prefer.
- **Steps:** **−1 d**, **−1 h**, **Now**, **+1 h** and **+1 d**.
- **Below the time:** the same moment in the other zone, and where the sun is
  overhead.
- **Shade:** how dark the night side is drawn; 0 draws no shading.
- **Night lights (NASA):** NASA's Earth at Night image (Black Marble 2016) on
  the night side of the map. The image is transparent in daylight, fades in
  through twilight (sun 0.83° to 6° below the horizon), and is fully shown
  once the sun is 6° down. Coastlines, borders, gridlines and cities are drawn
  on top of it. **Lights** sets its opacity; below 1, the map shows through.
- **Image size:** Low and Medium detail use the 3,600 × 1,800 image, which is
  downloaded once. High detail uses the 13,500 × 6,750 image (about 360 MB on
  disk), and a window asks before downloading it. If you choose **Cancel**,
  the smaller image is used; switching the lights or High detail on again asks
  again. How much of either image a map reads follows the **Images…**
  setting, like the relief.
- **Exported code** has the time as a UTC `datetime`, the `Nightshade` call,
  and the same night-lights loader, so the script runs on its own.
- **While dragging:** the shading stays, and the lights come back when you
  let go.

Country fills, lakes, borders, rivers, cities and the night lights are left
out while you drag the map, and come back when you let go. Shapes and the
night shading stay.

**Save figure…** is in the sidebar and among the map buttons. It saves the
map as it looks now.

- **Formats:** PNG, PDF, SVG or JPEG.
- **Resolution:** 150, 300 or 600 dpi, for PNG and JPEG only.
- **Width:** in inches. The height follows the map's shape, the same way the
  exported script sizes it.
- **Background:** the map style's color, or transparent (PNG, PDF and SVG
  only). Transparent clears only the space around the map, so solid land and
  ocean colors are kept. With background None, the inside of the map is
  cleared too.
- **Size:** the dialog shows the exact pixel size before you save, and the
  file matches it.
- **Speed:** saving runs in the background, so the window stays usable. The
  status bar says when the file is written.
- **Remembered:** your last settings and folder.

**Choosing a color:** clicking any color swatch opens the same shade-grid
picker as Colormap Studio.

- **Families:** there are nine color families (eight hues and grayscale), and
  each opens a 5 × 5 block that gets lighter going down and darker going right.
  Click a shade to use it.
- **Other colors:** you can also type a hex code, or open the system picker
  with **More colors…**.
- **Reset to default** (land and ocean only) returns the color to the map
  style.
- **No fill** (land and ocean only): the dashed square after Grayscale leaves
  that area unfilled. With a transparent save, you can see through it.
- **Opening:** the picker opens on the family nearest the current color, and
  outlines that color if it's in the grid.

**Relief background detail** follows the Detail setting (or its own setting
under **Per layer…**):

| Detail | Relief image |
|---|---|
| Low | Cartopy's built-in image (`ax.stock_img()`, 720 × 360) |
| Medium | Natural Earth 1:50m shaded relief (published at 10,800 × 5,400; 84 MB download) |
| High | Natural Earth 1:10m shaded relief (published at 16,200 × 8,100; 183 MB download) |

- **First use:** the Medium and High images download once, into Cartopy's data
  folder. Before downloading, a window shows the size and asks you to confirm.
  If you choose **Cancel**, the relief stays on the low-resolution image, and
  the Detail setting still applies to coastlines and other lines. Choosing the
  detail again asks again. While a download runs, the map shows a note.
- **Kept whole:** each image stays on disk exactly as downloaded, so nothing
  is ever downloaded twice. Medium relief takes about 230 MB, High relief
  about 520 MB, and the large night-lights image about 360 MB, overviews
  included. The **Images…** button beside Background lists what is on disk
  and can delete an image (it downloads again the next time a map needs it).
- **Detail used when drawing:** the same window sets how much of each image a
  map reads. This changes nothing on disk.

  | Setting | Reads | Medium relief |
  |---|---|---|
  | Full | every pixel the map can show | up to 10,800 × 5,400 |
  | Half (default) | half the width and height: a quarter of the pixels | up to 5,400 × 2,700 |
  | Quarter | a quarter of the width and height: a sixteenth | up to 2,700 × 1,350 |

  - **Quality:** Half is hard to tell from Full except when zoomed in a long
    way; Quarter looks noticeably softer up close. Nothing is thrown away, so
    switching back to Full is instant.
  - **Overviews:** smaller copies (a half, a quarter, …) are stored beside
    each image when it is downloaded, down to about 1.5 million pixels, and
    added to images from earlier versions shortly after the app starts. A map
    reads the smallest one that still has the detail it needs, properly
    averaged, instead of skipping pixels of the large image: smoother, and
    less to read from disk.
  - **Why not PNG:** images are stored as uncompressed `.npy` files, so the
    app reads only the part on screen, in a few milliseconds. A PNG would be
    about half as large on disk, but every render process would have to
    unpack the whole image before its first map.
  - **Images from earlier versions:** version 19 stored shrunken copies. They
    are kept and used as they are; only the detail setting changes what maps
    read from them. Deleting one and letting it download again gives you the
    full-size image.
  - **Exported scripts** name the detail when it isn't the default, and carry
    the pixel budget for the map size you exported, so a script draws what
    you saw. Scripts never delete anything.
- **Cropping:** only the visible part of the image is read, thinned to about
  what the map can show (a quarter of the map's pixels, at most 1.5 million).
- **Exported scripts** include the same loader, so they run on their own.

**Detail per layer** (the **Per layer…** button beside Detail) gives each
group of features its own Natural Earth detail, so you can keep sharp
coastlines over a coarser land fill, or the other way around:

| Group | What it covers |
|---|---|
| Lines | Coastlines, borders, rivers and lakes |
| Land & ocean | The land fill and the country fills |
| Relief | The shaded-relief background |

- Each group is **Auto** by default, which follows the Detail setting beside
  the map. **All auto** puts them all back.
- Only the layers of that group are drawn again when you change it: a change
  to Lines redraws the coastlines and the features, not the background.
- The window says what each group is using, and the settings are saved with a
  view and written into exported code.

**Style: Auto** exports the colors in use at the moment you export (dark or
light), and the script's header says which one it used.

**Saved views** keep the views you like between sessions. Click a card to load
it. Click its name to rename it. After changing a loaded view, click **Update**
to save your changes to that card. **Export saved views** writes one script for
all of them, as separate figures or as one figure.

## Exported code

The map in the window is drawn by running the same statements that the exporter
writes. The exported script and the window therefore can't disagree. A script
looks like this:

```python
import matplotlib.pyplot as plt
import cartopy.crs as ccrs
import cartopy.feature as cfeature

# Orthographic  ·  25°N, 40°W
ORTHOGRAPHIC_PROJ = ccrs.Orthographic(central_longitude=-40, central_latitude=25)


def draw_orthographic(ax):
    """Draw the map for: Orthographic  ·  25°N, 40°W"""
    ax.set_facecolor("#18212E")
    ax.add_feature(cfeature.LAND.with_scale("110m"), facecolor="#2E3039", edgecolor="none", zorder=0)
    ...
    ax.coastlines(resolution="110m", color="#B9BECB", linewidth=0.7, zorder=3)
    gl = ax.gridlines(draw_labels=True, ...)
    ax.set_global()


def main():
    fig = plt.figure(figsize=(10, 10.5), facecolor="#17181C")
    ax = fig.add_subplot(1, 1, 1, projection=ORTHOGRAPHIC_PROJ)
    draw_orthographic(ax)
    plt.show()
```

Country fills and cities are exported as a loop over Natural Earth records
(`cartopy.io.shapereader`), and the script imports it (and NumPy, for cities)
only when needed.

A zoomed view is exported as `ax.set_xlim(...)` / `ax.set_ylim(...)`, in the
projection's own coordinates (usually meters). Each `draw_*` function works on
any GeoAxes that uses the matching projection, so you can plot your own data on
top of it.

## Files

This folder holds the app (`app.py`: the window, its sidebar and start-up;
`pages.py`: Saved views, Settings, How to, About, How to cite; `main.py`
starts it from here; `selfcheck.py`). What it is built from is shared with
Plot Studio, in `src/esdtools/`:

| File | Contents |
|---|---|
| `ui/shell.py` | The window with the foldable sidebar |
| `tools/map_workspace/` | The map and its settings: `workspace.py` (deck, tabs, undo, save figure, code), `canvas.py`, `map_panel.py` (Map tab), `overlay_panel.py` (Overlays tab), `views.py` (saved views) |
| `ui/maps/map_canvas.py` | The interactive map: background renderer, layer cache, instant pan/zoom preview, drawing tools, floating controls |
| `maps/projections.py` | Projection catalog, parameters, region fitting, view math (no Qt) |
| `maps/codegen.py` | View state, map styles, the code generator and its layers (no Qt) |
| `ui/maps/controls.py` | The shared controls plus the projection picker |
| `ui/maps/dialogs.py` | Export dialog with a live code preview, the Line styles & fills, Gridlines & labels, Cities, Day & night, Detail and Downloaded images windows, and Save figure |
| `maps/citation.py` | Author, version, and citation text (APA and BibTeX) |
| `maps/figure_export.py` | Saves the current view as PNG, PDF, SVG or JPEG (no Qt) |
| `maps/naturalearth.py` | Natural Earth countries and places: a download-once cache, and the country list |
| `maps/shapes.py` | Map shapes and lines: outlines in longitude/latitude, validation, typed points, and their code |
| `maps/nightlights.py` | Where the sun is, and NASA's night-lights image: download, store, crop and night mask |
| `maps/render_core.py` | Draws a view, or one layer of it, into an image (full quality or preview), on a thread or in a render process (no Qt) |
| `maps/quick_render.py` | The fast drag previews: world rasters and pre-sampled lines, projected in bulk (no Qt) |
| `maps/relief.py` | Downloads, stores (with overviews) and crops the Natural Earth shaded-relief images; the storage helpers shared with the night lights |
| `maps/image_store.py` | How much of the downloaded images maps read, what is on disk, deleting, and the background tidy-up (no Qt) |

To add a projection, add a `ProjSpec` to `_ALL_SPECS` in `maps/projections.py`. If
your Cartopy version doesn't have a projection or one of its arguments, the
catalog leaves it out. To add a region, add its longitude/latitude box to
`REGIONS` in the same file.

## How to cite

**How to cite** (in the sidebar) shows the author, an APA reference and a
BibTeX entry, each with a Copy button. All of these details are defined once, in
`src/esdtools/maps/citation.py`, which takes them from `src/esdtools/app/cp_citation.py`
(ESD tools, 2026, https://doi.org/10.5281/zenodo.25507638).
