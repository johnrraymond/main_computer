"""Run the existing application authorities as a mandatory release decision.

The read-only audit launches no application. Executing certification uses the
existing isolated acceptance runner; the existing MCEL truth gate remains
the admission authority, not a separate list of PASS flags.
"""
from __future__ import annotations
from main_computer.release_diagnostics import exception_detail
from pathlib import Path
import json
import uuid


# Operator-authorized 0.1.0 policy, not a general exemption for legacy apps.
# Keep these identities in the canonical inventory and preserve all authority,
# route, security, package and repository-wide evidence checks.
NON_MCEL_DISPENSATIONS_010 = frozenset({
    'ai-control', 'astrometric', 'conductor', 'webgl',
    'browser', 'desktop', 'game-editor',
})


def non_mcel_dispensation(app_id, app):
    """Only source-observed non-MCEL surfaces may use this disposition.

    Once a semantic route, required conformance or functional acceptance
    enrollment appears, enforce the ordinary MCEL release policy instead.
    A rollback of a semantic route does not restore the dispensation.
    """
    if app_id not in NON_MCEL_DISPENSATIONS_010:
        return False
    route = app.get('routeEvidence') or {}
    surface = app.get('surface') or {}
    package = app.get('package') or {}
    return (
        app.get('declaredMount') == ('overview' if app_id == 'desktop' else 'legacy')
        and route.get('legacyOrOverviewObserved') is True
        and 'target' not in route
        and (not surface or (surface.get('registryState') == 'legacy'
                             and surface.get('conformanceRequired') is False))
        and not app.get('acceptanceBindings')
        and not package.get('acceptanceBindings')
    )


def assess(authority, truth, requirements, release_version='0.1.0'):
    """Conservative composition of independently collected authorities.

    All canonical advertised identities retain authority and route checks.
    Only the seven operator-authorized non-MCEL surfaces may defer MCEL
    enrollment; unregistered routes and unrelated legacy apps still block.
    """
    blockers = []
    static_apps = authority['applications']
    apps = {a['appId']:a for a in static_apps}
    truth_rows = truth['apps']
    observed = {a['appId']:a for a in truth_rows}
    if (not apps or len(apps)!=len(static_apps) or len(observed)!=len(truth_rows)
            or authority.get('canonicalCount')!=len(apps)):
        blockers.append({'code':'APPLICATION_INVENTORY_INVALID'})
    retired = authority.get('retiredApplications', [])
    if (retired != truth.get('retiredApplications', [])
            or set(retired) & (set(apps) | set(observed))):
        blockers.append({'code':'APPLICATION_RETIREMENT_SCOPE_MISMATCH'})
    if authority.get('status')!='PASS':
        blockers.append({'code':'APPLICATION_AUTHORITY_FAILED', 'count':authority.get('findingCounts',{}).get('error')})
    for k in ('releaseGate','check','requireAcceptance','requireRepositoryMatch'):
        if truth.get('configuration',{}).get(k) is not True:
            blockers.append({'code':'TRUTH_GATE_POLICY_INCOMPLETE','field':k})
    if (truth.get('configuration',{}).get('releaseRuntimePolicy') != 'flog-excluded'
            or truth.get('configuration',{}).get('requireFreshRuntime') is not False):
        blockers.append({'code':'TRUTH_GATE_POLICY_INCOMPLETE','field':'releaseRuntimePolicy'})
    if truth.get('summary',{}).get('status')!='pass' or truth.get('auditLevelReasons') or truth.get('summary',{}).get('blockingAppCount')!=0:
        blockers.append({'code':'MCEL_TRUTH_GATE_FAILED','count':truth.get('summary',{}).get('blockingAppCount')})
    if requirements.get('strict_schema_ready') is not True or requirements.get('valid') is not True:
        blockers.append({'code':'REQUIREMENTS_REGISTRY_NOT_STRICT_READY'})
    by_app = requirements.get('app_contracts',{})
    dispensations = []
    for app_id, app in sorted(apps.items()):
        entry = observed.get(app_id)
        if release_version == '0.1.0' and non_mcel_dispensation(app_id, app):
            dispensations.append({
                'appId': app_id, 'releaseVersion': '0.1.0',
                'status': 'MCEL_MIGRATION_PENDING',
                'scope': 'mcel-enrollment-only',
                'functional_acceptance_proven_by_dispensation': False,
                'authority_and_general_release_requirements_retained': True,
            })
            # A dispensation is not an override of an existing blocking
            # truth finding. Global truth/registry integrity checks also stay.
            if entry is not None and entry.get('enforcement',{}).get('blocking') is not False:
                blockers.append({'code':'APPLICATION_TRUTH_BLOCKED','appId':app_id})
            continue
        if not entry:
            blockers.append({'code':'CANONICAL_APPLICATION_MISSING_TRUTH','appId':app_id}); continue
        if entry.get('enforcement',{}).get('blocking') is not False:
            blockers.append({'code':'APPLICATION_TRUTH_BLOCKED','appId':app_id})
        claims=entry.get('claims',{})
        if claims.get('acceptanceProven') is not True:
            blockers.append({'code':'APPLICATION_ACCEPTANCE_NOT_PROVEN','appId':app_id})
        package=app.get('package') or {}
        if not app.get('acceptanceBindings') and not package.get('acceptanceBindings'):
            blockers.append({'code':'APPLICATION_ACCEPTANCE_CONTRACT_NOT_ENROLLED','appId':app_id})
        if not by_app.get(app_id,{}).get('contract_complete'):
            blockers.append({'code':'APPLICATION_REQUIREMENTS_INCOMPLETE','appId':app_id})
        if app.get('declaredMount')=='semantic':
            if not app.get('routeEvidence',{}).get('active'):
                blockers.append({'code':'SEMANTIC_ROUTE_NOT_ACTIVE','appId':app_id})
    return {'status':'PASS' if not blockers else 'BLOCKED','reason':'APPLICATION_AUTHORITIES_VERIFIED' if not blockers else 'APPLICATION_ACCEPTANCE_INCOMPLETE',
            'canonical_applications':sorted(apps),'truth_applications':sorted(observed),
            'retired_applications':retired,
            'non_mcel_dispensations':dispensations,
            'blockers':blockers,'requirements_summary':requirements.get('summary',{}),
            'scope':'current-source-registry-and-admitted-functional-acceptance-evidence'}


