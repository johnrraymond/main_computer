"""Closed-world Linux ELF platform specialization for the service backend.

Only exact, unshadowed platform predicates are folded. Windows ctypes imports
are omitted only when the surviving module contains no references. Private
plain helpers reached exclusively from eliminated branches may be omitted;
references from other linked modules then fail normal static export resolution.
No POSIX authorization, filesystem or durability checks are synthesized.
"""
import ast
import copy


def _names(node):
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load)}


def _binding_counts(tree):
    counts = {}
    def add(name):
        counts[name] = counts.get(name, 0) + 1
    for n in ast.walk(tree):
        if isinstance(n, ast.Name) and isinstance(n.ctx, (ast.Store, ast.Del)):
            add(n.id)
        elif isinstance(n, ast.arg):
            add(n.arg)
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            add(n.name)
        elif isinstance(n, (ast.Import, ast.ImportFrom)):
            for a in n.names:
                add(a.asname or (a.name.split('.')[0] if isinstance(n, ast.Import) else a.name))
        elif isinstance(n, ast.ExceptHandler) and n.name:
            add(n.name)
        elif isinstance(n, (ast.MatchAs, ast.MatchStar)) and n.name:
            add(n.name)
        elif isinstance(n, ast.MatchMapping) and n.rest:
            add(n.rest)
    return counts


