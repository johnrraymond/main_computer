from pathlib import Path
from types import SimpleNamespace
from dataclasses import dataclass,asdict
import hashlib,json
import numpy as np
import pytest
import directional as D
import engine_bakeoff as E
from rewrite import artifact


def test_fit_signed_actual_contrasts_and_packed_blocks():
    rng=np.random.default_rng(123); x=rng.normal(size=(96,11));p=artifact(rng.normal(size=11),.2);p.update(u=rng.normal(size=(2,11)),q=np.array([.2,-.1]),powers=np.array([2,2]))
    from rewrite import evaluate
    v=evaluate(x,p);y=np.stack([2*v+.3,2*v+.3+x[:,0]*.6,2*v+.3-x[:,1]*.8],axis=1)
    m,stats=D.fit(x,y,p,.001);test=rng.normal(size=(23,11));arms=np.arange(len(test))%3
    assert stats['unique_prompt_count']==96
    assert stats['contrast_mae']['plus']<.001 and stats['contrast_mae']['minus']<.001
    assert np.max(abs(D.score(test,arms,m)-D.packed_clear(test,arms,m,slots=64)))<1e-9
    assert np.any(abs(D.score(test,np.ones(len(test),int),m)-D.score(test,np.zeros(len(test),int),m))>1e-4)
    with pytest.raises(ValueError,match='NO_REAL_DONOR_RESPONSE'):D.fit(x,np.repeat(y[:,:1],3,axis=1),p)

@dataclass
class Profile:
    channels:tuple=('phase','short','long')
    scales:tuple=(120,100,80)
    requests:int=54

class Encoder:
    def choice(self,q):return [len(q)], [362,425]
    def from_ids(self,ids,p):return np.array([ids[0],1.])

def digest(v):return hashlib.sha256(json.dumps(v).encode()).hexdigest()
def requests(c,ctx,phase,p):
    for ch in p.channels:
        for w in p.scales:
            for rev in (False,True):
                for arm in D.ARMS:yield f'{ch}-{w}-{rev}',dict(id=c['id'],channel=ch,W=w,reverse=rev,arm=arm)

def jsave(p,v):p.write_text(json.dumps(v))
N=SimpleNamespace(requests=requests,H=SimpleNamespace(digest=digest,save=jsave),J=SimpleNamespace(jsonline=lambda f,v:f.write(json.dumps(v)+'\n')),asdict=asdict)

class EncryptedFixture:
    def __init__(self):self.calls=0
    def score(self,x,arms):
        self.calls+=len(x)
        # Distinct signed response and distinct order; prove only worker's
        # output feeds the signed aggregation, not the clear scorer.
        return 10+arms*3+x[:,0]*.01

def test_live_sampler_uses_worker_and_full_contract(tmp_path,monkeypatch):
    p=dict(weights=np.zeros((3,2)),bias=np.zeros(3),u=np.zeros((0,2)),q=np.zeros(0),powers=np.zeros(0,int));worker=EncryptedFixture()
    s=E.TranslatedSampler(tmp_path,N,Profile(),Encoder(),{},p,worker)
    monkeypatch.setattr(D,'score',lambda *a:pytest.fail('clear fallback'))
    result=s.sample_many([({'id':'one'},{}),({'id':'two'}, {})],'beginning')
    assert worker.calls==s.calls==108 and s.pairs==2
    assert s.diagnostics()['encryptedDuringGame'] and s.diagnostics()['donorResponseReadouts']==72
    assert set(result[0])==set(Profile().channels)
    rows=list(E.lines(tmp_path/'predictions.jsonl'));assert len(rows)==108 and all(x['source']=='decrypted-ckks' for x in rows)
    for ch in result[0]:
        for w,arms in result[0][ch].items():
            for a,v in arms.items():
                vals=[r['marginX'] for r in rows if r['id']=='one' and r['channel']==ch and r['W']==w and r['arm']==a];assert v==np.mean(vals)
    assert set(rows[i]['arm'] for i in range(3))==set(D.ARMS)


def test_worker_failure_never_uses_clear(tmp_path,monkeypatch):
    class Fail:
        def score(self,*a):raise RuntimeError('HE_FAILED')
    s=E.TranslatedSampler(tmp_path,N,Profile(),Encoder(),{},None,Fail());monkeypatch.setattr(D,'score',lambda *a:pytest.fail('clear fallback'))
    with pytest.raises(RuntimeError,match='HE_FAILED'):s.sample_many([({'id':'one'}, {})],'beginning')
    assert s.calls==0 and not (tmp_path/'predictions.jsonl').exists()


