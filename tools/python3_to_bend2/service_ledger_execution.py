"""Source-bound executable ledger bridge and ownership audit.

Checks full-array control/field behavior using the ORIGINAL C function bodies,
with canonical ID equality representatives. The retained byte-level cutpoints
and Lean composition cover the abstract contracts; the representative mapping
is source reviewed, NOT a mechanized general C semantics. No service changes.
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import tempfile
import time
from pathlib import Path

from . import service_ledger_composition as comp
from .bakeoff_lowering import block
from .production_policy import compile_candidate

ROOT = comp.ROOT
EFFECT_SHA = '059c87f4eadefb193ce53bb17286cb61849e4840c1df8e8306b3e42b8a04948d'
SERVICE_SHA = '2cec855866b5dcf564c90199189517337d97bfa1c130336aa3a68c74cf160be0'
WAKE_SHA = '5156602d2381f2e4c70c2bc0ffd783b9120a2cf29d4c0e15db6630d310f959f0'
# effect_files writes this generated source using platform-native text mode.
# This exact CRLF fingerprint was also recorded in the accepted Windows build
# and verification reports. No other byte transformations are permitted.
WAKE_WINDOWS_SHA = '647eaf2f3418d82f5a2b3c545936137c72694fb104c29564297f2bcb687664b4'
CRYPTO_SHA = '30438ab7c63d46977ee3b7cb3fbe9de8a5f5b19d576ab5b3563de967886fbc58'
OPS = ('lookup', 'reserve', 'authenticate', 'charge', 'uncharge', 'release')
SCOPE = ('original full 64-slot C functions; arbitrary occupancy, admin/pending flags, '
         'valid local credit amounts and arbitrary aggregate credit (overapproximation of conservation), arbitrary equality pattern represented by one-byte keys; '
         'local arbitrary-length ID contracts retained separately; '
         'general C-to-model projection and caller semantics not kernel checked')
PREFIX = '''#include <stdint.h>
#include <stddef.h>
#include <string.h>
#include <stdlib.h>
#include <stdio.h>
#define PARITY_MAX_CLIENTS 64
#define PARITY_MAX_PENDING 16
#define PARITY_MAX_ADMIN 8
#define PARITY_MAX_STREAM_BYTES 2097152ull
#define PARITY_MAX_AGGREGATE_BYTES 8388608ull
'''


def pinned_source(candidate):
    paths = {'parity_effects.c': EFFECT_SHA, 'service.bend': SERVICE_SHA,
             'bakeoff_effects.c': WAKE_SHA, 'native_crypto.c': CRYPTO_SHA}
    data = {}
    for name, digest in paths.items():
        path = candidate/name
        if name == 'bakeoff_effects.c':
            raw = path.read_bytes()
            raw_sha = comp.sha(raw)
            comp.require(raw_sha in (WAKE_SHA, WAKE_WINDOWS_SHA),
                         f'hash mismatch: {path}; actual sha256={raw_sha}; '
                         f'expected LF={WAKE_SHA} or CRLF={WAKE_WINDOWS_SHA}')
            # Match the canonical source pin after verifying the exact raw form.
            raw = raw.replace(b'\r\n', b'\n')
            comp.require(comp.sha(raw)==digest, 'canonical wake effect hash mismatch')
        else:
            raw = comp.read_bound(path, digest)
        data[name] = raw.decode('utf-8')
    effect=data['parity_effects.c']
    ledger=effect[effect.index('struct parity_slot {'):effect.index('static Term parity_port_run')]
    comp.require(comp.sha(ledger.encode())==comp.SOURCE_SHA,'original ledger source differs')
    return ledger, data


# Full original function definitions are copied byte-for-byte into each proof.
# A one-byte key x or y encodes any equality vector for a fixed query. The
# nonmatching occupied record length can be one or two. Thus all combinations
# of occupied/empty/match/nonmatch are admitted, including duplicate matches.
# C memcmp, memcpy, memset are not stubbed. The previously checked local ID
# contract is needed to generalize the representative key lengths.
PRE = r'''
extern unsigned nondet_unsigned(void);
extern uint64_t nondet_uint64(void);
extern _Bool nondet_bool(void);
extern void __CPROVER_assume(_Bool);
extern void __CPROVER_assert(_Bool,const char *);
#define A(x) __CPROVER_assume(x)
#define P(x,s) __CPROVER_assert((x),s)
int main(void){
    unsigned pending=0,admins=0;
    uint64_t total=nondet_uint64(); A(total<=PARITY_MAX_AGGREGATE_BYTES);
    int first=-1,empty=-1;
    unsigned watch=nondet_unsigned(); A(watch<64);
    unsigned observed=nondet_unsigned(); A(observed<81);
    const char key[1]={'x'};
    unsigned admin=nondet_unsigned();
    uint64_t amount=nondet_uint64();
    /* Do not impose a full symbolic sum: every valid concrete ledger has
       each record credit <= the total. Proving exact aggregate delta and
       frame on this larger domain suffices for the conserved-state subset.
       The retained Lean theorem composes these deltas and frame. */
    /* Initialize in reverse order, computing an independent first-hit and
       first-free oracle; production loops traverse forward. */
    for(int i=63;i>=0;--i){
        struct parity_slot *s=&parity_slots[i];
        _Bool occupied=nondet_bool(), equal=nondet_bool();
        s->len=occupied?(equal?1:(nondet_bool()?1:2)):0;
        s->id[0]=equal?'x':'y';
        s->id[1]=(char)nondet_unsigned();
        s->admin=occupied?nondet_bool():0;
        s->pending=occupied?nondet_bool():0;
        unsigned credit=nondet_unsigned(); A(credit<=PARITY_MAX_STREAM_BYTES);
        s->bytes=occupied?credit:0;
        A(s->bytes<=total);
        if(!occupied)empty=i;
        if(occupied && equal)first=i;
        pending+=s->pending;admins+=s->admin;
    }
    A(pending<=PARITY_MAX_PENDING && admins<=PARITY_MAX_ADMIN);
    parity_total_bytes=total;
    /* Quantify the old value of the watched tail byte without allocating
       a fully symbolic 81-byte ID for every record. A one-byte lookup
       never observes the tail. */
    if(observed>0)parity_slots[watch].id[observed]=(char)nondet_unsigned();
    struct parity_slot expected=parity_slots[watch];
    uint64_t expected_total=total;
    unsigned result=0,expected_result=0;
    (void)admin;(void)amount;(void)empty;(void)result;(void)expected_result;
    OPERATION
    P(parity_slots[watch].len==expected.len && parity_slots[watch].admin==expected.admin &&
      parity_slots[watch].pending==expected.pending && parity_slots[watch].bytes==expected.bytes,
      "full array watched scalar frame and selected update");
    P(parity_slots[watch].id[observed]==expected.id[observed],"full array watched ID byte frame and selected update");
    P(parity_total_bytes==expected_total,"full array exact aggregate delta");
    return 0;
}
'''

OPERATIONS = {
 'lookup': r'''
    int got=parity_find(key,1);
    P(got==first,"original forward lookup equals reverse first match");
    P(parity_find(key,0)==-1 && parity_find(key,81)==-1,"original lookup rejects invalid lengths");
''',
 'reserve': r'''
    expected_result=first<0 && empty>=0 && pending<PARITY_MAX_PENDING && (!admin || admins<PARITY_MAX_ADMIN);
    result=parity_reserve(key,1,admin);
    P(result==expected_result,"original reserve return equals full reverse scan oracle");
    if(expected_result && watch==(unsigned)empty){
        expected.id[0]='x';expected.len=1;expected.admin=!!admin;expected.pending=1;
    }
''',
 'authenticate': r'''
    parity_auth(key,1);
    if(first>=0 && watch==(unsigned)first)expected.pending=0;
''',
 'charge': r'''
    if(first>=0){
        uint64_t old=parity_slots[first].bytes;
        expected_result=amount<=PARITY_MAX_STREAM_BYTES-old && amount<=PARITY_MAX_AGGREGATE_BYTES-total;
        if(expected_result){expected_total+=amount;if(watch==(unsigned)first)expected.bytes+=amount;}
    }
    result=parity_charge(key,1,amount);
    P(result==expected_result,"original charge return equals selected credit oracle");
''',
 'uncharge': r'''
    if(first>=0 && amount<=parity_slots[first].bytes){
        expected_total-=amount;if(watch==(unsigned)first)expected.bytes-=amount;
    }
    parity_uncharge(key,1,amount);
''',
 'release': r'''
    if(first>=0){expected_total-=parity_slots[first].bytes;if(watch==(unsigned)first)memset(&expected,0,sizeof(expected));}
    parity_release(key,1);
''',
}
COMMON = {'full array watched scalar frame and selected update',
          'full array watched ID byte frame and selected update','full array exact aggregate delta'}
REQUIRED = {name:COMMON|({'original forward lookup equals reverse first match','original lookup rejects invalid lengths'} if name=='lookup' else
                        {'original reserve return equals full reverse scan oracle'} if name=='reserve' else
                        {'original charge return equals selected credit oracle'} if name=='charge' else set()) for name in OPS}


def harness(ledger,name):
    comp.require(comp.sha(ledger.encode())==comp.SOURCE_SHA,'unreviewed ledger')
    return (PREFIX+ledger+PRE.replace('OPERATION',OPERATIONS[name])).encode()


# A *concrete execution of the original C functions*, not a simulated ledger.
# A valid old reservation can be released, then the identical key can be
# reserved. A late effect naming only the old key cannot distinguish the two.
WITNESS = r'''
#define CHECK(x) do{if(!(x)){fprintf(stderr,"witness failed line %d\n",__LINE__);return 1;}}while(0)
int main(void){
    const char id[]="reused-nonce"; size_t n=sizeof(id)-1;
    CHECK(parity_reserve(id,n,0)==1);
    CHECK(parity_charge(id,n,7)==1);
    CHECK(parity_reserve(id,n,0)==0); /* simultaneous duplicate refused */
    parity_release(id,n);
    CHECK(parity_find(id,n)==-1 && parity_total_bytes==0);
    CHECK(parity_reserve(id,n,0)==1);
    CHECK(parity_charge(id,n,11)==1);
    int current=parity_find(id,n); CHECK(current>=0);
    CHECK(parity_slots[current].bytes==11 && parity_slots[current].pending==1);
    /* Old payload completion, delayed until after re-reservation. */
    parity_uncharge(id,n,7);
    CHECK(parity_slots[current].bytes==4 && parity_total_bytes==4);
    puts("STALE_UNCHARGE_CHANGED_NEW_OWNER 11 -> 4");
    parity_auth(id,n);
    CHECK(parity_slots[current].pending==0);
    puts("STALE_AUTH_CHANGED_NEW_OWNER 1 -> 0");
    parity_release(id,n);
    CHECK(parity_find(id,n)==-1 && parity_total_bytes==0);
    puts("STALE_RELEASE_REMOVED_NEW_OWNER");
    puts("SEH_OWNERSHIP_WITNESS_OK");return 0;
}
'''


def witness_source(ledger):
    comp.require(comp.sha(ledger.encode())==comp.SOURCE_SHA,'unreviewed ledger')
    return (PREFIX+ledger+WITNESS).encode()


WITNESS_SCRIPT=r'''set -eu
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/witness.c"
cc -std=c11 -O2 -Wall -Wextra -Werror "$work/witness.c" -o "$work/witness"
"$work/witness"
'''


def run_witness(source, folder, *, wsl, timeout):
    path=folder/'ownership-witness.c';path.write_bytes(source)
    if wsl:
        from .native_execution import _wsl
        from .proof_gate import without_launcher_warning
        r=_wsl(WITNESS_SCRIPT,'bend',source=source,timeout=timeout)
        stdout=without_launcher_warning(r.stdout,wsl=True)
        stderr=without_launcher_warning(r.stderr,wsl=True)
    else:
        r=subprocess.run(['sh','-c',WITNESS_SCRIPT],input=source,capture_output=True,timeout=timeout)
        stdout=r.stdout.decode('utf-8',errors='replace');stderr=r.stderr.decode('utf-8',errors='replace')
    ok=r.returncode==0 and not stderr.strip() and stdout.splitlines()==[
        'STALE_UNCHARGE_CHANGED_NEW_OWNER 11 -> 4','STALE_AUTH_CHANGED_NEW_OWNER 1 -> 0',
        'STALE_RELEASE_REMOVED_NEW_OWNER','SEH_OWNERSHIP_WITNESS_OK']
    return {'status':'C_EXECUTION_COUNTEREXAMPLE_TO_ID_REUSE_SAFETY' if ok else 'NOT_ESTABLISHED',
            'exit':r.returncode,'stdout':stdout,'stderr':stderr,'source_sha256':comp.sha(source),
            'scope':'serialized original C calls; does not demonstrate a live scheduler trace or a random nonce collision'}


def ordered(code,name,*fragments):
    text=block(code,name);pos=0
    for fragment in fragments:
        i=text.find(fragment,pos)
        comp.require(i>=0,name+': required ordered fragment absent: '+fragment)
        pos=i+len(fragment)
    return {'function':name,'block_sha256':comp.sha(text.encode()),'ordered_fragments':list(fragments)}


def service_audit(data):
    service=data['service.bend'];effect=data['parity_effects.c']
    comp.require(comp.sha(service.encode())==SERVICE_SHA and comp.sha(effect.encode())==EFFECT_SHA,
                 'unreviewed service or effect source')
    observed=comp.call_sites(service)
    wanted={'ParityAdmission.reserve':'reserve','ParityAdmission.note_kind':'auth',
            'ParityBudget.enqueue':'charge','ParityBudget.queued':'uncharge',
            'RelayClient.incoming':'uncharge','ParityAdmission.capacity':'release'}
    comp.require(len(observed)==6 and {x['function']:x['operation'] for x in observed}==wanted,'unexpected caller set')
    paths=[
        ordered(service,'ParityAdmission.reserve','ParityNative.reserve(id,ParityAdmission.flag(admin))','ParityAdmission.capacity(U32.is_eq(reserved,1)'),
        ordered(service,'ParityAdmission.capacity','case False{}:','LabWire.close(s,1013','case True{}:','Chan.new(RelayMessage,64)','RelayStream{id,admin,inbox,stop} <> items','RelayClient.opened(','BakeWake.close(RelayMessage,inbox)','BakeWake.close(RelayMessage,stop)','ParityNative.release(id)','RelayClient.cleanup(id,outbox,registry)'),
        ordered(service,'ParityAdmission.note_kind','case True{}:','ParityNative.auth(id)','case False{}:'),
        ordered(service,'ParityAdmission.note','String.eq(kind,"authenticated")'),
        ordered(service,'ParityBudget.enqueue','ParityNative.charge(id,size)','ParityBudget.charged(U32.is_eq(charged,1),id,size'),
        ordered(service,'ParityBudget.charged','case True{}:','BakeWake.send(RelayMessage,inbox,RelayData{bytes,size})','ParityBudget.queued(r,id,size,stop)','case False{}:','ParityBudget.pressure(stop)'),
        ordered(service,'ParityBudget.queued','case Ready{Done{u}}:','IO.pure(Bool,True{})','case _:','ParityNative.uncharge(id,size)','ParityBudget.pressure(stop)'),
        ordered(service,'RelayClient.incoming','case Ready{Some{RelayData{bytes,size}}}:','LabWire.send(s,LabWire.encode(130,bytes))','ParityNative.uncharge(id,size)','RelayClient.sent(sent,id'),
        ordered(service,'RelayTunnel.decoded_data','case Done{+bytes}:','RelayTunnel.data_size(List.length(&2,U32,bytes),bytes,inbox,stop,id)'),
        ordered(service,'RelayTunnel.data_size','ParityBudget.data_size(Nat.is_le(size,1048576n),id,U32.from_nat(size),bytes,inbox,stop)'),
        ordered(service,'ParityBudget.data_size','case True{}:','ParityBudget.enqueue(id,size,bytes,inbox,stop)'),
        ordered(service,'RelayTunnel.lookup','Chan.send(List<&2,RelayStream>,registry,items)','RelayTunnel.dispatch(RelayState.find(items,id)'),
        ordered(service,'RelayTunnel.dispatch','case Some{RelayStream{+id,admin,inbox,stop}}:','ParityAdmission.note(op,id)','RelayTunnel.operation(op,data,cause,inbox,stop,id)'),
        ordered(service,'RelayClient.session','LabCrypto.call(["nonce","18"],"")','RelayClient.nonce(nonce,admin,s,outbox,registry)'),
        ordered(service,'RelayClient.cleanup','Chan.recv(List<&2,RelayStream>,registry)','RelayClient.remove(rows,id,registry)'),
        ordered(service,'BakeWake.send','Chan.try_send(A,c,value,0)','BakeWake.notify(A,c)','return result'),
        ordered(service,'BakeWake.close','Chan.close(A,c)','BakeWake.notify(A,c)'),
    ]
    wrappers={}
    for op in ('reserve','auth','charge','uncharge','release'):
        pattern=r'static Term parity_'+op+r'_run\(Env e,Term \*f,IoWork \*w\)\{([^\n]*)\}'
        m=re.findall(pattern,effect)
        comp.require(len(m)==1 and 'io_cstr(e,f[0],&n)' in m[0] and 'free(p)' in m[0] and
                     'parity_'+op+'(p,n' in m[0] and
                     effect.count('io_eff(CID(ParityNative.'+op+'),parity_'+op+'_run);')==1,'FFI dispatch differs: '+op)
        comp.require('import "./parity_effects.c"' in block(service,'ParityNative.'+op),'wrong foreign source')
        wrappers[op]={'body':m[0],'registration':'io_eff(CID(ParityNative.'+op+'),parity_'+op+'_run);'}
    return {'status':'SOURCE_BOUND_CALL_PATHS_CHECKED','calls':observed,'paths':paths,'ffi':wrappers,
            'serialization':{'status':'NOT_ESTABLISHED','reason':'ledger functions and wrappers contain no explicit lock; synchronous-looking wrappers and comments do not prove scheduler exclusivity'},
            'ownership':{'status':'BLOCKED_PENDING_NONREUSE_OR_GENERATION_PROOF','reason':'process-wide ID-keyed ledger; random 18-byte nonce; release before registry cleanup; registry row used after registry cell returned'},
            'queue_accounting':{'status':'CONDITIONAL_NOT_ESTABLISHED','reason':'charge before enqueue, rollback on failed send, uncharge after socket send, release at retirement; channel atomicity, cancellation, exact-once payload completion and owner lifetime still require runtime semantics'}}


def retained(root,report_path):
    report=json.loads(report_path.read_bytes())
    comp.require(report['schema']=='py3-bend2.ledger-composition.v1' and
                 report['status']=='KERNEL_VERIFIED_CONTRACT_COMPOSITION','accepted composition report required')
    prior=Path(report['evidence']['prior_report'])
    # The accepted report normally contains an absolute path on the host.
    comp.require(comp.sha(prior.read_bytes())==report['evidence']['prior_report_sha256'],'prior report changed')
    abstract,evidence=comp.check_evidence(prior,root)
    comp.require(evidence==report['evidence'],'retained composition evidence differs')
    template=Path(comp.__file__).with_name('LedgerComposition.lean').read_bytes()
    source=abstract+b'\n'+template.split(b'\n',1)[1]
    comp.require(comp.sha(source)==report['composition_sha256'],'current composition differs from accepted source')
    comp.read_bound(report_path.parent/'Composition.lean',report['composition_sha256'])
    out=(report_path.parent/'lean.stdout.txt').read_text(encoding='utf-8')
    err=(report_path.parent/'lean.stderr.txt').read_text(encoding='utf-8')
    kernel=comp.lean_verdict(0,out,err)
    comp.require(kernel==report['kernel'],'retained Lean dependency audit differs')
    return {'status':'VERIFIED_RETAINED_CONTRACT_EVIDENCE','report':str(report_path),
            'report_sha256':comp.sha(report_path.read_bytes()),'composition_sha256':comp.sha(source),
            'cbmc_properties':evidence['property_count'],'theorems':list(kernel['theorems'])}


CHECKER_SCRIPT=r'''set -eu
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/check.c"
exec cbmc "$work/check.c" --function main --bounds-check --pointer-check --signed-overflow-check --unsigned-overflow-check --unwind 83 --unwinding-assertions --json-ui
'''


def checker_verdict(code,stdout,stderr,name):
    detail={'exit':code,'stderr':stderr[-4000:]}
    if 'CBMC_CONTAINER_OOM_KILLED' in stderr:return {**detail,'status':'RESOURCE_EXHAUSTED'}
    if code in (125,126,127,137,143):return {**detail,'status':'INFRASTRUCTURE_FAILURE'}
    try:
        events=json.loads(stdout)
        comp.require(isinstance(events,list) and all(isinstance(e,dict) for e in events),'invalid checker events')
        comp.require(all(isinstance(e['result'],list) for e in events if 'result' in e),'invalid property array')
        properties=[p for e in events for p in e.get('result',[])]
        comp.require(all(isinstance(p,dict) and isinstance(p.get('description'),str) and
                         isinstance(p.get('status'),str) for p in properties),'invalid property record')
        verdict=[e['cProverStatus'] for e in events if 'cProverStatus' in e]
    except (ValueError,TypeError,KeyError) as e:
        return {**detail,'status':'FAILED_OR_INCOMPLETE','error':str(e)}
    names={p['description'] for p in properties};missing=sorted(REQUIRED[name]-names)
    failed=[p for p in properties if p['status']!='SUCCESS']
    good=code==0 and verdict==['success'] and properties and not failed and not missing
    unwind=any(p['status']=='FAILURE' and ('unwind' in p['description'].lower() or 'unwind' in str(p.get('property','')).lower()) for p in failed)
    status='VERIFIED_ORIGINAL_C_REPRESENTATIVE_DOMAIN' if good else ('UNWIND_INCOMPLETE' if unwind else
           'PROPERTY_REJECTED' if code==10 and verdict==['failure'] and any(p['status']=='FAILURE' for p in failed) else 'FAILED_OR_INCOMPLETE')
    return {**detail,'status':status,'property_count':len(properties),'prover_status':verdict,
            'missing_required_properties':missing,'failed_properties':failed,'property_descriptions':sorted(names)}


def run_checker(ledger,folder,args,deadline):
    from . import cbmc_container as c
    from .toolchain_install import install_cbmc
    def remaining():
        left=deadline-time.monotonic()
        if left<=0:raise subprocess.TimeoutExpired('SEH execution correspondence',args.timeout)
        return left
    if not c.pin_path(args.project_root).exists():
        comp.require(install_cbmc(remaining(),args.docker,root=args.project_root,
                                  memory_mb=args.cbmc_memory_mb,cpus=args.cbmc_cpus),'automatic CBMC setup failed')
    pin=c.load_pin(args.project_root)
    comp.require(pin['image_id']==comp.PIN and pin['registry_digest']=='ghcr.io/diffblue/cbmc@'+comp.PIN,'checker pin differs from accepted cutpoints')
    result={'status':'NOT_ESTABLISHED','scope':SCOPE,'checker':pin,'cases':{},'not_run':list(OPS)}
    for name in OPS:
        print('SEH_EXEC C_OPERATION',name,'BEGIN',flush=True)
        source=harness(ledger,name);(folder/f'original-{name}.c').write_bytes(source)
        try:
            r=c.run(args.docker,pin,CHECKER_SCRIPT,min(remaining(),args.cbmc_timeout),source,
                    memory_mb=args.cbmc_memory_mb,cpus=args.cbmc_cpus)
            stdout=comp.diagnostic_text(r.stdout);stderr=comp.diagnostic_text(r.stderr)
            (folder/f'original-{name}.json').write_text(stdout,encoding='utf-8')
            (folder/f'original-{name}.stderr.txt').write_text(stderr,encoding='utf-8')
            row=checker_verdict(r.returncode,stdout,stderr,name)
            row.update(source_sha256=comp.sha(source),checker_output_sha256=comp.sha(stdout.encode()))
        except subprocess.TimeoutExpired as e:
            row={'status':'TIMEOUT','error':str(e)}
        except (OSError,RuntimeError,ValueError) as e:
            row={'status':'INFRASTRUCTURE_FAILURE','error':str(e)}
        result['cases'][name]=row;result['not_run'].remove(name)
        print('SEH_EXEC C_OPERATION',name,row['status'],flush=True)
        if row['status']!='VERIFIED_ORIGINAL_C_REPRESENTATIVE_DOMAIN':
            print('SEH_EXEC C_DETAIL',json.dumps({k:v for k,v in row.items() if k not in ('property_descriptions',)},ensure_ascii=True),flush=True)
        (folder/'c-progress.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
        if row['status'] in ('TIMEOUT','RESOURCE_EXHAUSTED','INFRASTRUCTURE_FAILURE','UNAVAILABLE','CHECKER_TERMINATED'):break
    if not result['not_run'] and all(x['status']=='VERIFIED_ORIGINAL_C_REPRESENTATIVE_DOMAIN' for x in result['cases'].values()):
        result['status']='VERIFIED_ORIGINAL_C_REPRESENTATIVE_DOMAIN'
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--project-root',type=Path,default=ROOT)
    parser.add_argument('--composition-report',type=Path)
    parser.add_argument('--wsl',action='store_true')
    parser.add_argument('--docker',default='docker')
    parser.add_argument('--timeout',type=float,default=3600)
    parser.add_argument('--cbmc-memory-mb',type=int,default=2048)
    parser.add_argument('--cbmc-cpus',type=float,default=1)
    parser.add_argument('--cbmc-timeout',type=float,default=300)
    args=parser.parse_args(argv);args.project_root=args.project_root.resolve()
    root=args.project_root;deadline=time.monotonic()+args.timeout
    folder=root/'runtime/reports/python3_to_bend2_ledger_execution'/str(time.time_ns())
    folder.mkdir(parents=True,exist_ok=False)
    report={'schema':'py3-bend2.ledger-execution.v1','gate':'NOT_VERIFIED','whole_service':'NOT_ESTABLISHED',
            'production_promotion':False,'status':'NOT_ESTABLISHED', 'remaining_obligations':[
                'General C small-step semantics to local contracts; source-specific equality projection reviewed only',
                'Runtime serialization and memory model','Deterministic lifetime-specific identity / stale effect exclusion',
                'Channel and cancellation semantics, exactly-once credit ownership','Python-to-native and whole-service refinement']}
    def save():
        (folder/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    try:
        comp.require(args.timeout>0 and args.cbmc_timeout>0 and args.cbmc_memory_mb>0 and args.cbmc_cpus>0,'invalid resource limits')
        candidates=[args.composition_report.resolve()] if args.composition_report else sorted((root/'runtime/reports/python3_to_bend2_ledger_composition').glob('*/report.json'),key=lambda x:x.stat().st_mtime_ns,reverse=True)
        selected=next((p for p in candidates if json.loads(p.read_bytes()).get('status')=='KERNEL_VERIFIED_CONTRACT_COMPOSITION'),None)
        comp.require(selected is not None,'no accepted ledger composition report')
        print('SEH_EXEC RETAINED BEGIN',selected,flush=True)
        report['retained']=retained(root,selected);save()
        print('SEH_EXEC RETAINED VERIFIED',report['retained']['cbmc_properties'],flush=True)
        with tempfile.TemporaryDirectory(prefix='seh-execution-') as t:
            candidate=Path(t)/'candidate';compile_candidate(root,candidate)
            ledger,data=pinned_source(candidate)
            report['raw_source_sha256']={name:comp.sha((candidate/name).read_bytes()) for name in data}
        report['source_sha256']={name:comp.sha(text.encode()) for name,text in data.items()}
        report['service_integration']=service_audit(data);save()
        print('SEH_EXEC SERVICE',report['service_integration']['status'],flush=True)
        try:
            report['ownership_witness']=run_witness(witness_source(ledger),folder,wsl=args.wsl,timeout=min(60,max(1,deadline-time.monotonic())))
        except (OSError,subprocess.TimeoutExpired) as e:
            report['ownership_witness']={'status':'NOT_ESTABLISHED','error':str(e)}
        print('SEH_EXEC OWNERSHIP',report['ownership_witness']['status'],flush=True)
        if report['ownership_witness'].get('stdout'):print(report['ownership_witness']['stdout'],flush=True)
        if report['ownership_witness'].get('stderr'):print(report['ownership_witness']['stderr'],flush=True)
        if report['ownership_witness']['status']=='C_EXECUTION_COUNTEREXAMPLE_TO_ID_REUSE_SAFETY':
            report['status']='BLOCKED_ID_REUSE_SAFETY_AND_RUNTIME_REFINEMENT'
        save()
        report['c_execution']=run_checker(ledger,folder,args,deadline);save()
        print('SEH_EXEC C_EXECUTION',report['c_execution']['status'],flush=True)
    except (OSError,ValueError,RuntimeError,KeyError,TypeError,AttributeError,ImportError,subprocess.TimeoutExpired) as e:
        report['error']=str(e);print('SEH_EXEC ERROR',str(e),flush=True)
    save()
    print('SEH_EXEC',report['status'],flush=True)
    print('SEH_FORMAL_PROOF_GATE NOT_VERIFIED',flush=True)
    print('REPORT',folder/'report.json',flush=True)
    return 2


if __name__=='__main__':raise SystemExit(main())
