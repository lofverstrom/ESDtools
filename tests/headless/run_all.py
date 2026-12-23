"""Run every headless check (Qt replaced by fake_pyside6).

    python tests/headless/run_all.py            every check, several at once
    python tests/headless/run_all.py legend     only the checks whose file name has "legend"
    python tests/headless/run_all.py -j 1       one at a time
    python tests/headless/run_all.py --real-qt  the checks listed in real_qt.txt, on
                                                the real Qt (off screen; PySide6 needed)
    python tests/headless/run_all.py --real-qt --all   every check on the real Qt
                                                (to see which can join the list)

Every file here named *_test.py is a check (found by name: a new file needs
no list), plus the few below that take an argument or are named otherwise.
Each is a script that prints a final "... OK" / "... PASSED" line; a check
that raises or ends without one is reported as failed.
"""
import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

HERE = os.path.dirname(os.path.abspath(__file__))

#: Checks run with an argument (one run for each), or not named *_test.py.
WITH_ARGS = {
    "page_test.py": [("light",)],
    "studios_test.py": [("projection_studio",), ("colormap_studio",)],
}
OTHERS = [("studio_smoke.py",), ("themecheck.py", "light"), ("themecheck.py", "dark"),
          ("themecheck.py", "afterglow")]


def checks():
    out = []
    for name in sorted(os.listdir(HERE)):
        if not name.endswith("_test.py"):
            continue
        for args in WITH_ARGS.get(name, [()]):
            out.append((name, *args))
    return out + OTHERS


#: The checks run on the real Qt too (run_all.py --real-qt; the CI does).
REAL_QT_LIST = os.path.join(HERE, "real_qt.txt")
#: On the real Qt a window left open (a dialog's exec()) would wait for ever.
REAL_QT_TIMEOUT = 180


def real_qt_checks():
    try:
        with open(REAL_QT_LIST, encoding="utf-8") as fh:
            names = [ln.split("#")[0].strip() for ln in fh]
    except OSError:
        return []
    return [tuple(n.split()) for n in names if n]


def run(check, real_qt=False):
    env = dict(os.environ, PYTHONUNBUFFERED="1")
    if real_qt:
        env.update(ESDTOOLS_REAL_QT="1", QT_QPA_PLATFORM="offscreen")
    # -X faulthandler: a crash (a signal, no Python error) still says where.
    try:
        done = subprocess.run([sys.executable, "-X", "faulthandler",
                               os.path.join(HERE, check[0]), *check[1:]],
                              capture_output=True, text=True,
                              timeout=REAL_QT_TIMEOUT if real_qt else None,
                              # Unbuffered: many checks end with os._exit(0) (no Qt
                              # teardown), which drops buffered output, "... OK" too.
                              env=env)
    except subprocess.TimeoutExpired:
        return False, f"FAIL {' '.join(check):28s} (still running after " \
                      f"{REAL_QT_TIMEOUT} s: a window waiting?)"
    last = (done.stdout.strip().splitlines() or [""])[-1]
    good = done.returncode == 0 and any(w in last for w in ("OK", "PASSED", "True"))
    report = f"{'ok  ' if good else 'FAIL'} {' '.join(check):28s} {last[:60]}"
    if not good:
        # The end of what it said: its last lines and the error (not the
        # map's "no Cartopy" tracebacks, which the checks expect).
        err = "\n".join(line for line in done.stderr.splitlines()
                        if "hidden for the headless checks" not in line)
        report += (f"\n     (exit code {done.returncode})\n"
                   + "\n".join(done.stdout.strip().splitlines()[-5:]) + "\n" + err[-2500:])
    return good, report


def main(argv):
    jobs = max(1, (os.cpu_count() or 2))
    words = []
    real_qt = every = False
    it = iter(argv)
    for a in it:
        if a == "-j":
            jobs = max(1, int(next(it)))
        elif a == "--real-qt":
            real_qt = True
        elif a == "--all":
            every = True
        else:
            words.append(a)
    pool_of = checks() if (every or not real_qt) else real_qt_checks()
    todo = [c for c in pool_of if not words or any(w in c[0] for w in words)]
    failed = 0
    passed = []
    with ThreadPoolExecutor(max_workers=jobs) as pool:
        for check, (good, report) in zip(todo, pool.map(lambda c: run(c, real_qt), todo), strict=False):
            failed += not good
            if good:
                passed.append(" ".join(check))
            print(report, flush=True)
    where = " on the real Qt" if real_qt else ""
    print(f"all headless checks passed{where} ({len(todo)})" if not failed
          else f"{failed} failed{where}, {len(passed)} passed")
    if real_qt and every:
        print("\nThese pass on the real Qt (for real_qt.txt):\n" + "\n".join(passed))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
