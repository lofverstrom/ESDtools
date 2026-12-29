# ESD tools: credits and references

ESD tools is built on other people's work: open-source libraries, data,
colormaps and published methods. This page lists them. Code adapted from
other projects, with its license, is in [THIRD_PARTY_NOTICES.md](../THIRD_PARTY_NOTICES.md)
(GeoCAT-comp, MetPy). For how to cite ESD tools itself: the **How to cite**
page in each app.

If ESD tools helped with work you publish, please also cite the libraries
and data your figures depend on, the way each project asks below.

## Libraries

Used, not included: each is installed alongside ESD tools and keeps its own
license.

| library | what ESD tools uses it for | how its authors ask to be cited |
|---|---|---|
| [PySide6 / Qt for Python](https://doc.qt.io/qtforpython-6/) | every window (LGPL v3: see NOTICE) | The Qt Company, Qt for Python |
| [NumPy](https://numpy.org) | all the numbers | Harris, C. R. et al. (2020). Array programming with NumPy. *Nature* 585, 357–362. doi:10.1038/s41586-020-2649-2 |
| [xarray](https://xarray.dev) | reading and slicing the data | Hoyer, S. & Hamman, J. (2017). xarray: N-D labeled arrays and datasets in Python. *Journal of Open Research Software* 5(1), 10. doi:10.5334/jors.148 |
| [netCDF4-python](https://unidata.github.io/netcdf4-python/), [netCDF-C](https://www.unidata.ucar.edu/software/netcdf/), [HDF5](https://www.hdfgroup.org) | NetCDF and HDF5 files | Unidata (NSF Unidata Program Center), Network Common Data Form (netCDF). doi:10.5065/D6H70CW6 |
| [cftime](https://unidata.github.io/cftime/) | model calendars (noleap, 360_day ...) | Unidata |
| [pandas](https://pandas.pydata.org) | dates and tables | McKinney, W. (2010). Data structures for statistical computing in Python. *Proc. 9th Python in Science Conf.*, 56–61. doi:10.25080/Majora-92bf1922-00a |
| [Matplotlib](https://matplotlib.org) | every figure | Hunter, J. D. (2007). Matplotlib: A 2D graphics environment. *Computing in Science & Engineering* 9(3), 90–95. doi:10.1109/MCSE.2007.55 |
| [Cartopy](https://scitools.org.uk/cartopy/) | maps and projections | Met Office (2010–2015). Cartopy: a cartographic python library with a Matplotlib interface. Exeter, Devon. https://scitools.org.uk/cartopy |
| [PROJ](https://proj.org) / [pyproj](https://pyproj4.github.io/pyproj/), [GEOS](https://libgeos.org) / [Shapely](https://shapely.readthedocs.io) | coordinate transformations; shapes on the map (through Cartopy); Sketch Studio's combining shapes, picking and simplifying | PROJ contributors, PROJ coordinate transformation software library, OSGeo; GEOS and Shapely contributors |
| [SciPy](https://scipy.org) | regridding, statistics, signal processing | Virtanen, P. et al. (2020). SciPy 1.0: fundamental algorithms for scientific computing in Python. *Nature Methods* 17, 261–272. doi:10.1038/s41592-019-0686-2 |
| [Dask](https://www.dask.org) (optional) | many files opened as one | Dask Development Team (2016). Dask: Library for dynamic task scheduling. https://dask.org |
| [cfgrib](https://github.com/ecmwf/cfgrib) and [ecCodes](https://confluence.ecmwf.int/display/ECC) (optional) | GRIB files | ECMWF |
| [openpyxl](https://openpyxl.readthedocs.io) (optional) | Excel tables | openpyxl contributors |
| [imageio-ffmpeg](https://github.com/imageio/imageio-ffmpeg) and [FFmpeg](https://ffmpeg.org) (optional), [Pillow](https://python-pillow.org) | MP4 and GIF movies, pictures | their contributors |
| [psutil](https://github.com/giampaolo/psutil) (optional) | Settings › CPU and memory | its contributors |

## Colormaps

Matplotlib's own colormaps are always there. These packages add theirs when
they are installed (Colormap Studio and every colormap list show them):

- **cmocean**: Thyng, K. M., Greene, C. A., Hetland, R. D., Zimmerle, H. M. &
  DiMarco, S. F. (2016). True colors of oceanography: Guidelines for effective
  and accurate colormap selection. *Oceanography* 29(3), 9–13.
  doi:10.5670/oceanog.2016.66
- **Scientific colour maps (cmcrameri)**: Crameri, F. (2018). Scientific colour
  maps. Zenodo. doi:10.5281/zenodo.1243862; and Crameri, F., Shephard, G. E. &
  Heron, P. J. (2020). The misuse of colour in science communication. *Nature
  Communications* 11, 5444. doi:10.1038/s41467-020-19160-7
- **colorcet**: Kovesi, P. (2015). Good colour maps: How to design them.
  arXiv:1509.03700
- **CMasher**: van der Velden, E. (2020). CMasher: Scientific colormaps for
  making accessible, informative and 'cmashing' plots. *Journal of Open Source
  Software* 5(46), 2004. doi:10.21105/joss.02004
- **seaborn**: Waskom, M. L. (2021). seaborn: statistical data visualization.
  *Journal of Open Source Software* 6(60), 3021. doi:10.21105/joss.03021
- Colormap files in GMT's CPT format (Load and Save in Colormap Studio):
  Wessel, P. et al. (2019). The Generic Mapping Tools version 6. *Geochemistry,
  Geophysics, Geosystems* 20, 5556–5564. doi:10.1029/2019GC008515

## Color vision

"Seen as" (how a figure looks with a color vision deficiency) and Colormap
Studio's checks (core/cvd.py):

- Machado, G. M., Oliveira, M. M. & Fernandes, L. A. F. (2009). A
  physiologically-based model for simulation of color vision deficiency.
  *IEEE Transactions on Visualization and Computer Graphics* 15(6), 1291–1298.
  doi:10.1109/TVCG.2009.113
- Sharma, G., Wu, W. & Dalal, E. N. (2005). The CIEDE2000 color-difference
  formula. *Color Research & Application* 30(1), 21–30. doi:10.1002/col.20070

## Map data

Downloaded once, the first time a map needs them, and kept:

- **Natural Earth**: coastlines, borders, lakes, rivers, land and ocean,
  countries, cities and the shaded relief. "Made with Natural Earth. Free
  vector and raster map data @ naturalearthdata.com." (public domain)
- **NASA's Earth at Night (Black Marble 2016)**: the night lights of Day and
  night. NASA Earth Observatory and NASA Goddard Space Flight Center, from
  Suomi NPP VIIRS data. https://earthobservatory.nasa.gov/features/NightLights

## Methods

The methods ESD tools uses are named, with their source, where they are
coded (the module's own description, under "Borrowed:"). The main ones, and
where they are used:

| source | used in |
|---|---|
| Andrews, Holton & Leovy (1987), *Middle Atmosphere Dynamics* | Climate Analysis: circulation (TEM) |
| Benjamini & Hochberg (1995) | significance: false discovery rate |
| Bretherton et al. (1999) | Climate Analysis: regression (effective sample size) |
| Coles (2001) | return periods |
| Duchon (1979) | Climate Analysis: Lanczos filters |
| Edmon, Hoskins & McIntyre (1980) | Climate Analysis: Eliassen–Palm flux |
| Efron (1987); Efron & Tibshirani (1993); Politis & Romano (1994) | Climate Analysis: bootstrap |
| Gilman, Fuglister & Mitchell (1963); Percival & Walden (1993); Thomson (1982); Welch (1967); Thompson & Emery (2014) | Climate Analysis: spectra |
| Holmes & Featherstone (2002) | Climate Analysis: spherical harmonics |
| Holton & Hakim (2013), *An Introduction to Dynamic Meteorology* | Climate Analysis: derivatives and dynamics |
| Hurrell (1995); Mantua et al. (1997); Saji et al. (1999); Thompson & Wallace (2000) | climate modes (NAO, PDO, IOD, annular modes) |
| Jones (1998, 1999), SCRIP | grid files (the SCRIP format) |
| Jucker (2021) | Climate Analysis: dynamics |
| Matsuno (1966); Wheeler & Kiladis (1999) | Climate Analysis: space–time spectra |
| Mavriplis (2003); Zienkiewicz & Zhu (1992) | gradients and regridding on meshes |
| North et al. (1982) | Climate Analysis: EOF separation |
| Peixoto & Oort (1992), *Physics of Climate* | Climate Analysis: energy and transports |
| Plumb (1985); Takaya & Nakamura (2001) | Climate Analysis: wave-activity fluxes |
| Santer et al. (2000) | trends: effective sample size |
| Schafer (2011) | Climate Analysis: Savitzky–Golay filter |
| Snyder (1987), USGS PP 1395 | staggered grids' latitudes and longitudes |
| Sutherland & Hodgman (1974) | mesh cells cut at the map's seam |
| Torrence & Compo (1998) | Climate Analysis: wavelets |
| Trenberth, Berry & Buja (1993), NCAR/TN-396+STR | vertical interpolation (with GeoCAT-comp) |
| Wallis & Wood (1985) | return periods |
| Wilks (2016) | significance over many grid points |
| Douglas & Peucker (1973) | Sketch Studio: simplifying lines |
