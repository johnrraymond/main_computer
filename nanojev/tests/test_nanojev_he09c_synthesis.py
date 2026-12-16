"""Unit and local real-Paillier ABI tests; no synthetic qualification evidence."""
import copy,json,math,sys
from pathlib import Path
import numpy as np
import pytest
from docker.njhe09c import synthesis as S,packed as P,host as H
from docker.njhe09a import host as A

@pytest.fixture(scope='module')
def key():return P.keypair()

@pytest.fixture
def plan():return dict(schema='nanojev.he09c.composition.v1',feature_version=S.VERSION,scale=4096,features=['a','b'],bounds=[4.,3.],terms=[[0],[0,1],[1,1]],weights=[[230,-125,410],[-771,0,-223]],bias=[123,-456],ridge=.1,requester_nonlinear=True,output_boundary='margin')

@pytest.mark.parametrize('values',[[1,-2,3,-4],[-99,-10,-1],[0,0,0],[123,-123,0,-1]])
def test_signed_radix(values):assert P.unpack_signed(P.pack_signed(values,12),12,len(values))==values

def test_digit_bounds():
    with pytest.raises(ValueError,match='SIGNED_DIGIT_RANGE'):P.pack_signed([128],8)
    with pytest.raises(ValueError,match='PACKED_CARRY'):P.unpack_signed(100000,8,1)

def test_public_bound(plan):
    l=P.validate(plan);assert l['bound']<2**(l['bits']-1) and l['lanes']*l['bits']<=2044
    assert P.wire_bytes(plan,9)==2+10+5*512
    assert P.wire_bytes(plan,l['lanes']+1)==2*(2+10+5*512)

def test_plan_reject_invalid(plan):
    p=copy.deepcopy(plan);p['weights'][0][0]=2**31
    with pytest.raises(ValueError,match='COEFFICIENT_RANGE'):P.validate(p)
    p=copy.deepcopy(plan);p['terms'][0]=[7]
    with pytest.raises(ValueError,match='FEATURE_PLAN'):P.validate(p)

def test_live_randomized_encrypted_signed_packing(plan,key):
    n,k=key;x=[[-4096,4096,0],[1,-2,3],[4096,-4096,4096],[0,0,0]]
    a=P.make_request(n,plan,x);b=P.make_request(n,plan,x);assert a!=b
    reply=P.worker_eval(n,plan,a);got,t=P.decode_response(n,k,plan,reply,len(x));assert np.array_equal(got,S.clear_integer(plan,x));assert t>=0
    assert len(a)+len(reply)==P.wire_bytes(plan,len(x))
    with pytest.raises(ValueError,match='REQUEST_RANGE'):P.make_request(n,plan,[[4097,0,0]])
    with pytest.raises(ValueError,match='REQUEST_FRAME'):P.worker_eval(n,plan,a[:-1])

def test_single_output_and_persistent_worker(tmp_path,plan,key):
    n,k=key;plan['weights']=plan['weights'][:1];plan['bias']=plan['bias'][:1];p=tmp_path/'public.json';p.write_text(json.dumps(plan));x=[[1,2,-3],[-4,5,6]]
    with P.Session(n,plan,p,timeout=15) as worker:
        for xx in [x,x[::-1]]:
            frame=P.make_request(n,plan,xx);reply,_=worker.exchange(frame);got,_=P.decode_response(n,k,plan,reply,len(xx));assert np.array_equal(got,S.clear_integer(plan,xx))
    assert worker.proc is None

def test_primitive_catalog(key):
    n,k=key;ops=P.catalog(n,k,[-100,0,22,4096,-4096],repeats=1);assert all(x['exact_integer'] and x['median_seconds']>=0 for x in ops.values());assert 'worker_public_mul_31bit' in ops and 'worker_add' in ops

ROW=dict(beginning=1.,middle=1.,endgame=1.,short=1.,long=1.,gain=2.)

def context(t,ident):
    return dict(fixed={'actor':{'role':'military','objective':'preserve'},'systems':{str(ident):{'owner':2,'fleet':t+1,'id':ident}}},scalable={f'system.{ident}.stock.energy':{'value':12+t,'upperBound':None}},forecastFields=['capitalHeld','energy'],x=dict(order={'k':'wait'},meaning='Wait',fixedLaw=None,referenceForecast=[dict(hypothesis='ordinary',checkpoints=[[1,1,10+t],[2,1,11+t]])]),y=dict(order={'k':'recruit','i':ident},meaning='Recruit',fixedLaw=None,referenceForecast=[dict(hypothesis='ordinary',checkpoints=[[1,1,11+t],[2,1,12+t]])]))

