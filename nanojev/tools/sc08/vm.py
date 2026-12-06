"""Closed interpreter for bounded JSON-valued Python-subset programs.
No eval, exec, import, host attributes, file handles, or Python objects in guest data.
Not an OS security boundary; generated programs only run through these semantics.
"""
import ast
import time
import operator

class GuestError(Exception): pass
class Limit(GuestError): pass
class Return(Exception):
    def __init__(self, value): self.value = value
class Break(Exception): pass
class Continue(Exception): pass

MAX_LIST = 2048
MAX_INT = (1 << 63) - 1
MAX_STRING = 4096

def clone(v, depth=0, remaining=None):
    if remaining is None: remaining = [24000]
    remaining[0] -= 1
    if depth > 20 or remaining[0] < 0: raise Limit('guest data size/depth')
    if v is None or type(v) is bool: return v
    if type(v) is int:
        if abs(v) > MAX_INT: raise Limit('integer magnitude')
        return v
    if type(v) is str:
        if len(v) > MAX_STRING: raise Limit('string length')
        return v
    if type(v) in (list, tuple):
        if len(v) > MAX_LIST: raise Limit('sequence length')
        return [clone(x, depth+1, remaining) for x in v]
    if type(v) is dict:
        if len(v) > MAX_LIST or any(type(k) not in (str,int) for k in v): raise Limit('mapping size/key')
        return {k:clone(x, depth+1, remaining) for k,x in v.items()}
    raise GuestError('non-JSON guest value')

BIN = {ast.Add:operator.add, ast.Sub:operator.sub, ast.Mult:operator.mul, ast.FloorDiv:operator.floordiv, ast.Mod:operator.mod, ast.BitXor:operator.xor, ast.BitAnd:operator.and_, ast.BitOr:operator.or_, ast.LShift:operator.lshift, ast.RShift:operator.rshift}
CMP = {ast.Eq:operator.eq,ast.NotEq:operator.ne,ast.Lt:operator.lt,ast.LtE:operator.le,ast.Gt:operator.gt,ast.GtE:operator.ge,ast.In:lambda a,b:a in b,ast.NotIn:lambda a,b:a not in b}
ALLOWED = (ast.Module,ast.FunctionDef,ast.arguments,ast.arg,ast.Return,ast.Assign,ast.AugAssign,ast.Expr,ast.If,ast.For,ast.While,ast.Break,ast.Continue,ast.Pass,ast.Name,ast.Load,ast.Store,ast.Constant,ast.List,ast.Tuple,ast.Dict,ast.Subscript,ast.Slice,ast.BinOp,ast.UnaryOp,ast.BoolOp,ast.Compare,ast.IfExp,ast.Call,ast.And,ast.Or,ast.Not,ast.USub,ast.UAdd,ast.Invert,*BIN,*CMP)

def bounded_range(*args):
    r = range(*args)
    if len(r)>MAX_LIST: raise Limit('range length')
    return list(r)

def bounded_list(x): return clone(list(x))
BUILTINS = {'range':bounded_range,'len':len,'sum':sum,'min':min,'max':max,'abs':abs,'sorted':sorted,'reversed':lambda x:list(reversed(x)), 'enumerate':lambda x:[list(p) for p in enumerate(x)],'zip':lambda *xs:[list(p) for p in zip(*xs)],'all':all,'any':any,'int':int,'bool':bool,'list':bounded_list,'str':str,'divmod':lambda a,b:list(divmod(a,b))}

class Meter:
    def __init__(self, fuel, seconds): self.fuel=fuel; self.initial=fuel; self.deadline=time.monotonic()+seconds
    def use(self,n=1):
        self.fuel-=n
        if self.fuel<0: raise Limit('instruction budget exhausted')
        if time.monotonic()>self.deadline: raise Limit('wall budget exhausted')
    @property
    def spent(self): return self.initial-self.fuel

