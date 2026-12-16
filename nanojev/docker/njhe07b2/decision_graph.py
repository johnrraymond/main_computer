"""Causal selected-output graph over the retained Qwen IR.

Nodes are token ranges, not ciphertexts. This preserves sharing without
materializing a quadratic attention-edge list. The interpreter consumes the
existing IR algebra; a corrected HE adapter still has to implement that algebra
for the fixed long-prompt polynomial/packing policy.
"""
from collections import Counter
from tools import nanojev_he_qwen_compiler as ir


def require(ok, message):
    if not ok:
        raise ValueError(message)


def topology(plan):
    """Bind to the existing compiler's 13 operations per decoder layer."""
    require(plan['schema']==ir.SCHEMA and plan['model_type']=='qwen3','IR_SCHEMA')
    kinds=('rms','linear','linear','linear','attention','linear','add','rms','linear','linear','silu_mul','linear','add')
    names=('pre_attn','q','k','v','attn','o','residual1','pre_mlp','gate','up','gated','down','residual2')
    blocks=[]; previous='embedding'
    for i in range(plan['layers']):
        ns=plan['nodes'][13*i:13*i+13]; p=f'layers.{i}.'
        ins=[(previous,),('pre_attn',),('pre_attn',),('pre_attn',),('q','k','v'),('attn',),(previous,'o'),('residual1',),('pre_mlp',),('pre_mlp',),('gate','up'),('gated',),('residual1','down')]
        for j,(node,name,kind) in enumerate(zip(ns,names,kinds)):
            expected=[v if v==previous else p+v for v in ins[j]]
            require(node['out']==p+name and node['op']==kind and node['inputs']==expected,'IR_TOPOLOGY:'+p+name)
        require(len(ns)==13,'IR_LAYER_LENGTH')
        blocks.append(dict(zip(names,ns))); previous=p+'residual2'
    final=plan['nodes'][-1]
    require(len(plan['nodes'])==13*plan['layers']+1 and final['op']=='rms' and final['out']==plan['output']=='output' and final['inputs']==[previous],'IR_FINAL_NORM')
    return blocks,final


