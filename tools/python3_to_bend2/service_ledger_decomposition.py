"""Reviewed cutpoint decomposition of the exact pinned C ledger.

Local checks use the original branch/update text, projecting just the selected
array element to a scalar record. Prefix invariants justify the scan cuts.
This is a source-specific proof rule, not a verified general C transformation.
The mapping and composition argument remain explicit trusted review evidence.
"""
from __future__ import annotations

import hashlib
from .proof_system import ProofError

SOURCE_SHA = '32cfaf8cefe444209e183b83c5cdd2678dd179e5cdd5ad241f7b24566c2eb799'
LIMITS = dict(MAX_CLIENTS=64, MAX_PENDING=16, MAX_ADMIN=8,
              MAX_STREAM_BYTES=2097152, MAX_AGGREGATE_BYTES=8388608)
CASES = ('initial', 'lookup_step', 'reserve_scan', 'reserve', 'authenticate', 'charge', 'uncharge', 'release')

COMPOSITION = {
    'scope': 'SOURCE_PINNED_CUTPOINTS_REVIEWED_COMPOSITION',
    'domain': 'all 64 slots, arbitrary valid records, arbitrary ID bytes and lengths, arbitrary unsigned admin and uint64 credit',
    'lookup': 'At prefix k with no earlier match, the exact guard and body either return k on a match or advance to k+1. At k=64 the original return -1 establishes absence. Invalid lengths return -1 before reading the array. The loop increments by one, starts at zero, and has no writes.',
    'reserve_scan': 'Initially zero counts and free_slot=-1. The exact loop body adds the occupied record flags or retains/selects the first empty index. Induction on k=0..64 yields exact counts and first empty index, including full-array refusal. No scan writes any record.',
    'projection': 'After lookup/scan, all original writes are to the selected record or parity_total_bytes. Replacing the single selected array lvalue by a scalar record preserves the read/write semantics for that record; all other records are untouched by the exact syntax. The lookup result and scan summaries are the only abstracted calls/control flow.',
    'aggregation': 'Choose the actual selected record (or any witness for refusal); rest is the sum over the other 63 valid records. Local postconditions prove exact selected fields, total delta, capacity and conservation with unchanged rest. Initial zero state and induction over serialized calls cover arbitrary histories. The independently checked Lean abstract history theorem establishes the corresponding scalar safety invariant.',
    'not_kernel_checked': ['C cutpoint projection and induction/composition rule', 'caller serialization', 'ID uniqueness across sessions', 'payload ownership correspondence', 'native compiler semantic preservation'],
}

PREAMBLE = r'''
extern unsigned nondet_unsigned(void);
extern int nondet_int(void);
extern size_t nondet_size(void);
extern uint64_t nondet_uint64(void);
extern char nondet_char(void);
extern void __CPROVER_assume(_Bool);
extern void __CPROVER_assert(_Bool, const char *);
#define A(x) __CPROVER_assume(x)
#define P(x,desc) __CPROVER_assert((x),desc)
'''

VALID = r'''
static _Bool valid(struct parity_slot s) {
    return s.len<=80 && s.admin<=1 && s.pending<=1 &&
        s.bytes<=PARITY_MAX_STREAM_BYTES &&
        (s.len || (!s.admin && !s.pending && !s.bytes));
}
static struct parity_slot arbitrary_slot(void) {
    struct parity_slot s;
    s.len=nondet_size(); s.admin=nondet_unsigned();
    s.pending=nondet_unsigned(); s.bytes=nondet_uint64();
    for(unsigned j=0;j<sizeof(s.id);++j)s.id[j]=nondet_char();
    A(valid(s)); return s;
}
static void arbitrary_id(char id[81]) {
    for(unsigned j=0;j<81;++j)id[j]=nondet_char();
}
'''

UPDATE_PRE = r'''
static struct parity_slot selected;
static uint64_t parity_total_bytes;
static int found;
static int parity_find(const char *id,size_t n){(void)id;(void)n;return found;}
'''

