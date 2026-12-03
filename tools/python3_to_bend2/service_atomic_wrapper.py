"""Closed-world lowering of a transactional method decorator.

The wrapper invokes the original body inside the store's atomic callback.
Only the exact supported decorator shape is lowered; metadata/introspection
and arbitrary decorator factories remain unsupported.
"""
import ast
import copy
from .syntax import TranslationError

_TEMPLATE = ast.parse('''def decorate(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        atomic = getattr(self.store, "atomic", None)
        if callable(atomic):
            return atomic(lambda: method(self, *args, **kwargs))
        return method(self, *args, **kwargs)
    return wrapped
''').body[0]


def _shape(node):
    node = copy.deepcopy(node)
    for n in ast.walk(node):
        if isinstance(n, ast.FunctionDef):
            n.returns = None
            if n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant) and isinstance(n.body[0].value.value, str):
                n.body.pop(0)
        if isinstance(n, ast.arg):
            n.annotation = None
    node.name = 'decorate'
    return ast.dump(node)


def lower(tree, path):
    # Apply only to a source-declared, statically used wrapper, not a name-
    # based replacement of the transaction implementation.
    candidates = [n for n in tree.body if isinstance(n, ast.FunctionDef) and _shape(n) == _shape(_TEMPLATE)]
    if not candidates:
        return tree
    if len(candidates) != 1:
        raise TranslationError('ambiguous atomic decorator factory', source=path)
    factory = candidates[0]
    imports = [n for n in tree.body if isinstance(n, ast.ImportFrom) and n.module == 'functools' and not n.level and len(n.names) == 1 and n.names[0].name == 'wraps' and n.names[0].asname is None]
    if len(imports) != 1:
        raise TranslationError('atomic wrapper requires original functools.wraps', factory, path)
    methods = [(c, m) for c in tree.body if isinstance(c, ast.ClassDef) for m in c.body if isinstance(m, ast.FunctionDef) and len(m.decorator_list) == 1 and isinstance(m.decorator_list[0], ast.Name) and m.decorator_list[0].id == factory.name]
    allowed = {m.decorator_list[0] for _, m in methods} | {n for n in ast.walk(factory) if isinstance(n, ast.Name) and n.id == 'wraps'}
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and n.id in (factory.name, 'wraps') and n not in allowed:
            raise TranslationError('atomic decorator escapes static method declaration', n, path)
        if isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and n is not factory and n.name in (factory.name,'wraps') or isinstance(n,ast.arg) and n.arg in (factory.name,'wraps'):
            raise TranslationError('atomic decorator binding redefined', n, path)
        if isinstance(n, ast.Attribute) and n.attr in ('__wrapped__','__signature__'):
            raise TranslationError('atomic decorator metadata reflection not lowered', n, path)
    if not methods:
        return tree
    reserved={n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)} | {n.name for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.ClassDef))}
    for c,m in methods:
        private='_py3_atomic_body_'+c.name+'_'+m.name
        if private in reserved or m.name.startswith('__'):
            raise TranslationError('atomic method body name collision',m,path)
        original=copy.deepcopy(m);original.name=private;original.decorator_list=[]
        wrapper=ast.parse(f'''def {m.name}(self, *args, **kwargs):
    atomic = getattr(self.store, "atomic", None)
    def invoke_body():
        return self.{private}(*args, **kwargs)
    if callable(atomic):
        return atomic(invoke_body)
    return invoke_body()
''').body[0]
        ast.increment_lineno(wrapper,m.lineno-1)
        i=c.body.index(m);c.body[i:i+1]=[original,wrapper]
    tree.body=[n for n in tree.body if n is not factory and n is not imports[0]]
    return ast.fix_missing_locations(tree)
