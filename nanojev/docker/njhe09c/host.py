"""NJHE09C1–C4: one bounded HE-native synthesis experiment on SC27M receipts."""
from __future__ import annotations
import argparse, hashlib, json, math, os, sys, time
from pathlib import Path
for key in ('OMP_NUM_THREADS','OPENBLAS_NUM_THREADS','MKL_NUM_THREADS'):os.environ.setdefault(key,'1')
import numpy as np
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];sys.path.insert(0,str(NANO))
from docker.njhe09a import host as A
from docker.njhe09c import synthesis as S,packed as P
ROOT=NANO.parent/'runtime/reports/nanojev-he/NJHE09C'

def save(path,obj):
    path=Path(path);tmp=path.with_suffix(path.suffix+'.tmp');tmp.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n',encoding='utf-8');tmp.replace(path)
def sha(path):return hashlib.sha256(Path(path).read_bytes()).hexdigest()

def choose_source(explicit):
    if explicit:return Path(explicit).resolve(),None
    # Prefer the exact completed NJHE09B research workload, not a different
    # seed or an accidentally selected calibration/control campaign.
    for p in sorted(ROOT.parent.glob('NJHE09B/run-*/report.json'),reverse=True):
        try:r=A.load(p);s=Path(r['source_report'])
        except (OSError,KeyError,ValueError):continue
        if r.get('status')=='FRONTIER_NO_FULL_POLYNOMIAL_CANDIDATE' and s.is_file():
            S.need(sha(s)==r['source_sha256'],'B_REFERENCE_REPORT_DRIFT');return s,r
    return A.choose_report(None),None

def load_workload(explicit):
    source,prior=choose_source(explicit);sr=A.load(source);digest=sha(source);ref=Path(sr['reference']);S.need(sha(ref)==sr['referenceSHA256'],'REFERENCE_DRIFT')
    reference,_,_,row,donor=A.K.load_evidence(ref);audit=A.matched_source_audit(sr);rows=[];blocks=[];man=[]
    seeds=[r['seed'] for r in sr['runs']];S.need(len(seeds)==len(set(seeds)) and len(seeds)>0,'SEED_MANIFEST')
    for seed in seeds:
        sr2,entry,world,stages,hashes=A.workload(source,seed,historical_source_audit=audit)
        S.need(sha(source)==digest,'MATCHED_REPORT_CHANGED_DURING_REPLAY')
        if prior and seed==prior['seed']:S.need(hashes==prior['source_receipts'],'B_REFERENCE_RECEIPT_DRIFT')
        stages=[A.prune(s,row) for s in stages];new,bb=S.samples(stages,row,A,seed);offset=len(rows)
        for b in bb:
            b['indices']=[i+offset for i in b['indices']];b['pairs']={k:[i+offset for i in v] for k,v in b['pairs'].items()}
        rows.extend(new);blocks.extend(bb);man.append(dict(seed=seed,receipts=hashes,world_readouts=world['modelCalls'],decision_readouts=sum(len(s['items']) for s in stages),paired_samples=len(new),stages=len(bb)))
    return rows,blocks,row,dict(source_report=str(source),source_sha256=digest,reference_sha256=sha(ref),donor_sha256=donor['deltaSHA256'],model_identity=reference['runtimeIdentity']['model'],matched_game_source_audit=audit,receipts=man,historical_reference_only=True,tokenizer_reexecution=False,exact_prompt_and_decision_receipt_replay=True,source_prior_b_used=prior is not None)

def split_info(blocks,idx,scope):
    return dict(scope=scope,sets={name:dict(samples=len(ii),stages=len(bb),pairs=sum(len(b['pairs']) for b in bb),seeds=sorted({b['seed'] for b in bb}),turns=sorted({b['stage']['decision']['turn'] for b in bb}),stage_identities=[dict(seed=b['seed'],turn=b['stage']['decision']['turn'],actor=b['stage']['decision']['actor'],stage=b['stage']['decision']['stage']) for b in bb]) for name,bb,ii in zip(('train','validation','test'),blocks,idx)})

def summary(m):return {k:v for k,v in m.items() if k not in ('stages','pair_rows')}

