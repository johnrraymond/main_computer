import json
import subprocess
from unittest.mock import patch

import pytest
from tools.python3_to_bend2 import cbmc_container as c
from tools.python3_to_bend2 import service_ledger_cbmc as ledger
from types import SimpleNamespace
from pathlib import Path
from tools.python3_to_bend2 import service_ledger_decomposition as cut
from tools.python3_to_bend2 import service_ledger_proof as proof
from tools.python3_to_bend2.production_policy import compile_candidate

PIN={'release':c.RELEASE,'image_id':'sha256:'+'1'*64,'registry_digest':c.REPOSITORY+'@sha256:'+'2'*64}


def result(code=0, stdout='', stderr=''):
    return subprocess.CompletedProcess([],code,stdout,stderr)


def test_first_install_resolves_release_and_checks_image(tmp_path):
    with patch.object(c,'call',return_value=result()) as call, patch.object(c,'inspect',return_value=PIN) as inspect:
        assert c.prepare('docker',42,tmp_path)==PIN
        call.assert_called_once_with('docker','pull',c.RELEASE,timeout=42)
        assert [x.args[1] for x in inspect.call_args_list]==[c.RELEASE,PIN['image_id']]
        assert not c.pin_path(tmp_path).exists()


def test_reuse_does_not_pull_or_resolve_tag(tmp_path):
    c.save_pin(PIN,tmp_path)
    with patch.object(c,'call') as call, patch.object(c,'inspect',return_value=PIN):
        assert c.prepare('docker',42,tmp_path)==PIN
        call.assert_not_called()


def test_restore_uses_digest_only(tmp_path):
    c.save_pin(PIN,tmp_path)
    with patch.object(c,'call',return_value=result()) as call, patch.object(c,'inspect',side_effect=[None,PIN]):
        assert c.prepare('docker',42,tmp_path)==PIN
        call.assert_called_once_with('docker','pull',PIN['registry_digest'],timeout=42)


def test_changed_image_refused(tmp_path):
    c.save_pin(PIN,tmp_path)
    with patch.object(c,'inspect',return_value={**PIN,'image_id':'sha256:'+'3'*64}):
        with pytest.raises(c.ContainerError): c.prepare('docker',42,tmp_path)


def test_pin_is_not_silently_replaced(tmp_path):
    c.save_pin(PIN,tmp_path)
    c.save_pin(PIN,tmp_path)
    with pytest.raises(c.ContainerError): c.save_pin({**PIN,'image_id':'sha256:'+'3'*64},tmp_path)
    assert c.load_pin(tmp_path)==PIN


@pytest.mark.parametrize('row',[{'Id':PIN['image_id'],'Os':'windows','RepoDigests':[PIN['registry_digest']]},{'Id':PIN['image_id'],'Os':'linux','RepoDigests':[]},{'Id':'latest','Os':'linux','RepoDigests':[PIN['registry_digest']]}])
def test_inspect_rejects_unpinnable_images(row):
    with patch.object(c,'call',return_value=result(stdout=json.dumps([row]))):
        with pytest.raises(c.ContainerError): c.inspect('docker',c.RELEASE,42)


def test_inspect_records_official_digest():
    with patch.object(c,'call',return_value=result(stdout=json.dumps([{'Id':PIN['image_id'],'Os':'linux','RepoDigests':[PIN['registry_digest']]}]))):
        assert c.inspect('docker',c.RELEASE,42)==PIN


def test_run_is_offline_by_id_and_stdin_only():
    with patch.object(c,'require_local'), patch.object(c,'call',side_effect=[result(),result(1,stderr='No such container')]) as call:
        assert c.run('docker',PIN,'checker',42,b'actual code').returncode==0
        args=call.call_args_list[0].args
        assert PIN['image_id'] in args and '--pull=never' in args and '--network=none' in args
        assert '--read-only' in args and '--user=65532:65532' in args and '--cap-drop=ALL' in args
        assert not any(x in args for x in ('-v','--volume','--mount','--privileged',c.RELEASE))
        assert call.call_args_list[0].kwargs['source']==b'actual code'
        assert call.call_args_list[1].args==('docker','rm','-f',args[args.index('--name')+1])


