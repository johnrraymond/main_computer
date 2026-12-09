"""GS03 qualification: real game-law counterfactuals; mock head only, no GPU."""
import copy
import json
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_sc08b_gs03 as D
G,H,B=D.G,D.H,D.B
FIX=B.read(H.FIX/'grand_strategy_fixture.json')

def state(tmp_path,scenario='supply'):
    return G.rpc({'op':'start','seed':20261207,'fixture':FIX,'scenario':scenario},tmp_path)['state']

def advance(s,actor,tmp_path):
    v=G.rpc({'op':'gs-legal','state':s,'actor':actor},tmp_path);ks=v['rootKeys']
    return G.rpc({'op':'apply','state':s,'actor':actor,'key':ks[0],'keys':ks,'scores':[1.]+[0.]*(len(ks)-1),'stateHash':v['stateHash']},tmp_path)['state']

@pytest.mark.parametrize('actor',[0,2,5])
def test_original_projection_parity(tmp_path,actor):
    s=state(tmp_path)
    for a in range(actor):s=advance(s,a,tmp_path)
    prior=H.digest(s);v=D.rpc(s,actor,4,tmp_path)
    for method,kind in [('A','one'),('B','wait')]:
        old=G.rpc({'op':'gs-inspect','state':s,'actor':actor,'method':method,'horizon':4},tmp_path)
        assert [c['key'] for c in v['candidates']]==[c['key'] for c in old['candidates']]
        assert [[p['vector'] for p in c['forecasts'][kind]] for c in v['candidates']]==[c['outcomes'] for c in old['candidates']]
        assert old['observation']==v['observation'] and old['weights']==v['weights'] and old['current']==v['current']
        assert D.prompt(v,v['candidates'][0],'original-one')==B.prompt(G.rpc({'op':'gs-inspect','state':s,'actor':actor,'method':'A','horizon':4},tmp_path),{'order':v['candidates'][0]['order'],'outcomes':[x['vector'] for x in v['candidates'][0]['forecasts']['one']]})
    assert H.digest(s)==prior
    assert all(c['truth']['responsive']['metrics']['territory']>=0 for c in v['candidates'])
    for kind,r in D.projection_analysis(v).items():assert not r['unavailable'] and r['rank']['candidates']==len(v['candidates'])

def test_hidden_state_not_in_any_prompt(tmp_path):
    s=state(tmp_path,'military');v=D.rpc(s,0,4,tmp_path);s2=copy.deepcopy(s)
    # Foreign resource change; preserve conservation, public observation and legal roots.
    s2['systems'][7]['stock']['energy']+=100;s2['initial']['stock']['energy']+=100
    w=D.rpc(s2,0,4,tmp_path)
    assert v['observation']==w['observation']
    assert [c['forecasts'] for c in v['candidates']]==[c['forecasts'] for c in w['candidates']]
    assert [[D.prompt(v,c,arm) for c in v['candidates']] for arm in D.ARMS]==[[D.prompt(w,c,arm) for c in w['candidates']] for arm in D.ARMS]
    # Even deliberate oracle/recorded-result mutations cannot enter a prompt.
    c=copy.deepcopy(v['candidates'][0]);c['truth']={'DO_NOT_EXPOSE':1e99}
    for arm in D.ARMS:assert D.prompt(v,c,arm)==D.prompt(v,v['candidates'][0],arm)

def test_ranking_ties_and_repair():
    assert D.ranking([2,2],[0,1])['pairAccuracy']==.5
    assert D.ranking([2,1],[0,0])['pairAccuracy'] is None
    assert D.ranking([2,1],[0,1])['regret']==1
    groups=[(np.array([[0.,1.],[1.,0.],[2.,-1.]])+a,np.array([[0.,2.],[1.,1.],[2.,0.]])) for a in [0.,11.,23.]]
    coef=D.fit_ridge(groups);x=np.array([[2.,-1.],[1.,0.],[0.,1.]])+99
    y=D.centered(x)@coef
    assert coef.shape==(2,2) and D.ranking(y[:,0],[2,1,0])['optimal'] and D.ranking(y[:,1],[0,1,2])['optimal']

