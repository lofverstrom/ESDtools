"""
cli.py

Command-line options: start Plot Studio with layers already filled in.

    python main.py FILE [layer options] [+ [FILE] [layer options]] ... [global options]

Each layer is a file followed by its options. A '+' starts the next layer,
and a layer that doesn't name a file uses the previous layer's file. Global
options (--plot, --projection, --region) can go anywhere.

No Qt in here. Parsing is pure; resolving a layer against its file (turning a
date into a step, "@500" into a level) needs the data model, and reports
problems as warnings instead of refusing to start, so a small mistake on the
command line still opens the window with everything else filled in.
"""
from __future__ import annotations

import argparse
import difflib
import re
import sys
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from esdtools.core import lazy

# numpy when first used, not when the window starts (core/lazy.py).
np = lazy.module("numpy")

from esdtools.core import data_model as dm

LAYER_SEPARATOR = "+"

USAGE = "python main.py [FILE] [layer options] [+ [FILE] [layer options] ...] [global options]"

DESCRIPTION = """\
Open Plot Studio with layers already filled in. Everything is optional:
with no arguments the window opens empty.

Layers are separated by '+'. A layer without a FILE uses the previous
layer's file, so '+ -v psl -p contour' adds a second variable from the same
file."""

EPILOG = """\
examples:
  python main.py atm.nc
  python main.py atm.nc -v tas
  python main.py data/tas_*.nc -v tas              (several files: one time series)
  python main.py 'data/tas_{1990..1999}.nc' -v tas (quoted: the app expands it)
  python main.py atm.nc -v tas -t 1995-06 -p gridded
  python main.py atm.nc -v T -l @500 -t 15
  python main.py atm.nc -v u10,v10                 (a vector layer: U,V)
  python main.py atm.nc -v tas + -v psl -p contour + -v u10,v10 -s arrows --plot
  python main.py atm.nc -v tas --projection Robinson --region "North Atlantic" --plot
  python main.py --list atm.nc                     (print the variables and exit)

timesteps (-t):   15 is the 15th step, -1 the last; a date such as 1995-06-15,
                  1995-06 or 1995 picks the first step that starts with it.
levels (-l):      12 is the 12th level; @500 picks the level nearest 500 in
                  the coordinate's own units (hPa, m, ...).
plot types (-p):  filled (contourf), gridded (pcolormesh), contour, vector.
                  quiver, arrows, barbs and streamlines also mean vector, and
                  set how it is drawn."""


@dataclass
class LayerArgs:
    """One layer as typed on the command line, before it meets its file."""

    file: str = ""
    var: str = ""
    time: str = ""
    level: str = ""
    plot_type: str = ""
    vector_style: str = ""
    name: str = ""


@dataclass
class CliRequest:
    layers: List[LayerArgs] = field(default_factory=list)
    go_to_plot: bool = False
    projection: str = ""
    region: str = ""
    list_only: bool = False
    list_projections: bool = False
    timing: bool = False
    #: Exercises without their limits, to try them (core/exercise.teacher_mode).
    teacher: bool = False


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="python main.py", usage=USAGE, description=DESCRIPTION, epilog=EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter)
    layer = p.add_argument_group("layer options (apply to the layer they follow)")
    layer.add_argument("file", nargs="*", default=[], metavar="FILE",
                       help="data file, an OPeNDAP URL, or several files (a shell "
                            "wildcard such as tas_*.nc, 'tas_{1990..1999}.nc', or "
                            "'re:tas_\\d{4}\\.nc'): opened as one dataset, its time axis "
                            "in date order")
    layer.add_argument("-v", "--var", default="", metavar="NAME",
                       help="variable; for a vector give both components: u10,v10")
    layer.add_argument("-t", "--time", default="", metavar="STEP",
                       help="step number (1-based, -1 = last) or a date prefix")
    layer.add_argument("-l", "--level", default="", metavar="LEVEL",
                       help="level number (1-based), or @VALUE for the nearest level")
    layer.add_argument("-p", "--plot-type", default="", metavar="TYPE",
                       help="filled | gridded | contour | vector (see below)")
    layer.add_argument("-s", "--vector-style", default="", metavar="STYLE",
                       help="streamlines | arrows | barbs (vector layers)")
    layer.add_argument("-n", "--name", default="", metavar="NAME",
                       help="a name for the layer in the sidebar")
    glob = p.add_argument_group("global options")
    glob.add_argument("--plot", action="store_true",
                      help="open the Plot page straight away")
    glob.add_argument("--projection", default="", metavar="NAME",
                      help="map projection, e.g. Robinson, Orthographic, 'North Polar Stereo'")
    glob.add_argument("--region", default="", metavar="NAME",
                      help="zoom the map to a region, e.g. Europe, 'North Atlantic'")
    glob.add_argument("--list", action="store_true",
                      help="print the variables in each FILE and exit")
    glob.add_argument("--list-projections", action="store_true",
                      help="print the projection and region names and exit")
    glob.add_argument("--timing", action="store_true",
                      help="log how long reading, drawing and saving take (to the terminal "
                           "and ~/PlotStudio-timing.log)")
    glob.add_argument("--teacher", "--testmode", dest="teacher", action="store_true",
                      help="teacher (test) mode: exercises show every hint, as often as you "
                           "like, and the solution before submitting; nothing is kept on "
                           "this computer")
    return p


