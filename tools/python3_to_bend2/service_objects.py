"""AOT Bend lowering using one native identity store for frames and objects.

This is an opt-in service backend, not a Python interpreter. Python application
branches, loops, calls, exception handlers and cleanup are emitted as Bend
functions with explicit continuations. The C companion implements primitive
object, JSON, Path and synchronization operations. Unsupported syntax and
foreign bindings fail closed. Native execution is required for certification.
"""
from __future__ import annotations
import ast
import copy
import hashlib
from dataclasses import dataclass, field
from pathlib import Path
from .syntax import TranslationError
from .value_module import text
from .declaration_order import reorder_bend_declarations
from . import native_scalar

RUNTIME = r'''import Base

type ServiceFlow is Data:
  SFNormal{}
  SFReturn{value: String}
  SFError{value: String}
  SFBreak{}
  SFContinue{}

def PyNative.scalar(op: U32,a: String,b: String) -> IO(Maybe<&2,String>):
  import "./native_scalar_effects.c"
  import "./native_scalar_effects.js"

def Service.raw_result(r: Maybe<&2,String>) -> IO(String):
  match r:
    case Some{value}:
      IO.pure(String,value)
    case None{}:
      IO.die(String,1,"service object runtime: unsupported domain or exhausted native store")

def Service.raw(command: String,payload: String) -> IO(String):
  do IO<String>:
    r : Maybe<&2,String> <- PyNative.scalar(100,command,payload)
    Service.raw_result(r)

def Service.is_error(value: String) -> Bool:
  match value:
    case SCon{Chr{code},rest}:
      U32.is_eq(code,101)
    case SNil{}:
      False{}

def Service.is_end(value: String) -> Bool:
  match value:
    case SCon{Chr{code},rest}:
      U32.is_eq(code,110)
    case SNil{}:
      False{}

def Service.bool_flag(value: String) -> Bool:
  match value:
    case SCon{Chr{code},rest}:
      U32.is_eq(code,49)
    case SNil{}:
      False{}

def Service.flag(value: String) -> IO(Bool):
  do IO<Bool>:
    r : String <- Service.raw("flag",value)
    IO.pure(Bool,Service.bool_flag(r))

def Service.truth(value: String) -> IO(Bool):
  do IO<Bool>:
    v : String <- Service.raw("truth",value)
    Service.flag(v)

def Service.finish(flow: ServiceFlow) -> IO(String):
  match flow:
    case SFNormal{}:
      Service.raw("none","")
    case SFReturn{value}:
      IO.pure(String,value)
    case SFError{value}:
      IO.pure(String,value)
    case SFBreak{}:
      IO.die(String,1,"break escaped function")
    case SFContinue{}:
      IO.die(String,1,"continue escaped function")

def Service.finish_init(flow: ServiceFlow) -> IO(Unit):
  match flow:
    case SFNormal{}:
      IO.pure(Unit,Unit{})
    case SFError{value}:
      do IO<Unit>:
        msg : String <- Service.raw("probe",value)
        IO.die(Unit,1,msg)
    case _:
      IO.die(Unit,1,"invalid module completion")

def Service.probe(value: String) -> IO(Unit):
  do IO<Unit>:
    r : String <- Service.raw("probe",value)
    IO.write(r ++ "\n")
'''

BUILTINS = {'str','repr','bool','len','isinstance','dict','list','tuple','set','sorted','max','min','int','range','enumerate','print'}
ERRORS = {'ValueError','TypeError','RuntimeError','KeyError','IndexError','AttributeError','NameError','UnboundLocalError','OSError','FileNotFoundError','FileExistsError','Exception','BaseException','JSONDecodeError','AssertionError','ZeroDivisionError','UnicodeError'}
FOREIGN_IMPORTS = {'json':{'loads','dumps','JSONDecodeError'},'pathlib':{'Path'},'re':{'fullmatch'},'threading':{'Lock','Event','Thread'},'queue':{'Queue','Empty','Full'},'collections':{'deque'},'typing':None,'http':{'HTTPStatus'},'argparse':{'ArgumentParser'},'os':{'getenv','environ','path'},'hashlib':{'sha256'},'hmac':{'new'},'base64':{'b64encode','urlsafe_b64encode','b64decode','urlsafe_b64decode','binascii','binascii.Error'},'secrets':{'token_urlsafe'},'time':{'time_ns','monotonic_ns'},'sys':{'stderr','stdout'},'contextlib':{'nullcontext'},'cryptography.exceptions':{'InvalidSignature'},'cryptography.hazmat.primitives':{'hashes','serialization','hashes.SHA256','serialization.Encoding','serialization.Encoding.PEM','serialization.Encoding.DER','serialization.PublicFormat','serialization.PublicFormat.SubjectPublicKeyInfo','serialization.load_pem_public_key'},'cryptography.hazmat.primitives.asymmetric':{'ec','ec.SECP256R1','ec.ECDSA','ec.EllipticCurvePublicKey','ec.generate_private_key'}}
BINOPS = {ast.Add:'add',ast.Sub:'sub',ast.Mult:'mul',ast.Div:'join',ast.FloorDiv:'floordiv',ast.Mod:'mod'}
CMPOPS = {ast.Eq:'eq',ast.NotEq:'ne',ast.Lt:'lt',ast.LtE:'le',ast.Gt:'gt',ast.GtE:'ge',ast.Is:'is',ast.IsNot:'is',ast.In:'in',ast.NotIn:'in'}
METHODS = {'strip':([],{}),'lower':([],{}),'upper':([],{}),'startswith':(['prefix'],{}),'endswith':(['suffix'],{}),'get':(['key','default'],{'default':None}),'items':([],{}),'append':(['value'],{}),'add':(['value'],{}),'with_name':(['name'],{}),'read_text':(['encoding'],{}),'write_text':(['data','encoding'],{}),'mkdir':(['parents','exist_ok'],{'parents':False,'exist_ok':False}),'is_file':([],{}),'replace':(['target'],{})}


def mkname(name, store=False):return ast.Name(id=name,ctx=ast.Store() if store else ast.Load())
def const(x):return ast.Constant(value=x)
def literal_ast(x):
    if x is None or type(x) in (str,int,bool):return const(x)
    if type(x) is list:return ast.List(elts=[literal_ast(v) for v in x],ctx=ast.Load())
    if type(x) is tuple:return ast.Tuple(elts=[literal_ast(v) for v in x],ctx=ast.Load())
    if type(x) is dict:return ast.Dict(keys=[literal_ast(k) for k in x],values=[literal_ast(v) for v in x.values()])
    raise ValueError('unsupported probe value')

@dataclass
class Scope:
    module: 'SourceModule'
    locals: set[str] = field(default_factory=set)
    globals: set[str] = field(default_factory=set)
    top: bool = False
    loop: int = 0
    init: bool = False
    active_error: str | None = None
    def local(self,name):return not self.top and name in self.locals and name not in self.globals

@dataclass
class SourceModule:
    name: str
    path: str
    tree: ast.Module
    imports: dict = field(default_factory=dict)
    functions: dict = field(default_factory=dict)
    classes: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    bindings: set = field(default_factory=set)
    initializers: list = field(default_factory=list)
    parents: list = field(default_factory=list)
    value_library: object = None

