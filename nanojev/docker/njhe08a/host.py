"""NJHE08A: bandwidth gate on actual SC26A combined game smoke receipts only."""
from __future__ import annotations
import argparse, hashlib, json, sys, uuid
from datetime import datetime, timezone
from pathlib import Path
HERE=Path(__file__).resolve().parent;NANO=HERE.parents[1];sys.path[:0]=[str(NANO),str(HERE)]
from docker.njhe07b1 import decision_contract as D
from tools import nanojev_sc26a_execution_smoke as E
from docker.njhe08a.wire import Control, measure, need
S,A,H=E.S,E.A,E.H
HE=NANO.parent/'runtime/reports/nanojev-he'; SCHEMA='nanojev.sc26a.execution-smoke.v1'
PIN='c1899de289a04d12100db370d81485cdf75e47ca'; TOK='c25e44064ae1657c3bcc2e4b0b4b0b2205dfb8b5af8160ad77ce2cfc34d9d462'


def load(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def choose_report(explicit=None):
    if explicit:return Path(explicit).resolve()
    for p in sorted(E.ROOT.glob('*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True):
        try:r=load(p)
        except (OSError,ValueError):continue
        if r.get('plan',{}).get('schema')==SCHEMA and any(x.get('name')=='combined' for x in r.get('runs',[])):return p
    raise ValueError('NO_COMPLETED_COMBINED_GAME_SMOKE_RECEIPT: supply -SmokeReport; no head-reference or synthetic fallback')


def replay(path):
    r=load(path);p=r['plan'];need(p['schema']==SCHEMA,'NOT_SC26A_EXECUTION_SMOKE');runs=[v for v in r['runs'] if v['name']=='combined'];need(len(runs)==1,'COMBINED_GAME_RUN_MISSING')
    run=runs[0];row=r['configuredRow'];need(run['row']==row,'CONFIGURED_ROW_DRIFT');need(r['precheck']['status']==r['calibration']['status']=='PASS' and row['phaseGains']==r['calibration']['phaseGains'],'CALIBRATION_UNBOUND')
    m=r['identity'];need(m['model']=='Qwen/Qwen3-0.6B' and m['revision']==PIN and m['tokenizer']==TOK,'MODEL_IDENTITY')
    folder=path.parent/'combined';ds=run['decisions'];need(load(folder/'decisions.json')==ds and len(ds)==6*p['turns'] and run['game']['replayTransitions']==19*p['turns'],'GAME_RECEIPT_COVERAGE')
    # Historical scope: verify recorded prompts and actual decision replay. Show
    # code drift instead of claiming live qualification. Do not require UI sources.
    sources=r['runnerSources'];drift={}
    for f in ('nanojev_sc26a_execution_smoke.py','nanojev_sc25_game_smoke.py','nanojev_sc25b_temporal_smoke.py','nanojev_sc25a_single_round.py','nanojev_sc24d_scaled_pair_sampling.py','nanojev_sc24c_probability_modulation.py','nanojev_sc24_logit_pilot.py'):
        actual=sha(NANO/'tools'/f);old=sources.get(f)
        if actual!=old:drift[f]=dict(recorded=old,current=actual,status='NOT_RECORDED' if old is None else 'CHANGED')
    by={};pred=folder/'predictions.jsonl'
    if pred.exists():
        with pred.open(encoding='utf-8-sig') as f:
            for line in f:
                z=json.loads(line);by.setdefault(z['id'],[]).append(z)
    used=set();counts=[];contexts=[]
    for d in ds:
        phase=d['phase'];role=d['role'];need(phase==E.T.phase_at(d['round']-1,p['turns']) and len(d['stages'])==2,'STAGE_ROUTING_DRIFT')
        arms=E.stage_config('combined',role,p['institutionArms']);arms=arms if p['targetsPP'][phase] and S.active(row,phase) else ('off','off')
        anchor=d['incumbent'];need(d['appliedWinner'] in d['eligible'] and (d['securityEligible'] is None or d['appliedWinner'] in d['securityEligible']),'FRONTIER_DRIFT');before=len(contexts);reads=0
        for st,arm,name in zip(d['stages'],arms,('strategic','execution')):
            need(st['stage']==name and st['arm']==arm and st['anchor']==anchor,'STAGE_DRIFT');ps=[q for q in d['pairs'] if q['expressionStage']==name]
            need(len(ps)==st['sampledPairs'] and (arm!='off' or not ps),'PAIR_COVERAGE');results=[]
            for q in ps:
                ident=q['id'];need(ident not in used and Path(ident).name==ident and '/' not in ident and '\\' not in ident,'PAIR_IDENTITY');used.add(ident)
                cp=folder/'contexts'/f'{ident}.json';ctx=load(cp);case=ctx['case'];need(case['id']==ident and ctx['phase']==phase and case['role']==role and all(q[k]==v for k,v in case.items()),'CASE_DRIFT')
                prompts=S.prompts(case,ctx['context'],phase);need(all(ctx['prompts'][c]==[dict(W=w,forward=prompts[c][w,False],reverse=prompts[c][w,True]) for w in S.D.W] for c in S.CHANNELS),'PROMPT_RECEIPT_DRIFT')
                rows=by[ident];need(len(D.index(rows))==90,'SAMPLER_COVERAGE');pair=D.plan_pair(case,row,phase,arm,rows,q['aggregate']['arms'][arm],prompts);results.append(pair['selected']);reads+=pair['required_readouts']
                contexts.append(dict(decision=len(counts),stage=name,pair_id=ident,context_sha256=sha(cp),pair=pair))
            anchor=D.choose(results,anchor,arm);need(anchor==st['selected'] and anchor in st['eligible'],'STAGE_WINNER_DRIFT')
        need(anchor==d['appliedWinner'],'FINAL_DECISION_DRIFT');counts.append(dict(round=d['round'],actor=d['actor'],role=role,phase=phase,selected=anchor,pairs=len(contexts)-before,readouts=reads))
    need(set(by)==used and run['game']['modelCalls']==90*len(contexts)+(2 if contexts else 0),'SMOKE_CALL_ACCOUNTING')
    return dict(source_report_sha256=sha(path),predictions_sha256=sha(pred) if pred.exists() else None,source_drift=drift,source_status=r['status'],identity=m,decisions=counts,contexts=contexts)


def tokenizer():
    from tools import nanojev_ai15_native as N
    tok=N.reference_tokenizer();need(N.tok_signature(tok)==TOK,'TOKENIZER_IDENTITY');return tok


def evaluate(data,tok):
    control=Control();groups=[];decisions=[dict(d,plaintext_utf8_bytes=0,budget_bytes=0,control_total_bytes={},direct_seeded_embedding_bytes={}) for d in data['decisions']]
    for i,ctx in enumerate(data['contexts']):
        p=ctx['pair'];d=decisions[ctx['decision']]
        for indices in p['shared_input_groups']:
            rs=[p['readouts'][j] for j in indices];v=rs[0];q=v['prompt'];ids,labels=H.encode_choice(tok,q)
            need(labels==v['labelTokenIDs'] and H.digest(ids)==v['inputSHA256'] and H.digest(q)==v['promptSHA256'],'TOKENIZED_INPUT_DRIFT')
            need(all(z['prompt']==q and z['labelTokenIDs']==labels and z['inputSHA256']==v['inputSHA256'] for z in rs),'SHARED_INPUT_DRIFT')
            if v.get('sequence_tokens') is not None:need(len(ids)==v['sequence_tokens'],'TOKEN_LENGTH_DRIFT')
            g=measure(control,q,ids,labels,[z['level'] for z in rs],[z['reference_logits'] for z in rs]);g.update(decision=ctx['decision'],stage=ctx['stage'],pair_id=ctx['pair_id'],prompt_sha256=v['promptSHA256'],input_sha256=v['inputSHA256']);groups.append(g)
            d['plaintext_utf8_bytes']+=g['plaintext_utf8_bytes'];d['budget_bytes']+=g['budget_bytes']
            for k,x in g['control'].items():d['control_total_bytes'][k]=d['control_total_bytes'].get(k,0)+x['total_bytes']
            for k,x in g['direct'].items():d['direct_seeded_embedding_bytes'][k]=d['direct_seeded_embedding_bytes'].get(k,0)+x['seeded_one_polynomial_bytes']
        if (i+1)%10==0:print('NJHE08A smoke pairs',i+1,'of',len(data['contexts']),flush=True)
    total=sum(g['plaintext_utf8_bytes'] for g in groups);summary={}
    for k in ('utf8','utf8_deflate','token18','token18_deflate'):
        vals=[g['control'][k] for g in groups];size=sum(x['total_bytes'] for x in vals)
        summary[k]=dict(total_bytes=size,aggregate_ratio=size/total if total else None,max_ratio=max((x['ratio'] for x in vals),default=None),requests_over_budget=sum(not x['within_budget'] for x in vals),status='MEASURED_CONTROL_ONLY')
    direct={}
    for k in ('1','4','12','33','64'):
        vals=[g['direct'][k] for g in groups];direct[k]=dict(total_seeded_embedding_bytes=sum(x['seeded_one_polynomial_bytes'] for x in vals),requests_over_budget=sum(not x['seeded_embedding_ingress_within_budget'] for x in vals),token_only_requests_over_budget=sum(not x['seeded_token_ingress_within_budget'] for x in vals),status='STATIC_REPRESENTATION_ESTIMATE')
    return dict(unique_input_groups=len(groups),required_readouts=sum(d['readouts'] for d in decisions),plaintext_utf8_bytes=total,control_summary=summary,direct_summary=direct,decisions=decisions,groups=groups)


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('--smoke-report');args=ap.parse_args(argv)
    root=HE/'NJHE08A'/('run-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')+'-'+uuid.uuid4().hex[:6]);root.mkdir(parents=True)
    r=dict(schema='nanojev.he08a.game_smoke_wire.v1',status='RUNNING',model_calls=0,he_gpu_calls=0,bootstrap_calls=0,new_game_campaigns=0,production_modified=False,security_audit='NOT_PERFORMED',requester_specification=None,bandwidth_limit=10,scope='SC26A combined actual smoke decision receipts only; no precheck/control/restoration',private_conversion='NOT_IMPLEMENTED',wire_scope='reference application frames, excludes network transport framing; setup/rekey and HE response not measured',sources={f:sha(HERE/f) for f in ('host.py','wire.py')})
    try:
        path=choose_report(args.smoke_report);r['source_report']=str(path);data=replay(path);r.update({k:v for k,v in data.items() if k not in ('contexts','decisions')});r['comparisons']=len(data['contexts']);r['tokenizer_loads']=0
        tok=tokenizer() if data['contexts'] else None;r['tokenizer_loads']=int(tok is not None)
        result=evaluate(data,tok);H.save(root/'wire-measurements.json',result);r.update({k:v for k,v in result.items() if k not in ('groups','decisions')});r['measurements_sha256']=sha(root/'wire-measurements.json')
        r['techniques']={'direct_ckks':'REJECT_ON_SIZE_WHERE_STATIC_LAYOUT_EXCEEDS_BUDGET_NOT_GENERAL_CRYPTO_IMPOSSIBILITY','seeded_ckks':'STATIC_ONLY_NO_BACKEND_SUPPORT_ASSERTED','aes_gcm':'MEASURED_TRANSPORT_CONTROL_NOT_HE','aes_transciphering':'GRAYLIST_NO_EXACT_TOKEN_TO_EMBEDDING_ADAPTER','hera_rubato':'GRAYLIST_NO_EXACT_TOKEN_TO_EMBEDDING_ADAPTER','qualified_private_ingress':[]}
        r['status']='PASS_SMOKE_WIRE_SCREEN' if data['contexts'] else 'NO_NEURAL_WORK_REQUIRED'
    except Exception as exc:r.update(status='BLOCKED_SMOKE_WIRE_SCREEN',error=f'{type(exc).__name__}: {exc}')
    H.save(root/'report.json',r);print('NJHE08A',r['status'],'inputs',r.get('unique_input_groups'),'readouts',r.get('required_readouts'),'REPORT',root/'report.json',flush=True);return int(r['status'].startswith('BLOCKED'))

if __name__=='__main__':raise SystemExit(main())
