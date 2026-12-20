"""Shared runtime tests: source-bound lowering and real native C primitives.

These are not native Bend or full-service acceptance. See service_objects_gate.
"""
from pathlib import Path
import ctypes
import shutil
import subprocess
import threading
import json
import pytest
from tools.python3_to_bend2 import service_objects_gate as gate
from tools.python3_to_bend2.service_objects import Compiler, translate_module
from tools.python3_to_bend2.native_scalar import assets
from tools.python3_to_bend2.syntax import TranslationError

ROOT=Path(__file__).resolve().parents[1]

@pytest.mark.parametrize('rel,expected,scope',[(gate.CONFIG,50,'ALL_SOURCE_FUNCTIONS_AND_INITIALIZATION'),(gate.STREAM,7,'SOURCE_SLICE_SharedWriteBudget_NOT_COMPLETE_MODULE')])
def test_real_source_emission(tmp_path,rel,expected,scope):
    raw=(ROOT/rel).read_bytes()
    row=gate.run_module(ROOT/rel,rel,tmp_path,source_only=True)
    assert row['status']=='EMITTED',row
    assert row['cases']==expected and len(row['oracle'])==expected
    assert row['scope']==scope and row['native_matches']==0
    code=(tmp_path/'program.bend').read_text()
    assert 'def Service.raw(' in code and 'def SOF.f' in code
    assert 'py3_service_objects' in assets(code)['native_scalar_effects.c'].decode()
    assert (ROOT/rel).read_bytes()==raw
    assert json.loads((tmp_path/'service_objects.json').read_text())==row


def test_old_native_abi_not_changed():
    c=assets('def PyNative.scalar(')['native_scalar_effects.c']
    assert b'py3_service_objects' not in c and b'PY3_SERVICE_OBJECTS' not in c


def test_project_ordered_package_init(tmp_path):
    p=tmp_path/'pkg';p.mkdir();(p/'__init__.py').write_text('X = {"key": 2}\n')
    (p/'dep.py').write_text('Y = {"key": 3}\ndef get():\n    return Y["key"]\n')
    s='from pkg.dep import get\ndef main():\n    return get()\n'
    c=Compiler(s,'main.py',project_root=tmp_path);code=c.compile(entry=True)
    assert set(c.modules)=={'main','pkg','pkg.dep'}
    assert 'init:pkg' in code and 'init:pkg.dep' in code


@pytest.mark.parametrize('source',[
    'import unknown_sdk\ndef main():\n    return 0\n',
    'def f():\n    x=1\n    return lambda y=x:y\n',
    'import json\ndef f():\n    return json.dumps({},indent=0)\n',
])
def test_unsupported_domain_refused(source):
    with pytest.raises(TranslationError):translate_module(source,'x.py',cases=[('f',[])])


@pytest.fixture
def native_store(tmp_path):
    cc=shutil.which('cc')
    if not cc or __import__('os').name!='posix':pytest.skip('POSIX C compiler required')
    h=ROOT/'tools/python3_to_bend2';src=tmp_path/'probe.c';so=tmp_path/'probe.so'
    src.write_text('#include <sys/socket.h>\n'+'\n'.join('#include "'+str(h/n)+'"' for n in ('bakeoff_primitives.h','native_scalar_runtime.h','service_objects.h'))+'\n#ifndef SO_ERROR\n#error socket macro must survive native runtime inclusion\n#endif\nint probe(const char *c,const char *p,char **o,size_t *n){return py3_service_objects(c,strlen(c),p,strlen(p),o,n);}\nvoid release_result(void *p){free(p);}\nvoid *test_tls_context(const char *ref){SORef r;if(!so_ref(ref,&r))return NULL;SOValue *v=so_get(r);return v&&v->kind==PY3_SOBJ_TLS_CONTEXT?v->tls_ctx:NULL;}\nint test_send_buffer(const char *ref,int size){SORef r;if(!so_ref(ref,&r))return 0;SOWire *w=so_ws_wire(so_get(r));return w&&setsockopt(w->fd,SOL_SOCKET,SO_SNDBUF,&size,sizeof size)==0;}\nint test_listener_reuse(const char *ref){SORef r;int reuse=-1;socklen_t len=sizeof reuse;if(!so_ref(ref,&r))return -1;SOWire *w=so_ws_wire(so_get(r));return w&&w->listener&&getsockopt(w->fd,SOL_SOCKET,SO_REUSEADDR,&reuse,&len)==0?reuse:-1;}\n')
    subprocess.run([cc,'-std=gnu11','-shared','-fPIC','-O2','-pthread',str(src),'-ldl','-o',str(so)],check=True,capture_output=True)
    lib=ctypes.CDLL(str(so));lib.probe.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(ctypes.c_size_t)];lib.release_result.argtypes=[ctypes.c_void_p]
    def call(cmd,payload=''):
        out=ctypes.c_void_p();n=ctypes.c_size_t();assert lib.probe(cmd.encode(),payload.encode(),ctypes.byref(out),ctypes.byref(n)),(cmd,payload)
        try:return ctypes.string_at(out,n.value).decode()
        finally:lib.release_result(out)
    lib.test_send_buffer.argtypes=[ctypes.c_char_p,ctypes.c_int]
    call.set_send_buffer=lambda ref,size: bool(lib.test_send_buffer(ref.encode(),size))
    lib.test_listener_reuse.argtypes=[ctypes.c_char_p];lib.test_listener_reuse.restype=ctypes.c_int
    call.listener_reuse=lambda ref: lib.test_listener_reuse(ref.encode())
    lib.test_tls_context.argtypes=[ctypes.c_char_p];lib.test_tls_context.restype=ctypes.c_void_p
    call.tls_context=lambda ref: lib.test_tls_context(ref.encode())
    return call


def test_native_alias_global_and_iteration(native_store):
    c=native_store;root=c('frame');frame=c('frame',root);d=c('dict');k=c('text','a');one=c('integer','1');two=c('integer','2')
    c('putg:module.data',root+','+d);c('put:alias',frame+','+d)
    c('itemset',','.join([c('get:alias',frame),k,one]));assert c('probe',c('getg:module.data',frame))=='OK:D[S1:aI1;]'
    it=c('iter',c('items',d));c('itemset',','.join([d,k,two]));assert c('probe',c('next',it))=='OK:T[S1:aI2;]'
    assert c('next',it)=='n'
    assert c('flag',c('init:module',root))=='1' and c('flag',c('init:module',root))=='0'


def test_native_lock_across_os_threads(native_store):
    c=native_store;lock=c('lock');shared=c('object:counter');zero=c('integer','0');one=c('integer','1');c('attrset:count',shared+','+zero)
    errors=[]
    def worker():
        try:
            for _ in range(40):
                c('acquire',lock)
                try:c('attrset:count',shared+','+c('add',c('attr:count',shared)+','+one))
                finally:c('release',lock)
        except Exception as e:errors.append(e)
    threads=[threading.Thread(target=worker,daemon=True) for _ in range(4)]
    for t in threads:t.start()
    for t in threads:t.join(10)
    assert not errors and not any(t.is_alive() for t in threads)
    assert c('probe',c('attr:count',shared))=='OK:I160;'
    assert c('probe',c('release',lock)).startswith('ERR:RuntimeError:')


def test_native_json_path_roundtrip(native_store,tmp_path):
    c=native_store;data=c('jsonloads',c('text','{"z":2,"a":[1,true,null]}'))
    n=c('integer','2');true=c('true');false=c('false')
    serialized=c('jsondumps',','.join([data,n,true,false]));path=c('path',c('text',str(tmp_path/'result.json')));encoding=c('text','utf-8')
    assert c('probe',c('read_text',path+','+encoding)).startswith('ERR:FileNotFoundError:')
    c('write_text',','.join([path,serialized,encoding]));assert json.loads((tmp_path/'result.json').read_text())=={'z':2,'a':[1,True,None]}
    assert c('probe',c('jsonloads',c('read_text',path+','+encoding)))=='OK:D[S1:aL[I1;B1;N;]S1:zI2;]'


def test_consolidated_scalar_primitives(native_store,monkeypatch):
    import base64,hashlib,hmac
    c=native_store
    def txt(s):return c('text',s)
    def result(op,*args):return c('probe',c('scalar:'+str(op),','.join(args)))
    monkeypatch.setenv('PY3_CONSOLIDATION_TEST','present')
    assert result(1,txt('PY3_CONSOLIDATION_TEST'),txt('fallback'))=='OK:S7:present'
    monkeypatch.delenv('PY3_CONSOLIDATION_TEST')
    assert result(1,txt('PY3_CONSOLIDATION_TEST'),c('none'))=='OK:N;'
    assert result(1,txt('PY3_CONSOLIDATION_TEST'),txt('fallback'))=='OK:S8:fallback'
    assert result(5,txt('abc'))=='OK:S64:'+hashlib.sha256(b'abc').hexdigest()
    assert result(37,txt('key'),txt('abc'))=='OK:S64:'+hmac.new(b'key',b'abc','sha256').hexdigest()
    assert result(6,txt('abc'))=='OK:S4:'+base64.b64encode(b'abc').decode()
    assert result(8,txt('YWJj'))=='OK:S3:abc'
    assert result(4,c('integer','12')).startswith('OK:S16:')
    assert int(result(2)[4:-1])>0 and int(result(3)[4:-1])>0
    assert c('probe',c('int',txt(' -1_234 ')))=='OK:I-1234;'


