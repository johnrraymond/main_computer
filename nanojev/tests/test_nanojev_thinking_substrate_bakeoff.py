import collections
import importlib.util
import json
from pathlib import Path
import re
import sys

import pytest

TOOLS=Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0,str(TOOLS))
try:
    import nanojev_thinking_substrate_bakeoff as b
finally:
    sys.path.pop(0)
s=b.survey

class Tokenizer:
    symbols={'<think>':151667,'</think>':151668,'<|im_start|>':151644,'<|im_end|>':151645}
    all_special_ids=list(symbols.values())
    eos_token_id=151645
    pad_token_id=151645
    def __call__(self,text,**kw):
        for k,v in self.symbols.items():text=text.replace(k,chr(v))
        return {'input_ids':[ord(x) for x in text]}
    def decode(self,ids,**kw):
        t=''.join(map(chr,ids))
        for k,v in self.symbols.items():t=t.replace(chr(v),k)
        return t
    def apply_chat_template(self,messages,enable_thinking=True,**kw):
        return ''.join('<|im_start|>'+m['role']+'\n'+m['content']+'<|im_end|>\n' for m in messages)+'<|im_start|>assistant\n'+('' if enable_thinking else s.EMPTY)


def test_plan_frozen_and_disjoint():
    p=b.build_plan(42,3,4,384,128)
    assert p==b.build_plan(42,3,4,384,128)
    assert p!=b.build_plan(43,3,4,384,128)
    assert len(p['cases'])==21
    assert len({tuple(c['signature']) for c in p['cases']})==21
    assert len(p['schedule']['development'])==63
    assert len(p['schedule']['holdout'])==84
    for c in p['cases']:
        assert c['expected'] not in c['decoys']
        assert all(c['question'] not in q for v in p['discovery_prompts'].values() for q in v.values())


def test_independent_reference():
    p=b.build_plan(42,3,4,384,128)
    for c in p['cases']:
        problem=c['question'].split('Evaluate ',1)[1].split('. Return',1)[0]
        if c['family']=='substitute':
            expr,assignment=problem.split(', where ')
            x,y=map(int,re.findall(r'\d+',assignment))
            # Restricted to internally generated expression; no model text.
            expected=eval(expr,{'__builtins__':{}},{'x':x,'y':y})
        else:expected=eval(problem,{'__builtins__':{}},{})
        assert c['expected']==expected


def test_exact_body_and_boundaries():
    t=Tokenizer();body=s.ids(t,'A symbolic method.\n');q='Question'
    base,empty,fresh,opened=b.base_tokens(t,q)
    assert b.construct(t,q,'empty')==empty
    assert b.construct(t,q,'fresh')==fresh
    assert b.construct(t,q,'a_open',body,'open')==opened+body
    assert b.construct(t,q,'a_closed',body,'closed')==opened+body+s.ids(t,s.CLOSE+'\n\n')
    for mode in ('outside_closed','outside_open'):
        p=b.construct(t,q,'outside',body,mode)
        assert p[len(s.ids(t,'<|im_start|>system\n')):][:len(body)]==body
        assert p[-len(empty if mode=='outside_closed' else opened):]==(empty if mode=='outside_closed' else opened)
    shuffle=b.shuffled(body,42)
    assert shuffle!=body and collections.Counter(shuffle)==collections.Counter(body)
    assert b.shuffled(body,42)==shuffle


def test_capture_only_thinking_and_reject_specials():
    t=Tokenizer();body=s.ids(t,'method')
    assert b.extract_candidate(t,body+[151668],[151645],128)==(body,'native_close')
    assert b.extract_candidate(t,body,[151645],len(body))==(body,'budget_prefix')
    for g in ([151668],body+[151645],body+[151667,151668],body+[151668,1],body):
        with pytest.raises(ValueError):b.extract_candidate(t,g,[151645],128)


