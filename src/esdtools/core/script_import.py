"""
script_import.py

Read a Python script or Jupyter notebook made outside ESD tools, and find
the plot it makes: which files and variables it reads, which step, level
and average, how each one is drawn (filled, gridded, contour lines,
arrows), the colormap and levels, the map's projection, extent, coastlines,
borders and gridlines, the colorbar and the titles. Load… in Plot Studio
uses it for a script that wasn't exported by ESD tools.

The script is only READ, never run: Python's own parser (ast) turns it into
a tree, and the tree is matched against the usual xarray + matplotlib +
cartopy calls. Nothing in it is executed or imported, so a script from
anyone is safe to open. Whatever isn't understood is listed with its line,
so the student sees what was left out; the plot is built only once they
say so.

Straight-line code is read (a for loop, a function or an if is listed and
skipped). It is a start, not a translator: the usual teaching script
(open, pick, average, draw on a map) comes through; anything cleverer is
listed.

    reading = read_text(source, "my_plot.py")
    reading.layers, reading.projection, reading.notes ...
    plan = layer_plans(reading, base_dir)       # what the window builds

Borrowed: nothing; the calls recognised are those documented by xarray
(open_dataset, sel, isel, mean, plot), matplotlib (contourf, pcolormesh,
contour, quiver, colorbar, set_title, savefig) and Cartopy (ccrs.*,
coastlines, add_feature, gridlines, set_extent).
"""
from __future__ import annotations

import ast
import json
import math
import os
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

#: The calls that open a file (module function names).
OPENERS = {"open_dataset", "open_mfdataset", "open_dataarray", "load_dataset",
           "load_dataarray", "Dataset", "MFDataset"}
#: Drawing calls and the kind of layer each makes.
DRAW_KINDS = {"contourf": "filled", "tricontourf": "filled", "pcolormesh": "gridded",
              "pcolor": "gridded", "imshow": "gridded", "contour": "contour",
              "tricontour": "contour", "quiver": "vector", "barbs": "vector",
              "streamplot": "vector"}
#: ...and the vector style for the vector ones.
VECTOR_STYLES = {"quiver": "quiver", "barbs": "barbs", "streamplot": "streamlines"}
#: cartopy.feature names and the map content they switch on.
FEATURES = {"COASTLINE": "coastlines", "BORDERS": "borders", "LAKES": "lakes",
            "RIVERS": "rivers", "STATES": "borders"}
#: Methods that keep the data as it is, for what the map shows.
PASS_THROUGH = {"squeeze", "load", "compute", "copy", "sortby", "transpose", "astype",
                "persist", "drop_vars", "rename", "chunk", "assign_attrs", "values",
                "data", "to_numpy", "__array__"}
#: Calls that need no note: setting up, showing, printing.
QUIET_CALLS = {"show", "close", "figure", "print", "tight_layout", "subplots_adjust",
               "filterwarnings", "simplefilter", "ion", "ioff", "draw", "pause",
               "display", "set_size_inches", "rc", "use"}


@dataclass
class Note:
    line: str            # where: "12" or "cell 3, line 4"
    text: str            # what it is
    used: bool           # understood and used, or left out


@dataclass
class LayerRead:
    """One drawn layer, as the script makes it."""

    kind: str                                  # filled | gridded | contour | vector
    file: str = ""
    variable: str = ""
    v_variable: str = ""                       # a vector's northward part
    vector_style: str = "quiver"
    time: str = ""                             # as cli.py takes it: "1995-06", "3", "-1"
    level: str = ""                            # "@500" or "3"
    means: List[str] = field(default_factory=list)   # dims averaged over
    settings: Dict[str, Any] = field(default_factory=dict)
    processing: Dict[str, Any] = field(default_factory=dict)   # Pre-process steps
    line: str = ""

    def describe(self) -> str:
        what = {"filled": "Filled", "gridded": "Gridded", "contour": "Contour lines",
                "vector": "Arrows"}.get(self.kind, self.kind)
        var = self.variable + (f", {self.v_variable}" if self.v_variable else "")
        bits = [f"{what} of {var or '(variable not found)'}"]
        if self.file:
            bits.append(f"from {os.path.basename(self.file)}")
        if self.time:
            bits.append(f"time {self.time}" if _is_date(self.time)
                        else f"time step {self.time}")
        if self.level:
            bits.append(f"level {self.level[1:]}" if self.level.startswith("@")
                        else f"level number {self.level}")
        if self.means:
            bits.append("averaged over " + ", ".join(self.means))
        return " ".join(bits)


@dataclass
class Reading:
    layers: List[LayerRead] = field(default_factory=list)
    projection: str = ""                       # the Cartopy class name
    projection_args: Dict[str, Any] = field(default_factory=dict)
    extent: Optional[Tuple[float, float, float, float]] = None   # lon0, lon1, lat0, lat1
    #: The view in the map's own coordinates (set_xlim / set_ylim).
    xlim: Optional[Tuple[float, float]] = None
    ylim: Optional[Tuple[float, float]] = None
    is_global: bool = False
    content: Dict[str, Any] = field(default_factory=dict)
    titles: Dict[str, str] = field(default_factory=dict)
    notes: List[Note] = field(default_factory=list)

    @property
    def understood(self) -> List[Note]:
        return [n for n in self.notes if n.used]

    @property
    def left_out(self) -> List[Note]:
        return [n for n in self.notes if not n.used]


