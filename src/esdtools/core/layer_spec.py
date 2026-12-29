"""
layer_spec.py

The plot types, LayerSpec (one layer of the plot), and the defaults that
follow from a layer's data (hatching only, one colorbar for several layers).

Part of what was core/data_model.py, which still offers every name here.
No Qt.
"""
from __future__ import annotations

import re
import uuid
from dataclasses import asdict, dataclass, field
from typing import TYPE_CHECKING, Dict, List, Optional, Tuple

from esdtools.core import lazy

# numpy when first used, not when the window starts (core/lazy.py).
np = lazy.module("numpy")

if TYPE_CHECKING:                        # (annotations only)
    from esdtools.core.variables import VarInfo  # noqa: F401


# ---------------------------------------------------------------------------
# Plot types
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class PlotType:
    key: str
    title: str        # on the card
    subtitle: str     # under the title on the card
    short: str        # in the sidebar, after the variable name


PLOT_TYPES: Dict[str, PlotType] = {
    "filled": PlotType("filled", "Filled contour", "Smooth filled contours", "Filled contour"),
    "gridded": PlotType("gridded", "Gridded", "Color mesh", "Gridded"),
    "contour": PlotType("contour", "Contour", "Line contours", "Contour"),
    "vector": PlotType("vector", "Vector", "Streamlines, arrows, barbs", "Vector"),
}

#: A layer's plot type in a few words, on its buttons in the Plot page's deck
#: (Show layers, Settings for) and beside SETTINGS FOR.
PLOT_TYPE_WORDS = {"filled": "Filled contour", "gridded": "Gridded", "contour": "Contour lines",
                   "vector": "Vectors"}


def plot_type_words(layer: "LayerSpec", view: str = "") -> str:
    """How `layer` is drawn, in a few words: Filled contour, Gridded (Dots, its
    cells drawn as dots: stations), Contour lines, Vectors, or Line plot (a Section or Hovmöller reduced to a line:
    `view` "line", as its LayerData has it). "" for a layer with no plot type."""
    if view == "line":
        return "Line plot"
    if view == "section" and layer.plot_type == "vector":
        return PLOT_TYPE_WORDS["filled"]       # (a Section draws vectors as filled)
    if layer.plot_type == "gridded" and view in ("", "map") and \
            (layer.settings or {}).get("cells") == "dots":
        return "Dots"                          # (Colormap › Grid cells › Dots: stations)
    return PLOT_TYPE_WORDS.get(layer.plot_type, "")


#: What the command line accepts for -p, besides the keys above.
PLOT_TYPE_ALIASES: Dict[str, str] = {
    "filled": "filled", "fill": "filled", "contourf": "filled", "cf": "filled",
    "gridded": "gridded", "grid": "gridded", "pcolormesh": "gridded", "mesh": "gridded",
    "contour": "contour", "contours": "contour", "lines": "contour",
    "vector": "vector", "vectors": "vector", "streamlines": "vector",
    "streamline": "vector", "quiver": "vector", "arrows": "vector", "barbs": "vector",
}
PLOT_TYPE_ORDER = ("gridded", "filled", "contour", "vector")

#: What a layer is drawn against (Load Data, "Plot as").
VIEWS: Dict[str, str] = {
    "map": "Map",
    "section": "Section",
    "hovmoller": "Hovmöller",
}
VIEW_NOTES: Dict[str, str] = {
    "map": "Longitude × latitude, on the map",
    "section": "Any two dimensions (e.g. latitude × depth, an overturning "
               "streamfunction); one dimension gives a line",
    "hovmoller": "Time against one dimension, at a point or averaged over a region",
}
#: A variable with one dimension (a time series, a profile) can also be
#: plotted as a line or as markers: a Section along that dimension (view
#: "section", no vertical axis) whose settings["series"] says which. Load
#: Data shows these beside Hovmöller when the variable has one dimension.
SERIES_VIEWS: Dict[str, str] = {"line": "Line plot", "markers": "Markers"}
VIEW_NOTES.update({
    "line": "Its values along its one dimension, joined by a line",
    "markers": "Its values along its one dimension, a marker at each",
})


def series_dim(var) -> str:
    """The one dimension of `var` longer than one (a time series' time, a
    profile's depth), or "" when it has none or several."""
    if var is None or not getattr(var, "section_ok", False):
        return ""
    long = [d for d in var.dims if var.size_of(d) > 1]
    return long[0] if len(long) == 1 else ""


