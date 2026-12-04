"""Finite source-decision proof coverage and actual AST mutation controls.

This is deliberately NOT a proof of the effects of a branch, observation
acquisition, arithmetic, cryptography, or whole-service refinement. A changed
source fingerprint blocks the reviewed baseline but is never a semantic kill.
"""
from __future__ import annotations
import ast
import copy
import itertools
from pathlib import Path
from .proof_system import ProofError
from .proof_stateful import SOURCE_FILES, digest, read_source
from .proof_seh_highlevel import link

SPEC = Path('main_computer/seh/proof_coverage.py')
MODULES = dict(zip(('relay', 'auth', 'writer'), SOURCE_FILES))
API = 'from tools.python3_to_bend2.proof_system import Nat, theorem, assume, prove\n\n'


def key(n):
    return ast.dump(n, include_attributes=False)


def expr(s):
    return ast.parse(s, mode='eval').body


def methods(tree):
    result = {}
    for n in tree.body:
        if isinstance(n, ast.FunctionDef):
            result[n.name] = n
        elif isinstance(n, ast.ClassDef):
            for m in n.body:
                if isinstance(m, ast.FunctionDef):
                    result[n.name + '.' + m.name] = m
    return result


def candidates(method):
    # Only actual top-level decision expressions, not arbitrary nested atoms.
    for n in ast.walk(method):
        if isinstance(n, (ast.If, ast.While, ast.IfExp)):
            yield n.test, type(n).__name__
        if isinstance(n, (ast.Assign, ast.Return)) and n.value is not None:
            yield n.value, type(n).__name__


def load_spec(root, spec=SPEC):
    text = read_source(root / spec)
    nodes = ast.parse(text).body
    if (len(nodes) != 3 or not isinstance(nodes[0], ast.Expr)
            or not isinstance(nodes[0].value, ast.Constant)
            or any(not isinstance(n, ast.Assign) or len(n.targets) != 1
                   or not isinstance(n.targets[0], ast.Name) or n.targets[0].id != name
                   for n, name in zip(nodes[1:], ('DECISIONS', 'NUMERIC')))):
        raise ProofError('coverage specification must be literal inventories')
    rows, numeric = (ast.literal_eval(n.value) for n in nodes[1:])
    if len(rows) < 43 or len(numeric) < 19 or len({r[0] for r in rows + numeric}) != len(rows) + len(numeric):
        raise ProofError('coverage specification inventory incomplete or duplicated')
    return rows, numeric, digest(text)


def locate(method, raw, name):
    found = [(n, kind) for n, kind in candidates(method) if key(n) == key(expr(raw))]
    # The run loop has two identical tests; verify both as separate sites.
    if name == 'writer_running':
        found = [(n, kind) for n, kind in found if kind == 'While']
    if name == 'writer_send_allowed':
        found = [(n, kind) for n, kind in found if kind == 'If']
    if len(found) != 1:
        raise ProofError(f'{name}: expected one source decision, got {len(found)}')
    return found[0]


def lower(node, atoms, name):
    mapping = {key(expr(raw)): field for field, raw in atoms}
    seen = []
    class Abstract(ast.NodeTransformer):
        def visit(self, n):
            if key(n) in mapping:
                field = mapping[key(n)]
                seen.append(field)
                return ast.copy_location(ast.Name(id=field, ctx=ast.Load()), n)
            return super().visit(n)
    value = Abstract().visit(copy.deepcopy(node))
    fields = [field for field, _ in atoms]
    if set(seen) != set(fields):
        raise ProofError('coverage observation mapping incomplete: ' + name)
    if isinstance(value, ast.IfExp):
        body = ('    if ' + ast.unparse(value.test) + ':\n        return ' + ast.unparse(value.body)
                + '\n    else:\n        return ' + ast.unparse(value.orelse))
    else:
        body = '    return ' + ast.unparse(value)
    return f'def cov_{name}(' + ', '.join(f'{x}: bool' for x in fields) + f') -> bool:\n{body}\n'


def expected(patterns, bits):
    if not patterns or any(len(p) != len(bits) or set(p) - set('01*') for p in patterns):
        raise ProofError('invalid independent policy table')
    return any(all(p == '*' or p == str(int(v)) for p, v in zip(pattern, bits)) for pattern in patterns)


