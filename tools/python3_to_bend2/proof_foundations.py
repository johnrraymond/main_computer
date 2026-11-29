"""One cumulative compiler-foundations acceptance inventory.

No SEH or Stable Hub theorem additions. Concurrency, effect and durability
examples are explicit transition models; they do not certify live services.
"""
from __future__ import annotations
from dataclasses import asdict
from pathlib import Path

from .proof_linked import envelope, snapshot, unpack
from .proof_transitions import TransitionSpec, generate
from .proof_system import ProofError

EXAMPLES=Path(__file__).with_name('proof_examples')/'foundations'
SPECS=(
    TransitionSpec('exclusive_lock',('left','right'),('actor_left','acquire','cancel'),(False,False),'exclusive',('next_left','next_right')),
    TransitionSpec('atomic_transaction',('debited','credited','receipt'),('request','committed','ack'),(False,False,False),'atomic_receipt',('next_debit','next_credit','next_receipt'),('committed','ack')),
    TransitionSpec('durable_workflow',('started','finished'),('submit','result','persist'),(False,False),'workflow_order',('next_started','next_finished'),('result','persist')),
)


def replace(source,old,new):
    if source.count(old)!=1: raise ProofError('foundation mutation target drift: '+old)
    return source.replace(old,new,1)


def inventory():
    source=snapshot(EXAMPLES,'linked_entry.py'); modules,entry=unpack(source)
    transition=(EXAMPLES/'transitions.py').read_bytes().decode('utf-8')
    specs=[]
    for spec in SPECS:
        transition,meta=generate(transition,spec); specs.append(meta)
    work=[('foundations_linked',source,'valid'),('foundations_transitions',transition,'valid')]
    for name,mod,old,new in (
        ('alias','objects','self.value += amount','self.value += 1'),
        ('isolation',entry,'add_to(other, amount)','add_to(cell, amount)'),
        ('identity',entry,'other = Cell(0)\n    return alias is cell','other = cell\n    return alias is cell'),
        ('nested_copy',entry,"alias = snapshot['first']","alias = Cell(0)"),
        ('context_cleanup','objects','self.held = 0\n        return self.suppress','self.held = self.amount\n        return self.suppress'),
        ('context_suppression','objects','return self.suppress','return False'),
        ('context_propagation','objects','return self.suppress','return True'),
        ('induction',entry,'total += 1','total += 2'),
    ):
        changed=dict(modules); changed[mod]=replace(changed[mod],old,new)
        work.append(('foundations_mut_'+name,envelope(changed,entry),'false'))
    for name,old,new in (
        ('mutex','if acquire and not right:','if acquire:'),
        ('cancel','if cancel:\n            return False\n        if acquire and not right:','if cancel:\n            return True\n        if acquire and not right:'),
        ('atomicity','def next_credit(debited: bool, credited: bool, receipt: bool, request: bool, committed: bool, ack: bool) -> bool:\n    if request and committed and not receipt:','def next_credit(debited: bool, credited: bool, receipt: bool, request: bool, committed: bool, ack: bool) -> bool:\n    if request and not receipt:'),
        ('retry','if request and committed and not receipt:\n        return balance + amount','if request and committed:\n        return balance + amount'),
        ('external','if available and verified and bound_key and bound_payload:','if available and bound_key and bound_payload:'),
        ('durable','return finished or (started and result and persist)','return finished or (result and persist)'),
        ('ack_loss','def next_receipt(debited: bool, credited: bool, receipt: bool, request: bool, committed: bool, ack: bool) -> bool:\n    if request and committed and not receipt:','def next_receipt(debited: bool, credited: bool, receipt: bool, request: bool, committed: bool, ack: bool) -> bool:\n    if request and committed and ack and not receipt:'),
    ):
        work.append(('foundations_mut_'+name,replace(transition,old,new),'false'))
    for name,mod,old,new in (
        ('initializer','objects','class Cell:','value = 1\n\nclass Cell:'),
        ('external_import',entry,'from objects import Cell, Lease, add_to','from missing_library import Cell, Lease, add_to'),
        ('escaping',entry,'return cell.value\n\n\n@operation\ndef separate_cell','return cell\n\n\n@operation\ndef separate_cell'),
        ('dynamic_loop',entry,'total += 1','total += i'),
        ('context_payload','objects','return self.suppress','return kind is None'),
    ):
        changed=dict(modules); changed[mod]=replace(changed[mod],old,new)
        work.append(('foundations_refuse_'+name,envelope(changed,entry),'unsupported'))
    return work,{'transition_systems':specs,'linked_entry':entry,'scope':'RESTRICTED_LINKED_OPERATIONS_AND_EXPLICIT_FINITE_TRANSITION_MODELS','whole_service_proof':'NOT_ESTABLISHED','proof_inventory_frozen':['SEH'],'native_deployment_authorized':False}


def mathematical_rejection(case):
    """Require a kernel equality mismatch in a Python-falsified law, not a parser error."""
    import re
    from .proof_system import named
    if case.get('expectation')!='false' or case.get('status')!='VERIFIED_REJECTION' or case.get('kernel')!='PROOF_REJECTED':
        return False
    check=case.get('checker',{}); output=check.get('stdout','')+'\n'+check.get('stderr','')
    locations=set(re.findall(r'(?m)^Location:\s*(\S+)\s*$',output))
    if not re.search(r'(?m)^- expected\s*:',output) or not re.search(r'(?m)^- observed\s*:',output): return False
    return any(named(l['name']) in locations for l in case.get('laws',[]) if l.get('counterexamples'))
