from tools.det11b import bank,variants
def test_bank():
    b=bank();assert len(b)==32
    assert all(variants(t) for t in b)
    pops={t["population"] for t in b};assert pops=={"dev","validation","qualification"}

def test_expert_regret_bounded():
    from tools.det11b import ExpertMixture
    m=ExpertMixture(["global","individual"])
    for t in range(100):
        m.update({"global":0.5,"individual":1.0},1.0)
    assert m.regret()<5
    assert m.weights["individual"]>m.weights["global"]
def test_ipw():
    from tools.det11b import ipw_reward
    assert ipw_reward(1,1,2.0,0.5)==4.0
    assert ipw_reward(0,1,2.0,0.5)==0.0

def test_resume_recovers_frozen_completion(tmp_path):
    from tools.det11b import run_capture, bank
    class Mock:
        def __init__(self): self.runs=0
        def run(self,prompt,think):
            self.runs+=1
            return {"output_token_ids":[self.runs]*10,"raw_completion":"x"}
        def tokenize(self,text): return [1,2]
        def detokenize(self,ids): return b"x"*len(ids)
    def cap(model,prompt,completion,batch_sizes=(1,64)):
        return {"completion":list(completion)}
    tasks=[t for t in bank() if t["population"]=="dev"][:1]
    out=tmp_path/"captures.jsonl"; prov={"model":"mock"}
    m1=Mock()
    # interrupt after 2 captures via capture_fn raising
    calls={"n":0}
    def cap_interrupt(model,prompt,completion,batch_sizes=(1,64)):
        calls["n"]+=1
        if calls["n"]>2: raise KeyboardInterrupt
        return cap(model,prompt,completion,batch_sizes)
    try: run_capture(m1,cap_interrupt,out,prov,tasks=tasks)
    except KeyboardInterrupt: pass
    m2=Mock()
    run_capture(m2,cap,out,prov,tasks=tasks)
    assert m2.runs==0  # frozen completion recovered, no regeneration
    import json
    recs=[json.loads(l) for l in out.read_text().splitlines() if l.strip()]
    caps=[r for r in recs if "capture_id" in r]
    assert len(caps)==6
    assert len({tuple(r["completion_token_ids"]) for r in caps})==1
