"""Shared compiler and orchestration regressions; not native service proof."""
import json
from pathlib import Path
from unittest.mock import patch
import pytest

from tools.python3_to_bend2 import translate, TranslationError
from tools.python3_to_bend2 import service_compile, stable_hub_compile
from tools.python3_to_bend2.build import build
from tools.python3_to_bend2.compiler_semantics_gate import CASES

ROOT=Path(__file__).resolve().parents[1]


def test_both_real_closures_and_all_source_gates(tmp_path):
    report=service_compile.run(ROOT,tmp_path/'run',source_only=True)
    assert report['source_integrity']=='PASS'
    assert report['status']=='SOURCE_DIAGNOSTICS_ONLY'
    assert not report['production_promotion']
    assert report['service_functional_equivalence']=='NOT_ESTABLISHED'
    assert set(report['services'])=={'seh','stable_hub'}
    for name in report['services']:
        row=report['services'][name]
        assert row['closure_modules']==row['module_attempts']>0
        assert row['whole_service'] in ('REJECTED','FAILED','EMITTED_NATIVE_NOT_REQUESTED')
        assert row['functional_gate']=='BLOCKED_BY_WHOLE_SERVICE_BUILD'
        assert report['stages'][name+'_image']['status']=='NOT_REQUESTED'
    assert report['stages']['compiler_features']['result']['total']==len(CASES)
    assert report['stages']['compiler_features']['result']['native_matches']==0
    assert report['stages']['value_iteration']['result']['cases']==33
    assert report['stages']['seh_independent_docker_labs']['status']=='NOT_REQUESTED'
    assert json.loads((tmp_path/'run/report.json').read_text())==report
    seh=report['stages']['seh_compile']['result']
    assert seh['deployment_namespace']['scope']=='REVIEWED_DOCKERFILE_NAMESPACE_ONLY'
    assert seh['whole_service']['dependency_audit']['whole_program_semantics']=='NOT_ESTABLISHED'


def test_independent_stage_error_does_not_prevent_other_service(tmp_path):
    with patch.object(service_compile.compiler_semantics_gate,'run',side_effect=RuntimeError('fixture failure')), \
         patch.object(service_compile.value_iteration_gate,'run',return_value={'status':'EMITTED'}), \
         patch.object(service_compile.stable_hub_compile,'run',side_effect=[RuntimeError('SEH failure'),{'status':'BLOCKED','whole_service':{'status':'FAILED'}}]) as compile_gate:
        report=service_compile.run(ROOT,tmp_path/'run',source_only=True)
    assert report['stages']['compiler_features']['status']=='ERROR'
    assert report['stages']['seh_compile']['status']=='ERROR'
    assert report['stages']['stable_hub_compile']['status']=='BLOCKED'
    assert [c.kwargs['service_name'] for c in compile_gate.call_args_list]==['seh','stable_hub']
    assert report['services']['seh']['functional_gate']=='BLOCKED_BY_WHOLE_SERVICE_BUILD'


def test_source_build_never_invokes_native_compiler(tmp_path):
    entry=tmp_path/'entry.py';entry.write_text('def main()->int:\n    return 12\n')
    with patch('tools.python3_to_bend2.build.compile_native') as native:
        result=build(entry,tmp_path/'out',source_only=True)
    assert result['status']=='EMITTED_NATIVE_NOT_REQUESTED'
    assert (tmp_path/'out/program.bend').is_file()
    assert not (tmp_path/'out/program.bin').exists()
    native.assert_not_called()


def test_package_rejects_unbuilt_or_unverified_artifacts(tmp_path):
    assert service_compile.package_image({'status':'FAILED'},tmp_path,'docker',1)['status']=='BLOCKED_BY_WHOLE_SERVICE_BUILD'
    report={'status':'NATIVE_BUILT','production_promotion':False,'binary_file':'program.bin','binary_sha256':'fake'}
    (tmp_path/'program.bin').write_bytes(b'\x7fELFwrong')
    assert service_compile.package_image(report,tmp_path,'docker',1)['status']=='INVALID_BUILD_ARTIFACT'


