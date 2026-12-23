"""Every $NAME in the application stylesheet (ui/theme.build_qss) is a
setting of ui/theme.py: one that was removed leaves "$NAMEpx" in the
stylesheet, and Qt says only "Could not parse application stylesheet"."""
import inspect
import re

from esdtools.ui import theme


def test_every_stylesheet_name_is_a_setting():
    names = {k for k, v in vars(theme).items() if k.isupper() and isinstance(v, (str, int))}
    source = inspect.getsource(theme.build_qss)
    # (and the icons' paths, added in build_qss itself: "CHEVRON": ...)
    names |= set(re.findall(r'"([A-Z][A-Z0-9_]*)":', source))
    missing = set()
    for token in set(re.findall(r"\$([A-Z][A-Z0-9_]*)", source)):
        # (filled longest name first: $FSpx is FS then "px")
        if not any(token.startswith(n) for n in names):
            missing.add(token)
    assert not missing, f"not settings of ui/theme.py: {sorted(missing)}"
