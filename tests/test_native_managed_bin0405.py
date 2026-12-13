"""Offline harness boundary regressions; never contacts GitHub or Docker."""
import json
from pathlib import Path
import subprocess
import sys
from types import SimpleNamespace

import pytest
from tools.native_managed import run, guest
from main_computer.revision_service.binaries import raw_manifest
from main_computer.revision_service import official_binaries as o


def fixture_pair(tmp_path, monkeypatch):
    folder=tmp_path/'release';folder.mkdir()
    h=bytearray(20);h[:6]=b'\x7fELF\x02\x01';h[16:18]=(2).to_bytes(2,'little');h[18:20]=(62).to_bytes(2,'little')
    assets={}; artifacts={}
    for service in ('seh','stable-hub'):
        binary=folder/(service+'-linux-x86_64');binary.write_bytes(h+service.encode())
        evidence=folder/(service+'-verification.json');evidence.write_bytes(b'{}')
        assets[binary.name]=run.fingerprint(binary);assets[evidence.name]=run.fingerprint(evidence)
        size,sha=assets[binary.name];evsize,evsha=assets[evidence.name]
        artifacts[service]={'entry':o.SERVICE_ENTRIES[service],'source_revision':('a' if service=='seh' else 'b')*40,'blob_sha256':sha,'size':size,'platform':'linux-x86_64','evidence_sha256':evsha,'evidence_size':evsize,'admission':'scoped-native-testing-only'}
    m=folder/'manifest.json';m.write_bytes(raw_manifest({'schema':'mc.revision.official-binaries.v3','repository':run.REPOSITORY,'channel':'safe-mode','tag':'safe-27','sequence':27,'artifacts':artifacts}))
    assets[m.name]=run.fingerprint(m)
    return folder,run.selection_from_manifest(m.read_bytes(),assets[m.name][1])


def test_pair_pins_every_asset_and_elf(tmp_path,monkeypatch):
    folder,selection=fixture_pair(tmp_path,monkeypatch);assets=selection.assets
    assert set(run.verify_pair(folder,selection))==set(assets)
    (folder/'stable-hub-linux-x86_64').write_bytes(b'not an ELF')
    with pytest.raises(RuntimeError,match='asset mismatch'):run.verify_pair(folder,selection)


def test_wrong_arch_refused_even_when_hash_matches(tmp_path,monkeypatch):
    folder,selection=fixture_pair(tmp_path,monkeypatch);assets=selection.assets
    p=folder/'seh-linux-x86_64';data=bytearray(p.read_bytes());data[18:20]=(183).to_bytes(2,'little');p.write_bytes(data)
    m=json.loads((folder/'manifest.json').read_bytes());size,digest=run.fingerprint(p)
    m['artifacts']['seh'].update(size=size,blob_sha256=digest)
    raw=raw_manifest(m);(folder/'manifest.json').write_bytes(raw)
    selection=run.selection_from_manifest(raw,run.fingerprint(folder/'manifest.json')[1])
    with pytest.raises(RuntimeError,match='Linux x86-64'):run.verify_pair(folder,selection)


def test_remote_latest_pin_before_fetch(tmp_path,monkeypatch):
    _,selection=fixture_pair(tmp_path,monkeypatch)
    class Remote:
        def latest(self):return 'safe-2'
        def get(self,*args):pytest.fail('unreviewed release fetched')
    r=run.PinnedRemote(Remote(),selection)
    assert r.latest()==selection.tag
    with pytest.raises(RuntimeError,match='Unexpected'):r.get('safe-2','manifest.json',tmp_path/'x',65536)
    assert not r.fetches


def test_receiver_remote_rejects_unknown_or_corrupt(tmp_path,monkeypatch):
    folder,selection=fixture_pair(tmp_path,monkeypatch);assets=selection.assets
    class Remote:
        def get(self,tag,name,path,maxsize):Path(path).write_bytes(b'corrupt')
    remote=run.PinnedRemote(Remote(),selection)
    with pytest.raises(RuntimeError,match='Unexpected'):remote.get(selection.tag,'manifest.sig',tmp_path/'x',64)
    with pytest.raises(RuntimeError,match='Pinned download mismatch'):remote.get(selection.tag,'manifest.json',tmp_path/'x',65536)
    assert remote.fetches==['manifest.json']


