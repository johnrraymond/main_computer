"""Public scale ledger and admission contract; no Cerium dependency."""
import math
import numpy as np

CONTROL=('raw_rotation','fresh_matched_scale','fresh_tutorial_scale','fresh_tutorial_vregs')
REQUIRED=('lift_rotate_1','lift_rotate_8','lift_rotate_negative','lift_rotate_128','lift_low_level','lift_inverse','lift_reduce','lift_diagonal','lift_handoff','lift_variance','bootstrap_normalized')
Q_REQUIRED=tuple(c for c in REQUIRED if c not in ('lift_variance','bootstrap_normalized','lift_reduce'))
NORM_REQUIRED=tuple(c for c in REQUIRED if c not in ('lift_diagonal','lift_handoff'))
MODEL=('norm_lift_0','q_lift_0','norm_lift_1','q_lift_1')
CASES=CONTROL+REQUIRED+MODEL

def lifted_scale(base, prime):
    if not math.isfinite(base) or base<=0 or prime<=1: raise ValueError('SCALE_DOMAIN')
    return base*prime

def lowered_scale(scale,prime):
    if not math.isfinite(scale) or scale<=0 or prime<=1: raise ValueError('SCALE_DOMAIN')
    return scale/prime

def normalized_range(rr, gain=1024.):
    """Approximate rsqrt(gain * variance), not rsqrt(raw variance)."""
    out=dict(rr)
    for k in ('lo','hi','public_min','public_max'):
        if k in out: out[k]*=gain
    if not 0<out['lo']<out['hi']: raise ValueError('RANGE')
    return out

def admitted(r):
    return (r.get('status')=='PASS_NODE' and r.get('container_exit')==0
            and r.get('accuracy',{}).get('accepted') is True
            and r.get('total_nodes',0)>0 and r.get('completed_nodes')==r.get('total_nodes')
            and r.get('intermediate_decryptions')==0)

def gate(rows, required=REQUIRED):
    by={r['case']:r for r in rows}
    return all(admitted(by.get(c,{})) for c in required)

def model_admitted(rows,digest):
    by={r['case']:r for r in rows}
    return gate(rows) and bool(digest) and all(admitted(by.get(c,{})) and by[c].get('plan_sha256')==digest for c in MODEL)