def test_timeout_removes_container():
    with patch.object(c,'require_local'), patch.object(c,'call',side_effect=[subprocess.TimeoutExpired('docker',42),result()]) as call:
        with pytest.raises(subprocess.TimeoutExpired): c.run('docker',PIN,'checker',42)
        assert call.call_args_list[-1].args[1:3]==('rm','-f')


def test_cleanup_failure_refuses_evidence():
    with patch.object(c,'require_local'), patch.object(c,'call',side_effect=[result(),result(1,stderr='daemon failed')]):
        with pytest.raises(c.ContainerError): c.run('docker',PIN,'checker',42)


def test_missing_pin_never_installs_during_verification(tmp_path):
    source=tmp_path/'test.c';source.write_text('int main(void){}')
    args=SimpleNamespace(cbmc='auto',docker='docker',wsl=True,timeout=42,project_root=tmp_path)
    with patch.object(c,'call') as call:
        assert ledger.check(source,tmp_path,args)['status']=='INFRASTRUCTURE_FAILURE'
        call.assert_not_called()


@pytest.fixture
def ledger_folder(tmp_path):
    context=tmp_path/'candidate'
    compile_candidate(Path(__file__).resolve().parents[1],context)
    folder=tmp_path/'ledger';proof.generate(context,folder)
    return folder


def fake_checker(*args, **kwargs):
    props=[{'description':x,'status':'SUCCESS'} for x in set(sum((list(v) for v in cut.REQUIRED.values()),[])+['unwind'])]
    return result(stdout=json.dumps([{'result':props},{'cProverStatus':'success'}]))


def test_ledger_uses_same_image_and_records_identity(tmp_path,ledger_folder):
    source=ledger_folder/'ledger_harness.c';c.save_pin(PIN,tmp_path)
    args=SimpleNamespace(cbmc='auto',docker='docker',wsl=True,timeout=42,project_root=tmp_path)
    with patch.object(c,'run',side_effect=fake_checker) as run:
        ev=ledger.check(source,ledger_folder,args)
        assert ev['status']=='VERIFIED_CUTPOINTS_REVIEWED_COMPOSITION'
        assert ev['image_id']==PIN['image_id'] and ev['registry_digest']==PIN['registry_digest']
        assert len(ev['cases'])==run.call_count==len(cut.CASES)
        assert not ev['not_run']
        for name,call in zip(cut.CASES,run.call_args_list):
            assert call.args[:3]==('docker',PIN,ledger.SCRIPT)
            assert 0<call.args[3]<=42
            assert call.args[4]==(ledger_folder/f'cutpoint-{name}.c').read_bytes()
            assert call.kwargs=={'memory_mb':4096,'cpus':2.0}


def test_oom_is_inspected_and_cleaned_up():
    with patch.object(c,'require_local'), patch.object(c,'call',side_effect=[result(137),result(stdout='true'),result()]) as call:
        r=c.run('docker',PIN,'checker',42,memory_mb=1024,cpus=1.5)
        assert 'CBMC_CONTAINER_OOM_KILLED' in r.stderr
        args=call.call_args_list[0].args
        assert args[args.index('--memory')+1]==args[args.index('--memory-swap')+1]=='1024m'
        assert args[args.index('--cpus')+1]=='1.5'
        assert call.call_args_list[-1].args[1:3]==('rm','-f')
        assert ledger.classify(r,r.stdout,r.stderr,[])['status']=='RESOURCE_EXHAUSTED'


