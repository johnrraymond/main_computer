from pathlib import Path
import ast
import hashlib
import json
import shutil
import tempfile
from types import SimpleNamespace
import pytest
from tools.python3_to_bend2 import b03v9_certify_and_build as v9
from tools.python3_to_bend2 import b03v7_bend_perf_smoke as v7


def test_select_three_larger_and_span_cost():
    rows=[{'id':i,'seconds':t,'size':s} for i,t,s in [(0,90,600),(1,50,500),(2,110,500),(3,120,700),(4,140,800),(5,200,900),(6,250,900)]]
    chosen=v9.choose(rows,0,90,600)
    assert [x['id'] for x in chosen]==[2,4,6]
    with pytest.raises(ValueError,match='need 3'):v9.choose(rows[:3],0,90,600)


def stock_fixture(tmp_path):
    run=tmp_path/'old';d=run/'full/part001';d.mkdir(parents=True)
    for k,v in {'program.bend':b'input','effect.c':b'asset','program.c':b'C output','part.o':b'object'}.items():(d/k).write_bytes(v)
    p={'id':1,'source_sha256':v7.digest(d/'program.bend'),'asset_sha256':{'effect.c':v7.digest(d/'effect.c')}}
    m={'parts':[p]};r={'status':'PASS','recipe':v9.stock_recipe(p,'bend','cc','objcopy','image'),'c_sha256':v7.digest(d/'program.c'),'object':{'sha256':v7.digest(d/'part.o')},'stages':{'BEND_TO_C':{'elapsed_seconds':120,'max_rss_kib':10}}};v7.save(d/'build.json',r)
    return run,m,r


def test_verified_stock_receipts_and_asset_integrity(tmp_path):
    run,m,r=stock_fixture(tmp_path)
    assert len(v9.stock_entries(run,m,'bend','cc','objcopy','image'))==1
    assert v9.stock_entries(run,m,'other','cc','objcopy','image')==[]
    (run/'full/part001/effect.c').write_bytes(b'changed')
    with pytest.raises(ValueError,match='integrity failure'):v9.stock_entries(run,m,'bend','cc','objcopy','image')


@pytest.mark.parametrize('reverse',[False,True])
def test_pair_uses_fresh_and_retained_c_and_passes(tmp_path,monkeypatch,reverse):
    run,m,r=stock_fixture(tmp_path);entry=v9.stock_entries(run,m,'bend','cc','objcopy','image')[0];calls=[]
    def fake(folder,cmd,*a):
        calls.append(cmd[0]);folder.mkdir();(folder/'program.c').write_bytes(b'C output');old=cmd[0]=='stock'
        profile=[{'event':'PASS_END','facts_after':20,'units_emitted':30 if old else 20,'emit_ms':100,'ownership_ms':1}]
        if not old:profile.insert(0,{'event':'SELECTIVE_PASS','skipped':10})
        return {'status':'PASS','seconds':3 if old else 2,'profile':profile}
    monkeypatch.setattr(v9,'stage_component',fake)
    result=v9.paired(tmp_path/'pair',entry,['stock'],['candidate'],30,2**30,reverse)
    assert result['status']=='PASS' and result['summary']['speedup']==1.5
    assert calls==(['candidate','stock'] if reverse else ['stock','candidate'])


def test_pair_refuses_candidate_c_mismatch(tmp_path,monkeypatch,capsys):
    run,m,r=stock_fixture(tmp_path);entry=v9.stock_entries(run,m,'bend','cc','objcopy','image')[0]
    def fake(folder,cmd,*a):
        folder.mkdir();(folder/'program.c').write_bytes(b'C output' if cmd[0]=='stock' else b'C WRONG')
        return {'status':'PASS','seconds':2,'profile':[{'event':'PASS_END','facts_after':20,'units_emitted':30,'emit_ms':100,'ownership_ms':1}]}
    monkeypatch.setattr(v9,'stage_component',fake)
    with pytest.raises(ValueError,match='differs from stock'):v9.paired(tmp_path/'pair',entry,['stock'],['candidate'],30,2**30)
    assert v7.read(tmp_path/'pair/pair.json')['status']=='FAIL' and 'first_difference_byte' in capsys.readouterr().out