def build(plan,n,levels,labels,intervention=13):
    require(type(n) is int and n>0 and 0<=intervention<plan['layers']-1,'GRAPH_SHAPE')
    require(bool(levels) and len(set(levels))==len(levels) and set(levels)<= {-1,0,1},'ARM_LEVELS')
    require(len(labels)==2 and len(set(labels))==2 and all(type(v) is int and v>=0 for v in labels),'LABELS')
    blocks,final=topology(plan); nodes=[]; count=Counter()
    def emit(op,ins,lo,hi,site=None,**attrs):
        require(0<=lo<hi<=n,'TOKEN_RANGE')
        i=len(nodes); nodes.append(dict(id=i,op=op,inputs=ins,start=lo,stop=hi,site=site,**attrs));return i
    def bounds(x):return nodes[x]['start'],nodes[x]['stop']
    def slice_(x,lo,hi):return x if bounds(x)==(lo,hi) else emit('slice',[x],lo,hi)
    def join(a,b):
        if a is None:return b
        lo,mid=bounds(a); end,hi=bounds(b);require(mid==end,'JOIN_RANGE');return emit('join',[a,b],lo,hi)
    def unary(op,x,s,**kw):return emit(op,[x],*bounds(x),s['out'],**kw)
    def rms(x,s):return unary('rms',x,s,weight=s['weight'],width=s['width'])
    def linear(x,s):return unary('linear',x,s,weight=s['weight'])
    def kv(norm,b):
        v=unary('v_heads',linear(norm,b['v']),b['attn'])
        k=unary('qk',linear(norm,b['k']),b['attn'],weight=b['attn']['knorm'],heads=plan['kv_heads'],kind='k') if n>1 else None
        return k,v
    def body(x,norm,k,v,b):
        lo,hi=bounds(x); a=b['attn']; q=None
        if hi>1:
            q=unary('qk',linear(slice_(norm,max(lo,1),hi),b['q']),a,weight=a['qnorm'],heads=plan['q_heads'],kind='q')
        # The only first-token context is V[0]; no first-token Q, score or softmax.
        z=emit('attention',[z for z in (q,k,v) if z is not None],lo,hi,a['out'],q=q,k=k,v=v,steps=a['softmax_steps'])
        o=linear(z,b['o']); y=emit('add',[x,o],lo,hi,b['residual1']['out'])
        p=rms(y,b['pre_mlp']); g=linear(p,b['gate']); u=linear(p,b['up'])
        m=emit('silu_mul',[g,u],lo,hi,b['gated']['out']); down=linear(m,b['down'])
        return emit('add',[y,down],lo,hi,b['residual2']['out'])
    x=emit('embedding',[],0,n)
    # One identical full prompt pass before the last-token intervention.
    for i,b in enumerate(blocks[:intervention+1]):
        norm=rms(x,b['pre_attn']); k,v=kv(norm,b);x=body(x,norm,k,v,b)
    prefix=slice_(x,0,n-1) if n>1 else None; last=slice_(x,n-1,n)
    arms={a:emit('shift',[last],n-1,n,level=a) if a else last for a in levels}
    for i in range(intervention+1,len(blocks)):
        b=blocks[i]; pk=pv=None
        if prefix is not None:
            pn=rms(prefix,b['pre_attn']);pk,pv=kv(pn,b)
            # Final prefix residual outputs have no path to the selected logits.
            prefix=body(prefix,pn,pk,pv,b) if i<len(blocks)-1 else None
        for a,x in arms.items():
            norm=rms(x,b['pre_attn']); k,v=kv(norm,b)
            arms[a]=body(x,norm,join(pk,k) if k is not None else None,join(pv,v),b)
    outputs={str(a):emit('selected_head',[rms(x,final)],n-1,n,'selected_logits',labels=list(labels)) for a,x in arms.items()}
    # A real backwards liveness pass removes every unreferenced node.
    live=set(outputs.values()); stack=list(live)
    while stack:
        for dep in nodes[stack.pop()]['inputs']:
            if dep not in live:live.add(dep);stack.append(dep)
    mapping={old:new for new,old in enumerate(sorted(live))}; result=[]
    for old in sorted(live):
        node=dict(nodes[old]);node['id']=mapping[old];node['inputs']=[mapping[i] for i in node['inputs']]
        if node['op']=='attention':
            for key in ('q','k','v'):
                if node[key] is not None:node[key]=mapping[node[key]]
        result.append(node)
        size=node['stop']-node['start']; op=node['op'];count[op+'_tokens']+=size
        if op=='linear':count[node['site'].split('.')[-1]+'_projection_tokens']+=size
        if op=='attention':
            count['nontrivial_attention_query_tokens']+=max(0,node['stop']-max(node['start'],1))
            count['causal_score_pairs_per_query_head']+=sum(t+1 for t in range(max(node['start'],1),node['stop']))
    return dict(schema='nanojev.he07b2.causal_selected_graph.v1',sequence_tokens=n,levels=list(levels),labelTokenIDs=list(labels),intervention_layer=intervention,nodes=result,outputs={a:mapping[x] for a,x in outputs.items()},work=dict(count))


