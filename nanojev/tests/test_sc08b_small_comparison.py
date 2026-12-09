from pathlib import Path
import json, subprocess, sys
from types import SimpleNamespace
import pytest
from tools import nanojev_sc08b_small_comparison as C
M=C.M
FIX=Path('fixtures/sc08_set1/grand_strategy_fixture.json')

@pytest.fixture
def rpc(monkeypatch):
    # Persistent local transport ONLY for tests; dispatch is the exact production JS.
    js="const A=require(process.argv[1]);require('readline').createInterface({input:process.stdin}).on('line',line=>{try{console.log(JSON.stringify({ok:A.dispatch(JSON.parse(line))}));}catch(e){console.log(JSON.stringify({error:e.message}));}});"
    p=subprocess.Popen(['node','-e',js,str(M.JS),str(M.H.LAB)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,encoding='utf-8')
    def game(req,out):
        p.stdin.write(json.dumps(req)+'\n');p.stdin.flush();r=json.loads(p.stdout.readline());assert 'error' not in r,r;return r['ok']
    monkeypatch.setattr(M,'game',game)
    yield game
    p.stdin.close();p.wait(timeout=10);p.stdout.close()

def design(turns=1):
    d,_,_=M.H.read_fixture();m={'schema':M.SCHEMA,'policy':'exhaustive-sequential-frozen-head-raw','sources':C.sources(),'dictionaryHash':C.H.digest(d),'mapSeed':20261207,'affixSeed':771503,'affixes':M.design(d,771503),'fixture':M.B.read(FIX),'turns':turns,'device':'cuda','threads':2,'context':2048,'ai16Plan':'test','headIdentity':{'testOnly':True},'execution':{}}
    return m

def fake(head,state,actor,text,out,tag):
    # Test scorer uses no real model. Validate actual legal dispatch.
    v=M.game({'op':'inspect','state':state,'actor':actor},out);keys=[c['key'] for c in v['candidates']];i=C.control_index(keys,'random',777,tag);scores=[float(j==i) for j in range(len(keys))];r=M.game({'op':'apply','state':state,'actor':actor,'key':keys[i],'keys':keys,'scores':scores,'stateHash':v['stateHash']},out)
    M.H.write(out/'test-evidence.json',{'testOnly':True,'text':text});return r['state'],{'tag':tag,'observationHash':v['observationHash'],'decision':{'keys':keys,'scores':scores,'key':keys[i],'conditioningHash':M.H.digest(text),'evaluationSeconds':0.0},'receipt':r['receipt']}

def test_matched_baseline_and_drift(tmp_path,rpc):
    m=design();root=tmp_path/'raw';M.H.write(root/'manifest.json',m);raw=M.campaign(None,root,m,fake);before={p:M.B.sha(p) for p in root.rglob('*') if p.is_file()}
    _,rr,init=C.baseline(root,tmp_path);assert rr==raw and init['summary']==raw['initial'];assert before=={p:M.B.sha(p) for p in root.rglob('*') if p.is_file()}
    p=root/'report.json';r=M.B.read(p);r['actions'][0]['modelCalls']+=1;M.H.write(p,r)
    with pytest.raises(M.H.Blocked,match='RAW_BASELINE_REPORT_DRIFT'):C.baseline(root,tmp_path)

def test_control_and_rotation_balance():
    m=design();p=C.plan(m,{},[41001,41002],771504)
    assert all({s['policies'][str(i)] for s in p['stageB']}=={'raw','completion','random'} for i in range(3))
    keys=['a:0','wait:-1','b:2'];assert C.control_index(keys,'passive',None,'x')==1
    a=[C.control_index(keys,'random',41001,str(i)) for i in range(200)];assert set(a)=={0,1,2};assert a==[C.control_index(keys,'random',41001,str(i)) for i in range(200)]
    assert a!=[C.control_index(keys,'random',41002,str(i)) for i in range(200)]

def test_resume_controls_and_mixed_conditioning(tmp_path,rpc):
    m=design();p=C.plan(m,{},[41001,41002],771504);init=M.game({'op':'start','seed':m['mapSeed'],'fixture':m['fixture']},tmp_path);spec=p['stageB'][0];texts={str(i):f'verbatim text {i}' for i in range(3)};calls=[]
    def interrupt(head,s,a,text,out,tag):
        assert text==(m['affixes'][str(a//6)]['raw'] if a<6 else texts[str(a//6)]);calls.append(a)
        if len(calls)==5:raise KeyboardInterrupt
        return fake(head,s,a,text,out,tag)
    with pytest.raises(KeyboardInterrupt):C.campaign(p,spec,init,tmp_path/'mixed',object(),texts,interrupt)
    r=C.campaign(p,spec,init,tmp_path/'mixed',object(),texts,interrupt);assert r['actionsComplete']==18 and len(calls)==13
    assert sum(a['modelCalls'] for a in r['actions'] if a['policy']=='random')==0
    assert all(a['conditioningHash']==M.H.digest(texts[str(a['polity'])]) for a in r['actions'] if a['policy']=='completion')
    C.campaign(p,spec,init,tmp_path/'mixed',object(),texts,lambda *a:pytest.fail('reexecuted'))
    with pytest.raises(M.H.Blocked,match='CHECKPOINT_DRIFT'):C.campaign(p,spec,init,tmp_path/'mixed',object(),{**texts,'1':'different'},fake)

def test_full_controls(tmp_path,rpc):
    m=design(15);p=C.plan(m,{},[41001,41002],771504);init=M.game({'op':'start','seed':m['mapSeed'],'fixture':m['fixture']},tmp_path);rows=[]
    for s in p['stageA'][:-1]:
        r=C.campaign(p,s,init,tmp_path/s['id']);assert r['actionsComplete']==270 and r['turnsComplete']==15 and r['modelCalls']==0
        assert r['trajectory'][-1]['invariants'] and r['trajectory'][-1]['metrics']['invalid']==0
        rows.append(r)
    assert all(a['order']['k']=='wait' for a in rows[0]['actions']);assert rows[1]['trajectory'][-1]['stateHash']!=rows[2]['trajectory'][-1]['stateHash']
    raw={**rows[1],'manifestHash':'test','candidateEvaluations':0};r=C.analyze(raw,rows,'A');assert r['randomFinalWorldStatistics']['fleet']['blocks']==2
    print('FULL_CONTROLS',[(x['spec']['id'],C.world_vector(x['trajectory'][-1])) for x in rows])
