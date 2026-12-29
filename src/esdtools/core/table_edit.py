"""
table_edit.py

Data Studio's Tables tab without Qt: a CSV, text or Excel table as it is in
the file (every cell as its text), and what can be done to it before Plot
Studio reads it. The original file is never written: Save as makes a new one.

    doc = TableDoc.load(path)
    doc.frame                          every cell as text (pandas DataFrame)
    doc.roles()                        {column: "lat" | "lon" | "time" | "level" | ...}
    doc.find(text, column, whole, case)        [(row, column)]
    doc.replace(text, new, column, whole, case) -> cells changed (one Undo step)
    doc.missing()                      [MissingValue]: what stands for "no value"
    doc.mark_missing(values, columns)  -> cells emptied (empty = missing when read)
    doc.rename(old, new), doc.drop(column)
    doc.undo(), doc.redo()
    doc.reading()                      Reading: how Plot Studio reads the table now
    doc.dates(column)                  [(text, how it is read)] for the first rows
    doc.save(path)                     .csv, .txt / .tsv (tab), .xlsx or .nc

"How Plot Studio reads it" is Plot Studio's own reader (core/readers.py,
read_table) run on the table as it is now, so the two can't disagree.
"""
from __future__ import annotations

import csv
import io
import math
import os
import tempfile
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence, Tuple

from esdtools.core import readers

#: Words tables use for "no value" (compared without case or spaces around).
MISSING_WORDS = ("", "na", "n/a", "nan", "null", "none", "missing", "--", "-", ".", "?",
                 "#n/a", "#value!", "nd", "no data")
#: Undo steps kept.
UNDO_STEPS = 30
#: Rows shown by dates().
DATE_ROWS = 6


@dataclass
class MissingValue:
    """One value that stands for "no value" in some columns."""
    text: str                          # as written ("-999", "NA", "")
    columns: Dict[str, int]            # column -> how many cells
    why: str                           # "a word for no value", "a fill number" ...
    marked: bool = False               # True: already empty (blank cells)

    @property
    def count(self) -> int:
        return sum(self.columns.values())


@dataclass
class Reading:
    """How Plot Studio reads the table as it is now."""
    ok: bool
    kind: str = ""                     # "stations", "points", "grid", "series", ""
    title: str = ""                    # in a few words
    lines: List[str] = field(default_factory=list)
    variables: List[str] = field(default_factory=list)
    error: str = ""


def _num(text) -> Optional[float]:
    try:
        v = float(str(text).strip())
    except (TypeError, ValueError):
        return None
    return v if math.isfinite(v) else None


def _sniff(path: str) -> str:
    """The table's separator: tab for .tsv, else what the first lines use."""
    if path.lower().endswith(".tsv"):
        return "\t"
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        head = [line for _, line in zip(range(40), fh, strict=False) if not line.startswith("#")]
    text = "".join(head)
    try:
        return csv.Sniffer().sniff(text, delimiters=",;\t| ").delimiter
    except csv.Error:
        return "\t" if text.count("\t") > text.count(",") else ","


