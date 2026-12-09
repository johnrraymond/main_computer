import collections
from tools import nanojev_sc08b_research as S
from tools import nanojev_sc08b_acceleration as A
from tools import nanojev_sc08_set1_honest_smoke as H
from tools import sc08b_runtime as U
import pytest

def config(**kw):return dict(seed=77,starts=3,steps=4,opponents=10,replicates=1,turns=1,mode='both',fixture={},context=2048,**kw)

def test_persistent_design_and_balanced_coverage():
    d,_,_=H.read_fixture();c=config();p=S.plan(d,c);assert p==S.plan(d,c);assert len(p['tasks'])==12
    parents=p['initial'].copy();incoming=[];positions=[]
    for t in p['tasks']:
        z=t['design'];assert z['base']==parents[t['trajectory']];parents[t['trajectory']]=z['mutant'];a,b=z['base']['words'],z['mutant']['words'];assert sum(x!=y for x,y in zip(a,b))==1
        assert z['mutation']['new']==b[z['mutation']['position']-1];assert len({tuple(e['words']) for e in [z['base'],z['mutant'],*z['enemies']]})==12
        incoming.append(z['mutation']['new']);positions.append(z['mutation']['position'])
    assert len(set(incoming))==12;assert S.total_actions(p)==12*2*2*2*36

def test_statistics_are_paired_and_clustered(tmp_path):
    d,_,_=H.read_fixture();p=S.plan(d,config());t=p['tasks'][0];r={'fitness':{m:{'territorialScore':U.paired_statistics(v),'metrics':{'absolute':{'fleet':U.paired_statistics(v)},'relative':{'fleet':U.paired_statistics(v)}}} for m,v in [('raw',[1,3]),('completion',[2,6])]}}
    a=S.aggregate(p,[(t,r)]);assert a['completedTransitions']==1;assert a['distinctIncoming']==1
    z=next(x for x in a['groups'] if x['kind']=='incoming' and x['mode']=='completion-minus-raw' and x['metric']=='absolute.fleet');assert z['transitionMean']==2 and z['trajectoryCount']==1 and z['trajectorySD'] is None
    payload={**r,'taskHash':H.digest(t),'planHash':H.digest(p),'headIdentity':{'id':'x'}};f=tmp_path/'transitions'/t['id']/'complete.json';H.write(f,{'payload':payload,'hash':H.digest(payload)});assert S.receipt(tmp_path,t,p,{'id':'x'})==payload
    assert len(S.update_aggregate(tmp_path,p,{'id':'x'}))==1
    payload['fitness']={};H.write(f,{'payload':payload,'hash':'invalid'});with_error=False
    with pytest.raises(H.Blocked,match='RECEIPT_DRIFT'):S.receipt(tmp_path,t,p)

def test_progress_counts_only_actions(tmp_path):
    d,_,_=H.read_fixture();p=S.plan(d,config());f=tmp_path/'transitions'/p['tasks'][0]['id']/'campaigns/c0-raw-base';f.mkdir(parents=True)
    for n in range(1,38):(f/f'step-{n:08d}.json').touch()
    assert S.progress(tmp_path,p)['actionsCommitted']==36

def test_acceleration_gate():
    assert A.prefix_length([[1,2,3],[1,2,4,5]])==2
    assert A.prefix_length([[1,2],[1,2]])==1
    ref=[(.1,[1.,2.]),(.2,[3.,4.])];trial=[(.101,[1.,2.]),(.2,[3.,4.])]
    assert A.differences(ref,ref)['status']=='PASS_SAMPLED';r=A.differences(ref,trial);assert r['sameArgmax'] and r['status']=='FAIL_EQUIVALENCE'

def test_smoke_real_authority(tmp_path):
    S.smoke(tmp_path,{'stockAdd':{'ore':4}});r=S.B.read(tmp_path/'smoke.json');assert r['actors']==36 and r['after']['turn']==1 and r['after']['invariants'];assert r['qualification'].startswith('INJECTED')


def test_scheduler_resume_without_replaying_committed_transitions(tmp_path,monkeypatch):
    from contextlib import contextmanager
    from types import SimpleNamespace
    d,_,_=H.read_fixture();c=config(device='cpu',threads=1,ai16Plan='unused');c.update(starts=1,steps=2,mode='raw');p=S.plan(d,c);seen=[];interrupted=[True]
    identity={'checkpoint_sha256':'frozen','max_length':1024,'device':'cpu','torch':'test'}
    @contextmanager
    def ctx():yield SimpleNamespace(identity=identity,model=SimpleNamespace(config=SimpleNamespace(max_position_embeddings=4096)))
    monkeypatch.setattr(S.B,'native_head',lambda args:(ctx(),identity))
    def campaign(head,design,modes,out,report,turns):
        if interrupted[0] and out.name.endswith('s00001'):raise KeyboardInterrupt
        seen.append(out.name);report['games']=[{'synthetic':'test'}];report['fitness']={'raw':{'territorialScore':U.paired_statistics([0,1]),'metrics':{'absolute':{'fleet':U.paired_statistics([2,3])},'relative':{'fleet':U.paired_statistics([2,3])}}}}
    monkeypatch.setattr(S.B,'campaign',campaign)
    with pytest.raises(KeyboardInterrupt):S.execute(tmp_path,p)
    assert seen==['t0000-s00000'];assert S.B.read(tmp_path/'dictionary-statistics.json')['completedTransitions']==1
    interrupted[0]=False;assert S.execute(tmp_path,p)==0;assert seen==['t0000-s00000','t0000-s00001'];assert S.execute(tmp_path,p)==0;assert len(seen)==2
    assert S.B.read(tmp_path/'dictionary-statistics.json')['completedTransitions']==2


def test_combine_compatible_studies_and_reject_duplicate_seed(tmp_path):
    d,_,_=H.read_fixture();paths=[];identity={'checkpoint':'same'}
    for i in range(2):
        c=config();c['seed']+=i;p=S.plan(d,c);path=tmp_path/str(i);paths.append(path);H.write(path/'plan.json',p);H.write(path/'manifest.json',{'planHash':H.digest(p),'sources':{'same':True}});H.write(path/'head-identity.json',identity)
        t=p['tasks'][0];payload={'headIdentity':identity,'taskHash':H.digest(t),'planHash':H.digest(p),'fitness':{'raw':{'territorialScore':U.paired_statistics([1,2]),'metrics':{}}}};H.write(path/'transitions'/t['id']/'complete.json',{'payload':payload,'hash':H.digest(payload)})
    result=S.combine(tmp_path/'combined',paths);assert result['completedTransitions']==2;assert len({x['trajectory'] for x in result['observations']})==2
    p=S.B.read(paths[1]/'plan.json');p['config']['seed']=77;H.write(paths[1]/'plan.json',p);H.write(paths[1]/'manifest.json',{'planHash':H.digest(p),'sources':{'same':True}})
    with pytest.raises(H.Blocked,match='DUPLICATE_STUDY_SEED'):S.combine(tmp_path/'combined',paths)
