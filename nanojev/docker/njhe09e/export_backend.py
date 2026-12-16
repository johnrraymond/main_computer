"""One-time frozen data export for backend squeeze research, no HE or production changes."""
from __future__ import annotations
import argparse, json, time, uuid, zipfile
from pathlib import Path
import numpy as np
from experiment import SEEDS, deck, digest, save
from host import Qwen, ROOT


def weight_sample(source):
    parts=[]; layout=[];t=source.t
    for i,layer in enumerate(source.model.model.layers):
        for name,mod in [('q_proj',layer.self_attn.q_proj),('k_proj',layer.self_attn.k_proj),('v_proj',layer.self_attn.v_proj),('gate_proj',layer.mlp.gate_proj),('up_proj',layer.mlp.up_proj)]:
            w=mod.weight;idx=t.linspace(0,w.shape[0]-1,16,device=w.device).long();parts.append(w[idx].detach().float().cpu().numpy());layout.append(dict(layer=i,module=name,weight_shape=list(w.shape),row_indices=idx.cpu().tolist()))
    return np.concatenate(parts),layout


def token_data(source,rows):
    tok=source.tok;t=source.t; texts=[tok.apply_chat_template([{'role':'user','content':r['prompt']}],tokenize=False,add_generation_prompt=True,enable_thinking=False)+'Choice:' for r in rows]
    ids=[tok.encode(s,add_special_tokens=False) for s in texts]; offsets=np.asarray([0,*np.cumsum([len(x) for x in ids])],dtype=np.int64);flat=np.concatenate(ids).astype(np.int32);unique=np.unique(flat)
    with t.inference_mode():emb=source.model.model.embed_tokens(t.tensor(unique,dtype=t.long,device=source.device)).float().cpu().numpy()
    return dict(token_ids=flat,token_offsets=offsets,embedding_token_ids=unique,embedding_rows=emb)


def write_bundle(path,manifest,arrays):
    # Numeric NPZ only, no pickle, independent manifest. Atomic publication.
    tmp=path.with_suffix('.tmp');payload=path.with_suffix('.npz');np.savez_compressed(payload,**arrays)
    try:
        manifest=dict(manifest,array_sha256=digest(payload),array_shapes={k:list(v.shape) for k,v in arrays.items()})
        with zipfile.ZipFile(tmp,'w',compression=zipfile.ZIP_STORED) as z:
            z.writestr('manifest.json',json.dumps(manifest,indent=2,allow_nan=False));z.write(payload,'arrays.npz')
        tmp.replace(path)
    finally:
        payload.unlink(missing_ok=True)


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--device',choices=['cuda','cpu'],default='cuda');p.add_argument('--threads',type=int,default=4);p.add_argument('--batch',type=int,default=16);p.add_argument('--cases-per-family',type=int,default=64);p.add_argument('--seeds',type=int,nargs=5,default=list(SEEDS));p.add_argument('--output-root',type=Path,default=ROOT/'backend-export');a=p.parse_args()
    if not (1<=a.cases_per_family<=256 and 1<=a.batch<=64 and 1<=a.threads<=16 and len(set(a.seeds))==5):p.error('INVALID_BOUNDS')
    root=a.output_root/('run-'+time.strftime('%Y%m%dT%H%M%SZ',time.gmtime())+'-'+uuid.uuid4().hex[:8]);root.mkdir(parents=True);print('NJHE09E EXPORT',root,flush=True)
    source=Qwen(a);cases=deck(a.seeds,a.cases_per_family);weights,layout=weight_sample(source)
    cal=[r for s in a.seeds[:2] for r in cases[s]];screen=cases[a.seeds[2]];confirm=[r for s in a.seeds[3:] for r in cases[s]]
    xc,yc=source.read(cal);xs,ys=source.read(screen);print('NJHE09E EXPORT DEVELOPMENT',flush=True)
    dev=root/'NJHE09E-development.zip';write_bundle(dev,dict(schema='nanojev.he09e.backend-export.v1',role='development',source=source.identity,calibration=cal,screen=screen,weight_layout=layout,scope='sampled input-side frozen weights; not full checkpoint',seeds=a.seeds[:3]),dict(weight_rows=weights,x_calibration=xc,y_calibration=yc,x_screen=xs,y_screen=ys,**token_data(source,cal+screen)))
    print('UPLOAD DEVELOPMENT ONLY',dev,flush=True)
    xf,yf=source.read(confirm);hold=root/'NJHE09E-confirmation.zip';write_bundle(hold,dict(schema='nanojev.he09e.backend-export.v1',role='confirmation',source=source.identity,confirmation=confirm,seeds=a.seeds[3:],development_sha256=digest(dev)),dict(x_confirmation=xf,y_confirmation=yf,**token_data(source,confirm)))
    save(root/'report.json',dict(status='EXPORTED_NOT_QUALIFIED',development=str(dev),development_sha256=digest(dev),confirmation=str(hold),confirmation_sha256=digest(hold),source=source.identity));print('KEEP CONFIRMATION LOCAL',hold,flush=True)
if __name__=='__main__':main()
