"""One fixed historical supply-chain execution, with a deliberate interruption.
Not an autonomous campaign or a bundle valuation experiment. No neural inference.
"""
import argparse, hashlib, json, os, subprocess
from pathlib import Path
from tools import sc15b_executor as E
from tools.sc15a_bundles import supply_chain
from tools.nanojev_sc14a_industrial_diagnostic import read_campaign, digest, need
HERE=Path(__file__).resolve().parent


def game(op,state,**kw):
    p=subprocess.run(['node',str(HERE/'sc15b_bundle_bridge.js')],input=json.dumps(dict(op=op,state=state,variant='current',**kw),allow_nan=False),encoding='utf8',capture_output=True,timeout=300)
    need(p.returncode==0,'SC15B_GAME_REFUSED '+p.stderr[-6000:]);return json.loads(p.stdout)


def seal(root,i,state,e,event,previous):
    payload={'step':i,'state':state,'undertaking':e.snapshot(),'event':event,'previous':previous}
    h=digest(payload);dest=root/f'step-{i:04d}.json';tmp=dest.with_suffix('.tmp')
    need(not dest.exists(),'CHECKPOINT_EXISTS')
    with tmp.open('x',encoding='utf8') as f:
        json.dump({'payload':payload,'hash':h},f,allow_nan=False);f.flush();os.fsync(f.fileno())
    os.replace(tmp,dest)
    r=json.loads(dest.read_text(encoding='utf8'));need(digest(r['payload'])==h,'CHECKPOINT_DRIFT')
    return h,E.Execution.restore(r['payload']['undertaking'])


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--math',type=Path,required=True);p.add_argument('--root',type=Path,required=True);a=p.parse_args(argv)
    plan,_,records=read_campaign(a.math);need(plan['spec']['mathOnly'],'MATH_ARCHIVE_REQUIRED')
    # Admit only the examined historical case with its source/law bindings.
    need(hashlib.sha256(a.math.read_bytes()).hexdigest()=='421ec9ce8a1dc4940ebea16f8ea4acc6e5fb9550deecb0be8a75662f25d9f6eb','REFERENCE_ARCHIVE_DRIFT')
    from tools import nanojev_sc13a_experiment as A
    need(plan['law']==A.S.law_hashes() and plan['runtimeSources']==A.source_hashes(),'SOURCE_OR_LAW_DRIFT')
    need(hashlib.sha256((HERE/'sc14b_network_trade.js').read_bytes()).hexdigest()=='a044380e7024fd9f762efe590cf8a0cc7e1c8f2e1b92d47ead47eab07262ce0b','NETWORK_DRIFT')
    need(hashlib.sha256((HERE/'sc14b_network_flow.js').read_bytes()).hexdigest()=='6586f60d1a67a98606e0d4a8624de3618937fe918c50d7ec9961c44e7913bf01','FLOW_DRIFT')
    state,item=records[90];actor=item['decision']['actor'];polity=state['actors'][actor]['p'];start=state['t']
    b=supply_chain(state,polity,[13,14,15],'energy');need([s.key for s in b.stages if s.key]==['route:13:14:energy:','route:14:15:energy:'],'BUNDLE_DRIFT')
    e=E.authorize(b,{'commerce'});root=a.root.resolve();root.mkdir(parents=True,exist_ok=True);need(not any(root.iterdir()),'OUTPUT_NOT_EMPTY')
    i=0;previous=None
    def save(event):
        nonlocal i,previous,e
        previous,e=seal(root,i,state,e,event,previous);i+=1
    save({'type':'diagnostic-authorization','scope':'fixed intervention, not planner selection'})
    chosen=[];suspended=False;resumed=False
    for turn in range(start,start+3):
        while len(state['acted'])<len(state['actors']):
            current=(len(state['acted'])+state['t'])%len(state['actors']);v=game('legal',state,actor=current)
            if current==actor and turn==start+1:
                e=E.command(e,'interrupt','diagnostic interruption');save({'type':'interrupt'});suspended=True
            if current==actor and turn==start+2:
                e=E.command(e,'resume','diagnostic resumption');save({'type':'resume'});resumed=True
            token=E.propose(e,state,current,v);key=token['key'] if token['status']=='ready' else v['keys'][0]
            need(v['orders'][0]['k']=='wait','WAIT_DRIFT')
            if token['status']=='ready': chosen.append({'turn':turn,'key':key})
            r=game('apply',state,actor=current,key=key,keys=v['keys'],scores=[1 if k==key else 0 for k in v['keys']],stateHash=v['stateHash'])
            if token['status']=='ready': e=E.accept(e,token,state,r['state'],r['receipt'],r['afterHash'])
            state=r['state'];save({'type':'action','receipt':r['receipt'],'admission':token['status']})
        r=game('tick',state);state=r['state'];need(r['summary']['invariants'] is True,'TICK_INVARIANTS')
        f=game('flow',state,polity=polity)['flow'];e=E.observe_supply(e,state,f);save({'type':'tick','summary':r['summary'],'flow':f})
    need(suspended and resumed and [x['turn'] for x in chosen]==[start,start+2] and len(e.evidence)>=2,'EXECUTION_DRIFT')
    report={'status':'PASS_EXECUTION','scope':'diagnostic authorization; all unrelated actors wait; nominal coverage is not physical delivery proof','selected':chosen,'checkpoints':i,'finalTransient':e.transient(),'modelCalls':0,'lastHash':previous,'metrics':state['metrics']}
    (root/'summary.json').write_text(json.dumps(report,indent=2),encoding='utf8');print('SC15B',json.dumps(report),flush=True)

if __name__=='__main__': main()
