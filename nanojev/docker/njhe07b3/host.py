"""NJHE07B3: freeze a decision-only long-context arithmetic candidate.
Native range capture (once), then static no-refresh analysis; no HE execution.
"""
import argparse,hashlib,json,math,sys,uuid
from pathlib import Path
from datetime import datetime,timezone
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];HE=NANO.parent/'runtime/reports/nanojev-he'
sys.path[:0]=[str(NANO),str(HERE)]
from docker.njhe07b2.host import load,sha,save,latest,contract_from_receipt,plan_from_receipt,compile_contract
from docker.njhe07b2.decision_graph import require
from lowering import freeze,depth_graph


def resolve_inputs(path):
    r=load(path);require(r['schema']=='nanojev.he07b2.minimum_graph.v1' and r['status'] in ('PASS_DECISION_GRAPH_REFERENCE','PASS_DECISION_GRAPH_SCOPE'),'GRAPH_RECEIPT')
    gp=path.parent/'decision-graph.json';require(sha(gp)==r['graph_sha256'],'GRAPH_DIGEST');g=load(gp)
    sr=Path(r['scope_report']);require(sha(sr)==r['scope_report_sha256'],'SCOPE_RECEIPT_DIGEST');c,cp=contract_from_receipt(sr);require(sha(cp)==r['contract_sha256'],'CONTRACT_DIGEST')
    if c['required_readouts']:
        pp=Path(r['topology_source']);require(sha(pp)==r['topology_sha256'],'TOPOLOGY_DIGEST');p=plan_from_receipt(pp)
    else:p={}
    require(compile_contract(c,p)==g,'GRAPH_RECOMPILATION_DRIFT')
    return r,g,c,p

def binding(r):
    return dict(graph_sha256=r['graph_sha256'],contract_sha256=r['contract_sha256'],topology_sha256=r.get('topology_sha256'),capture_sources={'native_ranges.py':sha(HERE/'native_ranges.py'),'decision_graph.py':sha(HERE.parent/'njhe07b2/decision_graph.py')})

def merge(rows):
    out={}
    for v in rows:
        for k,(a,b) in v['ranges'].items():
            require(math.isfinite(a) and math.isfinite(b) and a<=b,'RANGE_RECEIPT_VALUE')
            prev=out.get(k,(a,b));out[k]=[min(a,prev[0]),max(b,prev[1])]
    return out

def validate_ranges(rows,g,c):
    require(len(rows)<=len(g['instances']),'RANGE_RECEIPT_COVERAGE')
    seen=set()
    for row in rows:
        i=row['instance'];require(type(i) is int and 0<=i<len(g['instances']) and i not in seen,'RANGE_INSTANCE_ID');seen.add(i);inst=g['instances'][i];pair=c['pairs'][inst['pair']]
        require(row['inputSHA256']==inst['inputSHA256'] and row['template']==inst['template'],'RANGE_INPUT_IDENTITY')
        require(set(row['logits'])==set(inst['outputs']),'RANGE_ARM_COVERAGE')
        for arm,read in inst['outputs'].items():
            got=row['logits'][arm];ref=pair['readouts'][read]['reference_logits'];require(len(got)==2 and all(math.isfinite(v) for v in got) and max(abs(x-y) for x,y in zip(got,ref))<=.01,'NATIVE_GRAPH_LOGIT_PARITY')
        keys=set()
        for node in g['templates'][inst['template']]['nodes']:
            op=node['op'];site=node['site']
            if op in ('rms','silu_mul','qk'):
                key=site+'.'+node['kind']+'norm' if op=='qk' else site
                if node['start']==0:keys.add(key+'.first')
                if node['stop']>max(node['start'],1):keys.add(key+'.rest')
            elif op=='attention' and node['stop']>1:keys.add(site+'.scores')
        require(set(row['ranges'])==keys,'RANGE_SITE_COVERAGE')
    merge(rows);return seen

