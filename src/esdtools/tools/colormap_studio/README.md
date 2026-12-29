# Colormap Studio

A PySide6 desktop app for building custom matplotlib colormaps six ways
(plus a **How to cite** page — see the end):

- **Splice** — pick a fraction of each of several colormaps and stitch them
  together, with adjustable weights for how much of the final bar each one
  occupies. The weights always add up to 100%: moving one shares the rest
  among the others. The **padlock** beside a weight locks it, so with three
  colormaps you can lock the first at 30% and the other two trade the
  remaining 70% between them; a locked weight (and an unlocked one with no
  other unlocked weight to trade with) is greyed out until you unlock it. **Smooth joins** cross-fades the seams so the transitions stop
  looking like cuts: 0% butts the segments together (the original
  behaviour), higher values ease each join. **Reverse whole colormap**, at
  the right of that row, flips the finished bar end to end — distinct from
  a row's own Reverse, which flips one segment in place. Cards can be
  **dragged by their grip (⠇⠇) to reorder** the colormaps.
- **Rebalance** — start from one colormap and change *where its colors sit*,
  or roll it along itself with **Shift**.
  Splice weights whole colormaps against each other; this does the same thing
  inside one. Put a **point** on a color and drag it, and the colormap either
  side stretches or squeezes to make room. The example it was built for: RdBu
  is red → white → blue with the white at 0.50; drag that white out to 0.70
  and the red half now occupies 70% of the bar, making it **1.40× wider**
  while the blue is **0.60× narrower**. Those multipliers are printed under
  the controls rather than left to be judged by eye.

  There are **two bars**, because a rebalance is a claim about two things at
  once — where a color came from and where it went, and one bar can only ever
  show the second. The upper bar is the colormap **as it ships**, ticked where
  each point was grabbed; the lower one is the **result**, with the handles you
  drag. Both take a click: clicking either bar puts a point on the color you
  clicked. A new point always lands exactly on the current map, so adding one
  changes nothing until you move it — otherwise the bar would jump under the
  cursor at the moment you were aiming at it. For an exact value there are
  **From** and **To** fields, which read `0.3`, `.3`, `30` and `30%` as the
  same position and always write back the fraction.

  Both **ends stay pinned**. This redistributes weight *within* a colormap and
  never crops it — cropping is what the splice tab's range handles already do,
  and a drag that did both would mean two things at once. Points can't cross
  each other either, so the colormap can never fold over and repeat a color.
  Two buttons act on the whole set rather than the selected point, so they sit
  at the far right of the point row, a stretch away from the controls you press
  constantly. **↺ Reset** (reset weights) puts every point back where it was grabbed —
  the spacing returns to normal but the positions you chose stay, so you can
  re-drag them — and greys out when nothing has moved. **⌧ Drop all** (points)
  removes the points as well, clearing the slate in one click; it is live
  whenever a point exists, moved or not, since an unused point is still
  clutter. Both confirm first.

  **Shift** sits above the two bars and does something the points cannot:
  it rolls the colormap along itself. Every color is kept and so is the
  spacing between them — the ramp is simply rotated, so what was at the
  left-hand end ends up that far along — where a point moves one color
  *relative* to the rest. Two different questions, two controls, and they
  compose: the shift picks where the colormap starts, the points decide how
  it is spread. ±100% is a full turn and lands back where it started, so the
  two ends of the slider meet. On a cyclic colormap (twilight, hsv) the
  result is seamless; on anything else the two ends meet somewhere in the
  middle, visibly, which is the point — it is how you put the seam where your
  data wants it. `cu.roll_hex_list` is the implementation and matches
  `np.roll` on the same input, which is how this is usually written by hand.

  **Continuous / Discrete** sits at the right of the Shift row, above the
  bars, with the same levels slider and typed field as the box tabs. Banding is applied to the
  *finished* colormap, so the anchors are untouched and switching back gets
  the rebalance out intact rather than approximately — and the rebalancing is
  what decides how wide each band is in the original colormap's terms, which
  is the interesting part: drag a point and the bands redistribute with it.
  The lower bar draws each band as a flat cell of its own color — nothing is
  blended across a cell's edge — with a faint hairline between cells. The
  band colors are the rebalanced colormap sampled once per band, exactly as
  the export samples it, so moving a handle or the Shift slider still
  changes each cell's color smoothly.

  It is useful on more than diverging maps. `coolwarm`'s lightest color is at
  **0.474**, not at its midpoint — drag it to 0.50 to actually centre it. On a
  sequential map like magma, pulling 0.25 back to 0.10 stops the near-black
  end eating a quarter of the bar.
- **Recolor** — start from one colormap and give it new colors at its start,
  middle and end; it keeps the original's *steps* between them. Each color of
  the original is measured as a step along its arm (from the middle out to an
  end, or from the start to the end): how far it has gone in lightness and in
  colorfulness, in OKLab, and how its hue drifts. The new colormap takes the
  same steps between the new colors, so RdBu with its blues swapped for
  yellows climbs in lightness and colorfulness just as the blues did.
  **Lightness: Like the original** keeps every color's lightness exactly (the
  grey bars stay the same; a yellow as dark as RdBu's navy is brown), **Like my
  colors** stretches the steps to end at exactly the colors picked. A color a
  screen can't show keeps its lightness and hue and loses only colorfulness.
  **Two sides** or **One way** is guessed from the colormap; **Match the other
  side** gives the start the end's lightness and colorfulness in the opposite
  hue; starting from **Nothing** makes a smooth colormap through the three
  colors. The work is in `src/esdtools/core/recolor.py` (no Qt).
- **Discretize and edit** — start from any colormap, split it into N boxes,
  then wreck it: click a box to recolor it, **drag boxes around** to
  resequence the colormap, insert a new box between two others, or delete
  one. **Clear color**, **Delete box** and **Reset colors** stand in red at
  the tools card's right edge, one above another; **🔒 Lock** and
  double-click lock boxes as anchors for Interpolate. Ctrl/Cmd+C and V
  copy and paste the selected boxes' colors. The hex field takes color names too (teal, xkcd:ultramarine), the
  **Color grid…** window has a typed chip of its own, **Colormap colors…**
  offers any colormap cut into chips, and **Interpolate** (just left of
  the Boxes slider) fills every blank between two colors with a blend of them. The **Drag** control above the boxes says what a drag does, because
  both useful answers exist and neither is guessable from the row itself:
  **Move** slides a box to the position you drop it on and shifts the boxes
  it passed along by one, while **Swap** exchanges the two and leaves every
  other box exactly where it is. Move is the default, which is what this tab
  has always done.
  **Add blank** puts an *empty* box at the Start, End, or either side of the
  selection — the same four placements, and the same labels, as the "from
  scratch" tab. Unlike **+ Insert before/after**, which blend with their
  neighbours, a blank takes no color at all: it is a hole you fill with
  something the source colormap never contained, which is how you append a
  green to magma. The new box arrives selected and ringed, so the next color
  you pick lands in it. Leave it empty and the preview *interpolates across*
  it rather than dropping it — a hole positioned 6 boxes along stays 6 boxes
  along, exactly as the scratch tab treats its gaps — and filling it returns
  the preview to being the boxes themselves.

  **Clear** sits next to Drag and says what clearing a box means, because both
  readings are useful and neither is guessable from the button. **To colormap**
  clears your *edit*: the box goes back to the shade the source colormap has at
  that position, leaving no hole — this is the default, and what the tab has
  always done. **To blank** clears the *color*: the box empties, leaving a hole
  at that position while every other box stays exactly as it is. That is how
  you get a color into magma that magma does not contain — select box 3, clear
  it, drop a green in. Backspace follows whichever is armed, the button keeps
  the name **Clear cell** on both tabs, and its tooltip tracks the mode.
  Blanking stops short of leaving fewer than two colors, since a colormap needs
  two to exist.

  **⇄ Reverse** sits in the tab's top-right corner, the same corner it occupies
  on every other tab. It flips the row end to end and **keeps every edit in it** —
  recolors, holes, inserts and reordering all mirror along with the colors, and
  so does the selection. This is not a compromise: box *i* of `magma_r` is box
  *(n-1-i)* of `magma`, so an untouched row reverses byte-for-byte as it always
  did. Press it twice and you are exactly back where you started.

  A box's color can come from the system **color picker** or
  from the same **color grid** the "from scratch" tab uses — that one opens
  on whichever family the box's current color belongs to, so it lands
  somewhere useful. **↺ Reset colors** sits alone on the last row of the tab,
  right-aligned and a long way from the Boxes slider it used to sit beside. It
  puts the whole row back to an even sampling of the selected colormap while keeping
  however many boxes you have — including boxes you added by inserting or
  duplicating, which the Boxes control is re-synced to. It leaves the
  colormap, category and reverse state alone, and it is greyed out when the
  row already matches, so it doubles as a readout of whether you have edited
  anything.
