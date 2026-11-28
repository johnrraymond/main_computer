"""Host tests for experimental generator and oracle, not native Bend proof."""
import base64
import ctypes
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import pytest

from tools.python3_to_bend2.bakeoff_lowering import BASELINE_SHA,block,effect_files,lower_variant
from tools.python3_to_bend2.bakeoff_micro import VARIANTS,SIZES,expected,micro_program,verify_micro
from tools.python3_to_bend2.production_lowering import lower_production
from tools.python3_to_bend2.seh_bakeoff_docker import (POLICIES,SCHEDULERS,C_KERNELS,select_policy,assess,summarize,WORKLOADS,run_bakeoff)
ROOT=Path(__file__).resolve().parents[1]
DIR=ROOT/'tools/python3_to_bend2'

@pytest.fixture(scope='module')
def baseline():
    src=[(ROOT/p).read_text(encoding='utf-8') for p in ('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py')]
    code=lower_production(*src,port=8080)
    assert hashlib.sha256(code.encode()).hexdigest()==BASELINE_SHA
    return code

@pytest.mark.parametrize('policy',POLICIES)
@pytest.mark.parametrize('receive,b64',[(False,False),(True,False),(False,True),(True,True)])
def test_generated_variants_preserve_scope(baseline,policy,receive,b64):
    code=lower_variant(baseline,policy,receive,b64)
    assert code.count('def main(')==1 and '1048576n' in code and 'SLH_IDENTITY_REJECTED' in code
    assert 'STREAM_BACKPRESSURE' in code and 'SLH_DISCONNECTED' in code
    if policy=='poll_10' and not receive and not b64:assert code==baseline
    if receive:assert '<- BakeBytes.read_masked(' in block(code,'BakeRead.start')
    if b64:
        assert '<- BakeBytes.encode(bytes)' in block(code,'RelayClient.binary')
        assert 'LabB64.decode(text)' in block(code,'BakeDecode.dispatch')
    if policy=='event_ready':
        assert '<- BakeWake.wait_one(' in block(code,'RelayTunnel.poll')
        assert '<- BakeWake.wait_two(' in block(code,'RelayClient.deadline')
        assert not re.search(r'Chan\.(?:try_send|send|close)\((?:String|RelayMessage),',code)
        assert code.count('BakeWake.close(String,outbox)')==2
        assert code.count('BakeWake.close(RelayMessage,inbox)')==2
    assert 'TCP.listen("0.0.0.0",8080)' in code


def test_source_drift_refused(baseline):
    with pytest.raises(Exception):lower_variant(baseline.replace('Chan.close(String,outbox)','changed()'),'event_ready')
    with pytest.raises(Exception):lower_variant(baseline.replace('TCP.try_recv_bytes(s,1,10)','changed()'),'poll_1')

@pytest.mark.parametrize('variant',VARIANTS)
def test_generated_micro_and_independent_oracle(baseline,variant):
    code=micro_program(baseline,variant)
    assert code.count('def main(')==1 and 'BakeMicro.measure(prepared,n,depth)' in code
    assert 'def BakeArray.pack(' in code if variant=='packed_array' else 'def BakeArray.pack(' not in code
    lines=''.join(f'{n}:17\n{expected(variant,n)}\n' for n in SIZES)
    assert len(verify_micro(variant,lines))==4
    with pytest.raises(ValueError):verify_micro(variant,lines.replace(':17\n',':-1\n',1))
    with pytest.raises(ValueError):verify_micro(variant,lines[:-2])

@pytest.fixture(scope='module')
def native_micro(tmp_path_factory):
    if not sys.platform.startswith('linux') or not shutil.which('cc'):pytest.skip('Linux native prototype compiler unavailable')
    folder=tmp_path_factory.mktemp('native');exe=folder/'native'
    r=subprocess.run(['cc','-std=c11','-O3','-Wall','-Wextra','-Werror',str(DIR/'bakeoff_native_micro.c'),'-o',str(exe),'-lcrypto','-ljson-c','-lpthread'],capture_output=True,text=True)
    if r.returncode and ('No such file or directory' in r.stderr or 'cannot find -l' in r.stderr):pytest.skip('native development libraries unavailable')
    assert r.returncode==0,r.stderr
    return exe

