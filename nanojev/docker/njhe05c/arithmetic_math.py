"""Independent full-slot reference for the arithmetic qualification."""
import numpy as np

SLOTS=32768; LANES=8; WIDTH=4096
# Each case is a terminal, separately compiled circuit. Cases with a changed
# encoding scale or represented magnitude are experimental, not admitted fixes.
CASES=('upstream_rotation','scalar','add','rotate_1','rotate_8','rotate_negative','rotate_128','inverse','reduce_16','rotate_low_level','rotate_high_scale','rotate_amplified','product_then_rotate','rotate_then_product','rotate_unrescaled_product','diagonal_direct','diagonal_bsgs','diagonal_rescaled','square','variance','variance_amplified','handoff','bootstrap_8','bootstrap_normalized')

def fixture(kind='dense'):
    rng=np.random.default_rng(503)
    if kind=='variance':
        a=rng.normal(size=(1024,LANES)); a*=np.sqrt(np.linspace(.0005,.0011,LANES)/np.mean(a*a,axis=0)); return np.pad(a,((0,WIDTH-1024),(0,0))).reshape(-1)
    if kind=='bootstrap': return np.tile(np.array([.0005,.001,.01,.1,.5,1.,-.001,-.5]),WIDTH)
    # Nonperiodic, signed, varying magnitude and different in every lane.
    return (rng.uniform(-1,1,(WIDTH,LANES))*np.array([.001,.01,.03,.1,.2,.5,.8,1.])).reshape(-1)

def reduce_reference(x,n):
    return sum(np.roll(x,-LANES*k) for k in range(n))

def diagonals():
    rng=np.random.default_rng(504)
    return {k:rng.uniform(-.125,.125,WIDTH) for k in (0,1,2,3,16,17,18,19)}

def reference(case):
    x=fixture('variance' if case.startswith('variance') else 'bootstrap' if case.startswith('bootstrap') else 'dense')
    if case=='scalar': y=x*.5
    elif case=='add': y=2*x
    elif case=='rotate_1': y=np.roll(x,-1)
    elif case in ('rotate_8','rotate_low_level','rotate_high_scale','rotate_amplified','handoff'): y=np.roll(x,-8)
    elif case=='rotate_negative': y=np.roll(x,8)
    elif case=='rotate_128': y=np.roll(x,-128)
    elif case=='inverse': y=x
    elif case=='reduce_16': y=reduce_reference(x,16)
    elif case in ('product_then_rotate','rotate_then_product','rotate_unrescaled_product'): y=np.roll(x*.375,-8)
    elif case.startswith('diagonal_'): y=sum(np.roll(x,-LANES*k)*np.repeat(w,LANES) for k,w in diagonals().items())
    elif case=='square': y=x*x
    elif case.startswith('variance'): y=np.tile(np.sum(x.reshape(WIDTH,LANES)**2,axis=0)/1024+1e-6,WIDTH)
    elif case.startswith('bootstrap'): y=x
    else: raise ValueError(case)
    return x,y

def compare(a,b,relative=.002,absolute=1e-7):
    a=np.asarray(a); b=np.asarray(b)
    if a.shape!=(SLOTS,) or b.shape!=a.shape or not np.isfinite(a).all() or not np.isfinite(b).all(): return dict(accepted=False,reason='SHAPE_OR_NONFINITE')
    a=a.reshape(WIDTH,LANES); b=b.reshape(WIDTH,LANES); rows=[]
    for k in range(LANES):
        e=a[:,k]-b[:,k]; rn=float(np.linalg.norm(b[:,k])); en=float(np.linalg.norm(e)); mx=float(np.max(np.abs(e))); refmax=float(np.max(np.abs(b[:,k])))
        rows.append(dict(lane=k,relative_l2=en/rn if rn else None,max_abs=mx,max_imag_abs=float(np.max(np.abs(a[:,k].imag))),reference_max_abs=refmax,accepted=bool(en<=relative*rn+absolute*np.sqrt(WIDTH) and mx<=.01*refmax+absolute)))
    return dict(accepted=all(r['accepted'] for r in rows),lanes=rows,worst_relative_l2=max((r['relative_l2'] for r in rows if r['relative_l2'] is not None),default=None),max_abs=max(r['max_abs'] for r in rows),thresholds=dict(relative_l2=relative,pointwise_relative_to_lane_max=.01,absolute=absolute))
