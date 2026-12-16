"""NJHE07B1: replay only the decision dependency closure. Zero new inference."""
from __future__ import annotations
import argparse,hashlib,json,statistics,sys,uuid
from datetime import datetime,timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1]
sys.path[:0]=[str(HERE),str(NANO)]
from decision_contract import S,A,H,P,stage_arms,required,index,plan_pair,selected,choose
REPORTS=NANO.parent/'runtime/reports'
HE=REPORTS/'nanojev-he';PLAY=P.ROOT
PIN='c1899de289a04d12100db370d81485cdf75e47ca'
CERIUM='6b487041f69bcd04fb2138b8be87635ddeb128d6'


def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def normalized(p):return hashlib.sha256(Path(p).read_bytes().replace(b'\r\n',b'\n')).hexdigest()
def check_identity(m):
    A.need(m['model']=='Qwen/Qwen3-0.6B' and m['revision']==PIN and m['tokenizer']=='c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462','MODEL_IDENTITY')


def config_from_plan(p):
    A.need(p['schema']=='nanojev.sc26a.play.v1','NOT_PLAY_REPORT')
    c=P.defaults();c.update(seed=p['seed'],scenario=p['scenario'],turns=p['turns'],mode=p['expressionMode'],pairsPerDecision=p['pairsPerDecision'],dials=p['dials'],targetsPP=p['targetsPP'],institutionArms=p['institutionArms'],manual=p['manualRoles'],assisted=p.get('assistedRoles',[]),clockMode=p.get('clockMode','rounds'),realtimeSeconds=p.get('realtimeSeconds',P.DEFAULT_RESPONSE_SECONDS),fogOfWar=p.get('fogOfWar',False))
    return P.validate(c)


def sources():
    files=['tools/nanojev_sc26a_play.py','tools/nanojev_sc26a_execution_smoke.py','tools/nanojev_sc25_game_smoke.py','tools/nanojev_sc25b_temporal_smoke.py','tools/nanojev_sc25a_single_round.py','tools/nanojev_sc24d_scaled_pair_sampling.py','tools/nanojev_sc24c_probability_modulation.py','tools/nanojev_sc24_logit_pilot.py']
    return {f:sha(NANO/f) for f in files}


def replay_play(path):
    r=load(path);p=r['plan'];config=config_from_plan(p);run=r['runs'][0];row=r['configuredRow']
    A.need(r['status']=='SIMULATION_COMPLETE' and len(r['runs'])==1 and run['name']=='play' and run['row']==row,'INCOMPLETE_PLAY_REPORT')
    drift={f:dict(expected=r['runnerSources'].get(Path(f).name),actual=h) for f,h in sources().items() if r['runnerSources'].get(Path(f).name)!=h}
    A.need(not drift,'PLAY_SOURCE_DRIFT: '+json.dumps(drift,sort_keys=True))
    A.need(all(row[k]==config['dials'][k] for k in config['dials']),'PLAY_DIAL_DRIFT')
    if P.needs_neural(config):
        check_identity(r['identity']);A.need(r['calibration']['status']=='PASS' and r['precheck']['status']=='PASS' and row['phaseGains']==r['calibration']['phaseGains'],'CALIBRATION_UNBOUND')
    folder=Path(path).parent/'play';ds=run['decisions'];A.need(load(folder/'decisions.json')==ds and len(ds)==6*config['turns'],'DECISION_RECEIPT_DRIFT')
    pred=folder/'predictions.jsonl';by={}
    if pred.exists():
        for line in pred.read_text(encoding='utf-8-sig').splitlines():
            z=json.loads(line);by.setdefault(z['id'],[]).append(z)
    pairs=[];used=set();decisions=[]
    for d in ds:
        phase=d['phase'];role=d['role'];arms=stage_arms(config,role,phase,row)
        A.need(phase==P.T.phase_at(d['round']-1,config['turns']) and len(d['stages'])==2,'STAGE_ROUTING_DRIFT')
        A.need(d['incumbent']==d['stages'][0]['anchor'] and d['appliedWinner'] in d['eligible'] and (d['securityEligible'] is None or d['appliedWinner'] in d['securityEligible']),'FRONTIER_DRIFT')
        recommended=d['incumbent'];stages=[]
        for stage,arm,name in zip(d['stages'],arms,('strategic','execution')):
            A.need(stage['stage']==name and stage['arm']==arm and stage['anchor']==recommended,'STAGE_DRIFT')
            ps=[v for v in d['pairs'] if v['expressionStage']==name];A.need(len(ps)==stage['sampledPairs'] and (arm!='off' or not ps),'PAIR_COUNT_DRIFT')
            results=[]
            for pair in ps:
                ident=pair['id'];A.need(ident not in used and Path(ident).name==ident and '/' not in ident and '\\' not in ident,'PAIR_IDENTITY');used.add(ident)
                ctx=load(folder/'contexts'/f'{ident}.json');case=ctx['case'];A.need(case['id']==ident and ctx['phase']==phase and case['role']==role and all(pair[k]==v for k,v in case.items()),'CASE_DRIFT')
                prompts=S.prompts(case,ctx['context'],phase)
                A.need(all(ctx['prompts'][c]==[dict(W=w,forward=prompts[c][w,False],reverse=prompts[c][w,True]) for w in S.D.W] for c in S.CHANNELS),'PROMPT_RECEIPT_DRIFT')
                rows=by[ident];A.need(len(index(rows))==90,'HISTORICAL_SAMPLER_COVERAGE')
                q=plan_pair(case,row,phase,arm,rows,pair['aggregate']['arms'][arm],prompts);pairs.append(q);results.append(q['selected'])
            recommended=choose(results,recommended,arm);A.need(recommended==stage['selected'] and recommended in stage['eligible'],'STAGE_WINNER_DRIFT')
            stages.append(dict(stage=name,arm=arm,anchor=stage['anchor'],selected=recommended,pairs=len(results)))
        A.need(recommended==d['neuralRecommendedIndex'],'RECOMMENDATION_DRIFT')
        decisions.append(dict(round=d['round'],actor=d['actor'],role=role,phase=phase,recommended=recommended,applied=d['appliedWinner'],stages=stages))
    A.need(set(by)==used and run['game']['modelCalls']==90*len(pairs)+(2 if pairs else 0),'PLAY_CALL_ACCOUNTING')
    return dict(origin='actual completed SC26A play receipts',source_report_sha256=sha(path),config=config,configured_row=row,identity=r['identity'],pairs=pairs,decisions=decisions,prior_calibration_required=P.needs_neural(config),historical_model_calls=run['game']['modelCalls'],head_evidence='NOT_MATCHED_TO_PLAY_RECEIPTS')


