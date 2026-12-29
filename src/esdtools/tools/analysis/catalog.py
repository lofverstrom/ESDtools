"""
catalog.py

What Climate Analysis offers, as plain data (no Qt): the analyses (one page
and one Home tile each, with the options their page shows) and the regions
and modes of variability the region pickers know.

A page is built from its entry here (analysis_page.py), so adding an option
is one line; the calculations come later (each entry's `ready` says whether
Run does anything yet).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, Optional, Tuple

# ---------------------------------------------------------------------------
# Regions (core/regions.py: Plot Studio's region series uses them too)
# ---------------------------------------------------------------------------
from esdtools.core.regions import (  # noqa: E402,F401
    MODES, MODES_BY_KEY, Box, Mode, box_text, check_box, find_named, lat_text, lon_text,
    parse_box, regions,
)


# ---------------------------------------------------------------------------
# Analyses
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Option:
    """One control on an analysis page.

    kind: "choice" (choices: {value: label}), "segment" (the same, as buttons),
    "int", "float", "check", "text".
    """
    key: str
    label: str
    kind: str = "choice"
    choices: Dict[str, str] = field(default_factory=dict)
    default: object = None
    tip: str = ""
    minimum: float = 0
    maximum: float = 1e6
    #: After the number ("°"); for "text", shown while it is empty.
    suffix: str = ""
    #: Shown only while another option has one of these values:
    #: ("method", ("poly",)). Empty: always shown.
    when: Tuple = ()


@dataclass(frozen=True)
class Analysis:
    key: str
    title: str
    icon: str
    blurb: str                               # the tile's one line
    about: str                               # the page's subtitle
    options: Tuple[Option, ...] = ()
    #: What the page's region picker is for ("" for none): "region" (a
    #: subdomain to work on) or "eof" (the EOF domain, with the modes).
    region: str = "region"
    #: A second input (Correlation, Regression): "" none, else its label.
    second: str = ""
    #: The second card offers a region's mean ("The mean over a region or
    #: mode"); False: datasets and results only (e.g. a target grid).
    second_box: bool = True
    #: The second card's note ("" for the usual one).
    second_note: str = ""
    #: Show the second card only while option `key` has one of these values.
    second_when: Optional[Tuple[str, Tuple[Any, ...]]] = None
    ready: bool = False
    order: int = 100


SEASONS = {"DJF": "DJF", "MAM": "MAM", "JJA": "JJA", "SON": "SON"}

ANALYSES: Tuple[Analysis, ...] = (
    Analysis(
        "climatology", "Climatologies", "calendar",
        "Monthly, seasonal and annual means",
        "The mean state over a base period: by month, season or year",
        (Option("period", "Climatology of", "segment",
                {"monthly": "Months", "seasonal": "Seasons", "annual": "Annual mean",
                 "daily": "Days of year"}, "monthly"),
         Option("stat", "Statistic", "choice",
                {"mean": "Mean", "std": "Standard deviation", "min": "Minimum",
                 "max": "Maximum", "median": "Median"}, "mean"),
         Option("weights", "Weight months by their length", "check", default=True,
                tip="A 31-day month counts more than February in seasonal and annual means"),
         Option("complete", "Only complete seasons / years", "check", default=True,
                tip="Leave out a DJF that is missing its December, for example")),
        ready=True, order=10),
    Analysis(
        "timeseries", "Time series", "clock",
        "Area means and index series",
        "Averages over a region, as monthly, seasonal or annual series",
        (Option("resample", "Series of", "segment",
                {"native": "As stored", "monthly": "Monthly", "seasonal": "Seasonal",
                 "annual": "Annual"}, "native"),
         Option("season", "Season", "choice",
                {"all": "All", **SEASONS}, "all",
                tip="Keep only one season: its months (as stored or monthly), or its mean "
                    "each year (seasonal or annual)"),
         Option("area_weight", "Weight by grid-cell area (cos latitude)", "check", default=True),
         Option("smooth", "Running mean", "int", default=0, minimum=0, maximum=240,
                suffix=" steps", tip="A centred running mean over this many values of the "
                                     "series (after resampling); 0 or 1 for none")),
        ready=True, order=20),
    Analysis(
        "anomalies", "Anomalies", "waves",
        "Temporal, zonal and standardized anomalies",
        "Departures from a climatology, a zonal mean or a global mean",
        (Option("kind", "Anomaly from", "segment",
                {"time": "Climatology", "zonal": "Zonal mean", "meridional": "Meridional mean",
                 "global": "Global mean"}, "time"),
         Option("clim", "Climatology", "choice",
                {"monthly": "Monthly (remove the seasonal cycle)",
                 "daily": "Daily (day of year)", "total": "The whole-period mean"},
                "monthly"),
         Option("standardize", "Standardize (divide by the standard deviation)", "check",
                default=False)),
        ready=True, order=30),
    Analysis(
        "trends", "Trends & detrending", "trend",
        "Linear trends, significance, detrended data",
        "The trend at every grid point or of a series, and the data without it",
        (Option("method", "Method", "segment",
                {"ols": "Least squares", "theilsen": "Theil–Sen", "poly": "Polynomial"}, "ols"),
         Option("degree", "Polynomial degree", "int", default=2, minimum=1, maximum=5,
                when=("method", ("poly",))),
         Option("per", "Trend per", "choice",
                {"decade": "Decade", "year": "Year", "century": "Century"}, "decade"),
         Option("output", "Result", "segment",
                {"trend": "Trend", "detrended": "Detrended data", "both": "Both"}, "trend"),
         Option("significance", "Mark where significant (p <)", "float", default=0.05,
                minimum=0, maximum=1),
         Option("autocorr", "Allow for autocorrelation (effective sample size)", "check",
                default=True, when=("method", ("ols", "theilsen")),
                tip="Least squares: the standard error with the effective sample size of "
                    "the residuals (Santer et al. 2000). Theil–Sen: the Mann–Kendall "
                    "variance scaled the same way.")),
        ready=True, order=40),
    Analysis(
        "eof", "EOF analysis", "modes",
        "Modes of variability: patterns and PCs",
        "Empirical orthogonal functions: spatial patterns, principal components, variance",
        (Option("modes", "Number of modes", "int", default=3, minimum=1, maximum=50),
         Option("anomalies", "Anomalies", "segment",
                {"monthly": "From the monthly climatology", "mean": "From the time mean",
                 "none": "None (already anomalies)"}, "monthly",
                tip="What is taken away first: the seasonal cycle (each calendar month's "
                    "mean), the time mean, or nothing when the data is anomalies already"),
         Option("matrix", "Matrix", "segment",
                {"cov": "Covariance", "corr": "Correlation"}, "cov",
                tip="Correlation standardizes every point first"),
         Option("weight", "Weight by √cos(latitude)", "check", default=True),
         Option("detrend", "Detrend first", "check", default=False),
         Option("season", "Season", "choice", {"all": "All months", **SEASONS}, "all"),
         Option("scaling", "Patterns as", "choice",
                {"regression": "Regression on the standardized PC (units of the data)",
                 "correlation": "Correlation with the PC",
                 "raw": "Unit-length eigenvectors"}, "regression"),
         Option("rotate", "Varimax rotation", "check", default=False),
         Option("rotate_n", "Modes to rotate", "int", default=4, minimum=2, maximum=50,
                when=("rotate", (True,))),
         Option("north", "North et al. (1982) error bars", "check", default=True),
         Option("global_regression", "Also regress the whole field on the PCs", "check",
                default=False,
                tip="Besides the EOFs over the domain: the whole field (the dataset's whole "
                    "grid, beyond the domain) regressed on each PC, e.g. the global SST "
                    "pattern that goes with ENSO. The results are then on the whole grid "
                    "(eof_global), the EOFs missing outside their domain")),
        region="eof", ready=True, order=50),
    Analysis(
        "correlation", "Correlation", "scatter",
        "Point-wise and lagged correlations",
        "Correlation of a field with an index (a region's or mode's mean, a dataset, a PC), "
        "or of two fields point by point",
        (Option("method", "Method", "segment",
                {"pearson": "Pearson", "spearman": "Spearman"}, "pearson"),
         Option("lag", "Lag", "int", default=0, minimum=-120, maximum=120, suffix=" steps",
                tip="Positive: the index leads"),
         Option("anomalies", "Anomalies", "segment",
                {"monthly": "From the monthly climatology", "mean": "From the time mean",
                 "none": "None (already anomalies)"}, "monthly",
                tip="Taken from both first: the seasonal cycle, the time mean, or nothing"),
         Option("detrend", "Detrend both first", "check", default=False),
         Option("autocorr", "Allow for autocorrelation (effective sample size)", "check",
                default=True,
                tip="The p-values with the effective sample size of Bretherton et al. "
                    "(1999), smaller for series that change slowly"),
         Option("significance", "Mark where significant (p <)", "float", default=0.05,
                minimum=0, maximum=1),
         Option("pc_mode", "PC (with an EOF result to correlate with)", "int", default=1,
                minimum=1, maximum=50,
                tip="Which mode's principal component is the index")),
        second="Correlate with", ready=True, order=60),
    Analysis(
        "regression", "Regression", "chart",
        "Regress fields on an index",
        "Linear regression of a field on a predictor time series, at every point, "
        "with p-values",
        (Option("per", "Per", "choice",
                {"std": "One standard deviation of the predictor", "unit": "One unit"},
                "std", tip="The regression as the change of the field for one standard "
                           "deviation of the predictor, or for one of its units"),
         Option("anomalies", "Anomalies", "segment",
                {"monthly": "From the monthly climatology", "mean": "From the time mean",
                 "none": "None (already anomalies)"}, "monthly",
                tip="Taken from the field and the predictor first: the seasonal cycle, the "
                    "time mean, or nothing"),
         Option("lag", "Lag", "int", default=0, minimum=-120, maximum=120, suffix=" steps",
                tip="Positive: the predictor leads (the field this many steps later)"),
         Option("detrend", "Detrend first", "check", default=False,
                tip="A linear trend taken from the predictor and from every point first"),
         Option("autocorr", "Allow for autocorrelation (effective sample size)", "check",
                default=True,
                tip="The p-values with the effective sample size of Bretherton et al. "
                    "(1999), smaller for series that change slowly"),
         Option("significance", "Mark where significant (p <)", "float", default=0.05,
                minimum=0, maximum=1),
         Option("pc_mode", "PC (with an EOF result as predictor)", "int", default=1,
                minimum=1, maximum=50,
                tip="Which mode's principal component is the predictor")),
        region="region", second="Predictor", ready=True, order=70),
    Analysis(
        "remap", "Interpolation & remapping", "grid",
        "Regrid onto another horizontal grid",
        "Onto a regular latitude–longitude grid or another dataset's grid, with the "
        "backend of your choice (numpy, scipy or xESMF)",
        (Option("target", "Target grid", "segment",
                {"regular": "Regular lat–lon", "file": "Another dataset's grid"}, "regular",
                tip="Another dataset's grid: choose it in Target grid above"),
         Option("resolution", "Resolution", "float", default=1.0, minimum=0.01, maximum=30,
                suffix="°", when=("target", ("regular",)),
                tip="The grid spacing; cell centres at half a step from the edges "
                    "(1°: 0.5°, 1.5°, …)"),
         Option("lat_resolution", "Latitude resolution", "float", default=0.0, minimum=0,
                maximum=30, suffix="°", when=("target", ("regular",)),
                tip="0: the same as the resolution"),
         Option("domain", "Covering", "segment",
                {"global": "The globe", "source": "The data's own area"}, "global",
                when=("target", ("regular",)),
                tip="The data's own area: the new grid only where the data (or the "
                    "region below) is"),
         Option("method", "Method", "choice",
                {"bilinear": "Bilinear", "conservative": "Conservative (area-weighted)",
                 "conservative_normed": "Conservative, normalised (any share with data)",
                 "nearest": "Nearest neighbour", "cubic": "Cubic (scipy)",
                 "patch": "Patch (smooth; xESMF, or numpy's quadratic fit)",
                 "nearest_d2s": "Nearest, each source point to a target"}, "bilinear",
                tip="Bilinear for smooth fields (temperature); conservative keeps the "
                    "area totals (precipitation, fluxes) and suits coarser targets; "
                    "nearest for categories (land use, masks)"),
         Option("backend", "Backend", "segment",
                {"auto": "Auto", "numpy": "numpy", "scipy": "scipy", "xesmf": "xESMF"},
                "auto",
                tip="Auto: xESMF if installed, else scipy, else numpy, for the method. "
                    "numpy: bilinear, conservative (normalised too), patch, nearest, "
                    "nearest_d2s (regular grids; the nearest ones any). "
                    "scipy: bilinear, cubic, nearest, curvilinear sources too. "
                    "xESMF (conda install -c conda-forge xesmf): every method, any grid"),
         Option("extrapolate", "Extrapolate past the edges", "check", default=False,
                tip="Fill target cells outside the data with the nearest value "
                    "(bilinear, cubic, patch, nearest)")),
        second="Target grid", second_box=False,
        second_note="The dataset (or result) whose horizontal grid to regrid onto",
        second_when=("target", ("file",)), ready=True, order=80),
    Analysis(
        "vertical", "Vertical interpolation", "layers",
        "Model levels onto pressure levels",
        "Hybrid sigma–pressure, sigma or pressure levels onto pressure levels or another "
        "dataset's levels, with the ECMWF extrapolation below the ground (borrowed from "
        "GeoCAT-comp, NSF NCAR)",
        (Option("source", "Levels of the data", "segment",
                {"auto": "Find out", "hybrid": "Hybrid σ–p", "sigma": "Sigma",
                 "pressure": "Pressure"}, "auto",
                tip="Find out: from the level coordinate's CF attributes (formula_terms) "
                    "and the usual names (hyam, hybm, P0, PS; a or ap, b, ps; lnsp)"),
         Option("target", "Onto", "segment",
                {"pressure": "Pressure levels", "file": "Another dataset's levels"},
                "pressure",
                tip="Another dataset's levels: choose it in Target levels above; hybrid "
                    "levels there take this field's surface pressure"),
         Option("levels", "Pressure levels (hPa)", "text",
                default="1000, 925, 850, 700, 500, 400, 300, 250, 200, 150, 100, 70, 50, "
                        "30, 20, 10, 7, 5, 3, 2, 1",
                when=("target", ("pressure",)),
                tip="In hPa, separated by commas (the default: the 21 mandatory levels)"),
         Option("method", "Interpolation", "segment",
                {"linear": "Linear in p", "log": "Linear in log p"}, "linear",
                tip="Linear in log pressure suits fields that change with height "
                    "(geopotential, temperature); as NCL's vinth2p and GeoCAT-comp"),
         Option("extrapolate", "Extrapolate below the ground", "check", default=False,
                tip="Below the lowest model level: temperature and geopotential with "
                    "ECMWF's formulas (Trenberth, Berry & Buja 1993), any other field "
                    "the lowest level's value. Off: missing there"),
         Option("variable", "Below the ground, treat as", "segment",
                {"auto": "Find out", "temperature": "Temperature",
                 "geopotential": "Geopotential", "other": "Other"}, "auto",
                when=("extrapolate", (True,)),
                tip="Find out: from the variable's name, standard_name and units"),
         Option("ps_name", "Surface pressure", "text", default="", suffix="Found in the file",
                tip="Its variable in the same file; blank: found (PS, ps, sp, lnsp)"),
         Option("a_name", "Hybrid A (or ap)", "text", default="", suffix="Found in the file",
                tip="Blank: found (hyam, a, ap). A pressure (ap, in Pa) or a fraction "
                    "of P0 (a): told apart by its units or size"),
         Option("b_name", "Hybrid B", "text", default="", suffix="Found in the file",
                tip="Blank: found (hybm, b)"),
         Option("p0", "Reference pressure P0", "float", default=0.0, minimum=0,
                maximum=200000, suffix=" Pa", tip="0: from the file (P0, p0), else 1000 hPa"),
         Option("phis_name", "Surface geopotential", "text", default="", suffix="Found in the file",
                when=("extrapolate", (True,)),
                tip="For temperature and geopotential below the ground. Blank: found "
                    "(PHIS, phis, or the orography in m, times g)"),
         Option("t_bot_name", "Temperature", "text", default="", suffix="Found in the file",
                when=("extrapolate", (True,)),
                tip="For geopotential below the ground: the temperature on the same "
                    "levels (its lowest level is used). Blank: found (T, ta, t)")),
        second="Target levels", second_box=False,
        second_note="The dataset (or result) whose levels to interpolate onto",
        second_when=("target", ("file",)), ready=True, order=85),
)

#: Spectral methods in time (the others are in space: spherical harmonics, Wheeler–Kiladis).
IN_TIME = ("fft", "welch", "mtm", "wavelet", "cross")
UNITS = {"steps": "Timesteps", "days": "Days", "months": "Months", "years": "Years"}

MORE: Tuple[Analysis, ...] = (
    Analysis(
        "filtering", "Time filtering", "filter",
        "Low-, high- and band-pass filters",
        "Keep or remove variability by time scale: low-pass, high-pass, band-pass, band-stop",
        (Option("of", "Filter", "segment",
                {"field": "Every point", "mean": "The area mean"}, "field",
                tip="Every point: a filtered field; the area mean: one filtered series "
                    "(cos-latitude weighted)"),
         Option("kind", "Keep", "segment",
                {"lowpass": "Low-pass", "highpass": "High-pass", "bandpass": "Band-pass",
                 "bandstop": "Band-stop"}, "lowpass",
                tip="Low-pass keeps the slow variability, high-pass the fast; band-pass "
                    "keeps a band of periods, band-stop removes it"),
         Option("method", "Method", "choice",
                {"butterworth": "Butterworth", "lanczos": "Lanczos (Duchon 1979)",
                 "running": "Running mean", "fft": "FFT (spectral cut)",
                 "savgol": "Savitzky–Golay"}, "butterworth",
                tip="Butterworth: flat, sharp, recursive (scipy). Lanczos: weights with "
                    "little ringing. Running mean: simple, leaky. FFT: an exact cut, rings "
                    "and reaches the whole series. Savitzky–Golay: keeps peaks"),
         Option("units", "Periods in", "segment", UNITS, "years"),
         Option("cutoff", "Cutoff period", "float", default=8.0, minimum=0, maximum=1e5,
                tip="Low-pass keeps the periods longer than this, high-pass the shorter",
                when=("kind", ("lowpass", "highpass"))),
         Option("short", "Shortest period of the band", "float", default=2.0, minimum=0,
                maximum=1e5, when=("kind", ("bandpass", "bandstop"))),
         Option("long", "Longest period of the band", "float", default=8.0, minimum=0,
                maximum=1e5, when=("kind", ("bandpass", "bandstop"))),
         Option("order", "Filter order", "int", default=4, minimum=1, maximum=12,
                when=("method", ("butterworth",)),
                tip="Higher: a sharper cut, more ringing"),
         Option("zero_phase", "Zero phase (forward and backward)", "check", default=True,
                when=("method", ("butterworth",)),
                tip="No shift in time; the response squared (twice the order)"),
         Option("weights", "Number of weights", "int", default=121, minimum=3, maximum=10001,
                when=("method", ("lanczos",)),
                tip="Odd; more: a sharper cut and more steps lost at the ends. At least "
                    "about 1.5 cutoff periods"),
         Option("polyorder", "Polynomial order", "int", default=2, minimum=0, maximum=8,
                when=("method", ("savgol",)),
                tip="The window follows from the cutoff (Schafer 2011)"),
         Option("edges", "At the ends", "choice",
                {"reflect": "Reflect the series", "nan": "Leave missing",
                 "trim": "Trim the affected steps"}, "reflect",
                tip="Where the filter reaches past the ends (from its impulse response)"),
         Option("deseason", "Remove the seasonal cycle first", "check", default=True,
                tip="Each calendar month's mean (the time mean for yearly data): the "
                    "result is filtered anomalies"),
         Option("area_weight", "Weight the area mean by each cell's area", "check",
                default=True, when=("of", ("mean",)))),
        ready=True, order=35),
    Analysis(
        "statistics", "Statistics", "sigma",
        "Mean, median, mode, spread, moments",
        "Summary statistics over time, space or both",
        (Option("stat", "Statistic", "choice",
                {"mean": "Mean", "median": "Median", "mode": "Mode", "std": "Standard deviation",
                 "var": "Variance", "cov": "Covariance (with a second input)",
                 "skew": "Skewness", "kurt": "Kurtosis", "percentile": "Percentile",
                 "min": "Minimum", "max": "Maximum", "range": "Range",
                 "iqr": "Interquartile range", "count": "Count of valid values"}, "mean"),
         Option("over", "Over", "segment",
                {"time": "Time", "area": "Area", "zonal": "Longitude", "meridional": "Latitude",
                 "all": "Everything"}, "time"),
         Option("q", "Percentile", "float", default=90, minimum=0, maximum=100,
                when=("stat", ("percentile",))),
         Option("bins", "Bins for the mode", "int", default=50, minimum=5, maximum=1000,
                when=("stat", ("mode",))),
         Option("ddof", "Degrees of freedom lost (ddof)", "int", default=1, minimum=0,
                maximum=5, when=("stat", ("std", "var", "cov"))),
         Option("season", "Season", "choice", {"all": "All", **SEASONS}, "all"),
         Option("area_weight", "Weight by grid-cell area", "check", default=True,
                when=("over", ("area", "meridional", "all"))),
         Option("skipna", "Skip missing values", "check", default=True)),
        second="Second input (covariance)", ready=True, order=45),
    Analysis(
        "spectral", "Spectral analysis", "spectrum",
        "Periodogram, Welch, multitaper, wavelets, coherence, space–time",
        "How the variance is spread over time scales (against a red-noise background), "
        "over spherical harmonics, or over wavenumber and frequency",
        (Option("method", "Method", "choice",
                {"fft": "Periodogram (FFT)", "welch": "Welch (averaged segments)",
                 "mtm": "Multitaper (Thomson)", "wavelet": "Wavelet (Torrence & Compo)",
                 "cross": "Cross-spectrum and coherence (with a second input)",
                 "sph": "Spherical harmonics (in space, global)",
                 "wk": "Wavenumber–frequency, Wheeler–Kiladis (daily, tropics)"}, "fft",
                tip="Periodogram: every frequency, noisy. Welch and multitaper: steadier, "
                    "coarser. Wavelet: how the spectrum changes through time"),
         Option("of", "Of", "segment",
                {"mean": "The area mean", "field": "Every point (averaged)"}, "mean",
                when=("method", IN_TIME),
                tip="Every point: the spectra of all points, area-weighted together, and a "
                    "map of the variance in a band (the wavelet and the cross-spectrum use "
                    "the area mean)"),
         Option("units", "Periods in", "segment", UNITS, "years", when=("method", IN_TIME)),
         Option("detrend", "Remove", "segment",
                {"linear": "Linear trend", "mean": "Mean only", "none": "Nothing"}, "linear",
                when=("method", IN_TIME)),
         Option("deseason", "Remove the seasonal cycle first", "check", default=True,
                when=("method", IN_TIME)),
         Option("sph_of", "Spectrum of", "segment",
                {"anomaly": "Departures from the time mean", "field": "The field as it is"},
                "anomaly", when=("method", ("sph",)),
                tip="The field as it is: the time mean's own pattern counts too"),
         Option("nmax", "Largest wavenumber n (0: what the grid resolves)", "int", default=0,
                minimum=0, maximum=2000, when=("method", ("sph",))),
         Option("wk_window", "Segment length", "float", default=96.0, minimum=8, maximum=3650,
                suffix=" days", when=("method", ("wk",)),
                tip="Wheeler & Kiladis (1999): 96 days, overlapping"),
         Option("wk_step", "A new segment every", "float", default=30.0, minimum=1,
                maximum=3650, suffix=" days", when=("method", ("wk",))),
         Option("wk_kmax", "Wavenumbers shown (±)", "int", default=15, minimum=1,
                maximum=180, when=("method", ("wk",))),
         Option("wk_fmax", "Highest frequency shown", "float", default=0.5, minimum=0.01,
                maximum=10, suffix=" cycles/day", when=("method", ("wk",))),
         Option("window", "Taper", "choice",
                {"hann": "Hann", "hamming": "Hamming", "tukey": "Tukey (10%)",
                 "none": "None"}, "hann", when=("method", ("fft", "welch", "cross"))),
         Option("smooth", "Smooth over frequencies (Daniell, points)", "int", default=0,
                minimum=0, maximum=101, when=("method", ("fft",)),
                tip="An m-point running mean: 2m degrees of freedom instead of 2"),
         Option("segment", "Segment length", "int", default=256, minimum=8, maximum=1_000_000,
                suffix=" steps", when=("method", ("welch", "cross")),
                tip="Overlapping by half; shorter: steadier and coarser"),
         Option("nw", "Time-bandwidth (NW)", "float", default=3.0, minimum=1, maximum=10,
                when=("method", ("mtm",))),
         Option("tapers", "Tapers", "int", default=5, minimum=1, maximum=20,
                tip="At most 2·NW − 1", when=("method", ("mtm",))),
         Option("wavelet", "Wavelet", "choice",
                {"morlet": "Morlet (ω₀ = 6)", "paul": "Paul (m = 4)", "dog": "DOG (m = 2)"},
                "morlet", when=("method", ("wavelet",))),
         Option("dj", "Scale step (octaves)", "float", default=0.125, minimum=0.01,
                maximum=1, when=("method", ("wavelet",)),
                tip="1/8: eight scales per doubling of the period"),
         Option("band_short", "Band mapped: shortest period", "float", default=2.0,
                minimum=0, maximum=1e5, when=("of", ("field",))),
         Option("band_long", "Band mapped: longest period", "float", default=8.0, minimum=0,
                maximum=1e5, when=("of", ("field",))),
         Option("axis", "Show against", "segment",
                {"period": "Period", "frequency": "Frequency"}, "period",
                when=("method", IN_TIME)),
         Option("rednoise", "Red-noise (AR1) background and significance", "check",
                default=True, when=("method", IN_TIME)),
         Option("confidence", "Confidence level", "float", default=0.95, minimum=0.5,
                maximum=0.999, when=("method", IN_TIME)),
         Option("area_weight", "Weight the area mean by each cell's area", "check",
                default=True, when=("method", IN_TIME)),
         Option("pc_mode", "PC (with an EOF result as the second input)", "int", default=1,
                minimum=1, maximum=50, when=("method", ("cross",)))),
        second="Second input (cross-spectrum)",
        second_note="A dataset, a result (an index or PC), or a region's mean, to compare "
                    "with",
        second_when=("method", ("cross",)), ready=True, order=55),
    Analysis(
        "bootstrap", "Bootstrapping", "shuffle",
        "Confidence intervals by resampling",
        "Uncertainty of a statistic by resampling timesteps, or blocks of them",
        (Option("statistic", "Statistic", "choice",
                {"mean": "Mean", "std": "Standard deviation", "trend": "Linear trend",
                 "difference": "Difference of means (with a second input)",
                 "correlation": "Correlation (with a second input)",
                 "regression": "Regression slope (with a second input)"}, "mean"),
         Option("scheme", "Resample", "segment",
                {"iid": "Timesteps", "block": "Fixed blocks", "moving": "Moving blocks",
                 "stationary": "Random-length blocks"}, "moving",
                tip="Blocks keep the autocorrelation inside each block"),
         Option("auto_block", "Block length from the autocorrelation", "check", default=True,
                when=("scheme", ("block", "moving", "stationary"))),
         Option("block", "Block length", "int", default=12, minimum=2, maximum=10000,
                suffix=" steps", when=("auto_block", (False,))),
         Option("samples", "Resamples", "int", default=1000, minimum=100, maximum=100000),
         Option("confidence", "Confidence level", "float", default=0.95, minimum=0.5,
                maximum=0.999),
         Option("interval", "Interval", "choice",
                {"percentile": "Percentile", "bca": "Bias-corrected (BCa)",
                 "basic": "Basic"}, "percentile"),
         Option("seed", "Random seed", "int", default=0, minimum=0, maximum=2**31 - 1,
                tip="The same seed gives the same result; 0 for a new one each time")),
        second="Second input (difference, correlation, regression)",
        second_note="Difference: a dataset on the same grid (point by point) or a series; "
                    "correlation and regression: the predictor series",
        second_when=("statistic", ("difference", "correlation", "regression")),
        ready=True, order=75),
    Analysis(
        "gradient", "Gradient & Laplacian", "trend",
        "∂/∂x, ∂/∂y, the gradient and the Laplacian",
        "Horizontal derivatives of a field on the sphere: regular, curvilinear and "
        "unstructured grids",
        (Option("operation", "Compute", "segment",
                {"gradient": "Gradient", "ddx": "∂/∂x (east)", "ddy": "∂/∂y (north)",
                 "laplacian": "Laplacian"}, "gradient",
                tip="Gradient: its eastward and northward parts, its size and direction"),
         Option("method", "Differences", "segment",
                {"fd": "Along the grid", "lsq": "Least squares"}, "fd",
                tip="Along the grid: centred differences (regular and curvilinear grids). "
                    "Least squares: a fit over each point's nearest neighbours (any grid; "
                    "always used for unstructured grids)"),
         Option("neighbours", "Neighbours", "int", default=12, minimum=6, maximum=60,
                when=("method", ("lsq",))),
         Option("per", "Per", "segment", {"m": "m", "km": "km", "100km": "100 km"}, "m",
                tip="The distance unit of the result (K per 100 km, say)"),
         Option("radius_km", "Sphere radius", "float", default=6371.0, minimum=1,
                maximum=100000, suffix=" km", tip="The Earth's mean radius by default")),
        ready=True, order=90),
    Analysis(
        "kinematics", "Divergence & vorticity", "wind",
        "Divergence, vorticity and deformation of a wind or current",
        "Of a vector field: the input is its eastward part (u), the second input its "
        "northward part (v)",
        (Option("components", "Components", "segment",
                {"earth": "East and north", "grid": "Along the grid's axes"}, "earth",
                tip="Along the grid's axes: many ocean models write velocities that way; "
                    "they are turned to east and north (the angle from the grid itself)"),
         Option("absolute", "Also the absolute vorticity (+ f)", "check", default=False,
                tip="The relative vorticity plus the Coriolis parameter 2Ω sin φ"),
         Option("deformation", "Also the deformation", "check", default=False,
                tip="Stretching, shearing and total deformation"),
         Option("method", "Differences", "segment",
                {"fd": "Along the grid", "lsq": "Least squares"}, "fd"),
         Option("neighbours", "Neighbours", "int", default=12, minimum=6, maximum=60,
                when=("method", ("lsq",))),
         Option("radius_km", "Sphere radius", "float", default=6371.0, minimum=1,
                maximum=100000, suffix=" km")),
        second="Northward component (v)", second_box=False,
        second_note="The northward (or the grid's second) component, on the same grid",
        ready=True, order=95),
    Analysis(
        "streamfunction", "Streamfunction & velocity potential", "wind",
        "ψ and χ of the wind; the geostrophic streamfunction",
        "The rotational and divergent parts of a wind on the sphere (the input u; v found "
        "in the same file or named), or the geostrophic streamfunction Φ/f of geopotential",
        (Option("source", "From", "segment",
                {"wind": "The wind (ψ and χ)", "geopotential": "Geopotential (ψ = Φ/f)"},
                "wind",
                tip="The wind: the input is its eastward part (u), v is found (or typed "
                    "below); a global regular grid. Geopotential: geopotential or its "
                    "height, any grid"),
         Option("v_name", "Northward wind (v)", "text", default="", suffix="Found",
                when=("source", ("wind",)),
                tip="A variable of the input's file or a dataset's name on the Data page; "
                    "blank: found (v, va, V, vwnd, northward_wind)"),
         Option("winds", "Also the rotational and divergent winds", "check", default=False,
                when=("source", ("wind",))),
         Option("height", "The input is", "segment",
                {"auto": "Find out", "geopotential": "Geopotential (m² s⁻²)",
                 "height": "Height (m)"}, "auto", when=("source", ("geopotential",)),
                tip="Find out: from its units (m: a height, times g)"),
         Option("f_kind", "Coriolis parameter", "segment",
                {"local": "f = 2Ω sin φ", "constant": "One f0"}, "local",
                when=("source", ("geopotential",))),
         Option("f0_lat", "f0 at latitude", "float", default=45.0, minimum=-90, maximum=90,
                suffix="°", when=("f_kind", ("constant",))),
         Option("min_lat", "Leave out within", "float", default=10.0, minimum=0, maximum=60,
                suffix="° of the equator", when=("f_kind", ("local",)),
                tip="Where f is small, Φ/f means little"),
         Option("map_level", "Show the level nearest", "float", default=250.0, minimum=0.01,
                maximum=1100, suffix=" hPa"),
         Option("radius_km", "Sphere radius", "float", default=6371.0, minimum=1,
                maximum=100000, suffix=" km")),
        ready=True, order=100),
    Analysis(
        "mass_streamfunction", "Mass streamfunction", "layers",
        "The meridional overturning: Hadley and Ferrel cells",
        "The zonal-mean mass streamfunction of the northward wind (the input) on pressure "
        "levels",
        (Option("integrate", "Integrate from", "segment",
                {"top": "The top (Ψ = 0 at p = 0)", "bottom": "The lowest level"}, "top",
                tip="From the top, as usual; from the bottom, the difference shows how well "
                    "the column's mass balances"),
         Option("radius_km", "Sphere radius", "float", default=6371.0, minimum=1,
                maximum=100000, suffix=" km")),
        ready=True, order=105),
    Analysis(
        "ep_flux", "Eliassen–Palm flux", "arrow_right",
        "EP flux vectors and their divergence (latitude–pressure)",
        "The Eliassen–Palm flux of the eddies (departures from the zonal mean) of the wind "
        "and temperature on pressure levels: the input u; v, T and ω found or named",
        (Option("form", "Form", "segment",
                {"full": "Primitive equations", "qg": "Quasi-geostrophic"}, "full",
                tip="Primitive equations (Andrews et al. 1987, §3.5): with the shear of the "
                    "zonal-mean wind and [u′ω′]; quasi-geostrophic: −[u′v′] and "
                    "f[v′θ′]/∂θ/∂p"),
         Option("v_name", "Northward wind (v)", "text", default="", suffix="Found",
                tip="A variable of the input's file or a dataset's name on the Data page; "
                    "blank: found (v, va, V, vwnd, northward_wind)"),
         Option("t_name", "Temperature", "text", default="", suffix="Found",
                tip="Blank: found (t, ta, T, air, air_temperature)"),
         Option("w_name", "Vertical velocity ω", "text", default="",
                suffix="Found, or left out", when=("form", ("full",)),
                tip="In Pa s⁻¹. Blank: found (w, wap, omega); without it the [u′ω′] term is "
                    "left out (it is small)"),
         Option("radius_km", "Sphere radius", "float", default=6371.0, minimum=1,
                maximum=100000, suffix=" km")),
        ready=True, order=110),
    Analysis(
        "wave_activity", "Wave-activity fluxes (3-D)", "waves",
        "Plumb and Takaya–Nakamura fluxes and their divergence",
        "Three-dimensional wave-activity fluxes of geopotential (the input) on pressure "
        "levels: Plumb (1985), of stationary waves, or Takaya & Nakamura (2001), of "
        "anomalies on a zonally varying basic flow (u and v found or named)",
        (Option("flux", "Flux", "segment",
                {"tn": "Takaya–Nakamura", "plumb": "Plumb"}, "tn",
                tip="Takaya–Nakamura: of the anomalies from a basic state (the "
                    "climatology), along the basic flow. Plumb: of the departures from "
                    "the zonal mean"),
         Option("of", "Of", "segment",
                {"each": "Each step", "mean": "The mean of the steps"}, "each",
                tip="Takaya–Nakamura: each step's anomaly, or the mean anomaly over the "
                    "steps (a season, a composite). Plumb: each step's waves, or those of "
                    "the time-mean field (stationary waves)"),
         Option("basic", "Basic state", "segment",
                {"monthly": "Monthly climatology", "mean": "Time mean"}, "monthly",
                when=("flux", ("tn",)),
                tip="Of the input itself, over all its steps: each step's anomaly from its "
                    "month's mean, with that month's mean wind as the basic flow"),
         Option("u_name", "Eastward wind (u)", "text", default="", suffix="Found",
                when=("flux", ("tn",)),
                tip="A variable of the input's file or a dataset's name; blank: found (u, "
                    "ua, U, uwnd, eastward_wind)"),
         Option("v_name", "Northward wind (v)", "text", default="", suffix="Found",
                when=("flux", ("tn",)),
                tip="Blank: found (v, va, V, vwnd, northward_wind)"),
         Option("min_u", "Leave out where the basic u is under", "float", default=5.0,
                minimum=-100, maximum=100, suffix=" m/s", when=("flux", ("tn",)),
                tip="The flux is for waves on westerlies; 5 m/s as the usual scripts"),
         Option("min_lat", "Leave out within", "float", default=10.0, minimum=0, maximum=60,
                suffix="° of the equator", tip="ψ′ = Φ′/f means little where f is small"),
         Option("height", "The input is", "segment",
                {"auto": "Find out", "geopotential": "Geopotential (m² s⁻²)",
                 "height": "Height (m)"}, "auto",
                tip="Find out: from its units (m: a height, times g)"),
         Option("scale_height", "Scale height H", "float", default=7000.0, minimum=1000,
                maximum=20000, suffix=" m", tip="z = −H ln(p / 1000 hPa)"),
         Option("map_level", "Show the level nearest", "float", default=250.0, minimum=0.01,
                maximum=1100, suffix=" hPa"),
         Option("level_hpa", "Its pressure, with one level", "float", default=250.0,
                minimum=0.01, maximum=1100, suffix=" hPa",
                tip="For a field with no level axis (and no pressure coordinate)"),
         Option("radius_km", "Sphere radius", "float", default=6371.0, minimum=1,
                maximum=100000, suffix=" km")),
        ready=True, order=115),
)
ANALYSES = tuple(sorted(ANALYSES + MORE, key=lambda a: a.order))

ANALYSES_BY_KEY: Dict[str, Analysis] = {a.key: a for a in ANALYSES}


def defaults(analysis: Analysis) -> Dict[str, object]:
    return {o.key: o.default for o in analysis.options}


# ---------------------------------------------------------------------------
# Topics: the analyses grouped by the question they answer
# ---------------------------------------------------------------------------
@dataclass(frozen=True)
class Topic:
    """A Home tile and a sidebar entry for several analyses: one page with a
    tab for each (analysis keys, in tab order)."""
    key: str
    title: str
    icon: str
    blurb: str                               # the tile's one line
    about: str                               # the page's subtitle
    analyses: Tuple[str, ...]
    order: int = 100

    @property
    def ready(self) -> bool:
        return any(ANALYSES_BY_KEY[k].ready for k in self.analyses)


TOPICS: Tuple[Topic, ...] = (
    Topic("mean_state", "Mean state & variability", "calendar",
          "The usual state, departures from it, and how much it varies.",
          "Climatologies, anomalies and statistics at each grid point, with a test of "
          "how sure they are (bootstrapping).",
          ("climatology", "anomalies", "statistics", "bootstrap"), 10),
    Topic("time_spectral", "Time series & spectral analysis", "clock",
          "Regional means through time, trends, filters and spectra.",
          "Along the time axis, of a regional mean or of every grid point: series, "
          "trends, filters and the spectrum.",
          ("timeseries", "trends", "filtering", "spectral"), 20),
    Topic("modes", "Modes of variability", "modes",
          "The main patterns of variability (EOFs) and their time series.",
          "The main spatial patterns of a field and their principal components.",
          ("eof",), 30),
    Topic("relations", "Correlation & regression", "scatter",
          "How a field goes with an index: a region's mean, a mode, a PC.",
          "A field against a time series (a region's mean, a mode's index or a PC from "
          "an EOF result): correlation and regression maps, with their significance.",
          ("correlation", "regression"), 40),
    Topic("regrid", "Regridding & interpolation", "grid",
          "Put data on another grid, or interpolate it to points or levels.",
          "Put a field on another grid (bilinear, conservative, nearest), or "
          "interpolate it.",
          ("remap", "vertical"), 50),
    Topic("derivatives", "Gradients, divergence & vorticity", "wind",
          "Spatial derivatives: gradients, divergence, vorticity.",
          "Horizontal derivatives on the sphere, with the grid spacing in metres changing "
          "with latitude, on regular, curvilinear and unstructured grids.",
          ("gradient", "kinematics"), 60),
    Topic("circulation", "Circulation & wave fluxes", "waves",
          "Streamfunctions, the overturning, and the fluxes of wave activity.",
          "The streamfunction and velocity potential, the mass streamfunction, the "
          "Eliassen–Palm flux and the Plumb and Takaya–Nakamura wave-activity fluxes, with "
          "their divergences.",
          ("streamfunction", "mass_streamfunction", "ep_flux", "wave_activity"), 70),
)
TOPICS_BY_KEY: Dict[str, Topic] = {t.key: t for t in TOPICS}
#: The topic each analysis is in.
TOPIC_OF: Dict[str, Topic] = {a: t for t in TOPICS for a in t.analyses}
