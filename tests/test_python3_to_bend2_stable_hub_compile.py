"""Stable Hub diagnostics must use real source and fail closed."""
import json
from pathlib import Path
from unittest.mock import patch

from tools.python3_to_bend2 import TranslationError
from tools.python3_to_bend2.coolify import Service, discover
from tools.python3_to_bend2.stable_hub_compile import ENTRY, census, run, fingerprint
from tools.python3_to_bend2.native_execution import Preflight

ROOT = Path(__file__).resolve().parents[1]


def test_real_scope_and_sites():
    hub = next(s for s in discover(ROOT) if s.name == 'stable_hub')
    assert ENTRY in hub.modules
    assert 'main_computer/stable_hub_worker_sessions.py' in hub.modules
    assert 'main_computer/stable_hub_temporal_workflow.py' in hub.modules
    assert 'main_computer/router.py' not in hub.modules
    assert {'fdb','temporalio'} <= set(hub.external)
    c = census(ROOT,hub)
    assert any(x['module']=='fdb' and x['status']=='NO_GENERAL_LINKER_BINDING' for x in c['imports'])
    assert any(x['module'].startswith('temporalio') and x['status']=='NO_GENERAL_LINKER_BINDING' for x in c['imports'])
    assert any(x['path']==ENTRY and x['kind']=='DYNAMIC_IMPORT_OR_EXECUTION' for x in c['sites'])
    assert c['site_counts']['CONTEXT_MANAGER_AND_FINALIZATION'] > 0
    assert c['site_counts']['ASYNC_SUSPENSION'] > 0
    assert c['foreign_call_hints']


def test_real_source_only_retains_every_module(tmp_path):
    report = run(ROOT,tmp_path/'run',source_only=True)
    assert report['status'] in ('COMPILATION_BLOCKERS_RECORDED','BLOCKED_MISSING_DEPLOYMENT_INPUTS')
    assert report['whole_service']['status'] in ('REJECTED','EMITTED_NATIVE_NOT_REQUESTED')
    assert set(x['path'] for x in report['modules'])==set(report['closure']['modules'])
    assert all(x['sha256']==report['input_sha256'][x['path']] for x in report['modules'])
    assert not report['production_promotion']
    assert report['service_execution']=='NOT_RUN'
    assert json.loads((tmp_path/'run/report.json').read_text())==report


def fixture(root):
    (root/'main_computer').mkdir()
    (root/'tools/python3_to_bend2').mkdir(parents=True)
    (root/ENTRY).write_text('def main() -> int:\n    return 42\n')
    (root/'main_computer/other.py').write_text('def main() -> int:\n    return 43\n')
    return Service('stable_hub',(ENTRY,'main_computer/other.py'),(),(),(),())


def test_module_failure_does_not_stop_next_attempt(tmp_path):
    service = fixture(tmp_path)
    def translate(source, filename):
        if filename==ENTRY:
            raise TranslationError('test rejection',source=filename)
        return 'Bend fixture'
    with patch('tools.python3_to_bend2.stable_hub_compile.discover',return_value=(service,)), \
         patch('tools.python3_to_bend2.stable_hub_compile.translate',side_effect=translate), \
         patch('tools.python3_to_bend2.stable_hub_compile.native_build.build',return_value={'status':'FAILED'}), \
         patch('tools.python3_to_bend2.stable_hub_compile.native.preflight',return_value=Preflight(False,'missing')):
        r = run(tmp_path,tmp_path/'report')
    assert r['summary']['emission']=={'EMITTED':1,'REJECTED':1}
    assert r['modules'][1]['native']['status']=='BLOCKED_BY_TOOLCHAIN'
    assert r['status']=='COMPILATION_BLOCKERS_RECORDED'


def test_source_drift_fails_even_after_nominal_build(tmp_path):
    service = fixture(tmp_path)
    def build(*args,**kwargs):
        (tmp_path/ENTRY).write_text('def main() -> int:\n    return 44\n')
        return {'status':'NATIVE_BUILT'}
    with patch('tools.python3_to_bend2.stable_hub_compile.discover',return_value=(service,)), \
         patch('tools.python3_to_bend2.stable_hub_compile.native_build.build',side_effect=build), \
         patch('tools.python3_to_bend2.stable_hub_compile.native.preflight',return_value=Preflight(False,'missing')):
        r = run(tmp_path,tmp_path/'report')
    assert r['status']=='INPUT_CHANGED'


def test_full_build_success_is_not_execution_or_proof(tmp_path):
    service = fixture(tmp_path)
    with patch('tools.python3_to_bend2.stable_hub_compile.discover',return_value=(service,)), \
         patch('tools.python3_to_bend2.stable_hub_compile.native_build.build',return_value={'status':'NATIVE_BUILT'}), \
         patch('tools.python3_to_bend2.stable_hub_compile.native.preflight',return_value=Preflight(False,'missing')):
        r = run(tmp_path,tmp_path/'report')
    assert r['status']=='NATIVE_SERVICE_ENTRY_BUILT_NOT_EXECUTED'
    assert r['semantic_preservation']=='NOT_PROVED'
    assert r['service_execution']=='NOT_RUN'
    assert not r['production_promotion']
