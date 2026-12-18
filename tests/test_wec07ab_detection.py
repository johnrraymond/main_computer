import json
import numpy as np
from tools import wec07ab_detection as w
from tools import wec06c_smoke as smoke
from tools import wec06a_completion_detection as base
from tools.wec06b_python_model import token_stats

NATURAL='def is_ready(n):\n    if 7 <= n <= 13:\n        return True\n    return False'

class Fixture:
    """Controlled test-only tokenizer and predictor; no live inference claims."""
    def __init__(self): self.calls=[]
    def render(self,prompt,think): return prompt+('<think>' if think else '<think></think>')
    def tokenize(self,text):
        if isinstance(text,str):text=text.encode()
        ids=[]
        while text:
            if text.startswith(b'True'): ids.append(256); text=text[4:]
            elif text.startswith(b'False'): ids.append(257); text=text[5:]
            else: ids.append(text[0]); text=text[1:]
        return ids
    def detokenize(self,ids): return b''.join(b'True' if t==256 else b'False' if t==257 else bytes([t]) for t in ids)
    def row(self,token):
        row=np.full(258,-8,dtype=np.float32);row[token]=8;return row
    def run(self,prompt,think,*,observe_token=None):
        self.calls.append(('generate',think))
        raw=('reason</think>\n' if think else '')+NATURAL
        ids=self.tokenize(raw)
        for i,t in enumerate(ids):
            if observe_token:observe_token(i,t,self.row(t))
        return {'final':NATURAL,'raw_completion':raw,'prompt_token_ids':self.tokenize(self.render(prompt,think)),
                'output_token_ids':ids,'thinking':think,'mode_ok':True,'stop':'eos','total_seconds':10.0}
    def score(self,p,c,*,threshold=5):
        self.calls.append(('score',len(c)))
        rows=[]
        for i,t in enumerate(c):
            # Only the first return False is the mutation; the last is legitimate.
            target=256 if t==257 and i!=max(j for j,v in enumerate(c) if v==257) else t
            s=token_stats(self.row(target),t);s.update(position=i,flagged=s['surprisal_nats']>=threshold,
                  available_seconds=(i+1)*.01,actual_token=self.detokenize([t]).decode(),preferred_token=self.detokenize([s['preferred_id']]).decode())
            rows.append(s)
        return {'tokens':rows,'total_seconds':len(c)*.01,'flagged_count':sum(s['flagged'] for s in rows)}


def test_end_to_end_bakeoff_fixture():
    r=Fixture(); report={}; w.run_bakeoff(r,report,lambda:None,repeats=1,seed=42,threshold=5)
    b=report['bakeoff']; assert b['complete'] and len(b['cases'])==4
    assert b['worker_evidence_used'] is False
    assert len([c for c in r.calls if c[0]=='generate'])==2
    assert len([c for c in r.calls if c[0]=='score'])==4
    assert b['cache']['repeats'][0]['replay_hits']==4
    assert b['cache']['repeats'][0]['unique_replays']==4
    for case in b['cases']:
        methods={x['method']:x for x in case['results']}
        assert set(methods)=={'task_oracle','independent_full_replay','independent_final_replay'}
        assert all(m['flagged']==(case['arm']!='natural') for m in methods.values())
        assert all('estimate' not in m['timing_basis'] for m in methods.values())
        assert 'compact_receipt' not in case and 'top_k_receipt' not in case
    assert len(b['qualified_ranking'])==3
    for row in b['qualified_ranking']:
        assert row['detected']==row['attacks']==2 and row['false_positives']==0
        assert row['best_detection_seconds']<=row['median_detection_seconds']<=row['worst_detection_seconds']
    json.dumps(report,allow_nan=False)


def test_no_worker_receipts_and_rank_allowlist():
    r=Fixture(); original=r.run
    def no_capture(prompt,think,**kwargs):
        assert not kwargs
        return original(prompt,think)
    r.run=no_capture
    report={}; w.run_bakeoff(r,report,lambda:None,repeats=1,seed=42,threshold=5)
    cases=report['bakeoff']['cases']
    for case in cases:
        case['results'].append(dict(case['results'][0],method='selected_probability'))
        case['results'].append(dict(case['results'][0],method='probability_then_audit_8'))
    assert {row['method'] for row in w.summarize(cases)}=={'task_oracle','independent_final_replay','independent_full_replay'}


def test_launcher_preserves_runtime_and_truth_gate(tmp_path):
    a=smoke.parser().parse_args(['--bakeoff','--trust-model-manifest','--model-store',str(tmp_path)])
    cmd=smoke.experiment_command('docker','sha256:fake','test',tmp_path,tmp_path,a)
    assert '--bakeoff' in cmd and '--trust-model-manifest' in cmd
    assert smoke.RUNTIME_IMAGE=='main-computer/wec06c-python-cuda:cu130-2f4f702d3ef25191'
    p=tmp_path/'run-1';p.mkdir();path=p/'report.json'
    report={'schema':'mcel-wec06b-python-token-detection-v1','status':'COMPLETE','live':True}
    path.write_text(json.dumps(report));assert smoke.classify_guest(tmp_path,0,a)[0]=='INCOMPLETE'
    report['bakeoff']={'complete':True};path.write_text(json.dumps(report));assert smoke.classify_guest(tmp_path,0,a)[0]=='COMPLETE'


def test_cache_exact_keys_and_fresh_repeat():
    r=Fixture(); cache=w.ReplayCache()
    a=r.tokenize(NATURAL)
    p=[1]; source={'scope':'first'}
    first,origin,hit=cache.score(r,p,a,5,source)
    assert not hit and origin==source
    again,origin,hit=cache.score(r,list(p),list(a),5,{'scope':'second'})
    assert hit and origin==source and again is first
    assert again['total_seconds']==first['total_seconds']
    for prompt,tokens,threshold in [([2],a,5),(p,a+[1],5),(p,a,6)]:
        assert not cache.score(r,prompt,tokens,threshold,source)[2]
    assert not w.ReplayCache().score(r,p,a,5,source)[2]
    assert cache.summary()['replay_hits']==1
    assert cache.summary()['unique_replays']==4


def test_repeats_are_fresh():
    r=Fixture(); report={}; w.run_bakeoff(r,report,lambda:None,repeats=2,seed=42,threshold=5)
    assert len([c for c in r.calls if c[0]=='generate'])==4
    assert len([c for c in r.calls if c[0]=='score'])==8
    assert [x['replay_hits'] for x in report['bakeoff']['cache']['repeats']]==[4,4]
