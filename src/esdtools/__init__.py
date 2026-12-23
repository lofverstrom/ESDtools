"""
ESD tools (Earth System Dynamics tools): Plot Studio, maps, sections and
movies of climate and Earth-system model output, with its Studios
(Projection, Colormap, Sketch, Theme Builder) and Climate Analysis.

Packages (see docs/ARCHITECTURE.md):

    core    data, time, pre-processing, the command line: no Qt
    maps    the map engine (projections, the map's code, previews): no Qt
    render  drawing figures with matplotlib and Cartopy: no Qt
    export  Python scripts, data files, movies: no Qt
    ui      the shared look and controls every tool uses (ui/maps: the map's widgets)
    app     the main window and its pages
    tools   one folder per tool: plotter, projection_studio, colormap_studio

Nothing heavy is imported here, so `import esdtools.core...` stays light.
`import esdtools as ESD` also gives the short script interface (ESD.map,
ESD.layer, ESD.plot ...: esdtools/api.py), imported the first time one of
its names is used.
"""

#: The project's name, and what it stands for.
SUITE_NAME = "ESD tools"
SUITE_LONG = "Earth System Dynamics tools"
#: Where the apps keep their settings (QSettings' organization and
#: application).
SETTINGS_ORG = "ESD tools"
SETTINGS_ID = (SETTINGS_ORG, "ESD tools")

#: The release: the one place it is written (pyproject.toml says the same;
#: every window's About and citation, and the studios, read this).
__version__ = "1.0.0"

#: The short script interface (esdtools/api.py): ESD.map, ESD.layer, ESD.plot,
#: ESD.show, imported when first used (PEP 562's module __getattr__).
_API = ("map", "layer", "plot", "show")


def __getattr__(name):
    if name in _API:
        from esdtools import api
        return getattr(api, name)
    raise AttributeError(f"module 'esdtools' has no attribute {name!r}")
