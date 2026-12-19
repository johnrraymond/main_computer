from tools.stable_hub_lab.script_conversion_smoke import (
    JobMeter,
    convert,
    run_smoke,
    script_entropy_bits,
)


def test_script_entropy_is_measurable():
    assert script_entropy_bits("") == 0.0
    assert script_entropy_bits("aaaa") == 0.0
    assert script_entropy_bits("keep the machines running hot") > 0.0


def test_cost_maps_to_components():
    meter = JobMeter(script="hello", prefill_tokens=10, decode_tokens=10,
                     kv_kib=100.0, gpu_seconds=1.0, energy_wh=1.0)
    assert meter.cost_credits() > 0
    audited = JobMeter(script="hello", prefill_tokens=10, decode_tokens=10,
                       kv_kib=100.0, gpu_seconds=1.0, energy_wh=1.0, audited=True)
    assert audited.cost_credits() > meter.cost_credits()


def test_honest_worker_settles_and_cheater_is_slashed():
    result = run_smoke()
    assert result.balances["muse-worker"] > 0
    assert result.cheater_caught_at is not None
    assert result.balances["reserve"] > 0
    assert result.network_temperature > 0
    assert convert("x", honest=True) != convert("x", honest=False)
