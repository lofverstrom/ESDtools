#!/usr/bin/env python3
"""
make_table_examples.py

Example plots from tables: CSV, text and Excel files of synthetic data
(made up here, from simple formulas and random noise; not observations),
each drawn two ways ESD tools can draw a table:

  * dots on a map: a table of stations (lat, lon, a value): each station a
    dot of its value's color (Colormap › Grid cells › Dots);
  * line plots with error bars: a table of a time column and values, with
    columns giving each value's error (± a size, or low and high values),
    drawn as a shaded band or as bars (the Error bars card).

    python scripts/make_table_examples.py                 # into ./examples
    python scripts/make_table_examples.py --out /some/folder

It writes <out>/data/tables/*.csv|txt|xlsx and <out>/plots/tables/*.pstudio,
the plots reading their data by a path relative to themselves
(../../data/tables/...), so the folder can be moved or shared. The stations
are put on land with Natural Earth's land (Cartopy downloads it once).
"""
from __future__ import annotations

import argparse
import copy
import json
import os
import sys

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(HERE, "..", "src"))

from esdtools import __version__  # noqa: E402
from esdtools.core import data_model as dm  # noqa: E402
from esdtools.core import map_bridge as mb  # noqa: E402
from esdtools.core import plot_state  # noqa: E402

#: Every random number from this seed: the same files each time.
SEED = 2024
NOTE = "synthetic data"


# -- where things go ------------------------------------------------------------------------
def _paths(out: str):
    data = os.path.join(out, "data", "tables")
    plots = os.path.join(out, "plots", "tables")
    os.makedirs(data, exist_ok=True)
    os.makedirs(plots, exist_ok=True)
    return data, plots


def _land():
    """Natural Earth's land (110 m), to put stations on land."""
    import cartopy.io.shapereader as shp
    from shapely.ops import unary_union
    from shapely.prepared import prep
    path = shp.natural_earth(resolution="110m", category="physical", name="land")
    return prep(unary_union(list(shp.Reader(path).geometries())))


def _on_land(land, rng, n, lat_range, lon_range, keep=lambda la, lo: True):
    from shapely.geometry import Point
    out = []
    while len(out) < n:
        la = float(rng.uniform(*lat_range))
        lo = float(rng.uniform(*lon_range))
        if keep(la, lo) and land.contains(Point(lo, la)):
            out.append((round(la, 3), round(lo, 3)))
    return out


# -- the plots' looks ----------------------------------------------------------------------------
def _map(projection: str, params=None, region: str = "", **content):
    _pj, cg = mb.load()
    st = cg.normalize({"projection": projection, "params": params or {}})
    c = st["content"]
    c.update(coastlines=True, borders=False, lakes=False, gridlines=True, labels=False,
             background="fill", scale="110m", style="light")
    for key, value in content.items():
        if isinstance(value, dict) and isinstance(c.get(key), dict):
            c[key] = {**c[key], **value}
        else:
            c[key] = value
    if region:
        st = mb.with_region(st, region)
    return cg.normalize(st)


def _titles(left: str, right: str = "", color: str = "#1B2638") -> dict:
    return {"left": left, "center": "", "right": right, "size": 12.0, "color": color,
            "left_weight": "bold", "right_size": 10.0, "right_color": "#6B7488"}


def _figure(titles: dict = None, section_titles: dict = None, section: dict = None,
            legend: str = "off") -> dict:
    from esdtools.render import map_render as mr
    fig = mr.options_for({})
    out = {"show_map": True, "show_overlays": True, "overlay": {"land": False, "ocean": False},
           "axes": fig["axes"], "titles": {**fig["titles"], **(titles or {})},
           "legend": {**fig["legend"], "show": legend}, "marks": [], "annotations": [],
           "thin": False, "stride": 1,
           "section": {**fig["section"], **(section or {})},
           "section_titles": {**fig["titles"], **(section_titles or {})},
           "aspect": None, "caption": ""}
    return out


