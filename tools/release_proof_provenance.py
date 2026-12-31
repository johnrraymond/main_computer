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
# Each command is an inspected existing producer, not a gate's suggested command.
_FA01_LIVE = ['python', '-m', 'tools.chain_hub_functional_acceptance', '--suite', 'live']
_FA02_RECOVERY = ['python', '-m', 'tools.fa02_financial_acceptance', '--suite', 'recovery']
SAFE_REFRESH = {
    **dict.fromkeys(('fa01-public-mainnet', 'fa01-public-testnet', 'fa01-topology-finality', 'fa01-all-hubs'), _FA01_LIVE),
    **dict.fromkeys(('crash', 'fa02-durability'), _FA02_RECOVERY),
    'chain-mainnet': ['python', '-m', 'scripts.smoke_hub_network_client', '--network', 'mainnet', '--skip-level4'],
    'chain-testnet': ['python', '-m', 'scripts.smoke_hub_network_client', '--network', 'testnet', '--skip-level4'],
    'fa01-quorum': ['python', '-m', 'tools.chain_hub_functional_acceptance', '--suite', 'quorum'],
    'fa01-isolation': ['python', '-m', 'tools.chain_hub_functional_acceptance', '--suite', 'isolation'],
    'fa04-seh-lifecycle': ['python', '-m', 'tools.fa04_seh_acceptance', '--suite', 'lifecycle'],
    'secure-gateway': ['python', '-m', 'tools.mcel_secure_functional_smoke'],
    'passthrough': ['python', '-m', 'tools.slh_seh_lab.org_msk_passthrough'],
    'resident': ['python', '-m', 'tools.slh_seh_lab.org_msk_passthrough', '--resident'],
    'worker-identity': ['python', '-m', 'tools.mcel_worker_identity_live_acceptance'],
    'install-release-fixtures': ['python', '-m', 'tools.install_recovery_smoke', '--release-fixtures'],
    'source-preflight': ['python', '-m', 'tools.release_diagnosis', '--write-report', '--timeout', '900'],
    'fa10b-native-worker': ['python', '-m', 'tools.fa10b_native_worker'],
    'fa11-native-requester': ['python', '-m', 'tools.fa11_native_requester'],
    'fa06-requester-isolated': ['python', '-c', "from tools.fa06_fa08_acceptance import run_isolated; raise SystemExit(0 if run_isolated('requester') else 2)"],
    'fa07-pinky-policy': ['python', '-c', "from tools.fa06_fa08_acceptance import run_isolated; raise SystemExit(0 if run_isolated('pinky') else 2)"],
    'fa07-org-maintenance': ['python', '-c', "from tools.fa06_fa08_acceptance import run_isolated; raise SystemExit(0 if run_isolated('maintenance') else 2)"],
}

# Not part of SAFE_REFRESH: this invokes the existing Testnet-only signing
# producer only when the certification caller explicitly authorizes signing.
TESTNET_READINESS_REFRESH = ['python', '-c', "from tools.fa06_fa08_acceptance import run_readiness; raise SystemExit(0 if run_readiness() else 2)"]


# These existing lanes explicitly require separate operator authorization. Do
# not infer permission from --certify or from an historical PASS receipt.
AUTHORIZATION_REQUIRED = {
    'fa07-testnet-readiness': '--authorize-testnet-org-signing',
    'fa04-remote-ui': 'disposable enrollment',
    'approval': 'disposable enrollment',
    'auth-persistence': 'Main Computer restart',
    'slh-resident-authority': 'resident mutations',
    'slh-resident-lifecycle': 'resident restart',
    'restart': 'resident restart',
    'R03A': 'paid work', 'R03C': 'paid work', 'R04': 'paid work', 'R05': 'settlement',
    'fa02-failed-work': 'Testnet work', 'fa02-cancelled-offer': 'Testnet work',
    'fa02-testnet-settlement': 'Testnet settlement', 'fa09-reserve-sweep': 'reserve sweep',
    'fa09-resident-requester': 'paid requester work',
    'browser-requester-enforcement': 'separate browser acceptance',
    'browser-work-cycle': 'paid browser work', 'fa05-wallet-msk': 'paid browser campaign',
    'fa05-offer-registration': 'paid browser campaign',
}


