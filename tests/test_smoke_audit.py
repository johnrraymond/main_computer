from tools.smoke_audit import LEDGER, audit
def test_ledger_shape():
    assert all(o["id"] and o["claim"] and o["control"] for o in LEDGER)
def test_audit_executes():
    results=audit(".")
    assert {r["id"] for r in results}=={o["id"] for o in LEDGER}
    assert all(r["disposition"] in ("PASS","FAIL") for r in results)
