from pathlib import Path
import tools
research_tools=str(Path(__file__).resolve().parents[1]/"tools")
if research_tools not in tools.__path__:tools.__path__.insert(0,research_tools)
import collections
from types import SimpleNamespace
import numpy as np
import pytest
from tools import nanojev_ai16 as P
from tools import nanojev_ai15 as A


def case(i,split='train'):
    prompt=f'{split} question {i}'
    return {'id':str(i),'population':'math','family':'toy','complexity':i%2,'prompt':prompt,'prompt_sha256':A.textsha(prompt),'donor_group':'math:toy','kind':'int','expected':str(i%2)}


def test_address_exact_and_numeric_utility():
    assert P.address([1,2],0)!=P.address([2,1],0)!=P.address([2,1],1)
    assert P.address([],0)==P.address([],1)
    assert P.utility({'correct':False,'normalized_error':.1},'wide')>P.utility({'correct':False,'normalized_error':1},'wide')
    assert P.utility({'correct':False,'normalized_error':None},'wide')==0
    assert P.utility({'correct':True},'vocabulary')==1


def test_fixed_bank_uses_observed_coverage_not_question_labels():
    es=[P.entry(v,0) for v in ([],[1],[2],[3],[4])];b={e['address']:e for e in es};rows={}
    for h,q,j,s in [('vocabulary','a',0,0),('vocabulary','b',0,0),('vocabulary','a',1,1),('vocabulary','b',2,1),('vocabulary','a',3,0),('vocabulary','b',3,0)]:
        rows[h,q,es[j]['address']]={'score':{'correct':bool(s)}}
    result=P.select_bank(b,rows,{},2)
    assert result[0]['ids']==[] and {tuple(x['ids']) for x in result[1:]}=={(1,),(2,)}
    assert result==P.select_bank(b,rows,{},2)


def test_addressing_recovers_two_activation_clusters():
    x=[[-2,0],[-1,0],[-3,0],[-4,0],[-5,0],[1,0],[2,0],[3,0],[4,0],[5,0]]
    y=[[0,1,0]]*5+[[0,0,1]]*5
    picks,_=P.fit_addresses(x,y,[[-6,0],[6,0]],7)
    assert picks['nearest']==picks['ridge']==[1,2]
    assert picks['global']==[1,1]
    assert picks['baseline']==[0,0]
    # Selection never has access to test targets.
    assert picks==P.fit_addresses(x,y,[[-6,0],[6,0]],7)[0]


def test_tie_preserves_null():
    choices,_=P.fit_addresses([[1,0],[0,1]],[[1,1],[1,1]],[[2,1]],3)
    assert choices['nearest']==choices['ridge']==choices['global']==[0]


def test_source_harvest_exact_body_and_survey_only(tmp_path):
    c=case(1);plan={'survey':[c],'seed':3};ident={'mock':1};report={'head_identities':{'vocabulary':ident},'head_admission':{'vocabulary':{'status':'COMPLETE'}},'plan_sha256':'test'};inv={f'survey/{r}/math:toy':{'rep':r,'split':'survey','group':'math:toy','ids':list(range(1,160))} for r in range(2)}
    for condition,rep,row in [('baseline',-1,-1),('taguchi',0,0)]:
        body,side=P.source_body(c,condition,rep,row,inv,plan,report)
        key={'head_identity':A.digest(ident),'plan':'test','case':c['id'],'condition':condition,'rep':rep,'row':row};rows=[{'case':c['id'],'head':'vocabulary','condition':condition,'rep':rep,'row':row,'status':'OK','prediction':'1' if body else '0','body_sha256':A.digest(body),'body_tokens':len(body)}]
        name=A.digest([c['id'],condition,rep,row])+'.json';path=tmp_path/'predictions/vocabulary/survey'/name
        A.write(path,{'key':key,'rows':rows,'sha256':A.digest(rows)})
    A.write(tmp_path/'predictions/vocabulary/confirmation/invalid.json',{'must_not_read':True})
    b,r,n=P.harvest(tmp_path,report,plan,{'inventory':inv})
    assert len(b)==len(r)==2 and n['vocabulary']==2
    bad=A.read(path);bad['rows'][0]['body_sha256']='wrong';bad['sha256']=A.digest(bad['rows']);A.write(path,bad)
    with pytest.raises(ValueError,match='BODY_RECONSTRUCTION_DRIFT'):P.harvest(tmp_path,report,plan,{'inventory':inv})