def split_layers(argv: Sequence[str]) -> List[List[str]]:
    groups: List[List[str]] = [[]]
    for token in argv:
        if token == LAYER_SEPARATOR:
            groups.append([])
        else:
            groups[-1].append(token)
    return groups


_STYLE_ALIASES = {"streamlines": "streamlines", "streamline": "streamlines", "stream": "streamlines",
                  "arrows": "quiver", "arrow": "quiver", "quiver": "quiver",
                  "barbs": "barbs", "barb": "barbs"}


def parse(argv: Sequence[str], parser: Optional[argparse.ArgumentParser] = None) -> CliRequest:
    """Parse the command line (without the program name).

    Raises SystemExit through argparse on a syntax error, like any CLI.
    """
    parser = parser or build_parser()
    request = CliRequest()
    previous_file = ""
    for i, group in enumerate(split_layers(list(argv))):
        ns = parser.parse_args(group)
        request.go_to_plot |= ns.plot
        request.list_only |= ns.list
        request.list_projections |= ns.list_projections
        request.timing |= ns.timing
        request.teacher |= ns.teacher
        request.projection = ns.projection or request.projection
        request.region = ns.region or request.region

        files = [f for f in (ns.file if isinstance(ns.file, list) else [ns.file]) if f]
        given = files[0] if len(files) == 1 else dm.files_to_pattern(files) if files else ""
        layer = LayerArgs(file=given or previous_file, var=ns.var, time=ns.time,
                          level=ns.level, name=ns.name)
        if ns.plot_type:
            key = ns.plot_type.strip().lower()
            if key not in dm.PLOT_TYPE_ALIASES:
                parser.error(f"layer {i + 1}: unknown plot type '{ns.plot_type}' "
                             f"(choose from filled, gridded, contour, vector)")
            layer.plot_type = dm.PLOT_TYPE_ALIASES[key]
            if key in _STYLE_ALIASES:            # -p quiver means vector, drawn as arrows
                layer.vector_style = _STYLE_ALIASES[key]
        if ns.vector_style:
            key = ns.vector_style.strip().lower()
            if key not in _STYLE_ALIASES:
                parser.error(f"layer {i + 1}: unknown vector style '{ns.vector_style}' "
                             f"(choose from streamlines, arrows, barbs)")
            layer.vector_style = _STYLE_ALIASES[key]
        if "," in layer.var and not layer.plot_type:
            layer.plot_type = "vector"           # -v u10,v10 is a vector by itself
        if layer.var.count(",") > 1:
            parser.error(f"layer {i + 1}: -v takes one variable, or two for a vector (u,v)")
        # A group with only global options (or an empty trailing "+") adds
        # no layer; anything layer-specific does.
        if any((given, ns.var, ns.time, ns.level, ns.plot_type, ns.vector_style, ns.name)):
            request.layers.append(layer)
            previous_file = layer.file
    return request


# ---------------------------------------------------------------------------
# Resolving against the data
# ---------------------------------------------------------------------------
def _closest(name: str, options: Sequence[str]) -> str:
    near = difflib.get_close_matches(name, list(options), n=3, cutoff=0.5)
    return f" Did you mean {', '.join(near)}?" if near else ""


def _match_variable(name: str, info: dm.DatasetInfo) -> Tuple[Optional[str], str]:
    """(matched name, warning). Exact first, then case-insensitive."""
    if name in info.variables:
        return name, ""
    lower = {n.lower(): n for n in info.variables}
    if name.lower() in lower:
        return lower[name.lower()], ""
    return None, f"no variable '{name}' in {info.path}.{_closest(name, list(info.variables))}"


def resolve_time(text: str, labels: Sequence[dm.TimeLabel]) -> Tuple[Optional[int], str]:
    """A 0-based index from '15', '-1' or a date prefix like '1995-06'."""
    text = text.strip()
    n = len(labels)
    if not n:
        return None, "the variable has no time axis, so -t was ignored"
    if re.fullmatch(r"-?\d+", text) and not re.fullmatch(r"\d{4}", text):
        k = int(text)
        index = k - 1 if k > 0 else n + k
        if not 0 <= index < n:
            return None, f"step {text} is out of range (1 to {n})"
        return index, ""
    # A date, or a four-digit year: first step whose label starts with it.
    for i, label in enumerate(labels):
        if label.text.startswith(text):
            return i, ""
    if re.fullmatch(r"\d{4}", text):                # a bare number after all
        k = int(text)
        if 1 <= k <= n:
            return k - 1, ""
    return None, f"no timestep matches '{text}' ({labels[0].text} to {labels[-1].text})"


