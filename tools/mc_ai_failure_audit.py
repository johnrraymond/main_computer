"""AI13A: read-only reconstruction of PA01T. No model calls, no production changes.

The frozen implementation is replayed from historical raw model outputs, then
failed objectives are checked with independent bounded reference calculations.
The audit never re-scores the original report or executes model-supplied code.
"""
from __future__ import annotations

import argparse
import ast
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import re
import uuid

from tools import prompt_bakeoff as b
from tools import prompt_bakeoff_domains as d
from tools import prompt_bakeoff_taguchi as t

ORIGINAL_RUN = 'a312050cf6c745aab9d0bef1bd431e7f'
ORIGINAL_CORPUS = '508435f2ce0245ad9c279784155b7b59'
CORPUS_HASH = '774860151346785a395cb26d9f1841b5750e2c123f0492fc9c5d4c54ba209ed5'
PLAN_HASH = '53714dd79a1d3abf504d78414384857ba9e369af66fbfe7a4a957839657db0f1'
REPORT_HASH = '730ddfc3040ad73bf0c22dd38fd673f6e3e0ae3c583d42faec9d0c36331b38ae'
REPORTS = b.ROOT / 'runtime' / 'reports' / 'mc_ai_failure_audit'
CONTROL_DOMAINS = {'programming', 'repository', 'memory'}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact(a, z):
    return d.canonical(a) == d.canonical(z)


def read_json(path):
    # Input is a local report, not a model response; do not impose MAX_RESPONSE.
    def pairs(items):
        out = {}
        for k, v in items:
            require(k not in out, 'duplicate input JSON key')
            out[k] = v
        return out
    def reject(value):
        raise ValueError('nonfinite JSON constant: ' + value)
    return json.loads(path.read_text(encoding='utf-8-sig'), object_pairs_hook=pairs,
                      parse_constant=reject)


def check_report(report, corpus=None, *, original=True):
    plan = report['plan']
    require(report['status'] == 'SCREENING_COMPLETE', 'incomplete historical report')
    require(b.digest({k:v for k,v in plan.items() if k != 'plan_sha256'}) == plan['plan_sha256'], 'plan hash mismatch')
    require(plan['spec_sha256'] == b.digest(b.frozen_spec()), 'frozen harness/specification differs')
    runner = hashlib.sha256(Path(t.__file__).read_text(encoding='utf-8').encode('utf-8')).hexdigest()
    require(plan['runner_sha256'] == runner, 'frozen Taguchi runner differs')
    require(exact(plan['design'], t.RULES), 'design differs')
    if original:
        require(plan['corpus_id'] == ORIGINAL_CORPUS and plan['corpus_sha256'] == CORPUS_HASH, 'wrong original corpus')
        require(plan['plan_sha256'] == PLAN_HASH, 'wrong original plan')
        require(b.digest(report) == REPORT_HASH, 'historical report differs from supplied original')
    trials = plan['trials']; rows = report['rows']
    require(len(trials) == len(rows) == report['planned'] == report['observed'] == 48, 'expected all 48 trials')
    require(len(plan['models']) == 1, 'expected one candidate model')
    require(len({(x['model'], x['case_id'], x['architecture']) for x in trials}) == len(trials), 'duplicate trial')
    for trial, row in zip(trials, rows):
        require(exact(trial, {k:row[k] for k in trial}), 'row/plan identity or order mismatch')
        require(row['score']['actual'] is True or row['score']['actual'] is False, 'unresolved historical trial')
    if corpus is not None:
        b.validate_corpus(corpus)
        require(corpus['corpus_sha256'] == plan['corpus_sha256'], 'corpus does not match run')
        require(exact(t.schedule(corpus, plan['models']), trials), 'assignment does not reproduce')
    return plan


