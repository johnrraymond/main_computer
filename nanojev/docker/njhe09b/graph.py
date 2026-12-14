"""Adapted from NJHE07B3 native_ranges.run_graph; selected-output only."""
from collections import Counter
import math
from tools import nanojev_he_qwen_compiler as ir
from docker.njhe07b2.decision_graph import require

def run_graph(graph,plan,weights,embedding,delta,head,torch,policy):
    """Shared causal reference; candidate arithmetic is supplied by Policy."""
    n=graph['sequence_tokens'];h=plan['hidden'];d=plan['head_dim'];qh=plan['q_heads'];kh=plan['kv_heads']
    require(tuple(embedding.shape)==(n,h),'EMBEDDING_SHAPE')
    nodes=graph['nodes'];env={};uses=Counter(i for v in nodes for i in v['inputs']);uses.update(graph['outputs'].values())
    def norm(x,w,site,lo):
        if policy.kind in ('M7','M8'):
            # Constants are public; do not calculate an unused encrypted variance.
            v=torch.ones_like(x[..., :1])
        else:v=x.float().square().mean(-1,keepdim=True)+plan['eps']
        return x*policy.nonlinear(site,v,'rsqrt',lo)*w
    def rope(x,lo,hi):
        pos=torch.arange(lo,hi,device=x.device,dtype=torch.float32);inv=1/(plan['theta']**(torch.arange(0,d,2,device=x.device,dtype=torch.float32)/d));ang=pos[:,None]*inv[None,:];ang=torch.cat((ang,ang),-1)[:,None,:]
        return x*ang.cos()+torch.cat((-x[...,d//2:],x[...,:d//2]),-1)*ang.sin()
    for node in nodes:
        i=node['id'];op=node['op'];lo,hi=node['start'],node['stop'];site=node['site'];a=[env[j] for j in node['inputs']]
        if op=='embedding':out=embedding
        elif op=='slice':start=nodes[node['inputs'][0]]['start'];out=a[0][lo-start:hi-start]
        elif op=='join':out=torch.cat(a,0)
        elif op=='shift':out=a[0]+node['level']*delta
        elif op=='rms':out=norm(a[0],weights[node['weight']],site,lo)
        elif op=='linear':out=policy.linear(site,a[0],weights[node['weight']],node['weight'])
        elif op=='qk':out=rope(norm(a[0].reshape(hi-lo,node['heads'],d),weights[node['weight']],site+'.'+node['kind']+'norm',lo),lo,hi)
        elif op=='v_heads':out=a[0].reshape(hi-lo,kh,d)
        elif op=='add':out=a[0]+a[1]
        elif op=='silu_mul':out=policy.nonlinear(site,a[0],'silu',lo)*a[1]
        elif op=='attention':
            V=env[node['v']].repeat_interleave(qh//kh,1).transpose(0,1);parts=[]
            if lo==0:parts.append(V[:,0].reshape(1,qh*d))
            start=max(lo,1)
            if start<hi:
                Q=env[node['q']].transpose(0,1);K=env[node['k']].repeat_interleave(qh//kh,1).transpose(0,1);qstart=nodes[node['q']]['start']
                for s in range(start,hi,64):
                    e=min(s+64,hi);score=Q[:,s-qstart:e-qstart]@K[:,:e].transpose(-1,-2)/math.sqrt(d)
                    mask=torch.arange(e,device=score.device)[None,:]<=torch.arange(s,e,device=score.device)[:,None]
                    prob=policy.attention(site,score,mask)
                    parts.append((prob@V[:,:e]).transpose(0,1).reshape(e-s,qh*d))
            out=torch.cat(parts,0)
        elif op=='selected_head':out=policy.linear(site,a[0],head[node['labels']],('head',tuple(node['labels'])))
        else:raise ValueError('UNKNOWN_NODE:'+op)
        require(out.shape[0]==hi-lo,'NODE_SHAPE');env[i]=out
        for j in node['inputs']:
            uses[j]-=1
            if not uses[j]:del env[j]
    return {a:env[j][0].detach().float().cpu().tolist() for a,j in graph['outputs'].items()}

