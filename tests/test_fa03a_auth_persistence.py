from copy import deepcopy
from contextlib import contextmanager
from pathlib import Path
import time

import pytest

from tools import mcel_auth_persistence_acceptance as p
from tools import release_acceptance as r


def report():
    return dict(schema=p.SCHEMA, scope=p.SCOPE, origin=p.auth.ORIGIN, platform='win32',
                status='PASS', stage='complete', restart_authorized=True, tls_verification=True,
                cleanup=dict(primary=True, witness=True, profiles=True), checks=dict.fromkeys(p.REQUIRED, True),
                processes={when: {k: dict(pid=i+offset, created=float(offset))
                    for i,k in enumerate(p.PROCESSES)} for when,offset in (('before',10),('after',20))})


def test_scoped_report_registered(tmp_path):
    r.write_json(tmp_path/p.REPORT, report())
    found,bad = r.historical(tmp_path)
    assert not bad and 'auth-persistence' in found
    out = r.evaluate_functional(tmp_path, observations=(found, bad))
    assert out['gates']['P0-05']['subgates']['persistence']['status'] == 'PASS'
    assert out['gates']['P0-05']['status'] != 'PASS'
    assert out['subgates_total'] == 36
    found.update({'secure-gateway': {}, 'worker-identity': {}})
    out = r.evaluate_functional(tmp_path, observations=(found, bad))
    assert out['gates']['P0-05']['status'] == 'PASS'


@pytest.mark.parametrize('key', sorted(p.REQUIRED))
def test_no_missing_assertions(key):
    row = report(); row['checks'].pop(key)
    assert not p.valid_report(row)
    row['checks'][key] = False
    assert not p.valid_report(row)


@pytest.mark.parametrize('field,value', [('platform','linux'), ('tls_verification',False),
    ('restart_authorized',False), ('status','RUNNING'), ('scope','isolated'), ('origin','http://localhost'),
    ('cleanup', {'primary':True,'witness':False,'profiles':True})])
def test_no_unsafe_or_partial_report(field,value):
    row = report(); row[field] = value
    assert not p.valid_report(row)


@pytest.mark.parametrize('key', p.PROCESSES)
def test_every_process_must_be_new(key):
    row = report(); row['processes']['after'][key] = row['processes']['before'][key]
    assert not p.valid_report(row)


def test_rejected_evidence_blocks(tmp_path):
    row = report(); row['checks']['revoked-cookie-replay-denied'] = False
    r.write_json(tmp_path/p.REPORT, row)
    found,bad = r.historical(tmp_path)
    assert 'auth-persistence' not in found
    assert any(x['key']=='auth-persistence' for x in bad)
    assert r.evaluate_functional(tmp_path,observations=(found,bad))['gates']['P0-05']['subgates']['persistence']['status']=='BLOCKED'


def example_cookie(value='disposable-test-cookie'):
    return dict(name=p.auth.COOKIE, value=value, secure=True, httpOnly=True, sameSite='Strict',
        path='/', domain='dev.main-computer.localhost', expires=time.time()+3600)


class Context:
    def __init__(self, c=None): self.c = c; self.added=[]
    def cookies(self, urls): return [self.c] if self.c else []
    def clear_cookies(self): self.c=None
    def add_cookies(self, cookies): self.c=cookies[0]; self.added.append(self.c)


def test_same_session_never_imports_or_reauthenticates(monkeypatch):
    original=example_cookie(); ctx=Context(original.copy())
    observed=[]
    monkeypatch.setattr(p,'observe',lambda c,**kw: observed.append(kw))
    p.same_session(ctx, original)
    assert observed==[{'authenticated':True}] and not ctx.added
    ctx.c=example_cookie('replacement')
    with pytest.raises(p.auth.SmokeFailure,match='SESSION_COOKIE_CHANGED'): p.same_session(ctx, original)
    assert not ctx.added


@pytest.mark.parametrize('field,value',[('secure',False),('httpOnly',False),('sameSite','Lax'),('expires',-1),('domain','.dev.main-computer.localhost')])
def test_refuse_unsafe_cookie(field,value):
    c=example_cookie(); c[field]=value
    with pytest.raises(p.auth.SmokeFailure): p.cookie(Context(c))


def test_revocation_replays_original_cookie_and_clears(monkeypatch):
    c=example_cookie(); ctx=Context(c)
    def logout(ctx): assert ctx.c==c; ctx.clear_cookies(); return True
    def observe(ctx,*,authenticated): assert not authenticated and ctx.c==c
    monkeypatch.setattr(p.auth,'revoke_context',logout)
    monkeypatch.setattr(p,'observe',observe)
    p.revoke_and_replay(ctx,c)
    assert ctx.added==[c,c] and ctx.c is None
    def erroneously_admitted(*a,**kw): raise p.auth.SmokeFailure('REVOKED_OR_ANONYMOUS_API_ADMITTED')
    monkeypatch.setattr(p,'observe',erroneously_admitted)
    with pytest.raises(p.auth.SmokeFailure): p.revoke_and_replay(ctx,c)
    assert ctx.c is None