def test_emitter_refuses_plan_tool_receipt_and_output_drift(tmp_path):
    p=tmp_path/'compiler';p.write_bytes(b'compiler');c=tmp_path/'cert.json';v7.save(c,{'status':v9.GOOD});m={'parts':[]};out=tmp_path/'out.c';out.write_bytes(b'expected')
    e=v9.Emitter(['bun','compiler'],{'test':1},{'compiler':v7.digest(p)},tmp_path,m,c,{'1':v7.digest(out)})
    e.check_plan(m);e.check_output({'id':1},out);e.check_output({'id':2},out)
    with pytest.raises(ValueError,match='plan differs'):e.check_plan({'parts':[1]})
    out.write_bytes(b'bad')
    with pytest.raises(ValueError,match='C differs'):e.check_output({'id':1},out)
    p.write_bytes(b'changed')
    with pytest.raises(ValueError,match='tool changed'):e.check_ready()
    p.write_bytes(b'compiler');v7.save(c,{'status':'FAIL'})
    with pytest.raises(ValueError,match='receipt changed'):e.check_ready()


# Exercise the actual updated V6 build function without running the expensive
# compiler. AST extraction avoids importing unrelated compiler dependencies;
# all original function code, including cache, compiler and failure paths, runs.
def v6_function(name,env):
    path=Path(v9.__file__).with_name('b03v6_blocker_smoke.py');tree=ast.parse(path.read_text())
    body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name==name];assert len(body)==1
    exec(compile(ast.Module(body=body,type_ignores=[]),str(path),'exec'),env);return env[name]


def setup_build(tmp_path,monkeypatch):
    folder=tmp_path/'new/full';d=folder/'part001';d.mkdir(parents=True);(d/'program.bend').write_bytes(b'input')
    p={'id':1,'source_sha256':v7.digest(d/'program.bend'),'asset_sha256':{}}
    for n in ('bend','clang','objcopy'):(tmp_path/n).write_bytes(n.encode())
    bend=str(tmp_path/'bend');cc=str(tmp_path/'clang');objcopy=str(tmp_path/'objcopy');calls=[]
    def stage(dest,row,label,cmd,*,cwd,**kw):
        calls.append((label,list(cmd)));(dest/(label+'.stdout.log')).write_text('');(dest/(label+'.stderr.log')).write_text('')
        if label=='BEND_TO_C':(cwd/'program.c').write_bytes(b'generated C')
        else:(cwd/'part.o').write_bytes(b'object')
        row['stages'][label]={'status':'PASS','exit_code':0};return row['stages'][label]
    env={'Path':Path,'tempfile':tempfile,'shutil':SimpleNamespace(copy2=shutil.copy2,which=lambda _:objcopy),'json':json,'split':SimpleNamespace(digest=v7.digest,elf_record=lambda f:{'sha256':v7.digest(f)}),'link':SimpleNamespace(symbols=lambda f:{'b03v6_part1'}),'bake':SimpleNamespace(budget_stage=stage),'atomic_json':v7.save,'localize':lambda *a:['b03v6_part1']}
    fn=v6_function('build_object',env)
    cert=tmp_path/'cert.json';v7.save(cert,{'status':v9.GOOD})
    emitter=v9.Emitter(['bun','candidate/main.ts'],{'id':'candidate'},{},tmp_path,{},cert,{})
    return fn,folder,p,bend,cc,calls,emitter


def test_v6_full_emitter_provenance_and_stock_cache_reuse(tmp_path,monkeypatch):
    fn,folder,p,bend,cc,calls,emitter=setup_build(tmp_path,monkeypatch)
    stock=fn(folder,p,bend,cc,{'PY2BEND_IMAGE_ID':'image'},2**30,None)
    assert stock['status']=='PASS' and calls[0][1][0]==bend and 'native_emitter' not in stock['recipe']
    old=tmp_path/'old';shutil.copytree(folder,old/'full');calls.clear()
    result=fn(folder,p,bend,cc,{'PY2BEND_IMAGE_ID':'image'},2**30,[old],emitter)
    assert result['status']=='PASS' and 'reused_from' in result and not calls and 'native_emitter' not in result['recipe']
    result=fn(folder,p,bend,cc,{'PY2BEND_IMAGE_ID':'image'},2**30,[],emitter)
    assert result['status']=='PASS' and result['recipe']['native_emitter']==emitter.identity and calls[0][1][:2]==list(emitter.command)
    assert 'emitter_validation_report' in result