@pytest.mark.parametrize('body',[
    'p=Path("x")\n    return p',
    'p=Path("x")\n    return str(type(p))',
    'p=Path("x")\n    p=Path("y")\n    return str(p)',
    'p=PurePosixPath("x")\n    return p.read_text(encoding="utf-8")',
])
def test_paths_do_not_escape_as_strings(body):
    with pytest.raises(TranslationError):
        translate('from pathlib import '+('PurePosixPath' if 'PurePosixPath' in body else 'Path')+'\ndef main()->str:\n    '+body+'\n')


def test_hmac_unreviewed_digest_rejected():
    with pytest.raises(TranslationError):translate('import hmac\nimport hashlib\ndef main()->str:\n    return hmac.new("a".encode(),"b".encode(),hashlib.sha512).hexdigest()\n')


def test_json_default_unreviewed_callback_rejected():
    with pytest.raises(TranslationError):translate('import json\ndef main()->str:\n    return json.dumps({"a":1},default=repr)\n')
    with pytest.raises(TranslationError):translate('import json\nimport os as str\ndef main()->str:\n    return json.dumps({"a":1},default=str)\n')


def test_file_handler_cannot_hide_arbitrary_effects():
    source='''from pathlib import Path
def location()->str:
    return "missing.txt"
def main()->str:
    try:
        return Path(location()).read_text(encoding="utf-8")
    except FileNotFoundError:
        return "missing"
'''
    with pytest.raises(TranslationError):translate(source)


def test_input_change_reports_exact_path(tmp_path):
    rel='main_computer/worker_earnings_settlement.py'
    before={rel:'original','other.py':'same'}
    after={rel:'changed','other.py':'same'}
    with patch.object(service_compile,'fingerprint',side_effect=[before,after]), \
         patch.object(service_compile.compiler_semantics_gate,'run',return_value={'status':'EMITTED'}), \
         patch.object(service_compile.value_iteration_gate,'run',return_value={'status':'EMITTED'}), \
         patch.object(service_compile.stable_hub_compile,'run',return_value={'status':'BLOCKED'}), \
         patch('tools.python3_to_bend2.service_objects_gate.run_module',return_value={'status':'EMITTED'}), \
         patch('tools.python3_to_bend2.service_objects_gate.project_attempt',return_value={'status':'REJECTED'}):
        report=service_compile.run(ROOT,tmp_path/'run',source_only=True)
    assert report['status']=='INPUT_CHANGED'
    assert report['source_integrity']=='FAIL'
    assert report['input_changes']=={rel:{'before':'original','after':'changed'}}
    assert json.loads((tmp_path/'run/report.json').read_text())==report


def test_services_only_does_not_rerun_corpus_or_promote(tmp_path):
    with patch.object(service_compile.compiler_semantics_gate,'run') as features, \
         patch.object(service_compile.value_iteration_gate,'run') as values, \
         patch.object(service_compile.stable_hub_compile,'run',return_value={'status':'BLOCKED','whole_service':{'status':'FAILED'}}) as compile_gate, \
         patch('tools.python3_to_bend2.service_objects_gate.project_attempt',return_value={'status':'REJECTED'}):
        row=service_compile.run(ROOT,tmp_path/'run',source_only=True,services_only=True)
    features.assert_not_called();values.assert_not_called()
    assert compile_gate.call_count==2
    assert row['stages']['compiler_consolidation']['status']=='NOT_RUN_SERVICES_ONLY'
    assert row['stages']['seh_independent_docker_labs']['status']=='NOT_RUN_SERVICES_ONLY'
    assert row['service_functional_equivalence']=='NOT_ESTABLISHED'
    assert row['production_promotion'] is False