class Program:
    def __init__(self, source, required):
        if not isinstance(source,str) or len(source)>24000: raise GuestError('source length')
        tree=ast.parse(source)
        nodes=list(ast.walk(tree))
        if len(nodes)>3500: raise Limit('AST size')
        for n in nodes:
            if not isinstance(n,ALLOWED): raise GuestError(f'unsupported syntax {type(n).__name__} line {getattr(n,"lineno",0)}')
            if isinstance(n,ast.Name) and n.id.startswith('_'): raise GuestError('private name')
            if isinstance(n,ast.Call) and (not isinstance(n.func,ast.Name) or n.keywords): raise GuestError('only positional direct calls')
            if isinstance(n,ast.FunctionDef) and (n.decorator_list or n.returns or n.args.defaults or n.args.posonlyargs or n.args.kwonlyargs or n.args.vararg or n.args.kwarg or any(a.annotation for a in n.args.args)): raise GuestError('plain function signatures only')
        self.functions={}
        for n in tree.body:
            if not isinstance(n,ast.FunctionDef): raise GuestError('top-level functions only')
            if n.name.startswith('_') or n.name in BUILTINS or n.name in self.functions or n.name in ('legal','transition','value','won'): raise GuestError('reserved/duplicate function')
            self.functions[n.name]=n
        for name,arity in required.items():
            if name not in self.functions or len(self.functions[name].args.args)!=arity: raise GuestError(f'expected {name}/{arity}')
    def call(self,name,args,meter,externals=None):
        return clone(self._call(name,clone(args),meter,externals or {},0))
    def _call(self,name,args,m,ext,depth):
        m.use()
        if depth>16: raise Limit('call depth')
        if name in ext:
            return clone(ext[name](*clone(args)))
        if name in BUILTINS:
            m.use(sum(len(x) if isinstance(x,(list,dict,str)) else 1 for x in args))
            return clone(BUILTINS[name](*args))
        f=self.functions.get(name)
        if f is None or len(args)!=len(f.args.args): raise GuestError(f'unknown function or arity: {name}')
        env={a.arg:v for a,v in zip(f.args.args,args)}
        try: self.block(f.body,env,m,ext,depth)
        except Return as r: return r.value
        return None
    def bin(self,op,a,b,m):
        m.use()
        if isinstance(op,(ast.LShift,ast.RShift)) and (type(b)!=int or not 0<=b<=63): raise Limit('shift size')
        if isinstance(op,ast.Mult):
            if isinstance(a,(list,str)) and type(b)==int and len(a)*max(b,0)>MAX_LIST: raise Limit('repetition')
            if isinstance(b,(list,str)) and type(a)==int and len(b)*max(a,0)>MAX_LIST: raise Limit('repetition')
        if isinstance(op,ast.Add) and type(a)==type(b) and isinstance(a,(list,str)) and len(a)+len(b)>MAX_LIST: raise Limit('concatenation')
        return clone(BIN[type(op)](a,b))
    def expr(self,n,e,m,x,d):
        m.use()
        ev=lambda v:self.expr(v,e,m,x,d)
        if isinstance(n,ast.Constant): return clone(n.value)
        if isinstance(n,ast.Name):
            if n.id not in e: raise GuestError('unknown variable '+n.id)
            return e[n.id]
        if isinstance(n,(ast.List,ast.Tuple)): return [ev(v) for v in n.elts]
        if isinstance(n,ast.Dict): return {ev(k):ev(v) for k,v in zip(n.keys,n.values)}
        if isinstance(n,ast.Slice): return slice(ev(n.lower) if n.lower else None,ev(n.upper) if n.upper else None,ev(n.step) if n.step else None)
        if isinstance(n,ast.Subscript): return ev(n.value)[ev(n.slice)]
        if isinstance(n,ast.BinOp): return self.bin(n.op,ev(n.left),ev(n.right),m)
        if isinstance(n,ast.UnaryOp):
            v=ev(n.operand); return clone({ast.Not:operator.not_,ast.USub:operator.neg,ast.UAdd:operator.pos,ast.Invert:operator.invert}[type(n.op)](v))
        if isinstance(n,ast.BoolOp):
            for node in n.values:
                v=ev(node)
                if isinstance(n.op,ast.And) and not v or isinstance(n.op,ast.Or) and v: return v
            return v
        if isinstance(n,ast.Compare):
            a=ev(n.left)
            for op,bn in zip(n.ops,n.comparators):
                b=ev(bn)
                if not CMP[type(op)](a,b): return False
                a=b
            return True
        if isinstance(n,ast.IfExp): return ev(n.body if ev(n.test) else n.orelse)
        if isinstance(n,ast.Call): return self._call(n.func.id,[ev(a) for a in n.args],m,x,d+1)
        raise GuestError('unsupported expression '+type(n).__name__)
    def assign(self,n,v,e,m,x,d):
        # Copy every assignment: no alias cycles or unbounded shared structures.
        v=clone(v)
        if isinstance(n,ast.Name): e[n.id]=v
        elif isinstance(n,(ast.Tuple,ast.List)):
            if len(n.elts)!=len(v): raise GuestError('unpacking arity')
            for t,y in zip(n.elts,v): self.assign(t,y,e,m,x,d)
        elif isinstance(n,ast.Subscript):
            a=self.expr(n.value,e,m,x,d); k=self.expr(n.slice,e,m,x,d)
            if type(a) not in (dict,list) or isinstance(k,slice): raise GuestError('subscript assignment')
            if type(a)==dict and len(a)>=MAX_LIST and k not in a: raise Limit('mapping length')
            a[k]=v
        else: raise GuestError('unsupported assignment')
    def block(self,body,e,m,x,d):
        for n in body:
            m.use(); ev=lambda v:self.expr(v,e,m,x,d)
            if isinstance(n,ast.Return): raise Return(ev(n.value) if n.value else None)
            if isinstance(n,ast.Assign):
                v=ev(n.value)
                for t in n.targets: self.assign(t,v,e,m,x,d)
            elif isinstance(n,ast.AugAssign): self.assign(n.target,self.bin(n.op,ev(n.target),ev(n.value),m),e,m,x,d)
            elif isinstance(n,ast.Expr): ev(n.value)
            elif isinstance(n,ast.If): self.block(n.body if ev(n.test) else n.orelse,e,m,x,d)
            elif isinstance(n,(ast.For,ast.While)):
                seq=iter(clone(ev(n.iter))) if isinstance(n,ast.For) else None
                while True:
                    m.use()
                    if seq is not None:
                        try: v=next(seq)
                        except StopIteration: self.block(n.orelse,e,m,x,d); break
                        self.assign(n.target,v,e,m,x,d)
                    elif not ev(n.test): self.block(n.orelse,e,m,x,d); break
                    try: self.block(n.body,e,m,x,d)
                    except Break: break
                    except Continue: continue
            elif isinstance(n,ast.Break): raise Break()
            elif isinstance(n,ast.Continue): raise Continue()
            elif isinstance(n,ast.Pass): pass
            else: raise GuestError('unsupported statement '+type(n).__name__)
