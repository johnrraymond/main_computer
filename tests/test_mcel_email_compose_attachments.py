import base64
from email.parser import BytesParser
from email.policy import default
import json
import pytest
from main_computer import gofer_service as g


def row(name='sample.bin',raw=b'\x00\xff',kind='application/octet-stream'):
    return {'name':name,'content_type':kind,'data':base64.b64encode(raw).decode()}


@pytest.mark.parametrize('rows',[[row('../x')],[row('x\r\n')],[row('x"')],[row(raw=b'')],[row(raw=b'x'*1_000_001)],[row(kind='text/plain\r\n')],[{'name':'a','content_type':'text/plain','data':'@@'}],[row()]*9,None])
def test_refuse_invalid(rows):
    with pytest.raises(ValueError):g.compose_attachments({'attachments':rows})


def test_stage_exact_bytes_and_repeated_fields():
    inputs=[row('first.bin'),row('second.txt',b'hello','text/plain')]
    class Client:
        count=0
        def call(self,path,method,multipart):
            assert path=='/compose/attachments' and method=='POST'
            body,ctype=multipart
            part=list(BytesParser(policy=default).parsebytes(('Content-Type: '+ctype+'\r\n\r\n').encode()+body).iter_parts())[0]
            expected=inputs[self.count];self.count+=1
            assert part.get_param('name',header='content-disposition')=='attachment'
            assert part.get_filename()==expected['name']
            assert part.get_payload(decode=True)==base64.b64decode(expected['data'])
            return 200,{},json.dumps({'id':'id'+str(self.count),'filename':part.get_filename(),'content_type':part.get_content_type(),'size':len(part.get_payload(decode=True))}).encode()
    assert g.stage_compose_attachments(Client(),g.compose_attachments({'attachments':inputs}))=={'attachment_id':['id1','id2'],'attachment_filename':['first.bin','second.txt'],'attachment_content_type':['application/octet-stream','text/plain'],'attachment_size':['2','5']}


def test_stage_refuses_unbound_result():
    class Client:
        def call(self,*a,**k):return 200,{},b'{"id":"id1","filename":"wrong","content_type":"application/octet-stream","size":2}'
    with pytest.raises(g.GoferError,match='GOFER_ATTACHMENT_STAGE_REFUSED'):g.stage_compose_attachments(Client(),g.compose_attachments({'attachments':[row()]}))


def test_send_stages_before_queue_and_refuses_partial_upload(monkeypatch,tmp_path):
    calls=[]
    class Client:
        def sending_accounts(self):return {'a':{'email':'a@example.test','default_identity':False}}
        def page(self,p):calls.append(('page',p))
        def post(self,p,fields):calls.append(('post',p,fields));return 200,{},b''
    client=Client()
    monkeypatch.setattr(g,'state',lambda _: (None,{}))
    monkeypatch.setattr(g,'inspect',lambda *a,**k:None)
    monkeypatch.setattr(g,'authenticated',lambda *a,**k:client)
    payload={'action':'send','account_id':'a','from_email':'a@example.test','to':'b@example.test','subject':'s','body':'b','attachments':[row()]}
    def fail(*args):raise g.GoferError('GOFER_ATTACHMENT_STAGE_REFUSED')
    monkeypatch.setattr(g,'stage_compose_attachments',fail)
    with pytest.raises(g.GoferError,match='GOFER_ATTACHMENT_STAGE_REFUSED'):g.operation(tmp_path,payload,local_only=True)
    assert calls==[('page','/')]
    with pytest.raises(g.GoferError,match='EMAIL_ATTACHMENT_REQUIRES_GOFER_LOCAL_STORE'):g.operation(tmp_path,payload)
    assert calls==[('page','/')]
    monkeypatch.setattr(g,'stage_compose_attachments',lambda c,rows:{'attachment_id':['one']})
    assert g.operation(tmp_path,payload,local_only=True)['state']=='submitted_unverified'
    assert calls[-1][0:2]==('post','/compose') and calls[-1][2]['attachment_id']==['one']
