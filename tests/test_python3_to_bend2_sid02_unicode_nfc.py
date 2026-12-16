"""NFC on the native scalar-text domain, with pinned Unicode 15.1 tables."""
import random
import unicodedata
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store


def test_nfc_source():
    source='''import unicodedata
from unicodedata import normalize

def run(value):
    return unicodedata.normalize("NFC", value), normalize("NFC", value)
'''
    emitted=Compiler(source,'fixture.py').compile(cases=[('run',['e'])])
    assert 'unicode_nfc' in emitted
    for unsupported in ('"NFD"','"NFKC"','value'):
        with pytest.raises(TranslationError):
            Compiler(source.replace('"NFC"',unsupported),'fixture.py').compile(cases=[('run',['e'])])


def test_nfc_native(native_store):
    c=native_store
    def check(value):
        want=unicodedata.normalize('NFC',value)
        ref=c('text_hex',value.encode().hex());expected=c('text_hex',want.encode().hex())
        result=c('unicode_nfc',ref)
        assert c('probe',c('eq',result+','+expected))=='OK:B1;',repr(value[:80])
        assert c('probe',c('eq',c('unicode_nfc',result)+','+result))=='OK:B1;'
    for value in ('','ascii','e\u0301','\u00e9','\u212b','\u0344','\u1100\u1161\u11a8','\uac01','\u0301\u0327','A\u0305\u0301','A\u030a\u0301','a\u0315\u0300\u05ae','a\0e\u0301\0😀','\ufb01','\u1e0a\u0323','\U0001d15e','x'+ '\u0315\u0300'*3000):
        check(value)
    # The Unicode version is deliberately pinned; do not compare newly
    # assigned codepoints against a different host database version.
    if unicodedata.unidata_version=='15.1.0':
        cases=[]
        marks=[]
        for cp in range(0x110000):
            ch=chr(cp)
            if unicodedata.combining(ch):marks.append(ch)
            dec=unicodedata.decomposition(ch)
            if dec and not dec.startswith('<'):
                cases.extend([ch,''.join(chr(int(x,16)) for x in dec.split())])
        cases.extend(unicodedata.normalize('NFD',chr(cp)) for cp in range(0xac00,0xd7a4))
        for start in range(0,len(cases),128):check('|'.join(cases[start:start+128]))
        rng=random.Random(1501)
        for _ in range(32):
            check('|'.join(rng.choice('Aaeo')+''.join(rng.choices(marks,k=8)) for _ in range(64)))
    assert c('probe',c('unicode_nfc',c('integer','7'))).startswith('ERR:TypeError:')


REDACTED='''from __future__ import annotations
from dataclasses import dataclass
@dataclass(frozen=True, slots=True, repr=False)
class PrivateRecord:
    public: str
    private: bytes
    def __repr__(self):
        return "PrivateRecord(" + self.public + ", redacted=True)"

def run():
    value=PrivateRecord("safe", b"secret")
    return repr(value), str(value), f"{value!r}"
'''


def test_explicit_record_representation():
    scope={};exec(REDACTED,scope)
    assert scope['run']()==('PrivateRecord(safe, redacted=True)',)*3
    compiler=Compiler(REDACTED,'fixture.py');code=compiler.compile(cases=[('run',[])])
    assert compiler.label(compiler.module,'PrivateRecord.__repr__') in code
    assert 'protocol_repr_result' in code and 'isclass:fixture.PrivateRecord' in code
    with pytest.raises(TranslationError):
        Compiler(REDACTED.replace('def __repr__(self):','def display(self):'),'fixture.py').compile(cases=[('run',[])])


def test_platform_contextmanager_yield_specialization():
    import ast
    from tools.python3_to_bend2.service_target_platform import lower
    source='''import os
from contextlib import contextmanager
@contextmanager
def manager(log):
    if os.name == 'nt':
        log.append('windows')
        try:
            yield 1
        finally:
            log.append('windows-exit')
    else:
        log.append('posix')
        try:
            yield 2
        finally:
            log.append('posix-exit')
def run():
    log=[]
    with manager(log) as value:
        log.append(value)
    return log
'''
    tree=lower(ast.parse(source))
    manager=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='manager')
    assert len([n for n in ast.walk(manager) if isinstance(n,ast.Yield)])==1
    scope={};exec(compile(tree,'fixture.py','exec'),scope)
    assert scope['run']()==['posix',2,'posix-exit']
    code=Compiler(source,'fixture.py').compile(cases=[('run',[])])
    assert 'windows-exit' not in code
    # A function with only a Windows suspension must stay a generator on Linux.
    tree=lower(ast.parse("import os\ndef only_windows():\n    if os.name == 'nt':\n        yield 1\n"))
    assert any(isinstance(n,ast.Yield) for n in ast.walk(tree))
    # A nested generator must not make a surrounding function a generator.
    tree=lower(ast.parse("import os\ndef outer():\n    def nested():\n        yield 1\n    if os.name == 'nt':\n        yield 2\n    return nested\n"))
    outer=next(n for n in tree.body if isinstance(n,ast.FunctionDef))
    assert sum(isinstance(n,ast.Yield) for n in ast.walk(outer))==2
