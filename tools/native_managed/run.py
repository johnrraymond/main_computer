"""BIN04/05 host runner. No installation, publication, compilation or live hubs."""
from __future__ import annotations

import argparse
import ast
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import threading
import time
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[2]
# Historical research pins used by candidate.py, full_candidate.py and ELF
# comparison campaigns. Never used by the published-release CLI selection.
TAG = 'safe-1'
DIGEST = '095a86a891b83e6451668b1774fb89fd8584397c8dd280780874defdd71affc1'
SOURCE = 'fd5f4ae5b555ab484c54e14f448d1194e5292f24'
REPOSITORY = 'johnrraymond/mc_binaries'
ASSETS = {
    'manifest.json': (827, DIGEST),
    'seh-linux-x86_64': (4867328, '6ba2f093a1b00666e88ab26a15ff7a5d8dc5ec135dd603a8ccbeeb254df675ea'),
    'slh-linux-x86_64': (588297600, '050b824b704371bc606c62fec12f900e9e310876cf2fc9e8989a785ee5277a03'),
    'seh-verification.json': (1712, 'aeea2a832645b67c96fb4d536951b9d3ce4ef86ed960cf1b78711ae76097e468'),
    'slh-verification.json': (1861, '17ef5dcdd2f75350d86b7dcf4f58289e7ec69745fc855f149058dd81b0e357df'),
}
from main_computer.revision_service.official_binaries import FILES as RELEASE_FILES, SCHEMA as RELEASE_SCHEMA
BINARY_FILES = tuple(n for n in RELEASE_FILES if n.endswith('linux-x86_64'))
PROBES = ('seh_bound_probe.py', 'seh_relay_probe.py', 'seh_production_probe.py')
SCHEMA = 'mc.native-managed-acceptance.v2'
EXPECTED_SEH = {'SEH_UNBOUND','SEH_UNBOUND_ENDURANCE','SEH_REGRESSION','SEH_EXTENDED_FRAME','SEH_MAX_FRAME',
                'SEH_FRAGMENTATION','SEH_LAB_ISOLATION','SEH_OVERSIZED_FRAME','SEH_PENDING_CAPACITY','SEH_STREAM_CAPACITY',
                'SEH_BOUND_ENDURANCE','SEH_AUTH_JSON_DOMAIN'}
EXPECTED_STABLE_HUB = {'STABLE_HUB_REAL_FDB','STABLE_HUB_NATIVE_START','STABLE_HUB_CROSS_HUB_MSK','STABLE_HUB_CONCURRENT_HTTP','STABLE_HUB_WORKER_SESSION',
                'STABLE_HUB_HUB_RESTART_PERSISTENCE','STABLE_HUB_FDB_RESTART_PERSISTENCE'}


def expected_gates(lane):
    require(lane in ('seh','stable-hub','combined'),'No managed native lane for '+lane)
    return EXPECTED_SEH if lane=='seh' else EXPECTED_STABLE_HUB | ({'NATIVE_PAIR_OPAQUE_HTTP'} if lane=='combined' else set())


def guest_passed(lane, report):
    gates=report.get('gates',{})
    return report.get('status')=='PASS' and report.get('lane')==lane and set(gates)==expected_gates(lane) and all(row.get('status')=='PASS' for row in gates.values())



def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def log(*args):
    print('BIN04/05', *args, flush=True)


def save(path, row):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp-' + uuid.uuid4().hex)
    try:
        tmp.write_text(json.dumps(row, indent=2, sort_keys=True) + '\n', encoding='utf8')
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def fingerprint(path):
    h = hashlib.sha256(); size = 0
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1024*1024), b''):
            size += len(chunk); h.update(chunk)
    return size, h.hexdigest()


