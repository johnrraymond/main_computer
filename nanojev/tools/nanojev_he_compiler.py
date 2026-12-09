"""Experimental torch.fx to Paillier affine compiler. No plaintext fallback."""
from __future__ import annotations
import hashlib
import json
import math
import operator

SCHEMA = 'nanojev.he.affine.v1'
LIMIT = 2**31-1
MAX_DIM = 4096

class CompileError(ValueError):
    pass

def check(ok, message):
    if not ok:
        raise CompileError(message)

def digest(plan):
    return hashlib.sha256(json.dumps(plan, sort_keys=True, separators=(',', ':'), allow_nan=False).encode()).hexdigest()

def compile_head(head, input_dim, scale=4096):
    import torch
    from torch import nn, fx
    check(type(input_dim) is int and 0 < input_dim <= MAX_DIM, 'INPUT_DIM')
    check(type(scale) is int and 1 <= scale <= 2**24, 'SCALE')
    check(not any(m.training for m in head.modules()), 'EVAL_MODE_REQUIRED')
    check(not any(m._forward_hooks or m._forward_pre_hooks for m in head.modules()), 'HOOKS_UNSUPPORTED')
    source = nn.Sequential(head) if type(head) in (nn.Linear, nn.Identity) else head
    try:
        graph = fx.symbolic_trace(source)
    except Exception as exc:
        raise CompileError(f'TRACE_REJECTED: {exc}') from exc
    values, ops, inputs, result = {}, [], 0, None
    def get(arg):
        check(isinstance(arg, fx.Node) and arg in values, 'UNSUPPORTED_OPERAND')
        return values[arg]
    for node in graph.graph.nodes:
        if node.op == 'placeholder':
            inputs += 1
            check(inputs == 1 and not node.args, 'SINGLE_INPUT_REQUIRED')
            values[node] = (torch.eye(input_dim, dtype=torch.float64), torch.zeros(input_dim, dtype=torch.float64))
        elif node.op == 'call_module':
            check(len(node.args) == 1 and not node.kwargs, 'UNSUPPORTED_ARITY')
            a,b = get(node.args[0]); m = graph.get_submodule(node.target)
            if type(m) is nn.Linear:
                check(m.in_features == a.shape[0] and 0 < m.out_features <= MAX_DIM, 'LINEAR_SHAPE')
                w = m.weight.detach().cpu().double()
                bias = m.bias.detach().cpu().double() if m.bias is not None else torch.zeros(m.out_features, dtype=torch.float64)
                check(bool(torch.isfinite(w).all() and torch.isfinite(bias).all()), 'NONFINITE_PARAMETER')
                values[node] = (w @ a, w @ b + bias)
                ops.append({'op':'linear','target':str(node.target),'in':m.in_features,'out':m.out_features,'bias':m.bias is not None})
            elif type(m) is nn.Identity:
                values[node] = (a,b); ops.append({'op':'identity','target':str(node.target)})
            else:
                raise CompileError(f'UNSUPPORTED_MODULE: {type(m).__name__}')
        elif node.op == 'call_function' and node.target in (operator.add, torch.add):
            check(len(node.args)==2 and not node.kwargs, 'UNSUPPORTED_ADD_ARITY')
            a,b = get(node.args[0]); c,d = get(node.args[1])
            check(a.shape == c.shape and b.shape == d.shape, 'ADD_SHAPE')
            values[node] = (a+c,b+d); ops.append({'op':'add'})
        elif node.op == 'output':
            check(len(node.args)==1 and not node.kwargs, 'OUTPUT_ARITY')
            result = get(node.args[0])
        else:
            raise CompileError(f'UNSUPPORTED_NODE: {node.op}:{node.target}')
    check(inputs == 1 and result is not None, 'GRAPH_INCOMPLETE')
    a,b = result
    check(bool(torch.isfinite(a).all() and torch.isfinite(b).all()), 'NONFINITE_FUSED')
    qw = torch.round(a*scale); qb = torch.round(b*scale**2)
    check(bool((qw.abs()<=LIMIT).all() and (qb.abs()<=LIMIT).all()), 'QUANTIZATION_RANGE')
    plan = {'schema':SCHEMA,'input_dim':input_dim,'output_dim':a.shape[0],'scale':scale,'weights':qw.to(torch.int64).tolist(),'bias':qb.to(torch.int64).tolist()}
    validate_plan(plan)
    return plan,a,b,{'source_ops':ops,'graph':str(graph.graph),'plan_sha256':digest(plan)}

def validate_plan(plan):
    check(type(plan) is dict and set(plan)=={'schema','input_dim','output_dim','scale','weights','bias'}, 'PLAN_SCHEMA')
    check(plan['schema']==SCHEMA, 'PLAN_VERSION')
    i,o,s = (plan[k] for k in ('input_dim','output_dim','scale'))
    check(all(type(v) is int for v in (i,o,s)) and 0<i<=MAX_DIM and 0<o<=MAX_DIM and 1<=s<=2**24, 'PLAN_DIMENSIONS')
    w,b = plan['weights'], plan['bias']
    valid = lambda x: type(x) is int and abs(x)<=LIMIT
    check(type(w) is list and len(w)==o and all(type(row) is list and len(row)==i and all(valid(x) for x in row) for row in w), 'PLAN_WEIGHTS')
    check(type(b) is list and len(b)==o and all(valid(x) for x in b), 'PLAN_BIAS')

def evaluate_public(request):
    from tools.nanojev_he01_backbone_smoke import encrypt
    check(type(request) is dict and set(request)=={'n','ciphertexts','plan','plan_sha256'}, 'REQUEST_SCHEMA')
    p=request['plan']; validate_plan(p)
    check(digest(p)==request['plan_sha256'], 'PLAN_DIGEST')
    n=int(request['n']); nn=n*n
    check(n.bit_length()==2048 and n%2==1, 'PUBLIC_KEY_SIZE')
    xs=[int(c) for c in request['ciphertexts']]
    check(len(xs)==p['input_dim'] and all(0<c<nn and math.gcd(c,n)==1 for c in xs), 'CIPHERTEXT_SHAPE_OR_RANGE')
    outputs=[]
    for row,b in zip(p['weights'],p['bias']):
        # Range guarantee under the client's signed input quantization contract.
        check(LIMIT*sum(map(abs,row))+abs(b)<n//3, 'MODULAR_RANGE')
        c=encrypt(n,b)
        for x,w in zip(xs,row):
            if w: c=c*pow(x,w,nn)%nn
        outputs.append(str(c))
    return {'plan_sha256':digest(p),'ciphertexts':outputs}