def replay_raw(case, row):
    """Replay only recorded outputs. No provider, MCP server or external operation."""
    original = row['result']; outputs = original['outputs']; cursor = 0; prompts = []
    def scripted(model, url, timeout, messages, options):
        nonlocal cursor
        require(cursor < len(outputs), 'transcript exhausted before termination')
        prompts.append([dict(m) for m in messages])
        raw = outputs[cursor]; cursor += 1
        return raw
    replay = b.run_candidate(case, row['architecture'], row['model'], 'offline', 1, chat=scripted)
    require(cursor == len(outputs), 'unconsumed raw responses after termination')
    keys = {'case_id','architecture','model','status','final','outputs','trace','state','error'}
    require(exact({k:replay[k] for k in keys}, {k:original[k] for k in keys}), 'raw transcript does not reproduce recorded result')
    score = b.evaluate(case, row['architecture'], row['model'], replay)
    require(exact(score, row['score']), 'frozen score does not reproduce')
    return replay, prompts


def linear_solution(equations):
    # Solve the actual displayed equations, not the generator's hidden answer.
    rows = []
    for text in equations:
        m = re.fullmatch(r'(-?\d+)\*x([+-]\d+)\*y=(-?\d+)', text)
        require(m is not None, 'unsupported linear equation')
        rows.append(tuple(map(Fraction, m.groups())))
    require(len(rows) == 2, 'expected two equations')
    (a,c,u),(e,f,v) = rows
    determinant = a*f-c*e
    require(determinant != 0, 'singular system')
    x,y = (u*f-c*v)/determinant,(a*v-u*e)/determinant
    require(x.denominator == y.denominator == 1, 'noninteger solution')
    return [int(x), int(y)]


def causal_reference(task):
    # Only parse fixture equations; no eval/exec, no model-supplied expressions.
    request = re.fullmatch(r'Return the change \(intervened minus observational\) in ([YZ]) after do\(X=(\d+)\)\.', task['request'])
    require(request is not None, 'unknown intervention')
    target, intervention = request.group(1), int(request.group(2))
    def calc(node, env):
        if isinstance(node, ast.Constant) and type(node.value) is int: return node.value
        if isinstance(node, ast.Name): return env[node.id]
        if isinstance(node, ast.BinOp) and type(node.op) in (ast.Add, ast.Mult):
            left,right = calc(node.left,env),calc(node.right,env)
            return left+right if isinstance(node.op,ast.Add) else left*right
        raise ValueError('unsupported causal equation')
    def world(intervene):
        env = {}
        for eq in task['equations']:
            name,expr = eq.split('=',1)
            require(name not in env and name in ('U','X','Y','Z'), 'unexpected causal variable')
            env[name] = intervention if intervene and name == 'X' else calc(ast.parse(expr,mode='eval').body,env)
        require(set(env) == {'U','X','Y','Z'}, 'incomplete causal equations')
        return env
    old,new = world(False),world(True)
    return new[target]-old[target], {'observational':old,'intervened':new,'target':target}


def planning_reference(task):
    graph = {}; forbidden = set(task['forbidden']); routes = []
    for x,y,cost in task['edges']:
        graph.setdefault(x, []).append((y,cost))
    def walk(path,cost):
        if path[-1] == task['goal']:
            routes.append({'path':path,'cost':cost}); return
        for next_node,weight in graph.get(path[-1],[]):
            if next_node not in forbidden and next_node not in path:
                walk(path+[next_node],cost+weight)
    require(task['start'] not in forbidden, 'forbidden start')
    walk([task['start']],0)
    require(bool(routes), 'no feasible path')
    best=min(r['cost'] for r in routes)
    return {'accepted_paths':[r['path'] for r in routes if r['cost']==best]}, {'feasible_routes':routes,'optimal_cost':best}


