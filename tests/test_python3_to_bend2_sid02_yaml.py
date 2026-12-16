"""Canonical YAML subset: linked source and native differential checks."""
import json
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from test_python3_to_bend2_service_objects import native_store


def test_yaml_source():
    source='''import yaml
from yaml import safe_load, YAMLError

def run(text):
    try:
        return yaml.safe_load(text), safe_load(text)
    except (UnicodeDecodeError, yaml.YAMLError):
        return None
    except YAMLError:
        return None
'''
    emitted=Compiler(source,'fixture.py').compile(cases=[('run',['"a": 1\n'])])
    assert 'yaml_safe_load' in emitted and 'erris:YAMLError' in emitted


def test_yaml_native(native_store):
    yaml=pytest.importorskip('yaml'); c=native_store
    def op(name,*args):return c(name,','.join(args))
    def check(doc):
        expected=yaml.safe_load(doc)
        ref=op('yaml_safe_load',c('text_hex',doc.encode().hex()))
        want=op('jsonloads',c('text_hex',json.dumps(expected,ensure_ascii=False).encode().hex()))
        assert c('probe',op('eq',ref,want))=='OK:B1;',repr(doc)
    for doc in ('','\n','null\n','true\n','false\n','0\n','-12\n','123456789012345678901234567890\n','{}\n','[]\n','"yes"\n','"a: b"\n',
                '"kind": "example"\n"networks":\n  "one":\n    "enabled": true\n    "values":\n      -\n        "name": "雪😀"\n        "v": 2\n      - "null"\n      - []\n      - {}\n      - null\n"schema_version": 1\n',
                '- false\n-\n  - 1\n  - "x"\n-\n  "": "a\\n\\t\\u0000b"\n',
                '"a\\\"b": "\\\\x"\n','"yes": "01"','"unicode": "é"\n'):
        check(doc)
    for doc in ('yes\n','01\n','2026-01-01\n','1.5\n','"a": &anchor 1\n"b": *anchor\n','!!str "x"\n','---\n"a": 1\n','"a": 1\n"a": 2\n','"a":\n   "b": 1\n','"a":\n','"a": [1,2]\n','"a": 1 # comment\n','"a": "x\u0085y"\n','"a": "x\u2028y"\n','"a": "x"\n- 1\n','"a": "x"\n\n'):
        ref=op('yaml_safe_load',c('text_hex',doc.encode().hex()))
        assert c('probe',ref).startswith('ERR:YAMLError:'),repr(doc)
        assert c('probe',op('erris:YAMLError',ref))=='OK:B1;'
    assert c('probe',op('yaml_safe_load',c('integer','1'))).startswith('ERR:TypeError:')
    obj=op('object_slots:fixture.Controller:_counts:_production')
    assert c('probe',op('attr:_counts',obj)).startswith('ERR:AttributeError:')
    assert c('probe',op('attrset:_counts',obj,op('dict')))=='OK:N;'
    assert c('probe',op('attrset:extra',obj,c('integer','1'))).startswith('ERR:AttributeError:')
    assert c('probe',op('object_field_set',obj,c('text','extra'),c('integer','1'))).startswith('ERR:AttributeError:')
    root=op('frame');op('put:obj',root,obj)
    assert c('flag',op('collect_quiescent',root))=='1'
    assert c('probe',op('attrset:_production',obj,op('true')))=='OK:N;'
    assert c('probe',op('attr:_production',obj))=='OK:B1;'



ERROR_SOURCE='''class SimulatedInterruption(RuntimeError):
    def __init__(self, faultpoint, hit_number):
        if not isinstance(faultpoint, str) or not faultpoint:
            raise ValueError("faultpoint must be a non-empty string")
        if type(hit_number) is not int or hit_number <= 0:
            raise ValueError("hit_number must be a positive integer")
        self.faultpoint = faultpoint
        self.hit_number = hit_number
        super().__init__(f"simulated interruption at {faultpoint} hit {hit_number}")

def run(name, number):
    try:
        raise SimulatedInterruption(name, number)
    except ValueError as exc:
        return str(exc)
    except RuntimeError as exc:
        return str(exc), exc.faultpoint, exc.hit_number
'''


def test_guarded_exception_constructor():
    scope={};exec(ERROR_SOURCE,scope)
    assert scope['run']('step',3)==('simulated interruption at step hit 3','step',3)
    assert scope['run']('',3)=='faultpoint must be a non-empty string'
    assert scope['run']('step',True)=='hit_number must be a positive integer'
    assert scope['run']('step',0)=='hit_number must be a positive integer'
    compiler=Compiler(ERROR_SOURCE,'fixture.py');emitted=compiler.compile(cases=[('run',['step',3]),('run',['',3]),('run',['step',True])])
    assert 'source_error:SimulatedInterruption' in emitted and 'error:ValueError' in emitted and 'isexact:int' in emitted and 'isinstance:str' in emitted
    assert compiler.label(compiler.module,'SimulatedInterruption.@error_validate') in emitted
    from tools.python3_to_bend2.syntax import TranslationError
    with pytest.raises(TranslationError):Compiler(ERROR_SOURCE.replace('not isinstance(faultpoint, str)','not check(faultpoint)'), 'fixture.py').compile(cases=[('run',['step',3])])


def test_ordinary_slots_source():
    src='''class Controller:
    __slots__ = ('_counts', '_production')
    def __init__(self, production=False):
        self._counts = {}
        self._production = production
    def state(self):
        return self._production
    @classmethod
    def production(cls):
        return cls(True)

def run():
    c=Controller.production()
    return c.state()
'''
    assert 'object_slots:' in Compiler(src,'fixture.py').compile(cases=[('run',[])])
    from tools.python3_to_bend2.syntax import TranslationError
    for val in ("('__dict__',)","('__private',)","('state',)","('_counts','_counts')"):
        with pytest.raises(TranslationError):Compiler(src.replace("('_counts', '_production')",val),'fixture.py').compile(cases=[('run',[])])


def test_context_exception_presence():
    from test_python3_to_bend2_sid02_object_protocols import CONTEXT, CASES
    source=CONTEXT.replace("typ is None", "exc is None")
    scope={};exec(source,scope)
    assert scope['run'](0)==(7,['enter',7,'normal'])
    assert scope['run'](4)==(-1,['enter',7,'error'])
    compiler=Compiler(source,'fixture.py');code=compiler.compile(cases=CASES)
    assert compiler.label(compiler.module,'Manager.__exit__') in code
    import re
    assert re.search(re.escape(compiler.label(compiler.module,'Manager.__exit__'))+r'\([^\n]*,\s*(type\d+),\s*\1,\s*none\d+\)', code), 'both exceptional presence arguments must be non-null'
    from tools.python3_to_bend2.syntax import TranslationError
    with pytest.raises(TranslationError):Compiler(source.replace('exc is None','exc.args'), 'fixture.py').compile(cases=CASES)
