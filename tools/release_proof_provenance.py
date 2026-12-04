"""Historical receipt integrity and candidate applicability are separate decisions.

No receipt is rewritten, no network or payment is made. A hash-only historical
run cannot retroactively acquire candidate or deployment provenance.
"""
from __future__ import annotations

from pathlib import Path

CORE = {
    'fa10b-native-worker': 'native-worker',
    'fa11-native-requester': 'native-requester',
    'fa06-requester-isolated': 'requester',
    'fa07-pinky-policy': 'pinky',
    'fa07-org-maintenance': 'maintenance',
    'fa07-testnet-readiness': 'testnet-readiness',
}
SAFE_REFRESH = {
    'fa10b-native-worker': ['python', '-m', 'tools.fa10b_native_worker'],
    'fa11-native-requester': ['python', '-m', 'tools.fa11_native_requester'],
    'fa06-requester-isolated': ['python', '-c', "from tools.fa06_fa08_acceptance import run_isolated; raise SystemExit(0 if run_isolated('requester') else 2)"],
    'fa07-pinky-policy': ['python', '-c', "from tools.fa06_fa08_acceptance import run_isolated; raise SystemExit(0 if run_isolated('pinky') else 2)"],
    'fa07-org-maintenance': ['python', '-c', "from tools.fa06_fa08_acceptance import run_isolated; raise SystemExit(0 if run_isolated('maintenance') else 2)"],
}


def core_original_valid(key, row):
    """Validate original receipt against its own manifest, not today's files.

    This is a historical integrity check only. It cannot grant current scope
    equivalence. Use the original suite's semantic checks and platform rules.
    """
    from tools import fa06_fa08_acceptance as fa
    from tools.fa12_evidence_scope import receipt_matches
    from tools import fa10b_native_worker as worker, fa11_native_requester as requester
    try:
        lane = CORE[key]
        if not receipt_matches(row, row.get('source_manifest'), require_after=lane in ('native-worker','native-requester')):
            return False
        if lane in ('native-worker', 'native-requester'):
            m = worker if lane == 'native-worker' else requester
            return (row.get('schema') == m.SCHEMA and row.get('scope') == m.SCOPE
                    and row.get('public_mutations') is False and m.guards_valid(row.get('tests')))
        if lane == 'testnet-readiness':
            return fa._readiness_receipt(row, row['source_fingerprint'])
        return (row.get('schema') == fa.SCHEMA and row.get('lane') == lane
                and row.get('scope') == 'isolated-no-public-spending'
                and row.get('platform') in ('nt','posix')
                and fa.cases_valid(row.get('tests'), lane, row['platform']))
    except (KeyError, TypeError, AttributeError, ValueError):
        return False


def historic_core(root, rejected):
    """Keep authentic stale receipts discoverable without admitting them as current."""
    from tools import release_acceptance as release
    from tools import fa06_fa08_acceptance as fa
    from tools import fa10b_native_worker as worker, fa11_native_requester as requester
    from tools.fa12_evidence_scope import comparison
    result = {}
    for bad in rejected:
        key = bad.get('key')
        if key not in CORE:
            continue
        try:
            path = Path(bad['path'])
            p = (root / path).resolve()
            if not p.is_relative_to(root.resolve()) or not p.is_file():
                continue
            row = release.obj(p)
            if not core_original_valid(key, row):
                continue
            manifest_fn = {'native-worker':worker.manifest,'native-requester':requester.manifest}.get(CORE[key], fa.source_manifest)
            current = manifest_fn(root)
            scope = comparison(row['source_manifest'], current)
            result[key] = {'path':path.as_posix(),'sha256':release.sha(p),
                           'disposition':'HISTORICAL_SCOPED_ONLY',
                           'source_fingerprint':row['source_fingerprint'],
                           'source_provenance':'ORIGINAL_MANIFEST_VERIFIED',
                           'matches_current_source':False,
                           'current_source_fingerprint':fa.manifest_fingerprint(current),
                           'source_scope_comparison':scope,
                           'limitation':'Original receipt validated; current applicability not established.'}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            continue
    return result


def proof_plan(found, rejected, stale, requirements):
    """Per-proof invalidation, deduplicated across all consuming criteria.

    The only automatic actions proposed are known isolated/no-payment guard
    suites. Signing, deployment, browser work and ledger operations never
    become automatic commands. Unknown provenance remains explicitly open.
    """
    keys = sorted({k for proof in requirements.values() for k in proof})
    out = {}
    for key in keys:
        item = found.get(key) or stale.get(key)
        consumers = sorted(k for k,v in requirements.items() if key in v)
        if not item:
            state = 'EVIDENCE_MISSING_OR_INVALID'
        elif key in stale:
            state = 'HISTORICAL_VALID_CURRENT_SCOPE_UNVERIFIED'
        elif item.get('matches_current_source') is True:
            state = 'SOURCE_MATCH_DEPLOYMENT_BINDING_REQUIRED'
        elif (item.get('source_provenance') == 'SCOPED_SOURCE_EQUIVALENT'
              and item.get('source_scope_comparison',{}).get('equivalent') is True):
            state = 'SCOPED_SOURCE_EQUIVALENT_CANDIDATE_BINDING_REQUIRED'
        else:
            state = 'HISTORICAL_VALID_CANDIDATE_PROVENANCE_REQUIRED'
        row = {'state':state,'criteria':consumers,'automatic_execution':False,
               'financial_replay_authorized':False}
        if item:
            row.update(evidence={'path':item.get('path'),'sha256':item.get('sha256')},
                       blocking_paths=item.get('source_scope_comparison',{}).get('blocking_paths',[]))
        if key in stale or not item:
            if key in SAFE_REFRESH:
                row['isolated_refresh_command'] = SAFE_REFRESH[key]
            elif key in CORE:
                row['action']='Review exact dependencies; isolated policy/maintenance or separately authorized nonpayment readiness only.'
        if key.startswith(('browser-','fa05-','fa09-','R03','R04','R05')):
            row['action']='Preserve original operation; establish source and deployed artifact equivalence before considering any new authorized test.'
        out[key] = row
    return out