def test_consolidated_argparse_explicit_vector(native_store):
    c=native_store;txt=lambda s:c('text',s);none=c('none');yes=c('true');no=c('false')
    p=c('argparser',','.join([txt('Example'),yes,yes]))
    def add(flag,typ,default,required=no,action='store'):
        c('argadd',','.join([p,txt(flag),txt(typ),default,required,txt(action),none]))
    add('--host','str',txt('localhost'));add('--port','int',txt('80'));add('--topology','str',none,yes);add('--print-identity','str',no,no,'store_true')
    def parse(*args):return c('argparse',p+','+c('list',','.join(map(txt,args))))
    a=parse('--topology','demo.json','--port=-2','--print-identity','--host','box')
    assert c('probe',c('attr:host',a))=='OK:S3:box'
    assert c('probe',c('attr:port',a))=='OK:I-2;'
    assert c('probe',c('attr:print_identity',a))=='OK:B1;'
    a=parse('--topology','demo.json');assert c('probe',c('attr:port',a))=='OK:I80;'
    assert c('probe',c('attr:print_identity',a))=='OK:B0;'
    for invalid in [(),('--topology',),('--topology','x','--port','bad'),('--topology','x','--unknown','1'),('--topology','x','--print-identity=true')]:
        with pytest.raises(AssertionError):parse(*invalid)


def test_consolidated_queue_preserves_reference_identity(native_store):
    c=native_store;q=c('queue',c('integer','1'));d=c('dict');key=c('text','x');one=c('integer','1')
    assert c('probe',c('put_nowait',q+','+d))=='OK:N;'
    assert c('probe',c('full',q))=='OK:B1;'
    assert c('probe',c('put_nowait',q+','+d))=='ERR:Full:'
    c('itemset',','.join([d,key,one]));assert c('get_nowait',q)==d
    assert c('probe',c('get_nowait',q))=='ERR:Empty:'
    c('task_done',q);assert c('probe',c('task_done',q))=='ERR:ValueError:task_done() called too many times'
    dq=c('deque',c('integer','2'));two=c('integer','2');three=c('integer','3')
    for val in [one,two,three]:c('append',dq+','+val)
    assert c('probe',c('len',dq))=='OK:I2;'
    assert c('popleft',dq)==two and c('pop',dq)==three
    assert c('probe',c('pop',dq))=='ERR:IndexError:pop from an empty deque'


def test_consolidated_host_source_probes():
    from tools.python3_to_bend2.consolidation import HOST_PROBES
    for name,source in HOST_PROBES.items():
        code=Compiler(source,name+'.py').compile(entry=True)
        assert 'def Service.raw(' in code


def test_exact_integer_storage_and_scalar_boundary(native_store):
    c=native_store; value=10**80+17; text=str(value)
    v=c('integer',text); same=c('integer',text)
    assert c('inttext',v)==text
    assert c('scalar_kind',v)=='i'
    assert c('flag',c('intpair',v+','+same))=='1'
    assert c('probe',v)=='OK:I'+text+';'
    assert c('probe',c('eq',v+','+same))=='OK:B1;'
    assert c('probe',c('jsonloads',c('text',text)))=='OK:I'+text+';'
    encoded=c('jsondumps',','.join([v,c('integer','0'),c('false'),c('false')]))
    assert c('scalar_text',encoded)==text
    with pytest.raises(AssertionError):c('integer','1'*257)


def test_queue_wait_releases_object_store_guard(native_store):
    c=native_store;q=c('queue',c('integer','1'));yes=c('true');ms=c('integer','1500');value=c('dict');out=[];ready=threading.Event()
    def reader():
        ready.set();out.append(c('queue_get',','.join([q,yes,ms])))
    t=threading.Thread(target=reader,daemon=True);t.start();assert ready.wait(1)
    c('put_nowait',q+','+value);t.join(3)
    assert not t.is_alive() and out==[value]
    c('task_done',q)
    c('put_nowait',q+','+value);other=c('text','next');out.clear();ready.clear()
    def writer():
        ready.set();out.append(c('probe',c('queue_put',','.join([q,other,yes,ms]))))
    t=threading.Thread(target=writer,daemon=True);t.start();assert ready.wait(1)
    assert c('get_nowait',q)==value;t.join(3)
    assert not t.is_alive() and out==['OK:N;']
    c('task_done',q);assert c('get_nowait',q)==other;c('task_done',q)
    assert c('probe',c('queue_join',q))=='OK:N;'
    assert c('probe',c('queue_get',','.join([q,yes,c('integer','10')])))=='ERR:Empty:'


def test_authenticator_full_source_emits(tmp_path):
    pytest.importorskip('cryptography')
    row=gate.run_module(ROOT/gate.AUTH,gate.AUTH,tmp_path,source_only=True)
    assert row['status']=='EMITTED',row
    assert row['cases']==12 and len(row['oracle'])==12
    assert row['scope']=='ALL_SOURCE_FUNCTIONS_AND_INITIALIZATION'


def test_shared_p256_cross_implementation(native_store):
    pytest.importorskip('cryptography')
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    import hashlib
    c=native_store
    def b(v):return c('bytes',v.hex())
    def read(ref):return bytes.fromhex(c('probe',ref).split(':',2)[2])
    key=ec.derive_private_key(1,ec.SECP256R1());pub=key.public_key();msg=b'disposable test message'
    pem=pub.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    der=pub.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo)
    ref=c('crypto:load',b(pem));assert c('probe',c('crypto:curve',ref))=='OK:B1;'
    assert read(c('crypto:der',ref))==der
    assert c('probe',c('crypto:sha',c('crypto:der',ref)))=='OK:S64:'+hashlib.sha256(der).hexdigest()
    sig=key.sign(msg,ec.ECDSA(hashes.SHA256()))
    assert c('probe',c('crypto:verify',','.join([ref,b(sig),b(msg)])))=='OK:N;'
    assert c('probe',c('crypto:verify',','.join([ref,b(sig),b(b'wrong')]))) .startswith('ERR:InvalidSignature:')
    generated=c('crypto:generate');public=c('crypto:public',generated)
    generated_sig=read(c('crypto:sign',generated+','+b(msg)))
    serialization.load_pem_public_key(read(c('crypto:pem',public))).verify(generated_sig,msg,ec.ECDSA(hashes.SHA256()))


def test_quiescent_collection_cycles_and_queue_roots(native_store):
    c=native_store;root=c('frame');d=c('dict');q=c('queue',c('integer','2'));key=c('text','cycle')
    c('itemset',','.join([d,key,d]));c('put_nowait',q+','+d);c('putg:queue',root+','+q)
    unreachable=c('dict');c('itemset',','.join([unreachable,key,unreachable]))
    assert c('probe',c('collect_quiescent',root))=='OK:B1;'
    with pytest.raises(AssertionError):c('probe',unreachable)
    found=c('get_nowait',c('getg:queue',root));assert found==d
    assert c('index',found+','+key)==found
    for _ in range(8):
        for i in range(10000):c('integer',str(i))
        assert c('probe',c('collect_quiescent',root))=='OK:B1;'


def test_closed_native_thread_completion(native_store):
    c=native_store;root=c('frame');t=c('thread:worker',root);event=c('event')
    assert c('probe',c('thread_begin',t))=='OK:N;'
    assert c('probe',c('collect_quiescent',root))=='OK:B0;'
    def worker():
        c('set',event);c('thread_done',t+','+c('none'))
    th=threading.Thread(target=worker);th.start()
    assert c('probe',c('join_any',t))=='OK:N;';th.join(2)
    assert not th.is_alive() and c('probe',c('is_set',event))=='OK:B1;'
    assert c('probe',c('is_alive',t))=='OK:B0;'


def test_enumerate_cursor_starts_at_zero_and_observes_mutation(native_store):
    c=native_store
    vals=[c('integer',str(i)) for i in (0,1,2,3)]
    a=c('list',','.join(vals[:2]))
    it=c('enumerate',a+','+c('integer','2'))
    assert c('iter',it)==it
    assert c('probe',c('next',it))=='OK:T[I2;I0;]'
    c('append',a+','+vals[2])
    assert c('probe',c('next',it))=='OK:T[I3;I1;]'
    assert c('probe',c('next',it))=='OK:T[I4;I2;]'
    assert c('next',it)=='n'
    c('append',a+','+vals[3]);assert c('next',it)=='n'
    empty=c('enumerate',c('list'));assert c('next',empty)=='n'
    seq=c('list',vals[0]);ordinary=c('iter',seq)
    assert c('next',ordinary)==vals[0] and c('next',ordinary)=='n'
    c('append',seq+','+vals[1]);assert c('next',ordinary)=='n'


