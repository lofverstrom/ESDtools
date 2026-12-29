"""
cmap_utils.py

Pure-logic helpers for Colormap Studio. Nothing here touches Qt so it can be
unit-tested / reused headlessly.
"""
from __future__ import annotations

from itertools import pairwise
import importlib
import importlib.util
from dataclasses import dataclass
from typing import Any, Dict, Iterable, List, Optional, Tuple

import matplotlib as mpl
import matplotlib.colors as mcolors
import numpy as np

import _kit  # noqa: F401  (finds Plot Studio's shared kit)
from esdtools.ui.colors import (  # noqa: F401  (shared shade grids)
    FAMILY_PREVIEW_CELL, GRAYSCALE_FAMILY, HUE_FAMILIES, MAX_SHADE, MAX_TINT,
    SHADE_GRID_COLS, SHADE_GRID_ROWS, _hsv_hex, family_preview_color, grayscale_grid,
    nearest_shade_family, shade_families, shade_grid_for, tint_shade_grid,
)

RGBA = Tuple[float, float, float, float]


# ---------------------------------------------------------------------------
# This project's own colormaps — whatever the four building tabs currently hold
# ---------------------------------------------------------------------------
# Each tab publishes its colors here as it builds them, under a name. From
# that point on they are colormaps like any other: `get_cmap` resolves them,
# so every dropdown, preview swatch, splice segment and sampler in the app
# reaches them through exactly the same path as `viridis`, with no special
# cases anywhere downstream. That is the whole reason for doing it this way
# rather than adding an "import" button to each tab — one registry, and the
# machinery that already exists does the rest.
#
# The names are the labels: a colormap name is user-visible in every dropdown
# in the app, and "Rebalance tab" reads better there than an id would.
STUDIO_SOURCE = "studio"
STUDIO_NAMES = {
    "splice": "Splice tab",
    "rebalance": "Rebalance tab",
    "recolor": "Recolor tab",
    "discretize": "Discretize tab",
    "scratch": "From scratch tab",
    "image": "From image tab",
}
#: Sidebar order, so the dropdown lists them the way the tabs are listed.
STUDIO_ORDER = ("splice", "rebalance", "recolor", "discretize", "image", "scratch")
_STUDIO_BY_NAME = {label: key for key, label in STUDIO_NAMES.items()}

#: key -> the colors that tab last published.
_STUDIO_COLORS: Dict[str, List[str]] = {}
#: Bumped on every publish. Anything that caches something derived from a
#: studio colormap (a preview swatch, say) can compare this to know whether
#: what it cached is still current.
_STUDIO_REVISION = [0]


#: Colormaps read from a color table (Import, values.py): "Imported: name" ->
#: their colors (256 across the table's values). Listed with this project's.
IMPORTED_PREFIX = "Imported: "
_IMPORTED: Dict[str, List[str]] = {}


def set_imported(name: str, colors: List[str]) -> str:
    """Keep an imported colormap under "Imported: name" (returned)."""
    label = name if name.startswith(IMPORTED_PREFIX) else IMPORTED_PREFIX + name
    _IMPORTED[label] = [c for c in colors if c]
    _STUDIO_REVISION[0] += 1
    return label


def imported_colormaps() -> Dict[str, List[str]]:
    return {k: list(v) for k, v in _IMPORTED.items()}


def studio_revision() -> int:
    return _STUDIO_REVISION[0]


def is_studio_name(name: str) -> bool:
    return name in _STUDIO_BY_NAME or name in _IMPORTED


#: What reads the open Colormap Studio's whole project (its tabs' settings),
#: set by the Studio's window: a Plot Studio layer that takes a tab's
#: colormap from here keeps the project with it, to open it again.
_PROJECT_READER: List[Any] = [None]


def set_project_reader(read) -> None:
    _PROJECT_READER[0] = read


def current_project() -> Optional[dict]:
    """The open Colormap Studio's project (as Save writes it), or None."""
    read = _PROJECT_READER[0]
    if read is None:
        return None
    try:
        data = read()
    except Exception:                          # noqa: BLE001 - (the window is gone)
        return None
    return data if isinstance(data, dict) else None


def set_studio_colors(key: str, colors: List[str]) -> None:
    """Publish a tab's current colormap under its name."""
    if key not in STUDIO_NAMES:
        return
    clean = [c for c in (colors or []) if c]
    if clean == _STUDIO_COLORS.get(key):
        return
    _STUDIO_COLORS[key] = clean
    _STUDIO_REVISION[0] += 1


def studio_colors(name_or_key: str) -> List[str]:
    """The colors behind a studio colormap, by either its key or its name."""
    if name_or_key in _IMPORTED:
        return list(_IMPORTED[name_or_key])
    key = _STUDIO_BY_NAME.get(name_or_key, name_or_key)
    return list(_STUDIO_COLORS.get(key, []))


def studio_names(exclude: Optional[str] = None) -> List[str]:
    """Studio colormaps worth offering, in sidebar order.

    A tab is listed only once it holds two colors — a name that resolves to
    nothing is worse than an absence. `exclude` drops one tab's own key, so a
    tab is never offered itself as a source: that is either a no-op or, on the
    tabs that re-sample their source, a feedback loop.
    """
    return [STUDIO_NAMES[key] for key in STUDIO_ORDER
            if key != exclude and len(_STUDIO_COLORS.get(key, [])) >= 2] + \
        [name for name, colors in _IMPORTED.items() if len(colors) >= 2]


def get_cmap(name: str) -> mcolors.Colormap:
    """Version-proof colormap lookup, extended to this project's own maps.

    ``matplotlib.cm.get_cmap`` is deprecated since 3.7 and removed in 3.11,
    so go through the ``matplotlib.colormaps`` registry when it exists. A
    studio name is resolved first, and never registered globally — these
    change as you edit, and matplotlib's registry is not somewhere to put
    something that changes under it.
    """
    if is_studio_name(name):
        colors = studio_colors(name)
        if len(colors) >= 2:
            return mcolors.LinearSegmentedColormap.from_list(name, colors, N=256)
        # Asked for before that tab has built anything: a flat grey, so the
        # caller gets a colormap rather than an exception.
        return mcolors.LinearSegmentedColormap.from_list(
            name, ["#3A3B42", "#6E6E7A"], N=256)
    try:
        return mpl.colormaps[name]
    except (AttributeError, KeyError):
        import matplotlib.cm as _cm
        return _cm.get_cmap(name)