def test_timeout_keeps_primary_error_when_cleanup_fails():
    with patch.object(c,'require_local'),patch.object(c,'call',side_effect=[subprocess.TimeoutExpired('solver',42),subprocess.TimeoutExpired('cleanup',15)]):
        with pytest.raises(subprocess.TimeoutExpired) as err:c.run('docker',PIN,'checker',42)
        assert err.value.cmd=='solver'
        assert 'Cleanup of py3-bend2-cbmc-' in err.value.__notes__[0]


def test_docker_daemon_failure_not_missing_image():
    with patch.object(c,'call',return_value=result(1,stderr='Cannot connect to the Docker daemon')):
        with pytest.raises(c.ContainerError,match='inspection failed'):c.inspect('docker',PIN['image_id'],30)


def test_first_nonpass_aborts_later_operations(tmp_path,ledger_folder):
    source=ledger_folder/'ledger_harness.c';c.save_pin(PIN,tmp_path)
    args=SimpleNamespace(cbmc='auto',docker='docker',wsl=True,timeout=42,project_root=tmp_path)
    with patch.object(c,'run',side_effect=[fake_checker(),subprocess.TimeoutExpired('solver',1)]) as run:
        ev=ledger.check(source,ledger_folder,args)
        assert run.call_count==2 and ev['status']=='TIMEOUT'
        assert ev['cases']['initial']['status']=='VERIFIED_LOCAL_C_OBLIGATION'
        assert ev['not_run']==list(cut.CASES[2:])
        assert (ledger_folder/'cbmc-initial.json').exists()
        assert json.loads((ledger_folder/'cbmc-progress.json').read_text())==ev


def test_changed_cutpoint_refused_before_solver(tmp_path,ledger_folder):
    c.save_pin(PIN,tmp_path)
    args=SimpleNamespace(cbmc='auto',docker='docker',wsl=True,timeout=42,project_root=tmp_path)
    f=ledger_folder/'cutpoint-reserve.c';f.write_bytes(f.read_bytes()+b'\n')
    with patch.object(c,'run') as run:
        ev=ledger.check(ledger_folder/'ledger_harness.c',ledger_folder,args)
        assert ev['status']=='PROOF_INPUT_REFUSED'
        assert 'differs from generated inventory' in ev['error']
        run.assert_not_called()


def test_missing_local_property_never_passes(tmp_path,ledger_folder):
    c.save_pin(PIN,tmp_path)
    args=SimpleNamespace(cbmc='auto',docker='docker',wsl=True,timeout=42,project_root=tmp_path)
    props=[{'description':'zero initial total','status':'SUCCESS'}]
    with patch.object(c,'run',return_value=result(stdout=json.dumps([{'result':props},{'cProverStatus':'success'}]))) as run:
        ev=ledger.check(ledger_folder/'ledger_harness.c',ledger_folder,args)
        assert ev['status']=='FAILED_OR_INCOMPLETE'
        assert ev['not_run']==list(cut.CASES[1:]) and run.call_count==1


def _checker_json(descriptions, *, code=0, prover='success', extras=()):
    props = [{'description': desc, 'property': f'main.assertion.{i}', 'status': 'SUCCESS'}
             for i, desc in enumerate(descriptions, 1)]
    return result(code, json.dumps([{'result': props + list(extras)}, {'cProverStatus': prover}]))


def test_reserve_scan_success_without_explicit_unwind_row():
    # Representative reconstruction of the observed 17 successful properties.
    # Not a copy of the original raw checker output, which was not supplied.
    props = list(cut.REQUIRED['reserve_scan']) + [f'generated safety check {i}' for i in range(11)]
    r = _checker_json(props)
    ev = ledger.classify(r, r.stdout, r.stderr, cut.REQUIRED['reserve_scan'])
    assert ev['status'] == 'VERIFIED_CONCRETE_SERIAL_LEDGER'
    assert ev['property_count'] == 17 and ev['unwind_property_count'] == 0
    assert ev['missing_required_properties'] == ev['rejection_reasons'] == []
    assert '--unwind 83 --unwinding-assertions' in ledger.SCRIPT
    assert '--no-unwinding-assertions' not in ledger.SCRIPT
    assert '--partial-loops' not in ledger.SCRIPT


