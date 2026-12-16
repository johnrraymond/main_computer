"""Native range collection on the pruned graph, not full model forwards.
One checkpoint load, one shared evaluation per required input group. No donor
recapture, vocabulary projection, game replay, or encrypted operation.
"""
from collections import Counter
import math
from tools import nanojev_he_qwen_compiler as ir
from docker.njhe07b2.decision_graph import require

def weights_for(reader,plan):
    base=reader.model.model; result={}
    for key,meta in plan['weights'].items():
        if key=='final_norm':w=base.norm.weight
        else:
            _,i,name=key.split('.');layer=base.layers[int(i)]
            group=layer if name in ('input_layernorm','post_attention_layernorm') else layer.mlp if name in ('gate_proj','up_proj','down_proj') else layer.self_attn
            w=getattr(group,name).weight
        require(list(w.shape)==meta['shape'] and ir.weight_digest(w.detach().float().cpu().numpy())==meta['sha256'],'WEIGHT_IDENTITY:'+key)
        result[key]=w
    return result

def run_graph(graph,plan,weights,embedding,delta,head,torch,observe=lambda k,x:None):
    """Batched exact reference with token-range liveness. Attention query
    blocks only touch keys through their last causal position. The triangular
    mask within each block is clear-only calibration, not an HE schedule.
    """
    n=graph['sequence_tokens'];h=plan['hidden'];d=plan['head_dim'];qh=plan['q_heads'];kh=plan['kv_heads']
    require(tuple(embedding.shape)==(n,h),'EMBEDDING_SHAPE')
    nodes=graph['nodes'];env={};uses=Counter(i for v in nodes for i in v['inputs']);uses.update(graph['outputs'].values())
    def positional(site,x,lo):
        if lo==0:
            observe(site+'.first',x[:1]);x=x[1:]
        if x.shape[0]:observe(site+'.rest',x)
    def norm(x,w,site,lo):
        v=x.float().square().mean(-1,keepdim=True)+plan['eps'];positional(site,v,lo);return x*torch.rsqrt(v)*w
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
        elif op=='linear':out=torch.nn.functional.linear(a[0],weights[node['weight']])
        elif op=='qk':out=rope(norm(a[0].reshape(hi-lo,node['heads'],d),weights[node['weight']],site+'.'+node['kind']+'norm',lo),lo,hi)
        elif op=='v_heads':out=a[0].reshape(hi-lo,kh,d)
        elif op=='add':out=a[0]+a[1]
        elif op=='silu_mul':positional(site,a[0],lo);out=torch.nn.functional.silu(a[0])*a[1]
        elif op=='attention':
            V=env[node['v']].repeat_interleave(qh//kh,1).transpose(0,1);parts=[]
            if lo==0:parts.append(V[:,0].reshape(1,qh*d))
            start=max(lo,1)
            if start<hi:
                Q=env[node['q']].transpose(0,1);K=env[node['k']].repeat_interleave(qh//kh,1).transpose(0,1);qstart=nodes[node['q']]['start']
                for s in range(start,hi,64):
                    e=min(s+64,hi);score=Q[:,s-qstart:e-qstart]@K[:,:e].transpose(-1,-2)/math.sqrt(d)
                    mask=torch.arange(e,device=score.device)[None,:]<=torch.arange(s,e,device=score.device)[:,None]
                    observe(site+'.scores',score[:,mask]);prob=score.masked_fill(~mask,float('-inf')).softmax(-1)
                    parts.append((prob@V[:,:e]).transpose(0,1).reshape(e-s,qh*d))
            out=torch.cat(parts,0)
        elif op=='selected_head':out=torch.nn.functional.linear(a[0],head[node['labels']])
        else:raise ValueError('UNKNOWN_NODE:'+op)
        require(out.shape[0]==hi-lo,'NODE_SHAPE');env[i]=out
        for j in node['inputs']:
            uses[j]-=1
            if not uses[j]:del env[j]
    return {a:env[j][0].detach().float().cpu().tolist() for a,j in graph['outputs'].items()}

class RangeCollector:
    def __init__(self,torch):self.torch=torch;self.values={}
    def __call__(self,key,x):
        # Keep min/max on device until the group ends, avoiding a GPU sync
        # per attention tile. No full activation capture or persistent tensors.
        a,b=self.torch.aminmax(x.detach());prev=self.values.get(key)
        self.values[key]=(a,b) if prev is None else (self.torch.minimum(a,prev[0]),self.torch.maximum(b,prev[1]))
    def result(self):
        result={k:[float(a),float(b)] for k,(a,b) in self.values.items()}
        require(all(math.isfinite(a) and math.isfinite(b) and a<=b for a,b in result.values()),'NATIVE_NONFINITE_RANGE');return result
