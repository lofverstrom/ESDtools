"""python main.py's own start (app/window.main): the command line read, the
settings applied, the window made and shown, on stand-in Qt. Catches a
mistake in main() itself (a setting read wrongly, say), which the checks
that make the window directly never run."""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import fake_pyside6 as F; F.install()  # noqa: E702,E401
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "src"))
os.chdir(ROOT)
from esdtools.app import window  # noqa: E402

sys.argv = ["main.py"]
window.main()
print("MAIN OK")
