"""
runs.py

What Run does on each analysis page that has its calculation (catalog
`ready`): the input as the analysis sees it (Session.subset), the
calculation (compute/), and the Result. No Qt: it runs on a worker thread.
"""
from __future__ import annotations

import dataclasses
from typing import Any, Callable, Dict, Optional

from esdtools.tools.analysis.compute.progress import QUIET, read_values
from esdtools.tools.analysis.session_core import Input, Result
from esdtools.tools.analysis.session_core import SessionCore as Session


def run_eof(session: Session, item: Input, options: Dict[str, Any], name: str,
            settings: Dict[str, Any], whole_item: Optional[Input] = None,
            progress=QUIET) -> Result:
    """EOFs of the dataset over its domain; with "global_regression", the
    whole field too (`whole_item`: the dataset over its whole grid)."""
    from esdtools.tools.analysis.compute import eof as E
    var = session.var_info(item)
    if var is None:
        raise ValueError(f"{item.name}: no file or no variable")
    if not var.time_dim:
        raise ValueError(f"{var.name} has no time axis: an EOF needs one")
    da = session.subset(item)
    units = str(da.attrs.get("units", var.units or "")) if hasattr(da, "attrs") else var.units
    opts = E.EOFOptions.from_dict(options)
    whole = None
    if opts.global_regression:
        whole_item = whole_item or item
        whole = session.subset(dataclasses.replace(whole_item, region=None,
                                                   region_name="Whole domain"))
    progress.set(0.0, "Opening the data")
    ds, res = E.run(da, var.time_dim, opts, whole=whole, progress=progress,
                    lat_name=var.lat_name or "", lon_name=var.lon_name or "", units=units,
                    name=f"{var.long_name or var.name} ({item.region_name})",
                    source=item.path)
    progress.set(1.0, "Done")
    return Result(name=name, analysis="eof", source=item.name, settings=settings, data=ds,
                  summary=res.summary(), main="eof", arrays=res)


def predictor_series(session: Session, item: Input, second: Dict[str, Any], pc_mode: int,
                     progress=QUIET):
    """The predictor of a regression: (values, times or None, name, units).

    `second["source"]`: "__box__" (the input field's area mean over the box
    `second["box"]`), a dataset's name (its area mean, when it is a field), or
    "result:<name>" (an EOF result's PC `pc_mode`, or a result's series)."""
    import numpy as np
    source = (second or {}).get("source") or "__box__"
    if source.startswith("result:"):
        name = source[len("result:"):]
        res = next((r for r in session.results if r.name == name), None)
        if res is None or res.data is None:
            raise ValueError(f"no result called {name}")
        data = res.data
        if "pc" in getattr(data, "variables", {}) or "pc" in getattr(data, "data_vars", {}):
            pc = data["pc"]
            n = pc.sizes["mode"] if hasattr(pc, "sizes") else pc.shape[0]
            if not 1 <= pc_mode <= n:
                raise ValueError(f"{name} has {n} modes: there's no PC{pc_mode}")
            series = pc.isel({"mode": pc_mode - 1})
            tdim = [d for d in series.dims][0]
            times = np.asarray(series[tdim].values) if tdim in series.coords else None
            return (np.asarray(series.values, dtype=float), times, f"PC{pc_mode} of {name}",
                    "1")
        # Any other result: its main variable, as a series (its area mean when
        # it is a field), as a dataset would be.
        where = session.find(source)
        if where is None:
            raise ValueError(f"{name} has no time series to use")
        label = f"{name}"
    elif source == "__box__":
        box = (second or {}).get("box")
        if not box:
            raise ValueError("choose the region whose mean is the predictor")
        where = with_domain(item, box, (second or {}).get("name") or "the box")
        label = f"the {item.variable} mean over {where.region_name}"
    else:
        where = session.find(source)
        if where is None:
            raise ValueError(f"no dataset called {source}")
        label = f"{where.name} ({where.variable})"
    var = session.var_info(where)
    if var is None or not var.time_dim:
        raise ValueError(f"{label} has no time axis")
    da = session.subset(where)
    space = [d for d in da.dims if d != var.time_dim]
    vals = read_values(da, var.time_dim, space, progress, "the predictor")
    if space:
        w = None
        if var.lat_name and var.lat_name in da.coords:
            from esdtools.tools.analysis.compute.eof import on_space
            c = da[var.lat_name]
            if set(c.dims) <= set(space):
                from esdtools.core.preprocess import lat_area_weights
                w = lat_area_weights(on_space(c.values, c.dims, space, vals.shape[1:]))
        w = np.ones(vals.shape[1:]) if w is None else w
        flat = vals.reshape(vals.shape[0], -1)
        ww = np.broadcast_to(w.reshape(-1), flat.shape)
        ok = np.isfinite(flat)
        with np.errstate(invalid="ignore", divide="ignore"):
            series = np.where(ok, flat * ww, 0.0).sum(axis=1) / np.where(ok, ww, 0.0).sum(axis=1)
    else:
        series = vals.reshape(-1)
    times = np.asarray(da[var.time_dim].values) if var.time_dim in da.coords else None
    units = str(da.attrs.get("units", var.units or "")) if hasattr(da, "attrs") else var.units
    return series, times, label, units


