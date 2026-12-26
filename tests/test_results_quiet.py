"""Climate Analysis's results written as NetCDF (Send to Plot Studio,
Save as NetCDF…) keep the harmless HDF5-DIAG lines of a new file out of the
terminal (core/quiet_hdf5.py), and let anything else through."""
import os
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "src"))
from esdtools.tools.analysis import results_io  # noqa: E402

NOISE = ("HDF5-DIAG: Error detected in HDF5 (1.14.6) thread 1:\n"
         "  #000: H5F.c line 496 in H5Fis_accessible(): unable to determine ...\n"
         "    major: File accessibility\n")


class _Data:
    """Writes as netCDF-C does: the noise straight to descriptor 2."""

    def to_netcdf(self, path):
        os.write(2, (NOISE + "a real message\n").encode())
        with open(path, "w") as f:
            f.write("nc")


def test_handover_write_is_quiet():
    with tempfile.TemporaryFile() as caught, tempfile.TemporaryDirectory() as d:
        saved = os.dup(2)
        os.dup2(caught.fileno(), 2)
        try:
            results_io._write(_Data(), os.path.join(d, "r.nc"))
        finally:
            os.dup2(saved, 2)
            os.close(saved)
        assert os.path.exists(os.path.join(d, "r.nc"))
        caught.seek(0)
        text = caught.read().decode()
    assert "HDF5-DIAG" not in text and "major" not in text, text
    assert "a real message" in text, text
