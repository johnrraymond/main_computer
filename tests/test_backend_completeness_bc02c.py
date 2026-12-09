"""Acceptance-specification and checker regressions, not live functional tests."""
from copy import deepcopy
import json
from pathlib import Path

import pytest

from tools import backend_completeness_bc02c as bc

LEDGER, ENDPOINTS, CASES = bc.load_contracts()


def sample(typ):
    # Synthetic shapes exercise the checker only; never a backend fixture.
    if typ == 'Int': return 1
    if typ == 'Bool': return True
    if typ == 'Digest': return 'a'*64
    if typ == 'Time': return '2026-01-01T00:00:00Z'
    if typ == 'Ref': return {'id':'r','kind':'test','authority':'test','version':'1'}
    if typ in {'Id','Text'}: return 'test'
    return {'checker_only': True}


def shape(spec):
    kind, fields = bc.parse_fields(spec)
    if kind == 'binary': return {'size':3,'sha256':'a'*64}
    return {name: [sample(typ)] if array else sample(typ)
            for name,(typ,array,optional) in fields.items() if not optional}


def exchange(e, status, code=None):
    x = {'endpoint_id':e['id'],'method':e['method'],'actual_path':e['path'],
         'request':shape(e['request']),'status':status}
    if code:
        x['problem'] = {'code':code,'message':'checker-only error','request_id':'req',
                        'operation_id':e['id'],'retryable':False}
    return x


def checker_fixture(e, mode='mock'):
    # Deliberately fabricated data restricted to unit tests of the oracle.
    # Not exposed as a runnable driver and never counted as live acceptance.
    if mode == 'stub':
        valid = exchange(e,501,'CAPABILITY_NOT_IMPLEMENTED')
        expectations = {'effect_count':0,'receipt_count':0}
    else:
        valid = exchange(e,200)
        valid['response'] = {'request_id':'req','operation_id':e['id'],'api_version':'1',
                             'mode':mode,'data':shape(e['result'])}
        if mode == 'mock': valid['response']['fixture_id'] = 'checker-only'
        expectations = CASES[e['id']]['expected']
    return {'endpoint_id':e['id'],'mode':mode,'scope':'isolated_disposable',
            'production_changes':False,'cleanup_verified':True,
            'protocol':{'valid':valid,'malformed':exchange(e,422,'INVALID_SCHEMA'),
                        'unauthenticated':exchange(e,401,'AUTHENTICATION_REQUIRED'),
                        'forbidden':exchange(e,403,'FORBIDDEN')},
            'observations':{k:{'value':v,'source':'independent_oracle','evidence':'checker-unit-only'}
                            for k,v in {**expectations,'negative_request_effect_count':0}.items()}}


def test_complete_spec():
    assert bc.validate_spec(LEDGER,ENDPOINTS,CASES) == {
        'operations':136,'functions':104,'endpoints':192,'mandatory_endpoints':188,
        'conditional_endpoints':4,'internal_endpoints':6}


@pytest.mark.parametrize('eid', sorted(ENDPOINTS))
def test_each_endpoint_oracle_rejects_every_perturbed_observation(eid):
    e, case = ENDPOINTS[eid], CASES[eid]
    result = checker_fixture(e)
    assert bc.evaluate(e,case,result,'mock')
    for key, obs in result['observations'].items():
        old = obs['value']
        obs['value'] = {'deliberately_wrong_checker_value':True}
        with pytest.raises(bc.ContractError,match='ORACLE_MISMATCH'):
            bc.evaluate(e,case,result,'mock')
        obs['value'] = old
    assert bc.evaluate(e,case,result,'mock')


@pytest.mark.parametrize('mode',['mock','stub','live'])
def test_checker_rejects_wrong_mode(mode):
    e = ENDPOINTS['E01']; result = checker_fixture(e,mode)
    result['mode'] = 'other'
    with pytest.raises(bc.ContractError,match='MODE_MISMATCH'):
        bc.evaluate(e,CASES[e['id']],result,mode)


@pytest.mark.parametrize('change,reason',[
    ('scope','UNSAFE_SCOPE'),('production_changes','PRODUCTION_CHANGE_REPORTED'),
    ('cleanup_verified','CLEANUP_NOT_VERIFIED'),('endpoint_id','WRONG_CASE_RESULT')])
def test_scope_and_identity_guards(change,reason):
    e = ENDPOINTS['E01']; result = checker_fixture(e)
    result[change] = 'wrong'
    with pytest.raises(bc.ContractError,match=reason): bc.evaluate(e,CASES[e['id']],result,'mock')


@pytest.mark.parametrize('key',['malformed','unauthenticated','forbidden'])
def test_negative_request_must_be_denied(key):
    e=ENDPOINTS['S22']; result=checker_fixture(e)
    result['protocol'][key]['status']=200
    with pytest.raises(bc.ContractError,match=key.upper()+'_NOT_DENIED'):
        bc.evaluate(e,CASES[e['id']],result,'mock')


def test_mock_cannot_pass_live():
    e=ENDPOINTS['E01']; result=checker_fixture(e)
    result['mode']='live'
    with pytest.raises(bc.ContractError,match='MODE_MISMATCH'):
        bc.evaluate(e,CASES[e['id']],result,'live')