def test_matrix_resume_selection_sealing_and_reuse(tmp_path):
    train=[case(i) for i in range(10)];test=[case(i,'fresh') for i in range(4)]
    plan={'bank':[dict(P.entry(v,0),index=j) for j,v in enumerate(([],[1],[2]))],'survey':train,'confirmation':test,'seed':1,'source_identities':{'vocabulary':{'mock':True}}}
    report={};calls=[]
    class Tok:
        all_special_ids=[]
        def __len__(self):return 100
    class Mock:
        identity={'mock':True};heads=('vocabulary',);tok=Tok()
        def eligible(self,c):return True
        def predict(self,c,body,side):
            assert 'expected' not in c and 'native_expected' not in c
            if c['prompt'].startswith('fresh'):assert (tmp_path/'vocabulary-sealed-addresses.json').exists()
            calls.append((c['prompt'],body));v=int(c['id'])%2
            return {'vocabulary':str(v if body==[v+1] else 1-v)}
    features={(split,c['id']):[(-1 if int(c['id'])%2==0 else 1),0] for split,deck in [('survey',train),('confirmation',test)] for c in deck}
    legacy={('vocabulary','0',plan['bank'][0]['address']):{'prediction':'1','shard_sha256':'prior'}}
    P.run_head(SimpleNamespace(),tmp_path,report,plan,Mock(),features,{'mock':1},legacy)
    assert len(calls)==41 # 10*3 + 4*3 - one AI15 reuse
    h=report['heads']['vocabulary'];assert h['train_cells']['AI15_SURVEY']==1
    assert h['holdout']['ridge']['accuracy']==1 and h['holdout']['nearest']['accuracy']==1
    assert h['holdout']['baseline']['accuracy']==0 and h['holdout']['oracle']['accuracy']==1
    P.run_head(SimpleNamespace(),tmp_path,report,plan,Mock(),features,{'mock':1},legacy);assert len(calls)==41
    shard=next((tmp_path/'matrix').rglob('*.json'));v=A.read(shard);v['value']['predictions']['vocabulary']='bad';A.write(shard,v)
    with pytest.raises(ValueError,match='CACHE_DRIFT'):P.run_head(SimpleNamespace(),tmp_path,report,plan,Mock(),features,{'mock':1},legacy)


def test_fresh_deck_excludes_both_prior_decks(monkeypatch,tmp_path):
    prior={'survey':[case(1)],'confirmation':[case(2,'oldtest')]};r={'plan_sha256':'p','head_identities':{},'ai14_verified':{}};donors={'digest':'d'}
    monkeypatch.setattr(P,'source_inputs',lambda source:(r,prior,donors))
    b=[P.entry([],0),P.entry([1],0)];monkeypatch.setattr(P,'harvest',lambda *a:({v['address']:v for v in b},{},{}));monkeypatch.setattr(P,'historical_exclusions',lambda *a:{'history'})
    def fake_deck(seed,excluded):
        assert excluded=={'history',prior['survey'][0]['prompt_sha256'],prior['confirmation'][0]['prompt_sha256']};return [case(3,'new')]
    monkeypatch.setattr(A,'make_deck',fake_deck);monkeypatch.setattr(P,'receipts',lambda:{'test':1});A.write(tmp_path/'report.json',r)
    plan,_=P.prepare(SimpleNamespace(source=tmp_path,seed=5,bank_size=1),tmp_path/'output');assert plan['confirmation'][0]['prompt']=='new question 3'


