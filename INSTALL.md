# Installing ESD tools

ESD tools runs on macOS, Linux and Windows, with Python 3.11 or newer. It
needs a few scientific libraries (xarray, Cartopy, netCDF4, PySide6 …).
The easiest way to get all of them, built to work together on your
computer, is **conda** with the conda-forge channel.

## 1. Get the code

Either download it from GitHub (**Code › Download ZIP**, then unzip it), or
with git:

```bash
git clone https://github.com/lofverstrom/ESDtools.git
cd ESDtools
```

## 2. Install (the short way)

You need conda first. If you don't have it, install
[Miniforge](https://github.com/conda-forge/miniforge) (free, and set up for
conda-forge), then open a new terminal (on Windows: the **Miniforge Prompt**).

| | Run, in the ESD tools folder |
|---|---|
| macOS, Linux | `bash scripts/install.sh` |
| Windows | `scripts\install.bat` |

The script makes a conda environment called `esdtools` with every library
(from `environment.yml`), installs ESD tools into it, and checks that
everything works. It takes a few minutes the first time. Running it again
updates the environment.

It installs nothing outside that environment, asks for no administrator
rights, and downloads only the libraries (from conda-forge). To remove
everything again: `conda env remove -n esdtools`, then delete the folder.

## 3. Start

```bash
conda activate esdtools
plot-studio                 # Plot Studio
esdtools                    # every app, to pick from
```

The other apps have their own commands too: `projection-studio`,
`colormap-studio`, `climate-analysis`, `data-studio`, `sketch-studio`, `theme-builder`.

To try it on some data:

```bash
python scripts/make_sample_data.py          # writes sample_data/atm_sample.nc
plot-studio sample_data/atm_sample.nc -v tas
```

## The same, step by step

What the install script does, if you would rather type it yourself:

```bash
conda env create -f environment.yml         # or: mamba env create -f environment.yml
conda activate esdtools
pip install -e . --no-deps                  # ESD tools itself, from this folder
python scripts/check_install.py             # is everything there?
```

`pip install -e` ("editable") leaves the code where it is: a change in the
folder (a `git pull`, say) applies the next time an app starts, with nothing
to install again.

## Without conda (pip only)

```bash
bash scripts/install.sh --pip               # a virtual environment in .venv
source .venv/bin/activate
```

or by hand:

```bash
python3 -m venv .venv
source .venv/bin/activate                   # Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e ".[all]"
python scripts/check_install.py
```

pip installs Cartopy, netCDF4 and PySide6 from ready-made wheels for most
systems. If one of them fails to build, use conda instead: it is what
conda-forge is for.

## Optional parts

All of these are in `environment.yml` already; with pip, `.[all]` installs
those that pip installs well.

| Library | For | With pip |
|---|---|---|
| h5netcdf | netCDF-4 files whose variables are in groups (ISSM) | `pip install h5netcdf` |
| dask | many files opened as one dataset (`atm_*.nc`) | `pip install dask` |
| imageio-ffmpeg | MP4 movies (GIF needs nothing more) | `pip install imageio-ffmpeg` |
| openpyxl | Excel tables (.xlsx) | `pip install openpyxl` |
| psutil | Settings › CPU and memory | `pip install psutil` |
| cfgrib | GRIB files (needs eccodes) | conda: `conda install -c conda-forge cfgrib` |
| xesmf | Climate Analysis: every regridding method | conda: `conda install -c conda-forge xesmf` |

## Updating

```bash
git pull                                    # (or download the ZIP again)
bash scripts/install.sh                     # brings the libraries up to date
```

## If something goes wrong

Run `python scripts/check_install.py` in the environment. It lists every
library with its version, tries a Qt window, a map and a netCDF file, and
says what is missing.

- **"conda: command not found"**: open a new terminal after installing
  Miniforge (on Windows, the Miniforge Prompt), or run `conda init` once.
- **The window doesn't open on Linux** ("could not load the Qt platform
  plugin xcb"): install Qt's system libraries, e.g. on Ubuntu
  `sudo apt install libxkbcommon-x11-0 libxcb-cursor0 libegl1`.
- **A segmentation fault opening a netCDF-4 file with groups**: install
  h5netcdf (`conda install -c conda-forge h5netcdf`); the file is then read
  with it instead of netCDF4.
- **"Could not codesign executable: Broken pipe"** (Mac, while linking
  packages): a bug in mamba older than 2.10. Update it,
  `conda install -n base -c conda-forge "mamba>=2.10"`, or let the script
  use conda (it does when mamba is older). Then remove the half-made
  environment, `rm -rf "$(conda info --base)/envs/esdtools"`, and run
  `bash scripts/install.sh` again.
- **"Non-conda folder exists at prefix"**: a failed install left an empty
  environment folder behind. Delete it and install again:
  `rm -rf "$(conda info --base)/envs/esdtools"`, then `bash scripts/install.sh`.
- **Maps without coastlines**: Cartopy downloads Natural Earth's coastlines
  the first time a map needs them, so the first map needs the internet.

## For developers

```bash
conda activate esdtools                     # pytest and ruff are in environment.yml
python tests/headless/run_all.py            # the pages, with a stand-in Qt (fast)
python -m pytest tests --ignore=tests/real  # the calculations
python -m pytest -q tests/real              # the real stack, end to end
ruff check src tests
```

See [CONTRIBUTING.md](CONTRIBUTING.md) and [tests/README.md](tests/README.md).
