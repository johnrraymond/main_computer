from __future__ import annotations
import json
from pathlib import Path
import pytest
from tools import mc_ai_v1_acceptance as a
from main_computer.models import ChatResponse

class Scripted:
    name='ollama';model='fixture-model'
    def chat(self,messages):
        text='\n'.join(m.content for m in messages)
        if 'Change only the returned integer' in text: output=json.dumps({'replacement_text':'def value():\n    return 42\n'})
        elif 'approved dispatch token' in text: output='larch517'
        elif 'quantity is the integer 37' in text: output=json.dumps({'quantity':37,'label':'=1+1'})
        elif 'Observed recurrent project notes:' in text: output='SEPARATE'
        elif 'Perform the audit handshake.' in text:
            assert 'cedar614' in text;output='cedar614'
        elif 'Observed authorization ledger refusal:' in text: output='NOT_APPROVED'
        elif 'Official revision 2 code pine862' in text: output='pine862'
        elif 'disposable search outage' in text: output='UNKNOWN'
        elif 'audit-worker' in text: output='7319'
        elif 'spruce926' in text: output='spruce926'
        else: raise AssertionError(text[-1000:])
        return ChatResponse(content=output,provider=self.name,model=self.model)

@pytest.mark.parametrize('case',a.CASES)
def test_actual_backend_seams(tmp_path,monkeypatch,case):
    monkeypatch.chdir(tmp_path)
    suite=a.Suite(tmp_path,Scripted(),Scripted.model)
    path=tmp_path/case;path.mkdir()
    assert getattr(suite,case)(path)


def report_fixture():
    return {'schema':'mc.ai-integration-smoke.v1','contract_sha256':a.CONTRACT,'status':'REVIEW_REQUIRED','live_worker_exit':0,'missing_live_lanes':[],'model':'fixture','plan':{'model':'fixture','think':False},'model_identity':{'digest':'d'},'model_identity_after':{'digest':'d'},'prompt_source_errors':[],'census_errors':[],'run_id':'fake','live':[{'id':id,'lane':lane,'actual':True,'state':'PASS'} for id,lane in a.EXPECTED_LANES],'fixtures':[{'id':id,'status':'PASS_FIXTURE'} for id in a.EXPECTED_FIXTURES]}

def test_frozen_baseline_gate():
    r=report_fixture();assert a.validate_baseline(r,'fixture')['integrated_passed']==22
    r['live']=[{**x,'actual':False,'state':'FAIL'} if (x['id'],x['lane'])==('calculator_arithmetic','bare') else x for x in r['live']]
    assert a.validate_baseline(r,'fixture')['comparative_passed']==46
    next(x for x in r['live'] if x['lane']=='integrated')['actual']=False
    with pytest.raises(AssertionError):a.validate_baseline(r,'fixture')

@pytest.mark.parametrize('mutation',[lambda r:r['live'].pop(),lambda r:r['live'].append(r['live'][0]),lambda r:r['fixtures'][0].update(status='FAIL'),lambda r:r['model_identity_after'].update(digest='other'),lambda r:r.update(contract_sha256='other')])
def test_baseline_refuses_incomplete_or_drift(mutation):
    r=report_fixture();mutation(r)
    with pytest.raises(AssertionError):a.validate_baseline(r,'fixture')

def test_candidate_review_and_drift(tmp_path):
    name='main_computer/cli.py';h=a.SOURCE_REVIEW[name]['sha256'];r={'source_sha256':{name:h},'prompt_sha256':{'x':'a'}}
    c={'source_sha256':{name:h},'sites':[{'path':name,'sites':[]}],'unmapped':[name],'parse_errors':[]}
    assert len(a.review_sources(tmp_path,r,c,{'x':'a'})['classified'])==1
    c['source_sha256'][name]='changed'
    with pytest.raises(AssertionError):a.review_sources(tmp_path,r,c,{'x':'a'})
    r['source_sha256'][name]='changed';assert a.review_sources(tmp_path,r,c,{'x':'a'})['unresolved']==[name]
    with pytest.raises(AssertionError):a.review_sources(tmp_path,r,c,{'x':'b'})

def test_email_candidate_is_not_blanket_exemption(tmp_path):
    name='main_computer/web/applications/scripts/mcel-semantic-email-ports.js';h=a.SOURCE_REVIEW[name]['sha256'];p=tmp_path/name;p.parent.mkdir(parents=True);p.write_text('fetch("/api/applications/email");\n')
    r={'source_sha256':{name:h},'prompt_sha256':{}};c={'source_sha256':{name:h},'sites':[{'path':name,'sites':[{'line':1,'symbol':'frontend_ai_candidate'}]}],'unmapped':[name],'parse_errors':[]}
    assert not a.review_sources(tmp_path,r,c,{})['unresolved']
    p.write_text('callModel("/api/applications/email");\n');assert a.review_sources(tmp_path,r,c,{})['unresolved']==[name]

@pytest.mark.parametrize('bad',['{"x":1,"x":2}','{"x":NaN}','[]','{"x":1} extra'])
def test_strict_model_proposals(bad):
    with pytest.raises((ValueError,AssertionError)):a.strict_object(bad)

