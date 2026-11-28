"""Standalone CPU mathematical pretest; no repository/model dependencies except torch."""
from __future__ import annotations
import argparse
import hashlib
import json
import math
from pathlib import Path
import torch
from torch.func import jvp, vjp, jacrev

DT = torch.float64
SEED = 1282026


def norm(x):
    return float(torch.linalg.vector_norm(x))


def cg(op, b, maxiter=200, rtol=1e-10):
    x = torch.zeros_like(b); r = b.clone(); p = r.clone(); rr = torch.dot(r,r)
    threshold = max(1e-13, norm(b)*rtol)
    iterations = 0
    for i in range(maxiter):
        if norm(r) <= threshold: break
        ap = op(p); pap = torch.dot(p,ap)
        if not torch.isfinite(pap) or pap <= 0: raise RuntimeError('nonpositive CG curvature')
        alpha = rr/pap; x = x+alpha*p; r = r-alpha*ap
        new_rr = torch.dot(r,r); p = r+(new_rr/rr)*p; rr = new_rr; iterations = i+1
    actual = norm(op(x)-b)
    return x, {'iterations':iterations,'linear_residual':actual,'converged':actual<=threshold*5}


def inverse(f, w, r, damping=1e-5, dense_fixture=False):
    # Only the 111-parameter fixture may use this explicit Jacobian.
    if dense_fixture:
        J=jacrev(f)(w)
        u=torch.linalg.solve(J@J.T+damping*torch.eye(J.shape[0],dtype=w.dtype),r)
        d=J.T@u
        return d,{"backend":"dense_fixture_oracle","linear_residual":norm((J@J.T+damping*torch.eye(J.shape[0],dtype=w.dtype))@u-r),"predicted_residual":norm(r-J@d),"displacement":norm(d),"active_weights":int(torch.count_nonzero(d)),"parameters":w.numel()}
    _, pull = vjp(f,w)
    def jt(v): return pull(v)[0]
    def j(v): return jvp(f,(w,),(v,))[1]
    u, receipt = cg(lambda v:j(jt(v))+damping*v,r)
    d = jt(u)
    receipt.update(backend='matrix_free_cg',predicted_residual=norm(r-j(d)), displacement=norm(d),
                   active_weights=int(torch.count_nonzero(d)), parameters=w.numel())
    return d, receipt


def digest(x):
    return hashlib.sha256(x.detach().cpu().contiguous().numpy().tobytes()).hexdigest()