def execute(graph,plan,weights,embedding,delta,B,project,progress=lambda node:None):
    """Execute the pruned graph with the existing IR's scalar/vector algebra.

    project(x, labels) supplies the selected two-row projection (NJHE06A
    adapter or clear oracle). No full-vocabulary matrix is requested. The
    caller supplies embeddings and public intervention delta; no decryption,
    re-encryption, secret-dependent routing or refresh is performed here.
    """
    require(len(embedding)==graph['sequence_tokens']==plan['sequence_tokens'],'EXECUTION_SEQUENCE_MISMATCH')
    require(delta is not None or not any(graph['levels']),'MISSING_DONOR_DIRECTION')
    h,d,qh,kh=plan['hidden'],plan['head_dim'],plan['q_heads'],plan['kv_heads']
    def norm(x,w,width,key):
        s=B.shift(B.scale(B.dot(x,x,width),1/width),plan['eps'])
        return B.mul(B.mul(x,ir.refined_rsqrt(s,B,key)),B.vector(w))
    env={}; nodes=graph['nodes']; uses=Counter(i for node in nodes for i in node['inputs']);uses.update(graph['outputs'].values())
    for node in nodes:
        i=node['id'];op=node['op'];lo,hi=node['start'],node['stop'];site=node['site'];args=[env[x] for x in node['inputs']]
        progress(node)
        if op=='embedding':out=list(embedding)
        elif op=='slice':
            start=nodes[node['inputs'][0]]['start'];out=args[0][lo-start:hi-start]
        elif op=='join':out=args[0]+args[1]
        elif op=='shift':out=[B.shift(args[0][0],node['level']*delta)]
        elif op=='rms':out=[norm(x,weights[node['weight']],node['width'],site+f'.token{t}') for t,x in zip(range(lo,hi),args[0])]
        elif op=='linear':out=[B.linear(x,weights[node['weight']]) for x in args[0]]
        elif op=='qk':
            out=[[B.rope(norm(B.split(x,j*d,d),weights[node['weight']],d,site+f'.{node["kind"]}norm.head{j}'),t,plan['theta'],d) for j in range(node['heads'])] for t,x in zip(range(lo,hi),args[0])]
        elif op=='v_heads':out=[[B.split(x,j*d,d) for j in range(kh)] for x in args[0]]
        elif op=='add':out=[B.add(x,y) for x,y in zip(*args)]
        elif op=='silu_mul':out=[B.mul(ir.lowered_silu(x,B,site),y) for x,y in zip(*args)]
        elif op=='attention':
            V=env[node['v']];out=[]
            require(nodes[node['v']]['start']==0 and len(V)>=hi,'CAUSAL_VALUE_COVERAGE')
            Q=env[node['q']] if node['q'] is not None else None;K=env[node['k']] if node['k'] is not None else None
            for t in range(lo,hi):
                heads=[]
                for j in range(qh):
                    group=j//(qh//kh)
                    if t==0:heads.append(V[0][group]);continue
                    q=Q[t-nodes[node['q']]['start']][j]
                    scores=[B.scale(B.dot(q,K[s][group],d),1/d**.5) for s in range(t+1)]
                    p=ir.stable_softmax(scores,B,site+f'.token{t}.head{j}',node['steps'])
                    terms=[B.mul(e,V[s][group]) for s,e in enumerate(p)];z=terms[0]
                    for e in terms[1:]:z=B.add(z,e)
                    heads.append(z)
                out.append(B.join(heads,d))
        elif op=='selected_head':out=[project(args[0][0],node['labels'])]
        else:raise ValueError('UNKNOWN_NODE:'+op)
        require(len(out)==hi-lo,'NODE_OUTPUT_RANGE:'+op);env[i]=out
        for dep in node['inputs']:
            uses[dep]-=1
            if not uses[dep]:del env[dep]
    return {a:env[i][0] for a,i in graph['outputs'].items()}


def audit_fixed_lowering(graph,plan,audit,weights,delta,project):
    """Feed a fixed arithmetic adapter into NJHE07B's no-bootstrap ledger.

    The caller is responsible for supplying the exact fixed polynomial and
    packing policy, including its scale/rescale and selected-head operations.
    Never use a four-token plan with a long-prompt graph. A result is the
    adapter's deterministic level requirement, not a security certificate.
    No default adapter is chosen: the legacy one is only a reference.
    """
    from docker.njhe07b.depth import Value,Audit
    require(isinstance(audit,Audit),'FIXED_DEPTH_ADAPTER_REQUIRED')
    require(graph['sequence_tokens']==plan['sequence_tokens'],'FIXED_LOWERING_SEQUENCE_MISMATCH')
    require(audit.required==3 and not audit.stages,'FRESH_DEPTH_LEDGER_REQUIRED')
    def progress(node):audit.stage=f"{node['id']}:{node['site'] or node['op']}:{node['start']}-{node['stop']}"
    out=execute(graph,plan,weights,[Value(0) for _ in range(graph['sequence_tokens'])],delta,audit,project,progress)
    terminal=[]
    for a in graph['levels']:
        pair=out[str(a)];require(len(pair)==2 and all(isinstance(x,Value) for x in pair),'SELECTED_DEPTH_OUTPUTS')
        terminal.extend(pair)
    audit.record('selected_terminal_values',terminal)
    return audit.result(terminal)
