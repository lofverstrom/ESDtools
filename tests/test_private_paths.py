"""Paths in saved plots, scripts and notebooks (Settings › Private paths,
core/private_paths.py): relative to the saved file when the data is near
it, ~/... elsewhere in the home folder, as they are outside it; the
scripts define HERE when they use it; a saved plot finds "~/..." again."""
import json
import os
import tempfile

from esdtools.core import data_model as dm
from esdtools.core import plot_state
from esdtools.core import private_paths as PP


def test_shown_and_code():
    home = os.path.expanduser("~")
    base = os.path.join(home, "work", "plots")
    near = os.path.join(home, "work", "data", "tas.nc")
    far = os.path.join(home, "Desktop", "other", "x.nc")
    assert PP.shown(near, base) == ("rel", "../data/tas.nc")
    assert PP.shown(far, base) == ("home", "~/Desktop/other/x.nc")
    assert PP.shown("/srv/shared/era5.nc", base) == ("abs", "/srv/shared/era5.nc")
    assert PP.shown("https://x.org/dap/a.nc", base)[0] == "abs"
    assert PP.code(near) == repr(near), "not while writing: as it is"
    with PP.writing(os.path.join(base, "fig.py"), on=True):
        assert PP.code(near) == "os.path.join(HERE, '..', 'data', 'tas.nc')"
        assert PP.code(far) == "os.path.expanduser('~/Desktop/other/x.nc')"
    with PP.writing(os.path.join(base, "fig.ipynb"), on=True, notebook=True):
        assert PP.code(near) == "'../data/tas.nc'", "a notebook runs from its folder"
    with PP.writing(os.path.join(base, "fig.py"), on=False):
        assert PP.code(near) == repr(near), "Full paths"
    assert getattr(PP._local, "state", None) is None


def test_finish_defines_here_after_import_os():
    text = ('"""doc"""\nfrom __future__ import annotations\n\nfrom typing import Dict\n'
            "import os\nimport numpy as np\n\nds = xr.open_dataset(os.path.join(HERE, 'a.nc'))\n")
    out = PP.finish(text)
    lines = out.split("\n")
    assert lines[lines.index("import os") + 1] == PP.HERE_LINE
    simple = "import numpy as np\nx = os.path.join(HERE, 'a.nc')\n"
    out = PP.finish(simple).split("\n")
    assert out[:3] == ["import numpy as np", "import os", PP.HERE_LINE]
    assert PP.finish("x = 1\n") == "x = 1\n", "unchanged when HERE isn't used"
    code = compile(PP.finish(text).replace("xr.open_dataset", "str").replace(
        "from typing import Dict\n", ""), "<t>", "exec")
    assert code is not None


def test_saved_plot_keeps_tilde_and_finds_it_again():
    home = os.path.expanduser("~")
    folder = tempfile.mkdtemp(dir=home if os.access(home, os.W_OK) else None)
    data = os.path.join(folder, "tas.nc")
    open(data, "w").close()
    spec = dm.LayerSpec(path=data, variable="tas")
    target = os.path.join(folder, "plot.pstudio")
    doc = plot_state.make([spec], {}, {}, target, private=True)
    assert doc["layers"][0]["path"] == "tas.nc", "beside the plot: relative to it"
    assert doc["layers"][0]["rel_path"] == "tas.nc"
    plot_state.write(target, doc)
    layers, _m, _f, warnings = plot_state.read(target)
    assert layers[0].path == data and not warnings, (layers[0].path, warnings)
    # Far from the plot (elsewhere in the home folder): ~/...
    other = tempfile.mkdtemp(dir=home if os.access(home, os.W_OK) else None)
    far = plot_state.make([spec], {}, {}, os.path.join(other, "sub", "deeper", "p.pstudio"),
                          private=True)
    if folder.startswith(home):
        assert far["layers"][0]["path"].startswith("~/"), far["layers"][0]["path"]
    full = plot_state.make([spec], {}, {}, target)
    assert full["layers"][0]["path"] == data, "Full paths: as before"
    json.dumps(doc)
