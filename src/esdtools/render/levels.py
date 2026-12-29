"""
levels.py

Levels, value range, colormaps and norms. Plain functions of numbers
and settings, so they are tested without drawing a map.

Part of map_render (see map_render.py for the whole).
"""
from __future__ import annotations

import math
import re
from typing import Any, Dict, List, Optional, Sequence, Tuple

import numpy as np

from esdtools.render.defaults import MAX_LEVELS
from esdtools.render.layer_data import LayerData


# ---------------------------------------------------------------------------
# Pure helpers: levels, range, colormaps
# ---------------------------------------------------------------------------
_RANGE_ITEM = re.compile(r"^\s*([-+]?[\d.eE+-]+)\s*:\s*([-+]?[\d.eE+-]+)\s*:\s*([-+]?[\d.eE+-]+)\s*$")


def parse_tick_labels(text: str) -> Tuple[List[Tuple[float, str]], str]:
    """Colorbar ticks with words of their own: "0 = dry, 10 = wet".

    Pairs are `value = label`, separated by commas, or by semicolons or new
    lines when a label needs a comma of its own. A value alone keeps its
    number as the label. Returns ([(value, label), ...] sorted, error).
    """
    text = (text or "").strip()
    if not text:
        return [], ""
    if "\n" in text or ";" in text:
        parts = [p for chunk in text.splitlines() for p in chunk.split(";")]
    else:
        parts = text.split(",")
    out: Dict[float, str] = {}
    for part in parts:
        part = part.strip()
        if not part:
            continue
        value, sep, label = part.partition("=")
        if not sep:
            value, sep, label = part.partition(":")
        try:
            v = float(value.strip())
        except ValueError:
            return [], f"“{part}”: start with a number, like 0 = dry"
        if not math.isfinite(v):
            return [], f"“{part}”: that number can't be used"
        out[v] = label.strip() if sep else f"{v:g}"
    return sorted(out.items()), ""


def _np_namespace():
    """numpy as typed levels may use it: the functions that make runs of
    numbers, each refusing to make more than MAX_LEVELS of them."""
    import types as _types

    def _count(n):
        n = int(n)
        if n > MAX_LEVELS:
            raise ValueError(f"more than {MAX_LEVELS} levels")
        return n

    def linspace(start, stop, num=50, endpoint=True):
        return np.linspace(start, stop, _count(num), endpoint=endpoint)

    def logspace(start, stop, num=50, endpoint=True, base=10.0):
        return np.logspace(start, stop, _count(num), endpoint=endpoint, base=base)

    def geomspace(start, stop, num=50, endpoint=True):
        return np.geomspace(start, stop, _count(num), endpoint=endpoint)

    def arange(*args):
        start, stop, step = (0.0, args[0], 1.0) if len(args) == 1 else (
            args[0], args[1], args[2] if len(args) > 2 else 1.0)
        if step == 0:
            raise ValueError("arange's step can't be 0")
        _count(max(0, math.ceil((stop - start) / step)))
        return np.arange(*args)

    safe = dict(linspace=linspace, logspace=logspace, geomspace=geomspace, arange=arange)
    for name in ("array", "concatenate", "hstack", "append", "round", "around", "sort",
                 "unique", "flip", "abs", "sqrt", "exp", "log", "log10", "log2", "sign",
                 "floor", "ceil", "sin", "cos", "tan", "cumsum", "diff"):
        safe[name] = getattr(np, name)
    safe.update(pi=np.pi, e=np.e)
    return _types.SimpleNamespace(**safe)


_EXPR_NODES = None


