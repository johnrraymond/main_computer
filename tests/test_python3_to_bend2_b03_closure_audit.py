import ast
from tools.python3_to_bend2.b03_closure_audit import Census, DiagnosticCompiler, category
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
import pytest

SOURCE='''def target(a):
    return a + 1

def blocked():
    bytes(x for x in [1,2])
    target(4)
    eval('1')
    exec('x=1')

def independent():
    return target(5)
'''

def test_source_and_independent_diagnostics():
    c=DiagnosticCompiler(SOURCE,'fixture.py');c.probe_units()
    assert {r['unit']:r['status'] for r in c.units}['fixture:blocked']=='REJECTED'
    assert {r['unit']:r['status'] for r in c.units}['fixture:independent']=='FRAGMENT_LOWERED_NOT_VERIFIED'
    assert len({d['line'] for d in c.diagnostics})>=2
    assert ('fixture:independent','fixture:target','GENERATED_REFERENCE') in c._edges
    assert ('fixture:blocked','fixture:target','GENERATED_REFERENCE') in c._edges
    assert c.defs==[]
    with pytest.raises(TranslationError):Compiler(SOURCE,'fixture.py').compile(cases=[])


def test_census_keeps_calls_even_if_unobserved():
    v=Census('fixture.py','fixture',{});v.visit(ast.parse(SOURCE))
    assert [r['callee'] for r in v.calls]==['bytes','target','eval','exec','target']
    assert {r['owner'] for r in v.calls}=={'fixture:blocked','fixture:independent'}
    assert category('foreign call not linked')=='LIBRARY_OR_LINKAGE'


def test_map_is_rooted_and_cross_module():
    from tools.python3_to_bend2.b03_closure_map import build_map
    report={'entry':'a.py','declared_modules':['a.py','b.py','c.py'],'linked_modules':[{'name':n,'path':n+'.py'} for n in 'abc']}
    source={'calls':[],'imports':[]}
    observations={'calls':[],'units':[],'edges':[{'caller':'a:main','target':'b:f','kind':'GENERATED_REFERENCE'},{'caller':'c:f','target':'a:f','kind':'GENERATED_REFERENCE'}]}
    r=build_map(report,source,observations)
    assert r['rooted_module_names']==['a','b']
    assert r['rooted_reference_witnesses']['b:f']=='a:main'
    assert len(r['cross_module_edges'])==2
    with pytest.raises(RuntimeError):DiagnosticCompiler('def main():\n    return None\n','fixture.py').compile()
