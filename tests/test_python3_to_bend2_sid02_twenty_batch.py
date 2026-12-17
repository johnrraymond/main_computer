"""Bounded source and native-C regressions for the twenty-function batch."""
import hashlib
import os
from pathlib import Path
import re
import pytest
from tools.python3_to_bend2.service_objects import Compiler, reviewed_optional_fullmatch
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

@pytest.mark.parametrize('source, tokens', [
    ('def f(x): return x.decode("utf-8", errors="ignore")', ('decode_utf8_ignore',)),
    ('def f(x): return x.decode("ascii", errors="ignore")', ('decode_ascii_ignore',)),
    ('import hashlib\ndef f(x): return hashlib.sha256(x).digest()', ('crypto:sha256_bytes',)),
    ('import re\ndef f(x): return re.fullmatch(r"[0-9]{1,10}(?:\\.[0-9]{1,18})?", x)', ('regex_optional_fullmatch',)),
    ('import re\ndef f(x): return re.sub(r"[\\s]+", "-", x)', ('regex_sub_space_run',)),
    ('import re\ndef f(x): return re.sub(r"[^A-Z0-9]+", "-", x)', ('regex_sub_non_upper_alnum',)),
    ('def f(x): return x.partition(".")', ('str_partition',)),
    ('from pathlib import Path\ndef f(x): return Path(x).absolute()', ('path_absolute',)),
    ('import psutil\ndef f(x):\n p=psutil.Process(x)\n return (p.pid,p.cmdline(),p.status(),p.ppid())', ('os_process_identity','attr:pid','os_process_cmdline','os_process_status','os_process_ppid')),
])
def test_source(source,tokens):
    code=Compiler(source,'fixture.py').compile(cases=[])
    for token in tokens: assert token in code

@pytest.mark.parametrize('method',['terminate','kill'])
def test_process_mutation_not_admitted(method):
    with pytest.raises(TranslationError):
        Compiler(f'import psutil\ndef f(x): return psutil.Process(x).{method}()', 'fixture.py').compile(cases=[])

def test_native_semantics(native_store):
    c=native_store
    def op(cmd,*refs):return c(cmd,','.join(refs))
    def text(s):return c('text_hex',s.encode().hex())
    def probe(r):return c('probe',r)
    for b in (b'', bytes(range(256)), b'\xe2\x82X\xed\xa0\x80\xf0\x9f', b'\x00\xf0\x9f\x98\x80'):
        ref=c('bytes',b.hex())
        for enc,cmd in [('ascii','decode_ascii_ignore'),('utf-8','decode_utf8_ignore')]:
            assert probe(op(cmd,ref))==probe(text(b.decode(enc,errors='ignore')))
        assert probe(op('crypto:sha256_bytes',ref))==probe(c('bytes',hashlib.sha256(b).hexdigest()))
    pattern=r'[0-9]{1,10}(?:\.[0-9]{1,18})?'
    arms=reviewed_optional_fullmatch(pattern);assert arms
    patterns=op('list',*(text(a) for a in arms))
    for s in ('1','1.234','0','1.','1.2.3','12345678901','1\n','١','1.٢','1\x00',''):
        r=op('regex_optional_fullmatch',patterns,text(s))
        assert probe(op('truth',r))==('OK:B1;' if re.fullmatch(pattern,s) else 'OK:B0;'),s
        if re.fullmatch(pattern,s):assert probe(op('regex_group',r,c('integer','0')))==probe(text(s))
    for s in ('', ' a\t\nB5 ', 'AZé\0\u3000\x1c4', '\u2000\u200b\xa0'):
        for pattern,cmd in [(r'[\s]+','regex_sub_space_run'),(r'[^A-Z0-9]+','regex_sub_non_upper_alnum')]:
            assert probe(op(cmd,text('-'),text(s)))==probe(text(re.sub(pattern,'-',s)))
        for sep in ('a','A','é','\0','\u3000','AB','.'):
            assert probe(op('str_partition',text(s),text(sep)))==probe(op('tuple',*(text(v) for v in s.partition(sep))))
    assert probe(op('str_partition',text('x'),text(''))).startswith('ERR:ValueError:')
    for s in ('.','a/../b','/a/../b','//a/b'):
        assert probe(op('path_absolute',op('path',text(s))))==probe(op('path',text(str(Path(s).absolute()))))
    if os.path.isdir('/proc/self'):
        import psutil
        me=psutil.Process(os.getpid());ref=op('os_process_identity',c('integer',str(me.pid)))
        assert probe(op('attr:pid',ref))==probe(c('integer',str(me.pid)))
        assert probe(op('os_process_ppid',ref))==probe(c('integer',str(me.ppid())))
        assert probe(op('os_process_cmdline',ref))==probe(op('list',*(text(a) for a in me.cmdline())))
        assert probe(op('os_process_status',ref))==probe(text(me.status()))

def test_private_slot_ack_is_connection_scoped():
    import threading
    from main_computer.slh.managed_gateway import _MarketplaceSlot
    from main_computer.worker_live_session import _NoopIOGuard
    slot=_MarketplaceSlot.__new__(_MarketplaceSlot)
    slot.accepted={'connection_id':'own'}
    slot._slh_close_requested=True;slot._slh_closed_confirmed=False;slot._slh_close_ack=threading.Event()
    slot._handle_hub_message({'type':'hub.worker.closed','ok':True,'connection_id':'other'})
    assert slot._slh_close_ack.is_set() and not slot._slh_closed_confirmed
    slot._handle_hub_message({'type':'hub.worker.closed','ok':True,'connection_id':'own'})
    assert slot._slh_closed_confirmed
    with pytest.raises(ValueError):
        with _NoopIOGuard():raise ValueError('not swallowed')
