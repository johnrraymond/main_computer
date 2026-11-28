"""One proof inventory: previous scalar regression, structured transitions and
source-linked correspondence of actual Python/C guard expressions.

The SEH build is regenerated and fingerprinted against the verified parity
candidate. A guard proof is not a proof of the C counters, atomicity, scheduler,
compiler, external effects or executable image. The full SEH gate stays closed.
"""
from __future__ import annotations
import ast
import hashlib
from pathlib import Path
import tempfile
from .proof_system import ProofError
from .proof_seh import extract, EXPECTED

HERE=Path(__file__).parent
EXAMPLE=HERE/'proof_examples'/'stateful.py'
ROOT=Path('.')
SOURCE_FILES=('main_computer/seh/relay.py','main_computer/slh/authenticator.py','main_computer/seh/stream_writer.py')
SOURCE_SHA=('0f103055e221477110b2ae9162236561450ee18efe46c541cf580f0c36a58d12','cf6cd22975c2346d9dc9e0d9d02194d0f0e04312aca1ae7a6a7a61ded90dbc74','724bef6def9f25e6d9edb1960aaa2c2d03b800d90edac5bc3d0f94d154e5b6c1')
SERVICE_SHA='09bfa860ed1c6937067e81b6da3a4c5bea5b63229e87c20af84bc09327833f93'
RUNTIME_SHA={
    'bakeoff_effects.c':'5156602d2381f2e4c70c2bc0ffd783b9120a2cf29d4c0e15db6630d310f959f0',
    'bakeoff_effects.js':'aeaff4e204ceebc2a5dc834e388ac7f2d5414801434c94cbb5b82df6370d1aed',
    'native_crypto.c':'30438ab7c63d46977ee3b7cb3fbe9de8a5f5b19d576ab5b3563de967886fbc58',
    'parity_effects.c':'15069a58d55f75a363e85b335b6f7cbfa428c28b5481bf296ead4fe2148117a0',
    'parity_effects.js':'e0d6f9154b7336ef26b833db560a3795707fb1a32516ec3a2eb619c2e7c77d0b',
}
LEDGER_SHA='6180c2b9d22d41cdfa49cf1e721634a903232e7e8b3ee0ca0740817e3fee84ff'


def digest(data):return hashlib.sha256(data.encode('utf-8') if isinstance(data,str) else data).hexdigest()


def read_source(path):
    # Exact source bytes, LF normalized only where explicitly documented for
    # generated Docker files. The Python source snapshot itself is byte-pinned.
    return path.read_bytes().decode('utf-8')


def linked_candidate(root=ROOT):
    from .replacement_lowering import lower_replacement, write_runtime
    from .production_lowering import limits
    texts=[read_source(Path(root)/p) for p in SOURCE_FILES]
    if tuple(map(digest,texts))!=SOURCE_SHA:raise ProofError('original Python SEH source drift; re-review before proving')
    relay,auth,writer=texts
    code=lower_replacement(*texts)
    if digest(code)!=SERVICE_SHA:raise ProofError('parity candidate generated source drift')
    with tempfile.TemporaryDirectory(prefix='proof-candidate-') as tmp:
        p=Path(tmp);write_runtime(p,code,limits(relay),writer)
        (p/'native_crypto.c').write_bytes((HERE/'native_crypto.c').read_bytes())
        observed={f.name:digest(f.read_text(encoding='utf-8')) for f in p.iterdir()}
        if observed!=RUNTIME_SHA:raise ProofError('parity runtime drift')
    ledger=(HERE/'parity_admission.h').read_text(encoding='utf-8')
    if digest(ledger)!=LEDGER_SHA:raise ProofError('admission ledger drift')
    return ledger,{'scope':'REGENERATED_SOURCE_FINGERPRINT_NOT_BINARY_CERTIFICATE','evidence_run':'e12bc3ca250b4d57','python_source_sha256':dict(zip(SOURCE_FILES,SOURCE_SHA)), 'generated_sha256':SERVICE_SHA,'runtime_lf_sha256':observed,'ledger_sha256':LEDGER_SHA,'deployed_binary_correspondence':'NOT_ESTABLISHED','limits':limits(relay)}


