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

# The native Worker/Requester and isolated accounting/signer producers do
# not call the application acceptance orchestrator or repository truth audit.
# Their source changes are certification-only, not financial proof changes.
# Do not exempt addition/removal or changes to shared application authority.
CERTIFICATION_ONLY_LEAVES = frozenset({
    'main_computer/mcel_acceptance_runner.py',
    'main_computer/mcel_truth_audit.py',
})

# Exact acceptance-only revision transitions; filled by packaging, never a
# wildcard exemption for future test or validator edits.
TRANSITIONS = {'tools/fa06_fa08_acceptance.py': ('151834dabab3d68f3fab4de82301dc3755f326551eb65f4abf99727063bd159d', '60197507928d7dce8ce6335188ae7c4d7cf0c9b19c2fc4a6152cda260dd61320'), 'tools/fa10b_native_worker.py': ('9c2f5c538d9f50960d8d016ec6e4208fd7fa5ed7038bd998721a4b1697648402', '0f39020f37d2e4b3a2493b89f52b80da1caaa86d0a6edface56c19fe6ffa9fd0'), 'tools/fa11_native_requester.py': ('8f686d894be4310e66fe93bd678eb2277dbd0149fb1934a86f64c5291f384887', '28f54869df2d785f826f7632d8a549cad74e2c4a1b4f5ef12e906f3cf95ba45f')}


# RC05A2: exact reviewed Web Studio remote-publication transition only.
# These are functional proof equivalences, not deployment or Web Studio
# acceptance. Both endpoint digests (or explicit absence) must match.
# In particular the new Coolify leaf calls shared controller APIs only from
# Web Studio publication/discovery; shared API, routing, auth and finance
# sources remain in the manifest. No permanent Web Studio path exemption.
REVIEWED_APPLICATION_TRANSITIONS = {
    'main_computer/mcel_web_studio_application.py': (
        'd446e2aca21ad817bb50d1f9794bc09de877d55934a77a38f0b68756fddc88b9',
        '186f64e445daae4354eb31fc5470a2fc57bd48a52ebbe517220e1e916f579fce'),
    'main_computer/web_studio_coolify.py': (
        None,
        '3fa95b9ea8d406b7d3a0f224e2a58d3319b10b7751bec61cec7af82519121909'),
    'main_computer/web_studio_publishing.py': (
        '7542c424dc2659c52f42a8dbfca7e5d7d95b22201b2eecddf6a01a9623cc12a2',
        'cb231728168fbab7f7fa828bc6b1a214040574772d87f645b5d1329a62454f6f'),
    'main_computer/web_studio_remote_release.py': (
        '7d914c5c00a9019c37fce1f44004bb92e5cc6ca9237cb74e27186802d002ecde',
        '3565bb2e532c351b356f771fcc7ffda79175c159faf250713890c3e7c4ebe5d2'),
}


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
        elif k in CERTIFICATION_ONLY_LEAVES and k in old and k in current:
            exempt[k]='UNRELATED_CERTIFICATION_CONSUMER_REVISION'
        elif k in TRANSITIONS and (old.get(k),current.get(k))==TRANSITIONS[k]:
            exempt[k]='EXACT_ACCEPTANCE_VALIDATOR_REVISION'
        elif k in REVIEWED_APPLICATION_TRANSITIONS and (old.get(k),current.get(k))==REVIEWED_APPLICATION_TRANSITIONS[k]:
            exempt[k]='EXACT_REVIEWED_APPLICATION_REVISION'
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
