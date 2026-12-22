"""NJLV22. Local simulation of online prefix challenges, native Qwen CPU."""
import hashlib,hmac,json,secrets,struct,sys,time
from pathlib import Path
from types import SimpleNamespace
import torch
import numpy as np
from tools import nanojev_differential_bakeoff as D
L=D.L
N=64

def challenge(key,nonce,prompt,prefix,width=1024):
    data=b'NJLV22/v1'+nonce+struct.pack('>III',N,len(prompt),len(prefix))
    data+=np.asarray(list(prompt)+list(prefix),dtype='>u4').tobytes()
    raw=hashlib.shake_256(hmac.digest(key,data,'sha256')).digest(width//8)
    return np.unpackbits(np.frombuffer(raw,np.uint8)).astype(np.float32)*2-1

@torch.inference_mode()
def batch(m,e,ids,key,nonces,cap):
    # Each lane uses its own KV cache. Alternate context receives challenge
    # vectors from the requester for the claimed prompt and its reported prefix.
    emb=m.get_input_embeddings()
    alt=ids[1:]+ids[:1]
    seq=[s for a,b in zip(ids,alt) for s in (a,a,a,b,b)]
    bs=len(seq);mx=max(map(len,seq))
    mask=torch.zeros(bs,mx,dtype=torch.long)
    x=torch.zeros(bs,mx,1024)
    for j,s in enumerate(seq):
        x[j,-len(s):]=emb(torch.tensor(s));mask[j,-len(s):]=1
    pos=(mask.cumsum(-1)-1).clamp_min(0)
    cache=None;tokens=[];states=[];times=[];prefix=[[] for _ in seq]
    for step in range(N+1):
        start=time.perf_counter()
        dirs=np.stack([challenge(key,nonces[k],s,prefix[5*k+j]) for k,s in enumerate(ids) for j in (1,3)])
        times.append(1000*(time.perf_counter()-start))
        v=torch.from_numpy(dirs).view(len(ids),2,-1)
        u=torch.stack((torch.zeros_like(v[:,0]),v[:,0],-v[:,0],v[:,1],-v[:,1]),1).flatten(0,1)
        last=x[:,-1]
        last.add_(cap*last.square().mean(-1,keepdim=True).sqrt()*u)
        out=m.model(inputs_embeds=x,attention_mask=mask,position_ids=pos,past_key_values=cache,use_cache=True,return_dict=True)
        cache=out.past_key_values
        h=out.last_hidden_state[:,-1]
        states.append(h.numpy().copy())
        if step==N:break
        logits=m.get_output_embeddings()(h)
        L.need(bool(torch.isfinite(logits).all()),'finite')
        tok=logits.argmax(-1)
        tokens.append(tok.numpy().copy())
        for p,t in zip(prefix,tok.tolist()):p.append(t)
        x=emb(tok[:,None])
        mask=torch.cat((mask,torch.ones(bs,1,dtype=torch.long)),1)
        pos=(mask.sum(-1)-1)[:,None]
    return np.stack(states,1),np.stack(tokens,1),sum(times)/(2*len(ids))

def main(path):
    path.mkdir(parents=True,exist_ok=False)
    m,e,ident=D.J.load(SimpleNamespace(engine='native',device='cpu',threads=4))
    key=secrets.token_bytes(32)
    info=dict(model=ident,cap=.005,budget=N,rows=[],source=L.file_sha(__file__))
    np.save(path/'gain.npy',m.model.norm.weight.detach().numpy())
    for split,texts in [('cal',D.P.TRAIN[:8]),('test',D.Q.TEST[:8])]:
        for j in (0,4):
            ids=[e.tokenize(t).tolist() for t in texts[j:j+4]]
            ns=[secrets.token_bytes(16) for _ in ids]
            start=time.perf_counter()
            hs,ts,enc=batch(m,e,ids,key,ns,info['cap'])
            for k,s in enumerate(ids):
                f=path/f'{split}{j+k}.npz'
                np.savez(f,h=hs[5*k:5*k+5],tok=ts[5*k:5*k+5])
                info['rows'].append(dict(split=split,prompt=texts[j+k],ids=s,nonce=ns[k].hex(),
                    file=f.name,sha=L.file_sha(f),challenge_ms_amortized=enc))
            print(split,j+4,round(time.perf_counter()-start,2),flush=True)
    # Offline requester-only evaluation. Never include this scratch key in report.
    (path/'requester.key').write_bytes(key)
    (path/'meta.json').write_text(json.dumps(info))
if __name__=='__main__':main(Path(sys.argv[1]))