def run_regression(session: Session, item: Input, options: Dict[str, Any], name: str,
                   settings: Dict[str, Any], whole_item: Optional[Input] = None,
                   progress=QUIET) -> Result:
    """The dataset (over its region) regressed on the predictor (the second card)."""
    from esdtools.tools.analysis.compute import regression as R
    var = session.var_info(item)
    if var is None:
        raise ValueError(f"{item.name}: no file or no variable")
    if not var.time_dim:
        raise ValueError(f"{var.name} has no time axis: a regression on a series needs one")
    opts = R.RegressionOptions.from_dict(options)
    progress.set(0.0, "The predictor")
    x, xt, xname, xunits = predictor_series(session, whole_item or item,
                                            settings.get("second") or {}, opts.pc_mode,
                                            progress.part(0.0, 0.25))
    da = session.subset(item)
    units = str(da.attrs.get("units", var.units or "")) if hasattr(da, "attrs") else var.units
    ds, res = R.run(da, var.time_dim, x, xt, opts, lat_name=var.lat_name or "",
                    lon_name=var.lon_name or "", units=units, x_name=xname, x_units=xunits,
                    name=f"{var.long_name or var.name} ({item.region_name})", source=item.path,
                    progress=progress.part(0.25, 1.0))
    progress.set(1.0, "Done")
    return Result(name=name, analysis="regression", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main="regression", arrays=res)


# ---------------------------------------------------------------------------
# Mean state & variability
# ---------------------------------------------------------------------------
def _field(session: Session, item: Input, need_time: bool = True):
    """(DataArray, VarInfo, units, label) of the dataset as the analyses see it."""
    var = session.var_info(item)
    if var is None:
        raise ValueError(f"{item.name}: no file or no variable")
    if need_time and not var.time_dim:
        raise ValueError(f"{var.name} has no time axis")
    da = session.subset(item)
    units = str(da.attrs.get("units", var.units or "")) if hasattr(da, "attrs") else var.units
    label = f"{var.long_name or var.name} ({item.region_name})"
    return da, var, units, label


def _space_names(var):
    """(x_dim, y_dim): the longitude and latitude axes."""
    return var.x_dim or "", var.y_dim or ""


def run_climatology(session: Session, item: Input, options: Dict[str, Any], name: str,
                    settings: Dict[str, Any], whole_item: Optional[Input] = None,
                    progress=QUIET) -> Result:
    from esdtools.tools.analysis.compute import meanstate as M
    da, var, units, label = _field(session, item)
    opts = M.ClimatologyOptions.from_dict(options)
    ds, res = M.run_climatology(da, var.time_dim, opts, var_name=var.name,
                                lat_name=var.lat_name or "", lon_name=var.lon_name or "",
                                units=units, label=label, source=item.path,
                                progress=progress)
    return Result(name=name, analysis="climatology", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=var.name, arrays=res)


def run_anomalies(session: Session, item: Input, options: Dict[str, Any], name: str,
                  settings: Dict[str, Any], whole_item: Optional[Input] = None,
                  progress=QUIET) -> Result:
    from esdtools.tools.analysis.compute import meanstate as M
    da, var, units, label = _field(session, item)
    opts = M.AnomalyOptions.from_dict(options)
    x_dim, y_dim = _space_names(var)
    ds, res = M.run_anomalies(da, var.time_dim, opts, var_name=var.name,
                              lat_name=var.lat_name or "", lon_name=var.lon_name or "",
                              x_dim=x_dim, y_dim=y_dim, units=units, label=label,
                              source=item.path, progress=progress)
    return Result(name=name, analysis="anomalies", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=f"{var.name}_anomaly", arrays=res)


def run_statistics(session: Session, item: Input, options: Dict[str, Any], name: str,
                   settings: Dict[str, Any], whole_item: Optional[Input] = None,
                   progress=QUIET) -> Result:
    from esdtools.tools.analysis.compute import meanstate as M
    da, var, units, label = _field(session, item, need_time=False)
    opts = M.StatisticsOptions.from_dict(options)
    second = None
    if opts.stat == "cov":
        source = (settings.get("second") or {}).get("source") or ""
        other = session.find(source) if source and not source.startswith(("__", "result:")) \
            else None
        if other is None:
            raise ValueError("the covariance needs a second dataset on the same grid (the "
                             "second card)")
        ovar = session.var_info(other)
        oda = session.subset(other)
        from esdtools.tools.analysis.compute.meanstate import _read
        second = _read(oda, ovar.time_dim, progress.part(0.0, 0.2), "the second input")
    x_dim, y_dim = _space_names(var)
    ds, res = M.run_statistics(da, var.time_dim or "", opts, var_name=var.name,
                               lat_name=var.lat_name or "", lon_name=var.lon_name or "",
                               x_dim=x_dim, y_dim=y_dim, units=units, label=label,
                               source=item.path, second=second, progress=progress)
    return Result(name=name, analysis="statistics", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=f"{var.name}_{opts.stat}", arrays=res)


def run_bootstrap(session: Session, item: Input, options: Dict[str, Any], name: str,
                  settings: Dict[str, Any], whole_item: Optional[Input] = None,
                  progress=QUIET) -> Result:
    from esdtools.tools.analysis.compute import bootstrap as B
    da, var, units, label = _field(session, item)
    opts = B.BootstrapOptions.from_dict(options)
    x = xt = None
    xname = xunits = ""
    if opts.statistic in B.WITH_SERIES:
        progress.set(0.0, "The predictor")
        x, xt, xname, xunits = predictor_series(session, whole_item or item,
                                                settings.get("second") or {}, 1,
                                                progress.part(0.0, 0.2))
    second = None
    if opts.statistic == "difference":
        # A field on the same grid (point by point), else a series (its mean).
        progress.set(0.0, "The second input")
        card = settings.get("second") or {}
        other = _second_field(session, whole_item or item, card, da, var)
        if other is not None:
            second = (other[0], other[2])
        else:
            s, _st, sname, _su = predictor_series(session, whole_item or item, card, 1,
                                                  progress.part(0.0, 0.2))
            second = (s, sname)
    ds, res = B.run(da, var.time_dim, opts, var_name=var.name, lat_name=var.lat_name or "",
                    lon_name=var.lon_name or "", units=units, label=label, source=item.path,
                    x_values=x, x_times=xt, x_name=xname, x_units=xunits,
                    progress=progress.part(0.2 if x is not None or second is not None
                                           else 0.0, 1.0), second=second)
    return Result(name=name, analysis="bootstrap", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=f"{var.name}_{opts.statistic}",
                  arrays=res)


