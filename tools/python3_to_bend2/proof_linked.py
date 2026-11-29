"""Static, proof-aware linking of closed Python components.

The envelope is data, never executed. The linker accepts declarative modules,
ordinary local classes, typed entry operations and explicit proof laws. No
production import is executed to discover symbols. The same scalar backend
checks the lowered operations; original modules execute in an isolated namespace
only after validation. This is a local heap subset, not Python's general object
model or a verified compiler.
"""
from __future__ import annotations

import ast
import builtins
import copy
import hashlib
import json
from pathlib import Path
import types

from .proof_operations import (API, SCALAR_API, SELECT, EXCEPTIONS, RESERVED,
    MAX_AST, MAX_COLLECTION, MAX_RANGE, Lowerer, State, Ref, Scalar, Leaf, Fork,
    require, spelling, literal, call, ast_size)
from .proof_system import ProofError, OutsideDomain, vectors, Nat, theorem, assume, prove

LINK_API = 'tools.python3_to_bend2.proof_linked'
API_IMPORTS = {API: {'operation'}, SCALAR_API: {'Nat', 'theorem', 'assume', 'prove'}}
SPECIAL = {'__init__', '__enter__', '__exit__'}
SAFE_BUILTINS = {k: getattr(builtins,k) for k in ('__build_class__','bool','range','len','ValueError','RuntimeError')}
MAX_MODULES = 64
MAX_CALL_DEPTH = 32


def linked_program(*args):
    raise ProofError('linked program envelope is data, not executable Python')


def digest(s):
    return hashlib.sha256(s.encode('utf-8')).hexdigest()


def envelope(modules, entry):
    return ('from '+LINK_API+' import linked_program\nlinked_program('+repr(dict(sorted(modules.items())))+', '+repr(entry)+')\n')


def is_linked(source):
    tree=ast.parse(source)
    return any(isinstance(n,ast.ImportFrom) and n.module==LINK_API for n in tree.body)


def unpack(source):
    t=ast.parse(source)
    require(len(t.body)==2 and isinstance(t.body[0],ast.ImportFrom) and t.body[0].module==LINK_API and not t.body[0].level and [(a.name,a.asname) for a in t.body[0].names]==[('linked_program',None)],t,'invalid linked envelope')
    e=t.body[1]; require(isinstance(e,ast.Expr) and isinstance(e.value,ast.Call) and spelling(e.value.func)=='linked_program' and not e.value.keywords and len(e.value.args)==2,e,'invalid linked program data')
    try: modules,entry=map(ast.literal_eval,e.value.args)
    except (ValueError,TypeError,SyntaxError) as exc: raise ProofError('invalid linked program literal') from exc
    require(type(modules) is dict and 0<len(modules)<=MAX_MODULES and type(entry) is str and entry in modules,t,'invalid module inventory')
    require(all(type(k) is str and all(p.isidentifier() and not p.startswith('_') for p in k.split('.')) and type(v) is str for k,v in modules.items()),t,'invalid module name/source')
    require(sum(len(s) for s in modules.values())<=500000,t,'linked source size limit')
    return modules,entry


def inert_docstring(node):
    return isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and type(node.value.value) is str


