"""The problem log (core/problem_log.py): errors ESD tools caught and carried
on from (each place once), errors nobody caught, kept in a small file on
this computer; the report for About › Report a problem… has the versions
and the log, the home folder as ~."""
import os
import sys
import tempfile

from esdtools.core import problem_log as PL


class _Bad:
    def item(self):
        raise RuntimeError("no item here")


def test_caught_and_uncaught_errors_are_kept():
    folder = tempfile.mkdtemp()
    PL.stop()
    PL._seen.clear()
    try:
        assert PL.install("9.9", folder=folder)
        from esdtools.export.literals import plain
        for _ in range(3):
            assert plain(_Bad()).startswith("<")          # caught inside ESD tools
        try:
            raise ValueError("boom " + os.path.expanduser("~"))
        except ValueError:
            sys.excepthook(*sys.exc_info())               # as if nobody caught it
    finally:
        PL.stop()
    with open(os.path.join(folder, PL.LOG_NAME), encoding="utf-8") as fh:
        log = fh.read()
    assert "Session started: ESD tools 9.9" in log
    if sys.version_info >= (3, 12):
        assert log.count("Caught and carried on, in export") == 1, "each place once"
        assert "RuntimeError: no item here" in log
    assert "Uncaught error:" in log and "ValueError: boom" in log
    text = PL.report("9.9", ["numpy", "surely-not-a-package"], folder=folder)
    assert text.startswith("ESD tools 9.9") and "surely-not-a-package: not installed" in text
    home = os.path.expanduser("~")
    assert home not in text and "boom ~" in text, "the home folder as ~"


def test_off_writes_nothing():
    folder = tempfile.mkdtemp()
    PL.stop()
    assert not PL.install("9.9", on=False, folder=folder)
    PL.note("nothing")
    assert not os.path.exists(os.path.join(folder, PL.LOG_NAME))
    assert PL.log_dir()
