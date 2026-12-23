#!/usr/bin/env bash
# Install ESD tools and every library it uses (macOS, Linux).
#
#   bash scripts/install.sh                 conda (recommended): an environment "esdtools"
#   bash scripts/install.sh --name myenv    ... named otherwise
#   bash scripts/install.sh --pip           no conda: a virtual environment in .venv
#   bash scripts/install.sh --mamba         use mamba even if older than 2.10
#
# Run it from anywhere; it works in the ESD tools folder. Running it again
# updates the environment. Nothing is installed outside the environment, no
# administrator rights are asked for, and nothing is downloaded but the
# libraries (from conda-forge or PyPI). See INSTALL.md.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
NAME="esdtools"
MODE="conda"
PREFER="conda"
while [ $# -gt 0 ]; do
    case "$1" in
        --pip) MODE="pip" ;;
        --mamba) PREFER="mamba" ;;
        --name) shift; NAME="${1:?--name needs a name}" ;;
        -h|--help) sed -n '2,12p' "$0"; exit 0 ;;
        *) echo "Unknown option: $1 (see --help)"; exit 2 ;;
    esac
    shift
done

if [ "$MODE" = "pip" ]; then
    PY="$(command -v python3 || command -v python || true)"
    [ -n "$PY" ] || { echo "No Python found. Install Python 3.11 or newer first."; exit 1; }
    "$PY" -c 'import sys; sys.exit(sys.version_info < (3, 11))' \
        || { echo "Python 3.11 or newer is needed ($("$PY" --version))."; exit 1; }
    echo "== A virtual environment in .venv"
    "$PY" -m venv .venv
    .venv/bin/python -m pip install --upgrade pip
    echo "== ESD tools and its libraries (pip)"
    .venv/bin/python -m pip install -e ".[all]"
    echo "== Checking"
    .venv/bin/python scripts/check_install.py || true
    echo
    echo "Done. Each time, first:   source \"$ROOT/.venv/bin/activate\""
    echo "then start Plot Studio:    plot-studio"
    exit 0
fi

# mamba (quicker) when it is 2.10 or newer: on macOS, older mamba can fail with
# "Could not codesign executable: Broken pipe" (fixed in mamba 2.10,
# github.com/mamba-org/mamba/pull/4387). Otherwise conda, which since 23.10
# uses mamba's solver anyway. --mamba uses mamba whatever its version.
mamba_ok() {
    command -v mamba >/dev/null 2>&1 || return 1
    [ "$PREFER" = "mamba" ] && return 0
    local v
    v="$(mamba --version 2>/dev/null | head -n1 | grep -Eo '[0-9]+\.[0-9]+' | head -n1)"
    [ -n "$v" ] || return 1
    local major="${v%%.*}" minor="${v#*.}"
    [ "$major" -gt 2 ] || { [ "$major" -eq 2 ] && [ "$minor" -ge 10 ]; }
}
CONDA=""
if mamba_ok; then
    CONDA="mamba"
elif command -v conda >/dev/null 2>&1; then
    CONDA="conda"
    if command -v mamba >/dev/null 2>&1; then
        echo "(Using conda: mamba $(mamba --version 2>/dev/null | head -n1) is older than 2.10."
        echo " To use mamba: conda install -n base -c conda-forge \"mamba>=2.10\")"
    fi
elif command -v mamba >/dev/null 2>&1; then
    CONDA="mamba"
fi
if [ -z "$CONDA" ]; then
    echo "No conda found. Install Miniforge (https://github.com/conda-forge/miniforge),"
    echo "open a new terminal and run this again; or run:  bash scripts/install.sh --pip"
    exit 1
fi

# A failed install can leave a folder without conda's records ("Non-conda
# folder exists at prefix"); conda can't remove it, so say how.
BASE="$(conda info --base 2>/dev/null || "$CONDA" info --base 2>/dev/null || true)"
LEFT="$BASE/envs/$NAME"
if [ -n "$BASE" ] && [ -d "$LEFT" ] && [ ! -d "$LEFT/conda-meta" ]; then
    echo "A half-made environment from an earlier failed install is in the way:"
    echo "    $LEFT"
    echo "Delete it, then run this again:"
    echo "    rm -rf \"$LEFT\""
    exit 1
fi

if "$CONDA" env list | awk '{print $1}' | grep -qx "$NAME"; then
    echo "== Updating the environment \"$NAME\" ($CONDA)"
    "$CONDA" env update -n "$NAME" -f environment.yml --prune
else
    echo "== Making the environment \"$NAME\" ($CONDA)"
    "$CONDA" env create -n "$NAME" -f environment.yml
fi
echo "== ESD tools itself (from this folder: edits here apply at once)"
"$CONDA" run -n "$NAME" python -m pip install -e . --no-deps
echo "== Checking"
"$CONDA" run -n "$NAME" python scripts/check_install.py || true
echo
echo "Done. Each time, first:   conda activate $NAME"
echo "then start Plot Studio:    plot-studio      (every app: esdtools)"