DECISION_FILES=('tools/nanojev_sc26a_execution_smoke.py','tools/nanojev_sc25b_temporal_smoke.py','tools/nanojev_sc25a_single_round.py','tools/nanojev_sc24d_scaled_pair_sampling.py','tools/nanojev_sc24c_probability_modulation.py','tools/nanojev_sc24_logit_pilot.py')


def decision_source_drift(expected):
    return {f:dict(expected=expected[f],actual=normalized(NANO/f)) for f in DECISION_FILES if normalized(NANO/f)!=expected[f]}


def archived_decision(r,stage,repeat,gain):
    matches=[d for d in r['decisions'] if (d['stage'],d['repeat'])==(stage,repeat)]
    A.need(len(matches)==1 and matches[0]['accepted'] is True,'ARCHIVED_DECISION_RECEIPT')
    rows=[v for v in matches[0]['fixed_gain_rows'] if v['gain']==gain]
    A.need(len(rows)==1 and rows[0]['agreement'] is True,'ARCHIVED_FIXED_GAIN_REQUIRED: use 1, 20, 33 or 89')
    return rows[0]


def verify_archived_arm(result,case,arm,archived,kind):
    actual=result['aggregate']['arms'][arm];expected=archived[kind]['aggregate']['arms'][arm]
    A.need(set(actual)==set(expected) and all(abs(actual[k]-expected[k])<=1e-12 for k in actual),'ARCHIVED_'+kind.upper()+'_DECISION_MATH_DRIFT')
    A.need(choose([result],case['xIndex'],arm)==archived[kind+'_winners'][arm],'ARCHIVED_'+kind.upper()+'_WINNER_DRIFT')


