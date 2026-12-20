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


def test_shutdown_pauses_and_refuses_new_campaigns(tmp_path,monkeypatch):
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
        first=snapshot(tmp_path,c)[1]
        closer=threading.Thread(target=m.close);closer.start()
        assert m.stop.wait(5)
        with pytest.raises(ValueError,match='shutting down'):m.start(config())
        with pytest.raises(ValueError,match='shutting down'):m.resume(c)
        release.set();closer.join(5);assert not closer.is_alive()
        assert exp.load_campaign(tmp_path,c)['status']=='PAUSED'
        assert snapshot(tmp_path,c)[1]==first
    finally:release.set();m.close()


@pytest.mark.skipif(__import__('os').name=='nt',reason='POSIX SIGINT integration; Windows console Ctrl+C requires native console acceptance')
@pytest.mark.parametrize('active',[False,True])
def test_console_sigint_stops_host(tmp_path,active):
    import signal,subprocess,sys
    # Actual runner and actual journal, with a slow synthetic evaluator to
    # ensure the active test interrupts a running campaign rather than a
    # completed one. No external requests or browser are needed.
    script='''
import sys,time
from pathlib import Path
from tools import byzantine_agent_smoke as smoke
from tools import byzantine_agent_experiments as exp
original=exp.evaluate
host=smoke.Host
def slow(cfg,cell,sink):
    def callback(event):
        sink(event);time.sleep(.05)
    return original(cfg,cell,callback)
exp.evaluate=slow
def make_host(**kwargs):
    kwargs.pop('root',None)
    h=host(Path(sys.argv[1]),**kwargs)
    if sys.argv[2]=='1':
        h.manager.start(dict(exp.DEFAULTS,design='wec-single',action='run',rounds=100,seedLevels='42'))
    return h
smoke.Host=make_host
raise SystemExit(smoke.main(['--run']))
'''
    log=tmp_path/'console.log';reports=tmp_path/'reports'
    with log.open('wb') as output:
        proc=subprocess.Popen([sys.executable,'-u','-c',script,str(reports),str(int(active))],cwd=exp.ROOT,stdout=output,stderr=subprocess.STDOUT)
        try:
            deadline=time.monotonic()+20
            while time.monotonic()<deadline:
                assert proc.poll() is None,log.read_text()
                if 'Press Ctrl+C' in log.read_text():
                    if not active:break
                    campaigns=list(reports.glob('ba-*'))
                    if campaigns and snapshot(reports,campaigns[0].name)[4]>0:break
                time.sleep(.05)
            else:pytest.fail('Runner did not become ready: '+log.read_text())
            proc.send_signal(signal.SIGINT)
            assert proc.wait(timeout=10)==0,log.read_text()
            assert 'Laboratory stopped.' in log.read_text()
            if active:
                c=campaigns[0].name
                assert exp.load_campaign(reports,c)['status']=='PAUSED'
                assert snapshot(reports,c)[4]>0
        finally:
            if proc.poll() is None:proc.kill();proc.wait()


def test_interactive_next_gates_evaluation_and_resume(tmp_path,monkeypatch):
    from tools.stable_hub_lab import ring3_verification_adaptive as wec
    original=wec.AdaptiveCascade.evaluate; calls=[]
    def counted(self,completion):
        calls.append(completion.case_id)
        return original(self,completion)
    monkeypatch.setattr(wec.AdaptiveCascade,'evaluate',counted)
    def wait_for(c,status,count):
        deadline=time.monotonic()+5
        while time.monotonic()<deadline:
            m,obs,_,_,total=snapshot(tmp_path,c)
            if m['status']==status and total==count:return obs
            time.sleep(.01)
        pytest.fail(f'Expected {status} at {count}: {m["status"]}, {total}')
    manager=Campaigns(tmp_path)
    try:
        c=manager.start(config(rounds=2),mode='interactive')['campaign']
        first=wait_for(c,'WAITING_INPUT',1)
        time.sleep(.1);assert len(calls)==1
        with pytest.raises(ValueError):manager.advance(c,0)
        manager.advance(c,1)
        second=wait_for(c,'WAITING_INPUT',2)
        with pytest.raises(ValueError):manager.advance(c,1)
        assert len(calls)==2
        manager.control(c,'pause');manager.thread.join(5)
        wait_for(c,'PAUSED',2)
        manager.resume(c);assert wait_for(c,'WAITING_INPUT',2)==second
        time.sleep(.1);assert snapshot(tmp_path,c)[4]==2
        manager.advance(c,2);wait_for(c,'WAITING_INPUT',3)
        manager.advance(c,3);wait_for(c,'COMPLETE',4)
        assert snapshot(tmp_path,c,'r00000',0)[1]==first
        assert verify_record(tmp_path,c,'r00000') and verify_record(tmp_path,c,'r00001')
        with pytest.raises(ValueError):manager.advance(c,4)
    finally:manager.close()


def test_interactive_dispatch_and_shutdown(tmp_path):
    manager=Campaigns(tmp_path)
    try:
        rows=dispatch('configure',config(rounds=3,executionMode='interactive'),tmp_path,manager)
        c=next(x['detail'] for x in rows if x['id']=='campaign')
        for _ in range(500):
            if snapshot(tmp_path,c)[0]['status']=='WAITING_INPUT':break
            time.sleep(.01)
        else:pytest.fail('Not waiting for Next')
        rows=dispatch('inspect',dict(campaign=c,run='',step=0,operation='live'),tmp_path,manager)
        assert next(x['value'] for x in rows if x['id']=='execution-mode')=='interactive'
        assert snapshot(tmp_path,c)[4]==1
        manager.close()
        assert snapshot(tmp_path,c)[0]['status']=='PAUSED'
        assert snapshot(tmp_path,c)[4]==1
    finally:manager.close()