UPDATE_MAIN = r'''
int main(void){
    selected=arbitrary_slot();
    struct parity_slot old=selected;
    char id[81];arbitrary_id(id);
    size_t n=nondet_size(); unsigned admin=nondet_unsigned(); uint64_t amount=nondet_uint64();
    unsigned ra=nondet_unsigned(),rp=nondet_unsigned(),rd=nondet_unsigned();
    uint64_t rb=nondet_uint64();
    A(ra<PARITY_MAX_CLIENTS); A(rp<=ra && rd<=ra);
    A(rb<=PARITY_MAX_STREAM_BYTES*ra);
    unsigned a=ra+(old.len!=0),p=rp+old.pending,d=rd+old.admin;
    uint64_t total=rb+old.bytes;
    A(p<=PARITY_MAX_PENDING && d<=PARITY_MAX_ADMIN && total<=PARITY_MAX_AGGREGATE_BYTES);
    parity_total_bytes=total;
    found=nondet_int(); A(found>=-1 && found<PARITY_MAX_CLIENTS);
    A((n>0 && n<=80) || found==-1);
    unsigned byte=nondet_unsigned();A(byte<sizeof(old.id));
    (void)a;(void)p;(void)d;(void)admin;(void)amount;
    _Bool changes=0;
    struct parity_slot expected=old;
    uint64_t expected_total=total;
    OPERATION
    P(selected.len==expected.len && selected.admin==expected.admin &&
      selected.pending==expected.pending && selected.bytes==expected.bytes,"selected scalar fields exact");
    P(selected.id[byte]==expected.id[byte],"all selected ID bytes exact");
    if(!changes){
        P(selected.len==old.len && selected.admin==old.admin && selected.pending==old.pending &&
          selected.bytes==old.bytes && selected.id[byte]==old.id[byte],"refusal is unchanged");
    }
    P(parity_total_bytes==expected_total,"exact total delta");
    P(valid(selected),"selected slot valid");
    P(ra+(selected.len!=0)<=PARITY_MAX_CLIENTS,"full admission capacity");
    P(rp+selected.pending<=PARITY_MAX_PENDING,"full pending capacity");
    P(rd+selected.admin<=PARITY_MAX_ADMIN,"full admin capacity");
    P(rb+selected.bytes<=PARITY_MAX_AGGREGATE_BYTES,"full byte capacity");
    P(parity_total_bytes==rb+selected.bytes,"exact aggregate conservation");
    return 0;
}
'''

OPERATIONS = {
    'reserve': r'''
    scan_pending=p;scan_admins=d;scan_free=nondet_int();
    A(scan_free>=-1 && scan_free<PARITY_MAX_CLIENTS);
    A((scan_free<0)==(a==PARITY_MAX_CLIENTS));
    A(scan_free<0 || old.len==0);
    changes=n>0 && n<=80 && found<0 && scan_free>=0 &&
        p<PARITY_MAX_PENDING && (!admin || d<PARITY_MAX_ADMIN);
    unsigned result=parity_reserve(id,n,admin);
    P(result==changes,"reserve return exact");
    if(changes){expected.len=n;expected.admin=!!admin;expected.pending=1;
        if(byte<n)expected.id[byte]=id[byte];}
''',
    'authenticate': r'''
    A(found<0 || old.len==n);
    changes=found>=0;
    parity_auth(id,n);
    if(changes)expected.pending=0;
''',
    'charge': r'''
    A(found<0 || old.len==n);
    changes=found>=0 && amount<=PARITY_MAX_STREAM_BYTES-old.bytes &&
        amount<=PARITY_MAX_AGGREGATE_BYTES-total;
    unsigned result=parity_charge(id,n,amount);
    P(result==changes,"charge return exact");
    if(changes){expected.bytes+=amount;expected_total+=amount;}
''',
    'uncharge': r'''
    A(found<0 || old.len==n);
    changes=found>=0 && amount<=old.bytes;
    parity_uncharge(id,n,amount);
    if(changes){expected.bytes-=amount;expected_total-=amount;}
''',
    'release': r'''
    A(found<0 || old.len==n);
    changes=found>=0;
    parity_release(id,n);
    if(changes){expected.len=0;expected.admin=0;expected.pending=0;expected.bytes=0;
        expected.id[byte]=0;expected_total-=old.bytes;}
''',
}

COMMON_REQUIRED = ('selected scalar fields exact','all selected ID bytes exact','refusal is unchanged',
                   'exact total delta','selected slot valid','full admission capacity','full pending capacity',
                   'full admin capacity','full byte capacity','exact aggregate conservation')
REQUIRED = {
    'initial': ('zero initial record','zero initial total'),
    'lookup_step': ('lookup exact step or invalid length','lookup record unchanged'),
    'reserve_scan': ('scan base','scan exact pending','scan exact admin','scan first empty','scan prefix bounds','scan record unchanged'),
    **{name:COMMON_REQUIRED+((name+' return exact',) if name in ('reserve','charge') else ()) for name in OPERATIONS},
}


def _replace(text, old, new):
    if text.count(old)!=1:raise ProofError('ambiguous ledger cutpoint: '+old)
    return text.replace(old,new,1)


