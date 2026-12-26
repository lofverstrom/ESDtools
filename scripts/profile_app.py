"""
profile_app.py

Where Plot Studio spends its time, on this computer, written to
profile_report.txt beside this folder's README:

    python scripts/profile_app.py                      # the sample files it finds
    python scripts/profile_app.py FILE:VARIABLE ...    # these instead

1. Start-up: the window started three times (it quits as soon as it shows;
   app/startup.py), and what is imported before it shows (python -X importtime).
2. The warm-up: how long the data and drawing libraries take to import
   (app/startup.py imports them on a thread once the window shows).
3. Plotting each FILE:VARIABLE: opening the file, reading the layer, the
   first drawing, the same drawing again, and one after a change of style,
   with the timing log's steps (core/perf.py) and the slowest functions of
   the first drawing (cProfile).

Nothing is changed and nothing is sent anywhere; paths in the report are
shortened to file names.

Borrowed: Python's cProfile and pstats (https://docs.python.org/3/library/profile.html)
and -X importtime (https://docs.python.org/3/using/cmdline.html#cmdoption-X).
"""
from __future__ import annotations

import cProfile
import io
import os
import pstats
import re
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "src"))
REPORT = os.path.join(ROOT, "profile_report.txt")

SAMPLES = [
    ("sample_data/atm_sample.nc", "tas"),
    ("sample_data/GrIS/GrIS_CISM_input_4km.v3.nc", "thk"),
    ("sample_data/ne30pg3_PHIS.nc", "PHIS"),
]

out = io.StringIO()


def say(text: str = "") -> None:
    print(text)
    out.write(text + "\n")


def tidy(text: str) -> str:
    """Paths shortened to their file names (nothing about this computer's folders)."""
    return re.sub(r"(/[^\s:'\"]+)+/([^/\s:'\"]+)", r"\2", text)


# -- 1. start-up ---------------------------------------------------------------------
def startup() -> None:
    say("== 1. Start-up (window shown, then quit) ==")
    env = dict(os.environ, ESDTOOLS_STARTUP="quit")
    main = os.path.join(ROOT, "main.py")
    for i in range(3):
        env["ESDTOOLS_T0"] = repr(time.time())
        r = subprocess.run([sys.executable, main], env=env, capture_output=True, text=True,
                           timeout=120, cwd=ROOT)
        line = next((ln for ln in r.stderr.splitlines() if "window shown" in ln),
                    tidy(r.stderr.strip()[-300:]) or "(no report)")
        say(f"  run {i + 1}: {line.replace('Plot Studio: ', '')}")
    r = subprocess.run([sys.executable, "-X", "importtime", main], env=env,
                       capture_output=True, text=True, timeout=120, cwd=ROOT)
    rows = []
    for ln in r.stderr.splitlines():
        m = re.match(r"import time:\s+(\d+) \|\s+(\d+) \|(\s*)(\S+)", ln)
        if m:
            rows.append((int(m.group(2)), int(m.group(1)), len(m.group(3)), m.group(4)))
    total = sum(c for c, _s, depth, _n in rows if depth == 1)
    say(f"  imported before the window shows: {len(rows)} modules, {total / 1e6:.2f} s")
    for cum, self_us, _d, name in sorted(rows, reverse=True)[:20]:
        say(f"    {cum / 1e3:8.1f} ms  (own {self_us / 1e3:6.1f})  {name}")
    heavy = sorted({n.split('.')[0] for _c, _s, _d, n in rows} &
                   {"numpy", "matplotlib", "xarray", "cartopy", "netCDF4", "scipy", "pandas"})
    say(f"  heavy libraries among them: {', '.join(heavy) or 'none'}")
    say()


# -- 2. the warm-up --------------------------------------------------------------------
def warm_up() -> None:
    say("== 2. Warm-up imports (on a thread after the window shows) ==")
    code = ("import sys, time, importlib; sys.path.insert(0, %r)\n"
            "from esdtools.app.startup import WARM_UP\n"
            "for n in WARM_UP:\n"
            "    t = time.perf_counter()\n"
            "    try:\n"
            "        importlib.import_module(n); ok = ''\n"
            "    except Exception as e:\n"
            "        ok = ' (failed: %%s)' %% type(e).__name__\n"
            "    print('%%7.3f s  %%s%%s' %% (time.perf_counter() - t, n, ok))\n"
            % os.path.join(ROOT, "src"))
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=300, cwd=ROOT)
    total = 0.0
    for ln in r.stdout.splitlines():
        say("  " + ln)
        try:
            total += float(ln.split()[0])
        except (ValueError, IndexError):
            pass
    say(f"  total {total:.2f} s" + (f"\n  {tidy(r.stderr.strip()[-400:])}" if r.returncode else ""))
    say()


