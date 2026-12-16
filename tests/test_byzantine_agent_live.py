from pathlib import Path
import threading
import time
import pytest
from tools import byzantine_agent_experiments as exp
from tools.byzantine_agent_live import Campaigns,snapshot,verify_record
from tools.byzantine_agent_smoke import dispatch,Host


def config(**kw):return dict(exp.DEFAULTS,**dict(dict(design='wec-single',action='run',rounds=16,seedLevels='42'),**kw))


def test_live_commit_before_run_finishes_and_resume(tmp_path,monkeypatch):
    original=exp.evaluate;committed=threading.Event();release=threading.Event()
    def slow(cfg,cell,sink):
        def callback(event):
            sink(event)
            if not committed.is_set():
                committed.set();assert release.wait(5)
        return original(cfg,cell,callback)
    monkeypatch.setattr(exp,'evaluate',slow);m=Campaigns(tmp_path)
    try:
        c=m.start(config())['campaign'];assert committed.wait(5)
        manifest,obs,n,cost,total=snapshot(tmp_path,c)
        assert manifest['status']=='RUNNING' and not manifest['results'] and total==1 and obs['step']==0
        first=obs['event'];m.control(c,'pause');release.set();m.thread.join(5)
        assert exp.load_campaign(tmp_path,c)['status']=='PAUSED'
        m.resume(c);m.thread.join(10)
        assert exp.load_campaign(tmp_path,c)['status']=='COMPLETE'
        assert snapshot(tmp_path,c,'r00000',0)[1]['event']==first
        assert snapshot(tmp_path,c)[4]==32
        assert exp.verify_record(tmp_path,c,'r00000')
        assert verify_record(tmp_path,c,'r00001')
        import sqlite3
        with sqlite3.connect(tmp_path/c/'observations.sqlite3') as db:
            db.execute("UPDATE events SET payload='{}' WHERE run='r00001' AND step=0")
        assert not verify_record(tmp_path,c,'r00001')
    finally:release.set();m.close()


def test_blocked_and_cancel(tmp_path,monkeypatch):
    m=Campaigns(tmp_path)
    try:
        with pytest.raises(ValueError,match='Run blocked'):dispatch('configure',dict(exp.DEFAULTS,action='run'),tmp_path,m)
        assert not list(tmp_path.iterdir())
        entered=threading.Event();release=threading.Event();original=exp.evaluate
        def slow(cfg,cell,sink):
            entered.set();assert release.wait(5);return original(cfg,cell,sink)
        monkeypatch.setattr(exp,'evaluate',slow)
        c=m.start(config())['campaign'];assert entered.wait(5)
        m.control(c,'cancel');release.set();m.thread.join(5)
        assert exp.load_campaign(tmp_path,c)['status']=='CANCELLED'
        with pytest.raises(ValueError,match='not resumable'):m.resume(c)
    finally:m.close()


def test_http_run_ack_and_partial_observation(tmp_path,monkeypatch):
    import json
    from urllib.request import Request,urlopen
    from urllib.error import HTTPError
    committed=threading.Event();release=threading.Event();original=exp.evaluate
    def slow(cfg,cell,sink):
        def callback(event):
            sink(event)
            if not committed.is_set():
                committed.set();assert release.wait(10)
        return original(cfg,cell,callback)
    monkeypatch.setattr(exp,'evaluate',slow);h=Host(tmp_path)
    def post(op,args):
        req=Request(h.url+'api/experiment',data=json.dumps(dict(operation=op,arguments=args)).encode(),headers={'Content-Type':'application/json','Origin':h.url.rstrip('/'),'X-BA-Token':h.token})
        with urlopen(req,timeout=5) as r:return json.load(r)
    try:
        with pytest.raises(HTTPError) as blocked:post('configure',dict(exp.DEFAULTS,action='run'))
        assert blocked.value.code==400 and not list(tmp_path.iterdir())
        rows=post('configure',config());c=next(r['detail'] for r in rows if r['id']=='campaign')
        assert committed.wait(5)
        rows=post('inspect',dict(campaign=c,run='',step=0,operation='play'))
        assert rows[0]['value']=='RUNNING' and rows[1]['value']=='1 / 32'
        assert any(r['id']=='answer' for r in rows)
        post('control',dict(campaign=c,operation='pause'));release.set();h.manager.thread.join(5)
        assert exp.load_campaign(tmp_path,c)['status']=='PAUSED'
    finally:release.set();h.close()
