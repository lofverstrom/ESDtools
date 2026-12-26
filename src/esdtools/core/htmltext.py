"""
htmltext.py

escape(text): text made safe to show in Qt's rich text (& < > " ').

The standard library's html.escape does the same, but importing the html
package also loads html.entities, a table of over 2000 named characters:
about 20 ms at startup for an escape that needs five of them.

Borrowed: the body is CPython's html.escape
(https://github.com/python/cpython/blob/main/Lib/html/__init__.py), unchanged.
"""


def escape(s: str, quote: bool = True) -> str:
    """Replace &, < and > (and, with `quote`, " and ') with HTML-safe sequences."""
    s = s.replace("&", "&amp;")      # must be done first
    s = s.replace("<", "&lt;")
    s = s.replace(">", "&gt;")
    if quote:
        s = s.replace('"', "&quot;")
        s = s.replace('\'', "&#x27;")
    return s
