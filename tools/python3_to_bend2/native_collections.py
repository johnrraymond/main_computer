"""Closed entry-local native queue/deque objects; no forged/escaping handles.

Only ASCII text payloads, bounded literal capacities, nonblocking operations
and literal millisecond-resolution timed reads.
Native FIFO itself supports real cross-thread waits; Python thread lowering
remains unsupported. Exact single-operation Empty/Full handlers lower to
explicit status branches; other exception handling remains unsupported.
"""
import ast
from decimal import Decimal
MODULES={'collections','queue'}
OPS={11:('str',1),12:('str',1),13:('None',2),14:('None',2),15:('str',1),16:('str',1),17:('int',1),18:('bool',1),19:('bool',1),20:('None',1),21:('bool',2),22:('str',1),23:('str',2),24:('str',2)}
FOREIGN='__pyhost_scalar'
OUTCOME_OK='__pyhost_queue_ok'
OUTCOME_PAYLOAD='__pyhost_queue_payload'


def normalize(tree,fail):
    """Canonicalize only reviewed direct imports. Reject rebinding before rewriting."""
    names={}
    for stmt in tree.body:
        if isinstance(stmt,ast.ImportFrom) and not stmt.level and stmt.module in MODULES:
            if len(stmt.names)!=1 or stmt.names[0].name!=('deque' if stmt.module=='collections' else 'Queue'):
                fail(stmt,'unbound native collection import')
            a=stmt.names[0]; key=a.asname or a.name
            if key in names:fail(stmt,'duplicate native collection binding')
            names[key]=(stmt,stmt.module,a.name)
    if not names:return
    for n in ast.walk(tree):
        name=n.id if isinstance(n,ast.Name) else n.arg if isinstance(n,ast.arg) else n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef,ast.ExceptHandler)) else None
        if name in names and (not isinstance(n,ast.Name) or not isinstance(n.ctx,ast.Load)):
            fail(n,'native collection binding shadowed')
        if isinstance(n,(ast.Import,ast.ImportFrom)):
            for a in n.names:
                key=a.asname or a.name.split('.')[0]
                if key in names and n is not names[key][0]:fail(n,'native collection import collision')
    class Rewrite(ast.NodeTransformer):
        def visit_Name(self,n):
            if n.id in names:return ast.copy_location(ast.Attribute(value=ast.Name(id=n.id,ctx=ast.Load()),attr=names[n.id][2],ctx=ast.Load()),n)
            return n
    for i,stmt in enumerate(tree.body):
        for key,(original,module,member) in names.items():
            if stmt is original:
                tree.body[i]=ast.copy_location(ast.Import(names=[ast.alias(name=module,asname=key)]),stmt);break
        else:tree.body[i]=Rewrite().visit(stmt)


