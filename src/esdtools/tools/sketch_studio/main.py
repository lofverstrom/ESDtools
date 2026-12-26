#!/usr/bin/env python3
"""
Sketch Studio, started from its folder:  python main.py [sketch.cpsketch]

The app itself is app.py; this finds the esdtools package when it
isn't installed, then starts it.
"""
import os
import sys

try:                                   # installed, or already on the path
    import esdtools  # noqa: F401
except ImportError:                    # run from this folder: _kit.py finds src/
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import _kit  # noqa: F401

from esdtools.tools.sketch_studio.app import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
