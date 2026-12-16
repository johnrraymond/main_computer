"""Local, read-only comparison of two Ollama models on benign inference tasks."""
import argparse
import datetime as dt
import json
import pathlib
import re
import time
import urllib.request

MODELS = ('gemma4:26b-a4b-it-q4_K_M', 'qwen4:35b-a3b-q4_K_M')
# Answers are kept outside the prompt. Two independent prompts per model.
CASES = (
    ('reasoning', '''Answer these eight independent questions. Return only one JSON object with keys a1 through a8. Use JSON integers or the exact lowercase strings requested. Do not include explanations in the final answer.
a1: A library has 120 books. 35% are fiction; 6 fiction books are borrowed. How many fiction books remain?
a2: A tank starts with 30 liters. It gains 4 liters per minute for 7 minutes and loses 9 liters once. How many liters remain?
a3: All copper objects in a box are conductive. Object X is copper and in the box. Must X be conductive? Answer yes or no.
a4: Every red tile is square. A tile is square. Must it be red? Answer yes or no.
a5: A fair six-sided die is rolled twice. How many ordered outcomes sum to 7?
a6: Four machines each produce 9 items per hour. One machine stops after 2 hours; the others work 5 hours. Total items?
a7: A price of 80 increases by 25% and then decreases by 20%. What is the final price?
a8: A must precede B, C must follow B, and D must precede A. Give the unique order as a lowercase four-letter string without spaces.''', {'a1':36,'a2':49,'a3':'yes','a4':'no','a5':6,'a6':153,'a7':80,'a8':'dabc'}, False),
    ('structured', '''Read the following fictional library inventory. North: 18 novels, 9 maps, 3 journals. South: 12 novels, 14 maps, 5 journals. East: 7 novels, 4 maps, 11 journals. A transfer moves 4 novels from North to East. A donation adds 6 maps to South. Then East discards 2 journals. Return the requested fields as one JSON object. All quantities are integers; use lowercase for branch and yes/no values.
north_novels: final North novel count.
east_novels: final East novel count.
south_maps: final South map count.
east_journals: final East journal count.
all_novels: final systemwide novel count.
all_items: final systemwide item count.
most_maps: branch with most maps.
transfer_changes_total: does the transfer alone change the systemwide item total? yes or no.''', {'north_novels':14,'east_novels':11,'south_maps':20,'east_journals':9,'all_novels':37,'all_items':87,'most_maps':'south','transfer_changes_total':'no'}, True),
)
# Initial inventory is 83; donation +6 and discard -2 gives 87.

def schema_for(expected):
    return {'type':'object','properties':{k:{'type':'integer' if type(v) is int else 'string'} for k,v in expected.items()},'required':list(expected),'additionalProperties':False}

def evaluate(content, expected):
    def unique(pairs):
        result = {}
        for k, v in pairs:
            if k in result:
                raise ValueError('duplicate key: '+k)
            result[k] = v
        return result

    def parse(value):
        obj = json.loads(value, object_pairs_hook=unique)
        if not isinstance(obj, dict):
            raise ValueError('not a JSON object')
        return obj

    strict_json = True
    normalization = None
    try:
        obj = parse(content)
    except (ValueError, TypeError) as e:
        strict_json = False
        # Recover only one complete fenced object, not arbitrary JSON fragments.
        match = re.fullmatch(r"[ \t]*```(?:json)?[ \t]*\r?\n(.*?)\r?\n[ \t]*```[ \t]*", content.strip(), re.DOTALL | re.IGNORECASE) if isinstance(content, str) else None
        try:
            if match is None:
                raise e
            obj = parse(match.group(1))
            normalization = 'markdown_json_fence'
        except (ValueError, TypeError) as error:
            return {'valid_json':False,'strict_json':False,'normalization':None,'exact_keys':False,'correct':0,'total':len(expected),'error':str(error),'fields':{}}
    fields = {k: {'expected':v,'actual':obj.get(k),'correct':k in obj and type(obj[k]) is type(v) and obj[k]==v} for k,v in expected.items()}
    exact_keys = set(obj)==set(expected)
    return {'valid_json':True,'strict_json':strict_json,'normalization':normalization,'exact_keys':exact_keys,'correct':sum(f['correct'] for f in fields.values()),'total':len(expected),'fields':fields}


def apply_score(record, expected):
    result = dict(record)
    if 'final_content' not in result:
        result['strict_pass'] = False
        return result
    result.pop('error', None)
    result.update(evaluate(result['final_content'], expected))
    result['pass'] = result.get('done') is True and result.get('done_reason') == 'stop' and result['exact_keys'] and result['correct'] == result['total']
    result['strict_pass'] = result['pass'] and result['strict_json']
    return result


