"""Build the decision-only causal graph from NJHE07B1 and NJHE03 receipts."""
from __future__ import annotations
import argparse,hashlib,json,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];HE=NANO.parent/'runtime/reports/nanojev-he'
sys.path[:0]=[str(HERE),str(NANO)]
from decision_graph import build,require
from tools import nanojev_he_qwen_compiler as ir
from collections import Counter

PIN='c1899de289a04d12100db370d81485cdf75e47ca'
TOK='c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462'

def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def save(p,data):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(data,indent=2,allow_nan=False),encoding='utf-8');tmp.replace(p)

def latest(root,pattern,status,field='status'):
    for p in sorted(root.glob(pattern),reverse=True):
        r=load(p)
        if r.get(field) in status:return p
    raise ValueError('MISSING_REQUIRED_RECEIPT:'+pattern)

def contract_from_receipt(path):
    r=load(path)
    require(r['schema']=='nanojev.he07b1.decision_scope.v1' and r['status'] in ('PASS_DECISION_SCOPE_REFERENCE','PASS_ACTUAL_PLAY_DECISION_SCOPE'),'DECISION_SCOPE_NOT_PASSED')
    cpath=path.parent/'decision-contract.json';require(sha(cpath)==r['contract_sha256'],'DECISION_CONTRACT_DIGEST')
    c=load(cpath);require(c['schema']=='nanojev.he07b1.operational_decision_contract.v1' and c['required_readouts']==r['required_readouts'],'DECISION_CONTRACT_SCHEMA')
    if r['status']=='PASS_DECISION_SCOPE_REFERENCE':
        require(c.get('current_game_qualified') is False and c.get('original_decision_receipts_verified') is True,'HISTORICAL_REPLAY_NOT_BOUND')
    else:
        # Do not promote a stale actual-play graph to current game authority.
        require(all(sha(NANO/f)==h for f,h in c['source_sha256'].items()),'CURRENT_PLAY_SOURCE_DRIFT')
    return c,cpath

def plan_from_receipt(path):
    p=load(path);r=load(path.parent/'report.json')
    require(p['schema']==ir.SCHEMA and p['revision']==PIN and p['model_id']=='Qwen/Qwen3-0.6B','MODEL_PLAN_IDENTITY')
    require((p['hidden'],p['q_heads'],p['kv_heads'],p['head_dim'],p['intermediate'],p['layers'])==(1024,16,8,128,3072,28),'MODEL_PLAN_SHAPE')
    require(r['compiler_status']=='PASS_FULL_GRAPH_NATIVE_DIFFERENTIAL' and r['polynomial_oracle_pass'] is True and r['plan_sha256']==ir.digest(p),'MODEL_PLAN_RECEIPT')
    return p