@dataclass(frozen=True)
class ReleaseSelection:
    tag: str
    digest: str
    sequence: int
    source_revisions: dict
    assets: dict

    @property
    def peer_revision(self):
        # Preserve the peer source used for the historical native pair tests.
        # It is a test peer, not a claim that both binaries share its revision.
        return self.source_revisions['seh']

    def provenance(self):
        return {'kind':'OFFICIAL_ACTIVE_RELEASE','tag':self.tag,
                'manifest_sha256':self.digest,'sequence':self.sequence,
                'source_revisions':self.source_revisions,
                'peer_source_revision':self.peer_revision}


def selection_from_manifest(raw, digest):
    from main_computer.revision_service import official_binaries as o
    require(hashlib.sha256(raw).hexdigest()==digest,'Selected manifest digest mismatch')
    m=o.manifest(raw)
    assets={'manifest.json':(len(raw),digest)}
    revisions={}
    for name,row in m['artifacts'].items():
        revisions[name]=row['source_revision']
        assets[name+'-linux-x86_64']=(row['size'],row['blob_sha256'])
        assets[name+'-verification.json']=(row['evidence_size'],row['evidence_sha256'])
    return ReleaseSelection(m['tag'],digest,m['sequence'],revisions,assets)


def active_selection(root):
    """Resolve once from incumbent receiver policy; do not pull or activate."""
    from main_computer.revision_service import official_binaries as o
    require(o.SCHEMA==RELEASE_SCHEMA,
            'Installed receiver is not BIN03B3-compatible; no fallback to signed v1')
    svc=o.OfficialBinaries(root/'runtime/revision-service')
    require((svc.root/'policy.sqlite3').is_file(),
            'No verified active official release; run python -m tools.revision_official_binaries pull-latest')
    state=svc.status()
    require(state.get('active') and state.get('cache')=='VERIFIED_SCOPED_BUILD',
            'No verified active official release; run python -m tools.revision_official_binaries pull-latest')
    digest=state['active']
    folder=svc.directory(digest)
    meta=folder/'manifest.json'
    require(folder.resolve()==folder.absolute() and not meta.is_symlink(),'Unsafe active release cache')
    with meta.open('rb') as f:raw=f.read(o.MAX_META+1)
    selection=selection_from_manifest(raw,digest)
    require(state['release']==o.manifest(raw) and selection.sequence<=state['highest_sequence'],
            'Active release state changed or is inconsistent')
    verify_pair(folder,selection)
    return selection


def verify_pair(folder, selection):
    require(folder.is_dir() and folder.resolve()==folder.absolute(), 'Invalid release cache directory')
    result = {}
    for name, expected in selection.assets.items():
        p = folder / name
        require(p.is_file() and not p.is_symlink(), f'Missing or unsafe release asset: {name}')
        log('VERIFY', name)
        actual = fingerprint(p)
        require(actual == expected, f'Pinned publication asset mismatch: {name}')
        if name in BINARY_FILES:
            with p.open('rb') as f: header = f.read(20)
            require(header[:6] == b'\x7fELF\x02\x01' and int.from_bytes(header[18:20], 'little') == 62
                    and int.from_bytes(header[16:18], 'little') in (2,3), 'Not Linux x86-64 ELF: '+name)
        result[name] = {'size': actual[0], 'sha256': actual[1]}
    require(selection_from_manifest((folder/'manifest.json').read_bytes(),selection.digest)==selection,
            'Wrong release manifest or artifact provenance')
    return result


