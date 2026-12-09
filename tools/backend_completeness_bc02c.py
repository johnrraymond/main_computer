"""BC02C test-first acceptance contract runner; never mounts routes or deploys services."""
from __future__ import annotations

import argparse
from datetime import datetime, timezone
import importlib
import json
from pathlib import Path
import re
import uuid

ROOT = Path(__file__).resolve().parents[1]
LEDGER = Path('pretty_docs/backend-completeness-bc02-oxf-contracts.json')
SCENARIOS = Path('pretty_docs/backend-completeness-bc02c-scenarios.txt')
FIELD = re.compile(r'([A-Za-z_][A-Za-z_0-9]*):([A-Za-z_][A-Za-z_0-9]*)(\[\])?(\?)?\Z')
MODES = ('spec', 'mock', 'stub', 'live')
OBSERVERS = {'independent_client', 'effect_owner', 'artifact_reader', 'process_inspector',
             'fixture_upstream', 'independent_oracle', 'resource_inspector', 'ledger_reader'}

class ContractError(ValueError):
    pass


class DriverUnavailable(Exception):
    """Driver explicitly does not implement this acceptance scenario."""
    pass


def require(condition, reason):
    if not condition:
        raise ContractError(reason)


def parse_fields(spec):
    if spec == '-':
        return 'none', {}
    if spec.startswith('binary body;'):
        return 'binary', {}
    kind = 'query' if spec.startswith('?') else 'json'
    fields = {}
    for part in spec.removeprefix('?').split(','):
        m = FIELD.fullmatch(part.strip())
        require(m is not None, 'BAD_FIELD_DESCRIPTOR')
        name, typ, array, optional = m.groups()
        require(name not in fields, 'DUPLICATE_FIELD_DESCRIPTOR')
        fields[name] = (typ, bool(array), bool(optional))
    return kind, fields


def same_json(a, b):
    """Strict comparison, including bool != 1; no NaN, no coercion."""
    try:
        return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)
    except (TypeError, ValueError):
        return False


def load_contracts(root=ROOT):
    ledger = json.loads((root / LEDGER).read_text(encoding='utf-8-sig'))
    cases = {}
    for line in (root / SCENARIOS).read_text(encoding='utf-8').splitlines():
        if not line.strip() or line.startswith('#'):
            continue
        endpoint, scenario, expected = line.split('|', 2)
        require(endpoint not in cases, 'DUPLICATE_SCENARIO')
        cases[endpoint] = {'endpoint_id': endpoint, 'scenario': scenario,
                           'expected': json.loads(expected)}
    endpoints = {e['id']: e for e in ledger['endpoints']}
    require(len(endpoints) == len(ledger['endpoints']), 'DUPLICATE_ENDPOINT_ID')
    require(set(endpoints) == set(cases), 'SCENARIO_COVERAGE_MISMATCH')
    return ledger, endpoints, cases


def validate_spec(ledger, endpoints, cases):
    require(ledger['schema'] == 'mc.backend-completeness.bc02.oxf-spec.v1', 'LEDGER_SCHEMA')
    ops = {x['id']: x for x in ledger['operations']}
    funcs = {x['id']: x for x in ledger['functions']}
    require(set(ops) == {f'O{i:02}' for i in range(1,137)}, 'OPERATION_COVERAGE')
    require(len(ops) == len(ledger['operations']), 'DUPLICATE_OPERATION')
    require(len(funcs) == len(ledger['functions']) == 104, 'FUNCTION_COVERAGE')
    require(len(endpoints) == 192, 'ENDPOINT_COVERAGE')
    require(len({(x['method'], x['path']) for x in endpoints.values()}) == len(endpoints), 'DUPLICATE_ROUTE')
    for e in endpoints.values():
        require(e['method'] in {'GET','POST','PUT','PATCH','DELETE'}, 'BAD_METHOD')
        require(e['path'].startswith('/api/backend/v1/'), 'BAD_PATH')
        require(e['function'] in funcs, 'MISSING_FUNCTION')
        require(e['id'] in funcs[e['function']]['endpoints'], 'FUNCTION_ENDPOINT_MISMATCH')
        require(set(e['operations']) <= set(ops), 'UNKNOWN_OPERATION')
        require(e['internal'] == e['path'].startswith('/api/backend/v1/internal/'), 'INTERNAL_ROUTE_MISMATCH')
        require(bool(e['owner']) and bool(e['purpose']), 'MISSING_OWNER_OR_PURPOSE')
        parse_fields(e['request']); parse_fields(e['result'])
        c = cases[e['id']]
        require(bool(c['scenario']) and isinstance(c['expected'], dict) and bool(c['expected']), 'MISSING_SCENARIO')
        require(same_json(c['expected'], c['expected']), 'INVALID_EXPECTATION_JSON')
    for o in ops.values():
        require(o['primary_function'] in funcs and o['primary_endpoint'] in endpoints, 'MISSING_PRIMARY_BINDING')
        require(set(o['functions']) <= set(funcs) and set(o['endpoints']) <= set(endpoints), 'DANGLING_OPERATION_LINK')
        require(o['primary_endpoint'] in o['endpoints'] and o['primary_function'] in o['functions'], 'PRIMARY_LINK_MISMATCH')
    for f in funcs.values():
        require(set(f['endpoints']) <= set(endpoints), 'DANGLING_FUNCTION_LINK')
    return {'operations': len(ops), 'functions': len(funcs), 'endpoints': len(endpoints),
            'mandatory_endpoints': sum(not e['conditional_only'] for e in endpoints.values()),
            'conditional_endpoints': sum(e['conditional_only'] for e in endpoints.values()),
            'internal_endpoints': sum(e['internal'] for e in endpoints.values())}


