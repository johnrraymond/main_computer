import json
from pathlib import Path
import hashlib
import pytest
from tools import wec06c_smoke as s


def test_default_is_real_token_experiment():
    a=s.parser().parse_args([])
    assert a.tokens_only and not a.check_runtime and not a.probe_only
    assert a.gpu_layers==4
    assert not s.parser().parse_args(['--semantic']).tokens_only


def test_setup_binary_only_and_no_models(tmp_path):
    cmd=s.download_command('docker','sha256:test','setup',tmp_path,s.DEPENDENCIES)
    assert '--only-binary=:all:' in cmd and '--no-deps' in cmd
    assert s.WHEEL_URL+'#sha256='+s.WHEEL_HASH in cmd
    assert cmd.count('--mount')==1 and '/wheel' in cmd[cmd.index('--mount')+1]
    assert not any('/weights' in x or '/work' in x for x in cmd)
    assert 'numpy==2.3.2' in cmd and 'Pillow==11.3.0' in cmd
    assert 'nvcc' not in s.BASE_RECIPE and 'llama' not in s.BASE_RECIPE


def test_experiment_offline_and_no_host_install(tmp_path):
    a=s.parser().parse_args(['--model-store',str(tmp_path)])
    cmd=s.experiment_command('docker','sha256:test','experiment',tmp_path,tmp_path,a)
    assert cmd[cmd.index('--network')+1]=='none'
    assert cmd[cmd.index('--entrypoint')+1]=='python'
    assert cmd[cmd.index('sha256:test')+1:][:4]==['-u','-X','faulthandler','/work/wec06c_guest.py']
    assert '--read-only' not in cmd and '--tmpfs' not in cmd
    for target in ('/weights','/work'):
        assert any(x.endswith('target='+target+',readonly') for x in cmd)
    assert any(x.endswith('target=/reports') for x in cmd)
    assert '--tokens-only' in cmd
    assert not any('/wheel' in x for x in cmd)
    assert 'pip' not in s.GUEST
    compile(s.GUEST,'guest','exec')
    compile(s.SETUP,'setup','exec')


@pytest.mark.parametrize('rc,status,live,expected',[(0,'COMPLETE',True,'COMPLETE'),(0,'COMPLETE',False,'INCOMPLETE'),(132,None,False,'BLOCKED'),(2,'RUNNING',True,'INCOMPLETE'),(0,None,False,'BLOCKED')])
def test_truth_gate(tmp_path,rc,status,live,expected):
    if status:
        p=tmp_path/'run-1';p.mkdir();(p/'report.json').write_text(json.dumps({'schema':'mcel-wec06b-python-token-detection-v1','status':status,'live':live}))
    assert s.classify_guest(tmp_path,rc,s.parser().parse_args([]))[0]==expected


def test_install_is_offline_and_retained_until_commit(tmp_path):
    cmd = s.install_command('docker', 'sha256:base', 'installer', tmp_path)
    assert '--rm' not in cmd and cmd[cmd.index('--network')+1] == 'none'
    assert '--gpus' in cmd and cmd.count('--mount') == 1
    assert '/wheel' in cmd[cmd.index('--mount')+1]
    assert not any('/weights' in x or '/work' in x for x in cmd)
    assert 'pip' in s.SETUP and 'llama_supports_gpu_offload' in s.SETUP


