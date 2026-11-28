"""Proof-carrying Python subset: one typed IR for executable code and laws.

No Python eval of arbitrary source: parse and validate every construct before
executing the closed, restricted Python module. A successful BendTT verdict is
about the emitted book, not a proof of the translator or the native compiler.
"""
from __future__ import annotations

import ast
import itertools
import keyword
import re
from dataclasses import dataclass


class ProofError(ValueError):
    pass


def assume(condition: bool) -> None:
    if type(condition) is not bool:
        raise ProofError('assumption is not bool')
    if not condition:
        raise OutsideDomain()


class OutsideDomain(Exception):
    pass


def prove(condition: bool) -> None:
    if condition is not True:
        raise AssertionError('Python theorem falsified')


def theorem(fn=None, *, induction=None):
    """Executable Python specification; no claim of proof at decoration time."""
    if fn is None:
        return lambda f: theorem(f, induction=induction)
    return fn


# Nat is a Python integer restricted at the external boundary to >= 0.
Nat = int


@dataclass(frozen=True)
class Expr:
    op: str
    typ: str
    args: tuple = ()
    value: object = None


@dataclass(frozen=True)
class Function:
    name: str
    params: tuple[tuple[str, str], ...]
    result: str
    body: Expr
    recursive: bool = False


@dataclass(frozen=True)
class Law:
    name: str
    params: tuple[tuple[str, str], ...]
    assumptions: tuple[Expr, ...]
    goal: Expr
    induction: str | None = None


@dataclass(frozen=True)
class Book:
    functions: tuple[Function, ...]
    laws: tuple[Law, ...]


_ALLOWED_IMPORT = 'tools.python3_to_bend2.proof_system'
_RESERVED = {'theorem', 'assume', 'prove', 'Nat', 'bool', 'int', 'main', 'bool_eq', 'show_bool'}


def fail(node, msg):
    raise ProofError(f'line {getattr(node, "lineno", 0)}: {msg}')


def ident(name, node):
    if not re.fullmatch(r'[a-zA-Z][a-zA-Z0-9_]*', name) or name in _RESERVED or keyword.iskeyword(name):
        fail(node, f'unsupported identifier {name}')
    return name


def typ(node):
    if isinstance(node, ast.Name) and node.id in ('Nat', 'bool'):
        return 'Bool' if node.id == 'bool' else 'Nat'
    fail(node, 'use explicit Nat (nonnegative Python int) or bool; unrestricted int unsupported')


def params(node):
    a = node.args
    if a.posonlyargs or a.kwonlyargs or a.defaults or a.kw_defaults or a.vararg or a.kwarg:
        fail(node, 'only required positional parameters supported')
    if len(a.args) > 8:
        fail(node, 'at most eight parameters in this proof subset')
    return tuple((ident(p.arg, p), typ(p.annotation)) for p in a.args)


def expect(expr, t, node):
    if expr.typ != t:
        fail(node, f'expected {t}, got {expr.typ}')
    return expr


