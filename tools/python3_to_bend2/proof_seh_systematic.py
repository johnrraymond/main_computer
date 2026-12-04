"""Systematic, source-linked SEH proof/mutation campaign. No mutant is executed
as a service. All supported mutants are submitted individually to BendTT;
unsupported/equivalent-at-observation-level mutants remain visible.
"""
from __future__ import annotations
import ast
import copy
import itertools
import re
import warnings
from pathlib import Path
from .proof_seh_coverage import (API, MODULES, candidates, expr, key,
    law_text, load_spec, methods, inventory as previous)
from .proof_stateful import digest, read_source
from .proof_system import ProofError, parse, python_evidence

SPEC=Path('main_computer/seh/proof_systematic.py')


def load(root, spec=SPEC):
    source=read_source(root/spec)
    nodes=ast.parse(source).body
    if len(nodes)!=3 or not isinstance(nodes[0],ast.Expr):
        raise ProofError('systematic specification must be literal inventories')
    for n,name in zip(nodes[1:],('ADDITIONAL','UPDATES')):
        if not isinstance(n,ast.Assign) or len(n.targets)!=1 or not isinstance(n.targets[0],ast.Name) or n.targets[0].id!=name:
            raise ProofError('systematic specification invalid')
    return (*[ast.literal_eval(n.value) for n in nodes[1:]],digest(source))


def bool_definition(name,node,atoms):
    mapping={key(expr(raw)):field for field,raw in atoms}
    class Abstract(ast.NodeTransformer):
        def visit(self,n):
            if key(n) in mapping:
                return ast.copy_location(ast.Name(id=mapping[key(n)],ctx=ast.Load()),n)
            return super().visit(n)
    v=Abstract().visit(copy.deepcopy(node))
    # Lower selection via pure Boolean mux even when the selector was mutated.
    if isinstance(v,ast.IfExp):
        v=ast.BoolOp(op=ast.Or(),values=[ast.BoolOp(op=ast.And(),values=[v.test,v.body]),
            ast.BoolOp(op=ast.And(),values=[ast.UnaryOp(op=ast.Not(),operand=copy.deepcopy(v.test)),v.orelse])])
    return f'def cov_{name}('+', '.join(f'{f}: bool' for f,_ in atoms)+f') -> bool:\n    return {ast.unparse(v)}\n'


def variants(n):
    """Deterministic first-order mutation operators on actual AST expressions."""
    if isinstance(n,ast.expr) and isinstance(getattr(n,'ctx',ast.Load()),ast.Load):
        yield 'negate',ast.UnaryOp(op=ast.Not(),operand=copy.deepcopy(n))
        yield 'force_true',ast.Constant(True)
        yield 'force_false',ast.Constant(False)
    if isinstance(n,ast.BoolOp):
        q=copy.deepcopy(n);q.op=ast.And() if isinstance(n.op,ast.Or) else ast.Or();yield 'swap_connective',q
        for i in range(len(n.values)):
            q=copy.deepcopy(n);q.values.pop(i)
            yield f'drop_operand_{i}',q.values[0] if len(q.values)==1 else q
    if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.Not):
        yield 'remove_negation',copy.deepcopy(n.operand)
    if isinstance(n,ast.IfExp):
        q=copy.deepcopy(n);q.body,q.orelse=q.orelse,q.body;yield 'swap_arms',q
        yield 'force_then',copy.deepcopy(n.body)
        yield 'force_else',copy.deepcopy(n.orelse)
    if isinstance(n,ast.Compare) and len(n.ops)==1:
        ops=(ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE) if isinstance(n.ops[0],(ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE)) else ((ast.Is,ast.IsNot) if isinstance(n.ops[0],(ast.Is,ast.IsNot)) else (ast.In,ast.NotIn))
        for op in ops:
            if type(n.ops[0]) is not op:
                q=copy.deepcopy(n);q.ops=[op()];yield 'comparison_'+op.__name__,q
    if isinstance(n,ast.Constant) and type(n.value) is int:
        for value in sorted({0,1,n.value-1,n.value+1}):
            if value!=n.value:yield 'literal_'+str(value),ast.Constant(value)
    if isinstance(n,ast.Constant) and isinstance(n.value,str):
        for value in ('',n.value+'__mutant'):
            if value!=n.value:yield 'text_literal_change',ast.Constant(value)
    if isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Add,ast.Sub,ast.Mult)):
        for op in (ast.Add,ast.Sub,ast.Mult):
            if type(n.op) is not op:
                q=copy.deepcopy(n);q.op=op();yield 'arithmetic_'+op.__name__,q