# ---------------------------------------------------------------------------
# Values met in the script
# ---------------------------------------------------------------------------
@dataclass
class _Dataset:
    file: str


@dataclass
class _Data:
    """A variable read from a file, with what was done to it."""

    file: str
    variable: str
    time: str = ""
    level: str = ""
    means: List[str] = field(default_factory=list)
    #: Pre-processing it was given in the script: hiding values (mask_below ...).
    processing: Dict[str, Any] = field(default_factory=dict)


@dataclass
class _Crs:
    name: str
    args: Dict[str, Any]


class _Axes:
    """A map's axes (the plot calls are made on it)."""


@dataclass
class _Drawn:
    layer: LayerRead


@dataclass
class _Colorbar:
    layer: Optional[LayerRead]


_UNKNOWN = object()

#: Names of time and level dimensions, as files usually call them.
TIME_DIMS = {"time", "t", "valid_time", "Time", "TIME"}
LEVEL_DIMS = {"lev", "level", "plev", "pressure", "isobaricInhPa", "depth", "z", "height",
              "pressure_level", "lev_p", "olevel", "deptht"}


def _name(node) -> str:
    """The dotted name of a call's function: 'xr.open_dataset' -> 'open_dataset',
    with the whole of it in _dotted."""
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Name):
        return node.id
    return ""


def _dotted(node) -> str:
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
    return ".".join(reversed(parts))


