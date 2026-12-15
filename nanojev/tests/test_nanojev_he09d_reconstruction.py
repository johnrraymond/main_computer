"""Synthetic tests of mechanics, not Fast-3 qualification."""
import copy,json
import numpy as np
import pytest
from docker.njhe09d import host as H,reconstruct as R
from docker.njhe09c import synthesis as S,packed as P
from test_nanojev_he09c_synthesis import make_stages,context,ROW
from docker.njhe09a import host as A


def fixture(seeds=(11,12,13,14,15)):
    rows=[];blocks=[]
    for seed in seeds:
        rr,bb=S.samples(make_stages(seed),ROW,A,seed);off=len(rows);rows.extend(rr);blocks.extend(dict(b,indices=[i+off for i in b['indices']],pairs={k:[i+off for i in v] for k,v in b['pairs'].items()}) for b in bb)
    return rows,blocks


def test_independent_seeds_and_prior_not_test():
    rr,bb=fixture();g,idx=R.split(rr,bb,{15},min_train_pairs=30,min_holdout_pairs=10);assert [set(b['seed'] for b in x) for x in g]==[{11,12,15},{13},{14}];assert len(set(np.concatenate(idx)))==len(rr)

@pytest.mark.parametrize('seeds,old,match', [((1,2,3,4),{1},'NEED_FIVE'),((1,2,3,4,5),{1,2,3,4},'NEED_FIVE'),((1,2,3,4,5),{1},'INSUFFICIENT_DISTINCT')])
def test_insufficient_evidence(seeds,old,match):
    rr,bb=fixture(seeds)
    with pytest.raises(ValueError,match=match):R.split(rr,bb,old)

def test_preserves_forecast_and_excludes_teacher():
    c={'role':'military','objective':'preserve','selected':99,'mathProbabilityX':.01};ctx=context(0,10);ctx['x']['meaning']='hold territory';ctx['y']['meaning']='expand territory'
    f=R.enriched(c,ctx,'beginning','long',100,A.S.D.scaled);short=R.enriched(c,ctx,'beginning','short',100,A.S.D.scaled)
    assert f['x.hyp.ordinary.energy.change']==1 and short['x.hyp.ordinary.energy.change']==0
    assert f['difference.hyp.ordinary.energy.last']==1 and f['y.meaning.word.expand']==1
    c.update(selected=2,mathProbabilityX=.9);assert R.enriched(c,ctx,'beginning','long',100,A.S.D.scaled)==f
    assert not any('selected' in k or 'mathProbability' in k for k in f)


def test_group_weights():
    rows=[dict(seed=1,pair='x')]*3+[dict(seed=1,pair='y')]+[dict(seed=2,pair='x')]*2
    w=R.weights(rows,np.arange(len(rows)));assert np.allclose([sum(w[:3]),w[3],sum(w[4:])],[.25,.25,.5])

@pytest.mark.parametrize('bits',[8,16])
@pytest.mark.parametrize('family',['linear','quadratic','interaction','cubic'])
def test_training_only_sparse_bounded_fit(bits,family):
    rr,bb=fixture();rr=H.enrich(rr,bb);g,idx=R.split(rr,bb,{15},30,10);train=idx[0];w=R.weights(rr,train);v=R.vocabulary(rr,train,w);terms=R.select_terms(v,train,w,family,8);plan,qx=R.fit(v,train,w,terms,.001,bits);assert np.array_equal(S.encode(plan,rr),qx);P.validate(plan);assert max(abs(a) for b in plan['weights'] for a in b)<2**(bits-1)
    changed=copy.deepcopy(rr)
    for i in idx[2]:changed[i]['target']=[999.,999.];changed[i]['features']['test_only']=1e8
    v2=R.vocabulary(changed,train,w);t2=R.select_terms(v2,train,w,family,8);p2,_=R.fit(v2,train,w,t2,.001,bits);assert p2==plan