def span(n):return (n.lineno,n.col_offset,n.end_lineno,n.end_col_offset)


def replace_inside(root,target,replacement):
    class Change(ast.NodeTransformer):
        def visit(self,n):
            if isinstance(n,ast.expr) and span(n)==span(target) and key(n)==key(target):
                return ast.copy_location(copy.deepcopy(replacement),n)
            return super().visit(n)
    return Change().visit(copy.deepcopy(root))


def update_definition(name,node,original):
    # Explicit relational lowering of += and -=. It does not model Python
    # mutation or locking. Subtraction is represented by after+delta=before.
    if isinstance(node,ast.Pass):
        return f'def cov_{name}(before: Nat, amount: Nat, after: Nat) -> bool:\n    return after == before\n'
    if not isinstance(node,ast.AugAssign) or key(node.target)!=key(original.target):
        raise ProofError('unmodeled update target')
    delta=ast.Name(id='amount',ctx=ast.Load())
    class Delta(ast.NodeTransformer):
        def visit(self,n):
            if key(n)==key(original.value) and not isinstance(original.value,ast.Constant):
                return copy.deepcopy(delta)
            return super().visit(n)
    value=Delta().visit(copy.deepcopy(node.value))
    d=ast.unparse(value)
    if isinstance(node.op,ast.Add): result=f'after == before + ({d})'
    elif isinstance(node.op,ast.Sub): result=f'before == after + ({d})'
    elif isinstance(node.op,ast.Mult):result=f'after == before * ({d})'
    else:raise ProofError('unmodeled update arithmetic')
    return f'def cov_{name}(before: Nat, amount: Nat, after: Nat) -> bool:\n    return {result}\n'


def update_laws(name,direction,fixed):
    # A finite relation for valid nonnegative input; independent arithmetic
    # oracle, including incorrect resulting states, not just happy paths.
    laws=[]
    for before,amount,after in itertools.product((0,1,2,3),repeat=3):
        delta=1 if fixed else amount
        if direction=='sub' and before<delta:continue
        want=after==(before+delta if direction=='add' else before-delta)
        laws.append(f'@theorem\ndef case_{name}_{before}_{amount}_{after}():\n    prove(cov_{name}({before}, {amount}, {after}) == {want})\n')
    return laws