class _Reader:
    def __init__(self, base_dir: str):
        self.base = base_dir
        self.env: Dict[str, Any] = {}
        self.out = Reading()
        self.where = ""
        self._last_layer: Optional[LayerRead] = None
        self._map_calls = False                # coastlines / gridlines seen
        self.funcs: Dict[str, ast.FunctionDef] = {}
        self._depth = 0                        # functions being read, one in another
        self._returned: Any = None

    # -- notes -----------------------------------------------------------------
    def used(self, text: str):
        self.out.notes.append(Note(self.where, text, True))

    def skipped(self, text: str):
        self.out.notes.append(Note(self.where, text, False))

    # -- values ----------------------------------------------------------------
    def value(self, node) -> Any:
        """What an expression is, as far as the script says without running it."""
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            v = self.value(node.operand)
            return -v if isinstance(v, (int, float)) else _UNKNOWN
        if isinstance(node, ast.Compare) and len(node.ops) == 1:
            a, b = self.value(node.left), self.value(node.comparators[0])
            op = type(node.ops[0])
            if isinstance(a, _Data) and isinstance(b, (int, float)):
                rel = {ast.Lt: "lt", ast.LtE: "lt", ast.Gt: "gt", ast.GtE: "gt"}.get(op)
                return ("cmp", [(rel, float(b))]) if rel else _UNKNOWN
            if isinstance(b, _Data) and isinstance(a, (int, float)):
                rel = {ast.Lt: "gt", ast.LtE: "gt", ast.Gt: "lt", ast.GtE: "lt"}.get(op)
                return ("cmp", [(rel, float(a))]) if rel else _UNKNOWN
            if isinstance(a, str) and isinstance(b, str):
                return {ast.Eq: a == b, ast.NotEq: a != b}.get(op, _UNKNOWN)
            return _UNKNOWN
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
            a, b = self.value(node.left), self.value(node.right)
            if _is_cmp(a) and _is_cmp(b):
                return ("cmp", a[1] + b[1])
            return _UNKNOWN
        if isinstance(node, ast.BinOp):
            a, b = self.value(node.left), self.value(node.right)
            data = a if isinstance(a, _Data) else b if isinstance(b, _Data) else None
            if data is not None:
                op = {ast.Add: "+", ast.Sub: "−", ast.Mult: "×", ast.Div: "÷"}.get(
                    type(node.op), "")
                other = b if data is a else a
                num = f" {op} {other:g}" if isinstance(other, (int, float)) and op else ""
                self.skipped(f"arithmetic on {data.variable or 'the data'}{num}: left out "
                             "(Pre-process › Units and scale does this)")
                return data
            if isinstance(a, str) and isinstance(b, str) and isinstance(node.op, ast.Add):
                return a + b
            if isinstance(a, (int, float)) and isinstance(b, (int, float)):
                try:
                    return {ast.Add: a + b, ast.Sub: a - b, ast.Mult: a * b,
                            ast.Div: a / b if b else _UNKNOWN}.get(type(node.op), _UNKNOWN)
                except Exception:              # noqa: BLE001
                    return _UNKNOWN
            return _UNKNOWN
        if isinstance(node, (ast.List, ast.Tuple)):
            return [self.value(e) for e in node.elts]
        if isinstance(node, ast.Dict):
            return {self.value(k): self.value(v) for k, v in zip(node.keys, node.values, strict=True)
                    if k is not None}
        if isinstance(node, ast.Name):
            return self.env.get(node.id, _UNKNOWN)
        if isinstance(node, ast.JoinedStr):
            parts = []
            for v in node.values:
                got = self.value(v.value) if isinstance(v, ast.FormattedValue) else v.value
                if not isinstance(got, (str, int, float)):
                    return _UNKNOWN
                parts.append(str(got))
            return "".join(parts)
        if isinstance(node, ast.Subscript):
            return self.subscript(node)
        if isinstance(node, ast.Attribute):
            return self.attribute(node)
        if isinstance(node, ast.Call):
            return self.call(node)
        return _UNKNOWN

    def kwargs(self, call: ast.Call) -> Dict[str, Any]:
        return {k.arg: self.value(k.value) for k in call.keywords if k.arg}

    def subscript(self, node: ast.Subscript) -> Any:
        base = self.value(node.value)
        key = self.value(node.slice)
        if isinstance(base, _Dataset) and isinstance(key, str):
            return _Data(base.file, key)
        if isinstance(base, _Dataset) and isinstance(key, list) and key \
                and all(isinstance(k, str) for k in key):
            return _Dataset(base.file)
        if isinstance(base, dict) and key in base:
            return base[key]
        if isinstance(base, list) and isinstance(key, int) and -len(base) <= key < len(base):
            return base[key]
        if isinstance(base, _Data) and isinstance(key, str):
            return _Data(base.file, key)       # da["latitude"]: one of its coordinates
        if isinstance(base, _Data):
            return base                        # (an index: the rest of the data)
        return _UNKNOWN

    def attribute(self, node: ast.Attribute) -> Any:
        if _dotted(node) in ("np.nan", "numpy.nan", "np.NaN", "np.NAN", "math.nan"):
            return float("nan")
        base = self.value(node.value)
        if isinstance(base, _Dataset):
            if node.attr in ("variables", "data_vars", "coords"):
                return base
            if not node.attr.startswith("_") and node.attr not in ("attrs", "dims", "sizes"):
                return _Data(base.file, node.attr)
        if isinstance(base, _Data) and node.attr in PASS_THROUGH:
            return base
        if isinstance(base, _Data) and node.attr == "plot":
            return ("plot", base)              # da.plot.contourf(...)
        owner = _dotted(node.value)
        if owner in ("plt.cm", "cm", "matplotlib.cm", "mpl.cm", "colormaps", "plt.colormaps"):
            return node.attr                   # a colormap by name
        if owner in ("cmocean.cm", "cmo"):
            return f"cmo.{node.attr}"
        if _dotted(node.value) in ("cfeature", "cartopy.feature", "feature") \
                and node.attr.isupper():
            return ("feature", node.attr)
        return _UNKNOWN

    # -- calls -------------------------------------------------------------------
    def call(self, node: ast.Call) -> Any:
        fn = node.func
        name = _name(fn)
        dotted = _dotted(fn)
        if name == "add_geometries":           # (its shapes aren't read: one note)
            self.skipped("a line or shape drawn with add_geometries: Overlays draws lines "
                         "and shapes, Map › Marked lines latitude and longitude lines")
            return None
        args = [self.value(a) for a in node.args]
        kw = self.kwargs(node)
        owner = self.value(fn.value) if isinstance(fn, ast.Attribute) else None

        # A function of the script's own: read through, with its arguments.
        if isinstance(fn, ast.Name) and fn.id in self.funcs:
            return self.run_function(self.funcs[fn.id], args, kw)

        # numpy on the data: still the data (np.asarray(da.values) ...).
        if dotted.startswith(("np.", "numpy.")) and name in (
                "asarray", "array", "squeeze", "ascontiguousarray", "asanyarray",
                "nan_to_num", "ravel") and args and isinstance(args[0], _Data):
            return args[0]
        if name == "where" and dotted.startswith(("np.", "numpy.")) and len(args) == 3:
            cond, hidden, data = args
            if _is_cmp(cond) and isinstance(data, _Data) and isinstance(hidden, float) \
                    and math.isnan(hidden):
                out = _copy(data)
                for rel, v in cond[1]:
                    out.processing["mask_below" if rel == "lt" else "mask_above"] = v
                words = " and ".join(("below " if rel == "lt" else "above ") + f"{v:g}"
                                     for rel, v in cond[1])
                self.used(f"values {words} hidden (Pre-process › Mask by value)")
                return out
            if isinstance(data, _Data):
                self.skipped("np.where(…) on the data: left out")
                return data
        if name in ("masked_less", "masked_greater") and len(args) >= 2 \
                and isinstance(args[0], _Data) and isinstance(args[1], (int, float)):
            out = _copy(args[0])
            key = "mask_below" if name == "masked_less" else "mask_above"
            out.processing[key] = float(args[1])
            self.used(f"values {'below' if key == 'mask_below' else 'above'} {args[1]:g} "
                      "hidden (Pre-process › Mask by value)")
            return out

        # Norms and colormaps made in the script.
        if name == "BoundaryNorm":
            bounds = args[0] if args else kw.get("boundaries")
            if isinstance(bounds, list) and bounds:
                return ("norm-bounds", bounds)
            return _UNKNOWN
        if name in ("Normalize", "TwoSlopeNorm", "LogNorm", "PowerNorm", "SymLogNorm"):
            vmin = kw.get("vmin", args[0] if args else None)
            vmax = kw.get("vmax", args[1] if len(args) > 1 else None)
            return ("norm-range", vmin, vmax, name)
        if name in ("from_list", "ListedColormap", "LinearSegmentedColormap"):
            label = args[0] if args and isinstance(args[0], str) else "a colormap"
            self.skipped(f"a colormap made in the script ({label}): the layer starts from "
                         "viridis; Colormap Studio can make one like it")
            return ("own-cmap", label)

        # The view in the map's own coordinates (as Plot Studio's scripts set it).
        if name in ("set_xlim", "set_ylim"):
            pair = args[0] if len(args) == 1 else args[:2]
            if isinstance(pair, list) and len(pair) == 2 \
                    and all(isinstance(v, (int, float)) for v in pair):
                if name == "set_xlim":
                    self.out.xlim = (float(pair[0]), float(pair[1]))
                else:
                    self.out.ylim = (float(pair[0]), float(pair[1]))
                if self.out.xlim and self.out.ylim:
                    self.used("the map's view (its edges in the map's coordinates)")
            return None
        # The map's frame: ax.spines["geo"].set_edgecolor / set_linewidth / set_visible.
        if isinstance(fn, ast.Attribute) and isinstance(fn.value, ast.Subscript) \
                and _dotted(fn.value.value).endswith("spines"):
            edge = self.out.content.setdefault("edge", {})
            if name == "set_edgecolor" and args and _hex(args[0]):
                edge["outline_color"] = _hex(args[0])
                self.used("the frame's color")
            elif name == "set_linewidth" and args and isinstance(args[0], (int, float)):
                edge["outline_width"] = float(args[0])
                self.used("the frame's width")
            elif name == "set_visible" and args and args[0] is False:
                edge["frame"] = "none"
                self.used("no frame")
            return None
        # Paths: os.path.join and friends, glob patterns kept as they are.
        if dotted in ("os.path.join", "path.join") and args \
                and all(isinstance(a, str) for a in args):
            return os.path.join(*args)
        if name in ("expanduser", "abspath") and args and isinstance(args[0], str):
            return os.path.expanduser(args[0])
        if name in ("str", "Path") and args and isinstance(args[0], str):
            return args[0]

        # Opening a file.
        if name in OPENERS and (dotted.startswith(("xr.", "xarray.", "nc.", "netCDF4.",
                                                   "Dataset", "MFDataset"))
                                or dotted in OPENERS):
            path = args[0] if args else kw.get("filename_or_obj", kw.get("paths"))
            if isinstance(path, list) and path and all(isinstance(p, str) for p in path):
                path = path[0] if len(path) == 1 else os.path.commonprefix(path) + "*"
            if isinstance(path, str):
                file = self.resolve(path)
                self.used(f"opens {os.path.basename(file) or file}")
                if name in ("open_dataarray", "load_dataarray"):
                    return _Data(file, "")
                return _Dataset(file)
            self.skipped(f"opens a file whose name isn't written in the script ({name})")
            return _UNKNOWN

        if name == "slice":
            return ("slice",) + tuple(args)
        if name == "get_cmap" and args and isinstance(args[0], str):
            return args[0]

        # Numbers made with numpy: levels.
        if dotted in ("np.arange", "numpy.arange") and args \
                and all(isinstance(a, (int, float)) for a in args):
            return _arange(*args)
        if dotted in ("np.linspace", "numpy.linspace") and len(args) >= 2 \
                and all(isinstance(a, (int, float)) for a in args[:3]):
            n = int(args[2] if len(args) > 2 else kw.get("num", 50))
            return _linspace(args[0], args[1], n)
        if dotted in ("np.array", "numpy.array", "list") and args and isinstance(args[0], list):
            return args[0]

        # Projections.
        if dotted.startswith(("ccrs.", "crs.", "cartopy.crs.")) and name[:1].isupper():
            return _Crs(name, {k: v for k, v in kw.items() if v is not _UNKNOWN})

        # Axes with a projection.
        if name in ("axes", "subplot", "add_subplot", "add_axes", "GeoAxes"):
            crs = kw.get("projection")
            if isinstance(crs, _Crs):
                self.projection(crs)
                return _Axes()
            return _Axes()
        if name == "subplots":
            sub = kw.get("subplot_kw")
            if isinstance(sub, dict) and isinstance(sub.get("projection"), _Crs):
                self.projection(sub["projection"])
            if any(isinstance(a, int) and a > 1 for a in args) or \
                    any(isinstance(kw.get(k), int) and kw.get(k) > 1 for k in ("nrows", "ncols")):
                self.skipped("several panels in one figure: only the first map's layers are "
                             "read (Plot Studio draws one map)")
            return ["figure", _Axes()]
        if name == "gca":
            return _Axes()

        # On the data: picking and averaging.
        if isinstance(owner, _Data):
            return self.data_method(owner, name, args, kw, node)
        if isinstance(owner, _Dataset):
            if name in ("sel", "isel", "mean", "squeeze") or name in PASS_THROUGH:
                return owner                   # (the variable picked later)
            return _UNKNOWN
        # data.plot.contourf(...)
        if isinstance(owner, tuple) and owner and owner[0] == "plot":
            return self.draw(name, [owner[1]], kw, xarray=True)

        # Drawing on the axes (or with plt).
        if name in DRAW_KINDS:
            data = [a for a in args if isinstance(a, _Data)]
            return self.draw(name, data, kw)

        # The map's features.
        if name == "coastlines":
            self.out.content["coastlines"] = True
            res = args[0] if args else kw.get("resolution")
            if res in ("110m", "50m", "10m"):
                self.out.content["scale"] = res
            self.used("coastlines" + (f" ({res})" if res in ("110m", "50m", "10m") else ""))
            return None
        if name == "add_feature":
            feat = args[0] if args else None
            if isinstance(feat, tuple) and feat[0] == "feature" and feat[1] in FEATURES:
                self.out.content[FEATURES[feat[1]]] = True
                self.used(f"{FEATURES[feat[1]]} ({feat[1].lower()})")
            elif isinstance(feat, tuple) and feat[1] in ("LAND", "OCEAN"):
                self.skipped(f"the {feat[1].lower()} fill: Plot Studio fills land and ocean "
                             "with the map style's colors (Map › Map content)")
            else:
                self.skipped("a map feature that isn't one of coastlines, borders, lakes "
                             "or rivers")
            return None
        if name == "gridlines":
            self.out.content["gridlines"] = True
            labels = kw.get("draw_labels")
            self.out.content["labels"] = bool(labels) if labels is not _UNKNOWN else True
            self.used("gridlines" + (" with labels" if self.out.content["labels"] else ""))
            return ("gridliner",)
        if name == "set_extent":
            box = args[0] if args else kw.get("extents")
            if isinstance(box, list) and len(box) == 4 \
                    and all(isinstance(v, (int, float)) for v in box):
                self.out.extent = tuple(float(v) for v in box)
                self.used("the map's extent: {:g} to {:g}°E, {:g} to {:g}°N".format(*box))
            else:
                self.skipped("set_extent with numbers the script works out")
            return None
        if name == "set_global":
            self.out.is_global = True
            self.used("the whole globe")
            return None

        # The colorbar.
        if name == "colorbar":
            target = args[0] if args else kw.get("mappable")
            layer = target.layer if isinstance(target, _Drawn) else self._last_layer
            if layer is not None:
                layer.settings["colorbar"] = True
                o = kw.get("orientation")
                if o in ("horizontal", "vertical"):
                    layer.settings["cbar_orientation"] = o
                if isinstance(kw.get("label"), str):
                    layer.settings["cbar_label"] = kw["label"]
                self.used("a colorbar" + (f" ({o})" if o in ("horizontal", "vertical") else ""))
            return _Colorbar(layer)
        if name == "set_label" and isinstance(owner, _Colorbar) and owner.layer is not None:
            if args and isinstance(args[0], str):
                owner.layer.settings["cbar_label"] = args[0]
                self.used(f"the colorbar's label: {args[0]}")
            return None

        # Titles.
        if name in ("set_title", "title"):
            text = args[0] if args else kw.get("label")
            loc = kw.get("loc", "center")
            if isinstance(text, str) and loc in ("left", "center", "right"):
                self.out.titles[loc] = text
                self.used(f"the {loc} title: {text}")
            else:
                self.skipped("a title the script works out")
            return None
        if name == "suptitle":
            if args and isinstance(args[0], str):
                self.out.titles.setdefault("center", args[0])
                self.used(f"the title: {args[0]}")
            return None
        if name == "savefig":
            self.skipped("saves the figure to a file: use Save figure in Plot Studio")
            return None
        if name in ("set_xlabel", "set_ylabel", "xlabel", "ylabel"):
            self.skipped("an axis label (a map has none; Map › Axis labels has them)")
            return None
        if name in QUIET_CALLS:
            return None
        self.skipped(f"{dotted or name}(…): not understood")
        return _UNKNOWN

    def data_method(self, d: _Data, name: str, args, kw, node) -> Any:
        if name in PASS_THROUGH:
            return d
        if name == "plot":                     # da.plot(): xarray's pcolormesh
            return self.draw("plot", [d], kw, xarray=True)
        out = _copy(d)
        if name in ("sel", "isel"):
            picks = dict(kw)
            if args and isinstance(args[0], dict):
                picks.update(args[0])
            for dim, v in picks.items():
                if dim in ("method", "tolerance", "drop"):
                    continue
                if dim in TIME_DIMS:
                    t = _time_text(v, name == "isel")
                    if t:
                        out.time = t
                        self.used(f"time step {t}" if name == "isel" else f"time {t}")
                    elif isinstance(v, ast.AST) or v is _UNKNOWN:
                        self.skipped(f"a time the script works out ({name})")
                    else:
                        self.skipped(f"a range of times ({name}): the first step is shown; "
                                     "Load Data › time sets an average over a range")
                elif dim in LEVEL_DIMS:
                    lv = _level_text(v, name == "isel")
                    if lv:
                        out.level = lv
                        self.used(f"level {lv[1:]}" if lv.startswith("@")
                                  else f"level number {lv}")
                    else:
                        self.skipped(f"a level the script works out ({dim})")
                else:
                    self.skipped(f"{name}({dim}=…): Load Data picks the other dimensions")
            return out
        if name in ("mean", "sum", "median"):
            dims = kw.get("dim", args[0] if args else None)
            if isinstance(dims, str):
                dims = [dims]
            if isinstance(dims, list) and all(isinstance(x, str) for x in dims):
                if name != "mean":
                    self.skipped(f"{name} over {', '.join(dims)}: read as a mean")
                for dim in dims:
                    if dim not in out.means:
                        out.means.append(dim)
                self.used("average over " + ", ".join(dims))
            else:
                self.skipped(f"{name}() over every dimension: not a map any more")
            return out
        if name == "groupby" or name == "resample" or name == "rolling":
            self.skipped(f"{name}(…): Pre-process has seasonal means and anomalies")
            return out
        self.skipped(f".{name}(…) on {d.variable or 'the data'}: left out")
        return out

    def draw(self, name: str, data: List[_Data], kw: Dict[str, Any],
             xarray: bool = False) -> Any:
        kind = DRAW_KINDS.get(name, "gridded" if xarray and name == "plot" else "")
        if xarray and name == "plot":
            kind = "gridded"
        if not kind:
            self.skipped(f"draws with {name}(…): not a kind Plot Studio has")
            return _UNKNOWN
        if not data:
            self.skipped(f"{name}(…) of data the script works out")
            return _UNKNOWN
        # The data itself, not its longitudes and latitudes (contourf(lon, lat, z)).
        fields = [x for x in data if x.variable.lower() not in COORD_NAMES] or data
        data = fields
        d = data[-1] if kind != "vector" else data[-2] if len(data) >= 2 else data[0]
        layer = LayerRead(kind=kind, file=d.file, variable=d.variable, time=d.time,
                          level=d.level, means=list(d.means),
                          processing=dict(d.processing), line=self.where)
        if kind == "vector":
            if len(data) >= 2:
                layer.v_variable = data[-1].variable
            layer.vector_style = VECTOR_STYLES.get(name, "quiver")
        s = layer.settings
        cmap = kw.get("cmap")
        if isinstance(cmap, str):
            s["cmap"] = cmap
        levels = kw.get("levels")
        if isinstance(levels, int):
            s["range"], s["level_mode"], s["n_levels"] = "auto", "count", int(levels)
        elif isinstance(levels, list) and levels and all(isinstance(v, (int, float))
                                                         for v in levels):
            s["range"] = "manual"
            s["levels_text"] = ", ".join(f"{v:g}" for v in levels)
        norm = kw.get("norm")
        if isinstance(norm, tuple) and norm and norm[0] == "norm-bounds" \
                and all(isinstance(v, (int, float)) for v in norm[1]):
            s["range"] = "manual"
            s["levels_text"] = ", ".join(f"{v:g}" for v in norm[1])
        elif isinstance(norm, tuple) and norm and norm[0] == "norm-range":
            kw = dict(kw, vmin=norm[1], vmax=norm[2])
            if norm[3] == "LogNorm":
                s["norm"] = "log"
        vmin, vmax = kw.get("vmin"), kw.get("vmax")
        if isinstance(vmin, (int, float)) and isinstance(vmax, (int, float)) \
                and "levels_text" not in s and vmax > vmin:
            n = int(s.get("n_levels") or 12)
            s["range"] = "manual"
            s["levels_text"] = ", ".join(f"{v:g}" for v in _linspace(vmin, vmax, n + 1))
        if isinstance(kw.get("alpha"), (int, float)):
            s["alpha"] = float(kw["alpha"])
        if kw.get("extend") in ("both", "neither", "min", "max"):
            s["extend"] = kw["extend"]
        if kind == "contour":
            colors = _hex(kw.get("colors"))
            if colors:
                s["color"] = colors
            lw = kw.get("linewidths")
            if isinstance(lw, (int, float)):
                s["linewidth"] = float(lw)
        if xarray and kw.get("add_colorbar") is False:
            s["colorbar"] = False
        elif kind in ("filled", "gridded") and not xarray:
            s.setdefault("colorbar", False)   # (plt draws one only when asked)
        self.out.layers.append(layer)
        self._last_layer = layer
        self.used(layer.describe())
        return _Drawn(layer)

    def projection(self, crs: _Crs):
        if not self.out.projection:
            self.out.projection = crs.name
            self.out.projection_args = dict(crs.args)
            self.used(f"the projection: {crs.name}")

    def resolve(self, path: str) -> str:
        if "://" in path:
            return path
        path = os.path.expanduser(path)
        return path if os.path.isabs(path) else os.path.normpath(os.path.join(self.base, path))

    # -- statements ----------------------------------------------------------------
    def statement(self, st: ast.stmt):
        if isinstance(st, (ast.Import, ast.ImportFrom, ast.Pass)):
            return
        if isinstance(st, ast.Expr):
            if isinstance(st.value, ast.Constant):
                return                         # a docstring
            self.value(st.value)
            return
        if isinstance(st, (ast.Assign, ast.AnnAssign)):
            targets = st.targets if isinstance(st, ast.Assign) else [st.target]
            if st.value is None:
                return
            v = self.value(st.value)
            for t in targets:
                self.assign(t, v)
            return
        if isinstance(st, ast.AugAssign):
            return
        if isinstance(st, ast.With):
            for item in st.items:
                v = self.value(item.context_expr)
                if item.optional_vars is not None:
                    self.assign(item.optional_vars, v)
            for inner in st.body:
                self.statement(inner)
            return
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef)):
            self.funcs[st.name] = st           # read when it is called
            return
        if isinstance(st, ast.Return):
            self._returned = self.value(st.value) if st.value is not None else None
            return
        if isinstance(st, ast.If) and _is_main_test(st.test):
            for inner in st.body:              # if __name__ == "__main__": run straight through
                self.statement(inner)
            return
        if isinstance(st, ast.If):
            test = self.value(st.test)
            if test is True or test is False:
                for inner in (st.body if test else st.orelse):
                    self.statement(inner)
                return
        if isinstance(st, ast.If):
            self.skipped("an if whose answer is only known when the script runs: "
                         "skipped")
            return
        what = {ast.For: "a for loop", ast.While: "a while loop", ast.If: "an if",
                ast.FunctionDef: "a function", ast.ClassDef: "a class",
                ast.Try: "a try block"}.get(type(st), type(st).__name__)
        self.skipped(f"{what}: only code run straight through is read")

    def run_function(self, node, args, kw):
        """A function of the script's own, read through as if called: its
        arguments set, its statements read, what it returns."""
        if self._depth >= 8:
            self.skipped(f"{node.name}(…): called too deep to follow")
            return _UNKNOWN
        saved_env, saved_ret, saved_where = dict(self.env), self._returned, self.where
        params = [a.arg for a in node.args.args]
        for i, name in enumerate(params):
            self.env[name] = args[i] if i < len(args) else kw.get(name, _UNKNOWN)
        self._depth += 1
        self._returned = None
        try:
            for inner in node.body:
                self.where = str(getattr(inner, "lineno", "")) if not \
                    saved_where.startswith("cell") else \
                    f"{saved_where.split(',')[0]}, line {getattr(inner, 'lineno', '')}"
                if isinstance(inner, ast.Expr) and isinstance(inner.value, ast.Constant):
                    continue                   # its docstring
                self.statement(inner)
                if isinstance(inner, ast.Return):
                    break
            result = self._returned
        finally:
            self._depth -= 1
            self.env, self._returned, self.where = saved_env, saved_ret, saved_where
        return result

    def assign(self, target, v):
        if isinstance(target, ast.Name):
            self.env[target.id] = v
        elif isinstance(target, (ast.Tuple, ast.List)):
            vals = v if isinstance(v, list) else []
            for i, t in enumerate(target.elts):
                self.assign(t, vals[i] if i < len(vals) else _UNKNOWN)


