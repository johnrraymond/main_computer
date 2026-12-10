"""SC15G: dynamic joint production objective, bounded diagnostic authorization.
Reuses the SC15B receipt executor, SC15E proposals, SC14B shared flow and
SC15F passive batching. No neural inference, no autonomous selection.
"""
from __future__ import annotations
import argparse, time, traceback, json
from dataclasses import replace
from pathlib import Path
from tools import sc15b_executor as E
from tools.sc15a_bundles import Bundle, order, observe, owned
from tools import nanojev_sc15f_dependency_diagnostic as F
from tools.nanojev_sc14a_industrial_diagnostic import need, digest
from tools.nanojev_sc15b_bundle_diagnostic import seal

ACTOR=17
OBJECTIVE={'polity':2,'target':15}
BRIDGE='sc15g_dependency_solver.js'
BUDGET={'maxStages':5,'maxHops':4,'maxEvaluations':256,'beamWidth':16,'maxPaths':128}


def new_objective(state,o):
    p,i=o['polity'],o['target'];need(owned(state,p,i),'TARGET_NOT_OWNED')
    return E.authorize(Bundle('production-objective',p,(observe('verify joint production and reserves',i),),(i,),f'Sustain full productive output at system {i}'),{'commerce'})


def replan(e,state,review,legal):
    """Replace only the unfinished realization under the original scope.
    Completed stages/evidence survive; revision invalidates outstanding tokens.
    No new objective, institution, cancellation or foreign control is authorized.
    """
    need(e.status=='active' and e.bundle.kind=='production-objective' and e.scope==('commerce',),'OBJECTIVE_SCOPE')
    need(review['objective']=={'polity':e.bundle.polity,'target':e.bundle.stages[-1].parameters[0]},'OBJECTIVE_DRIFT')
    p=e.bundle.polity; target=review['objective']['target'];done=e.bundle.stages[:e.cursor]
    need(all(s.key and E.route_present(state,p,*s.parameters) for s in done),'COMPLETED_ROUTE_LOST')
    choice=review['selected']; keys=choice['keys'] if choice else []
    need(not choice or (review['status'] in ('JOINT_NOMINAL_WITNESS','PARTIAL_JOINT_IMPROVEMENT') and not choice['otherCoverageLoss']),'INVALID_PROPOSAL')
    need(len(keys)==len(set(keys)) and all(k in legal['keys'] for k in keys),'LEGAL_REALIZATION_DRIFT')
    pending=[]
    for k in keys:
        kind,i,j,g,end=k.split(':');i,j=int(i),int(j)
        need(kind=='route' and end=='' and owned(state,p,i) and owned(state,p,j) and not E.route_present(state,p,i,j,g),'NON_DOMESTIC_OR_DUPLICATE_ORDER')
        pending.append(order(kind,i,j,g,'route installed in authoritative state'))
    stages=done+tuple(pending)+(observe('verify joint production and reserves',target),)
    nodes=tuple(sorted({target,*[i for s in stages if s.key for i in s.parameters[:2]]}))
    b=replace(e.bundle,stages=stages,protected_nodes=nodes)
    return e if b==e.bundle else replace(e,bundle=b,revision=e.revision+1,reason='unfinished realization revised at legal commerce opportunity')


