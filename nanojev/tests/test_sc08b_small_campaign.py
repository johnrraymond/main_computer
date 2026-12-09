from pathlib import Path
import json, subprocess, sys
from types import SimpleNamespace
import pytest
from tools import nanojev_sc08b_small_campaign as M

FIX=Path('fixtures/sc08_set1/grand_strategy_fixture.json')

def node(script):
    r=subprocess.run(['node','-e',script,str(M.JS),str(M.H.LAB)],capture_output=True,text=True,timeout=120)
    assert r.returncode==0,r.stderr
    return json.loads(r.stdout)

# For node -e, the adapter expects process.argv[2] to be the retained lab path.
HEADER="const A=require(process.argv[1]),L=require(process.argv[2]+'/lab.js');"

def test_topology_and_prior():
    x=node(HEADER+"""
const s=A.start(20261207), v=L.observation(s,2),h=A.hypothesis(v,0),k=A.inspect(s,2);
const changed=L.copy(s);changed.systems.find(n=>n.owner!==0).stock.food+=99;L.seal(changed);
const other=A.inspect(changed,2);
console.log(JSON.stringify({same:JSON.stringify(k.candidates)===JSON.stringify(other.candidates),dim:[h.polities.length,h.actors.length,h.systems.length],state:s,deterministic:JSON.stringify(s)===JSON.stringify(A.start(20261207))}));""")
    assert x['same'] and x['deterministic'] and x['dim']==[3,18,12]
    s=x['state'];assert {n['kind'] for n in s['systems']}=={'mine','reactor','farm','fabricator','shipyard','capital'}
    assert all(sum(n['owner']==p for n in s['systems'])==4 for p in range(3))
    assert all(sum(n['owner']==p and n['kind']=='capital' for n in s['systems'])==1 for p in range(3))
    assert all(any({s['systems'][l['a']]['owner'],s['systems'][l['b']]['owner']}=={p,q} for l in s['links']) for p,q in ((0,1),(1,2),(0,2)))
    assert len({tuple(n['kind'] for n in s['systems'] if n['owner']==p) for p in range(3)})==3

@pytest.mark.parametrize('seed',[20261207,20261208])
def test_fifteen_round_real_authority(seed):
    r=node(HEADER+f"""let s=A.start({seed},{json.dumps(M.B.read(FIX))}), count=0,candidates=0,maximum=0;
for(let t=0;t<15;t++){{for(let j=0;j<18;j++){{const id=(j+t)%18,v=A.inspect(s,id),keys=v.candidates.map(c=>c.key),scores=keys.map((_,i)=>Math.sin(i*29+t*121+id*17));const best=scores.indexOf(Math.max(...scores));s=A.dispatch({{op:'apply',state:s,actor:id,key:keys[best],scores,keys,stateHash:v.stateHash}}).state;count++;candidates+=keys.length;maximum=Math.max(maximum,keys.length);}}s=A.dispatch({{op:'tick',state:s}}).state;}}
console.log(JSON.stringify({{count,candidates,maximum,summary:A.dispatch({{op:'summary',state:s}})}}));""")
    assert r['count']==270 and r['summary']['turn']==15 and r['summary']['invariants'] and r['summary']['metrics']['invalid']==0
    assert r['summary']['metrics']['projects']>0 and r['summary']['metrics']['shortages']>0
    assert r['summary']['metrics']['battles']+r['summary']['metrics']['raids']+r['summary']['metrics']['agreements']>0
    print('INJECTED_SCORE_ONLY',seed,r['count'],r['candidates'],r['maximum'],r['summary']['metrics'])

def test_strict_dispatch(tmp_path):
    s=M.game({'op':'start','seed':1},tmp_path)['state'];v=M.game({'op':'inspect','state':s,'actor':2},tmp_path);keys=[c['key'] for c in v['candidates']];scores=[1.]+[0.]*(len(keys)-1)
    req={'op':'apply','state':s,'actor':2,'key':keys[0],'keys':keys,'scores':scores,'stateHash':v['stateHash']}
    for change,err in [({'key':keys[-1]},'ORDER_NOT_HEAD_ARGMAX'),({'stateHash':'stale'},'STALE_DECISION_STATE'),({'keys':keys[:-1]},'CANDIDATE_SET_MISMATCH')]:
        with pytest.raises(RuntimeError,match=err):M.game({**req,**change},tmp_path)
    with pytest.raises(RuntimeError,match='INCOMPLETE_ROUND'):M.game({'op':'tick','state':s},tmp_path)

def test_resume_and_real_scoring_contract(tmp_path,monkeypatch):
    # Only the trained model is replaced by a deterministic test head. The
    # original token-to-score interface, candidate enumeration and execution run.
    N=SimpleNamespace(tok_ids=lambda tok,text,**kw:list(text.encode()),native_ids=lambda tok,p,body,side,**kw:body+list(p.encode()))
    monkeypatch.setitem(sys.modules,'tools.nanojev_ai15_native',N)
    import tools
    monkeypatch.setattr(tools,'nanojev_ai15_native',N,raising=False)
    class Head:
        tok=None;max_length=4096
        def predict(self,c,body,side):
            self.last_activation=[float(sum(body)),float(len(c['prompt']))]
            return {'wide':float("'k': 'wait'" in c['prompt'])}
    d,_,_=M.H.read_fixture();affixes=M.design(d,123)
    assert len({a['raw'] for a in affixes.values()})==3 and all(len(a['words'])==88 for a in affixes.values())
    manifest={'mapSeed':42,'affixes':affixes,'fixture':{},'turns':1};calls=[]
    def exec_(head,s,actor,text,out,tag):
        assert text==affixes[str(actor//6)]['raw'];calls.append(actor)
        if len(calls)==4:raise KeyboardInterrupt
        return M.execute(head,s,actor,text,out,tag)
    with pytest.raises(KeyboardInterrupt):M.campaign(Head(),tmp_path,manifest,exec_)
    assert len(list((tmp_path/'checkpoints').glob('step-*.json')))==3
    r=M.campaign(Head(),tmp_path,manifest,exec_)
    assert r['status']=='COMPLETE' and r['actionsComplete']==18 and r['turnsComplete']==1
    assert calls==[0,1,2,3,*range(3,18)] and all(a['order']['k']=='wait' for a in r['actions'])
    assert r['candidateEvaluations']==sum(a['legalCount'] for a in r['actions'])
    assert len(list((tmp_path/'checkpoints').glob('step-*.json')))==19
    M.campaign(Head(),tmp_path,manifest,lambda *a:pytest.fail('RESUME_REEXECUTED'))
    p=tmp_path/'checkpoints'/'step-00000001.json';x=M.B.read(p);x['payload']['state']['seed']+=1;M.H.write(p,x)
    with pytest.raises(M.H.Blocked,match='CHECKPOINT_DRIFT'):M.campaign(Head(),tmp_path,manifest)
