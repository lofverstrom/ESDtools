#!/usr/bin/env python3
"""
Projection Studio, started from its folder:  python main.py [map.json | plot.pstudio]

The app itself is app.py (Plot Studio's map on its own); this finds the
esdtools package when it isn't installed, then starts it.
"""
import os
import sys

try:                                   # installed, or already on the path
    import esdtools  # noqa: F401
except ImportError:                    # run from this folder: _kit.py finds src/
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _kit  # noqa: F401

from esdtools.tools.projection_studio.app import main  # noqa: E402

if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()     # render processes in a packaged app
    sys.exit(main())
