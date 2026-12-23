"""Round 38 (headless): a quicker start, continued. Making the window
imports neither numpy nor the Pre-process steps (nor the scan for step
plug-ins, importlib.metadata) nor the drawing code; each is imported when
first used. core/lazy.py: a module imported on first use."""
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))

# -- making the window (a fresh Python; the plot-type pictures stood in for: on a
#    first run they are drawn once, with numpy, and kept as PNG files) ---------------------------
probe = (
    "import sys; sys.path[:0] = [%r, %r];"
    "import fake_pyside6 as F; F.install();"
    "from esdtools.ui import theme; theme.apply_theme('light');"
    "from esdtools.ui import widgets;"
    "widgets._thumbnail_image = lambda kind, px: widgets.QImage();"
    "from esdtools.app import window; from esdtools.core import cli;"
    "from esdtools.core import timeline, bridge; bridge.server_name('plotter');"
    "w = window.MainWindow(cli.parse([]));"
    "print(sorted(m for m in ('numpy', 'importlib.metadata', 'esdtools.core.preprocess',"
    " 'esdtools.core.steps', 'esdtools.render.map_render', 'matplotlib',"
    " 'html', 'html.entities', 'getpass')"
    " if m in sys.modules))" % (HERE, os.path.join(ROOT, "src")))
out = subprocess.run([sys.executable, "-c", probe], capture_output=True, text=True, cwd=ROOT,
                     env={**os.environ, "USER": "student"})   # (as on a Mac or Linux login)
assert out.returncode == 0, out.stderr[-2000:]
assert out.stdout.strip().splitlines()[-1] == "[]", out.stdout
print("ok the window is made without numpy, the steps or the drawing code")

# -- html.escape's stand-in (core/htmltext.py) gives the same ------------------------------------
import html as _html  # noqa: E402
sys.path.insert(0, os.path.join(ROOT, "src"))
from esdtools.core import htmltext  # noqa: E402
for t in ("a < b & c > \"d\" 'e'", "", "plain"):
    assert htmltext.escape(t) == _html.escape(t) and htmltext.escape(t, False) == _html.escape(t, False)
print("ok escape")

# -- core/lazy.py ---------------------------------------------------------------------------------
sys.path.insert(0, os.path.join(ROOT, "src"))
from esdtools.core import lazy  # noqa: E402
sys.modules.pop("colorsys", None)
cs = lazy.module("colorsys")
assert "colorsys" not in sys.modules, "not imported until used"
assert cs.rgb_to_hsv(1, 0, 0) == (0.0, 1.0, 1.0)
assert "colorsys" in sys.modules and "rgb_to_hsv" in dir(cs)
try:
    cs.no_such_name
    raise SystemExit("an unknown name must raise AttributeError")
except AttributeError:
    pass

# -- the steps still work once used ---------------------------------------------------------------
from esdtools.core import preprocess  # noqa: E402
p = preprocess.settings({"mask_below": 1.0})
assert p["mask_below"] == 1.0
print("ok lazy modules")

# -- plug-ins looked for only when a package declares some ----------------------------------------
import tempfile  # noqa: E402
from esdtools.core import plugins  # noqa: E402
d = tempfile.mkdtemp()
os.makedirs(os.path.join(d, "demo-1.0.dist-info"))
with open(os.path.join(d, "demo-1.0.dist-info", "entry_points.txt"), "w") as f:
    f.write("[esdtools.test_group]\ndemo = demo:register\n")
sys.path.append(d)
assert plugins.declared("esdtools.test_group")
assert not plugins.declared("esdtools.no_such_group")
sys.path.remove(d)
print("ok plug-in check")
print("STARTUP IMPORTS OK")
