"""
citation.py

How to cite ESD tools (Earth System Dynamics tools): the one reference for
everything in it. Plot Studio, the Studios (Projection Studio, Colormap
Studio), Climate Analysis, Data Studio and Sketch Studio are all part of it, so each of
their "How to cite" pages shows this citation (they ask for it here: apa(), bibtex()).
Everything lives here, in one place (and in CITATION.cff, which GitHub and
Zenodo read: change both together). (Projection
Studio's maps/citation.py hands on to this one.)

    Lofverstrom, M. (2026). ESD tools (Version 1.1.0) [Computer software].
    Zenodo. https://doi.org/10.5281/zenodo.25507637
"""
from __future__ import annotations

from typing import List, Tuple

APP_NAME = "Plot Studio"
from esdtools import SUITE_LONG, SUITE_NAME, __version__ as _release  # noqa: E402
#: What is cited: the project, all its apps (its title on Zenodo).
CITED = SUITE_NAME
APP_VERSION = _release
AUTHOR = "Marcus Lofverstrom"
AUTHOR_LAST, AUTHOR_FIRST_INITIAL = "Lofverstrom", "M."
AFFILIATION = "University of Arizona"
CITE_YEAR = "2026"
CITE_DOI = "10.5281/zenodo.25507637"
CITE_URL = f"https://doi.org/{CITE_DOI}"
#: Who publishes it: Zenodo, which archives each release. CITE_DOI is the
#: project's concept DOI: it stands for every version and always leads to the
#: newest (each release also has a DOI of its own, which is not used here).
PUBLISHER = "Zenodo"

#: What it is built on: said, not cited (there is one reference: this one).
BUILT_ON = ("Built on xarray, NumPy, Matplotlib, Cartopy, SciPy and PySide6, with Natural "
            "Earth's map data. Please also cite the libraries, colormaps and data your "
            "figures use: each, and how it asks to be cited, is listed in docs/CREDITS.md.")


def apa() -> str:
    """The reference, APA style."""
    return (f"{AUTHOR_LAST}, {AUTHOR_FIRST_INITIAL} ({CITE_YEAR}). {CITED} "
            f"(Version {APP_VERSION}) [Computer software]. {PUBLISHER}. {CITE_URL}")


def bibtex() -> str:
    """The reference, as a BibTeX entry."""
    return (
        f"@software{{{AUTHOR_LAST.lower()}{CITE_YEAR}esdtools,\n"
        f"  author    = {{{AUTHOR_LAST}, {AUTHOR_FIRST_INITIAL}}},\n"
        f"  title     = {{{{{CITED}}}}},\n"
        f"  version   = {{{APP_VERSION}}},\n"
        f"  year      = {{{CITE_YEAR}}},\n"
        f"  publisher = {{{PUBLISHER}}},\n"
        f"  url       = {{{CITE_URL}}},\n"
        f"  doi       = {{{CITE_DOI}}}\n"
        f"}}"
    )


def in_text() -> str:
    """The short form, for a caption: (Lofverstrom, 2026)."""
    return f"{AUTHOR_LAST}, {CITE_YEAR}"


def all_entries() -> List[Tuple[str, str, str]]:
    """(title, APA, BibTeX): the one reference."""
    return [(SUITE_NAME, apa(), bibtex())]


def part_of(tool: str) -> str:
    """What a tool's own "How to cite" page says above the reference."""
    return (f"{tool} is part of {SUITE_NAME} ({SUITE_LONG}) and is cited with it."
            f" If it helped with work you publish, please cite {SUITE_NAME}:")
