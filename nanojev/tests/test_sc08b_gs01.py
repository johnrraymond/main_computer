import json,sys,subprocess
from types import SimpleNamespace
from pathlib import Path
import pytest
from tools import nanojev_sc08b_gs01 as G
M,B,H=G.M,G.B,G.H
FIX=B.read(H.FIX/'grand_strategy_fixture.json')

@pytest.fixture
def rpc(monkeypatch):
    js="const A=require(process.argv[1]);require('readline').createInterface({input:process.stdin}).on('line',line=>{try{console.log(JSON.stringify({ok:A.dispatch(JSON.parse(line))}));}catch(e){console.log(JSON.stringify({error:e.stack}));}});"
    p=subprocess.Popen(['node','-e',js,str(G.JS),str(H.LAB)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,encoding='utf-8')
    def call(req,out):
        p.stdin.write(json.dumps(req)+'\n');p.stdin.flush();r=json.loads(p.stdout.readline());assert 'error' not in r,r;return r['ok']
    monkeypatch.setattr(G,'rpc',call);yield call
    p.stdin.close();p.wait(timeout=20);p.stdout.close()

def config():
    d,_,_=H.read_fixture();return {'affixes':M.design(d,771503),'fixture':FIX,'horizon':4,'mapSeed':20261207,'screenSeed':20261209,'screenTurns':4}

def injected(head,v,text,out,tag):
    # No claim of learned intelligence: deterministic arbitrary scores only.
    keys=[c['key'] for c in v['candidates']];scores=[float(int(H.digest([tag,k])[:8],16)%100000) for k in keys];idx=max(range(len(keys)),key=scores.__getitem__)
    return {'keys':keys,'scores':scores,'key':keys[idx],'conditioningHash':H.digest(text),'evaluationSeconds':0.0}

def test_design_and_heldout_topology(tmp_path,rpc):
    p=config();ss=G.specs(p,'screen');assert len(ss)==108 and len(G.specs(p,'pilot'))==18
    assert all(s['policies']['1']=='institutional' and s['policies']['2']=='mobilization' for s in ss)
    a=rpc({'op':'start','seed':p['mapSeed'],'fixture':FIX,'scenario':'competition'},tmp_path);b=rpc({'op':'start','seed':p['mapSeed'],'fixture':FIX,'scenario':'heldout'},tmp_path)
    assert a['state']['systems']==b['state']['systems'] and a['state']['links']!=b['state']['links']
    edges=b['state']['links'];seen={0}
    for _ in range(12):
        for l in edges:
            if l['a'] in seen or l['b'] in seen:seen.update((l['a'],l['b']))
    assert len(seen)==12
    rotations=G.specs(p,'competition','F');assert len(rotations)==3 and all({r['policies'][str(i)] for r in rotations}=={'A','F','institutional'} for i in range(3))

@pytest.mark.parametrize('method',G.METHODS)
def test_legal_coverage_and_hidden_state_invariance(tmp_path,rpc,method):
    p=config();s=rpc({'op':'start','seed':p['mapSeed'],'fixture':FIX,'scenario':'supply'},tmp_path)['state'];a=0
    req={'op':'gs-inspect','state':s,'actor':a,'method':method,'horizon':4}
    if method=='D':
        g=rpc(req,tmp_path);assert len(g['candidates'])==4;req['goal']='supply'
    v=rpc(req,tmp_path)
    assert set(v['rootKeys'])=={c.get('rootKey',c['key']) for c in v['candidates']}
    # Alter hidden enemy stocks/fleets, balancing the ledger. Own observation stays equal.
    s['systems'][7]['stock']['food']+=11;s['initial']['stock']['food']+=11;s['systems'][7]['fleet']+=3
    w=rpc(req,tmp_path);assert v['observationHash']==w['observationHash'] and v['candidates']==w['candidates'] and v['stateHash']!=w['stateHash']
    if method=='A':
        # Exact baseline candidate equivalence, even after hidden-state change.
        x=rpc({'op':'inspect','state':s,'actor':a},tmp_path);assert x['candidates']==w['candidates']
    if method in ('C','D','E','F'):
        assert all(c['plan'][0]['key']==c['rootKey'] and len(c['plan'])>=4 for c in v['candidates'])
        if method=='F':assert any(len({x['actor'] for x in c['plan']})>1 for c in v['candidates'])

def test_full_pilot_and_resume(tmp_path,rpc):
    p=config();rows=[]
    for spec in G.specs(p,'pilot'):
        r=G.campaign(p,spec,tmp_path/spec['id'],object(),injected);rows.append(r)
        assert r['actionsComplete']==72 and r['turnsComplete']==4 and r['trajectory'][-1]['summary']['metrics']['invalid']==0
        assert all(x['summary']['invariants'] for x in r['trajectory'])
        focal=[x for x in r['actions'] if x['actor']//6==0];policy=spec['policies']['0']
        if policy in (*G.CONTROLS,*G.ARITHMETIC_METHODS):assert r['modelCalls']==0
        if policy in G.ARITHMETIC_METHODS:
            assert any(x['source']=='arithmetic' and x['numericCandidateEvaluations']>0 for x in focal) and all(x['conditioningHash'] is None for x in focal)
        elif policy in ('C','D','F'):assert any(x['source']=='committed' for x in focal) and any(x['selectedPlan'] for x in focal)
        elif policy=='E':assert all(x['source']=='inferred' for x in focal) and any(e['event'] in ('retained','revised','invalidated') for x in focal for e in x['planEvents'])
        if policy=='D':assert any(x['goal'] for x in focal)
        G.campaign(p,spec,tmp_path/spec['id'],object(),lambda *a:pytest.fail('REEXECUTED_COMMITTED_STEP'))
    report=G.analyze(rows,'pilot');assert len(report['scenarios']['supply'])==18 and report['decisions']==18*72
    assert all('deltaFromMatchedArithmetic' in x for x in report['scenarios']['supply'] if x['policy'] in G.METHODS)
    print('INJECTED_PILOT_ONLY',[(r['spec']['id'],r['modelCalls'],r['planEvents']) for r in rows])

def test_crash_resume_and_evidence_refusal(tmp_path,rpc):
    p=config();spec=next(s for s in G.specs(p,'pilot') if s['policies']['0']=='F');calls=[]
    def interrupt(*a):
        calls.append(a[-1]);
        if len(calls)==2:raise KeyboardInterrupt
        return injected(*a)
    with pytest.raises(KeyboardInterrupt):G.campaign(p,spec,tmp_path/'resume',object(),interrupt)
    n=len(list((tmp_path/'resume/checkpoints').glob('step-*.json')));assert n>0
    r=G.campaign(p,spec,tmp_path/'resume',object(),injected);fresh=G.campaign(p,spec,tmp_path/'fresh',object(),injected);assert r['trajectory']==fresh['trajectory'] and r['pendingCommitments']==fresh['pendingCommitments']
    f=next((tmp_path/'resume/evaluations').rglob('decision.json'));f.write_text('{}')
    with pytest.raises(H.Blocked,match='GS01_EVIDENCE_DRIFT'):G.campaign(p,spec,tmp_path/'resume',object(),injected)

def test_actual_frozen_readout_interface(tmp_path,rpc,monkeypatch):
    # Exercise the production B.score_decision path with a mock tokenizer/head.
    # No actual weights or GPU evidence is produced.
    N=SimpleNamespace(tok_ids=lambda tok,text,**kw:list(text.encode()),native_ids=lambda tok,p,body,side,**kw:body+list(p.encode()))
    monkeypatch.setitem(sys.modules,'tools.nanojev_ai15_native',N)
    import tools
    monkeypatch.setattr(tools,'nanojev_ai15_native',N,raising=False)
    class Head:
        tok=None;max_length=8192
        def predict(self,c,body,side):self.last_activation=[float(len(body)),float(len(c['prompt']))];return {'wide':float(len(c['prompt']))/10000}
    p=config();s=rpc({'op':'start','seed':p['mapSeed'],'fixture':FIX,'scenario':'supply'},tmp_path)['state'];out=tmp_path/'head';out.mkdir();memory={}
    new,r=G.decision(Head(),s,0,'D',p['affixes']['0']['raw'],memory,out,'t00-a00',4,None)
    assert r['modelCalls']==len(r['objectiveDecision']['keys'])+len(r['modelDecision']['keys']) and r['receipt']['invariants'] and new['acted']==[0]
    assert (out/'objective/head-observations.jsonl').exists() and (out/'plan/head-observations.jsonl').exists()