def _second_field(session: Session, item: Input, second: Dict[str, Any], da, var):
    """The second card's dataset (or result) as a field on the input's grid,
    or None when it isn't one (then its area mean is the index)."""
    import numpy as np
    source = (second or {}).get("source") or "__box__"
    if source == "__box__":
        return None
    if source.startswith("result:"):
        name = source[len("result:"):]
        res = next((r for r in session.results if r.name == name), None)
        if res is not None and res.data is not None and \
                ("pc" in getattr(res.data, "variables", {})
                 or "pc" in getattr(res.data, "data_vars", {})):
            return None                       # an EOF result: its PC
    other = session.find(source)
    if other is None:
        raise ValueError(f"no dataset or result called {source}")
    if item.region is not None and other.region is None:
        other = with_domain(other, item.region, item.region_name)
    ovar = session.var_info(other)
    if ovar is None or not ovar.time_dim:
        return None
    oda = session.subset(other)
    space = [d for d in da.dims if d != var.time_dim]
    ospace = [d for d in oda.dims if d != ovar.time_dim]
    shape = tuple(int(da.sizes[d]) for d in space)
    oshape = tuple(int(oda.sizes[d]) for d in ospace)
    if not space or shape != oshape:
        return None
    vals = read_values(oda, ovar.time_dim, ospace, QUIET, "the second field")
    times = np.asarray(oda[ovar.time_dim].values) if ovar.time_dim in oda.coords else None
    label = other.name if not other.name.startswith("Result: ") else other.name[8:]
    return vals, times, f"{label} ({other.variable})"


def run_correlation(session: Session, item: Input, options: Dict[str, Any], name: str,
                    settings: Dict[str, Any], whole_item: Optional[Input] = None,
                    progress=QUIET) -> Result:
    """The dataset correlated, point by point, with an index (a box's mean, a
    dataset's or result's area mean, a PC) or with a second field on its grid."""
    from esdtools.tools.analysis.compute import correlation as Cr
    da, var, units, label = _field(session, item)
    opts = Cr.CorrelationOptions.from_dict(options)
    second = settings.get("second") or {}
    progress.set(0.0, "The second input")
    other = _second_field(session, whole_item or item, second, da, var)
    xu = ""
    if other is not None:
        x, xt, xname = other
    else:
        x, xt, xname, xu = predictor_series(session, whole_item or item, second,
                                            opts.pc_mode, progress.part(0.0, 0.2))
    ds, res, raw = Cr.run(da, var.time_dim, x, xt, opts, lat_name=var.lat_name or "",
                          lon_name=var.lon_name or "", x_name=xname, name=label,
                          source=item.path, progress=progress.part(0.2, 1.0), x_units=xu)
    return Result(name=name, analysis="correlation", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main="correlation", arrays=res)


def run_timeseries(session: Session, item: Input, options: Dict[str, Any], name: str,
                   settings: Dict[str, Any], whole_item: Optional[Input] = None,
                   progress=QUIET) -> Result:
    from esdtools.tools.analysis.compute import timeseries as TS
    da, var, units, label = _field(session, item)
    opts = TS.SeriesOptions.from_dict(options)
    ds, res = TS.run_series(da, var.time_dim, opts, var_name=var.name,
                            lat_name=var.lat_name or "", lon_name=var.lon_name or "",
                            units=units, label=label, source=item.path, progress=progress)
    return Result(name=name, analysis="timeseries", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=f"{var.name}_mean", arrays=res)


def run_trends(session: Session, item: Input, options: Dict[str, Any], name: str,
               settings: Dict[str, Any], whole_item: Optional[Input] = None,
               progress=QUIET) -> Result:
    from esdtools.tools.analysis.compute import timeseries as TS
    da, var, units, label = _field(session, item)
    opts = TS.TrendOptions.from_dict(options)
    ds, res, main = TS.run_trends(da, var.time_dim, opts, var_name=var.name,
                                  lat_name=var.lat_name or "", lon_name=var.lon_name or "",
                                  units=units, label=label, source=item.path,
                                  progress=progress)
    return Result(name=name, analysis="trends", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=main, arrays=res)


def run_filtering(session: Session, item: Input, options: Dict[str, Any], name: str,
                  settings: Dict[str, Any], whole_item: Optional[Input] = None,
                  progress=QUIET) -> Result:
    """The dataset (or its area mean) low-, high-, band-pass or band-stop filtered."""
    from esdtools.tools.analysis.compute import filtering as Fl
    da, var, units, label = _field(session, item)
    opts = Fl.FilterOptions.from_dict(options)
    ds, res = Fl.run(da, var.time_dim, opts, var_name=var.name, lat_name=var.lat_name or "",
                     lon_name=var.lon_name or "", units=units, label=label, source=item.path,
                     progress=progress)
    main = next(iter(ds.data_vars)) if hasattr(ds, "data_vars") else f"{var.name}_{opts.kind}"
    return Result(name=name, analysis="filtering", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=main, arrays=res)


