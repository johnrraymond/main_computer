"""Build the lifetime-safe native SEH candidate, with source-bound regressions.

The historical generator stays frozen for reproducibility. This is the new
candidate build path, not a proof or promotion of the old image.
"""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import time
import uuid
from .production_policy import compile_candidate, check_context
from .production_build import write_json
from .proof_system import ProofError
from .bakeoff_lowering import block

ROOT=Path(__file__).resolve().parents[2]
SERVICE_SHA='2cec855866b5dcf564c90199189517337d97bfa1c130336aa3a68c74cf160be0'
EFFECT_SHA='059c87f4eadefb193ce53bb17286cb61849e4840c1df8e8306b3e42b8a04948d'
LEDGER_SHA='32cfaf8cefe444209e183b83c5cdd2678dd179e5cdd5ad241f7b24566c2eb799'
HELPER=Path(__file__).with_name('ledger_lifetime.c')
OPS=('reserve','auth','charge','uncharge','release')

def sha(value):return hashlib.sha256(value if isinstance(value,bytes) else value.encode()).hexdigest()
def require(condition,message):
    if not condition:raise ProofError(message)
def once(text,old,new):
    require(text.count(old)==1,'repair anchor missing or ambiguous: '+old)
    return text.replace(old,new,1)

LOCK=r'''
#include <stdatomic.h>
static atomic_flag parity_ledger_lock=ATOMIC_FLAG_INIT;
static uint64_t parity_lifetime_sequence;
static void parity_lock(void){while(atomic_flag_test_and_set_explicit(&parity_ledger_lock,memory_order_acquire)){} }
static void parity_unlock(void){atomic_flag_clear_explicit(&parity_ledger_lock,memory_order_release);}
'''
WRAPPERS=r'''
/* Only these entry points are exposed to the IO effects. All ledger reads and
 * writes, including allocation, execute in the same short critical section.
 * No scheduler, socket, allocator or channel operation runs under this lock. */
static size_t parity_reserve(const char *nonce,size_t n,unsigned admin,char out[81]){
    parity_lock();
    size_t len=parity_next_id(&parity_lifetime_sequence,nonce,n,out);
    if(len&&!parity_reserve_locked(out,len,admin))len=0;
    parity_unlock();return len;
}
static void parity_auth(const char *id,size_t n){parity_lock();parity_auth_locked(id,n);parity_unlock();}
static unsigned parity_charge(const char *id,size_t n,uint64_t bytes){parity_lock();unsigned ok=parity_charge_locked(id,n,bytes);parity_unlock();return ok;}
static void parity_uncharge(const char *id,size_t n,uint64_t bytes){parity_lock();parity_uncharge_locked(id,n,bytes);parity_unlock();}
static void parity_release(const char *id,size_t n){parity_lock();parity_release_locked(id,n);parity_unlock();}
'''
OLD_FFI='static Term parity_reserve_run(Env e,Term *f,IoWork *w){u64 n=0;char *p=io_cstr(e,f[0],&n);unsigned ok=parity_reserve(p,n,(u32)f[1]);free(p);return (Term)ok;}'
NEW_FFI='static Term parity_reserve_run(Env e,Term *f,IoWork *w){u64 n=0;char *p=io_cstr(e,f[0],&n);char id[81]={0};size_t len=parity_reserve(p,n,(u32)f[1],id);free(p);return len?io_str(e,id,len):io_str(e,"",0);}'
OLD_ADMISSION='''def ParityAdmission.reserve(items: List<&2,RelayStream>,+id: String,+admin: Bool,s: Socket,outbox: Chan(String),registry: Chan(List<&2,RelayStream>)) -> IO(Unit):
  do IO<Unit>:
    reserved : U32 <- ParityNative.reserve(id,ParityAdmission.flag(admin))
    ParityAdmission.capacity(U32.is_eq(reserved,1),items,id,admin,s,outbox,registry)'''
NEW_ADMISSION='''def ParityAdmission.reserve(items: List<&2,RelayStream>,nonce: String,+admin: Bool,s: Socket,outbox: Chan(String),registry: Chan(List<&2,RelayStream>)) -> IO(Unit):
  do IO<Unit>:
    +id : String <- ParityNative.reserve(nonce,ParityAdmission.flag(admin))
    ParityAdmission.capacity(Bool.not(String.eq(id,"")),items,id,admin,s,outbox,registry)'''