def shown_view(layer, var) -> str:
    """The Plot as button for this layer: "line" or "markers" for a Section
    of a one-dimension variable drawn as one, else its view."""
    series = (layer.settings or {}).get("series")
    if layer.view == "section" and series in ("line", "markers", "both") and series_dim(var) \
            and not (layer.axes or {}).get("y"):
        return "markers" if series == "markers" else "line"
    return layer.view


def set_series_view(layer, var, key: str) -> None:
    """Plot `layer` as a Line plot or Markers ("line" / "markers"): a
    Section along the variable's one dimension, drawn that way."""
    layer.view = "section"
    layer.axes = {"x": series_dim(var), "y": ""}
    s = layer.settings
    if key == "markers":
        s["series"] = "markers"
    elif s.get("series") not in ("line", "both"):
        s["series"] = "line"
    if layer.plot_type == "vector":
        layer.plot_type = "filled"


#: How the dimensions of a Section or Hovmöller that aren't on an axis are
#: taken (LayerSpec.picks[dim]["how"]).
PICKS = {"one": "One value", "mean": "Mean over a range", "all": "Mean over all"}
#: Where a Section or Hovmöller is taken on the map, when latitude and
#: longitude aren't its axes (LayerSpec.where["mode"]).
WHERE_MODES = {"pick": "Pick each dimension", "point": "At a point",
               "region": "Averaged over a region"}

#: How a vector layer is drawn. The key is what the plot page will switch on.
VECTOR_STYLES: Dict[str, str] = {
    "quiver": "Arrows",
    "streamlines": "Streamlines",
    "barbs": "Barbs",
}

#: A short note for a VarInfo.dim_group key ("2-D", "3-D", "4-D", …),
#: for the Variable list's group headings and the Load Data filter's tooltip.
_DIM_GROUP_NOTES = {"2-D": "one map", "3-D": "maps through time, or levels",
                    "Other": "can't be mapped"}

#: A variable that can't be a Map but can be a Section or Hovmöller (a field
#: like MOC, with an odd mix of dimensions) is put under this heading in the
#: Variable list instead of just being greyed out with a map showing, since
#: it isn't unusable — it just needs a different Plot as.
SECTION_ONLY_GROUP = "Section / Hovmöller only"


def dim_group_note(group: str) -> str:
    if group in _DIM_GROUP_NOTES:
        return _DIM_GROUP_NOTES[group]
    if group == SECTION_ONLY_GROUP:
        return "not a lat × lon map, but can be plotted another way"
    if group.endswith("-D"):
        return "time, levels and more"
    return ""


def dim_group_sort_key(group: str):
    """Sorts '2-D', '3-D', '4-D', '5-D' … in order, then the section-only
    group, with 'Other' (truly unusable) last of all."""
    if group.endswith("-D") and group[:-2].isdigit():
        return (0, int(group[:-2]))
    if group == SECTION_ONLY_GROUP:
        return (1, 0)
    return (2, 0)
DEFAULT_VECTOR_STYLE = "quiver"