def _is_cmp(v) -> bool:
    return isinstance(v, tuple) and len(v) == 2 and v[0] == "cmp"


def _is_main_test(test) -> bool:
    """`__name__ == "__main__"`."""
    return (isinstance(test, ast.Compare) and isinstance(test.left, ast.Name)
            and test.left.id == "__name__" and len(test.comparators) == 1
            and isinstance(test.comparators[0], ast.Constant)
            and test.comparators[0].value == "__main__")


def _copy(d: "_Data") -> "_Data":
    return _Data(d.file, d.variable, d.time, d.level, list(d.means), dict(d.processing))


#: Coordinates passed to the drawing calls beside the data.
COORD_NAMES = {"lon", "lat", "longitude", "latitude", "x", "y", "nav_lon", "nav_lat",
               "xlon", "xlat", "rlon", "rlat", "lons", "lats", "glamt", "gphit"}


def _hex(color) -> str:
    """A color as '#RRGGBB' (Matplotlib's names and letters too), or ""."""
    if not isinstance(color, str):
        return ""
    try:
        from matplotlib.colors import to_hex
        return to_hex(color).upper()
    except Exception:                          # noqa: BLE001
        return color.upper() if color.startswith("#") and len(color) == 7 else ""


def _arange(*a) -> List[float]:
    if len(a) == 1:
        start, stop, step = 0, a[0], 1
    elif len(a) == 2:
        start, stop, step = a[0], a[1], 1
    else:
        start, stop, step = a[0], a[1], a[2]
    if not step or (stop - start) / step > 500:
        return []
    out, v, i = [], start, 0
    while (step > 0 and v < stop - 1e-12 * abs(step)) or (step < 0 and v > stop):
        out.append(round(v, 10))
        i += 1
        v = start + i * step
    return out