def _write_plot(plots: str, name: str, layers, map_state, figure, rel_data: dict) -> str:
    """A .pstudio with its data read by a path relative to it."""
    path = os.path.join(plots, name + ".pstudio")
    doc = plot_state.make(layers, map_state, figure, path, __version__)
    for d in doc["layers"]:
        rel = rel_data.get(d["path"], d["path"])
        d["path"] = d["rel_path"] = rel
    doc.pop("saved", None)
    plot_state.write(path, doc)
    return path


def _layer(store, path: str, variable: str, name: str, line: bool = False, **settings):
    info = store.open(path)
    spec = dm.LayerSpec(name=name, path=path, variable=variable, auto_named=False)
    var = info.variables[variable]
    if line:
        dm.set_series_view(spec, var, "line")
    else:
        dm.auto_dots(spec, var)
    spec.settings.update(settings)
    return spec


# -- 1. CSV: station temperature anomalies, dots on a world map -----------------------------------
def csv_dots(data, plots, store, land, rng):
    stations = _on_land(land, rng, 340, (-56, 78), (-170, 180))
    rows = []
    for i, (la, lo) in enumerate(stations):
        arctic = 2.2 * max(0.0, (la - 50) / 28) ** 1.4      # the Arctic warms most
        tropics = 0.4 * np.exp(-((la - 5) / 18) ** 2)
        europe = 0.6 * np.exp(-((la - 50) / 12) ** 2 - ((lo - 15) / 25) ** 2)
        cool = -0.9 * np.exp(-((la + 15) / 12) ** 2 - ((lo + 60) / 18) ** 2)  # S. America
        anomaly = 0.85 + arctic + tropics + europe + cool + rng.normal(0, 0.28)
        rows.append((f"ST{i + 1:04d}", la, lo, int(rng.integers(2, 2400)), round(anomaly, 2)))
    path = os.path.join(data, "station_temperature_anomaly_2023.csv")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# Station temperature anomalies for 2023 against 1991-2020 ({NOTE})\n")
        fh.write("station,lat,lon,elevation_m,anomaly\n")
        for r in rows:
            fh.write(",".join(str(v) for v in r) + "\n")
    layer = _layer(store, path, "anomaly", "Station anomaly",
                   cmap="RdBu", reverse=True, range="manual",
                   levels_text="-3:0.5:3", cbar_style="discrete", extend="both",
                   cbar_label="Temperature anomaly from 1991–2020 (°C)",
                   dot_size=7.5, dot_marker="o", cell_color="#2A2A2A", cell_width=0.35)
    state = _map("Robinson", {"central_longitude": 10.0},
                 fill={"land": "#E4E4DF", "ocean": "#FFFFFF", "lakes": "#FFFFFF"},
                 lines={"coastlines": {"color": "#8A8A84", "width": 0.35},
                        "gridlines": {"color": "#D0D0CA", "width": 0.4, "style": "-"}})
    fig = _figure(_titles("Station temperature anomaly, 2023",
                          f"340 stations · vs 1991–2020 · {NOTE}"))
    return _write_plot(plots, "tables_1_csv_station_anomalies_dots", [layer], state, fig,
                       {path: "../../data/tables/" + os.path.basename(path)})


