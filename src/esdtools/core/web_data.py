"""
web_data.py

Data from the web, read over OPeNDAP: only the parts plotted are fetched,
not whole files. Load Data › From the web… lists a few well-known public
datasets (no account needed) and takes any OPeNDAP address.

    DATASETS                 (group, title, url, about) of the listed datasets
    is_web(path)             a web address (http, https, dap)?
    web_address(text)        the OPeNDAP address of what was pasted: a THREDDS
                             catalog, download (fileServer), subset (ncss) or
                             form (.html) link, turned into its dodsC address
    problem_hint(text, address)   a few words on what to check when it doesn't open

The listed datasets are on NOAA PSL's THREDDS server
(https://psl.noaa.gov/thredds/catalog/Datasets/catalog.html), checked in
October 2026; please cite each dataset as its PSL page asks.
"""
from __future__ import annotations

import re
from typing import List, Tuple

PSL = "https://psl.noaa.gov/thredds/dodsC/Datasets/"

#: (group, title, OPeNDAP address, a line about it)
DATASETS: List[Tuple[str, str, str, str]] = [
    ("Temperature", "GISTEMP surface temperature anomaly (NASA, 2°, monthly)",
     PSL + "gistemp/combined/1200km/air.2x2.1200.mon.anom.comb.nc",
     "Land and ocean, 1880 to now, as anomalies (1200 km smoothing)"),
    ("Temperature", "NCEP/NCAR Reanalysis 1: near-surface air temperature (2.5°, monthly)",
     PSL + "ncep.reanalysis.derived/surface/air.sig995.mon.mean.nc",
     "The lowest model level (sigma 0.995), 1948 to now"),
    ("Ocean", "ERSST v5 sea surface temperature (NOAA, 2°, monthly)",
     PSL + "noaa.ersst.v5/sst.mnmean.nc", "1854 to now"),
    ("Ocean", "OISST v2 sea surface temperature (NOAA, 1°, monthly)",
     PSL + "noaa.oisst.v2/sst.mnmean.nc", "Satellite and in situ, 1981 to now"),
    ("Precipitation", "GPCP precipitation (2.5°, monthly)",
     PSL + "gpcp/precip.mon.mean.nc", "Gauges and satellites, 1979 to now, mm/day"),
    ("Circulation", "NCEP/NCAR Reanalysis 1: sea level pressure (2.5°, monthly)",
     PSL + "ncep.reanalysis.derived/surface/slp.mon.mean.nc", "1948 to now"),
    ("Circulation", "NCEP/NCAR Reanalysis 1: geopotential height (2.5°, monthly, 17 levels)",
     PSL + "ncep.reanalysis.derived/pressure/hgt.mon.mean.nc", "1948 to now"),
    ("Circulation", "NCEP/NCAR Reanalysis 1: eastward wind (2.5°, monthly, 17 levels)",
     PSL + "ncep.reanalysis.derived/pressure/uwnd.mon.mean.nc",
     "1948 to now; with vwnd.mon.mean.nc for arrows"),
    ("Circulation", "NCEP/NCAR Reanalysis 1: northward wind (2.5°, monthly, 17 levels)",
     PSL + "ncep.reanalysis.derived/pressure/vwnd.mon.mean.nc", "1948 to now"),
]

_WEB = re.compile(r"^(https?|dap[24]?)://", re.I)


def is_web(path: str) -> bool:
    return bool(_WEB.match((path or "").strip()))


def web_address(text: str) -> str:
    """The OPeNDAP (dodsC) address for a THREDDS link of another kind; any
    other address as it is.

      .../thredds/fileServer/X              -> .../thredds/dodsC/X
      .../thredds/dodsC/X.nc.html (.dds ...) -> .../thredds/dodsC/X.nc
      .../thredds/ncss/grid/X/dataset.html  -> .../thredds/dodsC/X
      .../thredds/catalog/...html?dataset=X -> .../thredds/dodsC/X
    (A THREDDS server gives each dataset the same path under every service's
    base: https://docs.unidata.ucar.edu/tds/4.6/adminguide/reference/Services.html)"""
    url = (text or "").strip().strip('"').strip("'")
    if not is_web(url):
        return url
    m = re.match(r"^(.*?/thredds)/(.*)$", url, re.I)
    if not m:
        return url
    root, rest = m.group(1), m.group(2)
    q = re.search(r"[?&]dataset=([^&#]+)", rest)
    if rest.lower().startswith("catalog") and q:
        from urllib.parse import unquote
        return f"{root}/dodsC/{unquote(q.group(1))}"
    for service in ("fileServer/", "ncss/grid/", "ncss/", "dodsC/", "wcs/", "wms/"):
        if rest.lower().startswith(service.lower()):
            path = rest[len(service):].split("?", 1)[0]
            path = re.sub(r"/(dataset|pointDataset)\.html$", "", path, flags=re.I)
            path = re.sub(r"\.(html|dds|das|dmr|dap|info|ascii)$", "", path, flags=re.I)
            return f"{root}/dodsC/{path}"
    return url


def problem_hint(error: str, address: str = "") -> str:
    """What to check when a web address doesn't open."""
    low = (error or "").lower()
    if re.match(r"^https?://(?:127\.0\.0\.1|localhost):\d+/", address or ""):
        from esdtools.core import tunnel
        t = tunnel.for_address(address)
        if t is None:
            return ("This is data through an SSH tunnel, which isn't open now: From the "
                    "web… › Through an SSH tunnel…, Connect, then open it again.")
        down = t.check_server(timeout=4)
        if down:
            return down
        return ("The data server answered, but not with this data: check the path. A "
                "data server gives each file an address of its own (THREDDS: "
                "thredds/dodsC/…; Hyrax: opendap/…; its catalog page lists them), not the "
                "file's path on the server's disk.")
    if "not a valid id" in low or "404" in low or "not found" in low:
        return ("The server says there is no such dataset: check the address (an "
                "OPeNDAP address usually has /dodsC/ in it).")
    if "dap server error" in low:
        return ("The server answered with an error: it may be down for maintenance or "
                "busy (try again later), or the address may be wrong.")
    return ("Check the address and the internet connection. Reading over OPeNDAP needs "
            "netCDF4 built with it (the pip and conda packages are).")
