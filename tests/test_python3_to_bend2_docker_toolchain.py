from pathlib import Path
from types import SimpleNamespace
import json
import subprocess
import threading
import pytest
from tools.python3_to_bend2 import docker_toolchain as d, docker_guest as guest
from tools.python3_to_bend2 import proof_current_seh as seh
from tools.python3_to_bend2.proof_system import ProofError

ROOT=Path(__file__).resolve().parents[1]
ID='sha256:'+'a'*64
CID='b'*64


def args(**kwargs):
    return SimpleNamespace(**dict(dict(docker='docker',image=d.IMAGE,memory=None,cpus=4,pids=1024,target='seh',arguments=[]),**kwargs))


def test_context_has_actual_positive_negative_and_native_fixtures(tmp_path):
    hashes=d.make_context(ROOT,tmp_path/'context')
    assert len(hashes)==11
    assert hashes['fixtures/positive.bend']!=hashes['fixtures/negative.bend']
    assert (tmp_path/'context/fixtures/expected.txt').stat().st_size>0
    assert not any('runtime/' in f or 'main_computer/' in f for f in hashes)
    assert 'BendTT infrastructure:' in (tmp_path/'context/smoke.sh').read_text()


def test_container_is_linux_local_readonly_source_and_no_socket(tmp_path):
    folder=d.run_folder(tmp_path,'run')
    module,tail=d.selection(ROOT,'compile',[])
    cmd=d.container_args(tmp_path,folder,ID,module,tail,args(target='compile'))
    assert '--network' in cmd and cmd[cmd.index('--network')+1]=='none'
    assert '--memory' in cmd and cmd[cmd.index('--memory')+1]=='20g'
    assert cmd[cmd.index('--memory-swap')+1]=='28g'
    assert len([x for x in cmd if 'type=bind,' in x])==2
    assert any('target=/workspace,readonly' in x for x in cmd)
    assert any('target=/workspace/runtime/reports' in x for x in cmd)
    assert not any('docker.sock' in x or 'wsl.exe' in x for x in cmd)
    assert cmd[-2:]==['--native','--without-temporal']


@pytest.mark.parametrize('tail',[['--wsl'],['--bend=other'],['--lean','other'],['--resume','../outside'],['--resume','C:\\outside']])
def test_docker_refuses_legacy_toolchain_overrides_or_external_paths(tail):
    with pytest.raises(d.DockerError):d.selection(ROOT,'seh',tail)


def test_container_aliases_and_repo_relative_resume():
    assert d.selection(ROOT,'stable-hub',[])==('b03_acceptance',['--proof-only','--without-temporal'])
    assert d.selection(ROOT,'seh',['--resume',r'.\runtime\reports\case'])==('proof_current_seh',['--resume','./runtime/reports/case'])
    with pytest.raises(d.DockerError):d.selection(ROOT,'module',['production_build'])


def test_build_only_publishes_after_offline_positive_receipt(tmp_path,monkeypatch):
    monkeypatch.setattr(d,'engine_ready',lambda *a:None)
    monkeypatch.setattr(d,'make_context',lambda root,folder:{'Dockerfile':'hash'})
    monkeypatch.setattr(d,'image_id',lambda *a:ID)
    calls=[]
    def stream(cmd,log):
        calls.append(cmd)
        if cmd[1]=='build':Path(cmd[cmd.index('--iidfile')+1]).write_text(ID)
        Path(log).write_text('PY2BEND_DOCKER_TOOLCHAIN_SMOKE_PASS\n' if cmd[1]=='run' else 'built\n')
        return 0
    monkeypatch.setattr(d,'stream',stream)
    monkeypatch.setattr(d,'checked',lambda *a,**k:calls.append(a) or '')
    assert d.build(tmp_path,args())==0
    assert calls[1][calls[1].index('--network')+1]=='none'
    assert d.certified_image(tmp_path,'docker',d.IMAGE)==ID
    pin=json.loads(d.pin_path(tmp_path,d.IMAGE).read_text())
    receipt=d.pin_path(tmp_path,d.IMAGE).parent/pin['receipt']
    (receipt/'offline-smoke.log').write_text('tampered\n')
    with pytest.raises(d.DockerError,match='receipt'):d.certified_image(tmp_path,'docker',d.IMAGE)


