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
