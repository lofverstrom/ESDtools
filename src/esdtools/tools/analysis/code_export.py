"""
code_export.py

Code… > Script: a Python script that does what Run does (no Qt), to read,
change and run outside the app (Code… > Everything that runs, the whole
calculation written out, is `everything` here and code_trace.py):

    1. the settings: the analysis, its options, the page's other settings
    2. the data: every dataset of the session (file, variable, time span,
       level, region, units, time axis) as the Data page has them, read the
       same way (session_core.SessionCore: Plot Studio's DatasetStore and
       SessionCore.subset); results used as inputs are saved as NetCDF next
       to the script and read back from there
    3. the analysis: the run function of runs.py, copied into the script
       word for word (inspect.getsource), so what it does can be read where
       it is used; it calls the calculation in compute/ (named in the
       script's header) from the installed Plot Studio
    4. the result saved as NetCDF, its summary printed, and quick looks
       drawn with matplotlib (PNG files)

The script needs Plot Studio's source (installed, or on the path it
names), numpy, xarray and matplotlib; not Qt. No Qt here either.
"""
from __future__ import annotations

import datetime as _dt
import inspect
import os
import pprint
import re
from typing import Any, Dict, List, Optional, Tuple

from esdtools.tools.analysis.session_core import RESULT_PREFIX, Input, Result

#: What the script starts with (a .py file's encoding line is not needed for
#: UTF-8, Python 3's default).
SHEBANG = "#!/usr/bin/env python3"


def _src_root() -> str:
    """The folder that holds the `esdtools` package (for sys.path)."""
    import esdtools
    return os.path.dirname(os.path.dirname(os.path.abspath(esdtools.__file__)))


from esdtools.export.literals import literal as _literal, plain as _plain  # noqa: E402


def _modules_used(source: str) -> List[str]:
    """The compute modules a run function imports, as file paths."""
    found = []
    for mod in re.findall(r"from esdtools\.tools\.analysis\.compute import (\w+)",
                          source):
        path = f"esdtools/tools/analysis/compute/{mod}.py"
        if path not in found:
            found.append(path)
    return found


def _stem(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_]+", "_", name).strip("_").lower() or "analysis"


def results_used(session, settings: Dict[str, Any], input_name: str) -> List[str]:
    """The names of the session's results the run reads (the input, the second
    card), in the order met."""
    names: List[str] = []
    for ref in (input_name, (settings.get("second") or {}).get("source")):
        if isinstance(ref, str) and ref.startswith("result:"):
            name = ref[len("result:"):]
            if name not in names:
                names.append(name)
    return names


