"""Arithmetic safety of the *actual* source-pinned SEH C admission ledger.

The selected-slot/rest abstraction is deliberately an overapproximation. It
proves inductive aggregate safety conditional on serialized, correctly selected
updates and the C-to-summary refinement. It is NOT a proof of that refinement,
the scheduler, queue ownership, or the whole service. The executable is unchanged.
"""
from __future__ import annotations

import ast
import hashlib
import re
from pathlib import Path

from .proof_system import ProofError
from .runnable_seh import CONTEXT_PINS, require_pins

LIMIT_NAMES = ('MAX_CLIENTS', 'MAX_PENDING', 'MAX_ADMIN', 'MAX_STREAM_BYTES', 'MAX_AGGREGATE_BYTES')
U64 = 2**64 - 1
U32 = 2**32 - 1
FIELDS = ('a', 'p', 'd', 'b', 'oa', 'op', 'od', 'ob', 'admin', 'amount')


def sha(data):
    return hashlib.sha256(data).hexdigest()


def ledger_source(context):
    """Refuse any unreviewed C change, even one unrelated to the ledger.

    The correspondence of these reviewed arithmetic updates to C is an explicit
    trust assumption. Do not silently regenerate a proof for changed source.
    """
    require_pins(context, CONTEXT_PINS)
    source = (Path(context) / 'parity_effects.c').read_text(encoding='utf-8')
    limits = {}
    for key in LIMIT_NAMES:
        hits = re.findall(r'^#define PARITY_'+key+r' (\d+)(?:ull)?$', source, re.M)
        if len(hits) != 1:
            raise ProofError('ambiguous ledger limit '+key)
        limits[key] = int(hits[0])
    n,p,d,b,t = (limits[key] for key in LIMIT_NAMES)
    if not (0 < p <= n <= 2**31-1 and 0 < d <= n and 0 < b <= t <= U64 and n <= U32):
        raise ProofError('ledger limits outside reviewed C arithmetic domain')
    # Pin the exact function bodies, including all control flow, via the context
    # fingerprint. Also retain their source for independent inspection.
    start = source.index('struct parity_slot {')
    end = source.index('static Term parity_port_run', start)
    text = source[start:end]
    return limits, text


def conj(*xs):
    return ' and '.join('('+x+')' for x in xs)


def disj(*xs):
    return ' or '.join('('+x+')' for x in xs)


def _render(expr, style):
    """A tiny, total formula renderer. Both checkers see the same formula AST."""
    node = ast.parse(expr, mode='eval').body if isinstance(expr,str) else expr
    def r(n):
        if isinstance(n,ast.Name):
            if not re.fullmatch(r'[a-z][a-z0-9_]*',n.id): raise ProofError('invalid variable')
            return n.id
        if isinstance(n,ast.Constant) and type(n.value) is int and n.value>=0:return str(n.value)
        if isinstance(n,ast.BinOp) and type(n.op) in (ast.Add,ast.Sub,ast.Mult):
            if isinstance(n.op,ast.Mult) and not any(isinstance(x,ast.Constant) for x in (n.left,n.right)):
                raise ProofError('nonlinear ledger formula')
            op={ast.Add:'+',ast.Sub:'-',ast.Mult:'*'}[type(n.op)]
            return f'({op} {r(n.left)} {r(n.right)})' if style=='smt' else f'({r(n.left)} {op} {r(n.right)})'
        if isinstance(n,ast.BoolOp):
            op=('and' if isinstance(n.op,ast.And) else 'or') if style=='smt' else ('∧' if isinstance(n.op,ast.And) else '∨')
            parts=[r(x) for x in n.values]
            return '('+op+' '+' '.join(parts)+')' if style=='smt' else '('+(' '+op+' ').join(parts)+')'
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.Not):
            return '(not '+r(n.operand)+')' if style=='smt' else '(¬ '+r(n.operand)+')'
        if isinstance(n,ast.Compare) and len(n.ops)==1:
            op={ast.Eq:'=',ast.NotEq:'distinct' if style=='smt' else '≠',ast.Lt:'<',ast.LtE:'<=' if style=='smt' else '≤',ast.Gt:'>',ast.GtE:'>=' if style=='smt' else '≥'}.get(type(n.ops[0]))
            if op is None:raise ProofError('invalid comparison')
            left,right=r(n.left),r(n.comparators[0])
            return f'({op} {left} {right})' if style=='smt' else f'({left} {op} {right})'
        raise ProofError('unsupported ledger formula: '+ast.dump(n))
    return r(node)


def slot(a,p,d,b,n):
    return conj(f'0 <= {a}',f'{a} <= 1',f'0 <= {p}',f'{p} <= {a}',f'0 <= {d}',f'{d} <= {a}',f'0 <= {b}',f'{b} <= {n} * ({a})')


