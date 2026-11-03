"""Run a restricted Python function in a resource-limited child process."""
import ast
import json
import os
import subprocess
import sys
import tempfile

BUILTINS = ("abs", "sum", "len", "min", "max", "range", "enumerate", "zip",
            "next", "sorted", "list", "int", "bool", "all", "any")
NODES = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.Assign,
    ast.For, ast.If, ast.Break, ast.Continue, ast.Name, ast.Load, ast.Store, ast.Constant,
    ast.List, ast.Tuple, ast.ListComp, ast.GeneratorExp, ast.comprehension, ast.Call,
    ast.keyword, ast.Subscript, ast.Slice, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare,
    ast.IfExp, ast.Add, ast.Sub, ast.Mult, ast.Mod, ast.FloorDiv, ast.USub, ast.UAdd, ast.Not,
    ast.And, ast.Or, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE, ast.In, ast.NotIn,
)
CHILD = """
import builtins, json, resource, sys
resource.setrlimit(resource.RLIMIT_CPU, (1, 1))
import ast, operator
payload = json.load(sys.stdin)
remaining = 10000
def bounded_iter(values):
    global remaining
    for value in values:
        remaining -= 1
        if remaining < 0:
            raise ValueError('iteration budget')
        yield value
def bounded_range(*args):
    values = range(*args)
    if len(values) > 128:
        raise ValueError('range budget')
    return values
def bounded_op(name, a, b):
    if type(a) is int and type(b) is int:
        if max(a.bit_length(), b.bit_length()) > 256:
            raise ValueError('integer budget')
        return getattr(operator, 'mul' if name == 'mult' else name)(a, b)
    if name == 'add' and type(a) is type(b) and type(a) in (list, tuple) and len(a)+len(b) <= 128:
        return a + b
    raise ValueError('unsupported operands')
class Limits(ast.NodeTransformer):
    def visit_For(self, node):
        self.generic_visit(node)
        node.iter = ast.Call(ast.Name('_iter', ast.Load()), [node.iter], [])
        return node
    visit_comprehension = visit_For
    def visit_BinOp(self, node):
        self.generic_visit(node)
        return ast.Call(ast.Name('_op', ast.Load()),
                        [ast.Constant(type(node.op).__name__.lower()), node.left, node.right], [])
scope = {'__builtins__': {name: getattr(builtins, name) for name in payload['builtins']},
         '_iter': bounded_iter, '_op': bounded_op, 'range': bounded_range}
tree = ast.fix_missing_locations(Limits().visit(ast.parse(payload['source'])))
exec(compile(tree, '<repair>', 'exec'), scope)
value = scope['repair'](payload['input'])
if type(value) not in (int, list) or (type(value) is list and
        (len(value) > 128 or any(type(x) is not int for x in value))):
    raise ValueError('invalid output')
print(json.dumps(value))
"""


def validate(source, max_bytes):
    if type(source) is not str or len(source.encode()) > max_bytes:
        raise ValueError("Invalid patch size")
    tree = ast.parse(source)
    if len(tree.body) != 1 or not isinstance(tree.body[0], ast.FunctionDef):
        raise ValueError("Expected one function")
    fn = tree.body[0]
    if (fn.name != "repair" or fn.decorator_list or fn.returns or fn.type_params
            or fn.args.posonlyargs or fn.args.kwonlyargs or fn.args.defaults
            or fn.args.vararg or fn.args.kwarg or [a.arg for a in fn.args.args] != ["xs"]
            or fn.args.args[0].annotation):
        raise ValueError("Expected repair(xs)")
    for node in ast.walk(tree):
        if type(node) not in NODES or (isinstance(node, ast.FunctionDef) and node is not fn):
            raise ValueError("Unsupported syntax")
        if isinstance(node, ast.Subscript) and isinstance(node.ctx, ast.Store):
            raise ValueError("Subscript mutation is forbidden")
        if isinstance(node, ast.Name) and node.id.startswith("_"):
            raise ValueError("Private names are forbidden")
        if isinstance(node, ast.Constant) and type(node.value) not in (int, bool, type(None)):
            raise ValueError("Unsupported literal")
        if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name) or node.func.id not in BUILTINS):
            raise ValueError("Unsupported call")


def score(source, cases, max_bytes=4096):
    try:
        validate(source, max_bytes)
    except (SyntaxError, ValueError, RecursionError):
        return {"valid_patch": False, "passed": 0, "total": len(cases)}
    passed = 0
    with tempfile.TemporaryDirectory(prefix="repair-score-") as directory:
        for xs, expected in cases:
            payload = json.dumps({"source": source, "input": xs, "builtins": BUILTINS})
            try:
                run = subprocess.run([sys.executable, "-I", "-S", "-c", CHILD], input=payload,
                                     cwd=directory, env={}, text=True, capture_output=True, timeout=2)
                actual = json.loads(run.stdout) if run.returncode == 0 else None
                passed += type(actual) is type(expected) and actual == expected
            except (subprocess.TimeoutExpired, ValueError):
                continue
    return {"valid_patch": True, "passed": passed, "total": len(cases)}
