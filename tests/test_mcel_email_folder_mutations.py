"""Native folder mutation contracts and refusal safety."""
import json
import pytest
from main_computer import gofer_service as g
from main_computer.mcel_email_application import render_email_page
from test_mcel_email_native import browser, page, wait_view


def payload(**overrides):
    return dict({'id':'17','account':'alpha','source':'inbox','kind':'move','target':'spam'},**overrides)


class Client:
    def __init__(self):
        self.rows={'alpha-inbox':['17'],'alpha-junk':[],'alpha-trash':[], 'alpha-custom':[]}
        self.role_rows=[('alpha','inbox','alpha-inbox'),('alpha','junk','alpha-junk'),('alpha','trash','alpha-trash'),('alpha','','alpha-custom'),('beta','inbox','beta-inbox'),('beta','trash','beta-trash'),('','trash','trash')]
        self.writes=[];self.truncated=False;self.bad_account=False;self.refuse=False
    def sending_accounts(self):return {'alpha':{},'beta':{}}
    def ungroup(self):pass
    def page(self,path):assert path=='/'
    def call(self,path,method='GET',**kwargs):
        if method=='GET':
            assert path=='/'
            return 200,{},''.join(f'<a data-mail-drop-account="{a}" data-folder-role="{r}" data-mail-drop-folder="{f}"></a>' for a,r,f in self.role_rows).encode()
        self.writes.append((path,method,kwargs));return (503 if self.refuse else 200),{},b'{}'
    def obj(self,path):
        f=path.split('/')[-2]; ids=self.rows[f];return {'ids':[{'id':i,'account':'beta' if self.bad_account else 'alpha'} for i in ids],'total':len(ids),'truncated':self.truncated}


def test_move_is_single_account_single_message():
    c=Client();assert g.folder_mutation(c,payload())['state']=='requested'
    assert c.writes==[('/api/messages/move','POST',{'json_data':{'targets':[{'id':'17','thread':False}],'folder_id':'alpha-junk','source_folder_id':'alpha-inbox'}})]


def test_trash_and_restore_never_call_delete():
    c=Client();g.folder_mutation(c,payload(kind='trash',target=''))
    assert c.writes[-1][2]['json_data']['folder_id']=='alpha-trash'
    c.rows['alpha-inbox']=[];c.rows['alpha-trash']=['17']
    g.folder_mutation(c,payload(kind='restore',source='trash',target=''))
    assert c.writes[-1][2]['json_data']['folder_id']=='alpha-inbox'
    assert all(w[1]=='POST' for w in c.writes)


def test_permanent_only_from_trash_with_explicit_confirmation():
    c=Client();c.rows['alpha-inbox']=[];c.rows['alpha-trash']=['17']
    g.folder_mutation(c,payload(kind='permanent-delete',source='trash',target='',confirmation='DELETE'))
    assert c.writes==[('/api/messages/17?folder_id=alpha-trash&permanent=1','DELETE',{})]


@pytest.mark.parametrize('overrides',[{'account':''},{'source':'all'},{'source':'starred'},{'kind':'trash','source':'trash','target':''},{'kind':'restore','source':'inbox','target':''},{'kind':'permanent-delete','source':'inbox','confirmation':'DELETE','target':''},{'kind':'permanent-delete','source':'trash','confirmation':'delete','target':''},{'target':'trash'},{'target':'inbox'},{'account':'unknown'},{'id':'18'}])
def test_bad_scope_or_confirmation_never_writes(overrides):
    c=Client()
    with pytest.raises((g.GoferError,ValueError)):g.folder_mutation(c,payload(**overrides))
    assert not c.writes


@pytest.mark.parametrize('condition',['truncated','bad_account','missing_role','duplicate_role','multiple_folders'])
def test_unverified_membership_refused(condition):
    c=Client();p=payload()
    if condition=='missing_role':c.role_rows=[x for x in c.role_rows if x[1]!='junk']
    elif condition=='duplicate_role':c.role_rows.append(('alpha','inbox','alpha-other'))
    elif condition=='multiple_folders':
        c.rows['alpha-inbox']=[];c.rows['alpha-trash']=['17'];c.rows['alpha-custom']=['17'];p=payload(kind='permanent-delete',source='trash',confirmation='DELETE',target='')
    else:setattr(c,condition,True)
    with pytest.raises(g.GoferError):g.folder_mutation(c,p)
    assert not c.writes


def test_refused_native_write_not_retried():
    c=Client();c.refuse=True
    with pytest.raises(g.GoferError,match='GOFER_FOLDER_MUTATION_REFUSED'):g.folder_mutation(c,payload())
    assert len(c.writes)==1


