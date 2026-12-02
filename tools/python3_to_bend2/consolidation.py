"""Capability ledger and reproducible comparison of existing compiler backends.
Emission is not native acceptance. The legacy compiler remains independently
available, and gaps must not be hidden by dispatching to it in this audit.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import time
import uuid
from . import translate
from .feature_cases import PROBES
from .service_objects import Compiler

ROOT=Path(__file__).resolve().parents[2]
HERE=Path(__file__).parent
# Source owners, not claims of full Python semantic coverage.
CAPABILITIES={
 'argument_parser':('native_scalar.py','native_scalar_runtime.h'),
 'environment':('native_scalar.py','native_scalar_runtime.h'),
 'sha256_hmac':('native_scalar.py','native_scalar_runtime.h'),
 'base64':('native_scalar.py','native_scalar_runtime.h'),
 'secure_random':('native_scalar.py','native_scalar_runtime.h'),
 'clocks':('native_scalar.py','native_scalar_runtime.h'),
 'queues_deques':('native_collections.py','native_queue.h','native_queue_bridge.h'),
 'paths':('native_scalar.py','native_scalar_runtime.h','service_objects.h'),
 'file_lifetime':('service_objects.py','service_objects.h'),
 'arbitrary_precision':('production_integer.py','integers.py'),
 'decimal':('value_decimal.bend','value_module.py'),
 'floating_point':('numeric.py',),
 'closures':('normalization.py','scopes_async.py','object_normalization.py'),
 'inheritance':('inheritance.py','object_normalization.py','service_objects.py'),
 'dataclasses':('normalization.py','object_normalization.py'),
 'garbage_collection':('automatic_gc.py','tracing_gc.py'),
 'finalization':('finalization.py',),
 'coroutines':('scopes_async.py',),
 'transport':('listener_transport.bend','relay_transport.bend','native_crypto.c'),
 'module_initialization':('module_state.py','project.py','service_objects.py'),
 'json':('json_runtime.py','json_decode.py','service_objects.h'),
 'object_identity':('heap.py','service_objects.h'),
}
# Supplement the checked-in language corpus with cross-backend host probes.
HOST_PROBES={
 'host_env':'import os\ndef main()->str:return os.getenv("PY3_TEST_MISSING","fallback")',
 'host_sha':'import hashlib\ndef main()->str:return hashlib.sha256("abc".encode("ascii")).hexdigest()',
 'host_hmac':'import hmac\nimport hashlib\ndef main()->str:return hmac.new("key".encode("ascii"),"abc".encode("ascii"),hashlib.sha256).hexdigest()',
 'host_b64':'import base64\ndef main()->str:return base64.b64encode("abc".encode("ascii")).decode("ascii")',
 'host_unb64':'import base64\ndef main()->str:return base64.b64decode("YWJj",validate=True).decode("ascii")',
 'host_nonce':'import secrets\ndef main()->int:return len(secrets.token_urlsafe(12))',
 'host_clock':'import time\ndef main()->int:return time.monotonic_ns()',
 'host_path':'from pathlib import Path\ndef main()->str:return str(Path("a") / "b")',
 'host_argparse':'import argparse\ndef main()->int:\n    p=argparse.ArgumentParser(add_help=False,allow_abbrev=False)\n    p.add_argument("--port",type=int,default=80)\n    a=p.parse_args()\n    return a.port',
 'host_queue':'import queue\ndef main()->str:\n    q=queue.Queue(2)\n    q.put_nowait("a")\n    return q.get_nowait()',
 'host_deque':'from collections import deque\ndef main()->str:\n    q=deque(maxlen=2)\n    q.append("a")\n    return q.popleft()',
}
CASES={**PROBES,**HOST_PROBES}

def sha(data):return hashlib.sha256(data).hexdigest()

def audit():
    rows={}
    for name,source in CASES.items():
        row={'source_sha256':sha(source.encode())}
        for backend,emit in [('legacy',lambda:translate(source,name+'.py')),('objects',lambda:Compiler(source,name+'.py').compile(entry=True))]:
            try:code=emit();row[backend]={'status':'EMITTED','bend_sha256':sha(code.encode())}
            except Exception as exc:row[backend]={'status':'REJECTED','diagnostic':f'{type(exc).__name__}: {exc}'}
        rows[name]=row
    owners={name:{p:sha((HERE/p).read_bytes()) if (HERE/p).is_file() else None for p in paths} for name,paths in CAPABILITIES.items()}
    return {'status':'SOURCE_AUDIT_ONLY','cases':rows,'owners':owners,'summary':{k:sum(r[k]['status']=='EMITTED' for r in rows.values()) for k in ('legacy','objects')},'native_equivalence':'NOT_ESTABLISHED','production_promotion':False}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--project-root',type=Path,default=ROOT);a=p.parse_args(argv)
    folder=a.project_root/'runtime/reports/python3_to_bend2_consolidation'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}';folder.mkdir(parents=True)
    r=audit();(folder/'report.json').write_text(json.dumps(r,indent=2)+'\n',encoding='utf8');print('CONSOLIDATION',r['summary']);print('REPORT',folder/'report.json');return 0
if __name__=='__main__':raise SystemExit(main())
