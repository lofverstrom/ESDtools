import sys
import os
sys.path.insert(0, os.path.dirname(__file__))
import fake_pyside6; fake_pyside6.install()
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src")); os.chdir(ROOT)
from esdtools.ui import theme
theme.apply_theme(sys.argv[1] if len(sys.argv) > 1 else "light")
from esdtools.ui import studio as studio_ui
S = studio_ui.studio()
print("studio ok", S.T.BG, S.T.ACCENT, S.T.CHEVRON)
print("ghost:", S.T.GHOST_BUTTON[:300])
cm = studio_ui.colormaps()
print("colormaps:", cm is not None, studio_ui.colormaps_error())
