"""Routing and fail-closed admission tests; native evidence comes from SID03."""
import pytest

from tools.python3_to_bend2 import sid03_compact_emitter as c
from tools.python3_to_bend2 import sid03_bounded_native as s
from tools.python3_to_bend2 import b03v6_blocker_smoke as v6
from tools.python3_to_bend2 import b03v_native_bakeoff as bake


PROFILE = '\n'.join([
    'B03V7_PROFILE {"event":"TERM_MEMORY","gc_requested":true}',
    'B03V7_PROFILE {"event":"COMPACT_DEPENDENCIES"}',
    'B03V7_PROFILE {"event":"PASS_END","facts_before":7,"facts_after":7,"units_emitted":9,"pass":2}',
    'B03V7_PROFILE {"event":"C_WRITTEN"}',
])


def test_fixed_point_receipt_requires_stable_facts_and_output(tmp_path):
    log=tmp_path/'profile';log.write_text(PROFILE)
    assert c.fixed_point(log)['facts_final']==7
    log.write_text(PROFILE.replace('"facts_after":7','"facts_after":8'))
    with pytest.raises(ValueError,match='fixed point'):c.fixed_point(log)
    log.write_text(PROFILE.replace('"event":"C_WRITTEN"','"event":"OTHER"'))
    with pytest.raises(ValueError,match='profile incomplete'):c.fixed_point(log)


@pytest.mark.parametrize('output,status,match', [(b'expected','PASS',None), (b'different','PASS','differs'), (None,'MEMORY_BUDGET_STOP','MEMORY_BUDGET_STOP')])
def test_control_emission_is_guarded_and_byte_bound(tmp_path,monkeypatch,output,status,match):
    scope=c.Scope(tmp_path,tmp_path/'certificate',{},123)
    scope.command=('bun','main.ts');src=tmp_path/'source';src.write_bytes(b'program')
    expected=tmp_path/'expected';expected.write_bytes(b'expected')
    calls=[]
    def stage(folder,report,label,cmd,*,cwd,env,budget):
        calls.append((cmd,budget));assert (cwd/'program.bend').read_bytes()==b'program'
        if output is not None:(cwd/'program.c').write_bytes(output)
        (folder/'BEND_TO_C.stderr.log').write_text(PROFILE)
        return {'status':status,'exit_code':0 if status=='PASS' else -9}
    monkeypatch.setattr(bake,'budget_stage',stage)
    run=lambda: scope.emit(tmp_path/'trial',{'program.bend':src},{'program.bend':c.v7.digest(src)},c.v7.digest(expected))
    if match:
        with pytest.raises(ValueError,match=match):run()
    else:assert run()['byte_identical'] is True
    assert calls==[(['bun','main.ts','program.bend','-o','program.c'],123)]


@pytest.mark.parametrize('status,diagnostic,output,ok', [('FAILED','consumed more than once',False,True),('MEMORY_BUDGET_STOP','consumed more than once',False,False),('FAILED','consumed more than once',True,False),('FAILED','unrelated error',False,False)])
def test_negative_control_cannot_pass_on_memory_stop_or_c_output(tmp_path,monkeypatch,status,diagnostic,output,ok):
    scope=c.Scope(tmp_path,tmp_path/'cert',{},123);scope.command=('bun','main.ts')
    src=tmp_path/'bad';src.write_text('bad')
    def stage(folder,report,label,cmd,*,cwd,env,budget):
        (folder/'BEND_TO_C.stderr.log').write_text(diagnostic)
        if output:(cwd/'program.c').write_text('unexpected')
        return {'status':status,'exit_code':1}
    monkeypatch.setattr(bake,'budget_stage',stage)
    run=lambda:scope.emit(tmp_path/'negative',{'program.bend':src},{'program.bend':c.v7.digest(src)},negative=True)
    if ok:assert run()['rejected_duplicate_ownership']
    else:
        with pytest.raises(ValueError,match='ownership rejection'):run()


def test_missing_cache_fails_closed(tmp_path):
    scope=c.Scope(tmp_path,tmp_path/'cert',{},123,cache=tmp_path/'missing')
    report=scope.qualify(tmp_path)
    assert report['status']=='FAILED' and '--prepare-only' in report['diagnostic']
    with pytest.raises(ValueError,match='completed fresh controls'):scope.bind({})


