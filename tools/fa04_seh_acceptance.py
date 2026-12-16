"""Reuse isolated deployment tests and the live canonical Worker approval harness.
No production deployment changes, pairing changes, marketplace or paid work.
"""
from __future__ import annotations
import argparse
import hashlib
import json
import re
from pathlib import Path
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
BASE = Path('runtime/reports/fa04-seh-acceptance')
LIFECYCLE = BASE / 'lifecycle.json'
REMOTE = BASE / 'remote-ui.json'
SCHEMA = 'mcel.fa04.seh-acceptance.v1'
LIFECYCLE_TESTS = tuple('tests/test_seh_'+x+'.py' for x in (
    'failed_build_retry','deleted_application_recovery','canonical_undeploy',
    'verified_recovery_enablement','recovery_topology_guard','two_action_harness'))
WITNESSES = {
 'test_verified_failed_build_new_published_revision_retries_same_uuid_once',
 'test_failed_build_same_revision_must_not_rebuild',
 'test_lost_build_post_acknowledgment_blocks_duplicate_submission',
 'test_deleted_app_create_bind_cas_and_queue',
 'test_recovery_refuses_collision_and_does_not_create',
 'test_untrusted_collision_never_adopted',
 'test_undeploy_deletes_only_owned_uuid_and_keeps_tombstone_identity',
 'test_active_tunnel_or_enabled_policy_refuses_delete',
 'test_lost_delete_ack_reconciles_by_get_without_second_delete',
 'test_verified_build_and_runtime_enable_existing_revision_without_remote_mutation',
 'test_unfinished_or_failed_build_never_enables',
 'test_concurrent_seh_or_old_uuid_changes_refuse_before_creation',
 'test_deploy_creates_once_waits_for_build_and_activates',
 'test_unverified_build_cannot_activate_or_recreate',
 'test_undeploy_never_deletes_if_disconnect_unverified',
}
SCOPE_TESTS = (
 'tests/test_mcel_worker_hub_navigation.py::test_semantic_navigation_and_target_contract',
 'tests/test_mcel_worker_enrollment_bridge.py::test_worker_enrollment_port',
 'tests/test_mcel_worker_enrollment_bridge.py::test_worker_enrollment_capability_is_request_only',
)
SCOPE_WITNESSES = {x.split('::')[1] for x in SCOPE_TESTS}
# Any new runtime method requires review of the shipped scope, not an automatic
# absence claim. Compare the actual served IR to the installed authored source.
HISTORICAL_METHODS = frozenset('''selectWorkerDestination disconnectWorkerDestination retryWorkerDestination
requestWorkerEnrollment observeWorkerEnrollment saveWorkerHubChoice registerMarketplaceOffer
startMarketplaceWorkNow finishMarketplaceWorkNow pauseMarketplaceSelling observeMarketplaceSeller
observeMarketplaceRequester observeMarketplaceStatus saveMarketplaceSeller saveMarketplaceRequester
observeWorkerDestinations observeWorkerDestination observeWorkerRuntime observeWorkerPolicy
observeWorkerSlhTarget observeWorkerIdentities observeWorkerIdentityStatus saveWorkerPolicy saveWorkerSlhTarget'''.split())
# Native wallet migration adds these reviewed methods, not SEH connection
# authority. Keep the historical inventory exact for existing scoped receipts.
METHODS = HISTORICAL_METHODS | frozenset('''observeWalletGuards observeWalletSessionReason
observeWalletFaucetReason observeWalletKeyReason observeWalletFundingReason observeWalletReadiness
observeWalletFaucetResult observeWalletEmails observeWalletWallets observeWalletRecoveryResult
observeWalletKeyResult observeWalletBalances observeWalletFundingResult executeWalletRefresh
executeWalletConnect executeWalletDisconnect executeWalletFaucet executeWalletAddEmail
executeWalletAddWallet executeWalletRemoveEmail executeWalletRemoveWallet executeWalletConfirmRecovery
executeWalletRequestKey executeWalletRevokeKey executeWalletCheckBalances executeWalletFund'''.split())
REMOTE_CHECKS = frozenset('''canonicalHttp200 canonicalParentMarker canonicalFrameElement canonicalFrameAttached
canonicalChildUrl canonicalShellAndChild workerEnrollmentCapabilityDeclared workerEnrollmentControlDeclared
slhAdministratorVerified disposableIdentitySelected unapprovedAccessRefused workerSignedRequestPending
slhPendingRowObserved slhApprovalObserved workerSignedAuthentication revokedWorkerAccessDenied
organizationRecordRemoved remoteFormRoundTripVerified'''.split())


