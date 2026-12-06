"""Compatibility with the incumbent credential, isolated to live fixtures."""
import base64
import json
import pytest
from main_computer.gitea_lifecycle import GiteaLifecycle
from main_computer.revision_remote import Gitea, RemoteError, Targets
from main_computer.revision_service.remote_ops import RemoteOperations
from main_computer.revision_service.selected import SelectedRevisions
from main_computer.revision_service import RevisionError
from test_revision_control_revctrl04e import configured, gitea_http, fresh, post


def test_incumbent_credential_is_shared_not_reprovisioned():
    default=GiteaLifecycle.GIT_SERVER_LOCAL_PASSWORD_DEFAULT
    key=GiteaLifecycle.GIT_SERVER_LOCAL_PASSWORD_ENV
    for env in ({},{key:default}):
        with pytest.raises(RemoteError) as exc:Gitea(env).auth()
        assert exc.value.code=='CREDENTIAL_REQUIRED'
        g=Gitea(env,incumbent_fixture=True)
        assert g.credential_source()=='incumbent-local-default'
        assert g.auth()==g.git_auth()
        assert base64.b64decode(g.auth()[6:]).decode()=='local:'+default
        assert g.base=='http://localhost:3000'


def test_explicit_password_and_token_take_precedence():
    key=GiteaLifecycle.GIT_SERVER_LOCAL_PASSWORD_ENV
    env={key:'isolated-explicit-password'}
    g=Gitea(env,incumbent_fixture=True)
    assert g.credential_source()=='configured-password'
    assert base64.b64decode(g.git_auth()[6:]).decode()=='local:'+env[key]
    env['MAIN_COMPUTER_GITEA_TOKEN']='isolated-test-token-12345'
    assert g.credential_source()=='configured-token'
    assert g.auth()=='token '+env['MAIN_COMPUTER_GITEA_TOKEN']
    assert base64.b64decode(g.git_auth()[6:]).decode()=='local:'+env['MAIN_COMPUTER_GITEA_TOKEN']
    env['MAIN_COMPUTER_GITEA_TOKEN']='bad'
    with pytest.raises(RemoteError) as exc:g.auth()
    assert exc.value.code=='INVALID_CREDENTIAL'


@pytest.mark.parametrize('gitea_http',['incumbent'],indirect=True)
def test_fixture_transport_does_not_enable_ordinary_publication(configured,gitea_http):
    s,p,pid=fresh(configured)
    grant=post(s,pid);authority=RemoteOperations(SelectedRevisions(s))
    resolved=authority.target(grant['binding'],write=True,root=p,pid=pid)
    assert authority.transport(resolved).targets.gitea.credential_source()=='incumbent-local-default'
    # The ordinary transport remains strict in the same process. No environment
    # or global credential state is modified by granting the fixture.
    with pytest.raises(RemoteError) as exc:authority.transport().targets.gitea.auth()
    assert exc.value.code=='CREDENTIAL_REQUIRED'
    with pytest.raises(RemoteError):Targets().gitea.git_auth()
    post(s,pid,'/revoke',{'confirm':True})
    with pytest.raises(RevisionError) as exc:authority.target(grant['binding'],write=True,root=p,pid=pid)
    assert exc.value.code=='LIVE_FIXTURE_AUTHORIZATION_EXPIRED'
    assert 'credential' not in json.dumps(grant).lower()


@pytest.mark.parametrize('gitea_http',['incumbent'],indirect=True)
def test_rejected_explicit_credential_does_not_fallback(configured,gitea_http,monkeypatch):
    from main_computer.viewport_routes_revision_service import scope_config,dispatch,ROOT
    from types import SimpleNamespace
    root,_,outside=configured
    monkeypatch.setenv(GiteaLifecycle.GIT_SERVER_LOCAL_PASSWORD_ENV,'incorrect-explicit-password')
    service=scope_config(SimpleNamespace(debug_root=root))
    with pytest.raises(RevisionError) as exc:dispatch(service,'GET',ROOT+'/live-fixture-capabilities','',None)
    assert exc.value.code=='GITEA_AUTHENTICATION_REFUSED'
    assert 'configured-password' in str(exc.value) and 'HTTP 401' in str(exc.value)
    assert 'incorrect-explicit-password' not in str(exc.value)
    assert gitea_http[2]==[('GET','/api/v1/user')]
    assert not list(outside.iterdir())
