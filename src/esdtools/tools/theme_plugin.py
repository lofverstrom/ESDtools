#!/usr/bin/env python3
"""
theme_plugin.py

Runs Theme Builder for an app's Settings page (see plugin_host.py):

    python theme_plugin.py --folder <theme_builder folder> --state start.json

start.json: {"theme": the app's current theme key}. "Use this theme" writes one
"ESDTOOLS_STATE {"theme": key, "path": file}" line on standard output.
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
        import esdtools  # noqa: F401
    except ImportError:          # run from the source tree: src/ is two folders up
        here = os.path.dirname(os.path.abspath(__file__))
        sys.path.insert(0, os.path.dirname(os.path.dirname(here)))
    from esdtools.tools.theme_builder.app import main as builder_main
    return int(builder_main(["--state", state]) or 0)


if __name__ == "__main__":
    sys.exit(main())
