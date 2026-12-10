import json, os, subprocess, zipfile
from pathlib import Path
import pytest
from tools import nanojev_sc15d_smoke as D
from tools.sc15d_objective import SupplyObjective, path_bound, progress, compact_transient
HERE=Path(__file__).resolve().parents[1]/'tools'

def fixture():
    state={'t':4,'systems':[{'id':i,'owner':2,'blockadedUntil':0} for i in (13,14,15)],'links':[{'a':13,'b':14,'capacity':8},{'a':14,'b':15,'capacity':8}],'routes':[]}
    flow={'network':{'rows':[{'id':i,'g':'energy','q':q,'d':d,'incoming':0,'outgoing':0,'fees':0} for i,q,d in ((13,60,1),(14,0,2),(15,0,3))]}}
    return state,flow

def test_path_bound_and_unknown():
    s,f=fixture();o=SupplyObjective(2,15);r=path_bound(o,s,f,[13,14,15]);assert r['status']=='PATH_INADEQUATE' and r['maximumAvailable']==1 and r['maximumCoverage']==1/3
    f['network']['rows'][1]['d']=0;assert path_bound(o,s,f,[13,14,15])['status']=='NOT_RULED_OUT'
    s['routes']=[{'i':17,'j':15,'g':'energy'}];assert path_bound(o,s,f,[13,14,15])['status']=='UNKNOWN'

def test_objective_progress_and_compact_unknown():
    s,f=fixture();o=SupplyObjective(2,15);p=progress(o,f);assert p['unmet']==3 and p['coverage']==0
    f['network']['rows'][2]['incoming']=1;assert progress(o,f)['unmet']==2
    t={'status':'active','objective':{'target':15,'good':'energy'},'objectiveProgress':p,'minimumCoverage':1.,'completedStages':1,'totalStages':3,'remainingCost':{'immediateCommerceCreditDelta':2},'continuationValue':-.011,'delayCost':.0002,'reversalCost':None}
    rows=[[0,'matched_scalar','Original question:'],[1,'matched_scalar','Another question:']];res=compact_transient(rows,t);assert all(x[:2]==y[:2] and x[2].endswith(y[2]) for x,y in zip(res,rows));assert 'reversal cost ?' in res[0][2] and 'install credits 2' in res[0][2];assert len(res[0][2])<300

def test_recorded_baseline(tmp_path):
    p=Path(os.environ.get('SC15D_BASELINE_ARCHIVE',''))
    if not p.is_file():pytest.skip('set SC15D_BASELINE_ARCHIVE to SC15C results')
    old,initial,review=D.read_baseline(p,tmp_path/'checkpoints');assert old['checkpoints']==47
    last=json.loads((tmp_path/'checkpoints'/'step-0046.json').read_text())['payload'];o=SupplyObjective(2,15);f=last['event']['flow'];assert progress(o,f)['coverage']==1/3;assert path_bound(o,last['state'],f,[13,14,15])['maximumAvailable']==1
    t=review['decision']['transient']|{'objective':{'target':15,'good':'energy'},'objectiveProgress':progress(o,f),'minimumCoverage':1.};orig=review['review']['transientExperiment']['prompts'];plain=[[i,k,'Original scalar question'] for i,k,_ in orig];assert max(len(x[2]) for x in compact_transient(plain,t))<300
    assert initial['atomicPlan']['keys'][initial['atomicPlan']['deep'][0]['index']]=='route:13:14:energy:'

def test_pinned_source_prefix_parity_with_fixture_authority():
    # Executes the actual instrumented trace source, with a small synthetic
    # law fixture. Does not certify live game behavior or model behavior.
    p=subprocess.run(['node',str(HERE.parent/'tests'/'sc15d_prefix_fixture.js')],capture_output=True,text=True,timeout=30)
    assert p.returncode==0,p.stderr;assert 'PREFIX_FIXTURE_PASS' in p.stdout