def test_scheduler_join_poll_never_waits_on_pending_task_or_queue(native_store):
    c=native_store;root=c('frame');t=c('thread:worker',root)
    assert c('probe',c('join_poll',t))=='ERR:RuntimeError:cannot join thread before it is started'
    c('thread_begin',t)
    assert c('join_poll',t)=='n'
    assert c('probe',c('collect_quiescent',root))=='OK:B0;'
    q=c('queue',c('integer','1'));value=c('text','alias')
    c('put_nowait',q+','+value)
    assert c('join_poll',q)=='n'
    got=c('get_nowait',q);assert got==value
    assert c('probe',c('is',got+','+value))=='OK:B1;'
    assert c('join_poll',q)=='n'  # dequeue alone is not task completion
    c('task_done',q);assert c('probe',c('join_poll',q))=='OK:N;'
    c('thread_done',t+','+c('none'))
    assert c('probe',c('join_poll',t))=='OK:N;'
    assert c('probe',c('join_poll',t))=='OK:N;'
    number=c('integer','42');assert c('probe',c('is',number+','+number))=='OK:B1;'


def test_starred_unpack_snapshots_middle_and_tail(native_store):
    c=native_store;values=[c('integer',str(i)) for i in range(1,5)]
    a=c('list',','.join(values));one=values[0]
    snapshot=c('unpack_star',','.join([a,one,one]))
    assert c('probe',snapshot)=='OK:T[I1;L[I2;I3;]I4;]'
    c('itemset',','.join([a,one,values[3]]))
    assert c('probe',snapshot)=='OK:T[I1;L[I2;I3;]I4;]'
    assert c('probe',c('unpack_star',','.join([c('list',one),one,one])))=='ERR:ValueError:not enough values to unpack (expected at least 2, got 1)'


def test_generated_join_uses_scheduler_not_blocking_foreign_join():
    from tools.python3_to_bend2.consolidation_extended import TASK_SOURCE,TASK_CASES
    code=translate_module(TASK_SOURCE,'tasks.py',cases=TASK_CASES)
    assert 'IO.spawn(Unit,SOThread.run(thread))' in code
    assert 'Service.raw("join_poll",target)' in code
    assert 'Chan.try_recv(Unit,pause,1)' in code
    assert 'Service.raw("join_any"' not in code


def test_real_regular_file_and_atomic_tempfile_primitives(native_store,tmp_path):
    import os
    c=native_store
    dest=tmp_path/'target.bin';dest.write_bytes(b'old')
    directory=c('path',c('text',str(tmp_path)))
    prefix=c('text','.atomic-')
    a=c('tempfile',directory+','+prefix);b=c('tempfile',directory+','+prefix)
    name=lambda f:c('probe',c('attr:name',f)).split(':',2)[2]
    first,second=Path(name(a)),Path(name(b))
    try:
        assert first!=second and first.parent==second.parent==tmp_path
        assert first.name.startswith('.atomic-') and second.name.startswith('.atomic-')
        assert first.stat().st_mode & 0o777 == 0o600
        assert c('probe',c('file_write',a+','+c('bytes','006162ff')))=='OK:I4;'
        assert c('probe',c('file_flush',a))=='OK:N;'
        assert c('probe',c('file_fsync',a))=='OK:N;'
        assert c('probe',c('file_close',a))=='OK:N;'
        assert c('probe',c('file_close',a))=='OK:N;'
        assert c('probe',c('attr:closed',a))=='OK:B1;'
        assert c('probe',c('file_write',a+','+c('bytes','00'))).startswith('ERR:ValueError:')
        assert dest.read_bytes()==b'old'
        source=c('path',c('text',str(first)));target=c('path',c('text',str(dest)))
        assert c('probe',c('os_replace',source+','+target))=='OK:N;'
        assert not first.exists() and dest.read_bytes()==b'\x00ab\xff'
        assert c('probe',c('read_bytes',target))=='OK:Y4:006162ff'
        assert c('probe',c('unlink',source+','+c('true')))=='OK:N;'
        assert c('probe',c('unlink',target+','+c('false')))=='OK:N;'
        assert not dest.exists()
    finally:
        c('file_close',a);c('file_close',b)
        first.unlink(missing_ok=True);second.unlink(missing_ok=True)
    text=tmp_path/'lines.txt';text.write_bytes(b'ab\r\ncd\r')
    f=c('open_text',c('text',str(text)))
    assert c('probe',c('file_read',f))=='OK:S6:ab\ncd\n'
    assert c('probe',c('file_read',f))=='OK:S0:'
    c('file_close',f)
    assert c('probe',c('file_read',f)).startswith('ERR:ValueError:')
    assert c('probe',c('open_text',c('text',str(tmp_path/'absent')))).startswith('ERR:FileNotFoundError:')


def test_native_regex_and_environment(native_store,monkeypatch):
    c=native_store
    assert c('probe',c('findall',c('text','a+')+','+c('text','aa b a aaa')))=='OK:L[S2:aaS1:aS3:aaa]'
    assert c('probe',c('findall',c('text','a+')+','+c('text','bbb')))=='OK:L[]'
    # The live C environment can include native additions absent from the
    # os.environ snapshot (e.g. libraries loaded by the test process).
    monkeypatch.delenv('PY3_CONSOLIDATION_ENV_CHECK', raising=False)
    before=int(c('probe',c('envlen'))[4:-1])
    monkeypatch.setenv('PY3_CONSOLIDATION_ENV_CHECK','present')
    assert c('probe',c('envlen'))==f'OK:I{before+1};'
    monkeypatch.delenv('PY3_CONSOLIDATION_ENV_CHECK')
    assert c('probe',c('envlen'))==f'OK:I{before};'


@pytest.mark.parametrize('source',[
    'def main():\n    with open("x","w") as f:pass\n',
    'import tempfile\ndef main():\n    with tempfile.NamedTemporaryFile(dir=".",prefix="x",delete=True) as f:pass\n',
    'import re\ndef main():return re.findall("a*","aaa")\n',
    'class Box:\n    @property\n    def value(self):return 1\ndef main():\n    x=Box()\n    x.value=2\n',
    'class Base:\n    def f(self):return 1\nclass Derived(Base):pass\ndef main():return isinstance(Derived(),Base)\n',
    'def main():\n    f=lambda x:x+1\n    f=3\n    return f(2)\n',
])
def test_new_lowering_still_rejects_unsupported_domains(source):
    with pytest.raises(TranslationError):Compiler(source,'fixture.py').compile(entry=True)


def test_native_binary64_complex_exact_bits(native_store):
    import struct
    c=native_store
    def value(x):
        return c('float_bits',struct.pack('>d',x).hex()) if type(x) is float else c('complex_bits',struct.pack('>dd',x.real,x.imag).hex()) if type(x) is complex else c('integer',str(x))
    def encoded(x):
        return 'OK:F'+struct.pack('>d',x).hex()+';' if type(x) is float else 'OK:C'+struct.pack('>dd',x.real,x.imag).hex()+';'
    for a,b in [(1.25,2.0),(0.1,0.2),(-0.0,0.0),(1e-250,1e-50),(2+3j,4),(2+3j,4-2j),(-0.0-3j,0.0+2j),(10**40,0.5)]:
        x,y=value(a),value(b)
        for op,w in [('add',a+b),('sub',a-b),('mul',a*b)]:
            assert c('probe',c(op,x+','+y))==encoded(w),(op,a,b,w)
    for n in (9007199254740992,9007199254740993):
        assert c('probe',c('eq',value(float(n))+','+value(n)))==('OK:B1;' if float(n)==n else 'OK:B0;')
    assert c('probe',c('neg',value(0.0)))==encoded(-0.0)
    assert c('probe',c('truth',value(0j)))=='OK:B0;'
    with pytest.raises(AssertionError):c('float_bits','7ff0000000000000')
    with pytest.raises(AssertionError):c('mul',value(1e300)+','+value(1e300))


@pytest.mark.parametrize('source',[
    'def gen(n:int):\n    for x in range(n):yield x\ndef main():return gen(3)\n',
    'def gen(n:int):\n    for x in range(n):yield x\ndef main():\n    g=gen(3)\n    g.close()\n    return 1\n',
    'def gen(n:int):\n    for x in range(n):yield x\ndef main():\n    g=gen(3)\n    g=9\n    return next(g)\n',
    'def main():\n    x=3\n    def f():\n        nonlocal x\n        del x\n    f()\n    return x\n',
])
def test_suspension_and_cells_reject_escaping_protocols(source):
    with pytest.raises(TranslationError):Compiler(source,'fixture.py').compile(entry=True)


