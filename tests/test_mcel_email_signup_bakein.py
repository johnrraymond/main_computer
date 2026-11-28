import unittest
from unittest.mock import patch
from tools import mcel_email_signup_bakein as s
from tools import mcel_email_provider_bakein as b


def profile(address):
    return s.profile(address,address,'fixture-password','imap.ethereal.email',993,'smtp.ethereal.email',587,'starttls')

class Fixture:
    def __init__(self):
        self.accounts={}; self.mail=[]; self.calls=[]; self.fail=False; self.capture=False
    def __call__(self,p):
        self.calls.append(p['action'])
        a=p['action']
        if a=='status': return {'senders':self.accounts}
        if a=='enroll':
            id=str(len(self.accounts)+1); self.accounts[id]={'email':p['email']}; return {'account':id}
        if a=='send':
            if self.fail: raise b.Blocked('AMBIGUOUS_WRITE')
            id=next(k for k,v in self.accounts.items() if v['email']==(p['from_email'] if self.capture else p['to']))
            self.mail.append({'account':id,'id':str(len(self.mail)+1),'subject':p['subject'],'sender':p['from_email'],'to':p['to'],'body':p['body'],'message_id':'<test@fixture.test>'})
            return {'state':'submitted_unverified'}
        if a=='list': return {'messages':[m for m in self.mail if m['account']==p['account']]}
        if a=='detail': return next(m for m in self.mail if m['id']==p['id'])
        raise AssertionError(a)

class Tests(unittest.TestCase):
    def report(self): return {'run_id':'fixture','checks':{},'mailboxes':{},'delivery_seconds':{}}
    def provision(self, side, record):
        address=side+'@ethereal.email'; record(side,{'address':address}); return profile(address)
    def test_provisions_before_enroll_and_roundtrip(self):
        f=Fixture(); r=self.report(); events=[]
        def create(side,record): events.append((side,list(f.calls))); return self.provision(side,record)
        s.exercise(f,create,r,lambda:None,30)
        self.assertEqual(events,[('a',[]),('b',[])])
        self.assertEqual(f.calls.count('enroll'),2); self.assertEqual(f.calls.count('send'),2)
        self.assertEqual(r['checks']['receive-a'],'PASS'); self.assertEqual(r['checks']['receive-b'],'PASS')
    def test_capture_is_not_delivery(self):
        f=Fixture(); f.capture=True; r=self.report(); s.exercise(f,self.provision,r,lambda:None,30,True)
        self.assertEqual(f.calls.count('send'),2); self.assertNotIn('receive-a',r['checks']); self.assertNotIn('receive-b',r['checks']); self.assertEqual(r['checks']['capture-a'],'PASS'); self.assertEqual(r['checks']['capture-b'],'PASS')
    def test_provisioned_address_collision_stops_before_enrollment(self):
        f=Fixture(); r=self.report()
        with self.assertRaisesRegex(b.Blocked,'DISTINCT_MAILBOXES_REQUIRED'):
            s.exercise(f,lambda side,rec:self.provision('a',rec),r,lambda:None,30)
        self.assertEqual(f.calls,[])
    def test_uncertain_send_is_never_retried(self):
        f=Fixture(); f.fail=True; r=self.report()
        with self.assertRaisesRegex(b.Blocked,'AMBIGUOUS_WRITE'): s.exercise(f,self.provision,r,lambda:None,30)
        self.assertEqual(f.calls.count('send'),1); self.assertEqual(r['checks']['submit-a'],'ATTEMPTED')
    def test_ethereal_registration_contract(self):
        calls=[]; records=[]
        def http(url,payload,headers):
            calls.append((url,payload)); return {'status':'success','user':'a@ethereal.email','pass':'secret','smtp':{'host':'smtp.ethereal.email','port':587,'secure':False},'imap':{'host':'imap.ethereal.email','port':993,'secure':True}}
        fields=s.ethereal('test','a',lambda *a:records.append(a),http)
        self.assertEqual(len(calls),1); self.assertEqual(calls[0][0],'https://api.nodemailer.com/user'); self.assertEqual(fields['smtp_tls_mode'],'starttls'); self.assertNotIn('secret',repr(records))
    def test_mailslurp_provision_and_scoped_credentials(self):
        id='12345678-1234-1234-1234-123456789abc'; calls=[]; records=[]
        def http(url,payload,headers):
            calls.append((url,payload)); self.assertEqual(headers['x-api-key'],'fixture-key')
            if payload: return {'id':id,'emailAddress':'a@mailslurp.mx','inboxType':'SMTP_INBOX'}
            return {'secureImapServerHost':'mailslurp.click','secureSmtpServerHost':'mailslurp.mx','secureImapServerPort':993,'secureSmtpServerPort':465,'secureImapUsername':'fixture','secureSmtpUsername':'fixture','secureImapPassword':'secret','secureSmtpPassword':'secret'}
        fields=s.mailslurp('test','a',lambda *a:records.append(a),'fixture-key',http)
        self.assertEqual(calls[0][1]['inboxType'],'SMTP_INBOX'); self.assertIn(id,calls[1][0]); self.assertEqual(fields['username'],'fixture'); self.assertNotIn('secret',repr(records))
    def test_mailslurp_separate_credentials_are_preserved(self):
        responses=iter([{'id':'12345678-1234-1234-1234-123456789abc','emailAddress':'a@mailslurp.mx','inboxType':'SMTP_INBOX'},{'secureImapServerHost':'mailslurp.click','secureSmtpServerHost':'mailslurp.mx','secureImapServerPort':993,'secureSmtpServerPort':465,'secureImapUsername':'imap','secureSmtpUsername':'smtp','secureImapPassword':'one','secureSmtpPassword':'two'}]); records=[]
        fields=s.mailslurp('test','a',lambda *a:records.append(a),'fixture-key',lambda *a:next(responses))
        self.assertEqual((fields['username'],fields['password'],fields['smtp_username'],fields['smtp_password']),('imap','one','smtp','two'))
        self.assertEqual(len(records),1)
    def test_consumer_registration_is_not_claimed(self):
        self.assertEqual(s.main(['--service','gmx']),1)
    def test_free_plan_required_before_network(self):
        with patch.dict('os.environ',{'MAILSLURP_API_KEY':'test'}):
            self.assertEqual(s.main(['--service','mailslurp','--authorize-provision','--authorize-enrollment','--authorize-test-mail']),1)
    def test_no_redirect(self): self.assertIsNone(s.NoRedirect().redirect_request(None,None,None,None,None,None))
