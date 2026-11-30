"""Source-pinned C ledger verification and retained monolithic reference.

The active checker verifies local cutpoints; see service_ledger_decomposition
for the reviewed composition rule. The former full-array harness is retained
for audit, not sent to CBMC. No change to the native service is made.
"""
from __future__ import annotations

import json
import hashlib
from pathlib import Path
import subprocess
import time

from . import native_execution as native, cbmc_container
from .proof_gate import without_launcher_warning
from .proof_system import ProofError
from .service_ledger_decomposition import CASES, REQUIRED, LIMITS, generate_cases, COMPOSITION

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
#ifdef LEDGER_OPERATION
    const unsigned op=LEDGER_OPERATION;
#else
    unsigned op=nondet_unsigned(); __CPROVER_assume(op<=4);
#endif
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


OPERATIONS = ('reserve', 'authenticate', 'charge', 'uncharge', 'release')
ASSUMPTIONS = ['input ID is readable for valid lengths and disjoint from ledger storage', 'serialized ledger calls',
               'initial or inductively valid prestate', 'CBMC and SAT backend correctness',
               'actual caller maps message ownership correctly (not verified)']


def classify(result, output, error, required):
    detail = {'exit': result.returncode, 'stderr': error[-4000:]}
    if 'CBMC_CONTAINER_OOM_KILLED' in error:
        return {'status': 'RESOURCE_EXHAUSTED', **detail}
    if result.returncode in (137, 143):
        return {'status': 'CHECKER_TERMINATED', **detail}
    if result.returncode in (125, 126, 127):
        return {'status': 'UNAVAILABLE', 'error': error[-4000:], **detail}
    try:
        events = json.loads(output)
        if not isinstance(events, list) or not all(isinstance(e, dict) for e in events):
            raise ValueError('expected JSON event array')
        if any(not isinstance(e['result'], list) for e in events if 'result' in e):
            raise ValueError('expected property result array')
        results = [p for e in events for p in e.get('result', [])]
        if not all(isinstance(p, dict) and isinstance(p.get('description'), str)
                   and isinstance(p.get('status'), str)
                   and isinstance(p.get('property', ''), str) for p in results):
            raise ValueError('invalid property record')
        statuses = [e['cProverStatus'] for e in events if 'cProverStatus' in e]
    except (ValueError, TypeError, AttributeError, KeyError) as exc:
        return {'status': 'FAILED_OR_INCOMPLETE', **detail,
                'rejection_reasons': ['INVALID_CHECKER_JSON'], 'parse_error': str(exc)}

    def is_unwind(p):
        return ('unwind' in p['description'].lower() or
                'unwind' in p.get('property', '').lower())

    failed = [p for p in results if p['status'] != 'SUCCESS']
    present = {p['description'] for p in results}
    missing = [term for term in required if term not in present]
    unwind = [p for p in results if is_unwind(p)]
    reasons = []
    if result.returncode != 0:
        reasons.append('NONZERO_CHECKER_EXIT')
    if statuses != ['success']:
        reasons.append('PROVER_NOT_SUCCESS')
    if not results:
        reasons.append('NO_PROPERTY_RESULTS')
    if failed:
        reasons.append('NON_SUCCESS_PROPERTY')
    if missing:
        reasons.append('MISSING_REQUIRED_PROPERTY')
    # SCRIPT always enables --unwinding-assertions. CBMC may finish a loop
    # by constant propagation before it needs a separate unwinding property.
    # The existence of an unwind-labelled JSON row is not a completeness
    # criterion. Every emitted check must still succeed, including unwind
    # checks, and every named contract assertion must still be present.
    unwind_failed = any(p['status'] == 'FAILURE' and is_unwind(p) for p in failed)
    rejected = (result.returncode == 10 and statuses == ['failure'] and
                any(p['status'] == 'FAILURE' for p in failed) and not unwind_failed)
    return {'status': 'VERIFIED_CONCRETE_SERIAL_LEDGER' if not reasons else
            ('UNWIND_INCOMPLETE' if unwind_failed else
             'PROPERTY_REJECTED' if rejected else 'FAILED_OR_INCOMPLETE'),
            **detail, 'property_count': len(results), 'prover_status': statuses,
            'failed_properties': failed, 'missing_required_properties': missing,
            'unwind_property_count': len(unwind), 'rejection_reasons': reasons,
            'property_descriptions': sorted(present)}


def checkpoint(folder, report):
    dest=folder/'cbmc-progress.json'
    temporary=dest.with_suffix('.tmp')
    temporary.write_text(json.dumps(report,indent=2),encoding='utf-8')
    temporary.replace(dest)