def lower(tree, project_root=None):
    counts = _binding_counts(tree)
    platform = {}
    ffi = set()
    for st in tree.body:
        if isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant) and type(st.value.value) is str:
            continue
        if not isinstance(st, (ast.Import, ast.ImportFrom)):
            break
        if isinstance(st, ast.Import):
            for a in st.names:
                name = a.asname or a.name.split('.')[0]
                if counts.get(name) != 1:
                    continue
                if project_root is not None and ((project_root / (a.name + '.py')).is_file() or (project_root / a.name / '__init__.py').is_file()):
                    continue
                if a.name in ('os', 'sys'):
                    platform[name] = ('name', 'posix') if a.name == 'os' else ('platform', 'linux')
                if a.name == 'socket':
                    platform[name] = ('SO_EXCLUSIVEADDRUSE', False)
                if a.name == 'ctypes':
                    ffi.add(name)
        elif isinstance(st, ast.ImportFrom) and not st.level and st.module == 'ctypes':
            if project_root is not None and ((project_root / 'ctypes.py').is_file() or (project_root / 'ctypes' / '__init__.py').is_file()):
                continue
            for a in st.names:
                if a.name == 'wintypes' and counts.get(a.asname or a.name) == 1:
                    ffi.add(a.asname or a.name)
    # Refuse folding when the platform attribute is explicitly assigned, or
    # reflection/namespace mutation is present. Such dynamic code is outside
    # the closed-world backend, not a reason to assume a branch is dead.
    for n in ast.walk(tree):
        if isinstance(n, ast.Attribute) and isinstance(n.ctx, (ast.Store, ast.Del)) and isinstance(n.value, ast.Name) and n.value.id in platform:
            platform.pop(n.value.id, None)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ('globals', 'locals', 'vars', 'eval', 'exec', 'setattr', 'delattr'):
            if n.func.id in ('globals', 'locals', 'vars', 'eval', 'exec') or any(isinstance(a, ast.Name) and a.id in platform for a in n.args[:1]):
                return tree
        if isinstance(n, ast.ImportFrom) and any(a.name == '*' for a in n.names):
            return tree
    def predicate(n):
        # This Windows-only socket option is absent on the Linux ELF target.
        # The ordinary POSIX bind policy is still executed by the server.
        if (isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id == 'hasattr'
            and counts.get('hasattr', 0) == 0 and len(n.args) == 2 and not n.keywords
            and isinstance(n.args[0], ast.Name) and platform.get(n.args[0].id) == ('SO_EXCLUSIVEADDRUSE', False)
            and isinstance(n.args[1], ast.Constant) and n.args[1].value == 'SO_EXCLUSIVEADDRUSE'):
            return False
        if not isinstance(n, ast.Compare) or len(n.ops) != 1 or not isinstance(n.ops[0], (ast.Eq, ast.NotEq)):
            return None
        a, b = n.left, n.comparators[0]
        if isinstance(a, ast.Constant):
            a, b = b, a
        if not isinstance(a, ast.Attribute) or not isinstance(a.value, ast.Name) or not isinstance(b, ast.Constant) or type(b.value) is not str:
            return None
        binding = platform.get(a.value.id)
        if not binding or binding[0] not in ('name', 'platform') or a.attr != binding[0] or b.value not in (('nt','posix') if binding[0]=='name' else ('win32','linux')):
            return None
        eq = binding[1] == b.value
        return eq if isinstance(n.ops[0], ast.Eq) else not eq
    helpers = {}
    for st in tree.body:
        if not isinstance(st, ast.FunctionDef) or not st.name.startswith('_') or counts.get(st.name) != 1 or st.decorator_list or st.args.posonlyargs or st.args.args or st.args.kwonlyargs or st.args.vararg or st.args.kwarg:
            continue
        body = [n for n in st.body if not (isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and type(n.value.value) is str)]
        if len(body) == 1 and isinstance(body[0], ast.Return):
            val = predicate(body[0].value)
            if val is not None:
                helpers[st.name] = val
    def truth(n, allow_helpers=True):
        val = predicate(n)
        if val is not None:
            return val
        if allow_helpers and isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and not n.args and not n.keywords:
            return helpers.get(n.func.id)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            val = truth(n.operand, allow_helpers)
            return None if val is None else not val
        if isinstance(n, ast.BoolOp) and n.values:
            # Only short-circuit a leading known operand. Never discard
            # evaluation of an unknown operand or its possible side effects.
            val = truth(n.values[0], allow_helpers)
            if isinstance(n.op, ast.And) and val is False:
                return False
            if isinstance(n.op, ast.Or) and val is True:
                return True
        return None
    removed = set()
    class Fold(ast.NodeTransformer):
        depth = 0
        def visit_Compare(self, n):
            val = predicate(n) if self.depth else None
            return ast.copy_location(ast.Constant(val), n) if val is not None else self.generic_visit(n)
        def visit_If(self, n):
            val = truth(n.test, bool(self.depth))
            if val is None:
                return self.generic_visit(n)
            for st in (n.orelse if val else n.body):
                removed.update(_names(st))
            return self.block(n.body if val else n.orelse) or [ast.copy_location(ast.Pass(), n)]
        def visit_FunctionDef(self, n):
            # A direct return introduced by specialization makes the tail
            # unreachable. Only function bodies are pruned at this level.
            original = copy.deepcopy(n.body)
            self.depth += 1
            try:
                n.body = self.block(n.body)
            finally:
                self.depth -= 1
            # Deleting a dead assignment can change Python lexical binding
            # (a formerly local read could become a global read). Refuse
            # specialization for that function rather than alter its scope.
            before = ast.Module(body=original, type_ignores=[])
            after = ast.Module(body=n.body, type_ignores=[])
            lost = _binding_counts(before).keys() - _binding_counts(after).keys()
            declarations = lambda t: {x for a in ast.walk(t) if isinstance(a, (ast.Global, ast.Nonlocal)) for x in a.names}
            # Folding a dead platform branch may remove a suspension point,
            # but must not change whether this lexical function is a generator.
            # Nested functions are checked by their own visit_FunctionDef.
            class OwnYield(ast.NodeVisitor):
                found = False
                def visit_Yield(self, n): self.found = True
                def visit_YieldFrom(self, n): self.found = True
                def visit_FunctionDef(self, n): pass
                def visit_AsyncFunctionDef(self, n): pass
                def visit_ClassDef(self, n): pass
                def visit_Lambda(self, n): pass
            def generator(t):
                scanner = OwnYield()
                scanner.visit(t)
                return scanner.found
            if lost & _names(after) or declarations(before) != declarations(after) or generator(before) != generator(after):
                n.body = original
            return n
        def block(self, body):
            out = []
            for i, st in enumerate(body):
                result = self.visit(st)
                out.extend(result if isinstance(result, list) else [result])
                if isinstance(result, list) and out and isinstance(out[-1], (ast.Return, ast.Raise)):
                    for dead in body[i+1:]:
                        removed.update(_names(dead))
                    break
            return out
    tree = Fold().visit(tree)
    if not ffi:
        return ast.fix_missing_locations(tree)
    # Private functions are eligible for omission only when their declarations
    # are side-effect-free and they occur in the dependency closure of a proven
    # dead branch. A remaining reference pins the function and its dependencies.
    postponed = any(isinstance(n, ast.ImportFrom) and n.module == '__future__' and any(a.name == 'annotations' for a in n.names) for n in tree.body)
    funcs = {n.name:n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith('_') and not n.name.startswith('__') and counts.get(n.name) == 1 and not n.decorator_list and postponed and all(isinstance(d, ast.Constant) for d in [*n.args.defaults, *[v for v in n.args.kw_defaults if v is not None]])}
    deps = {name:_names(node) for name,node in funcs.items()}
    candidates = set(removed) & funcs.keys()
    while True:
        more = candidates | {dep for name in candidates for dep in deps[name] if dep in funcs}
        if more == candidates:
            break
        candidates = more
    # Do not omit unrelated ordinary helpers: require a transitive FFI use.
    windows = {name for name, names in deps.items() if names & ffi}
    while True:
        more = windows | {name for name, names in deps.items() if names & windows}
        if more == windows:
            break
        windows = more
    candidates &= windows
    while candidates:
        surviving = [st for st in tree.body if not (isinstance(st, ast.FunctionDef) and st.name in candidates)]
        live = set().union(*(_names(st) for st in surviving))
        live.update(n.value for st in surviving for n in ast.walk(st) if isinstance(n, ast.Constant) and type(n.value) is str)
        more = candidates - live
        if more == candidates:
            break
        candidates = more
    tree._so_platform_omitted = set(candidates)
    tree.body = [st for st in tree.body if not (isinstance(st, ast.FunctionDef) and st.name in candidates)]
    live = _names(tree)
    # Retain even unused FFI imports unless there is proof of a removed use.
    discarded = removed | {dep for name in candidates for dep in deps[name]}
    omitted_imports = (ffi - live) & discarded
    tree._so_platform_omitted.update(omitted_imports)
    for st in list(tree.body):
        if isinstance(st, ast.Import):
            st.names = [a for a in st.names if not (a.name == 'ctypes' and (a.asname or a.name) in omitted_imports)]
        elif isinstance(st, ast.ImportFrom) and not st.level and st.module == 'ctypes':
            st.names = [a for a in st.names if not (a.name == 'wintypes' and (a.asname or a.name) in omitted_imports)]
        if isinstance(st, (ast.Import, ast.ImportFrom)) and not st.names:
            tree.body.remove(st)
    return ast.fix_missing_locations(tree)