- **From scratch** — drag color chips from a palette onto an empty row of
  boxes, then use **Interpolate** to fill in the blanks between colors
  you've placed — or import a colormap and edit it. Above Interpolate and
  Reverse, one line holds Discretize's **Package / Category / Colormap**
  dropdowns (this project's other tabs are a package of their own) and
  **⬇ Import**; picking one changes nothing until Import samples it into
  however many boxes the row has (14 to start), and colors already placed
  are asked about first.
  Under the import line and **⇄ Reverse** is the same **Drag**
  control as Discretize (**Swap** by default here, so dropping a color onto
  an empty box moves it there; **Move** shifts the boxes between along) and
  the **Boxes** slider and field. Shrinking trims from the end but *stashes*
  what it trims, so dragging down and back up restores the colors to their
  boxes; any other structural edit clears the stash.
  Under the boxes, a tools card as on Discretize: the selected boxes' chip
  with its **hex code** right beside it (copy it, or type a new one — a hex
  code or any color name Matplotlib knows, with suggestions as you type) and
  the label; **Insert ← Before / After →**, which blend with the nearest
  colors either side, and **⧉ Duplicate**; and **Add blank ⇤ Start /
  ← Before / After → / End ⇥**, which place a blank box, selected and ringed
  in white so the next chip click drops straight into it. Picking a color is
  the palette's job. The destructive three sit at the card's right edge, one
  above another, in red, as on Discretize: **Clear color** (empties the
  selection, as right-click and Backspace do), **Delete box** (greyed out
  until a box is selected) and **Reset colors** (every box emptied; it asks
  first).
  **Locks** (both box tabs): double-click a box, or select boxes and press
  **🔒 Lock**, and the box is fully locked — framed in amber with a padlock
  in its corner, it can't be dragged, swapped, moved past, recolored,
  cleared or deleted until you unlock it (**Unlock all** frees every one at
  once). With two or more boxes locked, **Interpolate** blends every
  box between two locked ones from their colors (overwriting what was
  there); boxes outside the locked span are left alone. With fewer than two
  locked it fills blanks as before. Locks travel with their boxes through
  inserts, deletes, drags and Reverse, are saved with the project, and are
  cleared by anything that recolors the whole row.
  **Ctrl/Cmd+C** copies the selected boxes' colors (as hex codes, one per
  line) and **Ctrl/Cmd+V** pastes: one color fills every selected box,
  several fill the boxes from the first selected one on. Hex codes and color
  names both paste; this works on Discretize too.
  At the palette's top, always on screen: **Custom** and **Colormap**, side
  by side and the same width, each lit while its window is open — Custom
  puts any color into the selected boxes (with none selected it does
  nothing); Colormap opens a wide
  window (it stays open) laid out as Discretize — Package / Category /
  Colormap at the left and Reverse at the right, the Boxes slider (2–32, 14
  to start) under them on the right, and the colormap cut into one row of
  boxes with their ruler, drawn like the boxes here — to click or drag onto a
  box; and one button that swaps the
  palettes. Each family's grid steps evenly in lightness from the bottom-left
  (brightest) to the top-right (darkest); a click opens the **vivid** grid
  (red runs coral → crimson → wine), and clicking the same family again — or
  right-clicking any family — shows the **muted** one (brick, rosewood,
  taupe); Plot Studio's color picker does the same. **▸ Quick palette** shows the
  flat light-to-dark grid in place of the shade grids, and then reads
  **◂ Default palette** to swap back. Every grid is centred in the column.
  Under the grid, a **typed chip**: type a hex code or a color name (teal,
  tab:blue, xkcd:ultramarine, or just "light red") and the empty chip beside
  it takes the color on, to click like any other.
  The palette is a button per hue (plus Grayscale); clicking one opens its
  **5×5 tint/shade grid** — pure at the top-left, lighter down each column,
  darker across each row. Grayscale spreads a full white-to-black ramp over
  all 25 cells rather than repeating itself as a tint/shade block, but it is
  laid out to follow those same two gradients: white bottom-left, black
  top-right, so the picker reads the same way whichever family is open.
  Each button wears a *muted* cell from its own grid
  rather than the pure corner color: eight fully saturated chips stacked in
  one narrow column is a lot of glare for what are really labels, and the
  slightly tinted-and-shaded version still reads unmistakably as that
  family. **▸ Quick palette** folds out the flat light-to-dark grid instead.
  Only one of the two palettes is open at a time — opening either folds the
  other — which is what keeps the column inside its height with no
  scrollbar, in every state you can reach.
  Reverse flips the row of boxes end to end — and the colormap with it. It's
  an edit, not a mode: press it twice and you're back where you started.

**Selecting boxes, on both box tabs.** Click a box, then **shift-click**
another, and everything between them is selected; **Shift+Left/Right** and
**Shift+Home/End** do the same from the keyboard. The box you last clicked
*without* Shift is the anchor, and it stays put, so you can keep shift-
clicking to grow, shrink or flip the range from a fixed end — as in a list
or a spreadsheet. A selection is always a **contiguous range**, deliberately:
the row represents a colormap from one end to the other, so "boxes 3 to 7"
is something you can reason about as a gradient while a scattered set is
not. **Escape** clears the selection.

Everything that acts on a box acts on the whole range: Backspace and
**Clear cell** clear them all, a palette chip, **Pick color**, **Color grid**
or a typed hex paints them all, and **Remove box** / **Delete box** take them
all out (stopping at the two-box floor rather than refusing). Dragging a
color is the exception — a drag is aimed at one box, so it lands there. The
readout names the range ("Boxes 3–7 (5 of 12)") and shows the shared hex when
they match; when they don't it shows no hex and says *mixed — type to set
all*, rather than picking one box's color and implying it is the value.

