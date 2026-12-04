"""Functional proof scope, independent of full release candidate identity.

Keep complete original manifests and compare only the audited irrelevant leaf
paths. All unclassified changes (including shared routing, auth and accounting)
remain invalidating. Scope policy is deliberately not a filename wildcard.
"""
from __future__ import annotations
import re

SCHEMA = 'mcel.functional-evidence-scope.v1'
# These files are owned by Email and OnlyOffice. Worker/Requester/SLH routes
# do not execute their handlers. Shared dispatch, credentials, wallet, lifecycle,
# and transport modules are NOT excluded. Add new exceptions only after audit.
UNRELATED_APP_LEAVES = frozenset({
    'main_computer/mcel_email_managed_servers.py',
    'main_computer/mcel_email_task_lease.py',
    'main_computer/mcel_onlyoffice_application.py',
})

# Exact acceptance-only revision transitions; filled by packaging, never a
# wildcard exemption for future test or validator edits.
TRANSITIONS = {'tools/fa06_fa08_acceptance.py': ('151834dabab3d68f3fab4de82301dc3755f326551eb65f4abf99727063bd159d', '60197507928d7dce8ce6335188ae7c4d7cf0c9b19c2fc4a6152cda260dd61320'), 'tools/fa10b_native_worker.py': ('9c2f5c538d9f50960d8d016ec6e4208fd7fa5ed7038bd998721a4b1697648402', '0f39020f37d2e4b3a2493b89f52b80da1caaa86d0a6edface56c19fe6ffa9fd0'), 'tools/fa11_native_requester.py': ('8f686d894be4310e66fe93bd678eb2277dbd0149fb1934a86f64c5291f384887', '28f54869df2d785f826f7632d8a549cad74e2c4a1b4f5ef12e906f3cf95ba45f')}


def valid_manifest(value):
    return isinstance(value, dict) and bool(value) and all(
        isinstance(k, str) and k and not k.startswith('/') and '\\' not in k
        and '..' not in k.split('/') and isinstance(v, str)
        and re.fullmatch(r'[a-f0-9]{64}', v) is not None for k,v in value.items())


def comparison(old, current):
    """Return the actual changed paths, with exact reason for each exemption."""
    if not valid_manifest(old) or not valid_manifest(current):
        return {'equivalent':False,'changed_paths':[], 'scope_exemptions':{},'blocking_paths':[], 'reason':'MANIFEST_INVALID'}
    changed=sorted(k for k in old.keys() | current.keys() if old.get(k)!=current.get(k))
    exempt={}
    for k in changed:
        if k in UNRELATED_APP_LEAVES:
            exempt[k]='UNRELATED_APPLICATION_LEAF'
        elif k in TRANSITIONS and (old.get(k),current.get(k))==TRANSITIONS[k]:
            exempt[k]='EXACT_ACCEPTANCE_VALIDATOR_REVISION'
    blocked=[k for k in changed if k not in exempt]
    return {'equivalent':not blocked,'changed_paths':changed,'scope_exemptions':exempt,'blocking_paths':blocked,
            'reason':'SCOPED_SOURCE_EQUIVALENT' if not blocked else 'RELEVANT_OR_UNCLASSIFIED_SOURCE_CHANGED'}


def receipt_matches(row,current,*,require_after=False):
    from tools.fa06_fa08_acceptance import manifest_fingerprint
    old=row.get('source_manifest')
    if row.get('status')!='PASS' or not valid_manifest(old): return False
    digest=row.get('source_fingerprint')
    if digest not in (manifest_fingerprint(old),manifest_fingerprint(old,legacy_windows=True)): return False
    after=row.get('source_fingerprint_after')
    if (require_after or after is not None) and after!=digest: return False
    if row.get('changed_paths_during_run'): return False
    return comparison(old,current)['equivalent']
