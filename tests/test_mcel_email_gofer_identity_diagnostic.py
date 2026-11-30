from tools import mcel_email_gofer_identity_diagnostic as d
from tools.mcel_email_gofer_outgoing_diagnostic import error_categories

def test_mismatch_categorization():
    assert error_categories('the JMAP server does not let this account send as test@atomicmail.ai') == ['IDENTITY']

def test_normal_probe_no_renewal(monkeypatch):
    monkeypatch.setattr(d,'remote',lambda *a,**kw: {'identities':{'count':0}} if kw['identity_only'] else None)
    monkeypatch.setattr(d,'renew_blob_token',lambda *a: (_ for _ in ()).throw(AssertionError('unexpected renewal')))
    assert d.witness({}, {'slot':'a'},'test@atomicmail.ai',authorize_session_probe=True)=={'initial':{'identities':{'count':0}}}

def test_expired_probe_only_renewed_when_authorized(monkeypatch):
    def remote(*a,**kw):
        assert kw['identity_only'] is True
        return {'identities':{'count':1}} if kw.get('token')=='private' else {'error':'SESSION_EXPIRED_OR_INVALID'}
    monkeypatch.setattr(d,'remote',remote);monkeypatch.setattr(d.g,'container_name',lambda r:'test');monkeypatch.setattr(d,'renew_blob_token',lambda *a:'private')
    assert 'renewed' not in d.witness({}, {'slot':'a'},'test@atomicmail.ai')
    assert d.witness({}, {'slot':'a'},'test@atomicmail.ai',authorize_session_probe=True)['renewed']=={'identities':{'count':1}}
