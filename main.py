#!/usr/bin/env python3
"""
Start Plot Studio from a checkout without installing it:

    python main.py [FILE] [options]          (python main.py --help for all of them)

The application lives in src/esdtools (see docs/ARCHITECTURE.md). After
`pip install -e .` the same is available as the `esdtools` command, or
as `python -m esdtools`.
"""
import faulthandler
import os
import sys
import time

# A crash in Qt's own code (a segmentation fault) prints where Python was,
# so it can be found and fixed (stderr, the terminal).
faulthandler.enable()

# When the program started, for the startup report (app/startup.py).
os.environ.setdefault("ESDTOOLS_T0", repr(time.time()))

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

from esdtools.app.window import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
