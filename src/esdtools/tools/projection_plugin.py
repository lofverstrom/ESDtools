#!/usr/bin/env python3
"""
projection_plugin.py

Runs Projection Studio for Plot Studio's Plot page (see plugin_host.py):

    python projection_plugin.py --folder <projection_studio folder> --state start.json

It opens on the Plot page's map (start.json: {"format": "ESD tools map",
"map": ..., "figure": ...}), with Apply and Apply & close in its sidebar.
Each Apply writes one "ESDTOOLS_STATE {"map": ...}" line on standard
output, and the Plot page takes the projection, view and map content from it.
"""
from __future__ import annotations

import os
import sys


def main(argv=None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    state = ""
    if "--state" in args:
        i = args.index("--state")
        state = args[i + 1] if i + 1 < len(args) else ""
    try:
        import esdtools  # noqa: F401  (installed, or already on the path)
    except ImportError:          # run from the source tree: src/ is two folders up
        here = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, os.path.dirname(os.path.dirname(here)))
    from esdtools.tools.projection_studio.app import main as studio_main
    return int(studio_main(["--state", state]) or 0)


if __name__ == "__main__":
    import multiprocessing
    multiprocessing.freeze_support()
    sys.exit(main())