def test_service_import_snapshots_keep_distinct_module_bindings(tmp_path):
    (tmp_path/'dep.py').write_text('X = [1]\ndef change():\n    global X\n    X = [2]\n')
    (tmp_path/'bridge.py').write_text('from dep import X as saved\n')
    source='from bridge import saved\nimport dep as d\ndef main():\n    saved.append(3)\n    d.change()\n    return (saved, d.X)\nif __name__ == "__main__":\n    main()\n'
    c=Compiler(source,'main.py',project_root=tmp_path)
    code=c.compile(entry=True)
    assert c.modules['bridge'].value_imports=={'saved'}
    assert c.modules['main'].value_imports=={'saved'}
    assert 'getg:dep.X' in code and 'putg:bridge.saved' in code and 'putg:main.saved' in code
    assert 'getg:main.saved' in code


def test_import_snapshot_native_reference_identity(native_store):
    c=native_store;root=c('frame');old=c('list',c('integer','1'));new=c('list',c('integer','2'))
    c('putg:dep.X',root+','+old)
    c('putg:main.saved',root+','+c('getg:dep.X',root))
    c('append',old+','+c('integer','3'))
    c('putg:dep.X',root+','+new)
    assert c('probe',c('getg:main.saved',root))=='OK:L[I1;I3;]'
    assert c('probe',c('getg:dep.X',root))=='OK:L[I2;]'


def test_service_actual_stream_writer_constructor_defaults():
    c=Compiler((ROOT/gate.STREAM).read_text(encoding='utf-8-sig'),gate.STREAM)
    f=c.module.classes['StreamWriter']['__init__']
    assert [d.value for d in f.args.kw_defaults]==[64,2097152,'seh-stream-writer',None]
    source='MAX = 1 << 64\ndef f(n=MAX-1):\n    return n\n'
    c=Compiler(source,'entry.py');assert c.module.functions['f'].args.defaults[0].value==2**64-1
    assert '18446744073709551615' in c.compile(cases=[('f',[])])
    with pytest.raises(TranslationError):Compiler('def f(n=MAX):\n    return n\nMAX=2\n','entry.py')

def test_frozenset_declaration_defaults():
    # Immutable-default idiom: admitted via ordered module initializer capture,
    # so declaration-time identity is preserved like tuple defaults.
    for source in ("def f(optional=frozenset()):\n    return len(optional)\n",
                   "def f(optional=frozenset({'a','b'})):\n    return len(optional)\n",
                   "def f(optional=frozenset(('a','b'))):\n    return 'a' in optional\n",
                   "def f(*,optional=frozenset()):\n    return len(optional)\n"):
        code=Compiler(source,'entry.py').compile(cases=[('f',[])])
        assert '__so_decl_default_' in code and 'frozenset' in code
    # Mutable elements and shadowed builtin stay refused.
    with pytest.raises(TranslationError):Compiler("def f(optional=frozenset({[]} )):\n    return len(optional)\n",'entry.py')
    with pytest.raises(TranslationError):Compiler("def frozenset(x=()):\n    return x\ndef f(optional=frozenset()):\n    return len(optional)\n",'entry.py')

def test_utcoffset_lowering_and_native(native_store):
    source=("from datetime import datetime,timezone\n"
            "def f(s):\n    dt=datetime.fromisoformat(s)\n"
            "    return dt.utcoffset()==timezone.utc.utcoffset(dt)\n")
    assert 'utcoffset' in Compiler(source,'entry.py').compile(cases=[('f',['2026-01-01T00:00:00Z'])])
    c=native_store
    def offset(s):
        dt=c('datetime_parse',c('text',s));return c('utcoffset',dt)
    assert c('probe',offset('2026-01-01T00:00:00'))=='OK:N;'
    import struct
    assert c('probe',c('total_seconds',offset('2026-01-01T00:00:00Z')))=='OK:F'+struct.pack('>d',0.0).hex()+';'
    for text,seconds in (('2026-01-01T00:00:00+05:30',19800.0),('2026-01-01T00:00:00-04:00',-14400.0)):
        assert c('probe',c('total_seconds',offset(text)))=='OK:F'+struct.pack('>d',seconds).hex()+';'
    utc=c('datetime_utc');dt=c('datetime_parse',c('text','2026-01-01T00:00:00+05:30'))
    assert c('probe',c('total_seconds',c('utcoffset',utc+','+dt)))=='OK:F'+struct.pack('>d',0.0).hex()+';'


def test_seh_counter_hex_format(native_store):
    c=native_store
    for value in (0,1,15,16,2**63-1,2**63,2**64-1,-1,-2**64,10**127):
        expected=format(value,'016x')
        assert c('probe',c('format_hex16',c('integer',str(value))))==f'OK:S{len(expected)}:{expected}'
    code=translate_module('def f(n):\n    return f"nonce-{n:016x}"\n','format.py',cases=[('f',[2**64-1])])
    assert 'format_hex16' in code
    with pytest.raises(TranslationError):translate_module('def f(n):\n    return f"{n:04x}"\n','format.py',cases=[('f',[1])])


def test_transport_exception_matching(native_store):
    c=native_store
    for kind in ('TimeoutError','ConnectionError','ConnectionResetError','BrokenPipeError'):
        e=c('error:'+kind,c('text','fixture'))
        assert c('flag',c('erris:OSError',e))=='1'
    assert c('flag',c('erris:ConnectionError',c('error:TimeoutError',c('text','fixture'))))=='0'
    code=translate_module('from websockets.exceptions import ConnectionClosed\ndef f():\n    try:\n        return 1\n    except ConnectionClosed:\n        return 2\n','ws.py',cases=[('f',[])])
    assert all('erris:'+x in code for x in ('ConnectionClosed','ConnectionClosedOK','ConnectionClosedError'))
    from tools.python3_to_bend2.service_transport_gate import SOURCE
    # Import is supported now; unsupported transport options still fail closed.
    with pytest.raises(TranslationError,match='requires compression=None'):
        Compiler(SOURCE.replace('compression=None','compression="deflate"'),'ws.py').compile(entry=True)


def test_service_records_callbacks_and_timed_queue_native_primitives(native_store):
    import time
    c=native_store
    def call(cmd,*args):return c(cmd,','.join(args))
    root=c('frame');parent=call('frame',root);child=call('frame',root)
    # Callback retains its enclosing frame even when the frame is otherwise
    # unreachable, and observes rebinding rather than copying values.
    old=c('integer','7');new=c('integer','9');call('put:x',parent,old)
    cb=call('callback:fixture',parent);call('putg:fixture.cb',root,cb)
    assert call('flag',call('callback_is:fixture',cb))=='1'
    assert call('callback_frame',cb)==parent
    assert call('flag',call('collect_quiescent',root))=='1'
    cb=call('getg:fixture.cb',root);parent=call('callback_frame',cb)
    child=call('frame',root);call('put:__so_parent',child,parent)
    assert call('probe',call('getcapture:x',child))=='OK:I7;'
    new=c('integer','9');call('put:x',parent,new)
    assert call('probe',call('getcapture:x',child))=='OK:I9;'
    # Replacing a record preserves field references without mutating either
    # the old instance or the referenced collection.
    field=c('text','network');items=c('text','items');dev=c('text','dev');mainnet=c('text','mainnet')
    values=call('list',new);obj=call('record:fixture.Config',field,dev,items,values)
    replacement=call('record_replace',obj,field,mainnet)
    assert call('probe',call('attr:network',obj))=='OK:S3:dev'
    assert call('probe',call('attr:network',replacement))=='OK:S7:mainnet'
    assert call('attr:items',obj)==call('attr:items',replacement)==values
    assert call('flag',call('is',obj,replacement))=='0'
    assert call('flag',call('eq',obj,call('record_replace',obj)))=='1'
    err=call('attrset:network',obj,mainnet)
    assert call('probe',err)=="ERR:FrozenInstanceError:cannot assign to field 'network'"
    assert call('flag',call('erris:AttributeError',err))=='1'
    err=call('record_replace',obj,c('text','unknown'),new)
    assert call('probe',err)=="ERR:TypeError:Config.__init__() got an unexpected keyword argument 'unknown'"
    assert call('probe',call('record_default',values)).startswith('ERR:TypeError:')
    # A pending timed queue operation yields a marker without blocking the
    # caller; the actual queue stays the authoritative owner of item identity.
    q=call('queue',c('integer','2'));deadline=call('queue_deadline',c('integer','1000'))
    start=time.monotonic();assert call('queue_get_poll',q,deadline)=='n';assert time.monotonic()-start<0.5
    call('put_nowait',q,values);assert call('queue_get_poll',q,deadline)==values
    expired=call('queue_deadline',c('integer','0'))
    assert call('probe',call('queue_get_poll',q,expired))=='ERR:Empty:'