def make_stages(seed=13):
    stages=[]
    for turn,phase in enumerate(('beginning','middle','endgame')):
        for stage in ('strategic','execution'):
            pairs=[];contexts={};items=[]
            for j in range(2):
                ident=f'{seed}-{turn}-{stage}-{j}';case=dict(id=ident,role='military',objective='preserve',mathProbabilityX=.47,yIndex=j+1,yScore=1.)
                ctx=context(turn+j,10+j);contexts[ident]=dict(case=case,context=ctx,phase=phase);rs={}
                for ch in ('phase','short','long'):
                    for w in (120,100,80):
                        for rev in (False,True):
                            for arm,level in [('neutral',0),('plus',1)]:
                                m=-.08*(j+1)+.001*(w-100)+.015*turn+level*.01;z=dict(id=ident,channel=ch,W=w,reverse=rev,arm=arm,logits=[m/2,-m/2] if not rev else [-m/2,m/2],inputSHA256=f'{ident}-{ch}-{w}-{rev}',labelTokenIDs=[1,2]);rs[ch,w,arm,rev]=z;items.append(dict(index=len(items),expected=z,request=('fixture unit test original prompt text '*60,level)))
                v=A.selected_plus(case,ROW,phase,rs);pairs.append(dict(case,aggregate={'arms':{'plus':v}}))
            d=dict(turn=turn,actor=0,phase=phase,stage=stage,anchor=0,pairs=pairs,selected=A.A.choose({x['yIndex']:x['yScore'] for x in pairs},0,pairs,'plus'));stages.append(dict(decision=d,contexts=contexts,items=items))
    return stages

@pytest.fixture
def dataset():return S.samples(make_stages(),ROW,A,13)

def test_features_only_prompt_fields():
    c=dict(role='military',objective='preserve',id='do not leak',mathProbabilityX=.1,yScore=999,selected=5);ctx=context(0,10);a=S.features(c,ctx,'beginning','short',100,A.S.D.scaled);c.update(id='different',mathProbabilityX=.9,yScore=-99,selected=0);ctx2=context(0,45);b=S.features(c,ctx2,'endgame','short',100,A.S.D.scaled);assert a==b;assert not any('do not leak' in k or 'selected' in k or 'mathProbability' in k for k in a)
    long=S.features(c,ctx,'beginning','long',100,A.S.D.scaled);assert long['y.forecast.mean.energy']!=a['y.forecast.mean.energy']
    scaled=S.features(c,ctx,'beginning','short',120,A.S.D.scaled);assert scaled['observed.quantities.system.*.stock.energy']!=a['observed.quantities.system.*.stock.energy']

def test_exact_compressed_decision_contract(dataset):
    rows,blocks=dataset;assert len(rows)==108 and sum(len(b['stage']['items']) for b in blocks)==432
    m=S.evaluate(rows,blocks,np.array([r['target'] for r in rows]),ROW,A);assert S.accepted(m,1e-6)
    rr,bb=S.signal_samples(rows,blocks);assert len(rr)==12;assert S.accepted(S.evaluate(rr,bb,np.array([r['target'] for r in rr]),ROW,A,'signal'),1e-6)

def test_whole_turn_split(dataset):
    rows,blocks=dataset;bs,idx,scope=S.split(rows,blocks);assert scope=='HELD_OUT_LATER_TURN_SAME_CAMPAIGN'
    assert [set(b['stage']['decision']['turn'] for b in v) for v in bs]==[{0},{1},{2}];assert not set(idx[0])&set(idx[2]);assert len(set(np.concatenate(idx)))==len(rows)
    with pytest.raises(ValueError,match='NEED_THREE_DISTINCT_TURNS'):S.split(rows,[b for b in blocks if b['stage']['decision']['turn']<2])

def test_cross_seed_split(dataset):
    rows,blocks=dataset;rr=[];bb=[]
    for seed in (1,2,3):
        k=len(rr);rr.extend(rows);bb.extend([dict(b,seed=seed,indices=[i+k for i in b['indices']],pairs={p:[i+k for i in ids] for p,ids in b['pairs'].items()}) for b in blocks])
    bs,_,scope=S.split(rr,bb);assert scope=='HELD_OUT_CAMPAIGN_SEED';assert [set(b['seed'] for b in v) for v in bs]==[{1},{2},{3}]

