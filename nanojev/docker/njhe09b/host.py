"""HE-oriented SC27M Fast-3 decision mathematics screen; no new game or HE."""
from __future__ import annotations
import argparse,gc,math,sys,time
from collections import defaultdict
from pathlib import Path
from types import SimpleNamespace
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];sys.path.insert(0,str(NANO))
from docker.njhe09a import host as A
from docker.njhe07b2 import host as G
from docker.njhe07b2.decision_graph import build
from docker.njhe07b3.native_ranges import weights_for
from docker.njhe09b import arithmetic as Q,graph as X,cost as C

ROOT=NANO.parent/'runtime/reports/nanojev-he/NJHE09B'

def runtime_differences(old,new):
    def flat(x,p=''):
        if isinstance(x,dict):
            for k,v in x.items():yield from flat(v,p+'.'+k if p else k)
        else:yield p,x
    a,b=dict(flat(old)),dict(flat(new));return {k:dict(recorded=a.get(k),current=b.get(k)) for k in sorted(a.keys()|b.keys()) if a.get(k)!=b.get(k)}

def reader_for(args,reference,donor,report):
    import torch
    torch.set_float32_matmul_precision('highest');torch.backends.cuda.matmul.allow_tf32=False
    reader=A.A.load_reader(args);old=reference['runtimeIdentity'];new=A.N.T.PC.runtime_identity(reader,args)
    A.need(isinstance(new,dict),'RUNTIME_IDENTITY_MISSING')
    # Preserve model, checkpoint, tokenizer, dtype and device type. Runtime
    # drift (incl. torch version) is recorded, not a substitute for live parity.
    for k in ('model','revision','tokenizer','dtype','device'):
        A.need(new['model'][k]==old['model'][k],'MODEL_IDENTITY_DRIFT:'+k)
    report['runtime_differences']=runtime_differences(old,new);report['historical_reference_only']=True;report['runtime_identity']=new
    reader.delta=torch.tensor(donor['delta'],device=reader.device,dtype=torch.float32)
    A.need(A.H.digest(reader.delta.cpu().tolist())==donor['deltaSHA256'],'DONOR_DRIFT')
    return reader

def groups(stage,encoded,plan):
    by=defaultdict(list)
    for i in stage['items']:
        z=i['expected'];by[(z['id'],z['channel'],z['W'],z['reverse'])].append(i)
    out=[]
    for rr in by.values():
        ids,labels=encoded[rr[0]['index']];levels=[i['request'][1] for i in rr]
        A.need(all(encoded[i['index']]==(ids,labels) for i in rr),'SHARED_INPUT_DRIFT')
        out.append((rr,ids,labels,build(plan,len(ids),levels,labels)))
    return out

def screen_graph(reader,plan,weights,stage,items,policy,row):
    t=reader.torch;vals={};start=time.perf_counter();base=reader.model.model
    with t.inference_mode():
        for j,(rr,ids,labels,g) in enumerate(items):
            emb=base.embed_tokens(t.tensor(ids,dtype=t.long,device=reader.device));out=X.run_graph(g,plan,weights,emb,reader.delta,reader.model.lm_head.weight,t,policy)
            for i in rr:
                level=str(i['request'][1]);v=out[level];A.need(all(math.isfinite(z) for z in v),'NONFINITE_CANDIDATE_OUTPUT')
                vals[i['index']]=dict(logits=v,inputSHA256=A.H.digest(ids),labelTokenIDs=labels)
            if (j+1)%10==0:print('NJHE09B',policy.kind,'groups',j+1,'of',len(items),flush=True)
    elapsed=time.perf_counter()-start
    return A.parity(stage,[vals[i['index']] for i in stage['items']],row),elapsed

def summarize(vals,sec):
    return dict(stages=vals,clear_seconds=sec,stage_agreement=all(v['stage_agreement'] for v in vals),pair_agreement=sum(v['pair_agreements'] for v in vals),pairs=sum(v['pairs'] for v in vals),max_probability_error_pp=max(v['max_probability_error_pp'] for v in vals),max_raw_preference_error_pp=max(v['max_raw_preference_error_pp'] for v in vals))

def matching_orders(x):
    return x.get('stage_agreement') is True and x.get('pairs',0)>0 and x.get('pair_agreement')==x['pairs']

def finite_error(x,key):
    v=x.get(key)
    return isinstance(v,(float,int)) and not isinstance(v,bool) and math.isfinite(v) and v>=0

def accepted(x,limit):
    return matching_orders(x) and finite_error(x,'max_probability_error_pp') and x['max_probability_error_pp']<=limit