@pytest.mark.parametrize('mode',C_KERNELS)
def test_native_kernel_full_oracle(native_micro,mode):
    data=subprocess.check_output([str(native_micro),mode],text=True,timeout=20)
    assert all(r['verified'] for r in verify_micro(C_KERNELS[mode],data))

@pytest.mark.parametrize('mode',SCHEDULERS)
def test_native_wakeup_prototypes(native_micro,mode):
    r=json.loads(subprocess.check_output([str(native_micro),mode],text=True,timeout=10))
    assert r['verified_events']==200 and r['median_wake_usec']>=0


def test_native_canonical_base64_boundaries(tmp_path):
    if not shutil.which('cc') or not sys.platform.startswith('linux'):pytest.skip('native C compiler unavailable')
    c=tmp_path/'test.c';lib=tmp_path/'test.so'
    c.write_text('#include "bakeoff_primitives.h"\nsize_t enc(const unsigned char*p,size_t n,char*out){return bk_encode(p,n,out);}\nint dec(const char*p,size_t n,unsigned char*out,size_t*len){return bk_decode(p,n,out,len);}\n')
    subprocess.run(['cc','-shared','-fPIC','-O2','-I',str(DIR),str(c),'-o',str(lib)],check=True)
    dll=ctypes.CDLL(str(lib));dll.enc.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.c_void_p];dll.enc.restype=ctypes.c_size_t
    dll.dec.argtypes=[ctypes.c_char_p,ctypes.c_size_t,ctypes.c_void_p,ctypes.POINTER(ctypes.c_size_t)];dll.dec.restype=ctypes.c_int
    for n in [0,1,2,3,4,125,126,127,255,256,4095,65535,65536,1048576]:
        raw=bytes((i*73+19)%256 for i in range(n));want=base64.b64encode(raw);out=ctypes.create_string_buffer(len(want)+1)
        assert dll.enc(raw,n,out)==len(want) and out.raw[:len(want)]==want
        decoded=ctypes.create_string_buffer(n+3);size=ctypes.c_size_t()
        assert dll.dec(want,len(want),decoded,ctypes.byref(size))==1 and size.value==n and decoded.raw[:n]==raw
    for value in [b'A',b'!!!!',b'AAAA=',b'Zg==AAAA',b'Zg=!',b'Zh==',b'Zm9=',b'\x00AAA',b'Zg=\n']:
        out=ctypes.create_string_buffer(len(value)+4);size=ctypes.c_size_t()
        assert dll.dec(value,len(value),out,ctypes.byref(size))==0


def test_ranking_never_promotes_incomplete_or_busy_spin():
    def row(lat,cpu):
        return {'eligible':True,'idle_cpu_cores':cpu,'workloads':{n:{'median_roundtrip_ms':lat,'p95_roundtrip_ms':lat,'aggregate_payload_bytes_per_second':100,'peak_bytes':100} for n,*_ in WORKLOADS}}
    summary={'python':row(2,.02),'poll_10':row(10,.06),'poll_1':row(2,.09),'poll_0':row(.5,1),'event_ready':row(1,.02),'adaptive':{'eligible':False}}
    assert select_policy(summary)==('event_ready','IDLE_TARGET_MET')
    assert assess(summary,'event_ready')['event_ready']['all_targets_met']
    assert 'poll_0' not in assess(summary,'event_ready')
    summary['event_ready']['eligible']=False
    assert select_policy(summary)==('poll_1','EXPLORATORY_ONLY_IDLE_TARGET_NOT_MET')