def _linspace(a: float, b: float, n: int) -> List[float]:
    n = max(2, min(int(n), 500))
    return [round(a + (b - a) * i / (n - 1), 10) for i in range(n)]


def _is_date(text: str) -> bool:
    """A date (or a year: four digits), not a step number."""
    t = (text or "").strip()
    return bool(t) and (not t.lstrip("-").isdigit() or len(t) == 4)


def _time_text(v, index: bool) -> str:
    """A time pick as cli.py's -t takes it."""
    if index and isinstance(v, int):
        return str(v + 1) if v >= 0 else str(v)
    if not index and isinstance(v, str):
        return v.strip()
    return ""


def _level_text(v, index: bool) -> str:
    if index and isinstance(v, int):
        return str(v + 1) if v >= 0 else str(v)
    if not index and isinstance(v, (int, float)) and not isinstance(v, bool):
        return f"@{v:g}"
    return ""


# ---------------------------------------------------------------------------
# Reading a file
# ---------------------------------------------------------------------------
def notebook_cells(text: str) -> List[str]:
    """A notebook's code cells, without the IPython-only lines (%, !)."""
    doc = json.loads(text)
    cells = []
    for cell in doc.get("cells") or []:
        if cell.get("cell_type") != "code":
            continue
        src = cell.get("source") or ""
        src = "".join(src) if isinstance(src, list) else str(src)
        lines = [("" if ln.lstrip().startswith(("%", "!")) else ln) for ln in src.splitlines()]
        cells.append("\n".join(lines))
    return cells


