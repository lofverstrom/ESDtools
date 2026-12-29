"""
launch.py

Start a Studio in a window of its own, sharing Plot Studio's look:

    projection-studio          (after pip install -e .)
    colormap-studio
    climate-analysis
    theme-builder
    sketch-studio
    data-studio
    esdtools-apps        (All apps: every app of the project, one tile each)
    python -m esdtools.tools.launch projection_studio
"""
from __future__ import annotations

import importlib
import os
import sys

TOOLS = os.path.dirname(os.path.abspath(__file__))


def _run(folder: str) -> int:
    """A Studio with flat modules of its own (Colormap Studio)."""
    path = os.path.join(TOOLS, folder)
    sys.path.insert(0, path)            # the Studio's own modules (main, widgets, ...)
    os.chdir(path)
    studio = importlib.import_module("main")
    return int(studio.main() or 0)


def projection_studio() -> int:
    """Projection Studio (a package: tools/projection_studio/app.py)."""
    from esdtools.tools.projection_studio.app import main
    return int(main() or 0)


def climate_analysis() -> int:
    """Climate Analysis (a package: tools/analysis/app.py)."""
    from esdtools.tools.analysis.app import main
    return int(main() or 0)


def theme_builder() -> int:
    """Theme Builder (a package: tools/theme_builder/app.py)."""
    from esdtools.tools.theme_builder.app import main
    return int(main() or 0)


def sketch_studio() -> int:
    """Sketch Studio (a package: tools/sketch_studio/app.py)."""
    from esdtools.tools.sketch_studio.app import main
    return int(main() or 0)


def data_studio() -> int:
    """Data Studio (a package: tools/data_studio/app.py)."""
    from esdtools.tools.data_studio.app import main
    return int(main() or 0)


def apps() -> int:
    """All apps: the project's overview (tools/apps/app.py)."""
    from esdtools.tools.apps.app import main
    return int(main() or 0)


def colormap_studio() -> int:
    return _run("colormap_studio")


if __name__ == "__main__":
    which = sys.argv[1] if len(sys.argv) > 1 else "projection_studio"
    sys.argv = [sys.argv[0]] + sys.argv[2:]
    if which == "analysis":
        sys.exit(climate_analysis())
    if which == "theme_builder":
        sys.exit(theme_builder())
    if which == "sketch_studio":
        sys.exit(sketch_studio())
    if which == "data_studio":
        sys.exit(data_studio())
    if which == "apps":
        sys.exit(apps())
    sys.exit(projection_studio() if which == "projection_studio" else _run(which))
