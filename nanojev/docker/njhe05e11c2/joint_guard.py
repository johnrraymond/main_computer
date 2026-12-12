"""Exact source identity for the new scheduler and its E11C dependencies."""
import hashlib,json
from pathlib import Path
FILES=('joint_algebra.py','joint_planner.py','joint_math.py','joint_run.py','joint_evidence.py','schedule_probe.py','joint_guard.py','host.py')
PREVIOUS=('reduction_algebra.py','reduction_evidence.py','reduction_math.py','raw_policy.json','level_ledger.py','reduction_probe.py')
PINNED_E11C={'reduction_algebra.py': 'b717c63b6adceb8a987b96dba3886debe6414c5d8df47342f18b18ab186c5b41', 'reduction_evidence.py': '48f020bbd1ccff0e7657d1284278a8159bd8649f21c85284e609491d8b0356db', 'reduction_math.py': 'e3be38965026ee0b4127ea6a2de87f4c46306032fe6cf2125c386f54ec41e720', 'raw_policy.json': 'cdaafcf59f8827b05d7961d290eba60165dc2937888a2400248a9c18aad68aff', 'level_ledger.py': 'b9eee36f308391cd3f7b97f8c050557a8c3e371ccdca97b70f87cec2efeb9dc0', 'reduction_probe.py': '1277c840a2cbaf8156a6400ac06c3e1af02d2d70dc0892c25667b2ef0783dac6'}

def identity(root):
    root=Path(root); rows={}
    for name,files in [('njhe05e11c2',FILES),('njhe05e11c1',('global_algebra.py','planner.py','schedule_evidence.py','schedule_probe.py','schedule_guard.py')),('njhe05e11c',PREVIOUS)]:
        for f in files:
            rel=name+'/'+f; rows[rel]=hashlib.sha256((root/rel).read_text(encoding='utf-8').encode()).hexdigest()
    for f,digest in PINNED_E11C.items():
        if rows['njhe05e11c/'+f]!=digest: raise ValueError('E11C_SOURCE_DRIFT:'+f)
    return hashlib.sha256(json.dumps(rows,sort_keys=True).encode()).hexdigest()
