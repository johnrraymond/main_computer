"""Typed match normalization for the closed immutable-value Bend emitter.

Bend 2 matches parameters/fields, not arbitrary computed terms. Binder
ordering also constrains nested matches. We conservatively make each match
an initial, ordered parameter match in its own definition.  This pass
operates on the small, compiler-owned indentation dialect emitted by
value_module and value_runtime. It is NOT a general Bend source parser.
Each noncanonical match becomes a call to a fresh typed continuation with
exactly the live lexical captures.  It never evaluates a source expression
in Python, duplicates a scrutinee, or moves it outside its original branch.
Unknown patterns/types fail closed.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
import re

NAME = r'[A-Za-z_]\w*'
QUAL = NAME + r'(?:\.' + NAME + r')*'
IDENT = re.compile(r'(?<![\w.])' + QUAL + r'(?![\w.])')
HEADER = re.compile(r'^(@unsafe )?def (' + QUAL + r')\((.*)\) -> (.+):$')
TOKEN = re.compile(r'\s*(\+?' + NAME + r'|[0-9]+|[{},])')
STRING = re.compile(r'"(?:\\.|[^"\\])*"')

# The only external function result types used as computed scrutinees in
# this dialect. Local function signatures are collected before lowering.
EXTERNAL = {
    'PyInt.is_eq': 'Bool', 'PyInt.is_lt': 'Bool',
    'PyInt.cmp': 'Cmp', 'PyInt.is_ge': 'Bool', 'PyInt.is_le': 'Bool', 'PyInt.is_gt': 'Bool', 'Bool.and': 'Bool', 'Bool.or': 'Bool', 'U32.is_gt': 'Bool', 'String.starts_with': 'Bool', 'Nat.is_le': 'Bool', 'Nat.is_lt': 'Bool',
}


def list_type(t):
    return f'List<&2,{t}>'


@dataclass(frozen=True)
class Binding:
    type: str
    shared: bool = False


def compact(t):
    return t.replace(' ', '')


def split_top(s, delimiter):
    """Split at top-level comma/space, not within constructors/types."""
    depth = 0
    start = 0
    out = []
    for i, ch in enumerate(s):
        if ch in '({[<': depth += 1
        elif ch in ')}]>': depth -= 1
        elif ch == delimiter and depth == 0:
            if s[start:i].strip(): out.append(s[start:i].strip())
            start = i + 1
    if depth: raise ValueError('unbalanced match/type expression: ' + s)
    if s[start:].strip(): out.append(s[start:].strip())
    return out


def params(raw):
    out = {}
    for item in split_top(raw, ','):
        name, sep, typ = item.partition(':')
        name = name.strip()
        if not sep or not re.fullmatch(r'\+?' + NAME, name):
            raise ValueError('unsupported match-lifting parameter: ' + item)
        out[name.lstrip('+')] = Binding(compact(typ.strip()), name.startswith('+'))
    return out


def fields(typ, ctor):
    if typ.startswith('List<&2,') and typ.endswith('>'):
        item = typ[len('List<&2,'):-1]
        choices = {'Nil': (), 'Con': (item, typ)}
    elif typ.startswith('Maybe<&2,') and typ.endswith('>'):
        item = typ[len('Maybe<&2,'):-1]
        choices = {'None': (), 'Some': (item,)}
    else:
        choices = {
            'Bool': {'True': (), 'False': ()}, 'Cmp': {'LT': (), 'EQ': (), 'GT': ()},
            'String': {'SNil': (), 'SCon': ('Char', 'String')},
            'Char': {'Chr': ('U32',)},
            'PyInt': {'PyPos': (list_type('U32'),), 'PyNeg': (list_type('U32'),)},
            'DValue': {'DNone': (), 'DBool': ('Bool',), 'DInt': ('PyInt',),
                       'DStr': ('String',), 'DMatch': ('String',),
                       **{n: (list_type('DValue'),) for n in ('DList','DTuple','DSet','DDict')},
                       'DPattern': (list_type('DPart'),), 'DDecimal': ('PyInt','PyInt'), 'DDecimalSpecial': ()},
            'DResult': {'DOk': ('DValue',), 'DErr': ('String','String')},
            'DFlow': {'DFNormal': (list_type('DValue'),), 'DFReturn': ('DValue',),
                      'DFError': ('String','String'), 'DFBreak': (list_type('DValue'),), 'DFContinue': (list_type('DValue'),)},
            'DRange': {'DRange': ('U32','U32')},
            'DPart': {'DPart': (list_type('DRange'),'Nat','Nat')},
        }.get(typ, {})
    if ctor not in choices:
        raise ValueError(f'unsupported constructor {ctor} for {typ}')
    return choices[ctor]


def pattern_bindings(raw, types):
    """Read typed constructor patterns and binder scopes (including shadowing)."""
    tokens = []
    pos = 0
    while pos < len(raw):
        m = TOKEN.match(raw, pos)
        if not m: raise ValueError('unsupported match pattern: ' + raw)
        tokens.append(m[1]); pos = m.end()
    pos = 0
    bound = {}

    def take():
        nonlocal pos
        if pos >= len(tokens): raise ValueError('truncated match pattern: ' + raw)
        token = tokens[pos]; pos += 1
        return token

    def expect(token):
        if take() != token: raise ValueError('malformed match pattern: ' + raw)

    def pattern(typ):
        token = take()
        if pos < len(tokens) and tokens[pos] == '{':
            if token.startswith('+'): raise ValueError('unexpected shared constructor: ' + raw)
            expect('{')
            for i, ft in enumerate(fields(typ, token)):
                if i: expect(',')
                pattern(ft)
            expect('}')
        elif token == '_' or token.isdecimal():
            return
        else:
            name = token.lstrip('+')
            if name in bound: raise ValueError('duplicate match binder: ' + name)
            bound[name] = Binding(typ, token.startswith('+'))

    for typ in types: pattern(typ)
    if pos != len(tokens): raise ValueError('extra match patterns: ' + raw)
    return bound


def expression_names(s):
    return set(IDENT.findall(STRING.sub('""', s)))


def computed_matches(source):
    """Structural gate on emitted match headers; strings/comments excluded."""
    result = []
    for i, line in enumerate(source.splitlines(), 1):
        m = re.fullmatch(r'\s*match (.+):\s*', line)
        if m and not all(re.fullmatch(QUAL, x) for x in m[1].split()):
            result.append((i, m[1]))
    return result


def ordered_subjects(subjects, scope):
    """An ordered subsequence of distinct initial formal parameters."""
    names = set(subjects)
    return len(names) == len(subjects) and subjects == [name for name in scope if name in names]


def match_structure_violations(source):
    """Check our restricted normal form, not arbitrary valid Bend programs.

    No match may follow a statement, occur inside a branch, use a computed
    scrutinee, or consume formal parameters out of declaration order. The
    gate deliberately permits skipped formal parameters (as in PyMag).
    """
    errors = []
    scope = None
    first = False
    header = None
    for number, line in enumerate(source.splitlines(), 1):
        if re.match(r'^(?:@unsafe )?def ', line):
            header = line
        elif header is not None:
            header += ' ' + line.strip()
        if header is not None:
            h = HEADER.fullmatch(header)
            if h:
                scope = params(h[3]); first = True; header = None
            elif line.endswith(':'):
                raise ValueError('unsupported definition header: '+header)
            continue
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        if not line.startswith(' '):
            scope = None; first = False
        if stripped.startswith('match ') and stripped.endswith(':'):
            subjects = stripped[6:-1].split()
            if (scope is None or not first or len(line)-len(line.lstrip()) != 2
                    or not ordered_subjects(subjects, scope)):
                errors.append((number, stripped))
        first = False
    return errors


class Lifter:
    def __init__(self, source):
        self.source = source
        self.returns = dict(EXTERNAL)
        self.used = set(IDENT.findall(source))
        self.serial = 0
        self.helpers = []
        for line in source.splitlines():
            h = HEADER.fullmatch(line)
            if h: self.returns[h[2]] = compact(h[4])

    def fresh(self, prefix):
        while True:
            self.serial += 1
            name = prefix + str(self.serial)
            if name not in self.used:
                self.used.add(name)
                return name

    def result_type(self, expr, scope):
        if expr in scope: return scope[expr].type
        m = re.match(r'^(' + QUAL + r')\(', expr)
        if m and m[1] in self.returns: return self.returns[m[1]]
        if expr.startswith(('DOk{', 'DErr{')): return 'DResult'
        raise ValueError('cannot type computed match scrutinee: ' + expr)

    def body(self, lines, scope, return_type, unsafe, *, root=False):
        """Lower a single expression tree; return lines plus lexical free names."""
        if not lines: raise ValueError('empty value match body')
        indent = len(lines[0]) - len(lines[0].lstrip())
        first = lines[0].strip()
        if not first.startswith('match '):
            # The compiler-owned value dialect contains expression-only
            # branches, no let/assignment statements or nested functions.
            if len(lines) != 1:
                raise ValueError('unsupported multiline value expression: ' + first)
            return lines, expression_names(first) & scope.keys()
        if not first.endswith(':'): raise ValueError('malformed match header: ' + first)
        raw = first[6:-1]
        simple = all(re.fullmatch(NAME, x) and x in scope for x in raw.split())
        subjects = raw.split() if simple else [raw]
        types = [self.result_type(x, scope) for x in subjects]
        branches = []
        free = set()
        i = 1
        while i < len(lines):
            line = lines[i]
            if len(line)-len(line.lstrip()) != indent+2 or not line.strip().startswith('case ') or not line.endswith(':'):
                raise ValueError('unsupported case indentation: ' + line)
            local = pattern_bindings(line.strip()[5:-1], types)
            j = i+1
            while j < len(lines) and len(lines[j])-len(lines[j].lstrip()) > indent+2: j += 1
            body, names = self.body(lines[i+1:j], {**scope, **local}, return_type, unsafe)
            branches.extend([line,*body])
            free.update(names - local.keys())
            i = j
        if not branches: raise ValueError('match has no branches: ' + raw)
        uses = expression_names(raw) & scope.keys()
        # An initial match on distinct parameters in declaration order is
        # canonical. Do not depend on Bend's more permissive nested-field
        # rules: every nested match gets a fresh definition, even if its
        # scrutinee happens to be a field or an otherwise legal parameter.
        canonical = (root and simple and ordered_subjects(subjects, scope)
                     and not (free & set(subjects)))
        if canonical: return [lines[0],*branches], free | uses
        # Stable, lexical parameter order. A match branch that shadows an
        # outer variable must not cause it to be captured.
        captures = [name for name in scope if name in free]
        if simple:
            for name in subjects:
                if (name in free or subjects.count(name) > 1) and not scope[name].shared:
                    raise ValueError('match lifting would duplicate unshared subject: '+name)
        helper = self.fresh('DMatchLift.h')
        fresh_subjects = [self.fresh('match_value_') for _ in subjects]
        arguments = [
            ('+' if simple and scope[original].shared else '') + fresh + ': ' + typ
            for original, fresh, typ in zip(subjects, fresh_subjects, types)
        ] + [
            ('+' if scope[name].shared else '') + name + ': ' + scope[name].type
            for name in captures
        ]
        prefix = '@unsafe ' if unsafe else ''
        self.helpers.append('\n'.join([
            f'{prefix}def {helper}({",".join(arguments)}) -> {return_type}:',
            '  match '+ ' '.join(fresh_subjects)+':',
            *['  '+line[indent:] for line in branches],
        ]))
        call = helper+'('+','.join([*subjects,*captures])+')'
        return [' '*indent+call], free | uses

    def run(self):
        # Only definitions need rewriting; keep the runtime type declarations
        # and comments. Trailing comments are not part of an expression tree.
        lines = self.source.splitlines()
        result = []
        i = 0
        while i < len(lines):
            h = HEADER.fullmatch(lines[i])
            if not h:
                result.append(lines[i]); i += 1; continue
            j = i+1
            while j < len(lines) and (not lines[j].strip() or lines[j].startswith(' ')): j += 1
            body = lines[i+1:j]
            if any(re.fullmatch(r'\s*match .+:\s*', x) for x in body):
                # All these definitions are pure expression trees. The IO
                # entry point is not a target of this pass.
                stripped = [line for line in body if line.strip() and not line.lstrip().startswith('#')]
                lowered, _ = self.body(stripped, params(h[3]), compact(h[4]), bool(h[1]), root=True)
                result.extend([lines[i],*lowered,''])
            else:
                result.extend(lines[i:j])
            i = j
        output = '\n'.join(result).rstrip()
        if self.helpers:
            output += '\n\n'+'\n\n'.join(self.helpers)
        output += '\n'
        remaining = match_structure_violations(output)
        if remaining: raise ValueError('noncanonical match survived lowering: '+str(remaining[0]))
        return output


def lower_value_matches(source):
    return Lifter(source).run()


def value_linearity_violations(source):
    """Detect repeated use of unshared binders in normalized value expressions.

    This is a structural gate for our closed expression-only dialect, not
    a replacement for Bend's linearity/type checker. Each case is a separate
    execution path. Pattern fields shadow outer names; matched subjects are
    consumed on entry to every case. The gate never inserts sharing on
    foreign/linear resources or attempts to infer arbitrary Bend types.
    Call it on the value definitions only, before adding the integer runtime
    and IO entry point.
    """
    errors = []
    lines = source.splitlines()
    i = 0
    while i < len(lines):
        header = HEADER.fullmatch(lines[i])
        if not header:
            i += 1
            continue
        name = header[2]
        scope = params(header[3])
        j = i + 1
        while j < len(lines) and (not lines[j].strip() or lines[j].startswith(' ')):
            j += 1
        body = [(k+1, lines[k].strip()) for k in range(i+1,j)
                if lines[k].strip() and not lines[k].lstrip().startswith('#')]
        if not body:
            raise ValueError('empty value definition: '+name)

        def check(number, expr, local, subjects):
            counts = Counter(IDENT.findall(STRING.sub('""', expr)))
            for binder, binding in {**scope, **local}.items():
                uses = counts[binder] + (binder in subjects and binder not in local)
                if uses > 1 and not binding.shared:
                    errors.append((number, name, binder, binding.type, uses))

        if body[0][1].startswith('match '):
            subjects = body[0][1][6:-1].split()
            if not ordered_subjects(subjects, scope):
                raise ValueError('linearity gate requires normalized match: '+name)
            types = [scope[x].type for x in subjects]
            if len(body) < 3 or len(body) % 2 != 1:
                raise ValueError('linearity gate requires expression-only cases: '+name)
            for k in range(1,len(body),2):
                _, case = body[k]
                number, expr = body[k+1]
                if not case.startswith('case ') or not case.endswith(':') or expr.startswith(('match ', 'case ')):
                    raise ValueError('linearity gate requires normalized cases: '+name)
                check(number, expr, pattern_bindings(case[5:-1],types), subjects)
        else:
            if len(body) != 1:
                raise ValueError('linearity gate requires expression-only definition: '+name)
            check(*body[0], {}, ())
        i = j
    return errors