def snapshot(root, entry):
    """Discover only supported absolute from-imports; refuse package init effects."""
    root=Path(root).resolve(); p=Path(entry); p=(root/p).resolve() if not p.is_absolute() else p.resolve()
    require(p.is_relative_to(root) and p.suffix=='.py' and p.is_file(),ast.Module(),'entry outside root or absent')
    entry_name='.'.join(p.relative_to(root).with_suffix('').parts)
    modules={}; pending=[entry_name]
    while pending:
        name=pending.pop()
        if name in modules: continue
        require(len(modules)<MAX_MODULES,ast.Module(),'module closure limit')
        path=root.joinpath(*name.split('.')).with_suffix('.py').resolve()
        require(path.is_relative_to(root) and path.is_file(),ast.Module(),'unresolved local module '+name)
        # Package initializers cannot be silently skipped. Namespace packages or
        # empty package initializers only, in this restricted linking subset.
        parent=path.parent
        while parent!=root:
            init=parent/'__init__.py'
            if init.exists():
                require(all(inert_docstring(n) for n in ast.parse(init.read_bytes()).body),ast.Module(),'effectful package initializer '+str(init.relative_to(root)))
            parent=parent.parent
        source=path.read_bytes().decode('utf-8'); modules[name]=source
        tree=ast.parse(source,filename=str(path))
        for n in tree.body:
            if isinstance(n,ast.ImportFrom):
                require(not n.level and n.module, n,'relative import unsupported')
                if n.module not in API_IMPORTS: pending.append(n.module)
            elif isinstance(n,ast.Import):
                require(False,n,'use explicit from-imports in proof-linked modules')
    return envelope(modules,entry_name)


def identifier(n,s):
    require(type(s) is str and s.isidentifier() and s.isascii() and not s.startswith('_') and not s.startswith(('linked_', 'operational_')) and s not in RESERVED and s not in {'None','True','False','object','super','self'},n,'invalid or reserved declaration '+str(s))
    return s


class Rewrite(ast.NodeTransformer):
    def __init__(self,names): self.names=names
    def visit_Name(self,n):
        if isinstance(n.ctx,ast.Load) and n.id in self.names:
            return ast.copy_location(ast.Name(id=self.names[n.id],ctx=n.ctx),n)
        return n


# Only this syntax can reach original Python execution. Definition-time
# expressions are checked separately; method calls are resolved by the lowerer.
ALLOWED=(ast.Module,ast.ImportFrom,ast.alias,ast.ClassDef,ast.FunctionDef,ast.arguments,ast.arg,
    ast.Name,ast.Load,ast.Store,ast.Del,ast.Constant,ast.Return,ast.Assign,ast.AugAssign,ast.Delete,
    ast.Expr,ast.Call,ast.keyword,ast.Attribute,ast.Subscript,ast.List,ast.Dict,ast.Tuple,ast.If,
    ast.IfExp,ast.For,ast.Break,ast.Continue,ast.Pass,ast.Raise,ast.Try,ast.ExceptHandler,ast.With,
    ast.withitem,ast.UnaryOp,ast.Not,ast.BoolOp,ast.And,ast.Or,ast.BinOp,ast.Add,ast.Mult,ast.Sub,
    ast.Compare,ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE,ast.In,ast.NotIn,ast.Is,ast.IsNot)


