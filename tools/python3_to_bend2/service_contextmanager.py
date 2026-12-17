"""Closed, directly consumed single-yield context managers.

No generator is suspended or replayed: the caller suite executes at the yield
inside the declaring scope's existing structured try/with lowering. Caller
nonlocal control flow is restored only after successful generator cleanup.
This is not a first-class contextlib or arbitrary generator throw/close ABI.
"""
import ast


def prepare(c, mod, fn):
    if not fn.decorator_list:return
    from .service_objects import Scope
    if len(fn.decorator_list) != 1 or c.lookup_binding(fn.decorator_list[0], Scope(mod, top=True)) != ('foreign','contextlib','contextmanager'):
        return
    if fn.name.startswith('__'):c.fail(fn,'contextmanager special method not linked',mod)
    nodes=list(c.own_nodes(fn))
    yields=[n for n in nodes if isinstance(n,(ast.Yield,ast.YieldFrom))]
    if len(yields)!=1 or not isinstance(yields[0],ast.Yield):
        c.fail(fn,'contextmanager requires exactly one standalone yield',mod)
    y=yields[0];p=c.parents.get(y)
    if not isinstance(p,ast.Expr) or p.value is not y:
        c.fail(y,'contextmanager yield must be a standalone statement',mod)
    # Admit only unconditional, once-entered suspension sites. A protected
    # body is supported; conditional, loop and handler/finally suspension
    # require the full generator state machine.
    q=p
    while (parent:=c.parents.get(q)) is not fn:
        if not isinstance(parent,(ast.Try,ast.With)) or q not in parent.body:
            c.fail(y,'contextmanager yield needs an unconditional structured body',mod)
        q=parent
    if fn.args.vararg or fn.args.kwarg or any(isinstance(n,(ast.Return,ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda,ast.Nonlocal)) for n in nodes):
        c.fail(fn,'contextmanager requires a closed non-returning source body',mod)
    # Non-suppressing handlers (e.g. rollback followed by bare raise) may
    # run on the thrown body error. Suppression and exception substitution
    # need the complete contextlib exception protocol and are not admitted.
    for n in nodes:
        if isinstance(n,ast.ExceptHandler):
            if not n.body or not isinstance(n.body[-1],ast.Raise) or n.body[-1].exc is not None or any(isinstance(x,(ast.Break,ast.Continue)) for s in n.body for x in ast.walk(s)):
                c.fail(n,'contextmanager handler must end in bare raise',mod)
    fn._so_contextmanager_yield=p
    fn.decorator_list=[]


def marked(fn):
    return hasattr(fn,'_so_contextmanager_yield')


def exact_receiver(c,receiver,sc):
    """Prove a concrete class from a direct constructor or dominated local.

    Do not infer types from annotation spelling or from a field/method name.
    The local form requires a unique assignment in the function's outer suite
    before the statement containing the use; closures/rebindings are excluded.
    """
    node=receiver
    if isinstance(receiver,ast.Name) and sc.local(receiver.id):
        ancestor=receiver;child=receiver
        while ancestor is not None and not isinstance(ancestor,ast.FunctionDef):
            child=ancestor;ancestor=c.parents.get(ancestor)
        if ancestor is None or child not in ancestor.body:return None
        name=receiver.id
        if any(isinstance(x,ast.arg) and x.arg==name or isinstance(x,(ast.ExceptHandler,ast.MatchAs,ast.MatchStar)) and x.name==name or isinstance(x,ast.MatchMapping) and x.rest==name or isinstance(x,(ast.Global,ast.Nonlocal)) and name in x.names or isinstance(x,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) and x.name==name or isinstance(x,ast.alias) and (x.asname or x.name.split('.')[0])==name for x in ast.walk(ancestor)):
            return None
        writes=[x for x in ast.walk(ancestor) if isinstance(x,ast.Name) and x.id==name and isinstance(x.ctx,(ast.Store,ast.Del))]
        if len(writes)!=1:return None
        assignment=c.parents.get(writes[0])
        if not isinstance(assignment,ast.Assign) or assignment.targets!=writes or assignment not in ancestor.body[:ancestor.body.index(child)]:return None
        node=assignment.value
    if not isinstance(node,ast.Call):return None
    ref=c.lookup_binding(node.func,sc)
    if ref and ref[0] in ('class','local_export'):
        mod=c.modules[ref[1]];cls=ref[2]
        if cls in mod.classes:return mod,cls
    return None


