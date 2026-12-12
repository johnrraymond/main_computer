from fractions import Fraction
import pytest
from tools import nanojev_sc19e_bias_math as M


def test_exact_neutral_and_magnitude():
    a = M.constant([100,800,300,400,500,600,400])
    b = M.constant([100,400,300,400,500,600,800])
    assert M.difference(a,b,M.shard([1]*7)) == 0
    assert M.difference(a,b,M.shard([1,6,1,1,1,1,1])) == Fraction(2000)
    assert M.difference(a,b,M.shard([1,1,1,1,1,1,4])) == Fraction(-1200)


def test_incomplete_or_invalid_input_fails():
    a = M.constant([100]*7)
    for w in ([1]*6, [1]*6+[-1], [1]*6+[1.0]):
        with pytest.raises(ValueError): M.difference(a,a,{'weights':dict(zip(M.FACULTIES,w))})
    with pytest.raises(ValueError): M.difference(a[:1],a,M.shard([1]*7))
    with pytest.raises(ValueError): M.difference(M.constant([1001]*7),a,M.shard([1]*7))


def test_rank_and_heldout():
    r=M.qualify(range(62027901,62027903))
    assert r['ranks']=={'original_population_fleet':1,'all_21_axis_swaps':6,'swaps_plus_anchor':7}
    assert r['checks']['exact_shard_recovery']==20
    assert r['checks']['unseen_forecast_recovery']==100
    assert r['neural_calls']==0


def test_threshold_recovery():
    r=M.threshold_qualification()
    assert r['recoveredShards']==200 and r['recoveredMagnitudes']==1400 and r['heldoutForecasts']==1000
