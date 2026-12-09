"""CM01's Email-only discovery and selection contract; no real provider writes."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from main_computer import mcel_email_rfc as r
from main_computer import mcel_email_coolify as c
from tools import mcel_email_coolify_acceptance as h

TOKEN = 'private-opaque-token-12345'
SID, PID, EID = 'server-123', 'project-123', 'environment-123'
URL = 'https://coolify.example.test'


class Client:
    def __init__(self, url=URL, token=TOKEN, server=None, *, registered_controller=False):
        self.management_transport = 'OPERATOR_ACCEPTED_HTTP' if url.startswith('http://') else 'HTTPS'
        assert not url.startswith('http://') or registered_controller
        self.server = server
        self.token = token
        self.calls = []
        self.rows = {
            '/servers': [{'uuid': SID, 'name': 'Remote', 'is_reachable': True,
                          'is_usable': True, 'private_key': TOKEN}],
            '/projects': {'data': [{'uuid': PID, 'name': 'My first project', 'secrets': TOKEN}]},
            '/servers/'+SID: {'uuid': SID, 'name': 'Remote', 'settings': {'is_usable': True, 'is_reachable': True}, 'private_key': TOKEN},
            '/projects/'+PID: {'uuid': PID, 'name': 'My first project', 'secret': TOKEN},
            '/projects/'+PID+'/environments': {'environments': [{'uuid': EID, 'name': 'testnet-hubs'},
                                                              {'uuid': 'environment-456', 'name': 'production'}]},
        }

    def request(self, method, path):
        self.calls.append((method, path))
        assert method == 'GET'
        return self.rows[path]

    def probe(self):
        raise AssertionError('CM01 must not assume an exec endpoint')


def test_inventory_no_terminal_or_secret():
    client = Client()
    result = c.discover(client)
    assert result['authority'] == {'inventory': 'VERIFIED', 'terminal': 'NOT_REQUESTED'}
    assert result['placement'] == 'NOT_SELECTED' and result['deployment'] == 'NOT_REQUESTED'
    assert client.calls == [('GET', '/servers'), ('GET', '/projects')]
    assert TOKEN not in json.dumps(result)
    assert result['servers'][0] == {'uuid': SID, 'name': 'Remote', 'is_reachable': True, 'is_usable': True}


def test_full_placement_read_only():
    client = Client(server=SID)
    result = c.discover(client, project_uuid=PID, environment_uuid=EID)
    assert result['placement'] == 'VERIFIED'
    assert result['authority']['terminal'] == 'NOT_REQUESTED'
    assert result['selection']['environment']['uuid'] == EID
    assert client.calls == [('GET', '/servers'), ('GET', '/projects'),
                            ('GET', '/projects/'+PID), ('GET', '/projects/'+PID+'/environments'),
                            ('GET', '/servers/'+SID)]


def test_project_only_discovery_has_no_terminal():
    client = Client()
    result = c.discover(client, project_uuid=PID)
    assert result['environments'] == [{'uuid': 'environment-456', 'name': 'production'},
                                      {'uuid': EID, 'name': 'testnet-hubs'}]
    assert result['placement'] == 'NOT_SELECTED'
    assert all(x[0] == 'GET' for x in client.calls)


@pytest.mark.parametrize('kind', ['server', 'project', 'environment'])
def test_refuse_foreign_placement_before_terminal(kind):
    client = Client(server='missing-123' if kind == 'server' else SID)
    with pytest.raises(r.RFCError, match=kind.upper()+'_NOT_FOUND'):
        c.discover(client, project_uuid='missing-123' if kind == 'project' else PID,
                   environment_uuid='missing-123' if kind == 'environment' else EID)
    assert all(x[0] == 'GET' for x in client.calls)


@pytest.mark.parametrize('flag', ['is_usable', 'is_reachable'])
def test_refuse_unavailable_server(flag):
    client = Client(server=SID)
    client.rows['/servers'][0][flag] = False
    with pytest.raises(r.RFCError, match='SERVER_UNUSABLE'):
        c.discover(client)
    assert all(x[0] == 'GET' for x in client.calls)


def test_ambiguous_names_allowed_but_not_duplicate_ids():
    client = Client()
    client.rows['/servers'].append({'uuid': 'server-456', 'name': 'Remote'})
    assert len(c.inventory(client)['servers']) == 2
    client.rows['/servers'].append({'uuid': SID, 'name': 'Another'})
    with pytest.raises(r.RFCError, match='INVENTORY_AMBIGUOUS'):
        c.inventory(client)


@pytest.mark.parametrize('bad', [None, 42, {'wrong': []}, [None], [{'uuid': SID}],
                                  [{'uuid': SID, 'name': TOKEN}],
                                  [{'uuid': SID, 'name': 'A\nB'}],
                                  [{'uuid': SID, 'name': 'Remote', 'is_usable': 'false'}]])
def test_malformed_or_reflected_inventory_is_rejected(bad):
    client = Client()
    client.rows['/servers'] = bad
    with pytest.raises(r.RFCError, match='INVENTORY_INVALID'):
        c.inventory(client)


def test_environment_requires_project_before_network():
    client = Client()
    with pytest.raises(r.RFCError, match='PROJECT_REQUIRED'):
        c.discover(client, environment_uuid=EID)
    assert not client.calls


def test_invalid_ids_never_form_paths():
    client = Client()
    with pytest.raises(r.RFCError, match='CONTEXT_INVALID'):
        c.discover(client, project_uuid='../services')
    assert not client.calls


def test_server_detail_mismatch_cannot_certify_placement():
    client = Client(server=SID)
    client.rows['/servers/'+SID]['uuid'] = 'foreign-server'
    with pytest.raises(r.RFCError, match='SERVER_UNVERIFIED'):
        c.discover(client, project_uuid=PID, environment_uuid=EID)


def test_actual_client_no_selected_server_has_no_terminal(monkeypatch):
    client = r.Coolify(URL, TOKEN)
    monkeypatch.setattr(client, 'request', Mock())
    with pytest.raises(r.RFCError, match='SERVER_REQUIRED'):
        client.probe()
    client.request.assert_not_called()


@pytest.mark.parametrize('url', ['http://coolify.example.test', 'https://user:pw@coolify.example.test',
                                 'https://coolify.example.test/path', 'https://coolify.example.test:bad',
                                 'https://coolify.example.test\n', None])
def test_strict_transport_remains_required(url):
    with pytest.raises(r.RFCError, match='HTTPS_REQUIRED'):
        r.Coolify(url, TOKEN)


def test_native_gateway_uses_same_contract_without_registry(monkeypatch, tmp_path):
    monkeypatch.setattr(r, 'Coolify', Client)
    monkeypatch.setattr(r, 'registry', Mock(side_effect=AssertionError('no registry')))
    p = {'action': 'rfc-coolify-discover', 'coolify_url': URL, 'password': TOKEN,
         'server_uuid': SID, 'project_uuid': PID, 'environment_uuid': EID}
    with pytest.raises(r.RFCError, match='OWNER_REQUIRED'):
        r.operation(tmp_path, p, '')
    assert r.operation(tmp_path, p, 'authenticated')['placement'] == 'VERIFIED'
    assert not r.registry.called and not list(tmp_path.iterdir())
    # Backwards compatibility: existing Email UI supplies server but no project.
    p.pop('project_uuid'); p.pop('environment_uuid')
    result = r.operation(tmp_path, p, 'authenticated')
    assert result['projects'][0]['uuid'] == PID and result['authority']['terminal'] == 'NOT_REQUESTED'


def test_operator_report_and_no_persistence_of_token(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(h, 'Coolify', Client)
    monkeypatch.setattr(h, 'registered_controller', lambda *_: (URL, TOKEN, {}, 7, 'testnet'))
    assert h.main(['--host', 'coolify-b', '--server-uuid', SID, '--project-uuid', PID,
                   '--environment-uuid', EID]) == 0
    report = next(tmp_path.glob('runtime/reports/mcel_email_coolify_acceptance/*/report.json'))
    result = json.loads(report.read_text())
    assert result['checks'] == {'registered-controller': 'PASS', 'inventory': 'PASS', 'placement': 'PASS'}
    assert result['remote_resource_mutations'] is False and result['deployment'] == 'NOT_REQUESTED'
    assert TOKEN not in report.read_text() and TOKEN not in capsys.readouterr().out


def test_operator_report_keeps_error_sanitized(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(h, 'registered_controller', lambda *_: (URL, TOKEN, {}, 7, 'testnet'))
    class Failed(Client):
        def request(self, method, path):
            if path == '/servers/'+SID:
                raise RuntimeError(TOKEN)
            return super().request(method, path)
    monkeypatch.setattr(h, 'Coolify', Failed)
    assert h.main(['--host', 'coolify-b', '--server-uuid', SID, '--project-uuid', PID,
                   '--environment-uuid', EID]) == 1
    report = next(tmp_path.glob('runtime/reports/mcel_email_coolify_acceptance/*/report.json'))
    result = json.loads(report.read_text())
    assert result['status'] == 'INCOMPLETE' and result['error'] == 'RuntimeError'
    assert 'terminal' not in result['checks']
    assert TOKEN not in report.read_text() and TOKEN not in capsys.readouterr().out


def test_selection_is_noninteractive_and_exact():
    rows = [{'uuid': SID, 'name': 'Remote'}, {'uuid': 'server-456', 'name': 'Remote'}]
    assert h.choose(rows, 'server', 'server-456') == 'server-456'
    with pytest.raises(r.RFCError, match='SERVER_AMBIGUOUS'):
        h.choose(rows, 'server', name='Remote')
    with pytest.raises(r.RFCError, match='SERVER_EMPTY'):
        h.choose([], 'server')


def test_registered_controller_only_command(monkeypatch, tmp_path, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(h, 'Coolify', Client)
    resolve = Mock(return_value=(URL, TOKEN, {}, 8, 'testnet'))
    monkeypatch.setattr(h, 'registered_controller', resolve)
    monkeypatch.setattr('builtins.input', Mock(side_effect=AssertionError('no prompts')))
    assert h.main(['--host', 'coolify-b']) == 0
    assert resolve.call_args.args[:3] == (h.Path('runtime/state'), None, 'coolify-b')
    report = json.loads(next(tmp_path.glob('runtime/reports/*/*/report.json')).read_text())
    assert report['controller'] == 'coolify-b' and report['controller_generation'] == 8
    assert report['selection']['environment']['uuid'] == EID
    assert report['network'] == 'testnet' and report['requested_network'] is None
    assert TOKEN not in json.dumps(report) and TOKEN not in capsys.readouterr().out


def test_ambiguous_selection_no_prompt_or_probe(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    class Ambiguous(Client):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.rows['/projects']['data'].append({'uuid': 'project-456', 'name': 'My first project'})
        def probe(self):
            raise AssertionError('no probe')
    monkeypatch.setattr(h, 'Coolify', Ambiguous)
    monkeypatch.setattr(h, 'registered_controller', lambda *_: (URL, TOKEN, {}, 7, 'testnet'))
    monkeypatch.setattr('builtins.input', Mock(side_effect=AssertionError('no prompts')))
    assert h.main(['--host', 'coolify-b']) == 1
    report = json.loads(next(tmp_path.glob('runtime/reports/*/*/report.json')).read_text())
    assert report['error'] == 'EMAIL_RFC_COOLIFY_PROJECT_AMBIGUOUS'
    assert len(report['inventory']['projects']) == 2


def test_requires_host_no_prompt(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(h, 'registered_controller', Mock(side_effect=AssertionError('no lookup')))
    with pytest.raises(SystemExit) as exc:
        h.main([])
    assert exc.value.code == 2


def test_registry_exact_network_and_token_resolution(monkeypatch, tmp_path):
    from tools.mother.common import private_state, paths
    doc = {'networks': {'mainnet': {'coolify': {'controllers': {
        'coolify-b': {'url': URL, 'api_token_env': 'CM01_TEST_TOKEN', 'project_uuid': PID}}}},
        'testnet': {'coolify': {'controllers': {'coolify-b': {'url': 'https://other.test', 'api_token': 'other-private-token'}}}}}}
    monkeypatch.setenv('CM01_TEST_TOKEN', TOKEN)
    monkeypatch.setattr(paths.MotherPaths, 'resolve_private_state_paths', lambda _: SimpleNamespace(identity_file=tmp_path/'identity.private.yaml'))
    read = Mock(return_value=SimpleNamespace(canonical_object_bytes=json.dumps(doc).encode(), binding=SimpleNamespace(generation=9)))
    monkeypatch.setattr(private_state, 'read_private_state', read)
    assert c.registered_controller(tmp_path, 'mainnet', 'coolify-b', 'test') == (URL, TOKEN, {'project_uuid': PID}, 9, 'mainnet')
    assert read.call_args.kwargs['operation'].network == 'mainnet'
    with pytest.raises(r.RFCError, match='CONTROLLER_NOT_FOUND'):
        c.registered_controller(tmp_path, 'mainnet', 'coolify-c', 'test')
    doc['networks']['mainnet']['coolify']['controllers']['coolify-b']['enabled'] = False
    read.return_value.canonical_object_bytes = json.dumps(doc).encode()
    with pytest.raises(r.RFCError, match='CONTROLLER_DISABLED'):
        c.registered_controller(tmp_path, 'mainnet', 'coolify-b', 'test')


def test_registered_placement_preferred_and_explicit_override():
    args = SimpleNamespace(project_uuid=None, project_name=None)
    assert h.selection_args(args, {'project_uuid': PID}, 'project') == (PID, None)
    args.project_name = 'Other'
    assert h.selection_args(args, {'project_uuid': PID}, 'project') == (None, 'Other')


@pytest.fixture
def registry_document(monkeypatch, tmp_path):
    from tools.mother.common import private_state
    doc = {'networks': {
        'mainnet': {'coolify': {'controllers': {'coolify-a': {'url': URL, 'api_token': TOKEN}}}},
        'testnet': {'coolify': {'controllers': {'coolify-b': {'url': URL, 'api_token': TOKEN, 'project_uuid': PID}}}}}}
    def read(*args, **kwargs):
        return SimpleNamespace(canonical_object_bytes=json.dumps(doc).encode(),
                               binding=SimpleNamespace(generation=10))
    monkeypatch.setattr(private_state, 'read_private_state', read)
    return doc


def test_host_only_resolves_testnet(registry_document, tmp_path):
    assert c.registered_controller(tmp_path, None, 'coolify-b', 'test') == (
        URL, TOKEN, {'project_uuid': PID}, 10, 'testnet')
    assert c.registered_controller(tmp_path, None, 'coolify-a', 'test')[-1] == 'mainnet'


def test_explicit_network_never_falls_back(registry_document, tmp_path):
    with pytest.raises(r.RFCError, match='CONTROLLER_NOT_FOUND'):
        c.registered_controller(tmp_path, 'mainnet', 'coolify-b', 'test')


@pytest.mark.parametrize('enabled', [True, False])
def test_auto_network_refuses_duplicates_even_disabled(registry_document, tmp_path, enabled):
    registry_document['networks']['mainnet']['coolify']['controllers']['coolify-b'] = {
        'url': URL, 'api_token': TOKEN, 'enabled': enabled}
    with pytest.raises(r.RFCError, match='CONTROLLER_NETWORK_AMBIGUOUS'):
        c.registered_controller(tmp_path, None, 'coolify-b', 'test')
    assert c.registered_controller(tmp_path, 'testnet', 'coolify-b', 'test')[-1] == 'testnet'


def test_auto_network_never_uses_seh_owned_copy(registry_document, tmp_path):
    registry_document['networks']['testnet']['coolify']['controllers'].pop('coolify-b')
    registry_document['networks']['testnet']['sehs'] = {'some-seh': {'coolify': {'identities': {
        'coolify-b': {'controller': {'url': URL, 'api_token': TOKEN}}}}}}
    with pytest.raises(r.RFCError, match='CONTROLLER_NOT_FOUND'):
        c.registered_controller(tmp_path, None, 'coolify-b', 'test')


def test_cli_actual_registry_host_only(monkeypatch, tmp_path, registry_document, capsys):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(h, 'Coolify', Client)
    assert h.main(['--host', 'coolify-b']) == 0
    report = json.loads(next(tmp_path.glob('runtime/reports/*/*/report.json')).read_text())
    assert report['network'] == 'testnet'
    assert report['requested_network'] is None
    assert report['checks']['registered-controller'] == 'PASS'
    assert TOKEN not in json.dumps(report) and TOKEN not in capsys.readouterr().out


def test_cli_ambiguous_host_blocks_before_network(monkeypatch, tmp_path, registry_document):
    monkeypatch.chdir(tmp_path)
    registry_document['networks']['mainnet']['coolify']['controllers']['coolify-b'] = {
        'url': URL, 'api_token': TOKEN}
    factory = Mock(side_effect=AssertionError('No remote contact'))
    monkeypatch.setattr(h, 'Coolify', factory)
    assert h.main(['--host', 'coolify-b']) == 1
    factory.assert_not_called()
    report = json.loads(next(tmp_path.glob('runtime/reports/*/*/report.json')).read_text())
    assert report['network'] is None
    assert report['error'] == 'EMAIL_RFC_COOLIFY_CONTROLLER_NETWORK_AMBIGUOUS'


@pytest.mark.parametrize('origin,transport', [
    ('http://coolify.example.test:8000/', 'OPERATOR_ACCEPTED_HTTP'),
    ('https://coolify.example.test/', 'HTTPS'),
])
def test_registered_management_origin_preserved(origin, transport):
    client = r.Coolify(origin, TOKEN, registered_controller=True)
    assert client.url == origin.rstrip('/')
    assert client.management_transport == transport


@pytest.mark.parametrize('origin', [
    'ftp://coolify.example.test', 'http://user:pw@coolify.example.test',
    'http://coolify.example.test/path', 'http://coolify.example.test:bad',
    'http://coolify.example.test?x=y', 'http://coolify.example.test#fragment',
    'http://coolify.example.test\n', None,
])
def test_registered_management_origin_still_validated(origin):
    with pytest.raises(r.RFCError, match='ORIGIN_INVALID'):
        r.Coolify(origin, TOKEN, registered_controller=True)


def test_registered_http_full_campaign_real_transport(monkeypatch, tmp_path, registry_document, capsys):
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
    from threading import Thread

    calls = []
    auth_ok = []
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass
        def respond(self, body):
            raw = json.dumps(body).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        def do_GET(self):
            calls.append(('GET', self.path))
            auth_ok.append(self.headers.get('Authorization') == 'Bearer '+TOKEN)
            if self.path == '/api/v1/redirect':
                self.send_response(302)
                self.send_header('Location', '/api/v1/should-not-follow')
                self.end_headers()
                return
            self.respond(Client().rows[self.path.removeprefix('/api/v1')])
        def do_POST(self):
            calls.append(('POST', self.path))
            auth_ok.append(self.headers.get('Authorization') == 'Bearer '+TOKEN)
            # Match the live controller hypothesis: no /servers/{uuid}/exec route.
            self.send_response(404)
            self.end_headers()

    with ThreadingHTTPServer(('127.0.0.1', 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            origin = 'http://127.0.0.1:'+str(server.server_port)
            registry_document['networks']['testnet']['coolify']['controllers']['coolify-b']['url'] = origin
            monkeypatch.chdir(tmp_path)
            assert h.main(['--host', 'coolify-b']) == 0
            report = json.loads(next(tmp_path.glob('runtime/reports/*/*/report.json')).read_text())
            assert report['management_transport'] == 'OPERATOR_ACCEPTED_HTTP'
            assert report['checks'] == {'registered-controller':'PASS','inventory':'PASS',
                                        'placement':'PASS'}
            assert TOKEN not in json.dumps(report) and TOKEN not in capsys.readouterr().out
            assert calls == [('GET', '/api/v1'+path) for path in
                             ('/servers', '/projects', '/projects/'+PID,
                              '/projects/'+PID+'/environments', '/servers/'+SID)]
            assert report['terminal_authority'] == 'NOT_CERTIFIED'
            assert report['deployment_authority'] == 'NOT_CERTIFIED'
            with pytest.raises(r.RFCError, match='HTTP_302'):
                r.Coolify(origin, TOKEN, registered_controller=True).request('GET','/redirect')
            assert ('GET','/api/v1/should-not-follow') not in calls
            assert all(auth_ok)
        finally:
            server.shutdown()
            thread.join(timeout=5)


def test_native_manual_origin_cannot_claim_registered_http(tmp_path):
    with pytest.raises(r.RFCError, match='HTTPS_REQUIRED'):
        r.operation(tmp_path, {'action':'rfc-coolify-discover',
                              'coolify_url':'http://coolify.example.test', 'password':TOKEN,
                              'registered_controller':True}, 'authenticated')


@pytest.mark.parametrize('network', ['mainnet', 'testnet', 'test', 'dev'])
def test_seh_named_placement_defaults(network):
    args = SimpleNamespace(project_uuid=None, project_name=None, environment_uuid=None, environment_name=None)
    assert h.selection_args(args, {}, 'project', network) == (None, 'My first project')
    assert h.selection_args(args, {}, 'environment', network) == (None, network+'-hubs')


def test_environment_override_precedes_registry_and_default():
    args = SimpleNamespace(environment_uuid=None, environment_name=None)
    hints = {'environment_uuid': 'environment-456'}
    assert h.selection_args(args, hints, 'environment', 'testnet') == ('environment-456', None)
    args.environment_name = 'production'
    assert h.selection_args(args, hints, 'environment', 'testnet') == (None, 'production')


@pytest.mark.parametrize('mode,error', [('missing', 'EMPTY'), ('duplicate', 'AMBIGUOUS')])
def test_named_default_refuses_missing_or_duplicate_environment(monkeypatch, tmp_path, mode, error):
    monkeypatch.chdir(tmp_path)
    class Invalid(Client):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            rows = self.rows['/projects/'+PID+'/environments']['environments']
            if mode == 'missing':
                rows.pop(0)
            else:
                rows.append({'uuid':'environment-789','name':'testnet-hubs'})
        def probe(self):
            raise AssertionError('no terminal probe on invalid placement')
    monkeypatch.setattr(h, 'Coolify', Invalid)
    monkeypatch.setattr(h, 'registered_controller', lambda *_: (URL, TOKEN, {}, 7, 'testnet'))
    assert h.main(['--host', 'coolify-b']) == 1
    report = json.loads(next(tmp_path.glob('runtime/reports/*/*/report.json')).read_text())
    assert report['error'] == 'EMAIL_RFC_COOLIFY_ENVIRONMENT_'+error
    assert report['placement_selectors']['environment'] == {'uuid':None, 'name':'testnet-hubs'}
    assert 'terminal' not in report['checks']


def test_host_only_selects_seh_defaults_among_multiple_projects_and_environments(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    class Multiple(Client):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.rows['/projects']['data'].append({'uuid':'project-456','name':'Other project'})
    monkeypatch.setattr(h, 'Coolify', Multiple)
    monkeypatch.setattr(h, 'registered_controller', lambda *_: (URL, TOKEN, {}, 7, 'testnet'))
    assert h.main(['--host', 'coolify-b']) == 0
    report = json.loads(next(tmp_path.glob('runtime/reports/*/*/report.json')).read_text())
    assert report['selection']['project']['uuid'] == PID
    assert report['selection']['environment']['uuid'] == EID
    assert report['placement_selectors']['environment']['name'] == 'testnet-hubs'
    assert report['remote_resource_mutations'] is False


@pytest.mark.parametrize('path,stage', [
    ('/projects/'+PID, 'GET /api/v1/projects/{uuid}'),
    ('/projects/'+PID+'/environments', 'GET /api/v1/projects/{uuid}/environments'),
    ('/servers/'+SID, 'GET /api/v1/servers/{uuid}'),
])
def test_http_404_identifies_failed_stage(monkeypatch, tmp_path, path, stage):
    monkeypatch.chdir(tmp_path)
    class Missing(Client):
        def request(self, method, requested):
            if requested == path:
                raise r.RFCError('EMAIL_RFC_COOLIFY_HTTP_404')
            return super().request(method, requested)
    monkeypatch.setattr(h, 'Coolify', Missing)
    monkeypatch.setattr(h, 'registered_controller', lambda *_: (URL, TOKEN, {}, 7, 'testnet'))
    assert h.main(['--host', 'coolify-b']) == 1
    report = json.loads(next(tmp_path.glob('runtime/reports/*/*/report.json')).read_text())
    assert report['stage'] == stage and report['error'] == 'EMAIL_RFC_COOLIFY_HTTP_404'
    assert 'placement' not in report['checks']
    assert report['terminal_authority'] == 'NOT_CERTIFIED'


@pytest.mark.parametrize('flag', ['is_usable', 'is_reachable'])
def test_server_detail_nested_unavailable(flag):
    client = Client(server=SID)
    client.rows['/servers/'+SID]['settings'][flag] = False
    with pytest.raises(r.RFCError, match='SERVER_UNUSABLE'):
        c.discover(client, project_uuid=PID, environment_uuid=EID)


def test_project_detail_mismatch():
    client = Client(server=SID)
    client.rows['/projects/'+PID]['name'] = 'Other project'
    with pytest.raises(r.RFCError, match='PROJECT_UNVERIFIED'):
        c.discover(client, project_uuid=PID, environment_uuid=EID)
