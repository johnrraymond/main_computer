"""Native arithmetic export linker for the deployed Python source.

This backend specializes closed integer-only call graphs, not whole services.
Inputs are signed decimal integers supplied to one compiled executable at
runtime. Source bodies, default arguments, imported helpers and constant
initializers are read from the real Python modules, never reimplemented as
application-specific arithmetic. The specialization is deliberately limited to
128 decimal digits and total operations. No Python execution in native output.
"""
from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import re
from .integers import BIGINT_BEND
from .declaration_order import reorder_bend_declarations
from .syntax import TranslationError

MAX_INT = 10**128 - 1
CREDIT = 'main_computer.credit_units'
MODELS = 'main_computer.hub_credit_models'
# These are public typed entry contracts, not alternate implementation bodies.
# (module, Python function, required arguments in ABI order)
EXPORTS = {
    'positive_credit_wei': (CREDIT, 'positive_credit_wei', ('value', 'default')),
    'credit_count_to_wei': (CREDIT, 'credit_count_to_wei', ('credits',)),
    'credit_wei_to_whole_credits_floor': (CREDIT, 'credit_wei_to_whole_credits_floor', ('credit_wei',)),
    'credit_wei_product': (CREDIT, 'credit_wei_product', ('tokens','credits_per_token_wei')),
    'positive_int': (MODELS, 'positive_int', ('value','default')),
    'truncate_for_settlement': (MODELS, 'truncate_for_settlement', ('value','bucket_size')),
    'normalize_worker_payout_precision_places': (MODELS, 'normalize_worker_payout_precision_places', ('value',)),
    'worker_payout_bucket_size_for_precision': (MODELS, 'worker_payout_bucket_size_for_precision', ('value',)),
    'truncate_worker_payout_for_precision': (MODELS, 'truncate_worker_payout_for_precision', ('value','precision_places')),
}


def fail(n, why):
    raise TranslationError(f'production integer linker: {why} (line {getattr(n,"lineno",0)})')


@dataclass(frozen=True)
class Value:
    op: str
    kind: str
    args: tuple = ()
    literal: object = None
    low: int | None = None
    high: int | None = None


def lit(v):
    if type(v) is int:
        return Value('literal','int',literal=v,low=v,high=v)
    if type(v) is bool:
        return Value('literal','bool',literal=v)
    if v is None or type(v) is str:
        return Value('literal','other',literal=v)
    raise ValueError('invalid scalar constant')


