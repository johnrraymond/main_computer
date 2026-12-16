import copy, json
from types import SimpleNamespace
import numpy as np
import pytest
import gameplay_residual as R
import directional as D


def base(d=2048):
    rng=np.random.default_rng(12)
    return dict(weights=rng.normal(size=(3,d)),bias=rng.normal(size=3),u=np.zeros((0,d)),q=np.zeros(0),powers=np.zeros(0,int))


def test_fit_and_pack_roundtrip(tmp_path):
    rng=np.random.default_rng(19);x=rng.normal(size=(80,8));w=rng.normal(size=8);p=base(8)
    delta=R.fit(x,x@w,.001);assert np.max(abs(delta-w))<.001
    trained=R.fuse(p,delta);a=np.arange(80)%3
    assert np.allclose(D.score(x,a,trained)-D.score(x,a,p),x@delta)
    assert np.allclose(D.score(x,a,trained),D.packed_clear(x,a,trained,slots=64))
    bind={'fixture':True};folder=tmp_path/'pack';R.write_pack(folder,p,delta,bind,{})
    assert np.array_equal(R.load_pack(folder,p,bind)['weights'],trained['weights'])
    with pytest.raises(ValueError,match='PACK_BINDING'):R.load_pack(folder,p,{'fixture':False})
    with (folder/'residual.npz').open('ab') as f:f.write(b'corrupt')
    with pytest.raises(ValueError,match='PACK_HASH'):R.load_pack(folder,p,bind)


def test_merge_worker_shards_and_seed_isolation(tmp_path):
    rng=np.random.default_rng(21);paths=[]
    for seed in (1,2):
        folder=tmp_path/str(seed);folder.mkdir();(folder/'clear').mkdir();exp=folder/'clear'/'experience.jsonl';exp.write_text('{}\n');x=rng.normal(size=(3,2048));paths.append(R.shard(folder,x,np.arange(3.),{'contract':1},seed,exp))
    x,y,receipts=R.merge(paths,{'contract':1},[3]);assert x.shape==(6,2048) and y.shape==(6,) and [v['seed'] for v in receipts]==[1,2]
    for p,holdout in ((paths+[paths[0]],[]),(paths,[2])):
        with pytest.raises(ValueError,match='SHARD_BINDING_OR_SEED_REUSE'):R.merge(p,{'contract':1},holdout)
    with pytest.raises(ValueError,match='SHARD_BINDING_OR_SEED_REUSE'):R.merge(paths,{'contract':2},[])
    (paths[0].parent/'clear'/'experience.jsonl').write_text('modified')
    with pytest.raises(ValueError,match='SHARD_HASH'):R.merge(paths,{'contract':1},[])


def state():
    return dict(t=0,acted=[],actors=[dict(id=i,p=i//6) for i in range(18)],systems=[dict(id=i,owner=i,kind='capital',population=10,fleet=4,stock=dict(food=5,energy=6)) for i in range(3)],polities=[dict(technology=1,legitimacy=5) for _ in range(3)])

class FakeNative:
    def call(self,op,**kw):
        s=copy.deepcopy(kw['state']);actor=kw.get('actor')
        if op=='legal':return dict(keys=['wait','grow'],stateHash=R.digest(s),orders=[])
        if op=='opponent':return 'wait'
        if op=='apply':
            assert actor==(s['t']+len(s['acted']))%18
            assert kw['stateHash']==R.digest(s) and kw['keys'][np.argmax(kw['scores'])]==kw['key']
            s['acted'].append(actor)
            if kw['key']=='grow':s['systems'][actor//6]['population']+=4
            return dict(state=s,receipt={'key':kw['key']})
        if op=='tick':
            assert len(s['acted'])==18;s['acted']=[];s['t']+=1
            return dict(state=s,summary={'invariants':True})
        raise AssertionError(op)


def test_counterfactual_native_schedule_and_outcome_target():
    g=FakeNative();G=SimpleNamespace(key=lambda k:k,opponent=lambda *a:'wait',B=SimpleNamespace(validate_state=lambda s:None));s=state();before=R.digest(s)
    a=R.branch(g,G,s,0,'grow',[0],'directed',2);b=R.branch(g,G,s,0,'wait',[0],'directed',2)
    assert R.digest(s)==before and len(a['receipts'])==38 and len(b['receipts'])==38
    assert a['metrics']['population']==14 and b['metrics']['population']==10 and a['value']>b['value']
    assert R.target(a,b,.5,0)[0]>0 and R.target(b,a,.5,0)[0]<0 and R.target(a,a,.5,0) is None
    unsafe=dict(a,minimum_capitals=0);assert R.target(unsafe,b,.5,0)[0]<0


def test_shared_residual_repeated_cycles():
    p=base(8);a=np.arange(8)/10;b=-a/3
    assert np.allclose(R.fuse(R.fuse(p,a),b)['weights'],R.fuse(p,a+b)['weights'])
    assert np.array_equal(p['bias'],R.fuse(p,a+b)['bias'])
    assert len(R.fuse(p,a+b)['q'])==0


def test_capture_records_only_authorized_pair(tmp_path):
    g=FakeNative();G=SimpleNamespace(key=lambda k:k,opponent=lambda *a:'wait',B=SimpleNamespace(validate_state=lambda s:None));profile=SimpleNamespace(scales=(80,100,120));s=state()
    def requests(c,ctx,phase,p):
        for w in p.scales:
            for rev in (False,True):yield ('r' if rev else 'f'),dict(channel='phase',arm='neutral',reverse=rev,W=w)
    M=SimpleNamespace(J=SimpleNamespace(G=G,jsonline=lambda f,r:f.write(json.dumps(r)+'\n')),N=SimpleNamespace(requests=requests),S=SimpleNamespace(active=lambda row,phase:[]))
    model=SimpleNamespace(features=lambda q:np.full(2048,-1 if q=='r' else 1,dtype=float));args=SimpleNamespace(seed=1,labels_per_decision=1,scenario='directed',horizon=1)
    surface=R.Experience(tmp_path,g,M,profile,model,{'gain':1},args);surface.start(s)
    case=dict(id='pair',actor=0,x='grow',y='wait',xIndex=1,yIndex=0,mathProbabilityX=.5)
    channels={'phase':{w:{'neutral':0,'plus':0,'minus':0} for w in profile.scales}}
    surface.pending=[(case,{},'beginning',channels)];assert surface.review(s,0,{'keys':['wait','grow']},'wait',['wait','grow'],None)=='wait'
    assert surface.finish()['labeled']==1 and surface.y[0]>0 and np.all(surface.x[0]==1)
    assert json.loads((tmp_path/'experience.jsonl').read_text())['root_sha256']==R.digest(s)