def eval_numbers(text: str) -> List[float]:
    """Numbers from a numpy-style expression such as "np.linspace(0, 10, 11)",
    "np.arange(-10, 11, 2) * 0.5" or "[1, 2, 5] + list(np.arange(10, 60, 10))".
    Only arithmetic, lists and np.<a few functions that make numbers> are
    allowed (checked before running): no names, attributes or calls beyond
    those. Raises ValueError with a readable message."""
    import ast
    global _EXPR_NODES
    if _EXPR_NODES is None:
        _EXPR_NODES = (ast.Expression, ast.Call, ast.Attribute, ast.Name, ast.Load,
                       ast.Constant, ast.UnaryOp, ast.UAdd, ast.USub, ast.BinOp, ast.Add,
                       ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow,
                       ast.List, ast.Tuple, ast.keyword)
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"can't read “{text.strip()}” ({exc.msg})") from None
    ns = _np_namespace()
    for node in ast.walk(tree):
        if not isinstance(node, _EXPR_NODES):
            raise ValueError(f"“{type(node).__name__}” isn't allowed here: only numbers, "
                             "arithmetic, [lists] and np.linspace / np.arange / ...")
        if isinstance(node, ast.Name) and node.id not in ("np", "numpy", "list", "range",
                                                          "pi"):
            raise ValueError(f"unknown name “{node.id}” (use np.…)")
        if isinstance(node, ast.Attribute):
            if not (isinstance(node.value, ast.Name) and node.value.id in ("np", "numpy")) \
                    or not hasattr(ns, node.attr):
                raise ValueError(f"np.{node.attr} isn't one of the functions allowed here "
                                 "(linspace, arange, logspace, geomspace, array, "
                                 "concatenate, round, …)")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise ValueError("only numbers can be used")
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Pow) and \
                isinstance(node.right, ast.Constant) and abs(float(node.right.value)) > 64:
            raise ValueError("that power is too large")

    def _range(*args):
        if len(range(*[int(a) for a in args])) > MAX_LEVELS:
            raise ValueError(f"more than {MAX_LEVELS} levels")
        return range(*[int(a) for a in args])

    def _list(x=()):
        return list(np.ravel(np.asarray(x, dtype=float)))

    env = {"__builtins__": {}, "np": ns, "numpy": ns, "list": _list, "range": _range,
           "pi": np.pi}
    try:
        with np.errstate(all="ignore"):
            out = eval(compile(tree, "<levels>", "eval"), env)  # noqa: S307 - checked above
        arr = np.ravel(np.asarray(out, dtype=float))
    except ValueError:
        raise
    except Exception as exc:                   # noqa: BLE001 - shown to the user
        raise ValueError(f"can't work out “{text.strip()}”: {exc}") from None
    if arr.size > MAX_LEVELS:
        raise ValueError(f"more than {MAX_LEVELS} levels")
    return [float(v) for v in arr if np.isfinite(v)]


def _split_top(text: str) -> List[str]:
    """Split at commas, semicolons and new lines that aren't inside (...) or [...]."""
    parts, depth, cur = [], 0, []
    for ch in text:
        if ch in "([":
            depth += 1
        elif ch in ")]":
            depth = max(0, depth - 1)
        if ch in ",;\n" and depth == 0:
            parts.append("".join(cur))
            cur = []
        else:
            cur.append(ch)
    parts.append("".join(cur))
    return parts


def parse_levels(text: str) -> Tuple[List[float], str]:
    """Levels typed by hand. Returns (sorted unique levels, error message).

    Numbers are separated by commas or spaces. `start:step:stop` adds an
    evenly spaced run, stop included: "0:5:50" is 0, 5, ... 50. A numpy
    expression adds its numbers: "np.linspace(0, 10, 11)", "np.arange(1, 11, 1)",
    "np.logspace(-2, 2, 5)", "np.arange(-10, 11, 2) * 0.5", and they mix:
    "-5, np.arange(0, 50, 10), 100".
    """
    values: List[float] = []
    for chunk in _split_top(text or ""):
        chunk = chunk.strip()
        if not chunk:
            continue
        if re.search(r"[A-Za-z_(\[]", chunk) and not re.fullmatch(
                r"[-+]?[\d.]+[eE][-+]?\d+", chunk):
            try:
                values.extend(eval_numbers(chunk))
            except ValueError as exc:
                return [], str(exc)
            if len(values) > MAX_LEVELS:
                return [], f"more than {MAX_LEVELS} levels"
            continue
        m = _RANGE_ITEM.match(chunk)
        if m:
            try:
                start, step, stop = (float(g) for g in m.groups())
            except ValueError:
                return [], f"can't read “{chunk}”"
            if step == 0 or (stop - start) / step < 0:
                return [], f"“{chunk}” never reaches its end; check the step's sign"
            n = int(math.floor((stop - start) / step + 1e-9)) + 1
            if n > MAX_LEVELS:
                return [], f"“{chunk}” makes more than {MAX_LEVELS} levels"
            values.extend(start + step * i for i in range(n))
            continue
        for word in chunk.split():
            try:
                values.append(float(word))
            except ValueError:
                return [], f"can't read “{word}” as a number"
    levels = sorted(set(round(v, 12) for v in values))
    if len(levels) > MAX_LEVELS:
        return [], f"more than {MAX_LEVELS} levels"
    return levels, ""


