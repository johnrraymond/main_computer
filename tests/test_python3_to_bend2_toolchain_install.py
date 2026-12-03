from pathlib import Path
import os
import json
import shutil
import subprocess
from unittest.mock import patch

import pytest
from tools.python3_to_bend2 import toolchain_install as install, native_execution as native
from tools.python3_to_bend2.__main__ import main


def result(code=0, stdout='', stderr=''):
    return subprocess.CompletedProcess([], code, stdout, stderr)


def test_install_cli_dispatch():
    with patch.object(install, 'main', return_value=0) as mocked:
        assert main(['install', '--wsl']) == 0
        mocked.assert_called_once_with(['--wsl'])


@pytest.mark.parametrize('check,expected', [
    (result(stdout='ALL PROOFS CHECK\n'),0),
    (result(stdout='ALL PROOFS CHECK\n',stderr="wsl: Failed to start the systemd user session for 'test'. See journalctl for more details.\n"),0),
    (result(stdout="wsl: Failed to start the systemd user session for 'test'. See journalctl for more details.\nALL PROOFS CHECK\n"),0),
    (result(stdout='ALL PROOFS CHECK\nUse --verdict for mathematical validity.\n'),2),
    (result(1,stderr='Error: BendTT infrastructure: missing lean'),2),
    (result(0,stdout='ALL PROOFS CHECK\n',stderr='unrecognized warning'),2),
])
def test_install_demands_real_kernel_verdict(check,expected):
    with patch.object(install.sys,'platform','win32'), patch.object(install,'install_cbmc',return_value=True) as cbmc, patch.object(install,'install_peer',return_value=True) as peer, patch.object(native,'_wsl',side_effect=[result(stdout='BEND_INSTALL DEPENDENCIES_READY\n'),check]) as wsl:
        assert install.main(['--wsl']) == expected
        assert wsl.call_count == 2
        assert cbmc.call_count == (1 if expected == 0 else 0)
        assert peer.call_count == (1 if expected == 0 else 0)
        assert wsl.call_args.args[0].startswith('unset BENDTT\n')
        assert wsl.call_args.args[-1] == '--verdict'
        assert wsl.call_args.kwargs['source'] == install._PROBE


def test_failed_setup_never_checks_kernel():
    with patch.object(install.sys,'platform','win32'), patch.object(native,'_wsl',return_value=result(1,stderr='download failed')) as wsl:
        assert install.main(['--wsl']) == 2
        assert wsl.call_count == 1


def executable(path, body):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('#!/bin/sh\nset -eu\n'+body+'\n',encoding='utf-8')
    path.chmod(0o700)


@pytest.mark.skipif(os.name!='posix' or not shutil.which('sh'),reason='POSIX setup transport')
@pytest.mark.parametrize('existing_lean',[True,False])
def test_reuse_bend_and_provision_only_missing_lean(tmp_path, existing_lean):
    home=tmp_path/'home'; home.mkdir()
    bindir=tmp_path/'bin'
    bend=home/'.bend/bin/bend'
    executable(bend, 'echo "bend 2.0.40"')
    lean=home/'.elan/toolchains/leanprover--lean4---v4.34.0/bin'
    if existing_lean:
        executable(lean/'lean', 'echo "Lean (version 4.34.0, test)"')
        executable(lean/'leanc', 'exit 0')
    executable(home/'.elan/bin/elan', r'''
[ "$*" = 'toolchain install leanprover/lean4:v4.34.0' ]
echo installed >> "$HOME/elan-log"
p="$HOME/.elan/toolchains/leanprover--lean4---v4.34.0/bin"
mkdir -p "$p"
printf '#!/bin/sh\necho "Lean (version 4.34.0, test)"\n' > "$p/lean"
printf '#!/bin/sh\nexit 0\n' > "$p/leanc"
chmod +x "$p/lean" "$p/leanc"
''')
    executable(bindir/'curl','echo unexpected-download >&2; exit 19')
    env={**os.environ,'HOME':str(home),'PATH':str(bindir)+':/usr/bin:/bin'}
    for _ in range(2):
        done=subprocess.run(['sh','-c',install._INSTALL,'setup',str(bend)],env=env,capture_output=True,text=True)
        assert done.returncode==0, done.stderr
        assert 'BEND_INSTALL DEPENDENCIES_READY' in done.stdout
    assert (home/'elan-log').exists() != existing_lean
    if not existing_lean:
        assert (home/'elan-log').read_text()=='installed\n'