def sample(before,after,evidence,flow,o):
    """Conservative output witness. Incoming output routes would confound
    inventory deltas, so refuse a physical claim if any exist. Actual output
    may be higher than the lower bound when output is shipped away.
    """
    p,i=o['polity'],o['target'];a,b=evidence['before'],evidence['after'];need(a['id']==b['id']==i,'EVIDENCE_TARGET')
    goods=[g for g,q in a['inputs'].items() if q>0];outputs={g:q for g,q in a['outputs'].items() if q>0}
    rows={r['g']:r for r in flow['network']['rows'] if r['id']==i}; coverage={g:min(1,max(0,rows[g]['q']+rows[g]['incoming']-rows[g]['outgoing']-rows[g]['fees'])/rows[g]['d']) if g in rows and rows[g]['d']>0 else None for g in goods}
    no_incoming=not any(r['j']==i and r['g'] in outputs for r in before['routes']+after['routes'])
    observed={g:b['stock'][g]-a['stock'][g] for g in outputs}
    flags={'fullOutputLowerBound':bool(outputs) and no_incoming and all(observed[g]>=q for g,q in outputs.items()),'stableCapacityAndRecipe':a['effectiveCapacity']==b['effectiveCapacity'] and a['inputs']==b['inputs'],'ownershipPreserved':a['owner']==b['owner']==p,'noBlockade':a['blockadedUntil']<=before['t'] and b['blockadedUntil']<=after['t'],'fleetPopulationPreserved':b['fleet']>=a['fleet'] and b['population']>=a['population'],'jointNominalFull':bool(goods) and all(v==1 for v in coverage.values())}
    # All positive-demand domestic stocks, plus nominal deficit rows. This is
    # not exact per-node shortage accounting; retain before/after for audit.
    reserves={f"{r['id']}:{r['g']}":{'before':before['systems'][r['id']]['stock'][r['g']],'after':after['systems'][r['id']]['stock'][r['g']],'demand':r['d'],'coverage':min(1,max(0,r['q']+r['incoming']-r['outgoing']-r['fees'])/r['d'])} for r in flow['network']['rows'] if r['d']>0}
    network_stocks={g:{'totalBefore':sum(n['stock'][g] for n in before['systems'] if n['owner']==p),'totalAfter':sum(n['stock'][g] for n in after['systems'] if n['owner']==p),'producers':{str(r['id']):{'before':before['systems'][r['id']]['stock'][g],'after':after['systems'][r['id']]['stock'][g]} for r in flow['network']['rows'] if r['g']==g and r['q']>0 and any(route['i']==r['id'] and route['g']==g for route in after['routes'])}} for g in goods}
    return {'turn':after['t'],'networkStocks':network_stocks,'inputs':a['inputs'],'outputExpected':outputs,'outputDelta':observed,'noIncomingOutputRoutes':no_incoming,'coverage':coverage,'flags':flags,'reserves':reserves,'targetStockBefore':a['stock'],'targetStockAfter':b['stock'],'metricsDelta':evidence['metricsDelta']}


def window_witness(samples):
    if len(samples)<3:return False
    w=samples[-3:]; first,last=w[0],w[-1]
    if not all(all(v for k,v in s['flags'].items() if k!='jointNominalFull') for s in w):return False
    if not all(w[j]['turn']==w[j-1]['turn']+1 and w[j]['inputs']==first['inputs'] for j in (1,2)):return False
    # Just-in-time delivery can sustain production with zero post-tick stock.
    # Require nondepletion across the observed window, not a fictional
    # mandatory buffer or nominal coverage guarantee.
    for g,q in first['inputs'].items():
        if q<=0:continue
        if last['targetStockAfter'][g]<first['targetStockBefore'][g]:return False
        a,b=first['networkStocks'][g],last['networkStocks'][g]
        if b['totalAfter']<a['totalBefore'] or set(a['producers'])!=set(b['producers']):return False
        if any(b['producers'][i]['after']<v['before'] for i,v in a['producers'].items()):return False
    return True


def compare(execution,control,o):
    a,b=execution['samples'],control['samples'];need([x['turn'] for x in a]==[x['turn'] for x in b],'CONTROL_TURN_DRIFT')
    target=o['target'];others=[]
    for x,y in zip(a,b):
        for k,r in x['reserves'].items():
            if int(k.split(':')[0])==target:continue
            c=y['reserves'].get(k)
            if c and (r['coverage']+1e-12<c['coverage'] or max(0,r['demand']-r['after'])>max(0,c['demand']-c['after'])):others.append({'turn':x['turn'],'row':k,'execution':r,'control':c})
    metrics={k:execution['metrics'][k]-control['metrics'][k] for k in ('shortages','production','populationLost','attrition','routeShipments','invalid')}
    # A separate bounded proxy, not a claim that exact node-level shortages
    # are known. Require no worsening over the entire observed run.
    stable=not others and all(metrics[k]<=0 for k in ('shortages','populationLost','attrition','invalid'))
    return {'metricsDelta':metrics,'otherDomesticReserveOrCoverageRegressions':others,'noDisplacementProxy':stable,'scope':'paired stock deficits, nominal coverage and aggregate shortages; exact node-level accounting not available'}


