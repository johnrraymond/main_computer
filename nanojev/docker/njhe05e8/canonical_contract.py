"""Canonical square identity: fixed source, exact ABI, one compiled cache entry."""
from pathlib import Path
import hashlib
from resident_contract import GROUP, can_reuse

# Pinned E7 implementation; never alias arbitrary stages or arbitrary circuits.
EXPECTED_E7 = {'resident_backend.py': 'b9f949547402a88d5b7474560c9332f55be34300f76bc122c89ee4e48df73b22', 'resident_contract.py': '367d954efa12f16bca88a29fb6787d18143d23be3f6882f276269e3143dd7f18', 'resident_evidence.py': '7f4883ee92af63c30110918332e3071cacbf4d2feb34035780d92446898d1040'}

def verify_e7(root):
    for name,want in EXPECTED_E7.items():
        if hashlib.sha256((Path(root)/name).read_text(encoding='utf-8').encode()).hexdigest()!=want:
            raise RuntimeError('E7_SOURCE_DRIFT:'+name)

def cache_key(name):
    return GROUP[0] if name in GROUP else name

def require_square(name,inputs,levels,boot,policy):
    if name not in GROUP: return
    specs=policy['squares']
    if len(specs)!=6 or any(specs[i]!=specs[0] for i in range(1,4)):
        raise RuntimeError('CANONICAL_SQUARE_POLICY_DRIFT')
    if len(inputs)!=1 or [v.level for v in inputs.values()]!=[6] or list(levels)!=[6] or boot!=1:
        raise RuntimeError('CANONICAL_SQUARE_ABI_DRIFT:'+name)

def require_reuse(old,name,sig,digest):
    if old is None or not can_reuse(old['name'],name,old['signature'],sig,old['artifact'],digest) or old['loaded_from']!=GROUP[0]:
        raise RuntimeError('CANONICAL_RESIDENT_INCOMPATIBLE:'+name)
