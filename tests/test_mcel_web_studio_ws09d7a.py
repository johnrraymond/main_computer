"""Real Hub Site publication fixture: isolate destination, never fake release success.

The admitted large release must run the actual payload in local Docker before it
can be certified. No Mother credentials, DNS, real Coolify or production mounts.
"""
import base64
import json
import os
import random
import shutil
import subprocess
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import pytest
from deploy.coolify import remote_site_release as protocol
from main_computer import website_project_manifest as w
from main_computer import web_studio_coolify as api, web_studio_publishing as pub
from main_computer import web_studio_remote_release as remote
from test_mcel_web_studio_ws02 import ROOT, BASE, call

SITE = 'hub-site'
BUDGET_ERROR = 'Inline Coolify artifact budget exceeded; no alternate transport'
PRIVATE = ('.env', 'builder.json', 'site.json', 'data/content.sqlite',
           'dist/data/content.sqlite', 'assets/credentials.json', protocol.MARKER,
           protocol.RUNTIME, 'ssh_password.local')


def op(root, operation, **fields):
    return call(root, BASE + '/publishing', {
        'site_id': SITE, 'revision': w.read_website_project_files(root, SITE)['revision'],
        'operation': operation, **fields})


def ok(root, operation, **fields):
    code, value = op(root, operation, **fields)
    assert code == 200, value
    return value


@pytest.fixture
def hub_fixture(tmp_path):
    # Refuse a substitute or generated toy site. Read the installed project's
    # exact publishable files; don't copy private DBs, legacy targets or secrets.
    source = w.load_website_project(ROOT, SITE)
    assert source.path == ROOT / 'runtime/websites' / SITE
    revision = w._website_revision(source)
    original, evidence = remote.capture(ROOT, source)
    assert not evidence['blog_enabled'], 'Hub Site Blog configuration changed; review fixture scope'
    assert all(n in original for n in ('index.html', 'style.css', 'script.js', 'runtime.js'))
    assert len(original['runtime.js']) > 96 * 1024, 'Real Hub Site workload changed; review fixture'
    root = tmp_path / 'repo'
    dest = root / 'runtime/websites' / SITE
    dest.mkdir(parents=True)
    for name, data in original.items():
        if protocol.public_path(name):
            path = dest / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
    manifest = json.loads(original['site.json'])
    manifest.pop('backend', None)
    manifest.update(kind=source.kind, lane='local')
    (dest / 'site.json').write_text(json.dumps(manifest), encoding='utf-8')
    # Retain the actual page-runtime choice, not the incumbent's control state.
    builder = json.loads((source.path / 'builder.json').read_text(encoding='utf-8'))
    (dest / 'builder.json').write_text(json.dumps({'page_runtime': builder['page_runtime']}), encoding='utf-8')
    for path in (w.SITE_RUNTIME_SOURCE, Path('deploy/coolify/remote_site_release.py'),
                 Path('deploy/local-platform/site-runtimes/mcel-runtime.js')):
        to = root / path
        to.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, to)
    for name in PRIVATE:
        if name in (protocol.RUNTIME, 'site.json', 'builder.json'):
            continue
        path = dest / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('WS09D7A private decoy', encoding='utf-8')
    try:
        yield root, original, evidence
    finally:
        assert w._website_revision(w.load_website_project(ROOT, SITE)) == revision
        assert remote.capture(ROOT, w.load_website_project(ROOT, SITE)) == (original, evidence)


def test_real_hub_artifact_roundtrip(hub_fixture):
    root, original, _ = hub_fixture
    files, evidence = remote.capture(root, w.load_website_project(root, SITE))
    expected = {n: b for n, b in original.items() if protocol.public_path(n)}
    assert {n: b for n, b in files.items() if protocol.public_path(n)} == expected
    assert files[protocol.RUNTIME] == original[protocol.RUNTIME]
    assert 'backend' not in json.loads(files['site.json'])
    assert all(n not in files for n in PRIVATE if n not in protocol.MANAGED)
    archive = protocol.zip_bytes(files)
    assert protocol.unpack(archive, evidence['artifact_digest']) == files
    print('WS09D7A REAL HUB ARTIFACT', len(files), evidence['artifact_bytes'], 'bytes',
          'archive', len(archive), 'bytes', flush=True)


