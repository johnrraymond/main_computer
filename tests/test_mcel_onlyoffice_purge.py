"""MCA05: physical retirement, surviving enrollment, and lane source integrity."""
from pathlib import Path
import json
import pytest
from main_computer import onlyoffice_deployment as deployment
from main_computer.mcel_onlyoffice_application import render_onlyoffice_page
from tools import mcel_onlyoffice_cutover as cutover

ROOT = Path(__file__).resolve().parents[1]
OLD = 'main_computer/web/applications/scripts/onlyoffice-app.js'
RETIRED = (OLD, 'main_computer/web/applications/scripts/dom-bindings/onlyoffice.js',
           'main_computer/web/applications/styles/onlyoffice.css',
           'main_computer/web/applications/layouts/onlyoffice.application.js',
           'main_computer/mcel_onlyoffice_host_projection.py')
REPLACEMENTS = ('main_computer/mcel_onlyoffice_application.py',
                'mcel_apps/onlyoffice/application.js', 'mcel_apps/onlyoffice/application.html',
                'mcel_apps/onlyoffice/mcel.app.json',
                'main_computer/web/applications/scripts/mcel-onlyoffice-port.js',
                'main_computer/web/applications/scripts/mcel-onlyoffice-workspace.js',
                'main_computer/web/applications/scripts/mcel-onlyoffice-programs.js',
                'main_computer/web/applications/styles/mcel-onlyoffice-workspace.css')


def test_retired_frontend_absent_and_canonical_source_present():
    for path in RETIRED:
        assert not (ROOT/path).exists(), path
    for path in REPLACEMENTS:
        assert (ROOT/path).is_file(), path
    shell = (ROOT/'main_computer/web/applications.html').read_text(encoding='utf-8')
    bindings = (ROOT/'main_computer/web/applications/scripts/dom-bindings.js').read_text(encoding='utf-8')
    assert 'applications/styles/onlyoffice.css' not in shell
    assert 'applications/scripts/dom-bindings/onlyoffice.js' not in bindings
    assert 'stage-advanced-toggle' not in shell
    assert 'id="mcel-onlyoffice-root"' in render_onlyoffice_page(ROOT)


def test_cutover_evidence_tracks_surviving_files():
    assert OLD not in cutover.FILES
    assert set(REPLACEMENTS) <= set(cutover.FILES)
    missing = [path for path in cutover.FILES if not (ROOT/path).is_file()]
    if missing:
        assert all(path.startswith('deploy/') or path == 'docker-compose.onlyoffice.hardened.yml' for path in missing), missing
        pytest.skip('Export lacks deployment artifacts: ' + ', '.join(missing))
    assert set(cutover.fingerprint()) == set(cutover.FILES)


def test_mandatory_enrollment():
    from main_computer.mcel_application_authority import audit
    # Compare the actual auditor result, not a duplicate enrollment declaration.
    report = audit(ROOT)
    assert not [row for row in report['findings'] if row.get('appId') == 'onlyoffice'], report


def test_dev_retired_fingerprint_does_not_repin_or_admit_missing_survivor(tmp_path):
    dev = tmp_path/'dev'; debug = tmp_path/'debug'
    for root in (dev,debug):
        for name in (*REPLACEMENTS,'survivor.py'):
            p=root/name; p.parent.mkdir(parents=True,exist_ok=True);p.write_text('canonical')
    policy={'roots':{'dev':str(dev),'debug':str(debug)},'fingerprint':{'survivor.py':'old',OLD:'old'}}
    before=json.dumps(policy,sort_keys=True)
    deployment.verify_source(policy,dev)
    assert json.dumps(policy,sort_keys=True)==before
    with pytest.raises(FileNotFoundError): deployment.verify_source(policy,debug)
    (dev/REPLACEMENTS[-1]).unlink()
    with pytest.raises(FileNotFoundError): deployment.verify_source(policy,dev)
    (dev/REPLACEMENTS[-1]).write_text('canonical')
    (dev/'survivor.py').unlink()
    with pytest.raises(FileNotFoundError): deployment.verify_source(policy,dev)