def inventory(root=Path('.'), *, current_python=False):
    root=Path(root)
    # Reuse reviewed pins and previous inventory, not mutated baseline specs.
    _,base=previous(root, current_python=current_python)
    coverage_spec=Path('main_computer/seh/proof_current_coverage.py') if current_python else Path('main_computer/seh/proof_coverage.py')
    systematic_spec=Path('main_computer/seh/proof_current_systematic.py') if current_python else SPEC
    rows,numeric,_=load_spec(root, coverage_spec)
    extra,updates,spec_hash=load(root, systematic_spec)
    trees={m:ast.parse(read_source(root/p)) for m,p in MODULES.items()}
    mm={m:methods(t) for m,t in trees.items()}
    groups=[]; evidence=[]; mutation_records={}; negative=[]
    baseline_covered={(e['module'],e['method'],e['line'],e['column']) for e in base['decisions']}
    covered=set(baseline_covered)
    # Source trees remain unchanged; temporary substitution in the in-memory
    # AST is restored before any subsequent candidate is considered.
    parents={}
    for module,tree in trees.items():
        for parent in ast.walk(tree):
            for field,value in ast.iter_fields(parent):
                if isinstance(value,ast.AST):parents[id(value)]=(parent,field,None)
                elif isinstance(value,list):
                    for i,child in enumerate(value):
                        if isinstance(child,ast.AST):parents[id(child)]=(parent,field,i)
    identities={}
    def register(module,target,replacement,operator,definition,laws,name):
        if key(target)==key(replacement):return
        identity=(module,span(target),key(replacement))
        # Hash actual changed module only once per distinct replacement.
        if identity not in identities:
            parent,field,index=parents[id(target)]
            def set_node(n):
                if index is None:setattr(parent,field,n)
                else:getattr(parent,field)[index]=n
            set_node(ast.copy_location(copy.deepcopy(replacement),target))
            try:h=digest(ast.unparse(trees[module]))
            finally:set_node(target)
            identities[identity]=h
        h=identities[identity]
        rec=mutation_records.setdefault((module,h),{'module':MODULES[module],'line':target.lineno,'column':target.col_offset,
            'operator':operator,'original':ast.unparse(target),'replacement':ast.unparse(replacement),'mutated_module_ast_sha256':h,
            'status':'UNSUPPORTED_PROJECTION','linked_obligations':[]})
        if name not in rec['linked_obligations']:rec['linked_obligations'].append(name)
        if rec['status']=='COUNTEREXAMPLE_FOUND':return
        if definition is None:return
        try:
            program=API+definition+'\n'+'\n'.join(laws)
            book=parse(program);_,results=python_evidence(program,book)
        except (ProofError,ValueError,TypeError,RecursionError,SyntaxError):return
        bad=[i for i,r in enumerate(results) if r['counterexamples']]
        if not bad:
            rec['status']='NO_COUNTEREXAMPLE_IN_PROJECTED_DOMAIN';return
        # Validate the actual changed source AST without executing it. A syntax
        # error is not a mathematical counterexample.
        parent,field,index=parents[id(target)]
        replacement_node=ast.fix_missing_locations(ast.copy_location(copy.deepcopy(replacement),target))
        def put_node(value):
            if index is None:setattr(parent,field,value)
            else:getattr(parent,field)[index]=value
        put_node(replacement_node)
        try:
            with warnings.catch_warnings():
                warnings.simplefilter('ignore',SyntaxWarning)
                compile(trees[module],'<isolated-seh-mutant>','exec')
        except (SyntaxError,TypeError,ValueError):
            rec['status']='INVALID_MUTANT_SYNTAX';return
        finally:put_node(target)
        # Use the unchanged falsified law, not a new specification written for mutant.
        case='seh_sys_mut_'+h[:24]
        negative.append((case,API+definition+'\n'+laws[bad[0]],'false'))
        rec.update(status='COUNTEREXAMPLE_FOUND',case=case,witness_law=results[bad[0]]['name'],counterexamples=results[bad[0]]['counterexamples'])

    def decision(module,method,node,name,atoms,patterns,add):
        definition=bool_definition(name,node,atoms)
        laws=law_text(name,[f for f,_ in atoms],patterns)
        if add:groups.append((definition,laws));covered.add((MODULES[module],method,node.lineno,node.col_offset))
        evidence.append({'name':name,'module':MODULES[module],'method':method,'line':node.lineno,'column':node.col_offset,
            'source_expression':ast.unparse(node),'observations':dict(atoms),'scope':'CONDITIONAL_OBSERVATION_ONLY','new_laws':len(laws) if add else 0})
        # All expression subnodes, including input acquisition and literals. Unprojectable mutations are recorded but not run.
        for target in ast.walk(node):
            if not isinstance(target,ast.expr):continue
            for op,repl in variants(target):
                changed=replace_inside(node,target,repl)
                try: d=bool_definition(name,changed,atoms)
                except (ValueError,TypeError):d=None
                # The quantified unchanged policy suffices, with exhaustive Bool witnesses.
                register(module,target,repl,op,d,laws[:1],name)

    for row,meta in zip(rows,base['decisions']):
        name,module,method,raw,atoms,patterns=row
        nodes=[n for n,_ in candidates(mm[module][method]) if span(n)[:2]==(meta['line'],meta['column']) and key(n)==key(expr(raw))]
        if len(nodes)!=1:raise ProofError('ambiguous baseline decision '+name)
        decision(module,method,nodes[0],name,atoms,patterns,False)
    for module,method,line,name,raw,atoms,patterns in extra:
        nodes=[n for n,k in candidates(mm[module][method]) if k in ('If','IfExp','While') and n.lineno==line and key(n)==key(expr(raw))]
        # Multi-line ternary starts on the condition line; reviewed span uses actual AST.
        if len(nodes)!=1:raise ProofError('additional decision drift '+name+f': {len(nodes)}')
        decision(module,method,nodes[0],name,atoms,patterns,True)
    # Numeric schemas expand to all six comparison operators, not just boundary swap.
    for name,module,method,raw,truth in numeric:
        node,= [n for n in ast.walk(mm[module][method]) if isinstance(n,ast.Compare) and key(n)==key(expr(raw))]
        def definition(n):
            q=ast.Compare(left=ast.Name(id='left',ctx=ast.Load()),ops=copy.deepcopy(n.ops),comparators=[ast.Name(id='right',ctx=ast.Load())])
            return f'def cov_num_{name}(left: Nat, right: Nat) -> bool:\n    return {ast.unparse(q)}\n'
        vectors=[(1,2,truth[0]),(2,2,truth[1]),(3,2,truth[2])]
        laws=[f'@theorem\ndef sys_num_{name}_{a}_{b}():\n    prove(cov_num_{name}({a}, {b}) == {want})\n' for a,b,want in vectors]
        for op,repl in variants(node):
            if isinstance(repl,ast.Compare):register(module,node,repl,op,definition(repl),laws,'numeric_'+name)
    # Actual source arithmetic relations; explicit finite model, not full ledger.
    for module,method,line,name,raw,direction in updates:
        nodes=[n for n in ast.walk(mm[module][method]) if isinstance(n,ast.AugAssign) and n.lineno==line and key(n)==key(ast.parse(raw).body[0])]
        if len(nodes)!=1:raise ProofError('state update drift '+name)
        node=nodes[0];fixed=isinstance(node.value,ast.Constant)
        laws=update_laws(name,direction,fixed)
        groups.append((update_definition(name,node,node),laws))
        evidence.append({'name':name,'module':MODULES[module],'method':method,'line':line,'column':node.col_offset,'source_expression':raw,
            'scope':'FINITE_NONNEGATIVE_UPDATE_RELATION','new_laws':len(laws),'requires_owned_release':direction=='sub'})
        variants_update=[('delete_update',ast.Pass())]
        for op in (ast.Add,ast.Sub,ast.Mult):
            if type(node.op) is not op:
                q=copy.deepcopy(node);q.op=op();variants_update.append(('update_'+op.__name__,q))
        for d in (ast.Constant(0),ast.Constant(1),ast.Constant(2),ast.BinOp(left=copy.deepcopy(node.value),op=ast.Add(),right=ast.Constant(1)),ast.BinOp(left=copy.deepcopy(node.value),op=ast.Mult(),right=ast.Constant(2))):
            q=copy.deepcopy(node);q.value=d;variants_update.append(('update_delta',q))
        for op,q in variants_update:register(module,node,q,op,update_definition(name,q,node),laws,name)
    # Source-linked atomic budget transitions. Extract the actual guard and
    # arithmetic assignments from their locked bodies; no execution of mutated
    # service code. The serial-history certificate is deliberately finite.
    reserve=mm['writer']['SharedWriteBudget.reserve']; release=mm['writer']['SharedWriteBudget.release']
    def locked_body(fn):
        locks=[n for n in fn.body if isinstance(n,ast.With) and len(n.items)==1 and key(n.items[0].context_expr)==key(expr('self._lock'))]
        if len(locks)!=1:raise ProofError('shared budget lock structure drift')
        return locks[0]
    rlock=locked_body(reserve); dlock=locked_body(release)
    rguard=next(n.test for n in rlock.body if isinstance(n,ast.If))
    dguard=next(n.test for n in dlock.body if isinstance(n,ast.If))
    if key(rguard)!=key(expr('self._used + amount > self.limit_bytes')) or key(dguard)!=key(expr('amount < 0 or amount > self._used')):
        raise ProofError('shared budget guard drift')
    # Nonnegative amount is a precondition: the Python method separately
    # rejects negative values; the pure Nat translator cannot model them.
    replacement_map={key(expr('self._used')):'before',key(expr('self.limit_bytes')):'limit'}
    class Arithmetic(ast.NodeTransformer):
        def visit(self,n):
            if key(n) in replacement_map:return ast.Name(id=replacement_map[key(n)],ctx=ast.Load())
            return super().visit(n)
    guard=ast.unparse(Arithmetic().visit(copy.deepcopy(rguard)))
    source_add=next(n for n in rlock.body if isinstance(n,ast.AugAssign))
    source_sub=next(n for n in dlock.body if isinstance(n,ast.AugAssign))
    if not isinstance(source_add.op,ast.Add) or not isinstance(source_sub.op,ast.Sub):raise ProofError('budget transition drift')
    defs=update_definition('serial_charge',source_add,source_add)+'\n'+update_definition('serial_release',source_sub,source_sub)+'\n'
    defs+=f'def serial_reserve_ok(before: Nat, amount: Nat, limit: Nat, after: Nat) -> bool:\n    return not ({guard}) and cov_serial_charge(before, amount, after)\n'
    defs+='def serial_release_ok(before: Nat, amount: Nat, after: Nat) -> bool:\n    return amount <= before and cov_serial_release(before, amount, after)\n'
    defs+='def serial_two_reserves(before: Nat, first: Nat, second: Nat, limit: Nat) -> bool:\n    return serial_reserve_ok(before, first, limit, before + first) and serial_reserve_ok(before + first, second, limit, before + first + second)\n'
    defs+='def serial_refund(before: Nat, amount: Nat, limit: Nat, after: Nat) -> bool:\n    return serial_reserve_ok(before, amount, limit, before + amount) and serial_release_ok(before + amount, amount, after)\n'
    laws=[]
    for b,a,lim,end in itertools.product(range(3),repeat=4):
        want=b+a<=lim and end==b+a
        laws.append(f'@theorem\ndef serial_reserve_{b}_{a}_{lim}_{end}():\n    prove(serial_reserve_ok({b},{a},{lim},{end}) == {want})\n')
    # Test both orders of two charges; compare against independent arithmetic
    # oracle, including denied allocations. Incorrect final values are covered by the individual transition and refund laws.
    for b,a,c,lim in itertools.product(range(3),repeat=4):
        want=b+a<=lim and b+a+c<=lim
        laws.append(f'@theorem\ndef serial_pair_{b}_{a}_{c}_{lim}():\n    prove(serial_two_reserves({b},{a},{c},{lim}) == {want})\n')
    for b,a,lim in itertools.product(range(3),repeat=3):
        mid=b+a
        for end in (b,b+1):
            want=mid<=lim and end==b
            laws.append(f'@theorem\ndef serial_refund_{b}_{a}_{lim}_{end}():\n    prove(serial_refund({b},{a},{lim},{end}) == {want})\n')
    # Split into small independent proof books to bound checker workload.
    for i in range(0,len(laws),75):groups.append((defs,laws[i:i+75]))
    lock_evidence={'scope':'STATIC_LOCK_NESTING_AND_FINITE_SERIAL_HISTORY_ONLY',
        'reserve_lock_line':rlock.lineno,'release_lock_line':dlock.lineno,
        'reserve_update_line':source_add.lineno,'release_update_line':source_sub.lineno,
        'laws':len(laws),'unproved':['actual lock semantics and linearizability','queue and in-flight ownership','all concurrent interleavings','unbounded arithmetic correspondence']}
    # Full source mutation census beyond the proved projections. Never count
    # these as tested or equivalent simply because a proof cannot model them.
    for module,tree in trees.items():
        for n in ast.walk(tree):
            if isinstance(n,(ast.Compare,ast.BoolOp,ast.IfExp,ast.BinOp)):
                for op,q in variants(n):register(module,n,q,op,None,[], 'unmodeled_source_census')
            if isinstance(n,(ast.Assign,ast.AnnAssign,ast.AugAssign,ast.Delete,ast.Raise)) or (isinstance(n,ast.Expr) and isinstance(n.value,ast.Call)):
                register(module,n,ast.Pass(),'delete_statement',None,[],'unmodeled_effect_census')
            if isinstance(n,ast.With):
                register(module,n,ast.If(test=ast.Constant(True),body=copy.deepcopy(n.body),orelse=[]),'remove_context_manager',None,[],'unmodeled_lock_census')
    positive=[]
    ordinary=[g for g in groups if not g[0].startswith('def cov_serial_charge(')]
    serial=[g for g in groups if g[0].startswith('def cov_serial_charge(')]
    batches=[ordinary[i:i+6] for i in range(0,len(ordinary),6)]+[[g] for g in serial]
    for i,chunk in enumerate(batches):
        positive.append((f'seh_sys_positive_{i:02d}',API+'\n'.join(d for d,_ in chunk)+'\n'+'\n'.join(l for _,ls in chunk for l in ls),'valid'))
    census=[]
    for module,m in mm.items():
        for method,fn in m.items():
            sites=[n for n,k in candidates(fn) if k in ('If','IfExp','While')]
            missing=[{'line':n.lineno,'column':n.col_offset,'expression':ast.unparse(n)} for n in sites if (MODULES[module],method,n.lineno,n.col_offset) not in covered]
            census.append({'module':MODULES[module],'method':method,'conditional_sites':len(sites),'linked':len(sites)-len(missing),'missing':missing,
                'state_effect_sites':[{'line':n.lineno,'expression':ast.unparse(n)} for n in ast.walk(fn) if isinstance(n,(ast.Assign,ast.AugAssign,ast.Delete,ast.With,ast.Try,ast.Raise))]})
    records=list(mutation_records.values());counts={s:sum(r['status']==s for r in records) for s in ('COUNTEREXAMPLE_FOUND','NO_COUNTEREXAMPLE_IN_PROJECTED_DOMAIN','UNSUPPORTED_PROJECTION','INVALID_MUTANT_SYNTAX')}
    provenance={'scope':'SOURCE_LINKED_OBSERVATIONS_AND_FINITE_ARITHMETIC_RELATIONS','specification_sha256':spec_hash,'baseline':base,'conditional_sites':sum(r['conditional_sites'] for r in census),'linked_conditional_sites':sum(r['linked'] for r in census),
        'source_census':census,'serial_budget_evidence':lock_evidence,'decision_and_update_evidence':evidence,'new_laws':sum(len(ls) for _,ls in groups),'mutation_counts':counts,'mutations':records,
        'universal_concurrency':'NOT_PROVED','arbitrary_bug_detection':'NOT_ESTABLISHED','not_proved':['branch effects for atomic observations','mutable registry and queue refinement','actual lock semantics and arbitrary concurrent interleavings','cryptographic and network effects','whole-module and deployed-binary correspondence']}
    return positive+negative,provenance


