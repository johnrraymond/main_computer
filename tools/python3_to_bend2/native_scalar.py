"""Scalar runtime adapter shared by project linking and the heap/IO emitter.

No foreign-object simulation. Only exact, reviewed call chains are lowered.
The runtime refuses text outside its documented domain and fails closed on
foreign errors. This is executable support, not semantic proof.
"""
import ast
from pathlib import Path
import re
from .production_integer import RUNTIME as INT_RUNTIME

from . import native_collections as collections

MODULES=collections.MODULES | frozenset({'hashlib','hmac','base64','secrets','time','argparse','pathlib'})
FOREIGN='__pyhost_scalar'
# result type, arity. Integer arguments are converted to decimal only for nonce.
OPS={1:('str',2),2:('int',0),3:('int',0),4:('str',1),5:('str',1),6:('str',1),7:('str',1),8:('str',1),9:('str',2),10:('int',2)}
OPS.update(collections.OPS)
OPS.update({25:('str',1),26:('str',2),27:('str',1),28:('str',2),29:('str',1),30:('str',1),31:('str',0),32:('str',0),33:('str',1),34:('str',2),35:('bool',1),36:('int',2),37:('str',2),38:('str',2)})
ROOT=Path(__file__).parent


def uses_scalar(tree):
    imports={a.asname or a.name:a.name for n in ast.walk(tree) if isinstance(n,ast.Import) for a in n.names}
    return any(isinstance(n,ast.ImportFrom) and n.module in (collections.MODULES | {'pathlib'}) for n in ast.walk(tree)) or bool(set(imports.values()) & MODULES) or any(isinstance(n,ast.Call) and recognize(n,imports) is not None for n in ast.walk(tree))


