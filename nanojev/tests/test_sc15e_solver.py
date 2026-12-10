import copy, json, os, subprocess, zipfile
from pathlib import Path
import pytest
from tools import nanojev_sc15e_solver_smoke as S
from tools import sc15b_executor as E
from tools.sc15d_objective import SupplyObjective
HERE=Path(__file__).resolve().parent

def test_reuses_real_flow_on_parallel_paths():
    p=subprocess.run(['node',str(HERE/'sc15e_solver_fixture.js')],capture_output=True,text=True,timeout=30);assert p.returncode==0,p.stderr;assert 'SOLVER_FIXTURE_PASS' in p.stdout

@pytest.fixture
def state():
    return {'t':1,'actors':[{'id':0,'p':0,'role':'commerce'}],'systems':[{'id':0,'owner':0,'kind':'reactor','stock':{'energy':30,'parts':0},'fleet':0,'population':10,'blockadedUntil':0},{'id':1,'owner':0,'kind':'fabricator','stock':{'energy':4,'parts':3},'fleet':1,'population':10,'blockadedUntil':0}],'routes':[],'acted':[],'metrics':{'invalid':0}}

def test_receipt_and_physical_completion(state):
    o=SupplyObjective(0,1);k='route:0:1:energy:';e=E.authorize(S.make_bundle(state,o,[k]),{'commerce'});v={'keys':['wait',k],'stateHash':'before'};t=E.propose(e,state,0,v);after=copy.deepcopy(state);after['acted']=[0];after['routes']=[{'actor':0,'i':0,'j':1,'g':'energy'}];receipt={'authority':'SC07AB','invariants':True,'actor':0,'key':k,'before':'before','after':'after'};e=E.accept(e,t,state,after,receipt,'after');assert e.status=='active'
    f={'network':{'rows':[{'id':1,'g':'energy','q':0,'d':3,'incoming':3,'outgoing':0,'fees':0}]}};streak=[];s=after
    for _ in range(3):
        n=copy.deepcopy(s);n['t']+=1;n['systems'][1]['stock']['parts']+=3;e,sample,streak=S.observe_tick(e,s,n,f,o,streak);assert sample['operatingWitness'];s=n
    assert e.status=='completed';assert E.Execution.restore(json.loads(json.dumps(e.snapshot()))).status=='completed'

def test_nominal_only_not_enough(state):
    o=SupplyObjective(0,1);after=copy.deepcopy(state);after['t']+=1;f={'network':{'rows':[{'id':1,'g':'energy','q':0,'d':3,'incoming':3,'outgoing':0,'fees':0}]}};assert not S.physical_sample(state,after,f,o)['operatingWitness'];after['systems'][1]['stock']['parts']+=3;after['systems'][1]['stock']['energy']-=1;assert not S.physical_sample(state,after,f,o)['operatingWitness']

def test_duplicate_or_foreign_refusal(state):
    o=SupplyObjective(0,1);k='route:0:1:energy:'
    with pytest.raises(ValueError,match='BAD_REALIZATION_ORDER'):S.make_bundle(state,o,[k,k])
    state['systems'][1]['owner']=1
    with pytest.raises(ValueError,match='NON_DOMESTIC_REALIZATION'):S.make_bundle(state,o,[k])

def test_recorded_nominal_witness(tmp_path):
    archive=Path(os.environ.get('SC15D_BASELINE_ARCHIVE',''))
    if not archive.is_file():pytest.skip('set SC15D_BASELINE_ARCHIVE to SC15C results')
    with zipfile.ZipFile(archive) as z:
        x=json.loads(z.read('step-0046.json'))['payload'];keys=json.loads(z.read('initial-valuation.json'))['atomicPlan']['keys']
    f=tmp_path/'case.json';f.write_text(json.dumps({'state':x['state'],'flow':x['event']['flow'],'keys':keys}),encoding='utf8')
    p=subprocess.run(['node',str(HERE/'sc15e_solver_fixture.js'),str(f)],capture_output=True,text=True,timeout=30);assert p.returncode==0,p.stderr;assert 'RECORDED_FLOW_WITNESS' in p.stdout
