"""Detached, per-workspace terminal command service. JSON-only authenticated IPC."""
from __future__ import annotations
import argparse, base64, hashlib, hmac, json, os, queue, secrets, subprocess, sys, threading, time, uuid
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.request import Request, urlopen, ProxyHandler, build_opener
from main_computer.auth_bootstrap import _private_folder, _replace_private
from main_computer.terminal_conpty import InteractiveShell, LIMIT

def make_shell(record):
    return InteractiveShell(record) if record.get("mode")=="interactive" else Shell(record)


def state_path(root):
    home = Path(os.environ.get('LOCALAPPDATA', str(Path.home()/'.local/state')))
    return home/'MainComputer'/'TerminalServer'/hashlib.sha256(str(Path(root).resolve()).lower().encode()).hexdigest()[:24]


def rpc(state, body):
    record = json.loads((state/'endpoint.json').read_text(encoding='utf-8'))
    req = Request('http://127.0.0.1:%d/' % record['port'], json.dumps(body).encode(), {'Content-Type':'application/json','Authorization':'Bearer '+record['key']})
    with build_opener(ProxyHandler({})).open(req, timeout=75) as response:
        result = json.load(response)
    if not result.get('ok', False): raise RuntimeError(result.get('error','terminal server refused'))
    return result


def ensure(root, restart=False):
    state = state_path(root)
    if not restart:
        try: rpc(state, {'action':'health'}); return state
        except (OSError, ValueError, RuntimeError): pass
    state = _private_folder(state)
    if restart:
        was_live=False
        try: rpc(state, {'action':'health'}); was_live=True
        except (OSError, ValueError, RuntimeError): pass
        try: rpc(state, {'action':'shutdown'})
        except (OSError, ValueError):
            # Stale endpoint after an abrupt service death is handled by the new service lock.
            pass
        deadline=time.monotonic()+15
        while was_live and (state/'endpoint.json').exists() and time.monotonic()<deadline: time.sleep(.1)
        if was_live and (state/'endpoint.json').exists(): raise RuntimeError('terminal server did not shut down')
    # CREATE_NO_WINDOW runs the console interpreter without allocating a console.
    # Do not combine it with DETACHED_PROCESS (Windows ignores NO_WINDOW then).
    flags = (subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_BREAKAWAY_FROM_JOB) if os.name=='nt' else 0
    with open(state/'service.log','ab') as log:
        subprocess.Popen([sys.executable,'-m','main_computer.terminal_server','serve','--root',str(Path(root).resolve())], cwd=str(Path(root).resolve()), stdin=subprocess.DEVNULL,stdout=log,stderr=log,creationflags=flags,start_new_session=os.name!='nt')
    deadline=time.monotonic()+25
    while time.monotonic()<deadline:
        try: rpc(state, {'action':'health'}); return state
        except (OSError,ValueError,RuntimeError): time.sleep(.2)
    raise RuntimeError('terminal server unavailable; inspect '+str(state/'service.log'))