def script(session, analysis_key: str, settings: Dict[str, Any], name: str,
           script_path: str = "analysis.py", inputs: Optional[List[Dict[str, Any]]] = None,
           title: str = "", region_kind: str = "") -> Tuple[str, List[Tuple[Result, str]]]:
    """(the script's text, [(a result the script reads, the NetCDF file to save
    it to)]) for `analysis_key` run with `settings` (the page's: "options",
    "input", "region", "second") into a result called `name`. `inputs`: the
    datasets as they were when it ran (a result's), else the session's now."""
    from esdtools.app import cp_citation as cite
    from esdtools.tools.analysis import runs
    fn = runs.RUNS.get(analysis_key)
    if fn is None:
        raise ValueError(f"no calculation for {analysis_key!r}")
    settings = _plain(dict(settings or {}))
    input_name = settings.get("input")
    if not isinstance(input_name, str) or not input_name:
        raise ValueError("choose the input first")
    folder = os.path.dirname(os.path.abspath(script_path))
    stem = os.path.splitext(os.path.basename(script_path))[0] or "analysis"

    # The datasets (files only; results go in as NetCDF files).
    specs = [dict(s) for s in (inputs if inputs is not None
                               else [i.to_json() for i in session.inputs])]
    blank = Input().to_json()
    keep = ("name", "path", "variable")
    specs = [_plain({k: v for k, v in s.items() if k in keep or v != blank.get(k)})
             for s in specs if s.get("path")
             and not str(s.get("path", "")).startswith(RESULT_PREFIX)]
    # Settings › Private paths: the files written relative to the script, or
    # as ~/..., not with the user's name (core/private_paths.py).
    private = _private()
    if private:
        for s in specs:
            s["path"] = _private_path(s["path"], folder)
    saved: List[Dict[str, Any]] = []
    to_save: List[Tuple[Result, str]] = []
    for rname in results_used(session, settings, input_name):
        res = next((r for r in session.results if r.name == rname), None)
        if res is None or res.data is None:
            raise ValueError(f"the result {rname!r} it reads isn't in the session any more")
        path = res.path if res.path and os.path.exists(res.path) else \
            os.path.join(folder, f"{stem}_input_{_stem(rname)}.nc")
        if path != res.path:
            to_save.append((res, path))
        saved.append({"name": res.name, "analysis": res.analysis, "main": res.main,
                      "summary": res.summary,
                      "path": _private_path(path, folder) if private else path})

    source = inspect.getsource(fn)
    fname = fn.__name__
    modules = _modules_used(source)
    when = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    title = title or analysis_key
    region = settings.get("region") or {}
    domain = None
    if region_kind and not region.get("from_dataset") and region.get("box"):
        domain = (list(region["box"]), region.get("name") or "")
    lines = [
        SHEBANG,
        '"""',
        f"{title}: {name}",
        "",
        f"Made by Climate Analysis (Plot Studio {cite.APP_VERSION}) on {when}. It does",
        "what Run did there, with the same settings:",
        "",
        "    1. the settings (change them below);",
        "    2. the data, read as the Data page reads it (time span, level, region,",
        "       units): Plot Studio's SessionCore, esdtools/tools/analysis/",
        "       session_core.py;",
        f"    3. the analysis: {fname}, copied below from Plot Studio's",
        "       esdtools/tools/analysis/runs.py (the code the app runs), which",
        "       calls the calculation in " + (", ".join(modules) if modules else
                                             "esdtools/tools/analysis/compute/") + ";",
        "    4. the result saved as NetCDF, its summary printed, and quick looks",
        "       (PNG files).",
        "",
        "The calculation itself, every function it goes through written out in full",
        "(how the climatology is averaged, say): Code… > Everything that runs, in",
        "Climate Analysis.",
        "",
        "It needs Plot Studio's source (installed with pip install -e <its folder>,",
        "or at ESDTOOLS_SRC below), numpy, xarray, netCDF4 and matplotlib (scipy",
        "for some methods); not Qt. Run it with: python " + os.path.basename(script_path),
        '"""',
        "from __future__ import annotations",
        "",
        "import os",
        "import sys",
        "",
        "# Where Plot Studio's source was when this was made (used when it isn't",
        "# installed).",
        (f"ESDTOOLS_SRC = os.path.expanduser({_private_path(_src_root(), '')!r})"
         if private else f"ESDTOOLS_SRC = {_src_root()!r}"),
        "if os.path.isdir(ESDTOOLS_SRC) and ESDTOOLS_SRC not in sys.path:",
        "    sys.path.insert(0, ESDTOOLS_SRC)",
        "",
        "import xarray as xr  # noqa: E402",
        "",
        "from esdtools.tools.analysis import runs as _runs  # noqa: E402",
        "from esdtools.tools.analysis.session_core import (  # noqa: E402",
        "    Input, Result, SessionCore,",
        ")",
        "",
        f"# The helpers {fname} uses (_field, predictor_series, with_domain, ...): from",
        "# Plot Studio's runs.py, so the function below runs as it does there.",
        "globals().update({k: v for k, v in vars(_runs).items() if not k.startswith(\"__\")})",
        "",
        "# " + "-" * 77,
        "# 1. The settings",
        "# " + "-" * 77,
        f"ANALYSIS = {analysis_key!r}",
        f"NAME = {name!r}",
        f"OPTIONS = {_literal(settings.get('options') or {}, 10)}",
        "# The page's other settings: the input, its region, the second input.",
        f"SETTINGS = {_literal({k: v for k, v in settings.items() if k != 'options'}, 11)}",
        "SETTINGS[\"options\"] = OPTIONS",
        "# The analysis page's own region (None: the dataset's).",
        f"DOMAIN = {_literal(domain, 9)}",
        "HERE = os.path.dirname(os.path.abspath(__file__))",
        f"OUTPUT = os.path.join(HERE, {stem + '_result.nc'!r})",
        "",
        "# " + "-" * 77,
        "# 2. The data, as on the Data page (each Input's other fields as they start:",
        "#    every step, every level, the whole domain, the units as stored)",
        "# " + "-" * 77,
        f"INPUTS = {_literal(specs, 9)}",
        "# Results of other analyses this one reads (saved as NetCDF).",
        f"RESULTS = {_literal(saved, 10)}",
        "",
        "",
        "def load_session():",
        "    \"\"\"The datasets and results, opened as Climate Analysis opens them.\"\"\"",
        "    session = SessionCore()",
        "    for spec in INPUTS:",
        "        item = Input.from_json(dict(spec, path=_data_path(spec[\"path\"])))",
        "        session.inputs.append(item)",
        "        if item.path:",
        "            try:",
        "                session.open_input(item)",
        "            except Exception as exc:  # noqa: BLE001 - only the ones used matter",
        "                print(f\"Couldn't open {item.path}: {exc}\")",
        "    for r in RESULTS:",
        "        session.results.append(Result(name=r[\"name\"], analysis=r[\"analysis\"],",
        "                                      source=\"\", main=r[\"main\"], summary=r[\"summary\"],",
        "                                      data=xr.open_dataset(_data_path(r[\"path\"])),",
        "                                      path=_data_path(r[\"path\"])))",
        "    return session",
        "",
        "",
        "def _data_path(path):",
        "    \"\"\"A file's path as written above: ~/... in the home folder, or relative",
        "    to this script's folder.\"\"\"",
        "    path = os.path.expanduser(path)",
        "    if \"://\" in path or os.path.isabs(path):",
        "        return path",
        "    return os.path.join(HERE, path)",
        "",
        "",
        "# " + "-" * 77,
        "# 3. The analysis: borrowed from Plot Studio, esdtools/tools/analysis/",
        f"#    runs.py ({fname}), word for word",
        "# " + "-" * 77,
        source.rstrip(),
        "",
        "",
        "# " + "-" * 77,
        "# 4. Run it, save it, look at it",
        "# " + "-" * 77,
        "def quick_looks(result, stem):",
        "    \"\"\"A PNG of each variable of the result with one or two dimensions.\"\"\"",
        "    import matplotlib",
        "    matplotlib.use(\"Agg\")",
        "    import matplotlib.pyplot as plt",
        "    made = []",
        "    for var in list(result.data.data_vars)[:12]:",
        "        fig, ax = plt.subplots(figsize=(8, 4.5))",
        "        try:",
        "            da = result.data[var].squeeze()",
        "            if da.ndim == 0 or da.ndim > 2 or da.size < 2:",
        "                plt.close(fig)",
        "                continue",
        "            da.plot(ax=ax)",
        "        except Exception as exc:  # noqa: BLE001 - not every variable plots",
        "            plt.close(fig)",
        "            print(f\"No picture of {var}: {exc}\")",
        "            continue",
        "        ax.set_title(f\"{var}\")",
        "        fig.tight_layout()",
        "        path = f\"{stem}_{var}.png\"",
        "        fig.savefig(path, dpi=120)",
        "        plt.close(fig)",
        "        made.append(path)",
        "    return made",
        "",
        "",
        "def main():",
        "    session = load_session()",
        "    item = session.find(SETTINGS[\"input\"])",
        "    if item is None:",
        "        raise SystemExit(f\"No dataset or result called {SETTINGS['input']!r}\")",
        "    if DOMAIN is not None:",
        "        item = with_domain(item, DOMAIN[0], DOMAIN[1])",
        f"    result = {fname}(session, item, OPTIONS, NAME, SETTINGS)",
        "    print(result.summary)",
        "    result.data.to_netcdf(OUTPUT)",
        "    print(f\"Saved: {OUTPUT}\")",
        "    for path in quick_looks(result, os.path.splitext(OUTPUT)[0]):",
        "        print(f\"Picture: {path}\")",
        "    return result",
        "",
        "",
        "if __name__ == \"__main__\":",
        "    main()",
        "",
    ]
    return "\n".join(lines), to_save