def resolve_level(text: str, values, labels: Sequence[str]) -> Tuple[Optional[int], str]:
    """A 0-based index from '12' or the nearest value to '@500'."""
    text = text.strip()
    n = len(labels)
    if not n:
        return None, "the variable has no level axis, so -l was ignored"
    if text.startswith("@"):
        try:
            target = float(text[1:])
        except ValueError:
            return None, f"can't read a number from '{text}'"
        try:
            numeric = np.asarray(values, dtype=float)
        except (TypeError, ValueError):
            return None, "the level coordinate isn't numeric, so give a level number"
        if numeric.size != n or not np.isfinite(numeric).any():
            return None, "the level coordinate has no usable values"
        return int(np.nanargmin(np.abs(numeric - target))), ""
    if re.fullmatch(r"-?\d+", text):
        k = int(text)
        index = k - 1 if k > 0 else n + k
        if not 0 <= index < n:
            return None, f"level {text} is out of range (1 to {n})"
        return index, ""
    return None, f"can't read level '{text}': give a number, or @VALUE"


def layer_shell(args: LayerArgs) -> dm.LayerSpec:
    """The layer as typed, without opening its file: its path, name, plot
    type and vector style (the window shows these at once, while the file
    opens: app/window.py)."""
    spec = dm.LayerSpec(path=dm.normalize_path(args.file), name=args.name or "Layer",
                        auto_named=not args.name)
    if args.plot_type:
        spec.plot_type = args.plot_type
    if args.vector_style:
        spec.vector_style = args.vector_style
    return spec


def resolve_layer(args: LayerArgs, store: dm.DatasetStore) -> Tuple[dm.LayerSpec, List[str]]:
    """Turn typed options into a LayerSpec, opening the file to check them.

    Whatever can't be resolved is left for the form to fill in, and comes
    back as a warning.
    """
    warnings: List[str] = []
    spec = layer_shell(args)
    if not spec.path:
        if args.var or args.time or args.level:
            warnings.append("options were given without a file, so they were ignored")
        return spec, warnings
    try:
        info = store.open(spec.path)
    except dm.DataError as exc:
        return spec, [f"{args.file}: {exc}"]

    if args.var:
        names = [n.strip() for n in args.var.split(",") if n.strip()]
        u, warn = _match_variable(names[0], info)
        if warn:
            warnings.append(warn)
        elif not info.variables[u].plottable:
            warnings.append(f"{u} can't be drawn as a map ({info.variables[u].reason})")
        else:
            spec.variable = u
        if len(names) > 1:
            v, warn = _match_variable(names[1], info)
            if warn:
                warnings.append(warn)
            else:
                spec.v_variable = v

    var = info.variables.get(spec.variable)
    if args.time:
        if var is None:
            warnings.append("-t needs a variable (-v), so it was ignored")
        else:
            index, warn = resolve_time(args.time, info.time_labels(var.time_dim))
            if warn:
                warnings.append(warn)
            else:
                spec.time_index = index
                # A timestep chosen for this layer on its own: keep it.
                spec.sync_time = False
    if args.level:
        if var is None:
            warnings.append("-l needs a variable (-v), so it was ignored")
        else:
            dim = var.level_dim
            values = info.dataset[dim].values if (dim and dim in info.dataset.variables) else []
            index, warn = resolve_level(args.level, values, info.level_labels(dim))
            if warn:
                warnings.append(warn)
            else:
                spec.level_index = index
    if not args.plot_type:
        dm.auto_dots(spec, var)                # (stations: dots, unless -p said otherwise)
    return spec, warnings


def list_variables(path: str, store: dm.DatasetStore, out=sys.stdout) -> int:
    """Print what --list prints. Returns an exit status."""
    try:
        info = store.open(path)
    except dm.DataError as exc:
        print(f"{path}: {exc}", file=sys.stderr)
        return 1
    print(f"{info.path}  ({info.format}; " +
          ", ".join(f"{k} {v}" for k, v in info.dims.items()) + ")", file=out)
    width = max((len(n) for n in info.variables), default=4)
    for name, var in info.variables.items():
        dims = "×".join(var.dims) or "scalar"
        mark = " " if var.plottable else "‒"
        note = var.long_name + (f" [{var.units}]" if var.units else "")
        if not var.plottable:
            note = f"(can't map: {var.reason}) {note}".strip()
        print(f" {mark} {name:<{width}}  {dims:<22}  {note}", file=out)
    return 0