def global_safe(a,p,d,b,limits):
    n,pc,dc,_,bc=(limits[k] for k in LIMIT_NAMES)
    return conj(f'0 <= {a}',f'{a} <= {n}',f'0 <= {p}',f'{p} <= {a}',f'{p} <= {pc}',f'0 <= {d}',f'{d} <= {a}',f'{d} <= {dc}',f'0 <= {b}',f'{b} <= {bc}')


def semantics(limits):
    n,pc,dc,sc,bc=(limits[k] for k in LIMIT_NAMES)
    old=('a','p','d','b')
    rest=('oa','op','od','ob')
    before=tuple(x+' + '+y for x,y in zip(old,rest))
    view=conj(slot(*old,sc),'0 <= oa',f'oa < {n}','0 <= op','op <= oa','0 <= od','od <= oa','0 <= ob',f'ob <= {sc} * oa','0 <= admin','admin <= 1','0 <= amount',f'amount <= {U64}')
    safe=global_safe(*map(lambda x:'('+x+')',before),limits)
    base=conj(view,safe)
    # These are the reviewed branch conditions and exact C scalar updates.
    # reserve: admin is normalized by !!admin; selected free slot is empty.
    # charge/uncharge: arithmetic is proved representable before interpreting it
    # as mathematical integer arithmetic. Invalid/missing IDs are no-ops.
    transitions={
        'reserve': (conj('a == 0',f'op < {pc}',disj('admin == 0',f'od < {dc}')),('1','1','admin','0')),
        'authenticate': ('a == 1',('a','0','d','b')),
        'charge': (conj('a == 1',f'amount <= {sc} - b',f'amount <= {bc} - (b + ob)'),('a','p','d','b + amount')),
        'uncharge': (conj('a == 1','amount <= b'),('a','p','d','b - amount')),
        'release': ('a == 1',('0','0','0','0')),
        'refusal': ('0 == 0',old),
    }
    obligations={}
    def add(name,pre,post,variables=FIELDS):
        obligations[name]={'variables':variables,'pre':pre,'post':post}
    for name,(guard,after) in transitions.items():
        sums=tuple('('+x+') + '+y for x,y in zip(after,rest))
        post=conj(slot(*map(lambda x:'('+x+')',after),sc),global_safe(*map(lambda x:'('+x+')',sums),limits))
        add(name+'_preserves_ledger',conj(base,guard),post)
    add('charge_c_unsigned_arithmetic',conj(base,transitions['charge'][0]),conj(f'0 <= {sc} - b',f'0 <= {bc} - (b + ob)',f'b + amount <= {U64}',f'b + ob + amount <= {U64}'))
    add('charge_guard_subtractions_defined',base,conj(f'0 <= {sc} - b',f'0 <= {bc} - (b + ob)'))
    add('uncharge_c_unsigned_arithmetic',conj(base,transitions['uncharge'][0]),conj('0 <= b - amount','0 <= b + ob - amount',f'b + ob - amount <= {U64}'))
    add('release_c_unsigned_arithmetic',conj(base,'a == 1'),conj('0 <= b + ob - b',f'b + ob - b <= {U64}'))
    add('empty_slot_has_no_owned_credit',conj(base,'a == 0'),conj('p == 0','d == 0','b == 0'))
    add('reserve_count_arithmetic',conj(base,transitions['reserve'][0]),conj(f'op + 1 <= {U32}',f'od + admin <= {U32}',f'oa + 1 <= {n}'))
    # Prefix scan summary, not a proof that the actual C loop implements it.
    # Invariant: after k entries, the occupied count <= k, and each flag count
    # <= occupied count. The induction step covers every possible next slot.
    scan=('k','count','pend','admins','a','p','d','b')
    pre=conj('0 <= k',f'k < {n}','0 <= count','count <= k','0 <= pend','pend <= count','0 <= admins','admins <= count',slot(*old,sc))
    post=conj('0 <= count + a','count + a <= k + 1','0 <= pend + p','pend + p <= count + a','0 <= admins + d','admins + d <= count + a',f'pend + p <= {U32}',f'admins + d <= {U32}',f'k + 1 <= {2**31-1}')
    add('scan_prefix_step',pre,post,scan)
    return obligations, view, transitions


def smt(obligation):
    decl='\n'.join(f'(declare-const {v} Int)' for v in obligation['variables'])
    return '(set-logic QF_LIA)\n'+decl+'\n(assert '+_render(obligation['pre'],'smt')+')\n(assert (not '+_render(obligation['post'],'smt')+'))\n(check-sat)\n'