def test_v1_migration_preserves_sealed_plan(monkeypatch):
    monkeypatch.setattr(P,'receipts',lambda:{'ai16':'new','ai15':{'same':1}})
    plan={'receipts':{'ai16':P.V1_RUNNER_SHA256,'ai15':{'same':1}}}
    before=A.digest(plan)
    assert P.verify_plan_receipts(plan)['sealed_runner_sha256']==P.V1_RUNNER_SHA256
    assert A.digest(plan)==before
    plan['receipts']['ai15']['same']=2
    with pytest.raises(ValueError,match='RESUME_PLAN_DRIFT'):P.verify_plan_receipts(plan)
    plan['receipts']={'ai16':'unknown','ai15':{'same':1}}
    with pytest.raises(ValueError,match='RESUME_PLAN_DRIFT'):P.verify_plan_receipts(plan)


def test_restore_feature_cache_without_model(tmp_path):
    plan={'survey':[case(1)],'confirmation':[case(2,'fresh')]};ident={'device':'cuda','mock':1}
    fi={'model':ident,'boundary':'empty-thinking final decoder token; original prompt only'}
    assert P.restore_features(tmp_path,plan,ident) is None
    for split in ('survey','confirmation'):
        for c in plan[split]:P.checked_cache(tmp_path/'features'/split/(c['prompt_sha256']+'.json'),{'identity':fi,'prompt_sha256':c['prompt_sha256']},lambda:[1.,2.])
    f,restored=P.restore_features(tmp_path,plan,ident)
    assert len(f)==2 and restored==fi
    with pytest.raises(ValueError,match='CACHE_DRIFT'):P.restore_features(tmp_path,plan,dict(ident,device='cpu'))


def test_cpu_backend_parity_and_exact_resume(tmp_path):
    train=[case(i) for i in range(4)];test=[case(0,'fresh')];bank=[dict(P.entry(v,0),index=j) for j,v in enumerate(([],[1],[2]))]
    original={'mock':1,'device':'cuda'};plan={'survey':train,'confirmation':test,'bank':bank,'source_identities':{'vocabulary':original}}
    calls=[]
    class Mock:
        heads=('vocabulary',);identity={'mock':1,'device':'cpu'};tok=None;bad=False
        def eligible(self,c):return True
        def predict(self,c,body,side):
            calls.append((c['prompt'],body));return {'vocabulary':'bad' if self.bad else c['id']}
    paths=[]
    for c in train:
        e=bank[0];path=tmp_path/'matrix/vocabulary/survey'/(c['prompt_sha256']+'-0.json');paths.append(path)
        k={'plan':P.plan_sha(plan),'identity':original,'split':'survey','prompt_sha256':c['prompt_sha256'],'address':e['address']}
        P.checked_cache(path,k,lambda:{'predictions':{'vocabulary':c['id']},'source':'LIVE','seconds':100})
    before=[p.read_bytes() for p in paths];m=Mock();m.bad=True
    with pytest.raises(ValueError,match='RAW_OUTPUT_MISMATCH'):P.admit_vocab_backend(tmp_path,plan,m,original)
    assert [p.read_bytes() for p in paths]==before
    m.bad=False;calls.clear();wrapper=P.admit_vocab_backend(tmp_path,plan,m,original)
    assert len(calls)==4 and wrapper.identity==original
    calls.clear();P.admit_vocab_backend(tmp_path,plan,m,original);assert not calls
    _,_,counts=P.run_matrix(None,tmp_path,plan,wrapper,{},'survey')
    assert len(calls)==8 and counts=={'resumed':4,'LIVE':8}
    assert [p.read_bytes() for p in paths]==before
    new=A.read(tmp_path/'matrix/vocabulary/survey'/(train[0]['prompt_sha256']+'-1.json'))
    assert new['key']['identity']==original and new['value']['execution_identity']['device']=='cpu'
    calls.clear();P.run_matrix(None,tmp_path,plan,wrapper,{},'survey');assert not calls