class Toy:
    # two hidden layers, one output. Every tensor packed into one differentiable vector.
    shapes = ((3,8),(8,),(8,7),(7,),(7,2),(2,))
    def __init__(self):
        g=torch.Generator().manual_seed(SEED)
        self.w0=torch.cat([torch.randn(s,generator=g,dtype=DT).flatten()*.4 for s in self.shapes])
        self.xa=torch.randn(3,3,generator=g,dtype=DT)*.7
        self.xp=torch.randn(5,3,generator=g,dtype=DT)*.7
        self.xpole=torch.randn(7,3,generator=g,dtype=DT)*.7
        self.xhold=torch.randn(20,3,generator=g,dtype=DT)*.7
        # Paired acquisition probes nearby, not used for fitting or selection.
        self.xa_hold=self.xa+.025*torch.randn(self.xa.shape,generator=g,dtype=DT)
        self.shift=torch.tensor([[.12,-.08],[-.10,.08],[.08,.10]],dtype=DT)
    def unpack(self,w):
        return [p.reshape(s) for p,s in zip(torch.split(w,[math.prod(s) for s in self.shapes]),self.shapes)]
    def forward(self,w,x):
        a,b,c,d,e,f=self.unpack(w)
        h1=torch.tanh(x@a+b); h2=torch.tanh(h1@c+d); y=h2@e+f
        return y,(h1,h2,y)
    def blocks(self,w,mode):
        out={'acquisition':self.forward(w,self.xa)[0].flatten(),
             'preservation':self.forward(w,self.xp)[0].flatten()}
        hs=self.forward(w,self.xpole)[1]
        if mode in ('moments','both'):
            for i,h in enumerate(hs):
                out[f'pole_mean_{i}']=h.mean(0)
                out[f'pole_second_{i}']=(h*h).mean(0)
        if mode in ('gram','both'):
            for i,h in enumerate(hs):
                # Fixed sample coordinates, full-width Gram, invariant to hidden channel permutation.
                out[f'pole_gram_{i}']=(h@h.T/h.shape[-1]).flatten()
        return out
    def target(self,mode):
        t=self.blocks(self.w0,mode); t['acquisition']=t['acquisition']+self.shift.flatten()
        return t
    def metric(self,mode):
        t=self.target(mode); keys=list(t)
        # Block RMS weighting; total pole weight fixed regardless of number of blocks.
        npole=max(1,len(keys)-2)
        scales={k:1/math.sqrt(t[k].numel()*(npole if k.startswith('pole_') else 1)) for k in keys}
        def pack(b): return torch.cat([b[k].flatten()*scales[k] for k in keys])
        return lambda w:pack(self.blocks(w,mode)),pack(t)
    def score(self,w):
        b=self.blocks(w,'both'); t=self.target('both')
        a=self.forward(w,self.xa_hold)[0]-self.forward(self.w0,self.xa_hold)[0]-self.shift
        p=self.forward(w,self.xhold)[0]-self.forward(self.w0,self.xhold)[0]
        return {'acquisition_max':float((b['acquisition']-t['acquisition']).abs().max()),
                'preservation_max':float((b['preservation']-t['preservation']).abs().max()),
                'moment_pole_max':max(float((b[k]-t[k]).abs().max()) for k in b if k.startswith(('pole_mean','pole_second'))),
                'gram_pole_max':max(float((b[k]-t[k]).abs().max()) for k in b if k.startswith('pole_gram')),
                'heldout_preservation_max':float(p.abs().max()),'heldout_preservation_rms':norm(p)/math.sqrt(p.numel()),
                'heldout_acquisition_max':float(a.abs().max()),'heldout_acquisition_rms':norm(a)/math.sqrt(a.numel()),
                'weight_displacement':norm(w-self.w0),'changed_weights':int(torch.count_nonzero(w-self.w0))}


def run_arm(toy, mode, method, steps, damping=1e-5, backend="dense-fixture"):
    f,t=toy.metric(mode); w=toy.w0.clone(); history=[]
    for k in range(steps):
        r=t-f(w); before=norm(r)
        if before<1e-8: break
        if method=='gradient':
            _,pull=vjp(f,w); d=pull(r)[0]; d=d*(torch.dot(r,jvp(f,(w,),(d,))[1])/(torch.dot(jvp(f,(w,),(d,))[1],jvp(f,(w,),(d,))[1])+damping*torch.dot(d,d)))
            receipt={'active_weights':int(torch.count_nonzero(d)),'parameters':w.numel()}
        else:
            d,receipt=inverse(f,w,r,damping,dense_fixture=backend=="dense-fixture")
        if norm(d)>0.75: d=d*(.75/norm(d))
        # Directional finite differences, at the SAME base state, independent from tested step lengths.
        h=.025; center=f(w); jd=jvp(f,(w,),(d,))[1]
        curve=(f(w+h*d)+f(w-h*d)-2*center)/(h*h)
        candidates=[('linear',d)]
        if method=='quadratic':
            # Approximate second-order cancellation, not a full Hessian/Newton solve.
            q,_=inverse(f,w,r-.5*curve,damping,dense_fixture=backend=="dense-fixture")
            if norm(q)>.75:q=q*(.75/norm(q))
            candidates.append(('quadratic_compensated',q))
        # fixed identical line search radii per direction; all evaluations recorded, only fit selects.
        trials=[]; best=None
        for kind,vec in candidates:
            jvec=jvp(f,(w,),(vec,))[1]
            cv=(f(w+h*vec)+f(w-h*vec)-2*center)/(h*h)
            for alpha in (1.,.5,.25,.125):
                new=w+alpha*vec; actual=f(new)-center
                pred1=alpha*jvec; pred2=pred1+.5*alpha*alpha*cv
                after=norm(t-f(new))
                row={'kind':kind,'alpha':alpha,'residual_norm':after,'contraction':after/before,
                     'linear_prediction_error':norm(actual-pred1),'quadratic_prediction_error':norm(actual-pred2),
                     'displacement':norm(new-w),'changed_weights':int(torch.count_nonzero(new-w))}
                trials.append(row)
                if after<before-1e-12 and (best is None or after<best[0]): best=(after,new,row)
        history.append({'iteration':k+1,'before':before,'solve':receipt,'trials':trials,'accepted':None if best is None else best[2]})
        if best is None: break
        w=best[1]
    return {'mode':mode,'method':method,'backend':backend,'initial_residual':norm(t-f(toy.w0)), 'final_residual':norm(t-f(w)),
            'score':toy.score(w),'state_sha256':digest(w),'history':history},w