# -- 2. CSV: global temperature since 1880, lines with shaded 95 % bands ---------------------------
def csv_lines(data, plots, store, rng):
    years = np.arange(1880, 2024)
    t = (years - 1880) / 143.0
    trend = -0.25 + 0.05 * t + 1.25 * np.clip((years - 1960) / 63.0, 0, None) ** 1.7
    wiggle = 0.1 * np.sin(2 * np.pi * (years - 1880) / 64) + 0.06 * np.sin(2 * np.pi * years / 9.3)
    volcano = -0.25 * np.exp(-((years - 1992) / 1.2) ** 2) - 0.2 * np.exp(-((years - 1884) / 1.5) ** 2)
    glob = trend + wiggle + volcano + rng.normal(0, 0.06, years.size)
    unc = 0.17 * (1 - t) ** 1.5 + 0.04                       # narrower as stations grow
    land = 1.45 * (glob - glob[:30].mean()) + glob[:30].mean() + rng.normal(0, 0.08, years.size)
    land_err = 0.22 * (1 - t) ** 1.2 + 0.06
    path = os.path.join(data, "global_temperature_anomaly.csv")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# Global and land temperature anomalies from 1951-1980 ({NOTE})\n")
        fh.write("year,global,global_lo,global_hi,land,land_err\n")
        for k, y in enumerate(years):
            fh.write(f"{y},{glob[k]:.3f},{glob[k] - unc[k]:.3f},{glob[k] + unc[k]:.3f},"
                     f"{land[k]:.3f},{land_err[k]:.3f}\n")
    rel = "../../data/tables/" + os.path.basename(path)
    a = _layer(store, path, "land", "Land", line=True, color="#E07B39", linewidth=1.4,
               err_mode="pm", err_var="land_err", err_style="band", err_alpha=0.22)
    b = _layer(store, path, "global", "Global (land and ocean)", line=True, color="#B2182B",
               linewidth=2.2, err_mode="bounds", err_lo="global_lo", err_hi="global_hi",
               err_style="band", err_alpha=0.28)
    fig = _figure(section_titles=_titles("Global mean surface temperature anomaly",
                                         f"95 % ranges shaded · {NOTE}"),
                  section={"ylabel": "Anomaly from 1951–1980 (°C)", "xlabel": "Year",
                           "grid": "on", "grid_color": "#E3E6EC"}, legend="on")
    return _write_plot(plots, "tables_2_csv_global_temperature_bands", [a, b], _map("PlateCarree"),
                       fig, {path: rel})


# -- 3. Text: North Atlantic buoys, monthly sea surface temperature (step through the year) --------
def txt_dots(data, plots, store, land, rng):
    from shapely.geometry import Point
    buoys = []
    while len(buoys) < 70:
        la, lo = float(rng.uniform(8, 64)), float(rng.uniform(-78, -8))
        if not land.contains(Point(lo, la)):
            buoys.append((round(la, 2), round(lo, 2)))
    months = [f"2022-{m:02d}-15" for m in range(1, 13)]
    path = os.path.join(data, "north_atlantic_buoys_sst_2022.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# Monthly sea surface temperature at drifting-buoy sites, 2022 ({NOTE})\n")
        fh.write("date\tbuoy\tlat\tlon\tsst\n")
        for m, date in enumerate(months):
            season = np.cos(2 * np.pi * (m - 7.5) / 12)        # warmest in late summer
            for i, (la, lo) in enumerate(buoys):
                base = 28.5 - 0.0062 * la ** 2                 # warm tropics, cool north
                gulf = 3.5 * np.exp(-((la - 0.55 * lo - 72) / 5) ** 2) * (la > 30)
                amp = 0.6 + 4.2 * np.exp(-((la - 42) / 12) ** 2)  # mid-latitudes swing most
                sst = base + gulf + amp * season + rng.normal(0, 0.35)
                fh.write(f"{date}\tB{i + 1:03d}\t{la}\t{lo}\t{max(-1.8, sst):.2f}\n")
    layer = _layer(store, path, "sst", "Buoy SST", cmap="turbo", range="manual",
                   levels_text="0:2:30", cbar_style="discrete", extend="both",
                   cbar_label="Sea surface temperature (°C)",
                   dot_size=10.0, dot_marker="o", cell_color="#FFFFFF", cell_width=0.8)
    layer.time_index = 7                                     # August
    state = _map("LambertConformal", {"central_longitude": -42.0}, region="North Atlantic",
                 fill={"land": "#D9D2C3", "ocean": "#EEF3F7", "lakes": "#EEF3F7"},
                 lines={"coastlines": {"color": "#7D7464", "width": 0.4},
                        "gridlines": {"color": "#C9D3DC", "width": 0.4, "style": "-"}},
                 borders=True)
    fig = _figure(_titles("North Atlantic buoys: SST", f"2022 · {NOTE}"))
    return _write_plot(plots, "tables_3_txt_buoys_monthly_dots", [layer], state, fig,
                       {path: "../../data/tables/" + os.path.basename(path)})


