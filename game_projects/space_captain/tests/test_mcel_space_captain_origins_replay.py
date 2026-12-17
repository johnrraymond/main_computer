"""Read-only native receipt reconstruction, not a second game implementation."""
import json
from pathlib import Path
import pytest
from game_projects.space_captain.tools.mcel_space_captain_origins_math import pilot
from game_projects.space_captain.tools.mcel_space_captain_origins_smoke import run
from game_projects.space_captain.mcel_space_captain_origins_replay import read_origins_replay
from game_projects.space_captain.mcel_space_captain_host import generate

@pytest.fixture(scope='module')
def source(tmp_path_factory):
    p=tmp_path_factory.mktemp('origins-replay');pilot(p,62028417,16,legacy=True);return p


def test_exact_native_frames(source):
    data=read_origins_replay(source/'report.json');fs=data['worlds']['origins']
    assert len(fs)==126 and data['replayVerified']==125 and data['activeTechniques']==['B1','C1','D1']
    assert fs[0]['state']==json.loads((source/'initial.json').read_text()) and fs[-1]['state']==json.loads((source/'final.json').read_text())
    records=json.loads((source/'journal.json').read_text());assert all(f['event']['receipt']==r['receipt'] for f,r in zip(fs[1:],records))
    assert [f['step'] for f in fs]==list(range(126))
    assert sum(n['owner']==-1 for n in fs[0]['state']['systems'])==15
    assert {f['kind'] for f in fs}=={'initial','captain-command','origins-clock','action','tick'}
    assert fs[-1]['state']['origins']['clock']==16
    assert [sum(n['level']=='surveyed' and n['owner']==-1 for n in k['systems']) for k in fs[-1]['knowledge']]==[5,5,5]


def test_native_position_and_progressive_discovery(source):
    fs=read_origins_replay(source/'report.json')['worlds']['origins'];initial=fs[0]
    for k in initial['knowledge']:
        assert len(k['systems'])==6 and not k['contacts']
        assert all('kind' not in n and 'owner' not in n for n in k['systems'] if n['level']=='signal')
    mids=[(f,c) for f in fs for c in f['captains'] if c['activity'] and c['activity']['kind']=='travel' and c['activity']['startedAt']<f['state']['origins']['clock']<c['activity']['endsAt']]
    assert mids
    for f,c in mids:
        a=c['activity'];n=f['state']['systems'][a['from']];m=f['state']['systems'][a['to']];t=(f['state']['origins']['clock']-a['startedAt'])/(a['endsAt']-a['startedAt'])
        assert c['systemId'] is None and c['xyz']==pytest.approx([n[k]+t*(m[k]-n[k]) for k in 'xyz'])
    assert any(d['level']=='surveyed' for f in fs for d in f['discoveries'])


def test_reject_tampering(source,tmp_path):
    for name in ('report.json','initial.json','final.json','journal.json'):(tmp_path/name).write_bytes((source/name).read_bytes())
    records=json.loads((tmp_path/'journal.json').read_text());records[0]['receipt']['after']='invalid';(tmp_path/'journal.json').write_text(json.dumps(records))
    with pytest.raises(ValueError,match='receipt mismatch'):read_origins_replay(tmp_path/'report.json')


def test_fixture_report_and_existing_mcel_compiler(tmp_path):
    p=tmp_path/'fixture';run(p,62028417,8,legacy=True);d=read_origins_replay(p/'report.json');assert d['replayVerified']==52 and not d['activeTechniques']
    page,compiled,plan=generate(d)
    assert 'mcel-workbench' in page and 'sc-replay' in page and 'Play clocks' in page and compiled['semanticFingerprint'] and plan['fingerprint']
    assert not d['earlyIntelligenceQualified']
