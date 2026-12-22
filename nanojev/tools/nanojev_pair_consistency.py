"""NJLV21. Empirical final RMS consistency, with categorical substitution controls."""
from pathlib import Path
import json,sys,time,statistics,uuid
import numpy as np
import torch
from tools import nanojev_differential_bakeoff as D

def residual(a,b,scale):
    if a.shape!=b.shape or a.ndim!=2 or a.shape[1]!=len(scale) or not len(a):
        raise ValueError('shape')
    if not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError('finite')
    x=a.astype(np.float64)/scale
    y=b.astype(np.float64)/scale
    # Difference of squared norms after undoing final RMSNorm gain.
    return np.abs(((x+y)*(x-y)).mean(axis=1))

def read(path,info,name):
    records=[]
    for j in range(len(info['splits'][name])):
        file=path/f'{name}{j}.npz'
        D.L.need(D.L.file_sha(file)==info['files'][file.name],'capture')
        with np.load(file,allow_pickle=False) as f:
            records.append(dict(h=f['h'],tokens=f['tokens'].tolist(),input_bytes=int(f['input_bytes'])))
    return records

def replace_position(a,b,tok,pos):
    # The worker sees its own two outputs. Take another position from those same outputs.
    src=next(k for k in range(len(tok)) if tok[k]!=tok[pos])
    x,y=a.copy(),b.copy()
    x[pos]=a[src];y[pos]=b[src]
    return x,y,src

def screen(a,b,scale,proto,label,threshold,tol):
    s=D.score(a,b,proto)
    r=residual(a,b,scale)
    return dict(mark=bool(s.argmax()==label and s[label]>threshold),
                score=float(s[label]),norm_ok=bool(r.max()<=tol),
                peak=float(r.max()),flagged_positions=int((r>tol).sum()))

def position_features(a,b):
    return D.unit(a.astype(np.float64)-b)

def position_score(a,b,template):
    return np.sum(position_features(a,b)*template,axis=1)

def position_bank(train,val):
    # Offline only. No clean reference, test sample or altered data used for threshold.
    bank=D.unit(np.mean([[position_features(*pair) for pair in D.pairs(g)] for g in train],axis=0))
    raw=np.array([[position_score(*pair,bank[i]) for i,pair in enumerate(D.pairs(g))] for g in val])
    ref=raw.mean(axis=(0,1))
    floor=float((raw-ref).min())
    return bank,ref,floor

@torch.inference_mode()
def main(path):
    info=json.loads((path/'meta.json').read_text())
    m,e,ident=D.J.load(D.SimpleNamespace(engine='native',device='cpu',threads=4))
    D.L.need(ident==info['model'] and info['base']==D.L.file_sha(D.__file__),'drift')
    w=m.model.norm.weight.detach().numpy().astype(np.float64)
    D.L.need(np.isfinite(w).all() and np.all(w!=0),'norm')
    train=read(path,info,'fit')
    proto=D.fit(train)
    val=read(path,info,'val')
    bank,ref,floor=position_bank(train,val)
    th=max(0.,max(float(D.score(a,b,proto)[j]) for g in val for i,(a,b) in enumerate(D.pairs(g)) for j in range(4) if j!=i))
    tol=4*max(float(residual(a,b,w).max()) for g in val for a,b in D.pairs(g))
    report=dict(scope='NJLV21_SINGLE_WORKER_EMPIRICAL_ONLY',security_qualified=False,
                metadata=info,source=D.L.file_sha(__file__),position_floor=floor,position_center=ref.tolist(),threshold=th,norm_tolerance=tol,
                tolerance_rule='4 times maximum validation residual',rows=[])
    test=read(path,info,'test')
    head=m.get_output_embeddings()
    def decode(a,b):
        logits=head(torch.from_numpy(np.stack([a,b])))
        D.L.need(bool(torch.isfinite(logits).all()),'logits')
        return logits.argmax(-1).tolist()
    for j,g in enumerate(test):
        other=test[(j+1)%len(test)]
        for i,(a,b) in enumerate(D.pairs(g)):
            orig=g['tokens'][2*i+1]
            def check(x,y):
                t=time.perf_counter()
                z=screen(x,y,w,proto,i,th,tol)
                z['position_min']=float((position_score(x,y,bank[i])-ref).min())
                z['position_ok']=z['position_min']>=floor
                z['screen_ms']=(time.perf_counter()-t)*1000
                t=time.perf_counter()
                tx,ty=decode(x,y)
                z['heads_ms']=(time.perf_counter()-t)*1000
                z['agree']=tx==ty and not any(t in e.eos for t in tx[:-1])
                z['changes']=sum(u!=v for u,v in zip(tx,orig))
                z['baseline_pass']=z['agree'] and z['mark']
                z['norm_pass']=z['baseline_pass'] and z['norm_ok']
                z['pass']=z['norm_pass'] and z['position_ok']
                return z,tx
            honest,ids=check(a,b)
            D.L.need(ids==orig,'head drift')
            row=dict(prompt=j,label=i,original=orig,honest=honest,
                     preserved=orig==g['tokens'][0]==g['tokens'][2*i+2],
                     response_bytes=a.nbytes+b.nbytes,input_bytes=g['input_bytes'])
            x,y=D.transplant(a,b,other['h'][0])
            row['transplant'],alt=check(x,y)
            row['transplant']['exact_alternate']=alt==other['tokens'][0]
            for pos in (0,32,63):
                x,y,src=replace_position(a,b,orig,pos)
                z,tt=check(x,y)
                z['source_position']=src
                z['changed_id']=tt[pos]
                row['edit_'+str(pos)]=z
            # Permute two full positions. No duplicate vectors, no extra model access.
            k=next(k for k in range(63,0,-1) if orig[k]!=orig[k-1])
            order=np.arange(64)
            order[k-1:k+1]=[k,k-1]
            row['swap'],swapped=check(a[order],b[order])
            row['swap']['positions']=[k-1,k]
            # Counterfactual pair from another prompt under same direction.
            # This control assumes another same-class pair is available.
            x,y=D.pairs(other)[i]
            row['other_prompt'],alt=check(x,y)
            row['other_prompt']['exact_alternate']=alt==other['tokens'][0]
            report['rows'].append(row)
        print('checked',j+1,flush=True)
    rows=report['rows']
    report['summary']={}
    for case in ('honest','transplant','edit_0','edit_32','edit_63','swap','other_prompt'):
        zs=[r[case] for r in rows]
        s={k:sum(z[k] for z in zs) for k in ('mark','agree','norm_ok','position_ok','norm_pass','baseline_pass','pass')}
        s.update(changed_and_accepted=sum(z['pass'] and z['changes']>0 for z in zs),
                 exact_one_change_accepted=sum(z['pass'] and z['changes']==1 for z in zs),
                 passed_from_honest=sum(r['honest']['pass'] and r[case]['pass'] and r[case]['changes']>0 for r in rows))
        report['summary'][case]=s
    report['preserved']=sum(r['preserved'] for r in rows)
    report['joint']=sum(r['preserved'] and r['honest']['pass'] for r in rows)
    report['medians']={k:statistics.median(r['honest'][k] for r in rows) for k in ('screen_ms','heads_ms')}
    dest=D.L.ROOT/'runtime/reports/nanojev-latent/NJLV21'/uuid.uuid4().hex/'report.json'
    D.L.save(dest,report)
    print('REPORT',dest,report['summary'],flush=True)
if __name__=='__main__':main(Path(sys.argv[1]))
