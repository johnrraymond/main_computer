"""Ordered declaration capture: CPython oracle and compiler emission only."""
import ast
import os
import subprocess
import sys

import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError

PORTS = 'PORT = 8898\n'
ALIASES = 'from ports import PORT as IMPORTED\nALIAS = IMPORTED\n'
ENTRY = '''from __future__ import annotations
from dataclasses import dataclass
from aliases import ALIAS as PORT
import ports as config
import aliases
DEFAULT = PORT

def function(x=DEFAULT+2, *, other=config.PORT):
    return (x, other)

class Gateway:
    def __init__(self, *, port=DEFAULT):
        self.port = port

class A:
    def value(self, x=DEFAULT): return x

class B:
    def value(self, x=DEFAULT+1): return x

@dataclass
class Record:
    port: int = aliases.ALIAS
    next_port: int = config.PORT+1

def main():
    global DEFAULT
    DEFAULT = 12
    g = Gateway()
    r = Record()
    return (g.port, r.port, r.next_port, function(), function(**{}), function(other=3), A().value(), B().value(), DEFAULT)
'''
EXPECTED = '(8898, 8898, 8899, (8900, 8898), (8900, 8898), (8900, 3), 8898, 8899, 12)'


def project(tmp_path):
    for name, src in [('ports', PORTS), ('aliases', ALIASES), ('entry', ENTRY)]:
        (tmp_path / (name+'.py')).write_text(src, encoding='utf-8')
    return Compiler(ENTRY, 'entry.py', project_root=tmp_path)


def test_linked_declarations_oracle(tmp_path):
    project(tmp_path)
    proc = subprocess.run([sys.executable, '-c', 'import entry; print(entry.main())'], cwd=tmp_path, text=True, capture_output=True, check=True)
    assert proc.stdout.strip() == EXPECTED


def test_linked_declarations_capture_order_and_dispatch(tmp_path):
    c = project(tmp_path)
    m = c.module
    default = m.functions['function'].args.defaults[0]
    kw = m.functions['function'].args.kw_defaults[0]
    gateway = m.classes['Gateway']['__init__'].args.kw_defaults[0]
    a = m.classes['A']['value'].args.defaults[0]
    b = m.classes['B']['value'].args.defaults[0]
    assert ast.dump(a) != ast.dump(b)
    keys = [x._so_default_key for x in (default,kw,gateway,a,b)]
    assert len(set(keys)) == 5
    rows = [(kind, ast.unparse(node) if kind=='stmt' else node) for kind,node,_ in m.initializers]
    alias = rows.index(('stmt','DEFAULT = PORT'))
    captures = [i for i,(kind,node) in enumerate(rows) if kind=='stmt' and node.startswith('__so_decl_default_')]
    assert len(captures) == 5 and min(captures)>alias
    assert rows[captures[0]][1].endswith(' = DEFAULT + 2')
    assert rows[captures[1]][1].endswith(' = config.PORT')
    code = c.compile(entry=True)
    for key in keys:
        assert 'getg:'+key in code and 'putg:'+key in code
    for marker in ['getg:ports.PORT','getg:aliases.ALIAS','getg:entry.DEFAULT','getg:entry.__so_record_default_Record_port','call_bind']:
        assert marker in code


def test_local_reassignment_retains_capture():
    src = '''VALUE = 7
def f(x=VALUE): return x
def main():
    global VALUE
    VALUE = 8
    return (f(), VALUE)
'''
    ns = {}; exec(src,ns); assert ns['main']()==(7,8)
    c=Compiler(src,'entry.py'); key=c.module.functions['f'].args.defaults[0]._so_default_key
    code=c.compile(entry=True)
    assert 'getg:'+key in code and 'putg:'+key in code