class Compiler:
    def __init__(self, source, filename, *, module_name=None, project_root=None):
        self.filename=filename;self.project_root=Path(project_root).resolve() if project_root else None
        self.defs=[];self.serial=0;self.modules={};self.loading=set();self.compiled=set();self.parents={};self.scope='';self.integer_runtime=False;self.value_library=None;self.thread_targets={};self.thread_runtime=False
        name=module_name or filename.replace('\\','/').removesuffix('.py').replace('/','.').removesuffix('.__init__')
        self.module=self.add_module(name,filename,source)
        if self.project_root:self.load_parents(self.module)
    def fail(self,n,msg,mod=None):raise TranslationError('service objects: '+msg,n,(mod or getattr(self,'current',None) or self.module).path if hasattr(self,'module') or mod else self.filename)
    def fresh(self,prefix='t'):
        self.serial+=1;return prefix+str(self.serial)
    def label(self,mod,name):return 'SOF.f'+hashlib.sha256((mod.name+':'+name).encode()).hexdigest()[:20]
    def fn(self,typ,args,body,name=None):
        name=name or 'SOG.'+self.fresh('f')
        params=', '.join('+'+a+': String' if isinstance(a,str) else ('+' if a[2] else '')+a[0]+': '+a[1] for a in args)
        self.defs.append('def '+name+'('+params+') -> IO('+typ+'):\n'+'\n'.join('  '+line for line in body));return name
    @staticmethod
    def indent(lines,n=2):return [' '*n+s for s in lines]
    @staticmethod
    def call(name,*args):return name+'('+','.join(args)+')'
    @staticmethod
    def pure(typ,value):return 'IO.pure('+typ+','+value+')'
    def raw(self,command,args=()):
        if command in ('add','sub','mul','floordiv','mod','neg','lt','le','gt','ge','max','min'):
            self.integer_runtime=True
            if command=='neg':return self.call('SOInt.neg',*args)
            return self.call('SOInt.binary',str(('add','sub','mul','floordiv','mod','lt','le','gt','ge','max','min').index(command)),text(command),*args)
        return 'Service.raw('+text(command)+','+(' ++ "," ++ '.join(args) if args else '""')+')'
    def rawtext(self,command,value):return 'Service.raw('+text(command)+','+text(value)+')'
    def do(self,typ,binds,last):return ['do IO<'+typ+'>:',*[f'  +{v} : {t} <- {x}' for v,t,x in binds],*self.indent(last)]
    def add_module(self,name,path,source):
        if name in self.loading:raise TranslationError('service objects: cyclic import requires partial-module execution',source=path)
        if name in self.modules:return self.modules[name]
        tree=ast.parse(source,filename=path);compile(source,path,'exec')
        if any(isinstance(x,ast.AsyncFunctionDef) for x in tree.body):
            from .scopes_async import ScopeAsyncPass
            tree=ScopeAsyncPass(path)._pure_async(tree)
        mod=SourceModule(name,path,tree);self.modules[name]=mod;self.loading.add(name)
        self.parents.update({c:n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)})
        try:self.scan(mod)
        finally:self.loading.remove(name)
        return mod
    def local_module(self,name,mod,n):
        if not self.project_root:return None
        if not all(x.isidentifier() for x in name.split('.')):self.fail(n,'invalid local import',mod)
        base=self.project_root.joinpath(*name.split('.'));p=base/'__init__.py' if (base/'__init__.py').is_file() else base.with_suffix('.py')
        if not p.is_file():return None
        if not p.resolve().is_relative_to(self.project_root):self.fail(n,'module outside source root',mod)
        source=p.read_text(encoding='utf-8-sig');path=p.relative_to(self.project_root).as_posix()
        if name in self.modules:local=self.modules[name]
        elif any(isinstance(n,ast.ImportFrom) and n.module=='decimal' and not n.level for n in ast.parse(source).body):
            local=self.add_value_library(name,path,source)
        else:local=self.add_module(name,path,source)
        self.load_parents(local)
        return local
    def add_value_library(self,name,path,source):
        # Closed Decimal libraries already have a certified immutable compiler.
        # Link its emitted declarations, not a second Decimal implementation.
        # Scalar values only cross the ABI; references/containers cannot escape.
        from .value_module import Compiler as ValueCompiler
        if self.value_library is not None:self.fail(None,'multiple immutable value-library namespaces not linked')
        compiler=ValueCompiler(source,path);code=compiler.compile(cases=[])
        if not compiler.decimal:self.fail(None,'expected closed Decimal library')
        mod=SourceModule(name,path,compiler.tree,functions=dict(compiler.functions),bindings=set(compiler.functions),value_library=compiler)
        self.modules[name]=mod;self.value_library=(mod,code);self.integer_runtime=True
        return mod
    def load_parents(self,mod):
        # Empty or executable package initializers run once, outermost first.
        parts=mod.name.split('.')
        for i in range(1,len(parts)):
            parent='.'.join(parts[:i]);q=self.project_root.joinpath(*parts[:i],'__init__.py')
            if not q.is_file():continue
            if parent in self.loading:self.fail(mod.tree,'cyclic package initialization requires partial-module semantics',mod)
            dep=self.add_module(parent,q.relative_to(self.project_root).as_posix(),q.read_text(encoding='utf-8-sig'))
            if dep.name not in mod.parents:mod.parents.append(dep.name)
    def bind(self,mod,name,value,n):
        if name in mod.bindings or name in BUILTINS or name in ERRORS or name.startswith('__so_'):self.fail(n,'duplicate or reserved module binding '+name,mod)
        mod.bindings.add(name);return value
    def scan(self,mod):
        future=any(isinstance(n,ast.ImportFrom) and n.module=='__future__' and all(a.name=='annotations' for a in n.names) for n in mod.tree.body)
        for n in mod.tree.body:
            if isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and type(n.value.value) is str or isinstance(n,ast.Pass):continue
            if isinstance(n,ast.ImportFrom) and n.module=='__future__' and not n.level and all(a.name=='annotations' and not a.asname for a in n.names):continue
            if isinstance(n,(ast.Import,ast.ImportFrom)):
                if isinstance(n,ast.Import):rows=[(a.name,None,a.asname or a.name.split('.')[0]) for a in n.names]
                else:
                    base=n.module or ''
                    if n.level:
                        pkg=mod.name if mod.path.endswith('/__init__.py') else mod.name.rpartition('.')[0];parts=pkg.split('.') if pkg else []
                        if n.level>len(parts):self.fail(n,'relative import escapes package',mod)
                        base='.'.join(parts[:len(parts)-n.level+1]+([base] if base else []))
                    rows=[(base,a.name,a.asname or a.name) for a in n.names]
                for module,member,name in rows:
                    local=self.local_module(module,mod,n)
                    if local:
                        if member is None:
                            if '.' in module and name==module.split('.')[0]:self.fail(n,'dotted import without alias',mod)
                            binding=('local_module',local.name)
                        else:
                            if member not in local.bindings:self.fail(n,'unbound local export '+module+'.'+member,mod)
                            if member not in local.functions and member not in local.classes:self.fail(n,'from-import value snapshot requires import binding identity',mod)
                            binding=('local_export',local.name,member)
                        mod.initializers.append(('import',local.name,n))
                    else:
                        if module not in FOREIGN_IMPORTS or member and FOREIGN_IMPORTS[module] is not None and member not in FOREIGN_IMPORTS[module]:self.fail(n,'native foreign binding unavailable: '+module+('.'+member if member else ''),mod)
                        if module=='typing' and not future:self.fail(n,'typing import needs postponed annotations',mod)
                        binding=('foreign',module,member)
                    mod.imports[name]=self.bind(mod,name,binding,n)
                continue
            if isinstance(n,ast.FunctionDef):
                self.bind(mod,n.name,None,n);self.signature(n,mod);mod.functions[n.name]=n;continue
            if isinstance(n,ast.ClassDef):
                self.bind(mod,n.name,None,n)
                if n.decorator_list or n.keywords:self.fail(n,'decorated class/metaclass needs runtime class construction',mod)
                if len(n.bases)==1 and isinstance(n.bases[0],ast.Name) and n.bases[0].id in ERRORS|set(mod.errors) and all(isinstance(x,ast.Pass) or isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and type(x.value.value) is str for x in n.body):mod.errors[n.name]=n.bases[0].id;continue
                if n.bases:self.fail(n,'class inheritance not lowered',mod)
                methods={}
                for m in n.body:
                    if isinstance(m,ast.FunctionDef):
                        if m.name in methods or m.name.startswith('__') and m.name!='__init__':self.fail(m,'dynamic method protocol not lowered',mod)
                        self.signature(m,mod)
                        if m.name=='__init__' and any(isinstance(t,ast.Return) and t.value is not None and not (isinstance(t.value,ast.Constant) and t.value.value is None) for t in ast.walk(m)):self.fail(m,'constructor must return None',mod)
                        if not m.args.args or m.args.args[0].arg!='self':self.fail(m,'instance method needs self',mod)
                        methods[m.name]=m
                    elif isinstance(m,ast.AnnAssign) and isinstance(m.target,ast.Name) and m.value is None and (future or isinstance(m.annotation,ast.Name) and m.annotation.id in ('int','str','bool','list','dict','tuple','set')):continue
                    elif isinstance(m,ast.Pass) or isinstance(m,ast.Expr) and isinstance(m.value,ast.Constant) and type(m.value.value) is str:continue
                    else:self.fail(m,'executable class body not lowered',mod)
                mod.classes[n.name]=methods;continue
            if isinstance(n,(ast.Assign,ast.AnnAssign)):
                targets=n.targets if isinstance(n,ast.Assign) else [n.target]
                if len(targets)!=1 or not isinstance(targets[0],ast.Name) or n.value is None:self.fail(n,'module initialization needs single binding',mod)
                self.bind(mod,targets[0].id,None,n);mod.initializers.append(('stmt',n,None));continue
            self.fail(n,'executable module statement not lowered: '+type(n).__name__,mod)
        # Static bindings are not first-class Python functions/classes. Rebinding
        # them, shadowing builtins in admitted code, or inspecting them is rejected.
    def signature(self,n,mod):
        if n.decorator_list or n.args.vararg or n.args.kwarg:self.fail(n,'decorators or variadic signature not lowered',mod)
        for d in [*n.args.defaults,*n.args.kw_defaults]:
            if d is not None and not isinstance(d,ast.Constant):self.fail(d,'default must be immutable scalar literal',mod)
        if not all(isinstance(x,ast.Constant) and (x.value is None or type(x.value) in (str,int,bool)) for x in n.args.defaults+[x for x in n.args.kw_defaults if x is not None]):self.fail(n,'unsupported default object',mod)
    def scope_for(self,mod,fn):
        locals_={a.arg for a in [*fn.args.posonlyargs,*fn.args.args,*fn.args.kwonlyargs]};globals_=set()
        for n in ast.walk(fn):
            if n is not fn and isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda,ast.Import,ast.ImportFrom,ast.Nonlocal,ast.Yield,ast.YieldFrom,ast.Await)):
                self.fail(n,'dynamic lexical/import/suspension semantics unavailable',mod)
            if isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)):
                ancestor=self.parents.get(n)
                while ancestor is not None and ancestor is not fn and not isinstance(ancestor,ast.comprehension):ancestor=self.parents.get(ancestor)
                if not isinstance(ancestor,ast.comprehension):locals_.add(n.id)
            if isinstance(n,ast.ExceptHandler) and n.name:locals_.add(n.name)
            if isinstance(n,ast.Global):globals_.update(n.names)
        if any(k.startswith('__so_') for k in locals_):self.fail(fn,'reserved generated binding',mod)
        if globals_ & (set(mod.functions)|set(mod.classes)|set(mod.errors)|set(mod.imports)):self.fail(fn,'dynamic callable/import rebinding',mod)
        if (locals_-globals_)&(set(mod.functions)|set(mod.classes)|set(mod.errors)|set(mod.imports)|BUILTINS|ERRORS):self.fail(fn,'shadowed static binding',mod)
        return Scope(mod,locals_,globals_)
    def lookup_binding(self,n,sc):
        if isinstance(n,ast.Name) and not sc.local(n.id):
            if n.id in sc.module.imports:return sc.module.imports[n.id]
            if n.id in sc.module.functions:return ('local_export',sc.module.name,n.id)
            if n.id in sc.module.classes:return ('class',sc.module.name,n.id)
            if n.id in sc.module.errors or n.id in ERRORS:return ('error',n.id)
            if n.id in BUILTINS and n.id not in sc.module.bindings:return ('builtin',n.id)
        if isinstance(n,ast.Attribute):
            ref=self.lookup_binding(n.value,sc)
            if ref and ref[0]=='foreign' and FOREIGN_IMPORTS[ref[1]] is not None:
                member=(ref[2]+'.' if ref[2] else '')+n.attr
                if member in FOREIGN_IMPORTS[ref[1]]:return ('foreign',ref[1],member)
            if ref and ref[0]=='local_module' and n.attr in self.modules[ref[1]].bindings:return ('local_export',ref[1],n.attr)
        return None
    def get(self,sc,name):return ('get:' if sc.local(name) else 'getg:')+(name if sc.local(name) else sc.module.name+'.'+name)
    def put(self,sc,name):return ('put:' if sc.local(name) else 'putg:')+(name if sc.local(name) else sc.module.name+'.'+name)
    def failed(self,typ,value):return self.pure(typ,value if typ=='String' else 'SFError{'+value+'}')
    def check(self,action,typ,cap,cont,*,allow_error=False):
        """Evaluate once, propagate an error, then enter explicit continuation."""
        v=self.fresh('r')
        if allow_error:return self.do(typ,[(v,'String',action)],cont(v))
        k=self.fn(typ,[('bad','Bool',False),v,*cap],['match bad:','  case True{}:','    '+self.failed(typ,v),'  case False{}:',*self.indent(cont(v),4)])
        return self.do(typ,[(v,'String',action)],[self.call(k,'Service.is_error('+v+')',v,*cap)])
    def evals(self,actions,typ,cap,final,values=()):
        if not actions:return final(list(values))
        return self.check(actions[0],typ,cap+list(values),lambda v:self.evals(actions[1:],typ,cap,final,(*values,v)))
    def eval_nodes(self,nodes,sc,typ,cap,final):return self.evals([self.call(self.expr(n,sc),'frame') for n in nodes],typ,cap,final)
    def truth(self,value,typ,cap,yes,no):
        k=self.fn(typ,[('flag','Bool',False),*cap],['match flag:','  case True{}:',*self.indent(yes,4),'  case False{}:',*self.indent(no,4)])
        b=self.fresh('b');return self.do(typ,[(b,'Bool','Service.truth('+value+')')],[self.call(k,b,*cap)])
    def expr(self,n,sc):
        self.current=sc.module
        def E(body):return self.fn('String',['frame'],body)
        def op(name,nodes):return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda vals:[self.raw(name,vals)]))
        if isinstance(n,ast.Constant):
            x=n.value
            if x is None:return E([self.raw('none')])
            if type(x) is bool:return E([self.raw('true' if x else 'false')])
            if type(x) is int:
                if len(str(abs(x)))>128:self.fail(n,'integer literal exceeds reviewed 128-digit object domain',sc.module)
                return E([self.rawtext('integer',str(x))])
            if type(x) is bytes:return E([self.rawtext('bytes',x.hex())])
            if type(x) is str and x.isascii() and '\x00' not in x:return E([self.rawtext('text',x)])
            self.fail(n,'literal outside native object domain',sc.module)
        if isinstance(n,ast.Name):
            ref=self.lookup_binding(n,sc)
            if ref:
                if ref[0]=='local_export' and ref[2] not in self.modules[ref[1]].functions and ref[2] not in self.modules[ref[1]].classes and ref[2] not in self.modules[ref[1]].errors:return E([self.raw('getg:'+ref[1]+'.'+ref[2],['frame'])])
                self.fail(n,'static callable/import escapes as value: '+n.id,sc.module)
            if n.id=='__file__' and not sc.local(n.id) and n.id not in sc.module.bindings:return E([self.rawtext('module_file',sc.module.path)])
            if n.id=='__name__' and not sc.local(n.id) and n.id not in sc.module.bindings:return E([self.rawtext('text',sc.module.name)])
            return E([self.raw(self.get(sc,n.id),['frame'])])
        if isinstance(n,ast.Attribute):
            ref=self.lookup_binding(n,sc)
            if ref and ref[0]=='local_export' and ref[2] not in self.modules[ref[1]].functions and ref[2] not in self.modules[ref[1]].classes:return E([self.raw('getg:'+ref[1]+'.'+ref[2],['frame'])])
            return op('attr:'+n.attr,[n.value])
        if isinstance(n,ast.Subscript):
            if isinstance(n.slice,ast.Slice):return op('slice',[n.value,n.slice.lower or const(None),n.slice.upper or const(None),n.slice.step or const(None)])
            return op('index',[n.value,n.slice])
        if isinstance(n,ast.BinOp) and type(n.op) in BINOPS:return op(BINOPS[type(n.op)],[n.left,n.right])
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.Not,ast.USub)):return op('not' if isinstance(n.op,ast.Not) else 'neg',[n.operand])
        if isinstance(n,ast.Compare):
            def cmp(i,left):
                right=self.call(self.expr(n.comparators[i],sc),'frame');kind=CMPOPS.get(type(n.ops[i]))
                if kind is None:self.fail(n,'comparison not lowered',sc.module)
                def after_right(r):
                    result=self.raw(kind,[left,r])
                    if isinstance(n.ops[i],(ast.IsNot,ast.NotIn)):
                        inv=self.fn('String',['frame',left,r],self.check(result,'String',['frame',left,r],lambda v:[self.raw('not',[v])]))
                        result=self.call(inv,'frame',left,r)
                    if i==len(n.ops)-1:return [result]
                    return self.check(result,'String',['frame',left,r],lambda v:self.truth(v,'String',['frame',r,v],cmp(i+1,r),[self.pure('String',v)]))
                return self.check(right,'String',['frame',left],after_right)
            return E(self.eval_nodes([n.left],sc,'String',['frame'],lambda v:cmp(0,v[0])))
        if isinstance(n,ast.BoolOp):
            def step(i):
                a=self.call(self.expr(n.values[i],sc),'frame')
                if i==len(n.values)-1:return [a]
                def choose(v):
                    onward=step(i+1);short=[self.pure('String',v)]
                    return self.truth(v,'String',['frame',v],onward if isinstance(n.op,ast.And) else short,short if isinstance(n.op,ast.And) else onward)
                return self.check(a,'String',['frame'],choose)
            return E(step(0))
        if isinstance(n,ast.IfExp):
            yes=[self.call(self.expr(n.body,sc),'frame')];no=[self.call(self.expr(n.orelse,sc),'frame')]
            return E(self.eval_nodes([n.test],sc,'String',['frame'],lambda v:self.truth(v[0],'String',['frame'],yes,no)))
        if isinstance(n,(ast.List,ast.Tuple,ast.Set)):
            if any(isinstance(x,ast.Starred) for x in n.elts):self.fail(n,'starred collection expansion not lowered',sc.module)
            return op({ast.List:'list',ast.Tuple:'tuple',ast.Set:'set'}[type(n)],n.elts)
        if isinstance(n,ast.Dict):
            # Each insertion/merge follows its own ordered evaluation.
            def insert(i,d):
                if i==len(n.keys):return [self.pure('String',d)]
                if n.keys[i] is None:
                    return self.eval_nodes([n.values[i]],sc,'String',['frame',d],lambda vs:self.check(self.raw('merge',[d,vs[0]]),'String',['frame',d],lambda _:insert(i+1,d)))
                return self.eval_nodes([n.keys[i],n.values[i]],sc,'String',['frame',d],lambda vs:self.check(self.raw('itemset',[d,*vs]),'String',['frame',d],lambda _:insert(i+1,d)))
            return E(self.check(self.raw('dict'),'String',['frame'],lambda d:insert(0,d)))
        if isinstance(n,ast.JoinedStr):
            parts=[]
            for v in n.values:
                if isinstance(v,ast.Constant):parts.append(v)
                elif isinstance(v,ast.FormattedValue) and v.format_spec is None and v.conversion in (-1,115,114):parts.append(ast.Call(func=mkname('repr' if v.conversion==114 else 'str'),args=[v.value],keywords=[]))
                else:self.fail(v,'format protocol not lowered',sc.module)
            node=const('')
            for p in parts:node=ast.BinOp(left=node,op=ast.Add(),right=p)
            return self.expr(node,sc)
        if isinstance(n,(ast.ListComp,ast.DictComp,ast.SetComp)):
            return self.comprehension(n,sc)
        if isinstance(n,ast.NamedExpr) and isinstance(n.target,ast.Name):
            if n.target.id not in sc.locals and not sc.top and n.target.id not in sc.globals:self.fail(n,'named expression scope not resolved',sc.module)
            return E(self.eval_nodes([n.value],sc,'String',['frame'],lambda vs:self.check(self.raw(self.put(sc,n.target.id),['frame',vs[0]]),'String',['frame',vs[0]],lambda _:[self.pure('String',vs[0])])))
        if isinstance(n,ast.Call):
            if isinstance(n.func,ast.Attribute) and n.func.attr=='format' and isinstance(n.func.value,ast.Constant) and type(n.func.value.value) is str and all(isinstance(x,ast.Constant) and type(x.value) in (str,int,bool,type(None)) for x in n.args):
                # Existing literal formatting pass; literal inputs cannot change
                # binding order or cause repeated effectful evaluation.
                from .normalization import NormalizationPass
                return self.expr(NormalizationPass(sc.module.path)._strings(copy.deepcopy(n)),sc)
            return self.call_expr(n,sc)
        self.fail(n,'expression not lowered: '+type(n).__name__,sc.module)
    def bind_call(self,node,params,defaults,*,posonly=(),kwonly=(),sc):
        if len(node.args)>len(params)-len(kwonly) or any(isinstance(a,ast.Starred) for a in node.args) or any(k.arg is None for k in node.keywords):self.fail(node,'unsupported call expansion/arity',sc.module)
        order=list(zip(params,node.args))+[(k.arg,k.value) for k in node.keywords]
        names=[p for p,_ in order]
        if len(set(names))!=len(names) or any(p not in params for p in names) or any(k.arg in posonly for k in node.keywords):self.fail(node,'invalid keyword binding',sc.module)
        for p in params:
            if p not in names:
                if p not in defaults:self.fail(node,'missing argument '+p,sc.module)
                order.append((p,defaults[p] if isinstance(defaults[p],ast.AST) else const(defaults[p])))
        return [v for _,v in order],[next(i for i,(k,_) in enumerate(order) if k==p) for p in params]
    def params(self,fn,skip=0):
        a=fn.args;pos=[x.arg for x in [*a.posonlyargs,*a.args]];kw=[x.arg for x in a.kwonlyargs]
        defaults=dict(zip(pos[len(pos)-len(a.defaults):],a.defaults));defaults.update({k:v for k,v in zip(kw,a.kw_defaults) if v is not None})
        return pos[skip:]+kw,defaults,[x.arg for x in a.posonlyargs][skip:],kw
    def user_call(self,node,sc,mod,name,fn,*,receiver=None):
        params,defaults,pos,kw=self.params(fn,1 if receiver is not None else 0)
        nodes,order=self.bind_call(node,params,defaults,posonly=pos,kwonly=kw,sc=sc)
        values=([receiver] if receiver is not None else [])+nodes
        def final(vs):
            args=([vs[0]] if receiver is not None else [])+[vs[i+(1 if receiver is not None else 0)] for i in order]
            return self.check(self.raw('module',['frame']),'String',['frame',*vs],lambda m:[self.call(self.label(mod,name),m,*args)])
        return self.fn('String',['frame'],self.eval_nodes(values,sc,'String',['frame'],final))
    def value_call(self,n,sc,mod,name):
        fn=mod.functions[name];params,_,pos,kw=self.params(fn)
        nodes,order=self.bind_call(n,params,mod.value_library.defaults[name],posonly=pos,kwonly=kw,sc=sc)
        def bridge(vs):
            binds=[(self.fresh('dv'),'DValue',self.call('SOValue.read',v)) for v in vs]
            args=[binds[i][0] for i in order]
            return self.do('String',binds,[self.call('SOValue.finish',self.call('DExport.'+name,*args))])
        return self.fn('String',['frame'],self.eval_nodes(nodes,sc,'String',['frame'],bridge))
    def thread_ctor(self,n,sc):
        # Reuse Bend's existing IO.spawn path (bound_transport.bend). Targets
        # are source functions, never interpreter callbacks or Python threads.
        opts={k.arg:k.value for k in n.keywords}
        if n.args or len(opts)!=len(n.keywords) or set(opts)-{'target','args','name','daemon'} or 'target' not in opts:self.fail(n,'Thread requires closed target and keyword schema',sc.module)
        if not isinstance(opts.get('daemon'),ast.Constant) or opts['daemon'].value is not True:self.fail(n,'only explicit daemon=True thread lifetime is reviewed',sc.module)
        target=opts['target'];ref=self.lookup_binding(target,sc);receiver=None
        if ref and ref[0]=='local_export' and ref[2] in self.modules[ref[1]].functions:
            mod=self.modules[ref[1]];name=ref[2];fn=mod.functions[name]
            if mod.value_library:self.fail(n,'immutable library thread target not lowered',sc.module)
        elif isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id=='self' and getattr(sc,'cls',None) and target.attr in sc.module.classes[sc.cls]:
            mod=sc.module;name=sc.cls+'.'+target.attr;fn=mod.classes[sc.cls][target.attr];receiver=target.value
        else:self.fail(n,'thread target must be static source function or self method',sc.module)
        args=opts.get('args',ast.Tuple(elts=[],ctx=ast.Load()))
        if not isinstance(args,ast.Tuple) or any(isinstance(x,ast.Starred) for x in args.elts):self.fail(n,'thread args must be explicit tuple',sc.module)
        params,defaults,po,kw=self.params(fn,1 if receiver is not None else 0)
        call=ast.Call(func=target,args=args.elts,keywords=[])
        nodes,order=self.bind_call(call,params,defaults,posonly=po,kwonly=kw,sc=sc)
        # Evaluate target receiver, supplied tuple and name in Python keyword
        # order; defaults are immutable values. No name/daemon inspection API.
        values=[];indices={};receiver_i=None
        for k in n.keywords:
            if k.arg=='target' and receiver is not None:receiver_i=len(values);values.append(receiver)
            elif k.arg=='args':
                for i,node in enumerate(nodes[:len(args.elts)]):indices[i]=len(values);values.append(node)
            elif k.arg=='name':
                if not isinstance(k.value,ast.Constant) or type(k.value.value) not in (str,type(None)):self.fail(k,'Thread name must be literal or None',sc.module)
        for i,node in enumerate(nodes):
            if i not in indices:indices[i]=len(values);values.append(node)
        label=self.label(mod,name);self.thread_targets[label]=len(params)+(receiver is not None);self.thread_runtime=True
        def make(vs):
            bound=([vs[receiver_i]] if receiver_i is not None else [])+[vs[indices[i]] for i in order]
            return self.check(self.raw('module',['frame']),'String',['frame',*vs],lambda module:[self.raw('thread:'+label,[module,*bound])])
        return self.fn('String',['frame'],self.eval_nodes(values,sc,'String',['frame'],make))
    def emit_thread_runtime(self):
        if not self.thread_runtime:return
        # A descriptor holds the source target and captured handles. Start is
        # atomic; the spawned task owns its completion notification.
        def dispatch(i,targets):
            if i==len(targets):return ['IO.die(Unit,1,"unknown native thread target")']
            label,count=targets[i]
            def invoke():
                binds=[];args=[]
                for j in range(count+1):
                    idx=self.fresh('idx');arg=self.fresh('arg');binds.append((idx,'String',self.rawtext('integer',str(j))));binds.append((arg,'String',self.raw('thread_arg',['thread',idx])));args.append(arg)
                result=self.fresh('result');done=self.fresh('done');binds.extend([(result,'String',self.call(label,*args)),(done,'String',self.raw('thread_done',['thread',result]))]);return self.do('Unit',binds,[self.pure('Unit','Unit{}')])
            flag=self.fresh('flag');b=self.fresh('bool');choose=self.fn('Unit',[('flag','Bool',False),'thread'],['match flag:','  case True{}:',*self.indent(invoke(),4),'  case False{}:',*self.indent(dispatch(i+1,targets),4)])
            return self.do('Unit',[(flag,'String',self.raw('thread_is:'+label,['thread'])),(b,'Bool','Service.flag('+flag+')')],[self.call(choose,b,'thread')])
        self.fn('Unit',['thread'],dispatch(0,list(self.thread_targets.items())),name='SOThread.run')
        self.fn('String',['thread'],self.check(self.raw('thread_begin',['thread']),'String',['thread'],lambda _ : ['do IO<String>:','  IO.spawn(Unit,SOThread.run(thread))','  Service.raw("none","")']),name='SOThread.start')

    def call_expr(self,n,sc):
        ref=self.lookup_binding(n.func,sc)
        def E(body):return self.fn('String',['frame'],body)
        def primitive(cmd,nodes):return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw(cmd,v)]))
        # Use the same reviewed scalar call-chain recognizer as the legacy
        # compiler. Alias resolution excludes local shadowing; no byte object
        # is synthesized or allowed to escape the immediate encode/digest chain.
        aliases={name:binding[1] for name,binding in sc.module.imports.items()
                 if binding[0]=='foreign' and binding[2] is None and not sc.local(name)}
        scalar=native_scalar.recognize(n,aliases)
        if scalar is not None:
            opcode,args=scalar
            return primitive('scalar:'+str(opcode),args)
        # Foreign type/algorithm descriptors are static bindings; no substitute
        # algorithm, no user-provided native symbol or unverified signature.
        def binding(node):return self.lookup_binding(node,sc)
        ec='cryptography.hazmat.primitives.asymmetric'
        prim='cryptography.hazmat.primitives'
        def zero_call(node,b):return isinstance(node,ast.Call) and not node.args and not node.keywords and binding(node.func)==b
        def ecdsa(node):return isinstance(node,ast.Call) and binding(node.func)==('foreign',ec,'ec.ECDSA') and len(node.args)==1 and not node.keywords and zero_call(node.args[0],('foreign',prim,'hashes.SHA256'))
        if isinstance(n.func,ast.Attribute) and n.func.attr=='hexdigest' and not n.args and not n.keywords:
            inner=n.func.value
            if isinstance(inner,ast.Call) and binding(inner.func)==('foreign','hashlib','sha256') and len(inner.args)==1 and not inner.keywords:return primitive('crypto:sha',inner.args)
        if ref==('foreign',ec,'ec.generate_private_key') and len(n.args)==1 and not n.keywords and zero_call(n.args[0],('foreign',ec,'ec.SECP256R1')):return primitive('crypto:generate',[])
        if ref==('foreign',prim,'serialization.load_pem_public_key') and len(n.args)==1 and not n.keywords:return primitive('crypto:load',n.args)
        if ref==('foreign','base64','urlsafe_b64encode') and len(n.args)==1 and not n.keywords:return primitive('b64urlencode',n.args)
        if ref==('foreign','base64','urlsafe_b64decode') and len(n.args)==1 and not n.keywords:return primitive('b64urldecode',n.args)
        if ref==('builtin','isinstance') and len(n.args)==2 and not n.keywords:
            target=binding(n.args[1]);obj=n.args[0]
            if target==('foreign',ec,'ec.EllipticCurvePublicKey'):return primitive('crypto:ispublic',[obj])
            if target==('foreign',ec,'ec.SECP256R1') and isinstance(obj,ast.Attribute) and obj.attr=='curve':return primitive('crypto:curve',[obj.value])
        if not ref and isinstance(n.func,ast.Attribute):
            name=n.func.attr;obj=n.func.value
            if name in ('encode','decode','rstrip','sign','verify','public_key','public_bytes') and any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'native byte/key adapter conflicts with source method',sc.module)
            if name in ('encode','decode') and len(n.args)<=1 and not n.keywords and (not n.args or isinstance(n.args[0],ast.Constant) and n.args[0].value in ('ascii','utf-8')):return primitive(name,[obj])
            if name=='rstrip' and len(n.args)==1 and not n.keywords:return primitive('rstrip',[obj,*n.args])
            if name=='public_key' and not n.args and not n.keywords:return primitive('crypto:public',[obj])
            if name=='public_bytes' and len(n.args)==2 and not n.keywords and binding(n.args[1])==('foreign',prim,'serialization.PublicFormat.SubjectPublicKeyInfo'):
                fmt=binding(n.args[0]);fmts={('foreign',prim,'serialization.Encoding.PEM'):'pem',('foreign',prim,'serialization.Encoding.DER'):'der'}
                if fmt in fmts:return primitive('crypto:'+fmts[fmt],[obj])
            if name in ('sign','verify') and not n.keywords and len(n.args)==(2 if name=='sign' else 3) and ecdsa(n.args[-1]):return primitive('crypto:'+name,[obj,*n.args[:-1]])
        if ref and ref[0]=='local_export':
            mod=self.modules[ref[1]];name=ref[2]
            if name in mod.functions:
                if sc.init:self.fail(n,'initializer calling a source function needs declaration-order runtime',sc.module)
                if mod.value_library is not None:return self.value_call(n,sc,mod,name)
                return self.user_call(n,sc,mod,name,mod.functions[name])
            if name in mod.classes:ref=('class',mod.name,name)
            else:self.fail(n,'non-callable local export',sc.module)
        if ref and ref[0]=='class':
            mod=self.modules[ref[1]];name=ref[2];methods=mod.classes[name];ctor=methods.get('__init__')
            if sc.init:self.fail(n,'initializer class call needs declaration-order runtime',sc.module)
            params,defaults,pos,kw=self.params(ctor,1) if ctor else ([],{},[],[])
            nodes,order=self.bind_call(n,params,defaults,posonly=pos,kwonly=kw,sc=sc)
            def make(vs):
                return self.check(self.raw('object:'+mod.name+'.'+name),'String',['frame',*vs],lambda obj:self.check(self.raw('module',['frame']),'String',['frame',obj,*vs],lambda m:self.check(self.call(self.label(mod,name+'.__init__'),m,obj,*[vs[i] for i in order]),'String',[obj],lambda result:[self.pure('String',obj)]) if ctor else [self.pure('String',obj)]))
            return E(self.eval_nodes(nodes,sc,'String',['frame'],make))
        if ref and ref[0]=='builtin':
            name=ref[1]
            if name=='print':
                # Closed stream selection. Values, sep/end and flush are evaluated in source order.
                if len(n.args)!=1 or any(k.arg not in ('file','flush') for k in n.keywords):self.fail(n,'print supports one value and explicit standard stream',sc.module)
                stream='stdout';flush=const(False)
                for k in n.keywords:
                    if k.arg=='file':
                        binding=self.lookup_binding(k.value,sc)
                        if binding not in (('foreign','sys','stdout'),('foreign','sys','stderr')):self.fail(k,'print file must be a reviewed standard stream',sc.module)
                        stream=binding[2]
                    else:flush=k.value
                return primitive('print:'+stream,[n.args[0],flush])
            if n.keywords and name!='enumerate':self.fail(n,'builtin keyword call not lowered',sc.module)
            if name=='isinstance' and len(n.args)==2 and isinstance(n.args[1],ast.Name) and n.args[1].id in ('str','dict','list','tuple','bool','int','Path','bytes'):
                return primitive('isinstance:'+n.args[1].id,[n.args[0]])
            if name in ('str','repr','bool','len','sorted') and len(n.args)==1:return primitive('truth' if name=='bool' else name,n.args)
            if name in ('max','min') and len(n.args)==2:return primitive(name,n.args)
            if name in ('range','enumerate'):
                parent=self.parents.get(n)
                if not (isinstance(parent,(ast.For,ast.comprehension)) and parent.iter is n):self.fail(n,'iterator escape outside reviewed immediate iteration',sc.module)
                if name=='range' and 1<=len(n.args)<=3:return primitive('range',n.args)
                if name=='enumerate':
                    nodes,order=self.bind_call(n,['iterable','start'],{'start':0},sc=sc)
                    return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('enumerate',[v[i] for i in order])]))
                self.fail(n,'invalid iterator arguments',sc.module)
            if name=='int' and len(n.args)==1:return primitive('int',n.args)
            if name=='dict' and len(n.args)<=1:return primitive('dictcopy' if n.args else 'dict',n.args)
            if name in ('list','tuple','set') and not n.args:return primitive(name,[])
            self.fail(n,'builtin call outside reviewed domain: '+name,sc.module)
        if ref and ref[0]=='foreign':
            mod,mem=ref[1:]
            if (mod,mem)==('argparse','ArgumentParser'):
                nodes,order=self.bind_call(n,['description','add_help','allow_abbrev'],{'description':None,'add_help':True,'allow_abbrev':True},kwonly=['description','add_help','allow_abbrev'],sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('argparser',[v[i] for i in order])]))
            if (mod,mem)==('queue','Queue'):
                nodes,order=self.bind_call(n,['maxsize'],{'maxsize':0},sc=sc)
                return primitive('queue',nodes)
            if (mod,mem)==('collections','deque'):
                nodes,order=self.bind_call(n,['maxlen'],{},kwonly=['maxlen'],sc=sc)
                return primitive('deque',nodes)
            if (mod,mem)==('os','getenv') and len(n.args) in (1,2) and not n.keywords:
                return primitive('scalar:1',n.args if len(n.args)==2 else [*n.args,const(None)])
            if (mod,mem)==('pathlib','Path') and len(n.args)==1 and not n.keywords:return primitive('path',n.args)
            if (mod,mem)==('threading','Lock') and not n.args and not n.keywords:return primitive('lock',[])
            if (mod,mem)==('threading','Event') and not n.args and not n.keywords:return primitive('event',[])
            if (mod,mem)==('threading','Thread'):return self.thread_ctor(n,sc)
            if (mod,mem)==('json','loads') and len(n.args)==1 and not n.keywords:return primitive('jsonloads',n.args)
            if (mod,mem)==('json','dumps'):
                if len(n.args)!=1 or any(k.arg not in ('indent','sort_keys','separators','ensure_ascii','allow_nan') for k in n.keywords):self.fail(n,'JSON options not lowered',sc.module)
                indent=const(0);sort=const(False);compact=const(False);nodes=[n.args[0]];positions={'data':0}
                for k in n.keywords:
                    if k.arg in ('ensure_ascii','allow_nan'):
                        if not isinstance(k.value,ast.Constant) or k.value.value is not (k.arg=='ensure_ascii'):self.fail(k,'JSON options outside ASCII finite value domain',sc.module)
                        continue
                    if k.arg=='separators':
                        if not isinstance(k.value,ast.Tuple) or len(k.value.elts)!=2 or not all(isinstance(x,ast.Constant) for x in k.value.elts) or [x.value for x in k.value.elts]!=[',',':']:self.fail(k,'only compact separators reviewed',sc.module)
                        value=const(True)
                    else:
                        if k.arg=='indent' and not (isinstance(k.value,ast.Constant) and type(k.value.value) is int and 1<=k.value.value<=8):self.fail(k,'explicit JSON indent requires positive bounded literal',sc.module)
                        value=k.value
                    positions[k.arg]=len(nodes);nodes.append(value)
                for key,value in [('indent',indent),('sort_keys',sort),('separators',compact)]:
                    if key not in positions:positions[key]=len(nodes);nodes.append(value)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('jsondumps',[v[positions[k]] for k in ('data','indent','sort_keys','separators')])]))
            if (mod,mem)==('re','fullmatch') and len(n.args)==2 and not n.keywords and isinstance(n.args[0],ast.Constant) and type(n.args[0].value) is str:
                import re
                # Explicit shared ASCII regex subset: literal alphanumeric
                # runs and a character class with + or bounded repetition.
                if not re.fullmatch(r'[A-Za-z0-9]*\[[A-Za-z0-9_\-]+\](?:\+|\{[0-9]+\})',n.args[0].value):self.fail(n,'regex outside shared ASCII fullmatch subset',sc.module)
                parent=self.parents.get(n)
                if not (isinstance(parent,ast.UnaryOp) and isinstance(parent.op,ast.Not) or isinstance(parent,ast.Call) and isinstance(parent.func,ast.Name) and parent.func.id=='bool' or isinstance(parent,ast.If) and parent.test is n):self.fail(n,'regex match object escapes truth-only use',sc.module)
                return primitive('fullmatch',n.args)
            self.fail(n,'foreign call not lowered: '+mod+'.'+str(mem),sc.module)
        if isinstance(n.func,ast.Attribute) and not ref:
            name=n.func.attr
            stream=self.lookup_binding(n.func.value,sc)
            if stream in (('foreign','sys','stdout'),('foreign','sys','stderr')):
                if name=='write' and len(n.args)==1 and not n.keywords:return primitive('write:'+stream[2],n.args)
                if name=='flush' and not n.args and not n.keywords:return primitive('flush:'+stream[2],[])
                self.fail(n,'unsupported stream operation',sc.module)
            # Calls on statically known self are direct, including recursion.
            cls=getattr(sc,'cls',None)
            if isinstance(n.func.value,ast.Name) and n.func.value.id=='self' and cls and name in sc.module.classes[cls]:
                return self.user_call(n,sc,sc.module,cls+'.'+name,sc.module.classes[cls][name],receiver=n.func.value)
            if name in ('start','is_alive','is_set','set','clear') and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                if name=='start':
                    self.thread_runtime=True
                    return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:[self.call('SOThread.start',v[0])]))
                return primitive(name,[n.func.value])
            if name=='join' and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('join_any',[n.func.value])
            adapter_names={'add_argument','parse_args','put_nowait','get_nowait','qsize','empty','full','task_done','appendleft','popleft','pop'}
            if name in adapter_names and any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'native adapter method conflicts with source class dispatch',sc.module)
            if name=='add_argument':
                # Only strict long flags and the existing S/I scanner plus
                # store_true. Type converters remain statically resolved.
                import re
                if len(n.args)!=1 or not isinstance(n.args[0],ast.Constant) or type(n.args[0].value) is not str or not re.fullmatch(r'--[A-Za-z][A-Za-z0-9_-]*',n.args[0].value):self.fail(n,'only literal long argument flags',sc.module)
                if not isinstance(self.parents.get(n),ast.Expr):self.fail(n,'argument Action object cannot escape',sc.module)
                kws=[]
                action=next((k.value for k in n.keywords if k.arg=='action'),const('store'))
                if not isinstance(action,ast.Constant) or action.value not in ('store','store_true'):self.fail(n,'only store/store_true argument actions',sc.module)
                if action.value=='store_true' and any(k.arg=='type' for k in n.keywords):self.fail(n,'store_true does not accept a type converter',sc.module)
                for k in n.keywords:
                    if k.arg=='type':
                        if not isinstance(k.value,ast.Name) or k.value.id not in ('int','str') or self.lookup_binding(k.value,sc)!=('builtin',k.value.id):self.fail(k,'only builtin int/str argument converters',sc.module)
                        kws.append(ast.keyword(arg='type',value=const(k.value.id)))
                    else:kws.append(k)
                call=ast.Call(func=n.func,args=n.args,keywords=kws)
                params=['flag','type','default','required','action','help']
                nodes,order=self.bind_call(call,params,{'type':'str','default':False if action.value=='store_true' else None,'required':False,'action':'store','help':None},kwonly=params[1:],sc=sc)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('argadd',[v[0],*[v[i+1] for i in order]])]))
            if name=='parse_args':
                nodes,order=self.bind_call(n,['args'],{'args':None},sc=sc)
                return primitive('argparse',[n.func.value,*nodes])
            if name in ('put','join') or name=='get' and (not n.args and not n.keywords or any(k.arg in ('block','timeout') for k in n.keywords)):
                if any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'queue adapter conflicts with source method',sc.module)
                params=['item','block','timeout'] if name=='put' else ['block','timeout'] if name=='get' else []
                nodes,order=self.bind_call(n,params,{'block':True,'timeout':None},sc=sc)
                if name!='join':
                    idx=order[params.index('timeout')];t=nodes[idx]
                    if isinstance(t,ast.Constant) and type(t.value) in (int,float):
                        from decimal import Decimal
                        ms=Decimal(str(t.value))*1000
                        if ms!=ms.to_integral_value() or not -86400000<=ms<=86400000:self.fail(t,'queue timeout needs exact bounded milliseconds',sc.module)
                        nodes[idx]=const(int(ms))
                    elif not isinstance(t,ast.Constant) or t.value is not None:self.fail(t,'dynamic queue timeout requires numeric duration adapter',sc.module)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('queue_'+name,[v[0],*[v[i+1] for i in order]])]))
            if name in ('put_nowait','get_nowait','qsize','empty','full','task_done','appendleft','popleft','pop'):
                params=['item'] if name in ('put_nowait','appendleft') else []
                nodes,order=self.bind_call(n,params,{},sc=sc)
                return primitive(name,[n.func.value,*nodes])
            if name in METHODS:
                if name in ('add','lower','upper','startswith','endswith') and any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'native method conflicts with source dispatch',sc.module)
                params,defaults=METHODS[name];nodes,order=self.bind_call(n,params,defaults,sc=sc)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('setadd' if name=='add' else name,[v[0],*[v[i+1] for i in order]])]))
            # General method dispatch with known class methods. Different
            # signatures are rejected instead of speculatively binding.
            candidates=[(m,c,methods[name]) for m in self.modules.values() for c,methods in m.classes.items() if name in methods]
            if candidates:
                sigs=[self.params(f,1) for _,_,f in candidates]
                params,defaults,pos,kw=sigs[0]
                if any((p,list(d),po,k)!=(params,list(defaults),pos,kw) or any(ast.dump(d[x])!=ast.dump(defaults[x]) for x in d) for p,d,po,k in sigs):self.fail(n,'heterogeneous method signatures require dynamic binding',sc.module)
                nodes,order=self.bind_call(n,params,defaults,posonly=pos,kwonly=kw,sc=sc)
                def dispatch(v):
                    args=[v[i+1] for i in order]
                    def branch(i):
                        if i==len(candidates):return self.check(self.rawtext('text','unknown instance method'),'String',[],lambda msg:[self.raw('error:AttributeError',[msg])])
                        m,c,_=candidates[i];caps=['frame',*v];yes=self.check(self.raw('module',['frame']),'String',caps,lambda root:[self.call(self.label(m,c+'.'+name),root,v[0],*args)])
                        return self.check(self.raw('isclass:'+m.name+'.'+c,[v[0]]),'String',caps,lambda b:self.truth(b,'String',caps,yes,branch(i+1)))
                    return branch(0)
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],dispatch))
        self.fail(n,'call target not lowered: '+ast.unparse(n.func),sc.module)
    def flow_action(self,action,cap=('frame',)):
        return self.check(action,'ServiceFlow',list(cap),lambda _:[self.pure('ServiceFlow','SFNormal{}')])
    def flow_then(self,action,cap,normal,*,continue_=None,break_=None):
        f=self.fresh('flow')
        cases=['match '+f+':','  case SFNormal{}:',*self.indent(normal,4)]
        if continue_ is not None:cases+=['  case SFContinue{}:',*self.indent(continue_,4)]
        if break_ is not None:cases+=['  case SFBreak{}:',*self.indent(break_,4)]
        cases+=['  case other:','    '+self.pure('ServiceFlow','other')]
        k=self.fn('ServiceFlow',[(f,'ServiceFlow',False),*cap],cases)
        return self.do('ServiceFlow',[(f,'ServiceFlow',action)],[self.call(k,f,*cap)])
    def block(self,body,sc):
        if not body:return self.fn('ServiceFlow',['frame'],[self.pure('ServiceFlow','SFNormal{}')])
        first=self.stmt(body[0],sc)
        if len(body)==1:return first
        rest=self.block(body[1:],sc)
        return self.fn('ServiceFlow',['frame'],self.flow_then(self.call(first,'frame'),['frame'],[self.call(rest,'frame')]))
    def assign(self,target,value,sc,cap):
        if isinstance(target,ast.Name):return self.flow_action(self.raw(self.put(sc,target.id),['frame',value]),cap)
        if isinstance(target,ast.Attribute):return self.eval_nodes([target.value],sc,'ServiceFlow',cap,lambda v:self.flow_action(self.raw('attrset:'+target.attr,[v[0],value]),[*cap,*v]))
        if isinstance(target,ast.Subscript) and not isinstance(target.slice,ast.Slice):return self.eval_nodes([target.value,target.slice],sc,'ServiceFlow',cap,lambda v:self.flow_action(self.raw('itemset',[*v,value]),[*cap,*v]))
        if isinstance(target,(ast.Tuple,ast.List)):
            if any(isinstance(x,ast.Starred) for x in target.elts):self.fail(target,'starred unpack not lowered',sc.module)
            def step(i):
                if i==len(target.elts):return [self.pure('ServiceFlow','SFNormal{}')]
                return self.check(self.rawtext('integer',str(i)),'ServiceFlow',cap,lambda idx:self.check(self.raw('index',[value,idx]),'ServiceFlow',cap,lambda v:self.flow_then(self.call(self.fn('ServiceFlow',['frame',v],self.assign(target.elts[i],v,sc,['frame',v])),'frame',v),cap,step(i+1))))
            return self.check(self.rawtext('integer',str(len(target.elts))),'ServiceFlow',cap,lambda count:self.check(self.raw('unpack',[value,count]),'ServiceFlow',cap,lambda _:step(0)))
        self.fail(target,'assignment target not lowered',sc.module)
    def stmt(self,n,sc):
        self.current=sc.module
        def S(body):return self.fn('ServiceFlow',['frame'],body)
        if isinstance(n,(ast.Pass,ast.Global)) or isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and type(n.value.value) is str:return S([self.pure('ServiceFlow','SFNormal{}')])
        if isinstance(n,ast.Expr):return S(self.flow_action(self.call(self.expr(n.value,sc),'frame')))
        if isinstance(n,(ast.Assign,ast.AnnAssign)):
            targets=n.targets if isinstance(n,ast.Assign) else [n.target]
            if len(targets)!=1 or n.value is None:self.fail(n,'multiple assignment/annotation-only local unsupported',sc.module)
            return S(self.eval_nodes([n.value],sc,'ServiceFlow',['frame'],lambda v:self.assign(targets[0],v[0],sc,['frame',v[0]])))
        if isinstance(n,ast.AugAssign) and type(n.op) in BINOPS:
            t=n.target;op=BINOPS[type(n.op)]
            if isinstance(t,ast.Name):
                return S(self.eval_nodes([mkname(t.id),n.value],sc,'ServiceFlow',['frame'],lambda vs:self.check(self.raw(op,vs),'ServiceFlow',['frame'],lambda v:self.assign(t,v,sc,['frame',v]))))
            if isinstance(t,ast.Attribute):
                return S(self.eval_nodes([t.value],sc,'ServiceFlow',['frame'],lambda vs:self.check(self.raw('attr:'+t.attr,vs),'ServiceFlow',['frame',*vs],lambda old:self.eval_nodes([n.value],sc,'ServiceFlow',['frame',*vs,old],lambda rhs:self.check(self.raw(op,[old,rhs[0]]),'ServiceFlow',['frame',*vs],lambda val:self.flow_action(self.raw('attrset:'+t.attr,[vs[0],val]),['frame',*vs,val]))))))
            self.fail(n,'augmented target not lowered',sc.module)
        if isinstance(n,ast.Return):return S(self.eval_nodes([n.value or const(None)],sc,'ServiceFlow',['frame'],lambda v:[self.pure('ServiceFlow','SFReturn{'+v[0]+'}')]))
        if isinstance(n,ast.If):
            yes=self.block(n.body,sc);no=self.block(n.orelse,sc)
            return S(self.eval_nodes([n.test],sc,'ServiceFlow',['frame'],lambda v:self.truth(v[0],'ServiceFlow',['frame'],[self.call(yes,'frame')],[self.call(no,'frame')])))
        if isinstance(n,ast.Match):
            from .normalization import NormalizationPass
            normalizer=NormalizationPass(sc.module.path)
            normalizer.reserved={x.id for x in ast.walk(sc.module.tree) if isinstance(x,ast.Name)}|sc.locals|sc.globals|sc.module.bindings
            normalized=normalizer._match(copy.deepcopy(n));sc.locals.add(normalized[0].targets[0].id)
            return self.block(normalized,sc)
        if isinstance(n,ast.Assert):
            if n.msg is not None:self.fail(n,'assert message object protocol not lowered',sc.module)
            bad=self.check(self.rawtext('text',''),'ServiceFlow',['frame'],lambda msg:self.do('ServiceFlow',[(e:=self.fresh('err'),'String',self.raw('error:AssertionError',[msg]))],[self.failed('ServiceFlow',e)]))
            return S(self.eval_nodes([n.test],sc,'ServiceFlow',['frame'],lambda v:self.truth(v[0],'ServiceFlow',['frame'],[self.pure('ServiceFlow','SFNormal{}')],bad)))
        if isinstance(n,ast.Break):
            if not sc.loop:self.fail(n,'break outside loop',sc.module)
            return S([self.pure('ServiceFlow','SFBreak{}')])
        if isinstance(n,ast.Continue):
            if not sc.loop:self.fail(n,'continue outside loop',sc.module)
            return S([self.pure('ServiceFlow','SFContinue{}')])
        if isinstance(n,ast.For):return self.for_stmt(n,sc)
        if isinstance(n,ast.While):return self.while_stmt(n,sc)
        if isinstance(n,ast.With):return self.with_stmt(n,sc)
        if isinstance(n,ast.Try):return self.try_stmt(n,sc)
        if isinstance(n,ast.Raise):
            if n.cause is not None and not (isinstance(n.cause,ast.Constant) and n.cause.value is None or isinstance(n.cause,ast.Name) and sc.local(n.cause.id)):self.fail(n,'exception cause identity not lowered',sc.module)
            if not isinstance(n.exc,ast.Call) or not isinstance(n.exc.func,ast.Name) or n.exc.func.id not in ERRORS|set(sc.module.errors) or len(n.exc.args)!=1 or n.exc.keywords:self.fail(n,'raise needs reviewed exception constructor and message',sc.module)
            cause=isinstance(n.cause,ast.Name)
            return S(self.eval_nodes([*n.exc.args,*([n.cause] if cause else [])],sc,'ServiceFlow',['frame'],lambda v:self.do('ServiceFlow',[(r:=self.fresh('err'),'String',self.raw(('error_from:' if cause else 'error:')+n.exc.func.id,v))],[self.pure('ServiceFlow','SFError{'+r+'}')])) )
        self.fail(n,'statement not lowered: '+type(n).__name__,sc.module)
    def for_stmt(self,n,sc):
        sc.loop+=1
        try:body=self.block(n.body,sc)
        finally:sc.loop-=1
        otherwise=self.block(n.orelse,sc);loop='SOG.'+self.fresh('loop')
        normal=[self.call(loop,'frame','it')]
        assign_fn=self.fn('ServiceFlow',['frame','item'],self.assign(n.target,'item',sc,['frame','item']))
        runbody=self.flow_then(self.call(body,'frame'),['frame','it'],normal,continue_=normal,break_=[self.pure('ServiceFlow','SFNormal{}')])
        start=self.flow_then(self.call(assign_fn,'frame','item'),['frame','it'],runbody)
        good=self.fn('ServiceFlow',[('bad','Bool',False),'frame','it','item'],['match bad:','  case True{}:','    '+self.failed('ServiceFlow','item'),'  case False{}:',*self.indent(start,4)])
        choose=self.fn('ServiceFlow',[('end','Bool',False),'frame','it','item'],['match end:','  case True{}:','    '+self.call(otherwise,'frame'),'  case False{}:','    '+self.call(good,'Service.is_error(item)','frame','it','item')])
        self.fn('ServiceFlow',['frame','it'],self.do('ServiceFlow',[('item','String',self.raw('next',['it']))],[self.call(choose,'Service.is_end(item)','frame','it','item')]),name=loop)
        return self.fn('ServiceFlow',['frame'],self.eval_nodes([n.iter],sc,'ServiceFlow',['frame'],lambda v:self.check(self.raw('iter',v),'ServiceFlow',['frame'],lambda it:[self.call(loop,'frame',it)])))
    def while_stmt(self,n,sc):
        sc.loop+=1
        try:body=self.block(n.body,sc)
        finally:sc.loop-=1
        otherwise=self.block(n.orelse,sc);loop='SOG.'+self.fresh('loop');normal=[self.call(loop,'frame')]
        yes=self.flow_then(self.call(body,'frame'),['frame'],normal,continue_=normal,break_=[self.pure('ServiceFlow','SFNormal{}')])
        return self.fn('ServiceFlow',['frame'],self.eval_nodes([n.test],sc,'ServiceFlow',['frame'],lambda v:self.truth(v[0],'ServiceFlow',['frame'],yes,[self.call(otherwise,'frame')])),name=loop)
    def with_stmt(self,n,sc):
        if len(n.items)==1:
            item=n.items[0];ctx=item.context_expr
            if isinstance(ctx,ast.Call) and self.lookup_binding(ctx.func,sc)==('foreign','contextlib','nullcontext'):
                nodes,order=self.bind_call(ctx,['enter_result'],{'enter_result':None},sc=sc)
                body=self.block(n.body,sc)
                def enter(v):
                    if item.optional_vars is None:return [self.call(body,'frame')]
                    return self.flow_then(self.call(self.fn('ServiceFlow',['frame',v[0]],self.assign(item.optional_vars,v[0],sc,['frame',v[0]])),'frame',v[0]),['frame'],[self.call(body,'frame')])
                return self.fn('ServiceFlow',['frame'],self.eval_nodes(nodes,sc,'ServiceFlow',['frame'],enter))
        if len(n.items)!=1 or n.items[0].optional_vars is not None:self.fail(n,'only native lock context without as binding',sc.module)
        body=self.block(n.body,sc)
        def entered(lock):
            flow=self.fresh('flow');rel=self.fresh('release')
            k=self.fn('ServiceFlow',[('bad','Bool',False),rel,(flow,'ServiceFlow',False)],['match bad:','  case True{}:','    '+self.failed('ServiceFlow',rel),'  case False{}:','    '+self.pure('ServiceFlow',flow)])
            return self.check(self.raw('acquire',[lock]),'ServiceFlow',['frame',lock],lambda _:self.do('ServiceFlow',[(flow,'ServiceFlow',self.call(body,'frame')),(rel,'String',self.raw('release',[lock]))],[self.call(k,'Service.is_error('+rel+')',rel,flow)]))
        return self.fn('ServiceFlow',['frame'],self.eval_nodes([n.items[0].context_expr],sc,'ServiceFlow',['frame'],lambda v:entered(v[0])))
    def try_stmt(self,n,sc):
        body=self.block(n.body,sc);otherwise=self.block(n.orelse,sc);final=self.block(n.finalbody,sc) if n.finalbody else None
        def handler(i):
            if i==len(n.handlers):return [self.pure('ServiceFlow','SFError{err}')]
            h=n.handlers[i]
            if h.type is None:kinds=['BaseException']
            else:
                terms=h.type.elts if isinstance(h.type,ast.Tuple) else [h.type];kinds=[]
                for t in terms:
                    if isinstance(t,ast.Name) and t.id in ERRORS|set(sc.module.errors):kinds.append(t.id)
                    elif self.lookup_binding(t,sc)==('foreign','json','JSONDecodeError'):kinds.append('JSONDecodeError')
                    elif self.lookup_binding(t,sc) in (('foreign','queue','Empty'),('foreign','queue','Full'),('foreign','cryptography.exceptions','InvalidSignature')):kinds.append(self.lookup_binding(t,sc)[2])
                    elif self.lookup_binding(t,sc)==('foreign','base64','binascii.Error'):kinds.append('BinasciiError')
                    else:self.fail(t,'except type not lowered',sc.module)
            expanded=list(kinds)
            for name,base in sc.module.errors.items():
                if base in kinds:expanded.append(name)
            if self.value_library:
                value_errors=self.value_library[0].value_library.errors
                for name in value_errors:
                    base=value_errors[name]
                    while base is not None:
                        if base in kinds:
                            if name not in expanded:expanded.append(name)
                            break
                        base=value_errors.get(base)
            hbody=self.block(h.body,sc)
            if h.name:
                yes=self.check(self.raw('catch',['err']),'ServiceFlow',['frame'],lambda v:self.check(self.raw(self.put(sc,h.name),['frame',v]),'ServiceFlow',['frame'],lambda _:[self.call(hbody,'frame')]))
                # The exception alias is not allowed to escape its handler.
                # Caught error objects are ordinary values, never mistaken for a raised error.
                if any(isinstance(t,ast.Name) and isinstance(t.ctx,ast.Load) and t.id==h.name for s in [*n.orelse,*n.finalbody] for t in ast.walk(s)):self.fail(h,'exception alias outside handler',sc.module)
                flow=self.fresh('flow');delname=('del:' if sc.local(h.name) else 'delg:')+(h.name if sc.local(h.name) else sc.module.name+'.'+h.name)
                yes_fn=self.fn('ServiceFlow',['frame','err'],yes)
                yes=self.do('ServiceFlow',[(flow,'ServiceFlow',self.call(yes_fn,'frame','err')),(d:=self.fresh('deleted'),'String',self.raw(delname,['frame']))],[self.pure('ServiceFlow',flow)])
            else:yes=[self.call(hbody,'frame')]
            no=handler(i+1)
            for k in reversed(expanded):
                no=self.check(self.raw('erris:'+k,['err']),'ServiceFlow',['frame','err'],lambda v,no=no:self.truth(v,'ServiceFlow',['frame','err'],yes,no))
            return no
        hfn=self.fn('ServiceFlow',['frame','err'],handler(0));f=self.fresh('flow')
        choose=self.fn('ServiceFlow',[(f,'ServiceFlow',False),'frame'],['match '+f+':','  case SFNormal{}:','    '+self.call(otherwise,'frame'),'  case SFError{err}:','    '+self.call(hfn,'frame','err'),'  case other:','    '+self.pure('ServiceFlow','other')])
        if not final:return self.fn('ServiceFlow',['frame'],self.do('ServiceFlow',[(f,'ServiceFlow',self.call(body,'frame'))],[self.call(choose,f,'frame')]))
        prior=self.fresh('prior');last=self.fresh('last');k=self.fn('ServiceFlow',[(last,'ServiceFlow',False),(prior,'ServiceFlow',False)],['match '+last+':','  case SFNormal{}:','    '+self.pure('ServiceFlow',prior),'  case other:','    '+self.pure('ServiceFlow','other')])
        return self.fn('ServiceFlow',['frame'],self.do('ServiceFlow',[(f,'ServiceFlow',self.call(body,'frame')),(prior,'ServiceFlow',self.call(choose,f,'frame')),(last,'ServiceFlow',self.call(final,'frame'))],[self.call(k,last,prior)]))
    def comprehension(self,n,sc):
        if len(n.generators)!=1 or n.generators[0].is_async:self.fail(n,'comprehension needs one synchronous generator',sc.module)
        g=n.generators[0];mapping={t.id:'__so_'+self.fresh('comp') for t in ast.walk(g.target) if isinstance(t,ast.Name)}
        class Rename(ast.NodeTransformer):
            def visit_Name(self,x):
                if x.id in mapping:x.id=mapping[x.id]
                return x
        def rewrite(x):return Rename().visit(copy.deepcopy(x))
        result='__so_'+self.fresh('result');sc.locals.update([result,*mapping.values()]);isdict=isinstance(n,ast.DictComp);isset=isinstance(n,ast.SetComp)
        if isdict:
            k='__so_'+self.fresh('key');v='__so_'+self.fresh('value');sc.locals.update([k,v]);work=[ast.Assign(targets=[mkname(k,True)],value=rewrite(n.key)),ast.Assign(targets=[mkname(v,True)],value=rewrite(n.value)),ast.Assign(targets=[ast.Subscript(value=mkname(result),slice=mkname(k),ctx=ast.Store())],value=mkname(v))]
        else:work=[ast.Expr(value=ast.Call(func=ast.Attribute(value=mkname(result),attr='add' if isset else 'append',ctx=ast.Load()),args=[rewrite(n.elt)],keywords=[]))]
        for cond in reversed(g.ifs):work=[ast.If(test=rewrite(cond),body=work,orelse=[])]
        init=ast.Assign(targets=[mkname(result,True)],value=ast.Dict(keys=[],values=[]) if isdict else ast.Call(func=mkname('set'),args=[],keywords=[]) if isset else ast.List(elts=[],ctx=ast.Load()))
        loop=ast.For(target=rewrite(g.target),iter=g.iter,body=work,orelse=[])
        body=self.block([init,loop,ast.Return(value=mkname(result))],sc)
        return self.fn('String',['frame'],self.do('String',[(f:=self.fresh('flow'),'ServiceFlow',self.call(body,'frame'))],['Service.finish('+f+')']))
    def compile_function(self,mod,name,fn,cls=None):
        sc=self.scope_for(mod,fn);sc.cls=cls;body=self.block(fn.body,sc);params,_,_,_=self.params(fn);args=[self.fresh('a') for _ in params]
        def init(i):
            if i==len(params):return self.do('String',[(f:=self.fresh('flow'),'ServiceFlow',self.call(body,'frame'))],['Service.finish('+f+')'])
            return self.check(self.raw('put:'+params[i],['frame',args[i]]),'String',['frame',*args],lambda _:init(i+1))
        self.fn('String',['module',*args],self.check(self.raw('frame',['module']),'String',['module',*args],lambda frame:self.do('String',[('frame','String',self.pure('String',frame))],init(0))),name=self.label(mod,name))
    def compile_module(self,mod):
        if mod.name in self.compiled:return
        self.compiled.add(mod.name)
        if mod.value_library is None:
            for name,fn in mod.functions.items():self.compile_function(mod,name,fn)
        for cls,methods in mod.classes.items():
            for name,fn in methods.items():self.compile_function(mod,cls+'.'+name,fn,cls)
        sc=Scope(mod,top=True,init=True)
        stmts=[]
        for parent in mod.parents:
            dep=self.modules[parent];self.compile_module(dep)
            stmts.append(self.fn('ServiceFlow',['frame'],[self.call(self.label(dep,'@init'),'frame')]))
        for kind,node,_ in mod.initializers:
            if kind=='import':
                dep=self.modules[node];self.compile_module(dep)
                # Module init runs at the source import location, once.
                stmts.append(self.fn('ServiceFlow',['frame'],self.do('ServiceFlow',[(f:=self.fresh('init'),'ServiceFlow',self.call(self.label(dep,'@init'),'frame'))],[self.pure('ServiceFlow',f)])))
            else:stmts.append(self.stmt(node,sc))
        def chain(i):
            if i==len(stmts):return [self.pure('ServiceFlow','SFNormal{}')]
            return self.flow_then(self.call(stmts[i],'frame'),['frame'],chain(i+1))
        body=self.fn('ServiceFlow',['frame'],chain(0))
        self.fn('ServiceFlow',['frame'],self.check(self.raw('init:'+mod.name,['frame']),'ServiceFlow',['frame'],lambda flag:self.truth(flag,'ServiceFlow',['frame'],[self.call(body,'frame')],[self.pure('ServiceFlow','SFNormal{}')])),name=self.label(mod,'@init'))
    def compile(self,*,cases=(),probe_source=None,entry=False):
        mod=self.module
        if probe_source is not None:
            # A test module with explicit fixture functions. Its production
            # dependencies are the original declarations in the same module.
            tree=ast.parse(probe_source)
            self.parents.update({c:n for n in ast.walk(tree) for c in ast.iter_child_nodes(n)})
            for n in tree.body:
                if not isinstance(n,ast.FunctionDef) or n.name in mod.bindings:self.fail(n,'invalid probe declaration',mod)
                self.signature(n,mod);mod.functions[n.name]=n;mod.bindings.add(n.name)
        self.compile_module(mod)
        actions=[];sc=Scope(mod,top=True)
        for case in cases:
            name,args=case[:2];kwargs=case[2] if len(case)==3 else {}
            n=ast.Call(func=mkname(name),args=[literal_ast(v) for v in args],keywords=[ast.keyword(arg=k,value=literal_ast(v)) for k,v in kwargs.items()]);actions.append(self.expr(n,sc))
        if entry:
            if 'main' not in mod.functions:self.fail(mod.tree,'entry main not defined',mod)
            actions.append(self.expr(ast.Call(func=mkname('main'),args=[],keywords=[]),sc))
        self.emit_thread_runtime()
        lines=['do IO<Unit>:','  +frame : String <- Service.raw("frame","")','  init : ServiceFlow <- '+self.call(self.label(mod,'@init'),'frame'),'  Service.finish_init(init)']
        for action in actions:
            v=self.fresh('probe');lines.extend(['  +'+v+' : String <- '+self.call(action,'frame'),'  Service.probe('+v+')','  '+self.fresh('collected')+' : String <- Service.raw("collect_quiescent",frame)'])
        lines.append('  IO.pure(Unit,Unit{})')
        self.defs.append('def main() -> IO(Unit):\n'+'\n'.join('  '+s for s in lines))
        extra=''
        if self.integer_runtime:
            from .integers import BIGINT_BEND
            from .production_integer import RUNTIME as INT_RUNTIME
            # Reuse the certified parser and exact signed arithmetic, not a new numeric implementation.
            parse=INT_RUNTIME[INT_RUNTIME.index('def ProdInt.digit('):INT_RUNTIME.index('def ProdInt.environment(')]
            bridge=Path(__file__).with_name('service_integer.bend').read_text(encoding='utf8')
            integer=BIGINT_BEND
            if self.value_library:
                from .service_value_link import library_declarations
                _,value_code=self.value_library
                integer=library_declarations(value_code)
                bridge+='\n'+Path(__file__).with_name('service_value_link.bend').read_text(encoding='utf8')
            extra=integer+'\n'+parse+'\n'+bridge
        return reorder_bend_declarations(RUNTIME+'\n'+extra+'\n'+'\n\n'.join(self.defs)+'\n')


def translate_module(source,filename,*,cases=(),probe_source=None):return Compiler(source,filename).compile(cases=cases,probe_source=probe_source)