# ---------------------------------------------------------------------------
# Layer description
# ---------------------------------------------------------------------------
@dataclass
class LayerSpec:
    """One layer of the plot: which data, which slice, drawn how.

    Indices are 0-based, as passed to ``isel``; the UI shows them 1-based.
    ``level_index`` is None when the variable has no level dimension, or
    when one has not been chosen yet.
    """

    name: str = "Layer 1"
    #: True while the name is the automatic "Layer N", so it can be renumbered
    #: when layers are removed or reordered. Renaming a layer clears it.
    auto_named: bool = True
    path: str = ""
    variable: str = ""
    time_index: int = 0
    level_index: Optional[int] = None
    plot_type: str = "filled"
    #: Vector layers only: the northward component. ``variable`` is eastward.
    v_variable: str = ""
    vector_style: str = "quiver"
    #: Plot-type specific settings, filled in by the plot page.
    settings: dict = field(default_factory=dict)
    #: Switched off on the Plot page: kept, but not drawn.
    visible: bool = True
    #: The Pre-process page's steps (units, scale, anomaly): see preprocess.py.
    processing: dict = field(default_factory=dict)
    #: Shares its timestep with the other layers from the same file that have
    #: this on ("Sync time" on the Load Data page).
    sync_time: bool = True
    #: "map", "section" or "hovmoller" (VIEWS).
    view: str = "map"
    #: Section / Hovmöller: the dimension along each axis, {"x": dim, "y": dim};
    #: "y" empty draws a line. A Hovmöller's x is always time.
    axes: dict = field(default_factory=dict)
    #: Load Data › Grid file: a file with the mesh's cells (core/grid_file.py),
    #: read with this layer's file ("": none, the file's own).
    grid_file: str = ""
    #: The other dimensions: {dim: {"how": "one"|"mean"|"all", "index": i,
    #: "start": i0, "stop": i1}}. Time's "one" is time_index, a level's
    #: level_index. Also used on a map for dimensions besides time and level.
    picks: dict = field(default_factory=dict)
    #: Section / Hovmöller, where latitude and longitude aren't axes:
    #: {"mode": "pick"|"point"|"region", "lat": .., "lon": .., "lat0": .., "lat1": ..,
    #:  "lon0": .., "lon1": ..}.
    where: dict = field(default_factory=dict)
    #: Set while stepping through time with interpolation (timeline.py):
    #: [time_index it belongs to, the other step, its weight 0..1, the time
    #: shown]. Used only while time_index is still that first number.
    time_blend: Optional[list] = None
    #: The file's formulas (variables made from a typed expression, core/formula.py),
    #: {name: {"expr", "units"}}, kept with the layer so a saved plot makes them again.
    formulas: dict = field(default_factory=dict)
    #: A layer made from other layers as the map shows them (core/formula.py):
    #: {"expr": "A - B", "refs": {"A": uid, "B": uid}}, the letters standing
    #: for the layers with those uids. Empty for a layer read from a file.
    combine: dict = field(default_factory=dict)
    #: The layer's own name for good, for formulas of layers (combine) to
    #: point at it whatever it is called and wherever it is in the list.
    uid: str = field(default_factory=lambda: uuid.uuid4().hex[:10])
    #: Added "From same file" as another layer (that layer's uid): its file
    #: follows that layer's when it changes there (app/window.py
    #: _follow_file). Choosing another file here lets go.
    file_from: str = ""

    def is_formula(self) -> bool:
        """A layer made from other layers (combine), not read from a file."""
        return bool(self.combine)

    def is_empty(self) -> bool:
        """Nothing chosen yet: no file and no variable (and no formula)."""
        return not self.path and not self.variable and not self.combine

    def summary(self) -> str:
        """The sidebar subtitle: 'tas • Filled contour'."""
        if self.combine:
            kind = PLOT_TYPES.get(self.plot_type)
            expr = str(self.combine.get("expr") or "").strip() or "a formula of layers"
            return f"{expr} • {kind.short if kind else self.plot_type}"
        var = self.variable or "No variable"
        if self.processing:
            from esdtools.core import preprocess
            if preprocess.is_active(self.processing):
                var += "*"            # changed on the Pre-process page
        if self.view in ("section", "hovmoller"):
            y = (self.axes or {}).get("y", "")
            x = "time" if self.view == "hovmoller" else (self.axes or {}).get("x", "?")
            what = f"{y} × {x}" if y else f"line along {x}"
            return f"{var} • {VIEWS[self.view]} ({what})"
        if self.plot_type == "vector":
            style = VECTOR_STYLES.get(self.vector_style, "").lower()
            return f"{var} • Vector ({style})"
        kind = PLOT_TYPES.get(self.plot_type)
        return f"{var} • {kind.short if kind else self.plot_type}"

    def axis_dims(self, var: "VarInfo") -> Tuple[str, ...]:
        """The dimensions on the plot's axes, (y, x) or (x,) for a line."""
        if self.view == "map":
            return tuple(d for d in (var.y_dim, var.x_dim) if d)
        x = var.time_dim if self.view == "hovmoller" else (self.axes or {}).get("x", "")
        y = (self.axes or {}).get("y", "")
        return (y, x) if y else (x,)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "LayerSpec":
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------
#: Names a variable of the points' names goes by (core/readers.py: station_name).
POINT_NAME_WORDS = ("name", "station", "site", "id")


def point_names(info, var, n: Optional[int] = None):
    """The points' names of an unstructured variable (a station table's
    station_name; any text variable along its points), as a numpy array of
    str, or None."""
    ds = info.dataset
    dim = var.y_dim if var.grid == "unstructured" else None
    if dim is None:
        return None
    best = None
    for name in list(ds.coords) + list(ds.data_vars):
        v = ds[name]
        if v.dims != (dim,) or v.dtype.kind not in "USO" or (n is not None and v.size != n):
            continue
        if any(w in str(name).lower() for w in POINT_NAME_WORDS):
            return np.asarray(v.values).astype(str)
        best = best if best is not None else np.asarray(v.values).astype(str)
    return best


class DataError(Exception):
    """A file could not be opened or read. The message is shown to the user."""


