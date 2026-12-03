import collections
import json
import os
from pathlib import Path
import sys

import pytest

TOOLS=Path(__file__).resolve().parents[1]/'tools'
sys.path.insert(0,str(TOOLS))
try:
    import nanojev_thinking_campaign as c
finally:
    sys.path.pop(0)
from test_nanojev_thinking_substrate_bakeoff import Tokenizer


def test_partial_shuffle_preserves_inventory_and_seed():
    body=list(range(128))
    for pct in (0,.10,.25,.50,.75,1):
        a=c.partial_shuffle(body,pct,42)
        assert collections.Counter(a)==collections.Counter(body)
        assert a==c.partial_shuffle(body,pct,42)
        assert sum(x!=y for x,y in zip(a,body))<=round(pct*128)
    assert c.partial_shuffle(body,0,3)==body
    assert c.partial_shuffle(body,1,3)!=c.partial_shuffle(body,1,4)
    assert collections.Counter(c.block_shuffle(body,42))==collections.Counter(body)
    assert all(chunk==list(range(chunk[0],chunk[0]+8)) for chunk in [c.block_shuffle(body,42)[i:i+8] for i in range(0,128,8)])


def test_new_decks_exclude_prior_and_each_other():
    ref={'plan':c.b.build_plan(12,3,4,384,128)}
    d=c.new_decks(ref,42,4)
    signatures=[tuple(x['signature']) for stage in d.values() for cases in stage.values() for x in cases]
    assert len(signatures)==84==len(set(signatures))
    assert not set(signatures)&{tuple(x['signature']) for x in ref['plan']['cases']}
    assert d==c.new_decks(ref,42,4)


def test_actual_reference_when_supplied():
    path=os.environ.get('AI14B_TEST_REPORT')
    if not path:pytest.skip('set AI14B_TEST_REPORT to completed historical report')
    r,inv=c.load_reference(path)
    assert len(inv)==9 and len(r['rows'])==147
    assert all(len(x['ids'])==128 for x in inv.values())
    for f in c.FAMILIES:
        assert collections.Counter(inv[f+'/reference']['ids'])==collections.Counter(inv[inv[f+'/reference']['source']]['ids'])
    assert inv['multiply/reference']['historical_mode']=='closed'
    assert inv['mixed/reference']['historical_mode']=='open'
    assert inv['substitute/reference']['historical_mode']=='open'


def test_witness_and_forced_close_separate():
    t=Tokenizer();s=c.s;case={'question':'Evaluate 6 * 7.','expected':42,'decoys':[41,43]}
    calls=[]
    thought=s.ids(t,'calculation = 42')
    def generate(p,budget,stop):
        calls.append(p)
        return s.ids(t,'42<|im_end|>') if len(calls)>1 else thought
    row=c.measure(t,generate,lambda *_:[],[151645],case,s.ids(t,'method'),'open',len(thought),force=True)
    assert row['internal_witness'] and not row['numeric_correct']
    assert row['forced_close']['numeric_correct']
    assert 151668 in calls[1]
    assert calls[1][:len(calls[0])+len(thought)]==calls[0]+thought


def test_no_witness_from_supplied_thought_or_final_answer():
    t=Tokenizer();s=c.s
    p=c.b.construct(t,'Question','closed',s.ids(t,'result = 42'),'closed')
    assert c.internal_witness(t,p,s.ids(t,'42<|im_end|>'),42) is None
    p=c.b.construct(t,'Question','open',s.ids(t,'result = 42'),'open')
    assert c.internal_witness(t,p,s.ids(t,'unrelated</think>42<|im_end|>'),42) is None


def trial(correct,tokens=10):return {'numeric_correct':correct,'strict':correct,'tokens':tokens,'status':'CORRECT' if correct else 'WRONG'}


def test_paired_promotion_requires_win_and_no_loss():
    assert c.improves([trial(True),trial(True)],[trial(True),trial(False)])
    assert not c.improves([trial(False),trial(True)],[trial(True),trial(False)])
    assert not c.improves([trial(True)],[trial(True)])
    with pytest.raises(ValueError):c.improves([trial(True)],[])


def make_campaign():
    t=Tokenizer();ref={'plan':c.b.build_plan(12,3,4,384,128),'selected':{f:{'lane':'b_closed' if f=='multiply' else 'a_open'} for f in c.FAMILIES}}
    inv={}
    for f in c.FAMILIES:
        for name in ('a','b'):
            key=f+'/'+name;inv[key]={'ids':c.s.ids(t,'whole '+key),'termination':'budget_prefix','family':f,'source':key}
        src=f+'/'+ref['selected'][f]['lane'].split('_')[0]
        inv[f+'/reference']={'ids':list(reversed(inv[src]['ids'])),'termination':'budget_prefix','family':f,'source':src}
    r={'inventory':inv,'decks':c.new_decks(ref,42,4),'config':{'seed':42,'budget':64,'discovery_budget':64,'rounds':3,'max_context_body':2048},'stages':{},'trials':{},'discoveries':{}}
    def generate(p,budget,marker):return c.s.ids(t,'whole natural procedure</think>')
    return ref,r,c.Campaign(r,t,generate,lambda *_:[],[151645],lambda:None)


