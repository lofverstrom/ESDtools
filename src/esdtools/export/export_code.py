"""
export_code.py

"Save plot…" as a Python script: a standalone, runnable script that reads the
data and draws the figure with xarray, matplotlib and Cartopy, and "Open
plot…" of such a script.

How it stays faithful: the figure is built once, recording each drawing call
with its exact arguments (map_render.record_figure): the levels actually
used, the colormap and norm, the colorbars' positions, the titles. The script
writes those out as plain values, so it draws what the window shows, but
does not repeat Plot Studio's logic for choosing them. The map part is
Projection Studio's own exported code.

This is the *advanced* script (Export > Python script, advanced): a faithful
copy of the plot. export/simple_code.py writes the *simple* one, for
learning: short and plain, close to the plot but not an exact copy.

Kept short (export/script_tidy.py): helpers and imports the plot doesn't use
are left out, main() comes first and the helpers after it, a long colormap
is written as the colors it goes through, and gridline positions as ranges.

The plot state (the same JSON as a .pstudio file) is kept at the end of the
script, in ESDTOOLS_STATE. "Load…" reads that block back; edits
to the code above it are yours to keep, but aren't read back into the app.
"""
from __future__ import annotations

import datetime
import inspect
import keyword
import os
import re
from typing import Any, Dict, List, Optional, Sequence

import numpy as np

from esdtools.export.literals import doc_words, one_line

from esdtools.core import data_model as dm
from esdtools.core import perf
from esdtools.core.plot_state import STATE_NAME, state_block as _state_block
from esdtools.core.plot_state import state_from_script  # noqa: F401  (read back here too)
from esdtools.core import map_bridge as mb
from esdtools.render import map_render as mr
from esdtools.core import preprocess as P
from esdtools.core import steps as step_registry
from esdtools.core import slicing
from esdtools.core import units as U

KIND_WORDS = {"filled": "filled contours", "gridded": "gridded", "contour": "contour lines",
              "quiver": "arrows", "barbs": "barbs", "streamplot": "streamlines"}


# ---------------------------------------------------------------------------
# Little writers
# ---------------------------------------------------------------------------
def _num(v) -> str:
    v = float(v)
    if not np.isfinite(v):
        return "np.nan" if np.isnan(v) else ("np.inf" if v > 0 else "-np.inf")
    return repr(round(v, 12))


def _arr(values) -> str:
    a = np.asarray(values, dtype=float).ravel()
    # Evenly spaced (most levels): np.linspace(first, last, how many).
    if a.size >= 5 and np.all(np.isfinite(a)):
        even = np.linspace(a[0], a[-1], a.size)
        if np.allclose(a, even, rtol=0, atol=1e-9 * max(abs(a[-1] - a[0]), 1e-300)):
            return f"np.linspace({_num(a[0])}, {_num(a[-1])}, {a.size})"
    vals = [_num(v) for v in a]
    body = ", ".join(vals)
    if len(body) < 70:
        return f"np.array([{body}])"
    lines, line = [], ""
    for v in vals:
        if len(line) + len(v) > 72:
            lines.append(line.rstrip())
            line = ""
        line += v + ", "
    lines.append(line.rstrip(", "))
    return "np.array([\n        " + "\n        ".join(lines) + "])"


def _isel(sel: Dict[str, int]) -> str:
    """.isel(time=12, plev=3) (nothing when nothing is chosen); a dimension
    whose name isn't a Python name as a dict."""
    if not sel:
        return ""
    if all(str(k).isidentifier() and not keyword.iskeyword(str(k)) for k in sel):
        return ".isel(" + ", ".join(f"{k}={int(v)}" for k, v in sel.items()) + ")"
    return f".isel({ {str(k): int(v) for k, v in sel.items()}!r})"


def _affine(expr: str, scale: float, offset: float) -> str:
    """expr * scale + offset, written plainly (no "* 1.0", no "+ -273.15")."""
    out = expr if scale == 1.0 else f"{expr} * {_num(scale)}"
    if offset > 0:
        out += f" + {_num(offset)}"
    elif offset < 0:
        out += f" - {_num(-offset)}"
    return out


#: Keyword arguments left out when they say what matplotlib does anyway.
_DEFAULT_KW = {("fontweight", "normal"), ("fontstyle", "normal")}


def _kw(d: Dict[str, Any]) -> str:
    parts = []
    for k, v in d.items():
        if isinstance(v, str) and (k, v) in _DEFAULT_KW:
            continue
        if isinstance(v, float):
            parts.append(f"{k}={_num(v)}")
        else:
            parts.append(f"{k}={v!r}")
    return ", ".join(parts)


def _hex(rgba) -> str:
    from matplotlib.colors import to_hex
    return to_hex(rgba, keep_alpha=True)


def _cmap_code(cmap, layer: mr.LayerData) -> str:
    from matplotlib.colors import ListedColormap

    s = layer.settings
    spec = s.get("cmap")
    if isinstance(cmap, ListedColormap) and (cmap.name == "from_list"
                                             or getattr(cmap, "_cp_boxes", False)):
        # One flat color per level band (a non-linear scaling on a stepped
        # layer, or Colormap Studio's boxes: render/fields.studio_boxes).
        colors = ", ".join(repr(_hex(c)) for c in cmap.colors)
        under, over = _hex(cmap.get_under()), _hex(cmap.get_over())
        return (f"banded_cmap([{colors}], under={under!r}, over={over!r})")
    if isinstance(spec, dict) and spec.get("colors"):
        # A long list (Colormap Studio's 256) as the colors it goes through.
        from esdtools.export.script_tidy import colormap_code
        code = colormap_code(spec.get("name") or "custom", list(spec["colors"]), n_colors=256)
    else:
        code = f"plt.get_cmap({spec if isinstance(spec, str) else 'viridis'!r})"
    return code + (".reversed()" if s.get("reverse") else "") + end_colors_code(s)


def end_colors_code(s: Dict[str, Any]) -> str:
    """".with_extremes(under=..., over=...)" for the colors chosen for the
    colorbar's end flags ("" when none, or with One color)."""
    if s.get("one_color"):
        return ""
    parts = [f"{k}={s[k + '_color']!r}" for k in ("under", "over") if s.get(k + "_color")]
    return f".with_extremes({', '.join(parts)})" if parts else ""


def _norm_code(norm) -> str:
    name = type(norm).__name__
    lo, hi = _num(norm.vmin), _num(norm.vmax)
    if name == "BoundaryNorm":
        return (f"mcolors.BoundaryNorm({_arr(norm.boundaries)}, ncolors={int(norm.Ncmap)}, "
                f"extend={norm.extend!r})")
    if name == "LogNorm":
        return f"mcolors.LogNorm({lo}, {hi})"
    if name == "SymLogNorm":
        thresh = getattr(norm, "linthresh", None)
        if thresh is None:
            thresh = norm._scale.linthresh
        return f"mcolors.SymLogNorm({_num(thresh)}, vmin={lo}, vmax={hi}, base=10)"
    if name == "PowerNorm":
        return f"mcolors.PowerNorm({_num(norm.gamma)}, vmin={lo}, vmax={hi})"
    if name == "TwoSlopeNorm":
        return f"mcolors.TwoSlopeNorm({_num(norm.vcenter)}, vmin={lo}, vmax={hi})"
    if name == "MidpointNormalize":
        return f"MidpointNormalize({lo}, {hi}, vcenter={_num(norm.vcenter)}, at={_num(norm.at)})"
    return f"mcolors.Normalize({lo}, {hi})"


# ---------------------------------------------------------------------------
# Helpers copied into the script when needed
# ---------------------------------------------------------------------------
BANDED_SRC = '''
def banded_cmap(colors, under, over):
    """One flat color per level band."""
    return mcolors.ListedColormap(colors).with_extremes(under=under, over=over)
'''

