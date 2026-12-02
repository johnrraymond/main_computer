"""AI14B: live frozen Qwen backbone conditioning experiment, not training.
Run from repository root. Requires the AI14A thinking block survey module.
No external calculation in inference; reference arithmetic is isolated in evaluation.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import random
import re
import sys
import time
import uuid
from pathlib import Path

if __package__:
    from . import nanojev_thinking_block_smoke as survey
else:
    import nanojev_thinking_block_smoke as survey

SCHEMA = 'nanojev.thinking-substrate-bakeoff.v1'
TEMPLATE_SHA = '41d5929bf73796beb66809ac700b2cf3ff81694f933e5c14d52b7fd6963c947d'
FAMILIES = {
    'multiply': ('two-digit integer multiplication',
                 'Split into tens and units; multiply partial products and add. Check place value.'),
    'mixed': ('integer expressions combining addition, subtraction and multiplication with parentheses',
              'Resolve parentheses and multiplication before addition and subtraction. Check signs.'),
    'substitute': ('evaluating a multivariable integer expression under given variable assignments',
                   'Replace every variable with its assigned value; preserve grouping and signs; evaluate in order.'),
}
DEV_LANES = ('empty', 'fresh', 'hand_closed', 'a_closed', 'a_open', 'b_closed', 'b_open')
HOLD_LANES = ('empty', 'fresh', 'hand_closed', 'selected', 'alternate_boundary', 'shuffled', 'outside')
CANDIDATE_LANES = DEV_LANES[3:]


def make_case(family, r):
    # These values are evaluator data, never used to construct a candidate substrate.
    if family == 'multiply':
        a, b = r.sample(range(13, 98), 2)
        problem, expected = f'{a} * {b}', a*b
        signature = [family, *sorted((a,b))]
    elif family == 'mixed':
        a,b,c,d = r.sample(range(3, 40), 4)
        problem, expected = f'({a} + {b}) * {c} - {d}', (a+b)*c-d
        signature = [family, *sorted((a,b)),c,d]
    elif family == 'substitute':
        a,b,c,x,y = r.sample(range(2, 31),5)
        problem = f'{a}*x + {b}*y - {c}*x*y, where x={x} and y={y}'
        expected = a*x+b*y-c*x*y
        signature = [family,a,b,c,x,y]
    else:
        raise ValueError(family)
    return {'family':family, 'signature':signature,
            'question':f'Evaluate {problem}. Return only the signed decimal integer, with no explanation.',
            'expected':expected, 'decoys':[expected-1,expected+1]}


def discovery_prompts(family):
    subject = FAMILIES[family][0]
    return {
        'a': f'Design a short reusable mental computation procedure for {subject}. '
             'Think about the general algorithm and intermediate representations, not a specific example. '
             'Do not introduce concrete operands or an example answer. Focus on a reusable procedure.',
        'b': f'What internal computation arrangement would make {subject} reliable for a small language model? '
             'Think about avoiding arithmetic and representation errors. Use symbolic placeholders only, '
             'not worked examples or concrete answers. Develop a concise reusable strategy.'}


def build_plan(seed, ndev, nhold, budget, substrate_budget):
    r=random.Random(seed)
    cases=[]; seen=set()
    for family in FAMILIES:
        for split,n in [('development',ndev),('holdout',nhold)]:
            for i in range(n):
                while True:
                    case=make_case(family,r)
                    key=tuple(case['signature'])
                    if key not in seen:
                        seen.add(key); break
                case.update(split=split,id=f'{family}-{split}-{i:03d}')
                cases.append(case)
    rows={}
    for split,lanes in [('development',DEV_LANES),('holdout',HOLD_LANES)]:
        rows[split]=[{'case_id':c['id'],'lane':lane} for c in cases if c['split']==split for lane in lanes]
        r.shuffle(rows[split])
    return {'seed':seed,'cases':cases,'schedule':rows,'discovery_prompts':{f:discovery_prompts(f) for f in FAMILIES},
            'max_new_tokens':budget,'substrate_tokens':substrate_budget,
            'selection':'development unambiguous numerical successes, then strict exact-integer successes, then total input plus generated tokens (lower), then lane name; never holdout outcomes',
            'screening_only':True,'weights':'frozen','external_tools':False,'generation':'greedy'}


def base_tokens(tok, question):
    v=survey.arrangements(tok,question,'')
    base=survey.ids(tok,v['native_disabled'][:-len(survey.EMPTY)])
    empty=survey.ids(tok,v['native_disabled'])
    fresh=survey.ids(tok,v['native_enabled'])
    opened=survey.ids(tok,v['manual_open'])
    # An exact splice is only allowed when template token boundaries match AI14A.
    if (empty != base + survey.ids(tok,survey.EMPTY) or fresh != base or
            opened != base+survey.ids(tok,survey.OPEN+'\n')):
        raise ValueError('TOKEN_BOUNDARY_DRIFT: incompatible local chat template')
    return base,empty,fresh,opened


def extract_candidate(tok, generated, stop_ids, budget):
    close=survey.ids(tok,survey.CLOSE)[0]
    special=set(getattr(tok,'all_special_ids',[]))|set(stop_ids)|set(survey.ids(tok,survey.OPEN))|{close}
    if close in generated:
        ix=generated.index(close)
        body=generated[:ix]; termination='native_close'
        if generated[ix+1:]: raise ValueError('candidate generator failed to stop at closure')
    elif generated and generated[-1] in stop_ids:
        body=generated[:-1]; termination='eos_before_close'
    else:
        body=generated[:]; termination='budget_prefix' if len(generated)==budget else 'unexpected_stop'
    if not body or set(body)&special or not tok.decode(body,skip_special_tokens=False).strip():
        raise ValueError('invalid or empty substrate body')
    if termination in ('eos_before_close','unexpected_stop'):
        raise ValueError('substrate ended without closure or budget exhaustion')
    return body,termination


def construct(tok, question, lane, body=None, mode=None):
    base,empty,fresh,opened=base_tokens(tok,question)
    if lane=='empty': return empty
    if lane=='fresh': return fresh
    if body is None or mode not in ('closed','open','outside_closed','outside_open'):
        raise ValueError('missing substrate or arrangement')
    if mode.startswith('outside_'):
        # Same exact body IDs, deliberately placed outside the thinking block.
        prefix=survey.ids(tok,'<|im_start|>system\n')+body+survey.ids(tok,'<|im_end|>\n')
        return prefix+(empty if mode=='outside_closed' else opened)
    return opened+body+(survey.ids(tok,survey.CLOSE+'\n\n') if mode=='closed' else [])


def shuffled(body, seed):
    result=list(body);random.Random(seed).shuffle(result)
    if result==body:
        # A constant-token body cannot provide an informative shuffle control.
        for i,x in enumerate(result):
            if x!=result[0]:
                result[0],result[i]=result[i],result[0];break
    return result


def answer_boundary(tok,prompt,generated,stop_ids,budget):
    markers={'open':survey.ids(tok,survey.OPEN),'close':survey.ids(tok,survey.CLOSE)}
    info=survey.boundary(prompt,generated,markers)
    full=prompt+generated
    if len(info['opening_offsets'])!=1 or len(info['closing_offsets'])!=1:
        return None,None,'NO_SINGLE_COMPLETED_BLOCK',info
    if info['opening_offsets'][0]>=info['closing_offsets'][0]:
        return None,None,'INVALID_BLOCK_ORDER',info
    if info['prompt_preclosed']:
        answer_prefix=prompt
        suffix=generated
    else:
        cut=info['generated_close_end']
        answer_prefix=full[:cut]+survey.ids(tok,'\n\n')
        suffix=full[cut:]
    completed=bool(suffix and suffix[-1] in stop_ids)
    answer_tokens=suffix[:-1] if completed else suffix
    text=tok.decode(answer_tokens,skip_special_tokens=False,clean_up_tokenization_spaces=False).strip()
    if not completed:
        return answer_prefix,text,'BUDGET_EXHAUSTED' if len(generated)==budget else 'UNTERMINATED',info
    if not re.fullmatch(r'[+-]?[0-9]{1,30}',text):
        return answer_prefix,text,'FORMAT_FAILURE',info
    return answer_prefix,text,'INTEGER',info



def numerical_answer(text, status):
    """Conservative secondary diagnostic; never consult the expected answer.
    Only completed output is eligible. Do not extract arbitrary last digits.
    """
    if status=='INTEGER':return int(text),'strict_integer'
    if status!='FORMAT_FAILURE' or text is None:return None,None
    number=r'([+-]?[0-9]{1,30})'
    patterns=(r'\s*'+number+r'\.\s*',
              r'\s*\\boxed\{'+number+r'\}\s*\.?\s*',
              r'\s*[-+*/()0-9 \t]+\s*=\s*'+number+r'\s*\.?\s*')
    for pattern in patterns:
        m=re.fullmatch(pattern,text)
        if m:return int(m.group(1)),'explicit_numeric_form'
    label=r'(?:\*\*)?(?:final answer|answer|the answer is|the integer is)\s*(?::)?(?:\*\*)?\s*'
    matches=list(re.finditer(r'(?im)^'+label+number+r'\s*(?:\*\*)?\.?[ \t]*$',text))
    if len(matches)==1 and not text[matches[0].end():].strip():
        return int(matches[0].group(1)),'explicit_final_answer'
    return None,None


def run_bakeoff(tok, generate, score, plan, stop_ids, emit=lambda *args:None, record=lambda *args:None):
    markers={'open':survey.ids(tok,survey.OPEN),'close':survey.ids(tok,survey.CLOSE)}
    if markers != {'open':[151667],'close':[151668]}:
        raise ValueError('AI14A_MARKER_DRIFT')
    candidates={}; discovery=[];rows=[];selected={}
    # No question, operand, expected answer, or holdout result is passed to discovery.
    for family in FAMILIES:
        candidates[family]={}
        for name,prompt_text in plan['discovery_prompts'][family].items():
            prompt=base_tokens(tok,prompt_text)[3]
            start=time.perf_counter()
            generated=generate(prompt,plan['substrate_tokens'],markers['close'][0])
            entry={'family':family,'name':name,'prompt':survey.describe(tok,prompt,markers),
                   'generated':survey.describe(tok,generated,markers),'elapsed_s':time.perf_counter()-start}
            try:
                body,termination=extract_candidate(tok,generated,stop_ids,plan['substrate_tokens'])
                entry.update(body=survey.describe(tok,body,markers),termination=termination,status='CAPTURED')
                candidates[family][name]=body
            except ValueError as exc:
                entry.update(status='REJECTED',error=str(exc))
            discovery.append(entry);record('discovery',entry)
            emit('DISCOVERY',family,name,entry['status'],entry.get('termination',''))
        if not candidates[family]:
            raise ValueError(f'NO_USABLE_DISCOVERY_PREFIX: {family}')
    cases={c['id']:c for c in plan['cases']}
    total=sum(map(len,plan['schedule'].values())); step=0
    for split in ('development','holdout'):
        if split=='holdout':
            for family in FAMILIES:
                selected[family]=select_candidate(rows,family)
                record('selection',{'family':family,**selected[family]})
                emit('SELECTED',family,selected[family]['lane'],selected[family]['successes'])
        for trial in plan['schedule'][split]:
            step+=1;case=cases[trial['case_id']];family=case['family'];lane=trial['lane']
            entry={**trial,'family':family,'split':split,'expected':case['expected']}
            body=None;mode=None;source=None
            if lane=='hand_closed':
                body=survey.ids(tok,FAMILIES[family][1]+'\n');mode='closed';source='hand'
            elif lane in CANDIDATE_LANES:
                source,mode=lane.split('_',1);body=candidates[family].get(source)
            elif lane in ('selected','alternate_boundary','shuffled','outside'):
                source,mode=selected[family]['lane'].split('_',1);body=candidates[family][source]
                if lane=='alternate_boundary':mode='open' if mode=='closed' else 'closed'
                if lane=='shuffled':
                    body=shuffled(body,int(survey.digest([plan['seed'],family,source])[:16],16))
                    entry['shuffle_distinct']=body!=candidates[family][source]
                if lane=='outside':mode='outside_'+mode
            if source and body is None:
                entry.update(status='MISSING_SUBSTRATE',correct=False,numeric_correct=False,generated_tokens=None)
            else:
                prompt=construct(tok,case['question'],lane,body,mode)
                start=time.perf_counter()
                generated=generate(prompt,plan['max_new_tokens'],None)
                generation_s=time.perf_counter()-start
                p,text,status,info=answer_boundary(tok,prompt,generated,stop_ids,plan['max_new_tokens'])
                correct=status=='INTEGER' and int(text)==case['expected']
                numeric_value,numeric_form=numerical_answer(text,status)
                numeric_correct=numeric_value is not None and numeric_value==case['expected']
                if status=='INTEGER':status='CORRECT' if correct else 'WRONG_INTEGER'
                entry.update(status=status,correct=correct,numeric_correct=numeric_correct,numeric_answer=numeric_value,
                             numeric_answer_form=numeric_form,source=source,mode=mode,
                             body_sha256=survey.digest(body) if body is not None else None,
                             prompt=survey.describe(tok,prompt,markers),generated=survey.describe(tok,generated,markers),
                             boundary=info,answer_text=text,generated_tokens=len(generated),prompt_tokens=len(prompt),
                             generation_s=generation_s)
                # Diagnostic teacher forcing follows free generation. It is never fed back into it.
                if p is not None:
                    start=time.perf_counter()
                    entry['answer_boundary_scores']=score(p,[case['expected'],*case['decoys']])
                    entry['score_prefix_sha256']=survey.digest(p)
                    entry['score_condition']='supplied_closed_block' if info['prompt_preclosed'] else 'generated_thought_then_canonical_newlines'
                    entry['score_elapsed_s']=time.perf_counter()-start
            rows.append(entry);record('trial',entry)
            group=[r for r in rows if r['split']==split and r['family']==family and r['lane']==lane]
            emit(f'{step}/{total}',split,family,lane,entry['status'],f"tokens={entry.get('generated_tokens')}",
                 f"numeric={sum(r['numeric_correct'] for r in group)}/{len(group)}",
                 f"strict={sum(r['correct'] for r in group)}/{len(group)}")
    return {'discovery':discovery,'selected':selected,'rows':rows,'summary':summarize(rows)}


def select_candidate(rows,family):
    ranked=[]
    for lane in CANDIDATE_LANES:
        group=[r for r in rows if r['family']==family and r['split']=='development' and r['lane']==lane]
        if not group or any(r['status']=='MISSING_SUBSTRATE' for r in group):continue
        wins=sum(r['numeric_correct'] for r in group)
        strict=sum(r['correct'] for r in group)
        cost=sum(r['generated_tokens']+r['prompt_tokens'] for r in group)
        ranked.append((-wins,-strict,cost,lane,len(group)))
    if not ranked:raise ValueError(f'NO_SELECTABLE_CANDIDATE {family}')
    wins,strict,cost,lane,n=min(ranked)
    return {'lane':lane,'successes':-wins,'strict_successes':-strict,'cases':n,'total_trial_tokens':cost,'selection_split':'development'}


def summarize(rows):
    groups={}; comparisons={};trajectory={}
    for row in rows:
        key=f"{row['split']}/{row['family']}/{row['lane']}"
        groups.setdefault(key,[]).append(row)
        if row['split']=='holdout':
            t=trajectory.setdefault(f"{row['family']}/{row['lane']}",[])
            successes=(t[-1]['successes'] if t else 0)+int(row['numeric_correct'])
            strict=(t[-1]['strict_successes'] if t else 0)+int(row['correct'])
            t.append({'case_id':row['case_id'],'n':len(t)+1,'successes':successes,'accuracy':successes/(len(t)+1),
                      'strict_successes':strict,'strict_accuracy':strict/(len(t)+1)})
    table={}
    for key,g in groups.items():
        observed=[r for r in g if r['generated_tokens'] is not None]
        scores=[r['answer_boundary_scores'][0]['log_probability'] for r in g if r.get('answer_boundary_scores')]
        table[key]={'n':len(g),'correct':sum(r['correct'] for r in g),'accuracy':sum(r['correct'] for r in g)/len(g),
                    'numeric_correct':sum(r['numeric_correct'] for r in g),'numeric_accuracy':sum(r['numeric_correct'] for r in g)/len(g),
                    'numeric_unresolved':sum(r.get('numeric_answer') is None for r in g),
                    'statuses':dict(collections.Counter(r['status'] for r in g)),
                    'generated_tokens_total':sum(r['generated_tokens'] for r in observed),
                    'prompt_tokens_total':sum(r['prompt_tokens'] for r in observed),
                    'generation_s_total':sum(r['generation_s'] for r in observed),
                    'mean_answer_log_probability':sum(scores)/len(scores) if scores else None,'scored_cases':len(scores)}
    for family in FAMILIES:
        by={(r['case_id'],r['lane']):r for r in rows if r['family']==family and r['split']=='holdout'}
        case_ids=sorted({k[0] for k in by})
        for control in ('empty','fresh','hand_closed','alternate_boundary','shuffled','outside'):
            pairs=[(by[(i,'selected')],by[(i,control)]) for i in case_ids if (i,'selected') in by and (i,control) in by]
            wins=sum(a['numeric_correct'] and not b['numeric_correct'] for a,b in pairs)
            losses=sum(b['numeric_correct'] and not a['numeric_correct'] for a,b in pairs)
            strict_wins=sum(a['correct'] and not b['correct'] for a,b in pairs)
            strict_losses=sum(b['correct'] and not a['correct'] for a,b in pairs)
            comparisons[f'{family}/selected_vs_{control}']={'n':len(pairs),'wins':wins,'losses':losses,'ties':len(pairs)-wins-losses,
                'strict_wins':strict_wins,'strict_losses':strict_losses,'strict_ties':len(pairs)-strict_wins-strict_losses,
                'invalid_shuffle_controls':sum(not b.get('shuffle_distinct',True) for a,b in pairs) if control=='shuffled' else 0}
    return {'lanes':table,'paired_holdout':comparisons,'holdout_accuracy_trajectory':trajectory,
            'promotion':'NONE_SCREENING_ONLY'}


def hf_callbacks(torch,model,tok,device):
    from transformers import StoppingCriteria,StoppingCriteriaList
    stop_ids=model.generation_config.eos_token_id
    if isinstance(stop_ids,int):stop_ids=[stop_ids]
    stop_ids=list(stop_ids or [tok.eos_token_id])
    im_end=survey.ids(tok,'<|im_end|>')
    if len(im_end)!=1 or im_end[0] not in stop_ids:raise ValueError('QWEN_TERMINATION_DRIFT')
    class StopAtClose(StoppingCriteria):
        def __init__(self,marker):self.marker=marker
        def __call__(self,input_ids,scores,**kwargs):return input_ids[:,-1]==self.marker
    def generate(prefix,budget,stop_marker):
        x=torch.tensor([prefix],dtype=torch.long,device=device)
        kw={'stopping_criteria':StoppingCriteriaList([StopAtClose(stop_marker)])} if stop_marker is not None else {}
        with torch.inference_mode():
            out=model.generate(input_ids=x,attention_mask=torch.ones_like(x),max_new_tokens=budget,
                do_sample=False,use_cache=True,pad_token_id=tok.pad_token_id if tok.pad_token_id is not None else tok.eos_token_id,**kw)
        return out[0,len(prefix):].tolist()
    def score(prefix,answers):
        result=[]
        for value in answers:
            # Target is a canonical decimal continuation. The termination likelihood is recorded separately.
            target=survey.ids(tok,str(value));seq=prefix+target
            x=torch.tensor([seq],dtype=torch.long,device=device)
            with torch.inference_mode():
                output=model(input_ids=x,attention_mask=torch.ones_like(x),use_cache=False,logits_to_keep=len(target)+1)
                tail=output.logits[0,-len(target)-1:].double()
                logits=torch.log_softmax(tail,dim=-1)
                token_lp=logits[:-1].gather(1,torch.tensor(target,device=device).unsqueeze(1)).squeeze(1).tolist()
                end_lp=float(logits[-1,im_end[0]].item())
            lp=sum(token_lp)
            if not math.isfinite(lp) or not math.isfinite(end_lp):raise ValueError('NONFINITE_ANSWER_SCORE')
            result.append({'answer':value,'target_token_ids':target,'token_log_probabilities':token_lp,'log_probability':lp,
                           'mean_token_log_probability':lp/len(target),'termination_log_probability':end_lp,
                           'answer_and_end_log_probability':lp+end_lp})
        top=max(r['answer_and_end_log_probability'] for r in result)
        denominator=sum(math.exp(r['answer_and_end_log_probability']-top) for r in result)
        for r in result:r['relative_probability_among_three']=math.exp(r['answer_and_end_log_probability']-top)/denominator
        return result
    return generate,score,stop_ids


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--device',choices=['cpu','cuda'],default='cpu')
    p.add_argument('--threads',type=int,default=2)
    p.add_argument('--seed',type=int,default=20261202)
    p.add_argument('--development-per-class',type=int,default=3)
    p.add_argument('--holdout-per-class',type=int,default=4)
    p.add_argument('--max-new-tokens',type=int,default=384)
    p.add_argument('--substrate-tokens',type=int,default=128)
    p.add_argument('--plan-only',action='store_true')
    a=p.parse_args(argv)
    if not(2<=a.development_per_class<=30 and 2<=a.holdout_per_class<=30 and 64<=a.max_new_tokens<=2048 and 16<=a.substrate_tokens<=512 and 1<=a.threads<=16):p.error('invalid budget or sample size')
    root=Path(__file__).resolve().parents[2];out=root/'runtime'/'reports'/'nanojev_thinking_substrate_bakeoff'/uuid.uuid4().hex
    out.mkdir(parents=True,exist_ok=False)
    plan=build_plan(a.seed,a.development_per_class,a.holdout_per_class,a.max_new_tokens,a.substrate_tokens)
    report={'schema':SCHEMA,'status':'INCOMPLETE','run_id':out.name,'plan':plan,'plan_sha256':survey.digest(plan),
            'runner_sha256':hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            'survey_module_sha256':hashlib.sha256(Path(survey.__file__).read_bytes()).hexdigest(),
            'model':survey.MODEL,'revision':survey.REVISION,'device':a.device,'dtype':'float32',
            'limitations':['Frozen LM backbone only; no numerical head, tools, LoRA or training.',
                           'Small paired screening, not statistical certification; holdout generated before discovery but never passed to it.',
                           'Token prefix reconstruction, not KV-cache restore. Candidate prefill costs are counted as input tokens.',
                           'Budget-truncated substrates are deliberately closed in closed lanes; not natural closure.',
                           'Strict output-format accuracy is retained separately from a conservative explicit numerical-answer diagnostic; unresolved format is not a demonstrated mathematical error.',
                           'Log probabilities are teacher-forced diagnostics after free generation, not accuracy. Generated thoughts can contain the answer.',
                           'Relative probabilities compare only three canonical decimal continuations; not calibrated confidence.',
                           'Outside-block control moves identical body IDs to system context, which also changes position and role.',
                           'Holdouts share the same question templates; no cross-template generalization claim. Reusing a holdout for later selection invalidates its holdout role.']}
    def record(kind,row):
        with (out/'events.jsonl').open('a',encoding='utf-8',newline='\n') as f:
            f.write(json.dumps({'kind':kind,'row':row},ensure_ascii=False,allow_nan=False)+'\n')
    (out/'plan.json').write_text(json.dumps(plan,indent=2)+'\n',encoding='utf-8')
    print('AI14B PLAN',sum(map(len,plan['schedule'].values())),'trials; discovery=6',report['plan_sha256'],flush=True)
    try:
        if a.plan_only:report['status']='PLAN_COMPLETE'
        else:
            import torch,transformers
            from transformers import AutoTokenizer,AutoModelForCausalLM
            torch.set_num_threads(a.threads)
            opts={'local_files_only':True,'trust_remote_code':False,'revision':survey.REVISION}
            tok=AutoTokenizer.from_pretrained(survey.MODEL,**opts)
            report['template_sha256']=survey.digest(tok.chat_template)
            if report['template_sha256']!=TEMPLATE_SHA:raise ValueError('AI14A_TEMPLATE_DRIFT')
            model=AutoModelForCausalLM.from_pretrained(survey.MODEL,dtype=torch.float32,**opts).to(a.device).eval()
            model.requires_grad_(False)
            report.update(torch_version=torch.__version__,transformers_version=transformers.__version__,model_commit=getattr(model.config,'_commit_hash',None))
            if report['model_commit']!=survey.REVISION:raise ValueError('MODEL_REVISION_DRIFT')
            generate,score,stop_ids=hf_callbacks(torch,model,tok,a.device)
            report.update(run_bakeoff(tok,generate,score,plan,stop_ids,lambda *x:print('AI14B',*x,flush=True),record))
            report['status']='SCREENING_COMPLETE' if all(r['status']!='MISSING_SUBSTRATE' for r in report['rows']) else 'SCREENING_INCOMPLETE'
    except Exception as exc:
        report['error']=f'{type(exc).__name__}: {exc}'
        print('AI14B BLOCKED',report['error'],flush=True)
    finally:
        (out/'report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False,allow_nan=False)+'\n',encoding='utf-8')
        print('AI14B',report['status'],'report='+str(out/'report.json'),flush=True)
    return 0 if report['status'] in ('SCREENING_COMPLETE','PLAN_COMPLETE') else 1

if __name__=='__main__':raise SystemExit(main())