def run_spectral(session: Session, item: Input, options: Dict[str, Any], name: str,
                 settings: Dict[str, Any], whole_item: Optional[Input] = None,
                 progress=QUIET) -> Result:
    """The spectrum of the dataset's area mean (or every point), a wavelet
    transform, or the cross-spectrum with the second input."""
    from esdtools.tools.analysis.compute import spectral as Sp
    da, var, units, label = _field(session, item)
    opts = Sp.SpectralOptions.from_dict(options)
    other, other_name = None, ""
    if opts.method == "cross":
        progress.set(0.0, "The second input")
        x, xt, other_name, _xu = predictor_series(session, whole_item or item,
                                                  settings.get("second") or {},
                                                  opts.pc_mode, progress.part(0.0, 0.1))
        other = (x, xt)
    ds, res = Sp.run(da, var.time_dim, opts, other=other, other_name=other_name,
                     var_name=var.name, lat_name=var.lat_name or "",
                     lon_name=var.lon_name or "", units=units, label=label, source=item.path,
                     progress=progress.part(0.1 if other is not None else 0.0, 1.0))
    main = {"wavelet": "power", "cross": "coherence", "sph": "power",
            "wk": "ratio_sym"}.get(opts.method, "psd")
    if opts.of == "field" and opts.method in ("fft", "welch", "mtm") and \
            "band_fraction" in getattr(ds, "variables", {}):
        main = "band_fraction"
    return Result(name=name, analysis="spectral", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=main, arrays=res)


def run_gradient(session: Session, item: Input, options: Dict[str, Any], name: str,
                 settings: Dict[str, Any], whole_item: Optional[Input] = None,
                 progress=QUIET) -> Result:
    """Gradient, ∂/∂x, ∂/∂y or Laplacian of the dataset (over its region)."""
    from esdtools.tools.analysis.compute import derivatives as Dv
    da, var, units, label = _field(session, item, need_time=False)
    opts = Dv.DerivOptions.from_dict(options)
    ds, res = Dv.run_scalar(da, var.time_dim or None, opts, var_name=var.name,
                            lat_name=var.lat_name or "", lon_name=var.lon_name or "",
                            units=units, label=label, source=item.path, progress=progress)
    main = next((k for k in ds.data_vars if k.endswith("_grad_mag")),
                next(iter(ds.data_vars)))
    return Result(name=name, analysis="gradient", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=main, arrays=res)


def run_kinematics(session: Session, item: Input, options: Dict[str, Any], name: str,
                   settings: Dict[str, Any], whole_item: Optional[Input] = None,
                   progress=QUIET) -> Result:
    """Divergence and vorticity of (the input, the second input) as (u, v)."""
    import numpy as np
    from esdtools.tools.analysis.compute import derivatives as Dv
    from esdtools.tools.analysis.compute.regression import align
    da, var, units, label = _field(session, item, need_time=False)
    opts = Dv.DerivOptions.from_dict(options)
    source = (settings.get("second") or {}).get("source")
    if not isinstance(source, str) or source == "__box__":
        raise ValueError("choose the northward component (v) as the second input")
    other = session.find(source)
    if other is None:
        raise ValueError(f"no dataset or result called {source}")
    if item.region is not None and other.region is None:
        other = with_domain(other, item.region, item.region_name)
    ovar = session.var_info(other)
    if ovar is None:
        raise ValueError(f"{other.name}: no file or no variable")
    oda = session.subset(other)
    space = [d for d in da.dims if d != var.time_dim]
    ospace = [d for d in oda.dims if d != ovar.time_dim]
    if [int(da.sizes[d]) for d in space] != [int(oda.sizes[d]) for d in ospace]:
        raise ValueError(f"{other.name} isn't on the same grid as {item.name}")
    progress.set(0.0, "The northward component")
    if var.time_dim and var.time_dim in da.dims:
        if not (ovar.time_dim and ovar.time_dim in oda.dims):
            raise ValueError(f"{other.name} has no time axis")
        v = read_values(oda, ovar.time_dim, ospace, progress.part(0.0, 0.2), "v")
        ft = np.asarray(da[var.time_dim].values) if var.time_dim in da.coords else None
        vt = np.asarray(oda[ovar.time_dim].values) if ovar.time_dim in oda.coords else None
        fi, vi, how = align(ft, vt)
        if len(fi) != int(da.sizes[var.time_dim]):
            da = da.isel({var.time_dim: np.asarray(fi)})
        v = v[np.asarray(vi)]
    else:
        v = np.asarray(oda.transpose(*ospace).values, dtype=float)[None]
    uname = item.variable if not item.name.startswith("Result: ") else item.name[8:]
    vname = other.variable
    ds, res = Dv.run_vector(da, v, var.time_dim or None, opts, u_name=uname, v_name=vname,
                            lat_name=var.lat_name or "", lon_name=var.lon_name or "",
                            units=units, source=item.path, progress=progress.part(0.2, 1.0))
    return Result(name=name, analysis="kinematics", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main="vorticity", arrays=res)


# ---------------------------------------------------------------------------
# Regridding
# ---------------------------------------------------------------------------
def target_grid(session: Session, second: Dict[str, Any]):
    """(Grid, name) of the second card's dataset or result: the grid to
    regrid onto."""
    from esdtools.tools.analysis.compute import regrid as Rg
    source = (second or {}).get("source")
    if not isinstance(source, str) or source == "__box__":
        raise ValueError("choose the dataset whose grid to regrid onto (Target grid)")
    other = session.find(source)
    if other is None:
        raise ValueError(f"no dataset or result called {source}")
    ovar = session.var_info(other)
    if ovar is None:
        raise ValueError(f"{other.name}: no file or no variable")
    oda = session.subset(other)
    grid = Rg.grid_of(oda, ovar.time_dim or None, ovar.lat_name or "", ovar.lon_name or "")
    label = other.name if not other.name.startswith("Result: ") else other.name[8:]
    return grid, f"the grid of {label}"