@pytest.mark.parametrize('cached,rebuild,install_fails', [
    (False, False, False), (True, False, False), (True, True, False),
    (False, False, True), (True, True, True),
])
def test_runtime_lifecycle(tmp_path,monkeypatch,cached,rebuild,install_fails):
    calls=[]; removed=[]; images={s.OLD_IMAGE:'sha256:base'}
    if cached: images[s.RUNTIME_IMAGE]='sha256:cached'
    monkeypatch.setattr(s.shutil,'which',lambda _: 'docker')
    monkeypatch.setattr(s.subprocess,'check_output',lambda *a,**k:'linux')
    monkeypatch.setattr(s,'inspect_image',lambda docker,tag:images.get(tag))
    inventory = {spec.split('==')[0]: spec.split('==')[1] for spec in s.DEPENDENCIES}
    inventory.update(numpy='2.4.6', Pillow=None)
    inventories=[]
    def inventory_base(docker, image):
        inventories.append(image)
        return inventory
    monkeypatch.setattr(s,'installed_dependencies',inventory_base)
    monkeypatch.setattr(s.prior,'stage_source',lambda *a:{})
    monkeypatch.setattr(s,'remove_container',lambda docker,name:removed.append(name))
    monkeypatch.setattr(s,'WHEEL_HASH',hashlib.sha256(b'test').hexdigest())
    def fake(cmd, log, **kwargs):
        calls.append((cmd,log.name))
        if log.name=='setup.log':
            assert 'numpy==2.3.2' in cmd and 'Pillow==11.3.0' in cmd
            assert not any(spec in cmd for spec in s.DEPENDENCIES[2:])
            mount=cmd[cmd.index('--mount')+1]
            folder=Path(mount.split('source=',1)[1].split(',target=',1)[0]);(folder/s.WHEEL).write_bytes(b'test')
        elif log.name=='install.log':
            if install_fails: return 132
        elif log.name=='commit.log':
            assert cmd[1]=='commit' and cmd[-1]==s.RUNTIME_IMAGE
            images[s.RUNTIME_IMAGE]='sha256:published'
        elif log.name=='guest.log':
            assert images[s.RUNTIME_IMAGE] in cmd
            assert not any('/wheel' in x for x in cmd)
            p=log.parent/'run-test';p.mkdir();(p/'report.json').write_text(json.dumps({'schema':'mcel-wec06b-python-token-detection-v1','status':'COMPLETE','live':True}))
        else: pytest.fail('Unexpected command: '+str(cmd))
        return 0
    monkeypatch.setattr(s,'stream',fake)
    args=['--report-root',str(tmp_path),'--model-store',str(tmp_path)]
    assert s.main(args+(['--rebuild-runtime'] if rebuild else []))==(2 if install_fails else 0)
    names=[log for _,log in calls]
    if install_fails:
        assert names==['setup.log','install.log']
        assert any(name.endswith('-install') for name in removed)
        assert images.get(s.RUNTIME_IMAGE)==('sha256:cached' if cached else None)
    elif cached and not rebuild:
        assert names==['guest.log'] and not inventories
    else:
        assert names==['setup.log','install.log','commit.log','guest.log']
        # A subsequent experiment (even with different options) uses the same image.
        calls.clear()
        assert s.main(args+['--dont-trust-model-manifest','--gpu-layers','2'])==0
        assert [log for _,log in calls]==['guest.log']
    reports=[json.loads(p.read_text()) for p in tmp_path.glob('*/launcher.json')]
    assert all(r['status']==('BLOCKED' if install_fails else 'COMPLETE') for r in reports)
    assert any(r['runtime_reused']==(cached and not rebuild) for r in reports)


@pytest.mark.parametrize('gpu_available', [True, False])
def test_guest_initializes_dynamic_backends_before_gpu_gate(tmp_path, monkeypatch, gpu_available):
    import sys
    import types
    import subprocess
    events = []
    wheel = tmp_path / s.WHEEL
    wheel.write_bytes(b'test wheel')
    lib = tmp_path / 'lib'
    lib.mkdir()
    api = types.ModuleType('llama_cpp')
    api.__file__ = str(tmp_path / '__init__.py')
    api.llama_backend_init = lambda: events.append('init')
    ggml = types.ModuleType('llama_cpp._ggml')
    def discover(path):
        assert Path(path.value.decode('utf-8')) == lib
        assert events == ['init']
        events.append('discover')
    ggml.ggml_backend_load_all_from_path = discover
    ggml.ggml_backend_reg_count = lambda: 2
    model = types.ModuleType('tools.wec06b_python_model')
    def gate(require_gpu):
        assert require_gpu and events == ['init', 'discover']
        events.append('gate')
        if not gpu_available:
            raise RuntimeError('No GPU')
        return None, None, {'gpu_offload_supported': True}
    model.load_binding = gate
    experiment = types.ModuleType('tools.wec06b_token_detection')
    def run(args):
        assert events == ['init', 'discover', 'gate']
        events.append('experiment')
        return 0
    experiment.main = run
    for name, module in [('llama_cpp', api), ('llama_cpp._ggml', ggml),
                         ('tools.wec06b_python_model', model),
                         ('tools.wec06b_token_detection', experiment)]:
        monkeypatch.setitem(sys.modules, name, module)
    monkeypatch.setattr(subprocess, 'run', lambda *a, **k: None)
    monkeypatch.setattr(sys, 'argv', ['guest', '--gpu-layers', '4'])
    guest = s.GUEST
    if gpu_available:
        with pytest.raises(SystemExit) as exc:
            exec(compile(guest, 'guest', 'exec'), {})
        assert exc.value.code == 0 and events[-1] == 'experiment'
    else:
        with pytest.raises(RuntimeError, match='No GPU'):
            exec(compile(guest, 'guest', 'exec'), {})
        assert events[-1] == 'gate'