def repair_sources(service,effect):
    require(sha(service)==SERVICE_SHA and sha(effect)==EFFECT_SHA,'unreviewed historical candidate; repair refused')
    start=effect.index('struct parity_slot {');end=effect.index('static Term parity_port_run')
    core=effect[start:end];require(sha(core)==LEDGER_SHA,'historical ledger differs')
    # Preserve every original core function body; rename mutation entry points
    # only. The old reserve function is private and cannot accept external IDs.
    locked=core
    for op in OPS:locked=once(locked,'parity_'+op+'(', 'parity_'+op+'_locked(')
    inverse=locked
    for op in OPS:inverse=once(inverse,'parity_'+op+'_locked(', 'parity_'+op+'(')
    require(inverse==core,'core body drift')
    helper=HELPER.read_text(encoding='utf-8')
    native=once(effect[:start], 'Called only on the Bend IO loop.', 'All access is serialized by the C11 ledger lock.')+locked+LOCK+helper+'\n'+WRAPPERS+effect[end:]
    native=once(native,OLD_FFI,NEW_FFI)
    service=once(service,'def ParityNative.reserve(id: String,admin: U32) -> IO(U32):','def ParityNative.reserve(nonce: String,admin: U32) -> IO(String):')
    service=once(service,OLD_ADMISSION,NEW_ADMISSION)
    # Original nonce is never published; admission/registry and queue paths
    # receive exclusively the minted lifetime ID, or fail closed on empty.
    require(service.count('ParityNative.reserve(')==2,'unexpected reserve call site')
    require('RelayStream{id,admin,inbox,stop} <> items' in block(service,'ParityAdmission.capacity'),'registry path drift')
    require('RelayFrame.open(id,RelayClient.purpose(admin))' in block(service,'ParityAdmission.capacity'),'wire path drift')
    return service,native,{'historical_core_sha256':sha(core),'renamed_core_sha256':sha(locked),
                           'allocator_sha256':sha(helper),'scope':'PROCESS_LIFETIME_NONREUSE_WITH_C11_LEDGER_LOCK',
                           'core_mapping':'EXACT_BODY_TEXT_MODULO_PRIVATE_FUNCTION_RENAMES'}

def compile_repaired(root,directory):
    directory=Path(directory);old=compile_candidate(root,directory)
    check_context(directory,old)
    service,effect,meta=repair_sources((directory/'service.bend').read_text(encoding='utf-8'),(directory/'parity_effects.c').read_text(encoding='utf-8'))
    (directory/'service.bend').write_bytes(service.encode());(directory/'parity_effects.c').write_bytes(effect.encode())
    record={**old,'schema':'py3-bend2.seh.lifetime-repair.v1','scope':'LIFETIME_SAFE_NATIVE_CANDIDATE_NOT_CERTIFIED',
            'lifetime_repair':meta,'historical_files':old['files'],
            'sites':[{**site,'native_function':site['native_function']+'_locked'} if site.get('backend')=='C' else site for site in old['sites']],
            'files':{p.name:sha(p.read_bytes()) for p in sorted(directory.iterdir()) if p.name!='policy_manifest.json'},
            'whole_service_proof':'NOT_ESTABLISHED','production_promotion':False}
    write_json(directory/'policy_manifest.json',record);check_context(directory,record)
    return record

def ledger_unit(effect):
    # Compile the exact ledger segment of the generated C file, including the
    # allocator and actual public locked entry points, not a separate model.
    return effect[:effect.index('static Term parity_port_run')]

