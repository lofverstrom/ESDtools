# Example datasets

The data files that the example plots in `examples/plots` use. Every file is
in netCDF format. The mesh files (`.g`) are netCDF too, in the Exodus layout.
Most come from public archives. A few are derived from CESM2 output or made
with grid tools. Each section below says where a file comes from and how it
was changed. Cite the original sources when you use these data (see
*References*).

## CMIP6 model output (Earth System Grid Federation)

Downloaded from the Earth System Grid Federation (ESGF), e.g.
<https://metagrid.esgf-west.org/search/cmip6> (registration is required to
download). They are pre-industrial control (`piControl`) simulations,
ensemble member `r1i1p1f1`, on the models' native grids (`gn`). Files named
`.ltm` are long-term means made from the downloaded files: a mean for each
calendar month (`cdo ymonmean`), or the mean of the whole period (`ncra`).
Each file's `history` attribute records the command.

| File | Model | Variable | Period | Grid |
|---|---|---|---|---|
| `tas_Amon_CESM2-FV2_piControl_r1i1p1f1_gn_040101-050012.nc` | CESM2-FV2 (NCAR) | Near-surface air temperature, K | Monthly, years 401–500 (1200 months) | 1.9° × 2.5° latitude–longitude (144 × 96) |
| `tas_Amon_CESM2-FV2_piControl_r1i1p1f1_gn_040101-050012.ltm.nc` | CESM2-FV2 (NCAR) | Near-surface air temperature, K | Monthly climatology of years 401–500 | 1.9° × 2.5° (144 × 96) |
| `ta_Amon_CESM2-FV2_piControl_r1i1p1f1_gn_040101-050012.ltm.nc` | CESM2-FV2 (NCAR) | Air temperature, K, on 19 pressure levels (1000–1 hPa) | Monthly climatology of years 401–500 | 1.9° × 2.5° (144 × 96) |
| `ua_Amon_CESM2-FV2_piControl_r1i1p1f1_gn_040101-050012.ltm.nc` | CESM2-FV2 (NCAR) | Eastward wind, m s⁻¹, on 19 pressure levels | Monthly climatology of years 401–500 | 1.9° × 2.5° (144 × 96) |
| `msftmz_Omon_CESM2_piControl_r1i1p1f1_gn_110001-120012.ltm.nc` | CESM2 (NCAR) | Ocean meridional overturning mass streamfunction, kg s⁻¹, for 3 basins | Mean of years 1100–1200 | Latitude × depth (395 × 61) |
| `tos_Omon_EC-Earth3-LR_piControl_r1i1p1f1_gn_230001-239912.ltm.nc` | EC-Earth3-LR (EC-Earth Consortium) | Sea surface temperature, °C | Monthly climatology of years 2300–2399 | NEMO ORCA1 tripolar ocean grid (362 × 292) |
| `tos_Omon_MPI-ESM1-2-LR_piControl_r1i1p1f1_gn_203001-204912.ltm.nc` | MPI-ESM1.2-LR (MPI-M) | Sea surface temperature, °C | Monthly climatology of years 2030–2049 | MPIOM GR1.5 bipolar (displaced-pole) ocean grid (256 × 220) |

Model documentation (ES-DOC), from the files' `further_info_url`:

- CESM2: <https://furtherinfo.es-doc.org/CMIP6.NCAR.CESM2.piControl.none.r1i1p1f1>
- CESM2-FV2: <https://furtherinfo.es-doc.org/CMIP6.NCAR.CESM2-FV2.piControl.none.r1i1p1f1>
- EC-Earth3-LR: <https://furtherinfo.es-doc.org/CMIP6.EC-Earth-Consortium.EC-Earth3-LR.piControl.none.r1i1p1f1>
- MPI-ESM1.2-LR: <https://furtherinfo.es-doc.org/CMIP6.MPI-M.MPI-ESM1-2-LR.piControl.none.r1i1p1f1>

CMIP6 model data are licensed under Creative Commons Attribution-ShareAlike
4.0 International (CC BY-SA 4.0). Follow the CMIP6 terms of use, which include
the citation requirements: <https://pcmdi.llnl.gov/CMIP6/TermsOfUse>. The
citation and DOI of each dataset are found through the CMIP6 citation
service, e.g. <https://wdc-climate.de/ui/cmip6?input=CMIP6.CMIP.NCAR.CESM2-FV2.piControl>.

## Arctic regional reanalysis (Copernicus Climate Data Store)

| File | Contents |
|---|---|
| `CARRA2.20130427_18UTC.nc` | 10 m wind (u10, v10) and wind speed, m s⁻¹, at one time, on a 1200 × 1200 part of the 2.5 km polar stereographic grid (2-D latitude and longitude) |

