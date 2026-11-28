"""Link SEH's application-owned proof file to real, pinned source decisions.

No import of the SEH runtime, no application modifications, and no assumed
axioms in the emitted Bend book. The proof concerns Boolean abstractions of
source decisions, not the correctness of their acquisition or execution.
"""
from __future__ import annotations

import ast
from pathlib import Path

from .proof_system import ProofError
from .proof_seh import _key, _only
from .proof_stateful import digest, read_source, seh_linked, replace_exact

SPEC = Path('main_computer/seh/proof.py')
API = 'tools.python3_to_bend2.proof_system'
REQUIRED_LAWS = (
    'wrong_proof_type_refused', 'invalid_signature_refused',
    'valid_proof_passes_guard', 'admission_requires_tunnel',
    'admission_respects_total_capacity', 'admission_respects_pending_capacity',
    'admission_respects_admin_capacity', 'admin_limit_does_not_block_worker',
    'eligible_admin_passes_guard', 'native_admission_matches_python',
    'lab_never_falls_back_to_primary_client', 'primary_never_falls_back_to_lab_client',
    'lab_never_falls_back_to_primary_tunnel', 'primary_never_falls_back_to_lab_tunnel',
    'lab_duplicate_or_full_refused', 'readiness_requires_primary_tunnel',
    'liveness_independent_of_primary_tunnel', 'invalid_worker_frame_refused',
    'invalid_tunnel_data_refused', 'native_budget_cannot_pass_when_over_limit',
    'native_budget_matches_python',
)


def _expr(text):
    return ast.parse(text, mode='eval').body


def _match(nodes, expected, label):
    return _only((n for n in nodes if _key(n) == _key(expected)), label)


def extract_relay_policy(source):
    tree = ast.parse(source)
    cls = _only((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'SEHRelay'), 'relay class')
    methods = {n.name: n for n in cls.body if isinstance(n, ast.FunctionDef)}
    functions, evidence = [], {}

    def statement(method, text):
        expected = ast.parse(text).body[0]
        return _match(ast.walk(methods[method]), expected, method + ': ' + text.splitlines()[0])

    def function(name, method, node, expr, atoms):
        """Replace only entire AST operands; no hand-written guard result."""
        lookup = {_key(_expr(raw)): field for raw, field in atoms}
        seen = []
        class Abstract(ast.NodeTransformer):
            def visit(self, n):
                if _key(n) in lookup:
                    field = lookup[_key(n)]
                    seen.append(field)
                    return ast.copy_location(ast.Name(id=field, ctx=ast.Load()), n)
                return super().visit(n)
        lowered = Abstract().visit(_expr(ast.unparse(expr)))
        if sorted(seen) != sorted(field for _, field in atoms):
            raise ProofError('incomplete abstraction: ' + name)
        fields = [field for _, field in atoms]
        signature = ', '.join(field + ': bool' for field in fields)
        if isinstance(lowered, ast.IfExp):
            # Existing verified frontend supports terminal if/else, not IfExp.
            body = ('    if ' + ast.unparse(lowered.test) + ':\n        return ' + ast.unparse(lowered.body)
                    + '\n    else:\n        return ' + ast.unparse(lowered.orelse))
        else:
            body = '    return ' + ast.unparse(lowered)
        functions.append(f'def {name}({signature}) -> bool:\n{body}\n')
        evidence[name] = {'method': method, 'line_start': node.lineno,
                          'line_end': node.end_lineno, 'ast_sha256': digest(_key(node)),
                          'source_expression': ast.unparse(expr), 'abstraction': dict(atoms)}

    n = statement('_handle_slh', '''if result.get('type') != 'seh.auth.proof' or not verify_object(self.slh_public_key, statement, result.get('signature', '')):
    ws.close(code=1008, reason='SLH_IDENTITY_REJECTED')
    return''')
    # Keep the actual polarity of both operands. The source type check is a
    # not-equal comparison, so expose a type-invalid observation directly and
    # invert that argument at the theorem boundary in a generated wrapper.
    function('raw_auth_refusal', '_handle_slh', n, n.test, [
        ("result.get('type') != 'seh.auth.proof'", 'wrong_type'),
        ("verify_object(self.slh_public_key, statement, result.get('signature', ''))", 'signature_ok')])
    functions.append('def auth_refusal(proof_type_ok: bool, signature_ok: bool) -> bool:\n    return raw_auth_refusal(not proof_type_ok, signature_ok)\n')
    n = statement('_handle_slh', '''if lab_id in self._lab_slhs or len(self._lab_slhs) >= MAX_LAB_TUNNELS:
    ws.close(code=1008, reason='LAB_TUNNEL_UNAVAILABLE')
    return''')
    function('lab_refusal', '_handle_slh', n, n.test, [
        ('lab_id in self._lab_slhs', 'duplicate'), ('len(self._lab_slhs) >= MAX_LAB_TUNNELS', 'full')])
    n = statement('_handle_slh', 'client = self._lab_clients.get((lab_id, sid)) if lab_id else self._clients.get(sid)')
    function('client_registry', '_handle_slh', n, n.value, [
        ('lab_id', 'lab'), ('self._clients.get(sid)', 'primary_present'),
        ('self._lab_clients.get((lab_id, sid))', 'lab_present')])
    n = statement('_send_slh', 'target = self._lab_slhs.get(lab_id) if lab_id else self._slh')
    function('tunnel_registry', '_send_slh', n, n.value, [
        ('lab_id', 'lab'), ('self._slh', 'primary_present'), ('self._lab_slhs.get(lab_id)', 'lab_present')])
    # Admission must select the very same tunnel registry as transmission.
    admission = statement('_handle_client', 'tunnel = self._lab_slhs.get(lab_id) if lab_id else self._slh')
    evidence['tunnel_registry']['admission_ast_sha256'] = digest(_key(admission))
    evidence['tunnel_registry']['admission_line'] = admission.lineno
    n = statement('tunnel_ready', 'return self._slh is not None')
    evidence['primary_readiness_source'] = {'line_start': n.lineno, 'ast_sha256': digest(_key(n)), 'source_expression': ast.unparse(n.value)}
    n = statement('process_request', "status = HTTPStatus.OK if request.path == '/healthz' or ready else HTTPStatus.SERVICE_UNAVAILABLE")
    ready = statement('process_request', 'ready = self.tunnel_ready')
    function('health_status_ok', 'process_request', n, n.value.test, [
        ("request.path == '/healthz'", 'is_health'), ('ready', 'primary_ready')])
    evidence['health_status_ok']['readiness_ast_sha256'] = digest(_key(ready))
    n = statement('_handle_client', 'if not isinstance(raw, bytes) or len(raw) > MAX_FRAME:\n    break')
    function('worker_frame_refusal', '_handle_client', n, n.test, [
        ('isinstance(raw, bytes)', 'binary'), ('len(raw) > MAX_FRAME', 'oversized')])
    n = statement('_handle_slh', '''if not isinstance(encoded, str) or len(encoded) > MAX_FRAME * 2:
    self._stream_event('relay_initiated_invalid_frame_close', sid, ws=client)
    self._schedule_client_close(client, code=1008, reason='INVALID_STREAM_FRAME')
    continue''')
    function('encoded_data_refusal', '_handle_slh', n, n.test, [
        ('isinstance(encoded, str)', 'text'), ('len(encoded) > MAX_FRAME * 2', 'oversized')])
    return '\n'.join(functions), evidence