WITNESS=r'''
#include <assert.h>
#include <pthread.h>
#include <stdio.h>
static const char nonce[]="abcdefghijklmnopqrstuvwx";
static char ids[8][32][81];
static void *worker(void *arg){
    unsigned t=*(unsigned*)arg;
    for(unsigned i=0;i<32;i++){
        char *id=ids[t][i];
        assert(parity_reserve(nonce,24,0,id)==41);
        assert(parity_charge(id,41,11)==1);
        parity_auth(id,41);parity_uncharge(id,41,7);parity_release(id,41);
    }
    return NULL;
}
int main(void){
    char old[81],fresh[81],bad[81];
    assert(!parity_reserve(nonce,23,0,bad));
    assert(!parity_reserve("!bcdefghijklmnopqrstuvwx",24,0,bad));
    assert(parity_lifetime_sequence==0);
    assert(parity_reserve(nonce,24,0,old)==41);
    parity_release(old,41);
    assert(parity_reserve(nonce,24,0,fresh)==41&&strcmp(old,fresh));
    assert(parity_charge(fresh,41,11));
    parity_uncharge(old,41,7);parity_auth(old,41);parity_release(old,41);
    assert(!parity_charge(old,41,1));
    int i=parity_find(fresh,41);assert(i>=0&&parity_slots[i].bytes==11&&parity_slots[i].pending==1&&parity_total_bytes==11);
    parity_release(fresh,41);assert(parity_total_bytes==0);
    pthread_t threads[8];unsigned ts[8];
    for(unsigned t=0;t<8;t++){ts[t]=t;assert(!pthread_create(&threads[t],NULL,worker,&ts[t]));}
    for(unsigned t=0;t<8;t++)assert(!pthread_join(threads[t],NULL));
    for(unsigned a=0;a<256;a++)for(unsigned b=0;b<a;b++)assert(strcmp(ids[a/32][a%32],ids[b/32][b%32]));
    assert(parity_total_bytes==0);for(unsigned k=0;k<PARITY_MAX_CLIENTS;k++)assert(!parity_slots[k].len);
    /* Same full production limits and refusal/reclamation paths. */
    char full[PARITY_MAX_CLIENTS][81];
    for(unsigned k=0;k<PARITY_MAX_PENDING;k++)assert(parity_reserve(nonce,24,0,full[k])==41);
    assert(!parity_reserve(nonce,24,0,bad));
    for(unsigned k=0;k<PARITY_MAX_PENDING;k++)parity_auth(full[k],41);
    for(unsigned k=PARITY_MAX_PENDING;k<PARITY_MAX_CLIENTS;k++){
        assert(parity_reserve(nonce,24,0,full[k])==41);parity_auth(full[k],41);
    }
    assert(!parity_reserve(nonce,24,0,bad));
    for(unsigned k=0;k<4;k++)assert(parity_charge(full[k],41,PARITY_MAX_STREAM_BYTES));
    assert(parity_total_bytes==PARITY_MAX_AGGREGATE_BYTES);
    assert(!parity_charge(full[0],41,1));assert(!parity_charge(full[4],41,1));
    parity_uncharge(full[0],41,PARITY_MAX_STREAM_BYTES+1);assert(parity_total_bytes==PARITY_MAX_AGGREGATE_BYTES);
    parity_release(full[0],41);assert(parity_charge(full[4],41,PARITY_MAX_STREAM_BYTES));
    for(unsigned k=1;k<PARITY_MAX_CLIENTS;k++)parity_release(full[k],41);
    assert(parity_total_bytes==0);
    for(unsigned k=0;k<PARITY_MAX_ADMIN;k++){assert(parity_reserve(nonce,24,1,full[k])==41);parity_auth(full[k],41);}
    assert(!parity_reserve(nonce,24,1,bad));
    for(unsigned k=0;k<PARITY_MAX_ADMIN;k++)parity_release(full[k],41);
    assert(parity_total_bytes==0);
    parity_lifetime_sequence=UINT64_MAX-1; /* boundary fixture, no live state */
    assert(parity_reserve(nonce,24,0,fresh)==41);assert(!strcmp(fresh+25,"ffffffffffffffff"));
    parity_release(fresh,41);assert(!parity_reserve(nonce,24,0,bad));assert(parity_lifetime_sequence==UINT64_MAX);
    puts("SEH_LIFETIME_STALE_EFFECTS_REFUSED");puts("SEH_LIFETIME_CONCURRENT_256_UNIQUE");puts("SEH_LIFETIME_CAPACITY_AND_CREDIT_PASS");puts("SEH_LIFETIME_EXHAUSTION_REFUSED");
    return 0;
}
'''
WITNESS_SCRIPT='''set -eu
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
cat > "$work/ledger.c"
cc -std=c11 -O2 -Wall -Wextra -Werror -pthread "$work/ledger.c" -o "$work/test"
"$work/test"
'''
MARKERS=['SEH_LIFETIME_STALE_EFFECTS_REFUSED','SEH_LIFETIME_CONCURRENT_256_UNIQUE','SEH_LIFETIME_CAPACITY_AND_CREDIT_PASS','SEH_LIFETIME_EXHAUSTION_REFUSED']

