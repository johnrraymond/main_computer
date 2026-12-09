import json
import uuid
import time
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from pathlib import Path
import pytest
from tools.great_library_runtime_commerce import offer_message,purchase_message,canonical,POLICY
from tools.great_library_hub_witness import HubWitness,STATUS_PATH


def test_canonical_financial_signing():
    scope={'runtime_id':'great-library','deployment_id':str(uuid.uuid4()),'network_scope':'disposable-test'}
    seller,buyer='0x'+'1'*40,'0x'+'2'*40
    eid,oid,op=[str(uuid.uuid4()) for _ in range(3)]
    offer={'edition_id':eid,'offer_id':oid,'seller':seller,'amount_atomic':'9007199254740993'}
    assert json.loads(offer_message(scope,eid,oid,seller,offer['amount_atomic']))=={'schema':'mcwp.great-library.cc-offer.v1',**scope,'policy_id':POLICY,'currency':'CC',**offer}
    assert json.loads(purchase_message(scope,offer,buyer,op))=={'schema':'mcwp.great-library.cc-purchase.v1',**scope,'policy_id':POLICY,'currency':'CC','buyer':buyer,'operation_id':op,**offer}


def test_real_hub_ledger_status_witness(tmp_path):
    from main_computer.multisession_key_signing import private_key_to_address,sign_personal_message
    from main_computer.org_credit_transfer import canonical_transfer_intent
    key=1; payer=private_key_to_address(key); treasury=private_key_to_address(2)
    # Locate MC topology in the actual checkout, not the runtime repository.
    import main_computer
    root=Path(main_computer.__file__).resolve().parents[1]
    hub=HubWitness(root,tmp_path/'hub.json',treasury)
    try:
        hub.seed(payer,'1'); assert hub.available(payer)==10**18
        intent={'schema':'main-computer.org-credit-transfer.v1','transfer_id':str(uuid.uuid4()),'cluster_id':hub.cluster,'chain_id':hub.chain,'wallet_address':payer,'recipient_wallet_address':treasury,'credit_wei':'123','expires_at':int(time.time())+300}
        signature=sign_personal_message(canonical_transfer_intent(intent),key)
        def request(path=STATUS_PATH,token=None,body=None):
            req=Request('http://127.0.0.1:'+str(hub.server.server_port)+path,data=json.dumps(body or {'intent':intent,'signature':signature}).encode(),headers={'Content-Type':'application/json','Authorization':'Bearer '+(hub.token if token is None else token)})
            with urlopen(req,timeout=5) as response: return json.load(response)
        assert request()['status']=='not_found'
        for path,token,code in [(STATUS_PATH,'bad',403),('/api/hub/v1/credits/org-transfers',None,403)]:
            with pytest.raises(HTTPError) as e: request(path,token)
            assert e.value.code==code
        with pytest.raises(HTTPError) as e: request(body={'intent':intent,'signature':signature,'receipt':{'status':'confirmed'}})
        assert e.value.code==400
        receipt=hub.transfer(intent,signature)
        assert request()==receipt==hub.transfer(intent,signature)
        assert hub.available(payer)==10**18-123 and hub.available(treasury)==123
        assert hub.store.path.is_file()
        hub.unavailable=True
        with pytest.raises(HTTPError) as e: request()
        assert e.value.code==503
    finally: hub.close()