def centers_to_edges(centers: Sequence[float]) -> np.ndarray:
    """Box edges for boxes centred on `centers`: halfway between neighbours,
    and half a step beyond each end."""
    c = np.asarray(sorted(centers), dtype=float)
    if c.size == 1:
        return np.array([c[0] - 0.5, c[0] + 0.5])
    mids = (c[:-1] + c[1:]) / 2
    return np.concatenate([[c[0] - (mids[0] - c[0])], mids, [c[-1] + (c[-1] - mids[-1])]])


def manual_levels(s: Dict[str, Any]) -> Tuple[Optional[np.ndarray], Optional[np.ndarray]]:
    """(edges, ticks) from the typed levels, or (None, None) if unusable."""
    levels, error = parse_levels(s.get("levels_text", ""))
    if error:
        return None, None
    if s.get("levels_as") == "centers" and len(levels) >= 1:
        return centers_to_edges(levels), np.asarray(levels)
    if len(levels) >= 2:
        return np.asarray(levels), None
    return None, None


_MINMAX: Dict[int, tuple] = {}


def finite_minmax(z) -> Optional[Tuple[float, float]]:
    """(min, max) of the finite values, or None; remembered per array.

    Every redraw needs a layer's range (levels, arrows on the colorbar), and
    scanning a large field for it each time adds up; the arrays themselves
    never change once read.
    """
    import weakref

    arr = np.asarray(z)
    hit = _MINMAX.get(id(arr))
    if hit is not None and hit[0]() is arr:
        return hit[1]
    result = _scan_minmax(arr)
    try:
        _MINMAX[id(arr)] = (weakref.ref(arr), result)
        if len(_MINMAX) > 64:
            for key in [k for k, v in _MINMAX.items() if v[0]() is None]:
                del _MINMAX[key]
    except TypeError:
        pass
    return result


def _scan_minmax(arr: np.ndarray) -> Optional[Tuple[float, float]]:
    """(min, max) of the finite values: numpy's nanmin and nanmax, which
    read the field without making a copy of its finite values first; the
    copy only when there are infinities to leave out."""
    if arr.size == 0:
        return None
    if arr.dtype.kind != "f":
        return float(arr.min()), float(arr.max())
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)      # all missing
        lo, hi = float(np.nanmin(arr)), float(np.nanmax(arr))
    if np.isnan(lo):
        return None
    if np.isfinite(lo) and np.isfinite(hi):
        return lo, hi
    finite = arr[np.isfinite(arr)]
    return (float(finite.min()), float(finite.max())) if finite.size else None


#: Ends: how much of each tail the colorbar leaves out (percent of the grid
#: points), so a few extreme values don't stretch it: 0 = the minimum and
#: maximum; 2 = the 2nd to the 98th percentile; 5 = the 5th to the 95th.
TAILS = (0.0, 2.0, 5.0)


def _tails(s: Dict[str, Any]) -> float:
    try:
        t = float(s.get("tails") or 0.0)
    except (TypeError, ValueError):
        return 0.0
    return t if 0.0 < t < 50.0 else 0.0


def percentile_range(z: np.ndarray, tails: float) -> Optional[Tuple[float, float]]:
    """(the `tails`th, the (100 − `tails`)th percentile) of the finite values
    (masked ones left out), or None when there are none."""
    arr = np.ma.compressed(z) if np.ma.isMaskedArray(z) else np.asarray(z).ravel()
    if arr.dtype.kind not in "fiu":
        return None
    arr = arr[np.isfinite(arr)]
    if not arr.size:
        return None
    lo, hi = np.percentile(arr, [tails, 100.0 - tails])
    return float(lo), float(hi)


