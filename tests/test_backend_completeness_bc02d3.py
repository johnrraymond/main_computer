"""Disposable persistence integration and failure-fencing tests."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
from pathlib import Path
import pytest
from tools import backend_completeness_bc02b as b
from tools import backend_completeness_bc02c as bc
from tools import backend_completeness_bc02d3 as p
from tools.backend_completeness_bc02d3_driver import (Driver, data, record, upload, finalize, artifact, read, change, backup, output, restore_setup, path, query, inventory, MEDIA)
R=b.Registry()

@pytest.mark.parametrize('eid',sorted(p.NEW))
def test_native_persistence_scenario(eid):
    e=R.endpoints[eid];case=R.cases[eid];result=Driver().run_case(e,case,'live')
    assert bc.evaluate(e,case,result,'live')
    assert bc.retained_evidence(result,b.ROOT)

def test_concurrent_record_reservation(tmp_path):
    with p.surface(tmp_path,R) as (a,s,u),p.surface(tmp_path,R) as (_,s2,u2):
        c,c2=b.Client(s,u),b.Client(s2,u2)
        with ThreadPoolExecutor(max_workers=2) as pool:
            fs=[pool.submit(record,x,key='same') for x in (c,c2)];results=[data(f.result()) for f in fs]
        assert results[0]==results[1]
        assert record(c2,count=43,key='same')['problem']['code']=='IDEMPOTENCY_CONFLICT'
        assert query(a.stores['alice'].db,'SELECT count(*) FROM objects')==[(1,)]
        assert query(a.stores['alice'].db,'SELECT count(*) FROM receipts')==[(1,)]

def test_atomic_conflict_rolls_back_prior_write(tmp_path):
    with p.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);data(record(c,id='record-right'))
        st=a.stores['alice'];ref=st.provision_changes([{'id':'record-left','expected_version':0,'record':{'id':'record-left','count':20}},{'id':'record-right','expected_version':0,'record':{'id':'record-right','count':22}}]);before=query(st.db,'SELECT id,content FROM objects')
        den=c.invoke('E88',{'authority':p.AUTH,'changes':ref,'expected_version':0})
        assert den['status']==409 and den['problem']['code']=='STALE_VERSION'
        assert query(st.db,'SELECT id,content FROM objects')==before
        assert query(st.db,"SELECT value FROM metadata WHERE key='transaction_version'")==[(0,)]

def test_durable_upload_reopen_scope_and_corruption(tmp_path):
    with p.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);req={'size':3,'sha256':b.ABC_HASH,'media_type':MEDIA};stage=data(c.invoke('S08',req,key='declare'))['upload'];url=path(c,'S09',upload_id=stage['id']);assert c.invoke('S09',path=url,binary=b'bad')['status']==422
        stored=data(c.invoke('S09',path=url,binary=b'abc',key='store'))['upload'];assert c.invoke('S08',req|{'size':b.MAX_BODY+1})['status']==413
    with p.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);assert data(c.invoke('S09',path=url,binary=b'abc'))['upload']==stored
        assert b.Client(s,u,'bob').invoke('S09',path=url,binary=b'abc')['status']==404
        assert len(a.executor('alice').list_uploads())==1
        f=a.executor('alice').inputs_root/stored['native_id']/'payload.bin';f.write_bytes(b'xyz')
        assert finalize(c,stored)['status']==409
        assert query(a.stores['alice'].db,'SELECT count(*) FROM objects')==[(0,)]

def test_artifact_version_scope_and_historical_retrieval(tmp_path):
    with p.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);other=b.Client(s,u,'bob');v1=artifact(c);v2=data(change(c,v1))['version'];assert read(c,v1)['binary']==b'abc' and read(c,v2)['binary']==b'def'
        assert other.invoke('E87',{'version':'v1'},path(c,'E87',object_id=v1['id']))['status']==404
        x=c.invoke('E94',{'object':v1,'version':'v1'});hist=output(x);assert read(c,hist)['binary']==b'abc'
        assert other.invoke('S10',{'version':hist['version']},path(c,'S10',object_id=hist['id']))['status']==404
        (a.stores['alice'].root/hist['id']).write_bytes(b'changed');assert read(c,hist)['status']==409
        assert read(c,v2)['binary']==b'def'

def test_restore_requires_real_approval_and_never_overwrites(tmp_path):
    with p.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);data(record(c));artifact(c);bak=output(backup(c));st=a.stores['alice'];req=restore_setup(c,st,bak)
        before=inventory(tmp_path);den=c.invoke('E96',req|{'approval':req['approval']|{'version':'fake'}});assert den['status']==409 and inventory(tmp_path)==before
        dest=st.root/req['target']['id'];dest.mkdir();sentinel=dest/'keep';sentinel.write_bytes(b'keep');before=inventory(tmp_path);assert c.invoke('E96',req)['status']==409 and inventory(tmp_path)==before

def test_backup_corruption_denied_and_verification_receipt_immutable(tmp_path):
    with p.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);data(record(c));art=artifact(c);bak=output(backup(c));st=a.stores['alice'];req=restore_setup(c,st,bak);data(c.invoke('E96',req));vr={'backup':bak,'restored':req['target']};good=data(c.invoke('E97',vr,key='verify-original'));rid=good['job']['receipt']['id'];old=query(st.db,'SELECT body FROM receipts WHERE id=?',(rid,))
        (st.root/req['target']['id']/'artifacts'/art['id']).write_bytes(b'broken');assert c.invoke('E97',vr,key='new-verification')['status']==409;assert query(st.db,'SELECT body FROM receipts WHERE id=?',(rid,))==old
        # Previous receipt records the historical observation; a new check
        # never reuses it as a current integrity verdict.
        (st.root/bak['id']/'artifacts'/art['id']).write_bytes(b'broken');target=st.provision_target();assert c.invoke('S16',{'backup':bak,'target':target})['status']==409

def test_persistence_and_conductor_jobs_share_scoped_listing(tmp_path):
    from tools import backend_completeness_bc02d2 as e2
    with p.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);j=data(c.invoke('E01',{'spec':e2.job_spec()}))['job'];data(record(c));art=artifact(c);h=data(c.invoke('E94',{'object':art,'version':'v1'}))['job']
        rows=data(c.invoke('S01',{'limit':100}))['jobs'];assert {x['job_id'] for x in rows}=={j['job_id'],h['job_id']}
        assert data(c.invoke('S01',{'limit':100,'state':'succeeded'}))['jobs']==[h]
        other=b.Client(s,u,'bob');assert data(other.invoke('S01',{'limit':100}))['jobs']==[] and other.invoke('E13',{},path(c,'E13',job_id=h['job_id']))['status']==404

def test_no_production_or_unimplemented_remote_authority(tmp_path):
    with p.surface(tmp_path,R) as (a,s,u):
        c=b.Client(s,u);before=inventory(tmp_path)
        for eid in ['E90','E91','E92','E93','S06','S07','S18','S22']:
            x=c.invoke(eid,principal='internal' if R.endpoints[eid]['internal'] else 'alice');assert x['status'] in {403,501},(eid,x)
        assert before==inventory(tmp_path)
    rows=p.catalog_rows(R);assert len(rows)==192 and sum(x['native_binding'] is not None for x in rows)==33
    assert all(x['production_status']=='NOT_MOUNTED' and x['admission_status']=='NOT_ADMITTED' for x in rows)

def test_refuse_existing_unmarked_store(tmp_path):
    root=tmp_path/'persistence';root.mkdir();(root/'sentinel').write_bytes(b'do not touch')
    with pytest.raises(b.Problem):p.Store(root)
    assert list(root.iterdir())==[root/'sentinel']