def test_empty_conditioning_inference_and_cache(tmp_path,monkeypatch):
    s=state(tmp_path);v=D.rpc(s,0,4,tmp_path);item={'position':{'id':'probe','split':'fit'},'view':v};calls=[]
    # Exercise the exact native token functions without loading the unrelated
    # model/registry dependency tree in this CPU-only test.
    import ast,sys,types
    from pathlib import Path
    import tools
    def functions(file,names,env):
        tree=ast.parse(file.read_text(encoding='utf-8-sig'))
        code=ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names],type_ignores=[])
        assert len(code.body)==len(names)
        exec(compile(code,str(file),'exec'),env)
    path=Path(D.__file__).parent;ae={}
    functions(path/'nanojev_ai15.py',{'augmented'},ae)
    A=SimpleNamespace(augmented=ae['augmented'],need=lambda x,m:D.need(x,m))
    ne={'A':A};functions(path/'nanojev_ai15_native.py',{'tok_ids','native_ids'},ne)
    N=types.ModuleType('tools.nanojev_ai15_native');N.tok_ids=ne['tok_ids'];N.native_ids=ne['native_ids']
    monkeypatch.setitem(sys.modules,'tools.nanojev_ai15_native',N);monkeypatch.setattr(tools,'nanojev_ai15_native',N,raising=False)
    class Tok:
        def __call__(self,text,add_special_tokens=False):return {'input_ids':list(text.encode())}
    class Head:
        tok=Tok();max_length=16384
        def predict(self,case,body,side):
            assert body==[] and side==0 and case['population']=='game';calls.append(case['prompt']);self.last_activation=[float(len(case['prompt'])),float(sum(case['prompt'].encode())%17)];return {'wide':self.last_activation[1]}
    h=Head();binding=H.digest('test')
    for arm in D.ARMS:
        f=D.infer_case(h,item,arm,tmp_path,binding);n=len(calls)
        assert f['x'].shape==(len(v['candidates']),2) and f['meta']['conditioningTokenCount']==0
        assert len(f['meta']['inputHashes'])==len(v['candidates'])
        assert np.array_equal(f['x'],D.infer_case(h,item,arm,tmp_path,binding)['x']) and len(calls)==n
    file=tmp_path/'original-one.npz';file.write_bytes(b'corrupt')
    with pytest.raises(ValueError,match='INFERENCE_CACHE_DRIFT'):D.infer_case(h,item,'original-one',tmp_path,binding)

def test_unavailable_forecast_no_partial_ranking(tmp_path):
    v=D.rpc(state(tmp_path),0,4,tmp_path);v['candidates'][1]['forecasts']['one'][0]=None
    a=D.projection_analysis(v)['one'];assert a['unavailable']==[v['candidates'][1]['key']] and 'rank' not in a
    assert D.infer_case(None,{'view':v},'original-one',tmp_path,'binding') is None

def test_analyze_separate_fit_and_test(tmp_path,monkeypatch):
    cases=[];features={}
    for k,split in enumerate(['fit','fit','test']):
        v=D.rpc(state(tmp_path,'supply' if k==0 else 'military'),0,4,tmp_path);cs=v['candidates'];pos={'id':str(k),'split':split,'run':split+str(k),'recorded':{'key':cs[0]['key']}};item={'position':pos,'view':v};cases.append(item)
        for arm in D.ARMS:
            y=D.target(item,arm,'arithmetic');x=np.column_stack([y,y**2]);features[str(k),arm]={'x':x,'scores':-y,'meta':{'calls':len(y)}}
    r=D.analyze({'test':True},cases,features,tmp_path)
    assert r['status']=='COMPLETE' and r['totalModelCalls']>0
    for arm,a in r['arms'].items():
        assert a['fitPositions']==2 and a['testPositions']==1 and len(a['testCases'])==1
        assert a['summary']['arithmeticControl']['arithmetic']['meanRegret']==0
        assert set(a['metricProbeSummary'])=={'minCapitals','minTerritory','population','fleet','effectiveCapacity','technology','minCapitalFood','minCapitalEnergy'}
        assert B.read(tmp_path/'readouts'/f'{arm}.json')['trainingWorlds']==['fit0','fit1']

def test_select_positions_disjoint_worlds_and_precapture():
    # Test case-selection logic independently of the replay reader (GS02 tests
    # cover checkpoint verification). No model or game competence is asserted.
    class Store:
        def load(self,run):
            rotation=int(run[-1]) if run.startswith('heldout') else None
            seat=(1-rotation)%3 if rotation is not None else 0
            frames=[{'step':0,'state':{'systems':[{'owner':p} for p in range(3)]},'memory':{}}]
            for t in range(15 if rotation is not None else 6):
                for j in range(18):
                    a=(j+t)%18;owners=[0,1,2]
                    if rotation in (1,2) and t>=8:owners[seat]=(seat+1)%3
                    frames.append({'step':len(frames),'state':{'systems':[{'owner':p} for p in owners]},'memory':{},'decision':{'actor':a,'turn':t+1,'selected':'wait','source':'control','policy':'F' if a//6==seat and rotation is not None else 'exact'}})
                frames.append({'step':len(frames),'state':frames[-1]['state'],'memory':{}})
            return {'run':run,'complete':True,'spec':{'policies':{str(p):'F' if p==seat else 'A' for p in range(3)}},'frames':frames}
    rows=D.select_positions(Store());fit=[r for r in rows if r['split']=='fit'];test=[r for r in rows if r['split']=='test']
    assert len(fit)==12 and len(test)==9 and {r['role'] for r in fit}==set(D.ROLES)
    assert {r['run'] for r in fit}.isdisjoint(r['run'] for r in test)
    assert all(r['step']<r['recorded']['firstTerritoryLossStep'] and r['recorded']['preLossPosition'] for r in test if r['recorded']['firstTerritoryLossStep'] is not None)