def retained_cerium_evidence():
    result={}
    for tag,schema,status in [('NJHE07A','nanojev.he07a.bootstrap_profile.v1','PASS_BOOTSTRAP_BOUNDARY_PROFILE'),('NJHE06A','nanojev.he06a.sc26a_battery.v1','PASS_SC26A_SELECTED_LOGIT_BATTERY')]:
        for p in sorted((ROOT.parent/tag).glob('run-*/report.json'),reverse=True):
            try:
                r=A.load(p)
                if r.get('schema')!=schema or r.get('status')!=status:continue
                if tag=='NJHE07A':measurements={k:{n:v[n] for n in ('run_call_median_seconds','load_seconds','worker_seconds')} for k,v in r['summary'].items()}
                else:
                    import statistics
                    groups=[g['worker_seconds'] for t in r['trials'] for g in t['groups']]
                    measurements=dict(packed_selected_logit_groups=len(groups),median_worker_seconds=statistics.median(groups))
                result[tag]=dict(report=str(p),sha256=sha(p),cerium_commit=r['cerium_commit'],measurements=measurements,scope='historical measured circuit timings, not comparable to this structured-input workload or per-primitive latency');break
            except (OSError,KeyError,ValueError,TypeError):continue
    return result

def cerium_static(rows,blocks):
    # One input ciphertext (even seeded and densely packed across the entire
    # comparison) is an optimistic lower-bound estimate for the retained
    # 12-limb, N=65536 CKKS representation, not a claim about all CKKS.
    size=65536*4*12
    ratios=[size/sum(rows[i]['plain_bytes'] for i in idx) for b in blocks for idx in b['pairs'].values()]
    return dict(profile='retained Cerium 32K slots, nominal 12 limbs; seeded one-polynomial ingress estimate',minimum_input_bytes=size,pairs=len(ratios),input_only_over_budget_pairs=sum(v>10 for v in ratios),minimum_ratio=min(ratios),maximum_ratio=max(ratios),status='REJECT_PROFILE_WIRE_SCREEN' if any(v>10 for v in ratios) else 'NOT_MEASURED',scope='optimistic static representation only, excludes response, keys and nonlinear factor inputs; no claim of smaller secure CKKS feasibility')

