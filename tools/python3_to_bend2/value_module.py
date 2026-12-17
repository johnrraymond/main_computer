"""Native Bend lowering for closed immutable Python value modules.

Application control flow is generated as Bend functions (not an interpreter
or a Python callback). All definitions are emitted. The supported ABI is
None/bool/int/str/list/tuple/set/dict; no object identity except singletons,
mutation, reflection, arbitrary repr, generator escape, or foreign effects.
Literal defaults and direct keyword calls preserve evaluation order. Numeric
modules can opt into native scalar integer/text and finite Decimal operations
(default context only; unsupported operands fail closed). Exception outcomes
expose kind/message but not traceback/identity. Only literal regular-expression concatenations of characters/ranges and
bounded repetitions are supported. Domain failures remain distinguishable
from Python exceptions. This is not whole-language semantic preservation.
"""
from __future__ import annotations
import ast
import re
from pathlib import Path
from .integers import BIGINT_BEND
from .declaration_order import reorder_bend_declarations
from .syntax import TranslationError
from .project import literal
from .value_match import lower_value_matches, match_structure_violations, value_linearity_violations

RUNTIME = Path(__file__).with_name('value_runtime.bend')
ENV = 'List<&2,DValue>'
TYPES = {'str':0,'dict':1,'list':2,'tuple':3,'set':4,'int':5,'bool':6}
BUILTINS = set(TYPES) | {'len','isinstance','type','max','min','divmod','repr'}
ERRORS = {'BaseException':None,'Exception':'BaseException','ValueError':'Exception','TypeError':'Exception','KeyError':'Exception','IndexError':'Exception','AttributeError':'Exception','NameError':'Exception','UnboundLocalError':'NameError','RuntimeError':'Exception','ArithmeticError':'Exception','ZeroDivisionError':'ArithmeticError'}


def text(s):
    if all(32<=ord(c)<=126 and c not in ('"','\\') for c in s):return '"'+s+'"'
    if any(0xD800<=ord(c)<=0xDFFF for c in s):raise ValueError('surrogate text is outside native ABI')
    out='SNil{}'
    for c in reversed(s):out=f'SCon{{Chr{{{ord(c)}}},{out}}}'
    return out


def val(x):
    if x is None:return 'DNone{}'
    if type(x) is bool:return 'DBool{'+('True{}' if x else 'False{}')+'}'
    if type(x) is int:
        digits='['+','.join(str(int(c)) for c in str(abs(x))[::-1])+']' if x else '[]'
        return 'DInt{'+('PyNeg' if x<0 else 'PyPos')+'{'+digits+'}}'
    if type(x) is str:return 'DStr{'+text(x)+'}'
    if type(x) in (list,tuple,set):return {list:'DList',tuple:'DTuple',set:'DSet'}[type(x)]+'{['+','.join(map(val,x)) + ']}'
    if type(x) is dict:return 'DDict{['+','.join(val(v) for pair in x.items() for v in pair)+']}'
    raise ValueError('unsupported literal ABI value: '+type(x).__name__)


def regex_literal(pattern, *, tokens_override=None):
    # Parse syntax only. No application regex is executed by the translator.
    # Accept flags=Unicode default only; ranges operate on Unicode codepoints.
    from re import _parser as parser, _constants as c
    parsed=parser.parse(pattern,0)
    if parsed.state.flags!=re.UNICODE:raise ValueError('regex flags unsupported')
    tokens=list(parsed) if tokens_override is None else list(tokens_override)
    if tokens and tokens[0]==(c.AT,c.AT_BEGINNING):tokens.pop(0)
    if tokens and tokens[-1] in ((c.AT,c.AT_END),(c.AT,c.AT_END_STRING)):tokens.pop()
    parts=[]
    for op,arg in tokens:
        lo=hi=1
        if op in (c.MAX_REPEAT,c.MIN_REPEAT):
            lo,hi,inner=arg
            if hi==c.MAXREPEAT:hi=2**48-1
            if len(inner)!=1:raise ValueError('regex repetition must cover one character class')
            op,arg=inner[0]
        if op==c.LITERAL:ranges=[(arg,arg)]
        elif op==c.IN:
            ranges=[]
            for tag,range_arg in arg:
                if tag==c.LITERAL:ranges.append((range_arg,range_arg))
                elif tag==c.RANGE:ranges.append(range_arg)
                else:raise ValueError('regex class requires literal characters or ranges')
        else:raise ValueError('regex operator not supported: '+str(op))
        if not 0<=lo<=hi<2**48:raise ValueError('regex count out of range')
        parts.append('DPart{['+','.join(f'DRange{{{a},{b}}}' for a,b in ranges)+f'],{lo}n,{hi}n'+'}')
    return 'DPattern{['+','.join(parts)+']}'


def fullmatch_patterns(pattern):
    """Reviewed concatenations with at most one optional trailing group.

    Expand the group into two complete alternatives, never an approximation
    of its individual characters. All branches use the existing regex engine.
    """
    from re import _parser as parser, _constants as c
    parsed=parser.parse(pattern,0)
    tokens=list(parsed)
    if tokens and tokens[-1][0] in (c.MAX_REPEAT,c.MIN_REPEAT):
        lo,hi,inner=tokens[-1][1]
        if (lo,hi)==(0,1) and len(inner)>1:
            # Noncapturing group only (capturing groups remain unsupported).
            return [regex_literal(pattern,tokens_override=tokens[:-1]),
                    regex_literal(pattern,tokens_override=tokens[:-1]+list(inner))]
    return [regex_literal(pattern)]


