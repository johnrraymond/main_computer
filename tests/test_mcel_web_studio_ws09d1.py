"""WS09D1: private publication artifacts and disposable CMS lifecycle witness.

No real website or remote target is admitted. Only the explicit live gate
starts containers; the HTTP confidentiality test uses the actual site server.
"""
from contextlib import closing
from http.client import HTTPConnection
import json
import os
import shutil
import socket
import sqlite3
import subprocess
import threading
import uuid
from urllib.parse import urlsplit

import pytest

from main_computer import website_project_manifest as w
from main_computer.local_platform_registry import load_local_platform_registry
from main_computer.web_studio_runtime import cms_connection
from test_blog_runtime_site_server import load_site_server
from test_mcel_web_studio_ws02 import BASE, ROOT, call


def http(port, path, *, method='GET', body=None, token=None, content_type=None):
    """Explicit loopback HTTP; no proxy, redirects, or secret-bearing logs."""
    c = HTTPConnection('127.0.0.1', port, timeout=15)
    headers = {'Accept': '*/*'}
    if token:
        headers['Authorization'] = 'Bearer ' + token
    if isinstance(body, dict):
        body = json.dumps(body).encode('utf-8')
        content_type = 'application/json'
    if content_type:
        headers['Content-Type'] = content_type
    try:
        c.request(method, path, body=body, headers=headers)
        r = c.getresponse()
        return r.status, r.read(4 * 1024 * 1024)
    finally:
        c.close()


PRIVATE = ('ssh_password.local', 'site.json', 'builder.json', '.env',
           'data/content.sqlite', 'data/content.sqlite-wal',
           'dist/data/content.sqlite', 'dist/data/content.sqlite.staged',
           'dist/data/publish-manifest.json', 'assets/credentials.json',
           'assets/secret.key', 'assets/UPPER.DB', '.main-computer/runtime/runtime.json')
PUBLIC = ('index.html', 'style.css', 'script.js', 'assets/image.png',
          'data/public/catalog.json', 'src/content/runtime-config.js', 'blog/index.html')