def law_text(name, fields, patterns):
    cases = list(itertools.product((False, True), repeat=len(fields)))
    # The quantified law expresses the entire independent policy truth table.
    # Individual closed laws make the concrete observation coverage explicit.
    terms = []
    for p in patterns:
        terms.append('(' + (' and '.join(f if b == '1' else 'not ' + f for f, b in zip(fields, p) if b != '*') or 'True') + ')')
    sig = ', '.join(f'{x}: bool' for x in fields)
    args = ', '.join(fields)
    laws = [f'@theorem\ndef policy_{name}({sig}):\n    prove(cov_{name}({args}) == ({" or ".join(terms)}))\n']
    for bits in cases:
        suffix = ''.join(str(int(b)) for b in bits)
        args = ', '.join(str(b) for b in bits)
        laws.append(f'@theorem\ndef case_{name}_{suffix}():\n    prove(cov_{name}({args}) == {expected(patterns, bits)})\n')
    return laws


def mutate(node):
    """Mutate the original source AST before abstraction, not the theorem."""
    n = copy.deepcopy(node)
    if isinstance(n, ast.BoolOp):
        n.op = ast.And() if isinstance(n.op, ast.Or) else ast.Or()
        return n, 'and_or_swap'
    if isinstance(n, ast.IfExp):
        n.body, n.orelse = n.orelse, n.body
        return n, 'swap_registry_arms'
    if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
        return n.operand, 'remove_negation'
    return ast.UnaryOp(op=ast.Not(), operand=n), 'invert_decision'


def source_mutation(tree, target, replacement):
    # Select by exact source span, not by equivalent expressions elsewhere.
    target_span = (target.lineno, target.col_offset, target.end_lineno, target.end_col_offset)
    changed = []
    class Change(ast.NodeTransformer):
        def visit(self, n):
            if (isinstance(n, ast.expr) and key(n) == key(target)
                    and tuple(getattr(n, a, None) for a in ('lineno','col_offset','end_lineno','end_col_offset')) == target_span):
                changed.append(True)
                return ast.copy_location(copy.deepcopy(replacement), n)
            return super().visit(n)
    out = Change().visit(copy.deepcopy(tree))
    if len(changed) != 1:
        raise ProofError('mutation did not identify exactly one actual source occurrence')
    ast.fix_missing_locations(out)
    compile(out, '<mutated-seh-source>', 'exec')  # syntax only; never execute modified service
    return out, digest(ast.unparse(out))


