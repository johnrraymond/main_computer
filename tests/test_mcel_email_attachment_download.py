"""Native browser download and existing-run acceptance (no live send)."""
from contextlib import contextmanager
from pathlib import Path
import json
import pytest
from test_mcel_email_native import browser, page, wait_view
from main_computer.mcel_email_application import render_email_page
from tools import mcel_email_gofer_functional as f

TAG='a'*24
PAIR=[('alpha','alpha@example.test',{}),('beta','beta@example.test',{})]


def test_native_download(page, monkeypatch, tmp_path):
    import base64
    fixtures=f.attachment_fixtures(TAG)
    files=[{'index':i,'name':name,'data':base64.b64encode(raw).decode()} for i,(name,_,raw) in enumerate(fixtures)]
    page.evaluate('''files=>{window.testMail.senders={beta:{email:'beta@example.test',default_identity:''}};const prev=window.fetch;window.fetch=async(url,options)=>{const e=JSON.parse(options.body),q=e.request||e;if(q.action==='attachment'){const file=files[q.index];window.testMail.downloads=(window.testMail.downloads||[]).concat(q.index);return {ok:true,json:async()=>({ok:true,job:'attachment',done:true,pending:[],errors:{},result:{ok:true,name:file.name,data:file.data}})};}const response=await prev(url,options);if(q.action==='detail'){const body=await response.json();body.result.files=files.map(({index,name})=>({index,name}));return {ok:true,json:async()=>body};}return response;}}''',files)
    page.set_content(render_email_page());wait_view(page,'mail')
    page.locator('[data-select-key="1"]').click();wait_view(page,'reader')
    # The renderer applies its shorter presentation label; the original test
    # searched for the authored phrase and timed out before any download.
    assert page.get_by_role('button',name='Download',exact=True).count()==1
    assert page.get_by_role('button',name='Download selected attachment',exact=True).count()==0
    ui=f.NativeUI.__new__(f.NativeUI)
    ui.page=page;ui.frame=page.main_frame;ui.confirm=False
    monkeypatch.setattr(ui,'find',lambda *args:{'id':'1'})
    @contextmanager
    def native(*args):yield ui
    monkeypatch.setattr(f,'native',native)
    report=f.Results(tmp_path,'attachments')
    f.verify_native_download(report,None,PAIR,'1',TAG,fixtures,30)
    assert report.data['checks']['native-ui-attachment-download-integrity']['status']=='PASS'
    assert page.evaluate('window.testMail.downloads')==[0,1]


def saved_run(root):
    path=root/'runtime'/'reports'/'mcel_email_gofer_functional'/TAG/'report.json'
    path.parent.mkdir(parents=True,exist_ok=True)
    data={'schema':'mcel.email.gofer-functional.v1','suite':'attachments','run_id':TAG,'mutations':{'attachments':'UI_ACKNOWLEDGED'},'checks':{k:{'status':'PASS'} for k in ('native-ui-attachment-submission','attachment-automatic-receive','attachment-local-sent-copy','attachment-mime-byte-integrity')},'manual_sync':False,'manual_prefetch':False,'manual_provider_renewal':False,'attachment_fixtures':f.attachment_manifest(f.attachment_fixtures(TAG))}
    path.write_text(json.dumps(data));return path,data


@pytest.mark.parametrize('fault',['mutation','check','hash','manual'])
def test_retest_refuses_unverified_source(tmp_path,fault):
    path,data=saved_run(tmp_path)
    if fault=='mutation':data['mutations']={}
    if fault=='check':data['checks']['attachment-mime-byte-integrity']['status']='FAIL'
    if fault=='hash':data['attachment_fixtures'][0]['sha256']='0'*64
    if fault=='manual':data['manual_sync']=True
    path.write_text(json.dumps(data))
    with pytest.raises(f.Blocked):f.prior_attachment_run(tmp_path,TAG)


def test_retest_uses_existing_originals_only(tmp_path,monkeypatch):
    from email.message import EmailMessage
    path,data=saved_run(tmp_path);original=path.read_bytes()
    fixtures=f.attachment_fixtures(TAG);msg=EmailMessage();msg.set_content('test')
    for name,kind,raw in fixtures:
        main,sub=kind.split('/');msg.add_attachment(raw,maintype=main,subtype=sub,filename=name)
    class Client:
        def message(self,key,*,local_only):
            assert local_only is True and key in ('sent','inbox');return msg
    def observe(client,account,folder,sender,recipient,subject,body,query):
        assert query==TAG and subject=='MCEL attachment '+TAG
        return {'match':(folder,'mid')}
    monkeypatch.setattr(f,'local_observation',observe)
    def verify(report,browser,pair,received,tag,fixtures,timeout):
        assert received=='inbox' and tag==TAG
    monkeypatch.setattr(f,'verify_native_download',verify)
    report=f.Results(tmp_path,'attachments')
    f.retest_attachment_download(report,None,Client(),PAIR,tmp_path,TAG,30)
    assert report.data['mutations']=={} and report.data['source_attachment_run']==TAG
    assert path.read_bytes()==original


def test_retest_cli_no_send_authority(monkeypatch):
    monkeypatch.setattr(f,'run',lambda args:0 if not args.authorize_test_mail else 1)
    assert f.main(['--suite','attachments','--retest-attachment-download',TAG])==0
    with pytest.raises(SystemExit):f.main(['--suite','attachments','--retest-attachment-download',TAG,'--authorize-test-mail'])
