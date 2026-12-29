"""core/settings.py: the preferences store works without Qt, and tells its listeners."""
import sys

from esdtools.core import settings


def test_defaults_without_pyside6(monkeypatch):
    # A script using the core modules on their own: no PySide6.
    monkeypatch.setitem(sys.modules, "PySide6.QtCore", None)
    assert settings._qs() is None
    assert settings.get("save_dpi") == settings.DEFAULTS["save_dpi"]
    seen = []
    monkeypatch.setattr(settings, "_listeners", [])
    settings.on_change(lambda: seen.append(1))
    settings.on_change(seen.clear)            # (added once each)
    settings.on_change(seen.clear)
    assert len(settings._listeners) == 2
    settings._listeners.pop()
    settings.put("save_dpi", 300)             # nowhere to keep it: still the default
    settings.reset_all()
    settings.apply_startup_policy()
    assert seen == [1, 1]
    assert settings.get("save_dpi") == 200


def test_no_widgets_in_core():
    src = open(settings.__file__, encoding="utf-8").read()
    assert "QtWidgets" not in src and "ScrollGuard(" not in src
