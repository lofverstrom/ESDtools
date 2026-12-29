#!/usr/bin/env bash
# clean_folder.sh
#
# Delete macOS's .DS_Store files and Python's __pycache__ folders in a folder
# and every folder inside it. It lists what it found and asks before deleting
# anything (--yes skips the question; --dry-run only lists).
#
#   bash scripts/clean_folder.sh                 # this folder
#   bash scripts/clean_folder.sh /path/to/ESDtools
#   bash scripts/clean_folder.sh --dry-run /path/to/ESDtools
#   bash scripts/clean_folder.sh --yes /path/to/ESDtools
#
# Nothing is deleted inside .git (git keeps its own files there).
set -euo pipefail

yes=0
dry=0
folder=""
for arg in "$@"; do
  case "$arg" in
    -y|--yes) yes=1 ;;
    -n|--dry-run) dry=1 ;;
    -h|--help) sed -n '2,14p' "$0"; exit 0 ;;
    -*) echo "Unknown option: $arg (try --help)" >&2; exit 2 ;;
    *) folder="$arg" ;;
  esac
done
folder="${folder:-.}"
if [ ! -d "$folder" ]; then
  echo "Not a folder: $folder" >&2
  exit 2
fi

# What there is: .DS_Store files and __pycache__ folders, .git left out.
found=$(find "$folder" -name .git -prune -o \
          \( -type f -name .DS_Store -print \) -o \
          \( -type d -name __pycache__ -prune -print \))
if [ -z "$found" ]; then
  echo "Nothing to delete in $folder."
  exit 0
fi
files=$(printf '%s\n' "$found" | grep -c '/\.DS_Store$' || true)
dirs=$(printf '%s\n' "$found" | grep -c '/__pycache__$' || true)
printf '%s\n' "$found"
echo
echo "Found $files .DS_Store file(s) and $dirs __pycache__ folder(s) in $folder."

if [ "$dry" -eq 1 ]; then
  echo "Dry run: nothing deleted."
  exit 0
fi
if [ "$yes" -ne 1 ]; then
  read -r -p "Delete them? This can't be undone. [y/N] " answer
  case "$answer" in
    y|Y|yes|YES) ;;
    *) echo "Nothing deleted."; exit 0 ;;
  esac
fi

# One at a time, so a name with spaces is safe.
printf '%s\n' "$found" | while IFS= read -r path; do
  rm -rf -- "$path"
done
echo "Deleted $files .DS_Store file(s) and $dirs __pycache__ folder(s)."