def test_bakeoff_orchestration_is_correctness_gated(tmp_path,monkeypatch):
    import tools.python3_to_bend2.seh_bakeoff_docker as mod
    from types import SimpleNamespace
    calls=[]
    fake=SimpleNamespace(token='test',call=lambda *a,**k:SimpleNamespace(stdout='base:test\n'))
    monkeypatch.setattr(mod,'run_native_prototypes',lambda d,w,b,r,n:r['prototype_cases'].extend({'status':'VERIFIED'} for _ in range(len(SCHEDULERS)+len(C_KERNELS))))
    monkeypatch.setattr(mod,'run_micros',lambda d,w,b,c,r,n:r['primitive_cases'].extend({'status':'VERIFIED'} for _ in VARIANTS))
    def build(d,w,b,c,name,policy,receive,b64,r):
        calls.append((name,policy,receive,b64));return name
    def reg(d,ref,image,name,source,r,oracle):
        ok=name!='native_base64';r['service_regressions'].append({'variant':name,'status':'VERIFIED' if ok else 'FAIL'});return {'x':True} if ok else None
    def matrix(d,ref,images,source,r,repeats):
        for name in images:
            assert name!='native_base64'
            for rep in range(repeats):
                r['service_idle'].append({'variant':name,'status':'MEASURED','average_cpu_cores':.01})
                for label,*_ in WORKLOADS:r['service_cases'].append({'variant':name,'workload':label,'status':'MEASURED','result':{'median_roundtrip_ms':1 if name=='event_ready' else 2,'p95_roundtrip_ms':3,'aggregate_payload_bytes_per_second':100},'resource_after':{'memory_peak_bytes':100}})
    monkeypatch.setattr(mod,'build_service',build);monkeypatch.setattr(mod,'run_regression',reg);monkeypatch.setattr(mod,'run_matrix',matrix)
    report={'bend_version':'bend 2.0.40','service_gate':'BLOCKED_NOT_LINKED'}
    run_bakeoff(fake,ROOT,tmp_path,'native',report,repeats=1)
    assert report['selected_experimental_policy']=='event_ready'
    assert ('native_combined','event_ready',True,True) in calls
    assert report['bakeoff_gate']=='EXPERIMENTS_INCOMPLETE' and report['production_promotion'] is False
    assert report['service_gate']=='BLOCKED_NOT_LINKED'


def test_native_readiness_bridge_posix_paths(tmp_path):
    """Exercise actual effect C with a minimal ABI shim, not a Bend runtime proof."""
    if not sys.platform.startswith('linux') or not shutil.which('cc'):
        pytest.skip('Linux native compiler unavailable')
    effect=(DIR/'bakeoff_effects.c').read_text()
    effect=re.sub(r'CID\(([\w.]+)\)',lambda m:'CID_'+m[1].replace('.','_'),effect)
    shim=r'''
#include <assert.h>
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdint.h>
#include <stdlib.h>
#include <sys/socket.h>
#include <unistd.h>
typedef uint64_t Term; typedef uint64_t u64; typedef uint32_t u32;
typedef struct {Term *mem;} Env;
typedef struct IoWork IoWork;
struct IoWork {intptr_t hand; u64 made,size,time; char *data; int word; Term (*pack)(Env,IoWork*);};
#define CID_BakeWake_wait_one 1
#define CID_BakeWake_wait_two 2
#define CID_BakeWake_notify 3
#define CID_Unit 4
#define io_eff(id,fn) ((void)(fn))
#define io_mem(p) (p)
static u64 clock_ns=1000; static int drops; static Term last_fd;
static u64 io_tick(void){return clock_ns;}
static u64 io_until(u32 ms){return clock_ns+ms*1000000ull;}
static u64 term_peek(Term *m,Term t){(void)m;return t;}
static void term_drop(Env e,Term t){(void)e;(void)t;drops++;}
static Term term_pak(int id,int unused){(void)unused;return id;}
static Term io_hand(int fd){return fd;}
static int io_hand_v(Term t){return t;}
static Term io_tup(Env e,Term a,Term b){(void)e;last_fd=a;return b;}
static Term io_wait_on(IoWork *w,int fd,int mode,u64 deadline,Term (*cb)(Env,IoWork*)){(void)mode;(void)deadline;w->word=fd;w->pack=cb;return 99;}
'''
    main=r'''
int main(void){
    Term mem[12]={0}; Env e={mem}; IoWork w={0}; int s[2];
    assert(socketpair(AF_UNIX,SOCK_STREAM,0,s)==0);
    Term args[]={s[0],0,6,20}; Term notice[]={6};
    assert(bk_wake_two(e,args,&w)==99); assert(bk_waiters);
    int ep=bk_waiters->ep, sig=bk_waiters->signal;
    mem[7]=1; assert(bk_wake_notify(e,notice,&w)==CID_Unit);
    struct pollfd p={ep,POLLIN,0}; assert(poll(&p,1,100)==1);
    assert(w.pack(e,&w)==2); assert(!bk_waiters&&!w.data&&drops==3&&last_fd==(Term)s[0]);
    assert(fcntl(ep,F_GETFD)==-1&&errno==EBADF); assert(fcntl(sig,F_GETFD)==-1&&errno==EBADF);
    assert(fcntl(s[0],F_GETFD)>=0);
    /* A mutation before parking must also wake without allocating descriptors. */
    assert(bk_wake_two(e,args,&w)==2); assert(!bk_waiters&&drops==5);
    mem[7]=0; assert(bk_wake_two(e,args,&w)==99);
    assert(write(s[1],"x",1)==1); p=(struct pollfd){w.word,POLLIN,0}; assert(poll(&p,1,100)==1);
    assert(w.pack(e,&w)==1); char c; assert(read(s[0],&c,1)==1&&c=='x');
    assert(bk_wake_two(e,args,&w)==99); clock_ns+=21000000ull;
    assert(w.pack(e,&w)==0); assert(!bk_waiters&&drops==9);
    /* Queue close is readiness, even with no pending items. */
    mem[9]=1; assert(bk_wake_two(e,args,&w)==2); assert(!bk_waiters&&drops==11);
    close(s[0]);close(s[1]);return 0;
}
'''
    source=tmp_path/'wake.c';exe=tmp_path/'wake'
    source.write_text(shim+effect+main)
    subprocess.run(['cc','-std=c11','-O2',str(source),'-o',str(exe)],check=True,capture_output=True,text=True)
    subprocess.run([str(exe)],check=True,timeout=5)