def tests():
    g=torch.Generator().manual_seed(SEED+1)
    J=torch.randn(7,19,generator=g,dtype=DT); w=torch.randn(19,generator=g,dtype=DT)
    r=torch.randn(7,generator=g,dtype=DT); lam=1e-3
    d,rec=inverse(lambda x:J@x,w,r,lam)
    exact=torch.linalg.solve(J.T@J+lam*torch.eye(19,dtype=DT),J.T@r)
    assert rec['converged'] and norm(d-exact)<1e-8 and rec['active_weights']==19
    # Rank-deficient/incompatible residual: report the remaining error instead of pretending success.
    j=torch.tensor([[1.,0.],[1.,0.]],dtype=DT); rr=torch.tensor([1.,-1.],dtype=DT)
    dd,_=inverse(lambda x:j@x,torch.zeros(2,dtype=DT),rr,lam)
    assert norm(dd)<1e-10 and norm(rr-j@dd)>1.
    # Matrix-free J and J^T agree with independent dense Jacobian and central difference.
    toy=Toy(); f,_=toy.metric('moments'); w=toy.w0
    d=torch.randn(w.shape,generator=g,dtype=DT); d=d/torch.linalg.vector_norm(d)
    dense=jacrev(f)(w); jv=jvp(f,(w,),(d,))[1]; v=torch.randn(jv.shape,generator=g,dtype=DT)
    _,pb=vjp(f,w); jt=pb(v)[0]
    assert norm(jv-dense@d)<1e-10 and norm(jt-dense.T@v)<1e-10
    assert abs(float(torch.dot(jv,v)-torch.dot(d,jt)))<1e-10
    eps=1e-5; assert norm((f(w+eps*d)-f(w-eps*d))/(2*eps)-jv)<1e-9
    r=toy.metric('moments')[1]-f(w)
    dm,rec=inverse(f,w,r,1e-3)
    do,_=inverse(f,w,r,1e-3,dense_fixture=True)
    assert rec['converged'] and norm(dm-do)<1e-7
    # Permutation leaves function and Gram poles unchanged, not raw moments.
    a,b,c,e,f2,g2=toy.unpack(w); perm=torch.arange(7,-1,-1)
    wp=torch.cat([q.flatten() for q in (a[:,perm],b[perm],c[perm],e,f2,g2)])
    assert norm(toy.forward(w,toy.xhold)[0]-toy.forward(wp,toy.xhold)[0])<1e-12
    x=toy.blocks(w,'both'); y=toy.blocks(wp,'both')
    assert max(norm(x[k]-y[k]) for k in x if 'gram' in k)<1e-12
    assert norm(x['pole_mean_0']-y['pole_mean_0'])>1e-3
    # Known second-order oracle, signs checked independently.
    z=torch.tensor([.2,.3],dtype=DT); v=torch.tensor([.1,-.2],dtype=DT)
    q=lambda z:torch.stack((z[0]**2+3*z[1]**2,z[0]*z[1]))
    h=.01; lin=jvp(q,(z,),(v,))[1]; cur=(q(z+h*v)+q(z-h*v)-2*q(z))/(h*h)
    actual=q(z+v)-q(z); assert norm(actual-lin-.5*cur)<1e-10 and norm(actual-lin)>1e-3
    return {'dense_inverse_oracle':True,'all_weight_coordinates':True,'rank_deficient_residual':True,'jvp_vjp_dense_and_adjoint':True,'central_difference':True,'pole_permutation_control':True,'quadratic_oracle':True,'nonlinear_matrix_free_matches_dense':True}


