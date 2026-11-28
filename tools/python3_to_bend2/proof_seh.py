"""Extract a source-linked pure obligation from the real SEH admission guard.

The extraction is deliberately fail-closed: any unexpected condition shape or
location is rejected. Boolean inputs stand for locked-snapshot predicates, not
for mutable connection state. This does NOT certify the C/Bend admission ledger.
"""
from __future__ import annotations

import ast
import hashlib
from pathlib import Path

from .proof_system import ProofError

RELAY = Path('main_computer/seh/relay.py')
EXPECTED = (
    ('tunnel_missing', 'tunnel is None'),
    ('total_limit_hit', 'len(self._clients) + len(self._lab_clients) >= self.max_clients'),
    ('pending_limit_hit', 'len(self._pending_clients) >= min(MAX_PENDING_CLIENTS, self.max_clients)'),
    ('is_admin', "purpose == 'admin'"),
    ('admin_limit_hit', 'len(self._admin_streams) >= MAX_ADMIN_CLIENTS'),
)


def _key(node):
    return ast.dump(node,include_attributes=False)


def _only(items,label):
    items=list(items)
    if len(items)!=1:
        raise ProofError('SEH guard extraction expected exactly one '+label)
    return items[0]


def extract(root=Path('.')):
    path=Path(root)/RELAY
    raw=path.read_bytes()
    tree=ast.parse(raw.decode('utf-8'),filename=str(path))
    cls=_only((x for x in tree.body if isinstance(x,ast.ClassDef) and x.name=='SEHRelay'),'SEHRelay')
    fn=_only((x for x in cls.body if isinstance(x,ast.FunctionDef) and x.name=='_handle_client'),'_handle_client')
    locked=_only((x for x in fn.body if isinstance(x,ast.With) and len(x.items)==1 and _key(x.items[0].context_expr)==_key(ast.parse('self._lock',mode='eval').body) and x.items[0].optional_vars is None),'admission lock')
    target=_only((x for x in locked.body if isinstance(x,ast.If) and len(x.body)==2 and isinstance(x.body[0],ast.Expr) and _key(x.body[0].value)==_key(ast.parse("ws.close(code=1013, reason='SLH_UNAVAILABLE_OR_BUSY')",mode='eval').body) and isinstance(x.body[1],ast.Return) and x.body[1].value is None and not x.orelse),'locked refusal branch')
    expected='tunnel is None or len(self._clients) + len(self._lab_clients) >= self.max_clients or len(self._pending_clients) >= min(MAX_PENDING_CLIENTS, self.max_clients) or (purpose == "admin" and len(self._admin_streams) >= MAX_ADMIN_CLIENTS)'
    if _key(target.test)!=_key(ast.parse(expected,mode='eval').body):
        raise ProofError('SEH admission guard changed; re-review abstraction and obligations')
    mapping={_key(ast.parse(expr,mode='eval').body): name for name,expr in EXPECTED}
    used=[]
    class Abstract(ast.NodeTransformer):
        def visit(self,node):
            k=_key(node)
            if k in mapping:
                used.append(mapping[k]); return ast.copy_location(ast.Name(id=mapping[k],ctx=ast.Load()),node)
            return super().visit(node)
    # Parse a fresh copy so the audited source AST is never modified.
    expr=Abstract().visit(ast.parse(ast.unparse(target.test),mode='eval').body)
    if sorted(used)!=sorted(name for name,_ in EXPECTED):
        raise ProofError('SEH admission abstraction incomplete')
    names=[name for name,_ in EXPECTED]
    signature=', '.join(n+': bool' for n in names)
    args=', '.join(names)
    text='from tools.python3_to_bend2.proof_system import theorem, assume, prove\n\n'
    text+=f'def refuse_admission({signature}) -> bool:\n    return {ast.unparse(expr)}\n'
    for name,condition,goal in [
        ('missing_tunnel_refuses','tunnel_missing',f'refuse_admission({args})'),
        ('total_limit_refuses','total_limit_hit',f'refuse_admission({args})'),
        ('pending_limit_refuses','pending_limit_hit',f'refuse_admission({args})'),
        ('admin_limit_refuses','is_admin and admin_limit_hit',f'refuse_admission({args})'),
        ('worker_unaffected_by_admin_limit','not tunnel_missing and not total_limit_hit and not pending_limit_hit and not is_admin',f'not refuse_admission({args})'),
        ('admissible_admin_not_refused','not tunnel_missing and not total_limit_hit and not pending_limit_hit and is_admin and not admin_limit_hit',f'not refuse_admission({args})'),
    ]:
        text+=f'\n@theorem\ndef {name}({signature}):\n    assume({condition})\n    prove({goal})\n'
    provenance={'path':RELAY.as_posix(),'source_sha256':hashlib.sha256(raw).hexdigest(),
        'line_start':target.test.lineno,'line_end':target.test.end_lineno,
        'ast_sha256':hashlib.sha256(_key(target.test).encode()).hexdigest(),
        'abstraction':dict(EXPECTED),'scope':'LOCKED_PREDICATE_ONLY',
        'not_certified':['predicate input acquisition','integer/count semantics','lock atomicity','native ledger correspondence','full SEH']}
    return text,provenance
