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
import math
import struct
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

# The service ABI is deliberately separate from the differential probe ABI.
# SEH.main returns None; an unexpected return is an error, not stdout data.
SERVICE_ENTRY_RUNTIME = r'''def Service.finish_entry(+value: String) -> IO(Unit):
  do IO<Unit>:
    +normal : String <- Service.raw("isnone",value)
    done : Bool <- Service.flag(normal)
    Service.entry_result(done,value)

def Service.entry_result(done: Bool,value: String) -> IO(Unit):
  match done:
    case True{}:
      IO.pure(Unit,Unit{})
    case False{}:
      do IO<Unit>:
        msg : String <- Service.raw("probe",value)
        IO.die(Unit,1,msg)
'''

# The existing native transport uses Chan.try_recv to yield to the Bend IO
# scheduler. The empty channel is private to this wait; it is never used for
# object storage. The native poll owns the authoritative completion state.
JOIN_RUNTIME = r'''@unsafe def SOJoin.loop(+target: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +result : String <- Service.raw("join_poll",target)
    SOJoin.decide(Service.is_end(result),target,pause,result)

@unsafe def SOJoin.decide(pending: Bool,target: String,+pause: Chan(Unit),result: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOJoin.loop(target,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,result)

def SOJoin.wait(target: String) -> IO(String):
  do IO<String>:
    pause : Chan(Unit) <- Chan.new(Unit,1)
    SOJoin.loop(target,pause)
'''

# Timed StreamWriter queue reads yield to the same scheduler as join.
# Native polling owns the deadline and queue identity; it never blocks the
# scheduler in a pthread condition wait.
QUEUE_POLL_RUNTIME = r'''@unsafe def SOQueue.loop(+q: String,+deadline: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +result : String <- Service.raw("queue_get_poll",q ++ "," ++ deadline)
    SOQueue.decide(Service.is_end(result),q,deadline,pause,result)

@unsafe def SOQueue.decide(pending: Bool,q: String,deadline: String,+pause: Chan(Unit),result: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOQueue.loop(q,deadline,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,result)

@unsafe def SOQueue.wait_ready(bad: Bool,q: String,deadline: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,deadline)
    case False{}:
      do IO<String>:
        pause : Chan(Unit) <- Chan.new(Unit,1)
        SOQueue.loop(q,deadline,pause)

def SOQueue.wait(q: String,timeout: String) -> IO(String):
  do IO<String>:
    +deadline : String <- Service.raw("queue_deadline",timeout)
    SOQueue.wait_ready(Service.is_error(deadline),q,deadline)
'''

WS_RUNTIME = r'''@unsafe def SOWs.poll_loop(+cmd: String,+payload: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +r : String <- Service.raw(cmd,payload)
    SOWs.poll_decide(Service.is_end(r),cmd,payload,pause,r)

@unsafe def SOWs.poll_decide(pending: Bool,cmd: String,payload: String,+pause: Chan(Unit),r: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOWs.poll_loop(cmd,payload,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,r)

def SOWs.poll(cmd: String,payload: String) -> IO(String):
  do IO<String>:
    pause : Chan(Unit) <- Chan.new(Unit,1)
    SOWs.poll_loop(cmd,payload,pause)

def SOWs.send_ready(bad: Bool,operation: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,operation)
    case False{}:
      SOWs.poll("ws_send_poll",operation)

def SOWs.send(ws: String,message: String) -> IO(String):
  do IO<String>:
    +operation : String <- Service.raw("ws_send_begin",ws ++ "," ++ message)
    SOWs.send_ready(Service.is_error(operation),operation)

def SOWs.close_ready(bad: Bool,ws: String,result: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,result)
    case False{}:
      SOWs.poll("ws_close_poll",ws)

def SOWs.close(+ws: String,code: String,reason: String) -> IO(String):
  do IO<String>:
    +result : String <- Service.raw("ws_close_begin",ws ++ "," ++ code ++ "," ++ reason)
    SOWs.close_ready(Service.is_error(result),ws,result)

def SOWs.pump(+conn: String) -> IO(Unit):
  do IO<Unit>:
    result : String <- SOWs.poll("ws_pump_poll",conn)
    stopped : String <- Service.raw("ws_pump_done",conn)
    IO.pure(Unit,Unit{})

def SOWs.pump_start(extended: Bool,+conn: String) -> IO(String):
  match extended:
    case False{}:
      Service.raw("none","")
    case True{}:
      do IO<String>:
        IO.spawn(Unit,SOWs.pump(conn))
        Service.raw("none","")

def SOWs.finish_connection(+conn: String) -> IO(Unit):
  do IO<Unit>:
    code : String <- Service.raw("integer","1000")
    reason : String <- Service.raw("text","")
    result : String <- SOWs.close(conn,code,reason)
    closed : String <- Service.raw("ws_shutdown",conn)
    stopped : String <- SOWs.poll("ws_pump_join",conn)
    retired : String <- Service.raw("ws_task_done",conn)
    IO.pure(Unit,Unit{})

def SOWs.recv_ready(bad: Bool,ws: String,deadline: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,deadline)
    case False{}:
      SOWs.poll("ws_recv_poll",ws ++ "," ++ deadline)

def SOWs.recv(ws: String,timeout: String) -> IO(String):
  do IO<String>:
    +deadline : String <- Service.raw("ws_deadline",timeout)
    SOWs.recv_ready(Service.is_error(deadline),ws,deadline)

def SOWs.iter_result(bad: Bool,+value: String) -> IO(String):
  match bad:
    case False{}:
      IO.pure(String,value)
    case True{}:
      do IO<String>:
        normal : String <- Service.raw("erris:ConnectionClosedOK",value)
        done : Bool <- Service.flag(normal)
        SOWs.iter_end(done,value)

def SOWs.iter_end(done: Bool,value: String) -> IO(String):
  match done:
    case True{}:
      IO.pure(String,"n")
    case False{}:
      IO.pure(String,value)

def SOWs.iter_recv(it: String) -> IO(String):
  do IO<String>:
    nil : String <- Service.raw("none","")
    +value : String <- SOWs.recv(it,nil)
    SOWs.iter_result(Service.is_error(value),value)

def SOWs.iter_next_kind(is_ws: Bool,it: String) -> IO(String):
  match is_ws:
    case True{}:
      SOWs.iter_recv(it)
    case False{}:
      Service.raw("next",it)

def SOWs.iter_next(+it: String) -> IO(String):
  do IO<String>:
    flag : String <- Service.raw("is_ws_connection",it)
    yes : Bool <- Service.flag(flag)
    SOWs.iter_next_kind(yes,it)

@unsafe def SOWs.accept_loop(+server: String) -> IO(String):
  do IO<String>:
    +conn : String <- SOWs.poll("ws_accept_poll",server)
    SOWs.accept_check(Service.is_error(conn),server,conn)

@unsafe def SOWs.accept_check(bad: Bool,server: String,+conn: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,conn)
    case False{}:
      do IO<String>:
        done : String <- Service.raw("isnone",conn)
        stop : Bool <- Service.flag(done)
        SOWs.accept_dispatch(stop,server,conn)

@unsafe def SOWs.accept_dispatch(stop: Bool,server: String,+conn: String) -> IO(String):
  match stop:
    case True{}:
      SOWs.poll("ws_drain_poll",server)
    case False{}:
      do IO<String>:
        active : String <- Service.raw("ws_task_begin",conn)
        IO.spawn(Unit,SOWs.connection_task(conn))
        SOWs.accept_loop(server)

# Only emitted at a compiler-proven entry-point listener boundary. The
# caller frame and server are the entire retained native continuation root set
# when no spawned tasks or native blocking calls remain. The C primitive
# rechecks quiescence while holding the arena mutex.
@unsafe def SOWs.accept_rooted_loop(+server: String,+root: String) -> IO(String):
  do IO<String>:
    +conn : String <- SOWs.poll("ws_accept_rooted_poll",server ++ "," ++ root)
    SOWs.accept_rooted_check(Service.is_error(conn),server,root,conn)

@unsafe def SOWs.accept_rooted_check(bad: Bool,server: String,root: String,+conn: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,conn)
    case False{}:
      do IO<String>:
        done : String <- Service.raw("isnone",conn)
        stop : Bool <- Service.flag(done)
        SOWs.accept_rooted_dispatch(stop,server,root,conn)

@unsafe def SOWs.accept_rooted_dispatch(stop: Bool,server: String,root: String,+conn: String) -> IO(String):
  match stop:
    case True{}:
      SOWs.poll("ws_drain_poll",server)
    case False{}:
      do IO<String>:
        active : String <- Service.raw("ws_task_begin",conn)
        IO.spawn(Unit,SOWs.connection_task(conn))
        SOWs.accept_rooted_loop(server,root)

def SOWs.connection_task(+conn: String) -> IO(Unit):
  do IO<Unit>:
    result : String <- SOWs.connection(conn)
    SOWs.finish_connection(conn)

def SOWs.connection(+conn: String) -> IO(String):
  do IO<String>:
    +request : String <- SOWs.poll("ws_request_poll",conn)
    SOWs.request_ready(Service.is_error(request),conn,request)

def SOWs.request_ready(bad: Bool,+conn: String,request: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,request)
    case False{}:
      do IO<String>:
        +cb : String <- Service.raw("ws_http_handler",conn)
        absent : String <- Service.raw("isnone",cb)
        skip : Bool <- Service.flag(absent)
        SOWs.http_callback(skip,conn,request,cb)

def SOWs.http_callback(skip: Bool,+conn: String,request: String,cb: String) -> IO(String):
  match skip:
    case True{}:
      SOWs.upgrade(conn)
    case False{}:
      do IO<String>:
        +context : String <- Service.raw("ws_context",conn)
        +reply : String <- SOCallback.call2(context,cb,conn,request)
        SOWs.http_result(Service.is_error(reply),conn,reply)

def SOWs.http_result(bad: Bool,conn: String,+reply: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,reply)
    case False{}:
      do IO<String>:
        absent : String <- Service.raw("isnone",reply)
        upgrade : Bool <- Service.flag(absent)
        SOWs.http_dispatch(upgrade,conn,reply)

def SOWs.http_dispatch(upgrade: Bool,conn: String,reply: String) -> IO(String):
  match upgrade:
    case True{}:
      SOWs.upgrade(conn)
    case False{}:
      Service.raw("ws_http_finish",conn ++ "," ++ reply)

def SOWs.upgrade(+conn: String) -> IO(String):
  do IO<String>:
    +status : String <- Service.raw("ws_upgrade",conn)
    SOWs.upgraded(Service.is_error(status),conn,status)

def SOWs.upgraded(bad: Bool,+conn: String,status: String) -> IO(String):
  match bad:
    case True{}:
      IO.pure(String,status)
    case False{}:
      do IO<String>:
        enabled : String <- Service.raw("ws_pump_begin",conn)
        flag : Bool <- Service.flag(enabled)
        started : String <- SOWs.pump_start(flag,conn)
        cb : String <- Service.raw("ws_handler",conn)
        context : String <- Service.raw("ws_context",conn)
        SOCallback.call1(context,cb,conn)
'''