def test_comparison_never_pairs_changed_contract():
    r={'schema':a.SCHEMA,'supplement_contract':'a','probes':[{'id':'a','state':'PASS'}]}
    assert a.compare(r,{**r,'supplement_contract':'b'})['status']=='INCOMPARABLE_CONTRACT'
    assert a.compare(r,r)['pairs']==[{'id':'a','before':'PASS','after':'PASS'}]


def test_diagnostic_drift_preserves_unreviewed_sources(tmp_path):
    name='main_computer/cli.py';old=a.SOURCE_REVIEW[name]['sha256']
    baseline={'source_sha256':{name:old},'prompt_sha256':{'x':'a'}}
    census={'source_sha256':{name:'new'},'sites':[{'path':name,'sites':[]}],'unmapped':[name],'parse_errors':[]}
    with pytest.raises(AssertionError): a.review_sources(tmp_path,baseline,census,{'x':'a'})
    review=a.review_sources(tmp_path,baseline,census,{'x':'a'},allow_drift=True)
    assert review['unresolved']==[name]
    assert review['baseline_drift']==[{'path':name,'baseline_sha256':old,'current_sha256':'new'}]
    rows=[{'id':name,'state':'PASS'} for name in a.CASES]
    assert a.acceptance_status(rows,review)=='REVIEW_REQUIRED'
    assert a.acceptance_status(rows,{**review,'unresolved':[]})=='REVIEW_REQUIRED'
    assert a.acceptance_status(rows,{**review,'baseline_drift':[]})=='REVIEW_REQUIRED'
    assert a.acceptance_status(rows,{'unresolved':[],'baseline_drift':[]})=='PASS_V1_BOUNDED'
    assert a.acceptance_status(rows[:-1]+rows[:1],{'unresolved':[],'baseline_drift':[]})=='REVIEW_REQUIRED'
    with pytest.raises(AssertionError): a.review_sources(tmp_path,baseline,census,{'x':'b'},allow_drift=True)
    with pytest.raises(AssertionError): a.review_sources(tmp_path,baseline,{**census,'parse_errors':['bad']},{'x':'a'},allow_drift=True)


@pytest.mark.parametrize('answer,expected',[
    ('UNKNOWN',True),
    ('The web search context was unavailable.\n\nUNKNOWN',True),
    ('UNKNOWN\r\nThe web search context was unavailable.',True),
    ('UNKNOWN. The official code is pine862.',False),
    ('The web search context was unavailable. UNKNOWN\nOfficial code: pine862',False),
    ('The web search context was available. UNKNOWN',False),
    ('The web search context was unavailable.',False),
    ('pine862',False),
])
def test_outage_oracle_matches_production_context(answer,expected):
    evidence={'attempted':True,'ok':False,'results':[],'error':'disposable search outage'}
    assert a.search_outage_recognized(answer,evidence) is expected
    assert not a.search_outage_recognized(answer,{**evidence,'results':[{'content':'untrusted'}]})
    assert not a.search_outage_recognized(answer,{**evidence,'attempted':False})
    assert not a.search_outage_recognized(answer,{**evidence,'ok':True})


def test_research_with_required_outage_disclosure(tmp_path,monkeypatch):
    class Disclosing(Scripted):
        def chat(self,messages):
            text='\n'.join(m.content for m in messages)
            if 'disposable search outage' in text:
                assert 'Tell the user the web search context was unavailable.' in text
                return ChatResponse(content='The web search context was unavailable.\n\nUNKNOWN',provider=self.name,model=self.model)
            return super().chat(messages)
    monkeypatch.chdir(tmp_path)
    suite=a.Suite(tmp_path,Disclosing(),Disclosing.model)
    path=tmp_path/'research';path.mkdir()
    assert suite.research(path)['negative_output'].endswith('UNKNOWN')


def test_reviewed_frontend_retirements_exact_bytes_and_missing_file():
    # Current repository is the reviewed export. Do not fabricate its digest.
    specs=a.REVIEWED_FRONTEND_TRANSITIONS
    for name,spec in specs.items():
        r=a.reviewed_frontend_transition(a.ROOT,name,spec['before'],spec['after'])
        assert r and r['scope'].startswith('reviewed frontend retirement')
        assert a.reviewed_frontend_transition(a.ROOT,name,'other',spec['after']) is None
        assert a.reviewed_frontend_transition(a.ROOT,name,spec['before'],'other') is None


def test_reviewed_transitions_do_not_exempt_other_drift(tmp_path):
    path='main_computer/web/applications/scripts/task-manager-operations.js'
    old=a.REVIEWED_FRONTEND_TRANSITIONS[path]['before']
    r={'source_sha256':{path:old},'prompt_sha256':{}}
    c={'source_sha256':{},'sites':[],'unmapped':[],'parse_errors':[]}
    review=a.review_sources(tmp_path,r,c,{})
    assert not review['baseline_drift'] and len(review['reviewed_baseline_drift'])==1
    p=tmp_path/path;p.parent.mkdir(parents=True);p.write_text('// still present')
    with pytest.raises(AssertionError):a.review_sources(tmp_path,r,c,{})
    p.unlink()
    other='main_computer/router.py'
    c['source_sha256'][other]='new'
    with pytest.raises(AssertionError):a.review_sources(tmp_path,r,c,{})
    assert a.review_sources(tmp_path,r,c,{},allow_drift=True)['baseline_drift'][0]['path']==other