class Shell:
    def __init__(self, record):
        self.record=record; self.lock=threading.Lock(); self.proc=None; self.output=queue.Queue(); self.busy=False
    def start(self):
        if self.proc is not None:
            if self.proc.poll() is not None: raise RuntimeError('shell exited; explicit session replacement required')
            return
        self.proc=subprocess.Popen(['powershell','-NoProfile','-NonInteractive','-Command','-'],cwd=self.record['cwd'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        def read():
            for line in iter(self.proc.stdout.readline,b''): self.output.put(line.decode('utf-8',errors='replace').rstrip('\r\n'))
            self.output.put(None)
        threading.Thread(target=read,daemon=True).start()
        self.proc.stdin.write(b'[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)\n');self.proc.stdin.flush()
    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill(); self.proc.wait(timeout=5)
    def run(self,body):
        # The service reserves busy under the roster lock before dispatch.
        self.lock.acquire()
        try:
            self.start(); marker='MCEND'+uuid.uuid4().hex; command=body['command']; started=time.monotonic()
            cwd=str(body.get('cwd') or self.record['cwd']); cwd64=base64.b64encode(cwd.encode()).decode(); cmd64=base64.b64encode(command.encode()).decode()
            # Dot-source the command at the persistent top-level scope; do not replay history.
            script=(f"$__mc_code=0; $global:LASTEXITCODE=0; try {{ Set-Location -LiteralPath ([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{cwd64}'))) -ErrorAction Stop; . ([ScriptBlock]::Create([Text.Encoding]::UTF8.GetString([Convert]::FromBase64String('{cmd64}')))); if (-not $?) {{$__mc_code=1}} elseif ($global:LASTEXITCODE -ne 0) {{$__mc_code=$global:LASTEXITCODE}} }} catch {{ Write-Output $_.Exception.Message; $__mc_code=1 }}; [Console]::WriteLine('{marker}:'+ $__mc_code + ':' + [Convert]::ToBase64String([Text.Encoding]::UTF8.GetBytes((Get-Location).Path)))\n")
            self.proc.stdin.write(script.encode('ascii')); self.proc.stdin.flush(); lines=[]; size=0; timed=False; code=None
            deadline=started+float(body.get('timeout_s',15))
            while True:
                try: line=self.output.get(timeout=max(0,deadline-time.monotonic()))
                except queue.Empty: timed=True; self.close(); break
                if line is None: break
                if line.startswith(marker+':'):
                    _,c,path=line.split(':',2); code=int(c); self.record['cwd']=base64.b64decode(path).decode(); break
                if size<500_000: lines.append(line); size+=len(line)
            result={'command':command,'cwd':self.record['cwd'],'exit_code':code,'stdout':'\n'.join(lines),'stderr':'','timed_out':timed,'duration_ms':int((time.monotonic()-started)*1000)}
            self.record['scrollback']=(self.record.get('scrollback','')+'\nPS> '+command+'\n'+result['stdout'])[-LIMIT:]; self.record['last_result']=result; self.record['history']=(self.record.get('history',[])+[command])[-30:]; return result
        finally: self.lock.release()


def serve(root):
    state=_private_folder(state_path(root)); lock=(state/'service.lock').open('a+b'); lock.seek(0); lock.write(b'0');lock.flush();lock.seek(0)
    if os.name=='nt':
        import msvcrt
        try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError: return
    else:
        import fcntl
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError: return
    key=secrets.token_urlsafe(32); generation=uuid.uuid4().hex; guard=threading.RLock(); checkpoint=state/'sessions.json'
    records=json.loads(checkpoint.read_text(encoding='utf-8')) if checkpoint.exists() else []
    shells={r['id']:make_shell(r) for r in records}; closing=False
    def save():
        _replace_private(checkpoint,json.dumps([s.record for s in shells.values()]).encode())
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args): pass
        def do_POST(self):
            nonlocal closing
            if not hmac.compare_digest(self.headers.get('Authorization',''),'Bearer '+key): self.send_error(403);return
            try:
                n=int(self.headers.get('Content-Length','0'))
                if not 0<n<=65536: raise ValueError('invalid request size')
                b=json.loads(self.rfile.read(n)); a=b.get('action'); result={}
                with guard:
                    if closing: raise RuntimeError('service shutting down')
                    if a=='health': result={'generation':generation,'pid':os.getpid(),'protocol':2}
                    elif a=='list': result={'sessions':[dict({k:v for k,v in s.record.items() if k!='pty_scrollback'},busy=s.busy) for s in shells.values()]}
                    elif a=='create':
                        sid=uuid.uuid4().hex; r={'id':sid,'label':str(b.get('label') or 'Terminal '+str(len(shells)+1))[:120],'cwd':b['cwd'],'history':[], 'mode':b.get('mode','command'), 'owner':b.get('owner','shared')};shells[sid]=make_shell(r);save();result={'session':r}
                    elif a=='delete':
                        s=shells[b['session_id']]
                        if s.busy: raise RuntimeError('session busy')
                        s.close();del shells[b['session_id']];save()
                    elif a in ('pty-read','pty-input','pty-resize'):
                        s=shells[b['session_id']]
                        if not isinstance(s,InteractiveShell): raise RuntimeError('Not an interactive session')
                        result=s.interact(a,b)
                        result['generation']=generation
                        if a=='pty-resize':save()
                    elif a=='run':
                        s=shells[b['session_id']]
                        if isinstance(s,InteractiveShell): raise RuntimeError('Use interactive input for this session')
                        if s.busy: raise RuntimeError('session busy')
                        s.busy=True
                    elif a=='shutdown':
                        if any(s.busy for s in shells.values()): raise RuntimeError('terminal commands running; restart refused')
                        closing=True;save();threading.Thread(target=self.server.shutdown,daemon=True).start()
                    else: raise ValueError('unknown terminal action')
                if a=='run':
                    try: result=s.run(b)
                    finally:
                        with guard:
                            s.busy=False;save()
                result={'ok':True,**result}
            except Exception as e: result={'ok':False,'error':str(e)}
            data=json.dumps(result).encode();self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers()
            try:self.wfile.write(data)
            except OSError:pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    _replace_private(state/'endpoint.json',json.dumps({'port':server.server_port,'key':key}).encode())
    try: server.serve_forever()
    finally:
        for s in shells.values():s.close()
        server.server_close();(state/'endpoint.json').unlink(missing_ok=True);lock.close()


def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['serve','start','restart','status']);p.add_argument('--root',type=Path,default=Path.cwd());a=p.parse_args()
    if a.action=='serve': serve(a.root)
    elif a.action=='status':
        state=state_path(a.root)
        try: print(json.dumps(rpc(state,{'action':'health'})))
        except (OSError, ValueError, RuntimeError) as exc:
            print(json.dumps({'ok':False,'status':'NOT_RUNNING','state':str(state),'reason':str(exc),'log':str(state/'service.log')}))
            raise SystemExit(1)
    else: print(json.dumps(rpc(ensure(a.root,a.action=='restart'),{'action':'health'})))
if __name__=='__main__':main()