def live(n,private,plan,qx,rows,blocks,plan_path,timeout):
    layout=P.validate(plan);decoded=np.zeros((len(rows),layout['outputs']),dtype=float);out=[];wire=plain=0;setup=0.;start=time.perf_counter()
    with P.Session(n,plan,plan_path,timeout) as worker:
        setup=worker.setup_seconds
        for b in blocks:
            for ident,idx in b['pairs'].items():
                baseline=sum(rows[i]['plain_bytes'] for i in idx);S.need(P.wire_bytes(plan,len(idx))<=10*baseline,'WIRE_BUDGET');per=dict(pair=ident,seed=b['seed'],turn=b['stage']['decision']['turn'],stage=b['stage']['decision']['stage'],plaintext_prompt_bytes=baseline,request_bytes=0,response_bytes=0,requester_feature_capture_seconds=sum(rows[i].get('feature_seconds',0.) for i in idx),requester_basis_seconds=0.,requester_encrypt_seconds=0.,requester_decrypt_seconds=0.,worker_seconds=0.,exchange_seconds=0.,samples=len(idx),frames=0)
                for pos in range(0,len(idx),layout['lanes']):
                    take=idx[pos:pos+layout['lanes']];t=time.perf_counter();x=S.encode(plan,[rows[i] for i in take]);per['requester_basis_seconds']+=time.perf_counter()-t;S.need(np.array_equal(x,qx[take]),'LIVE_REQUESTER_ENCODING_DRIFT');t=time.perf_counter();frame=P.make_request(n,plan,x.tolist());per['requester_encrypt_seconds']+=time.perf_counter()-t
                    reply,elapsed=worker.exchange(frame);t=time.perf_counter();got,seconds=P.decode_response(n,private,plan,reply,len(take));per['requester_decrypt_seconds']+=time.perf_counter()-t
                    expected=S.clear_integer(plan,x);S.need(np.array_equal(np.asarray(got,dtype=np.int64),expected),'LIVE_PACKED_INTEGER_DIFFERENTIAL')
                    decoded[take]=np.asarray(got,dtype=float)/plan['scale']**2
                    per['request_bytes']+=len(frame);per['response_bytes']+=len(reply);per['worker_seconds']+=seconds;per['exchange_seconds']+=elapsed;per['frames']+=1
                size=per['request_bytes']+per['response_bytes'];S.need(size==P.wire_bytes(plan,len(idx)) and size<=10*baseline,'ACTUAL_WIRE_BUDGET');per['wire_ratio']=size/baseline;per['exact_integer']=True;wire+=size;plain+=baseline;out.append(per)
                with Path(plan_path).with_suffix('.live.jsonl').open('a',encoding='utf-8') as f:f.write(json.dumps(per,allow_nan=False)+'\n')
                print('NJHE09C encrypted',ident,'worker',round(per['worker_seconds'],3),'s','wire',size,'bytes',flush=True)
    return decoded,dict(status='PASS_EXACT_ENCRYPTED_COMPOSITION',pairs=len(out),samples=sum(x['samples'] for x in out),frames=sum(x['frames'] for x in out),requester_process_separate=True,security_isolation=False,worker_receives_private_key=False,worker_receives_plain_features=False,worker_bootstraps=0,worker_ct_ct_multiplications=0,request_and_response_bytes=wire,original_prompt_bytes=plain,aggregate_ratio=wire/plain,max_ratio=max(x['wire_ratio'] for x in out),key_setup_bytes=P.MODULUS_BYTES,public_plan_install_bytes=Path(plan_path).stat().st_size,worker_start_seconds=setup,requester_feature_capture_seconds=sum(x['requester_feature_capture_seconds'] for x in out),requester_basis_seconds=sum(x['requester_basis_seconds'] for x in out),requester_encrypt_seconds=sum(x['requester_encrypt_seconds'] for x in out),requester_decrypt_seconds=sum(x['requester_decrypt_seconds'] for x in out),worker_seconds=sum(x['worker_seconds'] for x in out),exchange_seconds=sum(x['exchange_seconds'] for x in out),wall_seconds=time.perf_counter()-start,per_pair=out,network_scope='binary application frames including encrypted response, no TLS/network headers, authentication/rekey not implemented',security_audit='NOT_PERFORMED')

def representative_validation(blocks):
    # Same complete pair identities for both output boundaries. Only the
    # smallest number of actual game pairs needed to cover the two stages.
    out=[]
    for kind in ('strategic','execution'):
        b=next(b for b in blocks if b['stage']['decision']['stage']==kind)
        ident,idx=next(iter(b['pairs'].items()));out.append(dict(b,pairs={ident:idx}))
    return out

def modeled_order(c):
    return (c['cost']['estimated_total_seconds'],c['cost']['max_wire_ratio'],c['validation']['max_probability_error_pp'],c['id'])