# A separate small proof uses the original allocator function, arbitrary
# uint64 counters and identical nonce. No full-array SAT expansion.
ALLOCATOR_PROOF=r'''
extern uint64_t nondet_uint64(void);
extern void __CPROVER_assume(_Bool);
extern void __CPROVER_assert(_Bool,const char *);
int main(void){
    const char nonce[]="abcdefghijklmnopqrstuvwx";
    char a[81],b[81];uint64_t first=nondet_uint64(),second=nondet_uint64();
    __CPROVER_assume(first<second && second<UINT64_MAX);
    uint64_t x=first,y=second;
    size_t na=parity_next_id(&x,nonce,24,a),nb=parity_next_id(&y,nonce,24,b);
    __CPROVER_assert(na==41&&nb==41,"valid allocation length");
    __CPROVER_assert(x==first+1&&y==second+1&&x<y,"strictly increasing lifetime sequence");
    __CPROVER_assert(memcmp(a+25,b+25,16)!=0,"distinct lifetime suffixes");
    uint64_t last=UINT64_MAX;
    __CPROVER_assert(!parity_next_id(&last,nonce,24,a)&&last==UINT64_MAX,"exhaustion never wraps");
    return 0;
}
'''
CHECKER_SCRIPT=r'''set -eu
work=$(mktemp -d)
cat > "$work/check.c"
exec cbmc "$work/check.c" --function main --bounds-check --pointer-check --signed-overflow-check --unsigned-overflow-check --unwind 83 --unwinding-assertions --json-ui
'''
REQUIRED={'valid allocation length','strictly increasing lifetime sequence','distinct lifetime suffixes','exhaustion never wraps'}

def allocator_proof(effect):
    helper=HELPER.read_text(encoding='utf-8');require(effect.count(helper)==1,'allocator proof source mismatch')
    return '#include <stdint.h>\n#include <stddef.h>\n#include <string.h>\n'+helper+ALLOCATOR_PROOF

def verify_allocator(source,root,folder,args):
    from . import cbmc_container as c
    from .toolchain_install import install_cbmc
    (folder/'allocator-proof.c').write_bytes(source.encode())
    if not c.pin_path(root).exists():require(install_cbmc(args.timeout,args.docker,root=root,memory_mb=2048,cpus=1),'CBMC setup failed')
    pin=c.load_pin(root);r=c.run(args.docker,pin,CHECKER_SCRIPT,min(args.timeout,300),source.encode(),memory_mb=2048,cpus=1)
    (folder/'allocator-cbmc.json').write_text(r.stdout,encoding='utf-8');(folder/'allocator-cbmc.stderr.txt').write_text(r.stderr,encoding='utf-8')
    events=json.loads(r.stdout);properties=[p for e in events for p in e.get('result',[])]
    statuses=[e['cProverStatus'] for e in events if 'cProverStatus' in e]
    missing=REQUIRED-{p['description'] for p in properties};failed=[p for p in properties if p['status']!='SUCCESS']
    require(r.returncode==0 and statuses==['success'] and not missing and not failed, f'allocator proof refused: exit={r.returncode}, missing={sorted(missing)}, failed={failed}, stderr={r.stderr[-2000:]}')
    return {'status':'VERIFIED_ALLOCATOR_COUNTER_AND_SUFFIX','source_sha256':sha(source),'properties':len(properties),'checker':pin,'scope':'same valid nonce, arbitrary ordered uint64 counters, exhaustion; different prefixes cannot collide because fixed length and unique suffix'}

