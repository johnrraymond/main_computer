"""Operational proof frontend, lowering finite local mutation to scalar proof IR.

No symbolic claim about arbitrary heap, I/O, threads, or general termination.
All paths are lowered, including exception/return/finally paths. Local heap
references cannot escape or enter a call. Bounds are compiler refusal limits,
not runtime truncation. The original Python is independently evaluated only
once the restricted source has passed this frontend and the scalar validator.
"""
from __future__ import annotations

import ast
import copy
from itertools import islice
from dataclasses import dataclass, field

from .proof_system import ProofError, OutsideDomain, vectors

API = 'tools.python3_to_bend2.proof_operations'
SCALAR_API = 'tools.python3_to_bend2.proof_system'
SELECT = {'bool': 'operational_select_bool', 'Nat': 'operational_select_nat'}
EXCEPTIONS = {'ValueError', 'RuntimeError'}
RESERVED = {'operation', 'theorem', 'prove', 'assume', 'Nat', 'bool', 'len', 'range', *EXCEPTIONS, *SELECT.values(), 'main'}
MAX_STEPS = 4096
MAX_COLLECTION = 32
MAX_RANGE = 16
MAX_AST = 30000


def operation(fn):
    """Mark an executable function for operational proof lowering."""
    return fn


def require(ok, node, why):
    if not ok:
        raise ProofError(f'operational lowering line {getattr(node, "lineno", 0)}: {why}')


def ast_size(n):
    return sum(1 for _ in islice(ast.walk(n), MAX_AST + 1))


def spelling(n):
    return n.id if isinstance(n, ast.Name) else None


def literal(value):
    return Scalar('bool' if type(value) is bool else 'Nat', ast.Constant(value=value))


@dataclass(frozen=True)
class Scalar:
    typ: str
    expr: ast.expr


@dataclass(frozen=True)
class Ref:
    index: int


@dataclass
class State:
    env: dict = field(default_factory=dict)
    heap: dict = field(default_factory=dict)

    def clone(self):
        return State(dict(self.env), {k: copy.copy(v) for k, v in self.heap.items()})

    def alloc(self, v):
        k = len(self.heap)
        self.heap[k] = v
        return Ref(k)


@dataclass
class Leaf:
    state: State
    kind: str = 'normal'
    value: object = None


@dataclass
class Fork:
    test: Scalar
    yes: object
    no: object


def call(name, args):
    return ast.Call(func=ast.Name(id=name, ctx=ast.Load()), args=list(args), keywords=[])


def is_marker(source):
    return any(isinstance(n, ast.ImportFrom) and n.module == API for n in ast.parse(source).body)


