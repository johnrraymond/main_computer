from tools.calibration_curve import regime_curves,expected_seconds,audit_cost_ratio
from main_computer.worker_calibration_dial import advertisement
GLM={"a":2.333,"b":0.001173,"c":0.10196,"d":0.000002190}
def test_regimes_separate():
    curves=regime_curves({"no_think":(9.0,2.19e-6),"thinking":(6.0,2.19e-6),"audit":(48.0,0.0)})
    assert curves["thinking"][0]["advertised_bucket_tps"]<curves["no_think"][0]["advertised_bucket_tps"]
    assert curves["audit"][0]["advertised_bucket_tps"]==40
def test_thinking_costs_time():
    plain=expected_seconds(GLM,1000,0,100); think=expected_seconds(GLM,1000,917,100)
    assert think["thinking_seconds"]>90 and think["total_seconds"]>plain["total_seconds"]+90
    assert think["generated_tokens"]==1017
def test_audit_ratio():
    r=audit_cost_ratio(48.1,6.0); assert 8<r["speedup"]<8.1 and r["cost_fraction"]<0.13
def test_advertisement_regimes():
    rec={"glm":GLM,"buckets":{},"regime_buckets":{"thinking":5},"audit_bucket_tps":40}
    ad=advertisement(rec,8); assert ad["regime_buckets"]["thinking"]==5 and ad["audit_bucket_tps"]==40
