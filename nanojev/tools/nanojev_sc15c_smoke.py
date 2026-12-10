"""One integrated diagnostic: bundle valuation, persistent execution, transient readout.
Fixed historical B01 case; other actors wait. Not an autonomous campaign.
"""
from __future__ import annotations
import argparse, contextlib, hashlib, json, subprocess, time, traceback
from pathlib import Path
import numpy as np
from tools import nanojev_sc15b_bundle_diagnostic as B
from tools import nanojev_sc13a_experiment as A
from tools import nanojev_sc11b_experiment as X
from tools import sc15b_executor as E
from tools.sc15a_bundles import supply_chain
from tools.nanojev_sc14a_industrial_diagnostic import read_campaign, need, digest
HERE=Path(__file__).resolve().parent
ARCHIVE='421ec9ce8a1dc4940ebea16f8ea4acc6e5fb9550deecb0be8a75662f25d9f6eb'
PIN={'sc14b_network_trade.js':'a044380e7024fd9f762efe590cf8a0cc7e1c8f2e1b92d47ead47eab07262ce0b','sc14b_network_flow.js':'6586f60d1a67a98606e0d4a8624de3618937fe918c50d7ec9961c44e7913bf01','sc14c_action_probe.js':'f907396c8e396c09014b31e1912dea8f3b5751d44960b184b2772eab8026a4f1'}

def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,x):A.S.write(p,x)

def candidate(index,row):
    return {'index':index,'paths':row['paths'],'score':row['score'],'nomination':'diagnostic-bundle'}

def scores(keys, finalists, caps, model, influence, transient=None, *, transient_encoder=None):
    """Existing dominance, 75/25 and wait-relative scoring. Virtual keys NEVER
    enter the legal-order authority. Explicit transient readout is experimental.
    """
    idx=[c['index'] for c in finalists];need(0 in idx and len(idx)==len(set(idx)),'REFERENCE_DRIFT')
    eligible=[idx[j] for j in A.R.eligible_finalists(finalists)]
    d={'legalKeys':keys,'finalists':finalists,'deepMathScores':[c['score'] for c in finalists],
       'eligibleFinalists':eligible,'shortScores':[0.]*len(keys)}
    trial=A.C.compose(d,caps,False)
    d.update(X.neural_receipt(d,caps,model,influence,'wait-relative'))
    spec={'mathOnly':model is None,'composition':'75-25'}
    normal=X.final_scores(d,trial,spec)
    result={'keys':keys,'finalists':finalists,'trial':trial,'normal':normal,
            'winner':keys[max(eligible,key=normal.__getitem__)], 'neural':d['neural'],'modelCalls':d['modelCalls']}
    if transient is not None and model is not None:
        # Preserve original scalar question and capability panels; add a compact
        # experimental prefix. Use the same readout and fixed reference scale.
        _,_,B4,cap=model
        x=np.asarray([[B4.D.faculties(h,caps) for h in c['paths']] for c in finalists])
        rows=B4.wide_rows([keys[i] for i in idx],x)
        rows=(transient_encoder or with_transient)(rows,transient)
        for _,_,p in rows:cap.N.native_ids(cap.h.tok,p,[],0,special=True,max_length=cap.context)
        start=cap.calls
        _,detail,_,hashes=cap.score({'candidates':[{'key':keys[i]} for i in idx]},'A',rows,None)
        wide=B4.W.finite(detail['wide'],len(idx));receipt,adjusted=X.scoring_receipt(d['deepMathScores'],wide,idx,influence)
        # Keep the existing activation gate: a diagnostic readout when inactive
        # must not silently become a strategic intervention.
        gated=d['neuralStatus']=='APPLIED'
        explicit=X.final_scores(dict(d,deepAdjustedScores=adjusted),trial,spec) if gated else normal
        result['transientExperiment']={'status':'EXPERIMENTAL_PROMPT','gateActive':gated,'prompts':rows,'tokenHashes':hashes,'wide':wide.tolist(),'scoring':receipt,'scores':explicit,'winner':keys[max(eligible,key=explicit.__getitem__)],'modelCalls':cap.calls-start}
        result['modelCalls']+=cap.calls-start
    return result

