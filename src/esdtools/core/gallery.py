"""
gallery.py

Start from an example: the example plots (.pstudio files in an examples
folder's plots/, one folder per theme), each with a title, a line saying
what it is, the data files it needs (and whether they are there), and a
small picture of it drawn as Save figure draws it. No Qt.

    folder = find_examples()                     # or None
    for group in list_examples(folder):
        for ex in group.examples:
            png = preview_path(ex)               # cached; None until drawn
            ...
            render_preview(ex)                   # (slow: in the background)

Where the examples are (the first found):
    1. Settings › Examples folder (the "examples_dir" setting), given as
       `chosen`;
    2. the ESDTOOLS_EXAMPLES environment variable;
    3. examples/ beside the package's source (a copy of the repository);
    4. examples/ in the current folder.
A folder counts when it has a plots/ folder (or is one) with .pstudio files.

Pictures are kept in the cache folder (cache_dir()): ~/Library/Caches/ESD
tools/gallery on a Mac, %LOCALAPPDATA%\\ESD tools\\Cache\\gallery on
Windows, ~/.cache/esdtools/gallery elsewhere. Each is named by a hash of the
plot file and its data files' sizes and times, so a changed example is
drawn again. Nothing about the folders is written anywhere else.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

#: The picture's width (pixels); cards show it at about half that (sharp on
#: high-density screens).
PREVIEW_W = 480
#: Bumped when the pictures should all be drawn again (a drawing change).
PREVIEW_VERSION = 1
#: The figure the picture is drawn at (inches), as a window of usual size.
FIGURE_IN = (10.0, 6.5)
EXT = ".pstudio"

#: Names for the theme folders (others: the folder's name, capitalized).
GROUP_TITLES = {
    "atmosphere": "Atmosphere", "ocean": "Ocean", "sections": "Sections",
    "hovmoller": "Hovmöller diagrams", "tables": "Tables (CSV, text, Excel)",
    "grids": "Model grids", "unstructured": "Unstructured grids",
    "regions": "Regions", "overlays": "Overlays", "background": "Backgrounds",
    "backgrounds": "Backgrounds", "gridlines": "Gridlines",
}
#: The order of the themes: data first, then the look of the map.
GROUP_ORDER = ("atmosphere", "ocean", "sections", "hovmoller", "tables", "regions",
               "grids", "unstructured", "overlays", "background", "backgrounds",
               "gridlines")
VIEW_WORDS = {"map": "Map", "section": "Section", "hovmoller": "Hovmöller", "line": "Line plot"}
PLOT_WORDS = {"filled": "filled contours", "contour": "contours", "gridded": "grid cells",
              "vector": "arrows", "streamlines": "streamlines", "hatching": "hatching",
              "line": "lines", "points": "points"}


@dataclass
class Example:
    path: str
    group: str                       # the folder's name: "atmosphere"
    title: str                       # "Northern Hemisphere winter jet streams"
    what: str = ""                   # "Map · NorthPolarStereo · filled contours, contours"
    files: List[str] = field(default_factory=list)      # data files' names
    missing: List[str] = field(default_factory=list)    # those not found
    number: int = 0                  # its place in the theme (from the name)

    @property
    def ready(self) -> bool:
        return not self.missing


@dataclass
class Group:
    name: str
    title: str
    examples: List[Example] = field(default_factory=list)


# ---------------------------------------------------------------------------
# Where
# ---------------------------------------------------------------------------
def plots_of(folder: str) -> Optional[str]:
    """The plots folder of an examples folder (or the folder, if it is one)."""
    if not folder:
        return None
    folder = os.path.expanduser(folder)
    for cand in (os.path.join(folder, "plots"), folder):
        if os.path.isdir(cand) and _any_plot(cand):
            return cand
    return None


def _any_plot(folder: str) -> bool:
    for _root, _dirs, names in os.walk(folder):
        if any(n.endswith(EXT) for n in names):
            return True
    return False


def find_examples(chosen: str = "") -> Optional[str]:
    """The plots folder of the examples (see the module), or None."""
    here = os.path.dirname(os.path.abspath(__file__))
    source = os.path.normpath(os.path.join(here, "..", "..", "..", "examples"))
    for cand in (chosen, os.environ.get("ESDTOOLS_EXAMPLES", ""), source,
                 os.path.join(os.getcwd(), "examples")):
        found = plots_of(cand)
        if found:
            return found
    return None


# ---------------------------------------------------------------------------
# What
# ---------------------------------------------------------------------------
def _name_title(stem: str, group: str) -> tuple:
    """"atmosphere_1_jet_streams_in_january" → (1, "Jet streams in january")."""
    words = stem.split("_")
    if words and words[0].lower() in (group.lower(), group.lower().rstrip("s"), "plot"):
        words = words[1:]
    number = 0
    if words and words[0].isdigit():
        number, words = int(words[0]), words[1:]
    text = " ".join(w for w in words if w)
    return number, (text[:1].upper() + text[1:]) if text else stem


def _clean(title: str) -> str:
    """A plot's title: its first line, without {date}-like words and extra
    spaces; "" when little is left ("{date} {hour}:00 UTC")."""
    title = re.split(r"\n|\\n", str(title or ""))[0]
    title = re.sub(r"\{[^}]*\}", "", title)
    title = re.sub(r"\s*[·,:–-]\s*$", "", re.sub(r"\s+", " ", title)).strip()
    words = [w for w in re.findall(r"[^\W\d_]+", title) if len(w) > 1]
    return title if len(words) >= 2 or (len(words) == 1 and len(words[0]) > 3) else ""


def _plot_title(figure: Dict[str, Any], view: str) -> str:
    for key in (("section_titles", "titles") if view != "map" else ("titles",)):
        t = figure.get(key) or {}
        for side in ("center", "left", "right"):
            words = _clean(t.get(side, "")) if isinstance(t, dict) else ""
            if words:
                return words
    return ""


def describe(path: str, group: str = "") -> Example:
    """An example from its plot file (read, never drawn: quick)."""
    from esdtools.core import plot_state
    stem = os.path.splitext(os.path.basename(path))[0]
    group = group or os.path.basename(os.path.dirname(path))
    number, name_title = _name_title(stem, group)
    try:
        layers, map_state, figure, _warn = plot_state.read(path)
    except Exception:                          # noqa: BLE001 - shown as not readable
        return Example(path, group, name_title, "Couldn't read this plot file",
                       number=number, missing=[os.path.basename(path)])
    shown = [s for s in layers if getattr(s, "visible", True) and getattr(s, "path", "")]
    view = getattr(shown[0], "view", "map") if shown else "map"
    line = view in ("section", "hovmoller") and \
        str((getattr(shown[0], "axes", None) or {}).get("y", "x")) == ""
    kinds: List[str] = []
    for s in shown:
        if getattr(s, "view", "map") != view:
            continue
        w = "" if line else "dots" if (getattr(s, "plot_type", "") == "gridded" and (
            getattr(s, "settings", None) or {}).get("cells") == "dots") else \
            PLOT_WORDS.get(getattr(s, "plot_type", ""), getattr(s, "plot_type", ""))
        if w and w not in kinds:
            kinds.append(w)
    parts = [VIEW_WORDS["line"] if line else VIEW_WORDS.get(view, view.capitalize())]
    if view == "map":
        proj = str((map_state or {}).get("projection") or "")
        if proj:
            parts.append(_spaced(proj))
    if kinds:
        parts.append(", ".join(kinds))
    elif not shown:
        parts.append("no data: the map's own look")
    files, missing = [], []
    for s in shown:
        p = str(s.path)
        name = os.path.basename(p)
        if name and name not in files:
            files.append(name)
            if "://" not in p and not os.path.exists(p):
                missing.append(name)
    title = _plot_title(figure or {}, view) or name_title
    return Example(path, group, title, " · ".join(parts), files, missing, number)


def _spaced(name: str) -> str:
    """"NorthPolarStereo" → "North Polar Stereo"."""
    return re.sub(r"(?<=[a-z])(?=[A-Z])", " ", name)


def list_examples(plots: Optional[str]) -> List[Group]:
    """The examples in a plots folder, by theme (folder), in order."""
    if not plots or not os.path.isdir(plots):
        return []
    groups: Dict[str, Group] = {}
    for root, dirs, names in os.walk(plots):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for n in sorted(names):
            if not n.endswith(EXT) or n.startswith("."):
                continue
            rel = os.path.relpath(root, plots)
            key = rel.split(os.sep)[0] if rel != "." else ""
            g = groups.setdefault(key, Group(key, GROUP_TITLES.get(key.lower(), (
                key.replace("_", " ").capitalize() if key else "Examples"))))
            g.examples.append(describe(os.path.join(root, n), key))
    for g in groups.values():
        g.examples.sort(key=lambda e: (e.number or 999, e.title.lower()))

    def order(g: Group):
        k = g.name.lower()
        return (GROUP_ORDER.index(k) if k in GROUP_ORDER else len(GROUP_ORDER), g.title)
    return sorted(groups.values(), key=order)


def search(groups: Sequence[Group], words: str) -> List[Group]:
    """The examples whose title, kind, theme or data files have all the words."""
    terms = [w for w in str(words or "").lower().split() if w]
    if not terms:
        return list(groups)
    out = []
    for g in groups:
        keep = [e for e in g.examples
                if all(t in " ".join([e.title, e.what, g.title, *e.files,
                                      os.path.basename(e.path).replace("_", " ")]).lower()
                       for t in terms)]
        if keep:
            out.append(Group(g.name, g.title, keep))
    return out


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------
def cache_dir() -> str:
    home = os.path.expanduser("~")
    if sys.platform == "darwin":
        base = os.path.join(home, "Library", "Caches", "ESD tools")
    elif sys.platform.startswith("win"):
        base = os.path.join(os.environ.get("LOCALAPPDATA") or
                            os.path.join(home, "AppData", "Local"), "ESD tools", "Cache")
    else:
        base = os.path.join(os.environ.get("XDG_CACHE_HOME") or
                            os.path.join(home, ".cache"), "esdtools")
    return os.path.join(base, "gallery")


def _stamp(path: str) -> str:
    try:
        st = os.stat(path)
        return f"{st.st_size}:{int(st.st_mtime)}"
    except OSError:
        return "-"


def preview_key(ex: Example) -> str:
    """A name for the picture: changes when the plot or its data change."""
    from esdtools import __version__
    base = os.path.dirname(ex.path)
    parts = [os.path.abspath(ex.path), _stamp(ex.path), str(PREVIEW_VERSION),
             str(__version__), str(PREVIEW_W)]
    try:
        with open(ex.path, encoding="utf-8") as fh:
            doc = json.load(fh)
        for raw in doc.get("layers") or []:
            rel = raw.get("rel_path") or raw.get("path") or ""
            if rel:
                parts.append(_stamp(os.path.normpath(os.path.join(base, rel))))
    except (OSError, ValueError, AttributeError):
        pass
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:20]


def preview_path(ex: Example, folder: Optional[str] = None) -> Optional[str]:
    """The picture if it has been drawn, else None."""
    p = os.path.join(folder or cache_dir(), preview_key(ex) + ".png")
    return p if os.path.exists(p) else None


def options_for_file(figure: Dict[str, Any], view: str) -> Dict[str, Any]:
    """The figure options as the Plot page makes them from a plot file's
    figure (PlotPage.figure_options): a Section, Hovmöller or line takes
    the Figure tab's titles and the figure's shape."""
    from esdtools.render import map_render
    fig = dict(figure or {})
    if view != "map":
        fig["titles"] = fig.get("section_titles") or {}
        aspect = fig.get("aspect")
        try:
            w, h = (float(v) for v in aspect)
            fig["box_aspect"] = h / w if w > 0 and h > 0 else None
        except (TypeError, ValueError):
            fig["box_aspect"] = None
    fig.pop("section_titles", None)
    fig.pop("aspect", None)
    fig.pop("caption", None)
    return map_render.options_for(fig)


def render_preview(ex: Example, folder: Optional[str] = None,
                   width_px: int = PREVIEW_W) -> str:
    """Draw the example's picture into the cache (as Save figure draws it,
    the empty margins trimmed); its path. Raises when it can't be drawn."""
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge, plot_state
    from esdtools.render import composer, draw
    folder = folder or cache_dir()
    os.makedirs(folder, exist_ok=True)
    out = os.path.join(folder, preview_key(ex) + ".png")
    layers, map_state, figure, _warn = plot_state.read(ex.path)
    store = dm.DatasetStore()
    try:
        # As the window loads a plot: the formulas first, then the layers read
        # as a saved figure is (render/composer.panel_layers opens the files
        # and keeps the first layer's kind: map, Section ...).
        for spec in layers:
            if spec.formulas:
                store.register_formulas(spec.path, spec.formulas)
        data, _problems = composer.panel_layers(
            {"layers": [s.to_dict() for s in layers]}, store) if layers else ([], [])
        view = getattr(data[0], "view", "map") if data else "map"
        _pj, cg = map_bridge.load()
        state = cg.normalize(map_state or {})
        opts = options_for_file(figure, view)
        tmp = out + ".part.png"
        draw.save(tmp, state, data, FIGURE_IN[0], FIGURE_IN[1],
                  max(20, int(round(width_px / FIGURE_IN[0]))), opts, tight=True)
        os.replace(tmp, out)
    finally:
        try:
            store.close_all()
        except Exception:                      # noqa: BLE001 - only tidying
            pass
    return out