def test_manifest_trust_is_baseline_and_dont_trust_opts_out(tmp_path):
    args = ['--model-store', str(tmp_path)]
    for dont_trust in (False, True):
        a = s.parser().parse_args(args + (['--dont-trust-model-manifest'] if dont_trust else []))
        cmd = s.experiment_command('docker','sha256:test','experiment',tmp_path,tmp_path,a)
        assert ('--trust-model-manifest' in cmd) == (not dont_trust)
    with pytest.raises(SystemExit):
        s.parser().parse_args(args + ['--trust-model-manifest'])


def test_c3_runtime_identity_is_preserved():
    assert s.RUNTIME_IMAGE == 'main-computer/wec06c-python-cuda:cu130-2f4f702d3ef25191'


def test_selective_installer_only_requests_missing_packages():
    versions = {spec.split('==')[0]: spec.split('==')[1] for spec in s.DEPENDENCIES}
    versions.update(numpy='2.4.6', Pillow=None)
    required = s.missing_dependencies(versions)
    assert required == ('numpy==2.3.2', 'Pillow==11.3.0')
    code = s.installer_source(required)
    compile(code, 'installer', 'exec')
    assert repr(required) in code
    assert not any(spec in code for spec in s.DEPENDENCIES[2:])
    assert s.WHEEL_HASH in code and 'llama_supports_gpu_offload' in code


def test_inspection_does_not_treat_daemon_failure_as_cache_miss(monkeypatch):
    import subprocess
    for error, absent in [('Error: No such image: missing', True), ('Cannot connect to Docker daemon', False)]:
        monkeypatch.setattr(s.subprocess, 'run', lambda *a, **k: subprocess.CompletedProcess([], 1, '', error))
        if absent:
            assert s.inspect_image('docker', 'missing') is None
        else:
            with pytest.raises(RuntimeError, match='inspection failed'):
                s.inspect_image('docker', 'missing')


def test_failed_experiment_preserves_published_image(tmp_path, monkeypatch):
    images = {s.OLD_IMAGE: 'sha256:base'}
    calls = []
    monkeypatch.setattr(s.shutil, 'which', lambda _: 'docker')
    monkeypatch.setattr(s.subprocess, 'check_output', lambda *a, **k: 'linux')
    monkeypatch.setattr(s, 'inspect_image', lambda docker, tag: images.get(tag))
    monkeypatch.setattr(s, 'installed_dependencies', lambda *a: {
        spec.split('==')[0]: spec.split('==')[1] for spec in s.DEPENDENCIES})
    monkeypatch.setattr(s, 'remove_container', lambda *a: None)
    monkeypatch.setattr(s.prior, 'stage_source', lambda *a: {})
    monkeypatch.setattr(s, 'WHEEL_HASH', hashlib.sha256(b'test').hexdigest())
    def fake(cmd, log, **kw):
        calls.append(log.name)
        if log.name == 'setup.log':
            assert not any(spec in cmd for spec in s.DEPENDENCIES)
            mount = cmd[cmd.index('--mount')+1]
            folder = Path(mount.split('source=',1)[1].split(',target=',1)[0])
            (folder/s.WHEEL).write_bytes(b'test')
        elif log.name == 'commit.log':
            images[s.RUNTIME_IMAGE] = 'sha256:published'
        elif log.name == 'guest.log':
            assert 'sha256:published' in cmd
            return 2
        return 0
    monkeypatch.setattr(s, 'stream', fake)
    args = ['--report-root', str(tmp_path), '--model-store', str(tmp_path)]
    assert s.main(args) == 2
    assert calls == ['setup.log', 'install.log', 'commit.log', 'guest.log']
    calls.clear()
    assert s.main(args) == 2
    assert calls == ['guest.log']


def test_runtime_archive_load_before_provision(tmp_path, monkeypatch):
    import tools.wec06c_smoke as wec
    monkeypatch.setattr(wec, "ARCHIVE_PATH", tmp_path / "wec06c-runtime.tar")
    monkeypatch.setattr(wec, "ARCHIVE_SIDECAR", tmp_path / "wec06c-runtime.json")
    monkeypatch.setattr(wec, "ARCHIVE_DIR", tmp_path)
    assert wec.load_runtime_archive("docker") is None  # no archive yet
    (tmp_path / "wec06c-runtime.tar").write_bytes(b"tar")
    calls = []
    class R:
        returncode = 0
        stderr = ""
        stdout = "sha256:abc"
    monkeypatch.setattr(wec.subprocess, "run", lambda cmd, **kw: calls.append(cmd) or R())
    assert wec.load_runtime_archive("docker") == "sha256:abc"
    assert calls[0][1] == "load"