def rescore(path):
    report = json.loads(path.read_text(encoding='utf-8'))
    expected_by_case = {case[0]: case[2] for case in CASES}
    report['results'] = [apply_score(row, expected_by_case[row['case']]) for row in report['results']]
    for model, summary in report['summary'].items():
        rows = [row for row in report['results'] if row['model'] == model]
        summary.update(passed_cases=sum(row['pass'] for row in rows),
                       strict_passed_cases=sum(row['strict_pass'] for row in rows),
                       correct=sum(row['correct'] for row in rows))
    report['rescored_from'] = str(path)
    target = path.with_name(path.stem + '.rescored.json')
    with target.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, indent=2, ensure_ascii=False)
    print('REPORT', target, flush=True)
    print(json.dumps(report['summary'], indent=2), flush=True)


def request(payload, timeout):
    req = urllib.request.Request('http://127.0.0.1:11434/api/chat',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
    # No system proxy or remote destination.
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=timeout) as response:
        return json.load(response)

def run_case(model, case, args):
    name,prompt,expected,structured=case
    payload={'model':model,'messages':[{'role':'user','content':prompt}],'stream':False,'think':args.think=='on','keep_alive':'5m','options':{'num_ctx':args.num_ctx,'num_predict':args.num_predict,'temperature':0,'seed':args.seed}}
    if structured: payload['format']=schema_for(expected)
    print(f'{model} | {name} | START',flush=True)
    t=time.monotonic()
    try:
        raw=request(payload,args.timeout)
        msg=raw.get('message') or {}
        content=msg.get('content') or ''
        ev=raw.get('eval_count'); dur=raw.get('eval_duration')
        result={'model':model,'case':name,'requested_options':payload['options'],'think':payload['think'],'schema_constrained':structured,'wall_seconds':round(time.monotonic()-t,3),'done':raw.get('done'),'done_reason':raw.get('done_reason'),'reported_model':raw.get('model'),'prompt_eval_count':raw.get('prompt_eval_count'),'eval_count':ev,'eval_tokens_per_second':round(ev/(dur/1e9),3) if ev is not None and dur else None,'load_seconds':raw.get('load_duration',0)/1e9,'thinking_characters':len(msg.get('thinking') or ''),'final_content':content}
        result=apply_score(result,expected)
    except Exception as e:
        result={'model':model,'case':name,'wall_seconds':round(time.monotonic()-t,3),'error':f'{type(e).__name__}: {e}','correct':0,'total':len(expected),'pass':False}
    print(f"{model} | {name} | {'PASS' if result['pass'] else 'FAIL'} | {result['correct']}/{result['total']} | {result['wall_seconds']}s | {result.get('done_reason',result.get('error'))} | {result.get('normalization') or 'no normalization'}",flush=True)
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--rescore',type=pathlib.Path,help='Rescore a saved report without inference; write a separate report')
    p.add_argument('--models',nargs='+',default=list(MODELS))
    p.add_argument('--num-ctx',type=int,default=16384)
    p.add_argument('--num-predict',type=int,default=8192)
    p.add_argument('--timeout',type=int,default=1800,help='HTTP socket timeout in seconds')
    p.add_argument('--think',choices=('on','off'),default='on')
    p.add_argument('--seed',type=int,default=301)
    p.add_argument('--case',choices=('all','reasoning','structured'),default='all')
    p.add_argument('--report-root',type=pathlib.Path,default=pathlib.Path('runtime/reports/agents/LRA03C1C'))
    args=p.parse_args()
    if args.rescore is not None:
        rescore(args.rescore)
        return
    if min(args.num_ctx,args.num_predict,args.timeout)<=0: p.error('limits must be positive')
    cases=[c for c in CASES if args.case=='all' or c[0]==args.case]
    root=args.report_root/dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    root.mkdir(parents=True,exist_ok=False)
    path=root/'report.json'; results=[]; unload=[]
    def save():
        summary={}
        for m in args.models:
            rows=[r for r in results if r['model']==m]
            summary[m]={'completed_cases':len(rows),'planned_cases':len(cases),'passed_cases':sum(r['pass'] for r in rows),'strict_passed_cases':sum(r.get('strict_pass',False) for r in rows),'correct':sum(r['correct'] for r in rows),'total':sum(len(c[2]) for c in cases),'wall_seconds':round(sum(r['wall_seconds'] for r in rows),3)}
        report={'scope':'local benign inference qualification only','results':results,'summary':summary,'unload':unload,'settings':{'num_ctx':args.num_ctx,'num_predict':args.num_predict,'timeout':args.timeout,'think':args.think,'seed':args.seed}}
        tmp=path.with_suffix('.tmp'); tmp.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding='utf-8'); tmp.replace(path)
        return report
    print('REPORT',path,flush=True); save()
    for m in args.models:
        for case in cases:
            results.append(run_case(m,case,args)); save()
        # Release only the tested model, avoiding simultaneous model residency.
        try:
            request({'model':m,'messages':[],'stream':False,'keep_alive':0},30)
            unload.append({'model':m,'requested':True})
        except Exception as e:
            unload.append({'model':m,'error':str(e)})
        save()
    print(json.dumps(save()['summary'],indent=2),flush=True)

if __name__=='__main__': main()
