"""Focused differential gate for production closure additions (not full-service certification)."""
import argparse
import json
import time
import uuid
from .b03_incremental import ROOT, compiler_gate

PROBE='''import threading
class StatusError(ValueError):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code.upper()
class Factory:
    def __init__(self, value):
        self.value = value
    @classmethod
    def create(cls, value):
        return cls(value)
def convert():
    try:
        raise StatusError("abc", "bad")
    except StatusError as e:
        return (e.code, str(e))
def factory():
    return Factory.create(7).value
def deletion():
    x = 3
    del x
    try:
        del x
    except NameError:
        return "deleted"
def waits():
    lock = threading.RLock()
    cond = threading.Condition(lock)
    with cond:
        with lock:
            result = cond.wait(timeout=0)
        cond.notify_all()
    event = threading.Event()
    event.set()
    a = event.wait(timeout=0)
    event.clear()
    b = event.wait(timeout=0)
    return (result, a, b)
def binary():
    data = bytes([0, 255, 128]) + (65536).to_bytes(8, 'big')
    return (data, data[-2], data[1:3], data[::-1], (-128).to_bytes(1, 'little', signed=True))
'''
CASES=[('convert',[]),('factory',[]),('deletion',[]),('waits',[]),('binary',[])]



def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wsl',action='store_true');p.add_argument('--source-only',action='store_true')
    p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    folder=ROOT/'runtime/reports/python3_to_bend2_b03f'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    folder.mkdir(parents=True,exist_ok=False)
    try:row=compiler_gate(ROOT,folder/'closure',a,probe=PROBE,cases=CASES)
    except Exception as exc:row={'status':'ERROR','diagnostic':f'{type(exc).__name__}: {exc}'}
    row.update(production_promotion=False,scope='FOCUSED_CLOSURE_DIFFERENTIAL_NOT_PRODUCTION_ENTRY')
    (folder/'report.json').write_text(json.dumps(row,indent=2),encoding='utf8')
    print('B03F',row['status'],row.get('diagnostic',''),flush=True)
    print('REPORT',folder/'report.json',flush=True)
    return 0 if row['status']==('COMPILER_REGRESSIONS_EMITTED_NOT_VERIFIED' if a.source_only else 'COMPILER_REGRESSIONS_NATIVE_PASS') else 1

if __name__=='__main__':raise SystemExit(main())