def validate_value(value, typ):
    # BC02A is a design-level ledger, not a complete JSON Schema. Do not
    # invent provider-specific nested schemas, enums or numerical limits here.
    if typ in {'Text','Id','Digest','Time'}:
        require(isinstance(value, str), 'EXPECTED_STRING')
        if typ == 'Id': require(bool(value.strip()), 'EMPTY_ID')
        if typ == 'Digest': require(re.fullmatch(r'[0-9a-f]{64}', value) is not None, 'BAD_DIGEST')
        if typ == 'Time':
            try:
                stamp = datetime.fromisoformat(value.replace('Z','+00:00'))
                require(stamp.utcoffset() is not None and 'T' in value, 'TIME_WITHOUT_OFFSET')
            except ValueError as exc:
                raise ContractError('BAD_TIME') from exc
    elif typ == 'Int': require(type(value) is int, 'EXPECTED_INT')
    elif typ == 'Bool': require(type(value) is bool, 'EXPECTED_BOOL')
    elif typ == 'Ref':
        require(isinstance(value, dict), 'EXPECTED_REF')
        require({'id','kind','authority','version'} <= value.keys(), 'INCOMPLETE_REF')
        require(all(isinstance(value[k],str) and value[k] for k in ('id','kind','authority','version')), 'INVALID_REF_IDENTITY')
        if 'sha256' in value: validate_value(value['sha256'], 'Digest')
    elif typ == 'Json': require(same_json(value, value), 'INVALID_JSON')
    # Other named types deliberately remain unresolved design-level types.
    else: require(value is not None and same_json(value, value), 'MISSING_OR_INVALID_NAMED_TYPE')


def validate_fields(spec, values):
    kind, fields = parse_fields(spec)
    require(isinstance(values, dict), 'EXPECTED_FIELD_OBJECT')
    if kind == 'binary':
        # A negotiated binary transport is verified via an independent byte
        # observation; this mapping is only its canonical driver metadata.
        require(type(values.get('size')) is int and values['size'] >= 0, 'MISSING_BINARY_SIZE')
        validate_value(values.get('sha256'), 'Digest')
        return
    require(set(values) <= set(fields), 'UNKNOWN_FIELDS')
    require({name for name, (_,_,opt) in fields.items() if not opt} <= set(values), 'MISSING_FIELDS')
    for name, value in values.items():
        typ, array, optional = fields[name]
        if value is None and optional: continue
        if array:
            require(isinstance(value, list), 'EXPECTED_ARRAY')
            for item in value: validate_value(item, typ)
        else: validate_value(value, typ)


ERRORS = {400:{'INVALID_REQUEST'}, 422:{'INVALID_SCHEMA'},
          401:{'AUTHENTICATION_REQUIRED','INVALID_CREDENTIAL','EXPIRED_CREDENTIAL'},
          403:{'FORBIDDEN'}, 404:{'NOT_FOUND'},
          409:{'CONFLICT','IDEMPOTENCY_CONFLICT','INVALID_TRANSITION','STALE_VERSION','RECONCILIATION_REQUIRED'},
          413:{'PAYLOAD_TOO_LARGE'},429:{'RESOURCE_LIMIT','RATE_LIMITED'},
          501:{'CAPABILITY_NOT_IMPLEMENTED'},503:{'DEPENDENCY_UNAVAILABLE','CAPABILITY_DISABLED'},
          502:{'UPSTREAM_FAILURE'},504:{'DEADLINE_EXCEEDED'}}


def validate_problem(exchange):
    status = exchange.get('status')
    problem = exchange.get('problem')
    require(isinstance(problem, dict), 'MISSING_PROBLEM')
    require({'code','message','request_id','operation_id','retryable'} <= problem.keys(), 'INCOMPLETE_PROBLEM')
    require(status in ERRORS and problem['code'] in ERRORS[status], 'STATUS_CODE_MISMATCH')
    require(type(problem['retryable']) is bool, 'INVALID_RETRYABLE')
    require(all(isinstance(problem[k], str) and problem[k] for k in ('message','request_id','operation_id')), 'BAD_PROBLEM_IDENTITY')
    require('data' not in exchange and 'response' not in exchange, 'ERROR_WITH_SUCCESS_PAYLOAD')


