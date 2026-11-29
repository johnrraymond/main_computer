"""Fail-closed production service acceptance readiness.

Use the checked-in deployment closure, not an arbitrary import walk that
accidentally includes the desktop environment. No application imports,
external service calls, container publication or deployment.
"""
from __future__ import annotations
from collections import Counter
import hashlib
from pathlib import Path
import tempfile

from .coolify import discover, audit_modules
from .proof_linked import snapshot, LinkedLowerer
from .proof_system import ProofError

ENTRIES={'seh':'main_computer/seh/relay.py','stable_hub':'main_computer/stable_hub.py'}
OBLIGATIONS={
    'seh':('authentication','routing_isolation','fifo','resource_conservation','concurrent_cleanup','protocol_refinement'),
    'stable_hub':('identity_authorization','credit_conservation','transaction_atomicity','retry_idempotence','durable_workflow','protocol_refinement'),
}


def service_readiness(root):
    root=Path(root).resolve(); results={}
    for service in discover(root):
        if service.name not in ENTRIES: continue
        artifacts={}
        for rel in sorted(set(service.modules)|set(service.required)):
            path=(root/rel).resolve()
            if not path.is_relative_to(root): raise ProofError('service path escapes root: '+rel)
            artifacts[rel]=hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None
        emissions=[{'path':p,'status':s,'detail':d} for p,s,d in audit_modules(root,(service,))]
        try:
            # Stage exactly the deployment-owned Python closure. SEH's Dockerfile
            # creates the root and SLH package initializers; the desktop root
            # initializer is not part of the isolated remote service.
            with tempfile.TemporaryDirectory(prefix='proof-service-closure-') as tmp:
                staged=Path(tmp)
                for rel in service.modules:
                    path=(root/rel).resolve()
                    if not path.is_relative_to(root) or not path.is_file(): raise ProofError('missing or unsafe module '+rel)
                    dst=staged/rel; dst.parent.mkdir(parents=True,exist_ok=True); dst.write_bytes(path.read_bytes())
                if service.name=='seh':
                    for rel in ('main_computer/__init__.py','main_computer/slh/__init__.py'):
                        dst=staged/rel; dst.parent.mkdir(parents=True,exist_ok=True); dst.write_text('',encoding='utf-8')
                source=snapshot(staged,ENTRIES[service.name]); LinkedLowerer(source).lower()
            linked={'status':'EMITTED_PROOF_SUBSET_ONLY','reason':'production executable and its proof are not established'}
        except (ProofError,SyntaxError,OSError,ValueError) as exc:
            linked={'status':'REFUSED','reason':str(exc)}
        results[service.name]={'entry':ENTRIES[service.name],'deployment_closure':list(service.modules),'required_paths':list(service.required),'source_sha256':artifacts,
            'module_count':len(service.modules),'standalone_emission_counts':dict(Counter(e['status'] for e in emissions)),'standalone_emissions':emissions,
            'missing_paths':list(service.missing),'dynamic_import_sites':list(service.dynamic_import_sites),'external_dependencies':{name:{'contract':'NOT_CERTIFIED','runtime_binding':'NOT_CERTIFIED'} for name in service.external},
            'proof_link_attempt':linked,'whole_module_semantics':'NOT_ESTABLISHED','production_binary':'NOT_BUILT_BY_THIS_GATE','effect_refinement':'NOT_ESTABLISHED','proof_obligations':{k:'NOT_ESTABLISHED' for k in OBLIGATIONS[service.name]},'status':'NOT_VERIFIED','production_promotion':False}
    if set(results)!=set(ENTRIES): raise ProofError('deployment service inventory incomplete')
    return {'scope':'CHECKED_IN_DEPLOYMENT_CLOSURES_AND_SOURCE_EMISSION_READINESS','services':results,'gate':'NOT_VERIFIED','production_promotion':False}