def test_full_campaign_gates_and_resume(monkeypatch):
    ref,r,cam=make_campaign();calls=[]
    def fake(tok,generate,score,stops,case,body,mode,budget,force=False):
        calls.append((case['id'],tuple(body or []),mode))
        # Every atomic shard fixes the first case; composite adds second case.
        index=int(case['id'].rsplit('-',1)[-1]);n=0 if not body else (2 if '\n\n' in tok.decode(body) else 1)
        return trial(index<n,10+len(body or []))
    monkeypatch.setattr(c,'measure',fake)
    cam.M(ref);assert r['stages']['M']['status']=='DIAGNOSTIC_COMPLETE'
    assert len([x for x in r['trials'].values() if x['stage']=='M'])==49
    cam.R();assert all(r['stages']['R']['pool'].values())
    cam.C();assert all(len(x)==2 for x in r['stages']['C']['winners'].values())
    cam.D();assert all(r['stages']['D']['verified'].values())
    cam.E();assert r['stages']['E']['status']=='BLOCKED_COMPATIBLE_NUMERICAL_HEAD_REQUIRED'
    before=len(calls);cam.M(ref);cam.R();cam.C();cam.D();assert len(calls)==before
    assert all(x['termination']=='native_close' for k,x in cam.inv.items() if '/natural-' in k and 'prefix' not in k)


def test_no_gain_blocks_decomposition_and_head(monkeypatch):
    ref,r,cam=make_campaign();monkeypatch.setattr(c,'measure',lambda *a,**kw:trial(False))
    cam.M(ref);cam.R();cam.C();cam.D();cam.E()
    assert all(not x for x in r['stages']['C']['winners'].values())
    assert r['stages']['E']['status']=='BLOCKED_NO_VERIFIED_SUBSTRATE'
    assert not any(x['stage']=='D-final' for x in r['trials'].values())


def test_incomplete_discovery_not_promoted():
    _,r,cam=make_campaign();cam.generate=lambda p,budget,stop:[65]*budget
    assert cam.discover('mixed',0,[]) is None
    assert list(r['discoveries'].values())[0]['rejection']=='INCOMPLETE_NEW_SHARD'
    assert not any('/natural-' in k for k in cam.inv)


def test_factorial_reads_same_thought_boundary_without_gold():
    _,r,cam=make_campaign();r['stages']['D']={'verified':{'multiply':['multiply/a'],'mixed':[],'substitute':[]}}
    seen=[]
    def gen(p,budget,marker):
        if marker:return c.s.ids(cam.tok,('' if 151667 in p else '<think>')+'method</think>')
        seen.append(('lm',p));return c.s.ids(cam.tok,'42<|im_end|>')
    def head(p):seen.append(('head',p));return {'direct_number':42.,'complex_number':42.}
    cam.generate=gen;cam.E(head)
    assert r['stages']['E']['status']=='HEAD_TRANSFER_SCREEN_COMPLETE'
    assert all(a[0]=='lm' and z[0]=='head' and a[1]==z[1] for a,z in zip(seen[::2],seen[1::2]))
    assert all(151668 in p for _,p in seen)
    assert len(seen)==32
    before=len(seen);cam.E(head);assert len(seen)==before


def test_atomic_report(tmp_path):
    path=tmp_path/'report.json';c.atomic(path,{'x':1});c.atomic(path,{'x':2});assert json.loads(path.read_text())=={'x':2};assert not path.with_suffix('.json.tmp').exists()


def test_fork_preserves_upstream_and_excludes_old_holdouts(monkeypatch):
    ref,r,cam=make_campaign();r['config']['cases_per_family']=4
    monkeypatch.setattr(c,'measure',lambda *a,**kw:trial(False))
    cam.M(ref);cam.R();cam.C();cam.D();cam.E()
    initial={k:v for k,v in r['inventory'].items() if k.count('/')==1}
    fork=c.fork_report(r,ref,initial,'C')
    assert set(fork['stages'])=={'M','R'}
    assert set(x['stage'] for x in fork['trials'].values())=={'M','R'}
    assert fork['decks']['R']==r['decks']['R']
    old={tuple(x['signature']) for d in r['decks'].values() for cases in d.values() for x in cases}
    assert not old&{tuple(x['signature']) for k,d in fork['decks'].items() if k!='R' for cases in d.values() for x in cases}
    assert fork['status']=='PLANNED'
