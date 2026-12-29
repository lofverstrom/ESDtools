# IPCC AR6 WGI reference regions (version 4)

`IPCC-WGI-reference-regions-v4_coordinates.csv` is the corner coordinates of
the 58 IPCC AR6 WGI reference regions (46 land and 15 ocean regions; the
Caribbean, South-East Asia and the Mediterranean are both), unchanged.

- **Source:** the IPCC WGI Atlas repository, `reference-regions/`, at commit
  `ed29da33d38ae767d19caafd4cde06042cbe00f4` (2026-06-11):
  https://github.com/IPCC-WG1/Atlas/tree/main/reference-regions
- **Reference:** Iturbide, M., Gutiérrez, J. M., Alves, L. M., Bedia, J.,
  Cerezo-Mota, R., Cimadevilla, E., Cofiño, A. S., Di Luca, A., Faria, S. H.,
  Gorodetskaya, I. V., Hauser, M., Herrera, S., Hennessy, K., Hewitt, H. T.,
  Jones, R. G., Krakovska, S., Manzanas, R., Martínez-Castro, D., Narisma,
  G. T., Nurhati, I. S., Pinto, I., Seneviratne, S. I., van den Hurk, B., and
  Vera, C. S.: An update of IPCC climate reference regions for subcontinental
  analysis of climate model data: definition and aggregated datasets, Earth
  Syst. Sci. Data, 12, 2959–2970, https://doi.org/10.5194/essd-12-2959-2020,
  2020.
- **License:** Creative Commons Attribution 4.0 International (CC BY 4.0),
  https://creativecommons.org/licenses/by/4.0/legalcode
- **Changes:** none to the file. ESD tools reads it (core/ref_regions.py):
  each region's corners joined by straight lines in longitude and latitude, as
  the paper defines them; the parts marked `*` (beyond the date line: RAR,
  NPO, EPO, SPO) joined to their region.
