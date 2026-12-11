from tools import nanojev_sc20_campaign as C
from tools import space_captain_preferences as S
from tools import nanojev_sc19e_bias_math as M
import pytest

def test_same_profile_across_arms_and_independent_swap():
    people=C.profiles(4);assert people==C.profiles(4)
    d={'scores':[0.]}
    for arm in C.ARMS:
        scores,r,calls=C.scorer_for(arm,people)(d,[],0)
        assert scores==[0.] and calls==0 and r['affixId']==people[0]['affixId']
        assert r['bias']==(S.NEUTRAL if arm in ('math','neutral') else people[1 if arm=='swapped' else 0]['biasShard'])

def test_threshold_question_no_reference_label():
    a=M.constant([100]*7);b=M.constant([200]*7);q=C.threshold_prompt(a,b,S.NEUTRAL,0)
    assert 'strictly greater than 0' in q and 'YES is +1; NO is -1' in q and 'expected' not in q
    assert M.difference(a,b,S.NEUTRAL)==-700

def test_campaign_refuses_missing_math_control(tmp_path):
    with pytest.raises(SystemExit):C.main(['--root',str(tmp_path/'x'),'--arms','individual'])
    assert not (tmp_path/'x').exists()