def test_receiver_uses_incumbent_v2_in_disposable_state(tmp_path,monkeypatch):
    from main_computer.revision_service import official_binaries as o
    from main_computer.revision_service.service import RevisionError
    folder,selection=fixture_pair(tmp_path,monkeypatch);assets=selection.assets;calls=[];active={}
    class Remote:
        def latest(self):return selection.tag
        def get(self,tag,name,path,maximum):Path(path).write_bytes((folder/name).read_bytes())
    class Service:
        def __init__(self,root,remote):self.root=root;self.remote=remote;root.mkdir(parents=True,exist_ok=True);calls.append(root)
        def status(self):return {'autoUpdate':True,'active':active.get(self.root,''),'cache':'VERIFIED_SCOPED_BUILD' if active.get(self.root) else 'NOT_INSTALLED'}
        def directory(self,digest):return folder
        def pull_latest(self,automatic):
            assert automatic is True;self.remote.latest()
            for name in (['manifest.json'] if active.get(self.root) else assets):
                self.remote.get(selection.tag,name,self.root/'temporary',assets[name][0])
            active[self.root]=selection.digest;return self.status()
        def safe_mode(self):
            try:self.remote.latest()
            except RevisionError as exc:
                assert exc.code=='OFFICIAL_REMOTE_UNAVAILABLE';return {**self.status(),'offline':True}
            pytest.fail('Expected outage')
    monkeypatch.setattr(o,'SCHEMA','mc.revision.official-binaries.v3');monkeypatch.setattr(o,'FILES',tuple(assets));monkeypatch.setattr(o,'GitHubReleases',Remote);monkeypatch.setattr(o,'OfficialBinaries',Service)
    report={};cache=tmp_path/'lab'/'receiver-state'
    assert run.receive(cache,report,selection)==folder
    assert report['status']=='PASS' and report['fresh_cache'] and report['offline_cache_reuse'] and report['interrupted_first_install_refused']
    assert set(report['first_downloads'])==set(assets) and report['repeat_downloads']==['manifest.json']
    assert all(p.is_relative_to(tmp_path/'lab') for p in calls) and len(set(calls))==2
    assert not list(cache.parent.glob('interrupted-*'))


def test_signed_v1_refused_before_receiver_access(tmp_path,monkeypatch):
    from main_computer.revision_service import official_binaries as o
    _,selection=fixture_pair(tmp_path,monkeypatch)
    monkeypatch.setattr(o,'SCHEMA','mc.revision.official-binaries.v1')
    with pytest.raises(RuntimeError,match='not BIN03B3-compatible'):run.receive(tmp_path,{},selection)


def test_stage_only_approved_git_revision_and_peer_text(tmp_path,monkeypatch):
    root=tmp_path/'repo';root.mkdir()
    def git(*args):return subprocess.check_output(['git',*args],cwd=root,stderr=subprocess.STDOUT).decode().strip()
    git('init');git('config','user.name','Fixture');git('config','user.email','fixture@example.invalid')
    files={'main_computer/seh/relay.py':'# original\n','main_computer/stable_hub.py':'# stable\n','main_computer/runtime-secret.json':'secret','tools/stable_hub_lab/run_lab.py':'# peer\n','deploy/hub-topology/smoke-topology.json':'{}'}
    for name,data in files.items():p=root/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_text(data)
    git('add','.');git('commit','-m','fixture');monkeypatch.setattr(run,'SOURCE',git('rev-parse','HEAD'))
    (root/'main_computer/seh/relay.py').write_text('# dirty')
    # Use actual established compiler probes, not a locally invented fake contract.
    compiler=root/'tools/python3_to_bend2';compiler.mkdir(parents=True)
    for name in ('b01_b02_acceptance.py','service_transport_gate.py',*run.PROBES):
        original=run.ROOT/'tools/python3_to_bend2'/name
        assert original.is_file(),f'Missing established probe {name}'
        (compiler/name).write_bytes(original.read_bytes())
    dest=tmp_path/'staged';row=run.stage_inputs(root,dest,'all')
    assert row['source_revision']==run.SOURCE
    assert (dest/'source/main_computer/seh/relay.py').read_text()=='# original\n'
    assert not (dest/'source/main_computer/runtime-secret.json').exists() and not (dest/'source.zip').exists()
    for path in (dest/'unbound.py',dest/'bound.py',dest/'guest.py'):compile(path.read_bytes(),str(path),'exec')