# ---------------------------------------------------------------------------
# Hatching only: a filled or gridded layer drawn as its hatching, no colormap
# ---------------------------------------------------------------------------
#: Names that say a variable is a significance field: p-value, t-value, pval,
#: p_values, tvalue... ("p" alone is too often pressure to count).
_SIGNIFICANCE_NAME = re.compile(r"(?:^|[^a-z])[pt][\s_\-]?val(?:ue)?s?(?:$|[^a-z])")
HATCH_ONLY_KINDS = ("filled", "gridded")


def looks_like_significance(*names: Optional[str]) -> bool:
    """Whether a variable's name (or long name) says it is a p-value or t-value."""
    return any(isinstance(n, str) and _SIGNIFICANCE_NAME.search(n.lower()) for n in names)


def hatching_only(layer: "LayerSpec") -> bool:
    """The layer is drawn as its hatching only (the colormap hidden)."""
    return layer.plot_type in HATCH_ONLY_KINDS and layer.settings.get("shading", True) is False


def set_hatching_only(layer: "LayerSpec", on: bool, auto: bool = False) -> None:
    """Hide (on) or show the layer's colormap. `auto`: set because of its
    variable's name, so a change of variable can undo it; else the user's
    own choice, which is kept."""
    layer.settings["shading"] = not on
    layer.settings["shading_auto"] = bool(auto)


def auto_dots(layer: "LayerSpec", var: Optional["VarInfo"]) -> bool:
    """Stations (a table of places: var.points) on a map: Gridded, each drawn
    as a dot (Colormap › Grid cells › Dots), the first time only (a choice
    made since, or saved with the plot, stays). True when it set them."""
    if var is None or not getattr(var, "points", False) or layer.view != "map":
        return False
    if "cells" in (layer.settings or {}) or layer.plot_type not in ("filled", "gridded"):
        return False
    layer.plot_type = "gridded"
    layer.settings["cells"] = "dots"
    return True


def auto_hatching_only(layer: "LayerSpec", *names: Optional[str]) -> bool:
    """A filled or gridded layer of a p-value or t-value (by its names):
    hatching only, unless the user chose otherwise. Undone when the variable
    changes to another kind. True when something changed."""
    s = layer.settings
    if "shading" in s and not s.get("shading_auto"):
        return False                       # the user's own choice
    want = layer.plot_type in HATCH_ONLY_KINDS and looks_like_significance(*names)
    if want and s.get("shading", True) is not False:
        set_hatching_only(layer, True, auto=True)
        return True
    if not want and s.get("shading_auto"):
        s.pop("shading", None)
        s.pop("shading_auto", None)
        return True
    return False


# ---------------------------------------------------------------------------
# Several filled / gridded layers: one colorbar by default
# ---------------------------------------------------------------------------
SHADED_KINDS = ("filled", "gridded")


def shaded_layers(layers) -> List["LayerSpec"]:
    """The layers drawn as a colored field on the map (filled or gridded,
    shown, with a variable, not hatching only), in layer order. Two of them
    cover each other where they overlap."""
    return [layer for layer in layers
            if layer.plot_type in SHADED_KINDS and layer.visible and layer.variable
            and layer.view == "map" and not hatching_only(layer)]


def default_colorbars(layers) -> List[str]:
    """With several filled / gridded layers, only the first one's colorbar is
    shown unless asked otherwise: a later layer whose colorbar was never set
    (or was set here, "cbar_auto") has it off, the first has it on. A colorbar
    turned on or off by hand stays as set (the Plot page drops "cbar_auto").
    Returns the names of the layers whose colorbar this turned off."""
    off = []
    for k, layer in enumerate(shaded_layers(layers)):
        s = layer.settings
        auto = bool(s.get("cbar_auto"))
        if "colorbar" in s and not auto:
            continue                           # set by hand: kept
        if k == 0:
            if auto:
                s.pop("colorbar", None)        # the first again: shown (the default)
                s.pop("cbar_auto", None)
        else:
            s["colorbar"] = False
            s["cbar_auto"] = True
            off.append(layer.name)
    return off


def clash_note(layers) -> str:
    """A sentence when two or more filled / gridded layers are shown on the
    map ("" otherwise)."""
    shaded = shaded_layers(layers)
    if len(shaded) < 2:
        return ""
    names = ", ".join(layer.name for layer in shaded)
    return (f"{names} are all filled or gridded: drawn on one map they cover each other "
            "where they overlap (Draw order on each layer's tab says which is on top; "
            "Opacity lets one show through). Only the first one's colorbar is shown unless "
            "you turn on another's.")
