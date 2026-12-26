"""
_kit.py

Makes Plot Studio's shared look and controls (the esdtools.ui
package, in src/ above this folder) importable, whether Sketch Studio runs on
its own, as a plug-in window, or inside Plot Studio. Importing it is
enough; it adds nothing else.
"""
import os
import sys


def _src_folder():
    here = os.path.dirname(os.path.abspath(__file__))
    for _ in range(8):
        if os.path.isfile(os.path.join(here, "esdtools", "ui", "palette.py")):
            return here
        here = os.path.dirname(here)
    return None


try:
    import esdtools.ui  # noqa: F401  (installed, or already on the path)
except ImportError:
    _root = _src_folder()
    if _root and _root not in sys.path:
        sys.path.append(_root)
