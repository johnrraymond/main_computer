import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from tools import nanojev_sc25_precheck_cache as C


def fixture(root,passed=True):
    root.mkdir(exist_ok=True)
    initial={'systems':[{'id':0,'owner':0}]}
    for name in C.REQUIRED:
        p=root/name;p.parent.mkdir(parents=True,exist_ok=True)
        p.write_text(json.dumps(initial) if p.name=='initial.json' else '{"kind":"tick"}\n',encoding='utf-8')
    p=root/'precheck-20x/contexts/sample.json';p.parent.mkdir();p.write_text('{"raw":1}',encoding='utf-8')
    pre=dict(modelCalls=274,passed=passed,game=dict(final={'fleet':13}),decisions=[dict(channels={'phase':{'120':{'plus':.2}}})])
    control=dict(modelCalls=0,replayTransitions=57)
    return pre,control,initial


def gate(pre,control):return pre['passed']


def new_run(tmp,name):
    p=tmp/name;p.mkdir();return p


def test_miss_hit_and_actual_calls(tmp_path):
    reader=SimpleNamespace(calls=0);cache=tmp_path/'cache';identity={'seed':1,'shim':'a'};r=new_run(tmp_path,'first')
    def produce():reader.calls+=274;return fixture(r)
    pre,control,initial,calls,info=C.get_or_run(cache,identity,r,reader,produce,gate)
    assert calls==274 and info['status']=='MISS' and info['publication']['status']=='STORED'
    reader=SimpleNamespace(calls=0);r2=new_run(tmp_path,'second')
    def forbidden():raise AssertionError('Cache hit performed live precheck')
    x,y,z,calls,info=C.get_or_run(cache,identity,r2,reader,forbidden,gate)
    assert (x,y,z)==(pre,control,initial) and calls==reader.calls==0 and info['status']=='HIT'
    assert C.manifest(r)==C.manifest(r2)
    assert (r2/'precheck-20x/contexts/sample.json').is_file()


@pytest.mark.parametrize('damage',['raw','receipt','missing','gate','pointer'])
def test_bad_cache_is_miss(tmp_path,damage):
    cache=tmp_path/'cache';identity={'seed':1};r=new_run(tmp_path,'first');p,c,i=fixture(r)
    info=C.store(cache,identity,r,p,c,i,gate);entry=Path(info['entry'])
    if damage=='raw':(entry/'evidence.json').write_text('{}')
    if damage=='receipt':(entry/C.REQUIRED[1]).write_text('changed')
    if damage=='missing':(entry/C.REQUIRED[3]).unlink()
    if damage=='pointer':(entry.parent/'current.json').write_text('{"generation":"../"}')
    result,meta=C.load(cache,identity,new_run(tmp_path,'next'),(lambda p,c:False) if damage=='gate' else gate)
    assert result is None and meta['status']=='MISS'


def test_failed_precheck_never_cached(tmp_path):
    r=new_run(tmp_path,'first');reader=SimpleNamespace(calls=0);cache=tmp_path/'cache'
    def produce():reader.calls+=274;return fixture(r,False)
    pre,_,_,calls,info=C.get_or_run(cache,{'seed':1},r,reader,produce,gate)
    assert not pre['passed'] and calls==274 and 'publication' not in info and not cache.exists()


def test_forced_refresh_and_old_generation_preserved(tmp_path):
    cache=tmp_path/'cache';identity={'seed':1};r=new_run(tmp_path,'first');p,c,i=fixture(r);old=C.store(cache,identity,r,p,c,i,gate)
    r2=new_run(tmp_path,'second');reader=SimpleNamespace(calls=0)
    def produce():reader.calls+=274;return fixture(r2)
    *_,calls,info=C.get_or_run(cache,identity,r2,reader,produce,gate,refresh=True)
    assert calls==274 and info['reason']=='FORCED_REFRESH' and Path(old['entry']).is_dir()
    assert info['publication']['generation']!=old['generation']
    _,hit=C.load(cache,identity,new_run(tmp_path,'third'),gate);assert hit['generation']==info['publication']['generation']


