"""Authority-level regression tests in addition to the functional browser journey."""
import pytest
from game_projects.space_captain.mcel_space_captain_play import Session, Rejected

@pytest.fixture
def session(tmp_path):
    s=Session(tmp_path/'play',turns=2)
    try:yield s
    finally:s.close()

def test_stale_illegal_and_noop_replacements_are_nonmutating(session):
    before=session.snapshot();p=before['decision']
    for command in [dict(action='replace',revision=0,key='forged'),dict(action='replace',revision=0,key=p['proposed']),dict(action='delegate',revision=-1),dict(action='delegate',revision=False),dict(action='unknown',revision=0)]:
        with pytest.raises(Rejected):session.command(command)
        assert session.snapshot()==before
    assert session.verify()==0

def test_replacement_consumes_one_veto_and_advances(session):
    p=session.snapshot()['decision'];choice=next(x['key'] for x in p['orders'] if x['key']!=p['proposed'])
    result=session.command(dict(action='replace',revision=0,key=choice))
    assert result['round']==1 and result['revision']==19
    assert len(session.surface.vetoes)==1 and session.surface.vetoes[0]['substituteKey']==choice
    with pytest.raises(Rejected):session.command(dict(action='replace',revision=0,key=choice))
    result=session.command(dict(action='advance',revision=19))
    assert result['complete'] and result['revision']==38
    assert len(session.surface.vetoes)==1 and session.verify()==38
    with pytest.raises(Rejected):session.command(dict(action='delegate',revision=38))

@pytest.mark.parametrize('polity',[1,2])
def test_other_player_polities(tmp_path,polity):
    s=Session(tmp_path/'play',polity=polity,turns=1)
    try:
        snap=s.snapshot();assert s.state['actors'][snap['decision']['actor']]['p']==polity
        result=s.command(dict(action='advance',revision=snap['revision']))
        assert result['complete'] and result['revision']==19 and s.verify()==19
    finally:s.close()


def test_adviser_counterfactuals_are_noncommitting_and_exact(session):
    before=session.snapshot();d=before['decision'];assert d['adviceSource']=='scripted native institution'
    assert len(d['orders'])==len(session.pending['view']['keys']) and session.verify()==0
    recommended=next(o for o in d['orders'] if o['key']==d['proposed'])
    assert any(e['field'].startswith('offers') for e in recommended['effects'])
    assert session.snapshot()==before
    session.command(dict(action='delegate',revision=before['revision']))
    assert session.records[0]['receipt']['after']==recommended['afterHash']


def test_missing_fast3_reference_blocks_without_script_fallback(tmp_path):
    import json
    folder=tmp_path/'world'
    with pytest.raises(RuntimeError):
        Session(folder,turns=1,adviser_mode='fast-3',reference=tmp_path/'missing.json')
    report=json.loads((folder/'report.json').read_text(encoding='utf-8'))
    assert report['status']=='BLOCKED' and report['engine']=='fast-3' and report['transitions']==0
