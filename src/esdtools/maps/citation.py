"""
citation.py

How to cite Projection Studio: cite Plot Studio, of which it is part (one
reference for the whole project, in app/cp_citation.py). Its own name and
version stay here, for its window.
"""
from __future__ import annotations

APP_NAME = "Projection Studio"
from esdtools import __version__ as _release  # noqa: E402
APP_VERSION = _release

# The citation is Plot Studio's, defined once in app/cp_citation.py:
# Projection Studio is part of it, and cited with it.
from esdtools.app import cp_citation as _cp  # noqa: E402

AUTHOR, AFFILIATION = _cp.AUTHOR, _cp.AFFILIATION
AUTHOR_LAST, AUTHOR_FIRST_INITIAL = _cp.AUTHOR_LAST, _cp.AUTHOR_FIRST_INITIAL
CITE_YEAR, CITE_URL, CITE_DOI = _cp.CITE_YEAR, _cp.CITE_URL, _cp.CITE_DOI
BUILT_ON = "Built on Cartopy, Matplotlib, NumPy and PySide6."
INTRO = _cp.part_of(APP_NAME)


def citation_apa() -> str:
    """Plot Studio's reference (the one to cite)."""
    return _cp.apa()


def citation_bibtex() -> str:
    return _cp.bibtex()
