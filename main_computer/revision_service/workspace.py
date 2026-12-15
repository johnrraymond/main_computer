"""Bounded read-only UI projections for the already admitted revision service.

No write authority, no new listener, no execution or automatic remote probes.
"""
from __future__ import annotations
import json
from .selected import SelectedRevisions
from .service import RevisionError, within


def dispatch_workspace(service, method, parts, query):
    from main_computer.viewport_routes_revision_service import ID, query_fields, integer
    if method != 'GET' or len(parts) != 3 or parts[0] != 'repositories' or not ID.fullmatch(parts[1]):
        return None
    pid, kind = parts[1:]
    if kind == 'workspace':
        query_fields(query)
        with service.db() as db:
            row, root = service.record(db, pid)
            project = service.public(row)
        writable = (not project['locked'] and not project['archived'] and within(root, service.write_roots)
                    and root not in service.write_roots)
        evidence = service.git.probe(root)
        state = service.git.state(root) if evidence.get('supported') else None
        return 200, {'ok': True, 'project': project, 'repository': evidence, 'head': state,
                     'isolated_write_scope': writable, 'production_write_scope': not project['locked'] and not project['archived'] and root in service.production_paths and service.writable(root), 'production_cutover': bool(service.production_paths)}
    if kind != 'operation-list':
        return None
    q = query_fields(query, ('before', 'limit'))
    before = integer(q.get('before', '0'), 0, 99999999)
    limit = integer(q.get('limit', '20'), 1, 40)
    selected = SelectedRevisions(service)
    with selected.db() as db:
        service.record(db, pid)
        rows = db.execute('''SELECT o.rowid AS position,o.id,o.payload,p.payload AS plan_payload
                            FROM revision_operations o JOIN revision_plans p ON p.id=o.plan_id
                            WHERE o.pid=? AND (?=0 OR o.rowid<?) ORDER BY o.rowid DESC LIMIT ?''',
                          (pid, before, before, limit + 1)).fetchall()
        results = []
        for row in rows[:limit]:
            op = json.loads(row['payload']); plan = json.loads(row['plan_payload'])
            results.append({'id': row['id'], 'kind': plan['kind'], 'state': op['state'],
                            'created_at': op['created_at'], 'updated_at': op.get('updated_at'), 'code': op.get('code')})
    return 200, {'ok': True, 'project_id': pid, 'operations': results,
                 'next_before': rows[limit - 1]['position'] if len(rows) > limit else None}