def bounds(op,a,b):
    x,y,z,w=a.low,a.high,b.low,b.high
    if None in (x,y,z,w): return None,None
    if op=='add': return x+z,y+w
    if op=='sub': return x-w,y-z
    if op=='mul':
        candidates=(x*z,x*w,y*z,y*w);return min(candidates),max(candidates)
    if op=='min':return min(x,z),min(y,w)
    if op=='max':return max(x,z),max(y,w)
    if op=='floordiv' and z>0:
        candidates=(x//z,x//w,y//z,y//w);return min(candidates),max(candidates)
    if op=='mod' and z>0:return 0,w-1
    if op=='pow' and x==y and x>=0 and 0<=z<=w<=256:
        return min(x**z,x**w),max(x**z,x**w)
    if op=='or_default':return min(x,z),max(y,w)
    return None,None


def arithmetic(op,a,b,n):
    if a.kind!='int' or b.kind!='int':fail(n,'integer arithmetic requires exact integer operands')
    if op in ('floordiv','mod') and (b.low is None or b.low<=0):fail(n,'divisor not proved positive')
    if op=='pow' and not (a.low==a.high and a.low is not None and 0<=a.low<=256 and b.low is not None and 0<=b.low<=b.high<=256):fail(n,'exponent not proved in 0..256 or base not a small constant')
    lo,hi=bounds(op,a,b)
    return Value(op,'int',(a,b),low=lo,high=hi)


class Linker:
    def __init__(self, root):
        self.root=Path(root).resolve();self.modules={};self.symbols={};self.active=[];self.used={};self.constants=set();self.steps=0

    def load(self,module):
        if module in self.modules:return self.modules[module]
        if not all(p.isidentifier() for p in module.split('.')):raise ValueError('invalid module name')
        path=(self.root / (module.replace('.','/')+'.py')).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():raise ValueError('unresolved local module '+module)
        source=path.read_bytes();tree=ast.parse(source,filename=str(path))
        bindings={}
        def add(name,node):
            if name in bindings:bindings[name]=None
            else:bindings[name]=node
        for n in tree.body:
            if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)):add(n.name,n)
            elif isinstance(n,ast.Assign):
                for t in n.targets:
                    if isinstance(t,ast.Name):add(t.id,n)
            elif isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name):add(n.target.id,n)
            elif isinstance(n,ast.ImportFrom) and n.module and not n.level:
                for a in n.names:add(a.asname or a.name,('import',n.module,a.name))
            elif isinstance(n,ast.Import):
                for a in n.names:add(a.asname or a.name.split('.')[0],None)
        self.modules[module]=(path,source,tree,bindings)
        return self.modules[module]

    def resolve(self,module,name,n):
        seen=set()
        while True:
            if (module,name) in seen:fail(n,'cyclic imported binding')
            seen.add((module,name));_,_,_,bindings=self.load(module)
            node=bindings.get(name)
            if isinstance(node,tuple):_,module,name=node;continue
            if node is None:fail(n,'unresolved or ambiguous global '+module+'.'+name)
            return module,name,node

    def remember(self,module,name,node):
        path,source,_,_=self.load(module)
        self.used[(module,name)]={'path':path.relative_to(self.root).as_posix(),'symbol':name,'line':node.lineno,'end_line':node.end_lineno,
            'ast_sha256':hashlib.sha256(ast.dump(node,include_attributes=False).encode()).hexdigest(),
            'file_sha256':hashlib.sha256(source).hexdigest()}

    def tick(self,n):
        self.steps+=1
        if self.steps>10000:fail(n,'specialization expansion exceeds budget')

    def constant(self,module,name,node):
        key=(module,name)
        if key in self.constants:fail(node,'cyclic constant')
        self.constants.add(key);self.remember(module,name,node)
        try:
            if isinstance(node,ast.Assign) and len(node.targets)==1 and isinstance(node.targets[0],ast.Name):value=node.value
            elif isinstance(node,ast.AnnAssign) and node.value is not None:value=node.value
            else:fail(node,'not a supported read-only initializer')
            v=self.expr(value,{},module,set())
            # Evaluate only closed, validated integer IR, not Python source.
            if v.kind!='int':fail(node,'integer constant required')
            return lit(evaluate(v,{}))
        finally:self.constants.remove(key)

    def expr(self,n,env,module,locals_):
        self.tick(n)
        if isinstance(n,ast.Constant) and (type(n.value) in (int,bool,str) or n.value is None):return lit(n.value)
        if isinstance(n,ast.Name):
            if n.id in env:return env[n.id]
            if n.id in locals_:fail(n,'unbound local '+n.id)
            mod,name,node=self.resolve(module,n.id,n);return self.constant(mod,name,node)
        if isinstance(n,ast.Tuple):return Value('tuple','tuple',tuple(self.expr(x,env,module,locals_) for x in n.elts))
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.USub):return arithmetic('sub',lit(0),self.expr(n.operand,env,module,locals_),n)
        if isinstance(n,ast.BinOp):
            op={ast.Add:'add',ast.Sub:'sub',ast.Mult:'mul',ast.FloorDiv:'floordiv',ast.Mod:'mod',ast.Pow:'pow'}.get(type(n.op))
            if op is None:fail(n,'unsupported binary operator')
            return arithmetic(op,self.expr(n.left,env,module,locals_),self.expr(n.right,env,module,locals_),n)
        if isinstance(n,ast.Compare) and len(n.ops)==1:
            a=self.expr(n.left,env,module,locals_);b=self.expr(n.comparators[0],env,module,locals_)
            op={ast.Eq:'eq',ast.NotEq:'ne',ast.Is:'is',ast.IsNot:'isnot',ast.Lt:'lt',ast.LtE:'le',ast.Gt:'gt',ast.GtE:'ge'}.get(type(n.ops[0]))
            if op is None:fail(n,'unsupported comparison')
            if a.kind==b.kind=='int' and op not in ('is','isnot'):return Value(op,'bool',(a,b))
            if op in ('is','isnot') and ((a.kind=='other' and a.literal is None) or (b.kind=='other' and b.literal is None)):
                eq=a.kind==b.kind=='other' and a.literal is b.literal
                return lit(eq if op=='is' else not eq)
            if op in ('eq','ne') and 'other' in (a.kind,b.kind):
                eq=a.kind==b.kind=='other' and a.literal==b.literal
                return lit(eq if op=='eq' else not eq)
            fail(n,'unsupported comparison types')
        if isinstance(n,ast.BoolOp):
            # Python returns operands from `or`, not a coerced Boolean.
            v=self.expr(n.values[0],env,module,locals_)
            for item in n.values[1:]:
                if v.op=='literal' and v.kind=='bool':
                    if (isinstance(n.op,ast.Or) and v.literal) or (isinstance(n.op,ast.And) and not v.literal):return v
                    v=self.expr(item,env,module,locals_);continue
                other=self.expr(item,env,module,locals_)
                if isinstance(n.op,ast.Or) and v.kind==other.kind=='int':v=arithmetic('or_default',v,other,n)
                elif v.kind==other.kind=='bool':v=Value('or' if isinstance(n.op,ast.Or) else 'and','bool',(v,other))
                else:fail(n,'unsupported Boolean operands')
            return v
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name):
            name=n.func.id
            if name in ('int','max','min'):
                if name in locals_ or name in self.load(module)[3]:fail(n,'shadowed builtin '+name)
                if n.keywords:fail(n,'builtin keywords unsupported')
                if name=='int' and len(n.args)==1:
                    arg=n.args[0]
                    # int(str(x).strip()) is identity only on exact bounded ints.
                    if (isinstance(arg,ast.Call) and not arg.args and not arg.keywords and isinstance(arg.func,ast.Attribute) and arg.func.attr=='strip'
                        and isinstance(arg.func.value,ast.Call) and isinstance(arg.func.value.func,ast.Name) and arg.func.value.func.id=='str'
                        and len(arg.func.value.args)==1 and not arg.func.value.keywords and 'str' not in locals_ and 'str' not in self.load(module)[3]):
                        v=self.expr(arg.func.value.args[0],env,module,locals_)
                        if v.kind!='int' or v.low is None or v.high is None or max(abs(v.low),abs(v.high))>MAX_INT:fail(n,'decimal conversion outside integer specialization')
                        return v
                    v=self.expr(arg,env,module,locals_)
                    if v.kind=='int':return v
                    fail(n,'int conversion not proved total')
                if name in ('max','min') and len(n.args)==2:return arithmetic(name,*(self.expr(x,env,module,locals_) for x in n.args),n)
                fail(n,'unsupported builtin arity')
            if name in locals_:fail(n,'dynamic local call')
            mod,name,node=self.resolve(module,name,n)
            args=[self.expr(x,env,module,locals_) for x in n.args]
            kw={}
            for x in n.keywords:
                if x.arg is None or x.arg in kw:fail(x,'dynamic or duplicate keyword')
                kw[x.arg]=self.expr(x.value,env,module,locals_)
            return self.invoke(mod,name,node,args,kw)
        fail(n,'unsupported expression '+type(n).__name__)

    def assign(self,n,v,env):
        if isinstance(n,ast.Name):env[n.id]=v;return
        if isinstance(n,ast.Tuple) and v.kind=='tuple' and len(n.elts)==len(v.args) and all(isinstance(x,ast.Name) for x in n.elts):
            for x,a in zip(n.elts,v.args):env[x.id]=a
            return
        fail(n,'unsupported assignment target')

    def suite(self,stmts,env,module,locals_):
        for index,n in enumerate(stmts):
            self.tick(n)
            if isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and type(n.value.value) is str:continue
            if isinstance(n,ast.Assign) and len(n.targets)==1:
                self.assign(n.targets[0],self.expr(n.value,env,module,locals_),env);continue
            if isinstance(n,ast.Try):
                # Only a single exact-int conversion assignment is guaranteed
                # not to enter the handler for this specialized domain.
                if (n.orelse or n.finalbody or len(n.body)!=1 or len(n.handlers)!=1 or not isinstance(n.body[0],ast.Assign) or len(n.body[0].targets)!=1
                    or not isinstance(n.body[0].value,ast.Call) or not isinstance(n.body[0].value.func,ast.Name) or n.body[0].value.func.id!='int'):
                    fail(n,'general exception control flow requires another backend')
                h=n.handlers[0]
                if h.name is not None or not isinstance(h.type,ast.Tuple) or [x.id if isinstance(x,ast.Name) else '' for x in h.type.elts]!=['TypeError','ValueError']:
                    fail(n,'unexpected conversion exception contract')
                v=self.expr(n.body[0].value,env,module,locals_);self.assign(n.body[0].targets[0],v,env);continue
            if isinstance(n,ast.If):
                test=self.expr(n.test,env,module,locals_)
                if test.kind!='bool':fail(n,'non-Boolean branch')
                tail=stmts[index+1:]
                if test.op=='literal':return self.suite((n.body if test.literal else n.orelse)+tail,dict(env),module,locals_)
                yes=self.suite(n.body+tail,dict(env),module,locals_);no=self.suite(n.orelse+tail,dict(env),module,locals_)
                return select(test,yes,no,n)
            if isinstance(n,ast.Return) and n.value is not None:return self.expr(n.value,env,module,locals_)
            fail(n,'unsupported statement '+type(n).__name__)
        fail(stmts[-1] if stmts else ast.Module(),'missing return')

    def invoke(self,module,name,node,args,kw):
        key=(module,name)
        if key in self.active or len(self.active)>=32:fail(node,'recursive call graph')
        if not isinstance(node,ast.FunctionDef) or node.decorator_list:fail(node,'only undecorated synchronous functions')
        if node.args.vararg or node.args.kwarg or node.args.posonlyargs:fail(node,'dynamic function signature')
        ps=node.args.args;ks=node.args.kwonlyargs;names=[x.arg for x in (*ps,*ks)]
        if len(args)>len(ps) or set(kw)-set(names) or any(p.arg in kw for p in ps[:len(args)]):fail(node,'call binding mismatch')
        env=dict(zip((p.arg for p in ps),args));env.update(kw)
        defaults={p.arg:d for p,d in zip(ps[len(ps)-len(node.args.defaults):],node.args.defaults)}
        defaults.update({p.arg:d for p,d in zip(ks,node.args.kw_defaults) if d is not None})
        for p in names:
            if p not in env:
                d=defaults.get(p)
                if not isinstance(d,ast.Constant):fail(node,'missing or effectful default')
                env[p]=lit(d.value)
        # Reject scope/dynamic-definition constructs even in an unselected branch.
        forbidden=(ast.Global,ast.Nonlocal,ast.Import,ast.ImportFrom,ast.Lambda,ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef,ast.Yield,ast.YieldFrom,ast.NamedExpr)
        for stmt in node.body:
            if any(isinstance(x,forbidden) for x in ast.walk(stmt)):fail(node,'unsupported function scope')
        locals_=set(names)|{x.id for stmt in node.body for x in ast.walk(stmt) if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store)}
        self.remember(module,name,node);self.active.append(key)
        try:return self.suite(node.body,env,module,locals_)
        finally:self.active.pop()

    def compile(self,exports=EXPORTS):
        result={}
        for name,(module,symbol,parameters) in exports.items():
            if not re.fullmatch(r'[a-z][a-z0-9_]*',name) or not 1<=len(parameters)<=2 or len(set(parameters))!=len(parameters):raise ValueError('invalid ABI entry')
            m,s,n=self.resolve(module,symbol,ast.Module());variables=[Value('var','int',literal=v,low=-MAX_INT,high=MAX_INT) for v in ('a','b')[:len(parameters)]]
            # ABI names are explicit; positional/keyword-only binding is from source.
            if not isinstance(n,ast.FunctionDef):fail(n,'not a function')
            positional=[];keywords={}
            for p,v in zip(parameters,variables):
                if len(positional)<len(n.args.args) and p==n.args.args[len(positional)].arg:positional.append(v)
                else:keywords[p]=v
            expr=self.invoke(m,s,n,positional,keywords)
            if expr.kind!='int' and not (expr.kind=='tuple' and all(v.kind=='int' for v in expr.args)):fail(n,'ABI return must be integer or flat integer tuple')
            result[name]=(len(parameters),expr)
        return result


