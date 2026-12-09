"""BC02D4 transport, knowledge, and isolated native session qualification."""
import json
import pytest
from tools import backend_completeness_bc02b as b, backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d4 as i
from tools.backend_completeness_bc02d4_driver import Driver, artifact, data, doc, update, search, path, query, inventory, fixture
R=b.Registry()

@pytest.mark.parametrize('eid',sorted(i.NEW))
def test_native_scenario(eid):
    result=Driver().run_case(R.endpoints[eid],R.cases[eid],'live')
    if result.get('driver_status')=='BLOCKED':pytest.skip(result['reason'])
    assert bc.evaluate(R.endpoints[eid],R.cases[eid],result,'live')
    assert bc.retained_evidence(result,b.ROOT)

def test_index_scope_and_restart(tmp_path):
    with i.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);bob=b.Client(s,u,'bob');da=doc(c,'a','needle alice');db=doc(bob,'b','needle bob');data(update(c,[da],[],0));data(update(bob,[db],[],0))
        assert bob.invoke('E33',{'index':i.index_ref(1),'query':'needle','limit':10})['status']==409
        assert [x['id'] for x in data(bob.invoke('E33',{'index':i.index_ref(1,'bob'),'query':'needle','limit':10}))['hits']]==['b']
    with i.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);assert [x['id'] for x in data(search(c,1))['hits']]==['a']
        assert update(c,[da],[],0)['problem']['code']=='STALE_VERSION'
        a2=doc(c,'a','new text',1);assert update(c,[da],[],1)['problem']['code']=='STALE_VERSION'
        assert data(update(c,[a2],[],1))['job']['state']=='succeeded'
        assert data(search(c,2))['hits']==[]

def test_context_does_not_echo_record_payload(tmp_path):
    with i.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);r=doc(c,'a','token=TEST_SECRET_VALUE needle');res=data(c.invoke('E49',{'sources':[r,r],'query':'needle','budget':200}));assert len(res['context']['evidence'])==1
        assert 'TEST_SECRET_VALUE' not in json.dumps(res)
        chain=data(c.invoke('E39',{},path(c,'E39',evidence_id=res['provenance']['id'])))['chain'];assert chain==[i.identity(r)]

def test_strict_extraction_and_replay(tmp_path):
    with i.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);schema=a.provision('alice','schema',i.SCHEMA);src=artifact(c,b'{"name":"fixture","count":42}');req={'source':src,'schema':schema};x=data(c.invoke('E31',req,key='one'));assert x==data(c.invoke('E31',req,key='one'))
        for raw in (b'{"name":"fixture","count":true}',b'{"name":"fixture","count":NaN}',b'{"name":"fixture","count":42} extra',b'{"name":"fixture","count":42,"extra":1}'):
            bad=artifact(c,raw);before=query(a.stores['alice'].db,'SELECT count(*) FROM jobs');assert c.invoke('E31',{'source':bad,'schema':schema})['status']==422;assert query(a.stores['alice'].db,'SELECT count(*) FROM jobs')==before
            assert c.invoke('E31',{'source':bad,'schema':schema},key='one')['problem']['code']=='IDEMPOTENCY_CONFLICT'

def test_inference_no_implicit_provider_or_foreign_grant(tmp_path):
    with i.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);inp=artifact(c,b'fixture');m=a.provision('alice','model',{'name':'bc02d4-fixture','transport':'deterministic-loopback'});profile=a.provision('alice','profile',{'think':False});assert c.invoke('E43',{'model':m,'input':inp,'profile':profile,'limits':b.limits()})['status']==503
    with fixture() as (url,calls), i.surface(tmp_path,R,fixture_url=url) as (a,s,u):
        c=b.Client(s,u);foreign=a.provision('bob','model',{'name':'bc02d4-fixture','transport':'deterministic-loopback'});assert c.invoke('E43',{'model':foreign,'input':inp,'profile':profile,'limits':b.limits()})['status']==404;assert calls==[]

def test_browser_policy_is_closed_and_no_navigation(tmp_path):
    with i.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);before=inventory(tmp_path);assert c.invoke('E57',{'policy':i.policy()|{'id':'arbitrary'},'limits':b.limits()})['status']==409
        assert c.invoke('E58',{'action':'navigate','url':'https://example.com','expected_version':1})['status']==501;assert a.browser is None and inventory(tmp_path)==before

def test_catalog_preserves_prior_contracts_and_production_boundary():
    rows=i.catalog_rows(R);assert len(rows)==192 and sum(bool(x['native_binding']) for x in rows)==44
    assert all(x['production_status']=='NOT_MOUNTED' and x['admission_status']=='NOT_ADMITTED' for x in rows)


def test_browser_shutdown_waits_for_owned_worker():
    from threading import Event, Thread
    signal=Event();ended=Event()
    def worker():
        signal.wait(5);ended.set()
    class Browser:
        def close(self):signal.set()
    native=Browser();native._thread=Thread(target=worker);native._thread.start()
    try:
        i.close_browser(native,grace=2)
        assert ended.is_set() and not native._thread.is_alive()
    finally:
        signal.set();native._thread.join(5)


def test_browser_shutdown_refuses_unterminated_worker():
    from threading import Event, Thread
    signal=Event()
    class Browser:
        def close(self):pass
    native=Browser();native._thread=Thread(target=signal.wait);native._thread.start()
    try:
        with pytest.raises(RuntimeError,match='cleanup not verified'):
            i.close_browser(native,grace=.02)
        assert native._thread.is_alive()
    finally:
        signal.set();native._thread.join(5)


def test_disconnected_http_request_drained_before_persistence_cleanup(tmp_path,monkeypatch):
    from threading import Event, Timer
    import sqlite3
    from contextlib import closing
    entered=Event();release=Event();finished=Event();timer=None
    try:
        with i.surface(tmp_path,R) as (a,s,url):
            db=a.stores['alice'].db
            original=a.invoke
            def delayed(e,principal,params,req,raw,key):
                if e['id']!='E33':return original(e,principal,params,req,raw,key)
                with a.stores[principal].transaction() as c:
                    c.execute("UPDATE metadata SET value=17 WHERE key='transaction_version'")
                    entered.set()
                    if not release.wait(5):raise RuntimeError('test release missing')
                finished.set()
                return {'hits':[]}
            monkeypatch.setattr(a,'invoke',delayed)
            assert i.client(s,url).timeout>35
            short=b.Client(s,url,timeout=.25)
            with pytest.raises(TimeoutError):
                short.invoke('E33',{'index':i.index_ref(1),'query':'needle','limit':10})
            assert entered.is_set() and not finished.is_set()
            timer=Timer(.15,release.set);timer.start()
        assert finished.is_set()
        assert query(db,"SELECT value FROM metadata WHERE key='transaction_version'")==[(17,)]
        with closing(sqlite3.connect(db,timeout=.25)) as c:
            c.execute('BEGIN EXCLUSIVE');c.rollback()
        db.unlink()
        assert not db.exists()
    finally:
        release.set()
        if timer is not None:timer.join(5)
