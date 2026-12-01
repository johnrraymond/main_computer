"""Explicit module storage for a closed, typed synchronous program.

One heap record is allocated before the entry call and threaded through all
known functions. This is a native lowering, not a Python runtime fallback.
Imports, escaping functions, reflection, and dynamic scopes are deliberately
outside this first storage implementation. Initializers are evaluated once in
source order; the supported domain is scalar and homogeneous nonempty lists.
"""
from __future__ import annotations
import ast
import copy
from .syntax import TranslationError
from . import native_scalar as scalar


def lower(source, filename):
    tree = ast.parse(source, filename)
    assignments = [n for n in tree.body if isinstance(n, (ast.Assign, ast.AnnAssign))]
    functions = [n for n in tree.body if isinstance(n, ast.FunctionDef)]
    if not assignments or not any(n.name == 'main' for n in functions):
        return source
    # Preserve the legacy emitter for its existing exact single-entry case.
    if len(functions) == 1 and all(isinstance(n, ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and
            isinstance(n.value, ast.Constant) and type(n.value.value) in (int, bool, str)
            for n in assignments) and {n.targets[0].id for n in assignments if len(n.targets)==1 and isinstance(n.targets[0],ast.Name)} == {x for n in ast.walk(functions[0]) if isinstance(n,ast.Global) for x in n.names}:
        return source
    # Reviewed host imports remain real runtime effects. Canonicalize direct
    # Path imports before type analysis, never execute an import or initializer.
    def host_import(n):
        return isinstance(n,ast.Import) and all(a.name in {'os','pathlib','hashlib'} for a in n.names) or isinstance(n,ast.ImportFrom) and n.module=='pathlib' and not n.level and all(a.name in ('Path','PurePosixPath') for a in n.names)
    if any(not isinstance(n, (ast.Assign, ast.AnnAssign, ast.FunctionDef)) and not host_import(n) and
           not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str))
           and not (isinstance(n, ast.ImportFrom) and n.module == '__future__' and not n.level
                    and all(a.name == 'annotations' and not a.asname for a in n.names)) for n in tree.body):
        return source
    try:compile(source,filename,'exec')  # syntax/scope validation, never execution
    except SyntaxError as exc:raise TranslationError(str(exc),source=filename) from exc
    def fail(node, msg):
        raise TranslationError('module state: ' + msg, node, filename)
    scalar.normalize_paths(tree,fail)
    imports=[n for n in tree.body if host_import(n)]
    all_aliases={a.asname or a.name:a.name for n in imports for a in n.names}
    if len(all_aliases)!=sum(len(n.names) for n in imports):fail(tree,'duplicate host import')
    aliases={}
    names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {a.arg for a in ast.walk(tree) if isinstance(a, ast.arg)} | {f.name for f in functions}
    cls, state = 'PyModuleState', 'py_module_state'
    if cls in names or state in names:
        fail(tree, 'reserved state identifier')
    signatures = {f.name for f in functions}
    if len(signatures) != len(functions):
        fail(tree, 'duplicate function binding')
    fields = {}
    initializers = []
    def kind(n):
        if isinstance(n, ast.Constant) and type(n.value) in (int, str, bool):
            return type(n.value).__name__
        if isinstance(n, ast.Name) and n.id in fields:
            return fields[n.id]
        if isinstance(n, ast.List) and n.elts:
            ks = {kind(x) for x in n.elts}
            if len(ks) == 1 and next(iter(ks)) in ('int', 'str', 'bool'):
                return 'list[' + next(iter(ks)) + ']'
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, (ast.UAdd, ast.USub)) and kind(n.operand) == 'int':
            return 'int'
        if isinstance(n, ast.BinOp):
            a,b = kind(n.left),kind(n.right)
            if a == b == 'int' and isinstance(n.op, (ast.Add, ast.Sub, ast.Mult)):
                return 'int'
            if a == b == 'str' and isinstance(n.op, ast.Add):
                return 'str'
        result=scalar.scalar_initializer_type(n,aliases,kind)
        if result is not None:return result
        fail(n, 'initializer needs supported ordered scalar/list or reviewed host expression')
    def attr(name, ctx=ast.Load()):
        return ast.Attribute(value=ast.Name(id=state, ctx=ast.Load()), attr=name, ctx=ctx)
    class Init(ast.NodeTransformer):
        def visit_Name(self, n):
            return ast.copy_location(attr(n.id), n) if n.id in fields else n
    # Re-read assignments: the path import canonicalizer may have replaced nodes.
    assignments=[n for n in tree.body if isinstance(n,(ast.Assign,ast.AnnAssign))]
    functions=[n for n in tree.body if isinstance(n,ast.FunctionDef)]
    for n in tree.body:
        if n in imports:
            aliases.update({a.asname or a.name:a.name for a in n.names})
            continue
        if not isinstance(n,(ast.Assign,ast.AnnAssign)):continue
        targets = n.targets if isinstance(n, ast.Assign) else [n.target]
        if len(targets)!=1 or not isinstance(targets[0], ast.Name) or n.value is None:
            fail(n, 'initializer must bind one name')
        name = targets[0].id
        if name in fields or name in signatures or name in all_aliases or name.startswith('__') or name=='str' and all_aliases:
            fail(n, 'duplicate, reflective or reserved module binding')
        typ = kind(n.value)
        if isinstance(n, ast.AnnAssign) and ast.unparse(n.annotation) != typ:
            fail(n, 'initializer annotation differs from supported value type')
        value = Init().visit(copy.deepcopy(n.value))
        fields[name] = typ
        initializers.append(ast.Assign(targets=[attr(name, ast.Store())], value=value))
    parents = {child: parent for parent in ast.walk(tree) for child in ast.iter_child_nodes(parent)}
    for f in functions:
        if f.decorator_list or any(isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda, ast.Nonlocal, ast.Import, ast.ImportFrom, ast.Delete, ast.Yield, ast.YieldFrom, ast.Await, ast.comprehension)) and n is not f for n in ast.walk(f)):
            fail(f, 'dynamic scope, decorators or imports need full module runtime')
        for n in ast.walk(f.args):
            if isinstance(n, ast.Name) and n.id in fields:
                fail(n, 'definition-time reference to module state not supported')
        if f.returns and any(isinstance(n, ast.Name) and n.id in fields for n in ast.walk(f.returns)):
            fail(f, 'definition-time return annotation uses module state')
        if any(isinstance(n,ast.Global) and n not in f.body for n in ast.walk(f)):
            fail(f,'conditional global statement needs lexical scope normalization')
        declared = {x for n in ast.walk(f) if isinstance(n, ast.Global) for x in n.names}
        if declared - fields.keys():
            fail(f, 'global declaration has no initialized storage')
        local = {a.arg for a in ast.walk(f.args) if isinstance(a, ast.arg)} | {n.id for n in ast.walk(f) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Store)} | {n.name for n in ast.walk(f) if isinstance(n, ast.ExceptHandler) and n.name}
        local -= declared
        if local & signatures:
            fail(f, 'local binding shadows statically linked function')
        class Rewrite(ast.NodeTransformer):
            def visit_Global(self, n):
                return None
            def visit_Name(self, n):
                if n.id in signatures:
                    p = parents.get(n)
                    if not isinstance(p, ast.Call) or p.func is not n or n.id == 'main':
                        fail(n, 'entry or callable escapes direct invocation')
                if n.id in fields and n.id not in local:
                    return ast.copy_location(attr(n.id, n.ctx), n)
                return n
            def visit_Call(self, n):
                n = self.generic_visit(n)
                if isinstance(n.func, ast.Name) and n.func.id in signatures:
                    n.args.insert(0, ast.Name(id=state,ctx=ast.Load()))
                return n
        # Rewrite the bodies only: defaults belong to the definition scope.
        f.body = [r for stmt in f.body if (r := Rewrite().visit(stmt)) is not None]
        if not f.body:
            f.body = [ast.Pass()]
        if f.name == 'main':
            if f.args.args or f.args.posonlyargs or f.args.kwonlyargs or f.args.vararg or f.args.kwarg:
                fail(f, 'entry must take no arguments')
            f.body.insert(0, ast.Assign(targets=[ast.Name(id=state,ctx=ast.Store())],value=ast.Call(func=ast.Name(id=cls,ctx=ast.Load()),args=[],keywords=[])))
        else:
            params=f.args.posonlyargs if f.args.posonlyargs else f.args.args
            params.insert(0, ast.arg(arg=state, annotation=ast.Name(id=cls,ctx=ast.Load())))
    # Constructor owns actual allocations and assignments, in source order.
    decl = ast.parse('class '+cls+':\n    def __init__(self) -> None:\n        pass\n').body[0]
    ctor = decl.body[0]
    class Self(ast.NodeTransformer):
        def visit_Name(self,n):
            if n.id == state: n.id='self'
            return n
    ctor.body = [Self().visit(n) for n in initializers]
    decl.body = [ast.AnnAssign(target=ast.Name(id=k,ctx=ast.Store()),annotation=ast.parse(v,mode='eval').body,value=None,simple=1) for k,v in fields.items()] + [ctor]
    tree.body = [*imports, decl, *functions]
    return ast.unparse(ast.fix_missing_locations(tree))+'\n'
