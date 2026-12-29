"""
region_outlines.py

The standard regions on a map (Overlays › Standard regions): the AR6
reference regions (CMIP6) or the CMIP7 domains, as outlines with their
acronyms (core/ref_regions.py). Each side is straight in longitude and
latitude, as the regions are defined, so it is drawn with a point every
0.5° (curved, as it should be, on any other projection).

    draw(ax, settings)        on a map axes (cartopy)
    code_lines(settings)      the same as plain Python, for an exported script
"""
from __future__ import annotations

from typing import Any, Dict, List

#: Above the data and the map's own lines, below the Overlays tab's items.
ZORDER = 7.5


def regions_for(settings: Dict[str, Any]):
    from esdtools.core import ref_regions as RR
    s = settings or {}
    return RR.chosen(str(s.get("show") or "none"), list(s.get("codes") or []))


def _style(s: Dict[str, Any]):
    color = s.get("color") or "#B0306A"
    try:
        width = max(0.1, float(s.get("width", 1.0)))
    except (TypeError, ValueError):
        width = 1.0
    style = s.get("style") if s.get("style") in ("-", "--", ":", "-.") else "-"
    try:
        size = max(4.0, float(s.get("label_size", 8.0)))
    except (TypeError, ValueError):
        size = 8.0
    return color, width, style, size


def draw(ax, settings: Dict[str, Any], halo: str = "#FFFFFF") -> int:
    """The regions `settings` asks for, on map axes `ax`; how many drawn."""
    import matplotlib.patheffects as pe
    from esdtools.core import ref_regions as RR
    regions = regions_for(settings)
    if not regions:
        return 0
    import cartopy.crs as ccrs
    plate = ccrs.PlateCarree()
    color, width, style, size = _style(settings)
    for r in regions:
        for line in RR.outline(r):
            ax.plot(line[:, 0], line[:, 1], color=color, linewidth=width, linestyle=style,
                    transform=plate, zorder=ZORDER, solid_joinstyle="round")
        if settings.get("labels", True):
            x, y = RR.label_point(r)
            ax.text(x, y, r.acronym, transform=plate, ha="center", va="center",
                    fontsize=size, fontweight="bold", color=color, zorder=ZORDER + 0.1,
                    clip_on=True,
                    path_effects=[pe.withStroke(linewidth=2.4, foreground=halo)])
    from esdtools.render.figure import _rec
    _rec({"call": "regions", "settings": dict(settings)})
    return len(regions)


def code_lines(settings: Dict[str, Any]) -> List[str]:
    """Plain Python (no ESD tools) that draws the same on `ax` (cartopy):
    the regions' corners, and a point every 0.5° along each side."""
    from esdtools.core import ref_regions as RR
    regions = regions_for(settings)
    if not regions:
        return []
    color, width, style, size = _style(settings)
    sets = {r.set for r in regions}
    head = "# The standard regions: " + RR.words_of([r.key for r in regions])
    L = [head]
    if "ar6" in sets:
        L.append(f"# {RR.AR6_SOURCE}")
    L += ["# Each one's sides as runs of corners (longitude, latitude): straight in",
          "# longitude and latitude, drawn with a point every 0.5 degrees.",
          "regions = {"]
    for r in regions:
        runs = ", ".join("[" + ", ".join(f"({x:g}, {y:g})" for x, y in run) + "]"
                         for run in RR.edge_runs(r))
        x, y = RR.label_point(r)
        L.append(f"    {r.acronym!r}: ([{runs}], ({x:.2f}, {y:.2f})),")
    L += ["}",
          "for name, (runs, (x, y)) in regions.items():",
          "    for run in runs:",
          "        run = np.asarray(run, float)",
          "        pts = [run[:1]]",
          "        for a, b in zip(run[:-1], run[1:]):",
          "            n = max(1, int(np.ceil(np.hypot(*(b - a)) / 0.5)))",
          "            pts.append(a + np.linspace(0, 1, n + 1)[1:, None] * (b - a))",
          "        pts = np.concatenate(pts)",
          f"        ax.plot(pts[:, 0], pts[:, 1], color={color!r}, linewidth={width:g}, "
          f"linestyle={style!r},",
          f"                transform=ccrs.PlateCarree(), zorder={ZORDER:g})"]
    if settings.get("labels", True):
        L += [f"    ax.text(x, y, name, transform=ccrs.PlateCarree(), ha='center', "
              f"va='center', fontsize={size:g},",
              f"            fontweight='bold', color={color!r}, zorder={ZORDER + 0.1:g},",
              "            path_effects=[patheffects.withStroke(linewidth=2.4, "
              "foreground='white')])"]
    return L


def needs_effects(settings: Dict[str, Any]) -> bool:
    """Whether the script's lines use matplotlib.patheffects (as patheffects)."""
    return bool(regions_for(settings)) and bool((settings or {}).get("labels", True))


def count(settings: Dict[str, Any]) -> int:
    return len(regions_for(settings))