def compile_contract(c,p):
    if c['required_readouts']:
        identity=c['identity'];require(identity['model']=='Qwen/Qwen3-0.6B' and identity['revision']==PIN and identity['tokenizer']==TOK,'MODEL_IDENTITY')
    graphs=[];templates={};total=Counter();baseline=Counter();count=0;lengths=set()
    for pair_id,pair in enumerate(c['pairs']):
        reads=pair['readouts'];seen=set()
        require(pair['required_readouts']==len(reads) and pair['full_vocabulary_mass'] is False,'PAIR_SCOPE')
        for group in pair['shared_input_groups']:
            require(group and all(type(i) is int and 0<=i<len(reads) and i not in seen for i in group) and len(set(group))==len(group),'INPUT_GROUP_COVERAGE')
            seen.update(group);rr=[reads[i] for i in group];first=rr[0];n=first['sequence_tokens'];labels=first['labelTokenIDs'];levels=[x['level'] for x in rr]
            require(type(n) is int and n>0,'MISSING_EXACT_TOKEN_COUNT: recover tokenizer-bound receipt before lowering')
            require(all(x[k]==first[k] for x in rr for k in ('sequence_tokens','inputSHA256','promptSHA256','labelTokenIDs')),'SHARED_INPUT_DRIFT')
            require(all(x['level']=={'neutral':0,'plus':1,'minus':-1}[x['arm']] for x in rr),'ARM_LEVEL_DRIFT')
            # No cross-prompt, cross-session or cross-key cache assumption.
            # Graph templates can be reused for shape; values never implicitly shared.
            key=ir.digest([n,levels,labels]);g=templates.get(key)
            if g is None:g=templates[key]=build(p,n,levels,labels)
            graphs.append(dict(pair=pair_id,readout_indices=group,template=key,inputSHA256=first['inputSHA256'],promptSHA256=first['promptSHA256'],outputs={str(x['level']):i for x,i in zip(rr,group)}))
            total.update(g['work']);count+=len(rr);lengths.add(n)
            # Compare against independent full passes for the SAME retained
            # arms, not the removed research arms. Native vocabulary reduction
            # is a separate output count, not an HE timing estimate.
            k=len(rr);l=p['layers'];baseline.update(dict(q_projection_tokens=k*n*l,k_projection_tokens=k*n*l,v_projection_tokens=k*n*l,o_projection_tokens=k*n*l,gate_projection_tokens=k*n*l,up_projection_tokens=k*n*l,down_projection_tokens=k*n*l,nontrivial_attention_query_tokens=k*(n-1)*l,causal_score_pairs_per_query_head=k*(n*(n+1)//2-1)*l,selected_head_tokens=k*n))
        require(seen==set(range(len(reads))),'INPUT_GROUP_INCOMPLETE')
    require(count==c['required_readouts'],'READOUT_COUNT_DRIFT')
    comparisons={k:dict(independent=before,shared=total[k],removed=before-total[k],reduction=1-total[k]/before if before else 0) for k,before in baseline.items()}
    require(all(x['removed']>=0 for x in comparisons.values()),'GRAPH_WORK_REGRESSION')
    return dict(schema='nanojev.he07b2.decision_graph_bundle.v1',origin=c['origin'],current_game_qualified=False,model_identity=c.get('identity'),required_readouts=count,unique_input_groups=len(graphs),sequence_lengths=sorted(lengths),templates=templates,instances=graphs,work=dict(total),comparisons=comparisons,terminal_values=2*count,full_vocabulary_values=0,full_prompt_chain=None,requester_specification=None,lowering_status='BLOCKED_CORRECTED_LONG_PROMPT_POLYNOMIAL_AND_PACKING' if count else 'NO_NEURAL_WORK_REQUIRED',notes=['Counts are logical token operations, not HE instruction counts or latency.','Only exact full-input identity within one decision pair is shared. No cross-request ciphertext caching.','Existing NJHE03 plan is used for topology and weights only; its four-token polynomial ranges are not reused.'])

def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--scope-report',type=Path);a.add_argument('--plan',type=Path);a.add_argument('--reports',type=Path,default=HE);args=a.parse_args(argv)
    root=args.reports/'NJHE07B2'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);root.mkdir(parents=True)
    r=dict(schema='nanojev.he07b2.minimum_graph.v1',status='RUNNING',model_calls=0,gpu_calls=0,bootstrap_calls=0,production_modified=False,security_audit='NOT_PERFORMED',full_prompt_chain=None,requester_specification=None)
    try:
        path=args.scope_report or latest(args.reports,'NJHE07B1/*/report.json',{'PASS_DECISION_SCOPE_REFERENCE','PASS_ACTUAL_PLAY_DECISION_SCOPE'});c,cp=contract_from_receipt(path)
        # Zero neural work needs no backbone plan or model.
        if c['required_readouts']:
            pp=args.plan or latest(args.reports,'NJHE03/docker-*/report.json',{'PASS_FULL_GRAPH_NATIVE_DIFFERENTIAL'},field='compiler_status').parent/'compiled_backbone.json'
            p=plan_from_receipt(pp);r['topology_source']=str(pp);r['topology_sha256']=sha(pp)
        else:p={}
        g=compile_contract(c,p);save(root/'decision-graph.json',g)
        r.update(status='PASS_DECISION_GRAPH_REFERENCE' if path and c.get('current_game_qualified') is False else 'PASS_DECISION_GRAPH_SCOPE',scope_report=str(path),scope_report_sha256=sha(path),contract_sha256=sha(cp),graph_sha256=sha(root/'decision-graph.json'),source_sha256={f:sha(HERE/f) for f in ('host.py','decision_graph.py')},ir_source_sha256=sha(NANO/'tools/nanojev_he_qwen_compiler.py'),**{k:g[k] for k in ('origin','required_readouts','unique_input_groups','sequence_lengths','work','comparisons','terminal_values','full_vocabulary_values','lowering_status','current_game_qualified')})
    except Exception as e:r.update(status='BLOCKED_DECISION_GRAPH',error=f'{type(e).__name__}: {e}')
    finally:
        save(root/'report.json',r);print('NJHE07B2',r['status'],'readouts',r.get('required_readouts'),'unique inputs',r.get('unique_input_groups'),'REPORT',root/'report.json',flush=True)
    return int(not r['status'].startswith('PASS'))

if __name__=='__main__':raise SystemExit(main())