MIDPOINT_SRC = '''
class MidpointNormalize(mcolors.Normalize):
    """Two linear ranges: vmin -> 0, vcenter -> at, vmax -> 1 (matplotlib's docs example)."""

    def __init__(self, vmin=None, vmax=None, vcenter=None, at=0.5, clip=False):
        self.vcenter = vcenter
        self.at = at
        super().__init__(vmin, vmax, clip)

    def __call__(self, value, clip=None):
        x, y = [self.vmin, self.vcenter, self.vmax], [0, self.at, 1]
        data = np.ma.asarray(value)
        out = np.interp(np.ma.getdata(data), x, y, left=-np.inf, right=np.inf)
        return np.ma.masked_array(out, mask=np.ma.getmaskarray(data))

    def inverse(self, value):
        y, x = [self.vmin, self.vcenter, self.vmax], [0, self.at, 1]
        return np.interp(value, x, y, left=-np.inf, right=np.inf)
'''

MESH_GLUE_SRC = '''
def map_center(crs):
    """The map's central longitude: lon_0, or a Plate Carree's prime
    meridian (pm) from Cartopy 0.26 on."""
    for key in ("lon_0", "pm"):
        try:
            return float(crs.proj4_params[key])
        except (KeyError, TypeError, ValueError):
            pass
    return 0.0


def mesh_triangulation(ax, lon, lat, z, cyclic):
    """The field as triangles in the map's coordinates, cut at the map's seam."""
    crs = ax.projection
    center = map_center(crs)
    m = build_mesh(lon, lat, center, cyclic)
    geo = ccrs.PlateCarree()

    def project(lo, la):
        pts = crs.transform_points(geo, np.asarray(lo, float), np.asarray(la, float))
        return pts[:, 0], pts[:, 1]

    x0, x1 = crs.x_limits
    return triangulation(m, z, project, max_extent=abs(x1 - x0) * 0.5)


def cell_mesh_triangulation(ax, lon, lat, z, cyclic):
    """A curvilinear grid's cells (two triangles each, in the cell's color),
    in the map's coordinates, cut at the map's seam: for tripcolor."""
    crs = ax.projection
    center = map_center(crs)
    cm = build_cell_mesh(lon, lat, center, cyclic)
    geo = ccrs.PlateCarree()

    def project(lo, la):
        pts = crs.transform_points(geo, np.asarray(lo, float), np.asarray(la, float))
        return pts[:, 0], pts[:, 1]

    x0, x1 = crs.x_limits
    return cell_triangulation(cm, z, project, max_extent=abs(x1 - x0) * 0.5)
'''


def _mesh_source() -> str:
    from esdtools.core import mesh
    src = inspect.getsource(mesh)
    # Drop the module's docstring and imports; the script has its own.
    body = src.split("\nimport numpy as np\n", 1)[-1]
    return "# --- Triangle meshes for curvilinear grids and unstructured meshes ---\n" + \
        "# (from Plot Studio's mesh.py)\n" + body


# ---------------------------------------------------------------------------
# Reading and pre-processing each layer, as code
# ---------------------------------------------------------------------------
def _open_line(path: str, info=None) -> str:
    """The line that opens the data. Its path as Settings › Paths in saved
    files says (core/private_paths.py: relative, ~, or as it is). A file of
    groups (`info` says so: ISSM's) is read as Plot Studio reads it
    (core/groups.open_groups, written into the script)."""
    from esdtools.core import private_paths as PP
    attrs = getattr(getattr(info, "dataset", None), "attrs", None)
    if isinstance(attrs, dict) and attrs.get("groups") and not dm.is_pattern(path):
        where = PP.code(path)
        return f"open_file({where})   # its groups as one dataset: see open_file"
    if dm.is_pattern(path):
        base = os.path.basename(path)
        if not base.startswith(dm.REGEX_PREFIX) and "{" not in path:
            return f"xr.open_mfdataset({PP.code(path)}, combine='by_coords')"
        # Braces or a regular expression: the files it matched, listed.
        try:
            files = dm.expand_pattern(path)
        except dm.DataError:
            files = []
        shown = PP.shown(path)[1] if PP.active() else path
        return f"xr.open_mfdataset({PP.code_list(files)}, combine='by_coords')   # {shown}"
    from esdtools.core import readers
    if readers.handles(path):
        return (f"open_other({PP.code(path)})   # GRIB, GrADS binary, NumPy or a table: "
                "see open_other")
    return f"xr.open_dataset({PP.code(path)})"


def _groups_source() -> str:
    """core/groups.py, for a script that reads a file of groups."""
    from esdtools.core import groups
    src = inspect.getsource(groups)
    body = src.split('"""', 2)[-1].replace("from __future__ import annotations\n", "")
    return ("# --- A netCDF-4 file of groups (ISSM's) read as one Dataset ---\n"
            "# (from Plot Studio's core/groups.py)" + body)


def _readers_source() -> str:
    """core/readers.py, for a script that reads one of its formats."""
    from esdtools.core import readers
    src = inspect.getsource(readers)
    body = src.split('"""', 2)[-1]          # (its docstring: the script has its own words)
    body = body.replace("from __future__ import annotations\n", "")
    return ("# --- Reading GRIB, GrADS binary, NumPy, tables and Excel as a Dataset ---\n"
            "# (from Plot Studio's core/readers.py)" + body)


def _geo_coords_lines(info, var=None, needs: Optional[set] = None) -> List[str]:
    """Latitude and longitude stored as data variables made coordinates, as
    Plot Studio does on opening the file (data_model.geographic_coords), and
    those of a staggered grid's points when `var` is on them
    (data_model.staggered_coords: stagger_latlon, added to `needs`)."""
    geo = getattr(info, "geo_coords", None) or {}
    out = _made_coords_lines(geo) if geo else []
    for m in getattr(info, "geo_staggered", None) or []:
        if var is None or getattr(var, "lat_name", None) != m["new_lat"]:
            continue
        if needs is not None:
            needs.add("stagger")
        ty, tx = m["dims"]
        out += [f"    # {one_line(var.name)} is on the staggered {ty}, {tx} points: its latitude and "
                f"longitude between {m['lat']}'s and {m['lon']}'s",
                f"    la, lo = stagger_latlon(ds[{m['lat']!r}].values, ds[{m['lon']!r}].values, "
                f"{tuple(m['axes'])!r}, " + _along_code(m.get("along") or {}) + ")",
                f"    ds = ds.assign_coords({{{m['new_lat']!r}: (({ty!r}, {tx!r}), la), "
                f"{m['new_lon']!r}: (({ty!r}, {tx!r}), lo)}})"]
    return out


def _along_code(along: Dict[int, Any]) -> str:
    """stagger_latlon's `along`: each axis' grid and staggered coordinates."""
    if not along:
        return "None"
    parts = [f"{k}: (ds[{c!r}].values, ds[{f!r}].values)" for k, (c, f) in along.items()]
    return "{" + ", ".join(parts) + "}"


def _made_coords_lines(geo) -> List[str]:
    names = list(geo)
    parts = []
    for name in names:
        isel = f".isel({{{', '.join(f'{d!r}: 0' for d in geo[name])}}}, drop=True)" \
            if geo[name] else ""
        parts.append(f"{name!r}: ds[{name!r}]{isel}.variable")
    return [f"    # {one_line(' and '.join(names))} are stored as data variables: made the grid's "
            "coordinates",
            f"    ds = ds.drop_vars({names!r}).assign_coords({{",
            *[f"        {p}," for p in parts],
            "    })"]