def test_service_binding_source_gate(tmp_path):
    from tools.python3_to_bend2 import service_binding_gate
    r=service_binding_gate.run(ROOT,tmp_path/'gate',source_only=True,timeout=20)
    assert r['status']=='SERVICE_BINDINGS_SOURCE_EMITTED',r
    assert r['fixtures']['frozen_record_replace']['cases']==4
    stream=r['fixtures']['actual_stream_writer'];assert stream['cases']==2
    assert stream['original_sha256']==gate.sha((ROOT/gate.STREAM).read_bytes())
    code=(tmp_path/'gate'/'actual_stream_writer'/'program.bend').read_text()
    assert 'SOCallback.call1' in code and 'SOCallback.call0' in code and 'getcapture:writer' in code
    assert 'SOQueue.wait' in code and 'queue_get_poll' in code
    assert not r['production_promotion']


def test_callback_and_frozen_record_unsupported_protocols_fail_closed():
    for source in (
        'from __future__ import annotations\nfrom dataclasses import dataclass\n@dataclass(frozen=True)\nclass C:\n    x: int\n    def __post_init__(self, extra):pass\ndef main():return C(1).x\n',
        'def main():\n    def f():\n        def g():return 1\n        return g\n    return f()\n',
        'def main():\n    def f(x=1):return x\n    return f\n',
    ):
        with pytest.raises(TranslationError):Compiler(source,'fixture.py').compile(entry=True)


def test_service_datetime_native_primitives(native_store):
    c=native_store
    def val(cmd,*args):return c(cmd,','.join(args))
    def probe(cmd,*args):return c('probe',val(cmd,*args))
    parse=lambda x:val('datetime_parse',c('text',x))
    utc=val('datetime_utc');a=parse('2026-12-01T12:15:30.123456-08:00');b=parse('2026-12-01T20:15:30.123456Z')
    assert probe('eq',a,b)=='OK:B1;'
    assert probe('isoformat',a)=='OK:S32:2026-12-01T12:15:30.123456-08:00'
    assert probe('isoformat',val('astimezone',a,utc))=='OK:S32:2026-12-01T20:15:30.123456+00:00'
    delta=val('timedelta',*[c('integer',x) for x in ('0','0','0','0','5','0','0')])
    assert probe('isoformat',val('add',b,delta))=='OK:S32:2026-12-01T20:20:30.123456+00:00'
    assert probe('lt',a,val('add',b,delta))=='OK:B1;'
    assert probe('isoformat',val('datetime_replace_tz',parse('2026-12-01T12:15:30'),utc))=='OK:S25:2026-12-01T12:15:30+00:00'
    assert c('probe',parse('2026-02-30T12:00:00Z')).startswith('ERR:ValueError:')
    assert probe('lt',a,parse('2026-12-01T12:15:30')).startswith('ERR:TypeError:')
    assert '+00:00' in probe('isoformat',val('datetime_now',utc))


def test_native_loopback_websocket_transport(native_store):
    import socket, time, base64, hashlib
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    def poll(cmd,*args):
        end=time.monotonic()+2
        while time.monotonic()<end:
            r=v(cmd,*args)
            if r!='n':return r
            time.sleep(.002)
        pytest.fail('native poll timed out: '+cmd)
    nil=c('none');server=v('ws_listen',c('text','127.0.0.1'),c('integer','0'),c('integer','8192'),nil,nil)
    port=int(c('probe',v('index',v('ws_sockname',server),c('integer','1')))[4:-1])
    assert v('ws_accept_poll',server)=='n'
    assert c('probe',v('ws_listen',c('text','0.0.0.0'),c('integer','0'),c('integer','8192'),nil,nil)).startswith('ERR:ValueError:')
    with socket.create_connection(('127.0.0.1',port),timeout=2) as s:
        conn=poll('ws_accept_poll',server);v('ws_task_begin',conn)
        s.sendall(b'GET /healthz HTTP/1.1\r\nHost: local\r\n')
        assert v('ws_request_poll',conn)=='n'
        s.sendall(b'\r\n');req=poll('ws_request_poll',conn)
        assert c('probe',v('attr:path',req))=='OK:S8:/healthz'
        response=v('ws_http_respond',conn,c('integer','200'),c('text','ok'))
        assert v('ws_http_finish',conn,response).startswith('v')
        data=s.recv(4096);assert data.startswith(b'HTTP/1.1 200 OK') and data.endswith(b'\r\n\r\nok');v('ws_task_done',conn)
    with socket.create_connection(('127.0.0.1',port),timeout=2) as s:
        conn=poll('ws_accept_poll',server);v('ws_task_begin',conn)
        key=base64.b64encode(bytes(range(16))).decode()
        s.sendall(('GET /echo HTTP/1.1\r\nHost: local\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: '+key+'\r\n\r\n').encode())
        req=poll('ws_request_poll',conn);assert c('probe',v('attr:path',req))=='OK:S5:/echo'
        assert v('ws_upgrade',conn).startswith('v');got=s.recv(4096)
        assert got.startswith(b'HTTP/1.1 101') and base64.b64encode(hashlib.sha1((key+'258EAFA5-E914-47DA-95CA-C5AB0DC85B11').encode()).digest()) in got
        deadline=v('ws_deadline',c('integer','2'));assert v('ws_recv_poll',conn,deadline)=='n'
        # Fragmentation of the TCP delivery, not WebSocket continuation frames.
        mask=b'abcd';payload=b'hello';frame=b'\x81\x85'+mask+bytes(b^mask[i%4] for i,b in enumerate(payload));s.sendall(frame[:3]);assert v('ws_recv_poll',conn,deadline)=='n';s.sendall(frame[3:]);got=poll('ws_recv_poll',conn,deadline)
        assert c('probe',got)=='OK:S5:hello';v('ws_send',conn,got);assert s.recv(7)==b'\x81\x05hello'
        s.sendall(b'\x81\x01x');assert c('probe',poll('ws_recv_poll',conn,deadline)).startswith('ERR:ConnectionClosedError:')
        assert s.recv(64).startswith(b'\x88');v('ws_task_done',conn)
    v('ws_shutdown',server);assert c('probe',v('ws_accept_poll',server))=='OK:N;';assert c('probe',v('ws_drain_poll',server))=='OK:N;'


def test_websocket_method_collision_and_iteration_source():
    from tools.python3_to_bend2.service_transport_gate import SOURCE
    code=Compiler(SOURCE,'transport_fixture.py').compile(entry=True)
    assert '"is_ws_connection"' in code and '"isclass:transport_fixture.Writer"' in code
    assert 'SOWs.iter_next(it)' in code and '"erris:ConnectionClosedOK"' in code
    assert '"ws_close_begin"' in code and '"ws_close_poll"' in code


def test_websocket_receiver_type_and_iteration_native(native_store):
    import socket, time, base64
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    nil=c('none');one=c('integer','1');zero=c('integer','0')
    server=v('ws_listen',c('text','127.0.0.1'),zero,c('integer','8192'),nil,nil)
    assert c('probe',v('is_ws_server',server))=='OK:B1;'
    assert c('probe',v('is_ws_connection',server))=='OK:B0;'
    port=int(c('probe',v('index',v('ws_sockname',server),one))[4:-1])
    with socket.create_connection(('127.0.0.1',port),timeout=2) as sock:
        conn=v('ws_accept_poll',server);assert conn.startswith('v')
        assert c('probe',v('is_ws_connection',conn))=='OK:B1;'
        assert c('probe',v('is_file_handle',conn))=='OK:B0;'
        assert v('iter',conn)==conn
        peer=v('attr:remote_address',conn)
        assert c('probe',v('index',peer,one))=='OK:I%d;'%sock.getsockname()[1]
        key=base64.b64encode(bytes(range(16))).decode()
        sock.sendall(('GET /iterate HTTP/1.1\r\nHost: local\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: '+key+'\r\n\r\n').encode())
        def poll(cmd,*args):
            for _ in range(1000):
                r=v(cmd,*args)
                if r!='n':return r
                time.sleep(.002)
            pytest.fail('poll timed out')
        assert poll('ws_request_poll',conn).startswith('v');v('ws_upgrade',conn);assert sock.recv(4096).startswith(b'HTTP/1.1 101')
        mask=b'abcd';raw=b'one';sock.sendall(b'\x81\x83'+mask+bytes(x^mask[i%4] for i,x in enumerate(raw)))
        deadline=v('ws_deadline',c('integer','2'));assert c('probe',poll('ws_recv_poll',conn,deadline))=='OK:S3:one'
        raw=b'\x03\xe8';sock.sendall(b'\x88\x82'+mask+bytes(x^mask[i%4] for i,x in enumerate(raw)))
        err=poll('ws_recv_poll',conn,deadline);assert c('probe',v('erris:ConnectionClosedOK',err))=='OK:B1;'
        assert sock.recv(64)==b'\x88\x02\x03\xe8'
        assert c('probe',v('attr:remote_address',conn)).startswith('ERR:OSError:')
    v('ws_shutdown',server)


