"""RC03 policy controls; real TLS is exercised by the acceptance command."""
from pathlib import Path
import json
import hashlib
import pytest
from main_computer import gateway_domains as g, onlyoffice_deployment as d
from main_computer.auth_hostnames import auth_origin,validate_origin
from tools import mcel_gateway_domains as t
from tools import mcel_onlyoffice_deployment as oo


def records(root, mode):
    a=root/'runtime/start_stop/main-computer-launcher.json';a.parent.mkdir(parents=True)
    b=root/'runtime/main-computer-install.json'
    a.write_text(json.dumps({'schema_version':1,'tree_kind':'installed','mode':mode,'install_root':str(root)}))
    b.write_text(json.dumps({'mode':mode,'install_root':str(root),'launcher_context':str(a)}))


def test_domain_layout_and_origins(tmp_path):
    assert g.domain('dev') == g.domain('unleashed')
    ds=list(g.DOMAINS.values());ports=[p for x in ds for p in (*x.ports,x.docs_port,x.docs_https_port)]
    assert len(set(ports))==len(ports)
    assert len({x.state(tmp_path/'state') for x in ds})==len({x.container for x in ds})==3
    for mode in ('dev','unleashed','debug','safe'): assert validate_origin(auth_origin(mode))
    assert not validate_origin('https://debug.main-computer.localhost:8875')


def test_installed_records_required(tmp_path):
    assert g.installed_mode(tmp_path) is None
    records(tmp_path,'debug');assert g.installed_mode(tmp_path)=='debug'
    assert g.state_for_root(tmp_path/'base',tmp_path)==tmp_path/'base-debug'
    (tmp_path/'runtime/main-computer-install.json').write_text('{}')
    with pytest.raises(RuntimeError,match='IDENTITY'): g.installed_mode(tmp_path)


def test_independent_provision(tmp_path,monkeypatch):
    base=tmp_path/'authority';base.mkdir();roots={}
    monkeypatch.setattr(t,'owner_stopped',lambda *a:None)
    monkeypatch.setattr(t,'fingerprint',lambda r:d.file_hashes(r,['source']))
    for mode in ('debug','safe'):
        r=tmp_path/mode;records(r,mode);roots[mode]=r;(r/'source').write_text('x')
        policy=t.prepare(r,installation=True,base=base)
        assert policy['gateway_domain']==mode and set(policy['roots'])=={mode}
    debug=g.domain('debug').state(base);safe=g.domain('safe').state(base)
    before=(debug/d.SECRET_NAME).read_bytes()
    assert before!=(safe/d.SECRET_NAME).read_bytes() and not (base/d.POLICY_NAME).exists()
    (roots['debug']/'source').write_text('new')
    with pytest.raises(RuntimeError,match='SOURCE_CHANGED'):t.prepare(roots['debug'],base=base)
    t.prepare(roots['debug'],installation=True,base=base)
    assert (debug/d.SECRET_NAME).read_bytes()==before
    foreign=tmp_path/'foreign';records(foreign,'debug')
    with pytest.raises(RuntimeError,match='OWNED_BY_ANOTHER'):t.prepare(foreign,installation=True,base=base)


def test_old_shared_route_requires_migration(tmp_path,monkeypatch):
    base=tmp_path/'authority';base.mkdir();dev=tmp_path/'dev';debug=tmp_path/'debug'
    records(debug,'debug');(dev/'main_computer').mkdir(parents=True)
    (dev/'main_computer/gateway_domains.py').write_text('x');(dev/'source').write_text('old')
    policy={'schema':1,'mode':'hardened','primary':'dev','roots':{'dev':str(dev),'debug':str(debug)},'fingerprint':{'source':'old'},'image_id':'sha256:x'}
    oo.private_write(base,d.POLICY_NAME,policy)
    marker=base/'authority-marker';marker.write_bytes(b'preserve')
    with pytest.raises(RuntimeError,match='MIGRATION_REQUIRED'):t.prepare(debug,installation=True,base=base)
    assert t.migrate(base)['writes'] is False
    monkeypatch.setattr(t,'owner_stopped',lambda *a:(_ for _ in ()).throw(RuntimeError('RUNNING')))
    with pytest.raises(RuntimeError,match='RUNNING'):t.migrate(base,apply=True)
    assert d.read_policy(base)==policy
    monkeypatch.setattr(t,'owner_stopped',lambda *a:None)
    assert t.migrate(base,apply=True)['writes'] is True
    assert set(d.read_policy(base)['roots'])=={'dev'} and marker.read_bytes()==b'preserve'
    assert json.loads((base/'onlyoffice-deployment.pre-gateway-domains.json').read_text())==policy


def test_domain_policy_refuses_second_root(tmp_path):
    oo.private_write(tmp_path,d.POLICY_NAME,{'schema':1,'mode':'hardened','gateway_domain':'debug','primary':'debug','roots':{'debug':str(tmp_path/'d'),'safe':str(tmp_path/'s')},'fingerprint':{'file':'x'}})
    with pytest.raises(RuntimeError,match='INVALID_DEPLOYMENT_LANE_POLICY'):d.read_policy(tmp_path)


def test_missing_source_fails_closed(tmp_path):
    with pytest.raises(RuntimeError,match='GATEWAY_REQUIRED_SOURCE_MISSING'):t.fingerprint(tmp_path)


def test_dedicated_compose_distinct_projects_and_mounts(tmp_path,monkeypatch):
    root=tmp_path/'source';root.mkdir()
    for rel in t.ASSETS:
        p=root/rel;p.parent.mkdir(parents=True,exist_ok=True);p.write_text('onlyoffice.main-computer.localhost debug.main-computer.localhost:8875 safe.main-computer.localhost:8875')
    monkeypatch.setattr(d,'verify_source',lambda *a:None)
    for mode in ('debug','safe'):
        state=tmp_path/mode;state.mkdir();spec=g.domain(mode)
        for n in ('tls-cert-localhost.pem','tls-key-localhost.pem'):(state/n).write_text('fixture')
        oo.prepare_secrets(state);policy={'primary':mode,'gateway_domain':mode}
        config=json.loads(t.dedicated_compose(root,state,policy).read_text());svc=config['services']['docs-https']
        assert svc['ports']==[f'127.0.0.1:{spec.docs_https_port}:443']
        assert all(Path(v['source']).is_relative_to(state) for v in svc['volumes'])
        assert spec.docs_host in (state/'docs-domain/onlyoffice-hardened-nginx.conf').read_text()
        assert oo.docker_env(state,policy)['MAIN_COMPUTER_ONLYOFFICE_CONTAINER_NAME']==spec.container
