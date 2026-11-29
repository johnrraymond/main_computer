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

MODULES=collections.MODULES | frozenset({'hashlib','base64','secrets','time','argparse'})
FOREIGN='__pyhost_scalar'
# result type, arity. Integer arguments are converted to decimal only for nonce.
OPS={1:('str',2),2:('int',0),3:('int',0),4:('str',1),5:('str',1),6:('str',1),7:('str',1),8:('str',1),9:('str',2),10:('int',2)}
OPS.update(collections.OPS)
ROOT=Path(__file__).parent


def uses_scalar(tree):
    imports={a.asname or a.name:a.name for n in ast.walk(tree) if isinstance(n,ast.Import) for a in n.names}
    return any(isinstance(n,ast.ImportFrom) and n.module in collections.MODULES for n in ast.walk(tree)) or bool(set(imports.values()) & MODULES) or any(member(n,imports,'os','getenv') for n in ast.walk(tree))


def assets(code):
    if 'def PyNative.scalar(' not in code:return {}
    template=(ROOT/'native_scalar_effects.c').read_text(encoding='utf8')
    for marker,name in [('/* PY3_PACKED_BYTES */','bakeoff_primitives.h'),('/* PY3_SCALAR_RUNTIME */','native_scalar_runtime.h')]:
        if template.count(marker)!=1:raise ValueError('missing native runtime marker '+marker)
        template=template.replace(marker,(ROOT/name).read_text(encoding='utf8'))
    for name in ('native_queue_bridge.h','native_queue.h'):
        marker='#include "'+name+'"'
        if template.count(marker)!=1:raise ValueError('missing native collection runtime marker '+name)
        template=template.replace(marker,(ROOT/name).read_text(encoding='utf8'))
    return {'native_scalar_effects.c':template.encode(),'native_scalar_effects.js':b'// Native Linux only; no JavaScript registration.\n'}


def member(node,aliases,module,attr):
    return isinstance(node,ast.Attribute) and node.attr==attr and isinstance(node.value,ast.Name) and aliases.get(node.value.id)==module


def encoding(call,method,allowed):
    return (isinstance(call,ast.Call) and isinstance(call.func,ast.Attribute) and call.func.attr==method
            and not call.keywords and len(call.args)==1 and isinstance(call.args[0],ast.Constant) and call.args[0].value in allowed)


def recognize(node,aliases):
    """Return opcode and unmodified argument ASTs, or None. No evaluation."""
    f=node.func
    if member(f,aliases,'os','getenv') and len(node.args)==2 and not node.keywords:return 1,node.args
    for name,op in [('monotonic_ns',2),('time_ns',3)]:
        if member(f,aliases,'time',name) and not node.args and not node.keywords:return op,[]
    if member(f,aliases,'secrets','token_urlsafe') and len(node.args)==1 and not node.keywords:return 4,node.args
    if isinstance(f,ast.Attribute) and f.attr=='hexdigest' and not node.args and not node.keywords:
        inner=f.value
        if isinstance(inner,ast.Call) and member(inner.func,aliases,'hashlib','sha256') and len(inner.args)==1 and not inner.keywords:
            data=inner.args[0]
            if encoding(data,'encode',{'ascii','utf-8'}):return 5,[data.func.value]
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
HOST_NAMES={'PyHost.scalar_text','PyHost.scalar_nonce','PyHost.scalar_clock','PyHost.scalar_arg_int'}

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