def _field_lines(var: dm.VarInfo, name: str, target: str, sel: Dict[str, int],
                 tmean: Optional[tuple] = None, setup: bool = True) -> List[str]:
    """Read the field. `tmean` = (pick, words, comment lines): average the
    steps of the time_code.TimePick `pick` (the Pre-process page's time
    mean) instead of taking one; `setup`: with the lines that choose the
    steps (the second field of a vector layer reuses them)."""
    if tmean is not None and var.time_dim:
        pick, words, comment = tmean
        sel_nt = {d: i for d, i in sel.items() if d != var.time_dim}
        L = ([f"    # Time mean over {words}"] + list(comment) + pick.setup("chosen")
             if setup else [])
        L += [f"    da = ds[{name!r}]{_isel(sel_nt)}{pick.select('chosen')}",
              f"    da = {pick.mean('da')}"]
    else:
        L = [f"    da = ds[{name!r}]{_isel(sel)}"]
    if var.grid == "unstructured":
        L.append(f"    {target} = np.asarray(da.values, dtype=float).ravel()")
    else:
        L.append(f"    {target} = np.asarray(da.transpose({var.y_dim!r}, {var.x_dim!r}).values, "
                 "dtype=float)")
    return L


def _coord_lines(var: dm.VarInfo, ds_coords) -> List[str]:
    L = [f"    lat = np.asarray(da[{var.lat_name!r}].values, dtype=float)",
         f"    lon = np.asarray(da[{var.lon_name!r}].values, dtype=float)"]
    for which in ("lat", "lon"):
        cname = var.lat_name if which == "lat" else var.lon_name
        try:
            units = str(ds_coords[cname].attrs.get("units", "")).lower()
        except Exception:                       # noqa: BLE001
            units = ""
        if units.startswith("rad"):
            L.append(f"    {which} = np.rad2deg({which})       # stored in radians")
    if var.grid == "curvilinear":
        L.append(f"    if da[{var.lat_name!r}].dims == ({var.x_dim!r}, {var.y_dim!r}):")
        L.append("        lat, lon = lat.T, lon.T")
    return L


def _safe(text):
    """Text as the app drew it: a typed \\n a line break (core/text_breaks.py);
    LaTeX that doesn't parse, as typed."""
    from esdtools.core.text_breaks import breaks
    text = breaks(text)
    try:
        from esdtools.render.figure import safe_text
        return safe_text(text)
    except Exception:                          # noqa: BLE001 - no matplotlib: as is
        return text


def _time_bounds_lines(info: dm.DatasetInfo) -> List[str]:
    """The time axis from time_bnds, when Plot Studio used it; then the
    dates moved (Pre-process: Calendar)."""
    L = []
    if getattr(info, "time_from_bounds", False):
        raw = info.raw_dataset if info.raw_dataset is not None else info.dataset
        for tdim, bname in info.time_bounds.items():
            other = [d for d in raw[bname].dims if d != tdim][0]
            L.append(f"    ds = ds.assign_coords({{{tdim!r}: ds[{bname!r}].mean({other!r})}})"
                     "   # times: the middle of each step")
    days = float(getattr(info, "time_shift_days", 0.0) or 0.0)
    if days:
        for tdim in info.time_dims():
            L.append(f"    ds = ds.assign_coords({{{tdim!r}: ds[{tdim!r}] + "
                     f"datetime.timedelta(days={days:g})}})   # dates moved by {days:+g} days")
    return L


def _mask_lines(r: Dict[str, Any], d) -> List[str]:
    """A filled or gridded layer's hatching (and missing-data color) in a script."""
    L = []
    for mk in r.get("masks") or []:
        st = mk["style"]
        what = ("missing data" if mk["rule"] == "missing" and not st.get("pattern")
                else f"hatching: {mk['rule']}")
        L.append(f"    # {what}")
        L.append(f"    mask = hatch_mask(z, {mk['rule']!r}, {mk['value']!r}, {mk['value2']!r})")
        style = ", ".join(f"{k}={v!r}" for k, v in st.items())
        if d.grid in ("unstructured", "curvilinear"):
            L.append(f"    tri_m, vals_m = mesh_triangulation(ax, lon, lat, mask, "
                     f"cyclic={r['cyclic']})")
            L.append(f"    fill_mask(ax, Axes.tricontourf, (tri_m, vals_m), {_num(mk['level'])}, "
                     f"{style}, zorder={_num(mk['zorder'])})")
        else:
            L.append(f"    fill_mask(ax, type(ax).contourf, (lon, lat, mask), "
                     f"{_num(mk['level'])}, {style}, zorder={_num(mk['zorder'])}, "
                     "transform=pc)")
    sig = r.get("significance")
    if sig:
        L.append(f"    # Significance dots ({sig['words']}): worked out in Plot Studio, "
                 "not written into scripts yet")
    return L


def outline_helpers() -> List[str]:
    """Plot Studio's render/outline.py functions, for a script that draws
    a layer's outer edge."""
    from esdtools.render import outline as OL
    out = ["", "", "# --- The data's outer edge (from Plot Studio's render/outline.py) ---"]
    for fn in (OL.outline_corners, OL.edge_segments, OL._quads, OL._filled_edges,
               OL._xyz, OL._plausible,
               OL.draw_outline):
        out += [inspect.getsource(fn), ""]
    return out


def loader_helpers(needs: set) -> List[str]:
    """The functions the data readers need for some pre-processing (a banded
    mean, area weights), copied from Plot Studio's preprocess.py."""
    out: List[str] = []
    if "stagger" in needs:
        out += ["", inspect.getsource(dm.stagger_latlon)]
    if "banded" in needs:
        out += ["", inspect.getsource(P._banded_mean).replace("_banded_mean", "banded_mean")]
    if "area" in needs:
        for fn in (P._weights, P.widths, P.lat_weights, P.curvilinear_areas):
            out += ["", inspect.getsource(fn)]
        out += ["", inspect.getsource(P.area_weights)]
    return out


def plan_loaders(shown: Sequence[mr.LayerData], specs: Sequence[dm.LayerSpec]
                 ) -> Dict[int, int]:
    """{layer position: its number in the script (load_layer_<k>)} for the
    layers drawn, and the layers a formula of layers is made from (before
    it, drawn or not)."""
    order: Dict[int, int] = {}
    by_uid = {spec.uid: i for i, spec in enumerate(specs)}

    def add(i: int, depth: int = 0):
        if i in order or not 0 <= i < len(specs) or depth > 3:
            return
        spec = specs[i]
        if spec.combine:
            for uid in combine_refs(spec).values():
                if uid in by_uid:
                    add(by_uid[uid], depth + 1)
        order[i] = len(order) + 1

    for d in shown:
        add(d.index)
    return order


def combine_refs(spec: dm.LayerSpec) -> Dict[str, str]:
    """{letter: uid} of the layers a formula of layers uses."""
    from esdtools.core import formula as FX
    refs = dict(spec.combine.get("refs") or {})
    try:
        used = FX.check(spec.combine.get("expr", ""), list(refs)).names
    except FX.FormulaError:
        return {}
    return {letter: refs[letter] for letter in used}


def any_loader(k: int, spec: dm.LayerSpec, store: dm.DatasetStore, needs: set,
               specs: Sequence[dm.LayerSpec], order: Dict[int, int]) -> List[str]:
    """load_layer_<k>(): read from its file, or (a formula of layers) worked
    out from the other layers' readers."""
    if not spec.combine:
        return _layer_loader(k, spec, store, needs)
    return [f"def load_layer_{k}():",
            f'    """{doc_words(spec.name)}: a formula of layers, '
            f'{doc_words(spec.combine.get("expr", ""))}."""'] + \
        combine_lines(spec, specs, order) + ["    return lon, lat, z"]


def combine_lines(spec: dm.LayerSpec, specs: Sequence[dm.LayerSpec], order: Dict[int, int],
                  fetch: str = "load_layer_{k}()") -> List[str]:
    """The lines that work out a formula of layers from the layers' data:
    each letter's field, then z (as LayerSpec.combine says)."""
    from esdtools.core import formula as FX
    by_uid = {s.uid: i for i, s in enumerate(specs)}
    refs = combine_refs(spec)
    L = []
    first = True
    for letter, uid in refs.items():
        i = by_uid.get(uid)
        if i is None or i not in order:
            L.append(f"    {letter} = None   # its layer isn't in the plot any more")
            continue
        got = fetch.format(k=order[i])
        L.append(f"    {'lon, lat' if first else '_, _'}, {letter} = {got}"
                 f"   # {letter}: {one_line(specs[i].name)}")
        first = False
    try:
        parsed = FX.check(spec.combine.get("expr", ""), list(refs))
        L.append(f"    z = {FX.code(parsed, lambda n: n)}")
    except FX.FormulaError as exc:
        L.append(f"    z = None   # the formula can't be used: {exc}")
    return L