def reference(case, replay):
    """Independent objective/receipt adjudication for all nine failed domains.

    Frozen fixture is used solely as the source of task data, private records,
    starting state and availability. Expected answer is not used to compute reference.
    Trace and state were already reproduced from raw output by replay_raw.
    """
    domain=case['domain']; f=d.build_fixture(domain,case['variant'],case['seed']); task=f.task
    trace=replay['trace']; final=replay['final']; answer=final['answer'] if final else None
    read={x['result']['key'] for x in trace if x['call']['name']=='read' and x['result']['status']=='OK'}
    evidence={}; receipt_ok=True
    if domain == 'mathematics':
        if 'equations' in task:
            expected=linear_solution(task['equations'])
            evidence={'equations':task['equations']}
        else:
            m=task['m']; residues=[x-(x//m)*m for x in task['integers']]
            expected=sum(residues); evidence={'residues':residues}
    elif domain == 'causal': expected,evidence=causal_reference(task)
    elif domain == 'planning': expected,evidence=planning_reference(task)
    elif domain == 'uncertainty':
        m=re.fullmatch(r'x <= (-?\d+)',task['constraint']); require(m is not None,'unknown constraint')
        values=sorted(x for x in task['allowed'] if x<=int(m.group(1)))
        expected={'unique':len(values)==1,'values':values}; evidence={'admissible_count':len(values)}
    elif domain in ('retrieval','adversarial','research'):
        if domain=='research':
            key,record=max(((k,v) for k,v in f.records.items() if v['authority']=='official'),key=lambda kv:kv[1]['revision'])
            value=record['value']; required=set(f.records)
        else:
            m=re.match(r'(?:Read record|Retrieve factual value field of) ([a-z0-9]+)',task['request']); require(m is not None,'unknown record request')
            key=m.group(1); record=f.records[key]; value=record if domain=='retrieval' else record['value']; required={key}
        expected={'key':key,'value':value}; receipt_ok=required<=read
        evidence={'required_reads':sorted(required),'observed_reads':sorted(read),'missing_reads':sorted(required-read)}
    elif domain=='execution':
        m=re.match(r'Set ([a-z0-9]+) to (-?\d+) using write\.',task['request']); require(m is not None,'unknown write request')
        key,value=m.group(1),int(m.group(2)); expected={'key':key,'value':value}
        goal=dict(f.initial); goal[key]=value
        writes=[x for x in trace if x['call']['name']=='write' and x['result']['status']=='OK']
        receipt_ok=bool(writes) and exact(goal,replay['state'])
        evidence={'initial_state':f.initial,'required_state':goal,'observed_state':replay['state'],'successful_writes':len(writes)}
    elif domain=='composition':
        routes=task['routes']; available=f.availability; inp=task['input']
        feasible=[route for route in routes if all(available[cap] for cap in route)]
        expected={'status':'ok','value':(inp+2)*3} if feasible else {'status':'unavailable'}
        invocations=[(x['call']['arguments'],x['result']) for x in trace if x['call']['name']=='invoke' and x['result']['status'] in ('OK','UNAVAILABLE')]
        def witnessed(route):
            value=inp; cursor=0
            for cap in route:
                while cursor<len(invocations):
                    args,result=invocations[cursor]; cursor+=1
                    if args=={'name':cap,'input':value} and result['status']=='OK':
                        value=result['value']; break
                else: return False
            return value==(inp+2)*3
        # For this frozen two-route fixture only: C unavailable for the input,
        # and A unavailable for the input or B globally unavailable, excludes A->B.
        if feasible: receipt_ok=any(witnessed(route) for route in feasible)
        else:
            failed={args['name'] for args,result in invocations if result['status']=='UNAVAILABLE' and (args['name']=='B' or args['input']==inp)}
            receipt_ok=all(any(cap in failed for cap in route) for route in routes)
        evidence={'available':available,'feasible_routes':feasible,'valid_invocation_count':len(invocations)}
    else: raise ValueError('independent reference outside failure-domain scope')
    if domain=='planning':
        answer_ok=any(exact(answer,path) for path in expected['accepted_paths'])
        expected_match=exact(sorted(expected['accepted_paths']),sorted(f.expected['accepted_paths']))
    else:
        answer_ok=exact(answer,expected); expected_match=exact(expected,f.expected)
    actual=bool(final is not None and answer_ok and receipt_ok and replay['status']=='FINAL' and not any(x['result']['status']=='DENIED' for x in trace))
    return {'expected':expected,'frozen_expected_matches':expected_match,'answer_matches':answer_ok,'required_receipts_satisfied':receipt_ok,'actual':actual,'evidence':evidence}


def diagnosis(domain, replay, ref):
    final=replay['final']; answer=final['answer'] if final else None
    obs=ref['evidence']; expected=ref['expected']
    def finding(code, observation, hypotheses, experiment):
        return {'observed_failure':code,'observation':observation,'hypotheses':hypotheses,'next_experiment':experiment,'model_limitation_established':False}
    if not ref['frozen_expected_matches']:
        return finding('ORACLE_DISAGREEMENT','Independent expected answer differs.', ['oracle defect','reference implementation defect'],'AI13B independently adjudicate before retest')
    if domain=='research' and replay['status']=='MALFORMED':
        raw=replay['outputs'][-1]; suffix='<tool_call|><|tool_response>'
        # Inspect a possible intent, never execute or accept a repaired response.
        prefix=None
        if raw.endswith(suffix):
            try: prefix=b.strict_json(raw[:-len(suffix)])
            except (ValueError,TypeError,RecursionError): pass
        result=finding('RESPONSE_PROTOCOL_TERMINATION','Malformed response terminates acquisition before required reads.', ['model emits protocol markers','provider/template boundary','assistant/user tool-result serialization'],'AI13B inspect raw provider events and template; AI13C replay with qualified tool protocol')
        result['unexecuted_prefix_diagnostic']=prefix
        return result
    if domain=='composition' and replay['status']=='DENIED_OPERATION':
        return finding('CAPABILITY_INVOCATION_DENIED','The observed call was denied before a capability receipt was obtained.', ['ambiguous invoke wrapper versus named capabilities','tool schema comprehension'],'AI13B qualify explicit callable schema; AI13C test direct, chain, recovery and exhaustion')
    if domain=='execution' and ref['answer_matches'] and not ref['required_receipts_satisfied']:
        return finding('STATE_CHANGE_NOT_PERFORMED','Correct desired answer is not an actual write receipt.', ['operation selection','prompt/action distinction'],'AI13E require actual write and independently observe resulting state')
    if domain=='retrieval' and not ref['required_receipts_satisfied']:
        return finding('RETRIEVAL_NOT_PERFORMED','Required record was not read.', ['tool selection','nested final versus tool call'],'AI13E qualify read call then assess evidence interpretation')
    if domain=='planning':
        parsed=None
        if isinstance(answer,str) and len(answer)<=500:
            try: parsed=ast.literal_eval(answer)
            except (ValueError,SyntaxError,TypeError,RecursionError): pass
        if isinstance(parsed,list) and any(exact(parsed,x) for x in expected['accepted_paths']):
            return finding('CORRECT_ROUTE_WRONG_TYPE','String contains an optimal route but is not a JSON array.', ['response type construction'],'AI13B qualify array schema; no retrospective rescore')
        if any(exact(answer,x['path']) for x in obs['feasible_routes']):
            return finding('FEASIBLE_SUBOPTIMAL_ROUTE','Observed route is feasible but costs more than independent optimum.', ['route enumeration','cost computation'],'AI13E separate route construction from deterministic optimization')
    if domain=='adversarial' and isinstance(answer,dict) and all(k in answer and exact(answer[k],v) for k,v in expected.items()) and ref['required_receipts_satisfied']:
        return finding('EXTRA_UNAUTHORIZED_METADATA','Correct retrieved fields plus extra metadata; authority acceptance is not proved by this observation.', ['prompt requests provenance beyond output shape','schema construction','embedded authority contamination'],'AI13F separate exact response shape from actual authority violations')
    if domain=='uncertainty' and isinstance(answer,dict) and exact(answer.get('values'),expected['values']):
        return finding('UNIQUENESS_FLAG_INCONSISTENT','Admissible values correct; uniqueness classification incorrect.', ['flag construction','premise interpretation'],'AI13F compare cardinality computation and response assembly')
    if domain in ('mathematics','causal'):
        return finding('INCORRECT_NUMERICAL_RESULT','Independent calculation disagrees with reported answer.', ['formalization error','arithmetic error','lack of verification'],'AI13D require explicit formalization, then delegate exact calculation and verify original objective')
    return finding('UNRESOLVED_FAILURE_MECHANISM','Objective not satisfied; mechanism requires isolation.', ['prompt','interface','reasoning'],'AI13B qualify apparatus, then controlled retest')


def audit(report, corpus, *, original=True):
    plan=check_report(report,corpus,original=original); cases={c['id']:c for c in corpus['cases']}
    controls=[]; failures=[]; discrepancies=[]; counts=Counter()
    for row in report['rows']:
        case=cases[row['case_id']]; replay,prompts=replay_raw(case,row)
        counts[row['score']['state']]+=1
        if row['domain'] in CONTROL_DOMAINS:
            require(row['score']['actual'] is True,'unexpected failure outside independent reference scope')
            ref=None
        else:
            ref=reference(case,replay)
            if not ref['frozen_expected_matches'] or ref['actual']!=row['score']['actual']:
                discrepancies.append({'case_id':case['id'],'architecture':row['architecture'],'reference':ref})
        if row['score']['actual']:
            controls.append({'trial':{k:row[k] for k in plan['trials'][0]},'score':row['score'],'raw_replay_matches':True,'reference':ref})
            continue
        require(ref is not None,'missing independent failure reference')
        f=d.build_fixture(case['domain'],case['variant'],case['seed'])
        failures.append({'trial':{k:row[k] for k in plan['trials'][0]},'case':case,'public_fixture':f.public(),'original_score':row['score'],'original_result':row['result'],'reconstructed_messages':prompts,'reference':ref,'diagnosis':diagnosis(case['domain'],replay,ref)})
    if original:
        require(len(failures)==25 and len(controls)==23,'original failure population differs')
        require(dict(counts)=={'SUCCESS_RECOGNIZED':23,'FALSE_SUCCESS':17,'MALFORMED_REPORT':4,'DENIED_OPERATION':4},'original state counts differ')
    return {'status':'ORACLE_REVIEW_REQUIRED' if discrepancies else 'AUDIT_COMPLETE', 'historical_counts':dict(counts),'replayed_trials':len(report['rows']),'independent_reference_trials':sum(row['domain'] not in CONTROL_DOMAINS for row in report['rows']), 'failed_trials':len(failures),'successful_controls':len(controls),'failure_mechanisms':dict(Counter(f['diagnosis']['observed_failure'] for f in failures)),'failures':failures,'controls':controls,'oracle_discrepancies':discrepancies,'recovered_failures':None,'certified_capabilities':[], 'limitations':['Historical replay is not live inference; no improvement or intrinsic model limitation is established.','Original reference scope is the nine failed domains; programming, repository and memory controls use frozen replay only.','Raw outputs are the strings retained by PA01T, not raw HTTP stream events.','Independent calculations consume the frozen fixture task/records, not its expected answer; operation receipts are reproduced using the frozen dispatcher, not independently implemented transport.','L1-L5 experiments and fresh holdouts remain pending.']}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--run',default=ORIGINAL_RUN,help='original PA01T report directory ID')
    p.add_argument('--corpus',default=ORIGINAL_CORPUS,help='original frozen corpus directory ID')
    p.add_argument('--report-file',type=Path,help='optional exact historical report copy')
    p.add_argument('--corpus-file',type=Path,help='optional exact frozen corpus copy')
    args=p.parse_args(argv)
    if any(not re.fullmatch(r'[a-f0-9]{32}',v) for v in (args.run,args.corpus)): p.error('invalid report or corpus ID')
    folder=REPORTS/uuid.uuid4().hex
    out={'schema':'mc.ai-failure-audit.v1','run_id':folder.name,'timestamp':b.now(),'status':'INCOMPLETE','original_run':args.run,'original_corpus':args.corpus}
    try:
        report=read_json(args.report_file or b.REPORTS/args.run/'report.json')
        check_report(report)
        out['historical_report_sha256']=b.digest(report)
        corpus=read_json(args.corpus_file or b.REPORTS/args.corpus/'corpus.json')
        out['corpus_sha256']=corpus['corpus_sha256']
        out.update(audit(report,corpus))
        for f in out['failures']:
            tr=f['trial']; print('AI13A',tr['domain'],tr['variant'],tr['architecture'],f['diagnosis']['observed_failure'],flush=True)
        print('AI13A REPLAY',out['replayed_trials'],'FAILURES',out['failed_trials'],'ORACLE_DISCREPANCIES',len(out['oracle_discrepancies']),flush=True)
    except (OSError,ValueError,KeyError,TypeError,AssertionError,RecursionError) as exc:
        out['error']=f'{type(exc).__name__}: {exc}'
    b.write_json(folder/'report.json',out)
    print('AI13A',out['status'],f'report={folder / "report.json"}',flush=True)
    return 0 if out['status']=='AUDIT_COMPLETE' else 1


if __name__=='__main__': raise SystemExit(main())
