"""python -m esdtools"""
import os
import sys
import time

os.environ.setdefault("ESDTOOLS_T0", repr(time.time()))   # (app/startup.py)

from esdtools.app.window import main

# (Guarded: the region series' worker processes start by importing this
# module, core/region_series.py, and must not open a window of their own.)
if __name__ == "__main__":
    sys.exit(main())
