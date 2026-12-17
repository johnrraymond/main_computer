"""Shared SQLite object lowering. The native ABI owns database operations;
Bend retains evaluation order and exception/control-flow decisions."""
import ast
from .syntax import TranslationError

ERRORS = {'Error', 'DatabaseError', 'OperationalError', 'IntegrityError', 'ProgrammingError'}
IMPORTS = ERRORS | {'connect', 'Row', 'Connection', 'Cursor'}
METHODS = {
    'execute': (['sql','parameters'], {'parameters':ast.Tuple(elts=[],ctx=ast.Load())}),
    'executemany': (['sql','parameters'], {}),
    'executescript': (['sql_script'], {}),
    'fetchone': ([], {}), 'fetchall': ([], {}), 'commit': ([], {}), 'rollback': ([], {}),
}


def connection(c,n,sc):
    nodes,order=c.bind_call(n,['database','timeout','isolation_level'],{'timeout':5.0,'isolation_level':''},kwonly=['isolation_level'],sc=sc)
    return c.fn('String',['frame'],c.eval_nodes(nodes,sc,'String',['frame'],lambda v:[c.raw('sqlite_connect',[v[i] for i in order])]))


def method(c,n,sc,name):
    """Dispatch known source descriptors without stealing their methods.
    Native method binding is reviewed separately; unsupported argument shapes
    fail at the selected receiver, not by guessing a foreign operation."""
    if c.expanded_call(n):c.fail(n,'SQLite method argument expansion not linked',sc.module)
    explicit=[*n.args,*(k.value for k in n.keywords)]
    rows=c.method_rows(name)
    fdb_commit=name=='commit' and c.has_fdb_domain()
    def dispatch(v):
        receiver=v[0];cap=['frame',*v]
        def bad(kind,msg):return c.check(c.rawtext('text',msg),'String',cap,lambda r:[c.raw('error:'+kind,[r])])
        def bind(params,defaults,po,kw,invoke):
            try:nodes,order=c.bind_call(n,params,defaults,posonly=po,kwonly=kw,sc=sc)
            except TranslationError:return bad('TypeError','invalid '+name+' arguments')
            return c.eval_nodes(nodes[len(explicit):],sc,'String',cap,lambda extra:invoke([(*v[1:],*extra)[i] for i in order]))
        def branch(i):
            if i==len(rows):return bad('AttributeError','unknown instance method '+name)
            m,cls,owner,oc,f=rows[i]
            if f.args.vararg or f.args.kwarg:yes=bad('TypeError','variadic SQLite-overloaded source method not linked')
            else:
                p,d,po,k=c.params(f,1)
                yes=bind(p,d,po,k,lambda args:c.check(c.raw('module',['frame']),'String',list(dict.fromkeys(cap+args)),lambda root:[c.call(c.label(owner,oc+'.'+name),root,receiver,*args)]))
            return c.check(c.raw('isclass:'+m.name+'.'+cls,[receiver]),'String',cap,lambda flag:c.truth(flag,'String',cap,yes,branch(i+1)))
        p,d=METHODS[name]
        yes=bind(p,d,p,[],lambda args:[c.raw('sqlite_'+name,[receiver,*args])])
        other=branch(0)
        if fdb_commit:
            fdb_yes=bind([],{},[],[],lambda args:[c.raw('fdb_commit',[receiver,*args])])
            other=c.check(c.raw('is_fdb_transaction',[receiver]),'String',cap,lambda flag:c.truth(flag,'String',cap,fdb_yes,other))
        return c.check(c.raw('sqlite_is_resource',[receiver]),'String',cap,lambda flag:c.truth(flag,'String',cap,yes,other))
    return c.fn('String',['frame'],c.eval_nodes([n.func.value,*explicit],sc,'String',['frame'],dispatch))


def transaction(c,n,sc,receiver,body):
    """Connection context commits ordinary exits, rolls back errors, and
    does not close the connection. Assignment is part of the protected body."""
    item=n.items[0];cap=['frame',receiver]
    work=body
    if item.optional_vars is not None:
        assign=c.fn('ServiceFlow',['frame',receiver],c.assign(item.optional_vars,receiver,sc,cap))
        work=c.fn('ServiceFlow',['frame',receiver],c.flow_then(c.call(assign,'frame',receiver),cap,[c.call(body,'frame')]))
    flow=c.fresh('sqlflow');prior=c.fresh('sqlprior')
    rel=c.fresh('sqlrel')
    finish=c.fn('ServiceFlow',[('bad','Bool',False),rel,(prior,'ServiceFlow',False)],['match bad:', '  case True{}:', '    '+c.failed('ServiceFlow',rel),'  case False{}:', '    '+c.pure('ServiceFlow',prior)])
    def cleanup(cmd,original):
        return c.do('ServiceFlow',[(rel,'String',c.raw(cmd,[receiver]))],[c.call(finish,'Service.is_error('+rel+')',rel,original)])
    choose=c.fn('ServiceFlow',[(prior,'ServiceFlow',False),receiver],['match '+prior+':',
        '  case SFError{err}:',*c.indent(cleanup('sqlite_rollback','SFError{err}'),4),
        '  case other:',*c.indent(cleanup('sqlite_exit_ok','other'),4)])
    return c.check(c.raw('sqlite_enter',[receiver]),'ServiceFlow',cap,lambda _:c.do('ServiceFlow',[(flow,'ServiceFlow',c.call(work,'frame',receiver) if item.optional_vars is not None else c.call(body,'frame'))],[c.call(choose,flow,receiver)]))
