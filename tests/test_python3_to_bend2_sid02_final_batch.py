"""Final resident boundary and restricted native filesystem operations."""
import os
import re
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

@pytest.mark.parametrize('source,token',[
    ('import tempfile\ndef f(): return tempfile.gettempdir()', 'tempfile_gettempdir'),
    ('import fcntl\ndef f(fd): fcntl.flock(fd, fcntl.LOCK_EX)', 'file_flock_ex_poll'),
    ('import fcntl\ndef f(fd): fcntl.flock(fd, fcntl.LOCK_UN)', 'file_flock_unlock'),
    ('import re\ndef f(pattern,s): return re.compile(pattern).fullmatch(s)', 'regex_compile'),
])
def test_source(source,token):
    assert token in Compiler(source,'fixture.py').compile(cases=[])

def test_unreviewed_lock_refused():
    with pytest.raises(TranslationError):
        Compiler('import fcntl\ndef f(fd): fcntl.flock(fd,fcntl.LOCK_SH)','fixture.py').compile(cases=[])

def test_native(native_store,tmp_path,monkeypatch):
    import fcntl
    c=native_store
    def op(cmd,*refs):return c(cmd,','.join(refs))
    def v(cmd,*refs):return c('probe',op(cmd,*refs))
    def t(s):return c('text_hex',str(s).encode().hex())
    def i(x):return c('integer',str(x))
    directory=tmp_path/'temp';directory.mkdir()
    monkeypatch.setenv('TMPDIR',str(directory))
    assert v('tempfile_gettempdir')==c('probe',t(directory))
    assert not list(directory.iterdir())
    monkeypatch.setenv('TMPDIR',str(tmp_path))
    assert v('tempfile_gettempdir')==c('probe',t(directory))
    lock=tmp_path/'lock';lock.touch()
    fd=op('os_open',t(lock),i(os.O_RDWR),i(0))
    try:
        with lock.open('r+b') as other:
            fcntl.flock(other.fileno(),fcntl.LOCK_EX)
            assert op('file_flock_ex_poll',fd)=='n'
            fcntl.flock(other.fileno(),fcntl.LOCK_UN)
            assert v('file_flock_ex_poll',fd)=='OK:N;'
            with pytest.raises(BlockingIOError):fcntl.flock(other.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
            assert v('file_flock_unlock',fd)=='OK:N;'
            fcntl.flock(other.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
    finally:assert v('os_close',fd)=='OK:N;'
    from main_computer.slh.organization_service import _SEH_ADMIN_VARIABLE
    for _,pattern in _SEH_ADMIN_VARIABLE:
        compiled=op('regex_compile',t(pattern.pattern))
        # Construct valid paths from the actual admitted templates, and
        # compare Python's decision for boundary and Unicode variations.
        for identifier in ('a','a'*160,'a'*161,'0'*32,'0'*31,'é','a/b','a\n','a\x00','a-_.'):
            example=pattern.pattern.replace(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,159}',identifier).replace(r'[0-9a-f]{32}',identifier).removesuffix(r'\Z')
            for candidate in (example,example+'\n',example+'/'):
                result=op('regex_fullmatch_compiled',compiled,t(candidate))
                assert v('truth',result)==('OK:B1;' if pattern.fullmatch(candidate) else 'OK:B0;'),(pattern.pattern,candidate)
    assert v('regex_compile',t('(?i)unsupported')).startswith('ERR:ValueError:')

def test_protocol_facades():
    from main_computer.hub_http_legacy_support import HUB_MULTISESSION_KEY_EXPECTED_CHAIN_ID as legacy
    from main_computer.hub_multisession_protocol import HUB_MULTISESSION_KEY_EXPECTED_CHAIN_ID as resident
    from main_computer.multisession_key_signing import normalize_chain_id
    from main_computer.slh.seh_transport import SLHSEHConnector as connector
    from main_computer.slh.seh_resident_transport import SLHSEHConnector as resident_connector
    assert legacy==resident==normalize_chain_id('0x28757b2')
    assert connector is resident_connector
