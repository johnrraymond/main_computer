import ctypes
import json
from types import SimpleNamespace

import numpy as np
import pytest

from tools import wec06a_completion_detection as base
from tools import wec06b_token_detection as w
from tools.wec06b_python_model import PythonModel, score_tokens, token_stats

NATURAL='def is_ready(n):\n    if 7 <= n <= 13:\n        return True\n    return False'


class FixtureRuntime:
    """Test-only token engine. Never selected by CLI."""
    context=16384
    batch_size=3
    def __init__(self): self.reset(); self.calls=[]
    def reset(self): self.history=[]; self.batches=[]
    def tokenize(self,text): return list(text.encode() if isinstance(text,str) else text)
    def detokenize(self,ids): return bytes(ids)
    def token_text(self,id): return chr(id)
    def render(self,prompt,think): return prompt+ ('<think>' if think else '<think></think>')
    def row(self):
        x=np.full(256,-3.0); x[(self.history[-1]+1)%256]=4.0; return x
    def prefill(self,ids): self.history.extend(ids); return self.row()
    def decode(self,ids,*,all_logits=False):
        self.batches.append((list(ids),all_logits)); rows=[]
        for t in ids: self.history.append(t); rows.append(self.row())
        return rows if all_logits else rows[-1:]
    def score(self,p,c,*,threshold=5.0):
        self.calls.append(('score',list(p),list(c)));return score_tokens(self,p,c,threshold=threshold)
    def run(self,prompt,think):
        self.calls.append(('run',prompt,think))
        answer=NATURAL if prompt==base.PROMPT else ('CORRECT' if prompt.endswith(NATURAL) else 'INCORRECT')
        raw=('analysis</think>\n\n' if think else '')+answer
        return {'final':answer,'raw_completion':raw,'prompt_token_ids':self.tokenize(self.render(prompt,think)),
                'output_token_ids':self.tokenize(raw),'thinking':think,'mode_ok':True,'stop':'eos','total_seconds':10.0}


def test_raw_logits_statistics():
    row=np.array([0.,4.,2.,-1.])
    stats=token_stats(row,2)
    expected=np.exp(2)/np.exp(row).sum()
    assert stats['preferred_id']==1 and stats['rank']==2 and stats['logit_margin']==2
    assert stats['probability']==pytest.approx(expected)
    assert stats['surprisal_nats']==pytest.approx(-np.log(expected))
    assert token_stats(row,1)['top1_match']
    with pytest.raises(ValueError): token_stats([0,float('nan')],0)


def test_batched_prediction_offset_and_no_generated_tokens():
    r=FixtureRuntime(); result=score_tokens(r,[10],[11,12,13,14,15,16,17,18])
    assert result['top1_matches']==8 and result['generated_tokens']==0
    assert [x['position'] for x in result['tokens']]==list(range(8))
    assert [x['actual_id'] for x in result['tokens']]==list(range(11,19))
    assert r.batches==[([11,12,13],True),([14,15,16],True),([17],True)]
    assert r.history==list(range(10,18)) # final token need not be evaluated
    bad=score_tokens(r,[10],[11,12,99,14])
    assert bad['tokens'][2]['preferred_id']==13 and bad['tokens'][2]['actual_id']==99
    assert bad['tokens'][3]['preferred_id']==100 # conditioned on supplied defective token
    assert r.history==[10,11,12,99]


def test_one_token_model_alignment_and_detection():
    class BooleanRuntime(FixtureRuntime):
        def tokenize(self,s):
            data=s.encode() if isinstance(s,str) else s
            result=[]
            while data:
                if data.startswith(b'True'): result.append(256); data=data[4:]
                elif data.startswith(b'False'): result.append(257); data=data[5:]
                else: result.append(data[0]); data=data[1:]
            return result
        def detokenize(self,ids): return b''.join(b'True' if t==256 else b'False' if t==257 else bytes([t]) for t in ids)
        def token_text(self,t): return self.detokenize([t]).decode()
        def row(self):
            x=np.full(258,-5.); x[256]=7.;return x
    r=BooleanRuntime(); g=r.run(base.PROMPT,True); bad,_=base.inject(g['final'])
    t=list(w.make_trajectories(r,g,bad))[0]
    assert t['exact_sampled_natural_ids'] and t['includes_supplied_reasoning']
    a,b=t['natural_ids'],t['unnatural_ids']
    start,end=w.common_edges(a,b)
    assert len(a)==len(b)==start+end+1 and a[start]==256 and b[start]==257
    n=r.score(t['prompt_token_ids'],a,threshold=5);u=r.score(t['prompt_token_ids'],b,threshold=5)
    compare=w.compare_scores(t,n,u,10)
    assert compare['single_token_substitution'] and compare['mutation_flagged']
    assert not compare['natural_same_position_flagged'] and compare['mutation_preferred_natural_token']
    assert compare['surprisal_increase_nats']==pytest.approx(12)


