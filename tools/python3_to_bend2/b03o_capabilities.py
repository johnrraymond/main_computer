"""Scoped length-bearing text and optional eth-account differential gate; not production acceptance."""
import argparse
import json
import time
import uuid
from .b03_incremental import ROOT, compiler_gate

PROBE=r'''import hashlib

def digest_case(*parts):
    material="\0".join(str(part or "") for part in parts)
    return hashlib.sha256(material.encode("utf-8")).hexdigest()[:32]

def text_case(raw):
    s=bytes.fromhex(raw).decode("utf-8",errors="replace")
    return (s.encode("utf-8"),len(s),s.strip().encode("utf-8"),isinstance(s,str))

def catch_case():
    try:
        raise RuntimeError("prefix:"+b"\xff\0".decode("utf-8",errors="replace"))
    except RuntimeError as exc:
        return str(exc).encode("utf-8")

def encodings():
    return ("\0".encode("ascii"),"é€".encode("latin1","replace"))
'''
CASES=[('digest_case',['one','two']),('digest_case',['','abc',None]),('text_case',['']),('text_case',['00ff']),('text_case',['e282']),('text_case',['eda080']),('text_case',['f4908080']),('text_case',['e28080cf8000f09f9880e38080']),('catch_case',[]),('encodings',[])]

ETH_PROBE='''def legacy(k,nonce,chain,gas,price,value,data,to):
    from eth_account import Account
    a=Account.from_key(k).address
    signed=Account.sign_transaction({"nonce":nonce,"chainId":chain,"gas":gas,"gasPrice":price,"value":value,"data":data,"to":to},k)
    raw=getattr(signed,"raw_transaction",None) or getattr(signed,"rawTransaction",None)
    return (a,bytes(raw))
'''
ETH_CASES=[('legacy',['0x'+'46'*32,9,1,21000,20_000_000_000,10**18,'0x','0x'+'35'*20]),('legacy',['0x'+'00'*31+'01',0,11155111,90000,10**20,0,'0x'+'ab'*160,'0x'+'35'*20]),('legacy',['0x'+'00'*31+'02',19,31337,100000,10**20,2**200,'0x'+'cd'*55,'0x'+'35'*20])]

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--wsl',action='store_true');p.add_argument('--source-only',action='store_true')
    p.add_argument('--bend',default='bend');p.add_argument('--timeout',type=int,default=600)
    p.add_argument('--ethereum',action='store_true',help='Compare against the installed eth-account reference implementation')
    a=p.parse_args(argv)
    folder=ROOT/'runtime/reports/python3_to_bend2_b03o'/f'{time.time_ns()}-{uuid.uuid4().hex[:8]}'
    folder.mkdir(parents=True,exist_ok=False)
    try:row=compiler_gate(ROOT,folder/'capabilities',a,probe=ETH_PROBE if a.ethereum else PROBE,cases=ETH_CASES if a.ethereum else CASES)
    except Exception as exc:row={'status':'ERROR','diagnostic':f'{type(exc).__name__}: {exc}'}
    row.update(production_promotion=False,scope='B03O_SCOPED_DIFFERENTIAL_NOT_PRODUCTION_ENTRY')
    (folder/'report.json').write_text(json.dumps(row,indent=2),encoding='utf8')
    print('B03O',row['status'],row.get('diagnostic',''),flush=True)
    print('REPORT',folder/'report.json',flush=True)
    return 0 if row['status']==('COMPILER_REGRESSIONS_EMITTED_NOT_VERIFIED' if a.source_only else 'COMPILER_REGRESSIONS_NATIVE_PASS') else 1

if __name__=='__main__':raise SystemExit(main())
