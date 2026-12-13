"""Optional native Triton vocabulary reduction; imported only for that cell."""
import triton
import triton.language as tl

@triton.jit
def _partial(Z, Max, Sum, V:tl.constexpr, B:tl.constexpr, N:tl.constexpr):
    row=tl.program_id(0);block=tl.program_id(1);i=block*B+tl.arange(0,B)
    z=tl.load(Z+row*V+i,i<V,other=-float('inf')).to(tl.float32)
    m=tl.max(z,0);s=tl.sum(tl.exp(z-m),0)
    tl.store(Max+row*N+block,m);tl.store(Sum+row*N+block,s)

@triton.jit
def _finish(Z, Labels, Max, Sum, Out, V:tl.constexpr, N:tl.constexpr, B:tl.constexpr):
    row=tl.program_id(0);i=tl.arange(0,B)
    m=tl.load(Max+row*N+i,i<N,other=-float('inf'));s=tl.load(Sum+row*N+i,i<N,other=0.)
    mx=tl.max(m,0);den=tl.sum(s*tl.exp(m-mx),0)
    a=tl.load(Z+row*V+tl.load(Labels+row*2)).to(tl.float32);b=tl.load(Z+row*V+tl.load(Labels+row*2+1)).to(tl.float32)
    tl.store(Out+row*3,a);tl.store(Out+row*3+1,b);tl.store(Out+row*3+2,(tl.exp(a-mx)+tl.exp(b-mx))/den)

def readout(z,labels):
    import torch
    z=z.contiguous();labels=labels.contiguous();rows,v=z.shape;block=1024;n=triton.cdiv(v,block)
    m=torch.empty((rows,n),device=z.device,dtype=torch.float32);s=torch.empty_like(m);out=torch.empty((rows,3),device=z.device,dtype=torch.float32)
    _partial[(rows,n)](z,m,s,v,block,n);_finish[(rows,)](z,labels,m,s,out,v,n,triton.next_power_of_2(n));return out.cpu().tolist()