@pytest.mark.parametrize('family',S.FAMILIES)
@pytest.mark.parametrize('mode',['margin','signal'])
def test_fit_exact_integer_and_no_test_label_leakage(dataset,family,mode):
    rows,blocks=dataset
    if mode=='signal':rows,blocks=S.signal_samples(rows,blocks)
    _,idx,_=S.split(rows,blocks);v=S.vocabulary(rows,idx[0]);terms=S.build_terms(v,idx[0],family,8);plan,qx=S.fit(v,idx[0],terms,.1)
    modified=copy.deepcopy(rows)
    for i in idx[2]:modified[i]['target']=[10000.]*len(modified[i]['target']);modified[i]['features']['test-only']=1e20
    u=S.vocabulary(modified,idx[0]);other,_=S.fit(u,idx[0],S.build_terms(u,idx[0],family,8),.1);assert plan==other;assert np.array_equal(qx,S.encode(plan,rows));P.validate(plan);assert np.isfinite(S.clear(plan,qx)).all()

def test_estimated_wire_and_current_cerium_rejection(dataset,plan):
    rows,blocks=dataset;ops={k:{'median_seconds':.1} for k in ('worker_public_mul_31bit','worker_negative_public_mul_31bit','worker_add','worker_bias_encrypt','requester_encrypt','requester_decrypt')};v=P.estimate(plan,blocks,rows,ops);assert v['frames']==12 and v['worker_ct_ct_multiplications']==0 and v['request_and_response_bytes']==12*P.wire_bytes(plan,9);assert v['over_budget_pairs']==0
    assert H.cerium_static(rows,blocks)['status']=='REJECT_PROFILE_WIRE_SCREEN'

def test_end_to_end_pipeline_local_fixture(tmp_path,monkeypatch,dataset):
    rows,blocks=dataset;monkeypatch.setattr(H,'ROOT',tmp_path);monkeypatch.setattr(H,'load_workload',lambda _: (rows,blocks,ROW,dict(receipts=[dict(decision_readouts=432,world_readouts=648)])));monkeypatch.setattr(S,'DIMENSIONS',(8,));monkeypatch.setattr(S,'RIDGES',(.1,));monkeypatch.setattr(H,'retained_cerium_evidence',lambda:{});H.main(['--no-encrypted']);r=json.loads(next(tmp_path.glob('run-*/report.json')).read_text());assert r['status'].startswith('FRONTIER'),r.get('error');assert set(r['phases'])=={'C1','C2','C3','C4'};assert r['phases']['C4']['encrypted_status']=='SKIPPED_BY_OPERATOR';assert len(r['candidates'])==8

def test_clipping_cannot_hide_wrong_neural_influence():
    m=dict(stage_agreement=2,stage_count=2,pair_agreement=5,pairs=5,max_probability_error_pp=0.,max_requested_shift_error_pp=10.)
    assert not S.accepted(m,3.)

def test_live_host_roundtrip(tmp_path,key,plan):
    n,k=key;p=tmp_path/'public.json';p.write_text(json.dumps(plan));rows=[dict(features={'a':.5,'b':-.5},plain_bytes=2000,feature_seconds=.001),dict(features={'a':-1.},plain_bytes=2000,feature_seconds=.002)];x=S.encode(plan,rows);blocks=[dict(seed=1,stage=dict(decision=dict(turn=0,stage='strategic')),pairs={'p':[0,1]})]
    got,r=H.live(n,k,plan,x,rows,blocks,p,10);assert np.array_equal(got,S.clear(plan,x));assert r['request_and_response_bytes']==P.wire_bytes(plan,2) and r['max_ratio']<=10 and r['worker_receives_private_key'] is False and r['worker_bootstraps']==0

def test_validation_live_scope_same_pair_ids(dataset):
    rows,blocks=dataset;sr,sb=S.signal_samples(rows,blocks);_,_,_=S.split(rows,blocks);g,_,_=S.split(rows,blocks);s,_,_=S.split(sr,sb)
    a=H.representative_validation(g[1]);b=H.representative_validation(s[1]);assert [list(x['pairs']) for x in a]==[list(x['pairs']) for x in b];assert {x['stage']['decision']['stage'] for x in a}=={'strategic','execution'}
    assert all(x['stage']['decision']['turn']==1 for x in a)