def test_published_http_private_artifact_boundary(tmp_path, monkeypatch):
    root = tmp_path / 'runtime/websites'; site = root / 'witness-site'
    for name in (*PRIVATE, *PUBLIC):
        p = site / name; p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(b'PRIVATE-WITNESS' if name in PRIVATE else b'PUBLIC-WITNESS')
    (site/'site.json').write_text(json.dumps({'name': 'witness'}), encoding='utf-8')
    monkeypatch.setenv('CONTENT_ROOT', str(root)); monkeypatch.setenv('SITE_ID', 'witness-site')
    app = load_site_server(monkeypatch)
    server = app.ThreadingHTTPServer(('127.0.0.1', 0), app.SiteServerHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    try:
        port = server.server_address[1]
        for path in PRIVATE:
            assert http(port, '/' + path)[0] == 404, path
        for path in PUBLIC:
            assert http(port, '/' + path) == (200, b'PUBLIC-WITNESS'), path
        assert http(port, '/') == (200, b'PUBLIC-WITNESS')
        assert http(port, '/blog/example') == (200, b'PUBLIC-WITNESS')
        # Public article slugs are routes, not secret-bearing filenames.
        assert http(port, '/blog/private-equity') == (200, b'PUBLIC-WITNESS')
        assert http(port, '/blog/password-security') == (200, b'PUBLIC-WITNESS')
        assert http(port, '/data%2fcontent.sqlite')[0] == 404
        assert json.loads(http(port, '/api/site/status')[1])['site_id'] == 'witness-site'
    finally:
        server.shutdown(); server.server_close(); thread.join(timeout=5)


def test_resolved_static_alias_does_not_expose_private_storage(tmp_path, monkeypatch):
    root = tmp_path / 'websites'; site = root/'witness-site'; site.mkdir(parents=True)
    secret = site/'ssh_password.local'; secret.write_text('private', encoding='utf-8')
    try:
        (site/'index.html').symlink_to(secret)
        (site/'style.css').symlink_to(secret)
        (site/'innocent.txt').symlink_to(secret)
    except OSError as exc:
        pytest.skip('Symlink creation unavailable: '+str(exc))
    monkeypatch.setenv('CONTENT_ROOT', str(root)); monkeypatch.setenv('SITE_ID','witness-site')
    app = load_site_server(monkeypatch)
    assert app.safe_static_file('/innocent.txt') is None
    assert app.safe_static_file('/index.html') is None
    assert 'private' not in app.read_site_html()
    assert app.read_site_css() == ''


def canonical(root, site, endpoint, operation, **kwargs):
    rev = w.read_website_project_files(root, site)['revision']
    code, result = call(root, BASE+'/'+endpoint, {'site_id':site, 'revision':rev, 'operation':operation, **kwargs})
    assert code == 200, (endpoint, operation, code, result.get('error', result.get('message', '')))
    return result


def publish(root, site, lane):
    plan = canonical(root, site, 'publishing', 'plan', lane=lane)
    assert plan['read_only'] is True and plan['target']['lane'] == lane
    result = canonical(root, site, 'publishing', 'publish', lane=lane, plan_id=plan['plan_id'], confirm=True)
    receipt = result['receipt']
    print('WS09D1 PUBLISH', lane, receipt['action'], receipt['receipt_id'], flush=True)
    assert receipt['command_completed'] is True and receipt['verified'] is True, receipt
    stored = json.loads((root/'runtime/reports/web-studio/publishing'/f"{receipt['receipt_id']}.json").read_text(encoding='utf-8'))
    assert stored == receipt
    return plan['target']


def cms_token(site, port):
    email, password = w._directus_admin_credentials(site)
    status, raw = http(port, '/auth/login', method='POST', body={'email':email,'password':password})
    assert status == 200, 'Disposable Directus login failed'
    token = json.loads(raw)['data']['access_token']; assert token
    return token


def cms_post(port, token, slug, status):
    code, raw = http(port, '/items/posts', method='POST', token=token, body={
        'slug':slug, 'status':status, 'title':'WS09D1 '+slug, 'body':'Body '+slug, 'published_on':'2026-01-01'})
    assert code in (200,201), ('Directus create post', code)
    return json.loads(raw)['data']['id']


def cms_upload(port, token):
    data = b'WS09D1 disposable upload persistence witness\n'
    boundary = 'ws09d1-'+uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="ws09d1.txt"\r\nContent-Type: text/plain\r\n\r\n'.encode() + data + f'\r\n--{boundary}--\r\n'.encode())
    status, raw = http(port, '/files', method='POST', token=token, body=body, content_type='multipart/form-data; boundary='+boundary)
    assert status in (200,201), ('Directus file upload', status)
    file_id = json.loads(raw)['data']['id']
    assert str(uuid.UUID(file_id)) == file_id
    return file_id, data


def assert_cms_storage(port, token, published, draft, file_id, data):
    for post_id, expected in ((published,'published'),(draft,'draft')):
        code, raw = http(port, '/items/posts/'+str(post_id), token=token)
        assert code == 200 and json.loads(raw)['data']['status'] == expected
    assert http(port, '/assets/'+file_id, token=token) == (200, data)
    # Actual anonymous read, no filter to hide a misconfigured draft policy.
    code, raw = http(port, '/items/posts?fields=id,status,slug&limit=-1')
    assert code == 200
    rows = json.loads(raw)['data']; ids = {str(row['id']) for row in rows}
    assert str(published) in ids and str(draft) not in ids and all(row['status']=='published' for row in rows)


def assert_lane(target, site, published_slug, draft_slug):
    port = target['port']; parsed = urlsplit(target['url'])
    assert parsed.hostname in ('localhost','127.0.0.1') and parsed.port == port
    code, raw = http(port, '/api/site/status'); assert code == 200
    status = json.loads(raw); assert status['site_id'] == site and status['site_lane'] == target['lane']
    code, raw = http(port, '/api/site/blog/posts'); assert code == 200
    slugs = {p['slug'] for p in json.loads(raw)['posts']}
    assert published_slug in slugs and draft_slug not in slugs
    code, raw = http(port, '/api/site/blog/posts/'+published_slug); assert code == 200
    assert json.loads(raw)['post']['body'] == 'Body '+published_slug
    assert http(port, '/api/site/blog/posts/'+draft_slug)[0] == 404
    for name in ('data/content.sqlite','dist/data/content.sqlite','ssh_password.local','site.json'):
        assert http(port, '/'+name)[0] == 404, name


@pytest.mark.skipif(os.environ.get('MCEL_WS09D1_LIVE_CMS')!='1', reason='Explicit opt-in disposable Directus/local/dev containers; volumes retained')
def test_live_cms_publish_restart_redeploy(tmp_path, monkeypatch):
    from main_computer.container_runtime import resolve_container_runtime
    # Prevent inherited paths from escaping the disposable root.
    for key in ('MAIN_COMPUTER_LOCAL_PLATFORM_REGISTRY_PATH','MAIN_COMPUTER_LOCAL_PLATFORM_GENERATED_COMPOSE_PATH'):
        monkeypatch.delenv(key, raising=False)
    site = 'ws09d1-'+uuid.uuid4().hex[:16]
    shutil.copytree(ROOT/'deploy/local-platform', tmp_path/'deploy/local-platform')
    project,_ = w.create_local_platform_website_project(tmp_path, site, site, regenerate_compose=False)
    site_dir = project.path; name = w.site_compose_project_name(site)
    registry = load_local_platform_registry(tmp_path)
    used = {row.port for item in registry.sites.values() for row in item.lanes.values()}
    with socket.socket() as sock:
        sock.bind(('0.0.0.0',0)); port = sock.getsockname()[1]
    assert port not in used
    compose = w.site_generated_compose_path(tmp_path,site)
    assert compose.resolve().is_relative_to(tmp_path.resolve())
    runtime = resolve_container_runtime(cwd=tmp_path,probe=False)
    def compose_cmd(*args):
        result = subprocess.run(runtime.compose_args('-p',name,'-f',str(compose),*args),cwd=w._container_subprocess_cwd(tmp_path),text=True,encoding="utf-8",errors="replace",capture_output=True,timeout=180,check=False)
        assert result.returncode == 0, ('Disposable Compose operation failed',args,result.returncode)
    def mutate(operation, **args):
        return canonical(tmp_path,site,'runtime',operation,confirm=True,**args)
    print('WS09D1 DISPOSABLE',site,'compose',name,'CMS port',port,'retained volumes',site+'_directus_database',site+'_directus_uploads',flush=True)
    try:
        mutate('select-blog'); mutate('prepare-sqlite'); mutate('bind-directus',mode='create_new',port=str(port)); mutate('prepare-blog')
        source=site_dir/'data/content.sqlite'; artifact=site_dir/'dist/data/content.sqlite'
        with closing(sqlite3.connect(source)) as db, db:
            db.execute('CREATE TABLE ws09d1_witness(value TEXT)'); db.execute("INSERT INTO ws09d1_witness VALUES ('keep-source')")
        assert mutate('start-directus')['receipt']['verified'] is True
        c = cms_connection(w.load_website_project(tmp_path,site)); service = c['service_name']; assert service == site+'-directus'
        token = cms_token(site,port)
        published_slug='ws09d1-published'; draft_slug='ws09d1-draft'
        published=cms_post(port,token,published_slug,'published'); draft=cms_post(port,token,draft_slug,'draft')
        file_id,data=cms_upload(port,token)
        assert_cms_storage(port,token,published,draft,file_id,data)
        # Both lanes execute the canonical publisher, not direct Compose up.
        local=publish(tmp_path,site,'local'); assert_lane(local,site,published_slug,draft_slug)
        dev=publish(tmp_path,site,'dev'); assert_lane(dev,site,published_slug,draft_slug)
        assert artifact.is_file(); original_artifact=artifact.read_bytes()
        # A real stop/start of the exact existing CMS container, without removing
        # either volume. Require a new verified canonical deployment afterwards.
        compose_cmd('stop',service)
        compose_cmd('start',service)
        assert w._wait_for_directus_ping(f'http://127.0.0.1:{port}',45)['ok'] is True
        assert_cms_storage(port,cms_token(site,port),published,draft,file_id,data)
        # A changed source SQLite record must stage a replacement, not overwrite
        # the currently deployed SQLite artifact; CMS content is independent.
        with closing(sqlite3.connect(source)) as db, db:
            db.execute("UPDATE blog_posts SET title='WS09D1 changed source' WHERE id='post_001'")
            assert db.execute('SELECT changes()').fetchone()[0] == 1
        dev=publish(tmp_path,site,'dev')
        assert artifact.read_bytes() == original_artifact
        staged=artifact.with_name(artifact.name+'.staged'); assert staged.is_file()
        with closing(sqlite3.connect(staged)) as db, db:
            assert db.execute("SELECT title FROM blog_posts WHERE id='post_001'").fetchone()[0]=='WS09D1 changed source'
        with closing(sqlite3.connect(source)) as db, db:
            assert db.execute('SELECT value FROM ws09d1_witness').fetchone()[0]=='keep-source'
        assert_cms_storage(port,cms_token(site,port),published,draft,file_id,data)
        for target in (local,dev):assert_lane(target,site,published_slug,draft_slug)
        print('WS09D1 LIVE CMS_PUBLISH_RESTART_REDEPLOY PASS',flush=True)
    finally:
        if compose.is_file():
            compose_cmd('down')  # intentionally no -v and no global prune
            print('WS09D1 CLEANUP exact disposable project; named volumes retained',flush=True)