class Reader:
    def __init__(self, source):
        self.tree = ast.parse(source)
        self.sigs = {}
        self.functions = []
        self.laws = []
        self.names = set()
        self.current = None
        self.pred = None

    def expr(self, n, env):
        if isinstance(n, ast.Constant):
            if type(n.value) is bool:
                return Expr('lit', 'Bool', value=n.value)
            if type(n.value) is int and 0 <= n.value <= 256:
                return Expr('lit', 'Nat', value=n.value)
            fail(n, 'only Bool and Nat literals 0..256 supported')
        if isinstance(n, ast.Name) and n.id in env:
            return Expr('var', env[n.id], value=n.id)
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in self.sigs:
            name = n.func.id
            sig, result = self.sigs[name]
            if n.keywords or len(n.args) != len(sig):
                fail(n, 'call arity/keywords unsupported')
            if name == self.current:
                # Only a single Nat parameter, on its positive branch, with n-1.
                if self.pred is None or len(n.args) != 1 or not self.is_pred(n.args[0]):
                    fail(n, 'recursion must strictly descend by one on a matched Nat successor')
                args = (Expr('pred', 'Nat', value=self.pred),)
            else:
                args = tuple(expect(self.expr(x, env), t, x) for x, (_, t) in zip(n.args, sig))
            return Expr('call', result, args, name)
        if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Mult)):
            a, b = (expect(self.expr(x, env), 'Nat', x) for x in (n.left, n.right))
            return Expr('add' if isinstance(n.op, ast.Add) else 'mul', 'Nat', (a, b))
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return Expr('not', 'Bool', (expect(self.expr(n.operand, env), 'Bool', n),))
        if isinstance(n, ast.BoolOp) and isinstance(n.op, (ast.And, ast.Or)):
            args = tuple(expect(self.expr(x, env), 'Bool', x) for x in n.values)
            return Expr('and' if isinstance(n.op, ast.And) else 'or', 'Bool', args)
        if isinstance(n, ast.Compare) and len(n.ops) == 1:
            a, b = self.expr(n.left, env), self.expr(n.comparators[0], env)
            expect(b, a.typ, n)
            op = {ast.Eq:'eq', ast.NotEq:'ne', ast.Lt:'lt', ast.LtE:'le', ast.Gt:'gt', ast.GtE:'ge'}.get(type(n.ops[0]))
            if op and (a.typ == 'Nat' or op in ('eq', 'ne')):
                return Expr(op, 'Bool', (a, b))
        fail(n, f'unsupported expression {type(n).__name__}')

    def is_pred(self, n):
        return (isinstance(n, ast.BinOp) and isinstance(n.op, ast.Sub) and
                isinstance(n.left, ast.Name) and n.left.id == self.pred and
                isinstance(n.right, ast.Constant) and type(n.right.value) is int and n.right.value == 1)

    def body(self, stmts, env, result, *, root=True):
        if len(stmts) != 1:
            fail(stmts[0], 'single return or terminal if/else required')
        n = stmts[0]
        if isinstance(n, ast.Return):
            return expect(self.expr(n.value, env), result, n)
        if not root or not isinstance(n, ast.If) or not n.orelse:
            fail(n, 'only one outer terminal if/else is supported')
        c = n.test
        if isinstance(c, ast.Name) and env.get(c.id) == 'Bool' and c.id == next(iter(env)):
            return Expr('branch_bool', result, (self.body(n.body, env, result, root=False), self.body(n.orelse, env, result, root=False)), c.id)
        if (len(env) == 1 and isinstance(c, ast.Compare) and len(c.ops) == 1 and
            isinstance(c.ops[0], ast.Eq) and isinstance(c.left, ast.Name) and
            env.get(c.left.id) == 'Nat' and isinstance(c.comparators[0], ast.Constant) and
            type(c.comparators[0].value) is int and c.comparators[0].value == 0):
            zero = self.body(n.body, env, result, root=False)
            self.pred = c.left.id
            try:
                succ = self.body(n.orelse, env, result, root=False)
            finally:
                self.pred = None
            return Expr('branch_nat', result, (zero, succ), c.left.id)
        fail(n, 'branch must match first Bool parameter or the sole Nat parameter against zero')

    def read(self):
        seen_import = False
        for n in self.tree.body:
            if isinstance(n, ast.ImportFrom):
                if seen_import or self.names or n.module != _ALLOWED_IMPORT or n.level or any(a.asname or a.name not in {'Nat','theorem','assume','prove'} for a in n.names):
                    fail(n, 'only the proof API import is permitted at the start')
                seen_import = True
                continue
            if not isinstance(n, ast.FunctionDef):
                fail(n, 'only pure function and theorem declarations are supported')
            if getattr(n, 'type_params', []):
                fail(n, 'generic type parameters unsupported')
            name = ident(n.name, n)
            if name in self.names:
                fail(n, 'duplicate definition')
            self.names.add(name)
            p = params(n)
            env = dict(p)
            if n.decorator_list:
                self.read_law(n, p, env)
            else:
                if self.laws:
                    fail(n, 'implementation definitions must precede laws')
                t = typ(n.returns)
                self.current = name
                self.sigs[name] = (p, t)
                body = self.body(n.body, env, t)
                recursive = any(e.op == 'call' and e.value == name for e in walk(body))
                self.functions.append(Function(name, p, t, body, recursive))
                self.current = None
        if not self.functions or not self.laws:
            raise ProofError('at least one implementation and one theorem required')
        return Book(tuple(self.functions), tuple(self.laws))

    def read_law(self, n, p, env):
        if len(n.decorator_list) != 1 or (n.returns is not None and not (isinstance(n.returns, ast.Constant) and n.returns.value is None)):
            fail(n, 'theorem decorator and optional -> None required')
        d = n.decorator_list[0]
        induction = None
        if isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == 'theorem' and not d.args and len(d.keywords) == 1 and d.keywords[0].arg == 'induction' and isinstance(d.keywords[0].value, ast.Constant) and type(d.keywords[0].value.value) is str:
            induction = d.keywords[0].value.value
        elif not (isinstance(d, ast.Name) and d.id == 'theorem'):
            fail(n, 'unsupported theorem decorator')
        assumptions = []
        goal = None
        for i, s in enumerate(n.body):
            if not isinstance(s, ast.Expr) or not isinstance(s.value, ast.Call) or not isinstance(s.value.func, ast.Name) or s.value.keywords or len(s.value.args) != 1:
                fail(s, 'theorem body consists of assume(...) then one prove(...)')
            c = s.value
            e = expect(self.expr(c.args[0], env), 'Bool', c)
            if c.func.id == 'assume' and i < len(n.body)-1:
                assumptions.append(e)
            elif c.func.id == 'prove' and i == len(n.body)-1:
                goal = e
            else:
                fail(s, 'exactly one final prove required')
        if goal is None or not any(e.op == 'call' for e in walk(goal)):
            fail(n, 'theorem must refer to executable implementation')
        if induction is not None:
            # Narrow supported induction schema: f(n) == n. The actual f is
            # checked by Bend; the motive is not an assumed identity.
            if p != ((induction, 'Nat'),) or assumptions or goal.op != 'eq':
                fail(n, 'induction requires one Nat parameter and unconditional equality')
            a, b = goal.args
            if a.op != 'call' or a.typ != 'Nat' or a.args != (Expr('var', 'Nat', value=induction),) or b != Expr('var', 'Nat', value=induction):
                fail(n, 'supported induction goal is f(n) == n')
        self.laws.append(Law(n.name, p, tuple(assumptions), goal, induction))