def remote_surface_scope(ir):
    from tools.mcel_worker_identity_live_acceptance import ProbeFailure
    from main_computer.mcel_worker_application import compile_worker_application
    source, _ = compile_worker_application()
    methods = {op['runtimeMethod'] for c in ir['capabilities'] for op in c['operations']}
    if ir != source or methods != METHODS:
        raise ProbeFailure('REMOTE_UI_CAPABILITY_SCOPE_CHANGED')
    if not any(n.get('id')=='surface-node:worker.worker-enrollment-status' and
               'not a persistent Worker connection' in n.get('label','')
               for s in ir['surfaces'] for n in s['nodes']):
        raise ProbeFailure('REMOTE_UI_CONNECTION_SCOPE_UNVERIFIED')
    return {'runtimeMethods':sorted(methods),'servedIrMatchesSource':True,
            'persistentRemoteConnect':'NOT_SHIPPED_IN_CANONICAL_UI'}


def primary():
    from main_computer.slh.seh_canonical_connection import resolve_canonical_connection
    from tools.slh_seh_connector import default_state, service_identity
    from tools.slh_seh_lab.dual_employment import relay_observation
    state = default_state()
    uri = resolve_canonical_connection(state).seh_url
    _, public_key = service_identity(state, create=False)
    health, readiness = {}, {}
    relay_observation(uri, '/healthz', evidence=health)
    relay_observation(uri, '/readyz', evidence=readiness)
    return {'uri':uri,'signingIdentitySha256':hashlib.sha256(public_key.encode()).hexdigest(),
            'health':health,'readiness':readiness}


def primary_valid(r):
    return (isinstance(r,dict) and str(r.get('uri','')).startswith('wss://') and
            len(str(r.get('signingIdentitySha256','')))==64 and
            r.get('health',{}).get('path')=='/healthz' and r['health'].get('http_status')==200 and
            r['health'].get('service_verified') is True and r['health'].get('live') is True and
            r.get('readiness',{}).get('path')=='/readyz' and r['readiness'].get('http_status')==200 and
            r['readiness'].get('service_verified') is True and r['readiness'].get('slh_connected') is True)


def primary_preserved(r):
    a,b=r.get('primaryBefore'),r.get('primaryAfter')
    return primary_valid(a) and primary_valid(b) and all(a[k]==b[k] for k in ('uri','signingIdentitySha256'))