**Keyboard, on both box tabs.** Left and Right walk the selection one box at
a time and stop at the ends rather than wrapping — the row runs from one end
of a colormap to the other, so wrapping would jump across the whole gradient.
Home and End go to the ends. **Backspace** (or Delete) clears the selected
box. What "clear" means differs by tab and that is deliberate: on the scratch
tab the box goes empty, while on the discretize tab a box *can't* be empty —
the row is a colormap, sampled evenly — so it returns to the color the source
colormap has at that position. That is Reset colors for a single box, and the
**Clear cell** button beside Pick color does the same thing, greyed out unless
that particular box carries an edit. Both are `BoxKeysMixin`, so the two tabs
can't drift apart. A focused text field still gets the arrows and Backspace
first, which is what you want while typing a hex code.

Colormaps can come from **matplotlib** (the default, always available), from
optional packages — seaborn, cmocean, cmcrameri, colorcet, cmasher — or from
**This project**, meaning whatever the other tabs are currently building (see
*Using one tab's colormap in another*). The choice is made with the **Source**
dropdown on each splice row and the **Package** dropdown on the discretize and
rebalance tabs. Packages you don't have installed are still
listed, greyed out, with the `pip install …` command in their tooltip.
Categories are matplotlib's own grouping, so that filter switches off for
other packages and their colormaps are listed together.

Every colormap picker (splice rows and the discretize source) is a pair of
dropdowns: a **category filter** (All / Sequential / Diverging / Cyclic /
Qualitative / Miscellaneous, matching matplotlib's own grouping) that
narrows the **colormap dropdown** beside it. The colormap dropdown shows a
gradient swatch next to every name, and the swatches flip when you hit the
**reverse toggle**. Changing category keeps your current colormap selected
whenever the new category still contains it.

Numeric settings are all slider **plus** typed field, kept in lockstep:
splice weights, the discretize box count, and the preview's box count. Type
`62` or `62%`, press Enter, and the slider follows; junk reverts and
out-of-range values clamp, so a field never shows something the app isn't
using. Removing a splice row can be taken back with the **Undo remove**
button next to "Add colormap" (or Ctrl+Z); it holds one step.

On the discretize tab, **+ Insert before** and **+ Insert after** add a box
on either side of the selection, colored halfway to that neighbour. At
either end there is no neighbour to blend with, so the new box copies the
edge color. **⧉ Duplicate** instead inserts an exact copy of the selected
color beside it, which widens that band without disturbing the colors on
either side. However a box arrives, it is ringed in white as the newly
inserted one until the row is regenerated. Boxes can also be **dragged to
reorder** them — a drop moves the box to that slot and shifts the rest,
never copying or losing a color.

The **live preview** dock at the bottom always tracks the tab you are on,
from the moment the window opens, and shows the colormap two ways at once:
as a **continuous** bar and as **N discrete boxes**, where N is set by a
slider and a typed field. The discrete view samples exactly like
`plt.get_cmap(name, N)`,
so it is what a reader would get from the exported colormap at N levels.

The two counts in the dock are different things, and each means one thing
everywhere:

- **Colors N** (continuous) is matplotlib's `N` in
  `LinearSegmentedColormap.from_list(..., N=…)` — how many colors the
  continuous colormap is built from. Whatever the current tab produces are
  the *anchors*; N is how finely they are interpolated between. It defaults
  to **256**, matplotlib's own default, is editable on every tab, and has
  one-click **128** / **256** buttons that light up when the field is
  sitting on them. It is what the continuous export writes, and it stays
  put when you switch tabs. (It used to be editable only on Splice and to
  report the tab's raw color count elsewhere — 10 on Discretize, 265 on
  From scratch — which said nothing useful.)
- **Boxes** (discrete) is how many flat levels the lower bar shows, and
  what the discrete export writes. It samples the tab's own colors
  directly, so the boxes you place on Discretize stay exactly the boxes you
  placed, whatever N is.
 **Colorbars** / **Sample data** switch between the bars and the same data
rendered continuously and at N levels side by side. The preview dock is
shared by all three tabs, so the view you pick follows you across them.

**How to cite** is a fourth page in the sidebar, under its own *About*
heading — citing the tool is not a way to build a colormap, and grouping it
under *Create* would say it was. It carries the author and affiliation, an
APA reference and a BibTeX entry, each with a Copy button and selectable
text: ESD tools (2026), https://doi.org/10.5281/zenodo.25507637. Every
fact lives once, in the constants at the top of `CitationMode`'s section in
`mode_about.py`, so one edit updates both formats. The live preview hides on that
page, since it builds no colormap and would otherwise sit there showing the
last tab's work as though it were current.

## Using one tab's colormap in another

Every tab publishes whatever it is currently building into a small registry
in `cmap_utils`, under a name: **Splice tab**, **Rebalance tab**, **Discretize
tab**, **From scratch tab**. From that point they are colormaps like any
other — `cu.get_cmap` resolves them, so every dropdown, preview swatch,
splice segment and sampler in the app reaches them through exactly the same
path as `viridis`, with no special case anywhere downstream.

That is why there is no "import" button on most of the tabs: the **Source**
dropdown that already picks between matplotlib, cmocean, cmcrameri and the
rest gains one more entry, **This project** — listed *first*, ahead of
matplotlib, since it is the shortest list, the one that changes while you
work, and the one you are most often reaching for once there is anything in
it. The four tab colormaps are
listed under it with their real gradient swatch beside them. Splice a
rebalanced map into a third colormap; discretize what you built from scratch;
rebalance a splice. A tab never offers *itself* — on the tabs that re-sample
their source that would be a feedback loop, and everywhere else a no-op.

The **From scratch** tab is the exception, because it has no colormap picker
at all — its boxes *are* the colormap. It gets an explicit **⬇ Import ▾**
button beside Interpolate, listing the same colormaps (and every package's)
and sampling the chosen one into however many boxes the row currently has.

Import or follow is decided per tab, by whether the tab holds edits that an
update would destroy:

- **Splice** and **Rebalance** re-read when you come back to them. Both are
  derived from their source rather than edited color by color.
- **Discretize** and **From scratch** *import*: the colors land in the boxes
  and are yours. A live link there would mean an edit on another tab silently
  wiping work in this one.

The gradient swatch in every colormap dropdown is 72px wide rather than the
96 it was, and the boxes are wider. "From scratch tab" is now the longest name
in those lists — longer than any matplotlib name — and between a fat swatch
and the dropdown arrow there was only room left for "From sc…".

Swatches for these entries carry the registry's revision in their cache key,
so a stale picture of the splice tab is a different key rather than a stale
hit, and each tab re-reads the list when it comes back into view.


## Make colorbar (removed)

A fifth tab once turned a colormap into a finished colorbar. It was taken out
of the interface, and its code (the tab, its checks and its helpers in
`cmap_utils.py`) has since been removed; git history has it. A project file
saved while the tab existed names `"colorbar"` as the tab it was left on:
`MainWindow.RETIRED_TAB_KEYS` maps that to *From scratch*, so such a file
opens on the nearest tab that exists rather than silently landing on Splice.


## Percent rulers

Every bar in this app runs edge to edge, so a position on one is a fraction of
its width and nothing on screen says what that fraction is. You could see that
a splice seam was "somewhere past the middle", or that a rebalance handle had
moved "a bit left". `widgets.PercentRuler` turns that into 60% and 45%: a
scale labelled every 20% with small ticks every 10%, sitting directly under
the bar it describes.

It aligns by construction rather than by arithmetic — the ruler is the same
width as the widget above it and draws 0% at its left edge and 100% at its
right, so putting it in the same column of the same layout is all there is to
get right. The two box tabs were the one exception: their boxes used to sit
directly in the card's own layout, so the card now holds a column with the
boxes above and the ruler below, sharing one set of margins. `set_inset` is
there for a bar that has padding of its own.

Where they are:

- **the live preview dock**, under both bars, so every tab gets one;
- **Rebalance**, under the source and result tracks — the positions those
  handles are being dragged to are exactly what the ruler names;
- **Discretize** and **From scratch**, under the row of boxes;
- **each splice card**, under its range handles, since that row is where you
  say "take 20% to 60% of this colormap".

**The midpoint** is called out on the two box tabs and on the dock's discrete
bar — the places where the colormap is a row of cells and the middle of it is
a thing you want to find. It is an accent-coloured 50% tick with a caret
pointing back up at the bar, because a coloured tick on its own reads as one
more gradation rather than as *here*. With an odd number of boxes the caret
lands in the middle of the middle box; with an even number it lands on the
join between the two middle ones.

**Seams and points** are drawn as dashed marks on the dock's rulers, from a
`preview_marks()` the visible tab may define. Splice returns the joins between
its cards, which is the one thing about a splice you cannot read off the
result — a well-blended join looks continuous, which is the point of blending
it, and then there is no way to tell where the first colormap stopped.
Rebalance returns its points. Tabs with nothing to add simply do not define
the method.


## Color vision

The live preview can show the colormap as a color-blind reader sees it, and
says whether it is color-blind safe.

- **Seen as** (in the preview's header) repaints both bars and the sample
  data as seen with red-blindness (protan), green-blindness (deutan, the most
  common), blue-blindness (tritan) or greyscale. Only the preview changes:
  the tabs, the project file and every export keep the real colors, and the
  header says so in the warning color while a simulation is showing.
- **The badge** beside it (✓ Color-blind safe, ! Color-blind: use with
  care, ✕ Not color-blind safe) rates the colormap as a smooth colormap
  (see *One colormap, one rating* below); what the N levels of the discrete
  bar add is advice in the check window. A symbol and words
  go with the color, so the badge does not depend on color either. Its
  tooltip lists the first few issues; clicking it opens the check window.
- **The color vision check** window (not modal; it follows the preview) shows
  the map under each kind of vision, rated row by row, and a chart of its
  lightness along the map, with every issue in words below. Clicking an issue
  marks where it is. **Check as** says what the map is for (automatic works
  it out: sequential, diverging, cyclic or rainbow-like; *Categories* checks
  every pair of the levels). **Severity** goes from mild (protanomaly,
  deuteranomaly, ...) to full color blindness, the strictest check and the
  default; it applies to the preview as well. Clicking a row of the picture
  shows the preview that way.

What is checked: neighbouring levels that look the same, stretches of a
smooth map over which the color hardly changes, the two sides of a diverging
map looking alike, categories that can be confused, and lightness that goes
up and down (a rainbow). Greyscale is reported (it matters for printing) but
does not decide the rating. More levels than the tab has colors repeats
colors, in the preview and in a discrete export; that is a note, since it is
true for everyone.

**In every colormap picker** (here and on Plot Studio's Plot page) each
colormap carries a mark at the end of its row, ✓ safe, ! use with care or
✕ not safe, with the reason as the row's tooltip; the rating is the check of
the colormap as a smooth map, or of its own colors for a categorical one (which
also says how many of its first colors are safe together: Dark2 and Set2 are
safe for 3, as ColorBrewer says). **Category > Color-blind safe** narrows any
source to the safe ones; matplotlib's own categories still only apply to
matplotlib. On the Plot page the colormap card carries the same badge as the
preview here, and clicking it opens the same Color vision check window for the
layer's colormap; when it isn't safe, up to three safe ones of the same kind
(sequential, diverging, cyclic; a rainbow gets sequential ones), those looking
most like it first, are offered one click each. The check window lists the same
suggestions. Ratings are worked out once per colormap (`cmap_utils.cvd_rating`),
and for this project's own colormaps again whenever they change.

**One colormap, one rating.** Every rating (the pickers' marks, the badge here,
the Plot page's) comes from one function, `cmap_utils.rating_report`: the
colors as anchors of a smooth colormap interpolated to 256 and checked (a
categorical one: its own colors, every pair), always at full severity. How many
levels the preview or a plot cuts it into is shown in the check window as
advice beside the rating, never folded into it, so the same colors cannot pass
in one place and fail in another. The Plot page checks a colormap from here with
the colors this window checked (the project's) and as it was checked: what
**Check as** says is saved in the project (`"vision": {"kind": ...}`), and a
colormap opened without one is checked as Automatic, so a choice made for one
colormap is never carried over to the next. The window's **Severity** is for
exploring; the badge stays at full severity.

The simulation (Machado et al. 2009), the color difference (CIEDE2000) and
the thresholds are in `esdtools/core/cvd.py`; `vision.py` is the
Studio's side. A simulation models most people with each color blindness
well, but people differ: a warning means "likely a problem" and a pass is not
a guarantee.


## Run it

```bash
pip install -r requirements.txt
python main.py
```

## Files

- `main.py` — app entry point: menu bar, toolbar, sidebar navigation,
  live preview dock (flat colorbar or preview-on-sample-data)
- the mode panels, one file each: `mode_splice.py` (`SpliceMode`),
  `mode_discretize.py` (`DiscretizeMode`), `mode_scratch.py` (`ScratchMode`),
  `mode_rebalance.py` (`RebalanceMode`) and `mode_about.py` (`HowToMode`,
  `CitationMode`); `mode_common.py` holds what they share (the sizes and
  styles, small builders, the `BoxKeysMixin` the two box tabs share).
  `modes.py` gathers all their names, so older imports keep working
- `widgets.py` — reusable custom widgets: `GradientBar`, `DiscreteBar`
  (the same colormap at N levels), `RangeTrack` (dual-handle range
  selector), `ReverseToggle`, `ColorSwatch`, `PaletteChip` (draggable),
  `CmapComboBox` + `cmap_icon` (colormap dropdown with cached gradient
  swatches), `ShadeGridPicker` (per-hue tint/shade grids) and
  `ShadeGridDialog` (the same picker as a modal, so the discretize tab
  offers the identical grid without needing room for it inline),
  `WeightTrack` (a gradient carrying draggable position handles),
  `FractionField` (a 0..1 position entry built on `NumberField`)
  and `ghost_qss` (the one definition of the outlined-button look, shared with
  `mode_common.UI_GHOST_BUTTON`)
- `cmap_utils.py` — pure-logic helpers with no Qt dependency: the registry
  holding this project's own colormaps (`set_studio_colors` / `get_cmap`),
  colormap categorization, sampling, splicing, discretizing, hex interpolation,
  and exporting a matplotlib snippet
- `vision.py` — color vision: the check of what the preview shows
  (`run_check`, no Qt), the "Seen as" dropdown and badge in the preview's
  header (`VisionControls`), and the `VisionCheckDialog` window
- `qt_stub.py` — a null-object stand-in for PySide6, so the tabs can be
  constructed and their handlers driven on a machine with no Qt installed. Not
  a GUI test: it cannot tell you a control is in the right place, only that
  every code path runs. Its `QSlider` is the exception and does remember its
  value — sliders carry real decisions here (splice weights, box counts, the
  rebalance shift) and a slider that forgot made every test through one
  vacuously true
- `test_colormaps.py` — the app's checks: the registry behind *This
  project*, the palette grids, the rebalance tab's banding and shift, the
  percent rulers, and the window itself. Run with `python3 test_colormaps.py`

## Notes / next steps

- **Destructive actions are coloured and confirmed.** Anything that throws
  away work in one click — **Clear all** (scratch), **Reset colors**
  (discretize), **Remove** on a splice card, and **New** on the toolbar —
  wears `UI_DANGER_BUTTON`:
  outlined in `DANGER` at rest so it warns without shouting, filled on hover
  once the pointer is already there, and plain grey when disabled, since a
  greyed-out red button reads as broken rather than unavailable. The colour
  is checked for contrast in `test_round15.py` (5.4:1 on the app background,
  above the 4.5:1 floor) — with the proper sRGB linearisation, because the
  naive "average the channels" version understates dark backgrounds badly
  and will tell you a passing colour fails. Deliberately *not* flagged:
  Delete box, which removes one box rather than a whole colormap or the
  tab's state. If everything destructive-ish is red, red stops meaning
  anything. Splice's Remove is the one red button that *is* undoable, and
  its tooltip says so.
  Each confirm names what it is about to do, with counts ("clear 3 colored
  boxes and remove 1 custom color"), rather than asking "are you sure?".
  They are built by `widgets.confirm()` rather than `QMessageBox.question()`,
  which picks the Question icon — a large glyph that says nothing the title
  doesn't, and, being just another QLabel, one that any stylesheet width rule
  inflates (it had grown to 380px, roughly doubling the dialog). `confirm()`
  asks for `NoIcon` and defaults to **No**, so Enter can't confirm a
  destructive action by reflex.
- **Dialogs get their own, larger type** (`DIALOG_QSS`, 15px text / 14px
  buttons, with a `min-width` so Qt can't shrink-wrap the box around one
  short line). They inherit the app font otherwise, which is sized for dense
  controls and left the one place you have to *read* before committing in
  the smallest text on screen.
- **Never write `QDialog <anything>` in the app stylesheet.** A descendant
  selector reaches *every* widget in *every* dialog, custom ones included,
  and Qt pushes a stylesheet `min-width` down onto the widget's minimum
  size — `setFixedSize` does not save you. `QDialog QLabel { min-width:
  380px }` therefore hit all 25 chips in the color-grid dialog (`PaletteChip`
  is a `QLabel`) and blew it out to ~1950px, five times its natural 232px.
  Rules that set a size are scoped to `QMessageBox`, whose contents are
  known stock widgets, or to an object name (`#dialogButton`); chips pin
  their own min/max; and `ShadeGridDialog.MAX_WIDTH` is a final ceiling.
  `test_round16.py` asserts no open-ended selector carries a `min-width`.
  The same trap caught the message-box icon, which is a `QLabel` as well:
  the 380px floor now names `#qt_msgbox_label` rather than every label in the
  box, and `#qt_msgbox_icon_label` is capped at 48px.
- **A plain `QLabel` reports its full text as its minimum width**, so one
  sentence in a row can put a floor under the whole window. The scratch tab's
  selected-box readout is `QSizePolicy.Ignored` with an explicit
  `READOUT_LABEL_MIN_W`, which keeps the common forms readable and lets the
  long prompt give way instead of forcing the window wider.
- **A combo box's popup needs its swatch size asserted in four places.** The
  gradient previews came out as two-pixel slivers once the dropdown opened,
  while the closed combo looked right — one icon, two entirely separate
  drawing paths. A 96×14 pixmap squeezed into the style's default 16×16 icon
  box scales to 16×2, which is what "almost impossible to see" looks like;
  a merely collapsed row would draw 62×9, squat but visible, so the icon size
  is the culprit rather than the row. Which Qt internal resets it is not
  reproducible without a real Qt, so `CmapComboBox` defends the invariant four
  ways instead of betting on one: the row metrics go into **both** selectors
  that can reach a popup view (`QAbstractItemView::item` and the more specific
  `QComboBox QAbstractItemView::item`), `setStyleSheet` re-appends them so a
  caller's sheet can't drop them, `set_names` and `showPopup` re-assert the
  icon size and delegate, and a `_SwatchDelegate.sizeHint` reserves the row
  without depending on any stylesheet arriving at all.
  A second, separate thing was wrong once the rows were legible: **Qt makes a
  popup exactly as wide as its combo**, and these combos are capped at
  205–230px because a row of them sets the page's minimum width. Subtract a
  96px swatch and the name had ~75px — about nine characters, so
  `twilight_shifted` and friends were cut off. The popup is its own floating
  window and under no such constraint, so `popup_width()` sizes it to the
  widest *name* instead of inheriting a cap meant for the closed control,
  `ElideNone` stops Qt shortening a name to fit, and the delegate's row width
  comes from the widest name too — with `uniformItemSizes` set, Qt sizes every
  row from one hint, so measuring per-item would size the whole list from
  whatever happened to be first. It is recomputed on repopulate and on open,
  and capped at `POPUP_MAX_W` so a pathological name can't open a list wider
  than the window.
  The lesson for the tests is sharper than the fix: `test_round2` asserted the
  popup's `iconSize` and stayed green for nineteen rounds while the swatches
  were unreadable. It checked the value that gets *set*, not the one that gets
  *drawn*, and nothing reset it that early. `test_round21.py` asserts the
  arithmetic and the defences instead.
- **Selecting a box must never rebuild the row.** A drag begins with a mouse
  press, and Qt sends the following move events to the widget that was
  pressed. A press is also what selects a box — so if selection rebuilds the
  grid, `deleteLater()` takes out the very swatch Qt is about to deliver the
  moves to, and no drag can ever start. That is exactly what happened: routing
  clicks through `select_box` → `refresh_after_selection` → `_rebuild_grid`
  killed drag-and-drop on **both** box tabs, not just discretize, and did it
  silently — nothing else about selection looked wrong. `BoxKeysMixin` now
  keeps two refreshes apart, and the split is the invariant, not an
  optimisation:
  - `refresh_selection_only()` — re-rings the *existing* swatches in place.
    Selection, Shift-range, arrow keys, Home/End, Escape all go here.
  - `refresh_after_selection()` — rebuilds the row. Only a real edit (a color
    changed, a box added or removed) may call it.

  The lesson for the tests is the round-21 one again, one layer down: all 25
  test files passed with the bug live, because every drag test called
  `_on_move_requested` — the *handler* — and never the path a mouse actually
  takes. `test_round24.py` presses, moves 60px, reads back the real `QDrag`
  and delivers it to the target's `dropEvent`. **Drive the path, not the
  handler**, or the wiring between them can rot untested.
- **A styled QToolButton stops painting its own disabled state.** Once the
  toolbar had any stylesheet, Undo and Redo looked identical whether or not
  they could be clicked, and a bare `:hover` lit them up even when dead.
  Both need saying explicitly: `QToolButton:disabled` for the colour and
  `QToolButton:hover:enabled` for the highlight.
- **Save is not Export**, and they answer different questions:
  - **Save project** writes a `.json` holding *every tab's working state* —
    the splice recipe (each colormap, its range, weight and reverse flag,
    plus the blend and the global reverse), the discretize row and the
    colormap it came from, the scratch grid including its gaps, the name,
    N, the box count, and which tab you were on. **Open project** restores
    all of it and puts you back on that tab, so you carry on editing.
  - **Export** writes finished output for use elsewhere, and nothing it
    writes can be opened back into the app: a **continuous** `.py` snippet
    (N colors), a **discrete** `.py` snippet (N flat levels from the
    preview's box count), and two PNG swatches — `<name>_swatch_continuous.png`
    and `<name>_swatch_discrete_<N>.png`, where N is the live box count, which
    the menu entry names so you know before you click. Both snippets are
    runnable Python; the tests `exec()` them and check the resulting colormap.

  They looked redundant before because Save wrote most of a project but Open
  read only the flat color list — so saving from Splice and reopening gave
  you a row of boxes and no recipe. Version-1 files still load that way.
- **Undo / Redo** cover one thing: Remove on the splice tab, one step each
  way and exact inverses — undo puts that colormap back at its old index
  with its range and weight, redo takes that same one out again. Both are
  gated on what the visible tab can actually do, so on the other two tabs
  they are disabled rather than present-but-inert. A new edit (another
  remove, or Add colormap) drops the pending redo, the usual rule. A real
  `QUndoStack` would generalise this to every edit.
- **Resampling and interpolating are not the same operation**, and the
  difference only shows up in one direction. `resample_hex_list` *picks* N
  colors out of a list, which is right going down: 256 colors asked for 10
  gives what `plt.get_cmap(name, 10)` gives. Going up it can only repeat —
  10 anchors asked for 256 yields 256 colors with 10 distinct values, a
  staircase. `interpolate_hex_list` blends between the anchors instead,
  matching `LinearSegmentedColormap.from_list(colors, N=n)`. The continuous
  bar and the continuous exports use the latter; the discrete bar and the
  discrete exports use the former.
- A discrete export is `LinearSegmentedColormap.from_list(..., N=len(colors))`
  — matching N to the color count is what quantizes it to one flat band per
  color. The snippet also carries the `ListedColormap` equivalent as a
  comment.
- **A row of buttons is a floor under the window width**, and the floor is
  the SUM of the row, so controls get split across rows rather than added to
  one. The scratch tab's actions are three short rows — how many boxes there
  are, where a new one goes, what to do with the row — because all of it on
  one line would demand ~1199px of the 564px that column has at the minimum
  window width. `test_round17.py` budgets each row.
- **Height is load-bearing too.** The splice list has to show two colormap
  cards *and* the "Add colormap" footer without scrolling, so the window
  height is budgeted in `test_layout.py`/`test_round7.py` rather than
  guessed. Adding another row of controls above the list (the blend slider
  did this) eats into that budget — re-run the tests after.
- A combo box keeps *two* icon sizes: one for the closed widget and one on
  its popup view. `CmapComboBox` sets both, otherwise the popup falls back
  to the style's small-icon metric and the swatches shrink when opened.
- `BOXES_MAX` in `mode_common.py` caps both the discretize slider and the scratch
  grid (and the preview's discrete bar) at 32; lower it if that is more than you want (keep `test_layout.py`
  passing — it checks the row still fits the window at the cap).
- Drag payloads carry `MIME_SWATCH_MOVE` (group + index) alongside the plain
  hex text, so a reorder within one row is distinguishable from a palette
  chip being dropped to paint a color. The group token is per-row, so a
  swatch dragged from elsewhere is ignored rather than reordering.
- The scratch palette is generated, not hand-listed: `cu.default_palette_rows()`
  builds each row by raising saturation as it drops value, which is what
  reads as "light to dark" (dropping value alone just looks muddy).
- The palette column is height-budgeted (`test_round11.py`) so the shade
  grid is reachable without scrolling. The flat quick palette is ~300px on its
  own, which is what forced the scroll, so it is folded away behind a toggle
  rather than deleted, and opening either palette folds the other. It used to
  buy its height back with 22px chips, which made the same colors a different
  size in the two palettes and a smaller target to hit; it now uses
  `CHIP_SIZE` like every other grid in the column, and the column's scroll
  area — always there as a safety net — takes the difference at the smaller
  window heights.
- **Every grid in the palette column is exactly as wide as its chips, and
  centred**, via `widgets.centered` — a stretch either side of the grid. A
  `QGridLayout` of fixed-size widgets does not centre on its own: given more
  width than it needs it hands the surplus to the *gaps*, so any grid grows
  whenever something else in the column is wider than it is. That is how the
  Grayscale shade grid came out visibly wider than the other eight: its
  caption is the longest of the nine, a `QLabel` without wrapping reports its
  whole text as its minimum width, and the caption was therefore setting the
  column's width. The caption now wraps and is shorter, and the stretches
  both pin every grid to its natural width and line the shade grid up under
  the family buttons above it.
- **Chips wear a pale outline**, `rgba(255,255,255,0.45)` rather than the
  black it used to be. The palette sits on a dark card, so the chips that
  needed help finding their edge were always the dark ones — and a dark
  border on a near-black chip is no border at all. Light chips keep a visible
  edge against the card regardless, so one light rule serves the whole range.
- **A disabled `QComboBox` now looks disabled.** A widget carrying any
  stylesheet stops painting its own disabled state, so `UI_COMBO_STYLE` had
  to say so explicitly — and `:hover` needed an `:enabled` qualifier for the
  same reason, or a dead control lit up under the pointer. Same trap the
  toolbar's Undo and Redo fell into.
- Scratch and splice reverse *differently*, on purpose. Splice holds a view
  flag (`global_reversed`) because its rows are colormap segments whose order
  is separate from their direction. Scratch reverses the boxes themselves,
  since there the grid is the colormap — so there is no flag to go stale, and
  reversing is its own inverse.
- Shade grids come from `cu.tint_shade_grid` — mix toward white by row, then
  toward black by column. `MAX_TINT`/`MAX_SHADE` stop short of 1.0 on
  purpose: a full sweep would put an identical white and black cell in every
  hue's grid, which `grayscale_grid` already covers properly by spreading
  one even ramp across all 25 cells. Grid size is `SHADE_GRID_ROWS/COLS`.
- The xkcd browser (949 colors, family-filtered) was removed in round 10
  along with its helpers in `cmap_utils`. It's in git history if the shade
  grids ever need supplementing.
- Sorting the xkcd families by hue looked like speckle once rows wrapped.
  They are banded by lightness (`_LIGHTNESS_BANDS`) with hue sweeping across
  each band instead, so the grid reads as a light-to-dark sheet.
- Splitting 949 colors into families is subjective; `cu.family_of_color`
  holds the rules (near-grays are Neutral, dark muted warm colors are Brown
  so they don't swamp Orange, everything else by hue). Tune it there — the
  tests check the partition is complete and that landmark colors like
  "teal", "mustard" and "chocolate" land where you'd expect.
- Seam smoothing (`cu.build_spliced_colors`) blends each join toward the
  straight line between the window's endpoints, weighted by a smoothstep
  that peaks at the seam and reaches zero at the window edges — so the join
  loses its corner while each segment keeps its own shape further out. The
  window is a share of the *shorter* adjacent segment, so a blend can never
  eat past a short one. 0% is byte-identical to plain concatenation.
- Third-party sources are discovered, not hard-coded: importing the package
  is what registers its colormaps with matplotlib, so `source_colormap_names`
  diffs the registry against the snapshot taken at import time and filters by
  the package's prefix (`cmo.`, `cmc.`, `cet_`, `cmr.`) or explicit name list.
  If a prefix guess is wrong for some version, it falls back to whatever the
  import added rather than showing nothing. Add a package by appending one
  `CmapSource` to `SOURCES`.
- Only the seaborn path is verified here (it is the one optional package
  installed in the sandbox where this was built). The others use the same
  mechanism but their prefixes are unverified — if one lists nothing or the
  wrong names, the fix is its `prefix`/`names` in `SOURCES`.
- **Greying out a combo entry takes three layers**, because which one paints
  the text depends on the platform style, and a stylesheet can defeat the
  others. A blanket `color:` on `QAbstractItemView` repaints *every* row and
  outranks the per-item `Qt.ForegroundRole` — that is why "not installed"
  entries stayed bright despite `setEnabled(False)` and a foreground brush.
  Colour now lives on `::item` / `::item:disabled`; `style_combo_popup()`
  applies the rules to the popup **view itself** (styling only the combo
  relies on descendant matching reaching a popup that is its own top-level
  window) and sets the view's Disabled/Text palette entry as a backstop.
  Use that helper for any new combo.
- Splice cards reorder by drag, using `MIME_ROW_MOVE` with the same
  group+index payload as the swatches. The grip is an explicit `DragHandle`
  rather than "drag the card anywhere" — the card is mostly covered by
  combos and sliders, which swallow the press.
- The global reverse flips the *finished* color list, after blending, so
  reversing never re-roughens a smoothed seam. It is not the same as
  reordering the cards: reordering changes which colormap sits at each end,
  reversing mirrors the whole bar.
- The scratch tab emits a dense **interpolated** colormap, not just its
  filled colors. `cu.interpolate_slots` anchors each filled box at
  `i/(n_slots-1)` and `np.interp`s between, holding the end colors beyond
  the outermost anchors. `dense_slot_sample_count` picks a sample count of
  `span*k+1` so every box lands on an exact index — otherwise a box's color
  drifts by a step on its way into the preview.
- The two grids use *different* drag semantics on purpose: discretize
  **reorders** (pop/insert, shifting everything between) and now offers
  **Swap** as an explicit choice next to it, while scratch always **swaps**
  (positions are meaningful there, so a move must not shuffle its
  neighbours). Both ignore a move payload from another grid rather than
  falling through to painting the box with the dragged color.
- **Nothing on the discretize tab may throw work away except Reset colors.**
  Reverse used to re-derive the row from the source colormap, which wiped every
  recolor, hole, insert and reordering the instant you pressed it. The fix is
  to flip the row in place, and it is not a trade: box *i* of `magma_r` IS box
  *(n-1-i)* of `magma`, so an untouched row still reverses byte-for-byte to
  what regenerating gave, while an edited row keeps its edits and mirrors them.
  The selection mirrors too — it names positions, so leaving it behind would
  silently hand you different boxes. Both box tabs reverse, so that mirroring
  lives once, in `BoxKeysMixin.flip_selection`. One test in `test_round4` had
  been asserting the *bug* ("reversing clears the new-box marker") — true only
  because reversing destroyed the box; it now asserts that the marker moves
  with it.
- **Width budgets have a real number, and it is 830px.** `WINDOW_MIN_W` (1100)
  minus the 230px sidebar minus 40px of page margins. The round-25 point row
  wanted 839 and its test passed anyway, because the threshold was a number I
  picked (`< 900`) rather than one I derived. Any new row is measured against
  `1100 - 230 - 40`, never against a round number that looks about right.
- **`hasattr` is not a reliable question to ask a widget.** The stub's QWidget
  answers to any attribute name through a permissive `__getattr__`, so
  `hasattr(self, "some_button")` is always True there and the guard silently
  does nothing — the bug surfaces as "function object has no attribute
  setToolTip". Where a method runs during construction and has to know whether
  a later widget exists yet, declare it as a class attribute set to `None` and
  test `is not None`; that reads the same in the stub and in Qt.
- - **Reverse lives in the top-right corner of every tab**, and a stretch is
  what puts it there. Packed into a row it ends up wherever the combos happen
  to finish, which is why it used to look like four different positions. On the
  splice card it swapped places with Remove; on the scratch tab it took the
  slot Clear all had.
- **Nothing destructive shares a row with a setting.** Every button that
  throws away a whole tab's work now sits alone on a right-aligned row at the
  bottom of its panel — `Reset colors` on discretize, `Clear all` on scratch,
  `Reset weights` and `Drop all points` on Rebalance. The two that moved this
  round were both immediately right of a slider: the control you sweep most on
  that tab, where a release a few pixels wide of the field landed on the one
  button you least wanted. On the splice card the same reasoning puts `Remove`
  at the far left of the lower row, a card's width from the Weight slider.
  Four tests were pinning the old positions and now assert the new ones; the
  claim each was making ("as far as possible from what you press") is stronger
  than it was, not weaker.
- **A card's edge has to read as an edge.** At 1px in `#3A3B42` against the
  `#17181C` page the splice cards ran together into one column of controls, so
  it was not obvious which dropdown belonged to which colormap. 2px in a
  lighter grey reads as a container without shouting, and it happens to fix a
  latent wobble: `DROP_STYLE` is 2px, so a card used to shift by a pixel the
  moment a dragged card hovered over it.
- **The colormap tables are filtered against the live matplotlib registry.**
  `berlin`, `managua` and `vanimo` only exist from matplotlib 3.10, and a name
  this matplotlib does not have would sit in the dropdown as a dead entry that
  paints nothing when picked — a failure with no error attached to it.
  `_AUTHORED` holds the full lists, `CATEGORIES` holds what is installed, and
  `MISSING_COLORMAPS` names anything dropped. matplotlib documents its
  sequential maps as three groups — Perceptually Uniform Sequential,
  Sequential, and Sequential (2) — but they are one thing to choose from, so
  they are **one category here**: splitting them meant knowing which group a
  colormap had been filed under before you could find it. Merged in that order
  rather than shuffled together, so the five you should actually reach for are
  still the first five.
- **The order within a category is a set of defaults, not a sort.** The first
  entry is what you land on when you switch to that category, so the lists now
  lead with magma, RdBu, twilight, Accent and gist_earth. `flag` and `prism`
  went to the end of Miscellaneous, since neither is much use as a colormap and
  both were sitting at the top of it. **Splice and discretize both open on
  magma**, and Rebalance on RdBu, so no tab disagrees with its own dropdown
  about what the obvious choice is — splice used to open on viridis and
  discretize on plasma. The two starting cards are named once, in
  `SPLICE_DEFAULT_CMAPS`: six test files carried the literal `"viridis"` and
  all six broke on a one-word change to a default, which is what a shared
  constant is for.
- **Rebalance is a reparameterization, not a resample**, and that is what
  keeps it honest. An anchor is a pair `(src, dst)` — where a color was
  grabbed, where it now goes. Add the two fixed ends `(0,0)` and `(1,1)` and
  the output at position *t* is the source sampled at *f(t)*, where *f* is the
  piecewise-linear map sending each `dst` back to its `src`. So every color in
  the result is a color the source already had; only the spacing changes.
  `normalize_anchors` keeps the anchors sorted and `REBALANCE_MIN_GAP` apart in
  *both* coordinates — ties in `src` would ask one flat stretch of the map for
  two different colors, ties in `dst` would make *f* vertical — and either way
  the colormap folds over and starts repeating itself. With no anchors, or with
  every anchor on the diagonal, *f* is the identity, which is what makes
  "nothing moved yet" and "Reset" the same state rather than two states that
  merely look alike.
- **Why Rebalance is its own tab** rather than a control on the others. It
  starts from a single *continuous* colormap, which is a different starting
  point from splice (several) and from the box tabs (N flat swatches). It needs
  a bar you drag along, which neither box tab has room for. And on the
  discretize tab the boxes already *are* the weighting — dragging one there
  means "put this color in that slot", a genuinely different operation that
  would now have to share a gesture. The natural next step, if it's wanted, is
  letting Rebalance take the *splice output* as its source instead of a named
  colormap; the math already works on any hex list, so that is a source
  selector rather than new logic.
- **Project files store the active tab by name**, not by index. Inserting
  Rebalance between Splice and Discretize shifted every index below it: a
  version-2 file saying `tab: 3` meant "How to cite" and would now mean "From
  scratch". `TAB_KEYS` / `V2_TAB_KEYS` read both, and version 3 writes the
  name, so the next tab added costs nothing. Four tests were pinning literal
  indices for the same reason and now ask by identity.
- **`sample_colormap(name, n, reversed_)` is a trap, and it caught me.**
  `reversed_` is the *fifth* parameter; the third is `vmin`. Passing the flag
  positionally sets `vmin=True` → `vmin=1.0` → `linspace(1, 1, n)`, which
  returns the last color n times: the colormap collapses to a flat bar, with
  nothing to suggest the cause is a call signature rather than a painting
  fault. It now raises `TypeError` on a bool in either bound, since a bool
  there is never anything but this mistake.
- **The ghost button look is generated, not written out.**
  `widgets.ghost_qss(selector, font_size, checked)` is the single definition of
  the outlined-control look, and both `mode_common.UI_GHOST_BUTTON` (plain buttons)
  and `ReverseToggle` (the checkable ones) build from it. They used to be two
  descriptions of the same thing in two files with different numbers — 8px
  corners against a `height // 2` pill, 18px padding against 16, `#D6D6DE`
  text against `#B8B8C0` — which is exactly why Reverse looked like a
  square-cornered button on the scratch tab and a pill on the other four. The
  label is shared too, as `widgets.REVERSE_LABEL`, so the ⇄ glyph is not
  something a new tab can forget.
  Reverse is still two different *things* underneath, and should be: on the
  scratch tab it is a one-shot edit (a plain button, its own inverse), while
  everywhere else it is a toggle that says "use `magma_r` instead of `magma`"
  and so needs an ON state. Same shape, accent fill when it is on.
- **A styled button stops painting its own disabled state — QPushButton too.**
  Round 17 found this for `QToolButton` on the toolbar. The ghost style had no
  `:disabled` rule at all, so every outlined button the app greys out — Clear
  cell, Delete box, Remove point, Drop all points, Add point — looked
  identical whether or not it could be clicked, for as long as those features
  have existed. `ghost_qss` now emits `:disabled` (dimmed text *and* border)
  and `:hover:enabled` rather than a bare `:hover`, which was separately
  lighting up dead buttons. The invariant is now a test: any button the app
  calls `setEnabled(False)` on must have a `:disabled` rule in its stylesheet.
  `UI_PRIMARY_BUTTON` deliberately has none — Interpolate is the only primary
  button and is always live — and a tripwire test fails if that stops being
  true.
- **Window chrome had no font size at all**, and that is why the sidebar's
  "Colormap name" box and the Export dropdown were small: neither
  `QComboBox, QLineEdit` nor `QMenu::item` in `APP_QSS` set one, so both fell
  through to whatever Qt's platform default was — under the 15px the tab
  bodies use, and smaller again on a Mac. Everything with a purpose-built
  style (`UI_EDIT_STYLE`, `UI_COMBO_STYLE`, `PREVIEW_EDIT_STYLE`) sets its own
  size, which is exactly why these two were the ones left behind. `MENU_FS`,
  `FIELD_FS` and `TOOLBAR_FS` now cover the controls with no style of their
  own; the menu bar and toolbar came along so a 15px dropdown does not hang
  off 13px chrome. A test sweeps `APP_QSS` for any rule that styles text
  without saying how big it is, so the next one is caught before it ships.
- **`APP_QSS` uses `$`-placeholders, not an f-string.** A stylesheet is mostly
  braces, and an f-string needs every one of them doubled; get a single pair
  wrong and Qt discards the whole sheet in silence rather than raising. The
  sizes are substituted with `.replace()` afterwards, and a test asserts no
  `$` survived — an unreplaced placeholder would take its rule down with it.
- **Sidebar type lives in four constants** at the top of `main.py`: `NAV_FS`,
  `NAV_HEADING_FS`, `NAV_LABEL_FS` and `NAV_H`. The nav is the text read from
  furthest away and it used to be 14px, two sizes below the tab bodies; it is
  16px now, with the row height raised to match so the labels keep their air.
  Watch the f-string brace doubling in `NavButton._nav_qss` — the opening `{` is
  in a plain literal and the closing `}}` in an f-string, and getting that
  wrong produces a stylesheet Qt silently ignores rather than an error.
  `test_round26` asserts the braces balance and that the size reaches the QSS
  Qt actually applies, not just the constant.
- The sidebar nav icons are Unicode placeholders — swap in a proper icon
  set (e.g. `qtawesome` or SVGs) for a more polished look.
- Text size for all three tabs lives in one place: `UI_FS` /
  `UI_TITLE_FS` / `UI_CTRL_H` at the top of `mode_common.py`, with shared
  `UI_*` styles and the `_ghost_button` / `_primary_button` /
  `_number_field` / `_combo` helpers built on them. Every control uses
  `padding: 0 Npx` plus a fixed height so text stays vertically centred
  instead of clipping at the baseline. The preview dock has its own
  `PREVIEW_FS` in `main.py` since it sits on a different background.
- "Resolution N" in the preview is matplotlib's `N` — how many colors the
  spliced colormap is sampled at. It is editable only on the splice tab;
  on the box-based tabs the count comes from the boxes, so it goes
  read-only and just reports the real number.
- `cmap_utils.get_cmap` goes through the `matplotlib.colormaps` registry,
  so the app keeps working on matplotlib 3.11 where `cm.get_cmap` is gone.
- **Width is load-bearing.** A QMainWindow grows to satisfy its central
  widget's minimum, so any row of incompressible children becomes a floor on
  the window's width. `ColorSwatch.MIN_W` is 6px and the swatches are
  horizontally Expanding so a row of N boxes *shares* the width it is given;
  with the old `setMinimumSize(40, 56)` a 64-box row demanded a 3100px
  window. For the same reason, header controls are capped with `_flex_width`
  (a maximum) rather than frozen with `setFixedWidth`. If you add a control
  to a row, cap it — don't fix it — and keep `test_layout.py` passing.