class TableDoc:
    """A table being looked at and tidied (see the module)."""

    def __init__(self, frame, path: str = "", sep: str = ",", preamble: Sequence[str] = (),
                 sheets: Sequence[str] = ()):
        self.frame = frame
        self.path = path
        self.sep = sep
        self.preamble = list(preamble)    # "#" lines above the header, kept on save
        self.sheets = list(sheets)        # an Excel file's sheets (the first is read)
        self._undo: List[Tuple[str, object]] = []
        self._redo: List[Tuple[str, object]] = []
        self.dirty = False

    # ------------------------------------------------------------------
    @classmethod
    def load(cls, path: str) -> "TableDoc":
        import pandas as pd
        ext = os.path.splitext(path)[1].lower()
        if ext in readers.EXCEL:
            try:
                with pd.ExcelFile(path) as book:
                    sheets = list(book.sheet_names)
                    frame = pd.read_excel(book, sheet_name=sheets[0], dtype=str,
                                          keep_default_na=False)
            except ImportError as exc:
                raise readers.ReaderError("Excel files need openpyxl: conda install openpyxl"
                                          ) from exc
            frame = frame.fillna("")
            return cls(cls._tidy_names(frame), path, ",", (), sheets)
        sep = _sniff(path)
        preamble = []
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if not line.startswith("#"):
                    break
                preamble.append(line.rstrip("\n"))
        frame = pd.read_csv(path, sep=sep, engine="python", comment="#", dtype=str,
                            keep_default_na=False, skipinitialspace=True)
        return cls(cls._tidy_names(frame.fillna("")), path, sep, preamble)

    @staticmethod
    def _tidy_names(frame):
        frame.columns = [str(c).strip() for c in frame.columns]
        return frame.apply(lambda col: col.astype(str).str.strip())

    # ------------------------------------------------------------------
    # Undo
    # ------------------------------------------------------------------
    def _keep(self, what: str):
        self._undo.append((what, self.frame.copy()))
        del self._undo[:-UNDO_STEPS]
        self._redo.clear()
        self.dirty = True

    def undo_text(self) -> str:
        return self._undo[-1][0] if self._undo else ""

    def redo_text(self) -> str:
        return self._redo[-1][0] if self._redo else ""

    def undo(self) -> bool:
        if not self._undo:
            return False
        what, frame = self._undo.pop()
        self._redo.append((what, self.frame))
        self.frame = frame
        self.dirty = True
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        what, frame = self._redo.pop()
        self._undo.append((what, self.frame))
        self.frame = frame
        self.dirty = True
        return True

    # ------------------------------------------------------------------
    # Columns
    # ------------------------------------------------------------------
    def roles(self) -> Dict[str, str]:
        """What Plot Studio takes each column for: lat, lon, time, level, names
        (a station's name), number, text."""
        out = {}
        taken = set()
        for c in self.frame.columns:
            axis = readers._axis_name(c)
            if axis and axis not in taken:
                taken.add(axis)
                out[c] = "level" if axis == "lev" else axis
            elif self._numbers(c):
                out[c] = "number"
            elif c.lower() in readers.STATION_NAMES:
                out[c] = "names"
            else:
                out[c] = "text"
        # Stations take their names from the first text column (core/readers.py).
        if "lat" in out.values() and "lon" in out.values() and "names" not in out.values():
            first = next((c for c, r in out.items() if r == "text"), None)
            if first is not None:
                out[first] = "names"
        return out

    def _numbers(self, column: str) -> bool:
        """Numbers, apart from blanks and words for no value (at least 80%)."""
        col = self.frame[column]
        cells = [v for v in col if v.strip().lower() not in MISSING_WORDS]
        if not cells:
            return False
        return sum(_num(v) is not None for v in cells) >= 0.8 * len(cells)

    def rename(self, old: str, new: str) -> bool:
        new = new.strip()
        if not new or new == old or new in self.frame.columns:
            return False
        self._keep(f"Rename {old}")
        self.frame = self.frame.rename(columns={old: new})
        return True

    def drop(self, column: str) -> bool:
        if column not in self.frame.columns:
            return False
        self._keep(f"Delete {column}")
        self.frame = self.frame.drop(columns=[column])
        return True

    def set_cell(self, row: int, column: str, text: str) -> bool:
        if self.frame.at[row, column] == text:
            return False
        self._keep("Edit a cell")
        self.frame.at[row, column] = text
        return True

    # ------------------------------------------------------------------
    # Find and replace
    # ------------------------------------------------------------------
    def _hits(self, text: str, column: str = "", whole: bool = False, case: bool = False):
        """{column: boolean Series} of the cells that match."""
        cols = [column] if column else list(self.frame.columns)
        out = {}
        for c in cols:
            col = self.frame[c]
            if whole:
                hit = col == text if case else col.str.lower() == text.lower()
            else:
                if text == "":
                    continue
                hit = col.str.contains(text, case=case, regex=False)
            out[c] = hit
        return out

    def find(self, text: str, column: str = "", whole: bool = False, case: bool = False
             ) -> List[Tuple[int, str]]:
        """The cells that match, row by row."""
        hits = self._hits(text, column, whole, case)
        cells = [(int(r), c) for c, h in hits.items() for r in h.index[h.to_numpy()]]
        order = {c: i for i, c in enumerate(self.frame.columns)}
        return sorted(cells, key=lambda rc: (rc[0], order[rc[1]]))

    def replace(self, text: str, new: str, column: str = "", whole: bool = False,
                case: bool = False) -> int:
        """Replace in the cells that match; returns how many cells changed."""
        hits = self._hits(text, column, whole, case)
        n = int(sum(int(h.sum()) for h in hits.values()))
        if n == 0:
            return 0
        self._keep(f"Replace {text!r}")
        import re
        for c, h in hits.items():
            if not h.any():
                continue
            if whole:
                self.frame.loc[h, c] = new
            else:
                pattern = re.compile(re.escape(text), 0 if case else re.IGNORECASE)
                self.frame.loc[h, c] = self.frame.loc[h, c].map(
                    lambda v: pattern.sub(lambda _m: new, v))
        return n

    # ------------------------------------------------------------------
    # Missing values
    # ------------------------------------------------------------------
    def missing(self) -> List[MissingValue]:
        """What stands for "no value": blank cells (already missing), words
        (NA, n/a, --, ...) and fill numbers (-999, -9999, 1e20 ...) that sit far
        outside the rest of their column (the stand-ins core/data_check.py knows)."""
        from esdtools.core import data_check as DC
        found: Dict[Tuple[str, str], MissingValue] = {}

        def add(text, column, n, why, marked=False):
            key = (text, why)
            mv = found.setdefault(key, MissingValue(text, {}, why, marked))
            mv.columns[column] = mv.columns.get(column, 0) + n

        roles = self.roles()
        for c in self.frame.columns:
            col = self.frame[c]
            counts = col.value_counts()
            for text, n in counts.items():
                low = text.strip().lower()
                if low == "":
                    add("", c, int(n), "blank: missing already", marked=True)
                elif low in MISSING_WORDS:
                    add(text, c, int(n), "a word for no value")
            if roles[c] not in ("number", "lat", "lon", "level", "time"):
                continue
            values = {t: _num(t) for t in counts.index}
            numbers = {t: v for t, v in values.items() if v is not None}
            for text, v in numbers.items():
                sentinel = abs(v) >= DC.HUGE or any(v == s for s in DC.SENTINELS)
                if not sentinel:
                    continue
                rest = [w for t, w in numbers.items() if w != v]
                if rest:
                    lo, hi = min(rest), max(rest)
                    span = max(hi - lo, 1.0)
                    if lo - span <= v <= hi + span and abs(v) < DC.HUGE:
                        continue            # among the values (999 hPa)
                add(text, c, int(counts[text]), "a fill number")
        order = {"a fill number": 0, "a word for no value": 1, "blank: missing already": 2}
        return sorted(found.values(), key=lambda m: (order.get(m.why, 3), -m.count))

    def mark_missing(self, texts: Sequence[str], columns: Sequence[str] = ()) -> int:
        """Empty the cells holding any of `texts` (an empty cell is missing when
        the table is read). Returns how many cells were emptied."""
        cols = list(columns) or list(self.frame.columns)
        wanted = {t for t in texts if t != ""}
        if not wanted:
            return 0
        masks = {c: self.frame[c].isin(wanted) for c in cols if c in self.frame.columns}
        n = int(sum(int(m.sum()) for m in masks.values()))
        if n == 0:
            return 0
        self._keep("Mark as missing")
        for c, m in masks.items():
            self.frame.loc[m, c] = ""
        return n

    # ------------------------------------------------------------------
    # How Plot Studio reads it
    # ------------------------------------------------------------------
    def _as_file(self, folder: str) -> str:
        path = os.path.join(folder, "table.csv")
        self.frame.to_csv(path, index=False)
        return path

    def dataset(self):
        """The table as Plot Studio's reader makes it (an xarray Dataset)."""
        with tempfile.TemporaryDirectory(prefix="esd_table_") as folder:
            ds = readers.read_table(self._as_file(folder))
            return ds.load()

    def reading(self) -> Reading:
        try:
            ds = self.dataset()
        except Exception as exc:                 # noqa: BLE001 - said, not raised
            return Reading(False, error=str(exc) or type(exc).__name__)
        names = [str(v) for v in ds.data_vars]
        sizes = dict(ds.sizes)
        lines = []
        ntime = sizes.get("time", 0)
        if "station" in sizes:
            kind = "stations"
            title = f"{sizes['station']} stations, drawn as dots"
            if ntime:
                lines.append(f"{ntime} times for each station")
            if "station_name" in ds.coords:
                lines.append("Station names from the names column")
        elif "lat" in sizes and "lon" in sizes and len(self.frame.columns) > 1 and \
                all(_num(c) is not None for c in self.frame.columns[1:]):
            kind = "grid"
            title = (f"A grid: {sizes['lat']} latitudes down the first column × "
                     f"{sizes['lon']} longitudes across the top")
        elif "lat" in sizes and "lon" in sizes:
            kind = "points"
            title = f"A grid: {sizes['lat']} latitudes × {sizes['lon']} longitudes"
            if ntime:
                lines.append(f"{ntime} times")
        else:
            kind = "series"
            title = f"A time series: {ntime} times"
        if ntime:
            t = ds["time"].values
            lines.append(f"From {_when(t[0])} to {_when(t[-1])}")
        lines.append("Variables: " + ", ".join(names))
        note = ds.attrs.get("reader_note", "")
        if note and kind != "stations":
            lines.append(note)
        return Reading(True, kind, title, lines, names)

    def dates(self, column: str, rows: int = DATE_ROWS) -> Tuple[List[Tuple[str, str]], int]:
        """[(text, how it is read)] for the first rows of a time column, and
        how many of the whole column can't be read."""
        cells = [v for v in self.frame[column] if v.strip().lower() not in MISSING_WORDS]
        if not cells:
            return [], 0
        times, attrs, bad = readers.parse_times(cells)
        if times is None:
            return [(c, "can't be read") for c in cells[:rows]], len(cells)
        out = []
        for text, t in zip(cells[:rows], list(times)[:rows], strict=False):
            out.append((text, "can't be read" if t is None else _when(t, attrs)))
        return out, int(bad)

    # ------------------------------------------------------------------
    # Saving
    # ------------------------------------------------------------------
    def save(self, path: str) -> str:
        """Write the table as a new file (.csv, .txt / .tsv with tabs, .xlsx, or
        .nc as Plot Studio reads it). Never the file it was opened from.
        Returns what was written, in a few words."""
        if self.path and os.path.abspath(path) == os.path.abspath(self.path):
            raise ValueError("Save as a new file: the original is kept as it is")
        ext = os.path.splitext(path)[1].lower()
        if ext == ".nc":
            ds = self.dataset()
            ds.attrs.pop("reader_note", None)
            ds.attrs["history"] = (f"Made with ESD tools Data Studio from "
                                   f"{os.path.basename(self.path) or 'a table'}")
            ds.to_netcdf(path)
            text = "netCDF"
        elif ext in readers.EXCEL:
            self.frame.to_excel(path, index=False)
            text = "Excel"
        else:
            sep = "\t" if ext in (".txt", ".tsv") else ","
            buf = io.StringIO()
            for line in self.preamble:
                buf.write(line + "\n")
            self.frame.to_csv(buf, index=False, sep=sep)
            with open(path, "w", encoding="utf-8", newline="") as fh:
                fh.write(buf.getvalue())
            text = "tab-separated text" if sep == "\t" else "CSV"
        self.dirty = False
        return text


def _when(t, attrs: Optional[dict] = None) -> str:
    """A time for people: 2023-07-01, 1100-01, or 1850.5 (decimal years)."""
    if attrs and attrs.get("units") == "years":
        try:
            return f"{float(t):.2f} (as a decimal year)"
        except (TypeError, ValueError):
            return str(t)
    text = str(t)
    if "T" in text:
        day, clock = text.split("T", 1)
        clock = clock[:5]
        return day if clock in ("00:00", "") else f"{day} {clock}"
    return text[:16]