def assert_effect_manifest(code, tmp_path):
    """Bend resolves CID names before the C preprocessor; absent names fail."""
    effect_files(tmp_path,code)
    c=(tmp_path/'bakeoff_effects.c').read_text()
    names=set(re.findall(r'CID\((Bake[\w.]+)\)',c))
    declared=set(re.findall(r'(?m)^def (Bake(?:Clock|Bytes|Wake)\.[\w]+)\([^\n]*\n  import "\./bakeoff_effects\.c"',code))
    assert names==declared
    assert '/* BAKEOFF_PRIMITIVES */' not in c
    return names


@pytest.mark.parametrize('variant',VARIANTS)
def test_micro_effect_manifest(baseline,variant,tmp_path):
    names=assert_effect_manifest(micro_program(baseline,variant),tmp_path)
    assert 'BakeClock.end_list' in names
    assert not any(n.startswith('BakeWake.') for n in names)


@pytest.mark.parametrize('policy',POLICIES)
@pytest.mark.parametrize('receive,b64',[(False,False),(True,False),(False,True),(True,True)])
def test_service_effect_manifest(baseline,policy,receive,b64,tmp_path):
    names=assert_effect_manifest(lower_variant(baseline,policy,receive,b64),tmp_path)
    assert not any(n.startswith('BakeClock.end_') for n in names)
    assert ('BakeWake.wait_one' in names)==(policy=='event_ready')
    assert ('BakeBytes.read_masked' in names)==(receive or b64)


def test_effect_manifest_refuses_partial_or_unknown_registration(tmp_path):
    with pytest.raises(ValueError,match='partial shared'):
        effect_files(tmp_path,'def BakeWake.wait_one(s: Socket) -> IO(Unit):\n  import "./bakeoff_effects.c"\n')
    with pytest.raises(ValueError,match='declaration/registration mismatch'):
        effect_files(tmp_path,'def BakeBytes.unknown() -> IO(Unit):\n  import "./bakeoff_effects.c"\n')