def test_v6_candidate_cache_requires_same_emitter_and_stock_unchanged(tmp_path,monkeypatch):
    fn,folder,p,bend,cc,calls,emitter=setup_build(tmp_path,monkeypatch)
    env={'PY2BEND_IMAGE_ID':'image'};fn(folder,p,bend,cc,env,2**30,None,emitter)
    old=tmp_path/'old';shutil.copytree(folder,old/'full');calls.clear()
    assert fn(folder,p,bend,cc,env,2**30,[old],emitter)['reused_from'];assert not calls
    emitter.identity={'id':'different'};fn(folder,p,bend,cc,env,2**30,[old],emitter);assert calls[0][1][0]=='bun'
    calls.clear();fn(folder,p,bend,cc,env,2**30,[old]);assert calls[0][1][0]==bend


def test_timing_control_avoids_known_large_stock_failure():
    rows=[{'id':5,'seconds':851.875,'rss_kib':13000000},
          {'id':56,'seconds':91.197,'rss_kib':3584204},
          {'id':6,'seconds':80,'rss_kib':3000000}]
    assert v9.timing_control(rows,56,16*2**30,600)['id']==56
    assert v9.timing_control(rows,5,16*2**30,600)['id']==6
    with pytest.raises(ValueError,match='no previously completed affordable'):
        v9.timing_control(rows[:1],5,16*2**30,600)


def test_retained_comparison_invokes_only_candidate(tmp_path,monkeypatch):
    run,m,r=stock_fixture(tmp_path);entry=v9.stock_entries(run,m,'bend','cc','objcopy','image')[0];calls=[]
    def fake(folder,cmd,*a):
        calls.append(cmd[0]);folder.mkdir();(folder/'program.c').write_bytes(b'C output')
        return {'status':'PASS','seconds':42,'peak_rss_bytes':100,'c_sha256':entry['c_sha256'],'profile':[{'event':'PASS_END','facts_before':20,'facts_after':20,'units_emitted':30}]}
    monkeypatch.setattr(v9,'stage_component',fake)
    x=v9.retained_comparison(tmp_path/'pair',entry,['candidate'],600,16*2**30)
    assert x['status']=='PASS' and calls==['candidate'] and x['summary']['byte_identical']
    assert x['summary']['controlled_timing'] is False and x['summary']['stock_fact_count_comparison']=='NOT_MEASURED'


@pytest.mark.parametrize('failure',['c_mismatch','memory','unstable'])
def test_retained_comparison_fails_closed(tmp_path,monkeypatch,failure):
    run,m,r=stock_fixture(tmp_path);entry=v9.stock_entries(run,m,'bend','cc','objcopy','image')[0]
    def fake(folder,cmd,*a):
        folder.mkdir();(folder/'program.c').write_bytes(b'bad' if failure=='c_mismatch' else b'C output')
        return {'status':'MEMORY_BUDGET' if failure=='memory' else 'PASS','seconds':42,'peak_rss_bytes':100,'profile':[{'event':'PASS_END','facts_before':20,'facts_after':21 if failure=='unstable' else 20,'units_emitted':30}]}
    monkeypatch.setattr(v9,'stage_component',fake)
    with pytest.raises(ValueError):v9.retained_comparison(tmp_path/'pair',entry,['candidate'],600,16*2**30)
    assert v7.read(tmp_path/'pair/pair.json')['status']=='FAIL'