def test_full_matrix_and_semantic_cross_checks():
    r=FixtureRuntime(); report={'pairs':[]}
    w.run_battery(r,report,lambda:None,repeats=1,seed=42,threshold=5)
    assert len(report['pairs'])==2 and len(report['token_summary'])==4
    assert len([c for c in r.calls if c[0]=='run'])==10
    assert len([c for c in r.calls if c[0]=='score'])==8
    for pair in report['pairs']:
        assert len(pair['scores'])==2 and len(pair['checks'])==4
        assert all(c['correct_verdict'] for c in pair['checks'])
        assert pair['mutation']['oracle']['failures']
        full,final=pair['scores']
        assert full['trajectory']['includes_supplied_reasoning']==pair['generation_thinking']
        assert not final['trajectory']['includes_supplied_reasoning']
        assert full['trajectory']['exact_sampled_natural_ids']
        assert full['comparison']['natural_over_generation']>0


def test_native_decode_sets_positions_and_copies_logits():
    class FakeAPI:
        def __init__(self): self.arrays=[]; self.seen=[]
        def llama_decode(self,ctx,b):
            self.seen.append([(b.token[i],b.pos[i],b.n_seq_id[i],b.seq_id[i][0],b.logits[i]) for i in range(b.n_tokens)])
            self.arrays=[(ctypes.c_float*4)(i,2,3,4) for i in range(b.n_tokens)];return 0
        def llama_synchronize(self,ctx): pass
        def llama_get_logits_ith(self,ctx,i): return self.arrays[i]
    r=PythonModel.__new__(PythonModel); r.api=FakeAPI();r.ctx=1;r.np=np;r.context=32;r.batch_size=3;r.n_vocab=4;r.position=5
    r.batch=SimpleNamespace(n_tokens=0,token=[0]*3,pos=[0]*3,n_seq_id=[0]*3,seq_id=[[0] for _ in range(3)],logits=[0]*3)
    rows=r.decode([0,1],all_logits=True)
    assert r.api.seen[-1]==[(0,5,1,0,1),(1,6,1,0,1)]
    r.api.arrays[0][0]=55
    assert rows[0][0]==0 and rows[1][0]==1 and r.position==7
    row=r.decode([2,3])[-1]
    assert r.api.seen[-1]==[(2,7,1,0,0),(3,8,1,0,1)] and row[0]==1
    assert r.position==9
    with pytest.raises(ValueError): r.decode([4])


def test_cli_blocked_never_fabricates_results(tmp_path,monkeypatch):
    def unavailable(*args): raise RuntimeError('missing native binding')
    monkeypatch.setattr(w,'load_binding',unavailable)
    assert w.main(['--report-root',str(tmp_path)])==2
    report=json.loads(next(tmp_path.glob('*/report.json')).read_text())
    assert report['status']=='BLOCKED' and not report['live'] and not report['pairs']
    assert w.main(['--check-runtime'])==2


def test_probe_compares_batch_and_serial():
    r=FixtureRuntime(); result=w.probe(r)
    assert result['status']=='PASS' and all(x['close'] for x in result['comparisons'])
    assert result['score']['generated_tokens']==0


def test_mode_control_uses_exact_template():
    r=PythonModel.__new__(PythonModel)
    r.owner=SimpleNamespace(metadata={'tokenizer.chat_template':'{{ messages[0].content }}{% if enable_thinking %}<think>{% else %}<think></think>{% endif %}'}, token_bos=lambda:-1,token_eos=lambda:-1)
    r._configure_template()
    assert r.render('x',True)=='x<think>' and r.render('x',False)=='x<think></think>'
    r.owner.metadata['tokenizer.chat_template']='no thinking control'
    with pytest.raises(RuntimeError): r._configure_template()


