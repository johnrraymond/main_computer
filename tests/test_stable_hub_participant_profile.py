from dataclasses import replace
import pytest
from main_computer.stable_hub_participant_profile import POLICY, bucket, rate_bucket, round_proxy, participant_profile
from main_computer.stable_hub_wallet_trust import WalletFacts


def test_bucket_boundaries():
    assert [bucket(n,POLICY.completed) for n in (None,0,1,9,10,99,100,999,1000,9999,10000)] == ['Unknown','0','1–9','1–9','10–99','10–99','100–999','100–999','1,000–9,999','1,000–9,999','10,000+']
    assert bucket(12,(1,5,20))=='5–19'
    with pytest.raises(ValueError):bucket(1,(10,5))


def test_rate_disclosure():
    assert rate_bucket(0,0)=='Insufficient sample'
    assert rate_bucket(9,9)=='Insufficient sample'
    assert [rate_bucket(n,100) for n in (49,50,74,75,89,90,94,95,99,100)]==['0–49%','50–74%','50–74%','75–89%','75–89%','90–94%','90–94%','95–99%','95–99%','100%']
    with pytest.raises(ValueError):rate_bucket(2,1)


def test_rounded_proxy_no_certainty():
    assert [round_proxy(n) for n in (None,0,249,250,6000,8989,9999)]==[None,0,0,500,6000,9000,9500]
    with pytest.raises(ValueError):round_proxy(10000)


def test_profile_unknown_and_fractional_balances():
    facts=WalletFacts('fixture','0x'+'ab'*20,1,0,0,0,0,0,0,25,3,0,0)
    history=dict(succeeded=25,failed=3,verified_match=9,verified_mismatch=0,outstanding=16)
    def project(f):return {r['id']:r['value'] for r in participant_profile(f,history)}
    result=project(facts)
    assert result==dict(completed='10–99',outstanding='10–99',balance='Under 1',failed='1–9',truncated='Unknown',timeouts='Unknown',matches='1–9',eligibility='Eligible (fixture)',age='Unknown',recency='Unknown')
    assert project(replace(facts,available_credit_wei=None))['balance']=='Unknown'
    assert project(replace(facts,available_credit_wei=0))['balance']=='0'


def test_ineligible_profile_refused():
    facts=WalletFacts('fixture','0x'+'ab'*20,1,0,0,0,0,0,0,25,3,0,0)
    history=dict(succeeded=25,failed=3,verified_match=9,verified_mismatch=1,outstanding=15)
    with pytest.raises(ValueError,match='trust violation'):
        participant_profile(facts,history)