def run_case(initial,root,label,ticks,o=OBJECTIVE):
    root.mkdir(); actor=ACTOR; rpc=0; counts={'waitActions':0,'waitBlocks':0,'legalReviews':0,'routeOrders':0,'nominalEvaluations':0,'previewLegalCalls':0,'previewApplyCalls':0,'previewTicks':0,'ticks':0};elapsed={'solver':0.,'waitBlocks':0.,'routeApply':0.,'ticks':0.}
    def call(file,req,timing=None):
        nonlocal rpc
        rpc+=1;t=time.perf_counter();v=F.call(file,req)
        if timing:elapsed[timing]+=time.perf_counter()-t
        return v
    def current(s):return (s['t']+len(s['acted']))%len(s['actors'])
    def waits(s,count):
        need(0<count<=len(s['actors'])-len(s['acted']),'WAIT_BOUNDS');v=call(BRIDGE,{'op':'wait-block','state':s,'count':count},'waitBlocks');need(v['legalCalls']==v['applyCalls']==count and len(v['receipts'])==count and all(r['invariants'] is True and r['key']=='wait:-1:-1::' for r in v['receipts']),'WAIT_RECEIPTS');counts['waitBlocks']+=1;counts['waitActions']+=count;return v
    def run(mode):
        # Replay runs the same algorithm, compares every sealed state and event,
        # and ignores only solver timing (which is not decision evidence).
        s=json.loads(json.dumps(initial));e=new_objective(s,o);idx=0;previous=None;samples=[];selected=[];reviews=[];previewed=False;directory=root/('control' if mode=='control' else 'execution')
        if mode!='replay':directory.mkdir()
        def save(event):
            nonlocal idx,previous,e
            if mode=='replay':
                r=json.loads((directory/f'step-{idx:04d}.json').read_text(encoding='utf8'));payload=r['payload'];need(digest(payload)==r['hash'] and payload['step']==idx and payload['previous']==previous and digest(payload['state'])==digest(s) and digest(payload['event'])==digest(event) and digest(payload['undertaking'])==digest(e.snapshot()),'REPLAY_DRIFT '+str(idx));previous=r['hash'];e=E.Execution.restore(payload['undertaking'])
            else:previous,e=seal(directory,idx,s,e,event,previous)
            idx+=1
        save({'type':'diagnostic-authorization','case':label,'control':mode=='control'})
        for offset in range(ticks):
            while len(s['acted'])<len(s['actors']):
                who=current(s);remaining=len(s['actors'])-len(s['acted']);dist=(actor-who)%len(s['actors'])
                if mode=='control' or who!=actor or e.status!='active':
                    count=remaining if mode=='control' or e.status!='active' else min(dist,remaining)
                    v=waits(s,count);s=v['state'];save({'type':'wait-block','receipts':v['receipts']});continue
                v=call(BRIDGE,{'op':'review','state':s,'actor':actor,'objective':o,'budget':BUDGET,'preview':not previewed},'solver');review=v['review'];legal=v['legal'];counts['legalReviews']+=1;counts['nominalEvaluations']+=review['evaluations']+review['energySeedEvaluations'];review.pop('seconds');
                if 'nativePreview' in review:
                    previewed=True;pr=review['nativePreview'];counts['previewLegalCalls']+=pr['legalCalls'];counts['previewApplyCalls']+=pr['applyCalls'];counts['previewTicks']+=pr['tickCalls']
                reviews.append({'turn':s['t'],**review});e=replan(e,s,review,legal);save({'type':'review','review':review})
                token=E.propose(e,s,actor,legal)
                if token['status']=='ready':
                    k=token['key'];r=call('sc15b_bundle_bridge.js',{'op':'apply','variant':'current','state':s,'actor':actor,'key':k,'keys':legal['keys'],'scores':[int(x==k) for x in legal['keys']],'stateHash':legal['stateHash']},'routeApply');e=E.accept(e,token,s,r['state'],r['receipt'],r['afterHash']);s=r['state'];counts['routeOrders']+=1;selected.append({'turn':s['t'],'key':k,'admission':review['status']});save({'type':'action','receipt':r['receipt']})
                else:
                    need(token['status']=='await-evidence','EXECUTOR_REFUSED '+str(token));r=waits(s,1);s=r['state'];save({'type':'wait-block','receipts':r['receipts']})
            before=s;v=call(BRIDGE,{'op':'tick','state':s,'objective':o},'ticks');s=v['state'];counts['ticks']+=1;need(v['summary']['invariants'] is True,'TICK_INVARIANTS');x=sample(before,s,v['evidence'],v['flow'],o);samples.append(x)
            # Do not declare completion on nominal flow or an installation receipt.
            if mode!='control' and e.status=='active' and e.bundle.stages[e.cursor].key is None and window_witness(samples):e=E._advance(e,{'type':'three-tick-production-witness','samples':samples[-3:],'stateDigest':digest(s)})
            save({'type':'tick','summary':v['summary'],'evidence':v['evidence'],'sample':x})
        return {'selected':selected,'reviews':reviews,'samples':samples,'metrics':s['metrics'],'finalTransient':e.transient(),'checkpoints':idx,'lastHash':previous,'finalStateDigest':digest(s),'finalWindowWitness':window_witness(samples)}
    a=run('execution');b=run('replay');need(digest(a)==digest(b),'REPLAY_SUMMARY_DRIFT');c=run('control');comparison=compare(a,c,o);physical=a['finalWindowWitness'] and a['finalTransient']['status']=='completed';return {'case':label,'startTurn':initial['t'],'ticks':ticks,'execution':a,'control':c,'comparison':comparison,'qualification':{'replay':'PASS','physicalProductionWitness':physical,'noDisplacementProxy':comparison['noDisplacementProxy'],'exactNodeShortageAccounting':'NOT_AVAILABLE','autonomousSelection':'NOT_TESTED'},'gameRPCs':rpc,'workIncludingReplayAndControl':counts,'seconds':elapsed}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--sc15e',required=True,type=Path);p.add_argument('--root',required=True,type=Path);p.add_argument('--ticks',type=int,default=8,choices=range(4,13));a=p.parse_args(argv);root=a.root.resolve();root.mkdir(parents=True,exist_ok=True);need(not any(root.iterdir()),'OUTPUT_NOT_EMPTY');start=time.perf_counter();report={'schema':'sc15g.composable-production-smoke.v1','scope':'diagnostic authorization of bounded joint and partial improvements; passive unrelated actors; not autonomous strategy','status':'STARTED','modelCalls':0,'cases':[]}
    try:
        old,frames=F.read_archive(a.sc15e);need(all(F.sha(F.HERE/n)==h for n,h in (F.SOURCES|F.TRANSITIVE).items()),'SOURCE_DRIFT');need(all(F.sha(F.LAB/n)==h for n,h in F.LAW.items()),'LAW_DRIFT');report.update(sc15eSHA256=F.sha(a.sc15e),sourceCheckpointHash=old['execution']['lastHash'],law=F.LAW,sources={n:F.sha(F.HERE/n) for n in (*F.SOURCES,*F.TRANSITIVE,'sc15f_dependency_probe.js',BRIDGE,'nanojev_sc15g_dependency_smoke.py')},budget=BUDGET)
        # Separate initial states. The early case tests changing capacity; the
        # late case retains SC15E's installed energy network and ore starvation.
        for label,initial in [('pre-expansion',frames[0]['state']),('post-expansion',frames[-1]['state'])]:
            case=run_case(initial,root/label,label,a.ticks);F.write(root/(label+'.json'),case);report['cases'].append({k:v for k,v in case.items() if k not in ('execution','control')}|{'execution':{k:case['execution'][k] for k in ('selected','finalTransient','finalWindowWitness','checkpoints','lastHash','metrics')},'controlMetrics':case['control']['metrics'],'reviews':[{'turn':x['turn'],'status':x['status'],'initial':x['initial']['dependencies'],'selected':x['selected'],'evaluations':x['evaluations']+x['energySeedEvaluations'],'nativePreview':[{k:r[k] for k in ('keys','installed','outputGain','metricsDelta','regressions','admitted')} for r in x.get('nativePreview',{}).get('results',[])]} for x in case['execution']['reviews']]});F.write(root/'summary.json',report)
        qualified=[x['case'] for x in report['cases'] if x['qualification']['physicalProductionWitness'] and x['qualification']['noDisplacementProxy']];report.update(status='PASS_BOUNDED_PRODUCTION_WITNESS' if qualified else 'PASS_DEPENDENCY_EXECUTION_PRODUCTION_UNPROVEN' if any(x['execution']['selected'] for x in report['cases']) else 'PASS_DIAGNOSTIC_NO_ROUTE_EXECUTION',qualifiedCases=qualified,seconds=time.perf_counter()-start);F.write(root/'summary.json',report);print('SC15G',json.dumps(report,allow_nan=False),flush=True)
    except Exception as exc:
        report.update(status='FAIL',error=str(exc),traceback=traceback.format_exc(),seconds=time.perf_counter()-start);F.write(root/'failure.json',report);raise
if __name__=='__main__':main()