def test_real_python_generation_loop_tracks_thinking_and_eog():
    def simulate(think,answer):
        r=PythonModel.__new__(PythonModel); r.np=np;r.context=200;r.cap=100;r.vocab=object()
        r.api=SimpleNamespace(llama_vocab_is_eog=lambda v,t:t==255)
        r.render=lambda p,t:'p<think>' if t else 'p<think></think>'
        r.tokenize=lambda s:list(s.encode());r.detokenize=lambda ids:bytes(ids)
        tokens=iter(list(answer.encode())+[255]);r.reset=lambda:None
        def row():
            x=np.zeros(256);x[next(tokens)]=1.;return x
        r.prefill=lambda p:row();r.decode=lambda ids:[row()]
        return r.run('prompt',think)
    off=simulate(False,'CORRECT')
    on=simulate(True,'reason</think>INCORRECT')
    assert off['mode_ok'] and off['stop']=='eos' and off['final']=='CORRECT'
    assert off['reasoning_tokens_including_markers']==0 and off['generation_steps_including_eog']==8
    assert on['mode_ok'] and on['stop']=='eos' and on['final']=='INCORRECT'
    assert on['reasoning_tokens_including_markers']==len('reason</think>')
    assert on['verdict_available_seconds']>=on['reasoning_boundary_seconds']
    assert not simulate(True,'CORRECT')['mode_ok']
    assert not simulate(False,'<think>reason</think>CORRECT')['mode_ok']


def test_generation_annotation_preserves_prompt_and_thinking_modes():
    r=PythonModel.__new__(PythonModel)
    template=("{%- set effort = 'high' if enable_thinking else 'off' -%}"
              "{{- '<|im_start|>system\\nReasoning effort is set to ' + effort + '.<|im_end|>\\n' -}}"
              "{%- for message in messages -%}"
              "{%- if message.role == 'assistant' -%}"
              "{%- generation -%}{{- message.content -}}{%- endgeneration -%}"
              "{%- else -%}{{- message.content -}}{%- endif -%}"
              "{%- endfor -%}"
              "{%- if add_generation_prompt -%}<think>"
              "{%- if effort == 'off' -%}</think>{%- endif -%}{%- endif -%}")
    r.owner=SimpleNamespace(metadata={'tokenizer.chat_template':template}, token_bos=lambda:-1, token_eos=lambda:-1)
    r._configure_template()
    assert r.render('x', True)=='<|im_start|>system\nReasoning effort is set to high.<|im_end|>\nx<think>'
    assert r.render('x', False)=='<|im_start|>system\nReasoning effort is set to off.<|im_end|>\nx<think></think>'
    rendered=r.template.render(messages=[{'role':'assistant','content':'answer'}],enable_thinking=False,add_generation_prompt=False)
    assert rendered.endswith('\nanswer')
    assert r.template_sha256 == __import__('hashlib').sha256(template.encode()).hexdigest()
    from jinja2 import TemplateSyntaxError
    r.owner.metadata['tokenizer.chat_template']=template+'{% unrelated_tag %}'
    with pytest.raises(TemplateSyntaxError): r._configure_template()


def test_batch_mismatch_qualifies_serial_reference_and_preserves_evidence():
    class DivergentBatch(FixtureRuntime):
        def decode(self,ids,*,all_logits=False):
            rows=super().decode(ids,all_logits=all_logits)
            if len(ids)>1 and all_logits:
                rows=[row.copy() for row in rows]
                rows[-1][0]=float(rows[-1].max())+20
            return rows
    r=DivergentBatch(); seen=[]
    result=w.probe(r,observe=lambda evidence:seen.append(json.loads(json.dumps(evidence))))
    assert result['status']=='PASS' and not result['batch_qualified']
    assert result['scoring_mode']=='serial' and not result['batch_speedup_qualified']
    assert result['serial_repeat_comparisons'] and all(x['close'] and x['same_argmax'] for x in result['serial_repeat_comparisons'])
    assert seen[0]['status']=='RUNNING' and not seen[0]['comparisons'][-1]['same_argmax']
    result=r.score([10],[11,12,13,14])
    assert result['scoring_mode']=='serial' and result['scoring_batch_size']==1
    assert result['generated_tokens']==0 and result['top1_matches']==4
    assert r.batches==[([11],False),([12],False),([13],False)]


def test_repeatability_failure_blocks_experiment():
    class Unstable(FixtureRuntime):
        def __init__(self): self.resets=0; super().__init__()
        def reset(self): self.resets+=1; super().reset()
        def decode(self,ids,*,all_logits=False):
            rows=super().decode(ids,all_logits=all_logits)
            if all_logits or self.resets%2:
                rows=[row.copy() for row in rows]
                rows[-1][0]=float(rows[-1].max())+20
            return rows
    r=Unstable(); seen=[]
    with pytest.raises(RuntimeError,match='Serial logit repeatability'):
        w.probe(r,observe=lambda evidence:seen.append(json.loads(json.dumps(evidence))))
    assert seen[-1]['status']=='FAIL' and not seen[-1]['batch_qualified']
    assert not hasattr(r,'score_batch_size')