def assets(code):
    if 'def PyNative.scalar(' not in code:return {}
    template=(ROOT/'native_scalar_effects.c').read_text(encoding='utf8')
    for marker,name in [('/* PY3_PACKED_BYTES */','bakeoff_primitives.h'),('/* PY3_SCALAR_RUNTIME */','native_scalar_runtime.h')]:
        if template.count(marker)!=1:raise ValueError('missing native runtime marker '+marker)
        template=template.replace(marker,(ROOT/name).read_text(encoding='utf8'))
    # The object runtime is opt-in by emitted ABI, not silently linked into
    # the previously accepted immutable/scalar binaries.
    if 'def Service.raw(' in code:
        template=template.replace('/* PY3_SERVICE_OBJECTS */',(ROOT/'service_objects.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_websocket.h"',(ROOT/'service_websocket.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_http.h"',(ROOT/'service_http.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_eth_legacy.h"',(ROOT/'service_eth_legacy.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_datetime.h"',(ROOT/'service_datetime.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_decimal_object.h"',(ROOT/'service_decimal_object.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_sort.h"',(ROOT/'service_sort.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_integer_bits_random.h"',(ROOT/'service_integer_bits_random.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_url.h"',(ROOT/'service_url.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_ws_open.h"',(ROOT/'service_ws_open.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_sqlite.h"',(ROOT/'service_sqlite.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_crypto_extra.h"',(ROOT/'service_crypto_extra.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_tls.h"',(ROOT/'service_tls.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_common.h"',(ROOT/'service_common.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_os.h"',(ROOT/'service_os.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_process.h"',(ROOT/'service_process.h').read_text(encoding='utf8'))
        template=template.replace('#include "service_foundationdb.h"',(ROOT/'service_foundationdb.h').read_text(encoding='utf8'))
        template=template.replace('#include "native_crypto.c"',(ROOT/'native_crypto.c').read_text(encoding='utf8'))
    else:
        template=template.replace('\n/* PY3_SERVICE_OBJECTS */','').replace('((u32)f[0]==100?py3_service_objects(a,(size_t)n,b,(size_t)m,&r,&len):py3_scalar((u32)f[0],a,(size_t)n,b,(size_t)m,&r,&len))','py3_scalar((u32)f[0],a,(size_t)n,b,(size_t)m,&r,&len)')
    for name in ('native_queue_bridge.h','native_queue.h'):
        marker='#include "'+name+'"'
        if template.count(marker)!=1:raise ValueError('missing native collection runtime marker '+name)
        template=template.replace(marker,(ROOT/name).read_text(encoding='utf8'))
    return {'native_scalar_effects.c':template.encode(),'native_scalar_effects.js':b'// Native Linux only; no JavaScript registration.\n'}


def member(node,aliases,module,attr):
    return isinstance(node,ast.Attribute) and node.attr==attr and isinstance(node.value,ast.Name) and aliases.get(node.value.id)==module


def encoding(call,method,allowed):
    return (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and call.func.attr==method
            and not call.keywords and ((method=='encode' and not call.args and 'utf-8' in allowed) or
                (len(call.args)==1 and isinstance(call.args[0],ast.Constant) and call.args[0].value in allowed)))


def normalize_paths(tree,fail):
    """Canonicalize reviewed Path imports without simulating Path objects."""
    names={}
    for stmt in tree.body:
        if isinstance(stmt,ast.ImportFrom) and stmt.module=='pathlib' and not stmt.level:
            if len(stmt.names)!=1 or stmt.names[0].name not in ('Path','PurePosixPath'):fail(stmt,'unbound pathlib import')
            key=stmt.names[0].asname or stmt.names[0].name
            if key in names:fail(stmt,'duplicate Path binding')
            names[key]=stmt
    if not names:return
    for n in ast.walk(tree):
        name=n.id if isinstance(n,ast.Name) else n.arg if isinstance(n,ast.arg) else n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef,ast.ExceptHandler)) else None
        if name in names and (not isinstance(n,ast.Name) or not isinstance(n.ctx,ast.Load)):fail(n,'Path binding shadowed')
        if isinstance(n,(ast.Import,ast.ImportFrom)):
            for a in n.names:
                key=a.asname or a.name.split('.')[0]
                if key in names and n is not names[key]:fail(n,'Path import collision')
    class Rewrite(ast.NodeTransformer):
        def visit_Name(self,n):
            if n.id in names:return ast.copy_location(ast.Attribute(value=ast.Name(id=n.id,ctx=ast.Load()),attr=names[n.id].names[0].name,ctx=ast.Load()),n)
            return n
    for i,stmt in enumerate(tree.body):
        key=next((k for k,v in names.items() if v is stmt),None)
        tree.body[i]=ast.copy_location(ast.Import(names=[ast.alias(name='pathlib',asname=key)]),stmt) if key else Rewrite().visit(stmt)


def path_chain(node,aliases,visit,emit):
    """Only terminal str(Path(...)) chains; no object escape or filesystem IO."""
    if isinstance(node,ast.Call) and not node.keywords:
        if isinstance(node.func,ast.Attribute) and member(node.func.value,aliases,'pathlib','Path') and node.func.attr in ('cwd','home') and not node.args:
            return emit(31 if node.func.attr=='cwd' else 32,[],node)
        if any(member(node.func,aliases,'pathlib',x) for x in ('Path','PurePosixPath')) and len(node.args)==1:
            return emit(25,[visit(node.args[0])],node)
        if isinstance(node.func,ast.Attribute) and node.func.attr=='with_name' and len(node.args)==1:
            base=path_chain(node.func.value,aliases,visit,emit)
            if base is not None:return emit(28,[base,visit(node.args[0])],node)
    if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Div):
        base=path_chain(node.left,aliases,visit,emit)
        if base is not None:
            rhs=path_chain(node.right,aliases,visit,emit)
            return emit(26,[base,rhs if rhs is not None else visit(node.right)],node)
    if isinstance(node,ast.Attribute) and node.attr=='parent':
        base=path_chain(node.value,aliases,visit,emit)
        if base is not None:return emit(27,[base],node)
    return None


def concrete_path(node,aliases):
    if isinstance(node,ast.Call):
        if member(node.func,aliases,'pathlib','Path'):return True
        if isinstance(node.func,ast.Attribute):
            if member(node.func.value,aliases,'pathlib','Path') and node.func.attr in ('cwd','home'):return True
            if node.func.attr=='with_name':return concrete_path(node.func.value,aliases)
    if isinstance(node,ast.BinOp) and isinstance(node.op,ast.Div):return concrete_path(node.left,aliases)
    if isinstance(node,ast.Attribute) and node.attr=='parent':return concrete_path(node.value,aliases)
    return False


def path_terminal(node,aliases,visit,emit):
    """Reviewed path chains with terminal scalar result; no escaping objects."""
    if isinstance(node,ast.Attribute) and node.attr=='name' and isinstance(node.ctx,ast.Load):
        base=path_chain(node.value,aliases,visit,emit)
        if base is not None:return emit(33,[base],node)
    if not isinstance(node,ast.Call) or not isinstance(node.func,ast.Attribute):return None
    f=node.func
    if not concrete_path(f.value,aliases):return None
    if f.attr=='is_file' and not node.args and not node.keywords:
        base=path_chain(f.value,aliases,visit,emit)
        if base is not None:return emit(35,[base],node)
    if f.attr in ('read_text','write_text'):
        # Require explicit reviewed encoding: never silently use the locale.
        expected=0 if f.attr=='read_text' else 1
        if len(node.args)!=expected or len(node.keywords)!=1 or node.keywords[0].arg!='encoding':return None
        enc=node.keywords[0].value
        if not isinstance(enc,ast.Constant) or enc.value not in ('utf-8','utf-8-sig') or f.attr=='write_text' and enc.value!='utf-8':return None
        base=path_chain(f.value,aliases,visit,emit)
        if base is not None:return emit(34 if f.attr=='read_text' else 36,[base,visit(enc if expected==0 else node.args[0])],node)
    return None


def scalar_initializer_type(node,aliases,kind):
    """Infer only exact scalar host operations over already-bound scalars.
    This is type analysis, not compile-time host execution."""
    def emit(op,args,origin):
        typ,arity=OPS[op]
        if len(args)!=arity or any(x!='str' for x in args):raise ValueError('unsupported initializer operand')
        # Restrict initialization effects to known text/path operations.
        if op not in {1,5,25,26,27,28,29,30,31,32,33,34,35}:raise ValueError('unsupported initializer effect')
        return typ
    try:
        if isinstance(node,ast.Call):
            if isinstance(node.func,ast.Name) and node.func.id=='str' and len(node.args)==1 and not node.keywords:
                return path_chain(node.args[0],aliases,kind,emit)
            op=recognize(node,aliases)
            if op is not None:return emit(op[0],[kind(a) for a in op[1]],node)
        return path_terminal(node,aliases,kind,emit)
    except ValueError:return None

def recognize(node,aliases):
    """Return opcode and unmodified argument ASTs, or None. No evaluation."""
    f=node.func
    if member(f,aliases,'os','getenv') and len(node.args)==2 and not node.keywords:return 1,node.args
    if isinstance(f,ast.Attribute) and not node.keywords:
        if f.attr=='get' and member(f.value,aliases,'os','environ') and len(node.args)==2:return 1,node.args
        if member(f.value,aliases,'os','path') and f.attr in ('normpath','normcase') and len(node.args)==1:return (29 if f.attr=='normpath' else 30),node.args
    for name,op in [('monotonic_ns',2),('time_ns',3)]:
        if member(f,aliases,'time',name) and not node.args and not node.keywords:return op,[]
    if member(f,aliases,'secrets','token_urlsafe') and len(node.args)==1 and not node.keywords:return 4,node.args
    if isinstance(f,ast.Attribute) and f.attr=='hexdigest' and not node.args and not node.keywords:
        inner=f.value
        if isinstance(inner,ast.Call) and member(inner.func,aliases,'hashlib','sha256') and len(inner.args)==1 and not inner.keywords:
            data=inner.args[0]
            if encoding(data,'encode',{'ascii','utf-8'}):return 5,[data.func.value]
        # HMAC is a native OpenSSL operation over the same reviewed ASCII
        # text-to-bytes domain. Never approximate a non-SHA256 algorithm.
        if isinstance(inner,ast.Call) and member(inner.func,aliases,'hmac','new'):
            args=list(inner.args);kw=inner.keywords
            if len(args)==3 and not kw: digest=args.pop()
            elif len(args)==2 and len(kw)==1 and kw[0].arg=='digestmod':digest=kw[0].value
            else:digest=None
            if digest is not None and (member(digest,aliases,'hashlib','sha256') or
                    isinstance(digest,ast.Constant) and digest.value=='sha256') and all(encoding(x,'encode',{'ascii','utf-8'}) for x in args):
                return 37,[x.func.value for x in args]
    if encoding(node,'decode',{'ascii'}):
        inner=f.value
        if isinstance(inner,ast.Call) and len(inner.args)==1:
            for name,op in [('b64encode',6),('urlsafe_b64encode',7)]:
                if member(inner.func,aliases,'base64',name) and not inner.keywords and encoding(inner.args[0],'encode',{'ascii'}):return op,[inner.args[0].func.value]
            if member(inner.func,aliases,'base64','b64decode') and len(inner.keywords)==1 and inner.keywords[0].arg=='validate' and isinstance(inner.keywords[0].value,ast.Constant) and inner.keywords[0].value.value is True:return 8,inner.args
    return None

def lower_argparse(tree,aliases,fail,features):
    """Lower a closed parser schema at the entry point, with no parser object
    escape. Defaults evaluate once, in declaration order, before parsing.
    Other parser protocols deliberately remain unbound."""
    if 'argparse' not in aliases.values():return
    main=next((n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='main'),None)
    if main is None:return
    body=main.body
    offset=1 if body and isinstance(body[0],ast.Expr) and isinstance(body[0].value,ast.Constant) and isinstance(body[0].value.value,str) else 0
    def assigned(stmt):
        if isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name) and isinstance(stmt.value,ast.Call):return stmt.targets[0].id,stmt.value
        return None,None
    if offset>=len(body):return
    parser,ctor=assigned(body[offset])
    if ctor is None or not member(ctor.func,aliases,'argparse','ArgumentParser'):return
    options={k.arg:k.value for k in ctor.keywords}
    if (ctor.args or len(options)!=len(ctor.keywords) or set(options)!={'add_help','allow_abbrev'} or
            any(not isinstance(v,ast.Constant) or v.value is not False for v in options.values())):
        fail(ctor,'native argparse requires add_help=False, allow_abbrev=False')
    def method(call,name):
        return isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and isinstance(call.func.value,ast.Name) and call.func.value.id==parser and call.func.attr==name
    i=offset+1; flags={};fields={};defaults=[]
    while i<len(body) and isinstance(body[i],ast.Expr) and method(body[i].value,'add_argument'):
        c=body[i].value;opts={k.arg:k.value for k in c.keywords}
        if (len(c.args)!=1 or not isinstance(c.args[0],ast.Constant) or not isinstance(c.args[0].value,str) or
                not re.fullmatch(r'--[a-z][a-z0-9-]*',c.args[0].value) or len(opts)!=len(c.keywords) or set(opts)-{'type','default'} or 'default' not in opts):
            fail(c,'native argparse requires one literal long flag, an explicit scalar default and optional type')
        flag=c.args[0].value;field=flag[2:].replace('-','_');kind=opts.get('type',ast.Name(id='str',ctx=ast.Load()))
        if not isinstance(kind,ast.Name) or kind.id not in ('int','str') or flag in flags or field in fields:
            fail(c,'native argparse duplicate option or unsupported type')
        # No parser or namespace references in default expressions.
        if any(isinstance(n,ast.Name) and n.id==parser for n in ast.walk(opts['default'])):fail(c,'parser escapes into default')
        flags[flag]=kind.id;fields[field]=flag
        defaults.append((flag,field,kind.id,opts['default'],c));i+=1
    if not defaults or i>=len(body):fail(ctor,'native argparse requires a complete literal option schema')
    ns,parse=assigned(body[i])
    if ns is None or ns==parser or not method(parse,'parse_args') or parse.args or parse.keywords:
        fail(body[i],'native argparse requires parse_args() and a distinct local namespace')
    # These two Python objects must not be rebound or observed elsewhere.
    if any(isinstance(n,ast.Name) and n.id in (parser,ns) for stmt in body[:offset] for n in ast.walk(stmt)):fail(ctor,'parser name used before initialization')
    if any(isinstance(n,ast.arg) and n.arg in (parser,ns) for n in ast.walk(main.args)):fail(ctor,'parser name shadows parameter')
    for _,_,_,default,c in defaults:
        if any(isinstance(n,ast.Name) and n.id in (parser,ns) for n in ast.walk(default)):fail(c,'parser or namespace escapes into default')
    # Builtin conversion cannot be shadowed anywhere in this closed subset.
    for n in ast.walk(tree):
        name=n.id if isinstance(n,ast.Name) and not isinstance(n.ctx,ast.Load) else n.arg if isinstance(n,ast.arg) else n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef)) else None
        if name in ('int','str'):fail(n,'native argparse conversion builtin is shadowed')
    schema=''.join(flag+'\t'+('I' if kind=='int' else 'S')+'\n' for flag,kind in flags.items())
    if len(defaults)>8 or len(schema)+max(map(len,flags))+1>256:fail(ctor,'native argparse schema exceeds current compiler bound')
    def var(prefix,field,store=False):return ast.Name(id='__pyhost_arg_'+prefix+'_'+field,ctx=ast.Store() if store else ast.Load())
    class Replace(ast.NodeTransformer):
        def visit_Attribute(self,n):
            if isinstance(n.value,ast.Name) and n.value.id==ns:
                if n.attr not in fields or not isinstance(n.ctx,ast.Load):fail(n,'namespace field mutation or unknown field')
                return ast.copy_location(var('value',n.attr),n)
            return self.generic_visit(n)
        def visit_Name(self,n):
            if n.id in (parser,ns):fail(n,'parser or namespace escapes closed schema')
            return n
        def visit_FunctionDef(self,n):fail(n,'namespace cannot cross nested scope')
        def visit_ClassDef(self,n):fail(n,'namespace cannot cross nested scope')
    out=list(body[:offset]);features.add('scalar')
    for flag,field,kind,default,c in defaults:
        out.append(ast.copy_location(ast.Assign(targets=[var('default',field,True)],value=default),c))
    for flag,field,kind,default,c in defaults:
        call=ast.Call(func=ast.Name(id=FOREIGN,ctx=ast.Load()),args=[ast.Constant(10 if kind=='int' else 9),ast.Constant(flag+'\n'+schema),var('default',field)],keywords=[])
        out.append(ast.copy_location(ast.Assign(targets=[var('value',field,True)],value=call),c))
    out.extend(Replace().visit(stmt) for stmt in body[i+1:]);main.body=out

# Reuse the already native-verified signed decimal parser, not a U32 clock.
INT_PARSE=INT_RUNTIME[INT_RUNTIME.index('def ProdInt.digit('):INT_RUNTIME.index('def ProdInt.required(')]
RUNTIME=r'''
def PyNative.scalar(op: U32,a: String,b: String) -> IO(Maybe<&2,String>):
  import "./native_scalar_effects.c"
  import "./native_scalar_effects.js"

def PyNative.text_result(h: PyHeap,result: Maybe<&2,String>) -> IO(PyHeap & PyValue):
  match result:
    case Some{text}:
      IO.pure(PyHeap & PyValue,(h,VStr{text}))
    case None{}:
      IO.die(PyHeap & PyValue,1,"native scalar effect failed or outside supported domain")

def PyNative.int_result(h: PyHeap,result: Maybe<&2,PyInt>) -> IO(PyHeap & PyValue):
  match result:
    case Some{value}:
      IO.pure(PyHeap & PyValue,(h,VInt{value}))
    case None{}:
      IO.die(PyHeap & PyValue,1,"invalid native integer result")

def PyNative.clock_result(h: PyHeap,result: Maybe<&2,String>) -> IO(PyHeap & PyValue):
  match result:
    case Some{text}:
      PyNative.int_result(h,ProdInt.parse(text))
    case None{}:
      IO.die(PyHeap & PyValue,1,"native clock failure")

def PyHost.scalar_text(h: PyHeap,op: U32,a: PyValue,b: PyValue) -> IO(PyHeap & PyValue):
  match a b:
    case VStr{x} VStr{y}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(op,x,y)
        PyNative.text_result(h,result)
    case _ _:
      IO.die(PyHeap & PyValue,1,"native text arguments must be str")

def PyHost.scalar_nonce(h: PyHeap,a: PyValue) -> IO(PyHeap & PyValue):
  match a:
    case VInt{x}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(4,PyInt.show(x),"")
        PyNative.text_result(h,result)
    case _:
      IO.die(PyHeap & PyValue,1,"nonce size must be int")

def PyHost.scalar_arg_int(h: PyHeap,a: PyValue,b: PyValue) -> IO(PyHeap & PyValue):
  match a b:
    case VStr{schema} VInt{fallback}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(10,schema,PyInt.show(fallback))
        PyNative.clock_result(h,result)
    case _ _:
      IO.die(PyHeap & PyValue,1,"native argparse integer default must be int")

def PyHost.scalar_clock(h: PyHeap,op: U32) -> IO(PyHeap & PyValue):
  do IO<PyHeap & PyValue>:
    result : Maybe<&2,String> <- PyNative.scalar(op,"","")
    PyNative.clock_result(h,result)
'''
PATH_RUNTIME=r'''
def PyNative.path_bool(h: PyHeap,result: Maybe<&2,String>) -> IO(PyHeap & PyValue):
  match result:
    case Some{text}:
      IO.pure(PyHeap & PyValue,(h,VBool{PyStr.equal(text,"1")}))
    case None{}:
      IO.die(PyHeap & PyValue,1,"native path query failed")

def PyHost.path_bool(h: PyHeap,a: PyValue) -> IO(PyHeap & PyValue):
  match a:
    case VStr{text}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(35,text,"")
        PyNative.path_bool(h,result)
    case _:
      IO.die(PyHeap & PyValue,1,"native path argument must be str")

def PyNative.path_write_result(h: PyHeap,result: Maybe<&2,String>) -> IO(PyHeap & PyValue):
  match result:
    case Some{text}:
      PyNative.int_result(h,ProdInt.parse(text))
    case None{}:
      IO.die(PyHeap & PyValue,1,"native path write failed or outside supported domain")

def PyHost.path_write(h: PyHeap,a: PyValue,b: PyValue) -> IO(PyHeap & PyValue):
  match a b:
    case VStr{path} VStr{text}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(36,path,text)
        PyNative.path_write_result(h,result)
    case _ _:
      IO.die(PyHeap & PyValue,1,"native path write arguments must be str")
'''
HOST_NAMES={'PyHost.path_bool','PyHost.path_write','PyHost.scalar_text','PyHost.scalar_nonce','PyHost.scalar_clock','PyHost.scalar_arg_int'}

COLLECTION_RUNTIME=r'''
def PyHost.collection_new(h: PyHeap,op: U32,a: PyValue) -> IO(PyHeap & PyValue):
  match a:
    case VInt{capacity}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(op,PyInt.show(capacity),"")
        PyNative.text_result(h,result)
    case _:
      IO.die(PyHeap & PyValue,1,"native collection capacity must be int")

def PyNative.collection_none(h: PyHeap,result: Maybe<&2,String>) -> IO(PyHeap & PyValue):
  match result:
    case Some{text}:
      IO.pure(PyHeap & PyValue,(h,VNone{}))
    case None{}:
      IO.die(PyHeap & PyValue,1,"native collection operation failed")

def PyNative.collection_bool(h: PyHeap,result: Maybe<&2,String>) -> IO(PyHeap & PyValue):
  match result:
    case Some{text}:
      IO.pure(PyHeap & PyValue,(h,VBool{PyStr.equal(text,"1")}))
    case None{}:
      IO.die(PyHeap & PyValue,1,"native collection query failed")

def PyHost.collection_mutate(h: PyHeap,op: U32,a: PyValue,b: PyValue) -> IO(PyHeap & PyValue):
  match a b:
    case VStr{x} VStr{y}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(op,x,y)
        PyNative.collection_none(h,result)
    case _ _:
      IO.die(PyHeap & PyValue,1,"native collection payload must be text")

def PyHost.collection_count(h: PyHeap,a: PyValue) -> IO(PyHeap & PyValue):
  match a:
    case VStr{x}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(17,x,"")
        PyNative.clock_result(h,result)
    case _:
      IO.die(PyHeap & PyValue,1,"invalid native collection handle")

def PyHost.collection_query(h: PyHeap,op: U32,a: PyValue) -> IO(PyHeap & PyValue):
  match a:
    case VStr{x}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(op,x,"")
        PyNative.collection_bool(h,result)
    case _:
      IO.die(PyHeap & PyValue,1,"invalid native collection handle")
'''
COLLECTION_RUNTIME+=r'''
def PyHost.collection_try_put(h: PyHeap,a: PyValue,b: PyValue) -> IO(PyHeap & PyValue):
  match a b:
    case VStr{x} VStr{y}:
      do IO<PyHeap & PyValue>:
        result : Maybe<&2,String> <- PyNative.scalar(21,x,y)
        PyNative.collection_bool(h,result)
    case _ _:
      IO.die(PyHeap & PyValue,1,"native collection payload must be text")

def PyNative.collection_outcome_ok(value: PyValue) -> PyValue:
  match value:
    case VStr{SCon{Chr{code},rest}}:
      VBool{U32.is_eq(code,49)}
    case _:
      VError{"invalid native collection outcome"}

def PyNative.collection_outcome_payload(value: PyValue) -> PyValue:
  match value:
    case VStr{SCon{Chr{code},rest}}:
      VStr{rest}
    case _:
      VError{"invalid native collection outcome"}
'''
HOST_NAMES.update({'PyHost.collection_try_put','PyHost.collection_new','PyHost.collection_mutate','PyHost.collection_count','PyHost.collection_query'})