def walk(e):
    yield e
    for a in e.args:
        yield from walk(a)


def parse(source):
    return Reader(source).read()


def named(name):
    return 'pyproof_' + name


def var(name):
    return 'v_' + name


def literal(v):
    return ('True{}' if v else 'False{}') if type(v) is bool else f'{v}n'


def emit_expr(e, substitutions=None):
    s = substitutions or {}
    if e.op == 'var':
        return s.get(e.value, var(e.value))
    if e.op == 'pred':
        return 'pred_value'
    if e.op == 'lit':
        return literal(e.value)
    a = [emit_expr(x, s) for x in e.args]
    if e.op == 'call':
        return f'{named(e.value)}({", ".join(a)})'
    if e.op in ('add','mul'):
        return f'Nat.{e.op}({a[0]}, {a[1]})'
    if e.op == 'not':
        return f'Bool.not({a[0]})'
    if e.op in ('and','or'):
        r = a[-1]
        for x in reversed(a[:-1]):
            r = f'Bool.{e.op}({x}, {r})'
        return r
    if e.op in ('eq','ne','lt','le','gt','ge'):
        t = e.args[0].typ
        fun = 'pyproof_bool_eq' if t == 'Bool' else 'Nat.is_eq'
        if e.op in ('eq','ne'):
            r = f'{fun}({a[0]}, {a[1]})'
            return f'Bool.not({r})' if e.op == 'ne' else r
        return f'Nat.is_{e.op}({a[0]}, {a[1]})'
    raise ProofError('unsupported IR expression ' + e.op)


