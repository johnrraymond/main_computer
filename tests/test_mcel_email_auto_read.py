"""Auto-read has a separate write intent; read-only retrieval never toggles flags."""
import pytest
from main_computer import gofer_service as g
from main_computer.mcel_email_application import render_email_page
from test_mcel_email_native import browser, page, wait_view


class Client:
    def __init__(self, seen=False):
        self.seen = seen
        self.posts = []
        self.truncated = False
        self.ambiguous = False
        self.refused = False
    def page(self, path):
        assert path == '/'
    def ids(self, folder, query, account):
        assert folder == 'all' and account == 'alpha'
        rows = [{'id':'1', 'account':'alpha'}] if self.ambiguous or (query == 'is:read') == self.seen else []
        return rows,len(rows),self.truncated
    def post(self, path, fields):
        self.posts.append((path, fields))
        if self.refused:
            return 503,{},b''
        self.seen = not self.seen
        return 200,{},b''


def test_reopening_does_not_toggle():
    c=Client()
    assert g.mark_message_read(c,'1','alpha')['state']=='requested'
    assert c.seen
    assert g.mark_message_read(c,'1','alpha')['state']=='already_read'
    assert c.posts==[('/api/messages/1/read',{})]


@pytest.mark.parametrize('condition',['truncated','ambiguous','missing'])
def test_unverified_state_never_toggles(condition):
    c=Client()
    if condition!='missing':setattr(c,condition,True)
    with pytest.raises(g.GoferError,match='GOFER_READ_FLAG_STATE_UNVERIFIED'):
        g.mark_message_read(c,'2' if condition=='missing' else '1','alpha')
    assert c.posts==[]


def test_native_refusal_not_retried():
    c=Client();c.refused=True
    with pytest.raises(g.GoferError,match='GOFER_FLAG_REFUSED'):
        g.mark_message_read(c,'1','alpha')
    assert len(c.posts)==1


def setup(page):
    page.evaluate('''()=>{const x=window.testMail;x.senders={alpha:{email:'alpha@example.test',default_identity:''}};x.seen=false;x.flags=[];
       const original=window.fetch;window.fetch=async(url,options)=>{const q=JSON.parse(options.body);
       if(q.action==='flag'){x.flags.push(q);if(q.kind==='mark-read'){if(x.refuseMark)return {ok:false,json:async()=>({ok:false,error:'GOFER_READ_FLAG_STATE_UNVERIFIED'})};const already=x.seen;x.seen=true;return {ok:true,json:async()=>({ok:true,state:already?'already_read':'requested'})};}
       if(q.kind==='read')x.seen=!x.seen;}
       return original(url,options);};}''')
    page.set_content(render_email_page());wait_view(page,'mail')
    page.wait_for_function("document.getElementById('mcel-workbench-status').textContent==='Connected to email service'")


def test_open_reopen_and_explicit_unread(page):
    setup(page)
    # Mailbox refreshes must not issue flag writes.
    page.evaluate("()=>window.__mcelEmail.app.execute('intent:refresh')")
    assert page.evaluate('window.testMail.flags')==[]
    page.locator('[data-select-key="1"]').click();wait_view(page,'reader')
    assert page.evaluate('window.testMail.flags')==[{'action':'flag','id':'1','account':'alpha','kind':'mark-read'}]
    assert page.evaluate('window.testMail.seen')
    page.locator('form[data-intent="intent:flag"] [name=kind]').select_option('read')
    page.locator('form[data-intent="intent:flag"] button[type=submit]').click()
    page.wait_for_function('window.testMail.seen===false')
    # No automatic second write merely because the reader remains open.
    assert page.evaluate('window.testMail.flags.length')==2
    page.locator('button[data-intent="intent:back"]:visible').click();wait_view(page,'mail')
    page.locator('[data-select-key="1"]').click();wait_view(page,'reader')
    assert page.evaluate('window.testMail.seen')
    assert page.evaluate('window.testMail.flags.length')==3


def test_open_remains_available_when_mark_refused(page):
    setup(page);page.evaluate('window.testMail.refuseMark=true')
    page.locator('[data-select-key="1"]').click();wait_view(page,'reader')
    assert 'Fixture body' in page.locator('body').inner_text()
    assert 'read status not confirmed' in page.locator('#mcel-workbench-status').inner_text()
    assert not page.evaluate('window.testMail.seen')
    assert page.evaluate('window.testMail.flags.length')==1