def for_page(page, script_path: str) -> Tuple[str, List[Tuple[Result, str]]]:
    """The script for what an analysis page is set to now."""
    a = page.analysis
    name = page.output_name.text().strip() or f"{a.title} of {page.settings().get('input')}"
    return script(page.session, a.key, page.settings(), name, script_path, title=a.title,
                  region_kind=a.region)


def for_result(session, result: Result, script_path: str
               ) -> Tuple[str, List[Tuple[Result, str]]]:
    """The script that makes `result` again (with the datasets as they were
    when it ran, when that was kept)."""
    from esdtools.tools.analysis import catalog as cat
    a = cat.ANALYSES_BY_KEY.get(result.analysis)
    return script(session, result.analysis, result.settings, result.name, script_path,
                  inputs=getattr(result, "inputs", None) or None,
                  title=a.title if a else result.analysis,
                  region_kind=a.region if a else "")


def everything(session, analysis_key: str, settings: Dict[str, Any], name: str,
               title: str = "", region_kind: str = "") -> str:
    """Code… > Everything that runs: the analysis run again with tracing on
    (code_trace.py), every function of Plot Studio it went through in full."""
    from esdtools.tools.analysis import code_trace, runs
    fn = runs.RUNS.get(analysis_key)
    if fn is None:
        raise ValueError(f"no calculation for {analysis_key!r}")
    settings = dict(settings or {})
    item = session.find(settings.get("input"))
    if item is None:
        raise ValueError(f"no dataset or result called {settings.get('input')!r} now")
    region = settings.get("region") or {}
    if region_kind and not region.get("from_dataset") and region.get("box"):
        item = runs.with_domain(item, region["box"], region.get("name") or "")
    options = dict(settings.get("options") or {})
    _result, trace = code_trace.run_traced(fn, session, item, options, name, settings)
    when = _dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    shown = _plain({k: v for k, v in settings.items()})
    intro = (f"Made by Climate Analysis on {when} by running {fn.__name__} again, traced,\n"
             f"on {item.name} ({item.variable}) with these settings:\n\n"
             + pprint.pformat(shown, width=84, sort_dicts=False) + "\n")
    return code_trace.render(trace, f"{title or analysis_key}: {name}: everything that ran",
                             intro)