class Lowerer:
    def __init__(self, source):
        self.source = source
        self.tree = ast.parse(source)
        self.sigs = {}
        self.laws = []
        self.functions = []
        self.steps = 0
        self.inventory = []
        self.features = set()

    def tick(self, node):
        self.steps += 1
        require(self.steps <= MAX_STEPS, node, 'symbolic path budget exceeded')

    def identifier(self, n, s):
        require(isinstance(s, str) and s.isidentifier() and s not in RESERVED and not s.startswith('_') and not s.startswith('operational_') and s not in self.sigs, n, 'reserved or invalid identifier')
        return s

    def scalar(self, v, n, t=None):
        require(isinstance(v, Scalar) and (t is None or v.typ == t), n, 'expected scalar'+(' '+str(t) if t else ''))
        return v

    def key(self, n, st, collection):
        if isinstance(collection, dict):
            require(isinstance(n, ast.Constant) and type(n.value) is str, n, 'dictionary keys must be literal strings')
            return n.value
        v = self.scalar(self.expr(n, st), n, 'Nat')
        require(isinstance(v.expr, ast.Constant) and type(v.expr.value) is int, n, 'list index must be statically known')
        return v.expr.value

    def container(self, n, st):
        v = self.expr(n, st)
        require(isinstance(v, Ref), n, 'expected local collection reference')
        return st.heap[v.index]

    def expr(self, n, st):
        self.tick(n)
        if isinstance(n, ast.Name):
            require(n.id in st.env, n, 'unbound local '+n.id)
            return st.env[n.id]
        if isinstance(n, ast.Constant):
            require(type(n.value) is bool or type(n.value) is int and 0 <= n.value <= 256, n, 'only Bool/Nat literals 0..256')
            return literal(n.value)
        if isinstance(n, ast.List):
            self.features.add('local_list')
            require(len(n.elts) <= MAX_COLLECTION, n, 'collection bound exceeded')
            return st.alloc([self.scalar(self.expr(e, st), e) for e in n.elts])
        if isinstance(n, ast.Dict):
            self.features.add('local_dictionary')
            require(len(n.keys) <= MAX_COLLECTION, n, 'collection bound exceeded')
            d = {}
            for k,v in zip(n.keys,n.values):
                require(isinstance(k,ast.Constant) and type(k.value) is str, n, 'dictionary keys must be literal strings')
                d[k.value] = self.scalar(self.expr(v,st),v)
            return st.alloc(d)
        if isinstance(n, ast.Subscript):
            c = self.container(n.value,st); k = self.key(n.slice,st,c)
            require(k in c if isinstance(c,dict) else 0 <= k < len(c), n, 'potential missing key/index; not lowered')
            return c[k]
        if isinstance(n,ast.Call):
            require(not n.keywords,n,'keyword arguments unsupported')
            f=spelling(n.func)
            if f=='len':
                require(len(n.args)==1,n,'len arity')
                return literal(len(self.container(n.args[0],st)))
            if isinstance(n.func,ast.Attribute):
                c=self.container(n.func.value,st)
                if n.func.attr=='copy':
                    require(not n.args,n,'copy arity'); self.features.add('collection_copy'); return st.alloc(copy.copy(c))
                if n.func.attr=='get':
                    require(isinstance(c,dict) and len(n.args)==2,n,'get requires dictionary, key, scalar default')
                    k=self.key(n.args[0],st,c); default=self.scalar(self.expr(n.args[1],st),n)
                    return c.get(k,default)
                require(False,n,'mutating methods only allowed as statements or simple pop assignment')
            require(f in self.sigs,n,'unresolved or recursive function call')
            types,result=self.sigs[f]; require(len(types)==len(n.args),n,'call arity')
            args=[self.scalar(self.expr(a,st),a,t).expr for a,t in zip(n.args,types)]
            self.features.add('pure_call')
            return Scalar(result,call(f,args))
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.Not):
            a=self.scalar(self.expr(n.operand,st),n,'bool'); return Scalar('bool',ast.UnaryOp(op=ast.Not(),operand=a.expr))
        if isinstance(n,ast.BoolOp) and isinstance(n.op,(ast.And,ast.Or)):
            a=[self.scalar(self.expr(x,st),x,'bool').expr for x in n.values]
            return Scalar('bool',ast.BoolOp(op=n.op,values=a))
        if isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Add,ast.Mult)):
            a,b=[self.scalar(self.expr(x,st),x,'Nat').expr for x in (n.left,n.right)]
            return Scalar('Nat',ast.BinOp(left=a,op=n.op,right=b))
        if isinstance(n,ast.Compare) and len(n.ops)==1:
            op=n.ops[0]; b=n.comparators[0]
            if isinstance(op,(ast.In,ast.NotIn)):
                c=self.container(b,st); require(isinstance(c,dict),n,'only dictionary membership supported')
                member=self.key(n.left,st,c) in c
                return literal(not member if isinstance(op,ast.NotIn) else member)
            a=self.scalar(self.expr(n.left,st),n); b=self.scalar(self.expr(b,st),n,a.typ)
            require(isinstance(op,(ast.Eq,ast.NotEq)) or a.typ=='Nat' and isinstance(op,(ast.Lt,ast.LtE,ast.Gt,ast.GtE)),n,'unsupported comparison')
            return Scalar('bool',ast.Compare(left=a.expr,ops=[op],comparators=[b.expr]))
        if isinstance(n,ast.IfExp):
            test=self.scalar(self.expr(n.test,st),n,'bool')
            a=self.scalar(self.expr(n.body,st),n); b=self.scalar(self.expr(n.orelse,st),n,a.typ)
            return Scalar(a.typ,call(SELECT[a.typ],[test.expr,a.expr,b.expr]))
        require(False,n,'unsupported expression '+type(n).__name__)

    def set(self, n, value, st):
        if isinstance(n,ast.Name):
            self.identifier(n,n.id)
            if isinstance(value,Ref) and value in st.env.values(): self.features.add('aliasing')
            st.env[n.id]=value
        elif isinstance(n,ast.Subscript):
            c=self.container(n.value,st); k=self.key(n.slice,st,c)
            require(isinstance(c,dict) or 0<=k<len(c),n,'list index out of bounds')
            c[k]=self.scalar(value,n); require(len(c)<=MAX_COLLECTION,n,'collection bound exceeded')
            self.features.add('subscript_assignment')
        else: require(False,n,'unsupported assignment target')

    def pop(self,n,st):
        require(isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='pop' and not n.keywords and len(n.args)==1,n,'pop requires explicit key/index')
        c=self.container(n.func.value,st); k=self.key(n.args[0],st,c)
        require(k in c if isinstance(c,dict) else 0<=k<len(c),n,'potential missing pop key/index')
        self.features.add('collection_pop')
        return c.pop(k)

    def map(self, tree, fn):
        if isinstance(tree,Fork):
            return Fork(tree.test,self.map(tree.yes,fn),self.map(tree.no,fn))
        return fn(tree)

    def block(self, nodes, st, loop=False):
        tree=Leaf(st)
        for n in nodes:
            tree=self.map(tree, lambda leaf: self.statement(n,leaf.state,loop) if leaf.kind=='normal' else leaf)
        return tree

    def statement(self,n,st,loop):
        self.tick(n)
        if isinstance(n,ast.Pass): return Leaf(st)
        if isinstance(n,ast.Return):
            return Leaf(st,'return',self.scalar(self.expr(n.value,st),n))
        if isinstance(n,ast.Assign):
            require(len(n.targets)==1,n,'only one assignment target')
            v=n.value
            value=self.pop(v,st) if isinstance(v,ast.Call) and isinstance(v.func,ast.Attribute) and v.func.attr=='pop' else self.expr(v,st)
            self.set(n.targets[0],value,st); self.features.add('assignment'); return Leaf(st)
        if isinstance(n,ast.AugAssign):
            require((isinstance(n.target,ast.Name) or isinstance(n.target,ast.Subscript) and isinstance(n.target.value,ast.Name)) and isinstance(n.op,(ast.Add,ast.Mult)),n,'only local scalar or simple collection element += and *=')
            a=self.scalar(self.expr(n.target,st),n,'Nat'); b=self.scalar(self.expr(n.value,st),n,'Nat')
            self.set(n.target,Scalar('Nat',ast.BinOp(left=a.expr,op=n.op,right=b.expr)),st)
            self.features.add('augmented_assignment'); return Leaf(st)
        if isinstance(n,ast.Delete):
            require(len(n.targets)==1 and isinstance(n.targets[0],ast.Subscript),n,'only delete one local collection element')
            t=n.targets[0]; c=self.container(t.value,st); k=self.key(t.slice,st,c)
            require(k in c if isinstance(c,dict) else 0<=k<len(c),n,'potential missing delete key/index')
            del c[k]; self.features.add('collection_delete'); return Leaf(st)
        if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute):
            v=n.value
            if v.func.attr=='pop': self.pop(v,st); return Leaf(st)
            require(v.func.attr=='append' and not v.keywords and len(v.args)==1,n,'unsupported effect statement')
            c=self.container(v.func.value,st); require(isinstance(c,list) and len(c)<MAX_COLLECTION,n,'append requires local list within bound')
            c.append(self.scalar(self.expr(v.args[0],st),n)); self.features.add('collection_append'); return Leaf(st)
        if isinstance(n,ast.If):
            test=self.scalar(self.expr(n.test,st),n,'bool'); self.features.add('branch')
            if isinstance(test.expr,ast.Constant):
                return self.block(n.body if test.expr.value else n.orelse,st,loop)
            return Fork(test,self.block(n.body,st.clone(),loop),self.block(n.orelse,st.clone(),loop))
        if isinstance(n,(ast.Break,ast.Continue)):
            require(loop,n,'loop control outside loop'); self.features.add('loop_control')
            return Leaf(st,'break' if isinstance(n,ast.Break) else 'continue')
        if isinstance(n,ast.For):
            require(isinstance(n.target,ast.Name) and isinstance(n.iter,ast.Call) and spelling(n.iter.func)=='range' and not n.iter.keywords and 1<=len(n.iter.args)<=3,n,'only statically bounded range loops')
            args=[]
            for a in n.iter.args:
                v=self.scalar(self.expr(a,st),a,'Nat'); require(isinstance(v.expr,ast.Constant),a,'range bounds must be static'); args.append(v.expr.value)
            require(len(args)!=3 or args[2]>0,n,'range step must be positive')
            r=range(*args); require(len(r)<=MAX_RANGE,n,'range exceeds unrolling bound')
            self.features.add('bounded_range_loop')
            tree=Leaf(st)
            for i in r:
                def iteration(leaf):
                    if leaf.kind not in ('normal','continue'): return leaf
                    self.set(n.target,literal(i),leaf.state)
                    return self.block(n.body,leaf.state,True)
                tree=self.map(tree,iteration)
            def finish(leaf):
                if leaf.kind=='break': return Leaf(leaf.state)
                if leaf.kind in ('normal','continue'): return self.block(n.orelse,leaf.state,loop)
                return leaf
            return self.map(tree,finish)
        if isinstance(n,ast.Raise):
            e=n.exc
            require(n.cause is None and isinstance(e,ast.Call) and spelling(e.func) in EXCEPTIONS and not e.args and not e.keywords,n,'only explicit ValueError()/RuntimeError()')
            self.features.add('explicit_exception'); return Leaf(st,'raise',spelling(e.func))
        if isinstance(n,ast.Try):
            handlers={}
            for h in n.handlers:
                e=spelling(h.type)
                require(e in EXCEPTIONS and h.name is None and e not in handlers,h,'only distinct named ValueError/RuntimeError handlers without binding')
                handlers[e]=h.body
            def handled(leaf):
                if leaf.kind=='raise' and leaf.value in handlers:
                    return self.block(handlers[leaf.value],leaf.state,loop)
                if leaf.kind=='normal': return self.block(n.orelse,leaf.state,loop)
                return leaf
            tree=self.map(self.block(n.body,st,loop),handled)
            def cleanup(leaf):
                return self.map(self.block(n.finalbody,leaf.state,loop),lambda last: Leaf(last.state,leaf.kind,leaf.value) if last.kind=='normal' else last)
            self.features.add('exception_cleanup'); return self.map(tree,cleanup)
        require(False,n,'unsupported statement '+type(n).__name__)

    def result(self, tree, n, typ):
        if isinstance(tree,Fork):
            a=self.result(tree.yes,n,typ); b=self.result(tree.no,n,typ)
            return call(SELECT[typ],[tree.test.expr,a,b])
        require(tree.kind=='return',n,'every path must return a scalar; escaping exception or missing return')
        return self.scalar(tree.value,n,typ).expr

    def lower(self):
        allowed_imports={API:{'operation'},SCALAR_API:{'Nat','theorem','assume','prove'}}
        # Definition-time expressions are restricted before the original is executed.
        # Unreachable bodies are not executed; prohibit unsupported AST forms there too.
        allowed_nodes=(ast.Module,ast.ImportFrom,ast.alias,ast.FunctionDef,ast.arguments,ast.arg,ast.Name,ast.Load,ast.Store,ast.Del,ast.Constant,ast.Return,ast.Assign,ast.AugAssign,ast.Delete,ast.Expr,ast.Call,ast.Attribute,ast.Subscript,ast.List,ast.Dict,ast.If,ast.IfExp,ast.For,ast.Break,ast.Continue,ast.Pass,ast.Raise,ast.Try,ast.ExceptHandler,ast.UnaryOp,ast.Not,ast.BoolOp,ast.And,ast.Or,ast.BinOp,ast.Add,ast.Mult,ast.Compare,ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.In,ast.NotIn)
        require(ast_size(self.tree)<=MAX_AST,self.tree,'source AST limit exceeded')
        for node in ast.walk(self.tree):
            require(isinstance(node,allowed_nodes),node,'unsupported syntax '+type(node).__name__)
        imports=set(); names=set(); seen_definition=False
        for n in self.tree.body:
            if isinstance(n,ast.ImportFrom):
                require(not seen_definition and not n.level and n.module in allowed_imports and all(a.asname is None and a.name in allowed_imports[n.module] for a in n.names),n,'invalid proof import')
                imports.update((n.module,a.name) for a in n.names); continue
            seen_definition=True
            require(isinstance(n,ast.FunctionDef) and not getattr(n,'type_params',[]) and len(n.decorator_list)==1,n,'only @operation functions and @theorem laws')
            kind=spelling(n.decorator_list[0]); require(kind in ('operation','theorem'),n,'invalid decorator')
            self.identifier(n,n.name); require(n.name not in names,n,'duplicate declaration'); names.add(n.name)
            a=n.args; require(not (a.posonlyargs or a.kwonlyargs or a.defaults or a.kw_defaults or a.vararg or a.kwarg),n,'only required positional parameters')
            ps=[(self.identifier(p,p.arg),spelling(p.annotation)) for p in a.args]
            require(len(ps)<=8 and len(dict(ps))==len(ps) and all(t in SELECT for _,t in ps),n,'only Bool/Nat parameters')
            if kind=='theorem':
                require(n.returns is None or isinstance(n.returns,ast.Constant) and n.returns.value is None,n,'theorem return annotation')
                self.laws.append(copy.deepcopy(n)); continue
            require(not self.laws,n,'operations must precede laws')
            # Prevent nested declarations/imports, even in unreachable paths.
            require(not any(isinstance(x,(ast.FunctionDef,ast.ImportFrom)) for s in n.body for x in ast.walk(s)),n,'nested definitions/imports prohibited')
            t=spelling(n.returns); require(t in SELECT,n,'only scalar return values')
            self.steps=0; self.features=set()
            st=State({k:Scalar(u,ast.Name(id=k,ctx=ast.Load())) for k,u in ps})
            expr=self.result(self.block(n.body,st),n,t)
            # AST budget after expansion: reject instead of emitting a partial result.
            require(ast_size(expr)<=MAX_AST,n,'expanded AST limit exceeded')
            new=copy.deepcopy(n); new.decorator_list=[]; new.body=[ast.Return(value=expr)]
            self.functions.append(new); self.sigs[n.name]=([u for _,u in ps],t)
            self.inventory.append({'function':n.name,'features':sorted(self.features),'symbolic_steps':self.steps})
        require((API,'operation') in imports and all((SCALAR_API,k) in imports for k in ('Nat','theorem','assume','prove')),self.tree,'required proof imports missing')
        pre='from '+SCALAR_API+' import Nat, theorem, assume, prove\n\n'
        for t,f in SELECT.items():
            pre+=f'def {f}(flag: bool, yes: {t}, no: {t}) -> {t}:\n    if flag:\n        return yes\n    else:\n        return no\n\n'
        return pre+'\n\n'.join(ast.unparse(ast.fix_missing_locations(n)) for n in self.functions+self.laws)+'\n'

    def check_original(self, book, samples, laws):
        # The original source can only execute after the lowered book has been
        # validated, and after the restricted AST above has been accepted.
        env={}; exec(compile(self.source,'<operational-python>','exec'),env)
        by_name={n.name:n for n in book.laws}
        count=0
        for name,args,value,_ in samples:
            if name in SELECT.values(): continue
            observed=env[name](*args)
            if type(observed) is not type(value) or observed!=value:
                raise ProofError(f'original Python / operational IR mismatch: {name}{args}')
            count+=1
        for law in laws:
            checked=excluded=0; counter=[]
            for args in vectors(by_name[law['name']].params):
                try: env[law['name']](*args); checked+=1
                except OutsideDomain: excluded+=1
                except AssertionError: counter.append(args)
            if (checked,excluded,counter)!=(law['passed_samples'],law['excluded_samples'],law['counterexamples']):
                raise ProofError('original Python / operational theorem mismatch: '+law['name'])
        return {'scope':'FINITE_LOCAL_HEAP_AND_EXPLICIT_CONTROL_ONLY','functions':self.inventory,'original_python_comparisons':count,
                'universal_python_semantic_preservation':'NOT_PROVED','external_effects':'UNSUPPORTED','concurrent_execution':'UNSUPPORTED',
                'bounds':{'range':MAX_RANGE,'collection':MAX_COLLECTION,'symbolic_steps':MAX_STEPS,'ast_nodes':MAX_AST}}