def test_build_rejects_offline_failure_without_tagging(tmp_path,monkeypatch):
    monkeypatch.setattr(d,'engine_ready',lambda *a:None)
    monkeypatch.setattr(d,'make_context',lambda *a:{})
    monkeypatch.setattr(d,'image_id',lambda *a:ID)
    def stream(cmd,log):
        if cmd[1]=='build':Path(cmd[cmd.index('--iidfile')+1]).write_text(ID)
        Path(log).write_text('failed\n');return 0 if cmd[1]=='build' else 1
    monkeypatch.setattr(d,'stream',stream)
    monkeypatch.setattr(d,'checked',lambda *a,**k:pytest.fail('uncertified image tagged'))
    assert d.build(tmp_path,args())==2
    assert not d.pin_path(tmp_path,d.IMAGE).exists()


@pytest.mark.parametrize('state,guest_exit,expected',[({'Status':'exited','ExitCode':0,'OOMKilled':False},0,'COMMAND_PASS'),({'Status':'exited','ExitCode':0,'OOMKilled':False},2,'COMMAND_INCOMPLETE_OR_FAILED'),({'Status':'exited','ExitCode':137,'OOMKilled':True},None,'CONTAINER_OOM'),({'Status':'running','Running':True},None,'ATTACH_LOST_CONTAINER_RUNNING')])
def test_run_requires_container_and_guest_result_agreement(tmp_path,monkeypatch,state,guest_exit,expected):
    monkeypatch.setattr(d,'ensure_image',lambda *a:(ID,'REUSED_CERTIFIED_IMAGE'))
    monkeypatch.setattr(d,'host_monitor',lambda *a:None)
    calls=[]
    def checked(docker,*cmd,**kwargs):
        calls.append(cmd)
        if cmd[0]=='create':return CID
        if cmd[0]=='inspect':return json.dumps(state)
        if cmd[0]=='rm':return CID
        pytest.fail(str(cmd))
    monkeypatch.setattr(d,'checked',checked)
    def stream(cmd,log):
        if guest_exit is not None:guest.atomic_json(Path(log).parent/'guest.json',{'status':'COMMAND_EXITED','exit_code':guest_exit})
        return state.get('ExitCode',1)
    monkeypatch.setattr(d,'stream',stream)
    assert d.run(tmp_path,args())==(0 if expected=='COMMAND_PASS' else 2)
    r=json.loads(next((tmp_path/'runtime/reports/py2bend_docker').glob('run-*/report.json')).read_text())
    assert r['status']==expected
    assert any(x[0]=='rm' for x in calls)==(not state.get('Running',False))


def test_docker_resume_refuses_wsl_or_different_image(tmp_path,monkeypatch):
    monkeypatch.setenv('PY2BEND_EXECUTION_BACKEND','docker-v1');monkeypatch.setenv('PY2BEND_IMAGE_ID',ID)
    p=tmp_path/'report.json';p.write_text(json.dumps({'execution_backend':'wsl'}))
    with pytest.raises(ProofError,match='same certified image'):seh.resume_rows(p,{},SimpleNamespace(),[])
    p.write_text(json.dumps({'execution_backend':'docker-v1','toolchain_image_id':'sha256:'+'b'*64}))
    with pytest.raises(ProofError,match='same certified image'):seh.resume_rows(p,{},SimpleNamespace(),[])


def test_guest_monitor_records_cgroup_and_pids(tmp_path):
    row=guest.sample()
    assert 'memory.events' in row['cgroup'] and 'cpu.stat' in row['cgroup']
    guest.append(tmp_path/'trace.jsonl',row)
    assert json.loads((tmp_path/'trace.jsonl').read_text())['kind']=='container_sample'


@pytest.mark.parametrize('reason',['image missing','receipt missing','receipt mismatch'])
def test_automatic_provision_requires_real_build_then_receipt(tmp_path,monkeypatch,reason):
    calls=[];ready=False
    monkeypatch.setattr(d,'engine_ready',lambda *a:calls.append('engine'))
    def certify(*a):
        calls.append('certify')
        if not ready:raise d.DockerError(reason)
        return ID
    def build(*a):
        nonlocal ready
        calls.append('build');ready=True;return 0
    monkeypatch.setattr(d,'certified_image',certify);monkeypatch.setattr(d,'_build',build)
    assert d.ensure_image(tmp_path,args())==(ID,'BUILT_AND_CERTIFIED')
    assert calls==['engine','certify','build','certify']
    calls.clear()
    assert d.ensure_image(tmp_path,args())==(ID,'REUSED_CERTIFIED_IMAGE')
    assert calls==['engine','certify']


