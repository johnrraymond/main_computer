from tools.multi_verify_smoke import Engine, MockModel, summarize, POLICIES
def test_mock_run_shape():
    r=Engine(MockModel()).run(prompts=[("science","Explain why the sky appears blue during the day.")])
    assert r["status"] in ("COMPLETE","REFERENCE_UNSTABLE")
    assert {x["policy"] for x in r["summary"]} <= set(POLICIES)
    assert all("fnr" in x and "classes" in x for x in r["summary"])
def test_summarize_empty():
    assert summarize({"results":[]})==[]

def test_selftest_small():
    r=Engine(MockModel(),n=16,positions=(3,11)).run(prompts=[("science","x")])
    assert r["summary"] and r["attacks"]

def test_header_and_sink():
    from tools.multi_verify_smoke import experiment_header
    h=experiment_header("selftest")
    assert h["objective"] and h["control"] and h["reference"]
    seen=[]
    Engine(MockModel(),n=16,positions=(3,11),trial_sink=seen.append).run(prompts=[("science","x")])
    assert seen and all("policy" in r for r in seen)

def test_record_outcome_feeds_history():
    from tools.multi_verify_smoke import Engine, MockModel
    e = Engine(MockModel(), n=16, positions=(3, 11))
    data = {}
    e.record_outcome(data, "0x" + "ef" * 20, {"confirmed": 3})
    e.record_outcome(data, "0x" + "ef" * 20, {"confirmed": None})
    rec = list(data["verification_history"].values())[0]
    assert rec == {"independently_verified": 1, "independently_contradicted": 1}
