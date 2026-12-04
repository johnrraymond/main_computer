from tools.python3_to_bend2.continuation_interning import intern
from tools.python3_to_bend2.declaration_order import reorder_bend_declarations
from tools.python3_to_bend2.service_objects import Compiler


def share(*defs):
    return intern(reorder_bend_declarations('import Base\n\n'+'\n\n'.join(defs)+'\n'))


def test_alpha_and_transitive_sharing():
    code, stats = share(
        'def SOG.f1(+r1: String) -> IO(String):\n  Service.raw("first",r1)',
        'def SOG.f2(+r2: String) -> IO(String):\n  Service.raw("first",r2)',
        'def SOG.f3(+frame: String) -> IO(String):\n  do IO<String>:\n    +r3 : String <- SOG.f1(frame)\n    Service.raw("second",r3)',
        'def SOG.f4(+frame: String) -> IO(String):\n  do IO<String>:\n    +r4 : String <- SOG.f2(frame)\n    Service.raw("second",r4)',
        'def main(+frame: String) -> IO(String):\n  SOG.f4(frame)')
    assert stats['removed_helpers']==stats['alias_body_checks']==2
    assert 'def SOG.f1(' in code and 'def SOG.f3(' in code
    assert 'SOG.f2(' not in code and 'SOG.f4(' not in code
    assert '  SOG.f3(frame)' in code
    assert intern(code)[0]==code


def test_effects_types_order_and_affinity_are_not_erased():
    code, stats = share(
        'def SOG.f1(+r1: String) -> IO(String):\n  Service.raw("send",r1)',
        'def SOG.f2(r2: String) -> IO(String):\n  Service.raw("send",r2)',
        'def SOG.f3(+r3: String) -> IO(String):\n  Service.raw("refund",r3)',
        'def SOG.f4(+r4: String) -> IO(String):\n  Service.raw("SOG.f1",r4)',
        'def SOG.f5(+r5: String) -> IO(String):\n  Service.raw("send",r5)',
        'def Named.entry(+r6: String) -> IO(String):\n  Service.raw("send",r6)')
    assert stats['removed_helpers']==0
    assert '"SOG.f1"' in code and 'def Named.entry(' in code


def test_free_names_and_scope_not_merged():
    _, stats = share(
        'def SOG.f1(+r1: String) -> IO(String):\n  Service.raw("send",external1)',
        'def SOG.f2(+r2: String) -> IO(String):\n  Service.raw("send",external2)',
        'def SOG.f3(+frame: String) -> IO(String):\n  do IO<String>:\n    +r3 : String <- Service.raw("read",r3)\n    Service.raw("send",r3)',
        'def SOG.f4(+frame: String) -> IO(String):\n  do IO<String>:\n    +r4 : String <- Service.raw("read",r4)\n    Service.raw("send",r4)')
    assert stats['removed_helpers']==0


def test_recursive_and_named_definitions_preserved():
    code, stats = share(
        '@unsafe def SOG.f1(+frame: String) -> IO(String):\n  SOG.f2(frame)',
        '@unsafe def SOG.f2(+frame: String) -> IO(String):\n  SOG.f1(frame)',
        'def SOG.loop1(+frame: String) -> IO(String):\n  SOG.loop1(frame)',
        'def SOG.loop2(+frame: String) -> IO(String):\n  SOG.loop2(frame)')
    assert stats['removed_helpers']==0
    assert all('def '+n+'(' in code for n in ('SOG.f1','SOG.f2','SOG.loop1','SOG.loop2'))


def test_gc_scopes_remain_effectful():
    code,stats=share(
        'def SOG.f1(+frame: String) -> IO(String):\n  do IO<String>:\n    gcScope1 : String <- Service.raw("gc_pin",frame)\n    result1 : String <- Service.raw("work",frame)\n    gcRelease1 : String <- Service.raw("gc_unpin",gcScope1)\n    IO.pure(String,result1)',
        'def SOG.f2(+frame: String) -> IO(String):\n  do IO<String>:\n    gcScope2 : String <- Service.raw("gc_pin",frame)\n    result2 : String <- Service.raw("work",frame)\n    gcRelease2 : String <- Service.raw("gc_unpin",gcScope2)\n    IO.pure(String,result2)',
        'def SOG.f3(+frame: String) -> IO(String):\n  Service.raw("work",frame)')
    assert stats['removed_helpers']==1
    assert code.count('Service.raw("gc_pin",')==code.count('Service.raw("gc_unpin",')==1
    assert 'def SOG.f3(' in code


def test_compiler_default_and_explicit_baseline():
    source='def f(x):\n    if x:\n        return 1\n    return 1\n\ndef g(x):\n    if x:\n        return 1\n    return 1\n'
    cases=[('f',[True]),('g',[False])]
    baseline=Compiler(source,'test.py',share_helpers=False).compile(cases=cases)
    c=Compiler(source,'test.py');code=c.compile(cases=cases)
    assert c.helper_sharing['removed_helpers']>0
    assert intern(baseline)[0]==code
    assert code.count('def SOF.')==baseline.count('def SOF.')