def test_stub_cannot_return_success_or_receipt():
    e=ENDPOINTS['E01']; result=checker_fixture(e,'stub')
    assert bc.evaluate(e,CASES[e['id']],result,'stub')
    result['protocol']['valid']['status']=200
    with pytest.raises(bc.ContractError,match='STUB_FABRICATED_SUCCESS'):
        bc.evaluate(e,CASES[e['id']],result,'stub')
    result=checker_fixture(e,'stub'); result['observations']['receipt_count']['value']=1
    with pytest.raises(bc.ContractError,match='ORACLE_MISMATCH:receipt_count'):
        bc.evaluate(e,CASES[e['id']],result,'stub')


@pytest.mark.parametrize('change,reason', [('missing','OBSERVATION_COVERAGE_MISMATCH'),
    ('source','NON_INDEPENDENT_OBSERVATION'),('evidence','MISSING_OBSERVATION_EVIDENCE')])
def test_observation_must_be_present_and_independent(change,reason):
    e=ENDPOINTS['E01']; result=checker_fixture(e)
    if change=='missing': del result['observations']['effect_count']
    else: result['observations']['effect_count'][change]='' if change=='evidence' else 'endpoint_self_report'
    with pytest.raises(bc.ContractError,match=reason): bc.evaluate(e,CASES[e['id']],result,'mock')


def test_denial_cannot_have_success_payload():
    e=ENDPOINTS['E01']; result=checker_fixture(e)
    result['protocol']['forbidden']['data']={'receipt':'fake'}
    with pytest.raises(bc.ContractError,match='ERROR_WITH_SUCCESS_PAYLOAD'):
        bc.evaluate(e,CASES[e['id']],result,'mock')


def test_status_code_pairing():
    x=exchange(ENDPOINTS['E01'],403,'CAPABILITY_NOT_IMPLEMENTED')
    with pytest.raises(bc.ContractError,match='STATUS_CODE_MISMATCH'): bc.validate_problem(x)


@pytest.mark.parametrize('descriptor,value,code',[
    ('n:Int',{'n':True},'EXPECTED_INT'),('n:Int',{},'MISSING_FIELDS'),
    ('n:Int',{'n':1,'extra':2},'UNKNOWN_FIELDS'),('b:Bool',{'b':1},'EXPECTED_BOOL'),
    ('d:Digest',{'d':'x'},'BAD_DIGEST'),('t:Time',{'t':'2026-01-01T00:00:00'},'BAD_TIME'),
    ('r:Ref',{'r':{'id':'x'}},'INCOMPLETE_REF'),('x:Text[]',{'x':'bad'},'EXPECTED_ARRAY'),
    ('-',{'unexpected':1},'UNKNOWN_FIELDS')])
def test_declared_shape_rejection(descriptor,value,code):
    with pytest.raises(bc.ContractError,match=code): bc.validate_fields(descriptor,value)


def test_exact_json_no_boolean_coercion():
    assert not bc.same_json(True,1)
    assert not bc.same_json(float('nan'),float('nan'))
    assert bc.same_json({'a':1,'b':2},{'b':2,'a':1})


def test_no_driver_cannot_report_live_acceptance(tmp_path,monkeypatch):
    monkeypatch.setattr(bc,'ROOT',tmp_path)
    assert bc.main(['--mode','live']) == 1
    [p] = list(tmp_path.rglob('report.json'))
    report=json.loads(p.read_text())
    assert report['summary']['statuses']=={'BLOCKED':188,'DEFERRED_CONDITIONAL':4}
    assert not report['live_functional_acceptance']
    assert not report['production_admission_authorized']


def test_spec_pass_does_not_authorize_live(tmp_path,monkeypatch):
    monkeypatch.setattr(bc,'ROOT',tmp_path)
    assert bc.main(['--mode','spec'])==0
    [p]=list(tmp_path.rglob('report.json'))
    report=json.loads(p.read_text())
    assert report['summary']['statuses']=={'SPEC_PASS':192}
    assert not report['live_functional_acceptance']


def test_explicit_driver_admission_required():
    with pytest.raises(SystemExit): bc.main(['--mode','live','--driver','not_loaded:factory'])


def test_partial_selection_cannot_complete_gate(tmp_path,monkeypatch):
    monkeypatch.setattr(bc,'ROOT',tmp_path)
    assert bc.main(['--mode','spec','--endpoint','E01'])==0
    [p]=list(tmp_path.rglob('report.json'))
    assert not json.loads(p.read_text())['all_mandatory_selected_mode_pass']


def test_retained_evidence_must_exist_and_be_contained(tmp_path):
    e=ENDPOINTS['E01']; result=checker_fixture(e)
    p=tmp_path/'runtime/reports/checker/evidence.json'
    p.parent.mkdir(parents=True)
    p.write_text('{}')
    for obs in result['observations'].values():
        obs['evidence']='runtime/reports/checker/evidence.json'
    assert set(bc.retained_evidence(result,tmp_path).values())=={'runtime/reports/checker/evidence.json'}
    result['observations']['effect_count']['evidence']='runtime/reports/checker/missing.json'
    with pytest.raises(bc.ContractError,match='EVIDENCE_FILE_NOT_RETAINED'):
        bc.retained_evidence(result,tmp_path)
    result['observations']['effect_count']['evidence']=str(p.resolve())
    with pytest.raises(bc.ContractError,match='ABSOLUTE_EVIDENCE_LOCATOR'):
        bc.retained_evidence(result,tmp_path)
    outside=tmp_path/'outside.json';outside.write_text('{}')
    result['observations']['effect_count']['evidence']='runtime/reports/../../outside.json'
    with pytest.raises(bc.ContractError,match='EVIDENCE_FILE_NOT_RETAINED'):
        bc.retained_evidence(result,tmp_path)
