"""Linux-target projection and lexical paths preserve security-relevant checks."""
import ast
import os
import stat
from pathlib import PurePosixPath
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.service_target_platform import lower
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''from __future__ import annotations
import os
import ctypes
from ctypes import wintypes
from pathlib import Path
import stat

def _windows():
    return os.name == "nt"

def _win_leaf(p):
    return ctypes.WinDLL(str(p))

def _win_validate(p):
    return _win_leaf(p)

def verify(p):
    if _windows():
        return _win_validate(p)
    m=Path(p).lstat()
    return m.st_uid == os.geteuid() and stat.S_IMODE(m.st_mode)==0o600 and not stat.S_ISLNK(m.st_mode)

def flush(p):
    if os.name != "nt":
        fd=os.open(p,os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
        return
    ctypes.WinDLL(str(p))
'''.replace('from ctypes import wintypes\n','')


def test_projection_preserves_posix_checks():
    tree=lower(ast.parse(SOURCE))
    assert tree._so_platform_omitted=={'ctypes','_win_leaf','_win_validate'}
    emitted=Compiler(SOURCE,'fixture.py').compile(cases=[('verify',['/tmp/test'])])
    for marker in ('os_lstat','attr:st_uid','os_geteuid','stat_S_IMODE','stat_S_ISLNK','os_fsync','os_close'):
        assert marker in emitted, marker
    assert 'WinDLL' not in emitted


def test_windows_exports_not_silently_available(tmp_path):
    (tmp_path/'lib.py').write_text(SOURCE)
    for source in ('from lib import _win_validate\ndef run(): return _win_validate("x")\n', 'import lib\ndef run(): return lib._win_validate("x")\n'):
        (tmp_path/'entry.py').write_text(source)
        with pytest.raises(TranslationError,match='Windows-only export'):
            Compiler(source,'entry.py',project_root=tmp_path).compile(cases=[('run',[])])


def test_live_foreign_and_shadowed_guard_fail_closed():
    for source in (SOURCE+'\ndef other(p): return _win_validate(p)\n',SOURCE.replace('def verify(p):','def verify(p, os):'),SOURCE.replace('def verify(p):','def verify(p):\n    ctypes.WinDLL("x")')):
        with pytest.raises(TranslationError,match='native foreign binding unavailable: ctypes'):
            Compiler(source,'fixture.py')
    source='import os\nx=1\ndef f():\n    if os.name=="nt":\n        x=2\n    return x\n'
    tree=lower(ast.parse(source))
    assert any(isinstance(n,ast.If) for n in ast.walk(tree))
    generator=lower(ast.parse('import os\ndef f():\n    if os.name=="nt":\n        yield 1\n    return\n'))
    assert any(isinstance(n,ast.Yield) for n in ast.walk(generator))


def test_existing_sys_platform_guard_and_local_shadow(tmp_path):
    source='import sys\nif sys.platform=="win32":\n    import ctypes\nelse:\n    value=7\ndef run(): return value\n'
    # Module-level direct platform guards remain supported.
    assert 'ctypes' not in ast.unparse(lower(ast.parse(source)))
    (tmp_path/'os.py').write_text('name="nt"\n')
    source='import os\ndef run():\n    if os.name=="nt":\n        return 1\n    return 2\n'
    assert any(isinstance(n,ast.If) for n in ast.walk(lower(ast.parse(source),tmp_path)))


def test_pure_path_source():
    source='from pathlib import Path,PurePosixPath\nimport os,stat\ndef run(s):\n    p=PurePosixPath(s)\n    return p.is_absolute(),p.parts,p.as_posix(),Path("/root")/p,os.geteuid(),stat.S_IMODE(0o100600)\n'
    emitted=Compiler(source,'fixture.py').compile(cases=[('run',['a/b'])])
    for marker in ('pure_posix_path','is_absolute','attr:parts','path_as_posix','join','os_geteuid','stat_S_IMODE'):
        assert marker in emitted


def test_native_lexical_path_and_permissions(native_store,tmp_path):
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def probe(name,*args):return c('probe',op(name,*args))
    for s in ('','/','//','a//b/.','a/../b','/a/b','../x'):
        p=op('pure_posix_path',c('text',s)); expected=PurePosixPath(s); t=str(expected)
        assert probe('str',p)==f'OK:S{len(t)}:{t}'
        assert probe('is_absolute',p)==('OK:B1;' if expected.is_absolute() else 'OK:B0;')
        assert probe('attr:parts',p)=='OK:T['+''.join(f'S{len(v)}:{v}' for v in expected.parts)+']'
        assert probe('isinstance:PurePosixPath',p)=='OK:B1;'
        assert probe('isinstance:Path',p)=='OK:B0;'
        assert probe('eq',p,op('path',c('text',s)))=='OK:B1;'
        assert probe('eq',op('hash',p),op('hash',op('path',c('text',s))))=='OK:B1;'
    a=op('pure_posix_path',c('text','a/b')); base=op('path',c('text','/root'))
    joined=op('join',base,a);assert probe('isinstance:Path',joined)=='OK:B1;'
    assert probe('str',joined)=='OK:S9:/root/a/b'
    assert probe('isinstance:Path',op('attr:parent',a))=='OK:B0;'
    assert probe('isinstance:Path',op('path_relative_to',a,c('text','a')))=='OK:B0;'
    assert probe('os_geteuid')==f'OK:I{os.geteuid()};'
    for m in (0,0o100600,0o41755,0o120777,2**32-1):
        assert probe('stat_S_IMODE',c('integer',str(m)))==f'OK:I{stat.S_IMODE(m)};'
    for m in (-1,2**32):
        assert probe('stat_S_IMODE',c('integer',str(m))).startswith('ERR:OverflowError:')
    path=tmp_path/'file';path.write_bytes(b'data');path.chmod(0o600)
    p=op('path',c('text',str(path))); meta=op('os_lstat',p)
    assert probe('attr:st_uid',meta)==f'OK:I{os.geteuid()};'
    assert probe('stat_S_IMODE',op('attr:st_mode',meta))=='OK:I384;'
    link=tmp_path/'link';link.symlink_to(path); lmeta=op('os_lstat',op('path',c('text',str(link))))
    assert probe('stat_S_ISLNK',op('attr:st_mode',lmeta))=='OK:B1;'
