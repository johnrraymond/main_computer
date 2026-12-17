"""BA06C: bounded accepted-response workspace for the interactive lab.

The controller is a disposable Docker container, not an arbitrary code runner.
The Agent supplies only accepted transaction records; no evaluator or Hub
identity data is sent. Journal/verification authority stays outside Btrfs.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import uuid

if __package__:
    from . import bastion_cow as cow
else:
    import bastion_cow as cow


def validate(records):
    if not isinstance(records, list) or len(records) > 10000:
        raise ValueError('Invalid workspace records')
    previous = 0
    for r in records:
        if (not isinstance(r, dict) or set(r) != {'response','transaction','value'}
                or type(r['response']) is not int or not previous < r['response'] <= 10000
                or not isinstance(r['transaction'], str) or not re.fullmatch(r'[0-9a-f]{64}', r['transaction'])
                or type(r['value']) is not int or not -1000000 <= r['value'] <= 1000000):
            raise ValueError('Invalid workspace transaction')
        previous = r['response']
    return records


def product(records):
    total = 0
    rows = {}
    for r in records:
        total += r['value']
        rows[f"response-{r['response']:05d}.json"] = {**r, 'runningTotal': total}
    return rows, total


def encoded(value):
    return (json.dumps(value, sort_keys=True, separators=(',', ':'))+'\n').encode()


def manifest(records):
    rows, total = product(records)
    return {**{name:cow.bytes_hash(encoded(row)) for name,row in rows.items()},
            'work.json':cow.bytes_hash(encoded({'accepted':len(records),'total':total}))}


def append_work(path, records):
    # Fixed arithmetic only. The checkpoint prefix must match before writing.
    validate(records)
    if records:
        cow.require(cow.tree_manifest(path) == manifest(records[:-1]), 'Workspace prefix diverged')
        rows,total = product(records)
        name=f"response-{records[-1]['response']:05d}.json"
        (path/name).write_bytes(encoded(rows[name]))
    else:
        cow.require(not list(path.iterdir()), 'Expected empty workspace')
        total=0
    (path/'work.json').write_bytes(encoded({'accepted':len(records),'total':total}))
    cow.require(cow.tree_manifest(path)==manifest(records), 'Workspace write diverged')


def isolated_append(path, records):
    os.chown(path, 65534, 65534)
    # Pass only bounded fixture data, never a command or path from a response.
    proc=subprocess.run(['setpriv','--reuid','65534','--regid','65534','--clear-groups',
        '--inh-caps=-all','--ambient-caps=-all','--bounding-set=-all','--no-new-privs',
        sys.executable, str(Path(__file__).resolve()), '--append', str(path)],
        input=json.dumps(records),text=True,capture_output=True,timeout=60)
    cow.require(proc.returncode==0, 'Isolated work step failed: '+proc.stderr.strip())


class Workspace:
    def __init__(self, fs, prefix, writer=isolated_append):
        self.fs=fs; self.prefix=prefix; self.writer=writer
        self.serial=0; self.records=[]; self.history=[]; self.rollbacks=0
        self.path=fs.create(self.name('active'))
        writer(self.path, [])
        self.checkpoints=[self.capture(0)]

    def name(self, kind):
        self.serial+=1
        return f'{self.prefix}-{kind}-{self.serial}'

    def capture(self, count):
        path,elapsed=self.fs.snapshot(self.path,self.name('checkpoint'),readonly=True)
        cow.require(cow.tree_manifest(path)==manifest(self.records[:count]),'Checkpoint verification failed')
        self.history.append({'checkpoint':len(self.history)+1,'accepted':count,'seconds':elapsed,
                             'workspaceSha256':cow.lab.digest(cow.tree_manifest(path))})
        return path

    def sync(self, target):
        validate(target)
        cow.require(cow.tree_manifest(self.path)==manifest(self.records),'Committed workspace diverged')
        # Never discard accepted transactions or change their identities.
        cow.require(len(target)>=len(self.records) and all(
            (a['response'],a['transaction'])==(b['response'],b['transaction'])
            for a,b in zip(self.records,target)), 'Accepted transaction history changed')
        first=next((i for i,(a,b) in enumerate(zip(self.records,target)) if a!=b),len(self.records))
        replaced=[b['response'] for a,b in zip(self.records,target) if a!=b]
        previous_count=len(self.records)
        restore=None
        if first<previous_count:
            parent=self.checkpoints[first]
            branch,elapsed=self.fs.snapshot(parent,self.name('branch'),readonly=False)
            cow.require(cow.tree_manifest(branch)==manifest(target[:first]),'Restored prefix diverged')
            self.path=branch; self.records=self.records[:first]; self.checkpoints=self.checkpoints[:first+1]
            self.rollbacks+=1
            restore={'beforeResponse':target[first]['response'],'seconds':elapsed,'replaced':replaced,
                     'preservedPrefix':first,'replayedResponses':[r['response'] for r in target[first:previous_count]]}
        # Each prior read-only snapshot is the before-incorporation checkpoint.
        for r in target[first:]:
            next_records=[*self.records,r]
            self.writer(self.path,next_records)
            self.records=next_records
            self.checkpoints.append(self.capture(len(self.records)))
        return {'accepted':len(self.records),'total':product(self.records)[1],
                'workspaceSha256':cow.lab.digest(cow.tree_manifest(self.path)),
                'checkpoints':self.history[-200:], 'checkpointCount':len(self.history),
                'rollbacks':self.rollbacks,'restore':restore}


def controller():
    with cow.workspace_root() as root:
        fs=cow.Btrfs(root); workspaces={}
        print(json.dumps({'ready':True,'backend':'btrfs'}),flush=True)
        for line in sys.stdin:
            try:
                msg=json.loads(line)
                if msg=={'close':True}:break
                if (not isinstance(msg,dict) or set(msg)!={'campaign','records'}
                        or not re.fullmatch(r'ba-[0-9a-f]{32}',msg['campaign'])):
                    raise ValueError('Invalid workspace command')
                records=validate(msg['records']); campaign=msg['campaign']
                if campaign not in workspaces:workspaces[campaign]=Workspace(fs,campaign)
                result=workspaces[campaign].sync(records)
                print(json.dumps({'ok':True,'result':result}),flush=True)
            except Exception as exc:
                print(json.dumps({'ok':False,'error':str(exc)}),flush=True)
                # A partially applied write is never silently retried or certified.
                return 1
        fs.cleanup()
    return 0


class DockerBastion:
    """Host-owned channel to a networkless, disposable Btrfs controller."""
    def __init__(self):
        self.token=uuid.uuid4().hex;self.image='ba06c-workspace:'+self.token
        self.name='ba06c-workspace-'+self.token;self.proc=None;self.replies=queue.Queue()
        self.lock=threading.Lock();self.closed=False;self.failed=False

    def _read(self):
        try:
            for line in self.proc.stdout:self.replies.put(line)
        finally:self.replies.put(None)

    def receive(self,timeout=120):
        try:line=self.replies.get(timeout=timeout)
        except queue.Empty:raise ValueError('Btrfs controller timed out') from None
        if line is None:raise ValueError('Btrfs controller exited; inspect console')
        return json.loads(line)

    def start(self):
        cow.require(shutil.which('docker') is not None,'Docker CLI not found')
        cow.require(cow.command('docker','info','--format','{{.OSType}}')=='linux','Docker Linux mode required')
        try:
            with tempfile.TemporaryDirectory(prefix='ba06c-build-') as folder:
                context=Path(folder)
                for name in ('agent_workspace.py','bastion_cow.py','bastion_recovery.py'):
                    shutil.copyfile(Path(__file__).with_name(name),context/name)
                (context/'Dockerfile').write_text(f'FROM {cow.DOCKER_BASE_IMAGE}\n'
                    'RUN apt-get update && apt-get install -y --no-install-recommends btrfs-progs util-linux mount && rm -rf /var/lib/apt/lists/*\n'
                    'ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1\nWORKDIR /opt/fixture\n'
                    'COPY agent_workspace.py bastion_cow.py bastion_recovery.py ./\n'
                    'ENTRYPOINT ["python","-u","/opt/fixture/agent_workspace.py"]\n',encoding='utf-8')
                print('BASTION_WORKSPACE building Docker Btrfs controller',flush=True)
                cow.command('docker','build','--tag',self.image,context,timeout=600)
            self.proc=subprocess.Popen(['docker','run','--rm','-i','--name',self.name,
                '--network','none','--privileged',self.image,'--controller'],stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,text=True,encoding='utf-8',bufsize=1)
            threading.Thread(target=self._read,daemon=True).start()
            cow.require(self.receive()=={'ready':True,'backend':'btrfs'},'Native Btrfs controller unavailable')
            print('BASTION_WORKSPACE ready (native Btrfs inside Docker)',flush=True)
            return self
        except BaseException:
            self.close();raise

    def sync(self,campaign,records):
        with self.lock:
            cow.require(not self.closed and not self.failed and self.proc is not None and self.proc.poll() is None,'Btrfs controller unavailable; restart the smoke host')
            try:
                self.proc.stdin.write(json.dumps({'campaign':campaign,'records':records})+'\n');self.proc.stdin.flush()
                reply=self.receive()
                cow.require(reply.get('ok') is True,reply.get('error','Workspace operation failed'))
                return reply['result']
            except Exception:
                # Never confuse a late reply with the result of another request.
                self.failed=True
                raise

    def close(self):
        with self.lock:
            if self.closed:return
            self.closed=True
            if self.proc is not None and self.proc.poll() is None:
                try:
                    self.proc.stdin.write('{"close":true}\n');self.proc.stdin.flush();self.proc.stdin.close();self.proc.wait(timeout=20)
                except (OSError,subprocess.SubprocessError):
                    self.proc.kill();self.proc.wait()
            for args in [('docker','rm','-f',self.name),('docker','image','rm',self.image)]:
                try:cow.command(*args,timeout=30)
                except (ValueError,OSError,subprocess.SubprocessError):pass


if __name__=='__main__':
    if sys.argv[1:]==['--controller']:
        raise SystemExit(controller())
    if len(sys.argv)==3 and sys.argv[1]=='--append':
        if os.geteuid()==0:raise SystemExit('Refusing root work process')
        path=Path(sys.argv[2]);cow.require(cow.command('findmnt','-n','-o','FSTYPE','-T',path)=='btrfs','Btrfs workspace required')
        append_work(path,json.load(sys.stdin))
    else:raise SystemExit('Invalid workspace operation')