PRELUDE = '''import Base

def pyproof_bool_eq(a: Bool, b: Bool) -> Bool:
  match a b:
    case True{} True{}:
      True{}
    case False{} False{}:
      True{}
    case _ _:
      False{}
'''


def emit(book):
    lines = [PRELUDE.rstrip()]
    for f in book.functions:
        p = ', '.join(f'+{var(n)}: {t}' for n,t in f.params)
        lines += ['', f'def {named(f.name)}({p}) -> {f.result}:']
        b = f.body
        if b.op.startswith('branch_'):
            lines.append(f'  match {var(b.value)}:')
            if b.op == 'branch_bool':
                cases = [('True{}', 'True{}'), ('False{}', 'False{}')]
            else:
                cases = [('0n', '0n'), ('1n+pred_value', '1n+pred_value')]
            for expr, (pat, val) in zip(b.args, cases):
                lines += [f'    case {pat}:', '      '+emit_expr(expr, {b.value:val})]
        else:
            lines += ['  '+emit_expr(b)]
    for law in book.laws:
        goal = law.goal
        lines += ['', f'law {named(law.name)}:']
        lines += [f'  for +{var(n)}: {t}' for n,t in law.params]
        if not law.assumptions and goal.op == 'eq':
            a,b = goal.args
            proposition = '{'+emit_expr(a)+' == '+emit_expr(b)+' : '+a.typ+'}'
        else:
            expr = emit_expr(goal)
            for a in reversed(law.assumptions):
                expr = f'Bool.or(Bool.not({emit_expr(a)}), {expr})'
            proposition = '{'+expr+' == True{} : Bool}'
        lines += ['  '+proposition, f'def {named(law.name)}({", ".join(var(n) for n,t in law.params)}):']
        if law.induction:
            n = var(law.induction)
            fn = named(goal.args[0].value)
            lines += [f'  match {n}:','    case 0n:', '      {==}', '    case 1n+pred_value:',
                      f'      %{named(law.name)}(pred_value) : {{1n+{fn}(pred_value) == 1n+_ : Nat}}', '      {==}']
        else:
            bools = [var(n) for n,t in law.params if t=='Bool']
            if bools:
                lines += ['  match '+' '.join(bools)+':']
                for combo in itertools.product((False,True), repeat=len(bools)):
                    lines += ['    case '+' '.join(literal(x) for x in combo)+':','      {==}']
            else:
                lines += ['  {==}']
    return '\n'.join(lines)+'\n'


def evaluate(e, env, functions, pred=None):
    if e.op == 'lit': return e.value
    if e.op == 'var': return env[e.value]
    if e.op == 'pred': return pred
    if e.op == 'branch_bool': return evaluate(e.args[0 if env[e.value] else 1], env, functions, pred)
    if e.op == 'branch_nat':
        n = env[e.value]
        return evaluate(e.args[0 if n == 0 else 1], env, functions, n-1)
    a = [evaluate(x,env,functions,pred) for x in e.args]
    if e.op == 'call':
        f = functions[e.value]
        return evaluate(f.body, dict(zip((n for n,t in f.params),a)),functions)
    if e.op == 'not': return not a[0]
    if e.op == 'and': return all(a)
    if e.op == 'or': return any(a)
    return {'add':lambda: a[0]+a[1], 'mul':lambda: a[0]*a[1], 'eq':lambda:a[0]==a[1], 'ne':lambda:a[0]!=a[1], 'lt':lambda:a[0]<a[1], 'le':lambda:a[0]<=a[1], 'gt':lambda:a[0]>a[1], 'ge':lambda:a[0]>=a[1]}[e.op]()


