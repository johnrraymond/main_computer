import copy, json, subprocess
from pathlib import Path
import pytest
from tools import nanojev_sc15g_dependency_smoke as G, sc15b_executor as E


def test_joint_native_flow_fixture():
    p=subprocess.run(['node',str(Path(__file__).with_name('sc15g_dependency_fixture.js'))],capture_output=True,text=True,timeout=30)
    assert p.returncode==0,p.stderr
    assert 'SC15G_JOINT_FIXTURE_PASS' in p.stdout


def initial():
    return {'t':0,'actors':[{'id':0,'p':0,'role':'commerce'}],'systems':[{'id':i,'owner':0} for i in range(3)],'routes':[],'acted':[],'metrics':{'invalid':0}}


def review(keys):
    return {'objective':{'polity':0,'target':2},'status':'PARTIAL_JOINT_IMPROVEMENT','selected':{'keys':keys,'otherCoverageLoss':[]}}


def test_replanning_preserves_completed_receipts_and_invalidates_tokens():
    s=initial();o={'polity':0,'target':2};e=G.new_objective(s,o);a,b,c='route:0:1:energy:','route:1:2:energy:','route:1:2:ore:';v={'keys':[a,b,c],'stateHash':'before'}
    e=G.replan(e,s,review([a,b]),v);token=E.propose(e,s,0,v);after=copy.deepcopy(s);after['acted']=[0];after['routes']=[{'actor':0,'i':0,'j':1,'g':'energy'}];receipt={'authority':'SC07AB','invariants':True,'actor':0,'key':a,'before':'before','after':'after'};e=E.accept(e,token,s,after,receipt,'after');assert e.cursor==1
    after['acted']=[];after['t']=1;v={'keys':[b,c],'stateHash':'new'};old=E.propose(e,after,0,v);new=G.replan(e,after,review([c]),v);assert new.cursor==1 and new.evidence==e.evidence and new.bundle.stages[0]==e.bundle.stages[0] and new.revision>e.revision
    assert E.Execution.restore(json.loads(json.dumps(new.snapshot()))).transient()==new.transient();assert E.propose(new,after,0,v)['key']==c
    with pytest.raises(ValueError,match='STALE_TOKEN'):E.accept(new,old,after,after,receipt,'after')
    with pytest.raises(ValueError,match='LEGAL_REALIZATION_DRIFT'):G.replan(new,after,review(['route:0:2:ore:']),v)
    assert G.replan(new,after,review([c]),v)==new


def test_no_replan_when_interrupted_or_new_objective():
    s=initial();e=G.new_objective(s,{'polity':0,'target':2});v={'keys':[]};x=review([]);x['objective']['target']=1
    with pytest.raises(ValueError,match='OBJECTIVE_DRIFT'):G.replan(e,s,x,v)
    with pytest.raises(ValueError,match='OBJECTIVE_SCOPE'):G.replan(E.command(e,'interrupt','test'),s,review([]),v)


def make_sample(t,energy_before=8,energy_after=8):
    return {'turn':t,'networkStocks':{g:{'totalBefore':20,'totalAfter':20,'producers':{'0':{'before':10,'after':10}}} for g in ('ore','energy')},'inputs':{'ore':4,'energy':4},'targetStockBefore':{'ore':0,'energy':energy_before},'targetStockAfter':{'ore':0,'energy':energy_after},'flags':{'fullOutputLowerBound':True,'stableCapacityAndRecipe':True,'jointNominalFull':False,'ownershipPreserved':True}}


def test_physical_witness_is_not_nominal_and_refuses_depletion():
    s=[make_sample(t) for t in (1,2,3)];assert G.window_witness(s)
    s[-1]['targetStockAfter']['energy']=7;assert not G.window_witness(s)
    s[-1]['targetStockAfter']['energy']=8;s[-1]['flags']['fullOutputLowerBound']=False;assert not G.window_witness(s)
    s[-1]['flags']['fullOutputLowerBound']=True;s[-1]['networkStocks']['ore']['producers']['0']['after']=9;assert not G.window_witness(s)
    s[-1]['networkStocks']['ore']['producers']['0']['after']=10;s[-1]['turn']=4;assert not G.window_witness(s)


def test_matched_control_detects_displaced_shortfall():
    base={'samples':[{'turn':1,'reserves':{'0:energy':{'coverage':1,'demand':2,'after':2},'2:ore':{'coverage':0,'demand':4,'after':0}}}], 'metrics':dict.fromkeys(('shortages','production','populationLost','attrition','routeShipments','invalid'),0)}
    improved=copy.deepcopy(base);improved['metrics']['production']=6;assert G.compare(improved,base,{'target':2})['noDisplacementProxy']
    improved['samples'][0]['reserves']['0:energy']['after']=1;assert not G.compare(improved,base,{'target':2})['noDisplacementProxy']
