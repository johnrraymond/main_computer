"""Dataclass with a non-record, method-only source base."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler, TranslationError
from test_python3_to_bend2_service_objects import native_store

BASE = '''from __future__ import annotations
from abc import ABC, abstractmethod
PREFIX = 'base:'
class Provider(ABC):
    name: str
    @abstractmethod
    def chat(self, message):
        pass
    def label(self):
        return PREFIX + self.name
'''
ENTRY = '''from __future__ import annotations
from dataclasses import dataclass, field, replace, asdict
from base import Provider
@dataclass
class Concrete(Provider):
    name: str = 'local'
    history: list = field(default_factory=list)
    def chat(self, message):
        self.history.append(message)
        return super().label() + message
    def label(self):
        return 'child:' + self.name

def main():
    a = Concrete()
    b = Concrete(name='other')
    result = a.chat('hello')
    c = replace(a, name='new')
    return (result, a.label(), isinstance(a, Provider), isinstance(a, Concrete), b.history, asdict(c))
'''


def compile_fixture(tmp_path, source=ENTRY, base=BASE):
    (tmp_path/'base.py').write_text(base, encoding='utf8')
    return Compiler(source, 'entry.py', project_root=tmp_path)


def test_cross_module_record_abc(tmp_path, monkeypatch):
    c = compile_fixture(tmp_path)
    monkeypatch.syspath_prepend(str(tmp_path))
    import sys
    monkeypatch.delitem(sys.modules, 'base', raising=False)
    ns = {'__name__': '__main__'}
    exec(ENTRY, ns)
    assert ns['main']() == ('base:localhello', 'child:local', True, True, [], {'name':'new','history':['hello']})
    assert c.module.base_classes == {'Concrete': ('base', 'Provider')}
    assert c.module.abstract_methods['Concrete'] == set()
    assert c.module.frozen_records['Concrete'][0] == ['name','history']
    code = c.compile(cases=[('main',[])])
    for marker in ('record_mutable:entry.Concrete','isclass:entry.Concrete','record_replace','record_asdict','getg:base.PREFIX',c.label(c.modules['base'],'Provider.label')):
        assert marker in code, marker


def test_inherited_method_dispatch(tmp_path):
    source = ENTRY.replace("    def label(self):\n        return 'child:' + self.name\n", '')
    c = compile_fixture(tmp_path, source)
    assert c.method_owner(c.module,'Concrete','label')[:2] == (c.modules['base'],'Provider')
    assert c.label(c.modules['base'],'Provider.label') in c.compile(cases=[('main',[])])


def test_abstract_record_construction_refused(tmp_path):
    source = ENTRY.replace("    def chat(self, message):\n        self.history.append(message)\n        return super().label() + message\n", '')
    c = compile_fixture(tmp_path, source)
    assert c.module.abstract_methods['Concrete'] == {'chat'}
    with pytest.raises(TranslationError, match='cannot construct abstract class'):
        c.compile(cases=[('main',[])])


@pytest.mark.parametrize('change', ['    def __init__(self): pass\n','    @property\n    def value(self): return 1\n','    CONSTANT = 1\n','    def __post_init__(self): pass\n'])
def test_unreviewed_base_storage_or_descriptor_refused(tmp_path, change):
    base = BASE.replace('    name: str\n', '    name: str\n'+change)
    with pytest.raises(TranslationError, match='dataclass inheritance requires|dynamic method protocol not lowered'):
        compile_fixture(tmp_path, base=base)


def test_field_cannot_shadow_inherited_method(tmp_path):
    with pytest.raises(TranslationError, match='dataclass field shadows inherited method'):
        compile_fixture(tmp_path, ENTRY.replace('    name: str =', '    label: str =').replace("    def label(self):\n        return 'child:' + self.name\n",''))


def test_no_inherited_dataclass_storage(tmp_path):
    base = BASE.replace('from abc import ABC, abstractmethod','from abc import ABC, abstractmethod\nfrom dataclasses import dataclass').replace('class Provider(ABC):','@dataclass\nclass Provider:').replace('    @abstractmethod\n','')
    with pytest.raises(TranslationError, match='dataclass inheritance requires|dynamic method protocol not lowered'):
        compile_fixture(tmp_path, base=base)


def test_existing_native_record_identity_and_fields(native_store):
    c=native_store
    def op(cmd,*args):return c(cmd,','.join(args))
    obj=op('record_mutable:entry.Concrete',c('text','name'),c('text','local'))
    assert c('probe',op('isclass:entry.Concrete',obj))=='OK:B1;'
    assert c('probe',op('isclass:base.Provider',obj))=='OK:B0;'
    assert c('probe',op('attr:name',obj))=='OK:S5:local'
