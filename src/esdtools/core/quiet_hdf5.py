"""
quiet_hdf5.py

Keeps harmless HDF5 diagnostics out of the terminal when a NetCDF file is
written.

Recent HDF5 builds (1.14.4 and later, as bundled with the netCDF4 wheels)
print an "HDF5-DIAG: Error detected ... H5Fis_accessible ... No such file
or directory" block whenever netCDF4 creates a *new* file: before creating
it, the netCDF library asks HDF5 whether a file already exists at that
path, and HDF5 reports the (expected) "no" as an error on stderr. The file
is still written correctly. The text comes from the C library, so Python's
warnings/logging can't filter it; `quiet_hdf5()` captures file descriptor 2
for the duration of the write, drops the HDF5-DIAG blocks, and passes
anything else through. If the write fails, everything captured is passed
through untouched, so real errors are never hidden.
"""
from __future__ import annotations

import contextlib
import os
import sys
import tempfile
from typing import Iterator


def _drop_hdf5_diag(text: str) -> str:
    kept, in_diag = [], False
    for line in text.splitlines(keepends=True):
        if line.startswith("HDF5-DIAG"):
            in_diag = True
            continue
        if in_diag and line[:1] in (" ", "\t"):
            continue                      # the "#000: ... major: ... minor:" lines
        in_diag = False
        kept.append(line)
    return "".join(kept)


@contextlib.contextmanager
def quiet_hdf5(even_on_failure: bool = False) -> Iterator[None]:
    # Descriptor 2 itself: the HDF5 and netCDF C libraries write there,
    # whatever Python's sys.stderr is (under pytest or a GUI it can be
    # another file, whose descriptor the libraries never see).
    fd = 2
    try:
        saved = os.dup(fd)
    except OSError:                       # no usable stderr (e.g. a frozen GUI app)
        yield
        return
    failed = False
    with tempfile.TemporaryFile(mode="w+b") as capture:
        try:
            if sys.stderr is not None:
                sys.stderr.flush()
            os.dup2(capture.fileno(), fd)
            yield
        except BaseException:
            failed = True
            raise
        finally:
            try:
                if sys.stderr is not None:
                    sys.stderr.flush()
            except (OSError, ValueError):
                pass
            os.dup2(saved, fd)
            os.close(saved)
            capture.seek(0)
            text = capture.read().decode("utf-8", "replace")
            if not failed or even_on_failure:
                text = _drop_hdf5_diag(text)
            if even_on_failure:
                # (netCDF's own empty "curl error details:" after a web address)
                text = "".join(line for line in text.splitlines(keepends=True)
                               if line.strip() != "curl error details:")
            if text:
                try:
                    os.write(fd, text.encode("utf-8"))
                except OSError:
                    pass
