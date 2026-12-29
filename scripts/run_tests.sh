#!/usr/bin/env bash
# run_tests.sh: ESD tools' test suite, in one command, with a summary.
#
# The same steps GitHub runs for every pull request (.github/workflows/tests.yml).
# Run it from anywhere; it works in the project's folder. Use the Python of
# your environment (conda activate esdtools first), or set PYTHON=...
#
#   bash scripts/run_tests.sh            the quick suite (lint, pages, calculations)
#   bash scripts/run_tests.sh --all      everything, the real libraries too
#   bash scripts/run_tests.sh --help     every mode
#
# Modes (more than one may be given, e.g. --lint --calc):
#   --quick     lint, pages (stand-in Qt), calculations            [the default]
#   --all       --quick, the pages on the real Qt, and tests/real
#   --lint      ruff check src tests
#   --pages     the pages, on a stand-in Qt (tests/headless/run_all.py)
#   --real-qt   the pages on the real Qt, off screen
#   --calc      the calculations (pytest tests, without tests/real)
#   --real      the real libraries: xarray, Cartopy, PySide6 ... (tests/real; slow)
#   --network   with --real or --all: the tests that download data from the web too
# Options:
#   --stop      stop at the first step that fails (else every step runs)
#   -k WORDS    only the pytest tests whose names match WORDS (pytest's -k)
#   -h, --help  this help
#
# The exit code is 0 when every step passed, 1 when one failed, 2 for a mistake
# in the command (an unknown mode, say). Works with the bash a Mac comes with.

set -u

PYTHON="${PYTHON:-python}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"

# -- colours, only when writing to a terminal ------------------------------------
if [ -t 1 ]; then
    BOLD=$'\033[1m'; GREEN=$'\033[32m'; RED=$'\033[31m'; DIM=$'\033[2m'; OFF=$'\033[0m'
else
    BOLD=""; GREEN=""; RED=""; DIM=""; OFF=""
fi

usage() {
    # The comment block at the top of this file, without its "# ".
    sed -n '2,/^$/p' "${BASH_SOURCE[0]}" | sed -e 's/^# \{0,1\}//'
}

# -- what to run ------------------------------------------------------------------
LINT=0; PAGES=0; REALQT=0; CALC=0; REAL=0; NETWORK=0; STOP=0; PICKED=0; KEYWORDS=""
while [ $# -gt 0 ]; do
    case "$1" in
        --quick)   LINT=1; PAGES=1; CALC=1; PICKED=1 ;;
        --all)     LINT=1; PAGES=1; REALQT=1; CALC=1; REAL=1; PICKED=1 ;;
        --lint)    LINT=1; PICKED=1 ;;
        --pages)   PAGES=1; PICKED=1 ;;
        --real-qt) REALQT=1; PICKED=1 ;;
        --calc)    CALC=1; PICKED=1 ;;
        --real)    REAL=1; PICKED=1 ;;
        --network) NETWORK=1 ;;
        --stop)    STOP=1 ;;
        -k)
            if [ $# -lt 2 ]; then
                echo "${RED}-k needs the words to match, e.g. -k snapshots${OFF}" >&2
                exit 2
            fi
            KEYWORDS="$2"; shift ;;
        -h|--help) usage; exit 0 ;;
        *)
            echo "${RED}Unknown mode: $1${OFF}  (bash scripts/run_tests.sh --help lists them)" >&2
            exit 2 ;;
    esac
    shift
done
if [ "$PICKED" -eq 0 ]; then                  # (nothing picked: the quick suite)
    LINT=1; PAGES=1; CALC=1
fi
if [ "$NETWORK" -eq 1 ] && [ "$REAL" -eq 0 ]; then
    echo "${DIM}(--network only matters with --real or --all)${OFF}"
fi

cd "$ROOT" || exit 2