class Compiler:
    def __init__(self, source, filename='<input>'):
        self.filename=filename;self.tree=ast.parse(source,filename);compile(source,filename,'exec')
        self.defs=[];self.serial=0;self.globals={};self.functions={};self.errors=dict(ERRORS);self.regex_aliases=set();self.locals=set();self.defaults={};self.numeric=False;self.decimal=False;self.cause_names=set();self.decimal_constructor=None;self.iteration=False;self.loop_depth=0;self.local_regex_aliases=set()
    def fail(self,n,msg):raise TranslationError('immutable value module: '+msg,n,self.filename)
    def fresh(self):self.serial+=1;return 'd'+str(self.serial)
    def define(self,kind,args,body,name=None):
        name=name or 'DGenerated.'+self.fresh()
        self.defs.append(f'def {name}({args}) -> {kind}:\n'+'\n'.join('  '+s for s in body));return name
    def e(self,body):return self.define('DResult','+env: '+ENV,body)
    def s(self,body):return self.define('DFlow','+env: '+ENV,body)
    @staticmethod
    def indent(lines,n=2):return [' '*n+s for s in lines]
    def exprs(self,nodes,final,values=(),error='DErr'):
        if not nodes:return final(list(values))
        fn=self.expr(nodes[0]);x=self.fresh();k=self.fresh();m=self.fresh()
        return [f'match {fn}(env):',f'  case DOk{{+{x}}}:',*self.indent(self.exprs(nodes[1:],final,(*values,x),error),4),f'  case DErr{{{k},{m}}}:',f'    {error}{{{k},{m}}}']
    def apply(self,nodes,op):return self.e(self.exprs(nodes,lambda vs:[op(vs)]))
    def static_value(self,n):
        v=literal(n,{k:ast.Constant(x) for k,x in self.static.items() if type(x) in (int,str,bool,type(None))})
        if v is not None:return v.value
        if isinstance(n,(ast.Tuple,ast.List,ast.Set)):
            return {ast.Tuple:tuple,ast.List:list,ast.Set:set}[type(n)](self.static_value(x) for x in n.elts)
        if isinstance(n,ast.Dict) and all(k is not None for k in n.keys):return {self.static_value(k):self.static_value(v) for k,v in zip(n.keys,n.values)}
        raise ValueError('initializer/default is not an immutable literal expression')
    def scan(self):
        self.static={};bound=set();future_annotations=any(isinstance(n,ast.ImportFrom) and n.module=='__future__' and any(a.name=='annotations' for a in n.names) for n in self.tree.body)
        for n in self.tree.body:
            if isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str):continue
            if isinstance(n,ast.ImportFrom) and not n.level and n.module=='__future__' and all(a.name=='annotations' and not a.asname for a in n.names):continue
            if isinstance(n,ast.ImportFrom) and not n.level and n.module=='typing' and all(a.name=='Any' and not a.asname for a in n.names):continue
            if isinstance(n,ast.ImportFrom) and not n.level and n.module=='decimal':
                if not future_annotations:self.fail(n,'Decimal import requires postponed annotations')
                for a in n.names:
                    k=a.asname or a.name
                    if k in bound or k in BUILTINS or k in self.errors:self.fail(n,'decimal binding collision')
                    bound.add(k)
                    if a.name=='Decimal' and self.decimal_constructor is None:self.decimal_constructor=k
                    elif a.name=='InvalidOperation' and k=='InvalidOperation':self.errors[k]='ArithmeticError'
                    elif a.name in ('ROUND_CEILING','ROUND_HALF_EVEN'):
                        self.globals[k]=val(a.name);self.static[k]=a.name
                    else:self.fail(n,'unreviewed decimal import')
                self.numeric=True;self.decimal=True
                continue
            if isinstance(n,ast.Import) and all(a.name=='re' for a in n.names):
                for a in n.names:
                    k=a.asname or a.name
                    if k in bound or k in BUILTINS:self.fail(n,'import binding collision')
                    bound.add(k);self.regex_aliases.add(k)
                continue
            if isinstance(n,ast.FunctionDef):
                if not future_annotations and any(a is not None and not (isinstance(a,ast.Name) and a.id in BUILTINS or isinstance(a,ast.Constant) and (a.value is None or isinstance(a.value,str))) for a in [n.returns,*[x.annotation for x in n.args.args]]):self.fail(n,'definition-time annotation evaluation unsupported')
                if n.name in bound or n.name in BUILTINS or n.name in self.errors or n.decorator_list:self.fail(n,'duplicate/decorated function binding')
                if n.args.vararg or n.args.kwarg:self.fail(n,'variadic signature unsupported')
                if (n.args.posonlyargs or n.args.kwonlyargs or n.args.defaults) and not future_annotations and any(a.annotation is not None for a in self.formals(n)):
                    self.fail(n,'flexible annotations require postponed evaluation')
                pos=n.args.posonlyargs+n.args.args
                default_nodes={a.arg:v for a,v in zip(pos[len(pos)-len(n.args.defaults):],n.args.defaults)}
                default_nodes.update({a.arg:v for a,v in zip(n.args.kwonlyargs,n.args.kw_defaults) if v is not None})
                try:
                    defaults={k:self.static_value(v) for k,v in default_nodes.items()}
                    if any(type(v) not in (int,str,bool,type(None)) for v in defaults.values()):raise ValueError('mutable or identity-bearing default unsupported')
                    self.defaults[n.name]=defaults
                except (ValueError,TypeError) as exc:self.fail(n,str(exc))
                bound.add(n.name);self.functions[n.name]=n;continue
            if isinstance(n,ast.ClassDef):
                if n.name in bound or n.name in self.errors or n.name in BUILTINS or n.decorator_list or n.keywords or len(n.bases)!=1 or not isinstance(n.bases[0],ast.Name) or n.bases[0].id not in self.errors or not all(isinstance(s,ast.Pass) or isinstance(s,ast.Expr) and isinstance(s.value,ast.Constant) and isinstance(s.value.value,str) for s in n.body):self.fail(n,'only empty exception subclasses supported')
                bound.add(n.name);self.errors[n.name]=n.bases[0].id;continue
            if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
                name=n.targets[0].id
                if name in bound or name in BUILTINS or name in self.errors:self.fail(n,'duplicate module binding')
                bound.add(name);x=n.value
                if isinstance(x,ast.Call) and isinstance(x.func,ast.Attribute) and isinstance(x.func.value,ast.Name) and x.func.value.id in self.regex_aliases and x.func.attr=='compile' and len(x.args)==1 and isinstance(x.args[0],ast.Constant) and type(x.args[0].value) is str and not x.keywords:
                    try:self.globals[name]=regex_literal(x.args[0].value)
                    except (ValueError,re.error) as exc:self.fail(n,str(exc))
                else:
                    try:self.static[name]=self.static_value(x);self.globals[name]=val(self.static[name])
                    except (ValueError,TypeError) as exc:self.fail(n,str(exc))
                continue
            self.fail(n,'unsupported module statement '+type(n).__name__)
        if not self.functions:self.fail(self.tree,'no functions')
    @staticmethod
    def formals(n):return n.args.posonlyargs+n.args.args+n.args.kwonlyargs
    def bind(self,n,args,keywords,where):
        positional=n.args.posonlyargs+n.args.args; formal=self.formals(n)
        names=[a.arg for a in formal]; posonly={a.arg for a in n.args.posonlyargs}
        if len(args)>len(positional):self.fail(where,'too many positional arguments')
        supplied=[a.arg for a in positional[:len(args)]]
        for k in keywords:
            if k is None or k not in names or k in posonly or k in supplied:self.fail(where,'invalid or duplicate keyword argument')
            supplied.append(k)
        defaults=self.defaults[n.name]
        if any(k not in supplied and k not in defaults for k in names):self.fail(where,'missing required argument')
        return lambda values:[values[supplied.index(k)] if k in supplied else val(defaults[k]) for k in names]
    def advanced(self,n,op):
        self.numeric=True
        return self.apply(n,op)
    def expr(self,n):
        if isinstance(n,ast.Constant):
            try:return self.e(['DOk{'+val(n.value)+'}'])
            except ValueError as exc:self.fail(n,str(exc))
        if isinstance(n,ast.Name):
            if n.id in self.locals:return self.e([f'D.env_get(env,{text(n.id)})'])
            if n.id in self.globals:return self.e(['DOk{'+self.globals[n.id]+'}'])
            self.fail(n,'unbound value '+n.id)
        if isinstance(n,(ast.List,ast.Tuple,ast.Set)):
            if self.decimal:self.fail(n,'Decimal-containing collection construction needs full numeric equality and hashing')
            if any(isinstance(x,ast.Starred) for x in n.elts):
                if isinstance(n,ast.Set):self.fail(n,'starred set literal not supported')
                # Evaluate every component in source order; star iteration is
                # handled before evaluating the next component.
                return self.starred(n.elts,'DList' if isinstance(n,ast.List) else 'DTuple')
            ctor='DList' if isinstance(n,(ast.List,ast.Set)) else 'DTuple'
            return self.apply(n.elts,lambda vs:'D.convert_iter(2,DList{['+','.join(vs)+']})' if isinstance(n,ast.Set) else 'DOk{'+ctor+'{['+','.join(vs)+']}}')
        if isinstance(n,ast.Dict):
            if self.decimal:self.fail(n,'Decimal-containing mapping construction needs full numeric equality and hashing')
            if any(k is None for k in n.keys):self.fail(n,'dict unpacking unsupported')
            if not all(isinstance(k,ast.Constant) and type(k.value) is str for k in n.keys):self.fail(n,'literal dict keys must be strings')
            def result(vs):
                out='[]'
                for k,v in zip(n.keys,vs):out=f'D.put({out},{val(k.value)},{v})'
                return 'DOk{DDict{'+out+'}}'
            return self.apply(n.values,result)
        if isinstance(n,ast.BinOp):
            code={ast.Add:0,ast.Sub:1,ast.Mult:2,ast.FloorDiv:3,ast.Mod:4}.get(type(n.op))
            if code is None:self.fail(n,'unsupported numeric operator')
            return self.advanced([n.left,n.right],lambda a:f'{"DC" if self.decimal else "DN"}.binary({code},{a[0]},{a[1]})')
        if isinstance(n,ast.JoinedStr):
            nodes=[]
            for v in n.values:
                if isinstance(v,ast.Constant) and isinstance(v.value,str):nodes.append(v)
                elif isinstance(v,ast.FormattedValue) and v.format_spec is None and v.conversion in (-1,115,114):
                    nodes.append(ast.Call(func=ast.Name(id='repr' if v.conversion==114 else 'str',ctx=ast.Load()),args=[v.value],keywords=[]))
                else:self.fail(n,'unsupported f-string conversion or format spec')
            return self.advanced(nodes,lambda a:'DN.join(['+','.join(a)+'])')
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,ast.Not):return self.apply([n.operand],lambda a:f'D.not({a[0]})')
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)) and isinstance(n.operand,ast.Constant) and type(n.operand.value) is int:return self.e(['DOk{'+val(-n.operand.value if isinstance(n.op,ast.USub) else n.operand.value)+'}'])
        if isinstance(n,ast.BoolOp):
            rest=self.expr(n.values[-1])
            for x in reversed(n.values[:-1]):
                f=self.expr(x);v=self.fresh();k=self.fresh();m=self.fresh();t='True{}' if isinstance(n.op,ast.And) else 'False{}';other='False{}' if isinstance(n.op,ast.And) else 'True{}'
                rest=self.e([f'match {f}(env):',f'  case DOk{{+{v}}}:',f'    match D.truth({v}):',f'      case {t}:',f'        {rest}(env)',f'      case {other}:',f'        DOk{{{v}}}',f'  case DErr{{{k},{m}}}:',f'    DErr{{{k},{m}}}'])
            return rest
        if isinstance(n,ast.IfExp):
            a,b=self.expr(n.body),self.expr(n.orelse)
            return self.e(self.exprs([n.test],lambda vs:[f'match D.truth({vs[0]}):','  case True{}:',f'    {a}(env)','  case False{}:',f'    {b}(env)']))
        if isinstance(n,ast.Compare):
            if len(n.ops)!=1:self.fail(n,'chained comparison not yet lowered')
            o=n.ops[0]
            if self.decimal and isinstance(o,(ast.In,ast.NotIn)):self.fail(n,'Decimal membership needs full numeric equality and hashing')
            if isinstance(o,(ast.Is,ast.IsNot)) and not any(isinstance(x,ast.Constant) and (x.value is None or type(x.value) is bool) for x in [n.left,*n.comparators]):self.fail(n,'identity only supports singleton operands')
            def cmp(a):
                x,y=a
                if self.decimal and isinstance(o,(ast.Eq,ast.NotEq,ast.Lt,ast.LtE,ast.Gt,ast.GtE)):
                    code={ast.Lt:0,ast.LtE:1,ast.Gt:2,ast.GtE:3,ast.Eq:4,ast.NotEq:5}[type(o)]
                    return f'DC.compare({code},{x},{y})'
                if isinstance(o,ast.Eq):return f'DOk{{DBool{{D.eq({x},{y})}}}}'
                if isinstance(o,ast.NotEq):return f'DOk{{DBool{{Bool.not(D.eq({x},{y}))}}}}'
                if isinstance(o,(ast.Is,ast.IsNot)):
                    inner=f'D.identity({x},{y})';return 'DOk{DBool{'+(f'Bool.not({inner})' if isinstance(o,ast.IsNot) else inner)+'}}'
                if isinstance(o,ast.In):return f'D.member({x},{y})'
                if isinstance(o,ast.NotIn):return f'D.negate_result(D.member({x},{y}))'
                code={ast.Lt:0,ast.LtE:1,ast.Gt:2,ast.GtE:3}.get(type(o))
                if code is None:self.fail(n,'comparison unsupported')
                return f'D.compare({code},{x},{y})'
            return self.apply([n.left,n.comparators[0]],cmp)
        if isinstance(n,ast.Subscript) and isinstance(n.ctx,ast.Load):return self.apply([n.value,n.slice],lambda a:f'D.item({a[0]},{a[1]})')
        if isinstance(n,(ast.DictComp,ast.SetComp)) or isinstance(n,ast.ListComp) and any(g.ifs or not isinstance(g.target,ast.Name) for g in n.generators):
            if self.decimal:self.fail(n,'Decimal collection comprehension needs full numeric equality and hashing')
            return self.filtered_comprehension(n)
        if isinstance(n,ast.ListComp):
            if self.decimal:self.fail(n,'Decimal collection comprehension needs full numeric equality and hashing')
            return self.comprehension(n)
        if isinstance(n,ast.Call):return self.call(n)
        self.fail(n,'unsupported expression '+type(n).__name__)
    def starred(self,nodes,ctor):
        if not nodes:return self.e([f'DOk{{{ctor}{{[]}}}}'])
        rest=self.starred(nodes[1:],ctor);n=nodes[0];fn=self.expr(n.value if isinstance(n,ast.Starred) else n);x=self.fresh();k=self.fresh();m=self.fresh()
        prefix=f'D.iter({x})' if isinstance(n,ast.Starred) else f'DOk{{DList{{[{x}]}}}}'
        return self.e([f'match {fn}(env):',f'  case DOk{{{x}}}:',f'    match {prefix}:','      case DOk{DList{prefix}}:',f'        D.prepend_sequence(prefix,{rest}(env))','      case DErr{k,m}:','        DErr{k,m}','      case _:', '        DErr{"NativeDomainError","invalid star sequence"}',f'  case DErr{{{k},{m}}}:',f'    DErr{{{k},{m}}}'])
    def iterator_expr(self,n):
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in ('items','keys','values') and not n.args and not n.keywords:
            self.iteration=True
            op={'items':0,'keys':1,'values':2}[n.func.attr]
            return self.apply([n.func.value],lambda a:f'DI.view({op},{a[0]})')
        return self.expr(n)
    def flow_extras(self,indent=2):
        if not self.iteration:return []
        return [' '*indent+'case DFBreak{next}:',' '*(indent+2)+'DFBreak{next}',' '*indent+'case DFContinue{next}:',' '*(indent+2)+'DFContinue{next}']
    def bind_iteration(self,target,body):
        return self.define('DFlow',f'+env: {ENV},x: DValue',self.bind_target(target,'x',body))
    def filtered_comprehension(self,n):
        if len(n.generators)!=1 or n.generators[0].is_async:self.fail(n,'one synchronous comprehension generator required')
        self.iteration=True;g=n.generators[0];it=self.iterator_expr(g.iter)
        targets=[g.target] if isinstance(g.target,ast.Name) else list(g.target.elts) if isinstance(g.target,(ast.Tuple,ast.List)) else []
        if not targets or any(not isinstance(x,ast.Name) for x in targets) or len({x.id for x in targets})!=len(targets):self.fail(n,'comprehension target requires distinct local names')
        old=self.locals;self.locals=old|{x.id for x in targets}
        # A synthetic flow only carries lexical environment. The comprehension
        # never mutates its outer scope. Evaluate key before value and filters
        # left-to-right, preserving early exception and short-circuit behavior.
        try:
            bind=self.bind_iteration(g.target,self.s(['DFNormal{env}']))
            if isinstance(n,ast.DictComp):
                ctor='DDict'; acc=lambda a:f'DI.dict_add(acc,{a[0]},{a[1]})';exprs=[n.key,n.value]
            elif isinstance(n,ast.SetComp):
                ctor='DSet'; acc=lambda a:f'DI.set_add(acc,{a[0]})';exprs=[n.elt]
            else:
                ctor='DList';acc=lambda a:f'DOk{{DList{{List.append(&2,DValue,acc,[{a[0]}])}}}}';exprs=[n.elt]
            update=self.define('DResult',f'+env: {ENV},+acc: {ENV}',self.exprs(exprs,lambda a:[acc(a)]))
            for cond in reversed(g.ifs):
                f=self.expr(cond)
                update=self.define('DResult',f'+env: {ENV},+acc: {ENV}',[f'match {f}(env):','  case DOk{v}:','    match D.truth(v):','      case True{}:',f'        {update}(env,acc)','      case False{}:',f'        DOk{{{ctor}{{acc}}}}','  case DErr{k,m}:','    DErr{k,m}'])
        finally:self.locals=old
        rec='DGenerated.'+self.fresh()
        self.define('DResult',f'+env: {ENV},xs: {ENV},acc: {ENV}', ['match xs:','  case Nil{}:',f'    DOk{{{ctor}{{acc}}}}','  case Con{x,tail}:',f'    match {bind}(env,x):','      case DFNormal{inner}:',f'        match {update}(inner,acc):',f'          case DOk{{{ctor}{{next}}}}:',f'            {rec}(env,tail,next)','          case DErr{k,m}:','            DErr{k,m}','          case _:','            DErr{"NativeDomainError","invalid comprehension accumulator"}','      case DFError{k,m}:','        DErr{k,m}','      case _:','        DErr{"NativeDomainError","invalid comprehension binding"}'],name=rec)
        return self.e([f'match {it}(env):','  case DOk{v}:','    match D.iter(v):','      case DOk{DList{xs}}:',f'        {rec}(env,xs,[])','      case DErr{k,m}:','        DErr{k,m}','      case _:','        DErr{"NativeDomainError","invalid iterator"}','  case DErr{k,m}:','    DErr{k,m}'])
    def comprehension(self,n):
        if len(n.generators)!=1 or not isinstance(n.generators[0].target,ast.Name) or n.generators[0].ifs or n.generators[0].is_async:self.fail(n,'comprehension requires one unfiltered synchronous iterator')
        g=n.generators[0];it=self.iterator_expr(g.iter);name=g.target.id;old=self.locals;self.locals=old|{name}
        try:body=self.expr(n.elt)
        finally:self.locals=old
        rec='DGenerated.'+self.fresh()
        self.define('DResult',f'+env: {ENV},xs: {ENV}', ['match xs:','  case Nil{}:', '    DOk{DList{[]}}','  case Con{x,tail}:',f'    match {body}(D.put(env,{val(name)},x)):', '      case DOk{v}:',f'        D.prepend_sequence([v],{rec}(env,tail))','      case DErr{k,m}:','        DErr{k,m}'],name=rec)
        return self.e([f'match {it}(env):','  case DOk{v}:','    match D.iter(v):','      case DOk{DList{xs}}:',f'        {rec}(env,xs)','      case DErr{k,m}:','        DErr{k,m}','      case _:', '        DErr{"NativeDomainError","invalid iterator"}','  case DErr{k,m}:','    DErr{k,m}'])
    def call(self,n):
        if any(k.arg is None for k in n.keywords) or any(isinstance(x,ast.Starred) for x in n.args):self.fail(n,'dynamic keyword or starred call unsupported')
        f=n.func;args=n.args
        if isinstance(f,ast.Name) and f.id not in self.locals:
            name=f.id
            if name in self.functions:
                bind=self.bind(self.functions[name],args,[k.arg for k in n.keywords],n)
                return self.apply([*args,*[k.value for k in n.keywords]],lambda a:f'DExport.{name}('+','.join(bind(a))+')')
            if n.keywords:self.fail(n,'keywords require a statically bound function')
            if self.decimal and name==self.decimal_constructor and len(args)==1:return self.advanced(args,lambda a:f'DC.construct({a[0]})')
            if name in ('int','repr') and len(args)==1:return self.advanced(args,lambda a:f'{"DC" if self.decimal and name=="int" else "DN"}.{name}({a[0]})')
            if name in ('max','min','divmod') and len(args)==2:return self.advanced(args,lambda a:f'{"DC" if self.decimal and name!="divmod" else "DN"}.{name}({a[0]},{a[1]})')
            if name=='isinstance' and len(args)==2 and isinstance(args[1],ast.Name) and args[1].id in TYPES and args[1].id not in self.locals:
                return self.apply(args[:1],lambda a:f'D.is_type({a[0]},{TYPES[args[1].id]})')
            if name in ('len','str') and len(args)==1:return self.apply(args,lambda a:f'D.{"len" if name=="len" else "string"}({a[0]})')
            if name in ('tuple','list','set') and len(args)==1:
                if self.decimal:self.fail(n,'Decimal collection conversion needs full numeric equality and hashing')
                if isinstance(args[0],ast.GeneratorExp):
                    if name=='set':self.fail(n,'generator set conversion not supported')
                    # No generator escapes; tuple/list consume it completely.
                    args=[ast.ListComp(elt=args[0].elt,generators=args[0].generators)]
                op={"list":0,"tuple":1,"set":2}[name]
                return self.apply(args,lambda a:f'D.convert_iter({op},{a[0]})')
        if self.decimal and isinstance(f,ast.Attribute):
            if f.attr=='is_finite' and not args and not n.keywords:return self.advanced([f.value],lambda a:f'DC.finite({a[0]})')
            if f.attr=='to_integral_value' and not args and (not n.keywords or len(n.keywords)==1 and n.keywords[0].arg=='rounding'):
                return self.advanced([f.value,n.keywords[0].value if n.keywords else ast.Constant('ROUND_HALF_EVEN')],lambda a:f'DC.integral({a[0]},{a[1]})')
        if n.keywords:self.fail(n,'keywords require a statically bound function')
        if isinstance(f,ast.Attribute):
            if f.attr=='strip' and not args:return self.advanced([f.value],lambda a:f'DN.strip({a[0]})')
            if f.attr=='rstrip' and len(args)==1:return self.advanced([f.value,*args],lambda a:f'DN.rstrip({a[0]},{a[1]})')
            if (f.attr=='ljust' and len(args) in (1,2)) or (f.attr=='rjust' and len(args)==2):
                return self.advanced([f.value,*args],lambda a:f'DN.{f.attr}({a[0]},{a[1]},{a[2] if len(a)==3 else val(" ")})')
            if f.attr=='partition' and len(args)==1:
                return self.advanced([f.value,*args],lambda a:f'DN.partition({a[0]},{a[1]})')
            if isinstance(f.value,ast.Name) and f.value.id in self.regex_aliases|self.local_regex_aliases and f.value.id not in self.locals and f.attr=='fullmatch' and len(args)==2 and isinstance(args[0],ast.Constant) and type(args[0].value) is str:
                try:patterns=fullmatch_patterns(args[0].value)
                except (ValueError,re.error) as exc:self.fail(n,str(exc))
                if len(patterns)==1:return self.apply(args[1:],lambda a:f'D.fullmatch({patterns[0]},{a[0]})')
                return self.advanced(args[1:],lambda a:f'DN.fullmatch_either({patterns[0]},{patterns[1]},{a[0]})')
            if isinstance(f.value,ast.Name) and f.value.id=='dict' and f.value.id not in self.locals and f.attr=='fromkeys' and len(args)==1:return self.apply(args,lambda a:f'D.convert_iter(3,{a[0]})')
            if f.attr=='get' and len(args) in (1,2):return self.apply([f.value,*args],lambda a:f'D.get({a[0]},{a[1]},{a[2] if len(a)==3 else "DNone{}"})')
            if f.attr=='issubset' and len(args)==1:return self.apply([f.value,*args],lambda a:f'D.is_subset({a[0]},{a[1]})')
            if f.attr=='fullmatch' and len(args)==1:return self.apply([f.value,*args],lambda a:f'D.fullmatch({a[0]},{a[1]})')
        self.fail(n,'unsupported call '+ast.unparse(f))
    def bind_target(self,target,v,rest):
        if isinstance(target,ast.Name):return [f'{rest}(D.put(env,{val(target.id)},{v}))']
        if isinstance(target,(ast.Tuple,ast.List)) and all(isinstance(x,ast.Name) for x in target.elts):
            xs=[self.fresh() for _ in target.elts];pattern='Nil{}';env='env'
            for x in reversed(xs):pattern=f'Con{{{x},{pattern}}}'
            for x,t in zip(xs,target.elts):env=f'D.put({env},{val(t.id)},{x})'
            return [f'match D.iter({v}):',f'  case DOk{{DList{{{pattern}}}}}:',f'    {rest}({env})','  case DErr{k,m}:','    DFError{k,m}','  case _:', '    DFError{"ValueError","unpack length mismatch"}']
        self.fail(target,'assignment requires local name or fixed unpacking')
    def suite(self,stmts):
        if not stmts:return self.s(['DFNormal{env}'])
        n=stmts[0];rest=self.suite(stmts[1:])
        if isinstance(n,ast.Pass) or isinstance(n,ast.Expr) and isinstance(n.value,ast.Constant) and isinstance(n.value.value,str):return rest
        if isinstance(n,ast.Return):return self.s([f'D.flow_return({self.expr(n.value or ast.Constant(None))}(env))'])
        if isinstance(n,(ast.Assign,ast.AnnAssign)):
            ts=n.targets if isinstance(n,ast.Assign) else [n.target]
            if len(ts)!=1 or n.value is None:self.fail(n,'one initialized assignment target required')
            return self.s(self.exprs([n.value],lambda a:self.bind_target(ts[0],a[0],rest),error='DFError'))
        if isinstance(n,ast.For):
            if self.decimal:self.fail(n,'Decimal iterator needs full numeric collection semantics')
            self.iteration=True
            self.loop_depth+=1
            try:body=self.suite(n.body)
            finally:self.loop_depth-=1
            binder=self.bind_iteration(n.target,body)
            exhausted=self.suite(n.orelse)
            rec='DGenerated.'+self.fresh()
            self.define('DFlow',f'env: {ENV},xs: {ENV}', ['match xs:','  case Nil{}:',f'    {exhausted}(env)','  case Con{x,tail}:',f'    match {binder}(env,x):','      case DFNormal{next}:',f'        {rec}(next,tail)','      case DFContinue{next}:',f'        {rec}(next,tail)','      case DFBreak{next}:','        DFNormal{next}','      case DFReturn{v}:','        DFReturn{v}','      case DFError{k,m}:','        DFError{k,m}'],name=rec)
            it=self.iterator_expr(n.iter)
            return self.s([f'match {it}(env):','  case DOk{v}:','    match D.iter(v):','      case DOk{DList{xs}}:',f'        match {rec}(env,xs):','          case DFNormal{next}:',f'            {rest}(next)','          case DFReturn{v}:','            DFReturn{v}','          case DFError{k,m}:','            DFError{k,m}',*self.flow_extras(10),'      case DErr{k,m}:','        DFError{k,m}','      case _:','        DFError{"NativeDomainError","invalid iterator"}','  case DErr{k,m}:','    DFError{k,m}'])
        if isinstance(n,(ast.Break,ast.Continue)):
            if not self.loop_depth:self.fail(n,'loop control outside supported loop')
            return self.s(['DFBreak{env}' if isinstance(n,ast.Break) else 'DFContinue{env}'])
        if isinstance(n,ast.If):
            a,b=self.suite(n.body),self.suite(n.orelse)
            def branch(fn):return [f'match {fn}(env):','  case DFNormal{next}:',f'    {rest}(next)','  case DFReturn{v}:','    DFReturn{v}','  case DFError{k,m}:','    DFError{k,m}',*self.flow_extras()]
            return self.s(self.exprs([n.test],lambda v:[f'match D.truth({v[0]}):','  case True{}:',*self.indent(branch(a),4),'  case False{}:',*self.indent(branch(b),4)],error='DFError'))
        if isinstance(n,ast.Raise):
            x=n.exc
            if n.cause is not None and not (isinstance(n.cause,ast.Constant) and n.cause.value is None or isinstance(n.cause,ast.Name) and n.cause.id in self.cause_names):self.fail(n,'exception chaining needs a nonescaping caught exception')
            if isinstance(x,ast.Name) and x.id in self.errors and x.id not in self.locals:x=ast.Call(func=x,args=[ast.Constant('')],keywords=[])
            if not isinstance(x,ast.Call) or not isinstance(x.func,ast.Name) or x.func.id not in self.errors or x.func.id in self.locals or len(x.args)!=1 or x.keywords:self.fail(n,'raise requires known exception and one message')
            return self.s(self.exprs(x.args,lambda a:[f'match D.string({a[0]}):',f'  case DOk{{DStr{{message}}}}:',f'    DFError{{{text(x.func.id)},message}}','  case DErr{k,m}:','    DFError{k,m}','  case _:', '    DFError{"NativeDomainError","invalid exception text"}'],error='DFError'))
        if isinstance(n,ast.Try):
            if n.orelse or n.finalbody:self.fail(n,'try else/finally not yet supported by immutable backend')
            body=self.suite(n.body);handlers=[]
            for h in n.handlers:
                kinds=h.type.elts if isinstance(h.type,ast.Tuple) else [h.type]
                if (h.name and h.name not in self.cause_names) or any(not isinstance(k,ast.Name) or k.id not in self.errors or k.id in self.locals for k in kinds):self.fail(h,'requires named exception classes without binding')
                known=[]
                for k in self.errors:
                    ancestor=k
                    while ancestor is not None:
                        if ancestor in {x.id for x in kinds}:known.append(k);break
                        ancestor=self.errors[ancestor]
                handlers.append((known,self.suite(h.body)))
            # Only permit terminal try/except or try bodies with no local
            # writes visible to handlers. Preserve the failing environment
            # via explicit flow is a later extension.
            writes={x.id for s in n.body for x in ast.walk(s) if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Store)}
            reads={x.id for h in n.handlers for x in ast.walk(h) if isinstance(x,ast.Name) and isinstance(x.ctx,ast.Load)}
            if writes & reads:self.fail(n,'handler reads partially assigned try locals')
            # If a caught error can continue, assignments before the error
            # would be observable; reject unless no writes in the try body.
            # A continuing handler can use the pre-try environment only if
            # it definitely overwrites every possibly changed binding before
            # that state can escape. Otherwise preserve the old refusal.
            def replaces(h):
                if len(h.body)==1 and isinstance(h.body[0],(ast.Return,ast.Raise)):return True
                replaced=set()
                for stmt in h.body:
                    if isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name):replaced.add(stmt.targets[0].id)
                    else:return False
                return writes <= replaced
            if writes and any(not replaces(h) for h in n.handlers):self.fail(n,'nonterminal handler needs failing environment')
            lines=['DFError{k,m}']
            for kinds,fn in reversed(handlers):
                for kind in kinds:
                    lines=[f'match D.string_eq(k,{text(kind)}):','  case True{}:',f'    match {fn}(env):','      case DFNormal{next}:',f'        {rest}(next)','      case DFReturn{v}:','        DFReturn{v}','      case DFError{kind,message}:','        DFError{kind,message}',*self.flow_extras(6),'  case False{}:',*self.indent(lines,4)]
            return self.s([f'match {body}(env):','  case DFNormal{next}:',f'    {rest}(next)','  case DFReturn{v}:','    DFReturn{v}','  case DFError{+k,+m}:',*self.indent(lines,4),*self.flow_extras()])
        self.fail(n,'unsupported statement '+type(n).__name__)
    def function(self,n):
        # No nested scopes except reviewed comprehensions; comprehension
        # variables do not become locals in the enclosing Python function.
        self.locals={a.arg for a in self.formals(n)}
        # The value ABI exposes exception kind/message, not traceback or
        # cause identity. Bindings used exclusively by an explicit raise-from
        # in their own handler can be erased without exposing them as values.
        handlers=[x for stmt in n.body for x in ast.walk(stmt) if isinstance(x,ast.ExceptHandler) and x.name]
        self.cause_names=set()
        for h in handlers:
            if h.name in self.cause_names or h.name in self.locals:self.fail(h,'exception alias reused')
            allowed={x.cause for stmt in h.body for x in ast.walk(stmt) if isinstance(x,ast.Raise) and isinstance(x.cause,ast.Name) and x.cause.id==h.name}
            all_refs={x for stmt in n.body for x in ast.walk(stmt) if isinstance(x,ast.Name) and x.id==h.name}
            if not allowed or all_refs!=allowed:self.fail(h,'exception alias escapes cause-only domain')
            self.cause_names.add(h.name)
        class Locals(ast.NodeVisitor):
            def visit_Name(inner,x):
                if isinstance(x.ctx,ast.Store):self.locals.add(x.id)
            def visit_ListComp(inner,x):pass
            def visit_GeneratorExp(inner,x):pass
            def visit_DictComp(inner,x):pass
            def visit_SetComp(inner,x):pass
        for s in n.body:Locals().visit(s)
        if any(isinstance(x,(ast.Global,ast.Nonlocal,ast.Lambda,ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) for s in n.body for x in ast.walk(s)):self.fail(n,'nested/dynamic binding not supported')
        if self.locals & (set(self.functions)|set(self.errors)|BUILTINS|self.regex_aliases|({self.decimal_constructor} if self.decimal_constructor else set())):self.fail(n,'local shadows static callable or type')
        body_nodes=list(n.body);self.local_regex_aliases=set()
        if body_nodes and isinstance(body_nodes[0],ast.Expr) and isinstance(body_nodes[0].value,ast.Constant) and isinstance(body_nodes[0].value.value,str):
            body_nodes=body_nodes[1:]
        while body_nodes and isinstance(body_nodes[0],ast.Import) and all(a.name=='re' for a in body_nodes[0].names):
            st=body_nodes.pop(0)
            for a in st.names:
                alias=a.asname or a.name
                if alias in self.locals|set(self.functions)|set(self.globals)|set(self.errors)|BUILTINS|self.regex_aliases|self.local_regex_aliases|{self.decimal_constructor}:self.fail(st,'local regex binding collision')
                self.local_regex_aliases.add(alias)
        # Imported modules are not values in the immutable ABI. Only direct
        # literal fullmatch calls are lowered; every other use remains rejected.
        body=self.suite(body_nodes);params=[f'+p{i}: DValue' for i,_ in enumerate(self.formals(n))]
        env='['+','.join(v for i,a in enumerate(self.formals(n)) for v in (val(a.arg),f'p{i}'))+']'
        self.define('DResult',','.join(params),[f'D.finish({body}({env}))'],name='DExport.'+n.name)
    def compile(self,cases=None):
        self.scan()
        self.iteration=any(isinstance(n,(ast.For,ast.DictComp,ast.SetComp)) or isinstance(n,(ast.ListComp,ast.GeneratorExp)) and any(g.ifs or not isinstance(g.target,ast.Name) for g in n.generators) or isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr in ('items','keys','values') for n in ast.walk(self.tree))
        for n in self.functions.values():self.function(n)
        # Explicit library probe entry. All source functions are emitted;
        # no synthesized return value is counted as functional parity.
        if cases is None:
            if 'main' in self.functions:
                if self.formals(self.functions['main']):self.fail(self.tree,'main requires zero arguments')
                cases=[('main',())]
            else:cases=[]
        lines=['def main() -> IO(Unit):','  do IO<Unit>:']
        for case in cases:
            name,args=case[:2];kwargs=case[2] if len(case)==3 else {}
            if name not in self.functions:self.fail(self.tree,'invalid probe call')
            bind=self.bind(self.functions[name],args,list(kwargs),self.tree)
            lines.append('    IO.write(D.probe(DExport.'+name+'('+','.join(bind([val(x) for x in [*args,*kwargs.values()]]))+')) ++ "\\n")')
        lines.append('    return Unit{}')
        runtime=RUNTIME.read_text(encoding='utf8')
        if self.iteration:
            runtime=runtime.replace('  DFError{kind: String, message: String}', '  DFError{kind: String, message: String}\n  DFBreak{env: List<&2,DValue>}\n  DFContinue{env: List<&2,DValue>}')
            anchor='    case DFError{k,m}:\n      DErr{k,m}'
            if runtime.count(anchor)!=1 or 'DFBreak{env:' not in runtime:self.fail(self.tree,'iteration runtime flow ABI changed')
            runtime=runtime.replace(anchor,anchor+'\n    case DFBreak{env}:\n      DErr{"NativeDomainError","escaped break"}\n    case DFContinue{env}:\n      DErr{"NativeDomainError","escaped continue"}')
            runtime+='\n'+RUNTIME.with_name('value_iteration.bend').read_text(encoding='utf8')
        if self.decimal:
            runtime=runtime.replace('  DMatch{value: String}', '  DMatch{value: String}\n  DDecimal{coefficient: PyInt, exponent: PyInt}\n  DDecimalSpecial{}')
            # Decimal truth is numeric, not generic object truth.
            runtime=runtime.replace('    case DInt{x}:\n      PyInt.is_ne(x,PyPos{Nil{}})', '    case DInt{x}:\n      PyInt.is_ne(x,PyPos{Nil{}})\n    case DDecimal{c,e}:\n      PyInt.is_ne(c,PyPos{Nil{}})',1)
        values=runtime+'\n'+((RUNTIME.with_name('value_numeric.bend')).read_text(encoding='utf8')+'\n' if self.numeric else '')+((RUNTIME.with_name('value_decimal.bend')).read_text(encoding='utf8')+'\n' if self.decimal else '')+'\n\n'.join(self.defs)+'\n'
        try:
            normalized=lower_value_matches(values)
            linearity=value_linearity_violations(normalized)
            if linearity:raise ValueError('repeated consumption of unshared value binder: '+str(linearity[0]))
            source='import Base\n\n'+BIGINT_BEND+'\n'+normalized+'\n'+'\n'.join(lines)+'\n'
            result=reorder_bend_declarations(source)
            violations=match_structure_violations(result)
            if violations:raise ValueError("noncanonical match survived final module emission: "+str(violations[0]))
            return result
        except ValueError as exc:self.fail(self.tree,str(exc))


def translate_module(source,filename='<input>',*,cases=None):
    return Compiler(source,filename).compile(cases)
