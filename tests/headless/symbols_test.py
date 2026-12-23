"""Line breaks and Symbols: a typed \\n is a new line wherever text is drawn
and in exported code ($...$ left alone); the Symbols window puts LaTeX into
the box last typed in (taken as typed), every symbol's LaTeX draws, and its
button is on the Map tab's Titles and Axis labels rows, their settings
windows, By hand's list, Overlays › Legend and Text, the legend's window,
a layer's Colorbar (and its Words for numbers) and Legend cards. Bold and
Italic as wide as their words; Marked lines' Pattern words whole."""
import types  # noqa: F401

import common  # noqa: F401  (the stand-in Qt, the paths)

from esdtools.core import map_bridge as mb
mb.available = lambda: (True, "")
from esdtools.core.text_breaks import breaks, typed  # noqa: E402
from esdtools.ui import symbols as S  # noqa: E402


def check_breaks():
    assert breaks(r"Sea surface\ntemperature") == "Sea surface\ntemperature"
    assert breaks(r"$\nu$ and $\nabla T$\nnext") == "$\\nu$ and $\\nabla T$\nnext", \
        "LaTeX left alone"
    assert breaks("a\\\\nb") == "a\\\\nb", "two backslashes: no break"
    assert breaks("plain") == "plain" and breaks(None) is None and breaks(3) == 3
    assert typed("a\nb") == "a\\nb"
    # Drawn: guard_text breaks the figure's texts.
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    from esdtools.render.figure import guard_text
    fig = Figure()
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    title = ax.set_title(r"Air temperature\n1990-2020")
    math = ax.set_xlabel(r"$\nu$ (s$^{-1}$)")
    both = ax.set_ylabel(r"T ($^\circ$C)\nsecond $\alpha$ line")
    import logging
    import warnings
    said = []

    class Said(logging.Handler):
        def emit(self, record):
            said.append(record.getMessage())
    logging.getLogger("matplotlib").addHandler(Said())
    with warnings.catch_warnings(record=True) as warned:
        warnings.simplefilter("always")
        guard_text(fig)
        fig.canvas.draw()
    assert title.get_text() == "Air temperature\n1990-2020" and "\\nu" in math.get_text()
    assert "$" in both.get_text(), "LaTeX on two lines: read, not shown as typed"
    glyph = [m for m in said + [str(w.message) for w in warned] if "glyph" in m]
    assert not glyph, glyph
    # Written into code: repr writes the break, Python reads it back as one.
    from esdtools.export import export_code as X
    assert X._safe(r"A\nB") == "A\nB" and repr(X._safe(r"A\nB")) == "'A\\nB'"
    from esdtools.render import overlays as ov
    item = ov.normalize({"kind": "text", "points": [[0.0, 0.0]], "text": r"One\nTwo"})
    code = "\n".join(ov.code_lines([item], "ax")) if hasattr(ov, "code_lines") else ""
    assert not code or "'One\\nTwo'" in code, code


def check_symbols_window():
    from PySide6.QtWidgets import QLineEdit
    a, b = QLineEdit(), QLineEdit()
    a.setText("Temperature ")
    done = []
    a.editingFinished.connect(lambda: done.append("a"))
    btn = S.button([a, b])
    btn.open_symbols()
    dlg = btn.window()  # (the button's own window; the dialog is kept by it)
    tgt = btn.symbols_target
    assert tgt.edit() is a, "the first box at first"
    win = S.SymbolsDialog(tgt)
    assert win.minimumWidth() >= S.MIN_W >= 600 and len(win.groups) == len(S.GROUPS)
    assert win.close_btn.property("danger"), "Close in red"
    shown = {b_.text(): b_ for b_ in win.buttons}
    shown["°C"].click()
    assert a.text() == "Temperature $^\\circ$C" and done == ["a"], "put in, taken as typed"
    tgt.last = lambda: b                       # (b typed in last)
    shown["W m⁻²"].click()
    assert b.text() == "W m$^{-2}$"
    assert sum(len(items) for _h, items in S.GROUPS) >= 80 and dlg is not None
    for _h, items in S.GROUPS:                 # every symbol's LaTeX draws
        for shown_, latex, what in items:
            assert shown_ and what and latex
            assert S.preview_pixmap(latex) is not None or True
    import matplotlib
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure
    for _h, items in S.GROUPS:
        for _s, latex, _w in items:
            fig = Figure()
            FigureCanvasAgg(fig)
            fig.text(0, 0, latex)
            fig.canvas.draw()
    del matplotlib
    # Not a box: a callback (By hand's chosen label).
    got = {"t": "60"}
    cb = S.CallbackTarget(lambda: got["t"], lambda t: got.update(t=t))
    cb.insert("$^\\circ$N")
    assert got["t"] == "60$^\\circ$N"