def extract_native_guards(ledger):
    # Exact syntax from the pinned header. Translate logical operators only;
    # the operands are explicitly named predicates, NOT proven counter facts.
    def guard(text, atoms):
        if ledger.count(text)!=1:raise ProofError('native guard source shape drift')
        expr=text.removeprefix('if(').removesuffix(')return 0;')
        for c,p in atoms:expr=expr.replace(c,p)
        expr=expr.replace('||',' or ').replace('&&',' and ')
        node=ast.parse(expr,mode='eval').body
        if any(not isinstance(n,(ast.Expression,ast.BoolOp,ast.And,ast.Or,ast.Name,ast.Load)) for n in ast.walk(node)):raise ProofError('unsupported native logical expression')
        if {n.id for n in ast.walk(node) if isinstance(n,ast.Name)}!={p for c,p in atoms}:raise ProofError('incomplete guard abstraction')
        return ast.unparse(node)
    reserve='if(free_slot<0||pending>=PARITY_MAX_PENDING||(admin&&admins>=PARITY_MAX_ADMIN))return 0;'
    capacity=[('free_slot<0','total_limit_hit'),('pending>=PARITY_MAX_PENDING','pending_limit_hit'),('admins>=PARITY_MAX_ADMIN','admin_limit_hit'),('admin','is_admin')]
    # Use a single simultaneous token replacement so 'admin' does not alter
    # the newly inserted admin_limit_hit identifier.
    import re
    def simultaneous(text, atoms):
        if ledger.count(text)!=1:raise ProofError('native guard source shape drift')
        expr=text.removeprefix('if(').removesuffix(')return 0;')
        lookup=dict(atoms)
        expr=re.sub('|'.join(re.escape(x) for x in sorted(lookup,key=len,reverse=True)),lambda m:lookup[m[0]],expr)
        expr=expr.replace('||',' or ').replace('&&',' and ')
        node=ast.parse(expr,mode='eval').body
        if any(not isinstance(n,(ast.BoolOp,ast.And,ast.Or,ast.Name,ast.Load)) for n in ast.walk(node)) or {n.id for n in ast.walk(node) if isinstance(n,ast.Name)}!=set(lookup.values()):raise ProofError('native abstraction incomplete')
        return ast.unparse(node)
    charge='if(bytes>PARITY_MAX_STREAM_BYTES-s->bytes||bytes>PARITY_MAX_AGGREGATE_BYTES-parity_total_bytes)return 0;'
    budget=[('bytes>PARITY_MAX_STREAM_BYTES-s->bytes','stream_limit_hit'),('bytes>PARITY_MAX_AGGREGATE_BYTES-parity_total_bytes','aggregate_limit_hit')]
    return simultaneous(reserve,capacity),guard(charge,budget),{'admission':dict(capacity),'charge':dict(budget)}