def contradiction(case, law_names):
    # All these laws are Bool equalities. Do not accept a type error,
    # missing theorem, or generic checker failure as a mathematical kill.
    checker=case.get('checker',{})
    text=checker.get('stdout','')+'\n'+checker.get('stderr','')
    if checker.get('exit')!=1 or 'SOME PROOFS FAIL' not in text:return False
    expected=re.search(r'(?m)^- expected\s*:\s*(True|False)\{\}\s*$',text)
    observed=re.search(r'(?m)^- observed\s*:\s*(True|False)\{\}\s*$',text)
    location=re.search(r'(?m)^Location:\s*pyproof_([a-zA-Z0-9_]+)\s*$',text)
    return bool(expected and observed and expected.group(1)!=observed.group(1) and location and location.group(1) in law_names)


def systematic_result(work,provenance,cases,ready, *, expected_sites=86):
    """All supported mutants require an actual independent kernel rejection.
    Census-only candidates remain unresolved; gate is explicitly subset-only.
    """
    accepted=[];rejected=[];unresolved=[]
    for name,source,expectation in work:
        case=cases.get(name,{})
        expected_names=[l.name for l in parse(source).laws]
        laws=case.get('laws',[])
        exact=[l['name'] for l in laws]==expected_names
        if ready and exact and expectation=='valid' and case.get('status')=='VERIFIED_SUBSET' and case.get('kernel')=='KERNEL_VERIFIED' and case.get('native_execution')=='VERIFIED' and all(l['nonvacuity_observed'] and not l['counterexamples'] for l in laws):
            accepted.extend(expected_names)
        elif ready and exact and expectation=='false' and case.get('status')=='VERIFIED_REJECTION' and case.get('kernel')=='PROOF_REJECTED' and any(l['counterexamples'] for l in laws) and contradiction(case,expected_names):
            rejected.append(name)
        else:unresolved.append(name)
    counts=provenance['mutation_counts'];planned=provenance['new_laws'];expected=counts['COUNTEREXAMPLE_FOUND']
    complete=(ready and not unresolved and set(cases)=={n for n,_,_ in work} and len(accepted)==len(set(accepted))==planned and len(rejected)==expected and expected>=500 and provenance['conditional_sites']==provenance['linked_conditional_sites']==expected_sites)
    return {'gate':'VERIFIED_PROJECTED_SUBSET' if complete else 'NOT_VERIFIED','planned_laws':planned,'verified_laws':len(accepted),
        'counterexample_candidates':expected,'kernel_rejected':len(rejected),'kernel_rejected_cases':rejected,'unresolved_cases':unresolved,
        'conditional_sites':provenance['conditional_sites'],'linked_conditional_sites':provenance['linked_conditional_sites'],
        'unsupported':counts['UNSUPPORTED_PROJECTION'],'no_counterexample':counts['NO_COUNTEREXAMPLE_IN_PROJECTED_DOMAIN'],
        'invalid_syntax':counts['INVALID_MUTANT_SYNTAX'],'concurrency':'NOT_PROVED','whole_service_proof':'NOT_ESTABLISHED',
        'arbitrary_bug_detection':'NOT_ESTABLISHED','integrity_rejections_count_as_mutation_kills':False}
