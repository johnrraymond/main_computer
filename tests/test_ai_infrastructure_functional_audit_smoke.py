from pathlib import Path
from tools import ai_infrastructure_functional_audit_smoke as audit


def trace(status='PASS', path='main_computer/rag_assisted_thinking_v4.py', truncated=False):
    return {'nodeid':'tests/test_example.py::test_ok[a]','status':status,'trace_truncated':truncated,'edges':[{'callee':[path,'run',42],'caller':['tests/test_example.py','test_ok',1],'calls':1}]}


def test_gate_requires_actual_callable_evidence():
    selector='tests/test_example.py::test_ok'
    expected=['main_computer/rag_assisted_thinking_v4.py']
    assert audit.evaluate_gate('X',[selector],expected,[trace()],0)['status']=='PASS_FIXTURE'
    assert audit.evaluate_gate('X',[selector],expected,[trace(path='main_computer/other.py')],0)['status']=='PARTIAL_FIXTURE'
    assert audit.evaluate_gate('X',[selector],expected,[trace(truncated=True)],0)['status']=='PARTIAL_FIXTURE'
    assert audit.evaluate_gate('X',[selector],expected,[trace('FAIL')],1)['status']=='FAIL_FIXTURE'
    assert audit.evaluate_gate('X',[selector],expected,[],4)['status']=='BLOCKED_OR_TEST_ERROR'
    assert audit.evaluate_gate('X',[selector],expected,[trace()],0,True)['status']=='TIMEOUT'


def test_failed_and_skipped_traces_never_promote_authority():
    p='main_computer/rag_assisted_thinking_v4.py'
    inv={'inventory':[{'path':p,'kind':'runtime_source','capabilities':['rag_orchestration'],'entrypoint_import_chain':['main_computer/cli.py',p]}],'capabilities':[]}
    rows,_,_=audit.build_map(inv,[],{'X':[trace('FAIL'),trace('SKIP_OR_INCOMPLETE'),trace(truncated=True)]})
    assert not rows[0]['fixture_observed']
    assert not rows[0]['deletion_authorized']
    assert not rows[0]['production_observed']
    rows,_,_=audit.build_map(inv,[],{'X':[trace()]})
    assert rows[0]['observed_functions']==[{'symbol':'run','line':42}]
    assert rows[0]['proposed_disposition']=='CONSOLIDATE_INTO'
    assert not rows[0]['production_observed']


def test_mirror_excludes_history_and_user_games(tmp_path):
    root=tmp_path/'source';root.mkdir()
    for rel in ['main_computer/core.py','main_computer/web/index.html','tools/patching/reports/old/main_computer/core.py','runtime/data.json','game_projects/webgl-demo/game.json','game_projects/private/game.json','game_projects/webgl-demo/runtime/state.json']:
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('fixture')
    destination=tmp_path/'copy';destination.mkdir()
    proof=audit.copy_snapshot(root,destination)
    assert proof['bundled_game_manifest_present']
    assert proof['files']==3
    assert (destination/'main_computer/web/index.html').is_file()
    assert not (destination/'tools/patching/reports').exists()
    assert not (destination/'game_projects/private').exists()


def test_probe_captures_calls_not_module_imports(tmp_path, monkeypatch):
    root=tmp_path/'repo';root.mkdir(); (root/'main_computer').mkdir(); (root/'tests').mkdir()
    (root/'main_computer'/'fixture_ai02.py').write_text('def used():\n    return 7\ndef unused():\n    return 8\n')
    (root/'tests'/'test_fixture.py').write_text('from main_computer.fixture_ai02 import used\ndef test_ok():\n    assert used()==7\n')
    import subprocess, sys, os
    # Run real profiling in a fresh process; import the audit from the real source.
    real_root=Path(audit.__file__).resolve().parents[1]
    env=dict(os.environ,PYTHONPATH=os.pathsep.join([str(root),str(real_root)]),PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    # Existing installed main_computer may be a regular package. Make fixture explicit.
    (root/'main_computer'/'__init__.py').write_text('')
    trace_path=tmp_path/'trace.jsonl'
    cp=subprocess.run([sys.executable,'-m','tools.ai_infrastructure_functional_audit_smoke','--_probe',str(trace_path),'tests/test_fixture.py::test_ok'],cwd=root,env=env,capture_output=True,text=True,timeout=30)
    assert cp.returncode==0, cp.stdout+cp.stderr
    rows=audit.read_trace(trace_path)
    assert len(rows)==1 and rows[0]['status']=='PASS'
    symbols={e['callee'][1] for e in rows[0]['edges']}
    assert 'used' in symbols and 'unused' not in symbols and '<module>' not in symbols
