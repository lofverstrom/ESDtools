"""core/grading.py: a plot boiled down to facts, compared with the solution's."""
from esdtools.core import exercise as EX
from esdtools.core import grading as G


def _doc(**layer):
    raw = {"path": "/a/b/sst.nc", "variable": "sst", "plot_type": "filled",
           "view": "map", "time_index": 0, "settings": {}}
    raw.update(layer)
    return {"layers": [raw], "map": {"projection": "Robinson",
                                     "params": {"central_longitude": 180.0}, "zoom": 1.0},
            "figure": {"titles": {"center": "Winter SST"}}}


def test_facts_in_words():
    f = G.facts(_doc(settings={"cmap": "RdBu_r"}, level_index=2, time_index=5))
    assert f["layers"].value == 1
    assert f["layer1.file"].value == "sst.nc"
    assert f["layer1.drawn"].value == "Filled"
    assert f["layer1.colors"].value == "RdBu (reversed)"
    assert f["layer1.time"].value == 6 and f["layer1.level"].value == 3
    assert f["layer1.levels"].value.startswith("automatic")
    assert f["map.projection"].value == "Robinson"
    assert f["titles"].value["center"] == "Winter SST"


def test_vectors_and_typed_levels():
    f = G.facts(_doc(v_variable="v", variable="u", vector_style="barbs"))
    assert f["layer1.variable"].value == "u / v" and f["layer1.drawn"].value == "Barbs"
    assert "layer1.colors" not in f
    f = G.facts(_doc(plot_type="contour", settings={"range": "manual",
                                                    "levels_text": "0, 5,  10"}))
    assert f["layer1.levels"].value == "typed: 0 5 10"


def test_same_with_tolerances():
    assert G.same("RdBu", " rdbu ")
    assert G.same({"central_longitude": 180.4}, {"central_longitude": 180.0}, tol=1.0)
    assert not G.same({"central_longitude": 170.0}, {"central_longitude": 180.0}, tol=1.0)
    assert G.same(2.1, 2.0, rtol=0.1) and not G.same(3, 2)
    assert not G.same(None, 1)


def test_grade_by_task():
    ex = EX.Exercise(tasks=[EX.Task("a", checks=["layer1.variable", "map.projection"]),
                            EX.Task("b", checks=["layer2.variable"])])
    sol = _doc()
    mine = _doc(variable="tos")
    res = G.grade(ex, mine, sol)
    assert [c.ok for c in res[0].checks] == [False, True]
    assert res[0].checks[0].mine == "tos" and res[0].checks[0].solution == "sst"
    assert res[1].checks[0].solution == "not in the solution"
    assert G.score(res) == (1, 3)
    html = G.report_html("x.pstudio", ex, res, None)
    assert "1 of 3" in html and "tos" in html


def test_progress_merge():
    a = EX.Progress(hints_shown={0: 1}, done=[0], notes={0: "old"})
    a.merge(EX.Progress(hints_shown={0: 2, 1: 1}, done=[1], notes={-1: "new"}), newer=True)
    assert a.hints_shown == {0: 2, 1: 1} and a.done == [1] and a.notes == {-1: "new"}
    b = EX.Progress(hints_shown={0: 3}, done=[0])
    b.merge(EX.Progress(hints_shown={0: 1}, done=[2], notes={1: "n"}))
    assert b.hints_shown == {0: 3} and b.done == [0, 2] and b.notes == {1: "n"}


def test_ident_ignores_the_file():
    ex = EX.Exercise(title="t", tasks=[EX.Task("a", "b")])
    other = EX.Exercise(title="t", tasks=[EX.Task("a", "b", ["h"])], path="/x/y.exercise")
    assert ex.ident() == other.ident()
    assert ex.ident() != EX.Exercise(title="u", tasks=[EX.Task("a", "b")]).ident()