def generate_cases(limits, source):
    # A review of the precise generated C, not of a similar handwritten model.
    if limits!=LIMITS or hashlib.sha256(source.encode()).hexdigest()!=SOURCE_SHA:
        raise ProofError('unreviewed concrete ledger decomposition input')
    starts=['static int parity_find','static unsigned parity_reserve','static void parity_auth',
            'static unsigned parity_charge','static void parity_uncharge','static void parity_release']
    positions=[source.index(s) for s in starts]+[len(source)]
    declarations=source[:positions[0]]
    find,reserve,auth,charge,uncharge,release=[source[a:b] for a,b in zip(positions,positions[1:])]
    struct=declarations.split('static struct parity_slot parity_slots')[0]
    macros='\n'.join('#define PARITY_'+k+' '+str(v)+('ull' if 'BYTES' in k else '') for k,v in limits.items())
    base='#include <stdint.h>\n#include <stddef.h>\n#include <string.h>\n'+macros+'\n'+PREAMBLE
    init=base+declarations+r'''
int main(void){
    unsigned i=nondet_unsigned(),j=nondet_unsigned();
    A(i<PARITY_MAX_CLIENTS && j<sizeof(parity_slots[i].id));
    P(!parity_slots[i].len && !parity_slots[i].admin && !parity_slots[i].pending &&
      !parity_slots[i].bytes && !parity_slots[i].id[j],"zero initial record");
    P(!parity_total_bytes,"zero initial total");return 0;
}
'''
    # Cut at the original loop header, using arbitrary i and its actual record.
    step=_replace(find,'static int parity_find(const char *id,size_t n)',
                  'static int lookup_step(const char *id,size_t n,int i,struct parity_slot *slot)')
    step=_replace(step,'for(int i=0;i<PARITY_MAX_CLIENTS;i++)','')
    step=step.replace('parity_slots[i]','(*slot)')
    lookup=base+struct+VALID+step+r'''
int main(void){
    struct parity_slot s=arbitrary_slot(),old=s;
    char id[81];arbitrary_id(id);size_t n=nondet_size();
    int i=nondet_int();A(i>=0 && i<PARITY_MAX_CLIENTS);
    unsigned byte=nondet_unsigned();A(byte<sizeof(s.id));
    _Bool match=n>0 && n<=80 && old.len==n;
    for(unsigned j=0;j<80;++j)if(j<n && old.id[j]!=id[j])match=0;
    int got=lookup_step(id,n,i,&s);
    P(got==(match?i:-1),"lookup exact step or invalid length");
    P(s.len==old.len && s.admin==old.admin && s.pending==old.pending &&
      s.bytes==old.bytes && s.id[byte]==old.id[byte],"lookup record unchanged");return 0;
}
'''
    init_text='unsigned pending=0,admins=0;int free_slot=-1;'
    loop_header='for(int i=0;i<PARITY_MAX_CLIENTS;i++){' 
    start=reserve.index(loop_header);end=reserve.index('\n    }',start)+len('\n    }')
    loop=reserve[start:end]
    body=loop[len(loop_header):-len('\n    }')].replace('parity_slots[i]','s')
    scan=base+struct+VALID+r'''
int main(void){
    INIT
    P(!pending && !admins && free_slot==-1,"scan base");
    int i=nondet_int(); A(i>=0 && i<PARITY_MAX_CLIENTS);
    unsigned active=nondet_unsigned();A(active<=(unsigned)i);
    pending=nondet_unsigned();admins=nondet_unsigned();free_slot=nondet_int();
    A(pending<=active && admins<=active);
    A(free_slot>=-1 && free_slot<i);A((free_slot<0)==(active==(unsigned)i));
    unsigned oldp=pending,oldd=admins;int oldfree=free_slot;
    struct parity_slot s=arbitrary_slot(),old=s;
    unsigned byte=nondet_unsigned();A(byte<sizeof(s.id));
    BODY
    P(pending==oldp+(old.len?old.pending:0),"scan exact pending");
    P(admins==oldd+(old.len?old.admin:0),"scan exact admin");
    P(free_slot==(oldfree<0 && !old.len?i:oldfree),"scan first empty");
    unsigned next=active+(old.len!=0);
    P(next<=(unsigned)i+1 && pending<=next && admins<=next &&
      free_slot>=-1 && free_slot<=i && ((free_slot<0)==(next==(unsigned)i+1)),"scan prefix bounds");
    P(s.len==old.len && s.admin==old.admin && s.pending==old.pending &&
      s.bytes==old.bytes && s.id[byte]==old.id[byte],"scan record unchanged");return 0;
}
'''.replace('INIT',init_text).replace('BODY',body)
    reserve=_replace(reserve,loop,'pending=scan_pending;admins=scan_admins;free_slot=scan_free;')
    functions={'reserve':reserve,'authenticate':auth,'charge':charge,'uncharge':uncharge,'release':release}
    cases={'initial':init,'lookup_step':lookup,'reserve_scan':scan}
    for name,fn in functions.items():
        # The only array lvalues remaining after the cuts refer to the one
        # index returned by the scan. No other record can be read or written.
        fn=fn.replace('parity_slots[free_slot]','selected').replace('parity_slots[i]','selected')
        if 'parity_slots' in fn:raise ProofError('unexpected array access in '+name)
        extra='static unsigned scan_pending,scan_admins;static int scan_free;\n' if name=='reserve' else ''
        cases[name]=base+struct+VALID+UPDATE_PRE+extra+fn+UPDATE_MAIN.replace('OPERATION',OPERATIONS[name])
    return cases
