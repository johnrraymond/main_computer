from tools.muse_session_smoke import parse_thread_url, discover, inspect, submit_next
URL="https://muse.ai/thread/d29bace9-eeb9-468e-aa1b-e2f667c4690c"
def test_parse_valid_thread_url():
    r=parse_thread_url(URL); assert r["valid"] and r["thread_id"]=="d29bace9-eeb9-468e-aa1b-e2f667c4690c"
def test_parse_rejects_wrong_host_and_shape():
    assert not parse_thread_url("https://example.com/thread/d29bace9-eeb9-468e-aa1b-e2f667c4690c")["valid"]
    assert not parse_thread_url("https://muse.ai/thread/monitor-agent")["valid"]
def test_discover_never_claims_thread_adoption():
    r=discover(); assert r["verdict"]=="BLOCKED"
    assert all(i["thread_adoption"]!="PASS" for i in r["interfaces"])
def test_inspect_extracts_identity_but_submits_nothing():
    r=inspect(URL); assert r["verdict"]=="BLOCKED" and r["submitted_turn"] is False
    assert r["identity_binding"]=="UNRESOLVED"
def test_next_requires_confirm_and_still_submits_nothing_unqualified():
    assert submit_next(URL, False)["submitted_turn"] is False
    r=submit_next(URL, True); assert r["verdict"]=="BLOCKED" and r["submitted_turn"] is False