class Linker:
    def __init__(self,source):
        self.modules,self.entry=unpack(source); self.trees={k:ast.parse(v,filename=k) for k,v in self.modules.items()}
        self.exports={}; self.imports={}; self.order=[]; self.visiting=set(); self.symbols={}; self.locations={}
        for index,(name,t) in enumerate(sorted(self.trees.items())):
            require(ast_size(t)<=MAX_AST,t,'module AST limit exceeded')
            for n in ast.walk(t): require(isinstance(n,ALLOWED),n,'unsupported linked syntax '+type(n).__name__)
            exports={}; imports={}; seen=False
            for n in t.body:
                if n is t.body[0] and inert_docstring(n): continue
                if isinstance(n,ast.ImportFrom):
                    require(not seen and not n.level and n.module,n,'imports must precede definitions and be absolute')
                    for a in n.names:
                        local=a.asname or a.name
                        require(local not in imports and local not in exports,n,'duplicate imported binding')
                        if n.module in API_IMPORTS:
                            require(a.asname is None and a.name in API_IMPORTS[n.module],n,'unsupported proof API import')
                        else:
                            identifier(n,local); identifier(n,a.name)
                            require(n.module in self.modules,n,'unresolved module '+n.module)
                        imports[local]=(n.module,a.name)
                    continue
                seen=True
                require(isinstance(n,(ast.ClassDef,ast.FunctionDef)),n,'module initializer effects unsupported')
                identifier(n,n.name); require(n.name not in exports and n.name not in imports,n,'duplicate declaration')
                global_name=n.name if name==self.entry else f'linked_m{index}_{n.name}'
                exports[n.name]=global_name; self.locations[global_name]={'module':name,'line':n.lineno,'symbol':n.name}
            self.exports[name]=exports; self.imports[name]=imports
        self.visit(self.entry)
        require(set(self.order)==set(self.modules),ast.Module(),'envelope contains unreachable modules')
        self.classes={}; self.helpers={}; self.roots=[]; self.laws=[]; self.loops=[]
        for name in self.order: self.declare(name)
        require(bool(self.roots or self.loops) and bool(self.laws),ast.Module(),'entry must declare operations and laws')

    def visit(self,name):
        if name in self.order: return
        require(name not in self.visiting,ast.Module(),'cyclic module import '+name)
        self.visiting.add(name)
        for mod,sym in self.imports[name].values():
            if mod in API_IMPORTS: continue
            require(sym in self.exports[mod],ast.Module(),'unresolved exported symbol '+mod+'.'+sym)
            self.visit(mod)
        self.visiting.remove(name); self.order.append(name)

    def validate_function(self,n,globals_,*,method=False,law=False):
        require(not getattr(n,'type_params',[]) and not any(isinstance(x,(ast.FunctionDef,ast.ClassDef,ast.ImportFrom)) for s in n.body for x in ast.walk(s)),n,'nested declaration/import unsupported')
        a=n.args; require(not (a.posonlyargs or a.kwonlyargs or a.defaults or a.kw_defaults or a.vararg or a.kwarg),n,'only required positional parameters')
        ps=[p.arg for p in a.args]; require(len(ps)==len(set(ps)) and len(ps)<=8,n,'invalid parameters')
        for i,p in enumerate(a.args):
            if method and i==0: require(p.arg=='self' and p.annotation is None,p,'method requires unannotated self')
            else:
                identifier(p,p.arg)
                require(p.annotation is None or isinstance(p.annotation,ast.Name) and (p.annotation.id in ('Nat','bool') or p.annotation.id in globals_),p,'unsupported parameter annotation')
        require(n.returns is None or isinstance(n.returns,ast.Constant) and n.returns.value is None or isinstance(n.returns,ast.Name) and n.returns.id in ('Nat','bool',*globals_),n,'unsupported return annotation')
        for s in n.body:
            for x in ast.walk(s):
                if isinstance(x,ast.Name) and isinstance(x.ctx,(ast.Store,ast.Del)):
                    identifier(x,x.id); require(x.id not in globals_,x,'local shadows module binding')
                if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Load):
                    require(not x.id.startswith('_') and not x.id.startswith(('linked_','operational_')),x,'private/reserved name access')
                if isinstance(x,ast.Attribute):
                    require(not x.attr.startswith('_'),x,'private attribute access')
        require(not (set(ps)&set(globals_)),n,'parameter shadows module binding')

    def declare(self,name):
        g=dict(self.exports[name]); imports=self.imports[name]
        for local,(mod,sym) in imports.items():
            if mod not in API_IMPORTS: g[local]=self.exports[mod][sym]
        for n in self.trees[name].body:
            if isinstance(n,ast.ImportFrom) or n is self.trees[name].body[0] and inert_docstring(n): continue
            if isinstance(n,ast.ClassDef):
                require(not n.bases and not n.keywords and not n.decorator_list and not getattr(n,'type_params',[]),n,'inheritance/metaclasses/decorated classes unsupported')
                methods={}
                for m in n.body:
                    if m is n.body[0] and inert_docstring(m): continue
                    require(isinstance(m,ast.FunctionDef) and not m.decorator_list and m.args.args,m,'only ordinary instance methods')
                    if m.name not in SPECIAL: identifier(m,m.name)
                    require(m.name not in methods,m,'duplicate method')
                    self.validate_function(m,g,method=True)
                    require(m.name!='__init__' or m.returns is None or isinstance(m.returns,ast.Constant) and m.returns.value is None,m,'constructor must return None')
                    methods[m.name]=Rewrite(g).visit(copy.deepcopy(m))
                require('__init__' in methods,n,'explicit constructor required')
                self.classes[g[n.name]]=methods; continue
            self.validate_function(n,g)
            d=n.decorator_list
            kind=spelling(d[0]) if len(d)==1 else None
            inductive=(len(d)==1 and isinstance(d[0],ast.Call) and spelling(d[0].func)=='theorem')
            require(not d or len(d)==1 and (kind in ('operation','theorem') or inductive),n,'invalid linked decorator')
            if kind=='operation': require(imports.get('operation')==(API,'operation'),n,'operation import required')
            if kind=='theorem' or inductive:
                require(name==self.entry and imports.get('theorem')==(SCALAR_API,'theorem') and all(imports.get(k)==(SCALAR_API,k) for k in ('prove','assume','Nat')),n,'laws must be declared in entry with proof imports')
            m=Rewrite(g).visit(copy.deepcopy(n)); m.name=g[n.name]
            if kind=='theorem' or inductive: self.laws.append(m)
            elif kind=='operation':
                if is_inductive_loop(m): self.loops.append(m)
                else: self.roots.append(m)
            else: self.helpers[m.name]=m

    def original(self):
        """Execute checked declarations via isolated local import semantics."""
        from .proof_operations import operation
        api={API:types.SimpleNamespace(operation=operation),SCALAR_API:types.SimpleNamespace(Nat=Nat,theorem=theorem,assume=assume,prove=prove)}
        done={}
        def importer(name,globals=None,locals=None,fromlist=(),level=0):
            if level or not fromlist or name not in api and name not in done: raise ProofError('unexpected original import '+name)
            return api[name] if name in api else done[name]
        for name in self.order:
            module=types.ModuleType(name); module.__dict__['__builtins__']={**SAFE_BUILTINS,'__import__':importer}
            # All definitions and annotations were checked before this call.
            try: exec(compile(self.modules[name],name,'exec'),module.__dict__)
            except (NameError,TypeError,AttributeError,ImportError) as exc: raise ProofError('original module declaration failed: '+name+': '+str(exc)) from exc
            done[name]=module
        return {global_name:getattr(done[mod],local) for mod,items in self.exports.items() for local,global_name in items.items()}


