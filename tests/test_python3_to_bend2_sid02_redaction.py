"""Differential qualification of the two fixed secret-redaction patterns."""
import re
import random
from pathlib import Path
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from tools.mother.common.errors import _redact_text
from test_python3_to_bend2_service_objects import native_store

ASSIGN = re.compile(r'(?i)\b(password|passwd|secret|token|api[_-]?key|private[_-]?key|credential)\s*[:=]\s*([^\s,;]+)')
BEARER = re.compile(r'(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+')

def reference(s):
    return BEARER.sub('Bearer [REDACTED]',ASSIGN.sub(lambda m:f'{m.group(1)}=[REDACTED]',s))

def test_source():
    path=Path('tools/mother/common/errors.py')
    code=Compiler(path.read_text(),str(path),project_root=Path.cwd()).compile(cases=[])
    assert 'regex_redact_assignment' in code and 'regex_redact_bearer' in code

def test_restricted_grammar():
    with pytest.raises(TranslationError):
        Compiler('import re\ndef f(s): return re.sub(r"(?i)\\bBearer\\s+[A-Za-z0-9._~+/=-]+", "other", s)','fixture.py').compile(cases=[])

def cases():
    r=random.Random(1202)
    keys=['password','PASSWD','ſecret','TOKEN','APİ_KEY','prıvate-key','CREDENTIAL','apikey','privatekey','Bearer','bEaReR','passwords','bearer_']
    prefix=['','a','𠀀','𞤀','é','²','Ⅳ','_','-','😀','\u0301','\0','\n']
    sep=['=',':','\t =\u2003','\n','\u0085','\u001c',' : ','  ',';', '']
    val=['abc','é','abc,token:x','[REDACTED]','ſKİı','\0','\u0085',' ','',';','😀','abc/+=','abc;','token:x']
    yield from ['', 'Token=x Bearer q', 'Bearer x/token=foo', 'password=Bearer token', 'token=\0a; Bearer a\0x','épassword=x ²Bearer x','secret:  ,token=x']
    for _ in range(500):
        yield ''.join(r.choice(prefix)+r.choice(keys)+r.choice(sep)+r.choice(val)+' ' for _ in range(r.randint(1,4)))

def test_python_reference():
    for s in cases():assert _redact_text(s)==reference(s)
    assert _redact_text('hidden secret=foo', ['hidden'])=='[REDACTED] secret=[REDACTED]'

def test_native_reference(native_store):
    c=native_store
    def text(s):return c('text_hex',s.encode().hex())
    for s in cases():
        first=c('regex_redact_assignment',text(s))
        assert c('probe',first)==c('probe',text(ASSIGN.sub(lambda m:f'{m.group(1)}=[REDACTED]',s))),repr(s)
        second=c('regex_redact_bearer',first)
        assert c('probe',second)==c('probe',text(reference(s))),repr(s)


def test_legacy_marker_native(native_store):
    from tools.seh_control.runtime_authority import _LEGACY_MARKER
    c=native_store
    def text(s):return c('text_hex',s.encode().hex())
    def op(name,*args):return c(name,','.join(args))
    pat=op('regex_compile',text(_LEGACY_MARKER.pattern))
    for version in ['1','2','3','4','12','']:
        for ident in ['target','a-b_c.1','é','', 'x\0z']:
            for suffix in ['', ' org=a',' slh=b',' org=a slh=b',' slh=b org=a',' org=',' org=a org=b','\n','\0']:
                candidate=f'main-computer-seh:git-v{version} target={ident}{suffix}'
                match=_LEGACY_MARKER.fullmatch(candidate)
                result=op('regex_fullmatch_compiled',pat,text(candidate))
                assert c('probe',op('truth',result))==('OK:B1;' if match else 'OK:B0;'),repr(candidate)
                if match:
                    assert c('probe',op('regex_group',result,c('integer','1')))==c('probe',text(match.group(1)))


def test_production_faultpoint():
    from tools.mother.common.faultpoints import hit, FaultpointController, SimulatedInterruption
    original=FaultpointController.production()
    for name in ['ordinary','',None,4]:
        if isinstance(name,str) and name:
            assert hit(name,object()) is original.hit(name,object()) is None
        else:
            with pytest.raises(ValueError,match='faultpoint name must be a non-empty string'):hit(name)
            with pytest.raises(ValueError,match='faultpoint name must be a non-empty string'):original.hit(name)
    injected=FaultpointController.injected({'fixture':2})
    injected.hit('fixture')
    with pytest.raises(SimulatedInterruption):injected.hit('fixture')