def validate_success(e, exchange, mode):
    require(exchange.get('status') in {200,201,202}, 'EXPECTED_SUCCESS_STATUS')
    if e['method'] == 'GET': require(exchange['status'] == 200, 'GET_SUCCESS_STATUS')
    require(exchange.get('endpoint_id') == e['id'], 'WRONG_ENDPOINT_EXCHANGE')
    require(exchange.get('method') == e['method'], 'WRONG_METHOD_EXCHANGE')
    require(isinstance(exchange.get('actual_path'),str) and exchange['actual_path'].startswith('/'), 'MISSING_BOUND_ROUTE')
    validate_fields(e['request'], exchange.get('request'))
    envelope = exchange.get('response')
    require(isinstance(envelope, dict), 'MISSING_RESPONSE_ENVELOPE')
    require({'request_id','operation_id','api_version','mode','data'} <= envelope.keys(), 'INCOMPLETE_ENVELOPE')
    require(envelope['mode'] == mode, 'MODE_MISMATCH')
    require(all(isinstance(envelope[k], str) and envelope[k] for k in ('request_id','operation_id','api_version')), 'BAD_ENVELOPE_IDENTITY')
    if mode == 'mock': require(bool(envelope.get('fixture_id')), 'MISSING_MOCK_FIXTURE_ID')
    else: require(not envelope.get('fixture_id'), 'MOCK_FIXTURE_IN_LIVE_RESPONSE')
    validate_fields(e['result'], envelope['data'])


def evaluate(e, case, result, mode):
    """Evaluate a trusted disposable test driver, not production self-attestation.

    Drivers must actually exercise the endpoint and observe independent effects.
    This evaluator cannot independently prove the honesty of a driver.
    """
    require(mode in {'mock','live','stub'}, 'INVALID_EXECUTION_MODE')
    require(isinstance(result, dict), 'BAD_DRIVER_RESULT')
    require(result.get('endpoint_id') == e['id'], 'WRONG_CASE_RESULT')
    require(result.get('mode') == mode, 'MODE_MISMATCH')
    require(result.get('scope') == 'isolated_disposable', 'UNSAFE_SCOPE')
    require(result.get('production_changes') is False, 'PRODUCTION_CHANGE_REPORTED')
    require(result.get('cleanup_verified') is True, 'CLEANUP_NOT_VERIFIED')
    protocol = result.get('protocol')
    require(isinstance(protocol,dict), 'MISSING_PROTOCOL')
    positive = protocol.get('valid')
    require(isinstance(positive,dict), 'MISSING_VALID_EXCHANGE')
    if mode == 'stub':
        require(positive.get('endpoint_id') == e['id'] and positive.get('method') == e['method'], 'WRONG_STUB_EXCHANGE')
        require(isinstance(positive.get('actual_path'),str) and positive['actual_path'].startswith('/'), 'MISSING_BOUND_ROUTE')
        validate_fields(e['request'], positive.get('request'))
        require(positive.get('status') in {501,503}, 'STUB_FABRICATED_SUCCESS')
        validate_problem(positive)
        expected = {'effect_count': 0, 'receipt_count': 0}
    else:
        validate_success(e, positive, mode)
        expected = case['expected']
    # A credential-exchange endpoint uses invalid credentials instead of
    # requiring pre-existing authentication; internal endpoints use an
    # ordinary application principal for the forbidden request.
    for name, statuses in [('malformed',{400,422,413}), ('unauthenticated',{401}), ('forbidden',{403,404})]:
        denial = protocol.get(name)
        require(isinstance(denial,dict) and denial.get('status') in statuses, f'{name.upper()}_NOT_DENIED')
        require(denial.get('endpoint_id') == e['id'] and denial.get('method') == e['method'], 'WRONG_NEGATIVE_EXCHANGE')
        require(denial.get('actual_path') == positive.get('actual_path'), 'NEGATIVE_ROUTE_MISMATCH')
        validate_problem(denial)
    observations = result.get('observations')
    require(isinstance(observations,dict), 'MISSING_OBSERVATIONS')
    expected = {**expected, 'negative_request_effect_count': 0}
    require(set(observations) == set(expected), 'OBSERVATION_COVERAGE_MISMATCH')
    for key, wanted in expected.items():
        observed = observations[key]
        require(isinstance(observed,dict), 'INVALID_OBSERVATION')
        require(observed.get('source') in OBSERVERS, 'NON_INDEPENDENT_OBSERVATION')
        require(isinstance(observed.get('evidence'),str) and bool(observed['evidence'].strip()), 'MISSING_OBSERVATION_EVIDENCE')
        require('value' in observed and same_json(observed['value'],wanted), f'ORACLE_MISMATCH:{key}')
    return True


