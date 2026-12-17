"""SID02J POSIX subset: source and native C-runtime checks."""
import errno
import os
import signal
import stat
import pytest
from tools.python3_to_bend2.service_objects import Compiler
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.syntax import TranslationError
from test_python3_to_bend2_service_objects import native_store

SOURCE = '''import os, errno, stat, signal, psutil, tempfile
from os import O_CREAT, O_EXCL, O_WRONLY
from pathlib import Path

def run(root):
    p = Path(root) / 'private'
    p.mkdir(mode=0o700, parents=True, exist_ok=True)
    dst = p / 'data'
    fd = os.open(dst, O_CREAT | O_EXCL | O_WRONLY, 0o600)
    with os.fdopen(fd, 'w', encoding='ascii') as f:
        f.write('hello')
        os.fchmod(f.fileno(), 0o600)
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(dst, os.O_RDONLY)
    os.close(fd)
    tmpfd, name = tempfile.mkstemp(prefix="test-", suffix=".txt", dir=p)
    os.close(tmpfd)
    os.unlink(name)
    info = dst.lstat()
    return [stat.S_ISREG(info.st_mode), dst.is_symlink(), p.is_dir(), os.path.lexists(dst),
            os.path.exists(dst), os.path.getsize(dst), psutil.pid_exists(os.getpid()),
            signal.SIGTERM, errno.EADDRNOTAVAIL]
'''


def test_source_and_assets():
    code=Compiler(SOURCE,'os_fixture.py').compile(cases=[])
    for op in ('os_open','os_fdopen','file_fileno','file_fsync','file_close','os_fchmod','os_close','os_mkdir_mode','os_mkstemp','os_unlink','os_lstat','os_is_symlink','os_is_dir','os_lexists','os_exists','os_getsize','stat_S_ISREG','os_pid_exists','os_const:SIGTERM','os_const:EADDRNOTAVAIL'):
        assert op in code,op
    a=assets(code)['native_scalar_effects.c'];assert b'so_os_fdopen' in a and b'#include "service_os.h"' not in a


@pytest.mark.parametrize('source', [
    'import subprocess\ndef f():\n    return subprocess.Popen(["echo", "hi"])\n',
    'import psutil\ndef f():\n    return psutil.Process(1).terminate()\n',
    'import signal\ndef f():\n    return signal.signal(signal.SIGTERM, None)\n',
    'import os\ndef f():\n    return os.fdopen(3)\n',
])
def test_unreviewed_operations_refused(source):
    with pytest.raises(TranslationError):Compiler(source,'os_fixture.py').compile(cases=[])


def test_native_posix_files_and_descriptors(native_store,tmp_path):
    c=native_store
    def op(name,*refs):return c(name,','.join(refs))
    def i(x):return c('integer',str(x))
    def t(x):return c('text',str(x))
    def probe(r):return c('probe',r)
    def v(name,*refs):return probe(op(name,*refs))
    for name,value in [('O_CREAT',os.O_CREAT),('O_EXCL',os.O_EXCL),('O_WRONLY',os.O_WRONLY),('SIGTERM',signal.SIGTERM),('EADDRNOTAVAIL',errno.EADDRNOTAVAIL)]:
        assert v('os_const:'+name)==f'OK:I{value};'
    root=tmp_path/'private';path=op('path',t(root));assert v('os_mkdir_mode',path,c('true'),c('false'),i(0o700))=='OK:N;'
    assert stat.S_IMODE(root.stat().st_mode)==0o700
    target=root/'data';ref=t(target);flags=i(os.O_CREAT|os.O_EXCL|os.O_WRONLY)
    fd=op('os_open',ref,flags,i(0o600)); assert probe(fd).startswith('OK:I')
    assert v('os_open',ref,flags,i(0o600)).startswith('ERR:FileExistsError:')
    f=op('os_fdopen',fd,t('w'),t('ascii'))
    assert v('attr:name',f)==probe(fd)
    assert v('file_write',f,c('text_hex','c3a9')).startswith('ERR:UnicodeEncodeError:')
    assert v('file_write',f,t('hello'))=='OK:I5;'
    assert v('file_flush',f)=='OK:N;'
    borrowed=op('file_fileno',f); assert probe(borrowed)==probe(fd)
    assert v('os_fchmod',borrowed,i(0o600))=='OK:N;'
    assert v('os_fsync',borrowed)=='OK:N;'
    assert v('os_close',borrowed).startswith('ERR:OSError:')
    assert v('file_close',f)=='OK:N;'
    assert v('file_fileno',f).startswith('ERR:ValueError:')
    assert target.read_bytes()==b'hello' and stat.S_IMODE(target.stat().st_mode)==0o600
    info=op('os_lstat',ref);assert v('attr:st_mode',info)==probe(i(target.lstat().st_mode));assert v('attr:st_size',info)=='OK:I5;'
    assert v('stat_S_ISREG',op('attr:st_mode',info))=='OK:B1;'
    assert v('attr:st_file_attributes',info).startswith('ERR:AttributeError:')
    assert v('attrset:st_mode',info,i(0)).startswith('ERR:AttributeError:')
    symlink=root/'symlink';symlink.symlink_to(root/'missing');sr=t(symlink)
    assert v('os_is_symlink',sr)=='OK:B1;' and v('os_lexists',sr)=='OK:B1;' and v('os_exists',sr)=='OK:B0;'
    err=op('os_stat',sr);assert probe(err).startswith('ERR:FileNotFoundError:')
    assert v('attr:errno',op('catch',err))==probe(i(errno.ENOENT))
    fd=op('os_open',t(root),i(os.O_RDONLY|os.O_DIRECTORY),i(0));assert v('os_fsync',fd)=='OK:N;';assert v('os_close',fd)=='OK:N;';assert v('os_close',fd).startswith('ERR:OSError:')
    assert v('os_pid_exists',i(os.getpid()))=='OK:B1;';assert v('os_pid_exists',i(-1))=='OK:B0;'

    temp=op('os_mkstemp',t(root),t('test-'),t('.txt'));fd=op('index',temp,i(0));name=op('index',temp,i(1));assert v('os_close',fd)=='OK:N;';assert v('os_unlink',name)=='OK:N;'
    assert not list(root.glob('test-*.txt'))