def receiver_owners(c,receiver,name,sc):
    """Return possible lexical method owners, or None for unknown receivers."""
    cls=getattr(sc,'cls',None)
    if cls and isinstance(receiver,ast.Name) and receiver.id=='self':
        family=c.class_family(sc.module,cls)
    else:
        exact=exact_receiver(c,receiver,sc)
        if exact is None:return None
        family=[exact]
    return [c.method_owner(m,k,name) for m,k in family]


def resolve(c, ctx, sc):
    if not isinstance(ctx,ast.Call):return None
    ref=c.lookup_binding(ctx.func,sc)
    if ref and ref[0]=='local_export':
        mod=c.modules[ref[1]];fn=mod.functions.get(ref[2])
        if fn is not None and marked(fn):return mod,None,fn,None
    if isinstance(ctx.func,ast.Attribute):
        receiver=ctx.func.value
        owners=receiver_owners(c,receiver,ctx.func.attr,sc)
        if owners and any(o and marked(o[2]) for o in owners):
            first=owners[0]
            if not first or not marked(first[2]) or any(not o or o[0] is not first[0] or o[1:]!=first[1:] for o in owners):
                c.fail(ctx,'contextmanager virtual inheritance not linked',sc.module)
            return *first,receiver
    return None


def potentially_marked(c,receiver,name,sc):
    owners=receiver_owners(c,receiver,name,sc)
    if owners is not None:return any(o and marked(o[2]) for o in owners)
    return any(marked(f) for _,_,_,_,f in c.method_rows(name))


def reject_call(c,n,sc):
    if resolve(c,n,sc) or isinstance(n.func,ast.Attribute) and potentially_marked(c,n.func.value,n.func.attr,sc):
        c.fail(n,'contextmanager requires a direct with invocation',sc.module)


