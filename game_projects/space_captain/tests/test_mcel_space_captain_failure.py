import json
import pytest
from game_projects.space_captain.mcel_space_captain_play import Session, Native
from game_projects.space_captain.tools.mcel_space_captain_play_test import wait_for_revision
from game_projects.space_captain.tools.mcel_space_captain_adviser_probe import replay_prefix

class Page:
    def __init__(self, states):self.states=iter(states);self.waits=0
    def locator(self, selector):return self
    def evaluate(self, script):return next(self.states)
    def wait_for_timeout(self, ms):self.waits+=1


def status(revision=0, busy=False, failed=False, error=''):
    return dict(revision=revision,busy=busy,failed=failed,error=error,text='Session blocked' if failed else '')


def test_error_stops_wait_without_consuming_round_timeout():
    page=Page([status(busy=True),status(revision=12,failed=True,error='neural-selection: SC27M_TEST')])
    with pytest.raises(RuntimeError,match='SC27M_TEST'):
        wait_for_revision(page,19,6030)
    assert page.waits==1


def test_round_success_still_waits_for_idle():
    page=Page([status(revision=19,busy=True),status(revision=19)])
    wait_for_revision(page,19,6030)
    assert page.waits==1


def test_page_error_stops_wait():
    page=Page([])
    with pytest.raises(RuntimeError,match='Browser error'):
        wait_for_revision(page,19,6030,page_errors=['render failed'])
    assert page.waits==0


def test_failed_command_persists_error_and_replayable_prefix(tmp_path,monkeypatch):
    s=Session(tmp_path/'world',turns=1)
    try:
        def fail(actor):
            s.mark_progress('adviser',actor)
            raise ValueError('Injected planner failure')
        monkeypatch.setattr(s,'proposal',fail)
        with pytest.raises(ValueError,match='Injected planner failure'):
            s.command(dict(action='advance',revision=0))
        snap=s.snapshot();assert snap['failed'] and snap['decision'] is None and snap['revision']==1
        assert snap['failure']['progress']['actor']==1
        assert snap['failure']['error']=='ValueError: Injected planner failure'
        assert 'raise ValueError' in snap['failure']['traceback']
        assert s.verify()==1
        native=Native()
        try:
            state,used=replay_prefix(native,s.initial,s.records)
            assert state==s.state and not used
        finally:native.close()
    finally:s.close()
    report=json.loads((s.folder/'report.json').read_text())
    assert report['status']=='FAILED' and report['replayVerifiedTransitions']==1
    assert report['failure']==json.loads((s.folder/'failure.json').read_text())
