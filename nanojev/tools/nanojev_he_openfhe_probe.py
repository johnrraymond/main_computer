"""Genuine CKKS API/serialization acceptance, independent of the model oracle.
Small probe is NOT a full-backbone pass. No private key is serialized.
"""
from __future__ import annotations
import argparse
import importlib.metadata
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import traceback
import numpy as np
from tools import nanojev_he_qwen_ckks as fhe
from tools.nanojev_he_qwen_smoke import write_json


def worker(p):
    import openfhe as f
    cc,ok=f.DeserializeCryptoContext(str(p/'context.bin'),f.BINARY)
    if not ok: raise RuntimeError('PROBE_CONTEXT')
    if not cc.DeserializeEvalMultKey(str(p/'mult.bin'),f.BINARY): raise RuntimeError('PROBE_MULT_KEY')
    if not cc.DeserializeEvalAutomorphismKey(str(p/'rotate.bin'),f.BINARY): raise RuntimeError('PROBE_ROTATE_KEY')
    c=fhe.load_ct(p/'input.bin')
    for name,out in [('square',cc.EvalMult(c,c)),('rotate',cc.EvalRotate(c,1)),('poly',cc.EvalChebyshevFunction(lambda x:x*x+x,c,-1.,1.,5))]:
        fhe.save_ct(p/(name+'.bin'),out)


def probe(report):
    import openfhe as f
    report['openfhe_version']=importlib.metadata.version('openfhe')
    report['python']=sys.version
    report['stage']='keygen'
    p=f.CCParamsCKKSRNS(); p.SetSecurityLevel(f.SecurityLevel.HEStd_128_classic); p.SetMultiplicativeDepth(8); p.SetScalingModSize(50); p.SetFirstModSize(60); p.SetBatchSize(8)
    cc=f.GenCryptoContext(p)
    for feature in ('PKE','KEYSWITCH','LEVELEDSHE','ADVANCEDSHE'): cc.Enable(getattr(f.PKESchemeFeature,feature))
    kp=cc.KeyGen(); assert kp.good()
    cc.EvalMultKeyGen(kp.secretKey); cc.EvalRotateKeyGen(kp.secretKey,[1,-1])
    vals=np.array([.1,.2,-.3,.4,-.5,.6,.7,-.8])
    report['ring_dimension']=cc.GetRingDimension()
    report['stage']='serialize_and_encrypt'
    with tempfile.TemporaryDirectory() as td:
        path=Path(td); fhe.serialize_public(cc,path)
        fhe.save_ct(path/'input.bin',cc.Encrypt(kp.publicKey,cc.MakeCKKSPackedPlaintext(vals.tolist(),1,0,None,8)))
        report['stage']='public_worker'; subprocess.run([sys.executable,'-u','-m','tools.nanojev_he_openfhe_probe','--worker',str(path)],check=True,timeout=180)
        report['stage']='decrypt'; errors={}
        for name,ref in [('square',vals**2),('rotate',np.roll(vals,-1)),('poly',vals**2+vals)]:
            out=cc.Decrypt(kp.secretKey,fhe.load_ct(path/(name+'.bin'))); out.SetLength(8)
            actual=np.asarray(out.GetCKKSPackedValue()).real
            err=float(np.max(np.abs(actual-ref))); errors[name]=err
            if not np.isfinite(err) or err>1e-5: raise RuntimeError(f'PROBE_ACCURACY:{name}:{err}')
        report['max_absolute_errors']=errors
    report.update(status='PASS_OPENFHE_REAL_CIPHERTEXT',stage='complete',private_key_serialized=False,scope='small leveled CKKS preflight; no bootstrapping or full-model claim')


def main():
    p=argparse.ArgumentParser(); p.add_argument('--worker',type=Path); p.add_argument('--report',type=Path); args=p.parse_args()
    if args.worker: worker(args.worker); return 0
    if not args.report: p.error('--report required')
    r={'schema':'nanojev.he.openfhe.preflight.v1','status':'FAIL','stage':'import'}; t=time.perf_counter()
    try: probe(r)
    except Exception as e: r.update(error=str(e),traceback=traceback.format_exc())
    r['elapsed_seconds']=time.perf_counter()-t; write_json(args.report,r); print('NJHE03 OPENFHE PREFLIGHT',json.dumps(r),flush=True)
    return 0 if r['status']=='PASS_OPENFHE_REAL_CIPHERTEXT' else 1

if __name__=='__main__': sys.exit(main())