def retained_evidence(result, root):
    """Require actual local evidence files for executed driver cases.

    This validates containment and presence, not the truth of evidence contents.
    Never serialize the raw driver payload into the aggregate report.
    """
    base = (root / 'runtime/reports').resolve()
    refs = {}
    for key, obs in result['observations'].items():
        locator = Path(obs['evidence'])
        require(not locator.is_absolute(), 'ABSOLUTE_EVIDENCE_LOCATOR')
        path = (root / locator).resolve()
        require(path.is_relative_to(base) and path.is_file(), 'EVIDENCE_FILE_NOT_RETAINED')
        refs[key] = path.relative_to(root.resolve()).as_posix()
    return refs


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=MODES, default='spec')
    parser.add_argument('--endpoint', action='append', default=[])
    parser.add_argument('--driver', help='Explicit trusted test module:factory; BC02B offers isolated mock/stub driver')
    parser.add_argument('--admit-disposable', action='store_true')
    parser.add_argument('--include-conditional', action='store_true')
    args = parser.parse_args(argv)
    ledger, endpoints, cases = load_contracts()
    counts = validate_spec(ledger,endpoints,cases)
    unknown = set(args.endpoint) - set(endpoints)
    if unknown: parser.error('Unknown endpoint ID(s): ' + ', '.join(sorted(unknown)))
    if args.driver and (args.mode == 'spec' or not args.admit_disposable):
        parser.error('A driver requires explicit non-spec mode and --admit-disposable')
    driver = None
    if args.driver:
        module, sep, factory = args.driver.partition(':')
        if not sep or not module or not factory: parser.error('Use module:factory')
        driver = getattr(importlib.import_module(module),factory)()
    outcomes = []
    selected = list(dict.fromkeys(args.endpoint)) if args.endpoint else list(endpoints)
    run_id = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:10]
    for eid in selected:
        e = endpoints[eid]
        evidence_refs = {}
        if args.mode == 'spec': status, reason = 'SPEC_PASS', 'Scenario and contract declared; no endpoint execution'
        elif e['conditional_only'] and not (args.include_conditional or eid in args.endpoint): status, reason = 'DEFERRED_CONDITIONAL','Requires explicit admission'
        elif driver is None: status, reason = 'BLOCKED','NO_TEST_DRIVER'
        else:
            try:
                result = driver.run_case(e, cases[eid], args.mode)
                if isinstance(result,dict) and result.get('driver_status') == 'BLOCKED':
                    raise DriverUnavailable()
                evaluate(e,cases[eid],result,args.mode)
                evidence_refs = retained_evidence(result, ROOT)
                status, reason = args.mode.upper()+'_PASS', 'Driver evidence evaluated; not production certification'
            except DriverUnavailable:
                status, reason = 'BLOCKED', 'SCENARIO_DRIVER_NOT_IMPLEMENTED'
            except ContractError as exc:
                # Only our fixed assertion codes, not raw request bodies or logs.
                status, reason = 'FAIL', str(exc)
            except Exception as exc:
                status, reason = 'FAIL', 'DRIVER_EXCEPTION:'+type(exc).__name__
        outcomes.append({'endpoint':eid,'status':status,'reason':reason,'conditional':e['conditional_only'], 'evidence_refs':evidence_refs})
    mandatory = [x for x in outcomes if not x['conditional']]
    expected_status = args.mode.upper()+'_PASS'
    full_mandatory = len(mandatory)==counts['mandatory_endpoints'] and all(x['status']==expected_status for x in mandatory)
    selected_pass = all(x['status'] in {expected_status,'DEFERRED_CONDITIONAL'} for x in outcomes)
    summary = {**counts,'selected':len(outcomes),'statuses':{s:sum(x['status']==s for x in outcomes) for s in sorted({x['status'] for x in outcomes})}}
    report = {'schema':'mc.backend-completeness.bc02c.acceptance.v1','run_id':run_id,'mode':args.mode,
              'summary':summary,'outcomes':outcomes,'selected_pass':selected_pass,
              'all_mandatory_selected_mode_pass':full_mandatory,
              'live_functional_acceptance':args.mode=='live' and full_mandatory,
              'production_admission_authorized':False,'weakness_closure_authorized':False}
    out = ROOT/'runtime/reports/backend-discovery/BC02C'/run_id/'report.json'
    out.parent.mkdir(parents=True,exist_ok=True)
    out.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('BC02C REPORT',out)
    print(json.dumps(summary,indent=2))
    return 0 if selected_pass else 1


if __name__=='__main__':
    raise SystemExit(main())