# -- the tools needed ----------------------------------------------------------------
if ! command -v "$PYTHON" >/dev/null 2>&1; then
    echo "${RED}No '$PYTHON' here. Activate the environment first (conda activate esdtools),"
    echo "or say which Python to use: PYTHON=python3 bash scripts/run_tests.sh${OFF}" >&2
    exit 2
fi
missing=""
if [ "$LINT" -eq 1 ] && ! "$PYTHON" -m ruff --version >/dev/null 2>&1; then
    missing="$missing ruff"
fi
if { [ "$CALC" -eq 1 ] || [ "$REAL" -eq 1 ]; } && ! "$PYTHON" -m pytest --version >/dev/null 2>&1; then
    missing="$missing pytest"
fi
if [ -n "$missing" ]; then
    echo "${RED}Missing:$missing.${OFF} Install with:  $PYTHON -m pip install$missing" >&2
    exit 2
fi

# -- the steps ------------------------------------------------------------------------
NAMES=(); RESULTS=(); TIMES=()
FAILED=0

run_step() {
    # run_step "Name" command args...
    local name="$1"; shift
    if [ "$STOP" -eq 1 ] && [ "$FAILED" -ne 0 ]; then
        NAMES+=("$name"); RESULTS+=("skipped"); TIMES+=("-")
        return
    fi
    echo
    echo "${BOLD}== $name ==${OFF}"
    echo "${DIM}\$ $*${OFF}"
    local start end
    start=$(date +%s)
    "$@"
    local code=$?
    end=$(date +%s)
    NAMES+=("$name"); TIMES+=("$((end - start)) s")
    if [ "$code" -eq 0 ]; then
        RESULTS+=("passed")
    else
        RESULTS+=("FAILED")
        FAILED=1
    fi
}

PYTEST_K=()
if [ -n "$KEYWORDS" ]; then
    PYTEST_K=(-k "$KEYWORDS")
fi

[ "$LINT" -eq 1 ]   && run_step "Lint (ruff)" "$PYTHON" -m ruff check src tests
[ "$PAGES" -eq 1 ]  && run_step "Pages, stand-in Qt" "$PYTHON" tests/headless/run_all.py
[ "$REALQT" -eq 1 ] && run_step "Pages, real Qt" env QT_QPA_PLATFORM=offscreen \
                           "$PYTHON" tests/headless/run_all.py --real-qt
[ "$CALC" -eq 1 ]   && run_step "Calculations (pytest)" "$PYTHON" -m pytest -q \
                           tests --ignore=tests/real ${PYTEST_K[@]+"${PYTEST_K[@]}"}
if [ "$REAL" -eq 1 ]; then
    if [ "$NETWORK" -eq 1 ]; then
        run_step "Real libraries, with the web" env CP_NETWORK=1 QT_QPA_PLATFORM=offscreen \
            "$PYTHON" -m pytest -q -ra tests/real ${PYTEST_K[@]+"${PYTEST_K[@]}"}
    else
        run_step "Real libraries" env QT_QPA_PLATFORM=offscreen \
            "$PYTHON" -m pytest -q -ra tests/real ${PYTEST_K[@]+"${PYTEST_K[@]}"}
    fi
fi

# -- the summary ------------------------------------------------------------------------
echo
echo "${BOLD}== Summary ==${OFF}"
i=0
while [ $i -lt ${#NAMES[@]} ]; do
    case "${RESULTS[$i]}" in
        passed)  mark="${GREEN}passed${OFF}" ;;
        FAILED)  mark="${RED}FAILED${OFF}" ;;
        *)       mark="${DIM}skipped${OFF}" ;;
    esac
    printf "  %-32s %s  %s\n" "${NAMES[$i]}" "$mark" "${DIM}${TIMES[$i]}${OFF}"
    i=$((i + 1))
done
echo
if [ "$FAILED" -eq 0 ]; then
    echo "${GREEN}${BOLD}All passed.${OFF}"
    exit 0
fi
echo "${RED}${BOLD}Something failed:${OFF} scroll up to its step for what went wrong."
exit 1
