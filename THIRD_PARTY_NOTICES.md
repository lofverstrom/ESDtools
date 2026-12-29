# Third-party code in ESD tools

Code that is borrowed or adapted from other projects, with where it came from
and its license. Each borrowed function also says so in a comment at the place
it is used.

## IPCC AR6 WGI reference regions (data)

- **What:** the corner coordinates of the 58 IPCC AR6 WGI reference regions
  (version 4), used as the CMIP6 standard regions.
- **Where it is used:** `src/esdtools/core/region_data/` (the file, unchanged)
  and `src/esdtools/core/ref_regions.py` (reading it): the map's Standard
  regions, area means over a region, and Pre-process masks.
- **Source:** IPCC WGI Atlas repository, `reference-regions/IPCC-WGI-reference-regions-v4_coordinates.csv`,
  at commit `ed29da33d38ae767d19caafd4cde06042cbe00f4` (2026-06-11):
  https://github.com/IPCC-WG1/Atlas/tree/main/reference-regions
- **Reference:** Iturbide, M. et al. (2020): An update of IPCC climate
  reference regions for subcontinental analysis of climate model data:
  definition and aggregated datasets. Earth Syst. Sci. Data, 12, 2959–2970,
  https://doi.org/10.5194/essd-12-2959-2020
- **License:** CC BY 4.0, https://creativecommons.org/licenses/by/4.0/legalcode
- **Changes:** none to the data.

## GeoCAT-comp (NSF NCAR)

- **What:** vertical interpolation — hybrid sigma–pressure (and sigma) levels
  to pressure levels, sigma to hybrid levels, pressure at hybrid levels, and
  the ECMWF extrapolation below the ground for temperature and geopotential.
- **Where it is used:** `src/esdtools/tools/analysis/compute/vertical.py`
  (Climate Analysis: Regridding & interpolation › Vertical interpolation).
- **Source:** `geocat/comp/interpolation.py`, functions
  `interp_hybrid_to_pressure`, `interp_sigma_to_hybrid`,
  `pressure_at_hybrid_levels`, `_sigma_from_hybrid`, `_temp_extrapolate`,
  `_geo_height_extrapolate`, `_vertical_remap_extrap` and the mandatory
  pressure levels, at commit `413560fe513795591ae9c3be1e6ba4084500eddc`
  (2026-09-10):
  https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/interpolation.py#L520
- **Copyright:** 2019 University Corporation for Atmospheric Research.
- **License:** Apache License 2.0 — `licenses/GEOCAT-COMP-LICENSE.txt`.
- **Changes:** rewritten for numpy arrays (no xarray, dask, pint or MetPy);
  all columns interpolated at once with missing levels skipped; levels that
  change from column to column allowed as the target; the surface level taken
  from each column's highest pressure; the vertical coordinate found from CF
  attributes in the file.
- **Test data:** `tests/data/geocat_vinth2p_ecmwf.npz` is a small subset of
  GeoCAT-comp's test files `test/data/ccsm35.h0.0021-01.demo.nc` and
  `test/data/vinth2p_ecmwf_output.nc` (the output of NCL's `vinth2p_ecmwf`,
  from `test/ncl_tests/vinth2p_ecmwf.ncl`), under the same license.

GeoCAT-comp credits Brian Medeiros, Matthew Long and Deepak Cherian (NSF NCAR)
for the work its implementation is based on, and mirrors NCL's `vinth2p`,
`vinth2p_ecmwf` and `sigma2hybrid`.

## MetPy (Unidata)

- **What:** how one column is interpolated: `interpolate_1d` and
  `log_interpolate_1d`, which GeoCAT-comp calls.
- **Where it is used:** `interp_columns` in
  `src/esdtools/tools/analysis/compute/vertical.py`.
- **Source:** `src/metpy/interpolate/one_dimension.py`, at commit
  `07df928b0d47fce73696116d6988d0722bfaa57e`:
  https://github.com/Unidata/MetPy/blob/main/src/metpy/interpolate/one_dimension.py
- **Copyright:** (c) 2008-2025, MetPy Developers.
- **License:** BSD 3-Clause — `licenses/METPY-LICENSE.txt`.
- **Changes:** vectorised over columns; missing levels skipped; the target may
  vary by column; the result is in the order of the target levels.

## Method reference

Trenberth, K. E., J. C. Berry and L. E. Buja, 1993: *Vertical Interpolation
and Truncation of Model-Coordinate Data.* NCAR Technical Note
NCAR/TN-396+STR. https://dx.doi.org/10.5065/D6HX19NH (equations 15 and 16:
extrapolation below the ground).

## Libraries used, not included

(With how each asks to be cited, and the colormaps, map data and methods
used: docs/CREDITS.md.)

ESD tools imports these when it runs; none is copied into it or changed. Each
keeps its own license: PySide6 (Qt for Python: LGPL v3, or GPL, or commercial),
NumPy, xarray, Matplotlib, Cartopy, SciPy, netCDF4, cftime and the optional
packages in pyproject.toml. The LGPL lets an application under any license
(Apache 2.0 here) use PySide6 this way. Distributing ESD tools *bundled* with
PySide6 and Qt (a PyInstaller or similar app) also brings the LGPL's terms for
those libraries: include the LGPL text and Qt's notices, and keep the PySide6
and Qt libraries replaceable by the user (shipped as separate shared libraries,
not merged into one binary).
