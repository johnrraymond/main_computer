"""Delegated Mapping protocol: closed source shape, native backing, CPython oracle."""
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE='''from __future__ import annotations
from typing import Mapping
from types import MappingProxyType
class View(Mapping[str,int]):
    __slots__=('data',)
    def __init__(self,values):
        self.data=MappingProxyType(values)
    def __getitem__(self,key):
        return self.data[key]
    def __len__(self):
        return len(self.data)
    def __iter__(self):
        return iter(self.data)
def run():
    source={'a':2}
    v=View(source)
    before=(len(v),v['a'],isinstance(v,Mapping),list(v),v.get('a'),dict(v),v=={'a':2})
    source['b']=3
    return before, len(v), tuple(v), 'b' in v, bool(v)
'''

def test_mapping_source_oracle_and_emission():
    scope={};exec(SOURCE,scope)
    assert scope['run']()==((1,2,True,['a'],2,{'a':2},True),2,('a','b'),True,True)
    output=Compiler(SOURCE,'view.py').compile(cases=[('run',[])])
    assert 'object_mapping:0:view.View:data' in output
    assert 'mappingproxy_new' in output
    assert 'isinstance:Mapping' in output

@pytest.mark.parametrize('source',[
    SOURCE.replace('return len(self.data)','return 5'),
    SOURCE.replace('return iter(self.data)','return iter({})'),
    SOURCE.replace('    def __len__(self):','    def get(self,key):\n        return 5\n    def __len__(self):'),
    SOURCE.replace('    def __len__(self):','    def change(self,v):\n        self.data=v\n    def __len__(self):'),
    SOURCE.replace("__slots__=('data',)","__slots__=('other',)"),
    SOURCE.replace("    def __len__(self):", "    def __hash__(self,other):\n        return 5\n    def __len__(self):"),
    SOURCE.replace("    def __len__(self):", "    get = 5\n    def __len__(self):"),
])
def test_unreviewed_mapping_protocols_rejected(source):
    with pytest.raises(TranslationError):Compiler(source,'view.py').compile(cases=[])


def test_native_mapping_delegation(native_store):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    root=op('frame'); key=c('text','a'); key2=c('text','b'); two=c('integer','2'); three=c('integer','3')
    source=op('dict',key,two); proxy=op('mappingproxy_new',source)
    view=op('object_mapping:0:fixture.View:data')
    assert probe('attrset:data',view,proxy)=='OK:N;'
    assert probe('isinstance:Mapping',view)=='OK:B1;'
    assert probe('isinstance:dict',view)=='OK:B0;'
    assert probe('isclass:fixture.View',view)=='OK:B1;'
    assert op('type_of',root,view)==op('type_ref:fixture.View',root)
    assert probe('len',view)=='OK:I1;'
    assert probe('index',view,key)=='OK:I2;'
    assert probe('get',view,key2,three)=='OK:I3;'
    assert probe('eq',view,source)=='OK:B1;'
    assert probe('dictcopy',view)=='OK:D[S1:aI2;]'
    assert probe('list_from',view)=='OK:L[S1:a]'
    assert probe('itemset',view,key,three).startswith('ERR:TypeError:')
    assert probe('attrset:other',view,three).startswith('ERR:AttributeError:')
    assert probe('attrset:data',view,source).startswith('ERR:AttributeError:')
    assert probe('itemset',source,key2,three)=='OK:N;'
    assert probe('len',view)=='OK:I2;'
    assert probe('in',key2,view)=='OK:B1;'
    assert probe('next',op('iter',view))=='OK:S1:a'
    assert probe('record_default',view).startswith('ERR:TypeError:')
    op('put:view',root,view)
    assert c('flag',op('collect_quiescent',root))=='1'
    live=op('get:view',root)
    assert probe('index',live,c('text','b'))=='OK:I3;'
    assert probe('len',live)=='OK:I2;'