def inventory(root=Path('.'), *, current_python=False):
    root = Path(root)
    spec = SPEC
    if current_python:
        from .proof_current_seh import reviewed_policy
        _, baseline = reviewed_policy(root)
        spec = Path('main_computer/seh/proof_current_coverage.py')
    else:
        _, baseline = link(root)  # historical native candidate
    rows, numeric, spec_sha = load_spec(root, spec)
    trees = {name: ast.parse(read_source(root / path)) for name, path in MODULES.items()}
    method_maps = {name: methods(tree) for name, tree in trees.items()}
    groups, negatives, evidence = [], [], []
    for name, module, method, raw, atoms, patterns in rows:
        node, kind = locate(method_maps[module][method], raw, name)
        fields = [f for f, _ in atoms]
        definition = lower(node, atoms, name)
        laws = law_text(name, fields, patterns)
        # Each mutation is an isolated proof case. The unchanged universal law
        # must be rejected by Lean, with an actual Python counterexample too.
        replacement, operator = mutate(node)
        changed_tree, mutated_sha = source_mutation(trees[module], node, replacement)
        changed_method = methods(changed_tree)[method]
        matches = [n for n in ast.walk(changed_method) if isinstance(n, ast.expr)
                   and key(n) == key(replacement)
                   and getattr(n, 'lineno', None) == node.lineno and getattr(n, 'col_offset', None) == node.col_offset]
        if len(matches) != 1:
            raise ProofError('mutant source extraction ambiguous: ' + name)
        mutant = lower(matches[0], atoms, name)
        # A single universally quantified law suffices to reject this mutant.
        negatives.append(('seh_cov_mut_' + name, API + mutant + '\n' + laws[0], 'false'))
        groups.append((definition, laws))
        evidence.append({'name': name, 'module': MODULES[module], 'method': method,
                         'kind': kind, 'line': node.lineno, 'end_line': node.end_lineno,
                         'column': node.col_offset, 'source_expression': ast.unparse(node),
                         'ast_sha256': digest(key(node)), 'observations': dict(atoms),
                         'policy_patterns': list(patterns), 'vectors': 2**len(fields),
                         'law_count': len(laws), 'mutation': {'operator': operator,
                         'expression': ast.unparse(replacement), 'mutated_module_ast_sha256': mutated_sha,
                         'case': negatives[-1][0]}})
    numeric_evidence = []
    swaps = {ast.Gt: ast.GtE, ast.GtE: ast.Gt, ast.Lt: ast.LtE, ast.LtE: ast.Lt,
             ast.Eq: ast.NotEq, ast.NotEq: ast.Eq}
    for name, module, method, raw, truth in numeric:
        nodes = [n for n in ast.walk(method_maps[module][method]) if isinstance(n, ast.Compare)
                 and key(n) == key(expr(raw))]
        if len(nodes) != 1 or len(nodes[0].ops) != 1 or type(nodes[0].ops[0]) not in swaps:
            raise ProofError('numeric comparison source drift: ' + name)
        node = nodes[0]
        def compare_definition(n):
            n = ast.Compare(left=ast.Name(id='left', ctx=ast.Load()), ops=copy.deepcopy(n.ops),
                            comparators=[ast.Name(id='right', ctx=ast.Load())])
            return f'def cov_num_{name}(left: Nat, right: Nat) -> bool:\n    return {ast.unparse(n)}\n'
        definition = compare_definition(node)
        # Concrete small-Nat examples avoid conflating a comparison schema
        # with the actual value or arithmetic of its runtime operands.
        vectors = [(1,2,truth[0]), (2,2,truth[1]), (3,2,truth[2]),
                   (0,1,truth[0]), (0,0,truth[1]), (1,0,truth[2])]
        laws = [f'@theorem\ndef case_num_{name}_{a}_{b}():\n    prove(cov_num_{name}({a}, {b}) == {want})\n'
                for a,b,want in vectors]
        replacement = copy.deepcopy(node)
        replacement.ops = [swaps[type(node.ops[0])]()]
        changed_tree, mutated_sha = source_mutation(trees[module], node, replacement)
        changed_method = methods(changed_tree)[method]
        changed = [n for n in ast.walk(changed_method) if isinstance(n, ast.Compare)
                   and key(n) == key(replacement) and n.lineno == node.lineno and n.col_offset == node.col_offset]
        if len(changed) != 1:
            raise ProofError('numeric mutant source extraction ambiguous: ' + name)
        mutant = compare_definition(changed[0])
        negatives.append(('seh_cov_mut_num_' + name, API + mutant + '\n' + '\n'.join(laws), 'false'))
        groups.append((definition, laws))
        numeric_evidence.append({'name':name,'module':MODULES[module], 'method':method,
                                 'line':node.lineno,'column':node.col_offset,'source_expression':ast.unparse(node),
                                 'ast_sha256':digest(key(node)), 'scope':'NAT_COMPARISON_SCHEMA_ONLY',
                                 'vectors': [list(v) for v in vectors], 'law_count':len(laws),
                                 'mutation':{'operator':'comparison_boundary_change','expression':ast.unparse(replacement),
                                             'mutated_module_ast_sha256':mutated_sha,'case':negatives[-1][0]}})
    # Keep books small enough for the existing native runner and Lean verdict.
    positive = []
    for offset in range(0, len(groups), 8):
        group = groups[offset:offset+8]
        positive.append((f'seh_cov_positive_{offset//8:02d}', API + '\n'.join(d for d, _ in group)
                         + '\n' + '\n'.join(l for _, laws in group for l in laws), 'valid'))
    covered = {(e['module'], e['method'], e['line'], e['column']) for e in evidence}
    census = []
    for module, m in method_maps.items():
        for name, method in m.items():
            # All if/while/conditional expressions, including those in nested
            # callbacks, are enumerated. Assign/return predicates are extra.
            decisions = [(n, kind) for n, kind in candidates(method) if kind in ('If','While','IfExp')]
            gaps = [{'line':n.lineno,'expression':ast.unparse(n),'kind':kind} for n,kind in decisions
                    if (MODULES[module],name,n.lineno,n.col_offset) not in covered]
            census.append({'module':MODULES[module], 'method':name, 'conditional_sites':len(decisions),
                           'covered_conditional_sites':len(decisions)-len(gaps), 'uncovered_conditional_sites':gaps,
                           'covered_observation_decisions':sum(e['module']==MODULES[module] and e['method']==name for e in evidence),
                           'effects_and_updates':'NOT_PROVED'})
    provenance = {'specification_path': spec.as_posix(), 'specification_sha256':spec_sha,
                  'scope':'SOURCE_LINKED_FINITE_DECISION_OBSERVATIONS_ONLY', 'baseline':baseline,
                  'decision_families':len(evidence), 'finite_cases':sum(e['vectors'] for e in evidence),
                  'coverage_laws':sum(e['law_count'] for e in evidence + numeric_evidence), 'mutation_controls':len(negatives),
                  'numeric_comparison_families':len(numeric_evidence),'numeric_boundary_laws':sum(e['law_count'] for e in numeric_evidence), 'numeric_comparisons':numeric_evidence,
                  'decisions':evidence, 'source_census':census,
                  'not_proved':['atomic observation acquisition','actual runtime operand values, signed arithmetic and counter derivation','branch effects and all mutable state updates','native C and Bend implementation refinement','cryptography and network semantics','concurrent histories','arbitrary bug detection']}
    return positive + negatives, provenance
