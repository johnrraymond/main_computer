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
    'def f():\n    return lambda x:x\n',
    'import json\ndef f():\n    return json.dumps({},indent=0)\n',
])
def test_unsupported_domain_refused(source):
    with pytest.raises(TranslationError):translate_module(source,'x.py',cases=[('f',[])])


@pytest.fixture
def native_store(tmp_path):
    cc=shutil.which('cc')
    if not cc or __import__('os').name!='posix':pytest.skip('POSIX C compiler required')
    h=ROOT/'tools/python3_to_bend2';src=tmp_path/'probe.c';so=tmp_path/'probe.so'
    src.write_text('#include <sys/socket.h>\n'+'\n'.join('#include "'+str(h/n)+'"' for n in ('bakeoff_primitives.h','native_scalar_runtime.h','service_objects.h'))+'\n#ifndef SO_ERROR\n#error socket macro must survive native runtime inclusion\n#endif\nint probe(const char *c,const char *p,char **o,size_t *n){return py3_service_objects(c,strlen(c),p,strlen(p),o,n);}\nvoid release_result(void *p){free(p);}\n')
    subprocess.run([cc,'-std=gnu11','-shared','-fPIC','-O2','-pthread',str(src),'-ldl','-o',str(so)],check=True,capture_output=True)
    lib=ctypes.CDLL(str(so));lib.probe.argtypes=[ctypes.c_char_p,ctypes.c_char_p,ctypes.POINTER(ctypes.c_void_p),ctypes.POINTER(ctypes.c_size_t)];lib.release_result.argtypes=[ctypes.c_void_p]
    def call(cmd,payload=''):
        out=ctypes.c_void_p();n=ctypes.c_size_t();assert lib.probe(cmd.encode(),payload.encode(),ctypes.byref(out),ctypes.byref(n)),(cmd,payload)
        try:return ctypes.string_at(out,n.value).decode()
        finally:lib.release_result(out)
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
    with pytest.raises(AssertionError):c('integer','1'*129)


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