def test_collision_witness():
    rr=[dict(features={'a':1},seed=1,pair='a',target=[0.,1.]),dict(features={'a':1},seed=2,pair='a',target=[1.,3.]),dict(features={'b':2},seed=2,pair='b',target=[0.,0.])];c=R.collisions(rr,[0,1,2]);assert c['cross_pair_collision_groups']==1 and c['max_target_span']==2


def test_incompatible_law():
    base=dict(referenceSHA256='a',nativeLaw={'a':'b'},mathematicalSources={'a':'b'},scenario='directed',engine='fp16');assert H.compatible(base,base);assert not H.compatible(dict(base,engine='bf16'),base);assert not H.compatible(dict(base,nativeLaw={}),base)


def test_cost_prices_smaller_public_coefficients():
    plan=dict(schema='nanojev.he09c.composition.v1',feature_version=S.VERSION,scale=4096,features=['a'],bounds=[1.],terms=[[0]],weights=[[8]],bias=[0]);ops={k:dict(median_seconds=1.) for k in ('worker_public_mul_31bit','worker_negative_public_mul_31bit','worker_public_mul_16bit','worker_public_mul_8bit','worker_add','worker_bias_encrypt','requester_encrypt','requester_decrypt')};ops['worker_public_mul_31bit']['median_seconds']=3;ops['worker_negative_public_mul_31bit']['median_seconds']=6
    rr=[dict(plain_bytes=2000)];bb=[dict(pairs={'x':[0]})];c=H.cost(plan,bb,rr,ops);assert c['estimated_worker_seconds']==3 and c['estimated_total_seconds']==5


def test_insufficient_runner_never_encrypts(tmp_path,monkeypatch):
    rr,bb=fixture((1,));pr={'phases':{'C1':{'primitives':{}}}};p=tmp_path/'prior.json';p.write_text('{}');monkeypatch.setattr(H,'ROOT',tmp_path);monkeypatch.setattr(H,'prior_report',lambda _: (p,pr));monkeypatch.setattr(H,'inventory',lambda a,b,r:(r.update(evidence={'seeds':[1],'pairs':12}) or (rr,bb,ROW,{1},{},{},{})));monkeypatch.setattr(P,'keypair',lambda:pytest.fail('unexpected HE'));assert H.main([])==1;report=json.loads(next(tmp_path.glob('run-*/report.json')).read_text());assert report['status']=='FRONTIER_INSUFFICIENT_INDEPENDENT_EVIDENCE' and report['he_execution']=='NOT_RUN'


def test_bounded_end_to_end_screen(tmp_path,monkeypatch):
    rr,bb=fixture();ops={k:{'median_seconds':.1} for k in ('worker_public_mul_31bit','worker_negative_public_mul_31bit','worker_public_mul_16bit','worker_public_mul_8bit','worker_add','worker_bias_encrypt','requester_encrypt','requester_decrypt')};pr={'phases':{'C1':{'primitives':ops}}};p=tmp_path/'prior.json';p.write_text('{}');monkeypatch.setattr(H,'ROOT',tmp_path);monkeypatch.setattr(H,'prior_report',lambda _: (p,pr));monkeypatch.setattr(H,'inventory',lambda a,b,r:(r.update(evidence={'seeds':[11,12,13,14,15],'pairs':60}) or (rr,bb,ROW,{15},{},{},{})));original=R.split;monkeypatch.setattr(R,'split',lambda r,b,o:original(r,b,o,30,10));monkeypatch.setattr(H,'FAMILIES',('linear',));monkeypatch.setattr(H,'DIMENSIONS',(8,));monkeypatch.setattr(H,'RIDGES',(.03,));monkeypatch.setattr(H,'BITS',(16,));monkeypatch.setattr(P,'keypair',lambda:pytest.fail('unexpected HE'));H.main(['--no-encrypted']);report=json.loads(next(tmp_path.glob('run-*/report.json')).read_text());assert report['status'] in ('FRONTIER_NO_QUALIFIED_COMPOSITION','PASS_INDEPENDENT_CLEAR_ONLY'),report.get('error');assert len(report['candidates'])==4 and 'test' in report and report['he_execution']=='NOT_RUN'
