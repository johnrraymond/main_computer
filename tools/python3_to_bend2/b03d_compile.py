"""Fast actual Stable Hub compilation check; no proof reruns or deployment."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import time
import uuid
from .coolify import discover
from .service_objects_gate import project_attempt
from .stable_hub_compile import ENTRY, fingerprint
from .service_objects import Compiler

ROOT = Path(__file__).resolve().parents[2]


def run(root, folder, *, wsl=False, bend='bend', timeout=600, source_only=True, inventory=False, without_temporal=False):
    root, folder = Path(root).resolve(), Path(folder).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    service = next(s for s in discover(root) if s.name == 'stable_hub')
    before = fingerprint(root, set(service.modules) | set(service.required))
    result = project_attempt(root, ENTRY, folder/'actual_hub', wsl=wsl, bend=bend,
                             timeout=timeout, source_only=source_only, service_entry=True, without_temporal=without_temporal)
    report = {'schema':'py3-bend2.b03d-compile.v1', 'actual_entry':result,
              'missing_inputs':list(service.missing), 'modules':list(service.modules),
              'external':list(service.external), 'production_promotion':False,
              'module_diagnostics':{}, 'status':result['status']}
    print('B03D actual_stable_hub_entry', result['status'], result.get('diagnostic',''), flush=True)
    if inventory:
        # Independent root attempts; each is fail-fast, not an exhaustive census.
        for rel in sorted(service.modules):
            try:
                c = Compiler((root/rel).read_text(encoding='utf-8-sig'), rel, project_root=root)
                c.compile(cases=[])
                row = {'status':'MODULE_SOURCE_EMITTED_NOT_VERIFIED'}
            except Exception as exc:
                row = {'status':'REJECTED', 'diagnostic':f'{type(exc).__name__}: {exc}'}
            report['module_diagnostics'][rel] = row
            print('B03D',rel,row['status'],row.get('diagnostic',''),flush=True)
    report['inventory_scope'] = 'FIRST_DIAGNOSTIC_PER_INDEPENDENT_MODULE_ROOT_NOT_EXHAUSTIVE_OR_DEPLOYMENT_EQUIVALENCE'
    report['source_integrity'] = 'PASS' if fingerprint(root,before)==before else 'FAIL'
    if report['source_integrity'] != 'PASS': report['status']='INPUT_CHANGED'
    (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf8')
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',type=Path,default=ROOT)
    p.add_argument('--wsl',action='store_true')
    p.add_argument('--native',action='store_true',help='Attempt ELF linkage after actual source emission')
    p.add_argument('--without-temporal',action='store_true',help='Explicitly exclude optional Temporal, refusing a configured runtime before initialization')
    p.add_argument('--inventory',action='store_true',help='Also attempt each declared module independently')
    p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    folder=a.project_root/'runtime/reports/python3_to_bend2_b03d'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    r=run(a.project_root,folder,wsl=a.wsl,bend=a.bend,timeout=a.timeout,source_only=not a.native,inventory=a.inventory,without_temporal=a.without_temporal)
    print('REPORT',folder/'report.json',flush=True)
    return 0 if r['status']==('SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED' if a.native else 'SERVICE_ENTRY_EMITTED_NOT_CERTIFIED') else 2

if __name__=='__main__':raise SystemExit(main())