def value_range(z: np.ndarray, s: Dict[str, Any]) -> Tuple[float, float]:
    """(lo, hi) for a field: its extremes (or, with Ends, percentiles: the
    5th to the 95th, say), centred on zero, or the typed levels'."""
    mode = s.get("range", "auto")
    held = s.get("_held_range")
    if held and mode in ("auto", "symmetric") and len(held) == 2:
        # "Hold the colors" while stepping through time: the range of the step
        # it was held at (the Plot page's time bar, the Movie page).
        return float(held[0]), float(held[1])
    mm = finite_minmax(z)
    lo, hi = mm if mm is not None else (0.0, 1.0)
    tails = _tails(s) if mode in ("auto", "symmetric") else 0.0
    if tails and mm is not None:
        # Ends › 5th–95th: the percentiles, not the extremes (the colorbar's
        # arrows take what is beyond). Symmetric: of each side as chosen below.
        pr = percentile_range(z, tails)
        if pr is not None:
            lo, hi = pr
    if mode == "manual":
        edges, _ticks = manual_levels(s)
        if edges is not None:
            return float(edges[0]), float(edges[-1])
    elif mode == "symmetric":
        which = s.get("sym_mode", "absmax")
        if which == "max":
            m = abs(hi)
        elif which == "min":
            m = abs(lo)
        elif which == "value" and s.get("sym_value"):
            m = abs(float(s["sym_value"]))
        elif tails and mm is not None:
            # Larger side, from the percentiles: the (100 − tails)th percentile
            # of the size of the values (|z|), as is usual for anomalies.
            arr = np.ma.compressed(z) if np.ma.isMaskedArray(z) else np.asarray(z).ravel()
            arr = np.abs(arr[np.isfinite(arr)]) if arr.dtype.kind in "fiu" else arr[:0]
            m = float(np.percentile(arr, 100.0 - tails)) if arr.size else max(abs(lo), abs(hi))
        else:
            m = max(abs(lo), abs(hi))
        m = m or 1.0
        return -m, m
    if hi <= lo:
        hi = lo + 1.0
    return lo, hi


def levels_and_ticks(z: np.ndarray, s: Dict[str, Any]) -> Tuple[np.ndarray, Optional[np.ndarray]]:
    """Level edges, and where the colorbar ticks go (None: at the edges)."""
    from matplotlib.ticker import MaxNLocator

    mode = s.get("range", "auto")
    if mode == "manual":
        edges, ticks = manual_levels(s)
        if edges is not None:
            return edges, ticks
    lo, hi = value_range(z, s)
    spaced = interval_levels(lo, hi, s)
    if spaced is not None:
        return spaced, None
    n = max(2, min(MAX_LEVELS, int(s.get("n_levels", 12))))
    if mode == "symmetric":
        # Exactly the chosen extreme at each end, with zero on a level.
        n += n % 2
        return np.linspace(lo, hi, n + 1), None
    if mode == "auto":
        levels = MaxNLocator(n).tick_values(lo, hi)
        if len(levels) >= 3:
            return levels, None
    return np.linspace(lo, hi, n + 1), None


#: The fewest level edges a typed Spacing may give before it is set aside.
MIN_SPACED_LEVELS = 3


def interval_levels(lo: float, hi: float, s: Dict[str, Any]) -> Optional[np.ndarray]:
    """Levels every `interval` from lo to hi (Spacing), or None when Spacing
    isn't chosen or doesn't fit this range.

    A spacing is typed in the units the data had then. Change the units on
    the Pre-process page (K to degC is fine; kg m-2 s-1 to mm/day is not) and
    the same spacing can ask for thousands of levels, or for a single one.
    Rather than cut the levels off part way up the data (the rest of the map
    in one color), or leave the whole map in one band, the automatic levels
    (Number of levels) are used until the spacing fits again.
    """
    interval = s.get("interval")
    if s.get("level_mode") != "interval" or not interval:
        return None
    try:
        step = float(interval)
    except (TypeError, ValueError):
        return None
    if not (step > 0 and math.isfinite(step) and math.isfinite(lo) and math.isfinite(hi)):
        return None
    start = math.floor(lo / step) * step
    needed = int(math.ceil((hi - start) / step)) + 1
    if needed > MAX_LEVELS:
        return None
    levels = start + step * np.arange(needed + 1)
    levels = levels[levels <= hi + step * 0.5]
    if levels.size < MIN_SPACED_LEVELS:
        return None
    return levels


def spacing_set_aside(z: np.ndarray, s: Dict[str, Any]) -> bool:
    """Spacing is chosen but doesn't fit the data's range (see interval_levels)."""
    if s.get("range", "auto") == "manual" or s.get("level_mode") != "interval":
        return False
    try:
        if not (s.get("interval") and float(s["interval"]) > 0):
            return False
    except (TypeError, ValueError):
        return False
    lo, hi = value_range(z, s)
    return interval_levels(lo, hi, s) is None


