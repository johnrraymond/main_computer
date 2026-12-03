from types import SimpleNamespace
from pathlib import Path
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from tools.python3_to_bend2.b03d_generator_import import generator_import_gate
from test_python3_to_bend2_service_objects import native_store


def test_source_linked_generator_import_oracle(tmp_path):
    r=generator_import_gate(Path.cwd(),tmp_path,SimpleNamespace(source_only=True,timeout=60,wsl=False,bend='bend'))
    assert r['status']=='GENERATOR_IMPORT_SOURCE_EMITTED_NOT_VERIFIED' and r['cases']==10
    assert r['oracle'][0]=='OK:T[I17;N;B1;B1;I17;I22;I27;]'
    assert r['oracle'][3]=='OK:T[L[]I0;L[S5:startI0;]L[I2;I3;]L[S5:startI0;I2;I3;S3:end]I99;B1;]'
    assert r['oracle'][4]=='OK:T[I12;T[I8;I24;I12;I36;]]'
    assert r['oracle'][6]=='OK:T[B1;L[I0;I1;]B1;L[I0;I1;I2;]L[]]'
    code=(tmp_path/'program.bend').read_text()
    assert 'SOImport.load(' in code and 'module_init_failed:lazy_dep' in code
    assert 'SOGenerator.resume(' in code and 'gen_set:' in code and 'gen_new:' in code
    assert 'SOGenerator.quantify(' in code and 'SOGenerator.sum_loop(' in code


def test_native_generator_state_and_module_identity(native_store):
    c=native_store
    def op(cmd,*a):return c(cmd,','.join(a))
    def probe(a):return c('probe',a)
    root=c('frame');frame=op('frame',root);g=op('gen_new:label',frame)
    assert op('iter',g)==g
    assert probe(op('gen_enter',g))=='OK:B1;'
    assert op('gen_frame',g)==frame
    assert probe(op('gen_enter',g))=='ERR:ValueError:generator already executing'
    assert probe(op('gen_state:0',g))=='OK:B0;'
    op('gen_set:0',g)
    num=c('integer','7');assert op('gen_leave',g,num)==num
    assert probe(op('gen_enter',g))=='OK:B1;' and probe(op('gen_state:0',g))=='OK:B1;'
    assert op('gen_end',g)=='n' and probe(op('gen_enter',g))=='OK:B0;'
    g=op('gen_new:label',frame);op('gen_enter',g)
    err=op('error:ValueError',c('text','bad'));assert op('gen_leave',g,err)==err
    assert probe(op('gen_enter',g))=='OK:B0;'
    g=op('gen_new:label',frame);op('gen_enter',g)
    err=op('error:StopIteration',c('text',''));assert probe(op('gen_leave',g,err))=='ERR:RuntimeError:generator raised StopIteration'
    assert probe(op('gen_enter',g))=='OK:B0;'
    # Shared global namespace and stable module / function identity.
    a=op('module_handle:dep',root);b=op('module_handle:dep',frame)
    assert a==b and probe(op('module_is:dep',a))=='OK:B1;'
    assert op('module_callback:func',a)==op('module_callback:func',b)
    assert probe(op('import_missing',c('text','missing')))=="ERR:ModuleNotFoundError:No module named 'missing'"
    op('init:dep',root);op('putg:dep.value',root,num);op('putg:dep.child.value',root,num)
    op('module_init_failed:dep',frame)
    assert probe(op('init:dep',root))=='OK:B1;'
    assert probe(op('getg:dep.value',frame)).startswith('ERR:NameError:')
    assert probe(op('getg:dep.child.value',frame))=='OK:I7;'
    assert op('module_handle:dep',root)!=a


@pytest.mark.parametrize('source,diagnostic',[
 ('def g():\n    x=yield 1\n','standalone yield'),
 ('def g():\n    try:\n        yield 1\n    finally:\n        pass\n','protected region'),
 ('def g():\n    yield 1\n    return 2\n','return value'),
 ('def f(flag):\n    if flag:\n        import hashlib\n    return hashlib.sha256(b"a").hexdigest()\n','dominate'),
])
def test_unsupported_generator_and_import_protocol_refused(source,diagnostic):
    with pytest.raises(TranslationError,match=diagnostic):Compiler(source,'entry.py').compile(cases=[])