def test_cache_identity_is_precheck_only(monkeypatch):
    monkeypatch.setattr(C,'runtime_identity',lambda reader,args:reader.identity)
    args=SimpleNamespace(seed=1,scenario='directed',turns=6,arms=['play'])
    plan=dict(dials={'beginning':1,'short':1},targetsPP={'beginning':33},manualRoles=['ruler'])
    report=dict(nativeLaw={'lab':'h1'},mathematicalSources={'planner':'h2'},runnerSources={'precheck':'h3','ui':'h4'})
    reader=SimpleNamespace(identity={'model':'one'})
    def bind():return C.binding(args,plan,report,reader,source_names=['precheck'],reference_row={'gain':20},design=[{'id':1}],supplemental=[{'id':35}])
    key=C.digest(bind());args.turns=12;args.arms=['combined'];plan['targetsPP']['beginning']=51;plan['manualRoles']=[];report['runnerSources']['ui']='new'
    assert C.digest(bind())==key
    plan['dials']['beginning']=2;assert C.digest(bind())!=key;plan['dials']['beginning']=1
    args.seed=2;assert C.digest(bind())!=key;args.seed=1
    args.scenario='other';assert C.digest(bind())!=key;args.scenario='directed'
    report['nativeLaw']['lab']='new';assert C.digest(bind())!=key;report['nativeLaw']['lab']='h1'
    report['mathematicalSources']['planner']='new';assert C.digest(bind())!=key;report['mathematicalSources']['planner']='h2'
    report['runnerSources']['precheck']='new';assert C.digest(bind())!=key;report['runnerSources']['precheck']='h3'
    reader.identity['model']='two';assert C.digest(bind())!=key


def test_cache_write_failure_keeps_live_pass(tmp_path,monkeypatch):
    r=new_run(tmp_path,'first');reader=SimpleNamespace(calls=0)
    def produce():reader.calls+=274;return fixture(r)
    def unavailable(*a):raise OSError('Disk full')
    monkeypatch.setattr(C,'store',unavailable)
    pre,_,_,calls,info=C.get_or_run(tmp_path/'cache',{'seed':1},r,reader,produce,gate)
    assert pre['passed'] and calls==274 and info['publication']['status']=='NOT_STORED'


def test_failed_refresh_revokes_previous_pointer(tmp_path):
    cache=tmp_path/'cache';identity={'seed':1};r=new_run(tmp_path,'first');p,c,i=fixture(r);old=C.store(cache,identity,r,p,c,i,gate)
    r2=new_run(tmp_path,'second');reader=SimpleNamespace(calls=0)
    def produce():reader.calls+=274;return fixture(r2,False)
    pre,*_=C.get_or_run(cache,identity,r2,reader,produce,gate,refresh=True)
    assert not pre['passed'] and Path(old['entry']).is_dir()
    hit,info=C.load(cache,identity,new_run(tmp_path,'third'),gate)
    assert hit is None and info['status']=='MISS'