def read_text(text: str, filename: str = "script.py") -> Reading:
    """What the script (or notebook, by its name) draws. Never runs it."""
    base = os.path.dirname(os.path.abspath(filename)) if filename else os.getcwd()
    reader = _Reader(base)
    if str(filename).lower().endswith(".ipynb"):
        try:
            parts = [(f"cell {i}", src) for i, src in enumerate(notebook_cells(text), 1)]
        except ValueError as exc:
            reader.where = ""
            reader.skipped(f"not a notebook that can be read ({exc})")
            return reader.out
    else:
        parts = [("", text)]
    for where, src in parts:
        try:
            tree = ast.parse(src)
        except SyntaxError as exc:
            reader.where = f"{where}, line {exc.lineno}" if where else str(exc.lineno or "")
            reader.skipped(f"Python can't read this part ({exc.msg})")
            continue
        for st in tree.body:
            line = getattr(st, "lineno", 0)
            reader.where = f"{where}, line {line}" if where else str(line)
            try:
                reader.statement(st)
            except RecursionError:
                reader.skipped("too deeply nested to read")
            except Exception as exc:           # noqa: BLE001 - one line, not the whole script
                reader.skipped(f"couldn't read this line ({type(exc).__name__})")
    out = reader.out
    if out.layers and not reader.out.content.get("coastlines"):
        out.content.setdefault("coastlines", False)
    if out.layers:
        out.content.setdefault("gridlines", False)
        out.content.setdefault("labels", False)
    return out


