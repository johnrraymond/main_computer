"""Instrumentation tests; use short intervals, not a 60 second test sleep."""
from threading import Event
import pytest
from game_projects.space_captain.tools.mcel_space_captain_perf import Performance
from test_mcel_space_captain_game_surface import Protocol, command
from game_projects.space_captain.tools.mcel_space_captain_game_surface import Session


def test_heartbeat_reports_inflight_work_without_game_lock():
    observed=Event();rows=[]
    def emit(row):
        rows.append(row)
        if row['active']:observed.set()
    perf=Performance(interval=.01,emit=emit)
    perf.update(clock=12,clockLimit=64,revision=31)
    perf.start()
    try:
        with perf.span('native.origins-forecast'):
            assert observed.wait(2), 'Heartbeat must not depend on the operation finishing'
        perf.bytes('http.serialize',100)
        perf.browser({'paint':{'count':2,'ms':10,'maxMs':6}})
        with pytest.raises(ValueError):
            with perf.span('failed'):raise ValueError('expected')
    finally:
        report=perf.finish()
    assert rows[0]['progress']['clock']==12
    assert rows[0]['active'][0]['phase']=='native.origins-forecast'
    final=report['rollups'][-1];assert final['kind']=='FINAL'
    assert final['cumulative']['native.origins-forecast']['count']==1
    assert final['cumulative']['failed']['failures']==1
    assert final['cumulative']['http.serialize']['bytes']==100
    assert final['cumulative']['js.paint']['meanMs']==5
    assert not final['active']


def test_instrumentation_preserves_native_game_and_journal(tmp_path):
    perf=Performance(emit=lambda row:None)
    def build(p):return Session(Protocol(),tmp_path,1,'focal-control',0,4,lambda s:{},lambda a,b:[],lambda p,d:None,perf=p)
    original,measured=build(None),build(perf)
    for s in (original,measured):
        while not s.finished:
            command(s,'advance' if s.presentation['boundary'] else 'pass')
        assert s.verify()==len(s.records)
    assert original.snapshot()==measured.snapshot()
    assert original.records==measured.records and original.decisions==measured.decisions
    assert original.h==measured.h
    final=perf.finish()['rollups'][-1]
    assert final['progress']['clock']==4
    assert final['cumulative']['capture.standings']['count']==len(measured.frames)
    assert final['cumulative']['session.command']['count']==measured.revision
    assert final['cumulative']['session.verify']['count']==1
    assert final['cumulative']['report.write.journal.json']['count']==measured.revision+1
