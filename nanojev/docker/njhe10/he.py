"""OpenFHE actual ciphertext scoring. Single-process lab; not isolation certification."""
import sys,time,json,hashlib,statistics
from pathlib import Path
import numpy as np
import openfhe as f

def main(root):
    request=json.loads((root/'he-request.json').read_text());report=dict(schema='nanojev.he10.ckks.v1',trials=[],security_level='HEStd_128_classic',slots=8192,depth=5,scope='local scorer only; no network or input preparation',setup_included_in_eval=False,secret_key_serialized=False)
    def save():
        p=root/'he-report.tmp';p.write_text(json.dumps(report,indent=2,allow_nan=False));p.replace(root/'he-report.json')
    save();slots=8192;start=time.perf_counter();p=f.CCParamsCKKSRNS();p.SetSecurityLevel(f.SecurityLevel.HEStd_128_classic);p.SetMultiplicativeDepth(5);p.SetScalingModSize(50);p.SetFirstModSize(60);p.SetBatchSize(slots);cc=f.GenCryptoContext(p)
    for feature in ('PKE','KEYSWITCH','LEVELEDSHE','ADVANCEDSHE'):cc.Enable(getattr(f.PKESchemeFeature,feature))
    kp=cc.KeyGen();assert kp.good();cc.EvalMultKeyGen(kp.secretKey);cc.EvalRotateKeyGen(kp.secretKey,[1<<i for i in range(13)]);report.update(setup_seconds=time.perf_counter()-start,ring_dimension=cc.GetRingDimension());save()
    for c in request['candidates']:
        r=dict(id=c['id'],status='FAILED');report['trials'].append(r)
        try:
            path=root/c['file'];assert hashlib.sha256(path.read_bytes()).hexdigest()==c['sha256'];z=np.load(path,allow_pickle=False);x=z['x'];w=z['w'];u=z['u'];q=z['q'];powers=z['powers'];bias=float(z['b']);expected=bias+x@w+((x@u.T)**powers)@q;enc_times=[];eval_times=[];dec_times=[];errors=[];margins=[]
            def plain(a):return cc.MakeCKKSPackedPlaintext(np.pad(np.asarray(a,dtype=float),(0,slots-len(a))).tolist(),1,0,None,slots)
            for rep in range(request['repeats']):
                for j,row in enumerate(x):
                    tick=time.perf_counter();cts=[cc.Encrypt(kp.publicKey,plain(row[i:i+slots])) for i in range(0,len(row),slots)];enc_times.append(time.perf_counter()-tick);tick=time.perf_counter();out=None
                    for weights,power,coef in [(w,1,1.),*zip(u,powers,q)]:
                        if coef==0:continue
                        v=None
                        for i,ct in enumerate(cts):
                            a=weights[i*slots:(i+1)*slots]
                            if not np.any(a):continue
                            t=cc.EvalMult(ct,plain(a))
                            for k in range(int(np.flatnonzero(a)[-1]).bit_length()):t=cc.EvalAdd(t,cc.EvalRotate(t,1<<k))
                            v=t if v is None else cc.EvalAdd(v,t)
                        if v is None:continue
                        if power>1:
                            base=v
                            for k in range(int(power)-1):v=cc.EvalMult(v,base)
                            v=cc.EvalMult(v,float(coef))
                        out=v if out is None else cc.EvalAdd(out,v)
                    if out is None:out=cc.EvalMult(cts[0],0.)
                    out=cc.EvalAdd(out,bias);eval_times.append(time.perf_counter()-tick);tick=time.perf_counter();pt=cc.Decrypt(kp.secretKey,out);pt.SetLength(1);got=float(complex(pt.GetCKKSPackedValue()[0]).real);dec_times.append(time.perf_counter()-tick);error=abs(got-expected[j]);errors.append(error)
                    if not np.isfinite(got) or error>1e-4+1e-5*abs(expected[j]):raise ValueError(f'ENCRYPTED_DIFFERENTIAL:{error}')
                    if rep==0:margins.append(got)
            r.update(status='PASS',max_abs_error=max(errors),median_eval_seconds=statistics.median(eval_times),median_encrypt_seconds=statistics.median(enc_times),median_decrypt_seconds=statistics.median(dec_times),eval_samples_seconds=eval_times,terminal_margins=margins,readouts=len(x),repeats=request['repeats'])
        except Exception as e:r['error']=repr(e)
        finally:save();print('NJHE10 HE',r['id'],r['status'],flush=True)
    return int(not any(t['status']=='PASS' for t in report['trials']))
if __name__=='__main__':raise SystemExit(main(Path(sys.argv[1])))