def run_remap(session: Session, item: Input, options: Dict[str, Any], name: str,
              settings: Dict[str, Any], whole_item: Optional[Input] = None,
              progress=QUIET) -> Result:
    """The dataset (over its region) on a regular grid or another dataset's."""
    from esdtools.tools.analysis.compute import regrid as Rg
    da, var, units, label = _field(session, item, need_time=False)
    opts = Rg.RegridOptions.from_dict(options)
    target, target_name = None, ""
    if opts.target == "file":
        progress.set(0.0, "The target grid")
        target, target_name = target_grid(session, settings.get("second") or {})
    ds, res, _backend = Rg.run(da, var.time_dim or None, opts, target, var_name=var.name,
                               lat_name=var.lat_name or "", lon_name=var.lon_name or "",
                               units=units, label=label, source=item.path,
                               target_name=target_name, progress=progress)
    return Result(name=name, analysis="remap", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=var.name, arrays=res)


# ---------------------------------------------------------------------------
# Vertical interpolation (compute/vertical.py, borrowed from GeoCAT-comp:
# https://github.com/NCAR/geocat-comp/blob/main/geocat/comp/interpolation.py#L520)
# ---------------------------------------------------------------------------
def _aux_field(session: Session, item: Input, name: str, da, var):
    """Variable `name` of the input's file over the same steps and region, as
    numpy (steps × the field's columns), in its own units; with its units."""
    import numpy as np
    info = session.info(item)
    if info is None or name not in info.variables:
        raise ValueError(f"{name} isn't a field of {item.name} that can be read")
    plain = dataclasses.replace(item, unit_to="", unit_from="", variables=[])
    aux = session.subset(plain, variable=name)
    avar = info.variables[name]
    space = [d for d in da.dims if d not in (var.time_dim, var.level_dim)]
    if not set(aux.dims) - {avar.time_dim} <= set(space):
        raise ValueError(f"{name} isn't on the same grid as {var.name}")
    nt = int(da.sizes[var.time_dim]) if var.time_dim in da.dims else 1
    order = ([avar.time_dim] if avar.time_dim in aux.dims else []) + \
        [d for d in space if d in aux.dims]
    vals = np.asarray(aux.transpose(*order).values, dtype=float)
    if avar.time_dim not in aux.dims:
        vals = vals[None]
    if vals.shape[0] not in (1, nt):
        raise ValueError(f"{name} has {vals.shape[0]} steps, {var.name} {nt}")
    # Broadcast over the field's spatial dimensions it doesn't have.
    full = [int(da.sizes[d]) for d in space]
    have = [d for d in space if d in aux.dims]
    shape = [vals.shape[0]] + [int(da.sizes[d]) if d in have else 1 for d in space]
    vals = np.broadcast_to(vals.reshape(shape), (nt, *full))
    units = str(getattr(aux, "attrs", {}).get("units", avar.units or ""))
    return vals.reshape(nt, -1), units


def _first_found(info, names) -> str:
    return next((n for n in names if n and n in info.variables), "")


def run_vertical(session: Session, item: Input, options: Dict[str, Any], name: str,
                 settings: Dict[str, Any], whole_item: Optional[Input] = None,
                 progress=QUIET) -> Result:
    """The dataset (every level, over its region) on pressure levels or on
    another dataset's levels."""
    import numpy as np
    from esdtools.tools.analysis.compute import vertical as V
    opts = V.VerticalOptions.from_dict(options)
    every = dataclasses.replace(item, level_index=None)
    var = session.var_info(every)
    if var is None:
        raise ValueError(f"{item.name}: no file or no variable")
    if not var.level_dim:
        raise ValueError(f"{var.name} has no levels to interpolate")
    da, var, units, label = _field(session, every, need_time=False)
    info = session.info(every)
    progress.set(0.0, "The levels")
    levels = V.detect_levels(info.dataset, var.level_dim, opts.source, opts.ps_name,
                             opts.a_name, opts.b_name, opts.p0 or None)
    ps = None
    if levels.kind == "hybrid":
        raw, ps_units = _aux_field(session, every, levels.ps_name, da, var)
        ps, how = V.ps_in_pa(raw, ps_units, levels.ps_log)
    elif opts.ps_name:
        raw, ps_units = _aux_field(session, every, opts.ps_name, da, var)
        ps, how = V.ps_in_pa(raw, ps_units)
    target, target_name = None, ""
    if opts.target == "file":
        source = (settings.get("second") or {}).get("source")
        if not isinstance(source, str) or source == "__box__":
            raise ValueError("choose the dataset whose levels to interpolate onto "
                             "(Target levels)")
        other = session.find(source)
        ovar = session.var_info(other) if other is not None else None
        if ovar is None or not ovar.level_dim:
            raise ValueError(f"{source} has no levels")
        target = V.detect_levels(session.info(other).dataset, ovar.level_dim)
        label2 = other.name if not other.name.startswith("Result: ") else other.name[8:]
        target_name = f"the levels of {label2} ({target.describe()})"
    phi = t_bot = None
    if opts.extrapolate:
        variable = opts.variable if opts.variable != "auto" else V.guess_variable(
            var.name, var.standard_name or "", units)
        if variable in ("temperature", "geopotential"):
            phis_name = opts.phis_name or _first_found(info, ("PHIS", "phis", "orog", "zs",
                                                              "z_sfc", "PHIS_sfc"))
            if phis_name:
                raw, u = _aux_field(session, every, phis_name, da, var)
                # Orography (m) to geopotential (J/kg).
                phi = raw * V.G if u.strip().lower() in ("m", "metre", "meter", "metres",
                                                          "meters") else raw
        if variable == "geopotential":
            tname = opts.t_bot_name or _first_found(info, ("T", "ta", "t", "temp"))
            tvar = info.variables.get(tname) if tname else None
            if tvar is not None and not tvar.level_dim:
                # A temperature without levels (TS, as NCL's vinth2p_ecmwf example).
                t_bot, _u = _aux_field(session, every, tname, da, var)
            elif tvar is not None:
                tda = session.subset(dataclasses.replace(every, unit_to="", unit_from="",
                                                         variables=[]), variable=tname)
                space = [d for d in da.dims if d not in (var.time_dim, var.level_dim)]
                order = ([tvar.time_dim] if tvar.time_dim in tda.dims else []) + \
                    [tvar.level_dim] + space
                tv = np.asarray(tda.transpose(*order).values, dtype=float)
                if tvar.time_dim not in tda.dims:
                    tv = tv[None]
                tv = tv.reshape(tv.shape[0], tv.shape[1], -1)
                p = V.level_pressure(levels, ps)
                p3 = p if p.ndim == 3 else np.broadcast_to(p[None, :, None], tv.shape)
                sfc = np.argmax(np.where(np.isfinite(p3), p3, -np.inf), axis=1)
                t_bot = np.take_along_axis(tv, sfc[:, None, :], axis=1)[:, 0]
    ds, res = V.run(da, var.time_dim, var.level_dim, levels, opts, ps=ps, target=target,
                    t_bot=t_bot, phi_sfc=phi, var_name=var.name, lat_name=var.lat_name or "",
                    lon_name=var.lon_name or "", units=units, label=label,
                    standard_name=var.standard_name or "", source=item.path,
                    target_name=target_name, progress=progress.part(0.05, 1.0))
    return Result(name=name, analysis="vertical", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=var.name, arrays=res)