def extract_writer_guards(source):
    # Same pinned source used by the parity builder. Extract the Python-side
    # write budget conditions instead of silently substituting a new model.
    tree=ast.parse(source)
    def locate(cls,fn,expected,body):
        classes=[n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==cls]
        if len(classes)!=1:raise ProofError('writer class drift')
        methods=[n for n in classes[0].body if isinstance(n,ast.FunctionDef) and n.name==fn]
        if len(methods)!=1:raise ProofError('writer method drift')
        want=ast.dump(ast.parse(expected,mode='eval').body,include_attributes=False)
        matches=[n for n in ast.walk(methods[0]) if isinstance(n,ast.If) and ast.dump(n.test,include_attributes=False)==want]
        if len(matches)!=1 or ast.unparse(matches[0].body[0])!=body:raise ProofError('writer refusal branch drift')
        return matches[0].test
    aggregate='self._used + amount > self.limit_bytes'
    frame='len(data) > self._max_pending_bytes'
    stream='self._pending_bytes + len(data) > self._max_pending_bytes'
    a=locate('SharedWriteBudget','reserve',aggregate,'return False')
    b=locate('StreamWriter','offer',frame+' or '+stream,"reason = 'write_byte_budget'")
    mapping={ast.dump(ast.parse(x,mode='eval').body,include_attributes=False):n for x,n in [(aggregate,'aggregate_limit_hit'),(frame,'frame_limit_hit'),(stream,'stream_limit_hit')]}
    class Abstract(ast.NodeTransformer):
        def visit(self,node):
            k=ast.dump(node,include_attributes=False)
            if k in mapping:return ast.copy_location(ast.Name(id=mapping[k],ctx=ast.Load()),node)
            return super().visit(node)
    nodes=[Abstract().visit(ast.parse(ast.unparse(n),mode='eval').body) for n in (a,b)]
    if any(not isinstance(n,(ast.Name,ast.Load,ast.BoolOp,ast.Or)) for e in nodes for n in ast.walk(e)):raise ProofError('writer guard abstraction incomplete')
    return ast.unparse(ast.BoolOp(op=ast.Or(),values=[nodes[1],nodes[0]])),{'source_sha256':digest(source),'source_predicates':[frame,stream,aggregate]}


def seh_linked(root=ROOT):
    ledger,provenance=linked_candidate(root)
    python,source_provenance=extract(root)
    # Extract the actual Python function, before its existing proof declarations.
    fn=next(n for n in ast.parse(python).body if isinstance(n,ast.FunctionDef) and n.name=='refuse_admission')
    native,charge,mapping=extract_native_guards(ledger)
    writer_guard,writer_provenance=extract_writer_guards(read_source(Path(root)/SOURCE_FILES[2]))
    source='from tools.python3_to_bend2.proof_system import theorem, assume, prove\n\n'+ast.unparse(fn)+'\n\n'
    source+=f'def native_refusal(total_limit_hit: bool, pending_limit_hit: bool, is_admin: bool, admin_limit_hit: bool) -> bool:\n    return {native}\n\n'
    source+=f'def native_charge_refusal(stream_limit_hit: bool, aggregate_limit_hit: bool) -> bool:\n    return {charge}\n\n'
    source+=f'def python_charge_refusal(frame_limit_hit: bool, stream_limit_hit: bool, aggregate_limit_hit: bool) -> bool:\n    return {writer_guard}\n\n'
    source+='''@theorem
def native_python_admission_agree(total_limit_hit: bool, pending_limit_hit: bool, is_admin: bool, admin_limit_hit: bool):
    prove(native_refusal(total_limit_hit, pending_limit_hit, is_admin, admin_limit_hit) == refuse_admission(False, total_limit_hit, pending_limit_hit, is_admin, admin_limit_hit))

@theorem
def per_stream_budget_refuses(stream_limit_hit: bool, aggregate_limit_hit: bool):
    assume(stream_limit_hit)
    prove(native_charge_refusal(stream_limit_hit, aggregate_limit_hit))

@theorem
def aggregate_budget_refuses(stream_limit_hit: bool, aggregate_limit_hit: bool):
    assume(aggregate_limit_hit)
    prove(native_charge_refusal(stream_limit_hit, aggregate_limit_hit))

@theorem
def neither_budget_hit_permits(stream_limit_hit: bool, aggregate_limit_hit: bool):
    assume(not stream_limit_hit and not aggregate_limit_hit)
    prove(not native_charge_refusal(stream_limit_hit, aggregate_limit_hit))

@theorem
def native_python_charge_agree(frame_limit_hit: bool, stream_limit_hit: bool, aggregate_limit_hit: bool):
    assume(not frame_limit_hit or stream_limit_hit)
    prove(native_charge_refusal(stream_limit_hit, aggregate_limit_hit) == python_charge_refusal(frame_limit_hit, stream_limit_hit, aggregate_limit_hit))
'''
    provenance.update(python_guard=source_provenance,native_guard_abstraction=mapping,python_writer_guard=writer_provenance,
        assumptions=['tunnel present and ID valid/unique; earlier guard checks are separate','free_slot<0 corresponds to total_limit_hit','counter and arithmetic comparisons faithfully reflect state','C unsigned subtraction does not underflow','Python frame-only rejection implies total per-stream rejection for nonnegative pending bytes','stream and shared budget comparisons denote equivalent mathematical sums','Python and C operate on corresponding atomic snapshots'],
        not_certified=['counter derivation','64-slot ledger transitions','per-stream and shared byte arithmetic','queue and in-flight ownership','concurrent scheduling','cryptography','foreign effects','whole-module semantic preservation','deployment binary correspondence'])
    return source,provenance