@pytest.mark.parametrize('mode', ['empty','fresh','open','closed'])
def test_answer_boundary(mode):
    t=Tokenizer();body=s.ids(t,'method');q='question'
    if mode in ('fresh','empty'):p=b.construct(t,q,mode)
    else:p=b.construct(t,q,'a_'+mode,body,mode)
    tail=s.ids(t,'\n\n-42<|im_end|>')
    if mode=='fresh':g=s.ids(t,'<think>\ncalculation</think>')+tail
    elif mode=='open':g=s.ids(t,'calculation</think>')+tail
    else:g=tail
    prefix,answer,status,info=b.answer_boundary(t,p,g,[151645],384)
    assert answer=='-42' and status=='INTEGER'
    assert t.decode(prefix).endswith('</think>\n\n')


@pytest.mark.parametrize('output,status', [('42','BUDGET_EXHAUSTED'),('42<|im_end|>','INTEGER'),
    ('Answer: 42<|im_end|>','FORMAT_FAILURE'),('41 or 42<|im_end|>','FORMAT_FAILURE'),
    ('<think>42</think>42<|im_end|>','NO_SINGLE_COMPLETED_BLOCK'),('42<|im_end|>42<|im_end|>','FORMAT_FAILURE')])
def test_strict_answer(output,status):
    t=Tokenizer();p=b.construct(t,'q','empty');g=s.ids(t,output)
    assert b.answer_boundary(t,p,g,[151645],len(g))[2]==status


def test_no_closure_is_not_answer():
    t=Tokenizer();p=b.construct(t,'q','fresh');g=s.ids(t,'<think>42')
    assert b.answer_boundary(t,p,g,[151645],len(g))[2]=='NO_SINGLE_COMPLETED_BLOCK'


def test_selection_ignores_holdout_and_missing():
    rows=[]
    for lane in b.CANDIDATE_LANES:
        rows.append({'family':'multiply','split':'development','lane':lane,'correct':lane=='b_open','numeric_correct':lane=='b_open',
                     'status':'CORRECT' if lane=='b_open' else 'WRONG_INTEGER','generated_tokens':10,'prompt_tokens':20})
    rows.append({'family':'multiply','split':'holdout','lane':'a_closed','correct':True,'numeric_correct':True,'status':'CORRECT','generated_tokens':1,'prompt_tokens':1})
    assert b.select_candidate(rows,'multiply')['lane']=='b_open'
    rows[3]['status']='MISSING_SUBSTRATE'
    assert b.select_candidate(rows,'multiply')['lane']=='a_closed'


def test_all_scripted_paths_and_no_expected_in_discovery():
    t=Tokenizer();plan=b.build_plan(42,3,4,384,128);lookup={c['question']:c['expected'] for c in plan['cases']}
    discover=set(q for v in plan['discovery_prompts'].values() for q in v.values());calls=[];events=[]
    def generate(p,budget,stop):
        text=t.decode(p);q=text.split('<|im_start|>user\n',1)[1].split('<|im_end|>',1)[0];calls.append((q,stop))
        if stop is not None:
            assert q in discover and q not in lookup
            return s.ids(t,'Reusable method.\n</think>')
        value=lookup[q]
        if '</think>' in text:prefix=''
        elif text.endswith('<|im_start|>assistant\n'):prefix='<think>\nReason\n</think>\n\n'
        else:prefix='Reason\n</think>\n\n'
        return s.ids(t,prefix+str(value)+'<|im_end|>')
    def score(p,answers):
        assert t.decode(p).endswith('</think>\n\n')
        return [{'answer':v,'log_probability':-1.0-i} for i,v in enumerate(answers)]
    r=b.run_bakeoff(t,generate,score,plan,[151645],record=lambda k,row:events.append((k,row)))
    assert len(calls)==153 and all(stop==151668 for q,stop in calls[:6])
    assert len(r['rows'])==147 and all(row['correct'] for row in r['rows'])
    assert len(r['selected'])==3
    assert len(r['summary']['paired_holdout'])==18
    assert all(x['ties']==4 and x['wins']==0 for x in r['summary']['paired_holdout'].values())
    assert all(row['shuffle_distinct'] for row in r['rows'] if row['lane']=='shuffled')
    assert sum(k=='trial' for k,row in events)==147
    json.dumps(r,allow_nan=False)


