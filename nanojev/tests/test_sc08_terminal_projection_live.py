from pathlib import Path
from tools import nanojev_sc08_terminal_projection_live as L
import pytest

def test_live_forecast_before_suffix_and_resume(tmp_path):
    # Actual game laws; injected exact legal wait choices (no model/GPU claim).
    d,_,_=L.H.read_fixture();design=L.B.make_design(d,999,5,True)
    manifest={'turns':1,'fixture':L.B.read(Path('fixtures/sc08_set1/grand_strategy_fixture.json')),'designSeed':999,'headIdentity':{'device':'cpu'}}
    calls=[];tag='c0-s2-raw-base';folder=tmp_path/tag
    def execute(head,state,actor,text,out,t):
        assert (folder/'forecast-000.json').exists()
        if actor>=18:assert (folder/'forecast-018.json').exists()
        # Use a single JS authority call to apply legal wait via the reference action set.
        import json,subprocess
        js="const B=require(process.argv[1]),L=require(process.argv[2]);const r=JSON.parse(require('fs').readFileSync(0));let k=L.actions(r.state,r.actor).map(L.key),s=k.map(x=>x.startsWith('wait:')?1:0);let z=B.apply(r.state,r.actor,k[s.indexOf(1)],s,B.summary(r.state).stateHash,k);process.stdout.write(JSON.stringify({...z,keys:k}));"
        z=json.loads(subprocess.check_output(['node','-e',js,str(L.B.BRIDGE),str(L.H.LAB/'lab.js')],input=json.dumps({'state':state,'actor':actor}),text=True))
        calls.append(actor);return z['state'],{'receipt':z['receipt'],'decision':{'keys':z['keys'],'evaluationSeconds':.01}}
    text=L.B.raw(design['base']);rows=L.world(None,tmp_path,manifest,design,0,2,'raw','base',text,['wait'],execute)
    assert len(calls)==36 and [r['cut'] for r in rows]==[0,18]
    assert all(L.P.exact(r['predicted'],r['actual']) for r in rows)
    assert rows[1]['prefixModelCalls']<rows[1]['fullModelCalls']
    assert L.world(None,tmp_path,manifest,design,0,2,'raw','base',text,['wait'],execute)==rows
    assert len(calls)==36
    (folder/'forecast-018.json').unlink()
    with pytest.raises(L.H.Blocked,match='MISSING_PRE_SUFFIX_FORECAST'):L.world(None,tmp_path,manifest,design,0,2,'raw','base',text,['wait'],execute)

def test_projection_multiple_rounds(tmp_path):
    state=L.B.game({'op':'start','seed':19,'fixture':{}},tmp_path)['state']
    r=L.forecast(state,0,2,['wait'])[0]
    assert r['final']['turn']==2 and r['arithmeticActions']==72 and r['modelEvaluations']==0

def test_summary_compares_nonzero_and_different_cuts():
    rows=[]
    for cohort,seat in enumerate((2,4)):
        for variant in ('base','mutant'):
            v=int(variant=='mutant')
            for cut in (0,6*(seat+1)):
                rows.append(dict(task='1-raw',trajectory=1,mutation={},cohort=cohort,seat=seat,cut=cut,method='wait',seed=cohort,device='cuda',variant=variant,actual={'x':v},predicted={'x':v if cut else 0},prefixModelCalls=cut,fullModelCalls=36,prefixEvaluationSeconds=cut,fullEvaluationSeconds=36,elapsedSeconds=.01))
    _,_,p=L.summarize(rows);assert p[0]['policy']=='focal-end-first-round' and p[0]['exactNonzeroPairs']==2
    assert p[1]['exactNonzeroPairs']==0
