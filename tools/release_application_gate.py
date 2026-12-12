"""Run the existing application authorities as a mandatory release decision.

No application is launched or modified. Runtime and functional evidence is
admitted by the existing MCEL truth gate, not by a separate list of PASS flags.
"""
from __future__ import annotations
from pathlib import Path


def assess(authority, truth, requirements):
    """Conservative composition of independently collected authorities.

    All canonical advertised identities must be in the truth inventory and
    have proof. A package-only candidate is not advertised. Legacy/unregistered
    canonical routes are blockers, not silently excluded.
    """
    blockers = []
    static_apps = authority['applications']
    apps = {a['appId']:a for a in static_apps}
    truth_rows = truth['apps']
    observed = {a['appId']:a for a in truth_rows}
    if (not apps or len(apps)!=len(static_apps) or len(observed)!=len(truth_rows)
            or authority.get('canonicalCount')!=len(apps)):
        blockers.append({'code':'APPLICATION_INVENTORY_INVALID'})
    if authority.get('status')!='PASS':
        blockers.append({'code':'APPLICATION_AUTHORITY_FAILED', 'count':authority.get('findingCounts',{}).get('error')})
    for k in ('releaseGate','check','requireFreshRuntime','requireAcceptance','requireRepositoryMatch'):
        if truth.get('configuration',{}).get(k) is not True:
            blockers.append({'code':'TRUTH_GATE_POLICY_INCOMPLETE','field':k})
    if truth.get('summary',{}).get('status')!='pass' or truth.get('auditLevelReasons') or truth.get('summary',{}).get('blockingAppCount')!=0:
        blockers.append({'code':'MCEL_TRUTH_GATE_FAILED','count':truth.get('summary',{}).get('blockingAppCount')})
    if requirements.get('strict_schema_ready') is not True or requirements.get('valid') is not True:
        blockers.append({'code':'REQUIREMENTS_REGISTRY_NOT_STRICT_READY'})
    by_app = requirements.get('app_contracts',{})
    for app_id, app in sorted(apps.items()):
        entry = observed.get(app_id)
        if not entry:
            blockers.append({'code':'CANONICAL_APPLICATION_MISSING_TRUTH','appId':app_id}); continue
        # Desktop is an overview, not a semantic package. Its existing truth
        # contract still has to establish a functioning runtime surface.
        if entry.get('enforcement',{}).get('blocking') is not False:
            blockers.append({'code':'APPLICATION_TRUTH_BLOCKED','appId':app_id})
        claims=entry.get('claims',{})
        if claims.get('runtimeSurfaceProven') is not True:
            blockers.append({'code':'APPLICATION_RUNTIME_NOT_PROVEN','appId':app_id})
        if claims.get('acceptanceProven') is not True:
            blockers.append({'code':'APPLICATION_ACCEPTANCE_NOT_PROVEN','appId':app_id})
        package=app.get('package') or {}
        if not app.get('acceptanceBindings') and not package.get('acceptanceBindings'):
            blockers.append({'code':'APPLICATION_ACCEPTANCE_CONTRACT_NOT_ENROLLED','appId':app_id})
        if not by_app.get(app_id,{}).get('contract_complete'):
            blockers.append({'code':'APPLICATION_REQUIREMENTS_INCOMPLETE','appId':app_id})
        if app.get('declaredMount')=='semantic':
            if claims.get('semanticRuntimeProven') is not True:
                blockers.append({'code':'SEMANTIC_RUNTIME_NOT_PROVEN','appId':app_id})
            if not app.get('routeEvidence',{}).get('active'):
                blockers.append({'code':'SEMANTIC_ROUTE_NOT_ACTIVE','appId':app_id})
    return {'status':'PASS' if not blockers else 'BLOCKED','reason':'APPLICATION_AUTHORITIES_VERIFIED' if not blockers else 'APPLICATION_ACCEPTANCE_INCOMPLETE',
            'canonical_applications':sorted(apps),'truth_applications':sorted(observed),
            'blockers':blockers,'requirements_summary':requirements.get('summary',{}),
            'scope':'current-source-registry-and-admitted-runtime-acceptance-evidence'}


def audit(root: Path, *, progress=None):
    update = progress or (lambda message: None)
    from main_computer.mcel_application_authority import audit as authority_audit
    from main_computer.mcel_truth_audit import run_audit, parse_args
    from tools.mcel_requirements_registry import build_registry, build_lab_payload
    try:
        update("canonical application authority")
        authority=authority_audit(root)
        update("repository truth audit (existing evidence only)")
        truth=run_audit(parse_args(['--release-gate','--latest-runtime-evidence','--latest-acceptance-evidence','--no-write']),repo=root)
        update("requirements registry")
        requirements=build_lab_payload(build_registry(root))
        update("compose application release blockers")
        result=assess(authority,truth,requirements)
        # Stable evidence identities; do not include observation clock or raw
        # sensitive runtime payloads in an approval fingerprint.
        result['repository_fingerprint']=truth.get('repositoryProvenance',{}).get('fingerprint')
        result['evidence_inputs']={k:{x:v.get(x) for x in ('path','sha256','repositoryBinding','evidenceScope')}
                                   for k,v in truth.get('evidenceInputs',{}).items()}
        return result
    except Exception as exc:
        return {'status':'BLOCKED','reason':'APPLICATION_AUDIT_UNAVAILABLE','error_class':type(exc).__name__}