# ---------------------------------------------------------------------------
# Circulation and wave fluxes (compute/dynamics.py)
# ---------------------------------------------------------------------------
#: The usual names of the fields the circulation analyses use, and their CF
#: standard names: the first found in the input's file, else among the
#: datasets on the Data page.
FIELD_NAMES = {
    "u": (("u", "ua", "U", "uwnd", "UGRD", "u_wind", "uas", "var131"),
          ("eastward_wind",)),
    "v": (("v", "va", "V", "vwnd", "VGRD", "v_wind", "vas", "var132"),
          ("northward_wind",)),
    "t": (("t", "ta", "T", "air", "temp", "TMP", "temperature", "var130"),
          ("air_temperature",)),
    "w": (("w", "wap", "omega", "OMEGA", "W", "var135"),
          ("lagrangian_tendency_of_air_pressure",)),
}
FIELD_TEXT = {"u": "the eastward wind (u)", "v": "the northward wind (v)",
              "t": "the temperature", "w": "the vertical velocity (ω)"}


def _roles(var, da, what: str):
    """The field's dimensions as (time, level, latitude, longitude) names (""
    for one it hasn't); a regular latitude–longitude grid is needed."""
    if var.grid != "regular" or not var.x_dim or not var.y_dim or var.x_dim == var.y_dim:
        raise ValueError(f"{what} isn't on a regular latitude–longitude grid: regrid it "
                         "first (Regridding & interpolation)")
    t = var.time_dim if var.time_dim and var.time_dim in da.dims else ""
    z = var.level_dim if var.level_dim and var.level_dim in da.dims else ""
    other = [d for d in da.dims if d not in (t, z, var.y_dim, var.x_dim)]
    if other:
        raise ValueError(f"{what} has other dimensions too ({', '.join(other)})")
    return t, z, var.y_dim, var.x_dim


def _read_roles(da, roles, progress, what):
    """Values as (time, [level,] lat, lon): a time axis of one when there's none."""
    import numpy as np
    t, z, y, x = roles
    space = [d for d in (z, y, x) if d]
    if t:
        return read_values(da, t, space, progress, what)
    return np.asarray(da.transpose(*space).values, dtype=float)[None]


def _grid_of(da, var, roles, level_hpa: float = 0.0):
    """compute/dynamics.Grid of the main field (its coordinates and pressures)."""
    import numpy as np
    from esdtools.tools.analysis.compute import dynamics as Dy
    t, z, y, x = roles
    lat = np.asarray(da[var.lat_name or y].values, dtype=float)
    lon = np.asarray(da[var.lon_name or x].values, dtype=float)
    grid = Dy.Grid(lat=lat, lon=lon, lat_dim=y, lon_dim=x,
                   lat_attrs=dict(da[var.lat_name or y].attrs),
                   lon_attrs=dict(da[var.lon_name or x].attrs))
    if t and t in da.coords:
        grid.time_dim = t
        grid.times = (np.asarray(da[t].values),
                      {k: v for k, v in dict(da[t].attrs).items() if k != "bounds"})
    elif t:
        grid.time_dim = t
        grid.times = (np.arange(int(da.sizes[t])), {})
    if z:
        grid.lev_dim = z
        if z in da.coords:
            c = da[z]
            grid.lev = (np.asarray(c.values), dict(c.attrs))
            grid.p = Dy.pressure_pa(c.values, str(c.attrs.get("units", "")))
        else:
            raise ValueError(f"the levels ({z}) have no values: pressure levels are needed")
    else:
        # One level: its pressure from a scalar coordinate, else the option.
        p = None
        for cname in getattr(da, "coords", {}):
            c = da[cname]
            if c.ndim == 0 and str(c.attrs.get("units", "")).lower() in (
                    "pa", "hpa", "mb", "mbar", "millibar") :
                p = float(Dy.pressure_pa(np.atleast_1d(c.values),
                                         str(c.attrs.get("units", "")))[0])
        grid.p = np.array([p if p is not None else level_hpa * 100.0])
    return grid


