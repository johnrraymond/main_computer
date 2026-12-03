"""Source-linked Stable Hub laws, using the existing BendTT and Lean gates.

Only reviewed finite decisions and exact integer cutpoints are proved. The
production AST is parsed, never imported or executed by this proof linker.
"""
from __future__ import annotations
import ast
import copy
import hashlib
import itertools
import json
from pathlib import Path
from .proof_system import ProofError
from .proof_seh_coverage import API, key, expr, lower, law_text, mutate, source_mutation
from .service_ledger_proof import _render

BASE = 'main_computer/slh/'
SPEC = BASE + 'proof.py'
COVERAGE = BASE + 'proof_coverage.py'
SYSTEMATIC = BASE + 'proof_systematic.py'


def digest(value):
    return hashlib.sha256(value.encode() if isinstance(value,str) else value).hexdigest()


def pinned_ast(n):
    # Do not rely on ast.dump formatting (changed between Python 3.13/3.14).
    def canonical(v):
        if isinstance(v,ast.AST):
            return [type(v).__name__,[[k,canonical(x)] for k,x in ast.iter_fields(v) if x is not None and x!=[]]]
        if isinstance(v,list):return [canonical(x) for x in v]
        return repr(v)
    return digest(json.dumps(canonical(n),ensure_ascii=True,separators=(',',':')))


def require(ok, why):
    if not ok: raise ProofError(why)


def literal_inventory(path, names):
    tree=ast.parse(path.read_text(encoding='utf-8-sig'))
    body=tree.body[1:] if ast.get_docstring(tree) else tree.body
    require(len(body)==len(names),'unexpected specification declarations: '+str(path))
    out={}
    for n, name in zip(body,names):
        require(isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==name,'expected literal inventory '+name)
        out[name]=ast.literal_eval(n.value)
    return out


def methods(tree):
    out={}
    def walk(body,prefix=''):
        for n in body:
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):
                name=prefix+n.name
                require(name not in out,'ambiguous source declaration '+name)
                out[name]=n;walk(n.body,name+'.')
    walk(tree.body);return out


def span(path,method,node):
    return {'path':path,'method':method,'line_start':node.lineno,'line_end':node.end_lineno,'column':node.col_offset+1,'ast_sha256':digest(key(node)),'source':ast.unparse(node)}


def select_projection(fn,kind,selector,raw):
    candidates=[]
    for n in ast.walk(fn):
        if kind=='if' and isinstance(n,ast.If):
            if key(n.test)==key(expr(raw)):
                require(isinstance(n.body[-1],ast.Raise),'arithmetic guard no longer rejects')
                candidates.append((n.test,n.test))
        elif kind=='kw' and isinstance(n,ast.Call) and ast.unparse(n.func)=='self._account_payload':
            for kw in n.keywords:
                if kw.arg==selector and key(kw.value)==key(expr(raw)):candidates.append((kw.value,kw.value))
        elif kind=='aug' and isinstance(n,ast.AugAssign) and ast.unparse(n.target)==selector and key(n.value)==key(expr(raw)):
            # Actual operator, not an invented addition.
            candidates.append((n,ast.BinOp(left=expr(ast.unparse(n.target)),op=copy.deepcopy(n.op),right=copy.deepcopy(n.value))))
        elif kind=='loop_delta' and isinstance(n,ast.For) and ast.unparse(n.target)=='(account, account_id, wallet, delta)' and isinstance(n.iter,ast.Tuple):
            for part in n.iter.elts:
                if isinstance(part,ast.Tuple) and len(part.elts)==4 and ast.unparse(part.elts[0])==selector and key(part.elts[3])==key(expr(raw)):
                    candidates.append((part.elts[3],part.elts[3]))
        elif kind=='dict' and isinstance(n,ast.Dict):
            for k,v in zip(n.keys,n.values):
                if isinstance(k,ast.Constant) and k.value==selector and key(v)==key(expr(raw)):candidates.append((v,v))
    require(len(candidates)==1,'ambiguous or missing arithmetic projection: '+selector+' '+raw)
    return candidates[0]