@pytest.mark.skipif(os.name!='posix' or not shutil.which('sh'),reason='POSIX setup transport')
def test_refuse_wrong_existing_bend_before_install(tmp_path):
    bend=tmp_path/'bend'; executable(bend,'echo "bend 2.0.41"')
    done=subprocess.run(['sh','-c',install._INSTALL,'setup',str(bend)],env={**os.environ,'HOME':str(tmp_path)},capture_output=True,text=True)
    assert done.returncode!=0
    assert 'existing compiler preserved' in done.stderr
    assert not (tmp_path/'.elan').exists()


@pytest.mark.skipif(os.name!='posix' or not shutil.which('sh'),reason='POSIX setup transport')
def test_managed_install_discoverable_by_normal_runner(tmp_path):
    bend=tmp_path/'.bend/py3-bend2/2.0.40/bin/bend'
    executable(bend,'echo "bend 2.0.40"')
    done=subprocess.run(['sh','-c',native._VERSION,'setup','bend'],env={**os.environ,'HOME':str(tmp_path),'PATH':'/usr/bin:/bin'},capture_output=True,text=True)
    assert done.returncode==0 and done.stdout.strip()=='bend 2.0.40'


def cbmc_result(status='SUCCESS', code=0, verdict='success', description='setup_probe'):
    return result(code, json.dumps([{'result':[{'description':description,'status':status}]}, {'cProverStatus':verdict}]))


@pytest.mark.parametrize('checked,negative,expected', [
    (cbmc_result(), False, True),
    (cbmc_result('FAILURE',10,'failure'), True, True),
    (cbmc_result('FAILURE',10,'failure'), False, False),
    (cbmc_result(), True, False),
    (cbmc_result(description='unrelated'), False, False),
    (result(stdout='VERIFICATION SUCCESSFUL'), False, False),
    (result(stdout='[]'), False, False),
    (cbmc_result('UNKNOWN'), False, False),
])
def test_cbmc_verdict(checked, negative, expected):
    assert install._cbmc_verdict(checked, negative=negative) == expected


def test_cbmc_install_checks_both_controls_before_saving_pin():
    pin = {'image_id':'sha256:'+'1'*64,'registry_digest':install.cbmc_container.REPOSITORY+'@sha256:'+'2'*64}
    with patch.object(install.cbmc_container,'prepare',return_value=pin), patch.object(install.cbmc_container,'run',side_effect=[result(stdout='6.11.0 (cbmc)'),cbmc_result(),cbmc_result('FAILURE',10,'failure')]) as run, patch.object(install.cbmc_container,'save_pin') as save:
        assert install.install_cbmc(42)
        assert run.call_args_list[1].args[-1]==install._CBMC_POSITIVE
        assert run.call_args_list[2].args[-1]==install._CBMC_NEGATIVE
        save.assert_called_once_with(pin)


def test_cbmc_failure_prevents_install_success():
    with patch.object(install.sys,'platform','win32'), patch.object(install,'install_cbmc',return_value=False), patch.object(install,'install_peer',return_value=True), patch.object(native,'_wsl',side_effect=[result(stdout='BEND_INSTALL DEPENDENCIES_READY\n'),result(stdout='ALL PROOFS CHECK\n')]):
        assert install.main(['--wsl'])==2


def test_failed_cbmc_pull_never_runs_probe():
    with patch.object(install.cbmc_container,'prepare',side_effect=install.cbmc_container.ContainerError('pull failed')), patch.object(install.cbmc_container,'run') as run:
        assert not install.install_cbmc(42)
        run.assert_not_called()


@pytest.mark.parametrize('version,negative',[('6.11.0 (cbmc)',cbmc_result()),('6.12.0 (cbmc)',cbmc_result('FAILURE',10,'failure'))])
def test_wrong_version_or_negative_control_prevents_pin(version,negative):
    with patch.object(install.cbmc_container,'prepare',return_value={}), patch.object(install.cbmc_container,'run',side_effect=[result(stdout=version),cbmc_result(),negative]), patch.object(install.cbmc_container,'save_pin') as save:
        assert not install.install_cbmc(42)
        save.assert_not_called()


PEER_OK = result(stdout='BEND_INSTALL_PEER VERIFIED\n')