def _find_field(session: Session, item: Input, key: str, given: str):
    """A companion field: (DataArray, VarInfo, where) by the name typed (a
    variable of the input's file, or a dataset's name on the Data page), or
    found by its usual names (blank)."""
    info = session.info(item)
    names, standard = FIELD_NAMES[key]
    plain = dataclasses.replace(item, unit_to="", unit_from="", variables=[])

    def from_file(name):
        return session.subset(plain, variable=name), info.variables[name], \
            f"{name} in the same file"

    def from_dataset(other):
        other = dataclasses.replace(other, level_index=item.level_index)
        if item.region is not None and other.region is None:
            other = with_domain(other, item.region, item.region_name)
        return session.subset(other), session.var_info(other), other.name

    if given:
        if info is not None and given in info.variables:
            return from_file(given)
        other = session.find(given)
        if other is None:
            other = next((i for i in session.ready_inputs() if i.variable == given
                          and i is not item), None)
        if other is None or session.var_info(other) is None:
            raise ValueError(f"{given}: not a variable of {item.name}'s file nor a dataset "
                             "on the Data page")
        return from_dataset(other)
    if info is not None:
        for name in names:
            if name in info.variables and name != item.variable:
                return from_file(name)
        for name, vi in info.variables.items():
            if name != item.variable and (vi.standard_name or "") in standard:
                return from_file(name)
    for other in session.ready_inputs():
        if other is item or other.path == item.path and other.variable == item.variable:
            continue
        vi = session.var_info(other)
        if vi is not None and (other.variable in names or (vi.standard_name or "") in standard):
            return from_dataset(other)
    return None


def _companion(session: Session, item: Input, key: str, given: str, da, var, roles,
               grid, progress, required: bool = True):
    """A companion field's values on the main field's steps and grid
    ((time, [level,] lat, lon), in the main field's order of latitudes), or
    None when it isn't there and isn't required."""
    import numpy as np
    from esdtools.tools.analysis.compute.regression import align
    found = _find_field(session, item, key, given)
    if found is None:
        if required:
            raise ValueError(f"{FIELD_TEXT[key]} wasn't found: type its variable (or its "
                             "dataset's name) under Options")
        return None, ""
    cda, cvar, where = found
    croles = _roles(cvar, cda, where)
    if bool(croles[1]) != bool(roles[1]):
        raise ValueError(f"{FIELD_TEXT[key]} ({where}) and {item.variable} don't both have "
                         "levels")
    sizes = [int(da.sizes[d]) for d in roles[1:] if d]
    csizes = [int(cda.sizes[d]) for d in croles[1:] if d]
    if sizes != csizes:
        raise ValueError(f"{FIELD_TEXT[key]} ({where}) isn't on the same grid as "
                         f"{item.variable} ({' × '.join(map(str, csizes))} against "
                         f"{' × '.join(map(str, sizes))})")
    vals = _read_roles(cda, croles, progress, FIELD_TEXT[key])
    # The same order of latitudes and levels as the main field.
    clat = np.asarray(cda[cvar.lat_name or croles[2]].values, dtype=float)
    if clat.size > 1 and (clat[0] > clat[-1]) != (grid.lat[0] > grid.lat[-1]):
        vals = vals[..., ::-1, :]
    if roles[1] and croles[1] in cda.coords:
        cp = np.asarray(cda[croles[1]].values, dtype=float)
        from esdtools.tools.analysis.compute import dynamics as Dy
        try:
            cp = Dy.pressure_pa(cp, str(cda[croles[1]].attrs.get("units", "")))
            if cp.size > 1 and (cp[0] > cp[-1]) != (grid.p[0] > grid.p[-1]):
                vals = vals[:, ::-1]
        except ValueError:
            pass
    n = int(da.sizes[roles[0]]) if roles[0] else 1
    if vals.shape[0] != n:
        if not roles[0] or not croles[0]:
            raise ValueError(f"{FIELD_TEXT[key]} ({where}) has {vals.shape[0]} steps, "
                             f"{item.variable} {n}")
        ft = np.asarray(da[roles[0]].values) if roles[0] in da.coords else None
        ct = np.asarray(cda[croles[0]].values) if croles[0] in cda.coords else None
        fi, ci, _how = align(ft, ct)
        if len(fi) != n:
            raise ValueError(f"{FIELD_TEXT[key]} ({where}) has {vals.shape[0]} steps and "
                             f"{item.variable} {n}, and they don't all share their dates")
        vals = vals[np.asarray(ci)]
    return vals, where


def _dyn_main(session: Session, item: Input, every: bool, opts, progress, what: str):
    """(DataArray, VarInfo, roles, Grid, values, units, label) of the input."""
    target = dataclasses.replace(item, level_index=None) if every else item
    da, var, units, label = _field(session, target, need_time=False)
    roles = _roles(var, da, item.name)
    grid = _grid_of(da, var, roles, opts.level_hpa)
    vals = _read_roles(da, roles, progress, what)
    return target, da, var, roles, grid, vals, units, label


def _months(grid):
    from esdtools.tools.analysis.compute import fields as F
    if grid.times is None:
        return None
    cal = F.calendar_of(grid.times[0])
    return None if cal is None else cal.months