def shared_control_gate(x,limit):
    # M0 validates the shared simulator, not a candidate. Preserve the original
    # absolute probability criterion on the native control and every candidate.
    usable=matching_orders(x) and all(finite_error(x,k) for k in ('max_probability_error_pp','max_raw_preference_error_pp')) and x['max_raw_preference_error_pp']<=limit
    return dict(usable_for_exploration=usable,absolute_probability_gate_passed=accepted(x,limit),raw_preference_limit_pp=limit,status=('PASS_CONTROL' if accepted(x,limit) and usable else 'PROCEED_WITH_CALIBRATION_DRIFT' if usable else 'BLOCKED_CONTROL'))

# Only reuse the exact B1 control that was stopped at its old probability gate.
# These are the shipped B1 source bytes, not a generic permission to ignore drift.
B1_CONTROL_SOURCES={'host.py':'9d8a3226825990be49a22642068014fb61b5a12b9be0b35aaed6a684ce16ca5f','arithmetic.py':'105cd24c673ed22388c024ae1a5be4a615b428dadccfb4cce0bbb0850cbac595'}
RESUME_BINDINGS=('source_sha256','source_receipts','seed','runtime_identity','matched_game_source_audit','dependency_sources','decision_contract_sha256','plan_sha256','donor_sha256','reference_sha256','calibration_readouts','calibration_groups','heldout_readouts','heldout_groups','heldout_stages')

