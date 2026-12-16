"""Persistent experimental OpenFHE scorer. No plaintext scoring fallback.
Local lab: requester/evaluator/decryptor in one container; not a deployment boundary.
"""
import json, sys, time, hashlib
from pathlib import Path
import numpy as np
import openfhe as f
# Avoid importing the full research driver inside the HE process.
from directional import validate, packing, block_size
SLOTS=8192

def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def save(path,obj):
    tmp=path.with_suffix('.tmp');tmp.write_text(json.dumps(obj,allow_nan=False));tmp.replace(path)

def main(root):
    start=time.perf_counter(); cfg=json.loads((root/'config.json').read_text());path=root/'model.npz'
    if sha(path)!=cfg['model_sha256']:raise ValueError('MODEL_HASH')
    with np.load(path,allow_pickle=False) as z:p={k:z[k] for k in z.files}
    validate(p);block=block_size(p['weights'].shape[1]);width=SLOTS//block
    params=f.CCParamsCKKSRNS();params.SetSecurityLevel(f.SecurityLevel.HEStd_128_classic);params.SetMultiplicativeDepth(5);params.SetScalingModSize(50);params.SetFirstModSize(60);params.SetBatchSize(SLOTS);cc=f.GenCryptoContext(params)
    for feature in ('PKE','KEYSWITCH','LEVELEDSHE','ADVANCEDSHE'):cc.Enable(getattr(f.PKESchemeFeature,feature))
    kp=cc.KeyGen();assert kp.good();cc.EvalMultKeyGen(kp.secretKey)
    if block>1:cc.EvalRotateKeyGen(kp.secretKey,[1<<i for i in range(block.bit_length()-1)])
    def plain(v):return cc.MakeCKKSPackedPlaintext(np.asarray(v,float).tolist(),1,0,None,SLOTS)
    def dot(ct,w):
        v=cc.EvalMult(ct,plain(w))
        for k in range(block.bit_length()-1):v=cc.EvalAdd(v,cc.EvalRotate(v,1<<k))
        return v
    save(root/'ready.json',dict(status='READY',model_sha256=cfg['model_sha256'],security='HEStd_128_classic',slots=SLOTS,depth=5,ring_dimension=cc.GetRingDimension(),block=block,requests_per_ciphertext=width,setup_seconds=time.perf_counter()-start))
    seq=0
    while not (root/'stop').exists():
        req=root/f'{seq:06}.npz'
        if not req.exists():time.sleep(.02);continue
        try:
            with np.load(req,allow_pickle=False) as z:x=z['x'];arms=z['arms']
            if not np.isfinite(x).all() or len(x)==0:raise ValueError('INPUT')
            values=[];enc=ev=dec=prep=0.;batches=0
            for i in range(0,len(x),width):
                xx=x[i:i+width];aa=arms[i:i+width];t=time.perf_counter();v,w,us,b,_=packing(xx,aa,p,SLOTS);prep+=time.perf_counter()-t
                t=time.perf_counter();ct=cc.Encrypt(kp.publicKey,plain(v));enc+=time.perf_counter()-t
                t=time.perf_counter();out=dot(ct,w)
                for u,q in zip(us,p['q']):
                    if q==0:continue
                    a=dot(ct,u);out=cc.EvalAdd(out,cc.EvalMult(cc.EvalMult(a,a),float(q)))
                out=cc.EvalAdd(out,plain(b));ev+=time.perf_counter()-t
                t=time.perf_counter();pt=cc.Decrypt(kp.secretKey,out);pt.SetLength(SLOTS);vals=pt.GetCKKSPackedValue();got=[float(complex(vals[j*block]).real) for j in range(len(xx))];dec+=time.perf_counter()-t
                if not np.isfinite(got).all():raise ValueError('NONFINITE_HE')
                values.extend(got);batches+=1
            save(root/f'{seq:06}.json',dict(status='PASS',sequence=seq,input_sha256=sha(req),model_sha256=cfg['model_sha256'],values=values,encrypt_seconds=enc,evaluate_seconds=ev,decrypt_seconds=dec,packing_seconds=prep,ciphertexts=batches))
        except Exception as e:
            save(root/f'{seq:06}.json',dict(status='FAILED',sequence=seq,error=repr(e)));return 1
        seq+=1
    return 0
if __name__=='__main__':raise SystemExit(main(Path(sys.argv[1])))