def test_native_capture_requires_complete_exact_prompts(tmp_path):
    prep=[({'id':'one'}, {})];rows=[]
    for q,e in N.requests(*prep[0],'beginning',Profile()):rows.append(dict(e,logits=[3.,1.],promptSHA256=digest(q),inputSHA256=digest([len(q)]),labelTokenIDs=[362,425]))
    got=E.group_predictions(prep,'beginning',N,Profile(),list(reversed(rows)));assert len(got)==54 and all(r['rawMargin']==2 for r in got)
    x,y=E.calibration_rows(got,Encoder(),{},N.H);assert len(x)==18 and y.shape==(18,3)
    with pytest.raises(ValueError,match='NATIVE_REQUEST_COVERAGE'):E.group_predictions(prep,'beginning',N,Profile(),rows[:-1])
    with pytest.raises(ValueError,match='NATIVE_PROMPT_HASH'):E.group_predictions(prep,'beginning',N,Profile(),[dict(rows[0],promptSHA256='bad'),*rows[1:]])


def test_readout_compare_only_same_input(tmp_path):
    a=tmp_path/'a';b=tmp_path/'b';common=dict(promptSHA256='p',inputSHA256='i',labelTokenIDs=[362,425],channel='phase',W=100,reverse=False)
    A=[dict(common,arm=arm,rawMargin=i) for i,arm in enumerate(D.ARMS)]
    B=[dict(common,arm=arm,rawMargin=i+.1) for i,arm in enumerate(D.ARMS)]+[dict(common,promptSHA256='different',arm='neutral',rawMargin=999)]
    for p,rs in ((a,A),(b,B)):p.write_text(''.join(json.dumps(r)+'\n' for r in rs))
    result=E.compare_readouts(a,b);assert result['shared']['count']==3 and result['candidate_readouts']==4
    assert result['directional_contrasts']['plus']['mae']<1e-12


def test_real_native_profile_and_evaluator():
    import sys
    sys.path.insert(0,str(E.NANO))
    from tools import nanojev_sc27m_matched_games as M
    profile,spec,width=M.configurations('fp16')[-1]
    assert profile.requests==54 and profile.directed and profile.reverse and profile.channels==('phase','short','long')
    case=dict(mathProbabilityX=.57,xIndex=0,yIndex=1);row=dict(id=1,gain=20,beginning=1,short=1,long=1)
    channels={ch:{w:dict(neutral=.03,plus=.04,minus=-.02) for w in profile.scales} for ch in profile.channels}
    result=M.J.evaluate(case,channels,row,'beginning',profile.scales)
    assert set(result['aggregate']['arms'])==set(D.ARMS)
    assert result['aggregate']['arms']['plus']!=result['aggregate']['arms']['minus']


def test_response_permission_race_recovers_without_resubmission(tmp_path,monkeypatch):
    response=tmp_path/'000013.json';response.write_text('{"status":"PASS","sequence":13}')
    w=E.HEProcess.__new__(E.HEProcess);w.root=tmp_path;w.timeout=1;w.proc=SimpleNamespace(poll=lambda:None)
    original=E.read;attempts=[]
    def transient(path):
        attempts.append(path)
        if len(attempts)<=3:raise PermissionError(13,'sharing violation',str(path))
        return original(path)
    monkeypatch.setattr(E,'read',transient)
    assert w.wait(response)=={'status':'PASS','sequence':13}
    assert attempts==[response]*4


def test_response_permission_timeout_is_bounded(tmp_path,monkeypatch):
    w=E.HEProcess.__new__(E.HEProcess);w.root=tmp_path;w.timeout=.02;w.proc=SimpleNamespace(poll=lambda:None)
    def locked(path):raise PermissionError(13,'sharing violation',str(path))
    monkeypatch.setattr(E,'read',locked)
    with pytest.raises(TimeoutError,match='HE_RESPONSE_TIMEOUT') as exc:w.wait(tmp_path/'response.json')
    assert isinstance(exc.value.__cause__,PermissionError)


def test_response_invalid_json_is_not_silently_accepted(tmp_path):
    w=E.HEProcess.__new__(E.HEProcess);w.root=tmp_path;w.timeout=1;w.proc=SimpleNamespace(poll=lambda:None)
    p=tmp_path/'invalid.json';p.write_text('not json')
    with pytest.raises(json.JSONDecodeError):w.wait(p)


def test_response_missing_and_worker_exited_fails(tmp_path):
    w=E.HEProcess.__new__(E.HEProcess);w.root=tmp_path;w.timeout=1;w.proc=SimpleNamespace(poll=lambda:1,returncode=1)
    with pytest.raises(RuntimeError,match='HE_PROCESS_EXIT:1'):w.wait(tmp_path/'missing.json')