# ---------------------------------------------------------------------------
# Category map (mirrors matplotlib's own documentation grouping)
# ---------------------------------------------------------------------------
# The order within each list is the order the dropdown shows, and the first
# entry is what you land on when you switch to that category — so these lists
# are a set of defaults as much as a grouping. Every name is checked against
# the live matplotlib registry at import (see _AUTHORED below): `berlin`,
# `managua` and `vanimo` only exist from matplotlib 3.10, and listing a
# colormap the installed version does not have would put a dead entry in the
# dropdown rather than fail loudly.
_AUTHORED = {
    # matplotlib documents this as three groups — Perceptually Uniform
    # Sequential, Sequential, and Sequential (2) — but they are one thing to
    # choose from, and splitting them meant knowing which group a colormap was
    # filed under before you could find it. One list, in that order: the
    # perceptually uniform five first (they are what you should reach for),
    # then the ColorBrewer ramps, then matplotlib's older Sequential (2) set.
    "Sequential": [
        # magma leads; viridis sits just before cividis.
        "magma", "plasma", "inferno", "viridis", "cividis",
        "Greys", "Purples", "Blues", "Greens", "Oranges", "Reds",
        "YlOrBr", "YlOrRd", "OrRd", "PuRd", "RdPu", "BuPu",
        "GnBu", "PuBu", "YlGnBu", "PuBuGn", "BuGn", "YlGn",
        # …and matplotlib's "Sequential (2)" group, merged in here.
        "gray", "bone", "pink", "spring", "summer", "autumn",
        "winter", "cool", "Wistia", "hot", "afmhot", "gist_heat",
        "copper",
    ],
    "Diverging": [
        # RdBu leads.
        "RdBu", "PiYG", "PRGn", "BrBG", "PuOr", "RdGy",
        "RdYlBu", "RdYlGn", "Spectral", "coolwarm", "bwr", "seismic",
        # matplotlib 3.10 and later only.
        "berlin", "managua", "vanimo",
    ],
    "Cyclic": ["twilight", "twilight_shifted", "hsv"],
    "Qualitative": [
        # Accent leads.
        "Accent", "Pastel1", "Pastel2", "Paired", "Dark2",
        "Set1", "Set2", "Set3", "tab10", "tab20", "tab20b", "tab20c",
    ],
    "Miscellaneous": [
        # gist_earth leads; flag and prism go to the end, since neither is
        # much use as a colormap and both were sitting at the top.
        "gist_earth", "ocean", "terrain",
        "gist_stern", "gnuplot", "gnuplot2", "CMRmap", "cubehelix",
        "brg", "gist_rainbow", "rainbow", "jet", "turbo", "nipy_spectral",
        "flag", "prism",
    ],
}


def _installed(names: List[str]) -> List[str]:
    """Keep the names this matplotlib actually has, in the authored order."""
    try:
        have = set(mpl.colormaps)
    except AttributeError:                      # very old matplotlib
        import matplotlib.cm as _cm
        have = set(_cm.cmap_d)
    return [n for n in names if n in have]


CATEGORIES = {cat: kept for cat, names in _AUTHORED.items()
              if (kept := _installed(names))}

#: Names dropped because this matplotlib does not have them. Empty on a
#: current install; useful when a colormap someone expected is not listed.
MISSING_COLORMAPS = sorted(
    {n for names in _AUTHORED.values() for n in names}
    - {n for names in CATEGORIES.values() for n in names}
)

NAME_TO_CATEGORY = {name: cat for cat, names in CATEGORIES.items() for name in names}

#: Pseudo-category that means "don't filter".
ALL_CATEGORY = "All colormaps"


def category_of(name: str) -> str:
    return NAME_TO_CATEGORY.get(name, "Sequential")


def all_colormap_names() -> List[str]:
    names: List[str] = []
    for cat in CATEGORIES.values():
        names.extend(cat)
    return names


def category_names(include_all: bool = True) -> List[str]:
    """Labels for the category dropdown, optionally led by the 'All' entry."""
    names = list(CATEGORIES.keys())
    # "Color-blind safe" is not one of matplotlib's, and works for every source.
    return [ALL_CATEGORY, SAFE_CATEGORY] + names if include_all else names


def names_in_category(category: str) -> List[str]:
    """Colormap names belonging to `category`; the full list for ALL_CATEGORY;
    the color-blind safe ones for SAFE_CATEGORY."""
    if category == SAFE_CATEGORY:
        return [n for n in all_colormap_names() if cvd_rating(n).safe]
    if category == ALL_CATEGORY or category not in CATEGORIES:
        return all_colormap_names()
    return list(CATEGORIES[category])


# ---------------------------------------------------------------------------
# Sampling
# ---------------------------------------------------------------------------
def sample_colormap(
    name: str,
    n: int = 256,
    vmin: float = 0.0,
    vmax: float = 1.0,
    reversed_: bool = False,
) -> List[RGBA]:
    """Return n RGBA tuples (0..1 floats) sampled from [vmin, vmax] of cmap `name`."""
    # `reversed_` is the FIFTH parameter, and passing it third — where vmin
    # lives — is a quiet disaster rather than a loud one: vmin=True is vmin=1.0,
    # so linspace(1, 1, n) returns the last color n times and the colormap
    # collapses to a flat bar. It looks like a rendering bug, miles from the
    # call that caused it. A bool here is never anything but that mistake.
    if isinstance(vmin, bool) or isinstance(vmax, bool):
        raise TypeError(
            "sample_colormap(): vmin/vmax got a bool — you probably meant "
            "reversed_=, which is the fifth parameter, not the third."
        )
    base = get_cmap(name)
    if reversed_:
        base = base.reversed()
    xs = np.linspace(vmin, vmax, n)
    return [tuple(base(x)) for x in xs]


def rgba_to_qcolor_tuple(rgba: RGBA) -> Tuple[int, int, int, int]:
    return tuple(int(round(c * 255)) for c in rgba)  # type: ignore[return-value]


def hex_from_rgba(rgba: RGBA) -> str:
    r, g, b, _a = rgba_to_qcolor_tuple(rgba)
    return "#{:02X}{:02X}{:02X}".format(r, g, b)


# ---------------------------------------------------------------------------
# Splicing
# ---------------------------------------------------------------------------
@dataclass
class SpliceSegment:
    cmap_name: str
    vmin: float = 0.0
    vmax: float = 1.0
    reversed_: bool = False
    weight: float = 1.0  # relative width of the final colormap this segment occupies


#: Seam smoothing, as a percentage of the shorter of the two joined segments.
DEFAULT_BLEND = 0
BLEND_MIN, BLEND_MAX = 0, 50


def _smooth_seam(arr: np.ndarray, seam: int, half_width: int) -> None:
    """Ease the jump at `seam` by blending toward a straight line, in place.

    Across the window the colors are mixed with the straight line joining the
    window's two endpoints. The mix weight peaks at the seam and falls to zero
    at the edges (smoothstep), so the join loses its corner while each segment
    keeps its own shape a little further out.
    """
    w = min(half_width, seam, len(arr) - seam)
    if w < 1:
        return
    lo, hi = seam - w, seam + w
    a, b = arr[lo].copy(), arr[hi - 1].copy()
    span = hi - lo
    for k in range(span):
        s = k / (span - 1) if span > 1 else 0.0
        line = a + (b - a) * s
        # Distance from the seam, 0 at the centre and 1 at the window edge.
        u = 1.0 - abs((lo + k) - seam + 0.5) / w
        u = max(0.0, min(1.0, u))
        weight = u * u * (3.0 - 2.0 * u)        # smoothstep
        arr[lo + k] = arr[lo + k] * (1.0 - weight) + line * weight


