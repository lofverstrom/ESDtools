"""Map › Gridlines & labels › Labels settings: the halo's width is the one set."""
import copy

from esdtools.maps import codegen as cg


def _state(**labels):
    st = copy.deepcopy(cg.default_state())
    st["content"]["label_style"] = dict(st["content"].get("label_style") or {}, box="halo",
                                        **labels)
    return st


def test_the_halo_takes_its_width():
    for width in (0.1, 2.0, 7.5):
        st = _state(halo_width=width)
        assert cg.label_spec(st["content"])["halo_width"] == width
        code = "\n".join(cg.label_look_lines(st, on_map=True))
        assert f"withStroke(linewidth={width:g}," in code
    assert cg.label_spec(_state(halo_width=99)["content"])["halo_width"] == 20.0
    assert cg.label_spec(_state()["content"])["halo_width"] == 3.0