def test_native_fdb_tuple_key_namespace_and_fail_closed_sdk(native_store):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    t=v('tuple',c('text','tenant'),c('text','stable-hub'),c('text','multisession_keys'),c('text','chunks'),c('integer','256'),c('integer','-1'),c('bytes','610062'),c('none'),c('true'),c('false'))
    expected=b'\x02tenant\x00\x02stable-hub\x00\x02multisession_keys\x00\x02chunks\x00\x16\x01\x00\x13\xfe\x01a\x00\xffb\x00\x00\x27\x26'
    def wire(raw):return 'OK:Y%d:%s'%(len(raw),raw.hex())
    assert c('probe',v('fdb_tuple_pack',t))==wire(expected)
    r=v('fdb_tuple_range',t)
    assert c('probe',v('attr:start',r))==wire(expected+b'\x00')
    assert c('probe',v('attr:stop',r))==wire(expected+b'\xff')
    assert c('probe',v('fdb_api_version',c('integer','739'))).startswith('ERR:ValueError:')
    assert c('probe',v('fdb_open',c('text','/nonexistent/disposable.cluster'))).startswith('ERR:RuntimeError:')


def test_native_fdb_direct_source_binding():
    source='''import fdb

def main(cluster_file):
    fdb.api_version(740)
    db = fdb.open(cluster_file=cluster_file)
    tr = db.create_transaction()
    tr.options.set_timeout(3000)
    tr.options.set_retry_limit(3)
    key = fdb.tuple.pack(("test", "stable-hub", 1))
    prior = tr[key].wait()
    tr[key] = b"value"
    bounds = fdb.tuple.range(("test", "stable-hub"))
    rows = list(tr.get_range(bounds.start, bounds.stop, limit=20))
    all_rows = list(tr.get_range(bounds.start, bounds.stop))
    del tr[key]
    tr.commit().wait()
    return (prior, len(rows))
'''
    code=Compiler(source,'fdb_fixture.py').compile(cases=[('main',['/disposable/fdb.cluster'])])
    for cmd in ('fdb_api_version','fdb_open','fdb_transaction','fdb_tuple_pack','fdb_tuple_range','fdb_timeout','fdb_retry_limit','fdb_range','itemdel','fdb_commit','fdb_future_poll'):
        assert '"'+cmd+'"' in code
    assert 'Chan.try_recv' in code
    assert b'fdb_select_api_version_impl' in assets(code)['native_scalar_effects.c']


def test_path_file_predicate_does_not_alias_file_handle_predicate(native_store,tmp_path):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    p=tmp_path/'contracts.json';p.write_text('{}')
    path=v('path',c('text',str(p)))
    assert c('probe',v('is_file',path))=='OK:B1;'
    assert c('probe',v('is_file_handle',path))=='OK:B0;'
    handle=v('open_text',c('text',str(p)))
    assert c('probe',v('is_file_handle',handle))=='OK:B1;'
    v('file_close',handle)
    p.unlink()
    assert c('probe',v('is_file',path))=='OK:B0;'
    for name in ('ConnectionClosedOK','ConnectionClosedError'):
        err=v('error:'+name,c('text','closed'))
        assert c('probe',v('erris:ConnectionClosed',err))=='OK:B1;'


def test_native_websocket_config_from_runtime_values(native_store):
    import socket,time
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    integer=lambda x:c('integer',str(x))
    base=[c('text','127.0.0.1'),integer(0),integer(8192),c('none'),c('none')]
    assert c('probe',v('ws_listen_configured',*base,integer(5),integer(1))).startswith('ERR:ValueError:')
    assert c('probe',v('ws_listen_configured',*base,integer(4),integer(0))).startswith('ERR:ValueError:')
    server=v('ws_listen_configured',*base,integer(4),integer(1))
    port=int(c('probe',v('index',v('ws_sockname',server),integer(1)))[4:-1])
    with socket.create_connection(('127.0.0.1',port),timeout=2) as sock:
        conn=v('ws_accept_poll',server);assert conn.startswith('v')
        sock.sendall(b'GET /healthz HTTP/1.1\r\n')
        assert v('ws_request_poll',conn)=='n'
        time.sleep(1.1)
        assert c('probe',v('ws_request_poll',conn)).startswith('ERR:ConnectionClosedError:')
        assert sock.recv(64)==b''
    v('ws_shutdown',server)


def test_websocket_config_global_constant_source():
    from tools.python3_to_bend2.service_transport_gate import SOURCE
    code=Compiler(SOURCE,'transport_fixture.py').compile(entry=True)
    assert 'def SOWs.iter_next(+it: String)' in code
    assert '"ws_listen_extended"' in code
    assert 'getg:transport_fixture.QUEUE_DEPTH' in code
    assert 'getg:transport_fixture.OPEN_TIMEOUT' in code


def test_fdb_range_pagination_sdk_boundary(tmp_path):
    # Injected ABI function table, not a real FDB cluster. Exercises the
    # production continuation code with independent ordered binary-key pages.
    cc=shutil.which('cc')
    if not cc or __import__('os').name!='posix':pytest.skip('POSIX C compiler required')
    src=ROOT/'tests/fixtures/python3_to_bend2/fdb_range_pagination.c'
    binary=tmp_path/'range_probe'
    subprocess.run([cc,'-std=gnu11','-pthread','-O1','-I',str(ROOT/'tools/python3_to_bend2'),str(src),'-ldl','-o',str(binary)],check=True,capture_output=True)
    subprocess.run([str(binary)],check=True,capture_output=True,timeout=10)


def test_service_entry_abi_has_no_probe_stdout(tmp_path):
    src='def main():\n    print("real service")\n\nif __name__ == "__main__":\n    main()\n'
    (tmp_path/'entry.py').write_text(src,encoding='utf-8')
    row=gate.project_attempt(tmp_path,'entry.py',tmp_path/'build',source_only=True,service_entry=True)
    assert row['status']=='SERVICE_ENTRY_EMITTED_NOT_CERTIFIED',row
    assert row['entry_abi']=='service-none-return-v1' and not row['production_promotion']
    code=(tmp_path/'build/program.bend').read_text()
    body=code[code.index('def main() -> IO(Unit):'):].split('\ndef ',1)[0]
    assert 'Service.finish_entry(result)' in body and 'Service.probe(' not in body
    assert 'collect_quiescent' not in body
    with pytest.raises(ValueError):Compiler(src,'entry.py').compile(service_entry=True,entry=True)


def test_explicit_quiescent_root_set_retains_suspended_values(native_store):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    root=c('frame');value=c('text','unpublished');callback_frame=v('frame',root)
    callback=v('callback:retained',callback_frame);v('put:captured',callback_frame,value)
    assert v('flag',v('collect_roots_quiescent',root,callback))=='1'
    assert v('callback_frame',callback)==callback_frame
    assert v('get:captured',callback_frame)==value
    thread=v('thread:worker',root);v('thread_begin',thread)
    assert v('flag',v('collect_roots_quiescent',root,callback))=='0'
    v('thread_done',thread,c('none'))
    assert v('flag',v('collect_roots_quiescent',root,callback))=='1'


def test_websocket_large_fragmented_receive_and_partial_send(native_store):
    import socket,struct,base64,time,threading
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    def integer(x):return c('integer',str(x))
    nil=c('none');limit=2*1024*1024+8192
    root=c('frame');server=v('ws_listen',c('text','127.0.0.1'),integer(0),integer(limit),nil,nil)
    port=int(v('probe',v('index',v('ws_sockname',server),integer(1)))[4:-1])
    def poll(cmd,*args):
        end=time.monotonic()+12
        while time.monotonic()<end:
            r=v(cmd,*args)
            if r!='n':return r
            time.sleep(.001)
        pytest.fail('poll timed out: '+cmd)
    def packet(op,body,fin=True):
        k=len(body);mask=b'ABCD';first=(0x80 if fin else 0)|op
        h=bytes([first,128|k]) if k<126 else bytes([first,254])+struct.pack('!H',k) if k<65536 else bytes([first,255])+struct.pack('!Q',k)
        return h+mask+bytes(x^mask[i%4] for i,x in enumerate(body))
    def exact(sock,n):
        parts=[]
        while n:
            part=sock.recv(n)
            if not part:raise RuntimeError('truncated frame')
            parts.append(part);n-=len(part)
        return b''.join(parts)
    with socket.create_connection(('127.0.0.1',port),timeout=12) as sock:
        conn=poll('ws_accept_poll',server)
        v('putg:conn',root,conn)
        key=base64.b64encode(bytes(range(16))).decode()
        sock.sendall(('GET /large HTTP/1.1\r\nHost: local\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: '+key+'\r\n\r\n').encode())
        poll('ws_request_poll',conn);v('ws_upgrade',conn);assert sock.recv(4096).startswith(b'HTTP/1.1 101')
        # Use the exact SEH listener envelope boundary, including >1 MiB text.
        body=b'x'*limit;packets=packet(1,body[:700000],False)+packet(0,body[700000:])
        errors=[]
        def sender():
            try:sock.sendall(packets)
            except Exception as exc:errors.append(exc)
        t=threading.Thread(target=sender);t.start()
        msg=poll('ws_recv_poll',conn,integer(-1));t.join(12);assert not t.is_alive() and not errors
        assert v('probe',v('len',msg))==f'OK:I{limit};'
        # Distinct operation owns the message and is also rooted by the connection.
        op=v('ws_send_begin',conn,msg)
        assert v('flag',v('collect_roots_quiescent',root,server))=='1'
        assert c.set_send_buffer(conn,4096)
        assert v('ws_send_poll',op)=='n'  # No peer reader yet; force a partial write.
        received=[]
        def reader():
            try:
                assert exact(sock,2)==b'\x81\x7f';size=struct.unpack('!Q',exact(sock,8))[0]
                received.append(exact(sock,size))
            except Exception as exc:errors.append(exc)
        t=threading.Thread(target=reader);t.start();assert v('probe',poll('ws_send_poll',op))=='OK:N;';t.join(12)
        assert not t.is_alive() and not errors and received==[body]
        # A continuation frame without an initial data fragment must be refused.
        sock.sendall(packet(0,b'x'));assert v('probe',poll('ws_recv_poll',conn,integer(-1))).startswith('ERR:ConnectionClosedError:')
        assert exact(sock,2)[0]==0x88
    v('ws_shutdown',server)