def page_code(page) -> Dict[str, Any]:
    """What an analysis page is set to now: script()'s and everything()'s
    arguments."""
    a = page.analysis
    settings = page.settings()
    name = page.output_name.text().strip() or f"{a.title} of {settings.get('input')}"
    return {"analysis_key": a.key, "settings": settings, "name": name, "title": a.title,
            "region_kind": a.region}


def result_code(result: Result) -> Dict[str, Any]:
    from esdtools.tools.analysis import catalog as cat
    a = cat.ANALYSES_BY_KEY.get(result.analysis)
    return {"analysis_key": result.analysis, "settings": result.settings,
            "name": result.name, "title": a.title if a else result.analysis,
            "region_kind": a.region if a else ""}


def dialog(session, args: Dict[str, Any], inputs=None, parent=None):
    """Code…: the dialog (code_view.py) for these arguments (page_code,
    result_code)."""
    from esdtools.tools.analysis import memory
    from esdtools.tools.analysis.code_view import CodeDialog
    stem = os.path.splitext(file_name(args["title"], args["name"]))[0]

    def make_script():
        return script(session, args["analysis_key"], args["settings"], args["name"],
                      f"{stem}.py", inputs=inputs, title=args["title"],
                      region_kind=args["region_kind"])[0]

    def save_script(path):
        text, to_save = script(session, args["analysis_key"], args["settings"], args["name"],
                               path, inputs=inputs, title=args["title"],
                               region_kind=args["region_kind"])
        return write(text, to_save, path)

    def make_full():
        return everything(session, **args)

    return CodeDialog(args["name"], make_script, make_full, save_script,
                      start_dir=memory.last_dir(), file_stem=stem, parent=parent)


def _private() -> bool:
    try:
        from esdtools.app import app_settings as prefs
        return bool(prefs.get("private_paths"))
    except Exception:                          # noqa: BLE001 - (no settings): private
        return True


def _private_path(path: str, folder: str) -> str:
    """A path for the script (see _data_path in it): relative to `folder`
    when near it, ~/... in the home folder, else as it is."""
    from esdtools.core import private_paths as PP
    how, words = PP.shown(path, folder)
    return words


def write(text: str, to_save: List[Tuple[Result, str]], script_path: str) -> List[str]:
    """The script and the results it reads, written; the files made."""
    from esdtools.tools.analysis import results_io
    made = []
    for res, path in to_save:
        keep = res.path
        made.append(results_io.save(res, path))
        res.path = keep                       # a copy for the script, not the result's own
    folder = os.path.dirname(os.path.abspath(script_path))
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(script_path, "w", encoding="utf-8") as f:
        f.write(text)
    made.insert(0, os.path.abspath(script_path))
    return made


def file_name(title: str, name: str = "") -> str:
    return f"{_stem(name or title)}.py"


__all__ = ["script", "for_page", "for_result", "write", "file_name", "results_used",
           "everything", "page_code", "result_code", "dialog"]