def layer_loader(k: int, spec: dm.LayerSpec, store: dm.DatasetStore, needs: set) -> List[str]:
    """def load_layer_<k>(): the layer's data read and pre-processed as
    Plot Studio does it, returning lon, lat and its field(s) (z, or u
    and v). `needs` gets what it uses ("datetime", "banded", "area")."""
    return _layer_loader(k, spec, store, needs)


def _layer_loader(k: int, spec: dm.LayerSpec, store: dm.DatasetStore, needs: set) -> List[str]:
    info = store.open(spec.path)
    var = info.variables[spec.variable]
    vector = spec.plot_type == "vector"
    L = [f"def load_layer_{k}():",
         f'    """{doc_words(spec.name)}: {doc_words(spec.variable)}'
         f'{" / " + doc_words(spec.v_variable) if vector else ""} '
         f'({doc_words(var.units or "no units")}), as Plot Studio shows it."""']
    for part in layer_parts(spec, store, needs):
        L += part["lines"]
    L.append("    return lon, lat, " + ("u, v" if vector else "z"))
    return L


def formula_lines(spec: dm.LayerSpec, store: dm.DatasetStore) -> List[str]:
    """The layer's variables that are formulas (core/formula.py), made in the
    script as on the Load page: ds['speed'] = np.sqrt(ds['u'] ** 2 + ...),
    those they are made from first."""
    from esdtools.core import formula as FX
    get = getattr(store, "formulas_for", None)
    formulas = (get(spec.path) if get is not None else {}) or dict(spec.formulas or {})
    if not formulas:
        return []
    wanted = [spec.variable] + ([spec.v_variable] if spec.plot_type == "vector" else [])
    order: List[str] = []
    for name in wanted:
        for n in FX.depends_on(formulas, name):
            if n not in order:
                order.append(n)
    L = []
    for n in [x for x in formulas if x in order]:
        f = formulas[n]
        try:
            parsed = FX.check(f["expr"], _expr_names(f["expr"]), pieces=True)
        except FX.FormulaError:
            continue
        units = f.get("units") or ""
        attrs = f".assign_attrs(units={units!r})" if units else ""
        L.append(f"    # A formula (Load Data): {one_line(n)} = {one_line(parsed.expr)}")
        if parsed.subs:
            L.extend(_cut_formula_lines(store, spec.path, n, parsed, attrs))
            continue
        plans, nearest, full = _formula_plans(store, spec.path, parsed)
        text = FX.code(parsed, lambda m: _on_grid_code(m, plans.get(m), nearest.get(m)),
                       where="xr.where")
        if plans:                              # (in the dimensions' order Plot Studio has)
            text = f"({text}).transpose({', '.join(repr(d) for d in full)})"
        L.append(f"    ds[{n!r}] = ({text}){attrs}")
    return L


def _cut_formula_lines(store, path: str, name: str, parsed, attrs: str) -> List[str]:
    """A formula with variables cut by position (thk[:, 1:]), as Plot Studio
    makes it (core/formula.layout): worked out on xarray's Variables (matched
    by their dimensions' names, not their coordinates, so thk[1:] - thk[:-1]
    is a difference), a dimension cut shorter named <name>_<dim>, its
    coordinate cut alike."""
    from esdtools.core import formula as FX

    def var(m):
        piece = parsed.subs.get(m)
        if piece is None:
            return f"ds[{m!r}].variable"
        return f"ds[{piece.var!r}].variable{piece.text}"
    text = FX.code(parsed, var, where="xr.where")
    lay = None
    try:
        info = store.open(path)
        lay = FX.layout(parsed, info.variables, info.dataset, name)
    except Exception:                          # noqa: BLE001 - written as typed
        pass
    if lay is None:
        return [f"    ds[{name!r}] = xr.DataArray({text}){attrs}"]
    dims = ", ".join(repr(d) for d in lay.dims)
    coords = ", ".join(f"{new!r}: ds[{d!r}].values[{FX._slice_text(lay.cuts[d])}]"
                       for d, new in lay.renamed.items()
                       if d in lay.cuts and d in getattr(info.dataset, "variables", {}))
    return [f"    _v = ({text}).set_dims({{{', '.join(f'{d!r}: {m}' for d, m in zip(lay.dims, lay.shape, strict=True))}}})"
            f".transpose({dims})",
            f"    ds[{name!r}] = xr.DataArray(_v.data, dims={tuple(lay.out_dims)!r}, "
            f"coords={{{coords}}}){attrs}"]


def _formula_plans(store, path: str, parsed):
    """({input: {its dim: the result's}}, {input: nearest?}, the result's
    dims) for a formula's inputs on a grid a little apart (staggered,
    core/stagger.py); ({}, {}, ()) when the file can't be looked at or they
    are on one grid."""
    from esdtools.core import formula as FX
    from esdtools.core import stagger
    try:
        info = store.open(path)
        variables = info.variables
        dims = {d for n in parsed.names for d in variables[n].dims}
        full, plans = FX._full_dims(variables, parsed.names, FX._coords(info.dataset, dims))
        nearest = {n: stagger.categorical(getattr(info.dataset[n], "dtype", None),
                                          dict(getattr(info.dataset[n], "attrs", {}) or {}))
                   for n in plans}
        return plans, nearest, tuple(full)
    except Exception:                          # noqa: BLE001 - written as typed
        return {}, {}, ()


def _on_grid_code(name: str, plan, nearest: bool) -> str:
    """ds[name], or (staggered) put on the result's grid as Plot Studio does:
    linearly (the nearest point for categories) along each paired dimension,
    the outer half cell from the end value."""
    if not plan:
        return f"ds[{name!r}]"
    method = "nearest" if nearest else "linear"
    out = f"ds[{name!r}]"
    for s, t in plan.items():
        out += (f".interp({s}=ds[{t!r}].values, method={method!r}, "
                "kwargs={'fill_value': 'extrapolate'})" + f".rename({s}={t!r})")
    names = ", ".join(f"{t}=ds[{t!r}]" for t in plan.values())
    return f"{out}.assign_coords({names})"


def _expr_names(expr: str) -> List[str]:
    """Every name in `expr` that isn't a function or a number in formulas."""
    import ast
    from esdtools.core import formula as FX
    try:
        tree = ast.parse(FX._tidy(expr), mode="eval")
    except SyntaxError:
        return []
    return [x.id for x in ast.walk(tree) if isinstance(x, ast.Name)
            and x.id not in FX.FUNCTIONS and x.id not in FX.CONSTANTS
            and x.id not in FX.NUMPY_NAMES]


