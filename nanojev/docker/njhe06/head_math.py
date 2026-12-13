"""SC26A vocabulary-row projection, exact SIMD layout and terminal checks."""
import hashlib
import json
import numpy as np

HIDDEN=1024
LANES=8
SLOTS=32768
LEVEL=12
# Six calls: both option orders, each of the three native signed arms.
ARMS=(0,1,-1)
LANE_MAP=(0,1,2,3,4,5,0,1)


def digest_file(p):
    h=hashlib.sha256()
    with open(p,'rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def source_digest(p):
    from pathlib import Path
    return hashlib.sha256(Path(p).read_bytes().replace(b'\r\n',b'\n')).hexdigest()


def pack(x):
    x=np.asarray(x,dtype=np.float64)
    if x.shape!=(6,HIDDEN) or not np.isfinite(x).all(): raise ValueError('HEAD_INPUT_SHAPE')
    return np.tile(x[list(LANE_MAP)].T,(4,1)).reshape(SLOTS)


def references(x,w):
    x=np.asarray(x,dtype=np.float64); w=np.asarray(w,dtype=np.float64)
    if x.shape!=(6,HIDDEN) or w.shape!=(6,2,HIDDEN) or not np.isfinite(x).all() or not np.isfinite(w).all():raise ValueError('HEAD_REFERENCE_SHAPE')
    return np.einsum('ri,rji->rj',x,w)


def symbolic(x,w):
    a=pack(x); out=[]
    for j in range(2):
        p=a*pack(w[:,j]);
        for i in range(10):p=p+np.roll(p,-LANES*(1<<i))
        out.append(p)
    return np.stack(out)


def terminal(z,ref):
    z=np.asarray(z); ref=np.asarray(ref,dtype=np.float64)
    if z.shape!=(2,SLOTS) or ref.shape!=(6,2) or not np.isfinite(z).all() or not np.isfinite(ref).all():raise ValueError('HEAD_TERMINAL_SHAPE')
    target=np.tile(ref[list(LANE_MAP)].T[:,None,:],(1,SLOTS//LANES,1))
    err=np.abs(z.reshape(2,-1,LANES)-target)
    # Absolute bound is required for meaningful A/B differences, even when
    # common logit offsets are large. Do not accept relative L2 alone.
    actual=z.real.reshape(2,-1,LANES)[:,0,:6].T
    margin=actual[:,0]-actual[:,1]; expected=ref[:,0]-ref[:,1]
    stable=np.abs(expected)>0.002
    agree=(np.sign(margin)==np.sign(expected))
    # All slots, including duplicate lanes and imaginary error, are tested.
    ok=bool(err.max()<=0.001 and np.max(np.abs(margin-expected))<=0.002 and agree[stable].all())
    return dict(accepted=ok,max_complex_slot_error=float(err.max()),max_logit_error=float(np.abs(actual-ref).max()),max_margin_error=float(np.abs(margin-expected).max()),stable_sign_agreements=int(agree[stable].sum()),stable_sign_count=int(stable.sum()),near_tie_count=int((~stable).sum()),logits=actual.tolist(),reference_logits=ref.tolist(),margin=margin.tolist(),reference_margin=expected.tolist())


def acceptable(r,manifest_hash,fixture_hash):
    return (r.get('status')=='PASS_NODE' and r.get('container_exit')==0 and r.get('completed_nodes')==r.get('total_nodes')==1 and r.get('bootstrap_calls')==0 and r.get('intermediate_decryptions')==0 and r.get('manifest_sha256')==manifest_hash and r.get('fixture_sha256')==fixture_hash and r.get('accuracy',{}).get('accepted') is True)