def levels_for(z: np.ndarray, s: Dict[str, Any]) -> np.ndarray:
    return levels_and_ticks(z, s)[0]


def auto_extend(z: np.ndarray, levels_lo: float, levels_hi: float) -> str:
    """Arrows on the colorbar only where the data really runs past the levels."""
    mm = finite_minmax(z)
    if mm is None:
        return "neither"
    below, above = mm[0] < levels_lo, mm[1] > levels_hi
    return {(True, True): "both", (True, False): "min",
            (False, True): "max"}.get((below, above), "neither")


_PACKAGE_FOR_PREFIX = (("cmo.", "cmocean.cm"), ("cmc.", "cmcrameri.cm"),
                       ("cet_", "colorcet"), ("cmr.", "cmasher"))

#: seaborn registers these (no prefix) when it is imported.
SEABORN_CMAPS = ("rocket", "mako", "flare", "crest", "vlag", "icefire")


def cmap_package(name: str) -> Optional[str]:
    """The module to import so that colormap `name` is registered, or None
    for matplotlib's own."""
    if not isinstance(name, str):
        return None
    base = name[:-2] if name.endswith("_r") else name
    if base in SEABORN_CMAPS:
        return "seaborn"
    for prefix, module in _PACKAGE_FOR_PREFIX:
        if name.startswith(prefix):
            return module
    return None


def make_cmap(spec: Any, reverse: bool = False):
    """A matplotlib colormap from a name, or from Colormap Studio's colors."""
    import importlib

    import matplotlib as mpl
    from matplotlib.colors import LinearSegmentedColormap

    cmap = None
    if isinstance(spec, dict) and len(spec.get("colors") or []) >= 2:
        colors = spec["colors"]
        # Continuous, always (see fields.STUDIO_CMAP_N): the colors are
        # blended between, never a staircase of len(colors) steps.
        cmap = LinearSegmentedColormap.from_list(spec.get("name") or "custom", colors,
                                                 N=max(256, len(colors)))
    elif isinstance(spec, str):
        name = spec
        module = cmap_package(name)
        if name not in mpl.colormaps and module:
            try:
                importlib.import_module(module)       # registers its colormaps
            except Exception:                         # noqa: BLE001
                pass
        if name in mpl.colormaps:
            cmap = mpl.colormaps[name]
    if cmap is None:
        cmap = mpl.colormaps["viridis"]
    return cmap.reversed() if reverse else cmap


def cmap_label(spec: Any) -> str:
    if isinstance(spec, dict):
        return f"{spec.get('name') or 'custom'} (Colormap Studio)"
    return str(spec)


#: The reference arrow's text unless one is typed: its length and units.
KEY_LABEL_DEFAULT = "{length} {unit}"


def fill_units(text: str, units: str, var: str = "", long_name: str = "") -> str:
    """{unit} (or {units}) in a label filled in with the layer's units, as
    they are after the Pre-process page (so "in degC" gives degC); {var}
    with the variable's name ("tas", as in the titles) and {long_name} with
    its long name ("Near-Surface Air Temperature"), when given."""
    text = text or ""
    if "{" not in text:
        return text
    out = text.replace("{var}", var or "").replace("{long_name}", long_name or var or "")
    out = out.replace("{units}", units or "").replace("{unit}", units or "")
    return re.sub(r"\s*\[\s*\]", "", out).strip()   # "Speed []" without units: "Speed"


def key_label(value: float, units: str, s: Dict[str, Any]) -> str:
    """The reference arrow's text: typed, or "{length} {unit}" ('5 m/s').
    {length} (or {value}) is the arrow's length (the Length box, or the one
    picked for it) and {unit} (or {units}) the vectors' units."""
    text = (s.get("key_label") or "").strip() or KEY_LABEL_DEFAULT
    text = text.replace("{length}", f"{value:g}").replace("{value}", f"{value:g}")
    return fill_units(text, units)


def _positive_floor(z: np.ndarray, hi: float) -> float:
    finite = np.asarray(z, dtype=float)
    finite = finite[np.isfinite(finite) & (finite > 0)]
    return float(finite.min()) if finite.size else max(hi * 1e-3, 1e-12)