def layer_parts(spec: dm.LayerSpec, store: dm.DatasetStore, needs: set) -> List[Dict[str, Any]]:
    """The lines that read and pre-process a layer, in parts as the app has
    them (a Jupyter notebook gives each its own cell, export/notebook_code.py):
    each {"key", "title", "card", "description", "lines"} with the lines
    indented for a loader function. The parts:

        read        open the file (and its times, as Plot Studio took them)
        averages    the time mean (Pre-process › Averages), or
        pick        the one step on the map
        <step>      each Pre-process step that is on (core/steps/), in order
    """
    info = store.open(spec.path)
    var = info.variables[spec.variable]
    sel = dm.selection_for(spec, var)
    sel_nt = {d: i for d, i in sel.items() if d != var.time_dim}
    vector = spec.plot_type == "vector"
    p = P.settings(spec.processing)
    hint = "precipitation" if U.looks_like_precipitation(
        var.name, var.long_name, var.standard_name) else ""
    scale, offset, label, _problem = P.unit_map(var.units, p, hint)
    if vector:
        offset = 0.0
    read = [f"    ds = {_open_line(spec.path, info)}"]
    if read[0].lstrip().startswith("ds = open_other("):
        needs.add("readers")
    if read[0].lstrip().startswith("ds = open_file("):
        needs.add("groups")
    read += _geo_coords_lines(info, var, needs)
    from esdtools.core.steps import coords as CS
    if CS.picked(spec.processing or {}):
        pair = [spec.processing[CS.COORDS_LAT], spec.processing[CS.COORDS_LON]]
        read.append(f"    ds = ds.set_coords({pair!r})   # the latitude and longitude chosen "
                    "for it")
    read += _time_bounds_lines(info)
    if getattr(info, "time_shift_days", 0.0):
        needs.add("datetime")
    tmean = None
    if p.get("time_mean", "none") != "none" and var.time_dim:
        tmean = _time_mean(spec, var, info, p)
    for dim in var.extra_dims:
        pick = (spec.picks or {}).get(dim)
        if isinstance(pick, dict) and pick.get("how", "one") != "one":
            read.append(f"    # Note: {one_line(dim)} is averaged in Plot Studio; here its first value "
                        "is taken")
    first = _field_lines(var, spec.variable, "u" if vector else "z", sel, tmean)
    field = first + _coord_lines(var, info.dataset)
    if vector:
        field += _field_lines(var, spec.v_variable, "v", sel, tmean, setup=False)
    parts = [dict(key="read", title="Read the data", card="", description="", lines=read)]
    made = formula_lines(spec, store)
    if made:
        parts.append(dict(key="formula", title="Formula", card="", description="",
                          lines=made))
    if tmean is not None:
        avg = step_registry.get("averages")
        parts.append(dict(key="averages", title="Averages", card="averages",
                          description=avg.description if avg else "", lines=field))
    else:
        parts.append(dict(key="pick", title="The step on the map", card="", description="",
                          lines=field))
    targets = ["u", "v"] if vector else ["z"]
    # Each pre-processing step writes its own lines (core/steps/), in the order they run.
    ctx = step_registry.CodeContext(
        spec=spec, var=var, store=store, targets=targets, vector=vector, sel_nt=sel_nt,
        scale=scale, offset=offset, label=label, needs=needs, num=_num, affine=_affine,
        open_line=_open_line, mask_selection=mr.mask_selection)
    for step in step_registry.all_steps():
        if step.code is not None and step.stage in step_registry.APPLIED \
                and step.active(p):
            lines = step.code(ctx, p)
            if lines:
                parts.append(dict(key=step.key, title=step.title, card=step.card,
                                  description=step.description, lines=list(lines)))
    rank = _rank_lines(spec, var, info, sel_nt, p) if not vector else []
    if rank:
        parts.append(dict(key="rank", title="Rank among the years", card="averages",
                          description="Where the step ranks at every point among the same "
                                      "time of every year: 1 is the highest on record.",
                          lines=rank))
    return parts


def _time_mean(spec: dm.LayerSpec, var: dm.VarInfo, info, p: Dict[str, Any]) -> tuple:
    """(pick, words, comment lines) for Averages' time mean (time_code)."""
    from esdtools.export import time_code as TC
    steps, words = slicing.time_steps(spec, var, info)
    weights, how = slicing.time_weights(info, var, steps, p.get("time_weights", "length"))
    pick = TC.time_pick(info, var, steps, weights)
    comment = []
    mode = p.get("time_mean", "none")
    if mode == "monthly" and not pick.listed:
        comment = ["    # (every month's climatology at once:",
                   f"    #  ds[{spec.variable!r}].groupby('{var.time_dim}.month').mean())"]
    elif mode == "yearly" and not pick.listed and \
            set(p.get("time_mean_months") or []) in TC.XR_SEASONS.values():
        comment = ["    # (all four seasons of every year at once, part seasons too:",
                   f"    #  ds[{spec.variable!r}].resample({TC.indexer(var.time_dim, repr('QS-DEC'))})"
                   ".mean())"]
    return pick, f"{words}, {how}", comment


def _rank_lines(spec: dm.LayerSpec, var: dm.VarInfo, info, sel_nt: Dict[str, int],
                p: Dict[str, Any]) -> List[str]:
    """Pre-process › Averages › Rank among the years, as code (core/ranks.py):
    each year's field compared with this one's, a year at a time."""
    from esdtools.core import ranks
    if not p.get("rank") or spec.view != "map" or not var.time_dim \
            or not ranks.can_rank(spec.processing):
        return []
    try:
        blocks, cur, words = ranks.groups(spec, var, info)
    except ValueError:
        return []
    how = p.get("time_weights") or "length"
    weights = [[round(float(w), 6) for w in slicing.time_weights(info, var, list(b), how)[0]]
               for b in blocks]
    values = _as_field(var, "da")
    L = _rank_xr(spec, var, info, sel_nt, p, blocks, cur, words, weights)
    if L is None:
        L = _rank_listed(spec, var, sel_nt, blocks, cur, words, weights, values)
    L.append("    z = np.where(np.isfinite(z), rank, np.nan)")
    if p.get("rank_records"):
        L += ["    # Records only: the highest (1) and the lowest of the years there",
              "    low = (rank == valid) & (valid > 1)",
              "    z = np.where(rank == 1, 1.0, np.where(low, np.nanmax(valid), np.nan))"]
    return L


def _as_field(var: dm.VarInfo, expr: str) -> str:
    """A DataArray expression as the map's numpy field (lat, lon), as z is."""
    if not expr.isidentifier():
        expr = f"({expr})"
    if var.grid == "unstructured":
        return f"np.asarray({expr}.values, dtype=float).ravel()"
    return f"np.asarray({expr}.transpose({var.y_dim!r}, {var.x_dim!r}).values, dtype=float)"


def _rank_xr(spec, var, info, sel_nt, p, blocks, cur, words, weights):
    """The rank in xarray's words (time_code): every year's value of the
    same time at once, compared with this one's. None when the years can't
    be said so (the steps listed instead, _rank_listed)."""
    from esdtools.export import time_code as TC
    t = var.time_dim
    flat = [w for b in weights for w in b]
    single = all(len(b) == 1 for b in blocks)
    head = [f"    # Rank among {words}: at every point, how many years were higher, plus 1",
            "    # (1 = the highest on record). Units and anomalies don't change the order."]
    if single:
        pick = TC.time_pick(info, var, [b[0] for b in blocks])
        if pick.listed:
            return None
        k = blocks[cur][0]
        return head + pick.setup("same_time") + [
            f"    every = ds[{spec.variable!r}]{_isel(sel_nt)}{pick.select('same_time')}",
            f"    now = ds[{spec.variable!r}]{_isel(sel_nt)}.isel({TC.indexer(t, str(k))})",
            f"    higher = (every > now).sum({t!r})",
            f"    valid = every.notnull().sum({t!r})",
            f"    rank = {_as_field(var, 'xr.where(now.notnull(), higher + 1, np.nan)')}",
            f"    valid = {_as_field(var, 'valid')}"]
    months = sorted({int(m) for m in (p.get("time_mean_months") or [])})
    groups = TC.time_groups(info, var, blocks, months, flat)
    if groups is None:
        return None
    pick = groups.pick
    L = head + pick.setup("chosen")
    L.append(f"    every = ds[{spec.variable!r}]{_isel(sel_nt)}{pick.select('chosen')}")
    key = groups.key_name.replace(TC.TIMES, f"every[{t!r}]")
    if groups.key_lines:
        L += [line.replace(TC.TIMES, f"every[{t!r}]") for line in groups.key_lines]
    L.append(f"    year = {key}.rename('year')")
    w = pick.weights("every")
    if w:
        L += [f"    w = {w}",
              "    # each year's weighted mean (xarray's weighted seasonal mean, by groupby)",
              "    by_year = (every * w).groupby(year).sum() / "
              "w.where(every.notnull()).groupby(year).sum()"]
    else:
        L.append("    by_year = every.groupby(year).mean()   # each year's mean")
    L += [f"    now = by_year.sel(year={groups.labels[cur]})",
          "    higher = (by_year > now).sum('year')",
          "    valid = by_year.notnull().sum('year')",
          f"    rank = {_as_field(var, 'xr.where(now.notnull(), higher + 1, np.nan)')}",
          f"    valid = {_as_field(var, 'valid')}"]
    return L