def test_shared_runner_cache_hit_recalibrates_and_counts_calls(tmp_path,monkeypatch):
    # Exercise the actual patched SC25 game orchestrator with a strict fake
    # native/reader boundary. Works even without the SC25B/game source export.
    import sys, importlib.util, tools
    from types import ModuleType
    class Blocked(ValueError):pass
    def need(ok,code):
        if not ok:raise Blocked(code)
    def mod(name,**kw):
        p=tmp_path/(name+'.py');p.write_text(name)
        return SimpleNamespace(__file__=str(p),**kw)
    events=[];calls={'precheck':0,'control':0,'calibration':[],'game':0}; initial={'systems':[{'id':0,'owner':0}]}
    def campaign(path,scenario,seed,turns,width,policy,**kw):
        events.append(path.name)
        path.mkdir(parents=True);(path/'initial.json').write_text(json.dumps(initial));(path/'records.jsonl').write_text('{"kind":"tick"}\n')
        if path.name=='precheck-math':calls['control']+=1
        return dict(modelCalls=0,replayTransitions=19*turns)
    def precheck(reader,path,*a,**kw):
        calls['precheck']+=1;reader.calls+=274;campaign(path/'game','directed',1,3,4,'precheck')
        return dict(modelCalls=274,passed=True,game=dict(final={}),decisions=[{'channels':{'phase':{'120':{'plus':.2}}}}])
    def calibrate(pre,dials,composed,tolerance):
        calls['calibration'].append(composed.copy())
        return dict(status='FAIL' if composed['beginning']==100 else 'PASS',phaseGains=composed)
    def save(path,obj):path.write_bytes(C.canonical(obj))
    A=mod('A',need=need,load_reader=lambda args:SimpleNamespace(calls=0,identity={'model':'fixture'}))
    G=mod('G',campaign=campaign); X=mod('X',P=SimpleNamespace(source_hashes=lambda:{}),source_hashes=lambda:{},planner_for=lambda _:None)
    H=mod('H',save=save); Q=mod('Q',calibrate=calibrate)
    S=ModuleType('tools.nanojev_sc25b_temporal_smoke');S.__file__=mod('S').__file__
    S.A,S.G,S.X,S.H,S.Q=A,G,X,H,Q;S.ROOT=tmp_path/'reports'/'SC25B';S.D=mod('D');S.C=mod('C',sha=C.sha)
    S.B=SimpleNamespace(S=SimpleNamespace(law_hashes=lambda:{}));S.extra_rows=lambda d,g:[{}, {},dict(gain=g,dials=d)]
    S.validate_design=lambda d:d;S.design=lambda:[];S.native_run=precheck;S.precheck_pass=gate
    S.configured_row=lambda *a:dict(gain=20)
    monkeypatch.setitem(sys.modules,S.__name__,S);monkeypatch.setattr(tools,'nanojev_sc25b_temporal_smoke',S,raising=False)
    replay=ModuleType('tools.nanojev_sc25_game_replay');replay.publish=lambda root,report:(root/'replay.html').write_text('fixture')
    monkeypatch.setitem(sys.modules,replay.__name__,replay);monkeypatch.setattr(tools,'nanojev_sc25_game_replay',replay,raising=False)
    spec=importlib.util.spec_from_file_location('_sc25_cache_integration',Path(C.__file__).with_name('nanojev_sc25_game_smoke.py'))
    T=importlib.util.module_from_spec(spec);spec.loader.exec_module(T)
    monkeypatch.setattr(C,'runtime_identity',lambda reader,args:{'model':reader.identity})
    monkeypatch.delenv('NANOJEV_SC25_PRECHECK_REFRESH',raising=False)
    args=SimpleNamespace(scenario='directed',seed=1,turns=6,arms=['play'],pairs_per_decision=1,calibration_tolerance_pp=2)
    def play(reader,*a):calls['game']+=1;reader.calls+=94;return dict(modelCalls=94)
    def execute(name,target):
        root=new_run(tmp_path,name);plan=dict(dials={'beginning':1.},targetsPP={'beginning':target})
        rc=T.execute(args,root,plan,campaign_runner=play,summary_fn=lambda *a:{'phases':{}},final_check=lambda _: {})
        return rc,json.loads((root/'report.json').read_text())
    rc,first=execute('run-first',33);assert rc==0 and first['modelCalls']==368 and first['precheck']['cache']['status']=='MISS'
    rc,second=execute('run-second',51);assert rc==0 and second['modelCalls']==94 and second['precheck']['cache']['status']=='HIT'
    assert second['precheck']['modelCalls']==0 and second['precheck']['evidenceModelCalls']==274
    rc,third=execute('run-unreachable',100);assert rc==1 and third['modelCalls']==0 and third['precheck']['cache']['status']=='HIT'
    assert third['error'].endswith('CALIBRATION_TARGET_UNVERIFIED') and not third['runs']
    assert calls==dict(precheck=1,control=1,calibration=[{'beginning':33},{'beginning':51},{'beginning':100}],game=2)

    # Interactive play: neither the model nor the baseline blocks manual orders.
    events.clear()
    monkeypatch.setattr(A,'load_reader',lambda _:pytest.fail('Manual play loaded model'))
    def manual(reader,*a):
        assert reader.calls==0 and reader.identity is None
        events.append('play');return dict(name='play',modelCalls=0)
    root=new_run(tmp_path,'manual');plan=dict(dials={'beginning':1.},targetsPP={'beginning':33.})
    rc=T.execute(args,root,plan,campaign_runner=manual,summary_fn=lambda *a:{'phases':{}},interactive_initial=initial,neural_required=False,progress=events.append)
    r=json.loads((root/'report.json').read_text())
    assert rc==0 and events==['ADVANCING','play','COMPARING','math']
    assert r['modelCalls']==0 and r['precheck']['status']==r['calibration']['status']=='NOT_REQUIRED'
    assert r['initialPreviewSHA256']==C.digest(initial) and r['configuredRow']['phaseGains']=={'beginning':0.}
    # Assisted play retains the cached precheck and defers the comparison.
    monkeypatch.setattr(A,'load_reader',lambda _:SimpleNamespace(calls=0,identity={'model':'fixture'}))
    events.clear();root=new_run(tmp_path,'assisted')
    def assisted(reader,*a):
        events.append('play');reader.calls+=94;return dict(name='play',modelCalls=94)
    rc=T.execute(args,root,plan,campaign_runner=assisted,summary_fn=lambda *a:{'phases':{}},interactive_initial=initial,progress=events.append)
    r=json.loads((root/'report.json').read_text())
    assert rc==0 and events==['LOADING_MODEL','PRECHECK','CALIBRATING','ADVANCING','play','COMPARING','math']
    assert r['precheck']['cache']['status']=='HIT' and r['modelCalls']==94
    events.clear();root=new_run(tmp_path,'drift')
    rc=T.execute(args,root,plan,campaign_runner=assisted,summary_fn=lambda *a:{'phases':{}},interactive_initial={'wrong':True},progress=events.append)
    assert rc==1 and 'play' not in events and 'math' not in events
    assert json.loads((root/'report.json').read_text())['error'].endswith('PREVIEW_INITIAL_DRIFT')
