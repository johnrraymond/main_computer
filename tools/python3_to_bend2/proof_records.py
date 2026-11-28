"""Product types lowered to the existing proof IR by scalar projections.

Records are immutable, first-order products of Bool/Nat/earlier records. Every
projection is a real emitted executable function, not an assumed axiom. Calls
are pure and total in the existing supported subset. Original Python functions
are independently executed on the same vectors as the projected functions.
"""
from __future__ import annotations
import ast
import copy
import re
from dataclasses import dataclass
from .proof_system import ProofError, parse, python_evidence, vectors, OutsideDomain

API = 'tools.python3_to_bend2.proof_system'
SCALARS = {'bool', 'Nat'}


def record(cls):
    return dataclass(frozen=True)(cls)


def require(ok, message):
    if not ok:
        raise ProofError('record lowering: '+message)


def name(n):
    require(isinstance(n, ast.Name), 'expected simple name')
    return n.id


def identifier(s):
    require(bool(re.fullmatch('[A-Za-z][A-Za-z0-9_]*', s)) and not s.startswith('project_') and '__' not in s, 'reserved identifier '+s)
    return s


class Products:
    def __init__(self, source):
        self.source = source
        self.tree = ast.parse(source)
        self.records = {}
        self.functions = {}
        self.laws = {}
        self.projections = {}
        self.out = []

    def leaves(self, t, prefix=()):
        if t in SCALARS:
            return [(prefix,t)]
        require(t in self.records, 'unknown type '+t)
        return [(p,u) for f,v in self.records[t] for p,u in self.leaves(v,prefix+(f,))]

    def declare_record(self, n):
        require(not self.functions and not self.laws, 'records must precede functions')
        t=identifier(n.name)
        require(t not in self.records and t not in SCALARS|{'record','theorem','assume','prove'}, 'duplicate record')
        require(not n.bases and not n.keywords and not getattr(n,'type_params',[]) and len(n.decorator_list)==1 and name(n.decorator_list[0])=='record', 'only @record classes without bases supported')
        fields=[]
        for f in n.body:
            require(isinstance(f,ast.AnnAssign) and f.simple==1 and f.value is None, 'records may contain only annotated fields')
            k=identifier(name(f.target)); u=name(f.annotation)
            require(k not in [a for a,b in fields], 'duplicate field')
            self.leaves(u)
            fields.append((k,u))
        require(bool(fields), 'empty record')
        self.records[t]=tuple(fields)
        require(len(self.leaves(t))<=8, 'record exceeds eight scalar fields')

    def scalar_names(self,p,t):
        return [(p if not path else 'project_'+p+'__'+'__'.join(path),u) for path,u in self.leaves(t)]

    def fn_name(self,f,path):
        return f if not path else 'project_'+f+'__'+'__'.join(path)

    def expression(self,n,env):
        # Return a type and ordered scalar AST expressions.
        if isinstance(n,ast.Name):
            require(n.id in env, 'unknown value '+n.id)
            t=env[n.id]
            return t,[ast.Name(id=k,ctx=ast.Load()) for k,u in self.scalar_names(n.id,t)]
        if isinstance(n,ast.Constant):
            require(type(n.value) in (bool,int),'unsupported literal')
            return ('bool' if type(n.value) is bool else 'Nat'),[copy.deepcopy(n)]
        if isinstance(n,ast.Attribute):
            t,parts=self.expression(n.value,env)
            require(t in self.records,'attribute of non-record')
            start=0
            for field,u in self.records[t]:
                count=len(self.leaves(u))
                if field==n.attr: return u,parts[start:start+count]
                start+=count
            raise ProofError('unknown record field '+n.attr)
        if isinstance(n,ast.Call):
            f=name(n.func)
            require(not n.keywords,'keyword calls unsupported')
            if f in self.records:
                params=self.records[f]; result=f; constructor=True
            else:
                require(f in self.functions,'unknown or recursive structured call '+f)
                params,result=self.functions[f]; constructor=False
            require(len(params)==len(n.args),'call arity')
            flat=[]
            for (_,expected),arg in zip(params,n.args):
                actual,values=self.expression(arg,env)
                require(actual==expected,'argument type mismatch')
                flat.extend(values)
            if constructor:return result,flat
            return result,[ast.Call(func=ast.Name(id=self.fn_name(f,path),ctx=ast.Load()),args=copy.deepcopy(flat),keywords=[]) for path,u in self.leaves(result)]
        # All remaining expressions have scalar operands; existing Reader
        # validates operators and literal ranges. Never copy an unchecked AST.
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.Not):
            t,a=self.expression(n.operand,env); require(t=='bool','not requires Bool')
            return 'bool',[ast.UnaryOp(op=ast.Not(),operand=a[0])]
        if isinstance(n,ast.BoolOp) and isinstance(n.op,(ast.And,ast.Or)):
            a=[self.expression(x,env) for x in n.values]; require(all(t=='bool' for t,v in a),'Bool operation')
            return 'bool',[ast.BoolOp(op=copy.deepcopy(n.op),values=[v[0] for t,v in a])]
        if isinstance(n,ast.BinOp) and isinstance(n.op,(ast.Add,ast.Mult)):
            t,a=self.expression(n.left,env); u,b=self.expression(n.right,env); require(t==u=='Nat','arithmetic type')
            return 'Nat',[ast.BinOp(left=a[0],op=copy.deepcopy(n.op),right=b[0])]
        if isinstance(n,ast.Compare) and len(n.ops)==len(n.comparators)==1 and isinstance(n.ops[0],(ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE)):
            t,a=self.expression(n.left,env); u,b=self.expression(n.comparators[0],env)
            require(t==u and t in SCALARS,'compare scalar fields explicitly')
            return 'bool',[ast.Compare(left=a[0],ops=copy.deepcopy(n.ops),comparators=b)]
        raise ProofError('unsupported structured expression '+type(n).__name__)

    def body(self,stmts,env,result,index):
        require(len(stmts)==1,'single return or terminal branch required')
        n=stmts[0]
        if isinstance(n,ast.Return):
            t,v=self.expression(n.value,env); require(t==result,'return type mismatch')
            return [ast.Return(value=v[index])]
        if isinstance(n,ast.If) and n.orelse:
            t,v=self.expression(n.test,env); require(t=='bool','branch must be Bool')
            return [ast.If(test=v[0],body=self.body(n.body,env,result,index),orelse=self.body(n.orelse,env,result,index))]
        raise ProofError('unsupported structured function body')

    def function(self,n):
        f=identifier(n.name); a=n.args
        require(f not in self.functions and f not in self.laws and f not in self.records and f not in SCALARS|{'record','theorem','assume','prove','main'},'duplicate/reserved function')
        require(not (a.posonlyargs or a.kwonlyargs or a.defaults or a.kw_defaults or a.vararg or a.kwarg or getattr(n,'type_params',[])),'unsupported parameters')
        params=tuple((identifier(p.arg),name(p.annotation)) for p in a.args)
        env=dict(params)
        require(len(env)==len(params) and not set(env)&(set(self.records)|set(self.functions)|{'record','theorem','assume','prove','Nat','bool'}),'shadowed parameter')
        flat=[(k,u) for p,t in params for k,u in self.scalar_names(p,t)]
        require(len(flat)<=8 and len(dict(flat))==len(flat),'too many or colliding scalar parameters')
        args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=k,annotation=ast.Name(id=t,ctx=ast.Load())) for k,t in flat],kwonlyargs=[],kw_defaults=[],defaults=[])
        def emit(fn,body,returns,decorators):
            self.out.append(ast.FunctionDef(name=fn,args=copy.deepcopy(args),body=body,decorator_list=decorators,returns=returns,type_comment=None,type_params=[]))
        if n.decorator_list:
            require(len(n.decorator_list)==1 and name(n.decorator_list[0])=='theorem' and (n.returns is None or isinstance(n.returns,ast.Constant) and n.returns.value is None),'structured theorem must use @theorem without induction')
            body=[]
            for s in n.body:
                require(isinstance(s,ast.Expr) and isinstance(s.value,ast.Call) and name(s.value.func) in ('assume','prove') and not s.value.keywords and len(s.value.args)==1,'invalid law body')
                t,v=self.expression(s.value.args[0],env); require(t=='bool','law must be Boolean')
                body.append(ast.Expr(value=ast.Call(func=copy.deepcopy(s.value.func),args=v,keywords=[])))
            emit(f,body,None,[ast.Name(id='theorem',ctx=ast.Load())]);self.laws[f]=params
        else:
            require(not self.laws,'implementation must precede laws')
            result=name(n.returns)
            for i,(path,u) in enumerate(self.leaves(result)):
                fn=self.fn_name(f,path)
                emit(fn,self.body(n.body,env,result,i),ast.Name(id=u,ctx=ast.Load()),[])
                self.projections[fn]=(f,path,params)
            self.functions[f]=(params,result)

    def lower(self):
        seen=False
        for n in self.tree.body:
            if isinstance(n,ast.ImportFrom):
                require(not seen and not self.records and not self.functions and n.module==API and not n.level and all(a.asname is None and a.name in {'Nat','record','theorem','assume','prove'} for a in n.names),'only proof API imports allowed')
                seen=True
            elif isinstance(n,ast.ClassDef): self.declare_record(n)
            elif isinstance(n,ast.FunctionDef): self.function(n)
            else: raise ProofError('unsupported structured declaration '+type(n).__name__)
        require(bool(self.records),'missing record declarations')
        pre=ast.parse('from '+API+' import Nat, theorem, assume, prove').body
        text=ast.unparse(ast.fix_missing_locations(ast.Module(body=pre+self.out,type_ignores=[])))+'\n'
        parse(text) # same scalar proof IR, validation and kernel emitter
        return text

    def check_original(self,lowered,book,samples,laws):
        # All original AST nodes were validated by lower(); execute that exact
        # source with only the known proof API, no unrestricted source imports.
        from . import proof_system as api
        def safe_import(module,*args,**kwargs):
            if module!=API: raise ProofError('unexpected import')
            return api
        env={'__builtins__':{'__import__':safe_import,'__build_class__':__build_class__,'bool':bool},'__name__':'proof_records_input','Nat':int,'record':record,'theorem':api.theorem,'assume':api.assume,'prove':api.prove}
        exec(compile(self.source,'<structured-proof-python>','exec',dont_inherit=True),env)
        def unpack(t,it):
            if t in SCALARS:return next(it)
            return env[t](*(unpack(u,it) for _,u in self.records[t]))
        def arguments(params,values):
            it=iter(values); return [unpack(t,it) for _,t in params]
        for fn,args,value,typ in samples:
            original,path,params=self.projections[fn]
            got=env[original](*arguments(params,args))
            for field in path: got=getattr(got,field)
            require(type(got)==type(value) and got==value,'original/projection mismatch '+fn)
        for law,observed in zip(book.laws,laws):
            checked=skipped=0;bad=[]
            for args in vectors(law.params):
                try:env[law.name](*arguments(self.laws[law.name],args));checked+=1
                except OutsideDomain: skipped+=1
                except AssertionError:bad.append(args)
            require((checked,skipped,bad)==(observed['passed_samples'],observed['excluded_samples'],observed['counterexamples']),'original law mismatch '+law.name)
        return {'records':{t:list(fields) for t,fields in self.records.items()},'projections':{fn:{'original_function':f,'field_path':list(path),'parameters':[[n,t] for n,t in params]} for fn,(f,path,params) in self.projections.items()},'projection_samples':len(samples),'original_laws_compared':len(laws),'proof_scope':'PRODUCT_SCALARIZATION','universal_translation_correctness':'NOT_ESTABLISHED'}