WAIT_RUNTIME = WS_RUNTIME[:WS_RUNTIME.index('def SOWs.send_ready')].replace('SOWs.', 'SOAsync.')

FDB_RUNTIME = r'''@unsafe def SOFdb.wait_loop(+future: String,+pause: Chan(Unit)) -> IO(String):
  do IO<String>:
    +result : String <- Service.raw("fdb_future_poll",future)
    SOFdb.wait_choose(Service.is_end(result),future,pause,result)

@unsafe def SOFdb.wait_choose(pending: Bool,future: String,+pause: Chan(Unit),result: String) -> IO(String):
  match pending:
    case True{}:
      do IO<String>:
        tick : Poll<&1,&1,Maybe<&1,Unit>,Unit> <- Chan.try_recv(Unit,pause,1)
        SOFdb.wait_loop(future,pause)
    case False{}:
      do IO<String>:
        Chan.close(Unit,pause)
        IO.pure(String,result)

def SOFdb.wait(future: String) -> IO(String):
  do IO<String>:
    pause : Chan(Unit) <- Chan.new(Unit,1)
    SOFdb.wait_loop(future,pause)
'''

BUILTINS = {'str','repr','bool','len','isinstance','dict','list','tuple','set','sorted','max','min','int','range','enumerate','print','getattr','setattr','sum','open','id','type'}
ERRORS = {'ValueError','TypeError','RuntimeError','KeyError','IndexError','AttributeError','NameError','UnboundLocalError','OSError','TimeoutError','ConnectionError','FileNotFoundError','FileExistsError','Exception','BaseException','JSONDecodeError','AssertionError','ZeroDivisionError','UnicodeError','UnicodeDecodeError','StopIteration'}
FOREIGN_IMPORTS = {'fdb':{'api_version','open','tuple','tuple.pack','tuple.range','FDBError'},'fdb.tuple':{'pack','range'},'json':{'loads','dumps','JSONDecodeError'},'pathlib':{'Path'},'re':{'fullmatch','findall','compile'},'threading':{'Lock','RLock','Event','Thread','Timer'},'queue':{'Queue','Empty','Full'},'collections':{'deque'},'typing':None,'http':{'HTTPStatus','HTTPStatus.OK','HTTPStatus.SERVICE_UNAVAILABLE'},'argparse':{'ArgumentParser'},'os':{'getenv','environ','path','fsync','replace'},'tempfile':{'NamedTemporaryFile'},'hashlib':{'sha256'},'hmac':{'new'},'base64':{'b64encode','urlsafe_b64encode','b64decode','urlsafe_b64decode','binascii','binascii.Error'},'secrets':{'token_urlsafe'},'time':{'time_ns','monotonic_ns','monotonic','sleep'},'sys':{'stderr','stdout'},'contextlib':{'nullcontext'},'cryptography.exceptions':{'InvalidSignature'},'websockets.exceptions':{'ConnectionClosed'},'websockets.sync.server':{'serve'},'dataclasses':{'dataclass','replace','FrozenInstanceError'},'datetime':{'datetime','datetime.now','datetime.fromisoformat','timezone','timezone.utc','timedelta'},'cryptography.hazmat.primitives':{'hashes','serialization','hashes.SHA256','serialization.Encoding','serialization.Encoding.PEM','serialization.Encoding.DER','serialization.PublicFormat','serialization.PublicFormat.SubjectPublicKeyInfo','serialization.load_pem_public_key'},'cryptography.hazmat.primitives.asymmetric':{'ec','ec.SECP256R1','ec.ECDSA','ec.EllipticCurvePublicKey','ec.generate_private_key'}}
BINOPS = {ast.Add:'add',ast.Sub:'sub',ast.Mult:'mul',ast.Div:'join',ast.FloorDiv:'floordiv',ast.Mod:'mod'}
CMPOPS = {ast.Eq:'eq',ast.NotEq:'ne',ast.Lt:'lt',ast.LtE:'le',ast.Gt:'gt',ast.GtE:'ge',ast.Is:'is',ast.IsNot:'is',ast.In:'in',ast.NotIn:'in'}
METHODS = {'discard':(['value'],{}),'split':(['sep','maxsplit'],{'maxsplit':-1}),'strip':([],{}),'lower':([],{}),'upper':([],{}),'startswith':(['prefix'],{}),'endswith':(['suffix'],{}),'get':(['key','default'],{'default':None}),'items':([],{}),'append':(['value'],{}),'add':(['value'],{}),'with_name':(['name'],{}),'read_text':(['encoding'],{}),'write_text':(['data','encoding'],{}),'mkdir':(['parents','exist_ok'],{'parents':False,'exist_ok':False}),'is_file':([],{}),'replace':(['target'],{}),'read_bytes':([],{}),'unlink':(['missing_ok'],{'missing_ok':False})}


def mkname(name, store=False):return ast.Name(id=name,ctx=ast.Store() if store else ast.Load())
def const(x):return ast.Constant(value=x)
def literal_ast(x):
    if x is None or type(x) in (str,int,bool,float,complex):return const(x)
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
    captures: set[str] = field(default_factory=set)
    local_imports: dict = field(default_factory=dict)
    def local(self,name):return not self.top and name in self.locals|self.captures and name not in self.globals

@dataclass
class SourceModule:
    name: str
    path: str
    tree: ast.Module
    imports: dict = field(default_factory=dict)
    functions: dict = field(default_factory=dict)
    classes: dict = field(default_factory=dict)
    properties: dict = field(default_factory=dict)
    errors: dict = field(default_factory=dict)
    bindings: set = field(default_factory=set)
    initializers: list = field(default_factory=list)
    parents: list = field(default_factory=list)
    value_imports: set = field(default_factory=set)
    literal_defaults: dict = field(default_factory=dict)
    frozen_records: dict = field(default_factory=dict)
    classmethods: dict = field(default_factory=dict)
    callback_fields: dict = field(default_factory=dict)
    value_library: object = None
    source_text_sha256: str = ""

