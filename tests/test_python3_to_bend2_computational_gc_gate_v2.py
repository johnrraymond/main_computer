"""Keep the GC endurance workload independent of eager range capacity."""
from pathlib import Path
from tools.python3_to_bend2.service_computational_gc_gate import PROBES, prepare


def test_chunked_endurance_preserves_exact_work_and_caller_result():
    seen = []
    def bounded_range(start, stop):
        assert 0 < stop - start <= 1000
        seen.extend(range(start, stop))
        return range(start, stop)
    ns = {'range': bounded_range}
    exec(PROBES, ns)
    for n in (0, 1, 999, 1000, 1001, 4096, 10000):
        seen.clear()
        assert ns['gc_caller'](n) == ([7, 8], sum(i+j for i in range(n) for j in range(3)))
        assert seen == list(range(n))
    assert ns['gc_caller'](10000) == ([7, 8], 150015000)


def test_complete_gate_emission_and_unchanged_oracle():
    root = Path(__file__).resolve().parents[1]
    code, expected, source_hash = prepare(root)
    assert len(expected) == 6
    assert expected[4] == 'OK:T[L[I7;I8;]I150015000;]'
    assert expected[5] == 'OK:S42:0x7e5f4552091a69125d5dfcb7b8c2659029395bdf'
    assert 'Service.gc_checkpoint(frame ++ "," ++ it)' in code
    assert 'Service.gc_checkpoint(frame)' in code
    assert len(source_hash) == 64