def build_spliced_colors(
    segments: List[SpliceSegment],
    n: int = 256,
    blend_pct: int = DEFAULT_BLEND,
) -> List[RGBA]:
    """Sample each segment in turn, optionally smoothing the joins.

    `blend_pct` is a share of the shorter of the two segments meeting at a
    seam, so a blend stays proportionate whatever the weights are, and can
    never eat past a short segment.
    """
    if not segments:
        return sample_colormap("viridis", n)

    total_weight = sum(max(s.weight, 1e-6) for s in segments)
    chunks: List[List[RGBA]] = []
    for seg in segments:
        share = max(seg.weight, 1e-6) / total_weight
        count = max(2, round(n * share))
        chunks.append(sample_colormap(seg.cmap_name, count, seg.vmin, seg.vmax, seg.reversed_))

    arr = np.array([c for chunk in chunks for c in chunk], dtype=float)

    blend_pct = max(BLEND_MIN, min(BLEND_MAX, int(blend_pct)))
    if blend_pct > 0 and len(chunks) > 1:
        seam = 0
        for left, right in pairwise(chunks):
            seam += len(left)
            half = int(round(min(len(left), len(right)) * blend_pct / 100.0))
            _smooth_seam(arr, seam, half)

    return [tuple(row) for row in arr]


def build_spliced_colormap(segments: List[SpliceSegment], n: int = 256,
                           name: str = "spliced",
                           blend_pct: int = DEFAULT_BLEND) -> mcolors.Colormap:
    """Stitch segments end to end, each contributing colors proportional to its weight."""
    if not segments:
        return get_cmap("viridis")
    colors = build_spliced_colors(segments, n, blend_pct)
    return mcolors.LinearSegmentedColormap.from_list(name, colors, N=n)


# ---------------------------------------------------------------------------
# Discretize
# ---------------------------------------------------------------------------
def discretize_colormap(name: str, n_boxes: int, reversed_: bool = False) -> List[str]:
    """Return n_boxes hex colors evenly sampled from the colormap."""
    rgba_list = sample_colormap(name, n_boxes, 0.0, 1.0, reversed_)
    return [hex_from_rgba(c) for c in rgba_list]


def colormap_from_hex_list(hex_colors: List[str], name: str = "custom",
                           n: int = 256) -> mcolors.Colormap:
    """A LinearSegmentedColormap built from `hex_colors` as even anchors.

    `n` is matplotlib's N — how many distinct colors the map quantizes to.
    256 is the default everywhere else in the app; a small N gives flat bands
    instead of a ramp.
    """
    valid = [c for c in hex_colors if c]
    if len(valid) < 2:
        valid = (valid * 2)[:2] if valid else ["#000000", "#FFFFFF"]
    return mcolors.LinearSegmentedColormap.from_list(name, valid, N=max(1, int(n)))


def resample_hex_list(hex_colors: List[str], n: int) -> List[str]:
    """Pick `n` colors evenly across `hex_colors`, endpoints included.

    Mirrors what ``plt.get_cmap(name, n)`` gives you, so the discrete preview
    matches what a reader would actually get from the exported colormap.
    """
    valid = [c for c in hex_colors if c]
    if not valid:
        return []
    n = max(2, n)
    if len(valid) == 1:
        return valid * n
    last = len(valid) - 1
    return [valid[round(i * last / (n - 1))] for i in range(n)]


def band_colors(hex_colors: List[str], n: int) -> List[str]:
    """`n` colors for `n` bands: each its band's middle color (box i at
    (i + 0.5) / n along the colormap), not the ends included.

    What boxes that stand for a plot's level bands need: with data values,
    a value in the middle of band i sits at (i + 0.5) / n on the rulers, so
    that is the color box i must have. Picking ends-included (as
    resample_hex_list does, like plt.get_cmap(name, n)) put a color set at
    a band's middle (white at 0, say) into the box next to it."""
    valid = [c for c in hex_colors if c]
    if not valid:
        return []
    n = max(2, n)
    if len(valid) == 1:
        return valid * n
    last = len(valid) - 1
    return [valid[min(last, int(round((i + 0.5) / n * last)))] for i in range(n)]


def interpolate_hex_list(hex_colors: List[str], n: int) -> List[str]:
    """`n` colors interpolated across `hex_colors` as evenly spaced anchors.

    The difference from ``resample_hex_list`` matters, and only in one
    direction. Resampling *picks* from the list, which is right when the list
    is already dense: asking 256 colors for 10 gives you 10 of them, exactly
    like ``plt.get_cmap(name, 10)``. Asking 10 colors for 256 the same way
    gives 256 colors that are still only 10 distinct values — ten flat
    plateaus, not a gradient. This blends between the anchors instead, which
    is precisely what ``LinearSegmentedColormap.from_list(colors, N=n)``
    does, so a continuous colormap built here and one built in matplotlib
    from the same anchors agree.
    """
    valid = [c for c in hex_colors if c]
    if not valid:
        return []
    n = max(2, n)
    if len(valid) == 1:
        return valid * n
    cmap = mcolors.LinearSegmentedColormap.from_list("_interp", valid, N=n)
    return [mcolors.to_hex(cmap(i / (n - 1))).upper() for i in range(n)]


#: How densely a positioned slot grid is sampled for the live preview.
SLOT_INTERP_N = 256


