"""
notebook.py

Plot Studio in a Jupyter notebook (or Google Colab, or any Python
script): the same maps as the app, drawn by the same code, from a few lines
of Python. No Qt: nothing here opens a window.

    from esdtools import notebook as cp

    cp.variables("ws.nc")                          # what the file holds
    p = cp.plot("ws.nc", "ws", time="2013-04-27", projection="North Polar Stereo")
    p                                              # shown in the notebook
    p.add(var="u10,v10", style="arrows")           # another layer: wind arrows
    p.step()                                       # the next time step
    p.save("ws.png", dpi=200)                      # as Save figure would
    p.to_pstudio("ws.pstudio")                         # open it in the app later

    p = cp.open("figure1.pstudio")                   # a plot saved in the app

Layers are the app's own (core/data_model.LayerSpec); reading and
pre-processing are render/layer_data.prepare_layers, drawing is
render/figure.build_figure and saving render/draw.save, exactly as the app
draws and saves. A step number is the one the app shows (1 is the first,
-1 the last); a date such as "1995-06" or "1995-06-15" picks the first step
that starts with it (core/cli.py's -t). Figures use every point of the data,
as the app's saved figures do (Settings › Save every point).

Each layer's style is set with the same names the app keeps
(render/defaults.DEFAULTS), e.g. cmap="RdBu_r", n_levels=12, alpha=0.8 for
a filled layer, or arrow_density=25 for arrows; p.settings(1) lists them.
"""
from __future__ import annotations

import copy
import difflib
import io
import warnings
from typing import Any, Dict, List, Optional, Sequence, Union

from esdtools.core import data_model as dm

__all__ = ["plot", "open", "variables", "projections", "regions", "Plot"]

#: The store files are opened in (one for the notebook; Plot(store=...) for another).
_STORE: Optional[dm.DatasetStore] = None

Step = Union[int, str, None]


def _store() -> dm.DatasetStore:
    global _STORE
    if _STORE is None:
        _STORE = dm.DatasetStore()
    return _STORE


def close() -> None:
    """Close every file this notebook opened."""
    global _STORE
    if _STORE is not None:
        _STORE.close_all()
        _STORE = None


# ---------------------------------------------------------------------------
# What's there
# ---------------------------------------------------------------------------
def variables(path: str, store: Optional[dm.DatasetStore] = None) -> List[str]:
    """Print the variables in a file (as `python main.py --list FILE` does)
    and return the names of those that can be drawn on a map."""
    import sys
    from esdtools.core import cli
    store = store or _store()
    # sys.stdout as it is now: a notebook replaces it with the cell's output
    # (cli.list_variables' default is the one there was when it was imported:
    # the terminal Jupyter was started from).
    if cli.list_variables(path, store, out=sys.stdout) != 0:
        return []
    info = store.open(path)
    return [name for name, var in info.variables.items() if var.plottable]


def projections() -> List[str]:
    """The projections' names (for plot(projection=...))."""
    from esdtools.core import map_bridge as mb
    return [label for _category, _key, label in mb.projection_names()]


def regions() -> List[str]:
    """The regions' names (for plot(region=...))."""
    from esdtools.core import map_bridge as mb
    return list(mb.load()[0].REGIONS)


# ---------------------------------------------------------------------------
# Making a plot
# ---------------------------------------------------------------------------
def plot(path: str, var: str, time: Step = None, level: Step = None, kind: str = "",
         style: str = "", name: str = "", projection: str = "", region: str = "",
         title: str = "", store: Optional[dm.DatasetStore] = None, **settings) -> "Plot":
    """A map of one variable (two, "u10,v10", for wind arrows): see Plot.add
    for the layer's options. `projection` and `region` as in the app
    (cp.projections(), cp.regions()); `title` above the map."""
    p = Plot(store=store)
    p.add(path, var, time=time, level=level, kind=kind, style=style, name=name, **settings)
    if projection:
        p.projection(projection)
    if region:
        p.region(region)
    if title:
        p.title(title)
    return p


def open(path: str, store: Optional[dm.DatasetStore] = None) -> "Plot":   # noqa: A001
    """A plot saved in the app (a .pstudio file, or an advanced Python script
    exported from it): its layers, map and titles."""
    from esdtools.core import plot_state
    layers, map_state, figure, notes = plot_state.read(path)
    p = Plot(store=store)
    for note in notes:
        p._warn(note)
    store = p.store
    for spec in layers:
        if spec.path:
            try:
                store.open(spec.path)
            except dm.DataError as exc:
                p._warn(f"{spec.name}: {exc}")
    p.layers = list(layers)
    if map_state:
        from esdtools.core import map_bridge as mb
        p._map = mb.normalize(copy.deepcopy(map_state))
    p._figure = copy.deepcopy(figure)
    return p


