import copy
import hashlib
import json
from types import SimpleNamespace
import pytest
from tools import mcel_email_cm05a_acceptance as a


@pytest.fixture
def chain(tmp_path):
    fixture='1'*24; first='2'*24; second='3'*24; cm05='4'*24; digest='a'*64
    args=SimpleNamespace(fixture=fixture,resume=second,cm05_report=cm05)
    cm={'run_id':cm05,'sha256':digest,'mailbox_operation_status':'PASS'}
    source={'schema':'mcel.email.cm05a-acceptance.v1','run_id':first,'fixture':fixture,'status':'INCOMPLETE','checks':{k:{'status':'PASS'} for k in a.EXTERNAL_RESUME_CHECKS},'mutations':{'seed':'BACKEND_ACKNOWLEDGED'},'inherited_evidence':{'cm05':cm}}
    source['checks'].update({'CM05A-local-replace':{'status':'FAIL','error':'EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN'},'CM05A-cleanup':{'status':'BLOCKED','error':'CM05A_CREDENTIAL_RECOVERY_REQUIRED_RETAINED'}})
    path=tmp_path/'runtime'/'reports'/'mcel_email_cm05a_acceptance'/first/'report.json';path.parent.mkdir(parents=True)
    raw=json.dumps(source).encode();path.write_bytes(raw)
    link={'run_id':first,'sha256':hashlib.sha256(raw).hexdigest(),'checks':list(a.EXTERNAL_RESUME_CHECKS)}
    prior={'schema':'mcel.email.cm05a-acceptance.v1','run_id':second,'fixture':fixture,'status':'INCOMPLETE','checks':{k:{'status':'PASS'} for k in a.MANAGED_RESUME_CHECKS},'mutations':{'after-local':'BACKEND_ACKNOWLEDGED','after-local-inbound':'BACKEND_ACKNOWLEDGED'},'manual_sync':False,'manual_prefetch':False,'resumed_from':first,'inherited_evidence':{'cm05':cm,'interrupted_cm05a':link}}
    prior['checks'].update({'CM05A-managed-recover':{'status':'FAIL','error':'EMAIL_CM05A_LOCAL_UPDATE_UNCERTAIN_WRITE_ACK'},'CM05A-cleanup':{'status':'BLOCKED','error':'CM05A_CREDENTIAL_RECOVERY_REQUIRED_RETAINED'}})
    return tmp_path,args,prior,digest,path,first,link


def test_managed_resume_reconciles_both_reports(chain):
    root,args,prior,digest,path,first,link=chain
    assert a.managed_resume_evidence(root,args,prior,digest)==(first,first,link)


@pytest.mark.parametrize('change',[
    lambda p:p['checks']['CM05A-local-outgoing'].update(status='FAIL'),
    lambda p:p['checks']['CM05A-managed-interruption'].update(status='FAIL'),
    lambda p:p['checks']['CM05A-managed-recover'].update(error='UNRELATED'),
    lambda p:p['mutations'].update(seed='BACKEND_ACKNOWLEDGED'),
    lambda p:p.update(manual_sync=True),
    lambda p:p.update(resumed_from='9'*24),
    lambda p:p['inherited_evidence']['cm05'].update(sha256='b'*64),
    lambda p:p['inherited_evidence']['interrupted_cm05a'].update(sha256='b'*64),
])
def test_managed_resume_refuses_ambiguous_evidence(chain,change):
    root,args,prior,digest,path,first,link=chain
    change(prior)
    with pytest.raises(Exception,match='CM05A_'):
        a.managed_resume_evidence(root,args,prior,digest)


def test_managed_resume_refuses_modified_original_report(chain):
    root,args,prior,digest,path,first,link=chain
    path.write_bytes(path.read_bytes()+b' ')
    with pytest.raises(Exception,match='CM05A_MANAGED_RESUME_CHAIN_INVALID'):
        a.managed_resume_evidence(root,args,prior,digest)