class IsolatedDestination:
    """Mock Coolify control plane; real container data plane after admission only."""
    def __init__(self, root, config, run_id):
        self.root, self.config = root, config
        self.item = None
        self.writes = []
        self.rid = 'ws09d7a' + run_id
        self.project = 'ws09d7a-' + run_id
        self.compose = root / 'mock-compose.json'
        self.started = False

    def services(self):
        return [self.item] if self.item else []

    def docker(self, *args, timeout=120):
        # Do not use an ambient remote Docker context or DOCKER_HOST.
        env = dict(os.environ)
        env.pop('DOCKER_HOST', None)
        env.pop('DOCKER_CONTEXT', None)
        context = 'default'
        inspect = subprocess.run(['docker', 'context', 'inspect', context], env=env,
                                 capture_output=True, timeout=10, check=True)
        host = json.loads(inspect.stdout)[0]['Endpoints']['docker']['Host']
        assert host.startswith(('unix:///', 'npipe:////./pipe/')), 'Local Docker daemon required'
        result = subprocess.run(['docker', '--context', context, 'compose', '-p', self.project,
                                 '-f', str(self.compose), *args], cwd=self.root, env=env,
                                capture_output=True, timeout=timeout)
        assert result.returncode == 0, 'Local mock runtime command failed: ' + args[0]
        return result.stdout

    def start(self):
        assert shutil.which('docker'), 'Local Docker is required after publication admission'
        spec = api.saved_spec(self.item)
        assert set(spec) == {'services'} and set(spec['services']) == {'web'}
        web = spec['services']['web']
        assert set(web) <= {'image', 'command', 'environment', 'expose', 'labels', 'restart',
                            'mem_limit', 'cpus', 'cap_drop', 'security_opt'}, 'Review new transport isolation'
        assert web['image'] == 'python:3.12-slim'
        # Verify the actual delivered argv (not a reconstructed smaller bundle).
        assert max(len(arg.encode())+1 for arg in web['command']) <= api.ARG_CHUNK+1
        assert 96*1024 < sum(len(arg.encode())+1 for arg in web['command']) <= api.MAX_INLINE
        # No host mounts, network access, published port, or external image pull.
        isolated = {'services': {'web': {**web, 'network_mode': 'none', 'restart': 'no'}}}
        self.compose.write_text(json.dumps(isolated), encoding='utf-8')
        self.started = True
        self.docker('up', '-d', '--force-recreate', '--pull', 'never', '--no-build')
        deadline = time.monotonic() + 45
        while True:
            try:
                status, _ = self.http('/api/site/status', 128 * 1024)
                if status == 200:
                    break
            except (AssertionError, subprocess.TimeoutExpired):
                pass
            assert time.monotonic() < deadline, 'Mock runtime never became ready'
            time.sleep(1)
        self.item['status'] = 'running:unknown:excluded'
        self.item['applications'][0]['status'] = self.item['status']

    def request(self, method, path, body=None):
        if method == 'GET':
            if path == '/servers/' + self.config['server_uuid'] + '/resources':
                return [{'uuid': self.rid}] if self.item else []
            assert path == '/services/' + self.rid and self.item
            return self.item.copy()
        self.writes.append((method, path))
        if method == 'POST' and path == '/services':
            assert self.item is None and body['force_domain_override'] is False
            assert body['urls'] == [{'name': 'web', 'url': self.config['domain'].rstrip('/') + ':8080'}]
            assert all(body[k] == self.config[k] for k in ('server_uuid', 'project_uuid', 'environment_uuid'))
            self.item = {'uuid': self.rid, 'name': body['name'], 'description': body['description'],
                         'environment_id': 19, 'applications': [{'name': 'web', 'fqdn': self.config['domain'], 'status': 'exited'}],
                         'databases': [], 'status': 'exited'}
        elif method == 'PATCH':
            assert path == '/services/' + self.rid and self.item
        else:
            assert method == 'POST' and path in ('/services/' + self.rid + '/start', '/services/' + self.rid + '/restart?latest=false')
            self.start()
            return {'uuid': self.rid}
        assert len(body['docker_compose_raw']) <= api.MAX_COMPOSE_WIRE
        self.item['docker_compose_raw'] = base64.b64decode(body['docker_compose_raw'], validate=True).decode()
        return {'uuid': self.rid}

    def http(self, path, limit):
        assert path.startswith('/') and not path.startswith('//')
        # All requests go to the container's own loopback; the mock URL is never
        # resolved. Return an actual status and bytes, not a manufactured receipt.
        program = '''import sys,urllib.request,urllib.error
try:r=urllib.request.urlopen('http://127.0.0.1:8080'+sys.argv[1],timeout=5)
except urllib.error.HTTPError as e:r=e
with r:
 sys.stdout.buffer.write(str(r.status).encode()+b'\\n'+r.read(int(sys.argv[2])+1))'''
        out = self.docker('exec', '-T', 'web', 'python', '-c', program, path, str(limit), timeout=15)
        code, data = out.split(b'\n', 1)
        assert len(data) <= limit
        return int(code), data

    def read(self, url, path, limit, *, expected_ip=None):
        assert url == self.config['domain'] and expected_ip == '192.0.2.1'
        code, data = self.http(path, limit)
        assert code == 200
        return data

    def close(self):
        if self.started:
            self.docker('down', '--timeout', '5')


