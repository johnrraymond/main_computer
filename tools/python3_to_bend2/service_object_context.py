"""Source context managers using the existing linked method and ServiceFlow ABI.

The admitted exit protocol observes only whether an exception occurred, via
None tests of either exception argument. Other observations of exception type,
exception value or traceback remain outside this restricted lowering.
"""
import ast


def validate_method(c, mod, fn):
    a=fn.args
    count=1 if fn.name=='__enter__' else 4
    if fn.decorator_list or len(a.args)!=count or a.args[0].arg!='self' or a.defaults or a.posonlyargs or a.kwonlyargs or a.vararg or a.kwarg:
        c.fail(fn,'source context protocol requires ordinary fixed positional methods',mod)
    if any(isinstance(x,(ast.Yield,ast.YieldFrom,ast.Await)) for x in ast.walk(fn)):
        c.fail(fn,'source context protocol cannot suspend',mod)
    if fn.name=='__exit__':
        typ,exc,tb=(x.arg for x in a.args[1:])
        for x in ast.walk(fn):
            if not isinstance(x,ast.Name) or x.id not in (typ,exc,tb):continue
            parent=c.parents.get(x)
            if (x.id==tb or not isinstance(x.ctx,ast.Load) or not isinstance(parent,ast.Compare)
                or len(parent.ops)!=1 or not isinstance(parent.ops[0],(ast.Is,ast.IsNot))
                or not any(isinstance(y,ast.Constant) and y.value is None for y in [parent.left,*parent.comparators])):
                c.fail(x,'source context exit supports only exception-type None tests or exception-value None tests; other observation not linked',mod)


def context_rows(c):
    rows=[]
    for m in c.modules.values():
        for cls in m.classes:
            enter=c.method_owner(m,cls,'__enter__');exit_=c.method_owner(m,cls,'__exit__')
            if enter and exit_:rows.append((m,cls,enter,exit_))
    return rows


def dispatch_context(c,n,sc,receiver,body,rows,fallback):
    cap=['frame',receiver]
    def branch(i):
        if i==len(rows):return fallback()
        m,cls,enter,exit_=rows[i]
        yes=emit(c,n,sc,receiver,body,enter,exit_)
        return c.check(c.raw('isclass:'+m.name+'.'+cls,[receiver]),'ServiceFlow',cap,
                       lambda flag:c.truth(flag,'ServiceFlow',cap,yes,branch(i+1)))
    return branch(0)


def emit(c,n,sc,receiver,body,enter,exit_):
    """Acquire once; execute target assignment/body; unwind every resulting flow."""
    en=c.label(enter[0],enter[1]+'.__enter__')
    ex=c.label(exit_[0],exit_[1]+'.__exit__')
    flow=c.fresh('prior');result=c.fresh('exit');null=c.fresh('none');marker=c.fresh('type')
    # Return truth is observed only for an exceptional body. An exit error
    # supersedes any saved control flow, including return/break/continue.
    decide=c.fn('ServiceFlow',[('suppressed','Bool',False),'err'],[
        'match suppressed:','  case True{}:','    '+c.pure('ServiceFlow','SFNormal{}'),
        '  case False{}:','    '+c.pure('ServiceFlow','SFError{err}')])
    complete=c.fn('ServiceFlow',[('bad','Bool',False),result,(flow,'ServiceFlow',False)],[
        'match bad:','  case True{}:','    '+c.failed('ServiceFlow',result),
        '  case False{}:','    match '+flow+':','      case SFError{err}:',
        *c.indent(c.do('ServiceFlow',[('suppressed','Bool','Service.truth('+result+')')],[c.call(decide,'suppressed','err')]),8),
        '      case other:','        '+c.pure('ServiceFlow','other')])
    def unwind(exceptional):
        binds=[(null,'String',c.raw('none'))]
        if exceptional:binds.append((marker,'String',c.raw('true')))
        binds.append((result,'String',c.call(ex,'root',receiver,marker if exceptional else null,marker if exceptional else null,null)))
        return c.do('ServiceFlow',binds,[c.call(complete,'Service.is_error('+result+')',result,'SFError{err}' if exceptional else 'other')])
    # Transfer pattern bindings to typed parameters before __exit__ can
    # suspend. GC instrumentation can pin these explicit owners; it must
    # not infer ownership of pattern-bound exception/flow handles.
    error_exit=c.fn('ServiceFlow',['root',receiver,'err'],unwind(True))
    ordinary_exit=c.fn('ServiceFlow',['root',receiver,('other','ServiceFlow',True)],unwind(False))
    after=c.fn('ServiceFlow',[(flow,'ServiceFlow',False),'root',receiver],[
        'match '+flow+':','  case SFError{err}:','    '+c.call(error_exit,'root',receiver,'err'),
        '  case other:','    '+c.call(ordinary_exit,'root',receiver,'other')])
    item=n.items[0]
    def run(root):
        # The helper has an explicit root parameter, but the generated name
        # returned by check() is not necessarily the literal "root".
        def work(value):
            if item.optional_vars is None:action=c.call(body,'frame')
            else:
                bind=c.fn('ServiceFlow',['frame',value],c.assign(item.optional_vars,value,sc,['frame',value]))
                suite=c.fn('ServiceFlow',['frame',value],c.flow_then(c.call(bind,'frame',value),['frame'],[c.call(body,'frame')]))
                action=c.call(suite,'frame',value)
            return c.do('ServiceFlow',[(flow,'ServiceFlow',action)],[c.call(after,flow,root,receiver)])
        return c.check(c.call(en,root,receiver),'ServiceFlow',['frame',receiver,root],work)
    return c.check(c.raw('module',['frame']),'ServiceFlow',['frame',receiver],run)