def read_file(path: str) -> Reading:
    with open(path, encoding="utf-8", errors="replace") as fh:
        return read_text(fh.read(), path)


def is_script(path: str) -> bool:
    return str(path).lower().endswith((".py", ".ipynb"))


# ---------------------------------------------------------------------------
# What Plot Studio builds from it
# ---------------------------------------------------------------------------
def layer_args(layer: LayerRead):
    """cli.LayerArgs for a layer (the window resolves it against its file,
    as for the command line: the variable checked, the time and level
    found)."""
    from esdtools.core import cli
    var = layer.variable + (f",{layer.v_variable}" if layer.v_variable else "")
    return cli.LayerArgs(file=layer.file, var=var, time=layer.time, level=layer.level,
                         plot_type=layer.kind if layer.kind != "vector" else "vector",
                         vector_style=layer.vector_style if layer.kind == "vector" else "")


def apply_to_spec(spec, layer: LayerRead, info=None) -> List[str]:
    """The layer's drawing settings and averages on a LayerSpec resolved
    against its file (`info`: the file's data_model.DatasetInfo). Returns
    notes about what couldn't be set."""
    notes: List[str] = []
    spec.plot_type = layer.kind
    if layer.kind == "vector":
        spec.vector_style = layer.vector_style
    spec.settings.update(layer.settings)
    if layer.processing:
        spec.processing = dict(spec.processing or {}, **layer.processing)
    var = None
    if info is not None:
        var = getattr(info, "variables", {}).get(spec.variable)
    for dim in layer.means:
        if var is not None and dim not in (var.dims or ()):
            notes.append(f"{spec.name}: {spec.variable} has no dimension '{dim}' to "
                         "average over")
            continue
        pick: Dict[str, Any] = {"how": "all"}
        if var is not None and dim == var.time_dim and _is_date(layer.time):
            # sel(time="2013-04") then mean("time"): the steps of that date only.
            labels = [lab.text for lab in info.time_labels(dim)]
            idx = [i for i, t in enumerate(labels) if t.startswith(layer.time)]
            if idx:
                pick = {"how": "range", "start": idx[0], "stop": idx[-1]}
        spec.picks = dict(spec.picks or {})
        spec.picks[dim] = pick
    return notes


