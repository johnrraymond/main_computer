"""NJHE09D: multi-campaign source-bound reconstruction; no automatic gameplay."""
from __future__ import annotations
import argparse, hashlib, json, os, sys, time
from pathlib import Path
for k in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):os.environ.setdefault(k,'1')
import numpy as np
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];sys.path.insert(0,str(NANO))
from docker.njhe09c import host as C,synthesis as S,packed as P
from docker.njhe09d import reconstruct as R
A=C.A;ROOT=C.ROOT.parent/'NJHE09D';HARVEST=ROOT/'harvest'
FAMILIES=('linear','quadratic','interaction','cubic');DIMENSIONS=(8,16,32,64);RIDGES=(.001,.03,.3);BITS=(8,16)

def prior_report(explicit=None):
    paths=[Path(explicit)] if explicit else sorted(C.ROOT.glob('run-*/report.json'),reverse=True)
    for p in paths:
        try:
            r=A.load(p);S.need(r['schema']=='nanojev.he09c.synthesis.v1','PRIOR_SCHEMA');ops=r['phases']['C1']['primitives'];b=r['binding'];S.need(r['phases']['C1']['status']=='PASS_ADDITIVE_PRIMITIVE_CATALOG','PRIOR_CATALOG');S.need(all(v['exact_integer'] for v in ops.values()),'PRIOR_PRIMITIVE');S.need(all(C.sha(Path(C.__file__).parent/k)==v for k,v in r['source_hashes'].items()),'PRIOR_C_SOURCE_DRIFT');return p,r
        except (OSError,ValueError,KeyError,TypeError):continue
    raise ValueError('NO_BOUND_NJHE09C_PRIMITIVE_REPORT')

def compatible(r,base):
    return all(r.get(k)==base.get(k) for k in ('referenceSHA256','nativeLaw','mathematicalSources','scenario','engine')) and all(r.get(k) is not None for k in ('nativeLaw','mathematicalSources'))

def harvest_workload(path,seed):
    # Same receipt contract as NJHE09A, but do not mislabel a single-world
    # collection as MATCHED_COMPLETE or fabricate comparison worlds.
    r=A.load(path);S.need(r['schema']=='nanojev.he09d.fast3-harvest.v1' and r['status'] in ('FAST3_COMPLETE','FAST3_PARTIAL'),'HARVEST_SCHEMA');audit=A.matched_source_audit(r)
    entry=next(x for x in r['runs'] if x['seed']==seed);world=next(w for w in entry['worlds'] if w['level']=='fast-3');profile=A.profile();S.need(world['scales']==list(A.SCALES) and world['requestsPerPair']==54 and world['requestedBatchWidth']==16 and world['executorSpec']==A.N.asdict(A.M.configurations()[2][1]),'FAST3_PROFILE_DRIFT')
    folder=path.parent/f'seed-{seed}'/'fast-3';pred=A.rows(folder/'predictions.jsonl');dec=A.rows(folder/'decisions.jsonl');by={A.key(z):z for z in pred};S.need(len(by)==len(pred)==world['modelCalls']==54*world['sampledPairs'],'PREDICTION_COVERAGE')
    stages=[];used=set();hashes={f:A.sha(folder/f) for f in ('predictions.jsonl','decisions.jsonl','report.json')};S.need(A.load(folder/'report.json')==world,'WORLD_REPORT_DRIFT')
    for d in dec:
        S.need(d['stage'] in ('strategic','execution') and bool(d['pairs']),'STAGE_ABI');items=[];contexts={}
        for old in d['pairs']:
            ident=old['id'];S.need(ident not in used and Path(ident).name==ident and '/' not in ident and '\\' not in ident,'PAIR_IDENTITY');used.add(ident);f=folder/'contexts'/f'{ident}.json';c=A.load(f);hashes[f'contexts/{ident}.json']=A.sha(f)
            S.need(c['case']['id']==ident and c['phase']==d['phase'] and c['profile']==json.loads(json.dumps(A.N.asdict(profile))) and all(old[k]==v for k,v in c['case'].items()),'CONTEXT_DRIFT');contexts[ident]=c
            for q,e in A.N.requests(c['case'],c['context'],c['phase'],profile):
                z=by.pop(A.key(e));S.need(A.H.digest(q)==z['promptSHA256'],'PROMPT_DRIFT');items.append(dict(index=len(items),request=(q,A.S.D.ARMS[e['arm']]),expected=z))
        S.need(len(items)==54*len(d['pairs']),'STAGE_READOUT_COUNT');stages.append(dict(decision=d,items=items,contexts=contexts))
    S.need(not by and len(used)==world['sampledPairs'],'EXTRA_RECEIPTS');return r,entry,world,stages,hashes