def run_tests(targets):
    # Backend tests do not need the repository-wide generated-browser build hook.
    from main_computer.release_diagnostics import redact, exception_detail
    with tempfile.TemporaryDirectory(prefix='fa04-pytest-') as temp:
        xml=Path(temp)/'results.xml'
        cmd=[sys.executable,'-m','pytest','-q','--confcutdir=tests','-o','junit_family=xunit2','--junitxml',str(xml),*targets]
        result={'targets':list(targets),'command':cmd,'working_directory':str(ROOT),
                'python_version':sys.version,'platform':sys.platform,'timeout_seconds':600,
                'returncode':None,'cases':[]}
        try:
            proc=subprocess.run(cmd,cwd=ROOT,timeout=600,check=False)
            result['returncode']=proc.returncode
        except (OSError, subprocess.TimeoutExpired) as exc:
            result.update(exception_detail(exc))
            result['returncode']=124 if isinstance(exc,subprocess.TimeoutExpired) else 126
        if xml.is_file():
            try:
                for c in ET.parse(xml).getroot().iter('testcase'):
                    outcome=next((x.tag for x in c if x.tag in ('failure','error','skipped')),'passed')
                    case={'module':c.get('classname'),'name':c.get('name'),'outcome':outcome}
                    if outcome!='passed':
                        bad=c.find(outcome)
                        case.update(message=redact(bad.get('message','')), detail=redact(bad.text or ''))
                        for tag in ('system-out','system-err'):
                            if c.find(tag) is not None: case[tag]=redact(c.findtext(tag,''))
                    result['cases'].append(case)
            except (ET.ParseError, OSError) as exc:
                result['junit_error']=exception_detail(exc)
        else:
            result['junit_missing']=True
        return result


def tests_valid(r, targets, witnesses):
    if not isinstance(r,dict) or r.get('targets')!=list(targets) or r.get('returncode')!=0:
        return False
    cases=r.get('cases',[])
    if not isinstance(cases,list) or not cases:
        return False
    modules=set(); names=set()
    for c in cases:
        if not isinstance(c,dict) or c.get('outcome')!='passed' or not isinstance(c.get('module'),str) or not isinstance(c.get('name'),str):
            return False
        modules.add(c['module'].split('.')[-1]); names.add(c['name'].split('[')[0])
    return (modules=={Path(x.split('::')[0]).stem for x in targets} and witnesses<=names and
            all((not '::' in t or any(c['module'].split('.')[-1]==Path(t.split('::')[0]).stem and
                c['name'].split('[')[0]==t.split('::')[1] for c in cases)) for t in targets))


def valid_lifecycle(r):
    return (r.get('schema')==SCHEMA and r.get('scope')=='isolated-seh-lifecycle' and
            r.get('status')=='PASS' and r.get('stage')=='complete' and r.get('productionDeploymentMutations')=='NONE' and
            primary_preserved(r) and tests_valid(r.get('tests'),LIFECYCLE_TESTS,WITNESSES))


def valid_remote(r, *, require_current_scope=False):
    # Historical discovery accepts either exact reviewed inventory. A new live
    # run must witness the current one; neither is candidate certification.
    if r.get('productionDeploymentMutations')!='NONE':return False
    b=r.get('browser',{}); scope=b.get('remoteSurfaceScope',{})
    inventories = (sorted(METHODS),) if require_current_scope else (sorted(METHODS), sorted(HISTORICAL_METHODS))
    return (r.get('schema')==SCHEMA and r.get('scope')=='live-canonical-worker-remote-seh' and
            r.get('status')=='PASS' and r.get('stage')=='complete' and r.get('authorized') is True and r.get('residentPeerVerified') is True and
            primary_preserved(r) and tests_valid(r.get('scopeTests'),SCOPE_TESTS,SCOPE_WITNESSES) and
            b.get('schema')=='mcel.worker.identity-live.v1' and b.get('status')=='PASS' and b.get('stage')=='complete' and
            b.get('scope')=='canonical-worker-remote-seh-disposable-approval' and b.get('remoteTransport')=='seh' and
            b.get('remoteEndpoint')==r['primaryBefore']['uri'] and b.get('organizationCleanup')=='REMOVED' and
            b.get('sessionCleanup')=='REVOKED' and b.get('localTestIdentityRetained') is True and
            all(b.get('checks',{}).get(k) is True for k in REMOTE_CHECKS) and
            scope.get('runtimeMethods') in inventories and scope.get('servedIrMatchesSource') is True and
            scope.get('persistentRemoteConnect')=='NOT_SHIPPED_IN_CANONICAL_UI')