def test_hub_site_functional_publication(hub_fixture, monkeypatch):
    root, original, _ = hub_fixture
    run_id = uuid.uuid4().hex[:16]
    config = {'controller_id': 'coolify-mock', 'network': 'testnet', 'server_uuid': 'mockserver',
              'project_uuid': 'mockproject', 'environment_uuid': 'mockenvironment',
              'domain': 'https://hub-' + run_id + '.example.test/', 'cms_url': ''}
    binding = {'origin_digest': 'a' * 64, 'generation': 'mock', 'environment_id': 19,
               'environment_name': 'isolated-fixture', 'server_ip': '192.0.2.1', 'management_transport': 'HTTPS'}
    client = IsolatedDestination(root, config, run_id)
    report_path = ROOT / 'runtime/reports/web-studio/WS09D7A' / run_id / 'report.json'
    report = {'schema': 'web-studio.ws09d7a.v1', 'run_id': run_id, 'site': SITE,
              'target': config['domain'], 'transport': 'MOCK_COOLIFY_LOCAL_DOCKER',
              'live_coolify_tested': False, 'tls_tested': False, 'status': 'FAIL',
              'inline_limit_bytes': api.MAX_INLINE, 'compose_wire_limit_bytes': api.MAX_COMPOSE_WIRE, 'source_runtime_js_bytes': len(original['runtime.js']),
              'checks': {}}
    def context(repo, cfg):
        assert repo == root and cfg == config, 'Fixture attempted to escape its mock target'
        return client, binding.copy()
    monkeypatch.setattr(api, 'context', context)
    monkeypatch.setattr(remote, 'https_read', client.read)
    # Guard against a change accidentally attempting real controller admission.
    def forbidden(*args, **kwargs):
        pytest.fail('Real controller admission is forbidden in the functional fixture')
    monkeypatch.setattr(api, 'registered_controller', forbidden)
    monkeypatch.setattr(api, 'Coolify', forbidden)
    try:
        ok(root, 'configure-target', config=json.dumps(config), confirm=True)
        project = w.load_website_project(root, SITE)
        files, evidence = remote.capture(root, project)
        report.update(artifact_bytes=evidence['artifact_bytes'], artifact_count=evidence['artifact_count'],
                      archive_bytes=len(protocol.zip_bytes(files)))
        assert {n:b for n,b in files.items() if protocol.public_path(n)} == {n:b for n,b in original.items() if protocol.public_path(n)}
        report['checks']['exact_public_artifact'] = 'PASS'
        code, result = op(root, 'plan', lane='remote-prod')
        assert code == 200, result
        def publish_verify(plan):
            receipt = ok(root, 'publish', lane='remote-prod', plan_id=plan['plan_id'], confirm=True)['receipt']
            assert receipt['verified'] and receipt['resource_uuid'] == client.rid, receipt
            assert remote.verify_public(receipt['target'], receipt['receipt_id'])
            delivered = api.saved_spec(client.item)['services']['web']['command']
            report.setdefault('delivered_releases', []).append({
                'receipt_id': receipt['receipt_id'],
                'command_bytes': sum(len(arg.encode())+1 for arg in delivered),
                'largest_argument_bytes': max(len(arg.encode())+1 for arg in delivered),
                'compose_wire_bytes': len(api.compose_wire(api.saved_spec(client.item))),
                'artifact_digest': receipt['target']['artifact_digest']})
            actual, _ = remote.capture(root, w.load_website_project(root, SITE))
            for n, b in actual.items():
                if protocol.public_path(n):
                    status, served = client.http('/' + quote(n, safe='/'), len(b))
                    assert status == 200 and served == b, n
            for n in PRIVATE:
                assert client.http('/' + n, 4096)[0] == 404, n
            return receipt
        first = publish_verify(result)
        report['checks']['first_release_all_public_bytes_and_confidentiality'] = 'PASS'
        before = w.read_website_project_files(root, SITE)
        code, saved = call(root, BASE + '/save', {'site_id': SITE, 'revision': before['revision'],
                          'files': {'css': before['css'] + '\n/* WS09D7A second release */\n'}})
        assert code == 200 and saved['revision'] != before['revision'], saved
        second = publish_verify(ok(root, 'plan', lane='remote-prod'))
        assert first['resource_uuid'] == second['resource_uuid'] and first['receipt_id'] != second['receipt_id']
        assert first['target']['artifact_digest'] != second['target']['artifact_digest']
        assert client.writes == [('POST','/services'),('POST','/services/'+client.rid+'/start'),
                                 ('PATCH','/services/'+client.rid),('POST','/services/'+client.rid+'/restart?latest=false')]
        report['checks']['same_resource_second_revision_and_confidentiality'] = 'PASS'
        report['status'] = 'PASS_MOCK_FUNCTIONAL_PUBLICATION'
    finally:
        try:
            client.close()
        except BaseException:
            report['status'] = 'FAIL_LOCAL_CLEANUP'
            raise
        finally:
            report['controller_mutations'] = len(client.writes)
            report['docker_started'] = client.started
            report_path.parent.mkdir(parents=True, exist_ok=False)
            report_path.write_text(json.dumps(report, indent=2) + '\n', encoding='utf-8')
            print('WS09D7A', report['status'], 'REPORT', report_path, flush=True)