def emit(c,n,sc,target,*,bound=False,caller_body=None):
    mod,cls,fn,receiver=target
    if getattr(sc,'contextmanager_yield',None):c.fail(n,'nested generator contextmanager declaration use not linked',sc.module)
    if fn in getattr(c,'active_contextmanagers',set()):c.fail(n,'recursive contextmanager not linked',sc.module)
    item=n.items[0];ctx=item.context_expr
    caller_body=caller_body or c.block(n.body,sc)
    if item.optional_vars is not None:
        assign=c.fn('ServiceFlow',['frame','yielded'],c.assign(item.optional_vars,'yielded',sc,['frame','yielded']))
        caller_body=c.fn('ServiceFlow',['frame','yielded'],c.flow_then(c.call(assign,'frame','yielded'),['frame'],[c.call(caller_body,'frame')]))
    else:
        caller_body=c.fn('ServiceFlow',['frame','yielded'],[c.call(caller_body,'frame')])
    gsc=c.scope_for(mod,fn);gsc.cls=cls;gsc.method_name=fn.name
    # Separate frame is essential: caller's locals, globals, exception
    # aliases and the manager's locals must not overwrite each other.
    caller_key='__so_cm_caller';tag_key='__so_cm_flow';value_key='__so_cm_value';error_key='__so_cm_error'
    def spill(tag,value=None):
        def put_tag():return c.check(c.rawtext('text',tag),'ServiceFlow',['frame'],lambda t:c.flow_action(c.raw('put:'+tag_key,['frame',t])))
        if value is None:return put_tag()
        return c.check(c.raw('put:'+value_key,['frame',value]),'ServiceFlow',['frame'],lambda _:put_tag())
    # Bend pattern bindings are affine. Transfer the error handle once to a
    # duplicable typed parameter before storing and returning it.
    save_error=c.fn('ServiceFlow',['frame','err'],c.check(c.raw('put:'+error_key,['frame','err']),'ServiceFlow',['err'],lambda _:[c.pure('ServiceFlow','SFError{err}')]))
    save=c.fn('ServiceFlow',[('result','ServiceFlow',False),'frame'],['match result:',
        '  case SFNormal{}:','    '+c.pure('ServiceFlow','SFNormal{}'),
        '  case SFError{err}:','    '+c.call(save_error,'frame','err'),
        '  case SFReturn{value}:',*c.indent(spill('return','value'),4),
        '  case SFBreak{}:',*c.indent(spill('break'),4),
        '  case SFContinue{}:',*c.indent(spill('continue'),4)])
    yielded=fn._so_contextmanager_yield.value.value or ast.Constant(value=None)
    def at_yield():
        return c.fn('ServiceFlow',['frame'],c.eval_nodes([yielded],gsc,'ServiceFlow',['frame'],lambda v:c.check(c.raw('get:'+caller_key,['frame']),'ServiceFlow',['frame',*v],lambda caller:c.do('ServiceFlow',[('result','ServiceFlow',c.call(caller_body,caller,v[0]))],[c.call(save,'result','frame')]))))
    gsc.contextmanager_yield=(fn._so_contextmanager_yield,at_yield)
    if not hasattr(c,'active_contextmanagers'):c.active_contextmanagers=set()
    c.active_contextmanagers.add(fn)
    try:body=c.block(fn.body,gsc)
    finally:c.active_contextmanagers.remove(fn)
    def restore():
        def choose(tag):
            def branch(i):
                choices=[('return',c.check(c.raw('get:'+value_key,['frame']),'ServiceFlow',[],lambda v:[c.pure('ServiceFlow','SFReturn{'+v+'}') ])),('break',[c.pure('ServiceFlow','SFBreak{}')]),('continue',[c.pure('ServiceFlow','SFContinue{}')])]
                if i==len(choices):return [c.pure('ServiceFlow','SFNormal{}')]
                key,yes=choices[i]
                return c.check(c.rawtext('text',key),'ServiceFlow',['frame',tag],lambda k:c.check(c.raw('eq',[tag,k]),'ServiceFlow',['frame',tag],lambda same:c.truth(same,'ServiceFlow',['frame',tag],yes,branch(i+1))))
            return branch(0)
        return c.check(c.raw('get:'+tag_key,['frame']),'ServiceFlow',['frame'],choose)
    # PEP 479: a StopIteration originating in the manager is a RuntimeError;
    # the exact caller exception thrown through the yield remains unchanged.
    def boundary_error():
        def convert():
            return c.check(c.rawtext('text','generator raised StopIteration'),'ServiceFlow',['err'],lambda msg:c.check(c.raw('catch',['err']),'ServiceFlow',[msg],lambda cause:c.do('ServiceFlow',[('wrapped','String',c.raw('error_from:RuntimeError',[msg,cause]))],[c.pure('ServiceFlow','SFError{wrapped}') ])))
        def compare(saved):
            k=c.fn('ServiceFlow',[('same','Bool',False),'err'],['match same:','  case True{}:','    '+c.pure('ServiceFlow','SFError{err}'),'  case False{}:',*c.indent(convert(),4)])
            return [c.call(k,'String.eq(err,'+saved+')','err')]
        return c.check(c.raw('erris:StopIteration',['err']),'ServiceFlow',['frame','err'],lambda flag:c.truth(flag,'ServiceFlow',['frame','err'],c.check(c.raw('get:'+error_key,['frame']),'ServiceFlow',['err'],compare,allow_error=True),[c.pure('ServiceFlow','SFError{err}')]))
    # Likewise, checking StopIteration and subsequently propagating the
    # original exception requires a duplicable owner, not a pattern binding.
    finish_error=c.fn('ServiceFlow',['frame','err'],boundary_error())
    finish=c.fn('ServiceFlow',[('result','ServiceFlow',False),'frame'],['match result:','  case SFNormal{}:',*c.indent(restore(),4),'  case SFError{err}:','    '+c.call(finish_error,'frame','err'),'  case other:','    '+c.pure('ServiceFlow','other')])
    params,defaults,po,kw=c.params(fn,1 if receiver is not None else 0)
    nodes,order=c.bind_call(ctx,params,defaults,posonly=po,kwonly=kw,sc=sc)
    if receiver is not None:params=['self',*params]
    def launch(v):
        args=([v[0]] if receiver is not None else [])+[v[i+(receiver is not None)] for i in order]
        # Allocate under the SAME logical task root, just as ordinary calls.
        def frame_ready(gframe):
            caps=['frame',gframe,*args]
            def bind(i):
                if i<len(params):return c.check(c.raw('put:'+params[i],[gframe,args[i]]),'ServiceFlow',caps,lambda _:bind(i+1))
                return c.check(c.raw('put:'+caller_key,[gframe,'frame']),'ServiceFlow',caps,lambda _:c.check(c.rawtext('text','normal'),'ServiceFlow',[gframe],lambda tag:c.check(c.raw('put:'+tag_key,[gframe,tag]),'ServiceFlow',[gframe],lambda _:c.check(c.raw('none'),'ServiceFlow',[gframe],lambda null:c.check(c.raw('put:'+error_key,[gframe,null]),'ServiceFlow',[gframe],lambda _:c.do('ServiceFlow',[('result','ServiceFlow',c.call(body,gframe))],[c.call(finish,'result',gframe)]))))))
            return bind(0)
        return c.check(c.raw('module',['frame']),'ServiceFlow',['frame',*v],lambda root:c.check(c.raw('frame',[root]),'ServiceFlow',['frame',*v],frame_ready))
    if bound:
        return c.fn('ServiceFlow',['frame','receiver'],c.eval_nodes(nodes,sc,'ServiceFlow',['frame','receiver'],lambda v:launch(['receiver',*v])))
    return c.fn('ServiceFlow',['frame'],c.eval_nodes(([receiver] if receiver is not None else [])+nodes,sc,'ServiceFlow',['frame'],launch))


