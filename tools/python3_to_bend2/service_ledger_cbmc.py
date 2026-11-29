"""Concrete C verification harness for the source-pinned SEH admission ledger.

The model checker executes the exact generated C functions with arbitrary
valid prestates and arbitrary calls. All loops have finite bounds (64 slots,
80 ID bytes). Serialization and validity of the caller's pointer/ownership
contracts remain assumptions. No change to the native service is made.
"""
from __future__ import annotations

import json
from pathlib import Path
import subprocess

from . import native_execution as native, cbmc_container
from .proof_gate import without_launcher_warning

HARNESS=r'''
extern unsigned nondet_unsigned(void);
extern uint64_t nondet_uint64(void);
extern size_t nondet_size(void);
extern char nondet_char(void);
extern void __CPROVER_assume(_Bool);
extern void __CPROVER_assert(_Bool, const char *);

static _Bool same_slot(const struct parity_slot *a, const struct parity_slot *b) {
    return a->len == b->len && a->admin == b->admin &&
           a->pending == b->pending && a->bytes == b->bytes &&
           memcmp(a->id,b->id,sizeof(a->id)) == 0;
}

static _Bool valid_slot(const struct parity_slot *s) {
    return s->len <= 80 && s->admin <= 1 && s->pending <= 1 &&
           s->bytes <= PARITY_MAX_STREAM_BYTES &&
           (s->len != 0 || (s->bytes == 0 && s->admin == 0 && s->pending == 0));
}

static void assert_valid_state(void) {
    uint64_t sum=0;
    unsigned active=0, pending=0, admins=0;
    for (unsigned i=0; i<PARITY_MAX_CLIENTS; ++i) {
        __CPROVER_assert(valid_slot(&parity_slots[i]), "each slot is valid");
        sum += parity_slots[i].bytes;
        if (parity_slots[i].len) {
            ++active; pending+=parity_slots[i].pending; admins+=parity_slots[i].admin;
        }
    }
    __CPROVER_assert(active<=PARITY_MAX_CLIENTS,"total admission capacity");
    __CPROVER_assert(pending<=PARITY_MAX_PENDING,"pending capacity");
    __CPROVER_assert(admins<=PARITY_MAX_ADMIN,"admin capacity");
    __CPROVER_assert(sum<=PARITY_MAX_AGGREGATE_BYTES,"aggregate byte capacity");
    __CPROVER_assert(parity_total_bytes==sum,"exact aggregate conservation");
}

int main(void) {
    /* C static initialization is the actual initial-state implementation. */
    assert_valid_state();
    /* Induction step: every valid ledger state, not only reachable fixtures. */
    struct parity_slot before[PARITY_MAX_CLIENTS];
    uint64_t sum=0;
    unsigned pending=0,admins=0;
    for (unsigned i=0;i<PARITY_MAX_CLIENTS;++i) {
        struct parity_slot *s=&parity_slots[i];
        s->len=nondet_size(); s->admin=nondet_unsigned();
        s->pending=nondet_unsigned(); s->bytes=nondet_uint64();
        for(unsigned j=0;j<sizeof(s->id);++j) s->id[j]=nondet_char();
        __CPROVER_assume(valid_slot(s));
        sum+=s->bytes;
        if(s->len){pending+=s->pending;admins+=s->admin;}
        before[i]=*s;
    }
    __CPROVER_assume(sum<=PARITY_MAX_AGGREGATE_BYTES);
    __CPROVER_assume(pending<=PARITY_MAX_PENDING);
    __CPROVER_assume(admins<=PARITY_MAX_ADMIN);
    parity_total_bytes=sum;
    char id[81];
    for(unsigned j=0;j<sizeof(id);++j) id[j]=nondet_char();
    size_t n=nondet_size(); unsigned admin=nondet_unsigned();
    uint64_t amount=nondet_uint64();
    unsigned op=nondet_unsigned(); __CPROVER_assume(op<=4);
    /* Independent specification of the first matching/empty slot. The
       reverse scan deliberately differs from the forward production scans. */
    int found=-1, empty=-1;
    for(int j=PARITY_MAX_CLIENTS-1;j>=0;--j){
        if(!before[j].len)empty=j;
        if(n>0 && n<=80 && before[j].len==n && !memcmp(before[j].id,id,n))found=j;
    }
    __CPROVER_assert(parity_find(id,n)==found,"lookup selects first matching ID");
    int selected=-1; unsigned result=0, expected=0;
    uint64_t expected_total=sum;
    if(op==0){
        expected=(n>0 && n<=80 && found<0 && empty>=0 &&
                  pending<PARITY_MAX_PENDING && (!admin || admins<PARITY_MAX_ADMIN));
        result=parity_reserve(id,n,admin);
        __CPROVER_assert(result==expected,"reserve return contract");
        if(expected)selected=empty;
    } else if(op==1){
        parity_auth(id,n); selected=found;
    } else if(op==2){
        /* Addition expressed without overflow in the precondition. */
        expected=(found>=0 && amount<=PARITY_MAX_STREAM_BYTES-before[found].bytes &&
                  amount<=PARITY_MAX_AGGREGATE_BYTES-sum);
        result=parity_charge(id,n,amount);
        __CPROVER_assert(result==expected,"charge return contract");
        if(expected){selected=found;expected_total=sum+amount;}
    } else if(op==3){
        parity_uncharge(id,n,amount);
        if(found>=0 && amount<=before[found].bytes){selected=found;expected_total=sum-amount;}
    } else {
        parity_release(id,n);selected=found;
        if(found>=0)expected_total=sum-before[found].bytes;
    }
    __CPROVER_assert(parity_total_bytes==expected_total,"operation total delta");
    /* Universal frame condition through a nondeterministic witness index. */
    unsigned witness=nondet_unsigned();__CPROVER_assume(witness<PARITY_MAX_CLIENTS);
    struct parity_slot *s=&parity_slots[witness];
    struct parity_slot *old=&before[witness];
    if((int)witness!=selected){
        __CPROVER_assert(same_slot(s,old),"unrelated slot unchanged");
    } else if(op==0){
        __CPROVER_assert(s->len==n && s->admin==!!admin && s->pending==1 && s->bytes==0,
                         "reserve selected slot fields");
        __CPROVER_assert(!memcmp(s->id,id,n),"reserve copies exact ID");
    } else if(op==4){
        __CPROVER_assert(s->len==0 && s->admin==0 && s->pending==0 && s->bytes==0,
                         "release clears selected slot");
    } else {
        __CPROVER_assert(s->len==old->len && s->admin==old->admin &&
                         !memcmp(s->id,old->id,sizeof(s->id)),"selected slot identity preserved");
        __CPROVER_assert(s->pending==(op==1?0:old->pending),"selected pending transition");
        __CPROVER_assert(s->bytes==(op==2?old->bytes+amount:op==3?old->bytes-amount:old->bytes),
                         "selected byte transition");
    }
    assert_valid_state();
    return 0;
}
'''