def inventory(prior,explicit,report):
    bind=prior['binding'];base_path=Path(bind['source_report']);S.need(C.sha(base_path)==bind['source_sha256'],'PRIOR_REFERENCE_DRIFT');base=A.load(base_path);ref=Path(base['reference']);S.need(C.sha(ref)==bind['reference_sha256']==base['referenceSHA256'],'REFERENCE_DRIFT');reference,_,_,row,donor=A.K.load_evidence(ref);S.need(donor['deltaSHA256']==bind['donor_sha256'] and reference['runtimeIdentity']['model']==bind['model_identity'],'TEACHER_DRIFT')
    prior_seeds={m['seed'] for m in bind['receipts']};prior_hashes={m['seed']:m['receipts'] for m in bind['receipts']}
    paths=[base_path,*map(Path,explicit)] if explicit else [base_path,*sorted(A.M.ROOT.glob('*/report.json')),*sorted(HARVEST.glob('*/report.json'))];paths=list(dict.fromkeys(p.resolve() for p in paths));accepted={};conflicts=set();log=report['inventory']=[]
    for p in paths:
        rec=dict(path=str(p),status='REJECT');log.append(rec)
        try:
            r=A.load(p);digest=C.sha(p);S.need(compatible(r,base),'INCOMPATIBLE_TEACHER_OR_LAW');S.need(r.get('engine')=='fp16','NOT_FP16');audit=A.matched_source_audit(r);S.need(C.sha(Path(r['reference']))==base['referenceSHA256'],'REFERENCE_DRIFT');rec.update(sha256=digest,source_audit=audit,seeds=[]);pending={};pending_conflicts=set()
            for run in r['runs']:
                seed=run['seed'];S.need(seed!=reference['plan']['seed'],'CALIBRATION_SEED_REUSE')
                if r['schema']=='nanojev.sc27m.matched-games.v1':_,_,world,stages,hashes=A.workload(p,seed,historical_source_audit=audit)
                else:_,_,world,stages,hashes=harvest_workload(p,seed)
                if seed in prior_hashes:S.need(hashes==prior_hashes[seed],'PRIOR_SEED_RECEIPT_CONFLICT')
                S.need(C.sha(p)==digest,'SOURCE_CHANGED');stages=[A.prune(s,row) for s in stages];rows,blocks=S.samples(stages,row,A,seed)
                sig=hashlib.sha256(json.dumps(hashes,sort_keys=True).encode()).hexdigest();sr=dict(seed=seed,pairs=sum(len(b['pairs']) for b in blocks),stages=len(blocks),readouts=world['modelCalls'],receipt_sha256=sig,receipts=hashes);rec['seeds'].append(sr)
                existing=pending.get(seed,accepted.get(seed))
                if existing:
                    if existing[0]!=sig:pending_conflicts.add(seed);sr['status']='CONFLICT'
                    else:sr['status']='DUPLICATE'
                else:pending[seed]=(sig,rows,blocks);sr['status']='ACCEPT'
            accepted.update(pending);conflicts.update(pending_conflicts);rec['status']='REPLAYED'
        except (OSError,ValueError,KeyError,TypeError,StopIteration) as e:rec['error']=f'{type(e).__name__}: {e}'
    S.need(not conflicts,'CONFLICTING_SEED_RECEIPTS:'+str(sorted(conflicts)));S.need(prior_seeds<=set(accepted),'MISSING_PRIOR_TEACHER_SEED');rr=[];bb=[]
    for seed,(_,rows,blocks) in sorted(accepted.items()):
        off=len(rr);rr.extend(rows);bb.extend(dict(b,indices=[i+off for i in b['indices']],pairs={k:[i+off for i in v] for k,v in b['pairs'].items()}) for b in blocks)
    report.update(binding=dict(prior_seeds=sorted(prior_seeds),reference_sha256=bind['reference_sha256'],donor_sha256=bind['donor_sha256'],model=bind['model_identity'],historical_only=True),evidence=dict(seeds=sorted(accepted),pairs=sum(len(b['pairs']) for b in bb),samples=len(rr),stages=len(bb)))
    return rr,bb,row,prior_seeds,base,reference,donor