def link(root=Path('.')):
    root = Path(root)
    # Reuse the existing exact Python/native source and runtime fingerprint gate.
    prior, provenance = seh_linked(root)
    definitions = [n for n in ast.parse(prior).body if isinstance(n, ast.FunctionDef) and not n.decorator_list]
    policy, evidence = extract_relay_policy(read_source(root / 'main_computer/seh/relay.py'))
    spec = read_source(root / SPEC)
    nodes = ast.parse(spec).body
    if (not nodes or not isinstance(nodes[0], ast.ImportFrom) or nodes[0].module != API
            or nodes[0].level or [(n.name, n.asname) for n in nodes[0].names] != [('theorem', None), ('assume', None), ('prove', None)]
            or any(not isinstance(n, ast.FunctionDef) or len(n.decorator_list) != 1
                   or not isinstance(n.decorator_list[0], ast.Name) or n.decorator_list[0].id != 'theorem' for n in nodes[1:])):
        raise ProofError('SEH proof file must contain only the proof API import and theorem declarations')
    names = [n.name for n in nodes[1:]]
    if len(names) != len(set(names)) or not set(REQUIRED_LAWS).issubset(names):
        raise ProofError('SEH proof obligation inventory incomplete or duplicated')
    source = ('from ' + API + ' import theorem, assume, prove\n\n'
              + '\n\n'.join(ast.unparse(n) for n in definitions) + '\n\n'
              + policy + '\n\n' + '\n\n'.join(ast.unparse(n) for n in nodes[1:]) + '\n')
    provenance.update(specification_path=SPEC.as_posix(), specification_sha256=digest(spec),
                      required_laws=list(REQUIRED_LAWS), law_inventory=names,
                      relay_decisions=evidence, scope='SOURCE_LINKED_BOOLEAN_POLICY_ONLY',
                      additional_assumptions=[
                          'proof type and signature flags accurately reflect parsed input and cryptographic verification',
                          'lab selector reflects valid lab identifier truthiness; registry observations refer to the exact source key',
                          'registry lookups and readiness snapshots remain valid for the decision being reasoned about',
                          'health status law applies only to the health and readiness routes',
                          'frame type and length observations correctly reflect actual decoded WebSocket values',
                      ])
    return source, provenance


def inventory(root=Path('.')):
    source, provenance = link(root)
    # Negative controls alter only the generated verification book, never the app.
    return [('seh_high_level', source, 'valid'),
            ('seh_high_level_auth_mutation', replace_exact(source, 'return wrong_type or not signature_ok', 'return wrong_type and not signature_ok'), 'false'),
            ('seh_high_level_routing_mutation', replace_exact(source, 'def client_registry(lab: bool, primary_present: bool, lab_present: bool) -> bool:\n    if lab:\n        return lab_present', 'def client_registry(lab: bool, primary_present: bool, lab_present: bool) -> bool:\n    if lab:\n        return primary_present'), 'false'),
            ('seh_high_level_budget_mutation', replace_exact(source, 'return stream_limit_hit or aggregate_limit_hit', 'return stream_limit_hit and aggregate_limit_hit'), 'false')], provenance