def replay_head(path,gain,context_file=None):
    r=load(path);m=r['native'];check_identity(m['identity'])
    A.need(r['status']=='PASS_SC26A_SELECTED_LOGIT_BATTERY' and r['cerium_commit']==CERIUM and len(m['rows'])==30 and m['native_model_calls']==182 and len(r['trials'])==4,'HEAD_RECEIPT_NOT_QUALIFIED')
    # Only the *decision arithmetic* and the historical projection are replayed.
    # A changed campaign wrapper does not transfer historical live qualification.
    expected=load(NANO/'docker/njhe06/source_manifest.json');A.need(m['source_sha256']==expected,'HEAD_SOURCE_MANIFEST_DRIFT')
    drift=decision_source_drift(expected)
    # Historical evidence and current checkout identity are distinct. For a
    # changed checkout, only replay an originally recorded fixed gain and
    # require both native and encrypted results to match independent receipts.
    archived_gain=gain in (1.,20.,33.,89.)
    A.need(not drift or archived_gain,'DECISION_ARITHMETIC_SOURCE_DRIFT: recorded fixed gain required: '+json.dumps(drift,sort_keys=True))
    changed=[f for f,h in expected.items() if normalized(NANO/f)!=h]
    row=S.configured_row(36,gain,S.DEFAULT_DIALS,'Explicit fixed-gain decision-only historical reference')
    # When the original native fixtures remain on disk, recover exact prompts
    # without tokenizing or running the model. A report alone has hashes only.
    candidate=Path(context_file) if context_file else Path(r.get('fixture_dir',''))/'selected-contexts.json'
    contexts={}
    if context_file or candidate.is_file():
        A.need(sha(candidate)==m['context_sha256'],'HEAD_CONTEXT_FILE_DIGEST')
        entries=load(candidate);contexts={v['stage']:v for v in entries}
        A.need(len(entries)==2 and set(contexts)=={'strategic','execution'},'HEAD_CONTEXT_FILE_COVERAGE')
    pairs=[];checks=[];seen=set()
    for stage in ('strategic','execution'):
        groups=[g for g in m['rows'] if g['stage']==stage];A.need(len(groups)==15,'HEAD_GROUP_COVERAGE')
        case=groups[0]['case'];phase=groups[0]['phase'];arm='plus'
        A.need(all(g['case']==case and g['phase']==phase for g in groups),'HEAD_CONTEXT_DRIFT')
        native=[z for g in groups for z in g['reads']];full=index(native);A.need(len(full)==90,'HEAD_READOUT_COVERAGE')
        from_full={c:{w:{a:statistics.mean((full[c,w,a,False]['logits'][0]-full[c,w,a,False]['logits'][1],full[c,w,a,True]['logits'][1]-full[c,w,a,True]['logits'][0])) for a in S.D.ARMS} for w in S.D.W} for c in S.CHANNELS}
        ref=S.evaluate(case,from_full,row,phase)['aggregate']['arms'][arm]
        prompts=None
        if contexts:
            c=contexts[stage];A.need(c['case']==case and c['phase']==phase,'HEAD_CONTEXT_FILE_DRIFT');prompts=S.prompts(case,c['context'],phase)
        q=plan_pair(case,row,phase,arm,native,ref,prompts);q['stage']=stage;pairs.append(q)
        for t in [t for t in r['trials'] if t['stage']==stage]:
            A.need((stage,t['repeat']) not in seen and t['repeat'] in (1,2),'HEAD_TRIAL_IDENTITY');seen.add((stage,t['repeat']))
            A.need(t['status']=='PASS_BATTERY_HEAD' and t['container_exit']==0 and t['bootstrap_calls']==t['intermediate_decryptions']==0 and t['manifest_sha256']==r['manifest_sha256'] and len(t['groups'])==15 and t['completed_nodes']==t['total_nodes']==15,'HEAD_TRIAL_REJECTED')
            by={g['fixture']:g for g in t['groups']};A.need(len(by)==15 and len({g['ciphertext_sha256'] for g in by.values()})==15,'HEAD_TRIAL_COVERAGE');out=[]
            for g in groups:
                a=by[g['fixture']];acc=a['accuracy'];A.need(a['fixture_sha256']==g['sha256'] and acc['accepted'] is True and acc['reference_logits']==[z['logits'] for z in g['reads']] and len(acc['logits'])==6,'HEAD_FIXTURE_DRIFT')
                out.extend(dict(z,logits=v) for z,v in zip(g['reads'],acc['logits']))
            ix=index(out);reduced=selected(case,row,phase,arm,[ix[k] for k in required(row,phase,arm)]);got=reduced['aggregate']['arms'][arm];error=abs(got['probabilityX']-ref['probabilityX'])*100
            same=choose([reduced],case['xIndex'],arm)==choose([q['selected']],case['xIndex'],arm);A.need(same and error<=2,'SELECTED_HEAD_DECISION_PARITY')
            if archived_gain:
                receipt=archived_decision(r,stage,t['repeat'],gain)
                verify_archived_arm(q['selected'],case,arm,receipt,'native')
                verify_archived_arm(reduced,case,arm,receipt,'encrypted')
            checks.append(dict(stage=stage,repeat=t['repeat'],selected_arm=arm,required_readouts=q['required_readouts'],probability_error_pp=error,winner_agreement=same,original_decision_receipt_verified=archived_gain))
    A.need(len(seen)==4,'HEAD_TRIAL_COVERAGE')
    return dict(origin='retained NJHE06A math-scout contexts, not an actual played trajectory',source_report_sha256=sha(path),identity=m['identity'],configured_row=row,pairs=pairs,decisions=[],prior_calibration_required=True,head_evidence='PASS_ARCHIVED_SELECTED_HEAD_DECISION_REPLAY',archived_checks=checks,changed_historical_sources=changed,decision_source_drift=drift,original_decision_receipts_verified=archived_gain,historical_model_calls=182,reference_current_source_identity='MISMATCH_HISTORICAL_REPLAY_ONLY' if drift else 'MATCHED_DECISION_FILES_ONLY',current_game_qualified=False)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);g=p.add_mutually_exclusive_group();g.add_argument('--play-report');g.add_argument('--head-report');g.add_argument('--head-reference',action='store_true');p.add_argument('--gain',type=float,default=33.);p.add_argument('--context-file',help='Optional original NJHE06A selected-contexts.json');a=p.parse_args(argv)
    root=HE/'NJHE07B1'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);root.mkdir(parents=True)
    report=dict(schema='nanojev.he07b1.decision_scope.v1',status='RUNNING',gpu_calls=0,model_calls=0,bootstrap_calls=0,production_modified=False,security_audit='NOT_PERFORMED',full_prompt_chain=None,requester_specification=None)
    try:
        path=Path(a.play_report or a.head_report) if a.play_report or a.head_report else None
        if path is None and not a.head_reference:
            candidates=sorted(PLAY.glob('*/report.json'),key=lambda f:f.stat().st_mtime,reverse=True)
            path=next((f for f in candidates if load(f).get('status')=='SIMULATION_COMPLETE'),None)
        reference=bool(a.head_report or a.head_reference or path is None)
        if path is None:
            candidates=sorted(HE.glob('NJHE06A/*/report.json'),key=lambda f:f.stat().st_mtime,reverse=True)
            path=next((f for f in candidates if load(f).get('status')=='PASS_SC26A_SELECTED_LOGIT_BATTERY'),None)
        A.need(path is not None,'NO_PLAY_OR_QUALIFIED_HEAD_REPORT')
        A.need(reference or not a.context_file,'CONTEXT_FILE_REQUIRES_HEAD_REFERENCE')
        if reference:
            report['decision_source_drift']=decision_source_drift(load(NANO/'docker/njhe06/source_manifest.json'))
        data=replay_head(path,a.gain,a.context_file) if reference else replay_play(path)
        pairs=data['pairs'];counts=sum(q['required_readouts'] for q in pairs);historical=90*len(pairs)
        contract=dict(schema='nanojev.he07b1.operational_decision_contract.v1',source_sha256=sources(),producer_sha256={f:sha(HERE/f) for f in ('host.py','decision_contract.py')},source_report=str(path.resolve()),**data,required_readouts=counts,historical_full_sampler_readouts=historical,excluded_readouts=historical-counts,
            excluded_from_decision_he=['opposite unused arm','inactive channels except phase neutral anchor','full-vocabulary mass','calibration/precheck replay','restoration checks','matched math campaigns','diagnostic separation statistics'],
            retained_requirements=['original supported mathematical/security frontier','configured arm and gain','all five W values','both option orders','phase neutral anchor','final-token A/B logits'],
            full_prompt_chain=None,requester_specification=None,lowering_status='BLOCKED_REQUIRED_LONG_PROMPT_LOWERING' if counts else 'NO_NEURAL_WORK_REQUIRED',historical_depth_references_not_operational=True,exact_prompt_text_available=all('prompt' in v for q in pairs for v in q['readouts']))
        H.save(root/'decision-contract.json',contract)
        report.update(status='PASS_DECISION_SCOPE_REFERENCE' if reference else 'PASS_ACTUAL_PLAY_DECISION_SCOPE',origin=data['origin'],source_report=str(path),contract_sha256=sha(root/'decision-contract.json'),contract=str(root/'decision-contract.json'),comparisons=len(pairs),required_readouts=counts,historical_full_sampler_readouts=historical,excluded_readouts=historical-counts,shared_input_groups=sum(len(q['shared_input_groups']) for q in pairs),sequence_lengths=sorted({v['sequence_tokens'] for q in pairs for v in q['readouts'] if v['sequence_tokens'] is not None}),exact_prompt_text_available=contract['exact_prompt_text_available'],lowering_status=contract['lowering_status'],head_evidence=data['head_evidence'],archived_checks=data.get('archived_checks',[]),changed_historical_sources=data.get('changed_historical_sources',[]),decision_source_drift=data.get('decision_source_drift',{}),original_decision_receipts_verified=data.get('original_decision_receipts_verified',False),reference_current_source_identity=data.get('reference_current_source_identity'),current_game_qualified=False if reference else None)
    except Exception as e:report.update(status='BLOCKED_DECISION_SCOPE',error=f'{type(e).__name__}: {e}')
    finally:H.save(root/'report.json',report);print('NJHE07B1',report['status'],'readouts',report.get('required_readouts'),'of',report.get('historical_full_sampler_readouts'),'REPORT',root/'report.json',flush=True)
    return int(not report['status'].startswith('PASS'))

if __name__=='__main__':raise SystemExit(main())