def collect(base,reference,donor,row,seeds,turns,pairs,base_path):
    # Explicit opt-in only. Same original Fast-3 profile/selector and world
    # replay; no other reference worlds. Runtime drift is explicitly bounded.
    import threading
    from types import SimpleNamespace
    M=A.M;folder=HARVEST/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';folder.mkdir(parents=True);path=folder/'report.json';r=dict(schema='nanojev.he09d.fast3-harvest.v1',status='RUNNING',engine='fp16',scenario=base['scenario'],turns=turns,pairLimit=pairs,reference=base['reference'],referenceSHA256=base['referenceSHA256'],nativeLaw=M.S.B.S.law_hashes(),mathematicalSources=M.J.X.P.source_hashes()|M.J.X.source_hashes(),sources=M.K.source_identity()|{p.name:M.S.C.sha(p) for p in (Path(M.__file__),Path(M.N.__file__),Path(M.J.__file__),Path(M.L.__file__),Path(M.N.I.__file__))},runs=[]);C.save(path,r)
    try:
        S.need(compatible(r,base),'CURRENT_GAME_LAW_OR_MATH_DRIFT');args=SimpleNamespace(device='cuda',threads=4,scenario=base['scenario'],turns=turns,pairs=pairs);
        from docker.njhe09b.host import reader_for
        reader=reader_for(args,reference,donor,r);S.need(set(r['runtime_differences'])<={'runtime.packages.numpy'},'COLLECTION_RUNTIME_DRIFT');_,_,_,controls,_=A.workload(Path(base_path),historical_source_audit=A.matched_source_audit(base));_,chosen=A.select_stages(controls,2);r['live_control']=[]
        before=reader.calls
        for st in chosen:
            st=A.prune(st,row);values,_=A.evaluate(reader,st,A.encode(reader,st));m=A.parity(st,values,row);r['live_control'].append(m);S.need(m['stage_agreement'] and m['pair_agreements']==m['pairs'] and m['max_probability_error_pp']<=3 and m['max_raw_preference_error_pp']<=3,'COLLECTION_LIVE_CONTROL_DRIFT')
        r['live_control_readouts']=reader.calls-before;C.save(path,r);lock=threading.Lock();profile,spec,width=M.configurations()[2]
        for seed in seeds:
            args.seed=seed;sf=folder/f'seed-{seed}';sf.mkdir();g=M.J.Resident()
            try:initial=g.call('start',seed=seed,scenario=args.scenario)
            finally:g.close()
            C.save(sf/'initial.json',initial);before=reader.calls;world=M.J.run_world(sf/'fast-3','fast-3',args,initial,reader,lock,row,reference['plan']['targetsPP'],profile=(spec.precision,profile.mode,profile.scales),sampler_factory=lambda *a:M.N.Sampler(*a,profile,width,spec),selector=M.select)[0];S.need(reader.calls-before==world['modelCalls']>0,'HARVEST_CALL_COUNT');reader.assert_frozen();r['runs'].append(dict(seed=seed,worlds=[world]));C.save(path,r)
        r['status']='FAST3_COMPLETE'
    except BaseException as e:r.update(status='FAST3_PARTIAL' if r['runs'] else 'BLOCKED',error=f'{type(e).__name__}: {e}');raise
    finally:C.save(path,r)
    return path

def enrich(rows,blocks):
    contexts={(b['seed'],k):(b['stage']['decision']['phase'],v) for b in blocks for k,v in b['stage']['contexts'].items()};out=[]
    for r in rows:
        phase,c=contexts[r['seed'],r['pair']];started=time.perf_counter();f=R.enriched(c['case'],c['context'],phase,r['channel'],r['W'],A.S.D.scaled);out.append(dict(r,features=f,feature_seconds=time.perf_counter()-started))
    return out

