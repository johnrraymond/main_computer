"""SC08B03/04 wiring and recovery, not evidence of trained-head competence."""
import json
from types import SimpleNamespace
import pytest
from tools import nanojev_sc08b_competitive as B
from tools import sc08b_runtime as U
from tools import nanojev_sc08_set1_honest_smoke as H


def test_context_extension_preserves_historical_identity():
    h=SimpleNamespace(identity={'max_length':1024},model=SimpleNamespace(config=SimpleNamespace(max_position_embeddings=4096)),max_length=1024)
    r=U.configure(h,2048,4)
    assert h.max_length==2048 and h.identity['max_length']==1024 and r['historicalLimit']==1024 and r['extensionQualification'].startswith('EXPERIMENTAL')
    with pytest.raises(ValueError,match='CONTEXT_CONFIGURATION_REFUSED'):U.configure(h,4097,1)


def test_fixture_preserves_default_state_and_reseals_resources(tmp_path):
    initial=B.game({'op':'start','seed':123},tmp_path)
    assert initial==B.game({'op':'start','seed':123,'fixture':{}},tmp_path)
    r=B.game({'op':'start','seed':123,'fixture':{'stockAdd':{'ore':4},'fleetAdd':1,'laneCapacity':12}},tmp_path)
    assert r['summary']['invariants'] and len(r['state']['actors'])==36
    for a,b in zip(initial['summary']['totals'],r['summary']['totals']):
        assert b['stocks']['ore']==a['stocks']['ore']+24 and b['fleet']==a['fleet']+6
    assert all(l['capacity']==12 for l in r['state']['links'])
    assert B.game({'op':'inspect','state':r['state'],'actor':5},tmp_path)['candidates']
    with pytest.raises(RuntimeError,match='INVALID_FIXTURE_STOCK'):B.game({'op':'start','seed':123,'fixture':{'stockAdd':{'ore':-1}}},tmp_path)


def test_explicit_affix_and_replicates():
    d,_,_=H.read_fixture();a=B.make_design(d,77,10,True,3)
    assert a==B.make_design(d,77,10,True,3) and len(a['gameSeeds'])==6
    assert len(a['base']['words'])==88 and set(a['base']['words'])<=set(d)
    assert sum(x!=y for x,y in zip(a['base']['words'],a['mutant']['words']))==1
    assert len({tuple(v['words']) for v in a['enemies']})==10


def test_resume_after_committed_action(tmp_path,monkeypatch):
    # Minimal deterministic state machine isolates recovery. Actual JS authority
    # is separately exercised in test_sc08b_competitive and fixture test above.
    def summary(s):
        return {'totals':[{'id':p,'territory':1,'fleet':s['t']+p,'stocks':{'ore':2}} for p in range(6)],'leaders':list(range(6)),'winner':None,'stateHash':H.digest(s),'turn':s['t']}
    def game(req,out):
        if req['op']=='start':s={'actors':[{'p':p} for p in range(6)],'t':0,'acted':[]}
        else:
            old=req['state'];assert len(old['acted'])==6;s={**old,'t':old['t']+1,'acted':[]}
        return {'state':s,'summary':summary(s)}
    seen=[];stop=[True]
    def execute(head,s,actor,conditioning,out,tag):
        if stop[0] and len(seen)==2:raise KeyboardInterrupt
        seen.append(tag);assert actor not in s['acted'];new={**s,'acted':s['acted']+[actor]};return new,{'tag':tag}
    monkeypatch.setattr(B,'game',game);monkeypatch.setattr(B,'execute_decision',execute)
    d,_,_=H.read_fixture();design=B.make_design(d,77,10);modes={'raw':{k:B.raw(design[k]) for k in ('base','mutant')}};r={'gates':{}}
    with pytest.raises(KeyboardInterrupt):B.campaign(None,design,modes,tmp_path,r,2)
    assert len(list((tmp_path/'campaigns/c0-raw-base').glob('step-*.json')))==2
    stop[0]=False;B.campaign(None,design,modes,tmp_path,r,2)
    assert len(seen)==len(set(seen))==48 # 4 campaigns * 2 turns * 6 actors
    assert len(r['games'])==4 and r['fitness']['raw']['mean']==0
    assert r['fitness']['raw']['metrics']['absolute']['fleet']['mean']==0
    B.campaign(None,design,modes,tmp_path,r,2);assert len(seen)==48
    assert len(json.loads((tmp_path/'games.json').read_text()))==4


def test_batch_padding_gathers_original_last_token(monkeypatch):
    torch=pytest.importorskip('torch');import sys
    import tools
    fake=SimpleNamespace(eval_heads=lambda t,net,h,*args: (h[:,0],None))
    monkeypatch.setitem(sys.modules,'tools.nanojev_qwen_c0_compressive_train',fake)
    monkeypatch.setattr(tools,'nanojev_qwen_c0_compressive_train',fake,raising=False)
    def model(**kw):
        x=kw['input_ids'];m=kw['attention_mask'];assert m.tolist()==[[1,1,0],[1,1,1]]
        return SimpleNamespace(hidden_states=[x.unsqueeze(-1).float()])
    h=SimpleNamespace(torch=torch,a=SimpleNamespace(device='cpu'),model=model,net=None)
    assert U.batch_predict(h,[[1,7],[2,3,9]])==[(7.,[7.]),(9.,[9.])]


def test_real_resource_fixture_two_rounds():
    import subprocess
    js="""const B=require(process.argv[1]),L=require(process.argv[2]);let s=B.fixture(123,{stockAdd:{ore:4,energy:8},fleetAdd:1,laneCapacity:12});for(let t=0;t<2;t++){for(let i=0;i<s.actors.length;i++){const id=(i+t)%s.actors.length,v=B.inspect(s,id),keys=v.candidates.map(c=>c.key),scores=keys.map((k,j)=>j);s=B.apply(s,id,keys.at(-1),scores,v.stateHash,keys).state;}s=B.dispatch({op:'tick',state:s}).state;}if(s.t!==2||!L.invariants(s))throw Error('TICK');console.log('PASS');"""
    p=subprocess.run(['node','-e',js,str(B.BRIDGE),str(H.LAB/'lab.js')],capture_output=True,text=True,timeout=120)
    assert p.returncode==0,p.stderr;assert p.stdout.strip()=='PASS'


def test_completion_cache_preserves_verbatim_and_reuses(tmp_path,monkeypatch):
    from contextlib import contextmanager
    calls=[]
    @contextmanager
    def session(args):yield None,{'model':'Qwen/Qwen3-0.6B','revision':'test','loadSeconds':1}
    def generate(reader,identity,words,out,timeout,seed,**kw):
        calls.append(words);text='```not JSON\n'+words[0]+'\n```\n '
        H.write(out/'request.json',{'words':words,'seed':seed});H.write(out/'response.json',{'text':text,'stopReason':'NATURAL_TERMINATION'});return text
    monkeypatch.setattr(H,'native_session',session);monkeypatch.setattr(H,'request_reading',generate);monkeypatch.setattr(B,'DEFAULT',tmp_path/'shared')
    args=SimpleNamespace(mode='both',threads=2,fresh_completions=False);d,_,_=H.read_fixture();design=B.make_design(d,77,10)
    x=B.conditionings(args,design,tmp_path/'a');y=B.conditionings(args,design,tmp_path/'b')
    assert x==y and len(calls)==2 and x['completion']['base'].endswith('\n ')
    assert (tmp_path/'b/completions/base/reuse.json').exists()
    assert B.conditionings(args,design,tmp_path/'a')==x and len(calls)==2
