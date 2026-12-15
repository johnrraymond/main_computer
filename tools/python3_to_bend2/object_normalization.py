"""Reuse checked-in AST specializers before object lowering.

Only closed subsets are admitted. No interpreter, legacy-backend fallback, or
application-specific substitution is used; generated AST follows the ordinary
object emitter and its error/identity protocol.
"""
import ast
from .syntax import TranslationError
from .normalization import NormalizationPass
from .inheritance import InheritancePass
from .runtime_semantics import RuntimeSemanticPass
from .scopes_async import ScopeAsyncPass


def normalize(tree, path, *, preserve_single_inheritance=False):
    def fail(n, reason):
        raise TranslationError('object normalization: '+reason, n, path)

    def names():
        return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)} | {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))} | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)} | {n.asname or n.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.alias)}

    normal = NormalizationPass(path)
    normal.reserved.update(names())
    semantic = RuntimeSemanticPass(path)
    # Do not rewrite arbitrary groups, or groups with shadowed constructors.
    if any(isinstance(n, ast.TryStar) for n in ast.walk(tree)):
        bound = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del))} | {n.arg for n in ast.walk(tree) if isinstance(n, ast.arg)} | {n.name for n in ast.walk(tree) if isinstance(n, (ast.FunctionDef, ast.ClassDef))} | {n.asname or n.name.split('.')[0] for n in ast.walk(tree) if isinstance(n, ast.alias)} | {n.name for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)}
        if not bound & {'ExceptionGroup','ValueError','TypeError','RuntimeError','KeyError','IndexError','ZeroDivisionError','AssertionError'}:
            tree = ScopeAsyncPass(path)._simple_exception_groups(tree)

    # Closed literal math imports reuse the existing runtime PyInt helper.
    # No dynamic import hook, module object, or arbitrary import is executed.
    math_aliases=set()
    for n in tree.body:
        if isinstance(n,ast.Import):
            math_aliases.update(a.asname or a.name for a in n.names if a.name=='math')
    for fn in [n for n in tree.body if isinstance(n,ast.FunctionDef)]:
        if not fn.body:continue
        first=fn.body[0]
        if (isinstance(first,ast.Assign) and len(first.targets)==1 and isinstance(first.targets[0],ast.Name)
            and isinstance(first.value,ast.Call) and isinstance(first.value.func,ast.Name) and first.value.func.id=='__import__'
            and len(first.value.args)==1 and isinstance(first.value.args[0],ast.Constant) and first.value.args[0].value=='math' and not first.value.keywords):
            alias=first.targets[0].id
            if alias in math_aliases or alias in {a.arg for a in [*fn.args.args,*fn.args.posonlyargs,*fn.args.kwonlyargs]}:fail(first,'literal import shadows binding')
            parents={c:p for p in ast.walk(fn) for c in ast.iter_child_nodes(p)}
            for n in ast.walk(fn):
                if isinstance(n,ast.Name) and n.id==alias and n is not first.targets[0]:
                    p=parents.get(n);q=parents.get(p)
                    if not (isinstance(n.ctx,ast.Load) and isinstance(p,ast.Attribute) and p.value is n and p.attr=='factorial' and isinstance(q,ast.Call) and q.func is p):fail(n,'literal import escapes closed factorial call')
            if any(isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name=='__import__' or isinstance(n,ast.Name) and n.id=='__import__' and isinstance(n.ctx,(ast.Store,ast.Del)) or isinstance(n,ast.arg) and n.arg=='__import__' or isinstance(n,ast.alias) and (n.asname or n.name)=='__import__' for n in ast.walk(tree)):
                fail(first,'shadowed import hook')
            fn.body.pop(0)
            canonical=normal.fresh('math_module')
            for n in ast.walk(fn):
                if isinstance(n,ast.Name) and n.id==alias:n.id=canonical
            tree.body.insert(0,ast.Import(names=[ast.alias(name='math',asname=canonical)]))
            math_aliases.add(canonical)
    if math_aliases:
        parents={c:p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        # Leave other admitted math calls to the native object ABI.
        retained=set(); factorial=False
        for n in ast.walk(tree):
            if isinstance(n,ast.Name) and n.id in math_aliases:
                p=parents.get(n);q=parents.get(p)
                if not (isinstance(n.ctx,ast.Load) and isinstance(p,ast.Attribute) and p.value is n and p.attr in {'factorial','ceil','floor','isfinite','fsum'} and isinstance(q,ast.Call) and q.func is p and len(q.args)==1 and not q.keywords):fail(n,'math binding outside reviewed math calls')
                if p.attr=='factorial':factorial=True
                else:retained.add(n.id)
            if isinstance(n,ast.arg) and n.arg in math_aliases or isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in math_aliases:fail(n,'math binding shadowed')
        if factorial and any(n.startswith('__py11_math_') for n in names()):fail(tree,'reserved math helper name')
        # Extract the shared helper through its original owner; do not run
        # the legacy import pass over unrelated production imports.
        sample=ast.parse('import math\ndef probe(n):return math.factorial(n)')
        semantic._runtime_math(sample)
        helper=next(n for n in sample.body if isinstance(n,ast.FunctionDef) and n.name=='__py11_math_factorial')
        helper.body[:0]=ast.parse('if not isinstance(n,int):\n    raise TypeError("factorial requires an integer")').body
        class MathCalls(ast.NodeTransformer):
            def visit_Call(self,n):
                n=self.generic_visit(n)
                if isinstance(n.func,ast.Attribute) and isinstance(n.func.value,ast.Name) and n.func.value.id in math_aliases and n.func.attr=='factorial':
                    n.func=ast.Name(id=helper.name,ctx=ast.Load())
                return n
        tree=MathCalls().visit(tree)
        body=[]
        for n in tree.body:
            if isinstance(n,ast.Import):
                n.names=[a for a in n.names if a.name!='math' or (a.asname or a.name) in retained]
                if not n.names:continue
            body.append(n)
        # Preserve leading future imports and source declaration order.
        tree.body=body+([helper] if factorial else [])

    # Share the existing lexical-cell and finite suspended-cursor lowerers.
    # Guard their closed subsets before transforming; in particular, the
    # specialized generator factory cannot expose a synthetic class as a
    # general Python generator object or evaluate a side-effecting bound early.
    from .collections import CollectionPass
    collection=CollectionPass(path)
    collection.reserved.update(names())
    mutable=[fn for fn in tree.body if isinstance(fn,ast.FunctionDef) and any(isinstance(n,ast.Nonlocal) for n in ast.walk(fn))]
    if mutable:
        for fn in mutable:
            children=[s for s in fn.body if isinstance(s,ast.FunctionDef)]
            if len(children)!=1:fail(fn,'mutable closure requires one direct local function')
            inner=children[0]
            declarations=[s for s in inner.body if isinstance(s,ast.Nonlocal)]
            if len(declarations)!=1:fail(inner,'mutable closure needs one direct nonlocal declaration')
            captured=set(declarations[0].names)
            outer_args={a.arg for a in [*fn.args.args,*fn.args.posonlyargs,*fn.args.kwonlyargs]}
            outer_stores={n.id for s in fn.body if s is not inner for n in ast.walk(s) if isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del))}
            inner_args={a.arg for a in [*inner.args.args,*inner.args.posonlyargs,*inner.args.kwonlyargs]}
            if captured & (outer_args|inner_args):fail(inner,'mutable capture must have its own dominating initializer')
            if any(isinstance(n,(ast.Lambda,ast.ListComp,ast.SetComp,ast.DictComp,ast.GeneratorExp,ast.ClassDef,ast.Global,ast.NamedExpr,ast.Import,ast.ImportFrom)) for n in ast.walk(fn)):
                fail(fn,'mutable closure needs a closed lexical scope')
            if any(isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load) and n.id in (outer_args|outer_stores)-captured-inner_args for n in ast.walk(inner)):
                fail(inner,'additional lexical captures need general closure environment')
            if any(isinstance(n,ast.Name) and n.id==inner.name for s in fn.body[:fn.body.index(inner)] for n in ast.walk(s)):
                fail(inner,'mutable callable used before definition')
            if inner.name in outer_args|outer_stores:fail(inner,'mutable callable rebound')
            if any(isinstance(n,ast.ExceptHandler) and n.name in captured|{inner.name} for n in ast.walk(fn)):
                fail(fn,'exception alias cannot rebind a shared lexical cell')
            # A capture must be initialized before any earlier source access.
            for name in captured:
                initial=next((i for i,st in enumerate(fn.body) if isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],ast.Name) and st.targets[0].id==name),None)
                if initial is None or any(isinstance(n,ast.Name) and n.id==name for st in fn.body[:initial] for n in ast.walk(st)):
                    fail(fn,'shared capture needs a dominating initial assignment')
            if any(isinstance(n,ast.Name) and isinstance(n.ctx,ast.Del) and n.id in captured for n in ast.walk(fn)):
                fail(fn,'deleting lexical cells requires unbound-cell state')
        tree=collection._nonlocal_cells(tree)

    generators={fn.name:fn for fn in tree.body if isinstance(fn,ast.FunctionDef) and any(isinstance(n,(ast.Yield,ast.YieldFrom)) for n in ast.walk(fn))}
    if generators:
        # The shared range specializer is valid only for a closed, pure stream.
        # The caller may alias a cursor, iterate it or consume it with next();
        # send, throw, close, reflection and arbitrary escaping remain rejected.
        reserved={'range','next',*generators}
        for n in ast.walk(tree):
            if (isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) and n.id in reserved or isinstance(n,ast.arg) and n.arg in reserved or isinstance(n,ast.alias) and (n.asname or n.name.split('.')[0]) in reserved or isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name in {'range','next'}):
                fail(n,'generator factory or iteration builtin shadowed')
            if isinstance(n,(ast.ClassDef,ast.FunctionDef)) and n.name.startswith('Py11Gen_') or isinstance(n,ast.Name) and (n.id.startswith('Py11Gen_') or n.id.startswith('_py11_')) or isinstance(n,ast.arg) and n.arg.startswith('_py11_'):
                fail(n,'reserved generator lowering name')
        for fn in generators.values():
            if len(fn.body)!=1:fail(fn,'general suspended frame not lowered')
            stmt=fn.body[0]
            if isinstance(stmt,ast.For):
                bounds=stmt.iter.args if isinstance(stmt.iter,ast.Call) else []
                params={a.arg for a in fn.args.args}
                if 'self' in params:fail(fn,'generator argument collides with cursor receiver')
                # Arithmetic on the range cursor can be resumed without
                # arbitrary exception/throw/close semantics. Reject other
                # captures or potentially throwing yield expressions here.
                if len(stmt.body)!=1 or not isinstance(stmt.body[0],ast.Expr) or not isinstance(stmt.body[0].value,ast.Yield) or not isinstance(stmt.target,ast.Name):fail(stmt,'unsupported suspended body')
                yielded=stmt.body[0].value.value
                if yielded is None or any(not isinstance(v,(ast.BinOp,ast.Add,ast.Sub,ast.Mult,ast.UnaryOp,ast.USub,ast.UAdd,ast.Name,ast.Load,ast.Constant)) or isinstance(v,ast.Name) and v.id!=stmt.target.id or isinstance(v,ast.Constant) and type(v.value) is not int for v in ast.walk(yielded)):
                    fail(stmt,'yield needs nonthrowing integer cursor arithmetic')
                if not bounds or any(not (isinstance(b,ast.Name) and b.id in params or isinstance(b,ast.Constant) and type(b.value) is int or isinstance(b,ast.UnaryOp) and isinstance(b.op,(ast.USub,ast.UAdd)) and isinstance(b.operand,ast.Constant) and type(b.operand.value) is int) for b in bounds):
                    fail(stmt,'range bound must be a literal or captured argument')
            elif isinstance(stmt,ast.Expr) and isinstance(stmt.value,ast.YieldFrom):
                stream=stmt.value.value
                if not (isinstance(stream,(ast.List,ast.Tuple)) and all(isinstance(x,ast.Constant) and type(x.value) is int for x in stream.elts)):
                    fail(stmt,'only finite literal yield-from delegation is reviewed')
            else:fail(stmt,'general suspended frame not lowered')
        parents={c:p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        top_consumers={n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name not in generators}
        for n in ast.walk(tree):
            if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load) and n.id in generators:
                scope=parents.get(n)
                while scope is not None and not isinstance(scope,(ast.FunctionDef,ast.AsyncFunctionDef,ast.Lambda,ast.ClassDef)):
                    scope=parents.get(scope)
                if scope not in top_consumers:fail(n,'generator use outside closed function consumer')
        for fn in [n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name not in generators]:
            known=set()
            # Definite cursor bindings at direct statement level; reject
            # ambiguous rebinding rather than convert arbitrary generator uses.
            for st in fn.body:
                if isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],ast.Name):
                    rhs=st.value
                    if isinstance(rhs,ast.Call) and isinstance(rhs.func,ast.Name) and rhs.func.id in generators or isinstance(rhs,ast.Name) and rhs.id in known:
                        if st.targets[0].id in known:fail(st,'cursor rebinding needs general generator identity')
                        known.add(st.targets[0].id)
                for n in ast.walk(st):
                    if isinstance(n,ast.ExceptHandler) and n.name in known or isinstance(n,ast.arg) and n.arg in known or isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name in known:
                        fail(n,'generator cursor rebound by nested declaration')
                    if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load) and n.id in generators:
                        p=parents.get(n)
                        if not isinstance(p,ast.Call) or p.func is not n:fail(n,'generator factory escapes as value')
                        q=parents.get(p)
                        if not (isinstance(q,ast.Assign) and q is st and q.value is p and len(q.targets)==1 and isinstance(q.targets[0],ast.Name) or isinstance(q,ast.For) and q.iter is p or isinstance(q,ast.Call) and isinstance(q.func,ast.Name) and q.func.id=='next' and len(q.args)==1 and not q.keywords and isinstance(st,(ast.Return,ast.Assign,ast.Expr)) and st.value is q):
                            fail(n,'generator object escapes closed consumer')
                    if isinstance(n,ast.Name) and n.id in known and isinstance(n.ctx,ast.Load):
                        p=parents.get(n)
                        if not (isinstance(p,ast.Call) and isinstance(p.func,ast.Name) and p.func.id=='next' and len(p.args)==1 and not p.keywords or isinstance(p,ast.For) and p.iter is n or isinstance(p,ast.Assign) and p is st and p.value is n and len(p.targets)==1 and isinstance(p.targets[0],ast.Name)):
                            fail(n,'generator cursor escapes closed consumer')
                    if isinstance(n,ast.Name) and n.id in known and isinstance(n.ctx,(ast.Store,ast.Del)) and not (isinstance(st,ast.Assign) and len(st.targets)==1 and st.targets[0] is n and (isinstance(st.value,ast.Call) and isinstance(st.value.func,ast.Name) and st.value.func.id in generators or isinstance(st.value,ast.Name) and st.value.id in known)):
                        fail(n,'generator cursor rebound')
        tree=collection._yield_from_range(tree)
        semantic._generator_to_loop(tree)
        # The object error ABI takes a message even for empty StopIteration.
        for cls in [n for n in tree.body if isinstance(n,ast.ClassDef) and n.name.startswith('Py11Gen_')]:
            for n in ast.walk(cls):
                if isinstance(n,ast.Raise) and isinstance(n.exc,ast.Call) and isinstance(n.exc.func,ast.Name) and n.exc.func.id=='StopIteration' and not n.exc.args:n.exc.args=[ast.Constant('')]
            ctor=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='__init__')
            check=next(n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name=='has_next')
            ctor.body+=ast.parse('self.closed = False').body
            check.body[:0]=ast.parse('''if self.closed:return False
if not isinstance(self.cursor,int) or not isinstance(self.stop,int):
    self.closed=True
    raise TypeError("range requires integer arguments")
''').body

    # Reuse the existing closure lift for nonescaping local functions only.
    # Check rebinding and use-before-definition, including lambda bindings;
    # the legacy pass assumes a more restrictive local-name discipline.
    for fn in [n for n in tree.body if isinstance(n, ast.FunctionDef)]:
        defs = []
        for i, s in enumerate(fn.body):
            if isinstance(s, ast.FunctionDef): defs.append((i,s.name,s))
            elif isinstance(s, ast.Assign) and len(s.targets)==1 and isinstance(s.targets[0],ast.Name) and isinstance(s.value,ast.Lambda): defs.append((i,s.targets[0].id,s))
        for i, name, decl in defs:
            if any(isinstance(n,ast.Name) and n.id==name for s in fn.body[:i] for n in ast.walk(s)):
                fail(decl,'local callable used before binding')
            if sum(1 for _,other,_ in defs if other==name)!=1 or any(isinstance(n,ast.Name) and n.id==name and isinstance(n.ctx,(ast.Store,ast.Del)) for s in fn.body[i+1:] for n in ast.walk(s)) or any(a.arg==name for a in [*fn.args.args,*fn.args.posonlyargs,*fn.args.kwonlyargs]):
                fail(decl,'local callable rebound')
            if any(isinstance(n,(ast.NamedExpr,ast.Nonlocal,ast.Global)) for n in ast.walk(fn)):
                fail(decl,'local callable needs shared lexical cells')
    if any(isinstance(n,ast.FunctionDef) and any(isinstance(s,ast.FunctionDef) or isinstance(s,ast.Assign) and isinstance(s.value,ast.Lambda) for s in n.body) for n in tree.body):
        tree=normal._lift_local_functions(tree)

    # C3 flattening is valid only for closed local classes whose class
    # objects are never observed as data. External/exception inheritance
    # stays on the original path; never flatten away executable class bodies.
    classes={n.name:n for n in tree.body if isinstance(n,ast.ClassDef)}
    if classes and not (preserve_single_inheritance and all(len(n.bases)<=1 for n in classes.values())) and any(n.bases for n in classes.values()) and all(not n.decorator_list and not n.keywords and all(isinstance(b,ast.Name) and b.id in classes for b in n.bases) for n in classes.values()):
        if all(all(isinstance(s,(ast.FunctionDef,ast.Pass)) or isinstance(s,ast.AnnAssign) and isinstance(s.target,ast.Name) and s.value is None or isinstance(s,ast.Expr) and isinstance(s.value,ast.Constant) and isinstance(s.value.value,str) for s in cls.body) for cls in classes.values()):
            seen=set()
            for cls in [n for n in tree.body if isinstance(n,ast.ClassDef)]:
                if any(b.id not in seen for b in cls.bases):fail(cls,'base must already be defined')
                seen.add(cls.name)
            if any(isinstance(n,ast.Name) and n.id=='super' and isinstance(n.ctx,(ast.Store,ast.Del)) or isinstance(n,ast.arg) and n.arg=='super' or isinstance(n,(ast.FunctionDef,ast.ClassDef)) and n.name=='super' or isinstance(n,ast.alias) and (n.asname or n.name.split('.')[0])=='super' for n in ast.walk(tree)):fail(tree,'shadowed super binding')
            parents={c:p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
            annotation_nodes={x for n in ast.walk(tree) for a in ([n.annotation] if isinstance(n,(ast.arg,ast.AnnAssign)) else [n.returns] if isinstance(n,ast.FunctionDef) else []) if a is not None for x in ast.walk(a)}
            for n in ast.walk(tree):
                if isinstance(n,ast.Name) and n.id in classes and n not in annotation_nodes:
                    p=parents.get(n)
                    if not (isinstance(p,ast.ClassDef) and n in p.bases or isinstance(p,ast.Call) and p.func is n):fail(n,'class object escapes closed C3 dispatch')
                if isinstance(n,ast.Attribute) and n.attr in ('__class__','__mro__','__bases__'):fail(n,'class reflection needs runtime class identity')
                if isinstance(n,ast.Name) and n.id.startswith('_py12_super_'):fail(n,'reserved C3 helper binding')
            InheritancePass(path)._flatten_inheritance(tree)

    # Field-initialization-only dataclasses: require that every construction
    # is used directly to read a declared field (no observable generated
    # repr, equality, reflection, or descriptor protocol).
    dcs={n.name:n for n in tree.body if isinstance(n,ast.ClassDef) and any(isinstance(d,ast.Name) and d.id=='dataclass' for d in n.decorator_list)}
    if dcs:
        parents={c:p for p in ast.walk(tree) for c in ast.iter_child_nodes(p)}
        fields={k:{s.target.id for s in v.body if isinstance(s,ast.AnnAssign) and isinstance(s.target,ast.Name)} for k,v in dcs.items()}
        for n in ast.walk(tree):
            if isinstance(n,ast.Name) and n.id in dcs:
                p=parents.get(n);q=parents.get(p)
                if not (isinstance(p,ast.Call) and p.func is n and isinstance(q,ast.Attribute) and q.value is p and isinstance(q.ctx,ast.Load) and q.attr in fields[n.id]):fail(n,'dataclass object escapes field-only construction')
        tree=normal._dataclass_fields(tree)

    return ast.fix_missing_locations(tree)