def refresh_acceptance(root: Path, *, progress=None, checkpoint=None):
    """Invoke the canonical runner, not a second acceptance authority."""
    update = progress or (lambda message: None)
    if not (root / 'main_computer/mcel_acceptance_runner.py').is_file():
        return {'status': 'BLOCKED', 'reason': 'ACCEPTANCE_RUNNER_UNAVAILABLE'}
    update('refresh canonical acceptance (isolated tests; hosted receipt consumption only)')
    try:
        from main_computer import mcel_acceptance_runner as runner
        diagnostic_path = root / runner.DEFAULT_OUTPUT_DIR / 'diagnostics' / uuid.uuid4().hex / 'observations.json'
        if checkpoint:
            checkpoint('application_acceptance_refresh', {'status': 'RUNNING', 'diagnostic_path': diagnostic_path.relative_to(root).as_posix(),
                       'partial_path': diagnostic_path.with_name('partial.json').relative_to(root).as_posix()})
        code = runner.main(['--repo-root', str(root), '--refresh', '--check'], diagnostic_path=diagnostic_path)
        result = {'exit_code': code, 'status': {0: 'PASS', 1: 'INCOMPLETE', 3: 'SOURCE_INVALIDATED'}.get(code, 'BLOCKED')}
        if code in (0, 1):
            path = root / runner.DEFAULT_OUTPUT_DIR / 'mcel-acceptance-report.json'
            report = json.loads(path.read_text(encoding='utf-8'))
            result['path'] = path.relative_to(root).as_posix()
            result['summary'] = report['summary']
        if not diagnostic_path.is_file() and diagnostic_path.with_name('partial.json').is_file():
            diagnostic_path = diagnostic_path.with_name('partial.json')
        if diagnostic_path.is_file():
            diagnostic = json.loads(diagnostic_path.read_text(encoding='utf-8'))
            if diagnostic.get('schema') != runner.DIAGNOSTIC_SCHEMA or diagnostic.get('certificationEvidence') is not False:
                raise ValueError('INVALID_ACCEPTANCE_DIAGNOSTIC')
            result['diagnostic_path'] = diagnostic_path.relative_to(root).as_posix()
            result['diagnostic'] = diagnostic
        else:
            result['diagnostic_unavailable'] = True
        return result
    except Exception as exc:
        result = {'status': 'BLOCKED', 'reason': 'ACCEPTANCE_REFRESH_UNAVAILABLE', **exception_detail(exc)}
        if 'diagnostic_path' in locals():
            for path in (diagnostic_path, diagnostic_path.with_name('partial.json')):
                if path.is_file():
                    result['diagnostic_path'] = path.relative_to(root).as_posix()
                    try: result['diagnostic'] = json.loads(path.read_text(encoding='utf-8'))
                    except (OSError, ValueError): pass
                    break
        return result


def audit(root: Path, *, progress=None):
    update = progress or (lambda message: None)
    from main_computer.mcel_application_authority import audit as authority_audit
    from main_computer.mcel_truth_audit import run_audit, parse_args
    from tools.mcel_requirements_registry import build_registry, build_lab_payload
    try:
        update("canonical application authority")
        authority=authority_audit(root, release_scope=True)
        update("repository truth audit (existing evidence only)")
        args = ['--release-gate','--no-write']
        # Use the canonical writer's path in every release mode, including
        # approval and report-only; discovery must not select another report.
        truth=run_audit(parse_args(args),repo=root)
        update("requirements registry")
        requirements=build_lab_payload(build_registry(root))
        update("compose application release blockers")
        from tools.release_acceptance import VERSION
        result=assess(authority,truth,requirements,VERSION)
        acceptance = truth.get('evidenceInputs', {}).get('acceptance', {})
        # Freshness applies to acceptance. Keep the exact
        # original age for reused executions; approval cannot bypass expiry.
        if acceptance.get('freshness', {}).get('status') != 'fresh':
            result['blockers'].append({'code': 'CANONICAL_ACCEPTANCE_NOT_FRESH'})
            result.update(status='BLOCKED', reason='APPLICATION_ACCEPTANCE_INCOMPLETE')
        # Stable evidence identities; do not include observation clock or raw
        # sensitive runtime payloads in an approval fingerprint.
        result['repository_fingerprint']=truth.get('repositoryProvenance',{}).get('fingerprint')
        result['evidence_inputs']={k:{x:v.get(x) for x in ('path','sha256','repositoryBinding','evidenceScope')}
                                   for k,v in truth.get('evidenceInputs',{}).items() if k == 'acceptance'}
        return result
    except Exception as exc:
        return {'status':'BLOCKED','reason':'APPLICATION_AUDIT_UNAVAILABLE',**exception_detail(exc)}
