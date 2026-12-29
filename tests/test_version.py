"""One version, 1.1.0, everywhere: the package, pyproject.toml, every
window's About and citation."""
import pathlib
import re


def test_one_version_everywhere():
    import esdtools
    from esdtools.core import citation as cp_citation
    from esdtools.maps import citation
    root = pathlib.Path(__file__).resolve().parents[1]
    toml = (root / "pyproject.toml").read_text()
    assert re.search(r'^version = "(.*)"', toml, re.M).group(1) == esdtools.__version__
    assert esdtools.__version__ == "1.1.0"
    assert cp_citation.APP_VERSION == citation.APP_VERSION == "1.1.0"