def main():
    p=argparse.ArgumentParser(); p.add_argument('command',choices=['selftest','run']); p.add_argument('--steps',type=int,default=24); p.add_argument('--backend',choices=['dense-fixture','matrix-free'],default='dense-fixture'); p.add_argument('--output',type=Path,default=Path('../runtime/reports/gamer-v1/g1-g2-inverse-rewrite-pretest-0128')); a=p.parse_args()
    torch.set_num_threads(1); check=tests(); print('G12_0128_PRETEST_SELFTEST '+json.dumps(check,sort_keys=True),flush=True)
    if a.command=='selftest':return
    if a.steps<1: p.error('--steps must be positive')
    toy=Toy(); original=digest(toy.w0); results={}
    for name,mode,method,steps in [('gradient_output','none','gradient',a.steps),('inverse_one_shot','none','inverse',1),('inverse_residual_output','none','inverse',a.steps),('inverse_moments','moments','inverse',a.steps),('inverse_gram','gram','inverse',a.steps),('inverse_both','both','inverse',a.steps),('quadratic_both','both','quadratic',a.steps)]:
        result,w=run_arm(toy,mode,method,steps,backend=a.backend); results[name]=result
        print('G12_0128_PRETEST_ARM '+json.dumps({'arm':name,'residual':result['final_residual'],**result['score']},sort_keys=True),flush=True)
    assert original==digest(toy.w0)
    # These gates certify the numerical pretest only; holdout is never consulted in selection.
    b=results['inverse_residual_output']; c=results['inverse_moments']; gates={'reference_immutable':True,
      'nonlinear_output_reconstruction':max(b['score']['acquisition_max'],b['score']['preservation_max'])<1e-4,
      'joint_moment_reconstruction':max(c['score']['acquisition_max'],c['score']['preservation_max'],c['score']['moment_pole_max'])<1e-3,
      'all_coordinates_joint_changed':c['score']['changed_weights']==toy.w0.numel(),
      'accepted_residual_contracts':all(h['accepted'] is None or h['accepted']['contraction']<1 for r in results.values() for h in r['history'])}
    out={'status':'PASS_NUMERICAL_PRETEST' if all(gates.values()) else 'FAIL_NUMERICAL_PRETEST','seed':SEED,'dtype':str(DT),'backend':a.backend,'parameters':toy.w0.numel(),'reference_sha256':original,'selftests':check,'gates':gates,'arms':results,'holdout_note':'Diagnostic only; no claim of preservation beyond probes. Nearby acquisition targets are assumptions. No live Qwen or certification. Curvature arm has extra evaluations. Default nonlinear arms use an explicit tiny Jacobian oracle for speed; matrix-free inverse is independently tested against it and optional for the full run.','production_modified':False}
    a.output.mkdir(parents=True,exist_ok=True); path=a.output/'result.json'; path.write_text(json.dumps(out,indent=2,allow_nan=False),encoding='utf-8')
    print('G12_0128_PRETEST_RESULT '+json.dumps({'status':out['status'],'gates':gates,'report':str(path)},sort_keys=True),flush=True)
    if not all(gates.values()): raise SystemExit(1)

if __name__=='__main__':main()
