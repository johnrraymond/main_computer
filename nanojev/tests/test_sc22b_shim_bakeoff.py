import numpy as np
import pytest
from tools import nanojev_sc22b_shim_bakeoff as B
from tools import nanojev_sc22a_shim_smoke as Q

@pytest.mark.parametrize('mode', B.MODES)
def test_independent_oracle_and_partition(mode):
    rows=Q.design();blocks=B.build_blocks(mode,rows,6,None,0)
    assert len({b['id'] for b in blocks})==6
    for part in ('calibration','heldout'):
        bb=[b for b in blocks if b['partition']==part];assert len(bb)==3
        for polarity in ('positive','negative'):
            assert sum(b['coverage'][g][polarity] for b in bb for g in b['coverage'])>0
        for b in bb:
            assert B.eligible(b['coverage'])
            ref={r['id']:B.reference(b['data'],b['index'],mode,r)[1] for r in rows}
            assert ref['neutral']==ref['scale']==ref['repeat']

@pytest.mark.parametrize('method',B.METHODS)
def test_label_free_composition(method):
    rr=[dict(r,activation=list(r['levels']),exact=99) for r in Q.design()]
    assert np.allclose(B.learn([rr,rr],method),np.eye(5))
    rr[0]['trainingPromptOverlap']=True
    with pytest.raises(ValueError,match='OVERLAP'):B.learn([rr],method)

def test_end_to_end(tmp_path):
    class Reader:
        calls=0;identity={'testDouble':True}
        def capture(self,model,mode,prompt):
            import re,ast
            w=np.array(ast.literal_eval(re.search(r': (\[[^\]]+\])',prompt)[1]),float);a=np.log2(w);self.calls+=1
            return dict(raw=self.predict('',a),activation=a.tolist(),activationHash=Q.digest(a.tolist()),trainingPromptOverlap=False)
        def predict(self,key,x):return float(.5+.01*np.sum(x))
    r=B.run(tmp_path/'run',blocks=6,native=0,modes=B.MODES,reader=Reader())
    assert r['modelCalls']==4*6*33 and not r['productionAdmitted']
    assert len(r['reports'])==24
    for a in r['heldout'].values():
        assert set(a['controlled'])=={'reference','prompt','single','orthogonal'}
        assert a['controlled']['orthogonal']['null']['neutralCorrect']==3
        assert a['controlled']['reference']['oa']['informative']>0
        assert a['controlled']['reference']['oa']['correct']==a['controlled']['reference']['oa']['informative']