def test_large_artifact_admission_and_wire_roundtrip(hub_fixture):
    root, _, _ = hub_fixture
    files, evidence = remote.capture(root, w.load_website_project(root, SITE))
    target = {**evidence, 'site_slug': SITE, 'cms_url': '', 'url': 'https://hub.example.test/',
              'worker_sha256': protocol.sha((root/'deploy/coolify/remote_site_release.py').read_bytes())}
    declaration = api.spec(root, target, files, 'a'*32, 'b'*32)
    cmd = declaration['services']['web']['command']
    size = sum(len(arg.encode())+1 for arg in cmd)
    assert 96*1024 < size <= api.MAX_INLINE
    assert all(len(arg.encode())+1 <= api.ARG_CHUNK+1 for arg in cmd)
    wire = api.payload(target, declaration)['docker_compose_raw']
    assert len(wire) <= api.MAX_COMPOSE_WIRE
    assert api.saved_spec({'docker_compose_raw': wire}) == declaration
    assert api.saved_spec({'docker_compose_raw': base64.b64decode(wire).decode()}) == declaration
    print('WS09D7B LARGE RELEASE ADMITTED', size, 'command bytes', len(wire), 'wire bytes', flush=True)
    # An incompressible public artifact exceeds the new bound. Fail closed; no
    # deployment or archive truncation. A deliberately oversized serialized
    # declaration must be rejected independently of its command size.
    bigger = {**files, 'assets/oversize.png': random.Random(7).randbytes(300*1024)}
    big_target = {**target, 'artifact_digest': protocol.digest(protocol.hashes(bigger))}
    with pytest.raises(ValueError, match=BUDGET_ERROR):
        api.spec(root, big_target, bigger, 'a'*32, 'b'*32)
    with pytest.raises(ValueError, match='serialized Compose exceeds API budget'):
        api.compose_wire({'services': {'web': {'command': ['x'*(400*1024)]}}})


def test_oversize_plan_refuses_before_mutation(hub_fixture, monkeypatch):
    root, _, _ = hub_fixture
    run_id = uuid.uuid4().hex[:16]
    config = {'controller_id': 'coolify-mock', 'network': 'testnet', 'server_uuid': 'mockserver',
              'project_uuid': 'mockproject', 'environment_uuid': 'mockenvironment',
              'domain': 'https://hub-' + run_id + '.example.test/', 'cms_url': ''}
    client = IsolatedDestination(root, config, run_id)
    binding = {'origin_digest': 'a'*64, 'generation': 'mock', 'environment_id': 19,
               'environment_name': 'isolated-fixture', 'server_ip': '192.0.2.1', 'management_transport': 'HTTPS'}
    monkeypatch.setattr(api, 'context', lambda repo, cfg: (client, binding.copy()))
    ok(root, 'configure-target', config=json.dumps(config), confirm=True)
    path = root/'runtime/websites'/SITE/'assets/oversize.png'
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(random.Random(7).randbytes(300*1024))
    code, result = op(root, 'plan', lane='remote-prod')
    assert code == 400 and result.get('error') == BUDGET_ERROR, result
    assert not client.writes and not client.started
    assert not pub._remote_receipts(root, SITE)
    assert not any(p[0] == str(root.resolve()) for p in pub._PLANS.values())
    assert op(root, 'publish', lane='remote-prod', plan_id='invalid', confirm=True) == (400, result)
    assert not client.writes and not pub._remote_receipts(root, SITE)