_MIDPOINT = None


def midpoint_norm_class():
    """matplotlib's "manually implement two linear ranges" example, as a class.

    vmin maps to 0, vcenter to `at` (0.5 by default), vmax to 1, linearly in
    between: like TwoSlopeNorm, but the center can sit anywhere on the
    colormap, and it has an inverse so colorbars work.
    """
    global _MIDPOINT
    if _MIDPOINT is None:
        from matplotlib.colors import Normalize

        class MidpointNormalize(Normalize):
            def __init__(self, vmin=None, vmax=None, vcenter=None, at=0.5, clip=False):
                self.vcenter = vcenter
                self.at = at
                super().__init__(vmin, vmax, clip)

            def _points(self):
                lo, hi = float(self.vmin), float(self.vmax)
                c = float(self.vcenter) if self.vcenter is not None else (lo + hi) / 2
                eps = (hi - lo) * 1e-9 or 1e-12
                c = min(max(c, lo + eps), hi - eps)
                at = min(max(float(self.at), 1e-6), 1 - 1e-6)
                return [lo, c, hi], [0.0, at, 1.0]

            def __call__(self, value, clip=None):
                x, y = self._points()
                data = np.ma.asarray(value)
                out = np.interp(np.ma.getdata(data), x, y, left=-np.inf, right=np.inf)
                return np.ma.masked_array(out, mask=np.ma.getmaskarray(data))

            def inverse(self, value):
                x, y = self._points()
                return np.interp(value, y, x, left=-np.inf, right=np.inf)

        _MIDPOINT = MidpointNormalize
    return _MIDPOINT


def make_norm(s: Dict[str, Any], lo: float, hi: float, z: Optional[np.ndarray] = None):
    """The matplotlib norm for a layer's "norm" setting over [lo, hi]."""
    from matplotlib import colors as mcolors

    kind = s.get("norm", "linear")
    if hi <= lo:
        hi = lo + 1.0
    if kind == "log":
        if lo <= 0:
            lo = _positive_floor(z if z is not None else np.array([hi]), hi)
        return mcolors.LogNorm(lo, max(hi, lo * 10))
    if kind == "symlog":
        thresh = s.get("norm_linthresh")
        if not thresh or float(thresh) <= 0:
            thresh = max(abs(lo), abs(hi)) / 100.0 or 1.0
        return mcolors.SymLogNorm(float(thresh), vmin=lo, vmax=hi, base=10)
    if kind == "power":
        return mcolors.PowerNorm(float(s.get("norm_gamma") or 0.5), vmin=lo, vmax=hi)
    if kind == "twoslope":
        center = float(s.get("norm_center") or 0.0)
        if not lo < center < hi:
            center = (lo + hi) / 2.0
        return mcolors.TwoSlopeNorm(center, vmin=lo, vmax=hi)
    if kind == "midpoint":
        return midpoint_norm_class()(lo, hi, float(s.get("norm_center") or 0.0),
                                     float(s.get("norm_at") if s.get("norm_at") is not None
                                           else 0.5))
    return mcolors.Normalize(lo, hi)


#: Typed in the Colorbar card's Ticks box: a tick (and its number) at every
#: level, the edges of the colorbar's boxes (the Levels the colors use).
TICKS_AT_LEVELS = "levels"
_AT_LEVELS_WORDS = {"levels", "level", "every level", "at levels", "at every level", "all",
                    "every", "each"}


def ticks_at_levels(text: str) -> bool:
    """Whether the typed ticks say "at every level" ("levels"; "all" and
    "every" are understood too)."""
    return " ".join(str(text or "").lower().split()) in _AT_LEVELS_WORDS


# levels[start:stop:step], as Python slices a list (each part optional).
_LEVELS_SLICE = re.compile(r"^\s*(?:levels?|all|every)\s*\[\s*(-?\d+)?\s*:\s*(-?\d+)?\s*"
                           r"(?::\s*(-?\d+)?\s*)?\]\s*$", re.I)


def levels_slice(text: str) -> Optional[slice]:
    """The typed ticks as a slice of the levels, Python's way (from 0):
    levels[1::10] every 10th level from the 2nd, levels[::5] every 5th from
    the first, levels[2:-2] all but two at each end. None if not one (or a
    step of 0)."""
    m = _LEVELS_SLICE.match(str(text or ""))
    if not m:
        return None
    start, stop, step = (int(g) if g not in (None, "") else None for g in m.groups())
    if step == 0:
        return None
    return slice(start, stop, step)