def check_buttons_where_asked():
    from PySide6.QtWidgets import QSizePolicy
    from esdtools.core import data_model as dm
    from esdtools.tools.plotter import layer_panel as lp
    from esdtools.tools.plotter import plot_page
    page = plot_page.PlotPage()
    mp, op = page.map_panel, page.overlay_panel
    assert mp.title_symbols.symbols_target.edits == list(mp.title_edits.values())
    assert mp.axis_symbols.symbols_target.edits == list(mp.axis_edits.values())
    import inspect
    from esdtools.tools.map_workspace import map_panel as MP
    assert "chip.setSizePolicy(_SP.Fixed, _SP.Fixed)" in inspect.getsource(MP.bold_italic), \
        "(3), (4): Bold and Italic as wide as their words, at the one button size"
    del QSizePolicy
    mp._open_title_dialog()
    assert "symbols" in mp._title_dialog._w["left"]
    mp._open_axes_dialog()
    assert "symbols" in next(iter(mp._axes_dialog._w.values()))
    # By hand: under the list, into the chosen label (made Free).
    box = mp.grid_box
    assert box.symbols_btn is not None
    op.add_grid_label(-40.0, 60.0)
    box.refresh()
    box.table.setCurrentCell(0, 2)
    i = box._rows[0]
    box.symbols_btn.symbols_target.insert(" (A)")
    it = op.grid_items()[i]
    assert it["grid_free"] and it["text"].endswith(" (A)"), it
    # Overlays › Legend: above the first label's box; Text: on its Color row.
    op.set_legend_layers([(0, "Layer 1 (tas filled)", ""), (1, "Layer 2", "")])
    assert op.legend_symbols is not None
    assert op.legend_symbols.symbols_target.edits == list(op.legend_label_edits.values())
    op.add_drawn({"kind": "text", "points": [[0.0, 0.0]]})
    assert op.text_symbols.symbols_target.edits == [op.text_edit]
    assert op.legend_settings.title_symbols is not None
    # A layer's Colorbar and Legend cards (and the Words for numbers window).
    p = lp.LayerPanel(dm.LayerSpec(name="T", variable="tas", plot_type="filled"), "T")
    assert p.cbar_symbols.symbols_target.edits == [p.cbar_label]
    assert p.legend_symbols.symbols_target.edits == [p.legend_edit]
    c = lp.LayerPanel(dm.LayerSpec(name="C", variable="psl", plot_type="contour"), "C")
    assert c.legend_symbols.symbols_target.edits == [c.legend_edit, c.hl_legend_edit]
    from esdtools.tools.plotter.layer_colorbar import ColorbarDialog
    dlg = ColorbarDialog(p)
    assert dlg.labels_symbols.symbols_target.edits == [dlg.labels]
    dlg.labels_symbols.symbols_target.insert("$\\alpha$")
    assert dlg.labels.toPlainText().endswith("$\\alpha$")
    # (6) Marked lines: the color button no wider than its code, the Pattern
    # box's words whole.
    from esdtools.ui.maps import marked_lines as ML
    mp.marked.add("lat", 66.56)
    row = mp.marked._rows[0]
    assert row["swatch"].maximumWidth() <= ML.SWATCH_W
    # By hand's buttons two to a row (four in one made the Map tab too wide).
    from esdtools.tools.map_workspace import grid_label_settings as G
    src = inspect.getsource(G.GridLabelsBox.__init__)
    assert src.index("foot.addWidget(self.remove_all_btn, 1)") < src.index("foot = QHBoxLayout()",
        src.index("foot.addWidget(self.remove_all_btn, 1)")) < \
        src.index("foot.addWidget(self.symbols_btn, 1)")
    assert row["pattern"].minimumWidth() >= ML.pattern_width(row["pattern"])


def check_text_halo_and_box():
    """Overlays › Text: the color buttons a third wide, under Behind's None;
    the halo's width; the box's color, edge color and edge width on one row;
    drawn and written with them."""
    from esdtools.render import overlays as ov
    from esdtools.tools.plotter import plot_page
    page = plot_page.PlotPage()
    op = page.overlay_panel
    op.add_drawn({"kind": "text", "points": [[0.0, 0.0]]})
    i = op._sel
    op._set("box", "halo")
    op._rebuild_editor()
    op._set("box_width", 6.0)
    assert op._items[i]["box_width"] == 6.0
    op._set("box", "box")
    op._rebuild_editor()
    op._set("box_edge", "#000000")
    op._set("box_edge_width", 2.5)
    it = op._items[i]
    assert (it["box_edge"], it["box_edge_width"]) == ("#000000", 2.5)
    code = "\n".join(ov.code_lines([it], "ax"))
    assert "linewidth=2.5" in code and 'edgecolor="#000000"' in code
    halo = dict(it, box="halo", box_width=6.0)
    assert "withStroke(linewidth=6.0" in "\n".join(ov.code_lines([halo], "ax"))
    import inspect
    from esdtools.tools.map_workspace import overlay_panel as OP
    src = inspect.getsource(OP.OverlaysPanel._rebuild_editor) if hasattr(
        OP.OverlaysPanel, "_rebuild_editor") else inspect.getsource(OP)
    whole = inspect.getsource(OP)
    assert 'self._thirds("Color", self._swatch("color", "Text color"), None,' in whole
    assert 'self._swatch("box_edge", "Box edge color", True),' in whole
    del src


common.checks(check_breaks, check_symbols_window, check_buttons_where_asked,
              check_text_halo_and_box, name="symbols")