def error_evidence(exc):
    """Only bounded error identifiers and code locations; no exception body or secrets."""
    code = getattr(exc, 'code', None)
    evidence = {'errorClass': type(exc).__name__}
    if isinstance(code, str) and re.fullmatch(r'[A-Z_]{3,80}', code):
        evidence['errorCode'] = code
    tb = exc.__traceback__
    frames = []
    while tb is not None:
        frame = tb.tb_frame
        module = frame.f_globals.get('__name__', '')
        frames.append({'module': module, 'function': frame.f_code.co_name,
                       'file': str(Path(frame.f_code.co_filename).resolve()), 'line': tb.tb_lineno})
        # On the production refusal path inspect only the pin's presence and
        # shape, never its value or any of the other frame locals.
        if module == 'main_computer.mcel_worker_enrollment' and frame.f_code.co_name == 'target_connection':
            local = frame.f_locals
            if 'pin' in local:
                pin = local['pin']
                evidence['actualPinPresent'] = pin is not None
                evidence['actualPinValid'] = isinstance(pin, str) and re.fullmatch(r'[0-9a-f]{64}', pin) is not None
            client = local.get('client')
            if client is not None and hasattr(client, 'trust_path'):
                evidence['actualTrustPath'] = str(client.trust_path)
            if local.get('transport') == 'seh' and isinstance(local.get('endpoint'), str):
                evidence['actualTrustKey'] = 'seh:' + local['endpoint']
        tb = tb.tb_next
    evidence['frames'] = frames[-12:]
    return evidence


def pairing_context(uri):
    """Observe the same trust authority as the production Worker, read only."""
    from main_computer import mcel_worker_enrollment as worker
    from main_computer.mcel_seh_remote_client import RemoteSEHClient
    from main_computer.slh.storage import slh_state_dir
    result = {'workerModule': str(Path(worker.__file__).resolve()),
              'workerModuleSha256': hashlib.sha256(Path(worker.__file__).read_bytes()).hexdigest(),
              'harnessModule': str(Path(__file__).resolve()),
              'harnessModuleSha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
              'python': sys.executable, 'cwd': str(Path.cwd()), 'uri': uri,
              'localStateDir': str(slh_state_dir())}
    try:
        endpoint = worker._seh_endpoint(uri)
        path = worker.RemoteSEHClient().trust_path
        result.update({'normalizedUri': endpoint, 'trustKey': 'seh:' + endpoint,
                       'adminTrustPath': str(RemoteSEHClient().trust_path),
                       'workerTrustPath': str(path), 'trustFileExists': path.exists()})
        trust = worker._read_trust(path)
        pin = trust.get(result['trustKey'])
        result.update({'pinPresent': pin is not None,
                       'pinValid': isinstance(pin, str) and worker.PIN.fullmatch(pin) is not None})
    except Exception as exc:
        result['observationError'] = error_evidence(exc)
    return result


def verify_resident_peer(uri, evidence=None):
    from main_computer.mcel_worker_enrollment import target_connection, PIN
    record = evidence if evidence is not None else {}
    record['context'] = pairing_context(uri)
    identities = {}
    for transport, endpoint in (('local', ''), ('seh', uri)):
        step = record[transport] = {'stage': 'resolve-transport', 'status': 'INCOMPLETE'}
        try:
            call = target_connection(transport, endpoint)
            step['stage'] = 'read-org-identity'
            identity = call('GET', '/v1/org/identity')
            fingerprint = identity.get('service_fingerprint')
            step['schemaVerified'] = identity.get('schema') == 'main-computer.slh-org-identity.v1'
            step['fingerprintValid'] = isinstance(fingerprint, str) and PIN.fullmatch(fingerprint) is not None
            if not step['schemaVerified'] or not step['fingerprintValid']:
                raise RuntimeError('ORG_IDENTITY_RESPONSE_UNVERIFIED')
            identities[transport] = fingerprint
            step['status'] = 'PASS'
        except Exception as exc:
            step.update(error_evidence(exc))
            step['status'] = 'FAIL'
            record['failedTransport'] = transport
            record['failedOperation'] = step['stage']
            raise
    record['sameResidentIdentity'] = identities['local'] == identities['seh']
    return record['sameResidentIdentity']