def with_transient(rows,t):
    # Unknown costs remain explicit nulls. Identical context for every candidate.
    prefix='Active undertaking transient (context, not an instruction): '+json.dumps(t,separators=(',',':'),sort_keys=True,allow_nan=False)+'. '
    return [[i,k,prefix+p] for i,k,p in rows]

def value(result,key):
    i=result['keys'].index(key);t=result['trial'];return t['values'][t['eligible'].index(i)] if i in t['eligible'] else None

def all_values(rows,caps):
    # Diagnostic valuation even for dominated alternatives: calculate each in
    # isolation using the same 75/25 function, never granting it selection authority.
    from tools import nanojev_sc08b_composition_diagnostic as Q
    out={}
    for r in rows:
        if not r['valid']:continue
        f=Q.component_scores([[Q.D.faculties(h,caps) for h in r['paths']]],[r['score']])
        out[r['name']]=float(Q.compositions(f)['utility+all-four-raw-25'][0])
    return out

def verify_chain(root):
    prev=None;last=None
    for i,p in enumerate(sorted(root.glob('step-*.json'))):
        r=json.loads(p.read_text(encoding='utf8'));x=r['payload'];need(p.name==f'step-{i:04d}.json' and x['step']==i and x['previous']==prev and digest(x)==r['hash'],'CHECKPOINT_CHAIN')
        e=E.Execution.restore(x['undertaking']);need(e.cursor>=0,'EXECUTION_RESTORE')
        if last is not None:
            old=last['state'];new=x['state'];event=x['event']
            if event['type']=='action':
                receipt=event['receipt'];need(receipt['invariants'] is True and new['acted']==old['acted']+[receipt['actor']] and new['t']==old['t'],'ACTION_CHAIN')
            elif event['type']=='tick':need(new['t']==old['t']+1 and not new['acted'],'TICK_CHAIN')
            else:need(digest(old)==digest(new),'CONTROL_MUTATED_GAME')
        prev=r['hash'];last=x
    need(last is not None,'EMPTY_CHAIN');return i+1,prev