def generate_harness(limits, ledger):
    macros='\n'.join('#define PARITY_'+k+' '+str(v)+('ull' if 'BYTES' in k else '') for k,v in limits.items())
    return '#include <stdint.h>\n#include <stddef.h>\n#include <string.h>\n'+macros+'\n'+ledger+'\n'+HARNESS


SCRIPT=r'''set -eu
checker=$1
if ! command -v "$checker" >/dev/null 2>&1; then echo CBMC_NOT_FOUND >&2; exit 127; fi
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/ledger_harness.c"
cd "$work"
"$checker" ledger_harness.c --json-ui --bounds-check --pointer-check --signed-overflow-check --unsigned-overflow-check --div-by-zero-check --unwind 83 --unwinding-assertions
'''


def check(path,folder,args):
    try:
        backend = {'backend': 'EXPLICIT_LOCAL_CBMC', 'checker': args.cbmc}
        if args.cbmc == 'auto':
            pin = cbmc_container.load_pin(getattr(args, 'project_root', cbmc_container.ROOT))
            backend = {'backend': 'PINNED_DOCKER_CBMC', **pin}
            result = cbmc_container.run(args.docker, pin, SCRIPT, args.timeout, path.read_bytes())
        elif args.wsl:
            result=native._wsl(SCRIPT,args.cbmc,source=path.read_bytes(),timeout=args.timeout)
        else:
            raw=subprocess.run(['sh','-c',SCRIPT,'seh-cbmc',args.cbmc],input=path.read_bytes(),capture_output=True,timeout=args.timeout,check=False)
            result=subprocess.CompletedProcess(raw.args,raw.returncode,native._decode(raw.stdout),native._decode(raw.stderr))
        output=without_launcher_warning(result.stdout,wsl=args.wsl and args.cbmc != 'auto')
        error=without_launcher_warning(result.stderr,wsl=args.wsl and args.cbmc != 'auto')
        (folder/'cbmc.json').write_bytes(output.encode('utf-8'))
        if result.returncode==127:return {'status':'UNAVAILABLE','error':error}
        try: events=json.loads(output)
        except ValueError:return {'status':'FAILED_OR_INCOMPLETE','exit':result.returncode,'stderr':error[-4000:]}
        results=[p for e in events for p in e.get('result',[])]
        statuses=[e['cProverStatus'] for e in events if 'cProverStatus' in e]
        required=('exact aggregate conservation','reserve return contract','charge return contract','unrelated slot unchanged','lookup selects first matching ID','operation total delta','aggregate byte capacity')
        # A successful tool exit must include the actual contract inventory;
        # missing assertions or skipped unwinding cannot count as success.
        valid=(result.returncode==0 and statuses==['success'] and bool(results) and
               all(p.get('status')=='SUCCESS' for p in results) and
               all(any(term in p.get('description','') for p in results) for term in required) and
               any('unwind' in p.get('description','').lower() or 'unwind' in p.get('property','').lower() for p in results))
        return {'status':'VERIFIED_CONCRETE_SERIAL_LEDGER' if valid else 'FAILED_OR_INCOMPLETE',
                **backend,'exit':result.returncode,'property_count':len(results),'prover_status':statuses,
                'failed_properties':[p for p in results if p.get('status')!='SUCCESS'],'stderr':error[-4000:],
                'assumptions':['valid C input pointers','serialized ledger calls','initial or inductively valid prestate','CBMC and SAT backend correctness','actual caller maps message ownership correctly (not verified)']}
    except (OSError,subprocess.TimeoutExpired,cbmc_container.ContainerError) as exc:
        return {'status':'UNAVAILABLE_OR_TIMEOUT','error':str(exc)}