def run(suite, *, authorized=False):
    remote=suite=='remote-ui'
    r={'schema':SCHEMA,'scope':'live-canonical-worker-remote-seh' if remote else 'isolated-seh-lifecycle',
       'status':'INCOMPLETE','stage':'preflight','productionDeploymentMutations':'NONE'}
    if remote:r['authorized']=authorized
    try:
        if remote and not authorized:
            r['stage']='authorization-required';raise RuntimeError()
        r['primaryBefore']=primary()
        if not primary_valid(r['primaryBefore']):raise RuntimeError()
        print('FA04 primary-before PASS',flush=True)
        if remote:
            uri=r['primaryBefore']['uri']
            # Establish the live trust baseline before running any isolated tests.
            # Recheck after them rather than trusting the earlier result or
            # replacing a missing pairing with a test-provided fingerprint.
            r['stage']='resident-peer-before-scope-tests';r['peerBeforeScope']={}
            if not verify_resident_peer(uri,r['peerBeforeScope']):raise RuntimeError()
            print('FA04 resident-peer-before-scope PASS',flush=True)
            r['stage']='shipped-scope-tests';r['scopeTests']=run_tests(SCOPE_TESTS)
            if not tests_valid(r['scopeTests'],SCOPE_TESTS,SCOPE_WITNESSES):raise RuntimeError()
            r['stage']='resident-peer-after-scope-tests';r['peerAfterScope']={}
            r['residentPeerVerified']=verify_resident_peer(uri,r['peerAfterScope'])
            if not r['residentPeerVerified']:raise RuntimeError()
            print('FA04 resident-peer-after-scope PASS',flush=True)
            r['stage']='remote-browser-enrollment'
            from tools.mcel_worker_approval_live import run_approval
            r['browser']=run_approval(transport='seh',endpoint=uri)
            if r['browser'].get('status')!='PASS':raise RuntimeError()
        else:
            r['stage']='isolated-deployment-tests';r['tests']=run_tests(LIFECYCLE_TESTS)
            if not tests_valid(r['tests'],LIFECYCLE_TESTS,WITNESSES):raise RuntimeError()
        r['stage']='primary-postflight'
    except Exception as e:
        r['failure']=error_evidence(e)
        r['errorClass']=r['failure']['errorClass']
        r['reason']=r['failure'].get('errorCode',r['stage'])
        print('FA04',r['stage'],'FAIL',r['reason'],flush=True)
    finally:
        if 'primaryBefore' in r:
            try:
                r['primaryAfter']=primary()
                print('FA04 primary-after','PASS' if primary_preserved(r) else 'FAIL',flush=True)
            except Exception as e:r['postflightErrorClass']=type(e).__name__
    if 'errorClass' not in r and 'postflightErrorClass' not in r:
        r['status']='PASS';r['stage']='complete'
        if not (valid_remote(r, require_current_scope=True) if remote else valid_lifecycle(r)):
            r['status']='INCOMPLETE';r['stage']='evidence-validation';r['reason']='EVIDENCE_NOT_VERIFIED'
    return r


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--suite',choices=('lifecycle','remote-ui'),required=True)
    p.add_argument('--authorize-disposable-enrollment',action='store_true')
    a=p.parse_args(argv)
    path=REMOTE if a.suite=='remote-ui' else LIFECYCLE
    r=run(a.suite,authorized=a.authorize_disposable_enrollment)
    path.parent.mkdir(parents=True,exist_ok=True)
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(r,indent=2,sort_keys=True)+'\n',encoding='utf-8');tmp.replace(path)
    print('FA04',a.suite,r['status'],'report='+str(path),flush=True)
    return 0 if r['status']=='PASS' else 1


if __name__=='__main__':raise SystemExit(main())