def test_financial_partition_and_monolithic_control_both_use_emitter(tmp_path,monkeypatch):
    manifest={'parts':[]};token=object();received=[]
    monkeypatch.setattr(v6,'plan_files',lambda *a,**k:manifest)
    def build(*a,**k):
        received.append(('build',k['native_emitter']));return {'status':'COMPLETE_ELF_BUILT_NOT_CERTIFIED','linked':{}}
    def control(*a,**k):
        received.append(('control',k['native_emitter']));return {'status':'PROBE_DIFFERENTIAL_PASS'}
    def execute(*a,**k):
        received.append(('execute',k));return {'status':'PASS'}
    monkeypatch.setattr(v6,'build_all',build);monkeypatch.setattr(v6,'compile_control',control);monkeypatch.setattr(v6,'execute',execute)
    monkeypatch.setattr(v6,'verify_plan',lambda *a:None)
    row=v6.run_probe(tmp_path/'financial',lambda _:('code',{},['oracle']),'bend','cc',{},123,None,min_pending=6,emitter_factory=lambda m:token if m is manifest else None)
    assert row['status']=='PASS' and received==[('build',token),('control',token),('execute',{'minimum_pending':6}),('execute',{'fault':True})]


def test_compact_failure_prevents_financial_stage(tmp_path,monkeypatch):
    called=[]
    class FakeScope:
        def __init__(self,*a,**k):pass
        def qualify(self,*a):return {'status':'FAILED'}
    monkeypatch.setattr(c,'Scope',FakeScope)
    monkeypatch.setattr(v6,'run_flow_codec',lambda *a:{'status':'PASS'})
    monkeypatch.setattr(v6,'run_probe',lambda *a,**k:{'status':'PASS'})
    def stage(name,fn,expected='PASS'):
        called.append(name)
        assert fn()['status']==expected
    with pytest.raises(AssertionError):s.native_preconditions(tmp_path,{},'', 'bend','cc',{},123,None,stage,scratch=tmp_path)
    assert called==['FLOW_CODEC','SCHEDULER','CONCURRENT_MAILBOX','COMPACT_EMITTER_CONTROLS']


def test_all_fresh_comparisons_required_before_binding(tmp_path,monkeypatch):
    from tools.python3_to_bend2.docker_guest import atomic_json
    scratch=tmp_path/'scratch';scratch.mkdir()
    campaign=tmp_path/'campaign';campaign.mkdir()
    scope=c.Scope(scratch,campaign/'compact',{},123)
    def prepare():
        scope.files={};scope.command=('bun','main.ts');scope.identity={'test':'fresh'}
    monkeypatch.setattr(scope,'prepare',prepare)
    for name in ('scheduler','concurrent'):
        base=campaign/name/'monolithic';d=base/'input';d.mkdir(parents=True)
        (d/'program.bend').write_text(name);(d/'program.c').write_text(name+' C')
        atomic_json(base/'report.json',{'status':'PROBE_DIFFERENTIAL_PASS','source_sha256':c.v7.digest(d/'program.bend'),'runtime_sha256':{},'c_sha256':c.v7.digest(d/'program.c')})
    parts=[]
    for i in (0,1):
        d=campaign/'concurrent'/f'part{i:03}';d.mkdir()
        (d/'program.bend').write_text(str(i));(d/'program.c').write_text(str(i)+' C')
        parts.append({'id':i,'source_sha256':c.v7.digest(d/'program.bend'),'asset_sha256':{}})
        atomic_json(d/'build.json',{'status':'PASS','recipe':{},'c_sha256':c.v7.digest(d/'program.c')})
    atomic_json(campaign/'concurrent/manifest.json',{'parts':parts})
    names=[]
    def emit(dest,inputs,hashes,expected_sha=None,*,negative=False):
        names.append(dest.name);assert set(inputs)==set(hashes)
        assert all(c.v7.digest(inputs[k])==h for k,h in hashes.items())
        return {'status':'PASS','rejected_duplicate_ownership':True} if negative else {'status':'PASS','byte_identical':True}
    monkeypatch.setattr(scope,'emit',emit)
    assert scope.qualify(campaign)['status']=='PASS'
    assert names==['scheduler-monolithic','concurrent-monolithic','concurrent-part000','concurrent-part001','negative']
    emitter=scope.bind({'parts':[]});emitter.check_ready()
    scope.certificate.write_text('{}')
    with pytest.raises(ValueError,match='completed fresh controls'):scope.bind({})
