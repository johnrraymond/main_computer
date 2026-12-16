"""Logical arithmetic counts and conservative dependency-depth estimate.
Not ciphertext instruction counts, not an RNS/security certificate."""
from collections import Counter
from .arithmetic import bits,activation_bits,poly_cost
from docker.njhe07b3.lowering import poly_loss

def graph_cost(g,p,kind,policy):
    counts=Counter();depth={};rns={};complete=kind in ('M6','M6q','M8');rounds=0;acc=0
    def pc(s,n):
        c=poly_cost(s);counts['polynomial_scalar_products']+=n*c['ct_products'];counts['polynomial_public_scalar_products']+=n*c['public_products'];return c['ct_product_depth']
    def pos(site,lo,hi,width):
        classes=[(site+'.first',1)] if lo==0 else []
        if hi>max(lo,1):classes.append((site+'.rest',hi-max(lo,1)))
        return max(pc(policy['polynomials'][k],n*width) for k,n in classes),max(poly_loss(policy['polynomials'][k]) for k,n in classes)
    for v in g['nodes']:
        i,op,site,lo,hi=v['id'],v['op'],v['site'],v['start'],v['stop'];n=hi-lo;d=max((depth[j] for j in v['inputs']),default=0);l=max((rns[j] for j in v['inputs']),default=0)
        if op in ('linear','selected_head'):
            shape=p['weights'][v['weight']]['shape'] if op=='linear' else [2,p['hidden']];out,inner=shape;b=bits(kind,site);a=activation_bits(kind,site)
            counts['linear_scalar_products']+=n*out*inner;l+=2 if op=='linear' else 1
            if b:counts['logical_weight_bits_per_use']+=n*out*inner*b
            if a:
                rounds+=n*inner;bound=inner*((1<<(b-1))-1)*((1<<(a-1))-1);acc=max(acc,bound.bit_length()+1)
        elif op in ('rms','qk'):
            heads=v.get('heads',1);width=p['head_dim'] if op=='qk' else v['width'];k=site+'.'+v['kind']+'norm' if op=='qk' else site
            if kind not in ('M7','M8'):
                counts['norm_scalar_squares']+=n*heads*width;counts['norm_scalar_products']+=n*heads*width
                if complete:
                    a,b=pos(k,lo,hi,heads);d+=2+a;l+=8+b
            else:counts['constant_norm_values']+=n*heads*width;l+=1
            if op=='qk':l+=3
        elif op=='silu_mul':
            counts['gate_scalar_products']+=n*p['intermediate']
            if complete:
                a,b=pos(site,lo,hi,p['intermediate']);d+=1+a;l+=3+b
        elif op=='attention':
            queries=max(0,hi-max(lo,1));pairs=sum(t+1 for t in range(max(lo,1),hi))*p['q_heads'];q=queries*p['q_heads'];counts['attention_score_scalar_products']+=pairs*p['head_dim'];counts['attention_context_scalar_products']+=pairs*p['head_dim']
            if complete and queries:
                a=policy['quadratic_attention' if kind in ('M6q','M8') else 'attention'][site];d+=1+pc(a['exp'],pairs)+1+pc(a['reciprocal'],q)+2;counts['attention_exp_squares']+=pairs;counts['attention_normalize_products']+=pairs;l+=19+poly_loss(a['exp'])+poly_loss(a['reciprocal'])
            elif not queries:l+=1
        elif op=='v_heads':l+=1
        depth[i]=d;rns[i]=l
    return dict(counts=dict(counts),secret_round_clip_values=rounds,max_signed_dot_accumulator_bits=acc or None,all_nonlinear_polynomial_or_constant=complete,ct_product_depth_upper_bound=max(depth[j] for j in g['outputs'].values()) if complete else None,modeled_rns_levels_upper_bound=3+max(rns[j] for j in g['outputs'].values()) if complete else None,depth_model='max-plus logical products; public scaling/repacking/rotations excluded from ct depth. RNS is conservative modeled level cost using NJHE07B3 token/row adapter primitives; not backend-compiled')

def aggregate(graphs,p,kind,policy):
    total=Counter();rounds=0;acc=0;depth=0;rns=0;complete=kind in ('M6','M6q','M8')
    for g in graphs:
        r=graph_cost(g,p,kind,policy);total.update(r['counts']);rounds+=r['secret_round_clip_values'];acc=max(acc,r['max_signed_dot_accumulator_bits'] or 0);depth=max(depth,r['ct_product_depth_upper_bound'] or 0);rns=max(rns,r['modeled_rns_levels_upper_bound'] or 0)
    return dict(counts=dict(total),secret_round_clip_values=rounds,max_signed_dot_accumulator_bits=acc or None,ct_product_depth_upper_bound=depth if complete else None,modeled_rns_levels_upper_bound=rns if complete else None,backend_rns_levels=None,backend_latency=None,scope='logical selected-output causal graph; public operations and exact nonlinear operations not priced; integer truncation not free')