def _rank_listed(spec, var, sel_nt, blocks, cur, words, weights, values):
    """The rank with each year's steps listed (times that aren't dates, say)."""
    t = var.time_dim
    L = [f"    # Rank among {words}: at every point, how many years were higher, plus 1",
         "    # (1 = the highest on record). Units and anomalies don't change the order.",
         f"    years = {[list(map(int, b)) for b in blocks]!r}   # each year's steps",
         f"    year_weights = {weights!r}",
         "",
         "    def year_field(steps, w):",
         f"        da = ds[{spec.variable!r}]{_isel(sel_nt)}.isel({{{t!r}: steps}})"
         f".weighted(xr.DataArray(w, dims=({t!r},))).mean({t!r})",
         f"        return {values}",
         "",
         f"    now = year_field(years[{cur}], year_weights[{cur}])",
         "    higher, valid = np.zeros(now.shape), np.zeros(now.shape)",
         "    for steps, w in zip(years, year_weights):",
         "        other = year_field(steps, w)",
         "        with np.errstate(invalid='ignore'):",
         "            higher += other > now",
         "        valid += np.isfinite(other)",
         "    rank = np.where(np.isfinite(now), higher + 1, np.nan)"]
    return L


# ---------------------------------------------------------------------------
# The script
# ---------------------------------------------------------------------------
def script(state: Dict[str, Any], specs: List[dm.LayerSpec], shown: List[mr.LayerData],
           opts: Dict[str, Any], store: dm.DatasetStore, doc: Dict[str, Any],
           width_in: float, height_in: float, app_version: str = "",
           panel_fn: str = "", bars_out: Optional[list] = None) -> str:
    """The whole script, as text. Builds the figure once to record it.

    `panel_fn`: the drawing goes in `def <panel_fn>(fig):` instead of main(),
    drawing into the `fig` it is given (a SubFigure: one panel of a
    multi-panel figure, figure_code.py), and returns the mappable of its
    first colorbar (or None). `bars_out`: as build_figure's; the colorbars
    are then not drawn (one shared colorbar is drawn for all panels)."""
    _pj, cg = mb.load()
    # Every point would be drawn only to be thrown away: thinned to at most
    # RECORD_POINTS (the levels and colors come from the whole field).
    full_opts = dict(mr.options_for(opts), thin=False, stride=mr.record_stride(shown))
    log = mr.record_figure(state, shown, int(width_in * 100), int(height_in * 100), 100.0,
                           full_opts, bars_out=bars_out)
    fig_rec = next(r for r in log if r["call"] == "figure")
    map_state = fig_rec["state"]

    # Projection Studio writes the map: its imports, helpers and draw_<name>(ax).
    with perf.step("script: the map's code (Projection Studio)"):
        ps = cg.script([map_state])
    head = ps.split("\n\ndef main():")[0]
    head = head.split('"""', 2)[-1]            # its own docstring goes; ours replaces it
    draw_fn = re.search(r"def (draw_\w+)\(ax\):", head).group(1)
    proj_name = re.search(r"^(\w+_PROJ) = ", head, re.M).group(1)

    needs: set = set()
    cmap_modules: set = set()                 # packages that register a colormap used
    calls = [r for r in log if r["call"] not in ("figure",)]
    for r in calls:
        if r["call"] in ("filled", "gridded", "contour"):
            grid = r["layer"].grid
            if grid in ("curvilinear", "unstructured"):
                needs.add("mesh")
            if grid == "regular" and r.get("cyclic"):
                needs.add("cyclic")
        if r["call"] in ("filled", "gridded"):
            if type(r["norm"]).__name__ == "MidpointNormalize":
                needs.add("midpoint")
            from matplotlib.colors import ListedColormap
            if isinstance(r["cmap"], ListedColormap) and (
                    r["cmap"].name == "from_list" or getattr(r["cmap"], "_cp_boxes", False)):
                needs.add("banded_cmap")
        if r["call"] in ("quiver", "barbs", "streamplot"):
            needs.add("vectors")
        if r["call"] == "annotations":
            from esdtools.render import overlays as ov
            needs.update("overlay_" + n for n in ov.needs(r["items"]))
        if r["call"] == "regions":
            from esdtools.render import region_outlines
            if region_outlines.needs_effects(r["settings"]):
                needs.add("overlay_patheffects")
        layer = r.get("layer")
        spec = getattr(layer, "settings", {}).get("cmap") if layer is not None else None
        package = mr.cmap_package(spec) if isinstance(spec, str) else None
        if package:
            cmap_modules.add(package)

    # One loader per layer drawn.
    loaders: List[str] = []
    order: Dict[int, int] = {}
    order = plan_loaders(shown, specs)
    for index, k in order.items():
        loaders.append("")
        with perf.step(f"script: the reader of layer {index + 1}"):
            loaders += any_loader(k, specs[index], store, needs, specs, order)

    out: List[str] = []
    w = out.append
    now = datetime.datetime.now()
    w("#!/usr/bin/env python3")
    w('"""')
    title = " · ".join(t for t in mr.title_texts(opts)) or "Plot Studio figure"
    w(title)
    w("")
    w(f"Exported from Plot Studio {app_version} on {now:%Y-%m-%d %H:%M}.")
    w("Reads the data and draws the figure with xarray, matplotlib and Cartopy.")
    w("Levels, colormaps and colorbar positions are written out as Plot Studio")
    w("used them. Every data point is used (no on-screen thinning).")
    w("")
    w("main() draws the plot, step by step; the helpers it uses follow it.")
    if not panel_fn:
        w(f"{STATE_NAME}, at the end, is the plot's settings for Plot Studio's")
        w("Load...; changes to the code are yours, and are not read back into it.")
    w('"""')
    w("from __future__ import annotations")
    w("")
    if "mesh" in needs:
        w("from dataclasses import dataclass")
        w("from typing import Callable, Dict, Optional, Tuple")
    if "datetime" in needs:
        w("import datetime")
    from esdtools.core import private_paths
    if private_paths.active():
        w("import os")                         # (the data's paths: core/private_paths.py)
    w("import numpy as np")
    w("import xarray as xr")
    w("import matplotlib.colors as mcolors")
    if any(r.get("dx") for r in calls if r["call"] == "title"):
        w("import matplotlib.transforms as mtransforms")
    w("from matplotlib.axes import Axes")
    w("from matplotlib.ticker import FuncFormatter")
    if "cyclic" in needs:
        w("from cartopy.util import add_cyclic_point")
    if "vectors" in needs:
        w("from cartopy.vector_transform import vector_scalar_to_grid")
        w("import warnings")
        w("# Cartopy: regrid_shape does nothing when the map is in the data's own projection")
        w('warnings.filterwarnings("ignore", message="ignoring regrid_shape", '
          'category=UserWarning)')
    if "overlay_patheffects" in needs:
        w("import matplotlib.patheffects as patheffects")
    for module in sorted(cmap_modules):
        w(f"import {module}  # noqa: F401  (registers its colormaps with matplotlib)")
    out += head.strip("\n").splitlines()
    w("")
    if any(r.get("labels") for r in calls if r["call"] == "contour"):
        out += ["", "# --- Contour labels ---", inspect.getsource(mr.label_contours)]
    if any((r.get("key") or {}).get("box") for r in calls if r["call"] == "quiver"):
        from esdtools.render import label_box
        out += ["", "# --- A box behind the reference arrow ---",
                inspect.getsource(label_box.box_behind_key)]
    if any(r.get("masks") for r in calls if r["call"] in ("filled", "gridded")):
        out += ["", "# --- Hatching / shading where the data meets a rule, and missing data ---",
                inspect.getsource(mr.hatch_mask), "", inspect.getsource(mr.fill_mask)]
    if any(r.get("bar") for r in calls if r["call"] in ("filled", "gridded")):
        out += ["", "# --- Colorbar ticks: direction, size, words, angle, minor ticks ---",
                inspect.getsource(mr.style_colorbar_ticks)]
    overlay_needs = {n[len("overlay_"):] for n in needs if n.startswith("overlay_")}
    if overlay_needs & {"shapes", "arrow"}:
        from esdtools.render import overlays as ov
        out += ov.helper_source(overlay_needs) + ["", ""]
    if "banded_cmap" in needs:
        out += BANDED_SRC.strip("\n").splitlines() + [""]
    if "midpoint" in needs:
        out += MIDPOINT_SRC.strip("\n").splitlines() + [""]
    out += loader_helpers(needs)
    if any(r["call"] == "outline" for r in calls):
        out += outline_helpers()
    if "mesh" in needs:
        out += ["", _mesh_source(), ""] + MESH_GLUE_SRC.strip("\n").splitlines() + [""]
    if "readers" in needs:
        out += ["", _readers_source(), ""]
    if "groups" in needs:
        out += ["", _groups_source(), ""]
    if "vectors" in needs:
        out += ["", "# --- Vectors: longitudes on -180..180, and east/north components turned",
                "# into Plate Carree ones so the arrows point the right way ---",
                inspect.getsource(mr._lon_pm180),
                inspect.getsource(mr.earth_to_map_components)]
    out += loaders
    w("")
    w("")
    if panel_fn:
        w(f"def {panel_fn}(fig):")
        w(f"    # {' '.join(str(title).split())}: drawn into `fig` (one panel of the figure)")
    else:
        w("def main():")
    if fig_rec.get("font_family"):
        fam = fig_rec["font_family"]
        if fam in ("sans-serif", "serif", "monospace"):
            w(f'    plt.rcParams["font.family"] = {fam!r}')
        else:
            w(f'    plt.rcParams["font.sans-serif"] = [{fam!r}] + '
              'plt.rcParams["font.sans-serif"]')
    fw, fh = fig_rec["size"]
    if panel_fn:
        w(f"    fig.set_facecolor({fig_rec['facecolor']!r})")
    else:
        w(f"    fig = plt.figure(figsize=({_num(fw)}, {_num(fh)}), "
          f"facecolor={fig_rec['facecolor']!r})")
    w(f"    ax = fig.add_axes({[round(v, 5) for v in fig_rec['ax_rect']]}, "
      f"projection={proj_name})")
    w(f"    {draw_fn}(ax)")
    w("    xlim, ylim = ax.get_xlim(), ax.get_ylim()   # data mustn't reframe the map")
    w("    pc = ccrs.PlateCarree()")
    mappables: Dict[int, str] = {}
    for r in calls:
        c = r["call"]
        if c in ("filled", "gridded", "contour", "quiver", "barbs", "streamplot"):
            d = r["layer"]
            k = order.get(d.index, 0)
            w("")
            w(f"    # {one_line(d.name)}: {KIND_WORDS.get(c, c)}")
            if c in ("quiver", "barbs", "streamplot"):
                w(f"    lon, lat, u, v = load_layer_{k}()")
                w("    lon, lat, u, v = lon_pm180(lon, lat, u, v)")
                if fig_rec.get("vector_correct", True):
                    w("    u, v = earth_to_map_components(u, v, lat)")
                w("    u, v = np.ma.masked_invalid(u), np.ma.masked_invalid(v)")
            else:
                w(f"    lon, lat, z = load_layer_{k}()")
        if c in ("filled", "gridded") and r.get("shading") is False:
            d = r["layer"]
            w("    # Shading off: only the hatching")
            if r["cyclic"] and d.grid not in ("curvilinear", "unstructured"):
                w("    z, lon = add_cyclic_point(z, coord=lon)")
            for line in _mask_lines(r, d):
                w(line)
        elif c in ("filled", "gridded"):
            d = r["layer"]
            var = f"m{len(mappables) + 1}"
            mappables[id(r)] = var
            w(f"    cmap = {_cmap_code(r['cmap'], d)}")
            w(f"    norm = {_norm_code(r['norm'])}")
            common = f"cmap=cmap, norm=norm, alpha={_num(r['alpha'])}, zorder={_num(r['zorder'])}"
            if c == "filled":
                w(f"    levels = {_arr(r['levels'])}")
                if d.grid in ("curvilinear", "unstructured"):
                    w(f"    tri, vals = mesh_triangulation(ax, lon, lat, z, cyclic={r['cyclic']})")
                    w(f"    {var} = Axes.tricontourf(ax, tri, vals, levels=levels, "
                      f"extend={r['extend']!r}, {common})")
                else:
                    if r["cyclic"]:
                        w("    z, lon = add_cyclic_point(z, coord=lon)")
                    w(f"    {var} = ax.contourf(lon, lat, z, levels=levels, extend={r['extend']!r}, "
                      f"transform=pc, {common})")
            else:
                if r.get("dots"):
                    dt = r["dots"]
                    w("    # A dot of its value's color at each point (Grid cells › Dots)")
                    w("    if np.ndim(lon) == 1 and np.ndim(z) == 2:")
                    w("        lon, lat = np.meshgrid(lon, lat)")
                    w("    lon, lat, z = (np.ravel(a).astype(float) for a in (lon, lat, z))")
                    w("    keep = np.isfinite(z) & np.isfinite(lon) & np.isfinite(lat)")
                    w(f"    {var} = ax.scatter(lon[keep], lat[keep], c=z[keep], "
                      f"s={_num(dt['size'])} ** 2, marker={dt['marker']!r}, "
                      f"edgecolors={dt['edge']!r}, linewidths={_num(dt['width'])}, "
                      f"transform=pc, {common})")
                elif d.grid == "unstructured":
                    w(f"    tri, vals = mesh_triangulation(ax, lon, lat, z, cyclic={r['cyclic']})")
                    w("    faces = vals[tri.triangles].mean(axis=1)")
                    w(f"    {var} = Axes.tripcolor(ax, tri, facecolors=faces, {common})")
                elif d.grid == "curvilinear":
                    w(f"    tri, faces = cell_mesh_triangulation(ax, lon, lat, z, "
                      f"cyclic={r['cyclic']})")
                    w(f"    {var} = Axes.tripcolor(ax, tri, facecolors=faces, {common})")
                else:
                    if r["cyclic"]:
                        w("    z, lon = add_cyclic_point(z, coord=lon)")
                    w(f"    {var} = ax.pcolormesh(lon, lat, z, shading='auto', transform=pc, "
                      f"{common})")
            for line in _mask_lines(r, d):
                w(line)
        elif c == "missing_under":
            w("")
            w("    # Missing data, and where the grid has no cells: the whole map in this")
            w("    # color, under the layer (its data covers the rest)")
            w(f"    ax.add_patch(plt.Rectangle((0, 0), 1, 1, transform=ax.transAxes, "
              f"facecolor={r['color']!r}, edgecolor='none', zorder={_num(r['zorder'])}))")
        elif c == "outline":
            w("    # The data's outer edge (between cells with data and cells without)")
            w(f"    draw_outline(ax, lon, lat, z, color={r['color']!r}, "
              f"linewidth={_num(r['width'])}, zorder={_num(r['zorder'])}, "
              f"cyclic={bool(r['cyclic'])}"
              + (", centers=True)" if r.get("centers") else ")"))
        elif c == "contour":
            d = r["layer"]
            st = dict(r["style"])
            w(f"    levels = {_arr(r['levels'])}")
            kw = (f"colors={st['colors']!r}, linewidths={_num(st['linewidths'])}, "
                  f"linestyles={list(st['linestyles'])!r}, alpha={_num(st['alpha'])}, "
                  f"zorder={_num(st['zorder'])}")
            if d.grid in ("curvilinear", "unstructured"):
                w(f"    tri, vals = mesh_triangulation(ax, lon, lat, z, cyclic={r['cyclic']})")
                w(f"    cs = Axes.tricontour(ax, tri, vals, levels=levels, {kw})")
            else:
                if r["cyclic"]:
                    w("    z, lon = add_cyclic_point(z, coord=lon)")
                w(f"    cs = ax.contour(lon, lat, z, levels=levels, transform=pc, {kw})")
            if r["labels"]:
                lo = r.get("label_opts") or {"size": r["label_size"]}
                w("    label_contours(ax, cs, " + ", ".join(f"{k}={v!r}" for k, v in lo.items())
                  + ")")
        elif c == "quiver":
            w(f"    q = ax.quiver(lon, lat, u, v, transform=pc, {_kw(r['kw'])})")
            if r.get("key"):
                key = r["key"]
                call = (f"ax.quiverkey(q, {_num(key['x'])}, {_num(key['y'])}, "
                        f"{_num(key['value'])}, {_safe(key['label'])!r}, {_kw(key['kw'])})")
                if key.get("box"):
                    w(f"    qk = {call}")
                    w(f"    box_behind_key(ax, qk, {_kw(key['box'])})")
                else:
                    w(f"    {call}")
        elif c == "barbs":
            w(f"    ax.barbs(lon, lat, u, v, transform=pc, {_kw(r['kw'])})")
        elif c == "streamplot":
            n = int(r["n"])
            w("    # Regridded onto a regular grid in the map's coordinates, then drawn")
            w("    x0, x1 = ax.get_xlim()")
            w("    y0, y1 = ax.get_ylim()")
            w(f"    xg, yg, ug, vg = vector_scalar_to_grid(pc, ax.projection, ({n}, {n}), lon, lat, "
              "np.ma.filled(u, np.nan), np.ma.filled(v, np.nan), target_extent=(x0, x1, y0, y1))")
            w(f"    Axes.streamplot(ax, xg, yg, np.ma.masked_invalid(ug), np.ma.masked_invalid(vg), "
              f"{_kw(r['kw'])})")
        elif c == "overlay":
            feature = "LAND" if r["which"] == "land" else "OCEAN"
            w("")
            w(f"    ax.add_feature(cfeature.{feature}.with_scale({r['scale']!r}), "
              f"facecolor={r['color']!r}, edgecolor='none', zorder={_num(r['zorder'])})")
        elif c == "regions":
            from esdtools.render import region_outlines
            lines = region_outlines.code_lines(r["settings"])
            if lines:
                w("")
                for line in lines:
                    w("    " + line)
        elif c == "annotations":
            from esdtools.render import overlays as ov
            lines = ov.code_lines(r["items"])
            if lines:
                w("")
                for line in lines:
                    w("    " + line)
    w("")
    w("    ax.set_xlim(xlim)")
    w("    ax.set_ylim(ylim)")
    for r in calls:
        if r["call"] == "title":
            if r.get("dx"):
                w(f"    t = ax.set_title({_safe(r['text'])!r}, {_kw(r['kw'])})")
                w("    t.set_transform(t.get_transform() + mtransforms.ScaledTranslation("
                  f"{_num(r['dx'])} / 72, 0, fig.dpi_scale_trans))   # nudged sideways")
            else:
                w(f"    ax.set_title({_safe(r['text'])!r}, {_kw(r['kw'])})")
        elif r["call"] == "figtext":
            x, y = r["xy"]
            w(f"    fig.text({_num(x)}, {_num(y)}, {_safe(r['text'])!r}, {_kw(r['kw'])})")
        elif r["call"] == "legend":
            from esdtools.render import legend as lg
            w("")
            w("    # The legend: the layers' Legend labels")
            for line in lg.code_lines(r["entries"], r["legend"], r["text"], r["face"],
                                      r["edge"]):
                w("    " + line)
    for r in calls:
        bar = r.get("bar") if r["call"] in ("filled", "gridded") else None
        if not bar or id(r) not in mappables:
            continue
        w("")
        out += colorbar_lines(mappables[id(r)], bar)
    if panel_fn:
        first = bars_out[0].record if bars_out else None
        w("")
        w(f"    return {mappables.get(id(first), 'None') if first is not None else 'None'}")
    else:
        w("")
        w("    # fig.savefig('figure.png', dpi=300, facecolor=fig.get_facecolor())")
        w("    plt.show()")
        w("")
        w("")
        w('if __name__ == "__main__":')
        w("    main()")
    w("")
    text = "\n".join(out).replace("def _lon_pm180(", "def lon_pm180(")
    if panel_fn:
        return text                            # tidied with the whole figure (figure_code)
    from esdtools.export.script_tidy import tidy
    with perf.step("script: tidy"):
        text = tidy(text).rstrip("\n")
    # The settings for Load…, out of the way at the end.
    with perf.step("script: the plot's settings"):
        settings = "\n".join(_state_block(doc))
    return (text + "\n\n\n# --- The plot's settings, for Plot Studio's Load... (not used by "
            "the code above) ---\n" + settings + "\n")