def dense_slot_sample_count(n_slots: int, target: int = SLOT_INTERP_N) -> int:
    """A sample count at or above `target` on which every box lands exactly.

    Box i sits at i/(n_slots-1). Sampling `span*k + 1` points puts box i on
    index i*k with no rounding, so a box's color survives into the preview
    byte-for-byte instead of drifting by a step.
    """
    span = max(1, n_slots - 1)
    k = max(1, -(-max(2, target) // span))       # ceil division
    return span * k + 1


def slot_positions(n_slots: int) -> List[float]:
    """Where each box sits along the colormap, 0..1.

    Endpoints, not bin centres: box 0 is at 0.0 and the last box at 1.0, so the
    ends of the preview are exactly the end boxes.
    """
    span = max(1, n_slots - 1)
    return [i / span for i in range(n_slots)]


def trim_slots(slots: List[Optional[str]]) -> List[Optional[str]]:
    """The boxes from the first colored one to the last: empty boxes at
    either end left out (the gaps between colors stay)."""
    filled = [i for i, c in enumerate(slots) if c]
    if not filled:
        return []
    return list(slots[filled[0]:filled[-1] + 1])


def interpolate_slots(slots: List[Optional[str]], n: int = SLOT_INTERP_N,
                      ends: str = "hold") -> List[str]:
    """Turn a grid of boxes — gaps and all — into a smooth colormap.

    Each filled box is an anchor at its own position along the bar, so a color
    in box 3 of 12 lands 3/11 of the way across and the gaps between anchors
    are interpolated. Empty boxes at the ends: with `ends` "hold" the end
    colors are held flat across them (leading and trailing gaps take the end
    colors); with "stretch" they are left out and the colors that remain are
    spread over the whole bar, each box weighing the same — as Splice does
    with a colormap whose ends were cut off.
    """
    if ends == "stretch":
        slots = trim_slots(slots)
    anchors = [(i, c) for i, c in enumerate(slots) if c]
    if len(anchors) < 2:
        return []

    positions = slot_positions(len(slots))
    xs = np.array([positions[i] for i, _c in anchors], dtype=float)
    rgb = np.array([mcolors.to_rgb(c) for _i, c in anchors], dtype=float)

    ts = np.linspace(0.0, 1.0, max(2, n))
    # np.interp holds the end values outside the anchor range, which is the
    # clamping we want at the edges.
    channels = [np.interp(ts, xs, rgb[:, ch]) for ch in range(3)]
    return [
        "#{:02X}{:02X}{:02X}".format(
            int(round(r * 255)), int(round(g * 255)), int(round(b * 255))
        )
        for r, g, b in zip(*channels, strict=True)
    ]


def roll_hex_list(hex_colors: List[str], shift: float) -> List[str]:
    """Cyclically shift a colormap along itself.

    Every color is kept and so is the spacing between them — the ramp is
    simply rotated, so what was at 0.0 ends up at `shift`. That makes it a
    different operation from rebalancing, which moves colors relative to each
    other: this changes where the colormap starts, not how it is distributed.

    `shift` is a fraction of the whole bar, positive toward the high end.
    On a cyclic colormap (twilight, hsv) the result is seamless; on any other
    the two ends meet somewhere in the middle, which is visible and is the
    point — it is how you put the seam where your data wants it.
    """
    valid = [c for c in hex_colors if c]
    n = len(valid)
    if n < 2:
        return list(valid)
    k = int(round(float(shift) * n)) % n
    if k == 0:
        return list(valid)
    return valid[-k:] + valid[:-k]


def quantize_hex_list(hex_colors: List[str], n_bands: int,
                      out_n: int = 256) -> List[str]:
    """`out_n` colors forming `n_bands` flat bands.

    For *showing* a discrete colormap as a bar. Resampling to `n_bands` gives
    the band colors, but a widget that paints a gradient through them draws a
    ramp, not bands — so the bands are written out at full length with hard
    steps between them. The colors themselves are exactly the ones
    ``resample_hex_list`` picks, so the picture and the export agree.
    """
    n_bands = max(1, int(n_bands))
    bands = resample_hex_list(hex_colors, n_bands)
    if not bands:
        return []
    out_n = max(n_bands, int(out_n))
    return [bands[min(n_bands - 1, i * n_bands // out_n)] for i in range(out_n)]


def interpolate_hex(hex_a: str, hex_b: str, t: float) -> str:
    ca = np.array(mcolors.to_rgb(hex_a))
    cb = np.array(mcolors.to_rgb(hex_b))
    mixed = ca + (cb - ca) * t
    return mcolors.to_hex(mixed)


# ---------------------------------------------------------------------------
# Colormap sources — matplotlib plus optional third-party packages
# ---------------------------------------------------------------------------
#: The registry as it stands before any optional package is imported. Used to
#: work out which names a package added.
_BASE_CMAPS = frozenset(mpl.colormaps)

MATPLOTLIB_SOURCE = "matplotlib"


@dataclass(frozen=True)
class CmapSource:
    key: str
    label: str
    module: str                     # import path (a submodule when that is
                                    # what performs the registration)
    pip: str                        # what to `pip install`
    prefix: Optional[str] = None    # registered-name prefix, if it uses one
    names: Tuple[str, ...] = ()     # explicit names, for packages with no prefix
    note: str = ""


#: matplotlib is always present; the rest are optional. Each of these packages
#: registers its colormaps with matplotlib on import, so once loaded they go
#: through exactly the same lookup as the built-ins.
# Order is the order every Source dropdown lists them in. This project comes
# first: it is the shortest list, the one that changes while you work, and the
# one you are most often reaching for once there is anything in it — a
# hundred-odd built-ins are a poor thing to scroll past to find your own.
SOURCES: List[CmapSource] = [
    # Not a package at all, but it belongs in the same dropdown: from the
    # picker's point of view "where do these colormaps come from" has the
    # same shape of answer whether it is a pip install or the tab next door.
    CmapSource(STUDIO_SOURCE, "This project", "", "",
               note="The colormaps the other tabs are building right now."),
    CmapSource(MATPLOTLIB_SOURCE, "matplotlib", "matplotlib", "matplotlib",
               note="Built in — always available."),
    CmapSource("seaborn", "seaborn", "seaborn", "seaborn",
               names=("rocket", "mako", "flare", "crest", "vlag", "icefire"),
               note="Statistical plotting; 6 perceptually-even maps."),
    CmapSource("cmocean", "cmocean", "cmocean.cm", "cmocean", prefix="cmo.",
               note="Oceanography — thermal, haline, balance, delta…"),
    CmapSource("cmcrameri", "cmcrameri", "cmcrameri.cm", "cmcrameri", prefix="cmc.",
               note="Crameri's scientific colour maps — batlow, roma, vik…"),
    CmapSource("colorcet", "colorcet", "colorcet", "colorcet", prefix="cet_",
               note="Perceptually uniform maps from Peter Kovesi."),
    CmapSource("cmasher", "cmasher", "cmasher", "cmasher", prefix="cmr.",
               note="Scientific maps — chroma, ember, rainforest…"),
]

SOURCE_BY_KEY = {s.key: s for s in SOURCES}
_SOURCE_CACHE: dict = {}


def source_keys() -> List[str]:
    return [s.key for s in SOURCES]


def source_available(key: str) -> bool:
    """True if the package is importable — checked without importing it."""
    source = SOURCE_BY_KEY.get(key)
    if source is None:
        return False
    if source.key in (MATPLOTLIB_SOURCE, STUDIO_SOURCE):
        return True
    try:
        return importlib.util.find_spec(source.module.split(".")[0]) is not None
    except (ImportError, ValueError):
        return False


def source_install_hint(key: str) -> str:
    source = SOURCE_BY_KEY.get(key)
    return f"pip install {source.pip}" if source else ""


def source_colormap_names(key: str, exclude: Optional[str] = None) -> List[str]:
    """Colormap names this source contributes, or [] if it isn't installed.

    Importing the package is what registers its maps with matplotlib, so the
    names are discovered from the registry afterwards rather than hard-coded.
    Reversed '_r' twins are dropped — the reverse toggle covers those.

    `exclude` is a studio tab key to leave out, so a tab is never offered
    itself. It means nothing for the installed packages.
    """
    if key == MATPLOTLIB_SOURCE:
        return all_colormap_names()
    if key == STUDIO_SOURCE:
        # Never cached: the whole point of these is that they change while
        # you work.
        return studio_names(exclude)
    if key in _SOURCE_CACHE:
        return list(_SOURCE_CACHE[key])

    source = SOURCE_BY_KEY.get(key)
    if source is None or not source_available(key):
        return []
    try:
        importlib.import_module(source.module)
    except Exception:
        _SOURCE_CACHE[key] = []
        return []

    added = set(mpl.colormaps) - _BASE_CMAPS
    if source.prefix:
        found = sorted(n for n in added if n.startswith(source.prefix))
    elif source.names:
        found = [n for n in source.names if n in mpl.colormaps]
    else:
        found = sorted(added)
    if not found:
        # The prefix guess may be wrong for a version we have not seen; fall
        # back to whatever this import added rather than showing nothing.
        found = sorted(added)

    found = [n for n in found if not n.endswith("_r")]
    _SOURCE_CACHE[key] = found
    return list(found)


def source_of_colormap(name: str) -> str:
    """Which source a registered colormap name came from."""
    if is_studio_name(name):
        return STUDIO_SOURCE
    for source in SOURCES:
        if source.key in (MATPLOTLIB_SOURCE, STUDIO_SOURCE):
            continue
        if source.prefix and name.startswith(source.prefix):
            return source.key
        if source.names and name in source.names:
            return source.key
    return MATPLOTLIB_SOURCE


def source_supports_categories(key: str) -> bool:
    """Only matplotlib's built-ins carry the documented category grouping."""
    return key == MATPLOTLIB_SOURCE


# ---------------------------------------------------------------------------
# Palettes
# ---------------------------------------------------------------------------
#: Hue families for the default palette and the shade grids, in spectrum
#: order. The value is the representative hue (0..1) used to build shades.
# HUE_FAMILIES and _hsv_hex: from the shared esdtools.ui.colors (imported above).
SHADES_PER_HUE = 5


def hue_ramp(hue: float, n: int = SHADES_PER_HUE) -> List[str]:
    """`n` shades of one hue, lightest first, darkest last.

    Saturation rises and value falls together, which is what reads as
    "light to dark" — dropping value alone just looks muddy.
    """
    out = []
    for i in range(n):
        t = i / (n - 1) if n > 1 else 0.0
        out.append(_hsv_hex(hue, 0.18 + t * 0.82, 1.0 - t * 0.55))
    return out


def neutral_ramp(n: int = SHADES_PER_HUE) -> List[str]:
    """White through grays to black."""
    return [_hsv_hex(0.0, 0.0, 1.0 - i / (n - 1)) for i in range(n)] if n > 1 else ["#FFFFFF"]


def default_palette_rows(n: int = SHADES_PER_HUE) -> List[Tuple[str, List[str]]]:
    """The starting palette as (family name, light->dark row) pairs."""
    rows = [(name, hue_ramp(hue, n)) for name, hue in HUE_FAMILIES]
    rows.append(("Neutral", neutral_ramp(n)))
    return rows


# ---------------------------------------------------------------------------
# Tint / shade grids — one per hue, plus a grayscale ramp
# ---------------------------------------------------------------------------
# Shared with Plot Studio and Projection Studio: one picker, one module
# (esdtools.ui.colors, imported at the top of this file): shade_families,
# tint_shade_grid, grayscale_grid, shade_grid_for, family_preview_color,
# nearest_shade_family and their constants.


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------
def _safe_var_name(name: str) -> str:
    """Turn a user-typed colormap name into a usable Python identifier."""
    cleaned = "".join(ch if (ch.isalnum() or ch == "_") else "_" for ch in (name or "").strip())
    cleaned = cleaned.strip("_")
    if not cleaned or cleaned[0].isdigit():
        cleaned = f"cmap_{cleaned}" if cleaned else "my_cmap"
    return cleaned


def _colors_block(var: str, hex_colors: List[str]) -> str:
    body = ",\n    ".join(f'"{c}"' for c in hex_colors)
    return f"{var}_colors = [\n    {body},\n]\n"


def export_matplotlib_snippet(hex_colors: List[str], var_name: str = "my_cmap",
                              n: Optional[int] = None) -> str:
    """Continuous colormap: matplotlib interpolates between the colors."""
    var = _safe_var_name(var_name)
    levels = n if n else 256
    return (
        f"# {var}: continuous colormap, {len(hex_colors)} control colors\n"
        "# Built with Colormap Studio.\n"
        "from matplotlib.colors import LinearSegmentedColormap\n\n"
        f"{_colors_block(var, hex_colors)}\n"
        f'{var} = LinearSegmentedColormap.from_list("{var}", {var}_colors, N={levels})\n'
    )


def export_discrete_snippet(hex_colors: List[str], var_name: str = "my_cmap") -> str:
    """Discrete colormap: exactly len(hex_colors) flat levels.

    `N=len(colors)` makes LinearSegmentedColormap quantize to that many
    levels, so each color occupies one band rather than being blended.
    """
    var = _safe_var_name(var_name)
    n = len(hex_colors)
    return (
        f"# {var}: discrete colormap, {n} levels\n"
        "# Built with Colormap Studio.\n"
        "from matplotlib.colors import LinearSegmentedColormap\n\n"
        f"{_colors_block(var, hex_colors)}\n"
        f"# N == len(colors) quantizes to one flat band per color.\n"
        f'{var} = LinearSegmentedColormap.from_list("{var}", {var}_colors, N={n})\n\n'
        "# Equivalent, if you prefer an explicit listed colormap:\n"
        "# from matplotlib.colors import ListedColormap\n"
        f'# {var} = ListedColormap({var}_colors, name="{var}")\n'
    )


def discrete_export_colors(hex_colors: List[str], n_levels: int) -> List[str]:
    """The N colors a discrete export should carry."""
    return resample_hex_list(hex_colors, n_levels)


# ---------------------------------------------------------------------------
# Rebalance — move where a single colormap's colors sit along the bar
# ---------------------------------------------------------------------------
# The splice tab gives each *source colormap* a weight. This does the same
# thing inside one colormap: you say "the color that used to be at 0.50 now
# sits at 0.70", and everything either side stretches or squeezes to suit.
#
# Formally it is a monotone reparameterization of the position axis. An anchor
# is a pair (src, dst) — where a color came from, and where it now goes. Add
# the two fixed ends (0,0) and (1,1), and the output at position t is the
# source sampled at f(t), where f is the piecewise-linear map sending each dst
# back to its src. Monotone because the anchors are kept sorted in *both*
# coordinates, which is what stops a drag from folding the colormap over
# itself and repeating colors.
#
# The ends are pinned on purpose: this redistributes weight *within* the
# colormap and never crops it. Cropping is what the splice tab's range handles
# already do, and doing both here would make a drag mean two things at once.

#: Closest two anchors (or an anchor and an end) may sit, in position units.
#: Zero would allow a vertical segment in f — an infinitely sharp transition
#: and a division by zero in np.interp's inverse.
REBALANCE_MIN_GAP = 0.01

#: How many colors a rebalanced colormap is emitted at. Dense, because the
#: result is continuous and the preview should read as a gradient, not as the
#: handful of anchors that happened to define it.
REBALANCE_N = 256


def normalize_anchors(anchors: List[Tuple[float, float]],
                      min_gap: float = REBALANCE_MIN_GAP) -> List[Tuple[float, float]]:
    """Sort anchors by source position and force both coordinates apart.

    Both coordinates have to stay strictly increasing. If ``src`` were allowed
    to tie, two different output positions would demand the same source color
    from a flat piece of the map; if ``dst`` were allowed to tie, the map would
    be vertical there. Either way the colormap folds. Clamping here means the
    widget can hand over whatever the mouse did and get back something valid.
    """
    clean: List[Tuple[float, float]] = []
    for src, dst in anchors:
        try:
            src = float(src)
            dst = float(dst)
        except (TypeError, ValueError):
            continue
        if src != src or dst != dst:      # NaN
            continue
        clean.append((src, dst))
    clean.sort(key=lambda a: a[0])

    out: List[Tuple[float, float]] = []
    for i, (src, dst) in enumerate(clean):
        room = 1.0 - min_gap * (len(clean) - i)
        low = min_gap if not out else out[-1][0] + min_gap
        src = min(max(src, low), max(low, room))
        low = min_gap if not out else out[-1][1] + min_gap
        dst = min(max(dst, low), max(low, room))
        out.append((round(src, 6), round(dst, 6)))
    return out


def rebalance_map(anchors: List[Tuple[float, float]],
                  min_gap: float = REBALANCE_MIN_GAP):
    """The knots of f, as (dst_points, src_points), ends included.

    ``np.interp(t, dst_points, src_points)`` is then f: output position in,
    source position out.
    """
    fixed = normalize_anchors(anchors, min_gap)
    dst = [0.0] + [d for _s, d in fixed] + [1.0]
    src = [0.0] + [s for s, _d in fixed] + [1.0]
    return dst, src


def sample_hex_at(hex_colors: List[str], positions) -> List[str]:
    """Sample a hex list at arbitrary fractional positions in 0..1.

    The list is treated as evenly spaced anchors and blended between, so this
    is ``interpolate_hex_list`` with the positions chosen by the caller rather
    than spread evenly.
    """
    valid = [c for c in hex_colors if c]
    if not valid:
        return []
    positions = np.clip(np.asarray(positions, dtype=float), 0.0, 1.0)
    if len(valid) == 1:
        return [valid[0]] * len(positions)
    rgb = np.array([mcolors.to_rgb(c) for c in valid])
    anchors = np.linspace(0.0, 1.0, len(valid))
    out = np.empty((len(positions), 3))
    for ch in range(3):
        out[:, ch] = np.interp(positions, anchors, rgb[:, ch])
    return [mcolors.to_hex(tuple(row)).upper() for row in out]


def rebalance_positions(anchors: List[Tuple[float, float]], n: int,
                        min_gap: float = REBALANCE_MIN_GAP):
    """Where along the source each of `n` evenly spaced output colors reads."""
    n = max(2, int(n))
    dst_points, src_points = rebalance_map(anchors, min_gap)
    return np.interp(np.linspace(0.0, 1.0, n), dst_points, src_points)


def rebalance_hex_list(hex_colors: List[str],
                       anchors: List[Tuple[float, float]],
                       n: int = REBALANCE_N,
                       min_gap: float = REBALANCE_MIN_GAP) -> List[str]:
    """`hex_colors` with its weight redistributed according to `anchors`.

    With no anchors — or with every anchor sitting on the diagonal — this is
    exactly an even resampling of the input, which is the property that makes
    "reset" and "nothing moved yet" the same state.
    """
    return sample_hex_at(hex_colors, rebalance_positions(anchors, n, min_gap))


def anchor_span_summary(anchors: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    """How wide each stretch of the colormap ended up, as (was, now) pairs.

    Segment i runs from one knot to the next; `was` is its share of the source
    and `now` its share of the result. A segment that reads (0.50, 0.70) means
    half the original colormap now occupies seven tenths of the bar.
    """
    dst_points, src_points = rebalance_map(anchors)
    return [(round(src_points[i + 1] - src_points[i], 6),
             round(dst_points[i + 1] - dst_points[i], 6))
            for i in range(len(dst_points) - 1)]


def output_position_of(anchors: List[Tuple[float, float]], src_pos: float,
                       min_gap: float = REBALANCE_MIN_GAP) -> float:
    """Where a position on the *source* currently shows up on the result bar."""
    dst_points, src_points = rebalance_map(anchors, min_gap)
    return float(np.interp(float(src_pos), src_points, dst_points))


def source_position_at(anchors: List[Tuple[float, float]], dst_pos: float,
                       min_gap: float = REBALANCE_MIN_GAP) -> float:
    """Which part of the source is showing at a position on the result bar."""
    dst_points, src_points = rebalance_map(anchors, min_gap)
    return float(np.interp(float(dst_pos), dst_points, src_points))


def stretch_around(anchors: List[Tuple[float, float]], index: int,
                   min_gap: float = REBALANCE_MIN_GAP) -> Tuple[float, float]:
    """How stretched the colormap is either side of anchor `index`.

    Returns (below, above) as multipliers: 1.0 is untouched, 2.0 means that
    stretch of the colormap now occupies twice the width it used to, 0.5 that
    it has been squeezed into half. This is the number the tab is actually
    for, so it is computed here rather than eyeballed off the bar.
    """
    spans = anchor_span_summary(anchors)
    if not spans or not (0 <= index < len(spans) - 1):
        return (1.0, 1.0)

    def ratio(pair):
        was, now = pair
        return float(now / was) if was else 1.0

    return (round(ratio(spans[index]), 3), round(ratio(spans[index + 1]), 3))


def widest_gap_midpoint(anchors: List[Tuple[float, float]],
                        min_gap: float = REBALANCE_MIN_GAP) -> float:
    """A sensible source position for a new anchor: the middle of the widest
    stretch that has no anchor in it, so repeated adds subdivide the bar
    instead of piling up in one place."""
    _dst, src = rebalance_map(anchors, min_gap)
    best, best_w = 0.5, -1.0
    for i in range(len(src) - 1):
        width = src[i + 1] - src[i]
        if width > best_w:
            best, best_w = (src[i] + src[i + 1]) / 2.0, width
    return round(best, 4)


# ---------------------------------------------------------------------------
# Splice weights: they always add up to 100 %
# ---------------------------------------------------------------------------
def _share_out(amount: int, basis: List[float], lo: int) -> List[int]:
    """`amount` split into len(basis) whole numbers, each at least `lo`, the
    part above `lo` in proportion to `basis` (evenly when it is all zero);
    the rounding goes to the largest remainders, so they add up exactly."""
    n = len(basis)
    if n == 0:
        return []
    extra = amount - lo * n
    total = float(sum(max(b, 0.0) for b in basis))
    raw = ([extra * max(b, 0.0) / total for b in basis] if total > 0
           else [extra / n] * n)
    out = [int(r) for r in raw]
    order = sorted(range(n), key=lambda i: raw[i] - out[i], reverse=True)
    for i in order[:extra - sum(out)]:
        out[i] += 1
    return [lo + v for v in out]


def normalize_weights(weights: List[int], lo: int = 1, total: int = 100,
                      locked: Iterable[int] = ()) -> List[int]:
    """The same proportions, scaled to add up to `total` (each at least `lo`).

    Weights at `locked` indices keep their value and the rest share what is
    left — unless that cannot be done (no unlocked weight, or the locked ones
    leave too little), when every weight is scaled as if none were locked."""
    if not weights:
        return []
    if len(weights) * lo > total:
        return [lo] * len(weights)
    n = len(weights)
    fixed = {i for i in locked if 0 <= i < n}
    free = [i for i in range(n) if i not in fixed]
    left = total - sum(weights[i] for i in fixed)
    def parts(idx):
        # Weights a rounding step apart (33 and 34 of three even thirds) are
        # even shares: they stay even (50/50 after one of three is removed,
        # not 49/51).
        ws = [weights[i] for i in idx]
        if max(ws) - min(ws) <= 1:
            return [1.0] * len(idx)
        return [max(w - lo, 0) + 1e-9 for w in ws]

    if fixed and free and left >= lo * len(free):
        shared = _share_out(left, parts(free), lo)
        out = list(weights)
        for i, w in zip(free, shared, strict=True):
            out[i] = w
        return out
    return _share_out(total, parts(range(n)), lo)


def rebalance(weights: List[int], index: int, value: int, lo: int = 1,
              total: int = 100, locked: Iterable[int] = ()) -> List[int]:
    """Weights after the one at `index` is set to `value`: the others share
    what is left in proportion to what they had, so the total stays `total`.

    Two colormaps: 28 -> the other 72. Three or more: 60 with 25/25/50 ->
    the other two had 25 and 50, so they get 40 * 1/3 and 40 * 2/3.

    Weights at `locked` indices (other than `index`) don't move: only the
    unlocked others make room, so with the first of three locked at 30, the
    other two share 70 between them. With no unlocked other to take up the
    difference, nothing can change and the weights come back as they were."""
    n = len(weights)
    if n == 0:
        return []
    if n == 1:
        return [total]
    fixed = {i for i in locked if 0 <= i < n and i != index}
    free = [i for i in range(n) if i != index and i not in fixed]
    if not free:
        return list(weights)
    room = total - sum(weights[i] for i in fixed)
    value = max(lo, min(int(round(value)), room - lo * len(free)))
    shared = _share_out(room - value, [max(weights[i] - lo, 0) + 1e-9 for i in free], lo)
    out = list(weights)
    out[index] = value
    for i, w in zip(free, shared, strict=True):
        out[i] = w
    return out


# ---------------------------------------------------------------------------
# Color vision: is a colormap color-blind safe? (esdtools.core.cvd)
# ---------------------------------------------------------------------------
# Every picker marks each colormap safe / use with care / not safe, the
# Category dropdown can narrow any source to the safe ones, and a colormap
# that isn't safe gets safe ones of the same kind suggested. A rating is the
# check of the colormap as a smooth map (256 samples), or of its own colors
# for a categorical one; it is worked out once per colormap and kept.

#: The Category entry that lists only color-blind safe colormaps. Unlike
#: matplotlib's categories it works for every source.
SAFE_CATEGORY = "Color-blind safe"

#: matplotlib's categories -> what the colormap is for, which decides the checks.
_CVD_KIND = {"Sequential": "sequential", "Diverging": "diverging",
             "Cyclic": "cyclic", "Qualitative": "qualitative"}

#: Checked colormaps: (name, studio revision) -> CvdRating.
_CVD_RATINGS: Dict[Tuple[str, int], "CvdRating"] = {}

#: Where a suggestion comes from when two are about as close: the maps made
#: for this, first. A name that isn't installed is simply never suggested.
CVD_FAVORITES = (
    "viridis", "cividis", "cmc.batlow", "magma", "cmo.thermal", "cmc.lajolla",
    "RdBu", "PuOr", "cmc.vik", "cmo.balance", "coolwarm", "cmc.roma",
    "twilight", "cmc.romaO", "cmc.vikO",
)


@dataclass(frozen=True)
class CvdRating:
    rating: str            # "safe", "caution" or "problem"
    kind: str              # sequential, diverging, cyclic, rainbow or qualitative
    reason: str = ""       # the main issue in a few words ("" when safe)
    #: Categorical colormaps: how many of its first colors are safe together
    #: (ColorBrewer's "color-blind safe up to N classes"); 0 otherwise.
    safe_count: int = 0

    @property
    def safe(self) -> bool:
        return self.rating == "safe"

    def words(self) -> str:
        """A sentence for a tooltip or a note."""
        if self.rating == "safe":
            text = "✓ Color-blind safe."
        elif self.rating == "caution":
            text = f"! Color-blind: use with care: {self.reason}."
        else:
            text = f"✕ Not color-blind safe: {self.reason}."
        if self.kind == "qualitative" and not self.safe and self.safe_count >= 2:
            text += f" Its first {self.safe_count} colors are safe together."
        return text


def cvd_kind_of(name: str) -> str:
    """What a named colormap is for: from matplotlib's category, or "auto"
    (worked out from its lightness) for everything else."""
    return _CVD_KIND.get(NAME_TO_CATEGORY.get(name, ""), "auto")


#: How finely a colormap is checked: the smooth colormap at 256 colors,
#: matplotlib's own N, whatever it was built from.
CHECK_N = 256


def colormap_hex(name: str, kind: str = "auto") -> List[str]:
    """A named colormap's colors as checked: its own colors for a categorical
    one, otherwise CHECK_N samples along it."""
    cmap = get_cmap(name)
    listed = getattr(cmap, "colors", None)
    if kind == "qualitative" and listed is not None and 2 <= len(listed) <= 32:
        return [mcolors.to_hex(c).upper() for c in listed]
    return [mcolors.to_hex(c).upper() for c in cmap(np.linspace(0.0, 1.0, CHECK_N))]


def rating_report(colors: List[str], kind: str = "auto", severity: float = 1.0):
    """THE check that decides whether a colormap is color-blind safe, wherever
    it is shown (a picker's mark, the Plot page, Colormap Studio's badge and
    its check window): `colors` as anchors of a smooth colormap, interpolated
    to CHECK_N and checked for `kind` ("auto" works it out); for
    "qualitative", the colors themselves, every pair. A cvd.Report.

    One function, so the same colors always get the same rating: how many
    levels a plot or a preview cuts the colormap into is reported beside it
    (Colormap Studio's check window), never folded into the rating."""
    from esdtools.core import cvd
    colors = [c for c in colors if c]
    if kind == "qualitative":
        return cvd.check_colormap(colors, kind="qualitative", discrete=True, severity=severity)
    ramp = interpolate_hex_list(colors, CHECK_N)
    return cvd.check_colormap(ramp, kind=kind if kind in cvd.KINDS else "auto",
                              discrete=False, severity=severity)


_CVD_COLOR_RATINGS: Dict[Tuple[Tuple[str, ...], str], "CvdRating"] = {}


def rate_colors(colors, kind: str = "auto") -> CvdRating:
    """Rate any colors (hex strings or RGB(A) rows) as a colormap. Lists of
    hex strings (a colormap from Colormap Studio) are kept once rated."""
    if isinstance(colors, (list, tuple)) and colors and all(isinstance(c, str) for c in colors):
        key = (tuple(c.upper() for c in colors), kind)
        found = _CVD_COLOR_RATINGS.get(key)
        if found is None:
            if len(_CVD_COLOR_RATINGS) > 64:
                _CVD_COLOR_RATINGS.clear()
            found = _CVD_COLOR_RATINGS[key] = _rate_colors(colors, kind)
        return found
    return _rate_colors(colors, kind)


def _rate_colors(colors, kind: str = "auto") -> CvdRating:
    from esdtools.core import cvd
    if not (isinstance(colors, (list, tuple)) and all(isinstance(c, str) for c in colors)):
        colors = cvd.to_hex(cvd.as_rgb(colors))
    colors = [c for c in colors if c]
    if len(colors) < 2:
        return CvdRating("safe", "sequential")
    report = rating_report(colors, kind)
    count = 0
    if report.kind == "qualitative":
        rgb = cvd.as_rgb(colors)
        count = len(rgb) if report.rating == "safe" else _safe_count(rgb)
    return CvdRating(report.rating, report.kind, cvd_reason(report), count)


def _safe_count(rgb: np.ndarray) -> int:
    """How many of the first colors are safe together (0 if not even two)."""
    from esdtools.core import cvd
    best = 0
    for k in range(2, len(rgb) + 1):
        if cvd.check_colormap(rgb[:k], kind="qualitative").rating != "safe":
            break
        best = k
    return best


def cvd_rating(name: str) -> CvdRating:
    """The rating of a named colormap (reversing it changes nothing), kept
    once worked out. This project's own colormaps are rated as they are now."""
    key = (name, studio_revision() if is_studio_name(name) else 0)
    found = _CVD_RATINGS.get(key)
    if found is None:
        kind = cvd_kind_of(name)
        try:
            found = rate_colors(colormap_hex(name, kind), kind)
        except Exception:                      # noqa: BLE001 - an unknown name: no mark
            found = CvdRating("caution", "sequential", "it couldn't be checked")
        _CVD_RATINGS[key] = found
    return found


_WHO = {"normal": "anyone", "protan": "red-blind", "deutan": "green-blind",
        "tritan": "blue-blind"}


def cvd_reason(report) -> str:
    """The main issue of a cvd.Report in a few words ("" if there is none)."""
    order = {"problem": 0, "caution": 1}
    issues = [i for i in report.issues if i.vision != "greyscale"]
    if not issues:
        return ""
    worst = min(order.get(i.level, 2) for i in issues)
    top = [i for i in issues if order.get(i.level, 2) == worst]
    # The issue that says most about the map, when there are several.
    telling = ("sides", "pairs", "neighbours", "lightness", "flat")
    top.sort(key=lambda i: telling.index(i.code) if i.code in telling else len(telling))
    code = top[0].code
    visions = []
    for i in top:
        if i.code == code and i.vision not in visions:
            visions.append(i.vision)
    if "normal" in visions:
        who = "anyone"
    else:
        names = [_WHO[v] for v in visions if v in _WHO]
        if len(names) > 1:
            # "red- and green-blind readers"
            names = [n.replace("-blind", "-") for n in names[:-1]] + names[-1:]
        who = (", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1
               else names[0] if names else "some") + " readers"
    phrases = {
        "sides": f"its two sides look alike to {who}",
        "flat": f"part of it looks flat to {who}",
        "neighbours": f"neighbouring levels look alike to {who}",
        "pairs": f"some of its colors look alike to {who}",
        "lightness": "its lightness goes up and down, which shows bands that aren't there",
    }
    return phrases.get(code, top[0].message.rstrip("."))


def category_allowed(source_key: str, category: str) -> bool:
    """Whether `category` narrows `source_key`'s list: "All" and "Color-blind
    safe" do for every source, matplotlib's categories only for matplotlib."""
    return category in (ALL_CATEGORY, SAFE_CATEGORY) or source_supports_categories(source_key)


def names_for(source_key: str, category: str, exclude: Optional[str] = None) -> List[str]:
    """The colormap names a picker lists for a source and a category."""
    if category == SAFE_CATEGORY:
        base = source_colormap_names(source_key, exclude=exclude)
        return [n for n in base if cvd_rating(n).safe]
    if source_supports_categories(source_key):
        return names_in_category(category)
    return source_colormap_names(source_key, exclude=exclude)


def _installed_names() -> List[str]:
    """Every named colormap installed (not this project's own)."""
    out: List[str] = []
    for source in SOURCES:
        if source.key == STUDIO_SOURCE or not source_available(source.key):
            continue
        out.extend(n for n in source_colormap_names(source.key) if n not in out)
    return out


def safe_alternatives(like=None, kind: str = "sequential", n: int = 3,
                      exclude: Tuple[str, ...] = ()) -> List[str]:
    """Up to `n` installed color-blind safe colormaps of the same `kind`
    (a rainbow gets sequential ones), those looking most like `like` (a
    name or colors) first, and the maps made for this ahead of the rest."""
    from esdtools.core import cvd
    want = "sequential" if kind in ("rainbow", "auto") else kind
    if want == "qualitative":
        return []
    names = [m for m in _installed_names() if m not in exclude]
    candidates = [m for m in names if cvd_rating(m).safe and cvd_rating(m).kind == want]
    if not candidates:
        return []
    if isinstance(like, str):
        try:
            like = get_cmap(like)(np.linspace(0, 1, 16))
        except Exception:                      # noqa: BLE001
            like = None
    ref = None
    if like is not None:
        rgb = cvd.as_rgb(like)
        if len(rgb) >= 2:
            ref = cvd.to_lab(rgb[np.round(np.linspace(0, len(rgb) - 1, 16)).astype(int)])

    def score(m: str) -> float:
        bonus = -6.0 if m in CVD_FAVORITES else 0.0
        if m in ("gray", "Greys", "binary", "gist_gray", "gist_yarg", "bone"):
            bonus += 8.0                        # a grey ramp is a last resort
        if ref is None:
            return bonus + (CVD_FAVORITES.index(m) if m in CVD_FAVORITES else 50)
        lab = cvd.to_lab(cvd.as_rgb(get_cmap(m)(np.linspace(0, 1, 16))))
        return float(cvd.delta_e(ref, lab).mean()) + bonus

    return sorted(candidates, key=score)[:n]