def dynamic_rows(c, ctx, sc):
    """Unknown receiver: dispatch by actual linked class, not annotations."""
    if not isinstance(ctx,ast.Call) or not isinstance(ctx.func,ast.Attribute):return []
    if receiver_owners(c,ctx.func.value,ctx.func.attr,sc) is not None:return []
    rows=c.method_rows(ctx.func.attr)
    if not any(marked(f) for _,_,_,_,f in rows):return []
    if ctx.args or ctx.keywords:c.fail(ctx,'dynamic contextmanager requires zero explicit arguments',sc.module)
    return rows


def emit_dynamic(c,n,sc,rows):
    ctx=n.items[0].context_expr
    body=c.block(n.body,sc)
    helpers={}
    def dispatch(v):
        receiver=v[0];cap=['frame',receiver]
        def branch(i):
            if i==len(rows):
                return c.check(c.rawtext('text','unknown instance context method '+ctx.func.attr),'ServiceFlow',cap,lambda msg:c.flow_action(c.raw('error:AttributeError',[msg])))
            m,cls,owner,oc,fn=rows[i]
            key=(owner.name,oc,fn.name)
            if key not in helpers:
                if marked(fn):
                    helpers[key]=emit(c,n,sc,(owner,oc,fn,ctx.func.value),bound=True,caller_body=body)
                else:
                    # Ordinary source methods may return a native or source context.
                    p,d,po,kw=c.params(fn,1)
                    nodes,order=c.bind_call(ctx,p,d,posonly=po,kwonly=kw,sc=sc)
                    def ordinary(args):
                        return c.check(c.raw('module',['frame']),'ServiceFlow',['frame','receiver',*args],lambda root:c.check(c.call(c.label(owner,oc+'.'+fn.name),root,'receiver',*[args[j] for j in order]),'ServiceFlow',['frame'],lambda value:c.enter_context(n,sc,value,body)))
                    helpers[key]=c.fn('ServiceFlow',['frame','receiver'],c.eval_nodes(nodes,sc,'ServiceFlow',['frame','receiver'],ordinary))
            yes=[c.call(helpers[key],'frame',receiver)]
            return c.check(c.raw('isclass:'+m.name+'.'+cls,[receiver]),'ServiceFlow',cap,lambda flag:c.truth(flag,'ServiceFlow',cap,yes,branch(i+1)))
        return branch(0)
    return c.fn('ServiceFlow',['frame'],c.eval_nodes([ctx.func.value],sc,'ServiceFlow',['frame'],dispatch))
