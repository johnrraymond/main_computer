"""Native differential gate for B03IJK compiler capabilities; no service promotion."""
import argparse
import json
import time
import uuid
from .b03_incremental import ROOT, compiler_gate

PROBE=r'''from __future__ import annotations
import re
from typing import Mapping, Sequence
P = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
class MyError(ValueError): pass
class Other:
    def __init__(self):
        self.val=8
def double(x):return x*2
class Obj:
    @property
    def val(self):
        return 3
class Absent:
    @property
    def val(self):
        raise AttributeError("absent")
class Broken:
    @property
    def val(self):
        raise ValueError("broken")
def regex_case(value):
    m=P.match(value)
    return (bool(m), m is None, m.group(0) if m else "", bool(P.fullmatch(value)), bool(re.fullmatch(r"[1-9][0-9]{0,76}",value)))
def numeric_case(n,x):
    return (hex(n), f"{n:064x}", round(x,1), "abc".rjust(6,"0"), "abc".ljust(6,"0"))
def collection_case():
    d=dict({"x":1}, x=2, z=3)
    d.update(x=4, y=5)
    a=[1,2]
    a.extend(a)
    return (d,a,bool(set(a).intersection([2,3])),isinstance(d,Mapping),isinstance(a,Sequence),isinstance(1,(str,int)))
def reraised():
    try:
        raise MyError("original")
    except MyError as exc:
        if isinstance(exc,MyError):
            raise
    return "wrong"
def property_case():
    return (getattr(Obj(),"val",9),getattr(Absent(),"val",9))
def property_error():
    return getattr(Broken(),"val",9)
def lexical_import():
    import hashlib
    def digest():
        return hashlib.sha256("abc".encode("ascii")).hexdigest()
    return digest()
def multi_comp():
    outer=9
    return ([outer+i for outer in [1,2] if outer>0 for i in [outer,outer+1]],outer)
def fixed_map():
    a,b=map(double,(4,5))
    return (a,b)
def alias_cleanup():
    try:
        try:
            raise MyError("original")
        except MyError as exc:
            before=exc.__class__.__name__
    finally:
        try:
            raise ValueError("next")
        except ValueError as exc:
            after=exc.__class__.__name__
    try:
        return str(exc)
    except UnboundLocalError:
        return (before,after)
def setter_case():
    a=Other()
    try:
        Obj().val=8
    except AttributeError as exc:
        return (a.val,str(exc))
'''
CASES=[('regex_case',['abc-12']),('regex_case',['abc\n']),('regex_case',['!']),('regex_case',['123']),('numeric_case',[2**256-1,1.25]),('numeric_case',[-1,-0.05]),('collection_case',[]),('reraised',[]),('property_case',[]),('property_error',[]),('lexical_import',[]),('multi_comp',[]),('fixed_map',[]),('alias_cleanup',[]),('setter_case',[])]


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wsl',action='store_true');p.add_argument('--source-only',action='store_true')
    p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    folder=ROOT/'runtime/reports/python3_to_bend2_b03ijk'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    folder.mkdir(parents=True,exist_ok=False)
    try:row=compiler_gate(ROOT,folder/'capabilities',a,probe=PROBE,cases=CASES)
    except Exception as exc:row={'status':'ERROR','diagnostic':f'{type(exc).__name__}: {exc}'}
    row.update(production_promotion=False,scope='B03IJK_FOCUSED_DIFFERENTIAL_NOT_PRODUCTION_ENTRY')
    (folder/'report.json').write_text(json.dumps(row,indent=2),encoding='utf8')
    print('B03IJK',row['status'],row.get('diagnostic',''),flush=True)
    print('REPORT',folder/'report.json',flush=True)
    return 0 if row['status']==('COMPILER_REGRESSIONS_EMITTED_NOT_VERIFIED' if a.source_only else 'COMPILER_REGRESSIONS_NATIVE_PASS') else 1

if __name__=='__main__':raise SystemExit(main())
