"""Retarget HE research to actual SC27M Fast-3 smoke receipts. Native quantization
screen only; no new game, HE execution, training or automatic production cutover."""
from __future__ import annotations
import argparse,gc,json,math,statistics,sys,time
from pathlib import Path
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];sys.path.insert(0,str(NANO))
from tools import nanojev_sc27m_matched_games as M
from docker.njhe08a.wire import Control,measure
from docker.njhe09a import quant as Q
N,J,K,H,S,A=M.N,M.J,M.K,M.H,M.S,M.A
ROOT=NANO.parent/'runtime/reports/nanojev-he/NJHE09A'
SCALES=(120,100,80)

def need(ok,msg):
    if not ok:raise ValueError(msg)
def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def rows(p):return [json.loads(s) for s in Path(p).read_text(encoding='utf-8-sig').splitlines() if s.strip()]
def sha(p):return S.C.sha(Path(p))
def key(z):return (z['id'],z['channel'],z['W'],z['reverse'],z['arm'])
def profile():return M.configurations()[2][0]

def choose_report(explicit):
    if explicit:return Path(explicit).resolve()
    for p in sorted(M.ROOT.glob('*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try:r=load(p)
        except (ValueError,OSError):continue
        if r.get('status')=='MATCHED_COMPLETE' and r.get('engine')=='fp16':return p
    raise ValueError('NO_COMPLETED_SC27M_FAST3_REPORT')

def matched_source_audit(report):
    # Only the outer matched-game harness manifest is considered here. The
    # independently bound SC27H reference and its core sources remain strict.
    out={}
    for mod in (M,N,J,M.L,N.I):
        f=Path(mod.__file__);recorded=report.get('sources',{}).get(f.name);current=sha(f)
        need(isinstance(recorded,str) and len(recorded)==64 and all(c in '0123456789abcdef' for c in recorded),'MATCHED_GAME_SOURCE_DRIFT:'+f.name+':MISSING_OR_INVALID_RECORDED_HASH')
        out[f.name]=dict(recorded=recorded,current=current,status='MATCH' if recorded==current else 'CHANGED')
    return out

def workload(path,seed=None,*,historical_source_audit=None):
    r=load(path);need(r['schema']=='nanojev.sc27m.matched-games.v1' and r['status']=='MATCHED_COMPLETE' and r['engine']=='fp16','NOT_FAST3_MATCHED_REPORT')
    audit=matched_source_audit(r)
    if historical_source_audit is None:
        for name,v in audit.items():need(v['status']=='MATCH','MATCHED_GAME_SOURCE_DRIFT:'+name)
    else:
        # NJHE09B historical research only: replay every recorded prompt and
        # validate the complete reduced decision contract before live screening.
        # This is not evidence that the changed source is equivalent.
        need(historical_source_audit==audit,'MATCHED_GAME_SOURCE_AUDIT_CHANGED')
    candidates=[x for x in r['runs'] if seed is None or x['seed']==seed];need(bool(candidates),'SEED_NOT_FOUND');entry=candidates[0]
    world=next(w for w in entry['worlds'] if w['level']=='fast-3');p=profile();need(world['scales']==list(SCALES) and world['requestsPerPair']==54 and world['requestedBatchWidth']==16 and world['executorSpec']==N.asdict(M.configurations()[2][1]),'FAST3_PROFILE_DRIFT')
    folder=path.parent/f'seed-{entry["seed"]}'/'fast-3';pred=rows(folder/'predictions.jsonl');dec=rows(folder/'decisions.jsonl');by={key(z):z for z in pred};need(len(by)==len(pred)==world['modelCalls']==54*world['sampledPairs'],'PREDICTION_COVERAGE')
    stages=[];used=set();hashes={f:sha(folder/f) for f in ('predictions.jsonl','decisions.jsonl','report.json')};need(load(folder/'report.json')==world,'WORLD_REPORT_DRIFT')
    for d in dec:
        need(d['stage'] in ('strategic','execution') and bool(d['pairs']),'STAGE_ABI');items=[];contexts={}
        for old in d['pairs']:
            ident=old['id'];need(ident not in used and Path(ident).name==ident and '/' not in ident and '\\' not in ident,'PAIR_IDENTITY');used.add(ident)
            f=folder/'contexts'/f'{ident}.json';c=load(f);hashes[f'contexts/{ident}.json']=sha(f);need(c['case']['id']==ident and c['phase']==d['phase'] and c['profile']==json.loads(json.dumps(N.asdict(p))),'CONTEXT_DRIFT');need(all(old[k]==v for k,v in c['case'].items()),'CASE_DRIFT');contexts[ident]=c
            for q,e in N.requests(c['case'],c['context'],c['phase'],p):
                z=by.pop(key(e));need(H.digest(q)==z['promptSHA256'],'PROMPT_DRIFT');items.append(dict(index=len(items),request=(q,S.D.ARMS[e['arm']]),expected=z))
        need(len(items)==54*len(d['pairs']),'STAGE_READOUT_COUNT');stages.append(dict(decision=d,items=items,contexts=contexts))
    need(not by and len(used)==world['sampledPairs'],'EXTRA_RECEIPTS')
    return r,entry,world,stages,hashes

def select_stages(stages,max_stages):
    # Disjoint, complete stages; calibrate on the smallest available stage
    # that leaves both actual decision types in the held-out set.
    need(max_stages>=2,'NEED_BOTH_STAGES');need(len(stages)>=3,'SMOKE_TOO_SHORT')
    eligible=[x for x in stages if {v['decision']['stage'] for v in stages if v is not x}=={'strategic','execution'}]
    need(bool(eligible),'MISSING_HELDOUT_STAGE');cal=min(eligible,key=lambda x:len(x['items']));pool=[x for x in stages if x is not cal];chosen=[]
    for kind in ('strategic','execution'):
        v=next(x for x in pool if x['decision']['stage']==kind);chosen.append(v)
    chosen.extend(x for x in pool if all(x is not v for v in chosen))
    return cal,chosen[:max_stages]

def required_item(z,row,phase):
    ch,arm=z['channel'],z['arm'];active=set(S.active(row,phase))
    return (arm=='neutral' and (ch=='phase' or ch in active)) or (arm=='plus' and ch in active)

def prune(st,row):
    return dict(st,items=[i for i in st['items'] if required_item(i['expected'],row,st['decision']['phase'])])

def parity(stage,values,row):
    d=stage['decision'];by={};raw=0.
    need(len(values)==len(stage['items']),'VALUE_COUNT')
    for i,v in zip(stage['items'],values):
        z=i['expected'];need(v['inputSHA256']==z['inputSHA256'] and v['labelTokenIDs']==z['labelTokenIDs'],'READOUT_IDENTITY');a,b=v['logits'];need(math.isfinite(a) and math.isfinite(b),'NONFINITE')
        raw=max(raw,abs(50*(math.tanh((a-b)/2)-math.tanh((z['logits'][0]-z['logits'][1])/2))))
        by.setdefault(z['id'],{})[z['channel'],z['W'],z['arm'],z['reverse']]=dict(z,logits=v['logits'])
    new=[];err=0.;pairs=0;actual=0
    for old in d['pairs']:
        c=stage['contexts'][old['id']]['case'];v=selected_plus(c,row,d['phase'],by[old['id']]);new.append(dict(c,aggregate={'arms':{'plus':v}}))
        ref=old['aggregate']['arms']['plus']['probabilityY'];p=v['probabilityY'];err=max(err,abs(p-ref)*100);pairs+=1;actual+=int((p>.5)==(ref>.5))
    choice=A.choose({p['yIndex']:p['yScore'] for p in new},d['anchor'],new,'plus')
    return dict(stage=d['stage'],turn=d['turn'],actor=d['actor'],selected=choice,reference=d['selected'],stage_agreement=choice==d['selected'],pair_agreements=actual,pairs=pairs,max_probability_error_pp=err,max_raw_preference_error_pp=raw)

def selected_plus(case,row,phase,rs):
    """Same SC27J three-scale evaluator, restricted to dependencies of plus."""
    active=S.active(row,phase);need(bool(active),'INACTIVE_RECORDED_STAGE')
    gain=row.get('phaseGains',{}).get(phase,row['gain']);p=case['mathProbabilityX'];samples=[]
    def margin(ch,w,a):
        f,b=rs[ch,w,a,False],rs[ch,w,a,True]
        return statistics.mean((f['logits'][0]-f['logits'][1],b['logits'][1]-b['logits'][0]))
    for w in SCALES:
        base=margin('phase',w,'neutral');weights={ch:float(row[phase if ch=='phase' else ch]) for ch in active}
        if row.get('channelGains'):
            z=base+statistics.mean(weights[ch]*row['channelGains'].get(phase if ch=='phase' else ch,gain)*(margin(ch,w,'plus')-margin(ch,w,'neutral')) for ch in active);g=1
        else:z=base+statistics.mean(weights[ch]*(margin(ch,w,'plus')-margin(ch,w,'neutral')) for ch in active);g=gain
        samples.append(S.D.readout(p,{'neutral':base,'plus':z},g)['plus']['signal'])
    return S.D.bounded_signal(p,statistics.mean(samples))

def decision_contract(stages,encs,row,identity):
    pairs=[];decisions=[];total=groups=0
    for st,enc in zip(stages,encs):
        d=st['decision'];active=set(S.active(row,d['phase']));new=[]
        for old in d['pairs']:
            rr=[];sub={};shared={}
            for i in st['items']:
                z=i['expected'];ch,w,arm,rev=z['channel'],z['W'],z['arm'],z['reverse']
                if z['id']!=old['id'] or not required_item(z,row,d['phase']):continue
                ids,labels=enc[i['index']];v=dict(channel=ch,W=w,arm=arm,level=i['request'][1],reverse=rev,inputSHA256=z['inputSHA256'],promptSHA256=z['promptSHA256'],labelTokenIDs=labels,sequence_tokens=len(ids),reference_logits=z['logits'],prompt=i['request'][0]);sub[ch,w,arm,rev]=z
                shared.setdefault((ch,w,rev),[]).append(len(rr));rr.append(v)
            for group in shared.values():
                first=rr[group[0]];need(all(all(rr[j][k]==first[k] for k in ('inputSHA256','promptSHA256','sequence_tokens','labelTokenIDs')) for j in group),'BRANCH_INPUT_DRIFT')
            c=st['contexts'][old['id']]['case'];got=selected_plus(c,row,d['phase'],sub);expected=old['aggregate']['arms']['plus'];need(all(abs(got[k]-expected[k])<1e-8 for k in got),'REDUCED_FAST3_MATH_DRIFT');chosen=dict(c,aggregate={'arms':{'plus':got}});new.append(chosen)
            pair=dict(case=c,phase=d['phase'],arm='plus',configured_row=row,required_readouts=len(rr),historical_full_sampler_readouts=54,readouts=rr,shared_input_groups=list(shared.values()),selected=chosen,required_output='final-token A/B logits only',full_vocabulary_mass=False,branch_boundary='last token after decoder block 13');pairs.append(pair);total+=len(rr);groups+=len(shared)
        need(A.choose({p['yIndex']:p['yScore'] for p in new},d['anchor'],new,'plus')==d['selected'],'REDUCED_FAST3_STAGE_DRIFT');decisions.append(dict(stage=d['stage'],actor=d['actor'],turn=d['turn'],selected=d['selected']))
    return dict(schema='nanojev.he09a.fast3.decision_contract.v1',origin='SC27M Fast-3 retained smoke',current_game_qualified=False,original_decision_receipts_verified=True,identity=identity,scales=list(SCALES),required_readouts=total,unique_input_groups=groups,pairs=pairs,decisions=decisions,full_vocabulary_mass=False,requester_specification=None)

def encode(reader,stage):
    out={};cache={}
    for i in stage['items']:
        q=i['request'][0];z=i['expected']
        if q not in cache:cache[q]=H.encode_choice(reader.tok,q)
        ids,lab=cache[q];need(H.digest(ids)==z['inputSHA256'] and lab==z['labelTokenIDs'],'TOKEN_DRIFT');out[i['index']]=(ids,lab)
    return out

def evaluate(reader,stage,encoded):
    # Identical Fast-3 precision, batch width, prompt order and residual
    # intervention; only selected A/B logits are evaluated. Neither arm
    # computes the full vocabulary or the unused negative intervention.
    torch=reader.torch;vals=[];start=time.perf_counter();spec=M.configurations()[2][1]
    for group in M.L.groups_for(stage['items'],encoded,spec,16):
        x,mask,last,labels,pairs,_=K.pack(reader,group,encoded);batch=len(group);idx=torch.arange(batch,device=reader.device)
        levels=[i['request'][1] for i in group]
        def hook(_m,_a,out):
            t=K.hidden(out);z=t.clone();level=torch.tensor(levels,device=t.device,dtype=t.dtype)[:,None];z[idx,last]=z[idx,last]+level*reader.delta.to(t.device,t.dtype)
            return (z,*out[1:]) if isinstance(out,tuple) else z
        handle=reader.layer.register_forward_hook(hook) if any(levels) else None
        try:
            with torch.inference_mode(),N.I.execution(reader,'fp16','default'):
                out=reader.model.model(input_ids=x,attention_mask=mask,use_cache=False,return_dict=True);last_hidden=out.last_hidden_state[idx,last];weight=reader.model.lm_head.weight
                if all(lab==pairs[0][1] for _,lab in pairs):
                    z=torch.nn.functional.linear(last_hidden,weight[labels[0]])
                else:z=torch.bmm(weight[labels],last_hidden.unsqueeze(-1)).squeeze(-1)
                values=z.float().cpu().tolist()
            vals.extend(dict(logits=v,inputSHA256=H.digest(ids),labelTokenIDs=lab) for v,(ids,lab) in zip(values,pairs));reader.calls+=batch
        finally:
            if handle:handle.remove()
    need(len(vals)==len(stage['items']),'READOUT_COUNT');return vals,time.perf_counter()-start

def wire_screen(stages,encs):
    control=Control();totals={};n=0;plain=0;worst={};over={};direct_over=0
    for st,enc in zip(stages,encs):
        groups={}
        for i in st['items']:
            z=i['expected'];g=groups.setdefault((z['id'],z['channel'],z['W'],z['reverse']),[]);g.append(i)
        for g in groups.values():
            need(len(g) in (1,2) and {i['request'][1] for i in g}<= {0,1} and any(i['request'][1]==0 for i in g),'ARM_COVERAGE');i=g[0];ids,lab=enc[i['index']];v=measure(control,i['request'][0],ids,lab,[i['request'][1] for i in g],[i['expected']['logits'] for i in g]);n+=1;plain+=v['plaintext_utf8_bytes'];direct_over+=int(not v['direct']['1']['seeded_token_ingress_within_budget'])
            for k,m in v['control'].items():totals[k]=totals.get(k,0)+m['total_bytes'];worst[k]=max(worst.get(k,0),m['ratio']);over[k]=over.get(k,0)+int(not m['within_budget'])
    return dict(groups=n,plaintext_bytes=plain,transport_controls={k:dict(ratio=v/plain,max_ratio=worst[k],over_budget=over[k]) for k,v in totals.items()},direct_one_limb_token_over_budget=direct_over,private_ingress_qualified=False)

def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--smoke-report',type=Path);ap.add_argument('--seed',type=int);ap.add_argument('--max-stages',type=int,default=2);ap.add_argument('--threads',type=int,default=4);ap.add_argument('--device',default='cuda',choices=['cuda']);ap.add_argument('--candidate',choices=Q.CANDIDATES,action='append');ap.add_argument('--plan-only',action='store_true');ap.add_argument('--compile-graph',action='store_true');ap.add_argument('--plan',type=Path);a=ap.parse_args(argv)
    root=ROOT/f'run-{time.strftime("%Y%m%dT%H%M%SZ",time.gmtime())}-{time.time_ns()%1000000000:09}';root.mkdir(parents=True);path=root/'report.json';r=dict(schema='nanojev.he09a.fast3.quantization.v1',status='RUNNING',production_modified=False,security_audit='NOT_PERFORMED',he_gpu_calls=0,new_game_campaigns=0,private_ingress_qualified=False,full_integer_he=False,candidates=[],sources={f:sha(HERE/f) for f in ('host.py','quant.py')});H.save(path,r)
    reader=None
    try:
        source=choose_report(a.smoke_report);source_report,entry,world,stages,hashes=workload(source,a.seed);r.update(source_report=str(source),source_sha256=sha(source),source_receipts=hashes,seed=entry['seed'],profile=N.asdict(profile()),full_smoke_readouts=world['modelCalls'],full_smoke_groups=world['modelCalls']//3);H.save(path,r)
        ref=Path(source_report['reference']);need(sha(ref)==source_report['referenceSHA256'],'REFERENCE_DRIFT');reference,_,_,row,donor=K.load_evidence(ref)
        from tools import nanojev_ai15_native as native
        from types import SimpleNamespace
        identity=reference['runtimeIdentity']['model']
        if a.plan_only:tok=native.reference_tokenizer()
        else:reader=N.load(a,reference,donor,'fp32');tok=reader.tok
        need(native.tok_signature(tok)==identity['tokenizer'],'TOKENIZER_DRIFT');stages=[prune(s,row) for s in stages];all_encs=[encode(SimpleNamespace(tok=tok),s) for s in stages]
        contract=decision_contract(stages,all_encs,row,identity);H.save(root/'decision-contract.json',contract);r.update(decision_contract_sha256=sha(root/'decision-contract.json'),decision_only_readouts=contract['required_readouts'],decision_only_groups=contract['unique_input_groups'],wire=wire_screen(stages,all_encs));H.save(path,r)
        if a.compile_graph or a.plan:
            from docker.njhe07b2 import host as graph
            pp=a.plan or graph.latest(ROOT.parent,'NJHE03/docker-*/report.json',{'PASS_FULL_GRAPH_NATIVE_DIFFERENTIAL'},field='compiler_status').parent/'compiled_backbone.json'
            g=graph.compile_contract(contract,graph.plan_from_receipt(pp));H.save(root/'decision-graph.json',g);r.update(graph_sha256=sha(root/'decision-graph.json'),graph_topology_sha256=sha(pp),graph_work=g['work'],graph_lowering_status='QUANTIZED_INTEGER_LOWERING_NOT_QUALIFIED');H.save(path,r)
        if a.plan_only:r['status']='PASS_FAST3_CONTRACT';return 0
        sites=Q.linear_sites(reader.model);cal,held=select_stages(stages,a.max_stages);encs=[all_encs[next(i for i,v in enumerate(stages) if v is s)] for s in [cal,*held]]
        r.update(calibration_readouts=len(cal['items']),heldout_readouts=sum(len(x['items']) for x in held),heldout_stages=[dict(stage=x['decision']['stage'],turn=x['decision']['turn'],actor=x['decision']['actor']) for x in held],comparison_scope='Fast-3 decision-only FP16 vs decision-only quantized; no full-vocab or minus-arm readouts');H.save(path,r)
        print('NJHE09A calibration on actual Fast-3 stage',len(cal['items']),flush=True)
        with Q.calibration(sites) as ranges:_,r['calibration_seconds']=evaluate(reader,cal,encs[0])
        scales=Q.fixed_scales(ranges,sites);del ranges;H.save(root/'public-activation-scales.json',scales)
        def screen(kind):
            vals=[];elapsed=0.;reader.torch.cuda.reset_peak_memory_stats()
            for st,enc in zip(held,encs[1:]):
                z,sec=evaluate(reader,st,enc);elapsed+=sec;vals.append(parity(st,z,row));print('NJHE09A',kind,st['decision']['stage'],round(sec,3),'s',vals[-1]['stage_agreement'],flush=True)
            return dict(stages=vals,seconds=elapsed,peak_gpu_bytes=reader.torch.cuda.max_memory_allocated(),stage_agreement=all(v['stage_agreement'] for v in vals),pair_agreement=sum(v['pair_agreements'] for v in vals),pairs=sum(v['pairs'] for v in vals),max_probability_error_pp=max(v['max_probability_error_pp'] for v in vals))
        r['control']=screen('fp16-fast3');need(r['control']['stage_agreement'] and r['control']['pair_agreement']==r['control']['pairs'],'FAST3_CONTROL_DRIFT');H.save(path,r)
        for kind in a.candidate or Q.CANDIDATES:
            result=dict(kind=kind,status='BLOCKED');start=time.perf_counter()
            try:
                with Q.install(sites,kind,scales) as q:
                    result['setup_seconds']=time.perf_counter()-start
                    # One warm batch, not a second calibration or game.
                    warm=dict(cal,items=cal['items'][:16]);_,result['warmup_seconds']=evaluate(reader,warm,encs[0]);q['checking'][0]=kind.endswith('fixed');result.update(screen(kind));result.update(audit=q['audit'],linear_sites=q['sites'],speedup=r['control']['seconds']/result['seconds'])
                    # Include clipping instrumentation in fixed-candidate timing; no extra inference pass.
                    if kind.endswith('fixed'):
                        result['clipping']={k:dict(clipped=int(v.item()),values=q['seen'][k]) for k,v in q['clip'].items()};result['timing_includes_clipping_diagnostics']=True
                    preserved=result['stage_agreement'] and result['pair_agreement']==result['pairs'];result['decision_preserved']=preserved
                    result['fixed_integer_candidate']=('ELIGIBLE_FOR_HE_ARITHMETIC_EXAMINATION' if preserved else 'REJECT_DECISION_DRIFT') if kind.endswith('fixed') else 'NOT_FIXED_PUBLIC_SCALE'
                    result['status']='PASS_NATIVE_SCREEN' if preserved and result['speedup']>1 else 'REJECT_NATIVE_SCREEN'
            except Exception as e:result['error']=f'{type(e).__name__}: {e}'
            finally:gc.collect();reader.torch.cuda.empty_cache();reader.assert_frozen()
            r['candidates'].append(result);H.save(path,r)
        r['fixed_integer_candidates']=[x['kind'] for x in r['candidates'] if x.get('fixed_integer_candidate')=='ELIGIBLE_FOR_HE_ARITHMETIC_EXAMINATION'];r['status']='PASS_NATIVE_QUANTIZATION_SCREEN' if any(x['status']=='PASS_NATIVE_SCREEN' for x in r['candidates']) else 'FRONTIER_NO_FASTER_DECISION_PRESERVING_CANDIDATE'
        return 0 if r['status'].startswith('PASS') else 1
    except Exception as e:r.update(status='BLOCKED',error=f'{type(e).__name__}: {e}');return 1
    finally:
        r['native_model_calls']=reader.calls if reader else 0;H.save(path,r);print('NJHE09A',r['status'],'REPORT',path,r.get('error',''),flush=True)
if __name__=='__main__':raise SystemExit(main())
