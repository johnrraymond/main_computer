"""Pure reference calculations for independent encrypted diagnostic circuits."""
import numpy as np
CASES=('arithmetic','bootstrap_64','bootstrap_8','bootstrap_1','norm_zero','norm_filled','q_one','q_16','q_128','q_128_second','q_128_compressed','q_handoff')

def filled_tokens(x):
    x=np.asarray(x,dtype=np.float64)
    if x.shape!=(4,1024): raise ValueError('FOUR_TOKENS_REQUIRED')
    return np.concatenate((x,x),axis=0)

def query_partial(x,w,offsets):
    """Independent direct-diagonal reference, not BSGS or encrypted lowering."""
    x=np.asarray(x,dtype=np.float64); w=np.asarray(w,dtype=np.float64)
    i=np.arange(1024); z=np.zeros((len(x),1024))
    for k in offsets:
        j=(i+k)%1024
        z+=x[:,j]*w[i,j]
    return z

def periodic_slots(x):
    x=np.asarray(x,dtype=np.float64)
    slots=np.zeros((1024,8)); slots[:,:len(x)]=x.T
    return np.tile(slots,(4,1)).reshape(-1)

def compare_slots(actual,reference,*,relative=.01,absolute=1e-7):
    """Report per-lane errors including padding, and imaginary leakage."""
    a=np.asarray(actual); b=np.asarray(reference,dtype=np.float64)
    if a.shape!=(32768,) or b.shape!=a.shape or not np.isfinite(a).all() or not np.isfinite(b).all():
        return dict(accepted=False,reason='SHAPE_OR_NONFINITE')
    a=a.reshape(-1,8); b=b.reshape(-1,8); rows=[]
    for i in range(8):
        e=a[:,i]-b[:,i]; ref=float(np.linalg.norm(b[:,i])); err=float(np.linalg.norm(e)); mx=float(np.max(np.abs(e)))
        # For active lanes require a relative vector bound and an absolute floor.
        # For zero lanes enforce a per-slot leakage bound.
        accepted=err<=relative*ref+absolute*np.sqrt(len(e)) and mx<=relative*float(np.max(np.abs(b[:,i])))+absolute
        rows.append(dict(lane=i,reference_max_abs=float(np.max(np.abs(b[:,i]))),max_abs=mx,relative_l2=err/ref if ref else None,max_imag_abs=float(np.max(np.abs(a[:,i].imag))),accepted=bool(accepted)))
    return dict(accepted=all(r['accepted'] for r in rows),lanes=rows,max_abs=max(r['max_abs'] for r in rows),worst_relative_l2=max((r['relative_l2'] for r in rows if r['relative_l2'] is not None),default=None))
