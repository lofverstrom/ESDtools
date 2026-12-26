"""
cold_start.py

How long ESD tools takes the first time it starts on a computer (just
installed: a student's first impression), against every time after:

    python scripts/cold_start.py

Made without changing anything installed, in scratch folders deleted at
the end:
  * first start: ESD tools' code run from a fresh copy (nothing of it
    compiled yet, as after downloading it), and matplotlib given an empty
    settings folder (MPLCONFIGDIR), so it builds its list of fonts again;
  * worst case: the same, and every library's compiled code ignored too
    (PYTHONPYCACHEPREFIX): an install that didn't compile them (pip and
    conda usually do, so this is rare);
  * after that: as it is now, the quickest of three.
The operating system's own file cache can't be emptied from here: on a
computer just switched on, the first start is longer still.

Measured:
  1. the window shown (Plot Studio quits as soon as it shows);
  2. the warm-up: the data and drawing libraries imported after it shows;
  3. the first map: matplotlib and Cartopy drawing a coastline off screen.
And whether Cartopy's coastlines are on this computer yet (the first map
downloads them otherwise: slow, and not at all without the internet).

Written to cold_start_report.txt in the code's folder too (folders shown
as file names only). Nothing is sent anywhere. If the coastlines aren't
here yet, step 3 downloads them, as the first map in the program would.

Borrowed: PYTHONPYCACHEPREFIX (https://docs.python.org/3/using/cmdline.html)
and MPLCONFIGDIR (https://matplotlib.org/stable/install/environment_variables_faq.html).
"""
from __future__ import annotations

import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
REPORT = os.path.join(ROOT, "cold_start_report.txt")
RUNS = 3
TIMEOUT = 600

lines = []


def say(text: str = "") -> None:
    print(text, flush=True)
    lines.append(text)


def tidy(text: str) -> str:
    """Paths shortened to their file names (nothing about this computer's folders)."""
    return re.sub(r"(/[^\s:'\"]+)+/([^/\s:'\"]+)", r"\2", text)


def fresh_copy(scratch: str) -> str:
    """ESD tools' code copied without its compiled files: a folder like the
    checkout's (main.py, src/)."""
    root = os.path.join(scratch, "code")
    os.makedirs(root)
    shutil.copy2(os.path.join(ROOT, "main.py"), root)
    shutil.copytree(os.path.join(ROOT, "src"), os.path.join(root, "src"),
                    ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    return root


def setup(kind: str, scratch: str) -> tuple:
    """(environment, code folder) for "cold", "worst" or "warm"."""
    env = dict(os.environ, ESDTOOLS_STARTUP="quit", ESDTOOLS_NO_WARMUP="1",
               PYTHONUTF8="1")
    if kind == "warm":
        return env, ROOT
    here = tempfile.mkdtemp(dir=scratch)
    env["MPLCONFIGDIR"] = os.path.join(here, "matplotlib")
    if kind == "worst":
        env["PYTHONPYCACHEPREFIX"] = os.path.join(here, "pycache")
    return env, fresh_copy(here)


def window(env, root) -> float:
    """Seconds until the window showed (startup.report_when_shown)."""
    env = dict(env, ESDTOOLS_T0=repr(time.time()))
    r = subprocess.run([sys.executable, os.path.join(root, "main.py")], env=env,
                       capture_output=True, text=True, timeout=TIMEOUT, cwd=ROOT)
    m = re.search(r"window shown ([\d.]+) s", r.stderr)
    if not m:
        raise RuntimeError(tidy(r.stderr.strip()[-400:]) or "no report from the window")
    return float(m.group(1))


WARM_UP_CODE = """
import sys, time, importlib
sys.path.insert(0, {src!r})
from esdtools.app.startup import WARM_UP
t0 = time.perf_counter()
for name in WARM_UP:
    try:
        importlib.import_module(name)
    except Exception:
        pass
print("TOTAL %.3f" % (time.perf_counter() - t0))
"""

MAP_CODE = """
import time
t0 = time.perf_counter()
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import cartopy.crs as ccrs
t1 = time.perf_counter()
fig = plt.figure(figsize=(6, 3), dpi=100)
ax = fig.add_subplot(projection=ccrs.Robinson())
ax.set_global()
ax.coastlines("110m")
fig.canvas.draw()
print("TOTAL %.3f IMPORTS %.3f" % (time.perf_counter() - t0, t1 - t0))
"""


def python(code: str, env, root) -> str:
    r = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                       text=True, timeout=TIMEOUT, cwd=root)
    if "TOTAL" not in r.stdout:
        raise RuntimeError(tidy(r.stderr.strip()[-400:]) or "no answer")
    return r.stdout


def seconds(text: str, word: str = "TOTAL") -> float:
    return float(re.search(word + r" ([\d.]+)", text).group(1))


def coastlines_here() -> str:
    code = ("import os, cartopy\n"
            "d = cartopy.config['data_dir']\n"
            "p = os.path.join(d, 'shapefiles', 'natural_earth', 'physical',\n"
            "                 'ne_110m_coastline.shp')\n"
            "q = os.path.join(cartopy.config.get('pre_existing_data_dir') or '', 'shapefiles',\n"
            "                 'natural_earth', 'physical', 'ne_110m_coastline.shp')\n"
            "print('YES' if os.path.exists(p) or os.path.exists(q) else 'NO')\n")
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True,
                       timeout=TIMEOUT, cwd=ROOT)
    return r.stdout.strip() or "?"


def measure(name: str, step, setups) -> None:
    """One step: first start and worst case once each, then warm (the
    quickest of RUNS)."""
    got = []
    for kind, (env, root) in setups:
        runs = RUNS if kind == "warm" else 1
        times = []
        for _ in range(runs):
            try:
                times.append(step(env, root))
            except Exception as exc:           # noqa: BLE001 - said in the report
                say(f"  {name:28s} couldn't be measured: {exc}")
                return
        got.append(min(times))
    cold, worst, warm = got
    say(f"  {name:26s} {cold:9.2f} s {worst:10.2f} s {warm:10.2f} s")


def main() -> int:
    say(f"ESD tools: the first start against later ones. Python "
        f"{platform.python_version()}, {platform.platform(terse=True)}")
    say("")
    have_coast = coastlines_here()
    scratch = tempfile.mkdtemp(prefix="esdtools-cold-")
    try:
        # In the order a student meets them: the scratch folders fill as they
        # go (the code compiled, the font list built), as on a first start.
        setups = [("cold", setup("cold", scratch)), ("worst", setup("worst", scratch)),
                  ("warm", setup("warm", scratch))]
        say(f"  {'':26s} {'first start':>11s} {'worst case':>12s} {'after that':>12s}")
        measure("1. window shown", window, setups)
        measure("2. warm-up imports", lambda e, r: seconds(python(
            WARM_UP_CODE.format(src=os.path.join(r, "src")), e, r)), setups)
        measure("3. first map", lambda e, r: seconds(python(MAP_CODE, e, r)), setups)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)
    say("")
    say("Cartopy's 110m coastlines on this computer before this ran: "
        + {"YES": "yes", "NO": "no (step 3 downloaded them: the first map needs the "
           "internet)"}.get(have_coast, have_coast))
    say("The first time is what a student sees just after installing; on a computer just "
        "switched on it is longer still (the system's file cache is empty).")
    with open(REPORT, "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    print(f"\nWritten to {os.path.basename(REPORT)} in the code's folder.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
