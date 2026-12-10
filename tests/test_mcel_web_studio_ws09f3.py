"""Explicit text EOL conversion in production-scoped working restoration."""
import hashlib
import pytest
from test_mcel_web_studio_ws09e1 import production, prepare, execute
from test_mcel_web_studio_ws07 import websites, refuse, ALPHA, BETA
from test_revision_service_revctrl02b1 import setup, git
from test_revision_service_revctrl02b2 import wait


def attrs(a,rule):
    (a/'.gitattributes').write_bytes((ALPHA+' '+rule+'\n').encode())


@pytest.mark.parametrize('eol',['lf','crlf'])
def test_explicit_line_endings(production,eol):
    s,a,b,p,q,body,baseline=production
    attrs(a,'text eol='+eol)
    convert=lambda data:data if eol=='lf' else data.replace(b'\n',b'\r\n')
    (a/ALPHA).write_bytes(convert(b'new website\n'))
    head=git(a,'rev-parse','HEAD');index=(a/'.git/index').read_bytes()
    neighbor=(a/BETA).read_bytes();protected=(a/'old.txt').read_bytes()
    plan=prepare(s,body)
    evidence=plan['evidence'];assert evidence['line_ending_policy']==eol
    assert evidence['target']['sha256']==hashlib.sha256(convert(baseline)).hexdigest()
    assert git(a,'cat-file','blob',evidence['blob_oid'])==baseline
    op=execute(s,plan);result=wait(s,op['id'],timeout=90)
    assert result['state']=='succeeded',result
    assert (a/ALPHA).read_bytes()==convert(baseline)
    assert (a/BETA).read_bytes()==neighbor and (a/'old.txt').read_bytes()==protected
    assert (a/'.git/index').read_bytes()==index and git(a,'rev-parse','HEAD')==head
    assert (a/'.git'/('revision-service-restore-'+op['id'])/'previous').read_bytes()==convert(b'new website\n')


@pytest.mark.parametrize('extra',['filter=external','working-tree-encoding=UTF-16','ident','crlf'])
def test_non_eol_conversion_still_refused(production,extra):
    s,a,b,p,q,body,baseline=production
    attrs(a,'text eol=lf '+extra)
    refuse('UNSUPPORTED_CONTENT_CONVERSION',lambda:prepare(s,body))


def test_dirty_bytes_and_ambiguous_policy_refused(production):
    s,a,b,p,q,body,baseline=production
    attrs(a,'text eol=lf');(a/ALPHA).write_bytes(b'new website\r\n')
    refuse('DIRTY_RESTORE_DESTINATION',lambda:prepare(s,body))
    attrs(a,'text=auto eol=lf');(a/ALPHA).write_bytes(b'new website\n')
    refuse('UNSUPPORTED_CONTENT_CONVERSION',lambda:prepare(s,body))


def test_policy_change_invalidates_approved_plan(production):
    s,a,b,p,q,body,baseline=production
    attrs(a,'text eol=lf');plan=prepare(s,body)
    attrs(a,'text eol=crlf')
    result=wait(s,execute(s,plan)['id'],timeout=90)
    assert result['state']=='failed' and result['code']=='STALE_PLAN',result
    assert (a/ALPHA).read_bytes()==b'new website\n'


def test_windows_seed_history_is_canonical(setup,monkeypatch):
    import test_mcel_web_studio_ws07 as scoped
    original=scoped.seed
    def windows_seed(root):
        original(root)
        for name in (ALPHA,BETA):
            path=root/name
            path.write_bytes(path.read_bytes().replace(b'\r\n',b'\n').replace(b'\n',b'\r\n'))
            assert b'\r\n' in path.read_bytes()
    monkeypatch.setattr(scoped,'seed',windows_seed)
    s,a,b,p,q=scoped.websites.__wrapped__(setup)
    for name in (ALPHA,BETA):
        blob=git(a,'show','HEAD:'+name)
        assert b'\r' not in blob and b'\n' in blob and (a/name).read_bytes()==blob
