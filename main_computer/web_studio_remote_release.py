"""Canonical remote release admission, immutable artifacts and HTTPS evidence."""
import hashlib
import http.client
import ipaddress
import json
from pathlib import Path
import socket
import ssl
from urllib.parse import urlsplit
from deploy.coolify import remote_site_release as protocol
from main_computer import website_project_manifest as w
from main_computer.web_studio_runtime import record, require


def capture(root, project):
    folder=project.path
    files={};total=0
    for p in sorted(folder.rglob('*')):
        name=p.relative_to(folder).as_posix()
        if not protocol.public_path(name):continue
        require(not p.is_symlink() and not getattr(p,'is_junction',lambda:False)() and p.resolve()==p.absolute(),'Linked remote artifact refused')
        if p.is_dir():continue
        require(p.is_file() and p.stat().st_nlink==1,'Nonregular remote artifact refused')
        require(len(files)<protocol.MAX_FILES-2 and p.stat().st_size<=protocol.MAX_BYTES-total,'Remote artifact budget exceeded')
        with p.open('rb') as f:data=f.read(protocol.MAX_BYTES-total+1)
        total+=len(data);require(total<=protocol.MAX_BYTES,'Remote artifact budget exceeded');files[name]=data
    runtime=root/w.SITE_RUNTIME_SOURCE
    require(runtime.is_file() and runtime.resolve()==runtime.absolute() and not runtime.is_symlink(),'Trusted site runtime missing or indirect')
    require(runtime.stat().st_size<=1024*1024,'Site runtime exceeds budget')
    files[protocol.RUNTIME]=runtime.read_bytes()
    blog=record(record(project.manifest.get('features')).get('blog'))
    enabled=blog.get('enabled') is True
    require(not enabled or blog.get('cms') in (None,'directus'),'Unsupported remote Blog provider')
    # Only the runtime's minimal non-secret configuration is copied, never the
    # source manifest, local service addresses, credentials, or database files.
    # Remote CMS URLs are supplied by the already configured Coolify environment.
    manifest={'id':project.id,'name':str(project.name)[:128],'features':{'blog':{'enabled':enabled,'selected':blog.get('selected') is True,'cms':'directus','content_runtime':'directus','content':{'provider':'directus','collection':'posts'}}}}
    cms_url=w._publish_directus_url_from_manifest(project.manifest)
    if cms_url:
        parsed=urlsplit(cms_url)
        require(parsed.scheme in ('http','https') and parsed.hostname and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment and parsed.path in ('','/'),'Remote CMS URL must be a credential-free HTTP(S) service root')
        manifest['backend']={'cms':{'publish':{'url':cms_url}}}
    files['site.json']=json.dumps(manifest,sort_keys=True).encode()
    rows=protocol.validated_hashes(protocol.hashes(files))
    require(sum(map(len,files.values()))<=protocol.MAX_BYTES,'Remote artifact budget exceeded')
    return files, {'artifact_digest':protocol.digest(rows),'index_sha256':rows['index.html'],'runtime_sha256':rows[protocol.RUNTIME], 'artifact_count':len(rows),'artifact_bytes':sum(map(len,files.values())),'blog_enabled':enabled}


def _public_https(url):
    parsed=urlsplit(url)
    require(parsed.scheme=='https' and parsed.port in (None,443) and parsed.hostname and parsed.path in ('','/') and not parsed.username and not parsed.password and not parsed.query and not parsed.fragment,'Remote verification requires HTTPS website root on port 443')
    return parsed.hostname


def https_read(url,path,limit,*,expected_ip=None):
    host=_public_https(url)
    answers=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    addresses=list(dict.fromkeys(a[4][0] for a in answers))
    require(addresses and all(ipaddress.ip_address(a).is_global and not ipaddress.ip_address(a).is_multicast for a in addresses),'Nonpublic remote verification address refused')
    require(expected_ip is None or set(addresses)=={expected_ip},'Remote DNS changed since placement admission')
    # Pin the validated numeric address; retain original hostname for SNI and
    # certificate validation. No proxies, redirects, cookies or credentials.
    class Pinned(http.client.HTTPSConnection):
        def connect(self):
            raw=socket.create_connection((addresses[0],443),timeout=self.timeout)
            try:self.sock=self._context.wrap_socket(raw,server_hostname=host)
            except BaseException:raw.close();raise
    conn=Pinned(host,443,timeout=10,context=ssl.create_default_context())
    try:
        conn.request('GET',path,headers={'Cache-Control':'no-cache','Accept-Encoding':'identity'})
        r=conn.getresponse();require(r.status==200,'Remote HTTPS verification did not return 200')
        data=r.read(limit+1);require(len(data)<=limit,'Remote verification response exceeds budget');return data
    finally:conn.close()


def verify_public(target, receipt_id):
    query='?ws_release='+receipt_id
    def read(path,limit):
        return https_read(target['url'],path,limit,**({'expected_ip':target['server_ip']} if target.get('server_ip') else {}))
    status=json.loads(read('/api/site/status'+query,128*1024).decode('utf-8'))
    require(isinstance(status,dict) and status.get('ok') is True and status.get('site_id')==target['site_slug'] and status.get('site_lane') in ('production','remote-prod','remote_prod','publish','remote'),'Wrong remote runtime identity')
    require(status.get('runtime_sha256')==target['runtime_sha256'] and status.get('remote_release')=={'receipt':receipt_id,'digest':target['artifact_digest']},'Remote runtime or release identity mismatch; deploy/restart existing Coolify workload then reconcile')
    require(hashlib.sha256(read('/'+query,protocol.MAX_BYTES)).hexdigest()==target['index_sha256'],'Remote homepage bytes differ')
    if target['blog_enabled']:
        blog=json.loads(read('/api/site/blog/runtime'+query,1024*1024).decode('utf-8'))
        require(blog.get('ok') is True and record(blog.get('blog')).get('published_read_ok') is True,'Remote CMS published-read verification failed')
    composition=target.get('runtime_release')
    if composition:
        expected={r['service']:{'receipt':receipt_id,'runtime':r['runtime'],'source_digest':r['source_digest']} for r in composition['runtimes']}
        result=json.loads(read('/api/site/runtime-composition'+query,128*1024).decode('utf-8'))
        require(result=={'receipt':receipt_id,'digest':composition['digest'],'runtimes':expected},'Private backend runtime readiness or release identity mismatch')
    return True


def observe(*args, **kwargs):
    raise ValueError('Legacy SSH release observation retired; use canonical Coolify API reconciliation')