def test_actual_seh_closure_service_emits():
    from tools.python3_to_bend2.deployment import stage_seh, SEH_ENTRY
    from tools.python3_to_bend2.b01_b02_acceptance import census
    with stage_seh(ROOT) as (staged, manifest, check):
        c=Compiler((staged/SEH_ENTRY).read_text(encoding='utf-8-sig'),SEH_ENTRY,project_root=staged)
        code=c.compile(service_entry=True)
        assert all(x in code for x in ('ws_listen_extended','lock_poll','timer_configure','is_thread','def SOThread.start','b64decode_strict'))
        row=census(staged);assert row['functions']==35 and row['rejected']==0,row
        check()


def test_seh_collection_and_strict_base64(native_store):
    import base64,binascii
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    nil=v('none');s=c('text','stream');a=v('tuple',nil,s);b=v('tuple',v('none'),c('text','stream'));d=v('dict',a,s)
    assert v('get',d,b)==s
    assert v('dict_pop',d,b,nil)==s
    assert v('dict_pop',d,b,nil)==nil
    l=v('list',s,s);assert v('probe',v('eq',l,v('list_from',l)))=='OK:B1;'
    st=v('set_from',l);assert v('probe',v('len',st))=='OK:I1;'
    v('discard',st,s);assert v('probe',v('len',st))=='OK:I0;'
    assert v('probe',v('split',c('text','a/b/c'),c('text','/'),c('integer','1')))=='OK:L[S1:aS3:b/c]'
    for text in ('','YWJj','YQ==','YQ===','YWJjZA==','AAEC/w==','YW Jj','A===','====','YWJj=Z'):
        result=v('probe',v('b64decode_strict',c('text',text)))
        try:expected=base64.b64decode(text,validate=True)
        except binascii.Error:assert result.startswith('ERR:BinasciiError:'),(text,result)
        else:assert result==f'OK:Y{len(expected)}:{expected.hex()}',(text,result)


def test_native_logical_rlock_timer_context(native_store):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    root=v('frame');a=v('thread:one',root);b=v('thread:two',root);v('timer_configure',b,c('integer','10'))
    v('thread_begin',a);v('thread_begin',b)
    zero=c('integer','0');fa=v('frame',v('thread_arg',a,zero));fb=v('frame',v('thread_arg',b,zero));lock=v('rlock')
    s=c('text','shared');v('putg:shared',root,s);assert v('getg:shared',fa)==s and v('getg:shared',fb)==s
    for _ in range(2):assert v('probe',v('lock_poll',lock,fa))=='OK:N;'
    assert v('lock_poll',lock,fb)=='n'
    assert v('probe',v('task_lock_release',lock,fb)).startswith('ERR:RuntimeError:')
    v('task_lock_release',lock,fa);assert v('lock_poll',lock,fb)=='n'
    v('task_lock_release',lock,fa);assert v('probe',v('lock_poll',lock,fb))=='OK:N;'
    v('task_lock_release',lock,fb)
    assert v('timer_poll',b)=='n';v('timer_cancel',b);assert v('probe',v('timer_poll',b))=='OK:B0;'
    for t in (a,b):v('thread_done',t,v('none'))
    assert v('probe',v('collect_quiescent',root))=='OK:B1;'


def test_native_extended_websocket_heartbeat_and_close(native_store):
    import socket,base64,struct,time
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    def i(x):return c('integer',str(x))
    def f(x):return c('float_bits',struct.pack('>d',x).hex())
    nil=v('none');server=v('ws_listen_extended',c('text','127.0.0.1'),i(0),i(8192),nil,nil,i(4),i(2),f(.2),i(1))
    port=int(v('probe',v('index',v('ws_sockname',server),i(1)))[4:-1])
    def pkt(op,body):
        mask=b'ABCD';return bytes([0x80|op,128|len(body)])+mask+bytes(x^mask[k%4] for k,x in enumerate(body))
    def exact(sock,n):
        out=b''
        while len(out)<n:
            b=sock.recv(n-len(out));assert b;out+=b
        return out
    def frame(sock):
        h=exact(sock,2);return h[0]&15,exact(sock,h[1])
    def poll(cmd,*args):
        for _ in range(2000):
            r=v(cmd,*args)
            if r!='n':return r
            time.sleep(.001)
        pytest.fail('poll timed out: '+cmd)
    with socket.create_connection(('127.0.0.1',port),timeout=2) as sock:
        conn=poll('ws_accept_poll',server)
        key=base64.b64encode(bytes(range(16))).decode()
        sock.sendall(('GET /health HTTP/1.1\r\nHost: local\r\nConnection: Upgrade\r\nUpgrade: websocket\r\nSec-WebSocket-Version: 13\r\nSec-WebSocket-Key: '+key+'\r\n\r\n').encode())
        poll('ws_request_poll',conn);v('ws_upgrade',conn);assert sock.recv(4096).startswith(b'HTTP/1.1 101')
        assert v('probe',v('ws_pump_begin',conn))=='OK:B1;'
        sock.sendall(b''.join(pkt(1,bytes([97+j])) for j in range(5)))
        for _ in range(8):assert v('ws_pump_poll',conn)=='n'
        for j in range(4):assert v('probe',v('ws_recv_poll',conn,i(-1)))==f'OK:S1:{chr(97+j)}'
        assert v('ws_recv_poll',conn,i(-1))=='n'
        v('ws_pump_poll',conn);assert v('probe',v('ws_recv_poll',conn,i(-1)))=='OK:S1:e'
        time.sleep(.22);v('ws_pump_poll',conn);op,body=frame(sock);assert op==9
        sock.sendall(pkt(10,body)+pkt(9,b'hello'))
        for _ in range(6):v('ws_pump_poll',conn)
        assert frame(sock)==(10,b'hello')
        v('ws_close_begin',conn,i(1000),c('text','done'));v('ws_pump_poll',conn)
        assert frame(sock)==(8,b'\x03\xe8done');assert v('ws_close_poll',conn)=='n'
        sock.sendall(pkt(8,b'\x03\xe8done'));poll('ws_pump_poll',conn)
        assert v('probe',v('ws_close_poll',conn))=='OK:N;'
        v('ws_pump_done',conn);assert sock.recv(1)==b''
    v('ws_shutdown',server)


def test_entry_listener_rooted_gc_source_boundary():
    from tools.python3_to_bend2.deployment import stage_seh, SEH_ENTRY
    with stage_seh(ROOT) as (staged,manifest,check):
        source=(staged/SEH_ENTRY).read_text(encoding='utf-8-sig')
        code=Compiler(source,SEH_ENTRY,project_root=staged).compile(service_entry=True)
        # Only the direct unbound entry path is eligible; the bound method's
        # suspended caller frame has not yet been registered.
        calls=[line for line in code.splitlines() if 'SOWs.accept_rooted_loop(' in line and not line.startswith('@unsafe') and 'server,root' not in line]
        assert len(calls)==1 and calls[0].strip().endswith(',frame)'),calls
        assert any('SOWs.accept_loop(r' in line for line in code.splitlines())
        check()