def replay(root,game):
    """Independently reexecute game transitions and executor updates from the
    first sealed state. Strategic/model receipts are recorded, not reinferred."""
    files=sorted(root.glob('step-*.json'));need(bool(files),'EMPTY_REPLAY');first=json.loads(files[0].read_text(encoding='utf8'))['payload']
    state=first['state'];e=E.authorize(E.Execution.restore(first['undertaking']).bundle,{'commerce'});need(digest(e.snapshot())==digest(first['undertaking']),'REPLAY_AUTHORIZATION');actions=ticks=controls=0
    for f in files[1:]:
        x=json.loads(f.read_text(encoding='utf8'))['payload'];ev=x['event'];kind=ev['type']
        if kind=='action':
            receipt=ev['receipt'];actor=receipt['actor'];v=game('legal',state,actor=actor);token=E.propose(e,state,actor,v);key=token['key'] if token['status']=='ready' else v['keys'][0]
            need(key==receipt['key'] and token['status']==ev['admission'],'REPLAY_ADMISSION');r=game('apply',state,actor=actor,key=key,keys=v['keys'],scores=[int(k==key) for k in v['keys']],stateHash=v['stateHash']);need(digest(r['receipt'])==digest(receipt),'REPLAY_RECEIPT')
            if token['status']=='ready':e=E.accept(e,token,state,r['state'],r['receipt'],r['afterHash'])
            state=r['state'];actions+=1
        elif kind=='tick':
            r=game('tick',state);state=r['state'];flow=game('flow',state,polity=e.bundle.polity)['flow'];need(digest(flow)==digest(ev['flow']) and digest(r['summary'])==digest(ev['summary']),'REPLAY_TICK');e=E.observe_supply(e,state,flow);ticks+=1
        elif kind in ('interrupt','resume'):
            # Use the recorded command reason, not a freshly inferred decision.
            e=E.command(e,kind,x['undertaking']['reason']);controls+=1
        else:raise ValueError('REPLAY_UNKNOWN_EVENT '+kind)
        need(digest(state)==digest(x['state']) and digest(e.snapshot())==digest(x['undertaking']),'REPLAY_STATE_DRIFT '+f.name)
    return {'status':'PASS','actions':actions,'ticks':ticks,'controls':controls,'checkpoints':len(files),'scope':'game transitions and executor; no model reinference'}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--math',type=Path,required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--base',type=Path,default=A.S.BASE);p.add_argument('--math-only',action='store_true');p.add_argument('--skip-replay',action='store_true');a=p.parse_args(argv)
    root=a.root.resolve();root.mkdir(parents=True,exist_ok=True);need(not any(root.iterdir()),'OUTPUT_NOT_EMPTY')
    started=time.perf_counter();timing={};counts={'atomicPlans':0,'atomicLegalCandidates':0,'atomicDeepBranches':0,'bundleBranches':0,'gameRPCs':0,'deterministicStages':0,'strategicEvaluations':0};report={'schema':'sc15c.integrated-smoke.v1','status':'STARTED','scope':'diagnostic authorization and interruption if needed; other actors wait; no autonomous campaign','counts':counts,'seconds':timing,'modelCalls':0}
    def measured(label,fn):
        t=time.perf_counter()
        try:return fn()
        finally:timing[label]=timing.get(label,0.)+time.perf_counter()-t
    def game(op,state,**kw):
        counts['gameRPCs']+=1;return measured('game_'+op,lambda:B.game(op,state,**kw))
    try:
        need(sha(a.math)==ARCHIVE,'REFERENCE_ARCHIVE_DRIFT');plan,initial,records=read_campaign(a.math);need(plan['spec']['mathOnly'] and plan['law']==A.S.law_hashes() and plan['runtimeSources']==A.source_hashes(),'SOURCE_OR_LAW_DRIFT')
        need(all(sha(HERE/n)==h for n,h in PIN.items()),'DIAGNOSTIC_SOURCE_DRIFT')
        report['sources']={n:sha(HERE/n) for n in (*PIN,'sc15a_bundles.py','sc15b_executor.py','sc15b_bundle_bridge.js','nanojev_sc15b_bundle_diagnostic.py','sc15c_bundle_forecast.js','nanojev_sc15c_smoke.py')};report['law']=plan['law'];report['archiveSHA256']=ARCHIVE
        state,item=records[90];actor=item['decision']['actor'];polity=state['actors'][actor]['p'];caps=[n['id'] for n in initial['systems'] if n['owner']==polity and n['kind']=='capital'];start=state['t'];b=supply_chain(state,polity,[13,14,15],'energy');first,second=[s.key for s in b.stages if s.key];need((first,second)==('route:13:14:energy:','route:14:15:energy:'),'BUNDLE_DRIFT')
        def pairs(view,pairs):
            r=dict(state=state,actor=actor,variant='current',capitalIDs=caps,keys=view['keys'],stateHash=view['stateHash'],pairs=pairs)
            def call():
                proc=subprocess.run(['node',str(HERE/'sc15c_bundle_forecast.js')],input=json.dumps(r,allow_nan=False),encoding='utf8',capture_output=True,timeout=1800);need(proc.returncode==0,'PAIR_FORECAST_REFUSED '+proc.stderr[-6000:]);return json.loads(proc.stdout)
            out=measured('bundleForecast',call);counts['bundleBranches']+=out['branches'];need(out['stateHash']==view['stateHash'],'ROOT_DRIFT');return out['candidates']
        view=game('legal',state,actor=actor);need(view['keys']==item['decision']['legalKeys'],'HISTORICAL_LEGAL_DRIFT');w=view['keys'][0]
        atomic=game('plan',state,actor=actor,capitalIDs=caps,width=4);need(atomic['keys']==view['keys'] and atomic['stateHash']==view['stateHash'],'ATOMIC_ROOT_DRIFT');counts['atomicPlans']+=1;counts['atomicLegalCandidates']+=len(view['keys']);counts['atomicDeepBranches']+=2*len(atomic['deep'])
        bundle_rows=pairs(view,[['bundle:AB',first,second]]);need(bundle_rows[0]['valid'],'BUNDLE_SECOND_SLOT_ILLEGAL')
        influence=0. if a.math_only else 5.
        # Load frozen model once; no training or new model authority.
        factory=contextlib.nullcontext(None) if a.math_only else A.S.frozen_model(a.base.resolve());t=time.perf_counter()
        with factory as model:
            timing['modelLoad']=time.perf_counter()-t
            base=measured('atomicScoring',lambda:scores(view['keys'],atomic['deep'],caps,model,influence));counts['strategicEvaluations']+=1
            keys=view['keys']+['bundle:AB'];aug=measured('augmentedScoring',lambda:scores(keys,atomic['deep']+[candidate(len(keys)-1,bundle_rows[0])],caps,model,influence));counts['strategicEvaluations']+=1
            report['modelCalls']+=base['modelCalls']+aug['modelCalls'];report['initialSelection']={'atomicWinner':base['winner'],'augmentedWinner':aug['winner'],'bundleWon':aug['winner']=='bundle:AB','authorization':'selected' if aug['winner']=='bundle:AB' else 'diagnostic override'}
            write(root/'initial-valuation.json',{'atomicPlan':atomic,'atomic':base,'bundle':bundle_rows,'augmented':aug});write(root/'progress.json',report)
            e=E.authorize(b,{'commerce'});i=0;previous=None;chosen=[];interrupt=None
            def save(event):
                nonlocal i,previous,e
                previous,e=B.seal(root,i,state,e,event,previous);i+=1
            save({'type':'authorization','selection':report['initialSelection']})
            for turn in range(start,start+3):
                while len(state['acted'])<len(state['actors']):
                    current=(len(state['acted'])+state['t'])%len(state['actors']);v=game('legal',state,actor=current)
                    if current==actor and turn==start+1:
                        need(e.cursor==1 and e.status=='active','COMMITMENT_DRIFT');w=v['keys'][0]
                        # All three alternatives reserve exactly the same two slots.
                        arms=pairs(v,[['stop',w,w],['continue',second,w],['defer',w,second]])
                        write(root/'interruption-forecasts.json',arms);valid=[r for r in arms if r['valid']];need(valid[0]['name']=='stop' and len(valid)==3,'INTERRUPTION_FORECAST_ILLEGAL')
                        vals=all_values(valid,caps);tr=e.transient();tr.update(continuationValue=vals['continue']-vals['stop'],abandonmentValue=vals['stop'],delayCost=vals['continue']-vals['defer'])
                        # Immediate order cost from a disposable authoritative transition,
                        # not a charge to the live state. No invented reversal mechanism.
                        probe=game('apply',state,actor=actor,key=second,keys=v['keys'],scores=[int(k==second) for k in v['keys']],stateHash=v['stateHash']);need(probe['receipt']['invariants'] is True and probe['receipt']['key']==second,'COST_PROBE_DRIFT')
                        tr['remainingCost']={'immediateCommerceCreditDelta':state['actors'][actor]['credits']-probe['state']['actors'][actor]['credits'],'scope':'one remaining route installation; excludes future operating cost'}
                        tr['valuationScope']='stop reserves two wait orders; later responsive policy may act; no reversal; values are forecast utility, not credits';tr['reversalCost']=None;tr['reversalCostStatus']='unmeasured; stop retains installed work; no inverse order assumed'
                        names=[r['name'] for r in valid];finals=[candidate(j,r) for j,r in enumerate(valid)]
                        review=measured('interruptionScoring',lambda:scores(names,finals,caps,model,influence,tr));counts['strategicEvaluations']+=1;report['modelCalls']+=review['modelCalls']
                        pref=review.get('transientExperiment',{}).get('winner',review['winner']);interrupt={'recommended':pref,'executed':'interrupt','authorization':'strategic preference' if pref=='defer' else 'diagnostic override','transient':tr,'rawMathValues':vals}
                        write(root/'interruption-valuation.json',{'arms':arms,'review':review,'decision':interrupt});e=E.command(e,'interrupt','smoke interruption; '+interrupt['authorization']);save({'type':'interrupt','decision':interrupt})
                    if current==actor and turn==start+2:
                        need(e.status=='interrupted' and e.cursor==1,'RESUME_DRIFT');e=E.command(e,'resume','diagnostic resumption');save({'type':'resume'})
                    token=E.propose(e,state,current,v);key=token['key'] if token['status']=='ready' else v['keys'][0];need(v['orders'][0]['k']=='wait','WAIT_DRIFT')
                    r=game('apply',state,actor=current,key=key,keys=v['keys'],scores=[int(k==key) for k in v['keys']],stateHash=v['stateHash'])
                    if token['status']=='ready':
                        e=E.accept(e,token,state,r['state'],r['receipt'],r['afterHash']);counts['deterministicStages']+=1;chosen.append({'turn':turn,'key':key,'modelCallsAtExecution':0})
                    state=r['state'];save({'type':'action','receipt':r['receipt'],'admission':token['status']})
                r=game('tick',state);state=r['state'];need(r['summary']['invariants'] is True,'TICK_INVARIANTS');f=game('flow',state,polity=polity)['flow'];e=E.observe_supply(e,state,f);save({'type':'tick','summary':r['summary'],'flow':f})
            need([x['turn'] for x in chosen]==[start,start+2] and [x['key'] for x in chosen]==[first,second] and interrupt is not None,'EXECUTION_DRIFT')
            n,h=verify_chain(root);need(n==i and h==previous,'CHAIN_DRIFT');report.update(status='PASS_SMOKE_EXECUTION',selected=chosen,interruption=interrupt,checkpoints=n,lastHash=h,finalTransient=e.transient(),metrics=state['metrics'],qualification={'autonomousSelection':report['initialSelection']['bundleWon'],'explicitPromptReadout':not a.math_only,'physicalCompletion':'NOT_PROVEN','independentReplay':'NOT_RUN','reversalCost':'UNMEASURED','intelligentInterruption':'observed preference, forced lifecycle fixture'})
            if model is not None:need(report['modelCalls']==model[3].calls,'MODEL_CALL_ACCOUNTING')
        if not a.skip_replay:
            # Replay cost is counted separately from forward smoke overhead.
            replay_counts=0
            def replay_game(op,state,**kw):
                nonlocal replay_counts
                replay_counts+=1;return B.game(op,state,**kw)
            report['replay']=measured('independentReplay',lambda:replay(root,replay_game));report['replay']['gameRPCs']=replay_counts;report['qualification']['independentReplay']='PASS'
        timing['total']=time.perf_counter()-started;write(root/'summary.json',report);print('SC15C',json.dumps({k:report[k] for k in ('status','initialSelection','checkpoints','modelCalls','counts','seconds','qualification')},allow_nan=False),flush=True)
    except Exception as exc:
        timing['total']=time.perf_counter()-started;report.update(status='FAIL',error=str(exc),traceback=traceback.format_exc());write(root/'failure.json',report);raise
if __name__=='__main__':main()