def prepare(source):
    """Return canonical scalar source plus optional product-lowering metadata."""
    if not any(isinstance(n,ast.ClassDef) for n in ast.parse(source).body):
        return source,None
    p=Products(source);lowered=p.lower()
    return lowered,p


def finite_truth_book(book, samples):
    """Generate exact, independently evaluated finite-domain correspondence laws.

    Each table is the Python result over EVERY Boolean input vector. This is
    exhaustive semantic evidence on that finite domain, not sampling over Nat
    or a correctness theorem for the translator itself. The native code and
    these laws use the same projected functions.
    """
    from .proof_system import named, var, literal
    from itertools import product
    by_name={}
    for fn,args,value,t in samples:
        by_name.setdefault(fn,[]).append((args,value))
    text=[]; evidence=[]
    for f in book.functions:
        if not f.params or not all(t=='Bool' for _,t in f.params):continue
        rows=by_name[f.name]
        domain=list(product((False,True),repeat=len(f.params)))
        require([args for args,_ in rows]==domain,'incomplete finite correspondence domain')
        args=[var(n) for n,t in f.params]
        table='proof_oracle_table_'+f.name; law='proof_oracle_law_'+f.name
        text += ['',f'def {table}('+', '.join('+'+n+': Bool' for n in args)+f') -> {f.result}:','  match '+' '.join(args)+':']
        for values,result in rows:
            text += ['    case '+' '.join(map(literal,values))+':','      '+literal(result)]
        text += ['',f'law {law}:']+['  for +'+n+': Bool' for n in args]
        text += ['  {'+named(f.name)+'('+', '.join(args)+') == '+table+'('+', '.join(args)+') : '+f.result+'}',f'def {law}('+', '.join(args)+'):','  match '+' '.join(args)+':']
        for values,result in rows:
            text += ['    case '+' '.join(map(literal,values))+':','      {==}']
        evidence.append({'function':f.name,'law':law,'domain':'ALL_BOOLEAN_INPUT_VECTORS','vectors':len(rows),'result':f.result,'truth_table':[[list(a),v] for a,v in rows]})
    return '\n'.join(text)+'\n' if text else '',evidence
