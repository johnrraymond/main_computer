"""SC28I3: Windows sharing failures must not change game outcomes."""
import json
import pytest
from game_projects.space_captain import mcel_space_captain_play as play
from game_projects.space_captain.tools.mcel_space_captain_play_test import wait_for_revision


def sharing_error():
    exc=PermissionError(13,'simulated Windows sharing denial')
    exc.winerror=5
    return exc


def test_atomic_publication_retries_without_truncation(tmp_path,monkeypatch):
    dest=tmp_path/'progress.json';dest.write_text('{"old":true}')
    real=play.os.replace;attempts=[];delays=[]
    def replace(src,dst):
        attempts.append(src)
        assert json.loads(dest.read_text())=={'old':True}
        if len(attempts)<3:raise sharing_error()
        real(src,dst)
    monkeypatch.setattr(play.os,'replace',replace);monkeypatch.setattr(play.time,'sleep',delays.append)
    play.atomic_json(dest,{'new':True})
    assert json.loads(dest.read_text())=={'new':True}
    assert len(attempts)==3 and delays==list(play._REPLACE_DELAYS[:2])
    assert not list(tmp_path.glob('*.tmp'))


def test_exhausted_sharing_retry_preserves_old_file(tmp_path,monkeypatch):
    dest=tmp_path/'report.json';dest.write_text('{"old":true}')
    attempts=[]
    def blocked(src,dst):attempts.append(src);raise sharing_error()
    monkeypatch.setattr(play.os,'replace',blocked);monkeypatch.setattr(play.time,'sleep',lambda _:None)
    with pytest.raises(PermissionError):play.atomic_json(dest,{'new':True})
    assert len(attempts)==len(play._REPLACE_DELAYS)+1
    assert json.loads(dest.read_text())=={'old':True} and not list(tmp_path.glob('*.tmp'))


def test_unrelated_io_error_is_not_retried(tmp_path,monkeypatch):
    attempts=[]
    def blocked(src,dst):attempts.append(src);raise OSError(28,'disk full')
    monkeypatch.setattr(play.os,'replace',blocked)
    with pytest.raises(OSError,match='disk full'):play.atomic_json(tmp_path/'report.json',{})
    assert len(attempts)==1 and not list(tmp_path.glob('*.tmp'))


def test_progress_denied_through_entire_round(tmp_path,monkeypatch):
    s=play.Session(tmp_path/'world',turns=1)
    try:
        real=play.os.replace
        def blocked(src,dst):
            if dst.name=='progress.json':raise sharing_error()
            real(src,dst)
        monkeypatch.setattr(play.os,'replace',blocked);monkeypatch.setattr(play.time,'sleep',lambda _:None)
        end=s.command(dict(action='advance',revision=0))
        assert end['complete'] and end['revision']==19 and not s.failed
        assert s.progress['stage']=='tick' and s.telemetry_errors>0 and s.verify()==19
        assert s.last_telemetry_error['file']=='progress.json'
    finally:s.close()
    report=json.loads((s.folder/'report.json').read_text())
    assert report['status']=='CLOSED' and report['replayVerifiedTransitions']==19 and report['telemetryErrors']>0
    assert len((s.folder/'trajectory.jsonl').read_text().splitlines())==19


def test_required_report_write_still_fails(tmp_path,monkeypatch):
    s=play.Session(tmp_path/'world',turns=1)
    try:
        real=play.os.replace
        def blocked(src,dst):
            if dst.name=='report.json':raise sharing_error()
            real(src,dst)
        with monkeypatch.context() as m:
            m.setattr(play.os,'replace',blocked);m.setattr(play.time,'sleep',lambda _:None)
            with pytest.raises(PermissionError):s.checkpoint()
        assert s.telemetry_errors==0
    finally:s.close()


def test_diagnostic_failure_does_not_mask_original(tmp_path,monkeypatch):
    s=play.Session(tmp_path/'world',turns=1)
    try:
        real=s.write
        def blocked(name,value):
            if name=='failure.json':raise sharing_error()
            real(name,value)
        monkeypatch.setattr(s,'write',blocked)
        def fail(actor):raise ValueError('original planner failure')
        monkeypatch.setattr(s,'proposal',fail)
        with pytest.raises(ValueError,match='original planner failure'):s.command(dict(action='advance',revision=0))
        assert s.failure['error']=='ValueError: original planner failure' and s.verify()==1
    finally:s.close()
    report=json.loads((s.folder/'report.json').read_text())
    assert report['failure']['error']=='ValueError: original planner failure'
    assert report['lastTelemetryError']['file']=='failure.json'


def test_wait_reads_completed_in_memory_snapshot(capsys):
    states=iter([dict(revision=0,busy=True,failed=False,error='',text=''),dict(revision=19,busy=False,failed=False,error='',text='')])
    class Page:
        def locator(self,_):return self
        def evaluate(self,_):return next(states)
        def wait_for_timeout(self,_):pass
    wait_for_revision(Page(),19,10,progress_reader=lambda:{'stage':'captain-review','actor':7})
    assert 'captain-review' in capsys.readouterr().out