@pytest.mark.parametrize('legacy',[True,False])
def test_resume_prior_only_with_verified_c_and_provenance(tmp_path,legacy):
    run,m,r=stock_fixture(tmp_path);entry=v9.stock_entries(run,m,'bend','cc','objcopy','image')[0]
    out=tmp_path/'old_validation';folder=out/'part001';(folder/'selective').mkdir(parents=True);c=folder/'selective/program.c';c.write_bytes(b'C output')
    stage={'status':'PASS','seconds':42,'peak_rss_bytes':100,'c_sha256':entry['c_sha256'],'profile':[{'event':'PASS_END','facts_before':20,'facts_after':20,'units_emitted':30}]}
    row={'status':'PASS','retained_c_sha256':entry['c_sha256'],'selective':stage}
    if legacy:
        (folder/'stock').mkdir();(folder/'stock/program.c').write_bytes(b'C output');row['stock']={'status':'PASS'}
    else:row.update(source_sha256=entry['part']['source_sha256'],asset_sha256=entry['part']['asset_sha256'])
    v7.save(folder/'pair.json',row)
    identity={'comp_sha256':'compiler'};bp=tmp_path/'v7.json';v8p=tmp_path/'v8.json';report=out/'report.json'
    parent={'schema':'py2bend.b03v9-certify-build.v1','source_sha256':'source','v7_report':str(bp),'v8_report':str(v8p),'selection':[{'id':1,'c_sha256':entry['c_sha256']}],'pairs' if legacy else 'retained_pairs':[{'part':1,'byte_identical':True}]}
    if not legacy:parent['validation_identity']=identity
    v7.save(report,parent)
    assert v9.prior_retained(entry,[report],identity,bp,v8p,'source')['reference_kind']=='REUSED_VERIFIED_COMPARISON'
    assert v9.prior_retained(entry,[report],identity,bp,v8p,'different') is None
    c.write_bytes(b'tampered')
    assert v9.prior_retained(entry,[report],identity,bp,v8p,'source') is None


def test_parent_emitter_cache_reused_without_relabeling(tmp_path,monkeypatch):
    fn,folder,p,bend,cc,calls,emitter=setup_build(tmp_path,monkeypatch)
    env={'PY2BEND_IMAGE_ID':'image'}
    old=fn(folder,p,bend,cc,env,2**30,None,emitter)
    prior=tmp_path/'old';shutil.copytree(folder,prior/'full');calls.clear()
    newcert=tmp_path/'newcert.json';v7.save(newcert,{'status':v9.GOOD})
    compact=v9.Emitter(['bun','compact/main.ts'],{'id':'compact'},{},tmp_path,{},newcert,{},parent=emitter.validation_report,parent_identity=emitter.identity)
    result=fn(folder,p,bend,cc,env,2**30,[prior],compact)
    assert not calls and result['reused_from'] and result['recipe']==old['recipe']
    assert result['emitter_validation_report']==str(emitter.validation_report)
    # A changed old cert is not usable even when C and object hashes agree.
    v7.save(emitter.validation_report,{'status':'FAIL'})
    with pytest.raises(ValueError,match='prior certification changed'):fn(folder,p,bend,cc,env,2**30,[prior],compact)


def test_parent_cache_rejects_unapproved_identity_or_certificate(tmp_path,monkeypatch):
    fn,folder,p,bend,cc,calls,emitter=setup_build(tmp_path,monkeypatch)
    env={'PY2BEND_IMAGE_ID':'image'};old=fn(folder,p,bend,cc,env,2**30,None,emitter)
    newcert=tmp_path/'newcert.json';v7.save(newcert,{'status':v9.GOOD})
    new=v9.Emitter(['bun','compact'],{'id':'compact'},{},tmp_path,{},newcert,{},parent=emitter.validation_report,parent_identity=emitter.identity)
    recipe={k:v for k,v in old['recipe'].items() if k!='native_emitter'}
    assert new.accepts_prior(old,recipe)
    assert not new.accepts_prior({**old,'emitter_validation_report':'foreign.json'},recipe)
    assert not new.accepts_prior({**old,'recipe':{**recipe,'native_emitter':{'id':'foreign'}}},recipe)
    new.expected_c={'1':'wrong'}
    with pytest.raises(ValueError,match='differs from retained stock'):new.accepts_prior(old,recipe)


