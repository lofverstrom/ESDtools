# ESD tools: the tests

Three kinds of tests, from the quickest to the most complete. All are run
from the checkout's folder (the one with `main.py`).

| folder | what it checks | needs | how to run |
|---|---|---|---|
| `tests/test_*.py` | the calculations, reading, the map's code, the exported scripts (no windows) | numpy, matplotlib; xarray and the rest where installed (stand-ins otherwise) | `python -m pytest tests --ignore=tests/real` |
| `tests/headless/` | every window and page, with Qt replaced by a stand-in (`fake_pyside6.py`) | numpy, matplotlib (no PySide6, no screen) | `python tests/headless/run_all.py` |
| `tests/real/` | the real stack: xarray, netCDF4, Cartopy, PySide6 drawn off screen, the exported scripts run | everything in `requirements.txt` | `python -m pytest -q tests/real` |

Everything at once (what the GitHub workflow, `.github/workflows/tests.yml`,
runs on Linux, macOS and Windows):

```bash
python -m pytest tests                    # tests/test_*.py and tests/real
python tests/headless/run_all.py          # the windows
CP_NETWORK=1 python -m pytest -q tests/real   # and the datasets read from the web
```

A test that needs a library that isn't installed skips itself (it shows as
`s`), so every command above runs anywhere.

## The unit tests: `tests/test_*.py`

One file per topic, named for what it checks (`test_readers.py`,
`test_staggered_coords.py`, `test_esd_code.py` ...).

    python -m pytest tests --ignore=tests/real           all of them
    python -m pytest tests/test_readers.py               one file
    python -m pytest tests -k grads                      the tests whose name has "grads"

Helpers they share:

- `conftest.py`: the package's folder put on the path; the caches of
  worked-out fields emptied before each test.
- `fake_xr.py`: a small stand-in for the parts of xarray some tests use,
  where xarray isn't installed (with xarray installed, the real one is used).
- `data/`: two small arrays from real grids (an unstructured mesh's polar
  cap; ECMWF's levels for the vertical interpolation).

## The windows: `tests/headless/`

See `tests/headless/README.md`. Each `*_test.py` there is a script that
prints a last line ending in OK; `run_all.py` runs them all, several at a
time, and lists any that failed with its output.

    python tests/headless/run_all.py               everything
    python tests/headless/run_all.py legend        the files whose name has "legend"
    python tests/headless/legend_test.py           one file on its own

## The real stack: `tests/real/`

See the top of `tests/real/conftest.py`. A sample NetCDF file is written to
a temporary folder for each run (`real_helpers.write_sample`).
`test_gui_real.py` starts the real window off screen
(`QT_QPA_PLATFORM=offscreen`) with two layers, shows every page and checks
nothing went wrong; it uses its own settings folder, never yours, and your
Cartopy maps and Matplotlib fonts (nothing is downloaded again).
`test_web_real.py` reads datasets from the web, only with `CP_NETWORK=1`.

## By hand: `tests/manual/`

Scripts to look at, not pass or fail: `check_edge_labels.py` draws maps
with the real Cartopy and saves pictures of where the longitude labels
are.

## Adding a test

Name the file for what it checks, not for when it was written. A test of a
calculation goes in `tests/test_<topic>.py`; of a window, in
`tests/headless/<topic>_test.py` (see its README); one that needs the real
libraries, in `tests/real/test_<topic>_real.py`.