# The historical reference probe hardcodes the 24-character random nonce.
# Preserve that check on the reference; require the exact new 41-character
# lifetime wire shape on the repaired native candidate, not an either/or test.
OLD_WIRE_CHECK="require(type(sid) is str and len(sid)==24 and len(base64.urlsafe_b64decode(sid))==18,'bad stream id')"
NEW_WIRE_CHECK="require(type(sid) is str and len(sid)==41 and sid[24]=='-' and all(c in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_' for c in sid[:24]) and all(c in '0123456789abcdef' for c in sid[25:]) and int(sid[25:],16)>0,'bad lifetime stream id')"
LIFETIME_WIRE_PROBE=r'''
_original_replacement_probe = replacement_probe

def replacement_probe(port,private_pem,case,limit):
    if case!='lifetime_repair':return _original_replacement_probe(port,private_pem,case,limit)
    from contextlib import ExitStack
    key=serialization.load_pem_private_key(private_pem.encode('ascii'),password=None)
    eventually(port,False)
    with ws(port) as tunnel, ExitStack() as stack:
        replacement_connect(tunnel,key);eventually(port,True)
        old,a=relay_open(tunnel,port,stack)
        relay_send(tunnel,op='authenticated',id=a)
        old.close();require(relay_receive(tunnel)=={'op':'close','id':a},'old stream not retired')
        new,b=relay_open(tunnel,port,stack)
        require(a!=b and int(b[25:],16)>int(a[25:],16),'lifetime sequence reused')
        relay_send(tunnel,op='authenticated',id=a)
        relay_send(tunnel,op='data',id=a,data='b2xk')
        relay_send(tunnel,op='close',id=a,cause='write_queue_full')
        relay_send(tunnel,op='authenticated',id=b)
        relay_send(tunnel,op='data',id=b,data='bmV3')
        require(new.recv(timeout=8)==b'new','stale stream affected replacement')
        new.send(b'live');require(relay_receive(tunnel)=={'op':'data','id':b,'data':'bGl2ZQ=='},'replacement not live')
        new.close();require(relay_receive(tunnel)=={'op':'close','id':b},'replacement close missing')
    return {'lifetime_ids_monotone':True,'stale_frames_isolated':True,'replacement_bidirectional':True}
'''

def candidate_probe(source):return once(source,OLD_WIRE_CHECK,NEW_WIRE_CHECK)+'\n'+LIFETIME_WIRE_PROBE