def recover_prompts(c,context):
    from tools import nanojev_sc26a_execution_smoke as E
    S,H=E.S,E.H
    require(c.get('head_evidence')=='PASS_ARCHIVED_SELECTED_HEAD_DECISION_REPLAY','REFERENCE_HEAD_RECEIPT_REQUIRED: current play donor capture is not yet bound')
    path=Path(c['source_report']);require(sha(path)==c['source_report_sha256'],'HEAD_REPORT_DIGEST');r=load(path);m=r['native'];delta=m['head']['intervention']['delta']
    require(H.digest(delta)==m['head']['intervention']['deltaSHA256'] and len(delta)==1024 and all(math.isfinite(x) for x in delta),'DONOR_RECEIPT_DIGEST')
    prompts={}
    if not c['exact_prompt_text_available']:
        cp=Path(context) if context else Path(r.get('fixture_dir',''))/'selected-contexts.json'
        require(cp.is_file(),'MISSING_ORIGINAL_CONTEXT_FILE: supply -ContextFile; do not rerun campaign')
        require(sha(cp)==m['context_sha256'],'CONTEXT_DIGEST');entries={v['stage']:v for v in load(cp)}
        for i,pair in enumerate(c['pairs']):
            e=entries[pair['stage']];require(e['case']==pair['case'] and e['phase']==pair['phase'],'CONTEXT_IDENTITY');prompts[i]=S.prompts(e['case'],e['context'],e['phase'])
    def prompt(i,j):
        read=c['pairs'][i]['readouts'][j];q=read.get('prompt')
        if q is None:q=prompts[i][read['channel']][read['W'],read['reverse']]
        require(H.digest(q)==read['promptSHA256'],'EXACT_PROMPT_DRIFT');return q
    return E,H,delta,prompt

def capture(a,g,c,p,receipt,root,report):
    from native_ranges import weights_for,run_graph,RangeCollector
    seen=validate_ranges(receipt['rows'],g,c)
    if len(seen)==len(g['instances']):return
    E,H,delta,prompt=recover_prompts(c,a.context_file)
    # Recover and validate all prompt text before loading checkpoint.
    texts={i:prompt(inst['pair'],inst['readout_indices'][0]) for i,inst in enumerate(g['instances']) if i not in seen}
    reader=E.A.load_reader(a);torch=reader.torch;require(all(reader.identity[k]==c['identity'][k] for k in ('model','revision','tokenizer','dtype')),'NATIVE_IDENTITY')
    if a.device=='cuda':torch.backends.cuda.matmul.allow_tf32=False
    W=weights_for(reader,p);head=reader.model.get_output_embeddings();require(head.weight.data_ptr()==reader.model.get_input_embeddings().weight.data_ptr() and head.bias is None,'HEAD_CONTRACT')
    delta=torch.tensor(delta,device=a.device,dtype=torch.float32);report['native_checkpoint_loads']=1
    with torch.inference_mode():
        for i,q in texts.items():
            inst=g['instances'][i];graph=g['templates'][inst['template']];ids,labels=H.encode_choice(reader.tok,q)
            require(H.digest(ids)==inst['inputSHA256'] and len(ids)==graph['sequence_tokens'] and labels==graph['labelTokenIDs'],'TOKEN_IDENTITY')
            emb=reader.model.get_input_embeddings()(torch.tensor(ids,device=a.device));obs=RangeCollector(torch)
            report['native_graph_evaluations']+=1
            result=run_graph(graph,p,W,emb,delta,head.weight,torch,obs)
            row=dict(instance=i,inputSHA256=inst['inputSHA256'],template=inst['template'],logits=result,ranges=obs.result());receipt['rows'].append(row)
            validate_ranges(receipt['rows'],g,c);save(root/'range-receipt.json',receipt)
            print('NJHE07B3 NATIVE_RANGE',len(receipt['rows']),'of',len(g['instances']),flush=True)
    reader.assert_frozen();require(reader.calls==0,'UNEXPECTED_FULL_MODEL_FORWARD')