def map_state(reading: Reading) -> Dict[str, Any]:
    """The Map tab's state (projection, its parameters, the view, what's
    drawn), as map_bridge.normalize takes it. Projections Plot Studio
    hasn't, and parameters it can't set, are left as they are."""
    state: Dict[str, Any] = {"content": dict(reading.content)}
    if not reading.projection:
        return state
    try:
        from esdtools.maps import projections as pj
        spec = pj.spec_for(reading.projection)
    except Exception:                          # noqa: BLE001 - (no Cartopy here)
        return state
    if spec is None or spec.key != reading.projection:
        return state
    params = spec.defaults()
    for p in spec.params:
        v = reading.projection_args.get(p.arg)
        if p.index is not None and isinstance(v, list) and p.index < len(v):
            v = v[p.index]
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            params[p.key] = float(v) / (p.scale or 1.0)
    state.update({"projection": spec.key, "params": params})
    if reading.extent and not reading.is_global:
        try:
            state.update(_fit_box(spec.key, params, reading.extent))
        except Exception:                      # noqa: BLE001 - the whole map then
            pass
    elif reading.xlim and reading.ylim and not reading.is_global:
        try:
            crs = pj.build(spec.key, params)
            zoom, ox, oy = pj.view_from_box(crs, *reading.xlim, *reading.ylim, pad=1.0)
            if all(math.isfinite(v) for v in (zoom, ox, oy)):
                state.update({"zoom": float(zoom), "ox": float(ox), "oy": float(oy)})
        except Exception:                      # noqa: BLE001 - the whole map then
            pass
    return state


def _fit_box(key: str, params: Dict[str, Any], box) -> Dict[str, Any]:
    """zoom, ox, oy that show the lon/lat box (as set_extent does)."""
    import numpy as np
    from esdtools.maps import projections as pj
    lon0, lon1, lat0, lat1 = box
    crs = pj.build(key, params)
    lons, lats = np.meshgrid(np.linspace(lon0, lon1, 61), np.linspace(lat0, lat1, 31))
    pts = crs.transform_points(pj.plate_carree(), lons.ravel(), lats.ravel())
    xs, ys = pts[:, 0], pts[:, 1]
    ok = np.isfinite(xs) & np.isfinite(ys)
    if ok.sum() < 3:
        return {}
    zoom, ox, oy = pj.view_from_box(crs, xs[ok].min(), xs[ok].max(), ys[ok].min(),
                                    ys[ok].max(), pad=1.0)
    if not all(math.isfinite(v) for v in (zoom, ox, oy)):
        return {}
    return {"zoom": float(zoom), "ox": float(ox), "oy": float(oy)}


def figure_options(reading: Reading) -> Dict[str, Any]:
    """The figure's options: its titles."""
    return {"titles": dict(reading.titles)} if reading.titles else {}