def needs_refresh(item):
    """Use established applicability/freshness checks, never invent a TTL.

    Historical reports without current-source metadata are not candidate proof,
    but replaying an unbound producer cannot manufacture that metadata either.
    """
    if item is None or item.get('fresh') is False or item.get('current_scope_verified') is False:
        return True
    return item.get('matches_current_source') is False and not (
        item.get('source_provenance') == 'SCOPED_SOURCE_EQUIVALENT'
        and item.get('source_scope_comparison', {}).get('equivalent') is True)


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

    Automatic actions are limited to inspected read-only and isolated producers.
    Signing requires its existing explicit opt-in. Unknown provenance remains open.
    """
    keys = sorted({k for proof in requirements.values() for k in proof})
    out = {}
    for key in keys:
        item = found.get(key) or stale.get(key)
        consumers = sorted(k for k,v in requirements.items() if key in v)
        if not item:
            state = 'EVIDENCE_MISSING_OR_INVALID'
        elif key in stale or needs_refresh(item):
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
        if key in stale or needs_refresh(item):
            if key in SAFE_REFRESH:
                row['isolated_refresh_command'] = SAFE_REFRESH[key]
            elif key in AUTHORIZATION_REQUIRED:
                row['authorization_required'] = AUTHORIZATION_REQUIRED[key]
                row['action'] = 'Separate operator authorization and existing producer required; no automatic replay.'
            elif key in CORE:
                row['action']='Review exact dependencies; isolated policy/maintenance or separately authorized nonpayment readiness only.'
        if key.startswith(('browser-','fa05-','fa09-','R03','R04','R05')):
            row['action']='Preserve original operation; establish source and deployed artifact equivalence before considering any new authorized test.'
        out[key] = row
    return out


# Authorized producers, grouped by the operator decision that permits them.
# A category runs only when the caller names it explicitly; certification
# alone never implies any of these.
_WORKER = ['python', '-m', 'tools.worker_consolidated_acceptance', '--run-missing',
           '--authorize-testnet-work', '--authorize-mainnet-work']
_WORKER_SETTLEMENT = [*_WORKER, '--authorize-mainnet-settlement']
AUTHORIZED_REFRESH = {
    'paid-work': dict.fromkeys(
        ('R03A', 'R03C', 'R04', 'R05', 'fa02-failed-work', 'fa02-cancelled-offer'), _WORKER),
    'settlement': {
        'fa02-testnet-settlement': _WORKER_SETTLEMENT,
        # fa09 receipts bind to source fingerprint; only their own lanes
        # can refresh them, the worker producer reuses historical reports.
        'fa09-reserve-sweep': ['python', '-m', 'tools.slh_seh_lab.live_economy',
                               '--lane', 'reserve-sweep',
                               '--authorize-testnet-reserve-sweep'],
        'fa09-resident-requester': ['python', '-m', 'tools.slh_seh_lab.live_economy',
                                    '--lane', 'resident-requester',
                                    '--authorize-resident-requester'],
    },
    'enrollment': {
        'approval': ['python', '-m', 'tools.mcel_worker_identity_live_acceptance',
                     '--approval-path', '--authorize-disposable-enrollment'],
        # Remote UI proof is the SEH transport run, not local approval.
        'fa04-remote-ui': ['python', '-m', 'tools.fa04_seh_acceptance',
                           '--suite', 'remote-ui',
                           '--authorize-disposable-enrollment'],
    },
    'resident': dict.fromkeys(
        ('restart', 'auth-persistence', 'slh-resident-authority', 'slh-resident-lifecycle'),
        ['python', '-m', 'tools.slh_seh_lab.org_msk_passthrough', '--resident']),
    'browser': dict.fromkeys(
        ('browser-requester-enforcement', 'browser-work-cycle', 'fa05-wallet-msk',
         'fa05-offer-registration'),
        ['python', '-m', 'tools.fa10_acceptance', '--action', 'metamask-final',
         '--authorize-metamask-final']),
}
