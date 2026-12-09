import importlib.util
from pathlib import Path

spec=importlib.util.spec_from_file_location('survey',Path(__file__).resolve().parents[1]/'tools'/'nanojev_thinking_block_smoke.py')
s=importlib.util.module_from_spec(spec);spec.loader.exec_module(s)

class Tokenizer:
    def __call__(self,text,**kw):
        text=text.replace(s.OPEN,'\ue000').replace(s.CLOSE,'\ue001')
        return {'input_ids':[ord(x) for x in text]}
    def decode(self,ids,**kw):
        return ''.join(map(chr,ids)).replace('\ue000',s.OPEN).replace('\ue001',s.CLOSE)
    def apply_chat_template(self,messages,enable_thinking=True,**kw):
        return 'user:'+messages[0]['content']+'\nassistant:\n'+('' if enable_thinking else s.EMPTY)

def test_arrangements():
    t=Tokenizer();a=s.arrangements(t,'question','seed')
    assert a['native_disabled']==a['manual_empty']
    assert a['manual_open'].endswith(s.OPEN+'\n')
    assert a['manual_populated'].endswith('seed\n'+s.CLOSE+'\n\n')

def test_boundary():
    t=Tokenizer();m={'open':s.ids(t,s.OPEN),'close':s.ids(t,s.CLOSE)}
    p=s.ids(t,'prefix');g=s.ids(t,s.OPEN+'abc'+s.CLOSE+'12')
    b=s.boundary(p,g,m)
    assert b['generated_opening'] and not b['prompt_preclosed']
    assert b['generated_after_close']==s.ids(t,'12')
    assert s.boundary(s.ids(t,s.EMPTY),s.ids(t,'12'),m)['prompt_preclosed']
    assert s.boundary(p,s.ids(t,s.OPEN+'unfinished'),m)['generated_close_end'] is None

def test_exact_prefix_replay_and_alias():
    t=Tokenizer();calls=[]
    def generate(p,b):
        calls.append((p,b));text=t.decode(p)
        if text.endswith(s.CLOSE):return s.ids(t,'12')[:b]
        if s.CLOSE in text:return s.ids(t,'12')[:b]
        return s.ids(t,('' if s.OPEN in text else s.OPEN)+'abc'+s.CLOSE+'12')[:b]
    report=s.run_survey(t,generate,64)
    assert len(report['rows'])==12
    assert sum('alias_of' in r for r in report['rows'])==4
    assert sum(r.get('replay',{}).get('exact_token_match') is True for r in report['rows'])==2
    assert len(calls)==10

def test_no_close_not_replayed():
    t=Tokenizer();r=s.run_survey(t,lambda p,b:s.ids(t,'unfinished'),64)
    assert not any('replay' in x for x in r['rows'])