def project(value,params,mapping,specialize):
    by_ast={key(expr(raw)):arg for raw,arg in mapping}
    require(len(by_ast)==len(mapping) and set(by_ast.values())<=set(params),'invalid arithmetic mapping')
    class Abstract(ast.NodeTransformer):
        def visit(self,n):
            if key(n) in by_ast:return ast.Name(id=by_ast[key(n)],ctx=ast.Load())
            if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.USub):
                return ast.BinOp(left=ast.Constant(value=0),op=ast.Sub(),right=self.visit(n.operand))
            if isinstance(n,ast.IfExp):
                require(type(specialize) is bool and ast.unparse(n.test)=='hold_id','unreviewed conditional projection')
                return self.visit(n.body if specialize else n.orelse)
            return super().visit(n)
    result=ast.fix_missing_locations(Abstract().visit(copy.deepcopy(value)))
    require({n.id for n in ast.walk(result) if isinstance(n,ast.Name)}<=set(params),'unmapped arithmetic observation')
    _render(result,'lean')  # reject unsupported syntax before any evaluation
    return result


def inline(node,projections):
    class Substitute(ast.NodeTransformer):
        def visit_Call(self,n):
            require(isinstance(n.func,ast.Name) and n.func.id in projections and not n.keywords,'unlinked proof function')
            params,body=projections[n.func.id]
            require(len(params)==len(n.args),'proof call arity')
            args=dict(zip(params,[self.visit(a) for a in n.args]))
            class Replace(ast.NodeTransformer):
                def visit_Name(self,n):
                    require(n.id in args,'unbound projection parameter')
                    return copy.deepcopy(args[n.id])
            return Replace().visit(copy.deepcopy(body))
    return ast.fix_missing_locations(Substitute().visit(copy.deepcopy(node)))


def arithmetic_laws(source,projections):
    tree=ast.parse(source); body=tree.body[1:] if ast.get_docstring(tree) else tree.body
    require(isinstance(body[0],ast.ImportFrom) and body[0].module=='tools.python3_to_bend2.proof_system' and [n.name for n in body[0].names]==['theorem','assume','prove'],'unexpected arithmetic proof imports')
    rows=[]
    for fn in body[1:]:
        require(isinstance(fn,ast.FunctionDef) and len(fn.decorator_list)==1 and ast.unparse(fn.decorator_list[0])=='theorem','expected theorem')
        args=fn.args
        require(not (args.posonlyargs or args.kwonlyargs or args.defaults or args.vararg or args.kwarg),'unsupported theorem signature')
        fields=[a.arg for a in args.args]
        require(fields and all(ast.unparse(a.annotation)=='int' for a in args.args),'arithmetic theorem requires integer parameters')
        require(len(fn.body)>=2,'missing assumptions or goal')
        expressions=[]
        for i,statement in enumerate(fn.body):
            call=statement.value if isinstance(statement,ast.Expr) else None
            expected='prove' if i==len(fn.body)-1 else 'assume'
            require(isinstance(call,ast.Call) and ast.unparse(call.func)==expected and len(call.args)==1 and not call.keywords,'expected '+expected)
            expressions.append(inline(call.args[0],projections))
        pre=ast.BoolOp(op=ast.And(),values=expressions[:-1]) if len(expressions)>2 else expressions[0]
        post=expressions[-1]
        for n in (pre,post):
            require({x.id for x in ast.walk(n) if isinstance(x,ast.Name)}<=set(fields),'free variable in law')
            _render(n,'lean')
        rows.append({'name':fn.name,'variables':fields,'pre':ast.unparse(pre),'post':ast.unparse(post),'line':fn.lineno})
    require(len(rows)==12 and len({r['name'] for r in rows})==len(rows),'arithmetic law inventory mismatch')
    return rows


def samples(row):
    # Finite nonvacuity and counterexample check, not the mathematical proof.
    # Formula syntax has already passed the existing total renderer.
    for k in ('pre','post'):_render(row[k],'lean')
    p=compile(row['pre'],'<reviewed-pre>','eval');q=compile(row['post'],'<reviewed-post>','eval')
    domain=(-1,0,1,2,3,10,10**18,10**76)
    accepted=0;counter=None
    for vector in itertools.product(domain,repeat=len(row['variables'])):
        env=dict(zip(row['variables'],vector))
        if eval(p,{'__builtins__':{}},env):
            accepted+=1
            if not eval(q,{'__builtins__':{}},env) and counter is None:counter=env
    return {'admitted_samples':accepted,'counterexample':counter}


