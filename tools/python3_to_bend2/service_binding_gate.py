"""Service-specific native differential gates, independent of the frozen corpus.

The StreamWriter fixture appends callers to the complete unchanged source.
No transport, hub service, or deployment equivalence is implied.
"""
from pathlib import Path
import json
from . import native_execution as native
from .proof_gate import version_ready
from .consolidation_acceptance import run_fixture
from .service_objects_gate import STREAM, sha

RECORD_SOURCE = '''from __future__ import annotations
from dataclasses import dataclass, replace, FrozenInstanceError
from pathlib import Path
ROOT = Path("runtime/hub")
@dataclass(frozen=True)
class Config:
    network: str
    root: Path = ROOT
    timeout: float = 600.0
    @classmethod
    def from_env(cls, network):
        return cls(network)

def replacement(network):
    a = Config.from_env(network)
    b = replace(a, network="mainnet")
    return (a.network, b.network, a.root is b.root, a is b, a.timeout, a == replace(a))

def frozen():
    a = Config("dev")
    try:
        a.network = "mainnet"
    except FrozenInstanceError:
        return a.network
    return "mutation escaped"

def invalid():
    return replace(Config("dev"), unsupported=True)
'''
RECORD_CASES = [('replacement',['dev']),('replacement',['testnet']),('frozen',[]),('invalid',[])]

STREAM_PROBES = '''

def probe_real_stream_delivery():
    seen = []
    failures = []
    budget = SharedWriteBudget(16)
    def send(data):
        seen.append(data)
        writer.close()
    def failed():
        failures.append("failed")
    writer = StreamWriter(send, failed, shared_budget=budget, name="native-fixture")
    admitted = writer.offer(b"abc")
    writer._thread.join()
    return (admitted, seen, failures, writer._pending_bytes, budget.snapshot())

def probe_real_stream_refusal():
    seen = []
    failures = []
    budget = SharedWriteBudget(2)
    def send(data):
        seen.append(data)
    def failed():
        failures.append("failed")
    writer = StreamWriter(send, failed, shared_budget=budget, name="native-fixture")
    admitted = writer.offer(b"abc")
    writer._thread.join()
    return (admitted, seen, failures, writer.failure_reason, budget.snapshot())
'''
STREAM_CASES = [('probe_real_stream_delivery',[]),('probe_real_stream_refusal',[])]


DATETIME_SOURCE = """from datetime import datetime, timedelta, timezone

def normalize(text):
    parsed = datetime.fromisoformat(text.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc).isoformat()

def lease(created, now, minutes):
    start = datetime.fromisoformat(created)
    end = datetime.fromisoformat(now)
    expires = start + timedelta(minutes=minutes)
    return (expires.isoformat(), end >= expires, (end - start).total_seconds())

def invalid(value):
    try:
        datetime.fromisoformat(value)
    except ValueError:
        return True
    return False

def now_is_utc():
    return datetime.now(tz=timezone.utc).isoformat().endswith("+00:00")
"""
DATETIME_CASES = [('normalize',['2026-12-01T12:15:30.123456-08:00']),('normalize',['2026-12-01T20:15:30Z']),('normalize',['2026-12-01T20:15:30']),('normalize',['2026-12-01T02:15:30+05:30']),('lease',['2026-12-01T20:15:30+00:00','2026-12-01T20:20:30+00:00',5]),('lease',['2026-12-01T20:15:30+00:00','2026-12-01T20:20:29.500000+00:00',5]),('invalid',['2026-02-30T12:00:00Z']),('now_is_utc',[])]

def run(root, folder, *, bend='bend', wsl=False, timeout=600, source_only=False):
    root=Path(root);folder=Path(folder);folder.mkdir(parents=True,exist_ok=True)
    ready=False if source_only else version_ready(native.preflight(bend,wsl=wsl),wsl=wsl)
    opts=dict(bend=bend,wsl=wsl,timeout=timeout,source_only=source_only,ready=ready)
    rows={}
    rows['stable_hub_datetime']=run_fixture(DATETIME_SOURCE,DATETIME_CASES,folder/'stable_hub_datetime',**opts)
    rows['frozen_record_replace']=run_fixture(RECORD_SOURCE,RECORD_CASES,folder/'frozen_record_replace',**opts)
    path=root/STREAM;raw=path.read_bytes()
    rows['actual_stream_writer']=run_fixture(raw.decode('utf-8-sig')+STREAM_PROBES,STREAM_CASES,folder/'actual_stream_writer',**opts)
    rows['actual_stream_writer'].update(scope='COMPLETE_ORIGINAL_STREAM_WRITER_MODULE_WITH_DISPOSABLE_PROBES',original_path=STREAM,original_sha256=sha(raw))
    if path.read_bytes()!=raw:rows['actual_stream_writer']['status']='INPUT_CHANGED'
    for name,row in rows.items():print('SERVICE_BINDINGS '+name+' '+row['status']+' '+str(row.get('native_matches',0))+'/'+str(row.get('cases',0)),flush=True)
    from . import service_transport_gate
    transport=service_transport_gate.run(folder/'native_loopback_transport',**opts)
    print('SERVICE_BINDINGS native_loopback_transport '+transport['status'],flush=True)
    good=all(row['status']==('EMITTED' if source_only else 'NATIVE_DIFFERENTIAL_PASS') for row in rows.values()) and transport['status']==('EMITTED' if source_only else 'SCOPED_NATIVE_TRANSPORT_PASS')
    report={'status':('SERVICE_BINDINGS_SOURCE_EMITTED' if source_only else 'SCOPED_SERVICE_BINDINGS_NATIVE_PASS') if good else 'SERVICE_BINDINGS_INCOMPLETE','fixtures':rows,'transport':transport,'production_promotion':False,'service_functional_equivalence':'NOT_ESTABLISHED','scope':'FROZEN_RECORD_STREAM_WRITER_DATETIME_AND_BOUNDED_LOOPBACK_CALLBACK_PROBES_ONLY'}
    (folder/'report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');return report
