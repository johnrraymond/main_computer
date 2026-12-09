"""Scoped binary, crypto, and filesystem differential gate; not production acceptance."""
import argparse
import json
import time
import uuid
from .b03_incremental import ROOT, compiler_gate

PROBE=r'''import hashlib, secrets, os

def binary_case():
    a=bytearray(b"\x00\xff\x80")
    b=bytearray(a)
    a.append(3)
    a.extend(a)
    a[1]=7
    a[2:4]=b"\x99\x00\x55"
    return (bytes(a),bytes(b),len(a),a[-1],bytes(a[1:4]),isinstance(a,bytearray))

def binary_generator(n):
    payload=bytes(n)
    mask=b"\xff\x01\x80\x00"
    out=bytes(value ^ mask[index % 4] for index,value in enumerate(payload))
    return (len(out),hashlib.sha256(out).hexdigest(),out[:4],out[-4:])

def bad_byte():
    a=bytearray()
    a.append(256)
    return bytes(a)

def crypto_case(a,b,m):
    return (pow(a,b,m),hashlib.sha1(b"\x00\xffabc").digest(),secrets.compare_digest(b"\x00\xff",b"\x00\xff"),secrets.compare_digest(b"a",b"b"),len(secrets.token_hex(16)),os.getpid()>0)

def ascii_case(s):
    return (s.isascii(),s.isdecimal())
'''
CASES=[('binary_case',[]),('binary_generator',[0]),('binary_generator',[17]),('binary_generator',[5000]),('bad_byte',[]),('crypto_case',[2**256-1,5,2**256-189]),('crypto_case',[3,-1,11]),('crypto_case',[2,-1,4]),('ascii_case',['123']),('ascii_case',['']),('ascii_case',['a1'])]

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wsl',action='store_true');p.add_argument('--source-only',action='store_true')
    p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600)
    a=p.parse_args(argv)
    folder=ROOT/'runtime/reports/python3_to_bend2_b03lmn'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    folder.mkdir(parents=True,exist_ok=False)
    try:row=compiler_gate(ROOT,folder/'capabilities',a,probe=PROBE,cases=CASES)
    except Exception as exc:row={'status':'ERROR','diagnostic':f'{type(exc).__name__}: {exc}'}
    row.update(production_promotion=False,scope='B03LMN_SCOPED_DIFFERENTIAL_NOT_PRODUCTION_ENTRY')
    (folder/'report.json').write_text(json.dumps(row,indent=2),encoding='utf8')
    print('B03LMN',row['status'],row.get('diagnostic',''),flush=True)
    print('REPORT',folder/'report.json',flush=True)
    return 0 if row['status']==('COMPILER_REGRESSIONS_EMITTED_NOT_VERIFIED' if a.source_only else 'COMPILER_REGRESSIONS_NATIVE_PASS') else 1

if __name__=='__main__':raise SystemExit(main())