def lean(limits, obligations, view, transitions):
    lines=['import Lean','set_option autoImplicit false','set_option maxHeartbeats 4000000','namespace SEHLedger']
    for name,row in obligations.items():
        variables=' '.join(row['variables'])
        lines.append(f'theorem {name} ({variables} : Int) (h : {_render(row["pre"],"lean")}) : {_render(row["post"],"lean")} := by omega')
    # Use exactly the same transition formulas in the arbitrary-history theorem.
    # The abstract global state has four counters; the selected-slot and rest
    # view is existential, so every admitted arithmetic transition is covered.
    fields=('active','pending','admins','total')
    lines+=['structure LedgerState where','  active : Int','  pending : Int','  admins : Int','  total : Int']
    def safe_for(prefix):
        # Renderer accepts identifiers, not projections. Replace whole tokens.
        expr=_render(global_safe('aa','pp','dd','bb',limits),'lean')
        return re.sub(r'\b(aa|pp|dd|bb)\b',lambda m:prefix+'.'+fields[('aa','pp','dd','bb').index(m.group())],expr)
    lines.append('def ledgerSafe (s : LedgerState) : Prop := '+safe_for('s'))
    def equalities(after, prefix):
        names=('aa','pp','dd','bb'); rest=('oa','op','od','ob')
        expr=conj(*(f'{name} == ({value}) + {r}' for name,value,r in zip(names,after,rest)))
        return re.sub(r'\b(aa|pp|dd|bb)\b',lambda m:prefix+'.'+fields[names.index(m.group())],_render(expr,'lean'))
    branches=['('+_render(guard,'lean')+' ∧ '+equalities(after,'t')+')' for guard,after in transitions.values()]
    # Explicitly reduce the initial record projections to typed integer zero.
    # omega can treat unreduced structure projections as independent atoms;
    # the closed base proposition is decidable by kernel computation.
    zero_safe = re.sub(r'\b(aa|pp|dd|bb)\b', '(0 : Int)',
                       _render(global_safe('aa','pp','dd','bb',limits),'lean'))
    lines+=['def ledgerStep (s t : LedgerState) : Prop :=', '  ∃ '+' '.join(FIELDS)+' : Int,', '    '+_render(view,'lean')+' ∧', '    '+equalities(('a','p','d','b'),'s')+' ∧', '    ('+' ∨ '.join(branches)+')',
            'theorem ledger_step_safe (s t : LedgerState) (hs : ledgerSafe s) (h : ledgerStep s t) : ledgerSafe t := by',
            '  unfold ledgerStep at h','  rcases h with ⟨'+', '.join(FIELDS)+', hv, heq, hstep⟩','  unfold ledgerSafe at hs ⊢',
            '  rcases hstep with h1 | h2 | h3 | h4 | h5 | h6 <;> omega',
            'inductive Reachable : LedgerState → Prop where','  | initial : Reachable ⟨0, 0, 0, 0⟩','  | advance {s t : LedgerState} : Reachable s → ledgerStep s t → Reachable t',
            'theorem ledger_reachable_safe {s : LedgerState} (h : Reachable s) : ledgerSafe s := by','  induction h with', '  | initial =>', '      change '+zero_safe, '      decide', '  | @advance previous next hreach hstep ih =>', '      exact ledger_step_safe previous next ih hstep',
            '#print axioms ledger_reachable_safe','end SEHLedger']
    return '\n'.join(lines)+'\n'


def generate(context, folder):
    limits, source=ledger_source(context)
    obligations,view,transitions=semantics(limits)
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=False)
    from .service_ledger_cbmc import generate_harness
    from .service_ledger_decomposition import generate_cases, COMPOSITION
    files={'Ledger.lean':lean(limits,obligations,view,transitions),'ledger.c':source,
           'ledger_harness.c':generate_harness(limits,source)}
    files.update({name+'.smt2':smt(row) for name,row in obligations.items()})
    files.update({'cutpoint-'+name+'.c':code for name,code in generate_cases(limits,source).items()})
    for name,data in files.items():(folder/name).write_bytes(data.encode('utf-8'))
    return {'scope':'SOURCE_PINNED_C_LEDGER_SUMMARY_ARITHMETIC_AND_ABSTRACT_HISTORY',
            'composition':COMPOSITION,'limits':limits,'obligations':list(obligations),'files':{name:sha(data.encode('utf-8')) for name,data in files.items()},
            'assumptions':['actual C operations refine the selected-slot/rest summary','all ledger calls are serialized on the IO loop','lookups select the unique intended active ID and reserve selects an empty slot','memcpy and memset have their declared C semantics','byte credit corresponds to actual queued and in-flight payload ownership'],
            'not_proved':['C control-flow and heap refinement','scheduler serialization','ID uniqueness over reconnects','actual queue ownership','foreign effects','whole-service correctness']}