def test_cached_input_drift_refused(tmp_path,monkeypatch):
    fn,folder,p,bend,cc,calls,emitter=setup_build(tmp_path,monkeypatch)
    env={'PY2BEND_IMAGE_ID':'image'};fn(folder,p,bend,cc,env,2**30,None,emitter)
    prior=tmp_path/'old';shutil.copytree(folder,prior/'full');calls.clear();(prior/'full/part001/program.bend').write_bytes(b'bad')
    with pytest.raises(ValueError,match='cached input drift'):fn(folder,p,bend,cc,env,2**30,[prior],emitter)
    assert not calls


def test_full_failure_details_include_actual_blocker():
    failed={'status':'BEND_TO_C_MEMORY_BUDGET_STOP','stages':{'BEND_TO_C':{'status':'MEMORY_BUDGET_STOP','exit_code':-9,'elapsed_seconds':430.813,'peak_sampled_combined_bytes':17188499456,'budget_bytes':17179869184}},'diagnostic':'PASS_BEGIN pass 3','stderr_path':'part022/stderr.log'}
    r={'stages':{'FULL_BINARY':{'status':'PART_22_BEND_TO_C_MEMORY_BUDGET_STOP','parts':{'1':{'status':'PASS'},'22':failed}}}}
    x=v9.failure_details(r)[0];assert x['part']=='22' and x['exit']==-9 and x['stage']=='BEND_TO_C' and x['seconds']==430.813 and x['diagnostic']=='PASS_BEGIN pass 3'
    assert v9.failure_details({'stages':{'FULL_BINARY':{'status':'ELF_LINK_FAILED','logs':{'stderr':'ld failed'}}}})[0]['status']=='ELF_LINK_FAILED'
    assert not v9.failure_details({'stages':{'FULL_BINARY':{'status':'COMPLETE_ELF_BUILT_NOT_CERTIFIED'}}})


def test_parent_certificate_revalidates_retained_and_paired_witnesses(tmp_path,monkeypatch):
    monkeypatch.setattr(v9.v8,'report_path',lambda x:Path(x))
    run=tmp_path/'build';run.mkdir();d=tmp_path/'validation';d.mkdir();report=d/'report.json';cert=d/'certification.json'
    ident={'id':'original'};m={'source_sha256':'source'};bp=tmp_path/'v7.json';v8p=tmp_path/'v8.json';sha=hashlib.sha256(b'C').hexdigest()
    rows=[{'id':i,'c_sha256':sha} for i in range(4)]
    retained=[{'part':i,'byte_identical':True} for i in (1,2,3)]
    summary={'baseline_seconds':5,'candidate_seconds':3,'baseline_unit_emissions':9,'candidate_unit_emissions':7,'facts_final':10}
    pairs=[{'part':0,**summary,'byte_identical':True} for _ in range(2)]
    for name in ('timing-control','timing-control-reverse'):
        pair=d/name;pair.mkdir();stage={'status':'PASS','c_sha256':sha,'profile':[{'event':'PASS_END','facts_after':10}]}
        for arm in ('stock','selective'):
            (pair/arm).mkdir();(pair/arm/'program.c').write_bytes(b'C')
        v7.save(pair/'pair.json',{'status':'PASS','part':0,'retained_c_sha256':sha,'summary':summary,'stock':stage,'selective':stage})
    rec={'status':v9.GOOD,'identity':ident,'source_sha256':'source','manifest_sha256':'manifest','pairs':pairs,'retained_pairs':retained,'summary':{},'production_promotion':False}
    v7.save(cert,rec);v7.save(report,{'validation_identity':ident,'source_sha256':'source','v7_report':str(bp),'v8_report':str(v8p),'full_build_report':str(run/'report.json'),'certification':str(cert),'pairs':pairs,'retained_pairs':retained,'validation_summary':{}})
    monkeypatch.setattr(v9,'prior_retained',lambda *args:{'byte_identical':True})
    assert v9.parent_certificate([report],ident,m,'manifest',bp,v8p,rows,[run])==(cert,rec)
    (d/'timing-control/selective/program.c').write_bytes(b'tampered')
    with pytest.raises(ValueError,match='witness corrupted'):v9.parent_certificate([report],ident,m,'manifest',bp,v8p,rows,[run])