def check(path,folder,args):
    """Check each source-pinned local obligation, with reviewed induction cuts.

    Do not relabel local proofs as a kernel-checked whole C refinement.
    """
    backend = {'backend':'EXPLICIT_LOCAL_CBMC','checker':args.cbmc}
    budget = min(args.timeout, getattr(args, 'cbmc_timeout', 300))
    memory = getattr(args, 'cbmc_memory_mb', 4096)
    cpus = getattr(args, 'cbmc_cpus', 2.0)
    cases = {}
    report = {'status':'NOT_RUN','cases':cases,'assumptions':ASSUMPTIONS,
              'composition':COMPOSITION,'unwind_policy':{'bound':83,'assertions_enabled':True,
                         'explicit_property_row_required':False},'limits':{'memory_mb':memory,'cpus':cpus,'per_case_timeout':budget,'total_timeout':args.timeout,
                        'enforced_by_docker':args.cbmc=='auto'}}
    deadline = time.monotonic() + args.timeout
    try:
        if args.cbmc=='auto':
            pin=cbmc_container.load_pin(getattr(args,'project_root',cbmc_container.ROOT))
            backend={'backend':'PINNED_DOCKER_CBMC',**pin}
        report.update(backend)
        # Reconstruct the exact cutpoint inventory from the pinned source.
        # Never accept caller-supplied arbitrary harnesses or stale artifacts.
        plan=generate_cases(LIMITS,(folder/'ledger.c').read_bytes().decode('utf-8'))
        for name in CASES:
            source=plan[name].encode('utf-8')
            if (folder/f'cutpoint-{name}.c').read_bytes()!=source:
                raise ProofError('cutpoint source differs from generated inventory: '+name)
        for name in CASES:
            remaining=min(budget,deadline-time.monotonic())
            if remaining<=0:
                report['status']='TIMEOUT';break
            print('SEH_VERIFY CBMC_OPERATION',name,'BEGIN',flush=True)
            source=plan[name].encode('utf-8')
            (folder/f'cbmc-{name}.c').write_bytes(source)
            required=REQUIRED[name]
            try:
                if args.cbmc=='auto':
                    result=cbmc_container.run(args.docker,pin,SCRIPT,remaining,source,memory_mb=memory,cpus=cpus)
                elif args.wsl:
                    result=native._wsl(SCRIPT,args.cbmc,source=source,timeout=remaining)
                else:
                    raw=subprocess.run(['sh','-c',SCRIPT,'seh-cbmc',args.cbmc],input=source,capture_output=True,timeout=remaining,check=False)
                    result=subprocess.CompletedProcess(raw.args,raw.returncode,native._decode(raw.stdout),native._decode(raw.stderr))
                output=without_launcher_warning(result.stdout,wsl=args.wsl and args.cbmc!='auto')
                error=without_launcher_warning(result.stderr,wsl=args.wsl and args.cbmc!='auto')
                (folder/f'cbmc-{name}.json').write_bytes(output.encode('utf-8'))
                row=classify(result,output,error,required)
                if row['status']=='VERIFIED_CONCRETE_SERIAL_LEDGER':
                    row['status']='VERIFIED_LOCAL_C_OBLIGATION'
                row['checker_output_sha256']=hashlib.sha256(output.encode('utf-8')).hexdigest()
            except subprocess.TimeoutExpired as exc:
                row={'status':'TIMEOUT','error':str(exc),'cleanup_notes':getattr(exc,'__notes__',[])}
            except (OSError,cbmc_container.ContainerError) as exc:
                row={'status':'INFRASTRUCTURE_FAILURE','error':str(exc)}
            row['source_sha256']=hashlib.sha256(source).hexdigest()
            cases[name]=row
            report['status']=row['status']
            checkpoint(folder,report)
            print('SEH_VERIFY CBMC_OPERATION',name,row['status'],flush=True)
            if row['status']!='VERIFIED_LOCAL_C_OBLIGATION':
                if row.get('rejection_reasons'):
                    print('SEH_VERIFY CBMC_REJECTION',name,json.dumps({
                        'reasons':row['rejection_reasons'],
                        'missing_required_properties':row.get('missing_required_properties',[]),
                        'unwind_property_count':row.get('unwind_property_count'),
                    }),flush=True)
                break
    except ProofError as exc:
        report.update(status='PROOF_INPUT_REFUSED',error=str(exc))
    except (OSError,cbmc_container.ContainerError) as exc:
        report.update(status='INFRASTRUCTURE_FAILURE',error=str(exc))
    if len(cases)==len(CASES) and all(row['status']=='VERIFIED_LOCAL_C_OBLIGATION' for row in cases.values()):
        report['status']='VERIFIED_CUTPOINTS_REVIEWED_COMPOSITION'
    elif report['status']=='VERIFIED_LOCAL_C_OBLIGATION':
        report['status']='FAILED_OR_INCOMPLETE'
    report['not_run']=[name for name in CASES if name not in cases]
    checkpoint(folder,report)
    return report