def test_automatic_build_failure_never_creates_campaign(tmp_path,monkeypatch):
    monkeypatch.setattr(d,'engine_ready',lambda *a:None)
    def missing(*a):raise d.DockerError('missing image')
    monkeypatch.setattr(d,'certified_image',missing)
    monkeypatch.setattr(d,'_build',lambda *a:2)
    monkeypatch.setattr(d,'checked',lambda *a,**k:pytest.fail('uncertified container launched'))
    assert d.run(tmp_path,args())==2
    r=json.loads(next((tmp_path/'runtime/reports/py2bend_docker').glob('run-*/report.json')).read_text())
    assert 'Automatic toolchain build/certification failed' in r['error'] and 'container_id' not in r


@pytest.mark.parametrize('engine',['windows','unavailable'])
def test_engine_not_ready_never_provisions(tmp_path,monkeypatch,engine):
    def checked(*a,**k):
        if engine=='unavailable':raise d.DockerError('daemon unavailable')
        return engine
    monkeypatch.setattr(d,'checked',checked)
    monkeypatch.setattr(d,'_build',lambda *a:pytest.fail('unexpected build'))
    with pytest.raises(d.DockerError,match='Linux|unavailable'):d.ensure_image(tmp_path,args())


def test_build_success_without_valid_receipt_is_rejected(tmp_path,monkeypatch):
    monkeypatch.setattr(d,'engine_ready',lambda *a:None)
    def missing(*a):raise d.DockerError('receipt missing')
    monkeypatch.setattr(d,'certified_image',missing)
    monkeypatch.setattr(d,'_build',lambda *a:0)
    with pytest.raises(d.DockerError,match='receipt missing'):d.ensure_image(tmp_path,args())


def test_concurrent_provision_builds_once(tmp_path,monkeypatch):
    import time
    monkeypatch.setattr(d,'engine_ready',lambda *a:None)
    results=[];builds=[]
    def certify(*a):
        if not builds:raise d.DockerError('missing')
        return ID
    def build(*a):
        time.sleep(.05);builds.append(1);return 0
    monkeypatch.setattr(d,'certified_image',certify);monkeypatch.setattr(d,'_build',build)
    threads=[threading.Thread(target=lambda:results.append(d.ensure_image(tmp_path,args()))) for _ in range(2)]
    for t in threads:t.start()
    for t in threads:t.join(5)
    assert len(builds)==1 and sorted(results)==[(ID,'BUILT_AND_CERTIFIED'),(ID,'REUSED_CERTIFIED_IMAGE')]


def test_direct_cli_routes_and_guest_does_not_recurse(monkeypatch):
    from tools.python3_to_bend2 import b03_acceptance, b03d_compile, b03_native_diagnostic
    monkeypatch.delenv('PY2BEND_EXECUTION_BACKEND',raising=False)
    calls=[];monkeypatch.setattr(d,'main',lambda argv:calls.append(argv) or 17)
    assert seh.main(['--systematic'])==17
    assert b03_acceptance.main(['--proof-only','--without-temporal'])==17
    assert b03d_compile.main(['--native','--without-temporal'])==17
    assert b03_native_diagnostic.main(['--run','runtime/reports/old'])==17
    assert calls==[['run','module','proof_current_seh','--systematic'],
                   ['run','module','b03_acceptance','--proof-only','--without-temporal'],
                   ['run','module','b03d_compile','--native','--without-temporal'],
                   ['run','module','b03_native_diagnostic','--run','runtime/reports/old']]
    monkeypatch.setattr(d.sys,'platform','linux')
    monkeypatch.setenv('PY2BEND_EXECUTION_BACKEND','docker-v1')
    assert d.route_campaign('proof_current_seh',[]) is None


@pytest.mark.parametrize('module,tail,memory',[
    ('b03d_compile',['--native'],'20g'),('b03_native_diagnostic',[],'20g'),
    ('b03_acceptance',[],'20g'),('b03_acceptance',['--proof-only'],'8g'),('proof_current_seh',[],'8g')])
def test_direct_campaign_memory_matches_alias(tmp_path,module,tail,memory):
    cmd=d.container_args(tmp_path,d.run_folder(tmp_path,'run'),ID,module,tail,args(target='module'))
    assert cmd[cmd.index('--memory')+1]==memory