class Obj(dict):
    def __init__(self, cls): super().__init__(); self.cls=cls


def is_inductive_loop(n):
    # Recognize a source loop, not an arbitrary recursive model. Invalid dynamic
    # loops are rejected below instead of silently falling back to finite unroll.
    return (len(n.args.args)==1 and spelling(n.args.args[0].annotation)=='Nat' and
        any(isinstance(s,ast.For) and isinstance(s.iter,ast.Call) and spelling(s.iter.func)=='range' and any(isinstance(a,ast.Name) for a in s.iter.args) for s in n.body))


def inductive_loop(n):
    """Canonical count/fold: zero accumulator, range(n), += literal, return it.

    No fixed unroll limit in the generated recursion. General loop invariants,
    mutable iteration, and arbitrary termination measures are not implemented.
    """
    require(len(n.body)==3 and spelling(n.returns)=='Nat',n,'unsupported inductive loop shape')
    init,loop,ret=n.body; p=n.args.args[0].arg
    require(isinstance(init,ast.Assign) and len(init.targets)==1 and isinstance(init.targets[0],ast.Name) and isinstance(init.value,ast.Constant) and type(init.value.value) is int and init.value.value==0,n,'inductive loop requires zero accumulator')
    acc=init.targets[0].id
    require(isinstance(loop,ast.For) and isinstance(loop.target,ast.Name) and loop.target.id not in (acc,p) and acc!=p and isinstance(loop.iter,ast.Call) and spelling(loop.iter.func)=='range' and not loop.iter.keywords and len(loop.iter.args)==1 and spelling(loop.iter.args[0])==p and not loop.orelse and len(loop.body)==1,n,'inductive range loop must iterate input Nat')
    update=loop.body[0]
    require(isinstance(update,ast.AugAssign) and spelling(update.target)==acc and isinstance(update.op,ast.Add) and isinstance(update.value,ast.Constant) and type(update.value.value) is int and 0<=update.value.value<=256,n,'only constant additive fold is supported')
    require(isinstance(ret,ast.Return) and spelling(ret.value)==acc,n,'inductive loop must return accumulator')
    code=f'def {n.name}({p}: Nat) -> Nat:\n    if {p} == 0:\n        return 0\n    else:\n        return {update.value.value} + {n.name}({p} - 1)\n'
    return ast.parse(code).body[0]


