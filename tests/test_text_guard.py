"""A title or label whose LaTeX matplotlib can't read is drawn as typed, and
the rest of the figure still draws (render/figure.py guard_text)."""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))


def test_bad_latex_is_shown_as_typed():
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    from matplotlib.figure import Figure

    from esdtools.render.figure import guard_text, safe_text, text_notes
    fig = Figure()
    FigureCanvasAgg(fig)
    ax = fig.add_subplot()
    ax.set_xlabel(r"Longitude ($\degrees$E)")
    ax.set_ylabel(r"Latitude ($^\circ$N)")
    notes = guard_text(fig)
    fig.canvas.draw()                                    # no longer raises
    assert ax.get_xlabel() == r"Longitude (\$\degrees\$E)"
    assert ax.get_ylabel() == r"Latitude ($^\circ$N)", "good LaTeX is left alone"
    assert len(notes) == 1 and r"\degrees" in notes[0] and text_notes() == notes
    assert safe_text(r"$\degrees$") == r"\$\degrees\$" and safe_text("a $x$") == "a $x$"
