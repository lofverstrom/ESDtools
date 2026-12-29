"""
catalog.py

The project's apps, for the All apps overview (page.py): what each is for in
a line, its icon, and how to start it in a window of its own. And the other
ways to use the project (Python, the command line), each with
the command that starts it. No Qt.

    APPS                     the apps, in the order shown
    OTHER                    the other ways in
    get(key)                 an app by key (None if unknown)
    command(key)             [python, -m, ...]: start the app as a program
    launch(key)              start it, detached from this one (True if it started)
"""
from __future__ import annotations

import os
import subprocess
import sys
from dataclasses import dataclass
from typing import List, Optional

#: The folder that holds the esdtools package (src/ in a checkout).
SRC = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(
    os.path.abspath(__file__)))))


@dataclass(frozen=True)
class App:
    key: str
    title: str
    icon: str                    # a name from ui/icons.py
    blurb: str                   # what it is for, in a line or two
    module: List[str]            # python -m <these> starts it


APPS = (
    App("esdtools", "Plot Studio", "waves",          # (its own logo)
        "Map NetCDF data in layers: load, pre-process and plot; save figures, movies "
        "and data.", ["esdtools"]),
    App("climate_analysis", "Climate Analysis", "modes",
        "Climatologies, trends, EOFs, spectra and correlations. Results go back to "
        "Plot Studio.", ["esdtools.tools.launch", "analysis"]),
    App("projection_studio", "Projection Studio", "map",
        "Try map projections, regions and views. Save views and export the map's code.",
        ["esdtools.tools.launch", "projection_studio"]),
    App("colormap_studio", "Colormap Studio", "palette",
        "Build colormaps: splice, rebalance, discretize or start from scratch. Check "
        "them for color vision.", ["esdtools.tools.launch", "colormap_studio"]),
    App("data_studio", "Data Studio", "database",
        "Look inside tables and netCDF files: missing values, find and replace, "
        "attributes, compression. Check a file before plotting.",
        ["esdtools.tools.launch", "data_studio"]),
    App("sketch_studio", "Sketch Studio", "shapes",
        "Flow diagrams, arrows and shapes for figures and slides. Export PNG, SVG or PDF.",
        ["esdtools.tools.launch", "sketch_studio"]),
    App("theme_builder", "Theme Builder", "sliders",
        "Make a light or dark theme of your own, used by every app in the project.",
        ["esdtools.tools.launch", "theme_builder"]),
)


@dataclass(frozen=True)
class Other:
    key: str
    title: str
    icon: str
    blurb: str
    command: str                 # what to type (shown, and copied)
    more: str                    # where to read more


OTHER = (
    Other("notebook", "Python and notebooks", "code",
          "The same maps from Jupyter or a script.",
          "from esdtools import notebook",
          "docs/NOTEBOOK.md and docs/notebook_example.ipynb"),
    Other("cli", "Command line", "file",
          "python main.py FILE -v tas --plot",
          "python main.py FILE -v tas --plot",
          "python main.py --help, or How to › From the terminal"),
)

#: The overview itself, as an app of its own (python -m esdtools.tools.launch apps).
OVERVIEW = ["esdtools.tools.launch", "apps"]


def available(key: str) -> bool:
    """Whether app `key` is open to everyone (Climate Analysis isn't yet:
    core/features.py)."""
    if key == "climate_analysis":
        from esdtools.core import features
        return features.analysis_enabled()
    return True


def unavailable_note(key: str) -> str:
    from esdtools.core import features
    return features.ANALYSIS_NOTE if key == "climate_analysis" else ""


def get(key: str) -> Optional[App]:
    return next((a for a in APPS if a.key == key), None)


def command(key: str) -> List[str]:
    """The command that starts app `key` (or the overview, "apps")."""
    module = OVERVIEW if key == "apps" else get(key).module
    return [sys.executable, "-m", *module]


def launch(key: str) -> bool:
    """Start app `key` as a program of its own, not tied to this one (closing
    this app leaves it open). The package is found where this one was."""
    if key != "apps" and get(key) is None:
        return False
    env = dict(os.environ)
    env["PYTHONPATH"] = SRC + (os.pathsep + env["PYTHONPATH"] if env.get("PYTHONPATH") else "")
    env.pop("ESDTOOLS_T0", None)         # (its own start, for its startup report)
    kwargs = {}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "DETACHED_PROCESS", 0) | \
            getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        subprocess.Popen(command(key), env=env, cwd=os.path.expanduser("~"),
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                         stderr=subprocess.DEVNULL, **kwargs)
    except OSError:
        return False
    return True
