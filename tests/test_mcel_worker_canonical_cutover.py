"""Permanent canonical Worker route, with no legacy SPA rollback."""
from __future__ import annotations
from pathlib import Path

from main_computer.mcel_worker_application import render_worker_page
from main_computer.mcel_applications_registry import read_registry
from main_computer import viewport_route_dispatch as routes

ROOT = Path(__file__).resolve().parents[1]


def test_retired_rollback_command_refuses_without_state_mutation(tmp_path, monkeypatch):
    from tools import mcel_worker_cutover as tool
    monkeypatch.setattr(tool, 'ROOT', tmp_path)
    assert tool.main(['rollback']) == 2
    assert tool.main(['status']) == 0
    assert not list(tmp_path.iterdir())


def test_worker_canonical_aliases_are_unconditional():
    for route in ('/applications/worker', '/apps/worker', '/app/worker'):
        assert routes._semantic_canonical_route(route) == ('worker', None)
    assert routes._semantic_canonical_route('/applications/worker/extra') is None
    assert routes._semantic_canonical_route('/applications/calculator') == ('calculator', None)


def test_canonical_worker_uses_native_semantics_and_preview_remains_independent():
    assert next(a for a in read_registry(ROOT)['apps'] if a['id'] == 'worker')['mount'] == 'semantic'
    promoted = render_worker_page(ROOT, canonical=True)
    preview = render_worker_page(ROOT)
    assert 'data-mcel-worker-phase="promoted"' in promoted
    assert 'data-mcel-worker-phase="candidate"' in preview
    for page in (promoted, preview):
        assert 'McelSemanticWorkerPorts.create' in page
        assert 'function initWorkerApp(' not in page
        assert 'function initWorkerWalletOnly()' in page
        assert 'McelSemanticOperationalRuntime.mount' in page


def test_legacy_worker_mount_physically_retired():
    web = ROOT / 'main_computer/web'
    shell = (web / 'applications.html').read_text(encoding='utf-8')
    bindings = (web / 'applications/scripts/dom-bindings.js').read_text(encoding='utf-8')
    routing = (web / 'applications/scripts/app-routing.js').read_text(encoding='utf-8')
    controller = (web / 'applications/scripts/mcel-marketplace-worker.js').read_text(encoding='utf-8')
    for asset in ('apps/worker.html', 'scripts/worker.js', 'styles/worker.css'):
        assert '@include applications/' + asset not in shell
    assert '@include applications/scripts/dom-bindings/worker.js' not in bindings
    assert 'initWorkerApp' not in routing and 'function initWorkerApp(' not in controller
    assert '"worker"' in routing.split('const semanticCanonicalApps = new Set(', 1)[1].split(');', 1)[0]
    assert not (ROOT / 'main_computer/mcel_worker_route_promotion.py').exists()
    for asset in ('apps/worker.html', 'scripts/worker.js', 'styles/worker.css', 'scripts/dom-bindings/worker.js'):
        assert not (web / 'applications' / asset).exists(), asset
    for symbol in ('function renderWorkerNetworkSurface(', 'function bindWorkerAutosaveSetting(', 'function workerStartSettingsPolling(', 'function workerStartRuntimeSync('):
        assert symbol not in controller


def test_canonical_http_shell_and_worker_child_are_distinct(monkeypatch):
    import threading
    from urllib.request import urlopen
    from main_computer.config import MainComputerConfig
    from main_computer.viewport_server import ViewportServer

    server = ViewportServer(('127.0.0.1', 0), MainComputerConfig(workspace=ROOT), verbose=False)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        host = 'http://127.0.0.1:' + str(server.server_port)
        with urlopen(host + '/applications/worker', timeout=20) as response:
            parent = response.read().decode('utf-8')
        assert 'data-mcel-shell-canonical-promoted="true"' in parent
        assert '"id":"worker"' in parent
        with urlopen(host + '/applications/worker?mcel-shell-child=1', timeout=20) as response:
            child = response.read().decode('utf-8')
        assert 'data-mcel-worker-phase="promoted"' in child
        assert 'McelSemanticWorkerPorts.create' in child
        assert 'data-mcel-shell-canonical-promoted="true"' not in child
        with urlopen(host + '/applications/mcel-semantic-worker', timeout=20) as response:
            diagnostic = response.read().decode('utf-8')
        assert 'data-mcel-worker-phase="candidate"' in diagnostic
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
