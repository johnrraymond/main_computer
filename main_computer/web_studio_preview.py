"""WS04: read-only, bounded static snapshots on an isolated loopback origin.

No website execution runs in Python. Only an admitted immutable file map is
served. The browser boundary is opaque sandbox + response CSP, not a general
network sandbox; arbitrary document self-navigation remains an open gate.
"""
from __future__ import annotations
import hashlib
import json
import mimetypes
import os
import re
import secrets
import threading
import time
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from types import MappingProxyType
from urllib.parse import unquote, urlsplit
from main_computer.website_mutation_authority import authority, MutationRecoveryError
from main_computer.website_project_manifest import (
    _PROJECT_LOCK, _website_revision, load_website_project, WebsiteProjectError,
    WebsiteRevisionConflict, MAX_TEXT_FILE_BYTES,
)

MAX_BYTES = 32 * 1024 * 1024
MAX_FILES = 1000
MAX_SESSIONS = 6
TTL_SECONDS = 900
OVERLAY = {'html': 'index.html', 'css': 'style.css', 'js': 'script.js'}
ROOT_FILES = {'index.html', 'style.css', 'script.js', 'runtime.js', 'favicon.ico'}
PUBLIC_DIRS = {'assets', 'blog', 'src', 'data'}
PUBLIC_EXT = {'.html','.htm','.css','.js','.mjs','.json','.png','.jpg','.jpeg','.gif','.webp','.avif','.svg','.ico','.woff','.woff2','.ttf','.otf','.mp4','.webm','.mp3','.ogg','.wav'}
TOKEN = re.compile(r'^[a-f0-9]{48}$')


def public_path(name):
    parts = name.split('/')
    if any(not p or p.startswith('.') or ':' in p or '\\' in p or any(ord(c)<32 for c in p) for p in parts):
        return False
    if len(parts)==1:
        return name in ROOT_FILES
    return (parts[0] in PUBLIC_DIRS and Path(name).suffix.lower() in PUBLIC_EXT
            and (parts[0]!='data' or (len(parts)>=3 and parts[1]=='public'))
            and all(not re.search(r'(?:^|[-_.])(secret|credentials?|private|password|token|backup|config)(?:[-_.]|$)', p, re.I)
                    or name == 'src/content/runtime-config.js' for p in parts))


def _linked(path):
    return path.is_symlink() or getattr(path, 'is_junction', lambda: False)()


def capture(repo, site, revision, overlay, mode, assets=None):
    if assets is None: assets = {}
    if mode == 'saved' and assets:
        raise WebsiteProjectError('Saved preview refuses draft assets')
    if mode not in {'draft','saved'} or not isinstance(overlay,dict) or not set(overlay)<=set(OVERLAY) or (mode=='saved' and overlay):
        raise WebsiteProjectError('Invalid preview source or overlay')
    if not isinstance(revision,str) or not re.fullmatch(r'[a-f0-9]{64}',revision):
        raise WebsiteProjectError('Observed website revision required')
    if any(not isinstance(v,str) or len(v.encode('utf-8'))>MAX_TEXT_FILE_BYTES for v in overlay.values()):
        raise WebsiteProjectError('Preview draft text exceeds admission limits')
    with authority(repo):
        project=load_website_project(repo,site)
        root=project.path.resolve()
        if _linked(Path(repo)/'runtime'/'websites'/site) or root != (Path(repo)/'runtime'/'websites'/site).absolute().resolve():
            raise WebsiteProjectError('Linked website project refused')
        if _website_revision(project)!=revision:
            raise WebsiteRevisionConflict('Website changed since opening; preserve draft and reopen before previewing.')
        files={}; total=0
        def add(path):
            nonlocal total
            name=path.relative_to(root).as_posix()
            if not public_path(name): return
            if _linked(path) or not path.is_file() or path.resolve()!=path.absolute():
                raise WebsiteProjectError('Linked or nonregular preview resource refused: '+name)
            if len(files)>=MAX_FILES or path.stat().st_size>MAX_BYTES-total:
                raise WebsiteProjectError('Preview resource budget exceeded')
            with path.open('rb') as stream: value=stream.read(MAX_BYTES-total+1)
            total+=len(value)
            if total>MAX_BYTES: raise WebsiteProjectError('Preview resource budget exceeded')
            files[name]=value
        for name in ROOT_FILES:
            path=root/name
            if path.exists() or _linked(path): add(path)
        for name in sorted(PUBLIC_DIRS):
            folder=root/name
            if _linked(folder): raise WebsiteProjectError('Linked preview directory refused: '+name)
            if not folder.is_dir(): continue
            for parent,dirs,names in os.walk(folder,followlinks=False):
                dirs[:]=[d for d in dirs if not d.startswith('.') and not _linked(Path(parent)/d)]
                for n in names: add(Path(parent)/n)
        from main_computer.website_assets import admit_imports
        files.update(admit_imports(root, assets))
        for field,value in overlay.items(): files[OVERLAY[field]]=value.encode('utf-8')
        if 'index.html' not in files or len(files)>MAX_FILES or sum(map(len,files.values()))>MAX_BYTES:
            raise WebsiteProjectError('Preview document absent or resource budget exceeded')
        if _website_revision(project)!=revision:
            raise WebsiteRevisionConflict('Website changed during preview capture')
    h=hashlib.sha256()
    for name,body in sorted(files.items()):
        h.update(name.encode('utf-8')+b'\0'+hashlib.sha256(body).digest())
    return MappingProxyType(files),h.hexdigest()