From the C3S Arctic Regional Reanalysis, second generation (CARRA2):
*Pan-Arctic regional reanalysis sub-daily data from 1986 to present*,
Copernicus Climate Change Service (C3S) Climate Data Store,
<https://cds.climate.copernicus.eu/datasets/reanalysis-pan-carra>,
doi:10.24381/f5effe24. Licence: CC BY.

## Derived from CESM2 output

| File | Contents | Source |
|---|---|---|
| `REGION_MASK.pop2.nc` | The POP2 ocean model's grid and constants: `REGION_MASK` (the ocean basins), cell areas and spacings, depths, T- and U-point latitude and longitude (`TLAT`, `TLONG`, `ULAT`, `ULONG`) on the 320 × 384 displaced-pole grid (gx1v7) | The support variables of a CESM2 POP2 history file (case `b.e21.B1850.f09_g17.PMIP4-127ka.001`), kept with `ncks` |
| `ne30pg3_PHIS.nc` | Surface geopotential `PHIS`, m² s⁻², on the ne30pg3 cubed-sphere physics grid: 48,600 columns, each with its latitude and longitude (unstructured) | `PHIS`, `lat` and `lon` from the CESM2 ne30pg3 topography file `ne30pg3_nc3000_Co060_Fi001_PF_nullRR_Nsw042_20171014.nc`, kept with `ncks` |

## Unstructured grid meshes

Mesh files in the Exodus format, which give the corners of each cell. They are
opened as a grid file (Load Data › Grid file) to draw data on an unstructured
grid, such as `ne30pg3_PHIS.nc`.

| File | Grid | Source |
|---|---|---|
| `ne30.outCSMesh.g` | The ne30 cubed-sphere grid: 5,400 quadrilateral elements | Made with SQuadGen (<https://github.com/ClimateGlobalChange/squadgen>) |
| `EXODUS_ARCTICGRIS_ne30x8.g` | The variable-resolution Arctic–Greenland grid (ne30x8): 16,932 quadrilateral elements, refined over Greenland and the Arctic | The CESM2.2 Arctic–Greenland grid (Herrington et al., 2022). Grids like it are made with SQuadGen (<https://github.com/ClimateGlobalChange/squadgen>) |

## References

Danabasoglu, G., Lamarque, J.-F., Bacmeister, J., Bailey, D. A., DuVivier,
A. K., Edwards, J., et al. (2020). The Community Earth System Model Version 2
(CESM2). *Journal of Advances in Modeling Earth Systems*, 12, e2019MS001916.
<https://doi.org/10.1029/2019MS001916>

Döscher, R., Acosta, M., Alessandri, A., Anthoni, P., Arsouze, T., Bergman,
T., et al. (2022). The EC-Earth3 Earth system model for the Coupled Model
Intercomparison Project 6. *Geoscientific Model Development*, 15, 2973–3020.
<https://doi.org/10.5194/gmd-15-2973-2022>

Eyring, V., Bony, S., Meehl, G. A., Senior, C. A., Stevens, B., Stouffer,
R. J., & Taylor, K. E. (2016). Overview of the Coupled Model Intercomparison
Project Phase 6 (CMIP6) experimental design and organization. *Geoscientific
Model Development*, 9, 1937–1958. <https://doi.org/10.5194/gmd-9-1937-2016>

Herrington, A. R., Lauritzen, P. H., Lofverstrom, M., Lipscomb, W. H.,
Gettelman, A., & Taylor, M. A. (2022). Impact of grids and dynamical cores in
CESM2.2 on the surface mass balance of the Greenland Ice Sheet. *Journal of
Advances in Modeling Earth Systems*, 14, e2022MS003192.
<https://doi.org/10.1029/2022MS003192>

Mauritsen, T., Bader, J., Becker, T., Behrens, J., Bittner, M., Brokopf, R.,
et al. (2019). Developments in the MPI-M Earth System Model version 1.2
(MPI-ESM1.2) and its response to increasing CO2. *Journal of Advances in
Modeling Earth Systems*, 11, 998–1038. <https://doi.org/10.1029/2018MS001400>

Ullrich, P. A., & Taylor, M. A. (2015). Arbitrary-order conservative and
consistent remapping and a theory of linear maps: Part I. *Monthly Weather
Review*, 143, 2419–2440. <https://doi.org/10.1175/MWR-D-14-00343.1>

Copernicus Climate Change Service (C3S): Pan-Arctic regional reanalysis
sub-daily data from 1986 to present (CARRA2). Copernicus Climate Change
Service (C3S) Climate Data Store (CDS). <https://doi.org/10.24381/f5effe24>
