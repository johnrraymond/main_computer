"""AI18I: deterministic checks of evidence/measurement boundaries, not GPU claims."""
from pathlib import Path
from types import SimpleNamespace
import pytest
from tools import ai18_remaining_expression as E
from tools import nanojev_ai18 as Q


def test_deck_matches_original_arithmetic_contract_and_is_bounded():
    d=E.native_deck()
    assert d==E.native_deck() and len(d)==12
    assert len({x['id'] for x in d})==12
    assert sum(x['kind']=='math' for x in d)==6
    assert sum(x['kind']=='preserve' for x in d)==6
    assert all(x['answer']!=x['wrong'] for x in d)
    for i,(a,b) in enumerate(zip(d[::2],d[1::2])):
        x=827431+619*i;y=293+31*i;z=71+13*i
        assert a['answer']==str(x-(x+y))
        assert b['answer']==str(max(-x,-z))


def test_pair_counts_and_informative_recovery_denominator():
    assert E.pair_counts({'a':True,'b':False,'c':False},{'a':False,'b':True,'c':True})==dict(n=3,baseline=1,candidate=2,corrected=2,regressed=1)
    with pytest.raises(ValueError):E.pair_counts({'a':True},{'b':True})
    d=E.native_deck()
    def observations(n):return [dict(id=c['id'],kind=c['kind'],free_correct=i<n,choice_correct=True) for i,c in enumerate(d)]
    s=E.native_summary(observations(4),observations(6),observations(2))
    assert s['math']['free_correct']['damageCases']==2
    assert s['math']['free_correct']['recovered']==1
    assert s['math']['free_correct']['originalCorrectLost']==1
    assert s['math']['free_correct']['recoveryFraction']==.5
    assert s['preserve']['choice_correct']['damageCases']==0
    assert s['preserve']['choice_correct']['recoveryFraction'] is None


def test_prediction_checkpoint_resume_and_fail_closed(tmp_path):
    d=E.native_deck();calls=[]
    def pred(c):
        calls.append(c['id'])
        if len(calls)==4:raise KeyboardInterrupt
        return dict(id=c['id'],kind=c['kind'],free_correct=True,choice_correct=False,generation=c['answer'])
    with pytest.raises(KeyboardInterrupt):E.run_arm(tmp_path,'p','100','s','ck',d,pred)
    assert len(list(tmp_path.rglob('*.json')))==3
    calls.clear()
    def resumed(c):
        calls.append(c['id']);return dict(id=c['id'],kind=c['kind'],free_correct=True,choice_correct=False,generation=c['answer'])
    rows,n=E.run_arm(tmp_path,'p','100','s','ck',d,resumed)
    assert n==9 and calls==[c['id'] for c in d[3:]]
    again,n=E.run_arm(tmp_path,'p','100','s','ck',d,lambda _:pytest.fail('repeated inference'))
    assert rows==again and n==0
    with pytest.raises(ValueError,match='REWRITE_CELL_DRIFT'):E.run_arm(tmp_path,'p','100','s','wrong',d,resumed)
    path=tmp_path/'cells'/'100'/(d[0]['id']+'.json');v=Q.read(path);v['value']['generation']='changed';Q.write(path,v)
    with pytest.raises(ValueError,match='RECEIPT_DRIFT'):E.run_arm(tmp_path,'p','100','s','ck',d,resumed)


def test_invalid_native_output_not_sealed(tmp_path):
    c=E.native_deck()[0]
    with pytest.raises(ValueError,match='OUTPUT_IDENTITY'):
        E.run_arm(tmp_path,'p','original','s',None,[c],lambda _:dict(id=c['id'],kind=c['kind'],free_correct=1,choice_correct=True,generation='x'))
    assert not list(tmp_path.rglob('*.json'))


def test_checkpoint400_chain_and_asset_validation(tmp_path):
    parent={'checkpoint_sha256':'start'};parents={300:(None,parent)};prev='start';assets={};locked={'300':parent};identity={'frozen':'source'}
    for n in range(310,401,10):
        folder=tmp_path/'control'/f'step-{n}';folder.mkdir(parents=True);ck=folder/'student.pt';ck.write_bytes(str(n).encode())
        q={'stop':'STEP_LIMIT'};Q.write(folder/'fit.json',q)
        rr={'identity':'id','previous':prev,'start':n-10,'end':n,'requested_end':n,'checkpoint_sha256':Q.sha(ck),'fit_sha256':Q.sha(folder/'fit.json')}
        Q.write(folder/'receipt.json',rr);locked[str(n)]=rr;prev=rr['checkpoint_sha256']
        for a in ('receipt.json','fit.json','student.pt'):assets[f'control/step-{n}/{a}']=Q.sha(folder/a)
    Q.write(tmp_path/'control-lock.json',{'parents':locked});Q.write(tmp_path/'identity.json',identity)
    for a in ('identity.json','control-lock.json'):assets[a]=Q.sha(tmp_path/a)
    report=dict(status='GEOMETRIC_PREDICTION_COMPLETE',reference_restored=True,production_modified=False,confirmation_accessed=False,control_final_step=400,identity='id',assets=assets)
    Q.write(tmp_path/'result.json',report)
    def verify(folder,ident,prev,start,end):
        r=Q.read(folder/'receipt.json');assert (r['identity'],r['previous'],r['start'],r['end'])==(ident,prev,start,end)
        assert r['checkpoint_sha256']==Q.sha(folder/'student.pt')
        return r,Q.read(folder/'fit.json')
    g=SimpleNamespace(digest=lambda x:'id');h=SimpleNamespace(verify_block=verify)
    p,r=E.checkpoint400(g,h,parents,tmp_path,identity);assert p.parent.name=='step-400' and r==locked['400']
    report['assets']['control/step-400/student.pt']='bad';Q.write(tmp_path/'result.json',report)
    with pytest.raises(ValueError,match='ASSET_DRIFT'):E.checkpoint400(g,h,parents,tmp_path,identity)
