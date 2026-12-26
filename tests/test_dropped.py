"""Files and folders dropped on the window (core/dropped.py): a saved plot,
data files, a folder of files as one dataset (the pattern Load Data takes),
and anything else left out."""
import os
import tempfile

from esdtools.core import dropped


def _touch(folder, *names):
    for n in names:
        with open(os.path.join(folder, n), "w") as fh:
            fh.write("x")


def test_what_each_is():
    d = tempfile.mkdtemp()
    _touch(d, "a.nc", "b.nc", "c.nc4", "notes.txt.bak", ".hidden.nc")
    one = os.path.join(d, "one")
    os.mkdir(one)
    _touch(one, "only.grib")
    empty = os.path.join(d, "empty")
    os.mkdir(empty)
    plot = os.path.join(d, "fig.pstudio")
    with open(plot, "w") as fh:
        fh.write('{"format": "ESD tools plot"}')
    got = dropped.what_to_open([os.path.join(d, "a.nc"), d, one, empty, plot,
                                os.path.join(d, "notes.txt.bak")])
    assert got == [("data", os.path.join(d, "a.nc")), ("data", os.path.join(d, "*.nc")),
                   ("data", os.path.join(one, "only.grib")), ("plot", plot)], got
