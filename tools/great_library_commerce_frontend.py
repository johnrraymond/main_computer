"""GLR06E disposable settlement funding and browser purchase witness.
No production payment rail, browser debit endpoint, or direct CultureCoin mint.
"""
from pathlib import Path
import json
import secrets
import tempfile
import uuid
from tools.great_library_runtime_publication import Client, need
from tools.great_library_hub_witness import HubWitness
from tools.great_library_runtime_commerce import POLICY, purchase_message
from main_computer.multisession_key_signing import private_key_to_address, sign_personal_message


class CommerceFixture:
    def __init__(self, repo):
        self.key=secrets.randbelow(2**255-1)+1
        self.buyer=private_key_to_address(self.key).lower()
        self.treasury=private_key_to_address(secrets.randbelow(2**255-1)+1).lower()
        self.temp=tempfile.TemporaryDirectory(prefix='mc-glr06e-')
        try: self.hub=HubWitness(repo,Path(self.temp.name)/'hub.json',self.treasury)
        except Exception: self.temp.cleanup(); raise

    def configure(self, stack):
        self.stack=stack
        config=json.loads(stack.override.read_text())
        config['services']['great-library']['environment'].update(self.hub.env())
        stack.override.write_text(json.dumps(config),encoding='utf-8')

    def sql(self, statement):
        return self.stack.text('exec','-T','database','psql','-X','-qAt','-U','great_library','-d','great_library','-v','ON_ERROR_STOP=1','-c',statement)

    def fund(self, backend, scope, manifest):
        self.client=Client(backend); self.scope=scope
        need(scope['network_scope']=='disposable-test' and manifest['schema_version']==5,'Disposable schema 5 required')
        c=self.client
        status=c.call('GET','/culturecoin/status')
        need(status['production_enabled'] is False and status['mode']=='locked','Expected locked production policy')
        self.stack.text('exec','-T','great-library','python','-m','library.fence','initialize-disposable')
        self.sql('UPDATE cc_ledger_control SET fixture_enabled=true WHERE singleton')
        status=c.call('GET','/culturecoin/status')
        need(status['production_enabled'] is False and status['fixture_exchange_enabled'] and status['fixture_purchases_enabled'],'Fixture commerce unavailable')
        ch=c.call('POST','/auth/challenge',{'wallet_address':self.buyer})
        token=c.call('POST','/auth/verify',{'challenge_id':ch['challenge_id'],'signature':sign_personal_message(ch['message'],self.key)})['access_token']
        try:
            self.hub.seed(self.buyer,'1')
            qid=str(uuid.uuid4())
            q=c.call('POST','/culturecoin/exchange-quotes',{'quote_id':qid,'energy_credit_wei':'100'},token=token)
            intent=q['intent']
            from main_computer.org_credit_transfer import canonical_transfer_intent
            need(q['policy_id']==POLICY and q['amount_atomic']=='100' and q['message']==canonical_transfer_intent(intent) and intent['wallet_address']==self.buyer and intent['recipient_wallet_address']==self.treasury and intent['credit_wei']=='100' and intent['cluster_id']==self.hub.cluster and intent['chain_id']==self.hub.chain and intent['transfer_id']==scope['deployment_id']+':'+qid,'Unexpected exchange terms')
            sig=sign_personal_message(q['message'],self.key)
            c.call('POST','/culturecoin/exchange-quotes/'+qid+'/claim',{'signature':sig},token=token,expect=409)
            receipt=self.hub.transfer(intent,sig)
            need(receipt['status']=='confirmed','Fixture settlement not confirmed')
            issued=c.call('POST','/culturecoin/exchange-quotes/'+qid+'/claim',{'signature':sig},token=token)
            need(issued['amount_atomic']=='100' and issued['receipt_id']==receipt['receipt_id'],'Issuance mismatch')
            need(c.call('GET','/culturecoin/balance',token=token)['balance_atomic']=='100','Buyer balance mismatch')
            need(self.hub.available(self.buyer)==10**18-100 and self.hub.available(self.treasury)==100,'Energy credit settlement mismatch')
        finally: c.call('POST','/auth/logout',token=token)

    def browser_purchase(self,a,p,public,edition,revision,expect):
        a.get_by_label('Atomic CC price',exact=True).fill('60')
        a.get_by_role('button',name='Sign offering 2',exact=True).click()
        expect(a.get_by_role('status')).to_have_text('Offering saved')
        offer=self.client.call('GET','/editions/'+edition+'/offering')
        need(offer['amount_atomic']=='60','Unexpected price')
        # Inject a test-only wallet provider; never expose a private key to the DOM.
        def provider(source, request):
            need(source['page']==p and source['frame']==p.main_frame and p.url.startswith(public+'/books/'),'Unexpected fixture signer origin')
            if request['method']=='eth_requestAccounts': return [self.buyer]
            need(request['method']=='personal_sign' and len(request['params'])==2 and request['params'][1]==self.buyer,'Unexpected signing method')
            msg=bytes.fromhex(request['params'][0][2:]).decode('utf-8'); terms=json.loads(msg)
            need(all(terms.get(k)==v for k,v in self.scope.items()),'Signer scope mismatch')
            if terms.get('schema')=='mcwp.great-library.auth.v1':
                need(terms.get('wallet_address')==self.buyer and terms.get('purpose')=='authenticate-great-library','Authentication mismatch')
            else:
                need(msg==purchase_message(self.scope,offer,self.buyer,str(uuid.UUID(terms['operation_id']))),'Purchase terms mismatch')
            return sign_personal_message(msg,self.key)
        p.expose_binding('__glrFixtureWallet',provider)
        p.evaluate('window.ethereum = {request: request => window.__glrFixtureWallet(request)}')
        def button(name): return p.get_by_role('button',name=name,exact=True)
        button('Connect test buyer wallet').click()
        expect(p.get_by_test_id('buyer-balance')).to_have_text('100')
        expect(button('Read purchased content')).to_have_count(0)
        button('Sign and purchase edition').click()
        expect(p.get_by_test_id('buyer-entitlement')).to_have_text('Edition purchased')
        expect(p.get_by_test_id('buyer-balance')).to_have_text('40')
        button('Read purchased content').click()
        expect(p.get_by_test_id('purchased-reader')).to_have_text(revision)
        with p.expect_download() as download: button('Download purchased content').click()
        need(Path(download.value.path()).read_bytes()==revision.encode(),'Purchased download differs')
        button('Sign out buyer').click()
        expect(button('Connect test buyer wallet')).to_be_visible()
        expect(p.get_by_test_id('purchased-reader')).to_have_count(0)
        self.client.call('GET','/editions/'+edition+'/assets/content',expect=403)
        need(self.sql('SELECT supply FROM cc_supply')=='100','Supply mismatch')
        need(self.sql('SELECT count(*) FROM cc_purchases')=='1','Unexpected purchase count')
        # UUID and wallet address come from the validated authoritative offer.
        seller=offer['seller']; need(seller.startswith('0x') and len(seller)==42 and all(ch in '0123456789abcdef' for ch in seller[2:]),'Invalid seller')
        need(self.sql("SELECT balance FROM cc_balances WHERE wallet='"+seller+"'")=='60','Author settlement mismatch')
        return {'exchange_atomic':'100','purchase_atomic':'60','buyer_balance_atomic':'40','author_balance_atomic':'60','content_denied_anonymously':True,'download_verified':True}

    def close(self):
        try: self.hub.close()
        finally: self.temp.cleanup()
