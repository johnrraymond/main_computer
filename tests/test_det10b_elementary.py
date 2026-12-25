from tools.det10b_elementary import compare
def test_compare():
    r=compare(100)
    assert r["surprise"]["cause_rate"]>=r["random"]["cause_rate"]