def steady_seconds(r):
    return sum(r[k] for k in ('requester_feature_capture_seconds','requester_basis_seconds','requester_encrypt_seconds','exchange_seconds','requester_decrypt_seconds'))

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--smoke-report',type=Path);p.add_argument('--max-error-pp',type=float,default=3.);p.add_argument('--frame-timeout',type=float,default=60.);p.add_argument('--max-live-pairs',type=int,default=64);p.add_argument('--live-finalists',type=int,default=3);p.add_argument('--no-encrypted',action='store_true');a=p.parse_args(argv)
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';root.mkdir(parents=True);path=root/'report.json';r=dict(schema='nanojev.he09c.synthesis.v1',status='RUNNING',production_modified=False,model_calls=0,new_game_campaigns=0,security_audit='NOT_PERFORMED',current_game_qualified=False,private_ingress_operationally_qualified=False,he_gpu_calls=0,bootstrap_calls=0,bandwidth_limit=10,probability_gate_pp=a.max_error_pp,unclipped_requested_shift_gate_pp=a.max_error_pp,candidates=[],phases={},source_hashes={f.name:sha(f) for f in HERE.glob('*.py')});persist=lambda:save(path,r);persist()
    try:
        S.need(0<=a.max_error_pp<=100 and 1<=a.frame_timeout<=600 and a.max_live_pairs>=1 and 1<=a.live_finalists<=8,'RESOURCE_OR_ACCURACY_LIMITS')
        rows,blocks,row,binding=load_workload(a.smoke_report);r['binding']=binding;r['paired_samples']=len(rows);r['original_decision_readouts']=sum(x['decision_readouts'] for x in binding['receipts']);r['original_full_smoke_readouts']=sum(x['world_readouts'] for x in binding['receipts']);r['pairs']=sum(len(b['pairs']) for b in blocks);r['stages']=len(blocks);r['scope']='actual SC27M Fast-3 selected-plus decision receipts; no Qwen inference, no gameplay modifications';r['feature_capture_seconds']=sum(x.get('feature_seconds',0.) for x in rows);persist()
        datasets={}
        for mode,(rr,bb) in [('margin',(rows,blocks)),('signal',S.signal_samples(rows,blocks))]:
            groups,idx,scope=S.split(rr,bb);v=S.vocabulary(rr,idx[0]);datasets[mode]=(rr,groups,idx,v);r.setdefault('splits',{})[mode]=split_info(groups,idx,scope)
        print('NJHE09C C1 actual primitive catalog',flush=True);rr,groups,idx,v=datasets['margin'];t=time.perf_counter();n,private=P.keypair();key_seconds=time.perf_counter()-t;first=np.rint(v['z'][idx[0],0]*S.SCALE).astype(int);ops=P.catalog(n,private,first.tolist());r['phases']['C1']=dict(status='PASS_ADDITIVE_PRIMITIVE_CATALOG',key_bits=n.bit_length(),keygen_seconds=key_seconds,primitives=ops,unsupported=['ciphertext×ciphertext multiplication','encrypted nonlinear functions','encrypted rounding'],cerium_profile_wire_screen=cerium_static(rows,blocks),retained_cerium_measurements=retained_cerium_evidence(),security='retained 2048-bit NJHE01 reference Paillier; equivalent security to other backends not established; no security audit or production claim');persist()
        print('NJHE09C C2/C3 compose and fit',flush=True);plans={};candidates=[];t=time.perf_counter()
        for mode,(rr,groups,idx,v) in datasets.items():
            train,val,test=idx;teacher=np.array([x['target'] for x in rr]);exact=S.evaluate(rr,groups[1],teacher,row,A,mode);S.need(S.accepted(exact,1e-6),'COMPRESSED_BOUNDARY_DRIFT')
            # Two controls: no neural modulation, and training-only constant.
            zeros=np.zeros_like(teacher);means=np.tile(teacher[train].mean(axis=0),(len(rr),1));r.setdefault('controls',{})[mode]=dict(exact_teacher_validation=summary(exact),zero_signal_or_margin_validation=summary(S.evaluate(rr,groups[1],zeros,row,A,mode)),training_constant_validation=summary(S.evaluate(rr,groups[1],means,row,A,mode)))
            for family in S.FAMILIES:
                for dim in S.DIMENSIONS:
                    terms=S.build_terms(v,train,family,dim)
                    for reg in S.RIDGES:
                        name=f'{mode}-{family}-{dim}-r{reg:g}';rec=dict(id=name,mode=mode,family=family,requested_terms=dim,ridge=reg)
                        try:
                            plan,qx=S.fit(v,train,terms,reg);plan['output_boundary']=mode;S.need(np.array_equal(qx,S.encode(plan,rr)),'PLAN_ENCODING_DRIFT');pred=S.clear(plan,qx);m=S.evaluate(rr,groups[1],pred,row,A,mode);cost=P.estimate(plan,groups[1],rr,ops);passed=S.accepted(m,a.max_error_pp) and cost['over_budget_pairs']==0
                            rec.update(status='PASS_VALIDATION_SCREEN' if passed else 'REJECT_VALIDATION_SCREEN',validation=summary(m),cost=cost,validation_feature_values_outside_training_bounds=int(v['clipped'][val][:,[v['keys'].index(k) for k in plan['features']]].sum()),feature_count=len(plan['features']),term_count=len(plan['terms']),requester_nonlinear=plan['requester_nonlinear'],plan_digest=hashlib.sha256(json.dumps(plan,sort_keys=True).encode()).hexdigest());plans[name]=(plan,qx,pred);candidates.append(rec)
                        except Exception as e:rec.update(status='BLOCKED_CANDIDATE',error=f'{type(e).__name__}: {e}');candidates.append(rec)
                    print('NJHE09C',mode,family,dim,'done',flush=True)
                r['candidates']=candidates;persist()
        r['phases']['C2']=dict(status='PASS_COMPOSITION_LANGUAGE',worker_primitives=['public-coefficient integer multiplication','encrypted addition','public bias','signed radix lane packing'],requester_basis=['linear','diagonal squares','pair products','cubes'],output_boundaries=['paired channel/W neutral margin plus directed contrast','direct selected-arm bounded signal'],fixed_point_scale=S.SCALE,source='actual prompt-visible structured context; no token embeddings or Qwen');r['phases']['C3']=dict(status='PASS_FIT_SCREEN',candidates=len(candidates),fit_seconds=time.perf_counter()-t,validation_passes=sum(x['status']=='PASS_VALIDATION_SCREEN' for x in candidates),selection='validation only; shortlist by modeled cryptographic cost, time up to live_finalists distinct plans on two complete validation pairs, choose fastest measured application path; no test labels used for selection');persist()
        # Freeze one winner before inspecting test labels. If none qualified,
        # expose only one closest exploratory head on test, not a test sweep.
        good=[c for c in candidates if c['status']=='PASS_VALIDATION_SCREEN'];evaluated=[c for c in candidates if c['id'] in plans];S.need(bool(evaluated),'NO_FITTED_COMPOSITION')
        validation_live=[];live_winner=None
        if good:
            chosen=min(good,key=modeled_order)
            if not a.no_encrypted:
                seen=set();finalists=[]
                # Deduplicate exact public plans (ridge label is not arithmetic).
                for c in sorted(good,key=modeled_order):
                    plan=plans[c['id']][0];sig=hashlib.sha256(json.dumps({k:v for k,v in plan.items() if k!='ridge'},sort_keys=True).encode()).hexdigest()
                    if sig in seen:continue
                    seen.add(sig);finalists.append(c)
                    if len(finalists)>=a.live_finalists:break
                for j,c in enumerate(finalists):
                    rec=dict(id=c['id'],status='BLOCKED');plan,qx,_=plans[c['id']];rr,groups,_,_=datasets[c['mode']];pp=root/f'validation-public-plan-{j+1}.json';save(pp,plan)
                    try:
                        selected=representative_validation(groups[1]);S.need(a.max_live_pairs>=len(selected),'LIVE_PAIR_BUDGET');print('NJHE09C validation HE finalist',c['id'],flush=True);_,result=live(n,private,plan,qx,rr,selected,pp,a.frame_timeout);rec.update(status='PASS_VALIDATION_HE_MECHANICS',steady_application_seconds=steady_seconds(result),plan_sha256=sha(pp),measurements=result)
                    except Exception as ex:rec.update(error=f'{type(ex).__name__}: {ex}')
                    validation_live.append(rec);r['validation_live_finalists']=validation_live;persist()
                passing=[v for v in validation_live if v['status']=='PASS_VALIDATION_HE_MECHANICS']
                if passing:
                    live_winner=min(passing,key=lambda v:(v['steady_application_seconds'],v['id']))['id'];chosen=next(c for c in good if c['id']==live_winner)
        else:chosen=min(evaluated,key=lambda c:(c['validation']['stage_count']-c['validation']['stage_agreement'],c['validation']['pairs']-c['validation']['pair_agreement'],max(c['validation']['max_probability_error_pp'],c['validation']['max_requested_shift_error_pp']),c['cost']['estimated_total_seconds'],c['id']))
        plan,qx,pred=plans[chosen['id']];mode=chosen['mode'];rr,groups,idx,v=datasets[mode];pp=root/'selected-public-composition.json';save(pp,plan);r['selected']=dict(id=chosen['id'],selection_status=('VALIDATION_ADMITTED_MEASURED_HE' if live_winner else 'VALIDATION_ADMITTED_MODELED_ONLY') if good else 'EXPLORATORY_ONLY_NO_VALIDATION_PASS',plan_sha256=sha(pp),candidate=chosen);persist()
        print('NJHE09C C4 held-out',chosen['id'],flush=True);m=S.evaluate(rr,groups[2],pred,row,A,mode);cost=P.estimate(plan,groups[2],rr,ops);save(root/'heldout-clear-decisions.json',m);teacher=np.array([x['target'] for x in rr]);r['heldout_controls']=dict(zero=summary(S.evaluate(rr,groups[2],np.zeros_like(teacher),row,A,mode)),training_constant=summary(S.evaluate(rr,groups[2],np.tile(teacher[idx[0]].mean(axis=0),(len(rr),1)),row,A,mode)));test_ok=S.accepted(m,a.max_error_pp) and cost['over_budget_pairs']==0;r['phases']['C4']=dict(status='PASS_HELDOUT_CLEAR' if good and test_ok else 'REJECT_HELDOUT_OR_VALIDATION',heldout=summary(m),test_feature_values_outside_training_bounds=int(v['clipped'][idx[2]][:,[v['keys'].index(k) for k in plan['features']]].sum()),cost=cost,encrypted_status='NOT_EXECUTED');persist()
        # Do not use held-out outcomes to select a different model. A rejected
        # model may still demonstrate encrypted mechanics on ONE TRAIN pair.
        live_groups=groups[2] if good and test_ok else [dict(groups[0][0],pairs={next(iter(groups[0][0]['pairs'])):next(iter(groups[0][0]['pairs'].values()))})]
        live_pairs=sum(len(b['pairs']) for b in live_groups);eligible=bool(good and test_ok)
        if a.no_encrypted:r['phases']['C4']['encrypted_status']='SKIPPED_BY_OPERATOR'
        elif good and not live_winner:r['phases']['C4']['encrypted_status']='BLOCKED_NO_LIVE_VALIDATION_FINALIST'
        elif live_pairs>a.max_live_pairs:r['phases']['C4']['encrypted_status']='BLOCKED_LIVE_PAIR_BUDGET'
        elif P.estimate(plan,live_groups,rr,ops)['over_budget_pairs']:r['phases']['C4']['encrypted_status']='REJECT_LIVE_WIRE_BUDGET'
        else:
            print('NJHE09C live packed HE',live_pairs,'pairs','held-out' if eligible else 'training mechanics only',flush=True);decoded,live_result=live(n,private,plan,qx,rr,live_groups,pp,a.frame_timeout);r['phases']['C4']['encrypted']=live_result;r['phases']['C4']['encrypted_status']='PASS_HELDOUT_ENCRYPTED' if eligible else 'PASS_TRAINING_MECHANICS_ONLY'
            if eligible:
                enc_m=S.evaluate(rr,groups[2],decoded,row,A,mode);save(root/'heldout-encrypted-decisions.json',enc_m);r['phases']['C4']['encrypted_decisions']=summary(enc_m);S.need(S.accepted(enc_m,a.max_error_pp),'ENCRYPTED_DECISION_DRIFT')
            persist()
        r['status']='PASS_HELDOUT_PACKED_COMPOSITION' if r['phases']['C4']['encrypted_status']=='PASS_HELDOUT_ENCRYPTED' else 'FRONTIER_NO_QUALIFIED_COMPOSITION' if not eligible else 'FRONTIER_ENCRYPTED_EXECUTION_PENDING';return 0 if r['status'].startswith('PASS') else 1
    except Exception as e:r.update(status='BLOCKED',error=f'{type(e).__name__}: {e}');return 1
    finally:persist();print('NJHE09C',r['status'],'REPORT',path,r.get('error',''),flush=True)

if __name__=='__main__':raise SystemExit(main())