@dataclass(frozen=True)
class Snapshot:
    repo: Path
    site: str
    revision: str
    mode: str
    digest: str
    files: object
    expires: float


class PreviewService:
    def __init__(self):
        self.lock=threading.RLock(); self.sessions={}; self.server=None

    def _prune(self):
        now=time.monotonic()
        for token in list(self.sessions):
            if self.sessions[token].expires<=now: del self.sessions[token]

    def start(self):
        with self.lock:
            if self.server is not None: return
            service=self
            class Handler(BaseHTTPRequestHandler):
                def log_message(self,*args): pass  # capability host must not enter logs
                def do_GET(self): self._respond(False)
                def do_HEAD(self): self._respond(True)
                def do_POST(self): self._deny()
                do_PUT=do_DELETE=do_PATCH=do_OPTIONS=do_POST
                def _deny(self):
                    self.send_response(405); self.send_header('Content-Length','0'); self.end_headers()
                def _respond(self,head):
                    status,headers,body=service.response(self.headers.get('Host',''),self.path)
                    self.send_response(status)
                    for k,v in headers.items(): self.send_header(k,v)
                    self.send_header('Content-Length',str(len(body))); self.end_headers()
                    if not head:
                        try:self.wfile.write(body)
                        except (BrokenPipeError,ConnectionResetError): pass
            self.server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
            self.server.daemon_threads=True
            threading.Thread(target=self.server.serve_forever,daemon=True,name='web-studio-preview').start()
            def expiry():
                while self.server is not None:
                    time.sleep(15)
                    with self.lock:self._prune()
            threading.Thread(target=expiry,daemon=True,name='web-studio-preview-expiry').start()

    def create(self,repo,site,revision,overlay,mode,assets=None):
        files,digest=capture(repo,site,revision,overlay,mode,assets)
        self.start()
        with self.lock:
            self._prune()
            if len(self.sessions)>=MAX_SESSIONS: raise WebsiteProjectError('Preview session limit reached; close an existing preview')
            token=secrets.token_hex(24)
            self.sessions[token]=Snapshot(Path(repo).resolve(),site,revision,mode,digest,files,time.monotonic()+TTL_SECONDS)
            origin=f'http://{token}.localhost:{self.server.server_port}'
        return {'site':site,'revision':revision,'mode':mode,'digest':digest,'token':token,'origin':origin,'resources':len(files),'expires_in':TTL_SECONDS}

    def release(self,repo,token):
        if not isinstance(token,str) or not TOKEN.fullmatch(token): raise WebsiteProjectError('Invalid preview session')
        with self.lock:
            self._prune()
            session=self.sessions.get(token)
            if session and session.repo!=Path(repo).resolve(): raise WebsiteProjectError('Preview session belongs to another repository')
            self.sessions.pop(token,None)

    def response(self,host,path):
        common={'Cache-Control':'no-store','Referrer-Policy':'no-referrer','X-Content-Type-Options':'nosniff','Permissions-Policy':'camera=(), microphone=(), geolocation=(), payment=(), usb=()','Cross-Origin-Resource-Policy':'cross-origin'}
        def error(code):return code,{**common,'Content-Type':'text/plain; charset=utf-8','Content-Security-Policy':"default-src 'none'; sandbox"},b'Preview resource unavailable'
        if self.server is None: return error(404)
        port=self.server.server_port
        match=re.fullmatch(r'([a-f0-9]{48})\.localhost:'+str(port),host)
        if not match:return error(404)
        with self.lock:
            self._prune(); session=self.sessions.get(match[1])
        if not session:return error(410)
        origin='http://'+host
        if not path.startswith('/') or path.startswith('//') or re.search(r'%(?![a-fA-F0-9]{2})',path):return error(404)
        try: route=unquote(urlsplit(path).path,errors='strict')
        except (UnicodeError,ValueError):return error(404)
        if '\\' in route or any(p in ('.','..') for p in route.split('/')):return error(404)
        if route=='/__ws04/status':return 200,{**common,'Content-Type':'text/plain'},b'active'
        if route in {'/__ws04/viewer','/__ws04/embedded'}:
            # Trusted outer window; website never receives opener or same-origin access.
            wrapper=b'''<!doctype html><meta charset="utf-8"><title>Web Studio isolated preview</title><style>html,body,iframe{width:100%;height:100%;margin:0;border:0}</style><script>
const session=location.hostname.split('.')[0], kinds=['script-error','promise-rejection','resource-error','policy-violation'];
let timer=null,controller=null,stopped=false,count=0;
function forward(data){if(parent!==window)parent.postMessage({...data,session},'*');}
function message(e){const frame=document.querySelector('iframe');if(stopped||!frame||e.source!==frame.contentWindow||e.origin!=='null'||e.data?.kind!=='ws04-diagnostic'||!kinds.includes(e.data.category)||typeof e.data.message!=='string'||count>=200)return;count++;forward({kind:'ws04-diagnostic',category:e.data.category,message:e.data.message.slice(0,500)});}
function stop(){stopped=true;clearTimeout(timer);controller?.abort();removeEventListener('message',message);}
async function poll(){if(stopped)return;const c=new AbortController();controller=c;const deadline=setTimeout(()=>c.abort(),5000);try{const r=await fetch('/__ws04/status',{cache:'no-store',signal:c.signal});if(stopped)return;if(!r.ok){const expired=r.status===410;stop();document.querySelector('iframe')?.remove();document.body.textContent=expired?'Preview session expired or released':'Preview session unavailable';forward({kind:'ws04-session-closed',reason:expired?'expired-or-released':'unavailable'});return;}}catch(_){if(stopped)return;stop();document.querySelector('iframe')?.remove();document.body.textContent='Preview session unavailable';forward({kind:'ws04-session-closed',reason:'unavailable'});return;}finally{clearTimeout(deadline);if(controller===c)controller=null;}if(!stopped)timer=setTimeout(poll,2000);}
addEventListener('message',message);addEventListener('pagehide',stop);addEventListener('pageshow',e=>{if(e.persisted){stopped=false;addEventListener('message',message);void poll();}});timer=setTimeout(poll,2000);
</script><iframe title="Isolated website preview" sandbox="allow-scripts" credentialless referrerpolicy="no-referrer" src="/"></iframe>'''
            return 200,{**common,'Content-Type':'text/html; charset=utf-8','Cross-Origin-Opener-Policy':'same-origin','Content-Security-Policy':f"default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; frame-src {origin}; connect-src {origin}; form-action 'none'; base-uri 'none'"+("; frame-ancestors 'none'" if route=='/__ws04/viewer' else '')},wrapper
        name=route.lstrip('/')
        if not name or name.endswith('/'):name+='index.html'
        elif name not in session.files and name+'/index.html' in session.files:name+='/index.html'
        if name not in session.files:return error(404)
        mime=mimetypes.guess_type(name)[0] or 'application/octet-stream'
        if name.endswith(('.js','.mjs')):mime='text/javascript'
        if name.endswith(('.html','.htm','.css','.js','.mjs','.json','.svg')):mime+='; charset=utf-8'
        policy=(f"default-src 'none'; sandbox allow-scripts; script-src 'unsafe-inline' {origin}; style-src 'unsafe-inline' {origin}; "
                f"img-src {origin} data:; font-src {origin} data:; media-src {origin}; connect-src {origin}; "
                "object-src 'none'; frame-src 'none'; worker-src 'none'; form-action 'none'; base-uri 'none'")
        body=session.files[name]
        if name.endswith(('.html','.htm')):
            # Diagnostics are advisory authored-document messages, not trusted receipts.
            diagnostics=b'''<script>(()=>{let count=0;function emit(category,value){if(count>=200)return;count++;try{parent.postMessage({kind:'ws04-diagnostic',category,message:String(value).slice(0,500)},'*')}catch(_){}}function resource(target){const raw=target?.getAttribute?.('src')||target?.getAttribute?.('href')||'';try{const u=new URL(raw,location.href);return u.origin===location.origin?u.pathname:'external or embedded resource';}catch(_){return 'resource';}}addEventListener('error',e=>{if(e.target===window){emit('script-error',e.message||'Script error');}else{emit('resource-error',(e.target?.tagName||'Resource')+' failed: '+resource(e.target));}},true);addEventListener('unhandledrejection',e=>emit('promise-rejection',e.reason));addEventListener('securitypolicyviolation',e=>emit('policy-violation',e.violatedDirective||'Content security policy'));addEventListener('click',e=>{const a=e.target?.closest?.('a[href]');if(a&&new URL(a.href,location.href).origin!==location.origin)e.preventDefault();},true);})();</script>'''
            # Browser parser retains standards mode when the original doctype leads.
            lead=re.match(rb'\s*<!doctype[^>]*>',body,re.I)
            i=lead.end() if lead else 0;body=body[:i]+diagnostics+body[i:]
        return 200,{**common,'Content-Type':mime,'Content-Security-Policy':policy,'Access-Control-Allow-Origin':'*'},body

SERVICE=PreviewService()