def vectors(params):
    # Exhaustive Bool combinations; only bounded Nat samples. Limit Cartesian explosion.
    domains = [(False,True) if t=='Bool' else (0,1,2,5,12) for _,t in params]
    if __import__('math').prod(map(len, domains)) > 4096:
        raise ProofError('sample inventory exceeds 4096 vectors')
    return itertools.product(*domains)


def python_evidence(source, book):
    # Source must have been parsed by this validator, and exact IR must match.
    if parse(source) != book:
        raise ProofError('source/IR mismatch')
    env = {'Nat': Nat, 'theorem': theorem, 'assume': assume, 'prove': prove}
    exec(compile(source, '<proof-python>', 'exec'), env)
    fs = {f.name:f for f in book.functions}
    samples = []
    for f in book.functions:
        for args in vectors(f.params):
            v = env[f.name](*args)
            ir = evaluate(f.body, dict(zip((n for n,t in f.params),args)), fs)
            if type(v) != type(ir) or v != ir or (f.result=='Nat' and (type(v) is not int or v<0)) or (f.result=='Bool' and type(v) is not bool):
                raise ProofError(f'Python/IR mismatch: {f.name}{args}')
            samples.append((f.name,args,v,f.result))
    laws = []
    for law in book.laws:
        checked = skipped = 0
        counterexamples = []
        for args in vectors(law.params):
            e = dict(zip((n for n,t in law.params),args))
            applicable = all(evaluate(a,e,fs) for a in law.assumptions)
            expected = evaluate(law.goal,e,fs) if applicable else None
            try:
                env[law.name](*args)
                observed = True
            except OutsideDomain:
                observed = None
            except AssertionError:
                observed = False
            if observed is not expected:
                raise ProofError(f'Python/IR theorem mismatch: {law.name}{args}')
            if observed is None: skipped += 1
            elif observed: checked += 1
            else: counterexamples.append(args)
        laws.append({'name':law.name,'passed_samples':checked,'excluded_samples':skipped,'counterexamples':counterexamples,'nonvacuity_observed':bool(checked or counterexamples),'universal_python_proof':False})
    return samples,laws


def native_runner(book_text, samples):
    # The implementation and proofs are byte-for-byte the checked prefix.
    lines = [book_text.removesuffix('\n'), '', 'def pyproof_show_bool(x: Bool) -> String:', '  match x:', '    case True{}:', '      "True"', '    case False{}:', '      "False"']
    def print_samples(group):
        for name,args,_,t in group:
            fun = 'Nat.show' if t=='Nat' else 'pyproof_show_bool'
            lines.append(f'    IO.print({fun}({named(name)}({", ".join(map(literal,args))})))')
        lines.append('    return Unit{}')
    # Keep the already-certified scalar bundles byte-identical. Limit new
    # generated IO nesting to 64 effects per helper for larger inventories.
    if len(samples)<=128:
        lines += ['', 'def main() -> IO(Unit):', '  do IO<Unit>:']
        print_samples(samples)
    else:
        batches=[samples[i:i+64] for i in range(0,len(samples),64)]
        for i,group in enumerate(batches):
            lines += ['', f'def ProofRun.batch_{i}() -> IO(Unit):', '  do IO<Unit>:']
            print_samples(group)
        lines += ['', 'def main() -> IO(Unit):', '  do IO<Unit>:']
        lines += [f'    ProofRun.batch_{i}()' for i in range(len(batches))]
        lines += ['    return Unit{}']
    return '\n'.join(lines)+'\n'


def record(cls):
    """Immutable product type for the structured proof frontend."""
    from .proof_records import record as freeze
    return freeze(cls)