class PinnedRemote:
    """Wrap only the incumbent *public* receiver, pin the reviewed release.

    Never silently test a later release. Fetch only the selected tag and exact bytes.
    No secret acquisition and no publication operations.
    """
    def __init__(self, remote, selection, *, unavailable=None, interrupt=None):
        self.selection=selection; self.remote=remote; self.fetches=[]; self.unavailable=unavailable; self.interrupt=interrupt
    def latest(self):
        if self.unavailable: self.unavailable()
        # The incumbent receiver's latest() interface is deliberately scoped
        # to the active release selected at run start. Fetch that exact public
        # tag even if a newer release appears or the operator selected a rollback.
        return self.selection.tag
    def get(self, tag, name, path, maximum):
        require(tag==self.selection.tag and name in self.selection.assets, 'Unexpected receiver asset')
        self.fetches.append(name); log('DOWNLOAD BEGIN', name, 'bytes', self.selection.assets[name][0])
        if self.interrupt and name in BINARY_FILES: self.interrupt()
        done=threading.Event();started=time.monotonic()
        def heartbeat():
            while not done.wait(5):
                try:count=Path(path).stat().st_size
                except OSError:count=0
                log('DOWNLOAD PROGRESS',name,f'{count}/{self.selection.assets[name][0]}',f'{time.monotonic()-started:.1f}s')
        monitor=threading.Thread(target=heartbeat,daemon=True);monitor.start()
        try:self.remote.get(tag,name,path,min(maximum,self.selection.assets[name][0]))
        finally:done.set();monitor.join(timeout=2)
        require(fingerprint(Path(path))==self.selection.assets[name], 'Pinned download mismatch: '+name)
        log('DOWNLOAD END', name)


def receive(state_root, report, selection):
    from main_computer.revision_service import official_binaries as o
    from main_computer.revision_service.service import RevisionError, fail
    require(o.SCHEMA==RELEASE_SCHEMA and set(o.FILES)==set(selection.assets),
            'Installed receiver is not BIN03B3-compatible; no fallback to signed v1')
    remote=PinnedRemote(o.GitHubReleases(),selection)
    svc=o.OfficialBinaries(state_root, remote=remote)
    initial=svc.status()
    require(initial['autoUpdate'] is True, 'Lab cache receiver must use default Auto Update')
    require(not initial['active'] or initial['active']==selection.digest,'Unexpected active lab release')
    log('RECEIVER initial',initial['cache'])
    state=svc.pull_latest(automatic=True)
    require(state['active']==selection.digest and state['cache']=='VERIFIED_SCOPED_BUILD' and state['autoUpdate'] is True,
            'Receiver failed to activate pinned release')
    folder=svc.directory(selection.digest)
    report['assets']=verify_pair(folder,selection); report['first_downloads']=list(remote.fetches)
    if not initial['active']:require(set(remote.fetches)==set(selection.assets),'Fresh receiver did not retrieve all five published assets')
    # New instance, same cache: metadata may be fetched; binary/evidence files must be reused.
    remote2=PinnedRemote(o.GitHubReleases(),selection)
    again=o.OfficialBinaries(state_root,remote=remote2).pull_latest(automatic=True)
    require(again['active']==selection.digest and again['cache']=='VERIFIED_SCOPED_BUILD'
            and not (set(remote2.fetches)-{'manifest.json'}),'Cache reuse failed')
    report['repeat_downloads']=remote2.fetches
    def offline(): fail('OFFICIAL_REMOTE_UNAVAILABLE','Injected disposable receiver outage.',503)
    offline_state=o.OfficialBinaries(state_root,remote=PinnedRemote(o.GitHubReleases(),selection,unavailable=offline)).safe_mode()
    require(offline_state.get('offline') is True and offline_state['active']==selection.digest,'Verified offline cache reuse failed')
    # Test a separate empty receiver, not the good cache. Interrupt before first payload.
    interrupted_root=state_root.parent/('interrupted-'+uuid.uuid4().hex)
    def interruption():fail('OFFICIAL_REMOTE_UNAVAILABLE','Injected interruption before first payload.',503)
    interrupted=o.OfficialBinaries(interrupted_root,remote=PinnedRemote(o.GitHubReleases(),selection,interrupt=interruption))
    try:
        try: interrupted.pull_latest(automatic=True)
        except RevisionError as exc: require(exc.code=='OFFICIAL_REMOTE_UNAVAILABLE','Unexpected interruption verdict')
        else: raise RuntimeError('Interrupted download was admitted')
        require(not interrupted.status()['active'],'Interrupted first install activated a partial pair')
    finally:
        if interrupted_root.exists():shutil.rmtree(interrupted_root)
    report.update(status='PASS',fresh_cache=not bool(initial['active']),offline_cache_reuse=True,
                  interrupted_first_install_refused=True,trust='PINNED_ACTIVE_MANIFEST_AND_INCUMBENT_GITHUB_RECEIVER',
                  independent_checksum='DEFERRED',release=selection.provenance(),active=selection.digest,autoUpdate=True)
    return folder