class LinkedLowerer(Lowerer):
    def __init__(self,source):
        self.linker=Linker(source); super().__init__(''); self.source=source; self.depth=0
        self.classes=self.linker.classes; self.helpers=self.linker.helpers

    def identifier(self,n,s):
        # Generated qualified global names are not local variables. Source
        # parameters/locals were checked before rewriting.
        if s=='self': return s
        return super().identifier(n,s)

    def object(self,node,st):
        v=self.expr(node,st)
        require(isinstance(v,Ref) and isinstance(st.heap[v.index],Obj),node,'expected local object')
        return v,st.heap[v.index]

    def container(self,n,st):
        v=self.expr(n,st)
        require(isinstance(v,Ref) and isinstance(st.heap[v.index],(list,dict)) and not isinstance(st.heap[v.index],Obj),n,'expected collection, not object')
        return st.heap[v.index]

    def expr(self,n,st):
        if isinstance(n,ast.Attribute):
            self.tick(n); _,o=self.object(n.value,st); require(n.attr in o,n,'uninitialized object field '+n.attr); self.features.add('object_field'); return o[n.attr]
        if isinstance(n,ast.Constant) and n.value is None: return None
        if isinstance(n,ast.Compare) and len(n.ops)==1 and isinstance(n.ops[0],(ast.Is,ast.IsNot)):
            a,b=self.expr(n.left,st),self.expr(n.comparators[0],st)
            require(a is None or b is None or isinstance(a,Ref) and isinstance(b,Ref),n,'identity only for local refs or None')
            value=a==b; return literal(not value if isinstance(n.ops[0],ast.IsNot) else value)
        if isinstance(n,ast.List):
            require(len(n.elts)<=MAX_COLLECTION,n,'collection bound exceeded'); self.features.add('nested_collection')
            return st.alloc([self.expr(e,st) for e in n.elts])
        if isinstance(n,ast.Dict):
            d={}; require(len(n.keys)<=MAX_COLLECTION,n,'collection bound exceeded')
            for k,v in zip(n.keys,n.values):
                require(isinstance(k,ast.Constant) and type(k.value) is str,n,'literal dictionary keys required'); d[k.value]=self.expr(v,st)
            self.features.add('nested_collection'); return st.alloc(d)
        if isinstance(n,ast.Tuple):
            require(False,n,'tuple values not yet supported; use local list')
        # Inline stateful calls only at statement boundaries. This prevents
        # incorrect eager evaluation of Python short-circuit expressions.
        if isinstance(n,ast.Call):
            f=spelling(n.func)
            require(f not in self.classes and f not in self.helpers,n,'effectful call must be standalone, assigned or returned')
            if isinstance(n.func,ast.Attribute):
                require(self.safe_receiver(n.func.value),n,'complex method receiver unsupported')
                v=self.expr(n.func.value,st)
                require(not (isinstance(v,Ref) and isinstance(st.heap[v.index],Obj)),n,'method call must be standalone, assigned or returned')
                # receiver evaluation is restricted to side-effect-free access
                require(self.safe_receiver(n.func.value),n,'complex method receiver unsupported')
        return super().expr(n,st)

    def set(self,n,value,st):
        if isinstance(n,ast.Attribute):
            _,o=self.object(n.value,st); require(len(o)<MAX_COLLECTION or n.attr in o,n,'object field bound exceeded'); o[n.attr]=value; self.features.add('object_write'); return
        if isinstance(n,ast.Subscript):
            c=self.container(n.value,st); k=self.key(n.slice,st,c); require(isinstance(c,dict) or 0<=k<len(c),n,'list index out of bounds'); c[k]=value; require(len(c)<=MAX_COLLECTION,n,'collection bound exceeded'); self.features.add('subscript_assignment'); return
        return super().set(n,value,st)

    def invoke(self,fn,args,st,n):
        require(len(args)==len(fn.args.args),n,'call arity mismatch')
        require(self.depth<MAX_CALL_DEPTH,n,'recursive component or call depth exceeded')
        for p,v in zip(fn.args.args,args):
            t=spelling(p.annotation)
            if t in SELECT: self.scalar(v,p,t)
            elif t in self.classes: require(isinstance(v,Ref) and isinstance(st.heap[v.index],Obj) and st.heap[v.index].cls==t,p,'class argument mismatch')
        caller=dict(st.env); st.env=dict(zip((p.arg for p in fn.args.args),args)); self.depth+=1
        try: tree=self.block(fn.body,st)
        finally: self.depth-=1
        def finish(leaf):
            leaf.state.env=dict(caller)
            require(leaf.kind in ('normal','return','raise'),n,'invalid function control escape')
            if leaf.kind=='normal': leaf=Leaf(leaf.state,'return',None)
            if leaf.kind=='return':
                t=spelling(fn.returns)
                if t in SELECT: self.scalar(leaf.value,n,t)
                elif t in self.classes:
                    require(isinstance(leaf.value,Ref) and isinstance(leaf.state.heap[leaf.value.index],Obj) and leaf.state.heap[leaf.value.index].cls==t,n,'class result mismatch')
                elif isinstance(fn.returns,ast.Constant) and fn.returns.value is None: require(leaf.value is None,n,'None result required')
            return leaf
        return self.map(tree,finish)

    def resolve_method(self,ref,attr,st,n):
        obj=st.heap[ref.index]; require(isinstance(obj,Obj) and attr in self.classes[obj.cls] and attr not in obj,n,'unresolved or shadowed instance method '+attr)
        return self.classes[obj.cls][attr]

    @staticmethod
    def safe_receiver(n):
        if isinstance(n,ast.Name): return True
        if isinstance(n,ast.Attribute): return LinkedLowerer.safe_receiver(n.value)
        if isinstance(n,ast.Subscript): return isinstance(n.slice,ast.Constant) and LinkedLowerer.safe_receiver(n.value)
        return False

    def invocation(self,n,st):
        if not isinstance(n,ast.Call): return None
        require(not n.keywords,n,'keyword arguments unsupported')
        f=spelling(n.func)
        if f in self.classes:
            args=[self.expr(a,st) for a in n.args]; ref=st.alloc(Obj(f)); self.features.add('object_construction')
            tree=self.invoke(self.resolve_method(ref,'__init__',st,n),[ref]+args,st,n)
            def finish(l):
                if l.kind=='raise': return l
                require(l.value is None,n,'constructor returned value'); return Leaf(l.state,'return',ref)
            return self.map(tree,finish)
        if f in self.helpers:
            self.features.add('component_call'); return self.invoke(self.helpers[f],[self.expr(a,st) for a in n.args],st,n)
        if isinstance(n.func,ast.Attribute):
            require(self.safe_receiver(n.func.value),n,'complex method receiver unsupported')
            ref=self.expr(n.func.value,st)
            if isinstance(ref,Ref) and isinstance(st.heap[ref.index],Obj):
                self.features.add('method_dispatch'); fn=self.resolve_method(ref,n.func.attr,st,n)
                return self.invoke(fn,[ref]+[self.expr(a,st) for a in n.args],st,n)
        return None

    def statement(self,n,st,loop):
        if inert_docstring(n): return Leaf(st)
        if isinstance(n,ast.With):
            self.tick(n); self.features.add('context_manager')
            require(len(n.items)==1,n,'one context manager per with')
            item=n.items[0]; ref,_=self.object(item.context_expr,st)
            enter=self.invoke(self.resolve_method(ref,'__enter__',st,n),[ref],st,n)
            def body(l):
                if l.kind=='raise': return l
                if item.optional_vars is not None: self.set(item.optional_vars,l.value,l.state)
                tree=self.block(n.body,l.state,loop)
                def leave(result):
                    # Exception payloads/tracebacks are outside the subset. Only
                    # an exit method ignoring all three values is admitted.
                    fn=self.resolve_method(ref,'__exit__',result.state,n)
                    require(len(fn.args.args)==4,n,'exit arity')
                    ignored={p.arg for p in fn.args.args[1:]}
                    require(not any(isinstance(x,ast.Name) and x.id in ignored for s in fn.body for x in ast.walk(s)),n,'exit exception payload inspection unsupported')
                    out=self.invoke(fn,[ref,None,None,None],result.state,n)
                    def finish(end):
                        if end.kind=='raise': return end
                        if end.value is not None: flag=self.scalar(end.value,n,'bool')
                        if result.kind!='raise' or end.value is None: return Leaf(end.state,result.kind,result.value)
                        if isinstance(flag.expr,ast.Constant): return Leaf(end.state) if flag.expr.value else Leaf(end.state,'raise',result.value)
                        return Fork(flag,Leaf(end.state.clone()),Leaf(end.state.clone(),'raise',result.value))
                    return self.map(out,finish)
                return self.map(tree,leave)
            return self.map(enter,body)
        if isinstance(n,ast.For) and not (isinstance(n.iter,ast.Call) and spelling(n.iter.func)=='range'):
            self.tick(n); self.features.add('local_list_iteration')
            require(isinstance(n.target,ast.Name),n,'simple loop target required')
            ref=self.expr(n.iter,st); require(isinstance(ref,Ref) and isinstance(st.heap[ref.index],list),n,'iterate local list only')
            items=list(st.heap[ref.index]); tree=Leaf(st)
            for i in range(len(items)):
                def step(l):
                    if l.kind not in ('normal','continue'): return l
                    require(len(l.state.heap[ref.index])==len(items),n,'iterated list length changed')
                    self.set(n.target,l.state.heap[ref.index][i],l.state)
                    return self.block(n.body,l.state,True)
                tree=self.map(tree,step)
            def finish(l):
                require(len(l.state.heap[ref.index])==len(items),n,'iterated list length changed')
                if l.kind=='break': return Leaf(l.state)
                if l.kind in ('normal','continue'): return self.block(n.orelse,l.state,loop)
                return l
            return self.map(tree,finish)
        if isinstance(n,ast.AugAssign) and isinstance(n.target,ast.Attribute):
            self.tick(n); require(isinstance(n.target.value,ast.Name) and isinstance(n.op,(ast.Add,ast.Mult)),n,'simple attribute += or *= only')
            a=self.scalar(self.expr(n.target,st),n,'Nat'); b=self.scalar(self.expr(n.value,st),n,'Nat'); self.set(n.target,Scalar('Nat',ast.BinOp(left=a.expr,op=n.op,right=b.expr)),st); return Leaf(st)
        if isinstance(n,(ast.Assign,ast.Expr,ast.Return)):
            v=n.value
            if v is None and isinstance(n,ast.Return): return Leaf(st,'return',None)
            tree=self.invocation(v,st)
            if tree is not None:
                self.tick(n)
                def finish(l):
                    if l.kind=='raise': return l
                    if isinstance(n,ast.Return): return l
                    if isinstance(n,ast.Assign): require(len(n.targets)==1,n,'one target required'); self.set(n.targets[0],l.value,l.state)
                    return Leaf(l.state)
                return self.map(tree,finish)
            if isinstance(n,ast.Return): return Leaf(st,'return',self.expr(v,st))
        if isinstance(n,ast.Expr) and isinstance(n.value,ast.Call) and isinstance(n.value.func,ast.Attribute) and n.value.func.attr=='append':
            c=self.container(n.value.func.value,st); require(isinstance(c,list) and len(c)<MAX_COLLECTION and len(n.value.args)==1 and not n.value.keywords,n,'invalid append'); c.append(self.expr(n.value.args[0],st)); self.features.add('collection_append'); return Leaf(st)
        return super().statement(n,st,loop)

    def lower(self):
        # All source definitions were checked by Linker. The target contains
        # only scalar functions and laws, validated again by the existing IR.
        ordered={n.name:n for n in self.linker.roots+self.linker.loops}
        # Dependency order is module order and declaration order, not all loops
        # first. Reconstruct from original export order.
        names=[v for mod in self.linker.order for v in self.linker.exports[mod].values() if v in ordered]
        for name in names:
            n=ordered[name]; ps=[(p.arg,spelling(p.annotation)) for p in n.args.args]; t=spelling(n.returns)
            require(t in SELECT and all(u in SELECT for _,u in ps),n,'entry operations require scalar interface')
            self.steps=0; self.features=set()
            if n in self.linker.loops:
                new=inductive_loop(n); self.features.add('inductive_range_fold')
            else:
                st=State({k:Scalar(u,ast.Name(id=k,ctx=ast.Load())) for k,u in ps})
                expr=self.result(self.block(n.body,st),n,t); require(ast_size(expr)<=MAX_AST,n,'expanded AST limit exceeded')
                new=copy.deepcopy(n); new.decorator_list=[]; new.body=[ast.Return(value=expr)]
            self.functions.append(new); self.sigs[name]=([u for _,u in ps],t)
            self.inventory.append({'function':name,'source':self.linker.locations[name],'features':sorted(self.features),'symbolic_steps':self.steps})
        pre='from '+SCALAR_API+' import Nat, theorem, assume, prove\n\n'
        for t,f in SELECT.items(): pre+=f'def {f}(flag: bool, yes: {t}, no: {t}) -> {t}:\n    if flag:\n        return yes\n    else:\n        return no\n\n'
        return pre+'\n\n'.join(ast.unparse(ast.fix_missing_locations(n)) for n in self.functions+self.linker.laws)+'\n'

    def check_original(self,book,samples,laws):
        env=self.linker.original(); by_name={n.name:n for n in book.laws}; count=0
        for name,args,value,_ in samples:
            if name in SELECT.values(): continue
            observed=env[name](*args)
            if type(observed) is not type(value) or observed!=value: raise ProofError(f'linked Python / IR mismatch {name}{args}')
            count+=1
        for law in laws:
            checked=excluded=0; counter=[]
            for args in vectors(by_name[law['name']].params):
                try: env[law['name']](*args); checked+=1
                except OutsideDomain: excluded+=1
                except AssertionError: counter.append(args)
            require((checked,excluded,counter)==(law['passed_samples'],law['excluded_samples'],law['counterexamples']),ast.Module(),'original linked law mismatch '+law['name'])
        return {'scope':'STATIC_DECLARATIVE_MODULES_LOCAL_OBJECT_HEAP_AND_CANONICAL_INDUCTIVE_FOLD','entry':self.linker.entry,'module_order':self.linker.order,'source_sha256':{k:digest(v) for k,v in self.linker.modules.items()},'functions':self.inventory,'original_python_comparisons':count,'universal_python_semantic_preservation':'NOT_PROVED','concurrent_execution':'UNSUPPORTED','external_effects':'UNSUPPORTED','bounds':{'collection':MAX_COLLECTION,'static_range':MAX_RANGE,'call_depth':MAX_CALL_DEPTH},'dynamic_imports':'UNSUPPORTED','escaping_heap':'UNSUPPORTED'}
