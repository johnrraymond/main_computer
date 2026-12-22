"""NJLV22. Measure latent-only recovery separately from the online transcript."""
import numpy as np
import json,time,sys,uuid,statistics,hashlib
from pathlib import Path
from tools.nanojev_chain_capture import challenge,N,L

def scores(a,b,ids,nonce,key,tokens,gain):
    if a.shape!=b.shape or a.shape!=(N+1,1024) or len(tokens)!=N:
        raise ValueError('shape')
    if not np.isfinite(a).all() or not np.isfinite(b).all():raise ValueError('finite')
    v=np.stack([challenge(key,nonce,ids,tokens[:t]) for t in range(N+1)])
    d=(a.astype(float)-b)/gain
    return (v*d).sum(1)/(32*np.maximum(np.linalg.norm(d,axis=1),1e-30))

def edit(h,t,pos):
    src=next(i for i in range(N) if t[0,i]!=t[0,pos])
    x,y=h.copy(),t.copy()
    x[:,pos]=h[:,src];y[:,pos]=t[:,src]
    return x,y

def collect(path,info,key,gain):
    wrong=hashlib.sha256(b'control'+key).digest()
    for g in info['rows']:
        f=path/g['file']
        L.need(L.file_sha(f)==g['sha'],'drift')
        with np.load(f,allow_pickle=False) as z:
            h=z['h'];t=z['tok']
        normal=h[1:3];ids=t[1:3]
        def observe(pair,tok,k):
            start=time.perf_counter()
            s=scores(*pair,g['ids'],bytes.fromhex(g['nonce']),k,tok[0],gain)
            ms=1000*(time.perf_counter()-start)
            return dict(mean=float(s.mean()),minimum=float(s.min()),terminal=float(s[-1]),
                trace=s.tolist(),screen_ms=ms,agree=bool(np.array_equal(tok[0],tok[1])),
                valid_stop=not bool(np.isin(tok[:,:-1],info['model']['eos']).any()),
                changed=int((tok[0]!=ids[0]).sum()),clean_match=bool(np.array_equal(tok[0],t[0])))
        cases=dict(honest=observe(normal,ids,key),wrong=observe(normal,ids,wrong),
                   online_other=observe(h[3:5],t[3:5],key))
        for p in (0,32,63):
            cases[f'edit_{p}']=observe(*edit(normal,ids,p),key)
        order=np.arange(N+1)
        p=next(i for i in range(63,0,-1) if ids[0,i]!=ids[0,i-1])
        order[p-1:p+1]=[p,p-1]
        cases['swap']=observe(normal[:,order],ids[:,order[:-1]],key)
        yield dict(split=g['split'],prompt=g['prompt'],cases=cases,
                   worker_payload=normal.nbytes+4*N,
                   requester_payload=4*len(g['ids'])+128*(N+1),
                   honest_ids=ids[0].tolist(),other_ids=t[3].tolist())

def replay_heads(path,info):
    from tools.nanojev_chain_capture import D,SimpleNamespace,torch
    m,e,ident=D.J.load(SimpleNamespace(engine="native",device="cpu",threads=4))
    L.need(ident==info["model"],"model")
    times=[]
    with torch.inference_mode():
        for g in info["rows"]:
            if g["split"]!="test":continue
            with np.load(path/g["file"]) as z:
                h,t=z["h"],z["tok"]
            for start in (1,3):
                tick=time.perf_counter()
                logits=m.get_output_embeddings()(torch.from_numpy(h[start:start+2,:N]))
                L.need(bool(torch.isfinite(logits).all()),"finite")
                result=logits.argmax(-1).numpy()
                times.append(1000*(time.perf_counter()-tick))
                L.need(np.array_equal(result,t[start:start+2]),"head drift")
    return dict(pairs=len(times),median_ms=statistics.median(times))

def main(path):
    info=json.loads((path/'meta.json').read_text())
    key=(path/'requester.key').read_bytes()
    gain=np.load(path/'gain.npy',allow_pickle=False)
    L.need(np.all(np.isfinite(gain)) and np.all(gain!=0),'gain')
    rows=list(collect(path,info,key,gain))
    cal=[r['cases'] for r in rows if r['split']=='cal']
    test=[r['cases'] for r in rows if r['split']=='test']
    # Reject all calibration wrong keys, keep minimum and terminal gates
    # at the lower envelope of honest calibration values.
    th=max(r['wrong']['mean'] for r in cal)
    low=min(r['honest']['minimum'] for r in cal)
    end=min(r['honest']['terminal'] for r in cal)
    for r in cal+test:
        for x in r.values():
            x['pooled']=x['mean']>th
            x['pass']=x['pooled'] and x['minimum']>=low and x['terminal']>=end and x['agree'] and x['valid_stop']
    summary={}
    for name in test[0]:
        zs=[r[name] for r in test]
        summary[name]=dict(total=len(zs),agree=sum(z['agree'] for z in zs),
            passed=sum(z['pass'] for z in zs),pooled=sum(z['pooled'] for z in zs),
            median_score=statistics.median(z['mean'] for z in zs),
            passed_changed=sum(z['pass'] and z['changed']>0 for z in zs),
            from_accepted=sum(r['honest']['pass'] and r[name]['pass'] and r[name]['changed']>0 for r in test))
    report=dict(scope='INTERACTIVE_SINGLE_GENERATOR_RESEARCH_ONLY',security_qualified=False,
        source=L.file_sha(__file__),info=info,rows=rows,summary=summary,thresholds=[th,low,end],
        preserved=sum(r['honest']['agree'] and r['honest']['clean_match'] for r in test),
        joint=sum(r['honest']['pass'] and r['honest']['clean_match'] for r in test),
        screen_median_ms=statistics.median(r['honest']['screen_ms'] for r in test),
        challenge_median_ms=statistics.median(g['challenge_ms_amortized'] for g in info['rows']),
        rounds=N+1,requester_heads=replay_heads(path,info))
    dest=L.ROOT/'runtime/reports/nanojev-latent/NJLV22'/uuid.uuid4().hex/'report.json'
    L.save(dest,report)
    print('REPORT',dest,summary)
if __name__=='__main__':main(Path(sys.argv[1]))