def lean_book(rows):
    lines=['import Lean','set_option autoImplicit false','set_option maxHeartbeats 4000000','set_option linter.unusedVariables false','namespace StableHubLaws']
    props=[]
    for row in rows:
        variables=' '.join(row['variables']);pre=_render(row['pre'],'lean');post=_render(row['post'],'lean')
        lines.append(f'theorem {row["name"]} ({variables} : Int) (law_precondition : {pre}) : {post} := by omega')
        props.append(f'(∀ ({variables} : Int), {pre} → {post})')
    # One aggregate theorem depends on every individual proof; the existing
    # axiom audit checks this theorem, not a vacuous success sentinel.
    lines.append('theorem all_laws : '+' ∧ '.join(props)+' := by')
    lines.append('  exact ⟨'+', '.join(row['name'] for row in rows)+'⟩' if len(rows)>1 else '  exact '+rows[0]['name'])
    lines.extend(['#print axioms all_laws','end StableHubLaws',''])
    return '\n'.join(lines)


def inventory(root):
    root=Path(root)
    decisions=literal_inventory(root/COVERAGE,['DECISIONS'])['DECISIONS']
    systematic=literal_inventory(root/SYSTEMATIC,['PROJECTIONS','CONTEXT_PINS','LIFECYCLE'])
    paths={p for p,_,_ in systematic['CONTEXT_PINS']}
    trees={p:ast.parse((root/p).read_text(encoding='utf-8-sig'),filename=p) for p in paths}
    declarations={p:methods(t) for p,t in trees.items()}
    for path,name,expected in systematic['CONTEXT_PINS']:
        require(name in declarations[path] and pinned_ast(declarations[path][name])==expected,'review required: source context drift '+path+':'+name)
    inputs={p:digest((root/p).read_bytes()) for p in sorted(paths|{SPEC,COVERAGE,SYSTEMATIC})}
    pins={(p,n) for p,n,_ in systematic['CONTEXT_PINS']}
    evidence=[];projections={};projection_specs={}
    for name,path,method,kind,selector,raw,params,mapping,specialize in systematic['PROJECTIONS']:
        require((path,method) in pins and name not in projections,'unreviewed/duplicate projection '+name)
        node,value=select_projection(declarations[path][method],kind,selector,raw)
        abstract=project(value,params,mapping,specialize)
        projections[name]=(params,abstract);projection_specs[name]=(path,method,node,value,params,mapping,specialize)
        evidence.append({'name':name,**span(path,method,node),'kind':kind,'projected_expression':ast.unparse(abstract),'observations':dict(mapping),'hold_id':specialize})
    source=(root/SPEC).read_text(encoding='utf-8-sig')
    rows=arithmetic_laws(source,projections)
    for row in rows:
        row.update(samples(row));require(row['admitted_samples'] and row['counterexample'] is None,'arithmetic contract failed: '+row['name'])
    # Semantic mutation of the selected source operator; do not confuse
    # rejection of a changed fingerprint with mathematical rejection.
    negatives=[]
    for name,law in [('reserve_available','reserve_conserves_balance'),('release_held','release_conserves_balance'),('pinky_credit','reserve_transfer_conserves_available')]:
        path,method,node,value,params,mapping,specialize=projection_specs[name]
        changed=copy.deepcopy(value);require(isinstance(changed,ast.BinOp),'bad mutation target')
        changed.op=ast.Sub() if isinstance(changed.op,ast.Add) else ast.Add()
        _,mutation_hash=source_mutation(trees[path],node,changed)
        altered=dict(projections);altered[name]=(params,project(changed,params,mapping,specialize))
        row=next(r for r in arithmetic_laws(source,altered) if r['name']==law)
        row.update(samples(row));require(row['counterexample'] is not None,'arithmetic mutation escaped '+name)
        negatives.append((name,lean_book([row]),{'mutation_source_sha256':mutation_hash,**row}))
    # BendTT boolean proofs. Existing coverage lowerer and proof gate provide
    # exhaustive concrete vectors and quantified truth-pattern obligations.
    decision_evidence=[];work=[];batch=[];controls=[];decision_by_name={}
    control_names={'hold_retry_identity','bridge_requires_intent','recovery_generation','batch_claim_reused'}
    for name,path,method,raw,atoms,patterns,exit_kind in decisions:
        require((path,method) in pins,'unreviewed guard '+name)
        hits=[n for n in ast.walk(declarations[path][method]) if isinstance(n,ast.If) and key(n.test)==key(expr(raw))]
        require(len(hits)==1 and type(hits[0].body[-1]).__name__==exit_kind,'missing or changed guard '+name)
        node=hits[0];fields=[n for n,_ in atoms]
        laws=law_text(name,fields,patterns)
        fn=lower(node.test,atoms,name)
        batch.append((fn,'\n'.join(laws)))
        decision_by_name[name]=(fn,atoms,node)
        decision_evidence.append({'name':name,**span(path,method,node),'observations':dict(atoms),'truth_patterns':patterns,'terminal_branch':exit_kind})
        if name in control_names:
            replacement,mutation=mutate(node.test)
            _,mutation_hash=source_mutation(trees[path],node.test,replacement)
            controls.append(('mut_'+name,API+lower(replacement,atoms,name)+'\n'+'\n'.join(laws),'false'))
            decision_evidence[-1].update(mutation=mutation,mutation_source_sha256=mutation_hash)
        if len(batch)==5:
            work.append(('decision_'+str(len(work)+1),API+'\n'.join(x[0] for x in batch)+'\n'+'\n'.join(x[1] for x in batch),'valid'));batch=[]
    if batch:work.append(('decision_'+str(len(work)+1),API+'\n'.join(x[0] for x in batch)+'\n'+'\n'.join(x[1] for x in batch),'valid'))
    lifecycle=[];lifecycle_fns={};lifecycle_laws=[]
    for name,path,method,raw,keyword,guard,observation in systematic['LIFECYCLE']:
        require((path,method) in pins and guard in decision_by_name,'unreviewed lifecycle '+name)
        target=ast.parse(raw).body[0]
        hits=[n for n in ast.walk(declarations[path][method]) if isinstance(n,ast.Assign) and key(n)==key(target)]
        require(len(hits)==1,'missing lifecycle update '+name)
        node=hits[0];value=node.value
        if keyword is not None:
            require(isinstance(value,ast.Call) and ast.unparse(value.func)=='dict','unexpected status constructor')
            matches=[k.value for k in value.keywords if k.arg==keyword]
            require(len(matches)==1,'ambiguous status write');value=matches[0]
        require(isinstance(value,ast.Constant) and type(value.value) is str,'nonliteral status write')
        fn,atoms,guard_node=decision_by_name[guard]
        atom=dict(atoms)[observation];comparison=expr(atom)
        require(isinstance(comparison,ast.Compare) and len(comparison.ops)==1 and isinstance(comparison.ops[0],(ast.Eq,ast.NotEq)) and isinstance(comparison.comparators[0],ast.Constant) and type(comparison.comparators[0].value) is str,'unsupported status comparison')
        expected=comparison.comparators[0].value
        equal=value.value==expected
        observed=equal if isinstance(comparison.ops[0],ast.Eq) else not equal
        others=[field for field,_ in atoms if field!=observation]
        params=', '.join(f'{field}: bool' for field in others)
        args=', '.join(str(observed) if field==observation else field for field,_ in atoms)
        lifecycle_fns[guard]=fn
        lifecycle_laws.append(f'@theorem\ndef {name}({params}):\n    prove(cov_{guard}({args}))\n')
        lifecycle.append({'name':name,**span(path,method,node),'written_status':value.value,'retry_guard':guard,'status_atom':atom,'observation':observed,'scope':'SAME_COMMITTED_RECORD_READ_ON_RETRY'})
    work.append(('lifecycle',API+'\n'.join(lifecycle_fns.values())+'\n'+'\n'.join(lifecycle_laws),'valid'))
    work+=controls
    # Census of selected and uncovered decisions, not a blanket coverage claim.
    selected={(r['path'],r['line_start'],r['column']) for r in decision_evidence}
    census=[]
    for path,tree in trees.items():
        for n in ast.walk(tree):
            if isinstance(n,(ast.If,ast.While,ast.IfExp,ast.Assert,ast.AugAssign)):
                census.append({'path':path,'line':n.lineno,'column':n.col_offset+1,'kind':type(n).__name__,'reviewed_boolean_decision':(path,n.lineno,n.col_offset+1) in selected})
    meta={'scope':'SOURCE_LINKED_CONDITIONAL_INTEGER_CUTPOINTS_AND_BOOLEAN_OBSERVATIONS','input_sha256':inputs,'context_pins':len(pins),'arithmetic_projections':evidence,'arithmetic_laws':rows,'decision_contracts':decision_evidence,'lifecycle_laws':lifecycle,'decision_and_update_census':sorted(census,key=lambda r:(r['path'],r['line'],r['column'])),'unproved_effects':['full ledger history and record uniqueness','identity/signature verification and key acquisition','FDB conflict/commit/retry/cancellation and callback refinement','balance normalization and exact conversion correspondence','privacy/noninterference of complete HTTP responses','resource capacity and concurrency at production scale','native translation and deployed binary equivalence'],'production_promotion':False}
    return lean_book(rows),negatives,work,meta