def cost(plan,blocks,rows,ops):
    c=P.estimate(plan,blocks,rows,ops);med=lambda k:ops[k]['median_seconds'];mul=0
    for ws in plan['weights']:
        for w in ws:
            if w:mul+=med('worker_negative_public_mul_31bit' if w<0 else 'worker_public_mul_8bit' if w.bit_length()<=7 else 'worker_public_mul_16bit' if w.bit_length()<=15 else 'worker_public_mul_31bit')
    c['estimated_worker_seconds']=c['frames']*(mul+c['layout']['outputs']*med('worker_bias_encrypt')+sum(w!=0 for ws in plan['weights'] for w in ws)*med('worker_add'));c['estimated_total_seconds']=c['estimated_worker_seconds']+c['estimated_requester_crypto_seconds'];c['scope']='retained measured C primitive medians; negative coefficient conservative 31-bit cost; not live application timing';return c

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--prior-report');p.add_argument('--smoke-report',action='append',default=[]);p.add_argument('--collect-seeds',type=int,nargs='+');p.add_argument('--turns',type=int,default=3);p.add_argument('--pairs',type=int,default=4);p.add_argument('--no-encrypted',action='store_true');p.add_argument('--max-live-pairs',type=int,default=128);p.add_argument('--frame-timeout',type=int,default=60);a=p.parse_args(argv)
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';root.mkdir(parents=True);path=root/'report.json';r=dict(schema='nanojev.he09d.reconstruction.v1',status='RUNNING',production_modified=False,current_game_qualified=False,security_audit='NOT_PERFORMED',model_calls=0,new_game_campaigns=0,he_execution='NOT_RUN',candidates=[],probability_gate_pp=3.,bandwidth_limit=10,source_hashes={p.name:C.sha(p) for p in (Path(__file__),HERE/'reconstruct.py')});persist=lambda:C.save(path,r)
    try:
        pp,prior=prior_report(a.prior_report);ops=prior['phases']['C1']['primitives'];r['primitive_catalog']=dict(report=str(pp),sha256=C.sha(pp),reused=True,primitives=ops);rows,blocks,row,old,base,ref,donor=inventory(prior,a.smoke_report,r);persist();print('NJHE09D inventory',r['evidence'],flush=True)
        if a.collect_seeds:
            S.need(1<=len(a.collect_seeds)<=8 and len(set(a.collect_seeds))==len(a.collect_seeds) and not set(a.collect_seeds)&(set(r['evidence']['seeds'])|{ref['plan']['seed']}) and 3<=a.turns<=10 and 1<=a.pairs<=8,'COLLECTION_BOUNDS_OR_SEED_REUSE');r['collection_requested']=a.collect_seeds;persist();new=collect(base,ref,donor,row,a.collect_seeds,a.turns,a.pairs,prior['binding']['source_report']);hr=A.load(new);r['new_game_campaigns']=len(hr['runs']);r['model_calls']=hr['live_control_readouts']+sum(w['modelCalls'] for e in hr['runs'] for w in e['worlds']);rows,blocks,row,old,*_=inventory(prior,[*a.smoke_report,*[x['path'] for x in r['inventory'] if x['status']=='REPLAYED'],str(new)],r);persist()
        try:groups,idx=R.split(rows,blocks,old)
        except ValueError as e:r.update(status='FRONTIER_INSUFFICIENT_INDEPENDENT_EVIDENCE',error=str(e));return 1
        r['splits']=C.split_info(groups,idx,'HELD_OUT_CAMPAIGN_SEED');r['datasets']={};plans={};datasets={};r['controls']={};persist()
        for variant,rr0 in [('pooled',rows),('semantic',enrich(rows,blocks))]:
            for mode,(rr,bb) in [('margin',(rr0,blocks)),('signal',S.signal_samples(rr0,blocks))]:
                g,ix=R.split(rr,bb,old);train,val,test=ix;weight=R.weights(rr,train);v=R.vocabulary(rr,train,weight);tag=variant+'-'+mode;datasets[tag]=(rr,g,ix);teacher=np.array([x['target'] for x in rr]);S.need(S.accepted(S.evaluate(rr,g[1],teacher,row,A,mode),1e-6),'EXACT_TEACHER_DRIFT');zero=S.evaluate(rr,g[1],np.zeros_like(teacher),row,A,mode);r['controls'][tag]=dict(zero=C.summary(zero),training_constant=C.summary(S.evaluate(rr,g[1],np.tile(teacher[train].mean(axis=0),(len(rr),1)),row,A,mode)));r['datasets'][tag]=dict(train_collision=R.collisions(rr,train),features=v['keys'],train_pairs=sum(len(b['pairs']) for b in g[0]));
                for family in FAMILIES:
                    allterms=R.select_terms(v,train,weight,family,max(DIMENSIONS))
                    for dim in DIMENSIONS:
                        terms=allterms[:dim]
                        for ridge in RIDGES:
                            for bits in BITS:
                                name=f'{tag}-{family}-{dim}-r{ridge:g}-b{bits}';rec=dict(id=name,dataset=tag,mode=mode,family=family,terms=dim,coefficient_bits=bits,ridge=ridge)
                                try:
                                    plan,qx=R.fit(v,train,weight,terms,ridge,bits);plan['output_boundary']=mode;plan['requester_extractor']=variant+'-njhe09d-v1';S.need(np.array_equal(qx,S.encode(plan,rr)),'ENCODING_DRIFT');pred=S.clear(plan,qx);m=S.evaluate(rr,g[1],pred,row,A,mode);co=cost(plan,g[1],rr,ops);passed=S.accepted(m,3.) and co['over_budget_pairs']==0;rec.update(status='PASS_VALIDATION' if passed else 'REJECT_VALIDATION',validation=C.summary(m),cost=co,actual_terms=len(plan['terms']),feature_count=len(plan['features']),validation_range_escapes=int(v['clipped'][val][:,[v['keys'].index(k) for k in plan['features']]].sum()));plans[name]=(plan,pred)
                                except (ValueError,ArithmeticError,np.linalg.LinAlgError) as e:rec.update(status='BLOCKED_CANDIDATE',error=str(e))
                                r['candidates'].append(rec)
                        print('NJHE09D',tag,family,dim,flush=True)
                    persist()
        good=[c for c in r['candidates'] if c['status']=='PASS_VALIDATION'];evaluated=[c for c in r['candidates'] if c['id'] in plans];S.need(bool(evaluated),'NO_FITTED_MODEL');rank=lambda c:(c['validation']['stage_count']-c['validation']['stage_agreement'],c['validation']['pairs']-c['validation']['pair_agreement'],max(c['validation']['max_probability_error_pp'],c['validation']['max_requested_shift_error_pp']),c['cost']['estimated_total_seconds'],c['id']);chosen=min(good,key=lambda c:(c['cost']['estimated_total_seconds'],c['id'])) if good else min(evaluated,key=rank);plan,pred=plans[chosen['id']];rr,g,ix=datasets[chosen['dataset']];mode=chosen['mode'];public=root/'selected-public-composition.json';C.save(public,plan);r['selected']=dict(id=chosen['id'],validation_pass=bool(good),plan_sha256=C.sha(public));persist()
        m=S.evaluate(rr,g[2],pred,row,A,mode);teacher=np.array([x['target'] for x in rr]);S.need(S.accepted(S.evaluate(rr,g[2],teacher,row,A,mode),1e-6),'TEST_TEACHER_DRIFT');r['test']=C.summary(m);r['test_zero']=C.summary(S.evaluate(rr,g[2],np.zeros_like(teacher),row,A,mode));r['test_training_constant']=C.summary(S.evaluate(rr,g[2],np.tile(teacher[ix[0]].mean(axis=0),(len(rr),1)),row,A,mode));r['test_cost']=cost(plan,g[2],rr,ops);C.save(root/'heldout-clear-decisions.json',m);passed=bool(good) and S.accepted(m,3.) and r['test_cost']['over_budget_pairs']==0;persist()
        if not passed:r['status']='FRONTIER_NO_QUALIFIED_COMPOSITION';return 1
        if a.no_encrypted or sum(len(b['pairs']) for b in g[2])>a.max_live_pairs:r['status']='PASS_INDEPENDENT_CLEAR_ONLY';return 0
        n,private=P.keypair();qx=S.encode(plan,rr);decoded,live=C.live(n,private,plan,qx,rr,g[2],public,a.frame_timeout);r['encrypted']=live;r['he_execution']='PASS_EXACT_INTEGER';enc=S.evaluate(rr,g[2],decoded,row,A,mode);r['encrypted_decisions']=C.summary(enc);S.need(S.accepted(enc,3.),'ENCRYPTED_DECISION_DRIFT');r['status']='PASS_INDEPENDENT_PACKED_COMPOSITION';return 0
    except Exception as e:r.update(status='BLOCKED',error=f'{type(e).__name__}: {e}');return 1
    finally:persist();print('NJHE09D',r['status'],'REPORT',path,r.get('error',''),flush=True)
if __name__=='__main__':raise SystemExit(main())
