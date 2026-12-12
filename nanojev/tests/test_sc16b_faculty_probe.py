from tools import nanojev_sc16b_faculty_probe as P

def test_pairs_ties_and_exclusions():
    c={'eligible':[0,1,2],'a':[1,1,0,100],'b':[2,1,0,-1]}
    r=P.pair_result([c],lambda c:c['a'],lambda c:c['b'])
    assert (r['correct'],r['reversed'],r['readoutTies'])==(2,0,1)

def test_selection_does_not_depend_on_readout():
    def c(step,role,turn,vals):return dict(step=step,role=role,turn=turn,eligible=[0,1],exact={m:vals for m in P.MODES},oldWide=[-step,step])
    a=[c(2,1,1,[0,1]),c(4,1,1,[0,1]),c(1,5,1,[0,0]),c(3,5,1,[0,1])]
    assert [c['step'] for c in P.choose(a)]==[2,3]

def test_conditional_regret_is_not_readout_accuracy():
    c={'eligible':[1,2],'keys':['a','b','c'],'exact':{'matched_scalar':[100,3,5]}}
    assert P.outcome(c,[99,1,0])=={'key':'b','conditionalEconomicRegret':2,'conditionalEconomicScore':3}

def test_capture_reuses_archive_witness_and_original_interface():
    c={'step':1,'keys':['a','b'],'eligible':[0,1],'oldPrompts':[[0,'matched_scalar','old a'],[1,'matched_scalar','old b']],'oldTokenHashes':['x','y'],'oldWide':[1,2],'rows':{m:[[0,'matched_scalar',m+'a'],[1,'matched_scalar',m+'b']] for m in P.MODES},'exact':{m:[0,1] for m in P.MODES}}
    class Cap:
        calls=0
        def score(self,view,policy,rows,anchor):
            assert policy=='A' and len(rows)==2
            self.calls+=2
            return None,{'wide':[1,2]},2,['x','y']
    r=P.capture({'deck':[c]},Cap());assert r['parity']=='PASS' and r['modelCalls']==6 and all(v['agreement']==1 for v in r['agreement'].values())