class Compiler:
    def __init__(self, source, filename, *, module_name=None, project_root=None):
        self.filename=filename;self.project_root=Path(project_root).resolve() if project_root else None
        self.defs=[];self.serial=0;self.modules={};self.loading=set();self.compiled=set();self.parents={};self.scope='';self.integer_runtime=False;self.value_library=None;self.thread_targets={};self.thread_runtime=False;self.join_runtime=False;self.queue_poll_runtime=False;self.callbacks={};self.callback_targets={};self.callback_calls=set();self.callback_threads=set();self.ws_runtime=False;self.bound_ws_callbacks=set();self.fdb_runtime=False;self.wait_runtime=False;self.service_entry=False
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
        from .object_normalization import normalize
        try:tree=normalize(copy.deepcopy(tree),path)
        except TranslationError:pass  # unsupported specialization remains on the strict original path
        if any(isinstance(x,ast.AsyncFunctionDef) for x in tree.body):
            from .scopes_async import ScopeAsyncPass
            tree=ScopeAsyncPass(path)._pure_async(tree)
        mod=SourceModule(name,path,tree,source_text_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest());self.modules[name]=mod;self.loading.add(name)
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
        mod=SourceModule(name,path,compiler.tree,functions=dict(compiler.functions),bindings=set(compiler.functions),value_library=compiler,source_text_sha256=hashlib.sha256(source.encode("utf-8")).hexdigest())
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
                            if member in local.functions or member in local.classes:
                                binding=('local_export',local.name,member)
                            elif member in local.errors or (member in local.imports and member not in local.value_imports):
                                self.fail(n,'from-import static re-export requires binding identity',mod)
                            else:
                                # Python imports the current object, not a live alias of
                                # the exporting module's binding. Preserve mutable identity.
                                binding=('value_import',local.name,member)
                                mod.value_imports.add(name)
                        mod.initializers.append(('import',local.name,n))
                        if binding[0]=='value_import':mod.initializers.append(('snapshot',(local.name,member,name),n))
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
                if n.decorator_list:
                    self.prepare_frozen_record(mod,n,future)
                if n.decorator_list or n.keywords:self.fail(n,'decorated class/metaclass needs runtime class construction',mod)
                if len(n.bases)==1 and isinstance(n.bases[0],ast.Name) and n.bases[0].id in ERRORS|set(mod.errors) and all(isinstance(x,ast.Pass) or isinstance(x,ast.Expr) and isinstance(x.value,ast.Constant) and type(x.value.value) is str for x in n.body):mod.errors[n.name]=n.bases[0].id;continue
                if n.bases:self.fail(n,'class inheritance not lowered',mod)
                methods={};properties={}
                for m in n.body:
                    if isinstance(m,ast.FunctionDef):
                        if m.name in methods or m.name in properties or m.name in mod.classmethods.get(n.name,{}) or m.name.startswith('__') and m.name!='__init__':self.fail(m,'dynamic method protocol not lowered',mod)
                        if len(m.decorator_list)==1 and isinstance(m.decorator_list[0],ast.Name) and m.decorator_list[0].id=='classmethod':
                            self.prepare_classmethod(mod,n,m)
                            continue
                        getter=len(m.decorator_list)==1 and isinstance(m.decorator_list[0],ast.Name) and m.decorator_list[0].id=='property'
                        if getter:
                            if m.name=='__init__' or len(m.args.args)!=1 or m.args.posonlyargs or m.args.kwonlyargs or m.args.defaults or m.args.vararg or m.args.kwarg:self.fail(m,'property requires a simple instance getter',mod)
                            if any(isinstance(x,ast.Name) and x.id=='property' and isinstance(x.ctx,(ast.Store,ast.Del)) or isinstance(x,ast.arg) and x.arg=='property' or isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name=='property' or isinstance(x,ast.alias) and (x.asname or x.name.split('.')[0])=='property' for x in ast.walk(mod.tree)):self.fail(m,'shadowed property constructor',mod)
                            m.decorator_list=[]
                        self.signature(m,mod)
                        if m.name=='__init__' and any(isinstance(t,ast.Return) and t.value is not None and not (isinstance(t.value,ast.Constant) and t.value.value is None) for t in ast.walk(m)):self.fail(m,'constructor must return None',mod)
                        if m.args.vararg or not m.args.args or m.args.args[0].arg!='self':self.fail(m,'instance method needs self',mod)
                        (properties if getter else methods)[m.name]=m
                    elif isinstance(m,ast.AnnAssign) and isinstance(m.target,ast.Name) and m.value is None and (future or isinstance(m.annotation,ast.Name) and m.annotation.id in ('int','str','bool','list','dict','tuple','set')):continue
                    elif isinstance(m,ast.Pass) or isinstance(m,ast.Expr) and isinstance(m.value,ast.Constant) and type(m.value.value) is str:continue
                    else:self.fail(m,'executable class body not lowered',mod)
                mod.classes[n.name]=methods;mod.properties[n.name]=properties
                # A source-declared Callable field is a callable-valued slot,
                # not a foreign transport method. Do not guess from its name.
                ctor=methods.get('__init__')
                if ctor:
                    def callable_annotation(a):
                        annotation=a.annotation
                        if isinstance(annotation,ast.Subscript):annotation=annotation.value
                        return self.lookup_binding(annotation,Scope(mod,top=True))==('foreign','typing','Callable')
                    params={a.arg for a in [*ctor.args.posonlyargs,*ctor.args.args,*ctor.args.kwonlyargs] if callable_annotation(a)}
                    fields=set()
                    for st in ctor.body:
                        if isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],ast.Attribute) and isinstance(st.targets[0].value,ast.Name) and st.targets[0].value.id=='self' and isinstance(st.value,ast.Name) and st.value.id in params:
                            fields.add(st.targets[0].attr)
                    mod.callback_fields[n.name]=fields
                continue
            if isinstance(n,(ast.Assign,ast.AnnAssign)):
                targets=n.targets if isinstance(n,ast.Assign) else [n.target]
                if len(targets)!=1 or not isinstance(targets[0],ast.Name) or n.value is None:self.fail(n,'module initialization needs single binding',mod)
                self.bind(mod,targets[0].id,None,n)
                # Share the existing bounded literal evaluator. Defaults capture
                # declaration-time values; do not substitute later global reads.
                from .project import literal
                folded=literal(n.value)
                if folded is not None:
                    n.value=ast.copy_location(folded,n.value)
                    mod.literal_defaults[targets[0].id]=n.value
                mod.initializers.append(('stmt',n,None));continue
            from .project import main_guard
            if n is mod.tree.body[-1] and '__name__' not in mod.bindings and main_guard(n):
                # The entry probe invokes main once; imported modules do not.
                continue
            self.fail(n,'executable module statement not lowered: '+type(n).__name__,mod)
        # Static bindings are not first-class Python functions/classes. Rebinding
        # them, shadowing builtins in admitted code, or inspecting them is rejected.
    def prepare_frozen_record(self,mod,cls,future):
        # A record with plain, init=True instance fields only. The native
        # constructor and replace use the same schema. No user initializer,
        # descriptor, inheritance, InitVar, or post-init is silently dropped.
        dec=cls.decorator_list[0]
        if (len(cls.decorator_list)!=1 or cls.bases or cls.keywords or
            not isinstance(dec,ast.Call) or self.lookup_binding(dec.func,Scope(mod,top=True))!=('foreign','dataclasses','dataclass') or dec.args or
            len(dec.keywords)!=1 or dec.keywords[0].arg!='frozen' or not isinstance(dec.keywords[0].value,ast.Constant) or dec.keywords[0].value.value is not True):
            self.fail(cls,'only plain frozen dataclass records reviewed',mod)
        if not future:self.fail(cls,'frozen record requires postponed annotations',mod)
        fields=[];defaults={};seen_default=False
        for st in cls.body:
            if isinstance(st,ast.AnnAssign) and isinstance(st.target,ast.Name):
                name=st.target.id
                if name.startswith('__') or name in fields or any(isinstance(x,ast.Name) and x.id in ('ClassVar','InitVar','KW_ONLY') or isinstance(x,ast.Attribute) and x.attr in ('ClassVar','InitVar','KW_ONLY') for x in ast.walk(st.annotation)):
                    self.fail(st,'unsupported dataclass field declaration',mod)
                fields.append(name)
                if st.value is None:
                    if seen_default:self.fail(st,'required dataclass field follows default',mod)
                else:
                    seen_default=True
                    # Capture declaration-time values, not later lookup in the
                    # caller namespace. Restrict mutable/default-factory forms.
                    def allowed(x):
                        if isinstance(x,ast.Constant):return True
                        if isinstance(x,ast.Name):return x.id in mod.bindings
                        if isinstance(x,ast.Tuple):return all(allowed(y) for y in x.elts)
                        if isinstance(x,ast.Call):return self.lookup_binding(x.func,Scope(mod,top=True))==('foreign','pathlib','Path') and len(x.args)==1 and not x.keywords and allowed(x.args[0])
                        from .project import literal
                        return literal(x,mod.literal_defaults) is not None
                    if not allowed(st.value):self.fail(st,'unsupported frozen record default expression',mod)
                    from .project import literal
                    folded=literal(st.value,mod.literal_defaults)
                    value=folded if folded is not None else st.value
                    key='__so_record_default_'+cls.name+'_'+name
                    # Internal global values cannot collide with source names.
                    mod.initializers.append(('record_default',(key,value),None))
                    placeholder=const(None);placeholder._so_default_key=mod.name+'.'+key
                    defaults[name]=placeholder;st.value=None
            elif isinstance(st,ast.FunctionDef):
                if st.name.startswith('__'):self.fail(st,'dataclass custom protocol not lowered',mod)
            elif not (isinstance(st,ast.Pass) or isinstance(st,ast.Expr) and isinstance(st.value,ast.Constant) and type(st.value.value) is str):self.fail(st,'unsupported frozen record class body',mod)
        if len(fields)!=len(set(fields)):self.fail(cls,'duplicate dataclass field',mod)
        if any(isinstance(st,ast.FunctionDef) and st.name in fields for st in cls.body):self.fail(cls,'field and method overlap',mod)
        mod.frozen_records[cls.name]=(fields,defaults)
        cls.decorator_list=[]

    def prepare_classmethod(self,mod,cls,method):
        # This is static class dispatch, not first-class class objects. Only a
        # direct cls(...) construction is admitted; descriptor escape is refused.
        if cls.name not in mod.frozen_records or method.name in mod.classmethods.get(cls.name,{}) or not method.args.args or method.args.posonlyargs or method.args.vararg or method.args.kwarg:
            self.fail(method,'classmethod outside closed frozen record domain',mod)
        if any(isinstance(x,ast.Name) and x.id=='classmethod' and isinstance(x.ctx,(ast.Store,ast.Del)) or isinstance(x,ast.arg) and x.arg=='classmethod' or isinstance(x,(ast.FunctionDef,ast.ClassDef)) and x.name=='classmethod' or isinstance(x,ast.alias) and (x.asname or x.name.split('.')[0])=='classmethod' for x in ast.walk(mod.tree)):
            self.fail(method,'shadowed classmethod',mod)
        receiver=method.args.args[0].arg
        if len(method.args.defaults)>=len(method.args.args):self.fail(method,'classmethod receiver default',mod)
        for n in ast.walk(method):
            if isinstance(n,ast.Name) and n.id==receiver:
                parent=self.parents.get(n)
                if not isinstance(n.ctx,ast.Load) or not isinstance(parent,ast.Call) or parent.func is not n:self.fail(n,'class object escapes static classmethod',mod)
                n.id=cls.name
            elif isinstance(n,ast.arg) and n is not method.args.args[0] and n.arg==receiver:self.fail(n,'classmethod receiver rebound',mod)
        method.args.args.pop(0);method.decorator_list=[];self.signature(method,mod)
        mod.classmethods.setdefault(cls.name,{})[method.name]=method

    def signature(self,n,mod):
        if n.decorator_list or n.args.kwarg:self.fail(n,'decorators or variadic signature not lowered',mod)
        if n.args.vararg and (n.args.posonlyargs or n.args.args or n.args.kwonlyargs or n.args.defaults):self.fail(n,'mixed variadic signature not lowered',mod)
        from .project import literal
        def default(d):
            if d is None:return None
            folded=literal(d,mod.literal_defaults)
            if folded is None or (type(folded.value) is int and len(str(abs(folded.value)))>128):self.fail(d,'default must be immutable scalar literal',mod)
            return ast.copy_location(folded,d)
        n.args.defaults=[default(d) for d in n.args.defaults]
        n.args.kw_defaults=[default(d) for d in n.args.kw_defaults]
    @staticmethod
    def own_nodes(fn):
        """Walk one lexical body, never another function's body."""
        stack=list(reversed(fn.body))
        while stack:
            n=stack.pop();yield n
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda)):continue
            stack.extend(reversed(list(ast.iter_child_nodes(n))))

    def scope_for(self,mod,fn):
        locals_={a.arg for a in [*fn.args.posonlyargs,*fn.args.args,*fn.args.kwonlyargs]};globals_=set();local_imports={}
        if fn.args.vararg:locals_.add(fn.args.vararg.arg)
        for n in self.own_nodes(fn):
            if isinstance(n,ast.FunctionDef):
                locals_.add(n.name)
                continue
            if isinstance(n,ast.ImportFrom) and n.module=='websockets.sync.server' and not n.level and len(n.names)==1 and n.names[0].name=='serve':
                alias=n.names[0].asname or 'serve';parent=self.parents.get(n)
                block=next((v for _,v in ast.iter_fields(parent) if isinstance(v,list) and n in v),[]) if parent else []
                after={x for st in block[block.index(n)+1:] for x in ast.walk(st)} if n in block else set()
                if alias in locals_ or alias in local_imports or any(isinstance(x,ast.Name) and x.id==alias and (x not in after or not isinstance(x.ctx,ast.Load)) for x in ast.walk(fn)):
                    self.fail(n,'WebSocket import must dominate all uses with no rebinding',mod)
                local_imports[alias]=('foreign','websockets.sync.server','serve');continue
            if isinstance(n,(ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda,ast.Import,ast.ImportFrom,ast.Nonlocal,ast.Yield,ast.YieldFrom,ast.Await)):
                self.fail(n,'dynamic lexical/import/suspension semantics unavailable',mod)
            if isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)):
                ancestor=self.parents.get(n)
                while ancestor is not None and ancestor is not fn and not isinstance(ancestor,ast.comprehension):ancestor=self.parents.get(ancestor)
                if not isinstance(ancestor,ast.comprehension):locals_.add(n.id)
            if isinstance(n,ast.ExceptHandler) and n.name:locals_.add(n.name)
            if isinstance(n,ast.Global):globals_.update(n.names)
        if any(k.startswith('__so_') for k in locals_):self.fail(fn,'reserved generated binding',mod)
        if globals_ & (set(mod.functions)|set(mod.classes)|set(mod.errors)|(set(mod.imports)-mod.value_imports)):self.fail(fn,'dynamic callable/import rebinding',mod)
        if (locals_-globals_)&(set(mod.functions)|set(mod.classes)|set(mod.errors)|(set(mod.imports)-mod.value_imports)|BUILTINS|ERRORS):self.fail(fn,'shadowed static binding',mod)
        if set(local_imports)&(locals_|globals_|set(mod.bindings)):self.fail(fn,'shadowed WebSocket import',mod)
        return Scope(mod,locals_,globals_,local_imports=local_imports)
    def lookup_binding(self,n,sc):
        if isinstance(n,ast.Name) and n.id in sc.local_imports:return sc.local_imports[n.id]
        if isinstance(n,ast.Name) and not sc.local(n.id):
            if n.id in sc.module.imports and n.id not in sc.module.value_imports:return sc.module.imports[n.id]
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
            if ref and ref[0] in ('class','local_export') and n.attr in self.modules[ref[1]].classmethods.get(ref[2],{}):return ('classmethod',ref[1],ref[2],n.attr)
        return None
    def get(self,sc,name):
        if name in sc.captures and name not in sc.locals:return 'getcapture:'+name
        return ('get:' if sc.local(name) else 'getg:')+(name if sc.local(name) else sc.module.name+'.'+name)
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
    def property_candidates(self,name):
        return [(m,c) for m in self.modules.values() for c,props in m.properties.items() if name in props]
    def read_attribute(self,name,value,cap):
        candidates=self.property_candidates(name)
        def branch(i):
            if i==len(candidates):return [self.raw('attr:'+name,[value])]
            mod,cls=candidates[i]
            yes=self.check(self.raw('module',['frame']),'String',cap,lambda root:[self.call(self.label(mod,cls+'.@property:'+name),root,value)])
            return self.check(self.raw('isclass:'+mod.name+'.'+cls,[value]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
        return branch(0)
    def expr(self,n,sc):
        self.current=sc.module
        def E(body):return self.fn('String',['frame'],body)
        def op(name,nodes):return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda vals:[self.raw(name,vals)]))
        if isinstance(n,ast.Constant):
            if hasattr(n,'_so_default_key'):return E([self.raw('getg:'+n._so_default_key,['frame'])])
            x=n.value
            if x is None:return E([self.raw('none')])
            if type(x) is bool:return E([self.raw('true' if x else 'false')])
            if type(x) is int:
                if len(str(abs(x)))>128:self.fail(n,'integer literal exceeds reviewed 128-digit object domain',sc.module)
                return E([self.rawtext('integer',str(x))])
            if type(x) in (float,complex):
                values=(x,) if type(x) is float else (x.real,x.imag)
                if not all(math.isfinite(v) for v in values):self.fail(n,'nonfinite numeric literal outside reviewed domain',sc.module)
                return E([self.rawtext('float_bits' if type(x) is float else 'complex_bits',''.join(struct.pack('>d',v).hex() for v in values))])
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
            if n.attr=='__name__' and isinstance(n.value,ast.Call) and self.lookup_binding(n.value.func,sc)==('builtin','type') and len(n.value.args)==1 and not n.value.keywords:
                return op('type_name',n.value.args)
            ref=self.lookup_binding(n,sc)
            if ref and ref[0]=='local_export' and ref[2] not in self.modules[ref[1]].functions and ref[2] not in self.modules[ref[1]].classes:return E([self.raw('getg:'+ref[1]+'.'+ref[2],['frame'])])
            if ref==('foreign','http','HTTPStatus.OK'):return E([self.rawtext('integer','200')])
            if ref==('foreign','http','HTTPStatus.SERVICE_UNAVAILABLE'):return E([self.rawtext('integer','503')])
            if ref==('foreign','datetime','timezone.utc'):return E([self.raw('datetime_utc')])
            if ref and ref[0]=='classmethod':self.fail(n,'classmethod object escapes static call',sc.module)
            return E(self.eval_nodes([n.value],sc,'String',['frame'],lambda v:self.read_attribute(n.attr,v[0],['frame',*v])))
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
        if isinstance(n,ast.FormattedValue) and n.conversion==-1 and isinstance(n.format_spec,ast.JoinedStr) and len(n.format_spec.values)==1 and isinstance(n.format_spec.values[0],ast.Constant) and n.format_spec.values[0].value=='016x':
            return op('format_hex16',[n.value])
        if isinstance(n,ast.JoinedStr):
            parts=[]
            for v in n.values:
                if isinstance(v,ast.Constant):parts.append(v)
                elif isinstance(v,ast.FormattedValue) and v.format_spec is None and v.conversion in (-1,115,114):parts.append(ast.Call(func=mkname('repr' if v.conversion==114 else 'str'),args=[v.value],keywords=[]))
                elif isinstance(v,ast.FormattedValue) and v.format_spec is not None:parts.append(v)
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
        if a.vararg:return [a.vararg.arg],{},[],[]
        defaults=dict(zip(pos[len(pos)-len(a.defaults):],a.defaults));defaults.update({k:v for k,v in zip(kw,a.kw_defaults) if v is not None})
        return pos[skip:]+kw,defaults,[x.arg for x in a.posonlyargs][skip:],kw
    def user_call(self,node,sc,mod,name,fn,*,receiver=None):
        params,defaults,pos,kw=self.params(fn,1 if receiver is not None else 0)
        if fn.args.vararg:
            if receiver is not None or node.keywords or any(isinstance(a,ast.Starred) for a in node.args):self.fail(node,'variadic call requires explicit positional arguments',sc.module)
            nodes,order=[ast.Tuple(elts=node.args,ctx=ast.Load())],[0]
        else:nodes,order=self.bind_call(node,params,defaults,posonly=pos,kwonly=kw,sc=sc)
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
            if mod.functions[name].args.vararg:self.fail(n,'variadic thread target not lowered',sc.module)
        elif isinstance(target,ast.Attribute) and isinstance(target.value,ast.Name) and target.value.id=='self' and getattr(sc,'cls',None) and target.attr in sc.module.classes[sc.cls]:
            mod=sc.module;name=sc.cls+'.'+target.attr;fn=mod.classes[sc.cls][target.attr];receiver=target.value
        elif isinstance(target,ast.Name) and sc.local(target.id):
            args=opts.get('args',ast.Tuple(elts=[],ctx=ast.Load()))
            if not isinstance(args,ast.Tuple) or any(isinstance(x,ast.Starred) for x in args.elts):self.fail(n,'callback thread args must be explicit tuple',sc.module)
            count=len(args.elts);label='SOCallback.thread'+str(count);self.callback_threads.add(count);self.callback_calls.add(count);self.thread_targets[label]=count+1;self.thread_runtime=True
            values=[];target_i=None;arg_indices=[];name_i=None
            for k in n.keywords:
                if k.arg=='target':target_i=len(values);values.append(target)
                elif k.arg=='args':arg_indices=list(range(len(values),len(values)+count));values.extend(args.elts)
                elif k.arg=='name':name_i=len(values);values.append(k.value)
            def make_dynamic(vs):
                create=lambda:self.check(self.raw('module',['frame']),'String',['frame',*vs],lambda module:[self.raw('thread:'+label,[module,vs[target_i],*[vs[i] for i in arg_indices]])])
                return create() if name_i is None else self.check(self.raw('thread_name',[vs[name_i]]),'String',['frame',*vs],lambda _:create())
            return self.fn('String',['frame'],self.eval_nodes(values,sc,'String',['frame'],make_dynamic))
        else:self.fail(n,'thread target must be static source function, self method or lexical callback',sc.module)
        args=opts.get('args',ast.Tuple(elts=[],ctx=ast.Load()))
        if not isinstance(args,ast.Tuple) or any(isinstance(x,ast.Starred) for x in args.elts):self.fail(n,'thread args must be explicit tuple',sc.module)
        params,defaults,po,kw=self.params(fn,1 if receiver is not None else 0)
        call=ast.Call(func=target,args=args.elts,keywords=[])
        nodes,order=self.bind_call(call,params,defaults,posonly=po,kwonly=kw,sc=sc)
        # Evaluate target receiver, supplied tuple and name in Python keyword
        # order; defaults are immutable values. No name/daemon inspection API.
        values=[];indices={};receiver_i=None;name_i=None
        for k in n.keywords:
            if k.arg=='target' and receiver is not None:receiver_i=len(values);values.append(receiver)
            elif k.arg=='args':
                for i,node in enumerate(nodes[:len(args.elts)]):indices[i]=len(values);values.append(node)
            elif k.arg=='name':name_i=len(values);values.append(k.value)
        for i,node in enumerate(nodes):
            if i not in indices:indices[i]=len(values);values.append(node)
        label=self.label(mod,name);self.thread_targets[label]=len(params)+(receiver is not None);self.thread_runtime=True
        def make(vs):
            bound=([vs[receiver_i]] if receiver_i is not None else [])+[vs[indices[i]] for i in order]
            create=lambda:self.check(self.raw('module',['frame']),'String',['frame',*vs],lambda module:[self.raw('thread:'+label,[module,*bound])])
            return create() if name_i is None else self.check(self.raw('thread_name',[vs[name_i]]),'String',['frame',*vs],lambda _:create())
        return self.fn('String',['frame'],self.eval_nodes(values,sc,'String',['frame'],make))
    def callback_call(self,n,sc,target):
        if n.keywords or any(isinstance(a,ast.Starred) for a in n.args):self.fail(n,'callback requires explicit positional arguments',sc.module)
        count=len(n.args);self.callback_calls.add(count)
        return self.fn('String',['frame'],self.eval_nodes([target,*n.args],sc,'String',['frame'],lambda vs:self.check(self.raw('module',['frame']),'String',vs,lambda context:[self.call('SOCallback.call'+str(count),context,*vs)])))

    def emit_callback_runtime(self):
        # Callback descriptors retain the lexical frame in the same native
        # graph as every other object. All application execution remains Bend.
        for count in sorted(self.callback_calls):
            args=['module','cb']+['arg'+str(i) for i in range(count)]
            labels=[label for label,n in self.callback_targets.items() if n==count]
            def dispatch(i):
                if i==len(labels):return self.check(self.rawtext('text','callback target or argument count not supported'),'String',[],lambda msg:[self.raw('error:TypeError',[msg])])
                label=labels[i]
                yes=self.check(self.raw('callback_frame',['cb']),'String',args,lambda parent:[self.call(label,'module',parent,*args[2:])])
                return self.check(self.raw('callback_is:'+label,['cb']),'String',args,lambda flag:self.truth(flag,'String',args,yes,dispatch(i+1)))
            self.fn('String',args,dispatch(0),name='SOCallback.call'+str(count))
        for count in sorted(self.callback_threads):
            args=['cb']+['arg'+str(i) for i in range(count)]
            self.fn('String',['module',*args],[self.call('SOCallback.call'+str(count),'module',*args)],name='SOCallback.thread'+str(count))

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
        self.fn('Unit',['thread'],dispatch(0,list(self.thread_targets.items())),name='SOThread.invoke')
        self.wait_runtime=True
        self.defs.append('''def SOThread.run(+thread: String) -> IO(Unit):
  do IO<Unit>:
    +ready : String <- SOAsync.poll("timer_poll",thread)
    flag : Bool <- Service.flag(ready)
    SOThread.run_ready(flag,thread)

def SOThread.run_ready(ready: Bool,thread: String) -> IO(Unit):
  match ready:
    case True{}:
      SOThread.invoke(thread)
    case False{}:
      do IO<Unit>:
        nil : String <- Service.raw("none","")
        done : String <- Service.raw("thread_done",thread ++ "," ++ nil)
        IO.pure(Unit,Unit{})''')
        self.fn('String',['thread'],self.check(self.raw('thread_begin',['thread']),'String',['thread'],lambda _ : ['do IO<String>:','  IO.spawn(Unit,SOThread.run(thread))','  Service.raw("none","")']),name='SOThread.start')

    def websocket_callback(self,node,sc,count):
        if isinstance(node,ast.Constant) and node.value is None and count==2:return self.expr(node,sc)
        if isinstance(node,ast.Name) and sc.local(node.id):return self.expr(node,sc)
        cls=getattr(sc,'cls',None)
        if cls and isinstance(node,ast.Attribute) and isinstance(node.value,ast.Name) and node.value.id=='self' and node.attr in sc.module.classes[cls]:
            fn=sc.module.classes[cls][node.attr];params,defaults,po,kw=self.params(fn,1)
            if len(params)!=count or defaults or kw or fn.args.vararg:self.fail(node,'WebSocket callback signature not reviewed',sc.module)
            label=self.label(sc.module,cls+'.@ws_callback:'+node.attr)
            if label not in self.bound_ws_callbacks:
                self.bound_ws_callbacks.add(label);self.callback_targets[label]=count
                args=['arg'+str(i) for i in range(count)]
                self.fn('String',['module','parent',*args],self.check(self.raw('get:self',['parent']),'String',['module',*args],lambda obj:[self.call(self.label(sc.module,cls+'.'+node.attr),'module',obj,*args)]),name=label)
            return self.fn('String',['frame'],[self.raw('callback:'+label,['frame'])])
        self.fail(node,'WebSocket callback must be a closed lexical callback or self method',sc.module)
    def websocket_ctor(self,n,sc):
        parent=self.parents.get(n)
        if not isinstance(parent,ast.withitem) or parent.context_expr is not n:self.fail(n,'WebSocket listener requires an explicit context manager',sc.module)
        # Scoped binding intentionally refuses production options until the
        # native implementation can preserve them (not merely parse them).
        params=['handler','host','port','process_request','compression','max_size','max_queue','open_timeout','ping_interval','close_timeout']
        defaults={'process_request':None,'compression':'deflate','max_size':1048576,'max_queue':16,'open_timeout':10,'ping_interval':20,'close_timeout':10}
        nodes,order=self.bind_call(n,params,defaults,kwonly=params[3:],sc=sc)
        for key,value in [('compression',None)]:
            x=nodes[order[params.index(key)]]
            if not isinstance(x,ast.Constant) or x.value!=value:self.fail(x,'native loopback WebSocket transport requires '+key+'='+repr(value),sc.module)
        self.ws_runtime=True;self.callback_calls.update((1,2))
        handler_i=order[0];http_i=order[3]
        exprs=[self.websocket_callback(x,sc,1) if i==handler_i else self.websocket_callback(x,sc,2) if i==http_i else self.expr(x,sc) for i,x in enumerate(nodes)]
        return self.fn('String',['frame'],self.evals([self.call(x,'frame') for x in exprs],'String',['frame'],lambda v:[self.raw('ws_listen_extended',[v[order[i]] for i in (1,2,5,0,3,6,7,8,9)])]))
    def has_websocket_domain(self):
        return self.ws_runtime or any(b[:2]==('foreign','websockets.sync.server') for m in self.modules.values() for b in m.imports.values()) or any(isinstance(x,ast.ImportFrom) and x.module=='websockets.sync.server' for m in self.modules.values() for x in ast.walk(m.tree))

    def entry_listener_gc_safe(self,n,sc):
        """Prove a narrowly scoped idle root boundary, not general live GC.

        No user call may enter main, and the serve_forever expression must be
        the sole statement in its with body, at entry function scope (possibly
        nested in if branches). No expression operand, loop iterator, enclosing
        context manager, or exception flow can be suspended across the call.
        The source frame owns its locals and global frame; the explicit server
        root owns the callbacks and their captured lexical frames.
        """
        if not self.service_entry or sc.module is not self.module or n.args or n.keywords:
            return False
        expr=self.parents.get(n);with_=self.parents.get(expr)
        if not isinstance(expr,ast.Expr) or not isinstance(with_,ast.With) or with_.body!=[expr] or len(with_.items)!=1:
            return False
        item=with_.items[0];ctx=item.context_expr
        if not isinstance(item.optional_vars,ast.Name) or not isinstance(n.func.value,ast.Name) or n.func.value.id!=item.optional_vars.id:
            return False
        if not isinstance(ctx,ast.Call) or self.lookup_binding(ctx.func,sc)!=('foreign','websockets.sync.server','serve'):
            return False
        parent=self.parents.get(with_)
        while isinstance(parent,ast.If):parent=self.parents.get(parent)
        if parent is not self.module.functions.get('main'):
            return False
        # Reject recursion, aliases, or explicit source calls into the entry.
        # The module-level __main__ guard is removed from emitted control flow.
        for mod in self.modules.values():
            for node in ast.walk(mod.tree):
                if isinstance(node,ast.Name) and node.id=='main' and isinstance(node.ctx,ast.Load):
                    if mod is not self.module:return False
                    from .project import main_guard
                    guard=mod.tree.body[-1]
                    if not main_guard(guard) or node not in set(ast.walk(guard)):return False
        return True

    def transport_method(self,n,sc,name):
        # Evaluate receiver and explicit arguments exactly once, in source
        # order. Resolve overloaded names against runtime receiver identity.
        # Defaults are evaluated only for the selected branch.
        if any(isinstance(a,ast.Starred) for a in n.args) or any(k.arg is None for k in n.keywords):self.fail(n,'transport method expansion not reviewed',sc.module)
        explicit=[*n.args,*(k.value for k in n.keywords)]
        native={'send':(['message'],{}),'close':(['code','reason'],{'code':1000,'reason':''}),'respond':(['status','text'],{}),'getsockname':([],{}),'shutdown':([],{}),'serve_forever':([],{}),'recv':(['timeout'],{'timeout':None}),'start':([],{})}
        candidates=[(m,c,methods[name]) for m in self.modules.values() for c,methods in m.classes.items() if name in methods]
        self.ws_runtime=True;self.callback_calls.update((1,2))
        if name=='start':self.thread_runtime=True
        def bad(kind,msg,cap):return self.check(self.rawtext('text',msg),'String',cap,lambda r:[self.raw('error:'+kind,[r])])
        def dispatch(v):
            cap=['frame',*v];receiver=v[0];provided=v[1:]
            def bound(params,defaults,pos,kw,call):
                try:nodes,order=self.bind_call(n,params,defaults,posonly=pos,kwonly=kw,sc=sc)
                except TranslationError:return bad('TypeError','invalid '+name+' arguments',cap)
                return self.eval_nodes(nodes[len(explicit):],sc,'String',cap,lambda extra:call([(*provided,*extra)[i] for i in order]))
            def native_call(args):
                if name=='start':return [self.call('SOThread.start',receiver)]
                if name=='recv':return [self.call('SOWs.recv',receiver,*args)]
                if name=='send':return [self.call('SOWs.send',receiver,*args)]
                if name=='close':return [self.call('SOWs.close',receiver,*args)]
                if name=='serve_forever':
                    if self.entry_listener_gc_safe(n,sc):return [self.call('SOWs.accept_rooted_loop',receiver,'frame')]
                    return [self.call('SOWs.accept_loop',receiver)]
                cmd={'send':'ws_send','close':'ws_close','respond':'ws_http_respond','getsockname':'ws_sockname','shutdown':'ws_shutdown'}[name]
                return [self.raw(cmd,[receiver,*args])]
            def branch(i):
                if i==len(candidates):
                    fail=bad('AttributeError','unknown instance method '+name,cap)
                    if name=='close':
                        filecall=bound([],{},[],[],lambda _:[self.raw('file_close',[receiver])])
                        return self.check(self.raw('is_file_handle',[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,filecall,fail))
                    return fail
                m,c,f=candidates[i]
                if f.args.vararg:yes=bad('TypeError','variadic method not reviewed',cap)
                else:
                    p,d,po,k=self.params(f,1)
                    yes=bound(p,d,po,k,lambda args:self.check(self.raw('module',['frame']),'String',list(dict.fromkeys(cap+args)),lambda root:[self.call(self.label(m,c+'.'+name),root,receiver,*args)]))
                return self.check(self.raw('isclass:'+m.name+'.'+c,[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(i+1)))
            p,d=native[name];yes=bound(p,d,[],[],native_call)
            kind='is_thread' if name=='start' else 'is_ws_server' if name in ('getsockname','shutdown','serve_forever') else 'is_ws_connection'
            return self.check(self.raw(kind,[receiver]),'String',cap,lambda flag:self.truth(flag,'String',cap,yes,branch(0)))
        return self.fn('String',['frame'],self.eval_nodes([n.func.value,*explicit],sc,'String',['frame'],dispatch))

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
            # Explicit byte-object Base64/ASCII chains must use the binary
            # adapter so arbitrary payloads and exception classes survive.
            if opcode not in (6,7,8,9):return primitive('scalar:'+str(opcode),args)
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
        if ref==('foreign','base64','b64encode') and len(n.args)==1 and not n.keywords:return primitive('b64encode',n.args)
        if ref==('foreign','base64','b64decode') and len(n.args)==1 and len(n.keywords)==1 and n.keywords[0].arg=='validate' and isinstance(n.keywords[0].value,ast.Constant) and n.keywords[0].value.value is True:return primitive('b64decode_strict',n.args)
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
        if ref and ref[0]=='classmethod':
            mod=self.modules[ref[1]];cls,name=ref[2:]
            if sc.init:self.fail(n,'initializer classmethod call needs declaration-order runtime',sc.module)
            return self.user_call(n,sc,mod,cls+'.@classmethod:'+name,mod.classmethods[cls][name])
        if ref and ref[0]=='class':
            mod=self.modules[ref[1]];name=ref[2];methods=mod.classes[name];ctor=methods.get('__init__')
            if name in mod.frozen_records:
                fields,defaults=mod.frozen_records[name]
                if sc.init and (mod is not sc.module or not isinstance(self.parents.get(n), (ast.Assign,ast.AnnAssign)) or getattr(n,'lineno',0)<=getattr(next(x for x in mod.tree.body if isinstance(x,ast.ClassDef) and x.name==name),'lineno',0)):self.fail(n,'frozen record initializer needs prior local declaration',sc.module)
                nodes,order=self.bind_call(n,fields,defaults,sc=sc)
                # Native record construction is a field-only primitive; field
                # values are evaluated in Python argument order before allocation.
                names=[const(f) for f in fields]
                return E(self.eval_nodes([*nodes,*names],sc,'String',['frame'],lambda vs:[self.raw('record:'+mod.name+'.'+name,[v for i in range(len(fields)) for v in (vs[len(nodes)+i],vs[order[i]])])]))
            if sc.init:self.fail(n,'initializer class call needs declaration-order runtime',sc.module)
            params,defaults,pos,kw=self.params(ctor,1) if ctor else ([],{},[],[])
            nodes,order=self.bind_call(n,params,defaults,posonly=pos,kwonly=kw,sc=sc)
            def make(vs):
                return self.check(self.raw('object:'+mod.name+'.'+name),'String',['frame',*vs],lambda obj:self.check(self.raw('module',['frame']),'String',['frame',obj,*vs],lambda m:self.check(self.call(self.label(mod,name+'.__init__'),m,obj,*[vs[i] for i in order]),'String',[obj],lambda result:[self.pure('String',obj)]) if ctor else [self.pure('String',obj)]))
            return E(self.eval_nodes(nodes,sc,'String',['frame'],make))
        if ref and ref[0]=='builtin':
            name=ref[1]
            if name=='open':
                parent=self.parents.get(n)
                if not isinstance(parent,ast.withitem) or parent.context_expr is not n:self.fail(n,'open requires an explicit context manager',sc.module)
                if not (1<=len(n.args)<=2) or n.keywords or len(n.args)==2 and not (isinstance(n.args[1],ast.Constant) and n.args[1].value in ('r','rb')):self.fail(n,'only scoped regular-file r/rb mode',sc.module)
                return primitive('open_binary' if len(n.args)==2 and n.args[1].value=='rb' else 'open_text',n.args[:1])
            if name=='len' and len(n.args)==1 and not n.keywords and binding(n.args[0])==('foreign','os','environ'):return primitive('envlen',[])
            if name=='sum':
                if len(n.args) not in (1,2) or n.keywords or not isinstance(n.args[0],ast.GeneratorExp) or len(n.args)==2 and not (isinstance(n.args[1],ast.Constant) and type(n.args[1].value) is int):
                    self.fail(n,'sum requires a closed synchronous generator and optional literal integer start',sc.module)
                gen=n.args[0]
                if len(gen.generators)!=1 or gen.generators[0].is_async or not isinstance(gen.generators[0].target,ast.Name):self.fail(n,'sum generator needs one ordinary local target',sc.module)
                if any(isinstance(x,(ast.GeneratorExp,ast.ListComp,ast.DictComp,ast.SetComp,ast.NamedExpr)) for x in ast.walk(gen) if x is not gen):
                    self.fail(n,'nested generator binding requires a separate lexical frame',sc.module)
                return self.comprehension(gen,sc,sum_start=n.args[1] if len(n.args)==2 else const(0))
            if name=='getattr' and len(n.args)==3 and not n.keywords and isinstance(n.args[1],ast.Constant) and type(n.args[1].value) is str and n.args[1].value.isascii() and n.args[1].value.isidentifier() and not n.args[1].value.startswith('__'):
                attr=n.args[1].value
                if self.property_candidates(attr) or any(attr in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'defaulted descriptor reflection not lowered',sc.module)
                return primitive('getattr_default',n.args)
            if name=='getattr' and len(n.args)==3 and not n.keywords and self.has_websocket_domain():
                # Dynamic protocol close-field inspection is deliberately narrow.
                # Native dispatch rejects every other dynamic attribute name.
                return primitive('getattr_close_field',n.args)
            if name in ('getattr','setattr'):
                if len(n.args)!=(2 if name=='getattr' else 3) or n.keywords or not isinstance(n.args[1],ast.Constant) or type(n.args[1].value) is not str or not n.args[1].value.isascii() or not n.args[1].value.isidentifier() or n.args[1].value.startswith('__'):
                    self.fail(n,'attribute reflection needs a literal ordinary attribute name',sc.module)
                if any(n.args[1].value in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'attribute reflection of source methods requires descriptor protocol',sc.module)
                if name=='getattr':return E(self.eval_nodes([n.args[0]],sc,'String',['frame'],lambda v:self.read_attribute(n.args[1].value,v[0],['frame',*v])))
                if self.property_candidates(n.args[1].value):self.fail(n,'property setter protocol not lowered',sc.module)
                return primitive('attrset:'+n.args[1].value,[n.args[0],n.args[2]])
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
            if name=='isinstance' and len(n.args)==2 and isinstance(n.args[1],ast.Name) and n.args[1].id in ('str','dict','list','tuple','bool','int','Path','bytes','float','complex'):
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
            if name=='list' and len(n.args)==1 and isinstance(n.args[0],ast.Call) and isinstance(n.args[0].func,ast.Attribute) and n.args[0].func.attr=='get_range' and any(b[0]=='foreign' and b[1]=='fdb' for m in self.modules.values() for b in m.imports.values()) and not any('get_range' in methods for m in self.modules.values() for methods in m.classes.values()):
                # The scoped FDB range operation returns a fresh materialized list.
                return self.expr(n.args[0],sc)
            if name in ('list','tuple','set') and len(n.args)<=1:return primitive(name+'_from' if n.args else name,n.args)
            if name=='id' and len(n.args)==1:return primitive('identity',n.args)
            self.fail(n,'builtin call outside reviewed domain: '+name,sc.module)
        if ref and ref[0]=='foreign':
            mod,mem=ref[1:]
            if (mod,mem)==('websockets.sync.server','serve'):return self.websocket_ctor(n,sc)
            if (mod,mem)==('fdb','api_version') and len(n.args)==1 and not n.keywords:return primitive('fdb_api_version',n.args)
            if (mod,mem)==('fdb','open'):
                nodes,order=self.bind_call(n,['cluster_file'],{},sc=sc)
                return primitive('fdb_open',nodes)
            if (mod,mem) in (('fdb','tuple.pack'),('fdb','tuple.range'),('fdb.tuple','pack'),('fdb.tuple','range')) and len(n.args)==1 and not n.keywords:
                return primitive('fdb_tuple_'+mem.split('.')[-1],n.args)

            if (mod,mem)==('datetime','datetime.now'):
                nodes,order=self.bind_call(n,['tz'],{},sc=sc)
                return primitive('datetime_now',nodes)
            if (mod,mem)==('datetime','datetime.fromisoformat') and len(n.args)==1 and not n.keywords:return primitive('datetime_parse',n.args)
            if (mod,mem)==('datetime','timedelta'):
                params=['days','seconds','microseconds','milliseconds','minutes','hours','weeks']
                nodes,order=self.bind_call(n,params,dict.fromkeys(params,0),sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('timedelta',[v[i] for i in order])]))
            if (mod,mem)==('dataclasses','replace'):
                if len(n.args)!=1 or isinstance(n.args[0],ast.Starred) or any(k.arg is None for k in n.keywords):self.fail(n,'replace requires explicit record and keyword fields',sc.module)
                if len({k.arg for k in n.keywords})!=len(n.keywords):self.fail(n,'duplicate replace fields',sc.module)
                return primitive('record_replace',[n.args[0],*[v for k in n.keywords for v in (const(k.arg),k.value)]])
            if (mod,mem)==('tempfile','NamedTemporaryFile'):
                parent=self.parents.get(n)
                if not isinstance(parent,ast.withitem) or parent.context_expr is not n:self.fail(n,'temporary file requires an explicit context manager',sc.module)
                if n.args or len(n.keywords)!=3 or {k.arg for k in n.keywords}!={'dir','prefix','delete'} or not any(k.arg=='delete' and isinstance(k.value,ast.Constant) and k.value.value is False for k in n.keywords):self.fail(n,'only NamedTemporaryFile(dir=...,prefix=...,delete=False) is reviewed',sc.module)
                nodes,order=self.bind_call(n,['dir','prefix','delete'],{},kwonly=['dir','prefix','delete'],sc=sc)
                return E(self.eval_nodes(nodes,sc,'String',['frame'],lambda v:[self.raw('tempfile',[v[order[0]],v[order[1]]])]))
            if (mod,mem)==('os','replace') and len(n.args)==2 and not n.keywords:return primitive('os_replace',n.args)
            if (mod,mem)==('os','fsync') and len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Call) and isinstance(n.args[0].func,ast.Attribute) and n.args[0].func.attr=='fileno' and not n.args[0].args and not n.args[0].keywords:
                if any('fileno' in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'source fileno method needs descriptor dispatch',sc.module)
                return primitive('file_fsync',[n.args[0].func.value])
            if (mod,mem)==('re','compile') and len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Constant) and n.args[0].value==r'[a-f0-9]{32}\Z':
                return primitive('compile_lab_id',n.args)
            if (mod,mem)==('re','findall') and len(n.args)==2 and not n.keywords and isinstance(n.args[0],ast.Constant) and type(n.args[0].value) is str:
                import re
                if len(n.args[0].value)>80 or not re.fullmatch(r'[A-Za-z0-9_]+\+?',n.args[0].value):self.fail(n,'regex findall outside nonempty ASCII literal-run subset',sc.module)
                return primitive('findall',n.args)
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
            if (mod,mem)==('time','monotonic') and not n.args and not n.keywords:return primitive('monotonic_seconds',[])
            if (mod,mem)==('threading','Lock') and not n.args and not n.keywords:return primitive('lock',[])
            if (mod,mem)==('threading','Event') and not n.args and not n.keywords:return primitive('event',[])
            if (mod,mem)==('threading','RLock') and not n.args and not n.keywords:return primitive('rlock',[])
            if (mod,mem)==('threading','Thread'):return self.thread_ctor(n,sc)
            if (mod,mem)==('threading','Timer'):
                if len(n.args)!=2 or any(k.arg!='args' for k in n.keywords) or len(n.keywords)>1:self.fail(n,'Timer requires explicit interval, source target and optional args tuple',sc.module)
                thread=ast.Call(func=n.func,args=[],keywords=[ast.keyword(arg='target',value=n.args[1]),*n.keywords,ast.keyword(arg='daemon',value=const(True))])
                make=self.thread_ctor(thread,sc)
                return E(self.evals([self.call(self.expr(n.args[0],sc),'frame'),self.call(make,'frame')],'String',['frame'],lambda vs:[self.raw('timer_configure',[vs[1],vs[0]])]))
            if (mod,mem)==('time','sleep') and len(n.args)==1 and not n.keywords:
                self.wait_runtime=True
                return E(self.eval_nodes(n.args,sc,'String',['frame'],lambda vs:self.check(self.raw('duration_deadline',vs),'String',[],lambda deadline:[self.call('SOAsync.poll',text('sleep_poll'),deadline)])))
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
        if not ref and isinstance(n.func,ast.Name) and sc.local(n.func.id):return self.callback_call(n,sc,n.func)
        if isinstance(n.func,ast.Attribute) and not ref:
            name=n.func.attr
            if isinstance(n.func.value,ast.Name) and n.func.value.id=='self' and name in sc.module.callback_fields.get(getattr(sc,'cls',None),set()):return self.callback_call(n,sc,n.func)
            stream=self.lookup_binding(n.func.value,sc)
            if stream in (('foreign','sys','stdout'),('foreign','sys','stderr')):
                if name=='write' and len(n.args)==1 and not n.keywords:return primitive('write:'+stream[2],n.args)
                if name=='flush' and not n.args and not n.keywords:return primitive('flush:'+stream[2],[])
                self.fail(n,'unsupported stream operation',sc.module)
            if name=='fullmatch' and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                parent=self.parents.get(n)
                while isinstance(parent,ast.BoolOp):parent=self.parents.get(parent)
                if not isinstance(parent,(ast.If,ast.While,ast.UnaryOp)):self.fail(n,'compiled regex match must stay in truth-only use',sc.module)
                return primitive('compiled_fullmatch',[n.func.value,*n.args])
            if name=='replace' and len(n.args)==2 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('str_replace',[n.func.value,*n.args])
            if name=='replace' and not n.args and len(n.keywords)==1 and n.keywords[0].arg=='tzinfo':return primitive('datetime_replace_tz',[n.func.value,n.keywords[0].value])
            if name in ('isoformat','total_seconds') and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive(name,[n.func.value])
            if name=='astimezone' and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive(name,[n.func.value,*n.args])
            if name in ('send','close','respond','getsockname','shutdown','serve_forever','recv','start') and self.has_websocket_domain():
                return self.transport_method(n,sc,name)
            # Direct FDB SDK calls in a statically imported FDB domain. The
            # actual transactional decorator is intentionally not synthesized.
            if name in ('create_transaction','commit','on_error','wait','get_range','set_timeout','set_retry_limit') and any(b[0]=='foreign' and b[1]=='fdb' for m in self.modules.values() for b in m.imports.values()):
                if any(name in methods for m in self.modules.values() for methods in m.classes.values()):self.fail(n,'FDB method collides with source descriptor; dynamic dispatch required',sc.module)
                specs={'create_transaction':('fdb_transaction',[],{}),'commit':('fdb_commit',[],{}),'on_error':('fdb_on_error',['error'],{}),'wait':('fdb_future_poll',[],{}),'get_range':('fdb_range',['begin','end','limit'],{'limit':0}),'set_timeout':('fdb_timeout',['value'],{}),'set_retry_limit':('fdb_retry_limit',['value'],{})}
                cmd,params,defaults=specs[name];nodes,order=self.bind_call(n,params,defaults,sc=sc)
                if name in ('wait','get_range'):
                    self.fdb_runtime=True
                    if name=='wait':return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:[self.call('SOFdb.wait',v[0])]))
                    parent=self.parents.get(n)
                    if not (isinstance(parent,ast.Call) and self.lookup_binding(parent.func,sc)==('builtin','list') or isinstance(parent,ast.For) and parent.iter is n):self.fail(n,'FDB range needs immediate bounded materialization',sc.module)
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:self.check(self.raw(cmd,[v[0],*[v[i+1] for i in order]]),'String',[],lambda future:[self.call('SOFdb.wait',future)])))
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw(cmd,[v[0],*[v[i+1] for i in order]])]))
            # Scoped file handles share the object store. Do not steal methods
            # from known source classes; descriptor dispatch remains authoritative.
            if name in ('read','write','flush','close') and len(n.args)==(1 if name=='write' else 0) and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                return primitive('file_'+name,[n.func.value,*n.args])
            # Calls on statically known self are direct, including recursion.
            cls=getattr(sc,'cls',None)
            if isinstance(n.func.value,ast.Name) and n.func.value.id=='self' and cls and name in sc.module.classes[cls]:
                return self.user_call(n,sc,sc.module,cls+'.'+name,sc.module.classes[cls][name],receiver=n.func.value)
            if name in ('start','is_alive','is_set','set','clear') and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                if name=='start':
                    self.thread_runtime=True
                    return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:[self.call('SOThread.start',v[0])]))
                return primitive(name,[n.func.value])
            if name=='cancel' and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('timer_cancel',[n.func.value])
            if name=='join' and (n.args or n.keywords) and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                nodes,order=self.bind_call(n,['timeout'],{},sc=sc);self.wait_runtime=True
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda vs:self.check(self.raw('duration_deadline',[vs[1]]),'String',[vs[0]],lambda deadline:[self.call('SOAsync.poll',text('thread_join_until'),vs[0]+' ++ "," ++ '+deadline)])))
            if name=='join' and not n.args and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                self.join_runtime=True
                return E(self.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:[self.call('SOJoin.wait',v[0])]))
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
            if name=='error' and len(n.args)==1 and not n.keywords and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):
                return primitive('argparse_error',[n.func.value,*n.args])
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
                if name=='get' and isinstance(nodes[order[0]],ast.Constant) and nodes[order[0]].value is True and isinstance(nodes[order[1]],ast.Constant) and type(nodes[order[1]].value) is int and nodes[order[1]].value>=0:
                    self.queue_poll_runtime=True
                    return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.call('SOQueue.wait',v[0],v[order[1]+1])]))
                return E(self.eval_nodes([n.func.value,*nodes],sc,'String',['frame'],lambda v:[self.raw('queue_'+name,[v[0],*[v[i+1] for i in order]])]))
            if name=='pop' and n.args and not n.keywords and len(n.args)<=2 and not any(name in methods for m in self.modules.values() for methods in m.classes.values()):return primitive('dict_pop',[n.func.value,*n.args])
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
        if isinstance(target,ast.Attribute):
            if self.property_candidates(target.attr):self.fail(target,'property setter protocol not lowered',sc.module)
            return self.eval_nodes([target.value],sc,'ServiceFlow',cap,lambda v:self.flow_action(self.raw('attrset:'+target.attr,[v[0],value]),[*cap,*v]))
        if isinstance(target,ast.Subscript) and not isinstance(target.slice,ast.Slice):return self.eval_nodes([target.value,target.slice],sc,'ServiceFlow',cap,lambda v:self.flow_action(self.raw('itemset',[*v,value]),[*cap,*v]))
        if isinstance(target,(ast.Tuple,ast.List)):
            stars=[i for i,x in enumerate(target.elts) if isinstance(x,ast.Starred)]
            if stars:
                if len(stars)!=1:self.fail(target,'multiple starred assignment targets',sc.module)
                i=stars[0]
                plain=ast.Tuple(elts=[x.value if isinstance(x,ast.Starred) else x for x in target.elts],ctx=ast.Store())
                return self.check(self.rawtext('integer',str(i)),'ServiceFlow',cap,lambda a:self.check(self.rawtext('integer',str(len(target.elts)-i-1)),'ServiceFlow',[*cap,a],lambda b:self.check(self.raw('unpack_star',[value,a,b]),'ServiceFlow',cap,lambda snapshot:self.assign(plain,snapshot,sc,[*cap,snapshot]))))
            def step(i):
                if i==len(target.elts):return [self.pure('ServiceFlow','SFNormal{}')]
                return self.check(self.rawtext('integer',str(i)),'ServiceFlow',cap,lambda idx:self.check(self.raw('index',[value,idx]),'ServiceFlow',cap,lambda v:self.flow_then(self.call(self.fn('ServiceFlow',['frame',v],self.assign(target.elts[i],v,sc,['frame',v])),'frame',v),cap,step(i+1))))
            return self.check(self.rawtext('integer',str(len(target.elts))),'ServiceFlow',cap,lambda count:self.check(self.raw('unpack',[value,count]),'ServiceFlow',cap,lambda _:step(0)))
        self.fail(target,'assignment target not lowered',sc.module)
    def stmt(self,n,sc):
        self.current=sc.module
        def S(body):return self.fn('ServiceFlow',['frame'],body)
        if isinstance(n,ast.FunctionDef):
            if n not in self.callbacks:self.fail(n,'nested function declaration not registered',sc.module)
            label=self.callbacks[n]
            return S(self.check(self.raw('callback:'+label,['frame']),'ServiceFlow',['frame'],lambda cb:self.flow_action(self.raw(self.put(sc,n.name),['frame',cb]),['frame',cb])))
        if isinstance(n,ast.ImportFrom) and n.module=='websockets.sync.server' and (n.names[0].asname or 'serve') in sc.local_imports:return S([self.pure('ServiceFlow','SFNormal{}')])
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
                if self.property_candidates(t.attr):self.fail(t,'property setter protocol not lowered',sc.module)
                return S(self.eval_nodes([t.value],sc,'ServiceFlow',['frame'],lambda vs:self.check(self.raw('attr:'+t.attr,vs),'ServiceFlow',['frame',*vs],lambda old:self.eval_nodes([n.value],sc,'ServiceFlow',['frame',*vs,old],lambda rhs:self.check(self.raw(op,[old,rhs[0]]),'ServiceFlow',['frame',*vs],lambda val:self.flow_action(self.raw('attrset:'+t.attr,[vs[0],val]),['frame',*vs,val]))))))
            self.fail(n,'augmented target not lowered',sc.module)
        if isinstance(n,ast.Delete) and len(n.targets)==1 and isinstance(n.targets[0],ast.Subscript) and not isinstance(n.targets[0].slice,ast.Slice) and any(b[0]=='foreign' and b[1]=='fdb' for m in self.modules.values() for b in m.imports.values()):
            target=n.targets[0];return S(self.eval_nodes([target.value,target.slice],sc,'ServiceFlow',['frame'],lambda v:self.flow_action(self.raw('itemdel',v),['frame',*v])))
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
        if self.has_websocket_domain():self.ws_runtime=True;self.callback_calls.update((1,2))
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
        self.fn('ServiceFlow',['frame','it'],self.do('ServiceFlow',[('item','String',self.call('SOWs.iter_next','it') if self.has_websocket_domain() else self.raw('next',['it']))],[self.call(choose,'Service.is_end(item)','frame','it','item')]),name=loop)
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
            if isinstance(ctx,ast.Call) and self.lookup_binding(ctx.func,sc) in (('builtin','open'),('foreign','tempfile','NamedTemporaryFile'),('foreign','websockets.sync.server','serve')):
                cleanup='ws_shutdown' if self.lookup_binding(ctx.func,sc)==('foreign','websockets.sync.server','serve') else 'file_close'
                body=self.block(n.body,sc)
                def entered(file):
                    # The file owns its handle even if assignment or body
                    # returns/raises/breaks. Close failure supersedes the flow.
                    work=body
                    if item.optional_vars is not None:
                        work=self.fn('ServiceFlow',['frame',file],self.flow_then(self.call(self.fn('ServiceFlow',['frame',file],self.assign(item.optional_vars,file,sc,['frame',file])),'frame',file),['frame',file],[self.call(body,'frame')]))
                    flow=self.fresh('flow');rel=self.fresh('closed')
                    k=self.fn('ServiceFlow',[('bad','Bool',False),rel,(flow,'ServiceFlow',False)],['match bad:','  case True{}:','    '+self.failed('ServiceFlow',rel),'  case False{}:','    '+self.pure('ServiceFlow',flow)])
                    return self.do('ServiceFlow',[(flow,'ServiceFlow',self.call(work,'frame',file) if item.optional_vars is not None else self.call(work,'frame')),(rel,'String',self.raw(cleanup,[file]))],[self.call(k,'Service.is_error('+rel+')',rel,flow)])
                return self.fn('ServiceFlow',['frame'],self.eval_nodes([ctx],sc,'ServiceFlow',['frame'],lambda v:entered(v[0])))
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
            self.wait_runtime=True
            return self.check(self.call('SOAsync.poll',text('lock_poll'),lock+' ++ "," ++ frame'),'ServiceFlow',['frame',lock],lambda _:self.do('ServiceFlow',[(flow,'ServiceFlow',self.call(body,'frame')),(rel,'String',self.raw('task_lock_release',[lock,'frame']))],[self.call(k,'Service.is_error('+rel+')',rel,flow)]))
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
                    elif self.lookup_binding(t,sc) in (('foreign','queue','Empty'),('foreign','queue','Full'),('foreign','cryptography.exceptions','InvalidSignature'),('foreign','dataclasses','FrozenInstanceError'),('foreign','fdb','FDBError')):kinds.append(self.lookup_binding(t,sc)[2])
                    elif self.lookup_binding(t,sc)==('foreign','base64','binascii.Error'):kinds.append('BinasciiError')
                    elif self.lookup_binding(t,sc)==('foreign','websockets.exceptions','ConnectionClosed'):kinds.extend(['ConnectionClosed','ConnectionClosedOK','ConnectionClosedError'])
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
    def comprehension(self,n,sc,*,sum_start=None):
        if len(n.generators)!=1 or n.generators[0].is_async:self.fail(n,'comprehension needs one synchronous generator',sc.module)
        g=n.generators[0];mapping={t.id:'__so_'+self.fresh('comp') for t in ast.walk(g.target) if isinstance(t,ast.Name)}
        class Rename(ast.NodeTransformer):
            def visit_Name(self,x):
                if x.id in mapping:x.id=mapping[x.id]
                return x
        def rewrite(x):return Rename().visit(copy.deepcopy(x))
        result='__so_'+self.fresh('result');sc.locals.update([result,*mapping.values()]);isdict=isinstance(n,ast.DictComp);isset=isinstance(n,ast.SetComp)
        if sum_start is not None:
            work=[ast.AugAssign(target=mkname(result,True),op=ast.Add(),value=rewrite(n.elt))]
        elif isdict:
            k='__so_'+self.fresh('key');v='__so_'+self.fresh('value');sc.locals.update([k,v]);work=[ast.Assign(targets=[mkname(k,True)],value=rewrite(n.key)),ast.Assign(targets=[mkname(v,True)],value=rewrite(n.value)),ast.Assign(targets=[ast.Subscript(value=mkname(result),slice=mkname(k),ctx=ast.Store())],value=mkname(v))]
        else:work=[ast.Expr(value=ast.Call(func=ast.Attribute(value=mkname(result),attr='add' if isset else 'append',ctx=ast.Load()),args=[rewrite(n.elt)],keywords=[]))]
        for cond in reversed(g.ifs):work=[ast.If(test=rewrite(cond),body=work,orelse=[])]
        init=ast.Assign(targets=[mkname(result,True)],value=sum_start if sum_start is not None else ast.Dict(keys=[],values=[]) if isdict else ast.Call(func=mkname('set'),args=[],keywords=[]) if isset else ast.List(elts=[],ctx=ast.Load()))
        loop=ast.For(target=rewrite(g.target),iter=g.iter,body=work,orelse=[])
        body=self.block([init,loop,ast.Return(value=mkname(result))],sc)
        return self.fn('String',['frame'],self.do('String',[(f:=self.fresh('flow'),'ServiceFlow',self.call(body,'frame'))],['Service.finish('+f+')']))
    def compile_function(self,mod,name,fn,cls=None,*,outer=None,label=None):
        sc=self.scope_for(mod,fn);sc.cls=cls
        children=[n for n in self.own_nodes(fn) if isinstance(n,ast.FunctionDef)]
        if outer is not None:
            if children:self.fail(fn,'multi-level callback environments not lowered',mod)
            sc.captures={n.id for n in self.own_nodes(fn) if isinstance(n,ast.Name) and isinstance(n.ctx,ast.Load) and outer.local(n.id) and n.id not in sc.locals|sc.globals}
        for child in children:
            if (child.decorator_list or child.args.defaults or child.args.kwonlyargs or child.args.posonlyargs or child.args.vararg or child.args.kwarg or child.returns is not None or any(a.annotation is not None for a in child.args.args)):
                self.fail(child,'callback requires undecorated fixed positional signature',mod)
            if child.name in sc.globals:self.fail(child,'global callback rebinding not lowered',mod)
            target=self.label(mod,name+'.@callback:'+child.name+':'+str(child.lineno)+':'+str(child.col_offset))
            self.callbacks[child]=target;self.callback_targets[target]=len(child.args.args)
            self.compile_function(mod,name+'.@callback:'+child.name,child,outer=sc,label=target)
        body=self.block(fn.body,sc);params,_,_,_=self.params(fn);args=[self.fresh('a') for _ in params]
        def init(i):
            if i==len(params):return self.do('String',[(f:=self.fresh('flow'),'ServiceFlow',self.call(body,'frame'))],['Service.finish('+f+')'])
            return self.check(self.raw('put:'+params[i],['frame',args[i]]),'String',['frame',*args],lambda _:init(i+1))
        captures=['parent'] if outer is not None else []
        def make(frame):
            inner=init(0)
            if outer is not None:inner=self.check(self.raw('put:__so_parent',['frame','parent']),'String',['frame',*args],lambda _:inner)
            return self.do('String',[('frame','String',self.pure('String',frame))],inner)
        self.fn('String',['module',*captures,*args],self.check(self.raw('frame',['module']),'String',['module',*captures,*args],make),name=label or self.label(mod,name))
    def compile_module(self,mod):
        if mod.name in self.compiled:return
        self.compiled.add(mod.name)
        if mod.value_library is None:
            for name,fn in mod.functions.items():self.compile_function(mod,name,fn)
        for cls,methods in mod.classes.items():
            for name,fn in methods.items():self.compile_function(mod,cls+'.'+name,fn,cls)
        for cls,methods in mod.classmethods.items():
            for name,fn in methods.items():self.compile_function(mod,cls+'.@classmethod:'+name,fn)
        for cls,props in mod.properties.items():
            for name,fn in props.items():self.compile_function(mod,cls+'.@property:'+name,fn,cls)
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
            elif kind=='record_default':
                key,value=node
                expr=self.expr(value,sc)
                stmts.append(self.fn('ServiceFlow',['frame'],self.check(self.call(expr,'frame'),'ServiceFlow',['frame'],lambda ref:self.check(self.raw('record_default',[ref]),'ServiceFlow',['frame'],lambda val:self.flow_action(self.raw('putg:'+mod.name+'.'+key,['frame',val]),['frame',val])))))
            elif kind=='snapshot':
                dep,member,alias=node
                stmts.append(self.fn('ServiceFlow',['frame'],self.check(self.raw('getg:'+dep+'.'+member,['frame']),'ServiceFlow',['frame'],lambda value:self.flow_action(self.raw('putg:'+mod.name+'.'+alias,['frame',value]),['frame',value]))))
            else:stmts.append(self.stmt(node,sc))
        def chain(i):
            if i==len(stmts):return [self.pure('ServiceFlow','SFNormal{}')]
            return self.flow_then(self.call(stmts[i],'frame'),['frame'],chain(i+1))
        body=self.fn('ServiceFlow',['frame'],chain(0))
        self.fn('ServiceFlow',['frame'],self.check(self.raw('init:'+mod.name,['frame']),'ServiceFlow',['frame'],lambda flag:self.truth(flag,'ServiceFlow',['frame'],[self.call(body,'frame')],[self.pure('ServiceFlow','SFNormal{}')])),name=self.label(mod,'@init'))
    def compile(self,*,cases=(),probe_source=None,entry=False,service_entry=False):
        if service_entry and (entry or cases or probe_source is not None):
            raise ValueError("service entry cannot be combined with probes")
        self.service_entry=service_entry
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
        if entry or service_entry:
            if 'main' not in mod.functions:self.fail(mod.tree,'entry main not defined',mod)
            actions.append(self.expr(ast.Call(func=mkname('main'),args=[],keywords=[]),sc))
        self.emit_callback_runtime()
        self.emit_thread_runtime()
        if self.join_runtime:self.defs.append(JOIN_RUNTIME)
        if self.queue_poll_runtime:self.defs.append(QUEUE_POLL_RUNTIME)
        if self.ws_runtime:self.defs.append(WS_RUNTIME)
        if self.fdb_runtime:self.defs.append(FDB_RUNTIME)
        if self.wait_runtime:self.defs.append(WAIT_RUNTIME)
        lines=['do IO<Unit>:','  +frame : String <- Service.raw("frame","")','  init : ServiceFlow <- '+self.call(self.label(mod,'@init'),'frame'),'  Service.finish_init(init)']
        if service_entry:
            self.defs.append(SERVICE_ENTRY_RUNTIME)
            lines.extend(['  result : String <- '+self.call(actions[0],'frame'),'  Service.finish_entry(result)'])
        else:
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