def inventory():
    from pathlib import Path
    source = (Path(__file__).with_name('proof_examples')/'operational.py').read_text(encoding='utf-8')
    work = [('operations_positive',source,'valid')]
    for name,old,new in [
        ('credit','alias[\'balance\'] += amount','alias[\'balance\'] += 1'),
        ('isolation',"ledger['left'] = amount","ledger['right'] = amount"),
        ('copy','snapshot = ledger.copy()','snapshot = ledger'),
        ('retire',"del registry['entry']",'pass'),
        ('fifo','discarded = alias.pop(0)','discarded = alias.pop(1)'),
        ('cleanup',"held['credit'] = 0","held['credit'] = amount"),
        ('loop','total += queue[i]','total += 1'),
        ('continue','            continue','            pass'),
    ]:
        if source.count(old)!=1: raise ProofError('operational control target drift: '+name)
        work.append(('operations_mut_'+name,source.replace(old,new,1),'false'))
    for name,old,new in [
        ('external','return ledger[\'balance\']','return open(\'some_file\')'),
        ('unbounded','for i in range(3):\n        total += queue[i]','for i in range(amount):\n        total += queue[i]'),
        ('escaping','except RuntimeError:','except ValueError:'),
    ]:
        if source.count(old)!=1: raise ProofError('operational control target drift: '+name)
        work.append(('operations_refuse_'+name,source.replace(old,new,1),'unsupported'))
    return work
