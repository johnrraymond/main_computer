import random
from tools.runtime_calibration import L9,orthogonal_array_l27,optimize,thread_levels,discover
def test_l9_balance():
    for col in range(4):
        assert [r[col] for r in L9].count(0)==3
    for a in range(4):
        for b in range(4):
            if a!=b: assert len({(r[a],r[b]) for r in L9})==9
def test_l27_orthogonal():
    rows=orthogonal_array_l27(); assert len(rows)==27 and len(rows[0])==13
    for col in range(13):
        assert [r[col] for r in rows].count(0)==9
    assert len({(r[0],r[1]) for r in rows})==9
def surface(optimum,noise=0.0,seed=1):
    rng=random.Random(seed)
    def ev(cfg):
        d=sum(abs(cfg[k]-optimum[k]) for k in optimum)
        base=10/(1+d)
        return {"prefill_tps":base*30*(1+rng.uniform(-noise,noise)),
                "decode_tps":base*(1+rng.uniform(-noise,noise)),"correct":True}
    return ev
FACTORS={"generation_threads":[2,4,6],"batch_threads":[4,8,12]}
def test_discovers_optimum():
    r=optimize(surface({"generation_threads":4,"batch_threads":8}),FACTORS,
               {"generation_threads":2,"batch_threads":4},budget=40)
    assert r["selected_configuration"]=={"generation_threads":4,"batch_threads":8}
def test_baseline_retained_when_optimal():
    r=optimize(surface({"generation_threads":2,"batch_threads":4}),FACTORS,
               {"generation_threads":2,"batch_threads":4},budget=40)
    assert r["baseline_retained"]
def test_noisy_no_false_winner():
    r=optimize(surface({"generation_threads":2,"batch_threads":4},noise=0.05),FACTORS,
               {"generation_threads":2,"batch_threads":4},budget=40)
    assert r["baseline_retained"]
def test_incorrect_fast_rejected():
    def ev(cfg):
        if cfg["generation_threads"]==6:
            return {"prefill_tps":9999,"decode_tps":9999,"correct":False}
        return surface({"generation_threads":4,"batch_threads":8})(cfg)
    r=optimize(ev,FACTORS,{"generation_threads":2,"batch_threads":4},budget=40)
    assert r["selected_configuration"]["generation_threads"]!=6
def test_levels_from_hardware():
    assert thread_levels(20)[-1]<=10 and discover(4)["logical_processors"]==4
from tools.runtime_calibration import affinity_cpus
def test_affinity_classes():
    topo={"logical_processors":20,"classes":{0:list(range(12,20)),1:list(range(12))}}
    assert affinity_cpus(topo,"P")==list(range(12))
    assert affinity_cpus(topo,"E")==list(range(12,20))
    assert affinity_cpus(topo,"ANY")==list(range(20))
def test_discover_gpu_and_progress():
    caps=discover(20,gpu_vram_gib=6)
    assert caps["adjustment"]["gpu_layers"]=="MODEL_RELOAD_REQUIRED"
    events=[]
    optimize(surface({"generation_threads":4,"batch_threads":8}),FACTORS,
             {"generation_threads":2,"batch_threads":4},budget=20,progress=events.append)
    assert events and events[-1]["tested"]<=20
def test_insufficient_confirmation_retains_baseline():
    r=optimize(surface({"generation_threads":6,"batch_threads":12}),FACTORS,
               {"generation_threads":2,"batch_threads":4},budget=10)
    assert r["baseline_retained"]
def test_infeasible_rejected():
    r=optimize(surface({"generation_threads":6,"batch_threads":12}),
               {"generation_threads":[2,4,6],"batch_threads":[4,8,12],"affinity":["ANY","P","E"],"poll":[0,50,100]},
               {"generation_threads":2,"batch_threads":4,"affinity":"ANY","poll":50},budget=42)
    sel=r["selected_configuration"]
    assert not (sel.get("affinity")=="E" and sel.get("generation_threads",0)>8)
