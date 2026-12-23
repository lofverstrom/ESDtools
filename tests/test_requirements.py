"""The About page's list of what ESD tools needs (core/requirements.py) is
the same as pyproject.toml's."""
import os
import re
import sys
import tomllib

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))

from esdtools.core import requirements as R  # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")


def _project():
    with open(os.path.join(ROOT, "pyproject.toml"), "rb") as fh:
        return tomllib.load(fh)["project"]


def _name_and_min(spec: str):
    m = re.match(r"\s*([A-Za-z0-9_.\-]+)\s*(?:>=\s*([0-9.]+))?", spec)
    return m.group(1).lower(), m.group(2) or ""


def test_python_version_matches():
    need = _project()["requires-python"]
    assert need == ">=" + ".".join(str(n) for n in R.PYTHON_MIN), need
    assert "needs 3.11 or newer" in R.python_line()


def test_core_libraries_match():
    deps = [_name_and_min(s) for s in _project()["dependencies"]]
    ours = [(name.lower(), oldest) for name, oldest, _what in R.CORE]
    assert ours == deps, (ours, deps)


def test_optional_libraries_cover_pyproject():
    extras = _project()["optional-dependencies"]
    wanted = {_name_and_min(s)[0] for k, v in extras.items() if k != "dev" for s in v}
    listed = {name.lower() for name, _o, _w in R.OPTIONAL} | {n.lower() for n, _o, _w in R.CORE}
    assert wanted <= listed, wanted - listed


def test_about_text():
    text = R.about_text()
    assert text.startswith("Python ") and "Needed:" in text and "Optional" in text
    assert "PySide6" in text and "cartopy" in text and "shapely" in text


def test_set_aside_for_1_0_0(monkeypatch):
    """Exercises and the advanced script: kept, switched off unless asked for."""
    from esdtools.core import features as F
    for env in (F.EXERCISES_ENV, F.ADVANCED_SCRIPT_ENV):
        monkeypatch.delenv(env, raising=False)
    assert not F.exercises_enabled() and not F.advanced_script_enabled()
    monkeypatch.setenv(F.EXERCISES_ENV, "1")
    assert F.exercises_enabled()
    src = open(os.path.join(ROOT, "src", "esdtools", "app", "pages.py")).read()
    assert "hidden=not _features.exercises_enabled()" in src