def test_imported_reference_identity_and_distinct_defaults(tmp_path):
    (tmp_path/'dep.py').write_text('VALUE = []\nOTHER = []\n',encoding='utf-8')
    src='''from dep import VALUE, OTHER
def f(x=VALUE): return x
def g(x=OTHER): return x
def main():
    f().append(1)
    return (f() is VALUE, g() is OTHER, f() is not g(), f())
'''
    (tmp_path/'entry.py').write_text(src,encoding='utf-8')
    p=subprocess.run([sys.executable,'-c','import entry; print(entry.main())'],cwd=tmp_path,text=True,capture_output=True,check=True)
    assert p.stdout.strip()=='(True, True, True, [1])'
    c=Compiler(src,'entry.py',project_root=tmp_path); code=c.compile(entry=True)
    for f in ('f','g'):
        key=c.module.functions[f].args.defaults[0]._so_default_key
        assert 'putg:'+key in code and 'getg:'+key in code


@pytest.mark.parametrize('source', [
    'def f(x=LATER): return x\nLATER=2\n',
    'def f(x=f): return x\n',
    'def f(x=unknown()): return x\n',
    'from __future__ import annotations\nfrom dataclasses import dataclass\nX=9\n@dataclass\nclass R:\n    X:int=1\n    y:int=X\n',
    'from __future__ import annotations\nfrom dataclasses import dataclass\nX=9\n@dataclass\nclass R:\n    X:int=1\n    def method(self,x=X): return x\n',
])
def test_unreviewed_declaration_refused(source):
    with pytest.raises(TranslationError):Compiler(source,'entry.py').compile(cases=[])


def test_missing_qualified_and_cycle_refused(tmp_path):
    (tmp_path/'dep.py').write_text('VALUE=4\n',encoding='utf-8')
    with pytest.raises(TranslationError):Compiler('import dep\ndef f(x=dep.MISSING): return x\n','entry.py',project_root=tmp_path)
    (tmp_path/'a.py').write_text('import b\ndef f(x=b.VALUE): return x\n',encoding='utf-8')
    (tmp_path/'b.py').write_text('import a\nVALUE=4\n',encoding='utf-8')
    # A real unavailable attribute in a partially initialized module.
    with pytest.raises(TranslationError):Compiler('import a\nVALUE=4\n','b.py',project_root=tmp_path)


def test_actual_slh_port_declaration_slice(tmp_path):
    # Copy the actual application declarations without importing its server.
    from pathlib import Path
    root=Path(__file__).resolve().parents[1]
    port_source=root/'main_computer/slh/ports.py'
    gateway_source=root/'main_computer/slh/managed_gateway.py'
    if not port_source.is_file() or not gateway_source.is_file():
        pytest.skip('application source snapshot unavailable')
    tree=ast.parse(gateway_source.read_text(encoding='utf-8-sig'))
    alias=next(n for n in tree.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='DEFAULT_MANAGED_PORT' for t in n.targets))
    ctor=next(m for n in tree.body if isinstance(n,ast.ClassDef) for m in n.body if isinstance(m,ast.FunctionDef) and m.name=='__init__' and any(a.arg=='port' and isinstance(d,ast.Name) and d.id=='DEFAULT_MANAGED_PORT' for a,d in zip(m.args.kwonlyargs,m.args.kw_defaults)))
    # Preserve the exact default expression and signature, using a minimal body.
    ctor.body=[ast.parse('self.port = port').body[0]]
    source='from __future__ import annotations\nfrom ports import DEFAULT_SLH_MANAGED_PORT\n'+ast.unparse(alias)+'\nclass Gateway:\n'+ '\n'.join('    '+line for line in ast.unparse(ctor).splitlines())+'\ndef main(): return Gateway(None).port\n'
    (tmp_path/'ports.py').write_bytes(port_source.read_bytes())
    (tmp_path/'entry.py').write_text(source,encoding='utf-8')
    proc=subprocess.run([sys.executable,'-c','import entry; print(entry.main())'],cwd=tmp_path,text=True,capture_output=True,check=True)
    assert proc.stdout.strip()=='8898'
    c=Compiler(source,'entry.py',project_root=tmp_path)
    code=c.compile(entry=True)
    assert 'getg:ports.DEFAULT_SLH_MANAGED_PORT' in code
    assert 'getg:entry.DEFAULT_MANAGED_PORT' in code
    assert 'getg:entry.__so_decl_default_' in code