def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--project-root',type=Path,default=ROOT);parser.add_argument('--wsl',action='store_true');parser.add_argument('--bend',default='bend');parser.add_argument('--docker',default='docker');parser.add_argument('--toolchain-image');parser.add_argument('--timeout',type=int,default=600);args=parser.parse_args(argv)
    root=args.project_root.resolve();folder=root/'runtime/reports/python3_to_bend2_lifetime_repair'/str(time.time_ns());folder.mkdir(parents=True)
    report={'schema':'py3-bend2.seh.lifetime-repair-build.v1','status':'INCOMPLETE','gate':'NOT_VERIFIED','production_promotion':False,'whole_service':'NOT_ESTABLISHED','historical_evidence':'NOT_TRANSFERRED_TO_REPAIRED_IMAGE','remaining':['C11 lock implementation and scheduler semantics','channel cancellation and exactly-once payload accounting','full C contract and Python-to-native refinement','whole-service proof']}
    docker=None;image=None;retain=False
    def save():write_json(folder/'report.json',report)
    try:
        require(args.timeout>0,'positive timeout required')
        context=folder/'candidate';record=compile_repaired(root,context);report['source']=record;save();print('SEH_REPAIR SOURCE GENERATED',flush=True)
        effect=(context/'parity_effects.c').read_text(encoding='utf-8');source=ledger_unit(effect)+WITNESS
        (folder/'ownership-regression.c').write_bytes(source.encode())
        from . import native_execution as native
        from .proof_gate import version_ready, verdict, _run_verdict, outcome
        from .seh_docker import Docker, toolchain_run, discover, reference_run
        from .seh_replacement_docker import REPLACEMENT_RECIPE, case_run, image_contract, PROBE_FILES, DIRECTORY
        pre=native.preflight(args.bend,wsl=args.wsl);require(version_ready(pre,wsl=args.wsl),'Bend unavailable: '+pre.detail)
        p=_run_verdict(context/'PROOF.bend',args.bend,args.wsl,args.timeout);report['policy_kernel']={'status':verdict(p,wsl=args.wsl),**outcome(p)};require(report['policy_kernel']['status']=='KERNEL_VERIFIED','policy proof failed')
        docker=Docker(args.docker,uuid.uuid4().hex[:16],args.timeout);docker.call('info','--format','{{.ServerVersion}}',timeout=30)
        work=folder/'build-work';work.mkdir()
        tool,report['bend_version']=toolchain_run(docker,work,args.toolchain_image,'2.0.40',root=root,report=report)
        r=docker.call('exec','-i',tool,'sh','-c',WITNESS_SCRIPT,input=source,timeout=120,check=False)
        report['ownership_regression']={'exit':r.returncode,'stdout':r.stdout,'stderr':r.stderr,'source_sha256':sha(source)};save()
        require(r.returncode==0 and r.stdout.splitlines()==MARKERS,'ownership regression failed: '+r.stderr+' '+r.stdout)
        print(r.stdout,end='',flush=True)
        # Proof failure is recorded independently; a missing solver must not
        # suppress building and testing the corrected native implementation.
        try:report['allocator_proof']=verify_allocator(allocator_proof(effect),root,folder,args)
        except Exception as e:report['allocator_proof']={'status':'NOT_ESTABLISHED','error':str(e)}
        print('SEH_REPAIR ALLOCATOR',report['allocator_proof']['status'],flush=True)
        if report['allocator_proof'].get('error'):print('SEH_REPAIR ALLOCATOR_DETAIL',ascii(report['allocator_proof']['error']),flush=True)
        save()
        base=docker.call('inspect','--format','{{.Config.Image}}',tool).stdout.strip();require(base,'toolchain image missing')
        check_context(context,record);(context/'Dockerfile').write_bytes(REPLACEMENT_RECIPE.encode())
        image=docker.build(context,'lifetime-safe',extra=('--build-arg',f'BASE_IMAGE={base}'));check_context(context,record)
        name=f'py3-seh-repair-extract-{docker.token}';docker.containers.append(name);docker.call('create','--name',name,'--network','none',image)
        binary=folder/'seh-native.bin';docker.call('cp',f'{name}:/usr/local/bin/seh-native',binary);require(binary.read_bytes().startswith(b'\x7fELF'),'missing native ELF')
        image_id=docker.call('image','inspect','--format','{{.Id}}',image).stdout.strip();require(len(image_id)==71 and image_id.startswith('sha256:'),'missing image identity')
        report['artifact']={'image':image,'image_id':image_id,'binary_sha256':sha(binary.read_bytes()),'binary_file':binary.name,'service_sha256':record['files']['service.bend'],'effect_sha256':record['files']['parity_effects.c']};save();print('SEH_REPAIR NATIVE BUILD PASS',flush=True)
        service=next(s for s in discover(root) if s.name=='seh');reference_run(docker,root,service,work)
        reference=f'py3-bend2-seh-reference:{docker.token}';probe='\n'.join((DIRECTORY/p).read_text(encoding='utf-8') for p in (*PROBE_FILES,'seh_replacement_probe.py'))
        report['image_contract']=image_contract(docker,image_id);report['smoke']={};repaired_probe=candidate_probe(probe)
        for case in ('unbound','regression'):
            ref=case_run(docker,reference,reference,probe,case,0,'reference');candidate=case_run(docker,reference,image_id,repaired_probe,case,0,'candidate')
            ok=ref['status']==candidate['status']=='PASS' and ref['result']==candidate['result'];report['smoke'][case]={'status':'PASS' if ok else 'FAIL','reference':ref,'candidate':candidate};save();print('SEH_REPAIR SMOKE',case,report['smoke'][case]['status'],flush=True)
            if not ok:print('SEH_REPAIR SMOKE_DETAIL',ascii({'reference':ref,'candidate':candidate}),flush=True)
        lifetime=case_run(docker,reference,image_id,repaired_probe,'lifetime_repair',0,'candidate')
        report['smoke']['lifetime_repair']={'status':lifetime['status'],'candidate':lifetime};save();print('SEH_REPAIR SMOKE lifetime_repair',lifetime['status'],flush=True)
        if lifetime['status']!='PASS':print('SEH_REPAIR SMOKE_DETAIL',ascii(lifetime),flush=True)
        require(report['image_contract']['status']=='VERIFIED' and all(x['status']=='PASS' for x in report['smoke'].values()),'native smoke or image contract failed')
        retain=True;report['status']='NATIVE_LIFETIME_REPAIR_SMOKE_PASS';print('SEH_REPAIR',report['status'],flush=True);print('IMAGE',image,flush=True)
    except Exception as e:report['error']=str(e);print('SEH_REPAIR ERROR',str(e),flush=True)
    finally:
        if docker is not None:
            if retain and image in docker.images:docker.images.remove(image)
            report['cleanup_errors']=docker.cleanup()
        save();print('SEH_FORMAL_PROOF_GATE NOT_VERIFIED',flush=True);print('REPORT',folder/'report.json',flush=True)
    return 0 if retain and report.get('allocator_proof',{}).get('status')=='VERIFIED_ALLOCATOR_COUNTER_AND_SUFFIX' and not report.get('cleanup_errors') else 2

if __name__=='__main__':raise SystemExit(main())
