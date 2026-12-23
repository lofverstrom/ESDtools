"""No function imports a name over one the module has already (a different
thing of the same name): Python then treats the name as the function's own
everywhere in it, and a branch that meant the module's raises
UnboundLocalError (as fields._draw_field did for a gridded curvilinear
layer, its `from ... import cells as _cells` hiding the module's _cells)."""
import ast
import pathlib

SRC = pathlib.Path(__file__).resolve().parents[1] / "src"


def _source(node, alias):
    if isinstance(node, ast.Import):
        return alias.name
    return f"{'.' * node.level}{node.module}.{alias.name}"


def test_no_local_import_hides_a_module_name():
    found = []
    for path in SRC.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        top = {}
        for n in tree.body:
            if isinstance(n, (ast.Import, ast.ImportFrom)):
                for a in n.names:
                    top[(a.asname or a.name).split(".")[0]] = _source(n, a)
            elif isinstance(n, (ast.FunctionDef, ast.ClassDef)):
                top[n.name] = "def"
            elif isinstance(n, ast.Assign):
                for t in n.targets:
                    if isinstance(t, ast.Name):
                        top[t.id] = "assign"
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for n in ast.walk(fn):
                if not isinstance(n, (ast.Import, ast.ImportFrom)):
                    continue
                for a in n.names:
                    name = (a.asname or a.name).split(".")[0]
                    same = isinstance(n, ast.Import) and a.asname is None \
                        and top.get(name) == a.name.split(".")[0]
                    if name in top and top[name] != _source(n, a) and not same:
                        found.append(f"{path.relative_to(SRC)}:{n.lineno} {fn.name}: {name}")
    assert not found, found