# -- 2b. xarray in detail ---------------------------------------------------------------
def xarray_detail() -> None:
    say("== 2b. Importing xarray, and its backend plug-ins ==")
    r = subprocess.run([sys.executable, "-X", "importtime", "-c", "import xarray"],
                       capture_output=True, text=True, timeout=300, cwd=ROOT)
    rows, depths = [], []
    for ln in r.stderr.splitlines():
        m = re.match(r"import time:\s+(\d+) \|\s+(\d+) \|(\s*)(\S+)", ln)
        if m:
            rows.append((int(m.group(2)), int(m.group(1)), m.group(4)))
            depths.append(len(m.group(3)))
    say(f"  {len(rows)} modules imported; the biggest branches (with what they import):")
    branch = [(c, n, d) for (c, _s, n), d in zip(rows, depths) if d <= 5]
    for cum, name, d in sorted(branch, reverse=True)[:15]:
        say(f"    {cum / 1e3:8.1f} ms  {'  ' * ((d - 1) // 2)}{name}")
    total_own = sum(r[1] for r in rows)
    say(f"  (their own times add up to {total_own / 1e6:.2f} s)")
    own = sorted(rows, key=lambda r: r[1], reverse=True)[:15]
    say(f"  import xarray: {max((c for c, _s, _n in rows), default=0) / 1e6:.2f} s; "
        "the slowest modules by their own time:")
    for cum, self_us, name in own:
        say(f"    {self_us / 1e3:8.1f} ms  (with what it imports {cum / 1e3:7.1f})  {name}")
    code = ("import time, xarray\n"
            "t = time.perf_counter(); e = xarray.backends.list_engines()\n"
            "print('%.2f s for the plug-ins:' % (time.perf_counter() - t), ', '.join(e))\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=300, cwd=ROOT)
    say("  xarray's search through every backend plug-in (now skipped for netCDF files): "
        + (r.stdout.strip() or tidy(r.stderr.strip()[-300:])))
    say()


# -- 4. the window ---------------------------------------------------------------------
def gui(targets) -> None:
    say("== 4. The window (off screen): stalls while it can't react ==")
    path, var = next(((p, v) for p, v in targets
                      if os.path.exists(p if os.path.isabs(p) else os.path.join(ROOT, p))),
                     (None, None))
    if path is None:
        say("  no sample file found")
        return
    full = path if os.path.isabs(path) else os.path.join(ROOT, path)
    say(f"  with {os.path.basename(path)} : {var}")
    r = subprocess.run([sys.executable, os.path.join(HERE, "profile_gui.py"), full, var],
                       capture_output=True, text=True, timeout=600, cwd=ROOT,
                       env=dict(os.environ, QT_QPA_PLATFORM="offscreen"))
    for ln in r.stdout.splitlines():
        say(ln)
    if r.returncode:
        say("  " + tidy(r.stderr.strip()[-600:]))
    say()


# -- 3. plotting -----------------------------------------------------------------------
def plotting(targets) -> None:
    say("== 3. Plotting ==")
    import matplotlib
    matplotlib.use("Agg")
    from esdtools.core import data_model as dm
    from esdtools.core import map_bridge as mb
    from esdtools.core import perf
    from esdtools.render import map_render as mr

    log = os.path.join(tempfile.mkdtemp(), "timing.log")
    perf.LOG_PATH = log
    perf.enable(True)
    for path, var in targets:
        full = path if os.path.isabs(path) else os.path.join(ROOT, path)
        if not os.path.exists(full):
            say(f"  {os.path.basename(path)}: not found, skipped")
            continue
        say(f"-- {os.path.basename(path)} : {var}")
        store = dm.DatasetStore()
        t = time.perf_counter()
        try:
            store.open(full)
        except Exception as exc:               # noqa: BLE001 - said in the report
            say(f"  can't open it: {tidy(str(exc))}")
            continue
        say(f"  open the file        {time.perf_counter() - t:7.3f} s")
        spec = dm.LayerSpec(path=full, variable=var, plot_type="filled")
        t = time.perf_counter()
        data, problems = mr.prepare_layers([spec], store, {})
        say(f"  read the layer       {time.perf_counter() - t:7.3f} s"
            + (f"   problems: {tidy('; '.join(problems))}" if problems else ""))
        if not data:
            continue
        state = mb.default_state()
        opts = mr.options_for({})
        cache = mr.LayerCache() if hasattr(mr, "LayerCache") else None
        prof = cProfile.Profile()
        t = time.perf_counter()
        prof.enable()
        mr.render_view(state, data, 1400, 900, 100.0, opts, cache=cache)
        prof.disable()
        say(f"  first drawing        {time.perf_counter() - t:7.3f} s")
        t = time.perf_counter()
        mr.render_view(state, data, 1400, 900, 100.0, opts, cache=cache)
        say(f"  the same again       {time.perf_counter() - t:7.3f} s")
        data[0].settings = mr.settings_for("filled", {"cmap": "viridis"})
        t = time.perf_counter()
        mr.render_view(state, data, 1400, 900, 100.0, opts, cache=cache)
        say(f"  after a new colormap {time.perf_counter() - t:7.3f} s")
        fast = io.StringIO()
        st = pstats.Stats(prof, stream=fast)
        st.sort_stats("cumulative").print_stats(r"esdtools|cartopy|matplotlib", 25)
        st.sort_stats("tottime").print_stats(15)
        say("  slowest in the first drawing (cumulative, then own time):")
        for ln in fast.getvalue().splitlines():
            if ln.strip() and not ln.startswith(("   Ordered", "   List reduced")):
                say("    " + tidy(ln))
        store.close_all()
    perf.enable(False)
    if os.path.exists(log):
        say("-- the timing log of these drawings:")
        with open(log, encoding="utf-8") as fh:
            for ln in fh.read().splitlines():
                say("  " + tidy(ln))
    say()


def main(argv) -> int:
    targets = [tuple(a.rsplit(":", 1)) for a in argv if ":" in a] or SAMPLES
    say(f"Plot Studio profile, Python {sys.version.split()[0]} on {sys.platform}")
    say()
    for part in (startup, warm_up, xarray_detail, lambda: gui(targets),
                 lambda: plotting(targets)):
        try:
            part()
        except Exception as exc:               # noqa: BLE001 - the rest still measured
            import traceback
            say(f"  (stopped: {tidy(''.join(traceback.format_exception_only(exc)).strip())})")
            say()
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write(out.getvalue())
    print(f"Written to {os.path.basename(REPORT)} in the code's folder.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