# -- 4. Text: Arctic sea ice, bars and a band ------------------------------------------------------
def txt_lines(data, plots, store, rng):
    years = np.arange(1979, 2024)
    k = years - 1979
    sept = 7.3 - 0.085 * k - 0.0006 * k ** 2 + rng.normal(0, 0.35, k.size)
    sept[years == 2012] -= 1.0                              # a record low
    sept_sd = 0.32 + 0.12 * rng.random(k.size)
    march = 16.2 - 0.041 * k + rng.normal(0, 0.18, k.size)
    march_sd = 0.28 + 0.1 * rng.random(k.size)
    path = os.path.join(data, "arctic_sea_ice_extent.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(f"# Arctic sea-ice extent in March and September, million km2 ({NOTE})\n")
        fh.write("year\tseptember\tseptember_sd\tmarch\tmarch_sd\n")
        for i, y in enumerate(years):
            fh.write(f"{y}\t{sept[i]:.2f}\t{sept_sd[i]:.2f}\t{march[i]:.2f}\t"
                     f"{march_sd[i]:.2f}\n")
    rel = "../../data/tables/" + os.path.basename(path)
    a = _layer(store, path, "march", "March (the most)", line=True, color="#2C7FB8",
               linewidth=2.0, err_mode="pm", err_var="march_sd", err_style="band",
               err_alpha=0.25)
    b = _layer(store, path, "september", "September (the least)", line=True, color="#08306B",
               linewidth=1.2, series="both", marker="o", marker_shape="o", markersize=4.5,
               marker_color="#FFFFFF", marker_edge="#08306B", marker_edge_width=1.0,
               err_mode="pm", err_var="september_sd", err_style="bars", err_capsize=2.5,
               err_color="#6B8FBF")
    fig = _figure(section_titles=_titles("Arctic sea-ice extent",
                                         f"± one standard deviation · {NOTE}"),
                  section={"ylabel": "Extent (million km²)", "xlabel": "Year",
                           "y_min": 0.0, "y_max": 18.0, "grid": "on",
                           "grid_color": "#E3E6EC"}, legend="on")
    return _write_plot(plots, "tables_4_txt_sea_ice_bars_and_band", [a, b], _map("PlateCarree"),
                       fig, {path: rel})


# -- 5. Excel: precipitation trends at European rain gauges ----------------------------------------
def xlsx_dots(data, plots, store, land, rng):
    import pandas as pd
    gauges = _on_land(land, rng, 230, (35, 70), (-10, 40))
    rows = []
    for i, (la, lo) in enumerate(gauges):
        # Drier round the Mediterranean, wetter in the north.
        trend = 9.0 * np.tanh((la - 47.0) / 6.0) - 2.0 * np.exp(-((lo - 25) / 10) ** 2) \
            + rng.normal(0, 2.2)
        rows.append({"gauge": f"G{i + 1:03d}", "lat": la, "lon": lo,
                     "record_length": int(rng.integers(40, 101)),
                     "trend_pct_per_decade": round(float(trend), 2)})
    path = os.path.join(data, "europe_rain_gauges_precip_trend.xlsx")
    pd.DataFrame(rows).to_excel(path, index=False, sheet_name=f"trends ({NOTE})")
    layer = _layer(store, path, "trend_pct_per_decade", "Precipitation trend",
                   cmap="BrBG", range="manual", levels_text="-15:2.5:15",
                   cbar_style="discrete", extend="both",
                   cbar_label="Annual precipitation trend (% per decade)",
                   dot_size=7.5, dot_marker="s", cell_color="#3B3B3B", cell_width=0.4)
    state = _map("LambertConformal", {"central_longitude": 15.0}, region="Europe",
                 fill={"land": "#F3F1EC", "ocean": "#DCE8F1", "lakes": "#DCE8F1"},
                 lines={"coastlines": {"color": "#8C8C86", "width": 0.4},
                        "borders": {"color": "#BDBDB6", "width": 0.35},
                        "gridlines": {"color": "#C5D3DE", "width": 0.4, "style": "-"}},
                 borders=True)
    fig = _figure(_titles("Wetter north, drier south", NOTE))
    return _write_plot(plots, "tables_5_xlsx_rain_gauges_dots", [layer], state, fig,
                       {path: "../../data/tables/" + os.path.basename(path)})


# -- 6. Excel: warming projections under three scenarios ---------------------------------------
def xlsx_lines(data, plots, store, rng):
    import pandas as pd
    years = np.arange(1950, 2101)
    hist = years <= 2014
    base = 0.25 + 0.95 * np.clip((years - 1960) / 54.0, 0, None) ** 1.6
    out = {"year": years}
    h = np.where(hist, base + rng.normal(0, 0.05, years.size), np.nan)
    out.update(historical=h, historical_lo=h - 0.12, historical_hi=h + 0.12)
    s = np.clip((years - 2014) / 86.0, 0, None)
    end = base[hist][-1]
    for key, warm, spread in (("ssp126", 0.65, 0.45), ("ssp245", 1.55, 0.7),
                              ("ssp585", 3.25, 1.1)):
        shape = s if key == "ssp585" else np.sqrt(s) * (1.0 - 0.15 * s)
        mean = np.where(hist, np.nan, end + warm * shape * (1.0 + 0.2 * (key == "ssp585") * s)
                        + 0.03 * np.sin(years / 3.7))
        mean[np.argmax(~hist) - 1] = end                     # joined to the historical
        half = spread * s ** 0.9 + 0.12
        out.update({key: mean, f"{key}_lo": mean - 0.85 * half, f"{key}_hi": mean + half})
    path = os.path.join(data, "warming_projections_ssp.xlsx")
    pd.DataFrame(out).round(3).to_excel(path, index=False, sheet_name=f"projections ({NOTE})")
    rel = "../../data/tables/" + os.path.basename(path)
    # IPCC AR6's colors for the scenarios (its WGI visual style guide).
    looks = [("historical", "Historical", "#3A3A3A"), ("ssp126", "SSP1-2.6 (low)", "#003466"),
             ("ssp245", "SSP2-4.5 (intermediate)", "#F69320"),
             ("ssp585", "SSP5-8.5 (very high)", "#980002")]
    layers = [_layer(store, path, key, name, line=True, color=color, linewidth=2.0,
                     err_mode="bounds", err_lo=f"{key}_lo", err_hi=f"{key}_hi",
                     err_style="band", err_alpha=0.2)
              for key, name, color in looks]
    fig = _figure(section_titles=_titles("Global warming under three scenarios",
                                         f"5–95 % ranges shaded · {NOTE}"),
                  section={"ylabel": "Warming from 1850–1900 (°C)", "xlabel": "Year",
                           "x_min": 1950.0, "x_max": 2100.0, "grid": "on",
                           "grid_color": "#E3E6EC"}, legend="on")
    return _write_plot(plots, "tables_6_xlsx_warming_scenarios_bands", layers,
                       _map("PlateCarree"), fig, {path: rel})


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[1])
    ap.add_argument("--out", default=os.path.join(HERE, "..", "examples"),
                    help="the examples folder (data/ and plots/ go in it)")
    args = ap.parse_args(argv)
    data, plots = _paths(os.path.abspath(args.out))
    store = dm.DatasetStore()
    land = _land()
    made = []
    for make, needs_land in ((csv_dots, True), (csv_lines, False), (txt_dots, True),
                             (txt_lines, False), (xlsx_dots, True), (xlsx_lines, False)):
        rng = np.random.default_rng([SEED, len(made)])
        made.append(make(data, plots, store, land, rng) if needs_land
                    else make(data, plots, store, rng))
    for path in made:
        print("made", os.path.relpath(path))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