def select(test,a,b,n):
    if a.kind!=b.kind:fail(n,'branch return type mismatch')
    if a.kind=='tuple':
        if len(a.args)!=len(b.args):fail(n,'branch tuple size mismatch')
        return Value('tuple','tuple',tuple(select(test,x,y,n) for x,y in zip(a.args,b.args)))
    if a.kind not in ('int','bool'):fail(n,'unsupported branch return')
    lo=min(a.low,b.low) if a.low is not None and b.low is not None else None
    hi=max(a.high,b.high) if a.high is not None and b.high is not None else None
    return Value('select',a.kind,(test,a,b),low=lo,high=hi)


def evaluate(v,env):
    if v.op=='literal':return v.literal
    if v.op=='var':return env[v.literal]
    if v.op=='tuple':return tuple(evaluate(x,env) for x in v.args)
    if v.op=='select':return evaluate(v.args[1 if evaluate(v.args[0],env) else 2],env)
    a,b=(evaluate(x,env) for x in v.args)
    return {'add':lambda:a+b,'sub':lambda:a-b,'mul':lambda:a*b,'floordiv':lambda:a//b,'mod':lambda:a%b,'pow':lambda:a**b,'min':lambda:min(a,b),'max':lambda:max(a,b),'or_default':lambda:a or b,'eq':lambda:a==b,'ne':lambda:a!=b,'lt':lambda:a<b,'le':lambda:a<=b,'gt':lambda:a>b,'ge':lambda:a>=b,'or':lambda:a or b,'and':lambda:a and b}[v.op]()


def integer(v):
    return ('PyInt.negative' if v<0 else 'PyInt.positive')+'('+('['+', '.join(str(int(c)) for c in str(abs(v))[::-1])+']' if v else 'Nil{}')+')'


def bend_expr(v):
    if v.op=='literal':
        if v.kind=='int':return integer(v.literal)
        if v.kind=='bool':return 'True{}' if v.literal else 'False{}'
        raise ValueError('noninteger literal escaped specialization')
    if v.op=='var':return v.literal
    f={'add':'PyInt.add','sub':'PyInt.sub','mul':'PyInt.mul','floordiv':'PyInt.floordiv','mod':'PyInt.mod','pow':'ProdInt.pow','min':'ProdInt.min','max':'ProdInt.max','or_default':'ProdInt.or_default','eq':'PyInt.is_eq','ne':'PyInt.is_ne','lt':'PyInt.is_lt','le':'PyInt.is_le','gt':'PyInt.is_gt','ge':'PyInt.is_ge','or':'Bool.or','and':'Bool.and','select':'ProdInt.select' if v.kind=='int' else 'ProdInt.select_bool'}[v.op]
    return f+'('+', '.join(bend_expr(x) for x in v.args)+')'


def render(v):
    if v.kind=='int':return 'PyInt.show('+bend_expr(v)+')'
    return '"[" ++ '+' ++ "," ++ '.join('PyInt.show('+bend_expr(x)+')' for x in v.args)+' ++ "]"'


RUNTIME = r'''
def ProdInt.select(flag: Bool, yes: PyInt, no: PyInt) -> PyInt:
  match flag:
    case True{}:
      yes
    case False{}:
      no

def ProdInt.select_bool(flag: Bool, yes: Bool, no: Bool) -> Bool:
  match flag:
    case True{}:
      yes
    case False{}:
      no

def ProdInt.max(+a: PyInt, +b: PyInt) -> PyInt:
  ProdInt.select(PyInt.is_ge(a,b),a,b)

def ProdInt.min(+a: PyInt, +b: PyInt) -> PyInt:
  ProdInt.select(PyInt.is_le(a,b),a,b)

def ProdInt.or_default(+a: PyInt,b: PyInt) -> PyInt:
  ProdInt.select(PyInt.is_eq(a,PyPos{Nil{}}),b,a)

@unsafe def ProdInt.pow(+base: PyInt,+exponent: PyInt) -> PyInt:
  ProdInt.pow_step(PyInt.is_eq(exponent,PyPos{Nil{}}),base,exponent)

@unsafe def ProdInt.pow_step(zero: Bool,+base: PyInt,exponent: PyInt) -> PyInt:
  match zero:
    case True{}:
      PyPos{[1]}
    case False{}:
      PyInt.mul(base,ProdInt.pow(base,PyInt.sub(exponent,PyPos{[1]})))

def ProdInt.digit(+c: U32) -> Bool:
  Bool.and(U32.is_ge(c,48),U32.is_le(c,57))

@unsafe def ProdInt.digits(text: String,acc: List<&2,U32>) -> Maybe<&2,List<&2,U32>>:
  match text:
    case SNil{}:
      Some{PyMag.norm(acc)}
    case SCon{Chr{+c},rest}:
      ProdInt.digits_step(ProdInt.digit(c),c,rest,acc)

@unsafe def ProdInt.digits_step(valid: Bool,c: U32,rest: String,acc: List<&2,U32>) -> Maybe<&2,List<&2,U32>>:
  match valid:
    case True{}:
      ProdInt.digits(rest,(c - 48 : U32) <> acc)
    case False{}:
      None{}

def ProdInt.finish(parsed: Maybe<&2,List<&2,U32>>, negative: Bool) -> Maybe<&2,PyInt>:
  match parsed negative:
    case Some{digits} True{}:
      Some{PyInt.negative(digits)}
    case Some{digits} False{}:
      Some{PyInt.positive(digits)}
    case None{} _:
      None{}

def ProdInt.unsigned(+text: String,negative: Bool) -> Maybe<&2,PyInt>:
  ProdInt.unsigned_step(Bool.and(Nat.is_ne(String.length(text),0n),Nat.is_le(String.length(text),128n)),text,negative)

def ProdInt.unsigned_step(valid: Bool,text: String,negative: Bool) -> Maybe<&2,PyInt>:
  match valid:
    case True{}:
      ProdInt.finish(ProdInt.digits(text,Nil{}),negative)
    case False{}:
      None{}

def ProdInt.parse(text: String) -> Maybe<&2,PyInt>:
  match text:
    case SCon{Chr{45},rest}:
      ProdInt.unsigned(rest,True{})
    case SCon{Chr{43},rest}:
      ProdInt.unsigned(rest,False{})
    case SNil{}:
      None{}
    case SCon{Chr{c},rest}:
      ProdInt.unsigned(SCon{Chr{c},rest},False{})

def ProdInt.required(parsed: Maybe<&2,PyInt>) -> IO(PyInt):
  match parsed:
    case Some{value}:
      IO.pure(PyInt,value)
    case None{}:
      IO.die(PyInt,1,"invalid integer input")

def ProdInt.environment(result: Result<&1,&1,U32 & String,String>) -> IO(String):
  match result:
    case Done{value}:
      IO.pure(String,value)
    case Fail{err}:
      IO.die(String,1,"missing integer export input")

def ProdInt.read(name: String) -> IO(String):
  do IO<String>:
    result : Result<&1,&1,U32 & String,String> <- IO.get_env(name)
    value : String <- ProdInt.environment(result)
    return value

def ProdInt.read_int(name: String) -> IO(PyInt):
  do IO<PyInt>:
    text : String <- ProdInt.read(name)
    result : PyInt <- ProdInt.required(ProdInt.parse(text))
    return result
'''


REVIEWED_MODULES = {
    CREDIT: '59a6e920c0784ad98d0879a00593e45160638ba6584ac54eb2c1d95168421faf',
    MODELS: 'e9f1e994456d739dbb6ddb614d969d84490b3d0ea889dcf1e00f88fe24a22f85',
}


def compile_exports(root, exports=EXPORTS):
    linker=Linker(root)
    # The standalone ABI specializes functions from these reviewed source files;
    # arbitrary module initialization/monkey patching is not translated.
    for module, expected in REVIEWED_MODULES.items():
        _, raw, _, _ = linker.load(module)
        if hashlib.sha256(raw.replace(b'\r\n',b'\n')).hexdigest()!=expected:
            raise TranslationError('reviewed integer ABI source drift: '+module)
    compiled=linker.compile(exports)
    source=['import Base',BIGINT_BEND,RUNTIME]
    names=list(compiled)
    for i,(name,(arity,v)) in enumerate(compiled.items()):
        args=', '.join('+'+x+': PyInt' for x in ('a','b')[:arity]);vals=', '.join(('a','b')[:arity])
        source.append(f'def HubExport.{name}({args}) -> String:\n  {render(v)}')
        fallback=f'HubExport.dispatch_{i+1}(operation,a,b)' if i+1<len(names) else 'IO.die(Unit,1,"unknown integer export")'
        source.append(f'''def HubExport.dispatch_{i}(+operation: String,+a: PyInt,+b: PyInt) -> IO(Unit):
  HubExport.dispatch_case_{i}(String.eq(operation,"{name}"),operation,a,b)

def HubExport.dispatch_case_{i}(found: Bool,operation: String,a: PyInt,b: PyInt) -> IO(Unit):
  match found:
    case True{{}}:
      IO.write(HubExport.{name}({vals}) ++ "\\n")
    case False{{}}:
      {fallback}''')
    source.append('''def main() -> IO(Unit):
  do IO<Unit>:
    operation : String <- ProdInt.read("PY_BEND_EXPORT")
    a : PyInt <- ProdInt.read_int("PY_BEND_A")
    b : PyInt <- ProdInt.read_int("PY_BEND_B")
    HubExport.dispatch_0(operation,a,b)''')
    code=reorder_bend_declarations('\n\n'.join(source)+'\n')
    meta={'scope':'ACTUAL_SOURCE_INTEGER_ABI_ONLY','input_domain':'exact signed int, at most 128 decimal digits','linked_symbols':list(linker.used.values()),'exports':list(compiled),
          'reviewed_module_lf_sha256':dict(REVIEWED_MODULES),'source_sha256':hashlib.sha256(code.encode()).hexdigest(),'whole_service_proof':'NOT_ESTABLISHED','integer_runtime_proof':'NOT_ESTABLISHED'}
    return code,compiled,meta
