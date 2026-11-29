import json
import subprocess
from unittest.mock import patch

import pytest
from tools.python3_to_bend2 import cbmc_container as c
from tools.python3_to_bend2 import service_ledger_cbmc as ledger
from types import SimpleNamespace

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
        assert ledger.check(source,tmp_path,args)['status']=='UNAVAILABLE_OR_TIMEOUT'
        call.assert_not_called()


def test_ledger_uses_same_image_and_records_identity(tmp_path):
    source=tmp_path/'test.c';source.write_text('int main(void){}');c.save_pin(PIN,tmp_path)
    args=SimpleNamespace(cbmc='auto',docker='docker',wsl=True,timeout=42,project_root=tmp_path)
    props=[{'description':x,'status':'SUCCESS'} for x in ('exact aggregate conservation','reserve return contract','charge return contract','unrelated slot unchanged','lookup selects first matching ID','operation total delta','aggregate byte capacity','unwind')]
    out=json.dumps([{'result':props},{'cProverStatus':'success'}])
    with patch.object(c,'run',return_value=result(stdout=out)) as run:
        ev=ledger.check(source,tmp_path,args)
        assert ev['status']=='VERIFIED_CONCRETE_SERIAL_LEDGER'
        assert ev['image_id']==PIN['image_id'] and ev['registry_digest']==PIN['registry_digest']
        run.assert_called_once_with('docker',PIN,ledger.SCRIPT,42,source.read_bytes())