def test_process_source():
    code=Compiler('''import subprocess
from subprocess import PIPE

def run():
    try:
        r = subprocess.run(['tool', 'arg'], stdout=PIPE, stderr=PIPE, text=True, timeout=1, check=True)
        return r.stdout
    except subprocess.TimeoutExpired:
        return 'timeout'
''','process_fixture.py').compile(cases=[])
    for name in ('process_run_start','process_run_poll','TimeoutExpired','attr:stdout'):
        assert name in code
    assert b'so_process_worker' in assets(code)['native_scalar_effects.c']


def test_native_process_capture_and_isolation(native_store,tmp_path):
    import sys, time, fcntl
    c=native_store
    def op(name,*args):return c(name,','.join(args))
    def txt(s):return c('text',s)
    def integer(n):return c('integer',str(n))
    def probe(r):return c('probe',r)
    def start(script, *, text=False, check=False, timeout=None, shell=False, cwd=None):
        argv=op('list',txt(sys.executable),txt('-c'),txt(script))
        n=c('none'); b=lambda x:c('true' if x else 'false')
        return op('process_run_start',argv,b(True),n,n,integer(-3),b(text),n,n,b(check),n if timeout is None else integer(timeout),n if cwd is None else txt(str(cwd)),b(shell))
    def wait(ticket):
        assert probe(ticket).startswith('OK:I'),probe(ticket)
        until=time.monotonic()+10
        while time.monotonic()<until:
            r=op('process_run_poll',ticket)
            if r!='n':return r
            time.sleep(.01)
        pytest.fail('process ticket did not complete')
    def attr(r,key):return probe(op('attr:'+key,r))
    fd=os.open(tmp_path/'private',os.O_CREAT|os.O_WRONLY,0o600)
    inherited=fcntl.fcntl(fd,fcntl.F_DUPFD,100);os.close(fd);os.set_inheritable(inherited,True)
    try:
        r=wait(start(f'import os,sys\ntry: os.fstat({inherited})\nexcept OSError: pass\nelse: sys.exit(9)\nsys.stdout.write("hello\\r\\n");sys.stderr.write("err");sys.exit(3)',text=True))
        assert attr(r,'stdout')=='OK:S6:hello\n' and attr(r,'stderr')=='OK:S3:err' and attr(r,'returncode')=='OK:I3;'
    finally:os.close(inherited)
    r=wait(start('import sys;sys.exit(4)',check=True));assert probe(r).startswith('ERR:CalledProcessError:');assert attr(op('catch',r),'returncode')=='OK:I4;'
    slow=start('import time;time.sleep(5)',timeout=1)
    fast=wait(start('print("ok")',text=True,cwd=tmp_path));assert attr(fast,'stdout')=='OK:S3:ok\n'
    r=wait(slow);assert probe(r).startswith('ERR:TimeoutExpired:')
    assert probe(start('pass',shell=True)).startswith('ERR:ValueError:')
    r=wait(start('import sys;sys.stdout.write("x"*2097153)'));assert probe(r).startswith('ERR:SubprocessError:')