def main(argv=None):
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--graph-report',type=Path);a.add_argument('--range-receipt',type=Path);a.add_argument('--context-file');a.add_argument('--device',choices=('cuda','cpu'),default='cuda');a.add_argument('--threads',type=int,default=4);a.add_argument('--reports',type=Path,default=HE);a=a.parse_args(argv)
    root=a.reports/'NJHE07B3'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);root.mkdir(parents=True)
    r=dict(schema='nanojev.he07b3.operational_lowering.v1',status='RUNNING',native_checkpoint_loads=0,native_graph_evaluations=0,full_model_calls=0,he_gpu_calls=0,bootstrap_calls=0,production_modified=False,security_audit='NOT_PERFORMED',full_prompt_chain=None,requester_specification=None)
    try:
        path=a.graph_report or latest(a.reports,'NJHE07B2/*/report.json',{'PASS_DECISION_GRAPH_REFERENCE','PASS_DECISION_GRAPH_SCOPE'});gr,g,c,p=resolve_inputs(path);bind=binding(gr);r.update(graph_report=str(path),binding=bind,compiler_sources={f:sha(HERE/f) for f in ('host.py','lowering.py')},required_readouts=g['required_readouts'],unique_inputs=g['unique_input_groups'])
        if not g['required_readouts']:
            r.update(status='PASS_NO_NEURAL_WORK_REQUIRED',full_prompt_chain=0);return 0
        receipt=dict(schema='nanojev.he07b3.native_ranges.v1',binding=bind,rows=[])
        if a.range_receipt:
            receipt=load(a.range_receipt);require(receipt['schema']=='nanojev.he07b3.native_ranges.v1' and receipt['binding']==bind,'RANGE_RECEIPT_BINDING')
        else:
            # Reuse matching prior receipts, including partial captures. Never
            # silently substitute receipts from a different graph/source.
            for old in sorted((a.reports/'NJHE07B3').glob('*/range-receipt.json'),reverse=True):
                candidate=load(old)
                if candidate.get('schema')==receipt['schema'] and candidate.get('binding')==bind and len(candidate['rows'])>len(receipt['rows']):receipt=candidate
        r['reused_native_groups']=len(receipt['rows']);validate_ranges(receipt['rows'],g,c);save(root/'range-receipt.json',receipt)
        capture(a,g,c,p,receipt,root,r);require(len(receipt['rows'])==len(g['instances']),'RANGE_CAPTURE_INCOMPLETE')
        r['range_receipt_sha256']=sha(root/'range-receipt.json');policy=freeze(merge(receipt['rows']),p,g['sequence_lengths']);save(root/'fixed-lowering.json',policy)
        r['fixed_lowering_sha256']=sha(root/'fixed-lowering.json');results={key:depth_graph(graph,policy,p) for key,graph in g['templates'].items()};save(root/'depth-ledger.json',results)
        r['depth_ledger_sha256']=sha(root/'depth-ledger.json');worst=max(results,key=lambda k:results[k]['minimum_initial_level']);v=results[worst];r.update(status='PASS_STATIC_LONG_CONTEXT_CANDIDATE',candidate_minimum_initial_level=v['minimum_initial_level'],candidate_minimum_over_templates=min(x['minimum_initial_level'] for x in results.values()),worst_template=worst,candidate_modulus_bits=v['nominal_data_modulus_bits'],candidate_ciphertext_bytes=v['uint32_rns_ciphertext_bytes'],maximum_candidate_ingress_bytes=max(x['ingress_rns_bytes'] for x in results.values()),pinned_parameter_check=v['pinned_parameter_check'],hardware_status=v['hardware_status'],native_reference_logit_tolerance=.01,arithmetic_status='FIXED_STATIC_CANDIDATE_NOT_NUMERICALLY_QUALIFIED',packing_status='STATIC_REFERENCE_NOT_BACKEND_COMPILED',full_prompt_chain=None,requester_specification=None)
    except Exception as e:r.update(status='BLOCKED_OPERATIONAL_LOWERING',error=f'{type(e).__name__}: {e}')
    finally:
        save(root/'report.json',r);print('NJHE07B3',r['status'],'candidate levels',r.get('candidate_minimum_initial_level'),'REPORT',root/'report.json',flush=True)
    return int(not r['status'].startswith('PASS'))
if __name__=='__main__':raise SystemExit(main())