def test_rooted_accept_reclaims_only_quiescent_listener(native_store):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    def i(x):return c('integer',str(x))
    root=c('frame');local=v('frame',root);retained=c('text','live-local')
    v('put:retained',local,retained)
    capture=v('frame',root);callback=v('callback:handler',capture)
    v('put:value',capture,c('text','live-capture'))
    server=v('ws_listen',c('text','127.0.0.1'),i(0),i(8192),callback,c('none'))
    thread=v('thread:worker',root);v('thread_begin',thread)
    garbage=c('text','must survive until active task retires')
    for _ in range(8300):c('none')
    assert v('ws_accept_rooted_poll',server,local)=='n'
    assert v('probe',garbage).startswith('OK:S')
    v('thread_done',thread,c('none'))
    assert v('ws_accept_rooted_poll',server,local)=='n'
    with pytest.raises(AssertionError):v('probe',garbage)
    # Total allocations exceed the arena slot cap without losing frame or
    # callback roots; the collector is actually invoked, not merely emitted.
    for _ in range(9):
        for _ in range(8300):c('none')
        assert v('ws_accept_rooted_poll',server,local)=='n'
    assert v('get:retained',local)==retained
    assert v('probe',v('get:value',v('callback_frame',callback)))=='OK:S12:live-capture'
    v('ws_shutdown',server)


def test_unbound_peer_against_actual_python_reference(tmp_path):
    pytest.importorskip('cryptography');pytest.importorskip('websockets.sync.server')
    import os,sys
    from tools.python3_to_bend2.deployment import stage_seh
    from tools.python3_to_bend2.b01_b02_acceptance import UNBOUND_PEER
    peer=tmp_path/'peer.py';peer.write_text(UNBOUND_PEER,encoding='utf-8')
    with stage_seh(ROOT) as (staged,manifest,check):
        r=subprocess.run([sys.executable,str(peer),'2',sys.executable,'-m','main_computer.seh.relay'],cwd=staged,env={**os.environ,'PYTHONPATH':str(staged)},capture_output=True,text=True,timeout=30)
        assert r.returncode==0,r.stderr
        assert json.loads(r.stdout)=={'health':True,'readiness':True,'unbound_refusals':True,'close_handshake':True,'continuity':True,'endurance_requests':2}
        check()


def test_actual_max_frame_encoding_json_roundtrip(native_store):
    """The application pipeline, not simply a large WebSocket echo."""
    import base64, hashlib
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    payload=bytes(range(256))*4096
    raw=c('bytes',payload.hex())
    encoded=v('b64encode',raw)
    ascii_value=v('decode',encoded)
    assert ascii_value.startswith('v'),ascii_value
    assert v('probe',v('len',ascii_value))=='OK:I1398104;'
    data=c('dict');key=c('text','data');v('itemset',data,key,ascii_value)
    wire=v('jsondumps',data,c('integer','0'),c('true'),c('true'))
    parsed=v('jsonloads',wire)
    returned=v('b64decode_strict',v('index',parsed,key))
    assert v('probe',v('eq',returned,raw))=='OK:B1;'
    probe=v('probe',returned)
    assert probe.startswith('OK:Y1048576:')
    assert hashlib.sha256(bytes.fromhex(probe.split(':',2)[2])).digest()==hashlib.sha256(payload).digest()


def test_registered_continuation_roots_and_active_rendezvous(native_store):
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    root=c('frame');assert v('gc_enable',root)=='1'
    frame=v('frame',root);value=c('text','caller value survives nested wait')
    scope=v('gc_pin',frame,value)
    thread=v('thread:worker',root);v('thread_begin',thread)
    waiting=c('text','suspended task temporary')
    garbage=c('text','unreachable')
    for _ in range(8300):c('none')
    main=v('gc_park',frame)
    assert v('gc_resume',main)=='n'  # active worker has not parked
    assert v('probe',garbage)=='OK:S11:unreachable'
    worker=v('gc_park',thread,waiting)
    with pytest.raises(AssertionError):v('probe',garbage)
    assert v('probe',value)=='OK:S33:caller value survives nested wait'
    assert v('probe',waiting)=='OK:S24:suspended task temporary'
    assert v('gc_resume',worker)=='1'
    assert v('gc_resume',main)=='1'
    # Keep the thread and caller scope alive through more allocations than
    # the entire arena can hold. Neither scope nor object IDs are recycled.
    for _ in range(9):
        for _ in range(8500):c('none')
        main=v('gc_park',frame);worker=v('gc_park',thread,waiting)
        assert v('gc_resume',worker)=='1' and v('gc_resume',main)=='1'
        assert v('probe',waiting)=='OK:S24:suspended task temporary'
    v('thread_done',thread,c('none'));assert v('gc_unpin',scope)=='1'
    for _ in range(8500):c('none')
    main=v('gc_park',root);assert v('gc_resume',main)=='1'
    with pytest.raises(AssertionError):v('probe',value)
    with pytest.raises(AssertionError):v('gc_resume',main)


def test_seh_continuation_safepoints_emitted():
    from tools.python3_to_bend2.deployment import stage_seh,SEH_ENTRY
    with stage_seh(ROOT) as (staged,manifest,check):
        code=Compiler((staged/SEH_ENTRY).read_text(encoding='utf-8-sig'),SEH_ENTRY,project_root=staged).compile(service_entry=True)
        # The only explicit scheduler yield in the admitted service now
        # belongs to the rendezvous wait, not an unrooted continuation.
        assert code.count('Chan.try_recv(')==1
        assert code.count('"gc_enable"')==1
        assert code.count('"gc_park"')==4  # three I/O sites plus computational checkpoint
        assert 'SOAsync.poll_decide(pending: Bool,cmd: String,+payload: String' in code
        assert 'SOWs.poll_decide(pending: Bool,cmd: String,+payload: String' in code
        assert 'SOQueue.decide(pending: Bool,+q: String,+deadline: String' in code
        assert code.count('"gc_pin"')==code.count('"gc_unpin"')>0
        assert 'Service.gc_flow_ref(prior' in code
        assert 'Service.raw("gc_resume",ticket)' in code
        check()


@pytest.mark.parametrize('name,root_expr,params', [
    ('SOJoin.decide','target',('target',)),
    ('SOQueue.decide','q ++ "," ++ deadline',('q','deadline')),
    ('SOWs.poll_decide','payload',('payload',)),
    ('SOAsync.poll_decide','payload',('payload',)),
    ('SOFdb.wait_choose','future',('future',)),
])
def test_gc_poll_roots_explicitly_duplicable(name,root_expr,params):
    from tools.python3_to_bend2.service_continuation_gc import instrument
    args=', '.join(v+': String' for v in params)
    source=f"""@unsafe def {name}(pending: Bool,{args},+pause: Chan(Unit),result: String) -> IO(String):
  match pending:
    case True{{}}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        retry({', '.join(params)},pause)
    case False{{}}:
      IO.pure(String,result)

def main() -> IO(Unit):
  do IO<Unit>:
    +frame : String <- Service.raw("frame","")
    IO.pure(Unit,Unit{{}})
"""
    code=instrument(source)
    header=code.splitlines()[0]
    for v in params:
        assert '+'+v+': String' in header
        assert '++'+v+': String' not in header
    assert 'Service.raw("gc_park",'+root_expr+')' in code
    assert f'retry({", ".join(params)},pause)' in code
    assert 'Chan.try_recv(' not in code.split('def main()')[0]



def test_service_queue_capacity_and_active_reclamation(native_store):
    """Full SEH writer population + diagnostics and retired-writer churn.

    Trigger the real rendezvous via queue pressure, not artificial object
    or byte pressure; keep live queued payloads rooted through each cycle.
    """
    c=native_store
    def v(cmd,*args):return c(cmd,','.join(args))
    root=c('frame'); assert v('gc_enable',root)=='1'
    diagnostic=v('deque',c('integer','2048'));v('put:diagnostic',root,diagnostic)
    marker=c('text','diagnostic');v('append',diagnostic,marker)
    worker=v('thread:worker',root);v('thread_begin',worker)
    for cycle in range(6):
        live=c('list');v('put:live',root,live)
        queues=[]
        for i in range(64):
            q=v('queue',c('integer','64')); queues.append(q);v('append',live,q)
            v('put_nowait',q,c('integer',str(cycle*64+i)))
        # Queue pressure alone requests collection at 128 allocated queues.
        for _ in range(64):garbage=v('queue',c('integer','64'))
        main=v('gc_park',root)
        assert v('gc_resume',main)=='n'
        other=v('gc_park',worker)
        assert v('gc_resume',other)=='1' and v('gc_resume',main)=='1'
        with pytest.raises(AssertionError):v('probe',garbage)
        for i,q in enumerate(queues):
            assert v('probe',v('get_nowait',q))==f'OK:I{cycle*64+i};'
        v('put:live',root,c('none'))
    assert v('probe',v('popleft',diagnostic))=='OK:S10:diagnostic'
    v('thread_done',worker,c('none'))


def test_service_queue_hard_bound_and_legacy_isolation(native_store):
    c=native_store;root=c('frame');cap=c('integer','1')
    for _ in range(256):c('queue',cap)
    with pytest.raises(AssertionError):c('queue',cap)
    assert c('probe',c('collect_quiescent',root))=='OK:B1;'
    cap=c('integer','1')
    for _ in range(256):c('queue',cap)
    with pytest.raises(AssertionError):c('queue',cap)
    assert '#define PY3_QUEUE_SLOTS 64u' in (ROOT/'tools/python3_to_bend2/native_queue_bridge.h').read_text()