def test_docker_isolation_and_exact_container_cleanup(tmp_path,monkeypatch):
    cid='a'*64;image='sha256:'+'b'*64;calls=[];stage=tmp_path/'inputs';release=tmp_path/'release';stage.mkdir();release.mkdir()
    def command(args,**kw):
        calls.append(args)
        if args[1]=='create':return cid.encode()
        assert args==['docker','inspect',cid]
        return json.dumps([{'HostConfig':{'NetworkMode':'none','Privileged':False,'PortBindings':{}},'Mounts':[{'RW':False},{'RW':False}]}]).encode()
    def subprocess_run(args,**kw):
        calls.append(args)
        if args[1]=='cp':(Path(args[-1])/'report.json').write_text(json.dumps({'status':'PASS','lane':'combined','gates':{name:{'status':'PASS'} for name in run.expected_gates('combined')}}))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(run,'command',command);monkeypatch.setattr(run,'live',lambda args,path,timeout:0);monkeypatch.setattr(run.subprocess,'run',subprocess_run)
    result=run.run_guest(tmp_path,image,stage,release,'combined');assert result['status']=='PASS'
    create=calls[0];assert create[create.index('--network')+1]=='none' and '--privileged' not in create and '-p' not in create and '--env' not in create
    assert create.count('--mount')==2 and all(create[i+1].endswith('readonly') for i,x in enumerate(create) if x=='--mount')
    assert calls[-1]==['docker','rm','-f','-v',cid]


def test_guest_requires_actual_pass_not_empty(tmp_path,monkeypatch):
    monkeypatch.setattr(guest,'OUT',tmp_path);monkeypatch.setattr(guest,'REPORT',{'status':'INCOMPLETE','gates':{}})
    assert guest.gate('positive',lambda:{'ok':True})
    assert not guest.gate('failure',lambda:guest.require(False,'expected failure'))
    guest.blocked('dependency','not ready')
    rows=json.loads((tmp_path/'report.json').read_text())['gates']
    assert [rows[n]['status'] for n in ('positive','failure','dependency')]==['PASS','FAIL','BLOCKED']


def test_missing_or_blocked_gate_never_counts_as_pass():
    report={'status':'PASS','lane':'seh','gates':{name:{'status':'PASS'} for name in run.EXPECTED_SEH}}
    assert run.guest_passed('seh',report)
    report['gates'].pop('SEH_UNBOUND');assert not run.guest_passed('seh',report)
    report['gates']['SEH_UNBOUND']={'status':'BLOCKED'};assert not run.guest_passed('seh',report)


def test_fdb_package_paths_match_guest_start_and_image_preflight(tmp_path, monkeypatch):
    dockerfile=(run.ROOT/'deploy/native-managed/Dockerfile').read_text()
    assert 'test -x /usr/sbin/fdbserver' in dockerfile
    assert '/usr/sbin/fdbserver --version' in dockerfile
    assert 'test -x /usr/bin/fdbcli' in dockerfile
    assert '/usr/bin/fdbcli --version' in dockerfile
    assert "ctypes.CDLL('/usr/lib/libfdb_c.so')" in dockerfile
    assert '/usr/bin/fdbserver' not in dockerfile
    monkeypatch.setattr(guest,'OUT',tmp_path)
    monkeypatch.setattr(guest,'clean_env',lambda:{})
    starts=[];calls=[]
    class Owned:
        def __init__(self,name,args):starts.append(args)
        def start(self):return self
        def alive(self):pass
        def stop(self):pytest.fail('Healthy fixture unexpectedly stopped')
    def cli(args,**kwargs):
        calls.append(args)
        return SimpleNamespace(returncode=0,stdout=b'{"client":{"database_status":{"available":true}}}')
    monkeypatch.setattr(guest,'Owned',Owned)
    monkeypatch.setattr(guest.subprocess,'run',cli)
    cluster=tmp_path/'fdb.cluster'
    guest.fdb_start(cluster,True)
    guest.fdb_start(cluster,False)
    assert [a[0] for a in starts]==['/usr/sbin/fdbserver']*2
    assert [a[0] for a in calls]==['/usr/bin/fdbcli']*3
    assert [a[a.index('--exec')+1] for a in calls]==['configure new single ssd','status json','status json']


def test_disposable_fdb_cluster_string_and_no_rewrite(tmp_path, monkeypatch):
    import re
    out=tmp_path/'out';out.mkdir()
    monkeypatch.setattr(guest,'OUT',out)
    cluster=tmp_path/'work'/'fdb'/'fdb.cluster'
    assert guest.create_lab_cluster(cluster)==cluster
    initial=cluster.read_bytes()
    assert re.fullmatch(rb'[A-Za-z0-9_]+:[A-Za-z0-9]+@127\.0\.0\.1:4500\n',initial)
    assert (out/'fdb-initial-cluster.txt').read_bytes()==initial
    with pytest.raises(FileExistsError):guest.create_lab_cluster(cluster)
    assert cluster.read_bytes()==initial


