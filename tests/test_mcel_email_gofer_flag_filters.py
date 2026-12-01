from urllib.parse import urlsplit, parse_qs
import pytest
from main_computer import gofer_service as g
from tools import mcel_email_gofer_flags_acceptance as f

INBOX=[{'id':'1','account':'a'},{'id':'2','account':'b'},{'id':'3','account':'b'}]
SENT={'id':'4','account':'b'}
UNREAD={'1','2'}

def fake_client(monkeypatch):
    c=g.Client({'installation':'a'*20,'port':18090})
    calls=[]
    def obj(path):
        calls.append(path)
        u=urlsplit(path);q=parse_qs(u.query)
        if u.path=='/mail/folder/inbox/ids':rows=INBOX
        else:
            assert u.path=='/mail/search/ids'
            rows=INBOX+[SENT]
            if q.get('scope')==['account']:
                rows=[r for r in rows if r['account']==q['scope_account_id'][0]]
            if q.get('unread')==['1']:rows=[r for r in rows if r['id'] in UNREAD or r['id']=='4']
            if q.get('read')==['1']:rows=[r for r in rows if r['id'] not in UNREAD]
        return {'ids':rows,'total':len(rows),'truncated':False}
    monkeypatch.setattr(c,'ungroup',lambda:None)
    monkeypatch.setattr(c,'obj',obj)
    return c,calls

@pytest.mark.parametrize('query,flag', [('is:unread','unread'),('is:read','read'),(' IS:READ ','read')])
def test_native_filter_parameter(monkeypatch,query,flag):
    c,calls=fake_client(monkeypatch)
    c.ids('inbox',query,'b')
    assert parse_qs(urlsplit(calls[0]).query)=={'scope':['account'],'scope_account_id':['b'],flag:['1']}

@pytest.mark.parametrize('query',['hello','subject is:read','is:unread meeting'])
def test_text_queries_unchanged(monkeypatch,query):
    c,calls=fake_client(monkeypatch);c.ids('inbox',query,'')
    assert parse_qs(urlsplit(calls[0]).query)=={'scope':['all'],'q':[query]}

def test_real_adapter_partition(monkeypatch):
    c,_=fake_client(monkeypatch)
    assert f.partition(c,('b','2'))=={'seen':False,'account_unread':1,'unified_unread':2}
    assert f.partition(c,('b','3'))=={'seen':True,'account_unread':1,'unified_unread':2}

def test_all_folder_flag_filter(monkeypatch):
    c,_=fake_client(monkeypatch)
    rows,total,truncated=c.ids('all','is:unread','b')
    assert {r['id'] for r in rows}=={'2','4'} and total==2 and not truncated
