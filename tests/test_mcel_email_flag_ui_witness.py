"""Exercise the F02 native search witness using actual MCEL browser responses."""
import pytest
from test_mcel_email_native import browser, page, wait_view
from main_computer.mcel_email_application import render_email_page
from tools import mcel_email_gofer_flags_acceptance as flags
from tools.mcel_email_gofer_functional import NativeUI
from tools.mcel_email_full_functional_acceptance import Blocked

SENDERS={'alpha':{'email':'alpha@example.test','default_identity':''},'beta':{'email':'beta@example.test','default_identity':''}}
ROWS=[('alpha','1'),('beta','2'),('beta','3')]
UNREAD={('alpha','1'),('beta','2')}

class Client:
    def ids(self,folder,query,account):
        assert folder=='inbox' and query=='is:unread'
        rows=[{'account':a,'id':m} for a,m in sorted(UNREAD) if not account or a==account]
        return rows,len(rows),False

@pytest.fixture
def ui(page):
    ui=NativeUI.__new__(NativeUI)
    ui.page=page;ui.frame=page.main_frame;ui.confirm=False;ui.completed_searches=[]
    # Bridge the deterministic fixture's completed responses into the same
    # witness list used by NativeUI's HTTP response listener. Real rendering,
    # selection, operation receipts and search dispatch are unchanged.
    page.expose_function('observeFlagFixture',lambda q,v:ui.completed_searches.append((q,v)))
    page.evaluate('''([senders,rows,unread])=>{
      window.testMail.senders=senders;let seq=0;
      const prior=window.fetch;window.fetch=async(url,options)=>{
        const envelope=JSON.parse(options.body),q=envelope.request||envelope;
        if(q.action!=='list')return prior(url,options);
        const selected=[...rows].reverse().filter(([a,m])=>(!q.account||a===q.account)&&(q.query!=='is:unread'||unread.some(([x,y])=>a===x&&m===y)));
        const result={ok:true,messages:selected.map(([account,id])=>({account,id,sender:'fixture',subject:'fixture '+id,date:'Today',snippet:'fixture'})),total:selected.length,available:selected.length,page_size:20,offset:0,truncated:false};
        await window.observeFlagFixture(q,result);
        return {ok:true,json:async()=>({ok:true,job:'flags-'+(++seq),done:true,pending:[],errors:{},result})};
      };
    }''',[SENDERS,ROWS,sorted(UNREAD)])
    page.set_content(render_email_page());wait_view(page,'mail')
    return ui

@pytest.mark.parametrize('account,count',[('beta',1),('',2)])
def test_native_unread_projection(ui,account,count):
    assert flags.ui_unread(ui,account,Client(),('beta','2'))==count

def test_wrong_inventory_refused(ui):
    class Wrong(Client):
        def ids(self,*args):return [{'account':'beta','id':'9'}],1,False
    with pytest.raises(Blocked,match='NATIVE_UNREAD_PAGE_INCOMPLETE'):
        flags.ui_unread(ui,'beta',Wrong(),('beta','2'))


def test_unified_search_after_account_search(ui):
    assert flags.ui_unread(ui,'beta',Client(),('beta','2'))==1
    assert flags.ui_unread(ui,'',Client(),('beta','2'))==2