@pytest.mark.parametrize('status,code,prover,expected', [
    ('FAILURE', 10, 'failure', 'UNWIND_INCOMPLETE'),
    ('FAILURE', 0, 'success', 'UNWIND_INCOMPLETE'),
    ('UNKNOWN', 0, 'success', 'FAILED_OR_INCOMPLETE'),
    ('SUCCESS', 0, 'success', 'VERIFIED_CONCRETE_SERIAL_LEDGER'),
])
def test_unwind_rows_still_require_success(status, code, prover, expected):
    r = _checker_json(cut.REQUIRED['reserve_scan'], code=code, prover=prover,
                      extras=[{'description':'unwinding assertion loop 0',
                               'property':'arbitrary_slot.unwind.0','status':status}])
    ev = ledger.classify(r, r.stdout, r.stderr, cut.REQUIRED['reserve_scan'])
    assert ev['status'] == expected
    assert ev['unwind_property_count'] == 1


def test_missing_scan_assertion_diagnosed_even_if_checker_succeeds():
    required = cut.REQUIRED['reserve_scan']
    r = _checker_json(required[1:])
    ev = ledger.classify(r, r.stdout, r.stderr, required)
    assert ev['status'] == 'FAILED_OR_INCOMPLETE'
    assert ev['missing_required_properties'] == [required[0]]
    assert ev['rejection_reasons'] == ['MISSING_REQUIRED_PROPERTY']


@pytest.mark.parametrize('output', ['{}', '[null]', '[{"result":null}]',
                                      '[{"result":[null]}]', '[{"result":[{"status":"SUCCESS"}]}]'])
def test_invalid_result_shapes_refused(output):
    ev = ledger.classify(result(stdout=output), output, '', cut.REQUIRED['reserve_scan'])
    assert ev['status'] == 'FAILED_OR_INCOMPLETE'
    assert ev['rejection_reasons'] == ['INVALID_CHECKER_JSON']


def test_all_cases_without_synthetic_unwind_row(tmp_path, ledger_folder):
    c.save_pin(PIN, tmp_path)
    args = SimpleNamespace(cbmc='auto', docker='docker', wsl=True, timeout=42, project_root=tmp_path)
    replies = [_checker_json(cut.REQUIRED[name]) for name in cut.CASES]
    with patch.object(c, 'run', side_effect=replies) as run:
        ev = ledger.check(ledger_folder/'ledger_harness.c', ledger_folder, args)
    assert ev['status'] == 'VERIFIED_CUTPOINTS_REVIEWED_COMPOSITION'
    assert run.call_count == len(cut.CASES)
    assert all(row['unwind_property_count'] == 0 for row in ev['cases'].values())
    assert ev['unwind_policy']['assertions_enabled'] is True
    assert ev['unwind_policy']['explicit_property_row_required'] is False
    assert not ev['not_run']


@pytest.mark.parametrize('code,prover,extras,expected', [
    (10, 'failure', [{'description':'arithmetic safety','status':'FAILURE'}], 'PROPERTY_REJECTED'),
    (0, 'success', [{'description':'arithmetic safety','status':'UNKNOWN'}], 'FAILED_OR_INCOMPLETE'),
    (1, 'success', [], 'FAILED_OR_INCOMPLETE'),
    (0, 'failure', [], 'FAILED_OR_INCOMPLETE'),
])
def test_other_incomplete_or_rejected_results_not_accepted(code, prover, extras, expected):
    required = cut.REQUIRED['reserve_scan']
    r = _checker_json(required, code=code, prover=prover, extras=extras)
    ev = ledger.classify(r, r.stdout, r.stderr, required)
    assert ev['status'] == expected
    assert ev['rejection_reasons']