def colorbar_lines(var: str, bar: Dict[str, Any], fig: str = "fig",
                   indent: str = "    ") -> List[str]:
    """The lines that draw a recorded colorbar (colorbars._place_colorbars'
    record) for the mappable `var`, on `fig`."""
    out: List[str] = []

    def w(line):
        out.append(indent + line)
    axis = "xaxis" if bar["orientation"] != "vertical" else "yaxis"
    w(f"cax = {fig}.add_axes({[round(float(v), 5) for v in bar['rect']]})")
    w(f"cb = {fig}.colorbar({var}, cax=cax, orientation={bar['orientation']!r}, "
      f"extend={bar['extend']!r})")
    if bar["ticks"] is not None:
        w(f"cb.set_ticks({[float(t) for t in bar['ticks']]!r})")
        w(f"cb.ax.{axis}.set_major_formatter(FuncFormatter(lambda v, _p: f'{{v:.4g}}'))")
        w(f"cb.ax.{axis}.set_minor_formatter(FuncFormatter(lambda v, _p: ''))")
    w(f"cb.set_label({_safe(bar['label'])!r}, color={bar['color']!r}, {_kw(bar['label_kw'])})")
    tick_color = bar.get("tick_color", bar["color"])
    marks = bar.get("marks")
    if marks and not marks.get("labels") and not marks.get("rotation") \
            and marks.get("minor") == "off":
        # Plain ticks: two lines rather than the style_colorbar_ticks helper.
        w(f"cb.ax.tick_params(direction={marks['dir']!r}, length={_num(marks['length'])}, "
          f"width={_num(marks['width'])}, colors={bar.get('mark_color', tick_color)!r}, "
          f"labelcolor={tick_color!r}, labelsize={_num(bar['tick_size'])})")
        w("cb.minorticks_off()")
    elif marks:
        w(f"style_colorbar_ticks(cb, {bar['orientation']!r}, {marks!r}, "
          f"{tick_color!r}, {bar.get('mark_color', tick_color)!r}, "
          f"{_num(bar['tick_size'])})")
    else:
        w(f"cb.ax.tick_params(colors={tick_color!r}, labelsize={_num(bar['tick_size'])})")
    tick_kw = {k: v for k, v in (bar.get("tick_kw") or {}).items()
               if v and (k, v) not in _DEFAULT_KW}
    if tick_kw:
        w("for _lbl in list(cb.ax.get_xticklabels()) + list(cb.ax.get_yticklabels()):")
        w(f"    _lbl.set_fontweight({tick_kw.get('fontweight', 'normal')!r})")
        w(f"    _lbl.set_fontstyle({tick_kw.get('fontstyle', 'normal')!r})")
        if tick_kw.get("fontfamily"):
            w(f"    _lbl.set_fontfamily({tick_kw['fontfamily']!r})")
    w(f"cb.outline.set_edgecolor({bar['outline']!r})")
    return out
