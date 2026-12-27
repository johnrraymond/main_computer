import numpy as np
from tools.det14_bakeoff import controls, exact_rows, sample_rows, CASES, mi

def test_controls(): controls()

def test_exact():
    rows=list(exact_rows(4))
    assert rows
    for r in rows:
        if r['stage']=='transformation':
            assert r['bits']<=r['available']+1e-9
            if r['noise']==.5: assert abs(r['bits'])<1e-9

def test_sample():
    for c in CASES:
        rows=list(sample_rows(c,4,32,0,123))
        assert len(rows)==20
        assert all(np.isfinite(r['bits']) and r['bits']<=1 for r in rows)