def test_guest_http_and_readiness_against_loopback(monkeypatch):
    # Exercise the actual HTTP client, parsing and exception path, not a mocked
    # guest.http function. This catches the former module/function collision.
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread
    from http.client import HTTPException
    health={'ok':True,'service':'main_computer.stable_hub','hub_id':'smoke-hub1',
            'cluster_id':'fixture','temporal':{'configured':False}}
    identity={'hub_id':'smoke-hub1','cluster_id':'fixture','network':{'network_kind':'smoke'}}
    requests=[]
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(self.path)
            if self.path=='/health' and requests.count('/health')==1:
                # Force a real HTTPException on the first readiness request.
                self.close_connection=True
                return
            row=health if self.path=='/health' else identity
            data=json.dumps(row).encode()
            self.send_response(200);self.send_header('Content-Length',str(len(data)))
            self.end_headers();self.wfile.write(data)
        def log_message(self,*args):pass
    with ThreadingHTTPServer(('127.0.0.1',0),Handler) as server:
        thread=Thread(target=server.serve_forever,daemon=True);thread.start()
        try:
            port=server.server_address[1]
            assert guest.http_client.HTTPException is HTTPException
            proc=SimpleNamespace(alive=lambda:None,attest=lambda:'fixture-native-sha')
            result=guest.wait_hub(proc,port,'smoke-hub1','fixture')
            assert result=={'health':health,'identity':identity,'native_sha256':'fixture-native-sha'}
            assert requests==['/health','/health','/api/hub/v1/hub-identity']
            assert guest.http(port,'/health')==(200,health)
            with pytest.raises(RuntimeError,match='Wrong Hub health identity'):
                guest.wait_hub(proc,port,'wrong-hub','fixture')
        finally:
            server.shutdown();thread.join(timeout=5)


def test_native_slh_failure_trace_scoped_and_reported(tmp_path,monkeypatch,capsys):
    monkeypatch.setattr(guest,'OUT',tmp_path)
    monkeypatch.setattr(guest,'WORK',tmp_path)
    monkeypatch.setattr(guest,'REPORT',{'processes':[],'gates':{}})
    monkeypatch.setenv('UNRELATED_HOST_SECRET','never-forward')
    env=guest.native_stable_hub_env()
    assert env==dict(guest.clean_env(),PY3_SERVICE_FAILURE_TRACE='1',PY3_SERVICE_EXCEPTION_TRACE='1')
    assert 'PY3_SERVICE_FAILURE_TRACE' not in guest.clean_env()
    assert 'UNRELATED_HOST_SECRET' not in env
    # Actual subprocess failure; verify trace survives the owned-process path.
    marker='PY3_SERVICE_PRIMITIVE_FAILURE command=fixture objects=5/65536 bytes=120/67108864'
    code='import os,sys; assert os.environ["PY3_SERVICE_FAILURE_TRACE"]=="1"; print("other stderr",file=sys.stderr); print('+repr(marker)+',file=sys.stderr); sys.exit(1)'
    fixture_env=dict(env);fixture_env.pop('LD_LIBRARY_PATH',None)
    proc=guest.Owned('fixture',[sys.executable,'-c',code],env=fixture_env).start()
    try:
        assert proc.p.wait(timeout=10)==1
        with pytest.raises(RuntimeError,match='exited 1'):proc.alive()
        report=json.loads((tmp_path/'report.json').read_text())
        assert report['processes'][0]['native_primitive_failure_trace']==[marker]
        out=capsys.readouterr().out
        assert marker in out and 'other stderr' not in out
    finally:proc.stop()
    assert guest.native_failure_trace(tmp_path/'fixture-0.stderr.log')==[marker]


def test_native_slh_launch_argv_matches_python_service_contract():
    import argparse
    import ast
    root=Path(__file__).resolve().parents[1]
    tree=ast.parse((root/'main_computer/stable_hub.py').read_text(encoding='utf8'))
    parser=next(node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name=='_build_parser')
    namespace={'argparse':argparse}
    exec(compile(ast.Module(body=[parser],type_ignores=[]),'<stable-hub-parser>','exec'),namespace)
    argv=guest.native_stable_hub_argv('/work/stable-hub-linux-x86_64','/work/topology.json','smoke-hub1',8870)
    assert argv==['/work/stable-hub-linux-x86_64','--topology','/work/topology.json','--hub-id','smoke-hub1','--bind-host','127.0.0.1','--bind-port','8870']
    args=namespace['_build_parser']().parse_args(argv[1:])
    assert vars(args)=={'topology':'/work/topology.json','hub_id':'smoke-hub1','bind_host':'127.0.0.1','bind_port':8870,'print_identity':False}