class Plot:
    """A map with layers, as on the app's Plot page. Shown in a notebook by
    itself; every method that changes it returns it, so calls can be chained
    and the last one shows the map: p.step().region("Greenland")."""

    def __init__(self, store: Optional[dm.DatasetStore] = None):
        from esdtools.core import map_bridge as mb
        ok, why = mb.available()
        if not ok:
            raise RuntimeError(why)
        self.store = store or _store()
        self.layers: List[dm.LayerSpec] = []
        self._map: Dict[str, Any] = mb.normalize(mb.default_state())
        #: The figure options as a .pstudio keeps them (titles, ...).
        self._figure: Dict[str, Any] = {}
        #: Layers read already (prepare_layers' cache): a restyle reads nothing.
        self._cache: Dict[str, Any] = {}
        #: Everything that couldn't be done as asked, in words.
        self.warnings: List[str] = []

    # -- layers ---------------------------------------------------------------
    def add(self, path: str = "", var: str = "", time: Step = None, level: Step = None,
            kind: str = "", style: str = "", name: str = "", **settings) -> "Plot":
        """Another layer, drawn over the ones before.

        path:   the file (or files: "tas_*.nc"; an OPeNDAP URL); none: the
                previous layer's file
        var:    the variable; two for a vector layer: "u10,v10"
        time:   the step (1 the first, -1 the last) or a date ("1995-06");
                none: the same step as the other layers from that file
        level:  the level (1 the first) or "@500" for the nearest to 500
        kind:   filled, gridded, contour or vector (or contourf,
                pcolormesh, lines, arrows, barbs, streamlines)
        style:  vector layers: arrows, barbs or streamlines
        name:   the layer's name
        **settings: its style, by the app's names (Plot.settings lists them)
        """
        from esdtools.core import cli
        if not path and self.layers:
            path = self.layers[-1].path
        if not path or not var:
            raise ValueError("a layer needs a file and a variable, e.g. "
                             "p.add('ws.nc', 'ws')")
        args = cli.LayerArgs(file=str(path), var=str(var), name=name,
                             time="" if time is None else str(time),
                             level="" if level is None else str(level))
        if kind:
            key = kind.strip().lower()
            if key not in dm.PLOT_TYPE_ALIASES:
                raise ValueError(f"unknown kind '{kind}': filled, gridded, contour or vector")
            args.plot_type = dm.PLOT_TYPE_ALIASES[key]
            if key in cli._STYLE_ALIASES:
                args.vector_style = cli._STYLE_ALIASES[key]
        if style:
            key = style.strip().lower()
            if key not in cli._STYLE_ALIASES:
                raise ValueError(f"unknown style '{style}': arrows, barbs or streamlines")
            args.vector_style = cli._STYLE_ALIASES[key]
            args.plot_type = args.plot_type or "vector"
        if "," in args.var and not args.plot_type:
            args.plot_type = "vector"                 # "u10,v10" is a vector by itself
        spec, notes = cli.resolve_layer(args, self.store)
        if not spec.variable:
            raise ValueError("; ".join(notes) or f"can't draw '{var}' from {path}")
        for note in notes:
            self._warn(f"{spec.name if name else var}: {note}")
        if not name:
            spec.name = f"Layer {len(self.layers) + 1}"
        if time is None:
            # As the app's "Sync time": the step the file's other layers show.
            same = next((s for s in self.layers if s.path == spec.path and s.variable), None)
            if same is not None and self._steps(spec) == self._steps(same):
                spec.time_index = same.time_index
        spec.settings.update(self._checked(spec.plot_type, settings))
        self.layers.append(spec)
        return self

    def remove(self, layer: Union[int, str]) -> "Plot":
        """Take a layer off (its number, 1 the first, or its name)."""
        del self.layers[self._index(layer)]
        return self

    def style(self, layer: Union[int, str] = 1, **settings) -> "Plot":
        """Change a layer's style, e.g. p.style(1, cmap="viridis", n_levels=15)."""
        spec = self.layers[self._index(layer)]
        spec.settings.update(self._checked(spec.plot_type, settings))
        return self

    def settings(self, layer: Union[int, str] = 1) -> Dict[str, Any]:
        """A layer's style as it will be drawn: the app's defaults for its
        kind, with what was set (style(), or plot()/add() keywords)."""
        from esdtools.render import defaults as D
        spec = self.layers[self._index(layer)]
        out = copy.deepcopy(D.DEFAULTS.get(spec.plot_type, {}))
        out.update(spec.settings)
        return out

    def show(self, layer: Union[int, str], on: bool = True) -> "Plot":
        """Show or hide a layer (kept, not drawn)."""
        self.layers[self._index(layer)].visible = bool(on)
        return self

    def hide(self, layer: Union[int, str]) -> "Plot":
        return self.show(layer, False)

    # -- time -------------------------------------------------------------------
    def time(self, when: Step) -> "Plot":
        """Every layer with a time axis to this step (1 the first, -1 the
        last) or date ("1995-06-15")."""
        from esdtools.core import cli
        moved = 0
        for spec in self.layers:
            labels = self._steps(spec)
            if not labels:
                continue
            index, note = cli.resolve_time(str(when), labels)
            if index is None:
                self._warn(f"{spec.name}: {note}")
                continue
            spec.time_index, spec.time_blend = index, None
            moved += 1
        if not moved:
            self._warn("no layer has a time axis to move")
        return self

    def step(self, n: int = 1) -> "Plot":
        """n steps on (back, if negative), as the app's time bar: every layer
        that moves in time, lined up by date when they differ."""
        from esdtools.core import timeline
        times = timeline.layer_times(self.layers, self.store)
        moved = timeline.apply_delta(self.layers, times, int(n))
        if moved != int(n):
            self._warn("that's as far as every moving layer has data"
                       + (f" ({moved} step{'s' if abs(moved) != 1 else ''} moved)"
                          if moved else ""))
        return self

    @property
    def when(self) -> str:
        """The date each layer shows, as the layer tabs in the app say it."""
        return "; ".join(f"{d.name}: {d.when}" for d in self.data() if d.when)

    # -- the map -----------------------------------------------------------------
    def projection(self, name: str, **params) -> "Plot":
        """The map's projection, by its name in the app (cp.projections()),
        e.g. "Robinson", "North Polar Stereo"; `params` as Projection Studio
        keeps them (central_longitude=..., ...)."""
        from esdtools.core import map_bridge as mb
        key = mb.find_projection(name)
        if key is None:
            raise ValueError(f"unknown projection '{name}'"
                             + _closest(name, projections()))
        self._map = mb.with_projection(self._map, key)
        if params:
            self._map["params"] = dict(self._map.get("params") or {}, **params)
            self._map = mb.normalize(self._map)
        return self

    def region(self, name: str) -> "Plot":
        """Zoom the map to a region (cp.regions()), e.g. "Europe", "Arctic"."""
        from esdtools.core import map_bridge as mb
        found = mb.find_region(name)
        if found is None:
            raise ValueError(f"unknown region '{name}'" + _closest(name, regions()))
        self._map = mb.with_region(self._map, found)
        return self

    def zoom(self, factor: float) -> "Plot":
        """Zoom the map in (more than 1) or out, about its centre."""
        from esdtools.core import map_bridge as mb
        self._map = mb.with_zoom(self._map, float(self._map.get("zoom", 1.0)) * float(factor))
        return self

    def map(self, **content) -> "Plot":
        """The map's features as the Map tab sets them, e.g. coastlines=True,
        borders=True, gridlines=False, style="dark" (Projection Studio's
        map content)."""
        from esdtools.core import map_bridge as mb
        st = copy.deepcopy(self._map)
        st["content"].update(content)
        self._map = mb.normalize(st)
        return self

    def title(self, center: str = "", left: str = "", right: str = "") -> "Plot":
        """The titles above the map (the app's Titles card)."""
        titles = dict(self._figure.get("titles") or {})
        titles.update(left=left, center=center, right=right)
        self._figure["titles"] = titles
        return self

    @property
    def map_state(self) -> Dict[str, Any]:
        """The map as the app and Projection Studio keep it (a copy)."""
        return copy.deepcopy(self._map)

    # -- reading and drawing --------------------------------------------------------
    def data(self) -> list:
        """Each shown layer's data as drawn (render/layer_data.LayerData: lon, lat,
        z or u and v, units, label, when), read and pre-processed as the app
        does. Read once; a change of style reads nothing."""
        from esdtools.render import map_render as mr
        if not self.layers:
            raise ValueError("no layers yet: p.add(file, variable)")
        for spec in self.layers:
            if spec.view != "map":
                raise ValueError(f"{spec.name}: sections and Hovmöller diagrams can't be "
                                 "drawn from a notebook yet; open the plot in the app")
        # Hidden layers aren't read (unless a shown formula of layers needs
        # them) or drawn, as in the app.
        out, problems = mr.prepare_layers(self.layers, self.store, self._cache,
                                          skip_hidden=True)
        for problem in problems:
            self._warn(problem)
        return [d for d in out if self.layers[d.index].visible]

    def options(self) -> Dict[str, Any]:
        """The figure options the drawing uses (render/defaults.options_for),
        every point drawn as in the app's saved figures."""
        from esdtools.render import map_render as mr
        opts = mr.options_for(self._figure)
        opts["thin"], opts["stride"] = False, 1
        return opts

    def figure(self, width: float = 10.0, height: float = 6.5):
        """The figure as a matplotlib Figure (width and height in inches). To
        write it, use save(): fonts are set while the file is written."""
        from esdtools.render import map_render as mr
        from esdtools.render.figure import _font_context
        data, opts = self.data(), self.options()
        with _font_context(opts):
            return mr.build_figure(self._map, data, int(width * 100), int(height * 100),
                                   100.0, opts)

    def save(self, path: str, width: float = 10.0, height: float = 6.5, dpi: int = 200,
             fmt: str = "", transparent: bool = False, tight: bool = False,
             part: str = "all") -> str:
        """Write the figure (PNG, JPEG, PDF, SVG, ...; from the name or `fmt`),
        as the app's Save figure does. Returns the path."""
        from esdtools.render import map_render as mr
        mr.save(str(path), self._map, self.data(), float(width), float(height), int(dpi),
                self.options(), transparent=bool(transparent), fmt=fmt, part=part,
                tight=bool(tight))
        return str(path)

    def png(self, width: float = 10.0, height: float = 6.5, dpi: int = 100) -> bytes:
        """The figure as PNG bytes (what the notebook shows)."""
        from esdtools.render import map_render as mr
        from esdtools.render.figure import _font_context
        data, opts = self.data(), self.options()
        buf = io.BytesIO()
        with _font_context(opts):
            fig = mr.build_figure(self._map, data, int(width * 100), int(height * 100),
                                  100.0, opts)
            fig.savefig(buf, format="png", dpi=int(dpi), facecolor=fig.get_facecolor())
        return buf.getvalue()

    def _repr_png_(self) -> Optional[bytes]:
        """Jupyter shows the map (IPython's rich display)."""
        try:
            return self.png()
        except Exception as exc:                  # noqa: BLE001 - said, not raised
            warnings.warn(f"Plot Studio couldn't draw the map: {exc}", stacklevel=2)
            return None

    def __repr__(self) -> str:
        lines = [f"Plot Studio plot: {len(self.layers)} layer"
                 f"{'s' if len(self.layers) != 1 else ''}, "
                 f"{self._map.get('projection', '?')} map"]
        for i, spec in enumerate(self.layers, 1):
            what = spec.variable + (f",{spec.v_variable}" if spec.v_variable else "")
            hidden = "" if spec.visible else " (hidden)"
            lines.append(f"  {i}. {spec.name}: {what} ({spec.plot_type}), step "
                         f"{spec.time_index + 1}{hidden}")
        return "\n".join(lines)

    # -- to the app -----------------------------------------------------------------
    def to_pstudio(self, path: str) -> str:
        """Save the plot as a .pstudio file, which the app opens (File › Load
        plot, or python main.py plot.pstudio). Returns the path."""
        from esdtools.core import plot_state
        path = str(path)
        if not plot_state.is_plot_file(path):
            path += "." + plot_state.EXTENSION
        figure = dict(self._figure, thin=False, stride=1)
        plot_state.write(path, plot_state.make(self.layers, self._map, figure, path,
                                               "notebook"))
        return path

    # -- helpers ----------------------------------------------------------------------
    def _warn(self, text: str) -> None:
        if text not in self.warnings:
            self.warnings.append(text)
            warnings.warn(text, stacklevel=3)

    def _index(self, layer: Union[int, str]) -> int:
        if isinstance(layer, str):
            for i, spec in enumerate(self.layers):
                if spec.name == layer:
                    return i
            raise ValueError(f"no layer named '{layer}' (layers: "
                             f"{', '.join(s.name for s in self.layers) or 'none'})")
        i = int(layer)
        if not 1 <= i <= len(self.layers) and not -len(self.layers) <= i <= -1:
            raise IndexError(f"layer {layer}: there are {len(self.layers)} (1 the first)")
        return i - 1 if i > 0 else len(self.layers) + i

    def _steps(self, spec: dm.LayerSpec) -> Sequence[Any]:
        info = self.store.get(spec.path)
        var = info.variables.get(spec.variable) if info is not None else None
        if var is None or not var.time_dim:
            return []
        return info.time_labels(var.time_dim)

    @staticmethod
    def _checked(kind: str, settings: Dict[str, Any]) -> Dict[str, Any]:
        """The style settings, each a name the app knows for this kind."""
        from esdtools.render import defaults as D
        known = D.DEFAULTS.get(kind, {})
        for key in settings:
            if key not in known:
                raise ValueError(f"'{key}' isn't a setting of a {kind} layer"
                                 + _closest(key, list(known)))
        return dict(settings)


def _closest(name: str, options: Sequence[str]) -> str:
    near = difflib.get_close_matches(name, list(options), n=3, cutoff=0.5)
    return f" (did you mean {', '.join(repr(n) for n in near)}?)" if near else ""
