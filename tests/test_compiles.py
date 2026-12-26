"""Every Python file of Plot Studio compiles: a slip such as an
unexpected indent in a module only imported when a window opens (Colormap
Studio's plug-in, tools/colormap_plugin.py) is caught here, not by the
user. Compiled in memory with Python's own compile(), nothing written:
https://docs.python.org/3/library/functions.html#compile"""
from __future__ import annotations

import os

ROOT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src")


def test_every_module_compiles():
    bad = []
    n = 0
    for folder, _dirs, files in os.walk(ROOT):
        for name in files:
            if not name.endswith(".py"):
                continue
            path = os.path.join(folder, name)
            n += 1
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
            try:
                compile(text, path, "exec", dont_inherit=True)
            except SyntaxError as exc:
                bad.append(f"{os.path.relpath(path, ROOT)}:{exc.lineno}: {exc.msg}")
    assert n > 50, n
    assert not bad, "\n".join(bad)
