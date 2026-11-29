"""Generate base/closure laws for application-neutral finite transition systems.

Each component of the next state must be an executable Python function in the
same checked source. State and event fields are Bool in this version: the
kernel's case split is exhaustive, not a bounded sequence simulation. By
induction on history length, a valid initial state and closure imply the
invariant for every finite sequence of modeled events. The history induction
is a mathematical consequence of the checked obligations, not a separate
kernel theorem about arbitrary Python threads, databases, or foreign calls.
"""
from __future__ import annotations
import ast
from dataclasses import dataclass
import re

from .proof_system import ProofError, parse
from .proof_operations import Lowerer, is_marker
from .proof_linked import LinkedLowerer, is_linked


@dataclass(frozen=True)
class TransitionSpec:
    name: str
    state: tuple[str,...]
    events: tuple[str,...]
    initial: tuple[bool,...]
    invariant: str
    next_state: tuple[str,...]
    # These are declared, nondeterministic input boundaries, not implementation
    # contracts proven about an external library. Every Bool outcome is covered.
    external_inputs: tuple[str,...] = ()


def generate(source: str, spec: TransitionSpec):
    """Return source with generated proof laws and explicit model provenance."""
    def need(ok,msg):
        if not ok: raise ProofError('transition specification: '+msg)
    names=(spec.name,*spec.state,*spec.events,spec.invariant,*spec.next_state)
    need(all(type(n) is str and re.fullmatch('[a-zA-Z][a-zA-Z0-9_]*',n) for n in names),'invalid identifier')
    need(bool(spec.state) and len(spec.state)+len(spec.events)<=8,'1..8 Boolean state/event fields required')
    need(len(set(spec.state+spec.events))==len(spec.state)+len(spec.events),'duplicate state/event names')
    need(len(spec.initial)==len(spec.next_state)==len(spec.state) and all(type(v) is bool for v in spec.initial),'initial/transition arity')
    need(len(set(spec.external_inputs))==len(spec.external_inputs) and set(spec.external_inputs)<=set(spec.events),'external inputs must be declared event fields')
    need(not is_linked(source),'generate laws in an individual source module before linking')
    lower=Lowerer(source).lower() if is_marker(source) else source
    book=parse(lower); fs={f.name:f for f in book.functions}; laws={l.name for l in book.laws}
    need(spec.invariant in fs and fs[spec.invariant].params==tuple((n,'Bool') for n in spec.state) and fs[spec.invariant].result=='Bool','invariant signature must match state exactly')
    params=tuple((n,'Bool') for n in spec.state+spec.events)
    for f in spec.next_state:
        need(f in fs and fs[f].params==params and fs[f].result=='Bool','next-state signature mismatch: '+f)
    base='transition_'+spec.name+'_base'; closure='transition_'+spec.name+'_closure'
    need(not ({base,closure}&(set(fs)|laws)),'generated law collision')
    args=', '.join(n for n,_ in params); types=', '.join(n+': bool' for n,_ in params)
    nextargs=', '.join(f+'('+args+')' for f in spec.next_state)
    initial=', '.join(str(v) for v in spec.initial); state=', '.join(spec.state)
    result=source.rstrip()+f'\n\n@theorem\ndef {base}():\n    prove({spec.invariant}({initial}))\n\n@theorem\ndef {closure}({types}):\n    assume({spec.invariant}({state}))\n    prove({spec.invariant}({nextargs}))\n'
    return result, {'name':spec.name,'state':list(spec.state),'events':list(spec.events),'initial':list(spec.initial),'invariant':spec.invariant,'next_state':list(spec.next_state),'base_law':base,'closure_law':closure,'step_vectors':2**len(params),'external_inputs':list(spec.external_inputs),'scope':'ALL_FINITE_HISTORIES_OF_EXPLICIT_BOOLEAN_TRANSITION_MODEL','history_induction':'META_THEOREM_FROM_KERNEL_BASE_AND_CLOSURE_NOT_SEPARATE_KERNEL_HISTORY_THEOREM','external_implementation_correspondence':'NOT_ESTABLISHED','scheduler_or_transaction_refinement':'NOT_ESTABLISHED'}


def load_spec(path):
    """Read a declarative repository-owned JSON specification, never eval it."""
    import json
    from pathlib import Path
    raw=json.loads(Path(path).read_bytes().decode('utf-8'))
    required={'name','state','events','initial','invariant','next_state'}
    if type(raw) is not dict or not required<=raw.keys() or set(raw)-required-{'external_inputs'}:
        raise ProofError('transition specification: invalid fields')
    for key in ('state','events','initial','next_state','external_inputs'):
        if key in raw:
            if type(raw[key]) is not list: raise ProofError('transition specification: expected list '+key)
            raw[key]=tuple(raw[key])
    return TransitionSpec(**raw)