def command(args, *, cwd=ROOT, timeout=60):
    # Never print env, credentials, or Git credential helper output.
    p=subprocess.run(args,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=timeout,check=False)
    if p.returncode: raise RuntimeError(f'{args[0]} {args[1]} exited {p.returncode}: '+p.stderr.decode(errors='replace')[-3000:])
    return p.stdout


def live(args, path, *, timeout):
    log('EXEC',args[0],args[1], 'log',path)
    with path.open('w',encoding='utf8') as f:
        p=subprocess.Popen(args,cwd=ROOT,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf8',errors='replace',bufsize=1)
        def consume():
            for line in p.stdout:
                f.write(line);f.flush();print(line.rstrip(),flush=True)
        t=threading.Thread(target=consume,daemon=True);t.start()
        try:
            return p.wait(timeout=timeout)
        finally:
            if p.poll() is None:p.kill();p.wait(timeout=10)
            t.join(timeout=10)


def literal_assignment(path,name):
    tree=ast.parse(path.read_bytes())
    matches=[x.value for x in tree.body if isinstance(x,ast.Assign) and any(isinstance(t,ast.Name) and t.id==name for t in x.targets)]
    require(len(matches)==1,'Established probe assignment missing: '+name)
    return matches[0]


def stage_inputs(root, dest, lane, *, selection=None):
    """Only Git-tracked source from the approved revision, plus current peer scripts.
    No mount of the repository, home, runtime configuration or Docker socket.
    """
    peer_revision=selection.peer_revision if selection is not None else SOURCE
    assets=selection.assets if selection is not None else ASSETS
    dest.mkdir(parents=True,exist_ok=False)
    archive=dest/'source.zip'
    command(['git','archive','--format=zip','-o',str(archive),peer_revision,'main_computer','tools/stable_hub_lab/run_lab.py','deploy/hub-topology/smoke-topology.json'],cwd=root,timeout=120)
    source=dest/'source'; source.mkdir()
    files={}
    with zipfile.ZipFile(archive) as z:
        for info in z.infolist():
            rel=info.filename
            if info.is_dir():continue
            if not ((rel.startswith('main_computer/') and rel.endswith('.py')) or rel in ('tools/stable_hub_lab/run_lab.py','deploy/hub-topology/smoke-topology.json')):continue
            require(not rel.startswith('/') and '..' not in Path(rel).parts and '\\' not in rel and (info.external_attr>>16)&0o170000 != 0o120000,'Unsafe archive member')
            p=source/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(z.read(info));files[rel]=fingerprint(p)[1]
    archive.unlink()
    require('main_computer/seh/relay.py' in files and 'main_computer/stable_hub.py' in files,'Approved source archive incomplete')
    shutil.copyfile(Path(__file__).with_name('guest.py'),dest/'guest.py')
    if lane in ('seh','combined','all'):
        compiler=root/'tools/python3_to_bend2'
        driver=compiler/'b01_b02_acceptance.py'; transport=compiler/'service_transport_gate.py'
        unbound=literal_assignment(driver,'UNBOUND_PEER')
        require(isinstance(unbound,ast.BinOp) and isinstance(unbound.op,ast.Add),'Unbound probe definition changed')
        wire=ast.literal_eval(literal_assignment(transport,'PEER'))
        require('\ndef run(binary):' in wire,'Wire probe boundary changed')
        (dest/'unbound.py').write_text(wire.split('\ndef run(binary):',1)[0]+ast.literal_eval(unbound.right),encoding='utf8')
        (dest/'bound.py').write_text('\n'.join((compiler/n).read_text(encoding='utf8') for n in PROBES)+ast.literal_eval(literal_assignment(driver,'BOUND_DRIVER')),encoding='utf8')
        for n in ('b01_b02_acceptance.py','service_transport_gate.py',*PROBES):files['peer:'+n]=fingerprint(compiler/n)[1]
    for p in dest.glob('*.py'):files['generated:'+p.name]=fingerprint(p)[1]
    data={'source_revision':peer_revision,'source_and_peer_sha256':files,'release_assets':assets}
    if selection is not None:data['artifact_provenance']=selection.provenance()
    save(dest/'input-manifest.json',data)
    return {'source_revision':peer_revision,'files':len(files),'input_manifest_sha256':fingerprint(dest/'input-manifest.json')[1]}


def build_image(run):
    context=run/'image-context';context.mkdir()
    for name in ('Dockerfile','requirements.txt'):shutil.copyfile(ROOT/'deploy/native-managed'/name,context/name)
    tag='mc-native-managed:'+hashlib.sha256(b''.join((context/n).read_bytes() for n in ('Dockerfile','requirements.txt'))).hexdigest()[:16]
    # Use only our small dependency context; no application or binary is built.
    try: inspect=command(['docker','image','inspect','--format','{{.Id}} {{.Architecture}} {{.Os}}',tag]).decode().strip()
    except RuntimeError:
        require(live(['docker','build','--platform','linux/amd64','-t',tag,str(context)],run/'image-build.log',timeout=1800)==0,'Lab dependency image build failed')
        inspect=command(['docker','image','inspect','--format','{{.Id}} {{.Architecture}} {{.Os}}',tag]).decode().strip()
    image,arch,os_name=inspect.split();require(re.fullmatch(r'sha256:[a-f0-9]{64}',image) and arch=='amd64' and os_name=='linux','Wrong lab image platform')
    return image


def run_guest(run, image, staged, folder, lane):
    name='mc-native-lab-'+uuid.uuid4().hex[:16]; label='org.main-computer.native-lab='+name
    # No host ports, no host network, no credentials, no host state writable.
    args=['docker','create','--name',name,'--label',label,'--platform','linux/amd64','--network','none','--init','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','512','--memory','12g','--cpus','4','--mount',f'type=bind,source={folder},target=/release,readonly','--mount',f'type=bind,source={staged},target=/inputs,readonly',image,'python','-u','/inputs/guest.py',lane]
    cid=command(args,timeout=60).decode().strip();require(re.fullmatch(r'[a-f0-9]{64}',cid),'Docker did not return a container ID')
    row={'container_id':cid,'image':image,'lane':lane,'network':'none','status':'INCOMPLETE'}
    save(run/(lane+'-container.json'),row)
    try:
        inspection=json.loads(command(['docker','inspect',cid]))[0]
        hc=inspection['HostConfig'];require(hc['NetworkMode']=='none' and not hc.get('Privileged') and not hc.get('PortBindings') and all(not m['RW'] for m in inspection['Mounts']),'Isolation contract failed')
        try:row['exit']=live(['docker','start','-a',cid],run/(lane+'-console.log'),timeout=3600)
        except subprocess.TimeoutExpired:row['timeout']=True
    finally:
        # Stop only the exact newly created container before retrieving logs.
        out=run/lane;out.mkdir(exist_ok=True)
        try:
            cleanup=subprocess.run(['docker','stop','--time','5',cid],capture_output=True,timeout=30)
            row['stop_exit']=cleanup.returncode
            copied=subprocess.run(['docker','cp',cid+':/out/.',str(out)],capture_output=True,timeout=90)
            row['report_copy_exit']=copied.returncode
        finally:
            removed=subprocess.run(['docker','rm','-f','-v',cid],capture_output=True,timeout=30)
            row['cleanup_exit']=removed.returncode
            save(run/(lane+'-container.json'),row)
    if (out/'report.json').is_file():row['guest']=json.loads((out/'report.json').read_text(encoding='utf8'))
    row['status']='PASS' if row.get('exit')==0 and row.get('cleanup_exit')==0 and row.get('report_copy_exit')==0 and guest_passed(lane,row.get('guest',{})) else 'FAIL'
    return row


def main(argv=None):
    ap=argparse.ArgumentParser(description=__doc__);ap.add_argument('lane',choices=('plan','receiver','seh','stable-hub','combined','all'),default='all',nargs='?')
    args=ap.parse_args(argv)
    try:selection=active_selection(ROOT)
    except Exception as exc:
        log('ACTIVE RELEASE REFUSED',f'{type(exc).__name__}: {exc}');return 1
    base=ROOT/'runtime/reports/native-managed'/selection.tag
    if args.lane=='plan':
        print(json.dumps({'release':selection.tag,'manifest_sha256':selection.digest,'source_revisions':selection.source_revisions,'peer_source_revision':selection.peer_revision,'assets':selection.assets,'lanes':['receiver','seh','stable-hub','combined'],'unimplemented':['slh'],'expected_guest_gates':{'seh':sorted(EXPECTED_SEH),'stable-hub':sorted(EXPECTED_STABLE_HUB),'combined':sorted(expected_gates('combined'))},'isolation':'Docker network none, real disposable local FDB, no host ports, no installation changes','production_promotion':False},indent=2));return 0
    run=base/'runs'/uuid.uuid4().hex;run.mkdir(parents=True)
    report={'schema':SCHEMA,'status':'INCOMPLETE','release':selection.tag,'manifest_sha256':selection.digest,'source_revisions':selection.source_revisions,'peer_source_revision':selection.peer_revision,'production_promotion':False,'lane':args.lane,'gates':{},'remaining':['local organization-SLH native executable not implemented; organization-SLH/SEH TLS integration not exercised','Temporal excluded from published profile','full service certification and installer integration not established']}
    log('REPORT',run/'report.json');save(run/'report.json',report)
    # Separate lab cache, never resident revision-service state. Serialize cache mutation.
    lock=base/'receiver.lock';owned=False
    try:
        try: lock.mkdir();owned=True
        except FileExistsError:raise RuntimeError('Managed receiver lock exists; confirm no other lab run, then remove only '+str(lock))
        row={};report['gates']['receiver']=row
        folder=receive(base/'receiver-state',row,selection);save(run/'report.json',report)
        if args.lane!='receiver':
            require(command(['docker','info','--format','{{.OSType}}'],timeout=30).decode().strip()=='linux','Docker must be running Linux containers')
            staged=run/'inputs';report['inputs']=stage_inputs(ROOT,staged,args.lane,selection=selection)
            image=build_image(run);report['image']=image;save(run/'report.json',report)
            for lane in (('seh','combined') if args.lane=='all' else (args.lane,)):
                try:
                    row=run_guest(run,image,staged,folder,lane)
                    if row['status']=='PASS':
                        guest=row['guest']
                        require(guest.get('artifact_provenance')==selection.provenance()
                                and guest.get('release_assets')==json.loads(json.dumps(selection.assets))
                                and guest.get('source_revision')==selection.peer_revision
                                and guest.get('executable_sha256')=={name:selection.assets[name+'-linux-x86_64'][1] for name in (('seh','stable-hub') if lane=='combined' else (lane,))},
                                'Guest acceptance identity differs from selected release')
                    report['gates'][lane]=row
                except Exception as exc:report['gates'][lane]={'status':'FAIL','diagnostic':f'{type(exc).__name__}: {exc}'}
                save(run/'report.json',report)
        report['status']='PASS_REQUESTED_GATES_ONLY' if all(r.get('status')=='PASS' for r in report['gates'].values()) else 'FAIL'
    except (Exception,KeyboardInterrupt) as exc:
        report['status']='FAIL';report['diagnostic']=f'{type(exc).__name__}: {exc}'
    finally:
        if owned:lock.rmdir()
        save(run/'report.json',report);log(report['status'],run/'report.json')
    return 0 if report['status']=='PASS_REQUESTED_GATES_ONLY' else 1


if __name__=='__main__':raise SystemExit(main())