def test_native_clang_is_not_lean_bundled_compiler():
    dockerfile=(ROOT/'deploy/py2bend/Dockerfile').read_text()
    smoke=(ROOT/'deploy/py2bend/smoke.sh').read_text()
    path=next(line.strip() for line in dockerfile.splitlines() if line.strip().startswith('PATH='))
    assert path.index('/usr/local/bin') < path.index('/opt/py2bend-home/.elan/toolchains/')
    assert 'CC=/usr/bin/clang-19' in dockerfile
    assert 'clang-19 libclang-common-19-dev' in dockerfile
    assert 'ln -s /usr/bin/clang-19 /usr/local/bin/clang' in dockerfile
    assert 'readlink -f "$(command -v clang)"' in smoke
    assert smoke.index('PY2BEND_NATIVE_CC_PREFLIGHT_PASS') < smoke.index('bend positive.bend --verdict')
    assert '#include <stdbool.h>' in smoke
    assert smoke.index('./headers') < smoke.index('bend execution.bend -o proof-native')
    assert 'cmp expected.txt actual.txt' in smoke


def test_old_image_without_native_cc_enrollment_refused(monkeypatch):
    labels={'org.main-computer.py2bend.backend':d.SCHEMA,
            'org.main-computer.py2bend.bend':'2.0.40',
            'org.main-computer.py2bend.lean':'4.34.0'}
    monkeypatch.setattr(d,'checked',lambda *a,**k:json.dumps([{'Id':ID,'Os':'linux','Config':{'Labels':labels}}]))
    with pytest.raises(d.DockerError,match='not the enrolled'):
        d.image_id('docker',d.IMAGE)
    labels['org.main-computer.py2bend.native-cc']='clang-19'
    assert d.image_id('docker',d.IMAGE)==ID


@pytest.mark.parametrize('module,tail,memory,swap',[
    ('b03d_compile',['--native'],None,'28g'),
    ('b03d_compile',['--native'],'20480m','28672m'),
    ('b03d_compile',[],None,'20g'),
    ('b03_native_diagnostic',[],None,'28g'),
    ('b03v_split_native_smoke',[],None,'28g'),
    ('b03_acceptance',[],None,'20g'),
    ('b03_acceptance',['--proof-only'],None,'8g'),
    ('proof_current_seh',[],None,'8g'),
    ('b03v_sharing_acceptance',[],None,'8g'),
])
def test_swap_only_for_actual_b03d_native_build(tmp_path,module,tail,memory,swap):
    cmd=d.container_args(tmp_path,d.run_folder(tmp_path,'run'),ID,module,tail,args(target='module',memory=memory))
    assert cmd[cmd.index('--memory-swap')+1]==swap


def test_b03d_native_deadline_optional(tmp_path,monkeypatch):
    from tools.python3_to_bend2 import b03d_compile as b
    monkeypatch.setattr(d,'route_campaign',lambda *a:None)
    calls=[]
    def run(*args,**kwargs):
        calls.append(kwargs['timeout']); return {'status':'SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED'}
    monkeypatch.setattr(b,'run',run)
    assert b.main(['--native','--project-root',str(tmp_path)])==0
    assert b.main(['--native','--timeout','123','--project-root',str(tmp_path)])==0
    assert calls==[None,123]
    with pytest.raises(SystemExit): b.main(['--native','--timeout','0'])


def test_swap_monitor_reports_observed_highwater(tmp_path,monkeypatch,capsys):
    from copy import deepcopy
    row=guest.sample()
    row['cgroup'].update({'memory.swap.current':'100','memory.swap.max':'8589934592','memory.swap.peak':None})
    monkeypatch.setattr(guest,'sample',lambda:deepcopy(row))
    stats={}
    guest.record_sample(tmp_path,stats)
    row['cgroup']['memory.swap.current']='40'
    guest.record_sample(tmp_path,stats)
    assert stats['observed_swap_peak_bytes']==100
    rows=[json.loads(line) for line in (tmp_path/'container-resource.jsonl').read_text().splitlines()]
    assert [r['observed_swap_peak_bytes'] for r in rows]==[100,100]
    output=capsys.readouterr().out
    assert 'swap=40 swap_limit=8589934592 swap_peak_observed=100' in output
    assert 'memory_pressure=' in output and 'processes=' in output