def test_folder_suite_requires_separate_authorizations(monkeypatch):
    from tools import mcel_email_gofer_functional as f
    monkeypatch.setattr(f,'run',lambda args:args.suite)
    args=['--suite','folders','--authorize-test-mail','--authorize-test-folder-mutations','--authorize-test-permanent-delete','--authorize-cli-restart','--authorize-gofer-restart']
    assert f.main(args)=='folders'
    for flag in args[2:]:
        with pytest.raises(SystemExit):f.main([a for a in args if a!=flag])


def setup(page,multi=False):
    page.evaluate('''multi=>{const x=window.testMail;x.senders={alpha:{email:'alpha@example.test',default_identity:''}};if(multi)x.senders.beta={email:'beta@example.test',default_identity:''};x.location='inbox';x.mutations=[];
       const original=window.fetch;window.fetch=async(url,options)=>{const e=JSON.parse(options.body),q=e.action==='read-start'?e.request:e;
       if(q.action==='folder-mutation'){x.mutations.push(q);if(q.source!==x.location)return {ok:false,json:async()=>({ok:false,error:'GOFER_FOLDER_SOURCE_MEMBERSHIP_MISSING'})};x.location=q.kind==='trash'?'trash':q.kind==='restore'?'inbox':q.kind==='permanent-delete'?'deleted':q.target;return {ok:true,json:async()=>({ok:true,state:'requested'})};}
       if(q.action==='list'&&(q.folder!==x.location||q.account==='beta'))return {ok:true,json:async()=>({ok:true,job:'fixture',done:true,pending:[],errors:{},result:{ok:true,senders:x.senders,messages:[],available:0,total:0,page_size:20,truncated:false,observed_sources:['gofer']}})};
       if(q.action==='flag')return {ok:true,json:async()=>({ok:true,state:'requested'})};return original(url,options);};}''',multi)
    page.set_content(render_email_page());wait_view(page,'mail')


def open_message(page):
    page.locator('[data-select-key="1"]').click();wait_view(page,'reader')


def select_folder(page,role):
    key='folder:'+json.dumps(['alpha',role],separators=(',',':'))
    page.locator('[data-select-key='+json.dumps(key)+']').click();wait_view(page,'mail')


def wait_mutation(page,count):
    page.wait_for_function('(n)=>window.testMail.mutations.length===n',arg=count)
    wait_view(page,'mail')
    page.wait_for_function('window.__mcelEmail.app.readState("state:messages").length===0')


def test_native_move_trash_restore_delete_and_autonomous_refresh(page):
    setup(page);open_message(page)
    assert not page.locator('form[data-intent="intent:permanent-delete"]').is_visible()
    form=page.locator('form[data-intent="intent:move-message"]');form.locator('[name=target]').select_option('spam');form.locator('button[type=submit]').click();wait_mutation(page,1)
    select_folder(page,'spam');open_message(page)
    page.locator('button[data-intent="intent:trash-message"]').click();wait_mutation(page,2)
    select_folder(page,'trash');open_message(page)
    assert not page.locator('button[data-intent="intent:trash-message"]').is_visible()
    page.locator('button[data-intent="intent:restore-message"]').click();wait_mutation(page,3)
    select_folder(page,'inbox');open_message(page)
    page.locator('button[data-intent="intent:trash-message"]').click();wait_mutation(page,4)
    select_folder(page,'trash');open_message(page)
    form=page.locator('form[data-intent="intent:permanent-delete"]');form.locator('[name=confirmation]').fill('DELETE')
    page.once('dialog',lambda d:d.dismiss());form.locator('button[type=submit]').click()
    assert page.evaluate('window.testMail.mutations.length')==4
    page.once('dialog',lambda d:d.accept());form.locator('button[type=submit]').click();wait_mutation(page,5)
    assert page.evaluate('window.testMail.mutations.map(x=>x.kind)')==['move','trash','restore','trash','permanent-delete']
    assert page.evaluate('window.testMail.mutations.every(x=>x.id==="1"&&x.account==="alpha")')


def test_unified_reader_does_not_expose_folder_mutations(page):
    setup(page,True);open_message(page)
    assert not page.locator('form[data-intent="intent:move-message"]').is_visible()
    assert not page.locator('button[data-intent="intent:trash-message"]').is_visible()
    assert not page.locator('form[data-intent="intent:permanent-delete"]').is_visible()
    assert page.evaluate('window.testMail.mutations')==[]