def replace_exact(source,old,new):
    if source.count(old)!=1:raise ProofError('negative control mutation did not identify one target')
    return source.replace(old,new,1)


def inventory(mode):
    from .proof_gate import EXAMPLE as SCALAR, controls
    work=[]; provenance={'mode':mode}
    if mode=='complete':work.extend(controls(SCALAR.read_bytes().decode('utf-8')))
    if mode in ('stateful','complete'):
        s=EXAMPLE.read_bytes().decode('utf-8')
        work.extend([('state_transitions',s,'valid'),
            ('state_auth_mutation',replace_exact(s,'s.live and (s.verified or proof_ok)','s.live or proof_ok'),'false'),
            ('state_fifo_mutation',replace_exact(s,'return Queue(q.second_present, False, q.second, False)','return Queue(q.second_present, False, not q.second, False)'),'false'),
            ('state_credit_mutation',replace_exact(s,'return Credit(False, 0)','return Credit(False, c.amount)'),'false'),
            ('state_unsupported_mutability',replace_exact(s,'return Slot(False, False)','s.live = False\n    return Slot(False, False)'),'unsupported')])
    if mode in ('stateful','complete'):
        finite=(HERE/'proof_examples'/'finite_resources.py').read_bytes().decode('utf-8')
        work.extend([('finite_resources',finite,'valid'),('finite_map_mutation',replace_exact(finite,'return PairMap(m.left, value)','return PairMap(value, value)'),'false')])
    if mode in ('seh-stateful','complete'):
        old,old_prov=extract();new,new_prov=seh_linked()
        provenance.update(seh_guard=old_prov,candidate=new_prov)
        work.extend([('seh_admission_predicate',old,'valid'),('seh_native_guard_correspondence',new,'valid'),
            ('seh_native_guard_mutation',replace_exact(new,'return stream_limit_hit or aggregate_limit_hit','return stream_limit_hit and aggregate_limit_hit'),'false')])
    if mode in ('seh','seh-coverage','seh-systematic','complete'):
        from .proof_seh_highlevel import inventory as high_level_inventory
        high_level, high_level_provenance=high_level_inventory()
        work.extend(high_level)
        provenance['high_level']=high_level_provenance
    if mode in ('seh-coverage','seh-systematic','complete'):
        from .proof_seh_coverage import inventory as coverage_inventory
        coverage, coverage_provenance=coverage_inventory()
        work.extend(coverage)
        provenance['coverage']=coverage_provenance
    if mode in ('seh-systematic','complete'):
        from .proof_seh_systematic import inventory as systematic_inventory
        systematic, systematic_provenance=systematic_inventory()
        work.extend(systematic)
        provenance['systematic']=systematic_provenance
    provenance['inventory']={name:{'source_sha256':digest(text),'expected':expectation} for name,text,expectation in work}
    return work,provenance