def lower(tree,aliases,fail,features):
    if not (set(aliases.values()) & MODULES):return
    main=next((s for s in tree.body if isinstance(s,ast.FunctionDef) and s.name=='main'),None)
    if main is None:fail(tree,'native collection requires main')
    handles={};allowed=set();replacements={};caught={}
    def constructor(n):
        if not isinstance(n,ast.Call) or not isinstance(n.func,ast.Attribute) or not isinstance(n.func.value,ast.Name):return None
        mod=aliases.get(n.func.value.id)
        return mod if (mod,n.func.attr) in (('queue','Queue'),('collections','deque')) else None
    def call(op,args,n):
        features.update(('scalar','collection'));return ast.copy_location(ast.Call(func=ast.Name(id=FOREIGN,ctx=ast.Load()),args=[ast.Constant(op),*args],keywords=[]),n)
    for stmt in main.body:
        # Constructors/aliases only at entry's outer block, never in a loop.
        if isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name):
            target=stmt.targets[0];v=stmt.value;mod=constructor(v)
            if mod:
                if target.id in handles or target.id in aliases:fail(target,'native collection handle rebound')
                key='maxsize' if mod=='queue' else 'maxlen'
                if len(v.keywords)==1 and not v.args and v.keywords[0].arg==key:cap=v.keywords[0].value
                elif mod=='queue' and len(v.args)==1 and not v.keywords:cap=v.args[0]
                else:fail(v,'native collection requires explicit bounded capacity')
                if not isinstance(cap,ast.Constant) or type(cap.value) is not int or not (int(mod=='queue')<=cap.value<=4096):fail(cap,'native collection capacity must be literal within supported range')
                handles[target.id]=(mod,id(stmt));allowed.add(id(target));allowed.add(id(v.func.value));replacements[id(v)]=call(11 if mod=='queue' else 12,[cap],v)
            elif isinstance(v,ast.Name) and v.id in handles:
                if target.id in handles or target.id in aliases:fail(target,'native collection handle rebound')
                handles[target.id]=handles[v.id];allowed.update((id(v),id(target)))
        # Only calls appearing after a declaration may use that handle.
        for n in ast.walk(stmt):
            if not isinstance(n,ast.Call) or id(n) in replacements:continue
            f=n.func
            if isinstance(f,ast.Attribute) and isinstance(f.value,ast.Name) and f.value.id in handles:
                mod=handles[f.value.id][0]
                methods=({'put_nowait':(13,1),'get_nowait':(15,0),'qsize':(17,0),'empty':(18,0),'full':(19,0),'task_done':(20,0)} if mod=='queue' else {'append':(13,1),'appendleft':(14,1),'popleft':(15,0),'pop':(16,0)})
                if mod=='queue' and f.attr=='get':
                    if n.args or len(n.keywords)!=1 or n.keywords[0].arg!='timeout':fail(n,'native queue get requires explicit literal timeout')
                    timeout=n.keywords[0].value
                    if not isinstance(timeout,ast.Constant) or type(timeout.value) not in (int,float):fail(timeout,'native queue timeout requires literal seconds')
                    ms=Decimal(str(timeout.value))*1000
                    if not ms.is_finite() or ms<0 or ms>86400000 or ms!=ms.to_integral_value():fail(timeout,'native queue timeout outside millisecond domain')
                    allowed.add(id(f.value));replacements[id(n)]=call(23,[f.value,ast.Constant(str(int(ms)))],n)
                    continue
                if f.attr not in methods:fail(n,'unbound native collection method '+f.attr)
                op,arity=methods[f.attr]
                if n.keywords or len(n.args)!=arity:fail(n,'native collection argument mismatch')
                allowed.add(id(f.value));replacements[id(n)]=call(op,[f.value,*n.args],n)
            elif isinstance(f,ast.Name) and f.id=='len' and len(n.args)==1 and not n.keywords and isinstance(n.args[0],ast.Name) and n.args[0].id in handles:
                a=n.args[0]
                if handles[a.id][0]!='collections':fail(n,'Queue does not implement len')
                allowed.add(id(a));replacements[id(n)]=call(17,[a],n)
        for n in ast.walk(stmt):
            if not isinstance(n,ast.Try):continue
            if len(n.body)!=1 or len(n.handlers)!=1 or n.finalbody:fail(n,'native collection try requires one operation and one exact handler')
            body=n.body[0];handler=n.handlers[0]
            value=body.value if isinstance(body,(ast.Expr,ast.Assign)) else None
            if value is None or id(value) not in replacements:fail(n,'native collection try requires a nonblocking queue operation')
            op=replacements[id(value)].args[0].value
            receiver=value.func.value if isinstance(value.func,ast.Attribute) else None
            if not isinstance(receiver,ast.Name) or handles[receiver.id][0]!='queue' or op not in (13,15,23):fail(n,'only Queue.put_nowait/get_nowait/timed get may be caught')
            typ=handler.type
            if (handler.name or not isinstance(typ,ast.Attribute) or not isinstance(typ.value,ast.Name) or aliases.get(typ.value.id)!='queue' or typ.attr!=('Full' if op==13 else 'Empty')):fail(handler,'native queue handler must catch its exact Full/Empty exception')
            if isinstance(body,ast.Assign) and (op not in (15,23) or len(body.targets)!=1 or not isinstance(body.targets[0],ast.Name)):fail(body,'native queue catch assignment must bind the received text locally')
            allowed.add(id(typ.value));caught[id(n)]=(op,body,handler)
            replacements[id(value)].args[0]=ast.Constant({13:21,15:22,23:24}[op])
    if len({m for _,m in handles.values()})>64:fail(main,'too many native collection allocations')
    for n in ast.walk(tree):
        if handles and isinstance(n,ast.Name) and n.id=='main':fail(n,'entry-local native collection lifetime forbids calling main as a function')
        if isinstance(n,ast.Name) and (n.id in handles or aliases.get(n.id) in MODULES) and id(n) not in allowed:
            fail(n,'native collection object escapes or unsupported operation')
        if isinstance(n,(ast.arg,ast.FunctionDef,ast.ClassDef,ast.ExceptHandler)):
            name=n.arg if isinstance(n,ast.arg) else n.name
            if name in handles:fail(n,'native collection binding shadows another scope')
    class Rewrite(ast.NodeTransformer):
        counter=0
        def visit_Call(self,n):return self.generic_visit(replacements.get(id(n),n))
        def visit_Try(self,n):
            if id(n) not in caught:fail(n,'general host exception unwinding remains unsupported')
            op,body,handler=caught[id(n)];self.counter+=1;name='__pyhost_queue_result_'+str(self.counter)
            load=lambda:ast.Name(id=name,ctx=ast.Load())
            helper=lambda fn:ast.Call(func=ast.Name(id=fn,ctx=ast.Load()),args=[load()],keywords=[])
            result=ast.Assign(targets=[ast.Name(id=name,ctx=ast.Store())],value=self.visit(body.value))
            good=[]
            if isinstance(body,ast.Assign):good.append(ast.Assign(targets=body.targets,value=helper(OUTCOME_PAYLOAD)))
            def sequence(stmts):
                out=[]
                for stmt in stmts:
                    r=self.visit(stmt);out.extend(r if isinstance(r,list) else [r])
                return out
            good.extend(sequence(n.orelse));bad=sequence(handler.body)
            branch=ast.If(test=load() if op==13 else helper(OUTCOME_OK),body=good or [ast.Pass()],orelse=bad)
            return [ast.copy_location(result,n),ast.copy_location(branch,n)]
    Rewrite().visit(tree)