def run_streamfunction(session: Session, item: Input, options: Dict[str, Any], name: str,
                       settings: Dict[str, Any], whole_item: Optional[Input] = None,
                       progress=QUIET) -> Result:
    """ψ and χ of the wind (the input u, v found or named), or the geostrophic
    streamfunction of the input's geopotential."""
    from esdtools.tools.analysis.compute import dynamics as Dy
    opts = Dy.DynOptions.from_dict(options)
    progress.set(0.0, "Reading")
    target, da, var, roles, grid, vals, units, label = _dyn_main(
        session, item, False, opts, progress.part(0.0, 0.3), "the input")
    if opts.source == "wind":
        v, where = _companion(session, target, "v", opts.v_name, da, var, roles, grid,
                              progress.part(0.3, 0.5))
        ds, res = Dy.run_streamfunction(grid, opts, u=vals, v=v,
                                        label=f"{item.variable} with {where}",
                                        source=item.path, progress=progress.part(0.5, 1.0))
        main = "psi"
    else:
        ds, res = Dy.run_streamfunction(grid, opts, phi=vals, phi_units=units, label=label,
                                        source=item.path, progress=progress.part(0.3, 1.0))
        main = "psi_g"
    return Result(name=name, analysis="streamfunction", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main=main, arrays=res)


def run_mass_streamfunction(session: Session, item: Input, options: Dict[str, Any],
                            name: str, settings: Dict[str, Any],
                            whole_item: Optional[Input] = None, progress=QUIET) -> Result:
    """The mass streamfunction of the input (the northward wind on pressure levels)."""
    from esdtools.tools.analysis.compute import dynamics as Dy
    opts = Dy.DynOptions.from_dict(options)
    target, da, var, roles, grid, v, units, label = _dyn_main(
        session, item, True, opts, progress.part(0.0, 0.5), "v")
    ds, res = Dy.run_mass_streamfunction(grid, opts, v, label=label, source=item.path,
                                         progress=progress.part(0.5, 1.0))
    return Result(name=name, analysis="mass_streamfunction", source=item.name,
                  settings=settings, data=ds, summary=res.summary(), main="mpsi", arrays=res)


def run_ep_flux(session: Session, item: Input, options: Dict[str, Any], name: str,
                settings: Dict[str, Any], whole_item: Optional[Input] = None,
                progress=QUIET) -> Result:
    """The Eliassen–Palm flux: the input u, with v, T (and ω) found or named."""
    from esdtools.tools.analysis.compute import dynamics as Dy
    opts = Dy.DynOptions.from_dict(options)
    target, da, var, roles, grid, u, units, label = _dyn_main(
        session, item, True, opts, progress.part(0.0, 0.2), "u")
    v, _w1 = _companion(session, target, "v", opts.v_name, da, var, roles, grid,
                        progress.part(0.2, 0.4))
    t, _w2 = _companion(session, target, "t", opts.t_name, da, var, roles, grid,
                        progress.part(0.4, 0.6))
    omega = None
    if opts.form == "full":
        omega, _w3 = _companion(session, target, "w", opts.w_name, da, var, roles, grid,
                                progress.part(0.6, 0.75), required=bool(opts.w_name))
    ds, res = Dy.run_ep_flux(grid, opts, u, v, t, omega, label=item.name, source=item.path,
                             progress=progress.part(0.75, 1.0))
    return Result(name=name, analysis="ep_flux", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main="ep_accel", arrays=res)


def run_wave_activity(session: Session, item: Input, options: Dict[str, Any], name: str,
                      settings: Dict[str, Any], whole_item: Optional[Input] = None,
                      progress=QUIET) -> Result:
    """The Plumb or Takaya–Nakamura flux of the input's geopotential (TN: with
    u and v found or named)."""
    from esdtools.tools.analysis.compute import dynamics as Dy
    opts = Dy.DynOptions.from_dict(options)
    target, da, var, roles, grid, phi, units, label = _dyn_main(
        session, item, True, opts, progress.part(0.0, 0.2), "the geopotential")
    u = v = None
    if opts.flux == "tn":
        u, _w1 = _companion(session, target, "u", opts.u_name, da, var, roles, grid,
                            progress.part(0.2, 0.35))
        v, _w2 = _companion(session, target, "v", opts.v_name, da, var, roles, grid,
                            progress.part(0.35, 0.5))
    ds, res = Dy.run_wave_activity(grid, opts, phi, units, u=u, v=v, months=_months(grid),
                                   label=label, source=item.path,
                                   progress=progress.part(0.5, 1.0))
    return Result(name=name, analysis="wave_activity", source=item.name, settings=settings,
                  data=ds, summary=res.summary(), main="div_h", arrays=res)


RUNS: Dict[str, Callable[..., Result]] = {
    "remap": run_remap, "vertical": run_vertical,
    "filtering": run_filtering, "spectral": run_spectral,
    "gradient": run_gradient, "kinematics": run_kinematics,
    "streamfunction": run_streamfunction, "mass_streamfunction": run_mass_streamfunction,
    "ep_flux": run_ep_flux, "wave_activity": run_wave_activity,
    "timeseries": run_timeseries, "trends": run_trends,
    "correlation": run_correlation,
    "eof": run_eof, "regression": run_regression, "climatology": run_climatology,
    "anomalies": run_anomalies, "statistics": run_statistics, "bootstrap": run_bootstrap}


def runner(key: str) -> Optional[Callable[..., Result]]:
    return RUNS.get(key)


def with_domain(item: Input, box, name: str) -> Input:
    """The dataset over another region (the analysis page's own domain)."""
    if box is None:
        return item
    return dataclasses.replace(item, region=tuple(box), region_name=name or "Domain")