def reuse_control(path,current,limit):
    old=A.load(path)
    A.need(old.get('schema')=='nanojev.he09b.fast3.arithmetic.v1' and old.get('status')=='BLOCKED' and old.get('error')=='ValueError: SHARED_GRAPH_CONTROL_DRIFT' and old.get('candidates')==[],'RESUME_NOT_B1_CONTROL_STOP')
    expected={**B1_CONTROL_SOURCES,**{k:current['sources'][k] for k in ('graph.py','cost.py')}}
    A.need(old.get('sources')==expected,'RESUME_CONTROL_SOURCE_DRIFT')
    for k in RESUME_BINDINGS:
        A.need(k in old and k in current and old[k]==current[k],'RESUME_BINDING_DRIFT:'+k)
    # Recheck actual files instead of trusting an unbound cached range dictionary.
    for filename,key in (('ranges.json','ranges_sha256'),('decision-contract.json','decision_contract_sha256')):
        p=path.parent/filename;A.need(A.sha(p)==old.get(key),'RESUME_ARTIFACT_DRIFT:'+filename)
    ranges=A.load(path.parent/'ranges.json')
    A.need(isinstance(ranges,dict) and bool(ranges) and all(isinstance(v,list) and len(v)==2 and all(isinstance(z,(int,float)) and math.isfinite(z) for z in v) and v[0]<=v[1] for v in ranges.values()),'RESUME_RANGE_INVALID')
    native,base=old['fast3_control'],old['shared_graph_control']
    for control in (native,base):
        stages=control['stages'];A.need([{k:s[k] for k in ('stage','turn','actor')} for s in stages]==current['heldout_stages'],'RESUME_STAGE_DRIFT')
        computed=summarize(stages,control['clear_seconds'])
        A.need(all(control.get(k)==v for k,v in computed.items()),'RESUME_CONTROL_SUMMARY_DRIFT')
        A.need(all(finite_error(s,k) for s in stages for k in ('max_probability_error_pp','max_raw_preference_error_pp')),'RESUME_CONTROL_NONFINITE')
    A.need(accepted(native,limit) and shared_control_gate(base,limit)['usable_for_exploration'],'RESUME_CONTROL_REJECTED')
    return old,ranges


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--smoke-report',type=Path);ap.add_argument('--resume-control',type=Path);ap.add_argument('--seed',type=int);ap.add_argument('--plan',type=Path);ap.add_argument('--max-stages',type=int,default=2);ap.add_argument('--threads',type=int,default=4);ap.add_argument('--device',default='cuda',choices=['cuda','cpu']);ap.add_argument('--degree-cap',type=int,default=15,choices=[3,7,15,31]);ap.add_argument('--max-error-pp',type=float,default=3.);ap.add_argument('--candidate',choices=Q.CANDIDATES[1:],action='append');a=ap.parse_args(argv)
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';root.mkdir(parents=True);path=root/'report.json';r=dict(schema='nanojev.he09b.fast3.arithmetic.v1',status='RUNNING',production_modified=False,current_game_qualified=False,private_ingress_qualified=False,security_audit='NOT_PERFORMED',he_gpu_calls=0,bootstrap_calls=0,new_game_campaigns=0,full_vocabulary_projections=0,candidates=[],degree_cap=a.degree_cap,max_probability_error_pp=a.max_error_pp,sources={f:A.sha(HERE/f) for f in ('host.py','arithmetic.py','graph.py','cost.py')},dependency_sources={str(Path(m.__file__).relative_to(NANO)):A.sha(m.__file__) for m in (A,G,A.N,A.M,A.J)})
    save=lambda:A.H.save(path,r);save();reader=None
    try:
        A.need(0<=a.max_error_pp<=100,'ERROR_GATE');prior=A.load(a.resume_control) if a.resume_control else None
        source=A.choose_report(a.smoke_report or (Path(prior['source_report']) if prior else None))
        if prior and a.seed is None:a.seed=prior['seed']
        r.update(source_report=str(source),source_sha256=A.sha(source),historical_reference_only=True,source_replay_policy='HISTORICAL_HARNESS_REPLAY_ONLY');save()
        audit=A.matched_source_audit(A.load(source));r['matched_game_source_audit']=audit;r['matched_game_source_drift']={k:v for k,v in audit.items() if v['status']=='CHANGED'};save()
        sr,entry,world,stages,hashes=A.workload(source,a.seed,historical_source_audit=audit);A.need(A.sha(source)==r['source_sha256'],'MATCHED_REPORT_CHANGED_DURING_REPLAY');r.update(source_receipts=hashes,seed=entry['seed'],full_smoke_readouts=world['modelCalls'],historical_prompt_replay='PASS');save()
        ref=Path(sr['reference']);A.need(A.sha(ref)==sr['referenceSHA256'],'REFERENCE_DRIFT');reference,_,_,row,donor=A.K.load_evidence(ref);reader=reader_for(a,reference,donor,r);save()
        stages=[A.prune(s,row) for s in stages];encs=[A.encode(reader,s) for s in stages];contract=A.decision_contract(stages,encs,row,reader.identity);A.H.save(root/'decision-contract.json',contract);r.update(decision_contract_sha256=A.sha(root/'decision-contract.json'),decision_only_readouts=contract['required_readouts'],decision_only_groups=contract['unique_input_groups']);save()
        pp=a.plan or G.latest(ROOT.parent,'NJHE03/docker-*/report.json',{'PASS_FULL_GRAPH_NATIVE_DIFFERENTIAL'},field='compiler_status').parent/'compiled_backbone.json';p=G.plan_from_receipt(pp);weights=weights_for(reader,p);r.update(plan_sha256=A.sha(pp),donor_sha256=donor['deltaSHA256'],reference_sha256=A.sha(ref));save()
        cal,held=A.select_stages(stages,a.max_stages);selected=[cal,*held];encoded=[encs[next(i for i,v in enumerate(stages) if v is s)] for s in selected];grouped=[groups(s,e,p) for s,e in zip(selected,encoded)];r.update(calibration_readouts=len(cal['items']),calibration_groups=len(grouped[0]),heldout_readouts=sum(len(s['items']) for s in held),heldout_groups=sum(map(len,grouped[1:])),heldout_stages=[dict(stage=s['decision']['stage'],turn=s['decision']['turn'],actor=s['decision']['actor']) for s in held]);save()
        if a.resume_control:
            old,ranges=reuse_control(a.resume_control,r,a.max_error_pp)
            for k in ('fast3_control','calibration_reference','calibration_seconds','shared_graph_control'):
                r[k]=old[k]
            r.update(reused_control_report=str(a.resume_control.resolve()),reused_control_report_sha256=A.sha(a.resume_control),reused_control_readouts=old['native_control_readouts'],native_control_readouts=0,control_measurement='REUSED_B1_HISTORICAL')
            print('NJHE09B reuse verified B1 control and calibration ranges',flush=True)
        else:
            print('NJHE09B live Fast-3 FP16 selected-output control',flush=True);vals=[];sec=0
            for s,e in zip(held,encoded[1:]):
                v,t=A.evaluate(reader,s,e);vals.append(A.parity(s,v,row));sec+=t
            r['fast3_control']=summarize(vals,sec);r['native_control_readouts']=reader.calls;r['control_measurement']='FRESH';save();A.need(accepted(r['fast3_control'],a.max_error_pp),'LIVE_FAST3_CONTROL_DRIFT')
            print('NJHE09B capture calibration ranges',flush=True);collector=Q.Collector(reader.torch);policy=Q.Policy('M0',reader.torch,observe=collector);v,t=screen_graph(reader,p,weights,cal,grouped[0],policy,row);r['calibration_reference']=v;r['calibration_seconds']=t;ranges=collector.result();del collector,policy
        A.H.save(root/'ranges.json',ranges);r['ranges_sha256']=A.sha(root/'ranges.json');save()
        fixed=dict(linear_bounds={k:max(abs(v[0]),abs(v[1]),1e-8)*1.25 for k,v in ranges.items() if k.endswith('.linear_input')});fixed['constants']={k:1/math.sqrt(math.sqrt(v[0]*v[1])) for k,v in ranges.items() if k.endswith(('.first','.rest')) and not k.rsplit('.',1)[0].endswith('.gated')}
        try:fixed.update(Q.freeze(ranges,a.degree_cap))
        except Exception as e:r['polynomial_freeze_error']=f'{type(e).__name__}: {e}'
        A.H.save(root/'fixed-policy.json',fixed);r['fixed_policy_sha256']=A.sha(root/'fixed-policy.json');save()
        graphs=[x[3] for z in grouped[1:] for x in z]
        def run(kind):
            policy=Q.Policy(kind,reader.torch,fixed);vals=[];sec=0.;result=dict(kind=kind,status='BLOCKED')
            try:
                if kind in ('M6','M6q','M8'):A.need('attention' in fixed,'POLYNOMIAL_POLICY_UNAVAILABLE')
                if kind=='M6':A.need(not fixed.get('exp_policy_errors'),'EXP_POLICY_RANGE_BLOCKED')
                result['arithmetic_cost']=C.aggregate(graphs,p,kind,fixed)
                if a.device=='cuda':reader.torch.cuda.reset_peak_memory_stats()
                for s,g in zip(held,grouped[1:]):
                    v,t=screen_graph(reader,p,weights,s,g,policy,row);vals.append(v);sec+=t;print('NJHE09B',kind,s['decision']['stage'],round(t,3),'s',v['stage_agreement'],flush=True)
                result.update(summarize(vals,sec));result['range_diagnostics']=policy.diagnostics();result['range_escapes']=sum(x['outside'] for x in result['range_diagnostics'].values());result['decision_preserved']=accepted(result,a.max_error_pp)
                result['status']='PASS_DECISION_SCREEN' if result['decision_preserved'] else 'REJECT_DECISION_SCREEN'
                result['he_candidate']=kind in ('M6','M6q','M8') and result['decision_preserved'] and not result['range_escapes'];result['he_status']='POLYNOMIAL_CLEAR_SCREEN_ONLY' if result['he_candidate'] else 'NOT_ADMITTED';result['secret_rounding_required']=kind in ('M1','M2','M3','M4','M5')
                if a.device=='cuda':result['peak_gpu_bytes']=reader.torch.cuda.max_memory_allocated()
            except Exception as e:result.update(error=f'{type(e).__name__}: {e}',completed_stages=vals,clear_seconds=sec)
            finally:del policy;gc.collect();reader.assert_frozen();reader.torch.cuda.empty_cache() if a.device=='cuda' else None
            return result
        base=r['shared_graph_control'] if a.resume_control else run('M0');r['shared_graph_control']=base
        gate=shared_control_gate(base,a.max_error_pp);r['shared_graph_gate']=gate;save();A.need(gate['usable_for_exploration'],'SHARED_GRAPH_CONTROL_DRIFT')
        print('NJHE09B shared graph gate',gate['status'],flush=True)
        for kind in a.candidate or Q.CANDIDATES[1:]:
            print('NJHE09B START',kind,flush=True);candidate=run(kind)
            if 'stage_agreement' in candidate:
                candidate['orders_and_pairs_preserved']=matching_orders(candidate)
                candidate['max_error_delta_vs_shared_graph_pp']={k:candidate[k]-base[k] for k in ('max_probability_error_pp','max_raw_preference_error_pp')}
            r['candidates'].append(candidate);save()
        eligible=[x for x in r['candidates'] if x.get('he_candidate')];r['logical_depth_shortlist']=[x['kind'] for x in sorted(eligible,key=lambda x:(x['arithmetic_cost']['modeled_rns_levels_upper_bound'],x['arithmetic_cost']['counts'].get('polynomial_scalar_products',0)))];r['status']='PASS_CLEAR_ARITHMETIC_SCREEN' if eligible else 'FRONTIER_NO_FULL_POLYNOMIAL_CANDIDATE';return 0 if eligible else 1
    except Exception as e:r.update(status='BLOCKED',error=f'{type(e).__name__}: {e}');return 1
    finally:save();print('NJHE09B',r['status'],'REPORT',path,r.get('error',''),flush=True)
if __name__=='__main__':raise SystemExit(main())
