"""SC15F: replay SC15E, diagnose changing dependencies, benchmark IPC reuse.
Read-only with respect to existing campaigns. No neural inference or strategy changes.
"""
from __future__ import annotations
import argparse, hashlib, json, re, subprocess, time, traceback, zipfile
from pathlib import Path
from tools.nanojev_sc14a_industrial_diagnostic import digest, need
from tools.sc15b_executor import Execution
HERE=Path(__file__).resolve().parent
LAB=HERE.parents[1]/'game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory'
LAST='6b89c9b5cbb018aebc1f3dcd3b6864a2e81865f7151a778a52641bd34722dcec'
MATH='421ec9ce8a1dc4940ebea16f8ea4acc6e5fb9550deecb0be8a75662f25d9f6eb'
BASELINE='4008a58feae0d24b5f0469fe280c9b9b01d01f0b10b85d73d652d358565177b9'
KEYS=['route:13:12:energy:','route:12:17:energy:','route:17:14:energy:']
LAW={'lab.js':'8394a8db1bc76c2fac4a9b2bbdc0fd140f96d1cbe0b391a012545ee52881c741','planning.js':'c9f23adf758b319a933605c0fa244410501553a58d3fc5d98575448e70c59128','policy.js':'324b73128bbc74f0c1041e7cf6a1482190e1d0d850893a6e369e8f8ee799aca2','foundry/competitive_authority.js':'393299e7cce81655f97f1baae221b662f19c5c78041d1374b3073e29247f3ace','../../decision.js':'f74aae9c91f46f12d8685721d542f82509e74ba316302a50a84d36d2c90452f0'}
SOURCES={'sc14b_network_flow.js':'6586f60d1a67a98606e0d4a8624de3618937fe918c50d7ec9961c44e7913bf01','sc14b_network_trade.js':'a044380e7024fd9f762efe590cf8a0cc7e1c8f2e1b92d47ead47eab07262ce0b','sc15a_bundles.py':'f6244ebf4408114f49fed4dd2b58844c17a60d6ecc9e184bd2e431fe14b1fc07','sc15b_executor.py':'53e826a68227addf9940cb500b83477a69425ac0ff8007eb87c9c24fd6fbe9c8','sc15b_bundle_bridge.js':'bc1f55b692b354928666aff4a923b6c0eeabe9138f27148d2974b381667c49f1','sc15d_objective.py':'2ad05e641e9cf49f5fbbd0fae10867bacdbec46ce70c8919702f0a84c09e1999','sc15e_supply_solver.js':'6895092eafc85e7581f7d4c7e0d11dc921b3caa062c2ad7a66f4da5a2d3e5aca','nanojev_sc15e_solver_smoke.py':'3a4dff06782aa53bd5f09bfb3f25bee1b3dceb76f066f21c66b59ad220323740'}
TRANSITIVE={'sc08b_transform_game.js':'43e8b0ced1a84c0ecfd1f30058dc8759d7330f466f843d73c1713dc306f2f8ec','sc13a_expanded_game.js':'5ba17209ed2dd8b2d382a0ea3b8a28b15d0a76d0af5d0d76bb09c4b1d377da67'}
def sha(p):return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def write(p,x):
    tmp=p.with_suffix('.tmp');tmp.write_text(json.dumps(x,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf8');tmp.replace(p)

def read_archive(path):
    with zipfile.ZipFile(path) as z:
        need(z.testzip() is None,'ZIP_INTEGRITY');names={n.replace('\\','/'):n for n in z.namelist()};need(len(names)==len(z.namelist()),'DUPLICATE_MEMBER')
        summary=json.loads(z.read(names['summary.json']));need(summary['schema']=='sc15e.objective-solver-smoke.v1' and summary['status']=='PASS_SOLVER_EXECUTION_PHYSICAL_UNPROVEN','SC15E_REPORT_TYPE')
        need(summary['mathSHA256']==MATH and summary['baselineSHA256']==BASELINE and summary['law']==LAW and summary['sources']==SOURCES,'SC15E_PROVENANCE')
        need(summary['executionCase']=='committed' and summary['realization']==KEYS,'SC15E_CASE_DRIFT')
        records=sorted(n for n in names if re.fullmatch(r'execution/step-\d{4}\.json',n));need(len(records)==145,'SC15E_CHECKPOINT_COUNT')
        frames=[];prev=None
        for i,n in enumerate(records):
            r=json.loads(z.read(names[n]));x=r['payload'];need(n==f'execution/step-{i:04d}.json' and x['step']==i and x['previous']==prev and digest(x)==r['hash'],'CHECKPOINT_CHAIN '+str(i));e=Execution.restore(x['undertaking']);need(e.bundle.polity==2,'POLITY_DRIFT');prev=r['hash'];frames.append(x)
        need(prev==LAST==summary['execution']['lastHash'] and summary['execution']['checkpoints']==len(frames),'FINAL_HASH_DRIFT')
        need(digest(frames[-1]['state']['metrics'])==digest(summary['execution']['metrics']),'FINAL_METRICS_DRIFT')
        need(digest(Execution.restore(frames[-1]['undertaking']).transient())==digest(summary['execution']['finalTransient']),'FINAL_TRANSIENT_DRIFT')
        later=json.loads(z.read(names['later-root.json']));need(digest(later['state'])==digest(frames[0]['state']),'ROOT_STATE_DRIFT')
        return summary,frames

def call(file,req):
    p=subprocess.run(['node',str(HERE/file)],input=json.dumps(req,allow_nan=False),encoding='utf8',capture_output=True,timeout=600);need(p.returncode==0,'NATIVE_REFUSAL '+p.stderr[-6000:]);return json.loads(p.stdout)

def wait_fixture(frames):
    # Longest contiguous recorded passive wait block, max six to limit old IPC cost.
    blocks=[];block=[]
    for i,f in enumerate(frames[1:],1):
        if f['event']['type']=='action' and f['event']['receipt']['key'].split(':')[0]=='wait':block.append(i)
        elif block:blocks.append(block);block=[]
    if block:blocks.append(block)
    need(bool(blocks),'NO_WAIT_FIXTURE');b=max(blocks,key=len)[:6];return frames[b[0]-1]['state'],[frames[i] for i in b]

def ipc_benchmark(frames):
    s,expected=wait_fixture(frames);n=len(expected);runs=[]
    # Alternating order, three paired observations. Each still retrieves fresh legal orders.
    for pair in range(3):
        row={}
        for method in (('separate','batch') if pair%2==0 else ('batch','separate')):
            t=time.perf_counter();state=s;receipts=[]
            if method=='batch':
                x=call('sc15f_dependency_probe.js',{'op':'wait-block','state':state,'count':n});state=x['state'];receipts=x['receipts'];need(x['legalCalls']==x['applyCalls']==n,'BATCH_AUTHORITY_COUNT')
            else:
                for _ in range(n):
                    actor=(len(state['acted'])+state['t'])%len(state['actors']);v=call('sc15b_bundle_bridge.js',{'op':'legal','variant':'current','state':state,'actor':actor});key=v['keys'][0];need(v['orders'][0]['k']=='wait','WAIT_DRIFT');r=call('sc15b_bundle_bridge.js',{'op':'apply','variant':'current','state':state,'actor':actor,'key':key,'keys':v['keys'],'scores':[int(k==key) for k in v['keys']],'stateHash':v['stateHash']});state=r['state'];receipts.append(r['receipt'])
            elapsed=time.perf_counter()-t;need(digest(state)==digest(expected[-1]['state']) and digest(receipts)==digest([f['event']['receipt'] for f in expected]),'IPC_PARITY');row[method]=elapsed
        runs.append(row)
    import statistics
    return {'status':'EXACT_PARITY','waitActions':n,'legalCallsPerMethod':n,'applyCallsPerMethod':n,'separateRPCsPerRun':2*n,'batchRPCsPerRun':1,'runs':runs,'medianSeconds':{k:statistics.median(r[k] for r in runs) for k in ('separate','batch')},'scope':'passive wait block only; no legal-authority calls removed, no production cutover'}

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--sc15e',type=Path,required=True);p.add_argument('--root',type=Path,required=True);a=p.parse_args(argv);root=a.root.resolve();root.mkdir(parents=True,exist_ok=True);need(not any(root.iterdir()),'OUTPUT_NOT_EMPTY');start=time.perf_counter();report={'schema':'sc15f.dynamic-dependency-diagnosis.v1','status':'STARTED','modelCalls':0}
    try:
        old,frames=read_archive(a.sc15e);report.update(archiveSHA256=sha(a.sc15e),checkpoints=len(frames),lastHash=LAST)
        need(all(sha(HERE/n)==h for n,h in (SOURCES|TRANSITIVE).items()),'SC15E_SOURCE_DRIFT');need(all(sha(LAB/n)==h for n,h in LAW.items()),'GAME_LAW_DRIFT')
        report['sources']={n:sha(HERE/n) for n in (*SOURCES,*TRANSITIVE,'sc15f_dependency_probe.js','nanojev_sc15f_dependency_diagnostic.py')};report['law']=LAW
        # Include the pinned native source, not just the top-level tick body,
        # so helper functions controlling production and shipment order are inspectable.
        (root/'native-lab.js').write_bytes((LAB/'lab.js').read_bytes())
        result=call('sc15f_dependency_probe.js',{'op':'diagnose','frames':frames,'objective':{'polity':2,'target':15,'good':'energy','minimum_coverage':1},'actor':17,'realization':KEYS});need(result['status']=='EXACT_GAME_REPLAY' and result['ticks']==8 and result['controls']==2 and result['actions']+result['ticks']+result['controls']+1==len(frames),'REPLAY_COUNTS');write(root/'dependency-evidence.json',result)
        report['replay']={k:result[k] for k in ('status','actions','ticks','controls','legalCalls','replaySeconds')};report['demandAndProduction']=[{'turn':x['after']['turn'],'energyDemandBefore':x['before']['nominalDemand']['energy'],'energyDemandAfter':x['after']['nominalDemand']['energy'],'demandDelta':x['energyDemandDelta'],'capacityBefore':x['before']['capacity'],'capacityAfter':x['after']['capacity'],'projectBefore':x['before']['project'],'projectAfter':x['after']['project'],'stockBefore':x['before']['stock'],'stockAfter':x['after']['stock'],'partsDelta':x['stockDelta']['parts'],'recipeInputShortfallBefore':x['recipeInputShortfallBefore']} for x in result['observations']];report['rechecks']=result['reviews'];report['finalReview']=result['finalReview'];report['stockProbes']=[{'turn':q['turn'],'results':[{k:v for k,v in x.items() if k!='evidence'} for x in q['results']]} for q in result['probes']]
        report['ipc']=ipc_benchmark(frames);report.update(status='PASS_DIAGNOSTIC',qualification={'dynamicRecheck':'OBSERVED_READ_ONLY','physicalCompletion':'NOT_REQUALIFIED','autonomousSelection':'NOT_TESTED','exactNodeDeliveryAccounting':'NOT_CLAIMED','reversalCost':'UNMEASURED','productionCause':'INSPECT_NATIVE_EVIDENCE_AND_PROBES','solverOrGameChanges':False},seconds=time.perf_counter()-start);write(root/'summary.json',report);print('SC15F',json.dumps(report,allow_nan=False),flush=True)
    except Exception as exc:
        report.update(status='FAIL',error=str(exc),traceback=traceback.format_exc(),seconds=time.perf_counter()-start);write(root/'failure.json',report);raise
if __name__=='__main__':main()