def test_rejected_discovery_not_silently_replaced():
    t=Tokenizer();plan=b.build_plan(42,2,2,384,128);events=[]
    with pytest.raises(ValueError,match='NO_USABLE_DISCOVERY_PREFIX'):
        b.run_bakeoff(t,lambda p,budget,stop:[151668],lambda *x:[],plan,[151645],record=lambda k,row:events.append(row))
    assert len(events)==2 and all(r['status']=='REJECTED' for r in events)


def test_template_boundary_drift():
    class Bad(Tokenizer):
        def apply_chat_template(self,*a,**kw):return super().apply_chat_template(*a,**kw)+'extra'
    with pytest.raises(ValueError):b.base_tokens(Bad(),'q')


@pytest.mark.parametrize('text,status,expected', [
    ('-42','INTEGER',-42),('42.','FORMAT_FAILURE',42),
    ('7 + 5 = 12.','FORMAT_FAILURE',12),('\\boxed{12}','FORMAT_FAILURE',12),
    ('First calculate.\n**Answer:** 12','FORMAT_FAILURE',12),
    ('Answer: 11\nAnswer: 12','FORMAT_FAILURE',None),
    ('Answer: 12 or 13','FORMAT_FAILURE',None),('42','BUDGET_EXHAUSTED',None),
    ('Calculation: 12','FORMAT_FAILURE',None),('12 plus 17','FORMAT_FAILURE',None)])
def test_numerical_diagnostic(text,status,expected):
    assert b.numerical_answer(text,status)[0]==expected


def test_torch_probability_alignment_and_generation_isolation(monkeypatch):
    import math
    import types
    torch=pytest.importorskip('torch')
    transformers=types.ModuleType('transformers')
    transformers.StoppingCriteria=type('StoppingCriteria',(),{})
    transformers.StoppingCriteriaList=list
    monkeypatch.setitem(sys.modules,'transformers',transformers)
    t=Tokenizer();calls=[]
    class Model:
        generation_config=types.SimpleNamespace(eos_token_id=[151645])
        def generate(self,**kw):
            calls.append(('generate',kw['input_ids'].tolist(),kw))
            stop=kw.get('stopping_criteria',[])
            appended=[ord('x'),151668] if stop else [ord('1'),151645]
            if stop:
                assert not stop[0](torch.tensor([[ord('x')]]),None).item()
                assert stop[0](torch.tensor([[151668]]),None).item()
            return torch.cat((kw['input_ids'],torch.tensor([appended])),dim=1)
        def __call__(self,input_ids,attention_mask,use_cache,logits_to_keep):
            calls.append(('score',input_ids.tolist(),logits_to_keep))
            # Fixed next-token scores: after prefix x, prefer '1'; after '1', prefer '2';
            # after '2', prefer im_end. All other logits are zero.
            vocab=151669
            logits=torch.zeros((1,logits_to_keep,vocab))
            for i,token in enumerate(input_ids[0,-logits_to_keep:].tolist()):
                favored={ord('x'):ord('1'),ord('1'):ord('2'),ord('2'):151645}.get(token,ord('0'))
                logits[0,i,favored]=4.
            return types.SimpleNamespace(logits=logits)
    gen,score,stop_ids=b.hf_callbacks(torch,Model(),t,'cpu')
    assert stop_ids==[151645]
    assert gen([ord('x')],32,151668)==[ord('x'),151668]
    assert gen([ord('x')],32,None)==[ord('1'),151645]
    assert calls[0][2]['do_sample'] is False
    results=score([ord('x')],[12,13,11])
    expected=4-math.log(151669-1+math.exp(4))
    assert results[0]['token_log_probabilities']==pytest.approx([expected,expected],abs=1e-5)
    assert results[0]['termination_log_probability']==pytest.approx(expected,abs=1e-5)
    assert results[0]['answer_and_end_log_probability']>results[1]['answer_and_end_log_probability']
    assert sum(x['relative_probability_among_three'] for x in results)==pytest.approx(1.)
    assert len(calls)==5 and all(x[0]=='score' for x in calls[2:])