def typed_ticks(s: Dict[str, Any], levels=None) -> Optional[np.ndarray]:
    """The colorbar's typed ticks: numbers, or "levels" (every level of
    `levels`), or a slice of them (levels[1::10]), or None (automatic)."""
    text = s.get("cbar_ticks") or ""
    have = levels is not None and len(levels)
    if ticks_at_levels(text):
        return np.asarray(levels, dtype=float) if have else None
    part = levels_slice(text)
    if part is not None:
        return np.asarray(levels, dtype=float)[part] if have else None
    values, error = parse_levels(text)
    return np.asarray(values) if values and not error else None


def ticks_in_range(ticks: Optional[np.ndarray], levels) -> Optional[np.ndarray]:
    """Typed colorbar ticks that fall within the colorbar's range. When the
    range is narrowed, ticks off its ends are dropped; with fewer than two
    left, the colorbar ticks itself (None)."""
    if ticks is None or len(levels) < 2:
        return ticks
    lo, hi = float(np.min(levels)), float(np.max(levels))
    tol = 1e-9 * max(abs(hi - lo), 1e-300)
    t = np.asarray(ticks, dtype=float)
    kept = t[(t >= lo - tol) & (t <= hi + tol)]
    return kept if kept.size >= 2 else None


def log_levels(z: np.ndarray, s: Dict[str, Any], lo: float, hi: float) -> np.ndarray:
    """Levels evenly spaced in log10 (for the log scaling, when not typed)."""
    if lo <= 0:
        lo = _positive_floor(z, hi)
    hi = max(hi, lo * 10)
    n = max(2, min(MAX_LEVELS, int(s.get("n_levels", 12))))
    raw = np.geomspace(lo, hi, n + 1)
    # Two significant figures: 0.013, 0.035, 0.095 ... rather than 0.01327...
    tidy = np.unique([float(f"{v:.2g}") for v in raw])
    return tidy if tidy.size >= 3 else raw


def field_levels(d: LayerData) -> Tuple[np.ndarray, Optional[np.ndarray], str]:
    """(levels, ticks, extend) a filled or gridded layer is drawn with.

    The one place they are worked out: drawing, the layer tab's "Levels
    used" and the exported script all ask here.
    """
    s = d.settings
    ref = d.whole.z                 # levels from the whole field, not the part on screen
    levels, ticks = levels_and_ticks(ref, s)
    scaling = s.get("norm", "linear")
    if scaling == "log" and s.get("range") != "manual":
        levels, ticks = log_levels(ref, s, float(levels[0]), float(levels[-1])), None
    elif scaling == "log" and levels[0] <= 0:
        levels = levels[levels > 0] if (levels > 0).sum() >= 2 else log_levels(
            ref, s, float(levels[0]), float(levels[-1]))
    extend = s.get("extend", "auto")
    if extend == "auto":
        extend = auto_extend(ref, levels[0], levels[-1])
    return np.asarray(levels, dtype=float), ticks, extend


def contour_levels(d: LayerData) -> np.ndarray:
    """The levels a contour layer draws its lines at."""
    s = d.settings
    if s.get("no_contours"):
        return np.asarray([], dtype=float)     # No contours (any range, Manual too)
    if s.get("range") == "manual":
        typed, err = parse_levels(s.get("levels_text", ""))
        if len(typed) >= 1:
            return np.asarray(typed, dtype=float)
        if not err:
            # Manual with every level taken out: no lines (but the
            # highlighted ones, drawn on their own). It used to fall back to
            # the automatic levels, so lines nobody asked for (±0.3) appeared.
            return np.asarray([], dtype=float)
        return np.asarray(levels_for(d.whole.z, dict(s, range="auto")), dtype=float)
    if _no_lines(s):
        return np.asarray([], dtype=float)     # No contours: 0 levels
    return np.asarray(levels_for(d.whole.z, s), dtype=float)


def _no_lines(s: Dict[str, Any]) -> bool:
    """Number of levels 0 (and not Spacing): a contour layer draws no lines."""
    if s.get("level_mode") == "interval" and s.get("interval"):
        return False
    try:
        return int(s.get("n_levels", 12)) <= 0
    except (TypeError, ValueError):
        return False
