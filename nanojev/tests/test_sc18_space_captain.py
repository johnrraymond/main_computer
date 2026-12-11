"""SC18 operational selection and preserved SC14B behavior."""
import copy
import json
from pathlib import Path
import subprocess
from types import SimpleNamespace
import pytest
from tools import nanojev_space_captain as launch
from tools import nanojev_space_captain_planner as P
B=P.B
HERE=Path(__file__).resolve().parents[1]/'tools'


def spec(width=4):return P.plan_for(7,1,B.S.BASE,width)['spec']


def node(code,*args):
    r=subprocess.run(['node','-e',code,*map(str,args)],cwd=HERE,capture_output=True,text=True,encoding='utf-8',timeout=300)
    assert r.returncode==0,r.stderr
    return json.loads(r.stdout)


def test_schema_dispatch(monkeypatch,tmp_path):
    calls=[];monkeypatch.setattr(launch,'import_module',lambda n:SimpleNamespace(main=lambda a:calls.append((n,a))))
    root=tmp_path/'new';launch.main(['--root',str(root)]);assert calls[-1][0]=='tools.nanojev_space_captain_planner'
    launch.main(['--root',str(root),'--legacy-atomic']);assert calls[-1][0]=='tools.nanojev_sc14b_experiment'
    root.mkdir();(root/'plan.json').write_text(json.dumps({'payload':{'schema':B.SCHEMA}}))
    launch.main(['--root',str(root),'--verify']);assert calls[-1][0]=='tools.nanojev_sc14b_experiment'
    (root/'plan.json').write_text(json.dumps({'payload':{'schema':P.SCHEMA}}))
    launch.main(['--root',str(root),'--verify']);assert calls[-1][0]=='tools.nanojev_space_captain_planner'
    with pytest.raises(SystemExit):launch.main(['--root',str(root),'--legacy-atomic'])
    (root/'plan.json').write_text(json.dumps({'payload':{'schema':'unknown'}}))
    with pytest.raises(SystemExit):launch.main(['--root',str(root)])


def test_nonmilitary_exact_parity():
    s=B.game('current','start',seed=62027166)['state'];caps=[0]
    ordinary=B.game('current','plan',state=s,actor=0,capitalIDs=caps,width=4)
    p=P.forecast(s,0,caps,4)
    assert p.pop('security') is None;assert p.pop('originalIndices')==ordinary['selection']['indices'];assert p==ordinary
    p.update(security=None,originalIndices=ordinary['selection']['indices'])
    old=B.compose_forecast(ordinary,p['keys'],caps,spec(),None);new=P.compose_plan(p,p['keys'],caps,spec())
    for k in old:
        if k!='goal':assert old[k]==new[k],k


@pytest.fixture(scope='module')
def coalition():
    # Historical fixture maker and law are kept byte-identical. The new planner
    # must match the envelope, not just choose the same hand-authored action.
    return node(r'''const Q=require('./sc17l_coalition_check.js'),J=require('./sc17l_synthesis.js'),P=require('./space_captain_security.js');
const L=require('../../game_projects/webgl-demo/tools/gameplay-prototype/campaign/galaxy/laboratory/lab.js'),M=require('./sc13a_expanded_game.js'),assert=require('node:assert/strict');
const rows=[];
for(const seed of [62027163,62027164,62027165,62027167])for(const pact of [false,true]){
 const {s,cap,sources}=Q.make(seed,pact),v=L.observation(s,2),legal=L.actions(s,2),before=JSON.stringify(s),p=P.plan(s,2,'current',[cap],4);
 assert.equal(JSON.stringify(s),before);assert.deepEqual(p.security,J.envelope(v,s.acted,legal,12));
 const hidden=L.copy(s);hidden.systems[sources[0]].fleet+=7;L.seal(hidden);for(const g of L.goods)hidden.initial.stock[g]-=hidden.ledger.source[g]-hidden.ledger.sink[g];hidden.initial.credits-=hidden.ledger.creditsSource-hidden.ledger.creditsSink;M.validate(hidden);
 assert.deepEqual(L.observation(hidden,2),v);assert.deepEqual(P.envelope(L.observation(hidden,2),hidden.acted,L.actions(hidden,2),12),p.security);
 const actual=Object.fromEntries(legal.map(a=>[L.key(a),Q.scripted(s,cap,sources,a,[1,2]).held]));
 rows.push({seed,pact,cap,p,actual});
}console.log(JSON.stringify(rows));''')


def test_coalition_full_planner(coalition):
    for r in coalition:
        p=r['p'];d=P.compose_plan(p,p['keys'],[r['cap']],spec())
        winner=max(range(len(p['keys'])),key=d['scores'].__getitem__)
        assert p['keys'][winner]==f"recruit:{r['cap']}:-1::"
        assert r['actual'][p['keys'][winner]] and not r['actual'][p['keys'][0]]
        assert winner in d['eligibleFinalists'] and winner in d['securityEligible']
        assert d['modelCalls']==0


def test_receipt_refuses_inconsistent_risk(coalition):
    p=copy.deepcopy(coalition[0]['p']);p['security']['rows'][0]['jointLoss']^=1
    with pytest.raises(ValueError,match='SC18_LOSS_DRIFT'):P.compose_plan(p,p['keys'],[coalition[0]['cap']],spec())


def test_promotion_and_tier_precedence(coalition):
    r=coalition[0];p=copy.deepcopy(r['p']);keys=p['keys'];caps=[r['cap']]
    allowed=P.security_tier(p['security'],keys)
    # Build a deliberate screening-omission test from the real legal paths:
    # keep wait only in the original screen and admit the best-tier deep paths.
    # If more than two legal alternatives are best-tier, take the exact top two.
    assert 0 not in allowed
    extras=sorted(allowed,key=lambda i:(-p['short'][i],i))[:2]
    by={c['index']:c for c in p['deep']}
    assert all(i in by for i in extras)
    p['originalIndices']=[0];p['selection']['indices']=[0]+extras
    p['selection']['reason']={str(i):'security' if i else 'wait-reference' for i in [0]+extras}
    p['deep']=[dict(by[i],nomination=p['selection']['reason'][str(i)]) for i in [0]+extras]
    d=P.compose_plan(p,keys,caps,spec());assert d['securityPromotions']==extras
    assert max(range(len(keys)),key=d['scores'].__getitem__) in extras
    # Ensure an otherwise dominant unsafe root cannot eliminate a secure root.
    unsafe=p['deep'][0];safe=p['deep'][1]
    monkey=lambda c:[100.] if c['index']==unsafe['index'] else [0.]
    original=B.R.dominance_vector
    try:
        B.R.dominance_vector=monkey
        d=P.compose_plan(p,keys,caps,spec());assert d['eligibleFinalists']==extras
    finally:B.R.dominance_vector=original