def test_restart_requires_old_process_death(monkeypatch):
    from tools import mcel_terminal_lifecycle_smoke as life
    row=report(); before=row['processes']['before']; after=row['processes']['after']
    old=dict.fromkeys(p.PROCESSES,object())
    ticks=iter([0,0,2])
    monkeypatch.setattr(p.time,'monotonic',lambda: next(ticks))
    monkeypatch.setattr(p.time,'sleep',lambda _:None)
    monkeypatch.setattr(life,'alive',lambda _:True)
    monkeypatch.setattr(p,'processes',lambda _:pytest.fail('must not accept replacement while old process alive'))
    with pytest.raises(p.auth.SmokeFailure,match='FULL_MC_PROCESS_REPLACEMENT_UNVERIFIED'):
        p.verify_restart(Path('.'),old,before,1)
    ticks=iter([0,0]); monkeypatch.setattr(life,'alive',lambda _:False)
    monkeypatch.setattr(p,'processes',lambda _:({},after))
    assert p.verify_restart(Path('.'),old,before,1)==after


@pytest.mark.parametrize('layout,reason', [
    ('direct', None), ('venv-launcher', None), ('unrelated', 'GATEWAY_OWNERSHIP_UNVERIFIED'),
    ('wrong-supervisor', 'GATEWAY_OWNERSHIP_UNVERIFIED'),
    ('auth-above-supervisor', 'GATEWAY_OWNERSHIP_UNVERIFIED'),
    ('dead-launcher', 'GATEWAY_OWNERSHIP_UNVERIFIED'),
    ('wrong-root', 'GATEWAY_OWNERSHIP_UNVERIFIED'),
    ('wrong-service', 'GATEWAY_OWNERSHIP_UNVERIFIED'),
    ('wrong-command', 'GATEWAY_COMMAND_UNVERIFIED'),
    ('wrong-listener', 'GATEWAY_LISTENER_UNVERIFIED'),
])
def test_gateway_ownership_uses_verified_ancestry(tmp_path, monkeypatch, layout, reason):
    from types import SimpleNamespace as NS
    import psutil
    from tools import mcel_terminal_lifecycle_smoke as life
    from main_computer.auth_bootstrap_service import PID_NAME
    from main_computer.auth_hostnames import APP_PORTS

    root = tmp_path.resolve()
    supervisor = NS(pid=17416, running=True, environ=lambda: {
        'MAIN_COMPUTER_HARDENED_CANDIDATE': '1',
        'MAIN_COMPUTER_INSTALLATION_MODE': 'dev',
        'MAIN_COMPUTER_CONTROL_PORT': str(APP_PORTS['dev']),
    })
    launcher = NS(pid=42696, running=layout != 'dead-launcher')
    parents = [launcher, supervisor, NS(pid=14616)]
    if layout == 'direct':
        parents = parents[1:]
    elif layout == 'unrelated':
        parents = parents[1:]
    elif layout == 'wrong-supervisor':
        parents = [launcher, NS(pid=14616)]
    elif layout == 'auth-above-supervisor':
        parents = [supervisor, launcher]
    gateway = NS(pid=launcher.pid if layout == 'direct' else 50744, running=True,
        parents=lambda: parents,
        cmdline=lambda: ['python', '-m', 'wrong.module' if layout == 'wrong-command' else
            'main_computer.auth_bootstrap_service', 'run', '--root', str(root)],
        net_connections=lambda **kw: [NS(status=psutil.CONN_LISTEN,
            laddr=NS(port=8876 if layout == 'wrong-listener' else 8875, ip='127.0.0.1'))])
    app, viewport = NS(pid=100), NS(pid=101)
    monkeypatch.setattr(life.Lifecycle, 'owned_viewport', lambda self: (supervisor, app, viewport))
    monkeypatch.setattr(life, 'read', lambda path: {
        'service': 'wrong.service' if layout == 'wrong-service' else 'main_computer.auth_bootstrap_service',
        'root': str(root.parent if layout == 'wrong-root' else root), 'pid': gateway.pid,
    } if path.name == PID_NAME else {'children': {'auth': {'pid': launcher.pid}}})
    monkeypatch.setattr(life, 'alive', lambda proc: proc.running)
    monkeypatch.setattr(life, 'identity', lambda proc: {'pid': proc.pid, 'created': 1.0})
    monkeypatch.setattr(psutil, 'Process', lambda pid: {launcher.pid: launcher, gateway.pid: gateway}[pid])
    if reason:
        with pytest.raises(p.auth.SmokeFailure, match=reason):
            p.processes(root)
    else:
        processes, evidence = p.processes(root)
        assert processes['gateway'] is gateway
        assert evidence['gateway']['pid'] == gateway.pid