def test_peer_reuses_verified_dependencies():
    with patch.object(native, '_wsl', return_value=PEER_OK) as wsl, patch.object(install.subprocess, 'run') as apt:
        assert install.install_peer(42)
        wsl.assert_called_once_with(install._PEER_INSTALL, 'bend', install._PEER_CHECK, timeout=42)
        apt.assert_not_called()


@pytest.mark.parametrize('apt_code,second,expected', [(0, PEER_OK, True), (1, PEER_OK, False), (0, result(1), False)])
def test_peer_bootstraps_pip_only_when_missing(apt_code, second, expected):
    with patch.object(native, '_wsl', side_effect=[result(42), second]) as wsl, patch.object(install.subprocess, 'run', return_value=result(apt_code)) as apt:
        assert install.install_peer(42) is expected
        assert wsl.call_count == (1 if apt_code else 2)
        assert apt.call_args.args[0] == ['wsl.exe', '--user', 'root', '--cd', '/', '--exec', 'sh', '-c', install._PEER_APT]
        assert 'python3-pip' in install._PEER_APT


@pytest.mark.parametrize('failure', [result(1), result(stdout='not verified'), result(1, stdout='BEND_INSTALL_PEER VERIFIED\n')])
def test_peer_refuses_failed_verification_without_root_install(failure):
    with patch.object(native, '_wsl', return_value=failure), patch.object(install.subprocess, 'run') as apt:
        assert not install.install_peer(42)
        apt.assert_not_called()


@pytest.mark.parametrize('ok', [True, False])
def test_peer_only_skips_compiler_and_cbmc(ok):
    with patch.object(install.sys, 'platform', 'win32'), patch.object(install, 'install_peer', return_value=ok) as peer, patch.object(native, '_wsl') as wsl, patch.object(install, 'install_cbmc') as cbmc:
        assert main(['install', '--wsl', '--peer-only']) == (0 if ok else 2)
        peer.assert_called_once_with(1800, 'bend')
        wsl.assert_not_called()
        cbmc.assert_not_called()


def test_full_setup_requires_peer():
    with patch.object(install.sys, 'platform', 'win32'), patch.object(install, 'install_peer', return_value=False) as peer, patch.object(install, 'install_cbmc') as cbmc, patch.object(native, '_wsl', side_effect=[result(stdout='BEND_INSTALL DEPENDENCIES_READY\n'),result(stdout='ALL PROOFS CHECK\n')]):
        assert install.main(['--wsl']) == 2
        peer.assert_called_once_with(1800, 'bend')
        cbmc.assert_not_called()


@pytest.mark.skipif(os.name != 'posix' or not shutil.which('sh'), reason='POSIX setup transport')
@pytest.mark.parametrize('state,pip_available,expected', [('ready', False, 0), ('missing', False, 42), ('missing', True, 0)])
def test_peer_shell_quoting_and_idempotence(tmp_path, state, pip_available, expected):
    executable(tmp_path/'python3', r'''case "$1" in
-c)
  if [ -f "$HOME/ready" ]; then echo 'BEND_INSTALL_PEER VERIFIED'; exit 0; fi
  exit 1 ;;
-m)
  [ "$2" = pip ]
  case "$3" in
    --version) [ -f "$HOME/pip" ] ;;
    install)
      shift 3
      if [ "$1" = --help ]; then echo --break-system-packages; exit 0; fi
      [ "$#" = 4 ]
      [ "$1" = --user ] && [ "$2" = --break-system-packages ]
      [ "$3" = 'cryptography>=42,<49' ] && [ "$4" = 'websockets>=13,<17' ]
      echo installed >> "$HOME/install-log"
      touch "$HOME/ready" ;;
    *) exit 99 ;;
  esac ;;
*) exit 99 ;;
esac''')
    if state == 'ready': (tmp_path/'ready').touch()
    if pip_available: (tmp_path/'pip').touch()
    env = {**os.environ, 'HOME': str(tmp_path), 'PATH': str(tmp_path)+':/usr/bin:/bin'}
    for _ in range(2):
        checked = subprocess.run(['sh', '-c', install._PEER_INSTALL, 'setup', 'bend', install._PEER_CHECK], env=env, capture_output=True, text=True)
        assert checked.returncode == expected, checked.stderr
        assert ('BEND_INSTALL_PEER VERIFIED' in checked.stdout) == (expected == 0)
    log = tmp_path/'install-log'
    assert log.exists() == (state == 'missing' and pip_available)
    if log.exists(): assert log.read_text() == 'installed\n'
