"""Closed-world synchronous generator continuations.

Generator bodies are emitted as Bend control flow; native state contains only
an identity, lexical frame, continuation label and running/exhausted flags.
No Python evaluation or replay. Suspension inside protected regions and the
send/throw/close protocols are deliberately rejected, not approximated.
"""
import ast
from .service_objects import Scope, const, mkname


def generator_nodes(c, fn):
    return [n for n in c.own_nodes(fn) if isinstance(n, (ast.Yield, ast.YieldFrom))]


def enabled(c):
    if getattr(c, 'generator_runtime', False): return True
    for mod in c.modules.values():
        for n in ast.walk(mod.tree):
            if isinstance(n, (ast.Yield, ast.YieldFrom)): return True
            if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in ('next', 'iter', 'zip', 'reversed'): return True
            if isinstance(n, ast.GeneratorExp):
                parent=c.parents.get(n)
                immediate=(isinstance(parent,ast.Call) and (isinstance(parent.func,ast.Name) and parent.func.id in ('all','any','sum','list','tuple','set','dict','sorted') or isinstance(parent.func,ast.Attribute) and parent.func.attr=='join'))
                if not immediate or len(n.generators)>1: return True
    return False


def compile_body(c, fn, sc):
    c.generator_runtime=True
    # Nested function declarations are already registered by compile_function.
    ys=set(generator_nodes(c,fn))
    for n in c.own_nodes(fn):
        if isinstance(n,ast.Return) and n.value is not None and not (isinstance(n.value,ast.Constant) and n.value.value is None):
            c.fail(n,'generator return value requires StopIteration.value protocol',sc.module)
    for n in ys:
        p=c.parents.get(n)
        if not isinstance(p,ast.Expr) or p.value is not n:
            c.fail(n,'generator send/result protocol requires a standalone yield',sc.module)
        while p is not None and p is not fn:
            if isinstance(p,(ast.Try,ast.With,ast.AsyncWith,ast.AsyncFor)):
                c.fail(n,'generator suspension across protected region requires close/throw cleanup',sc.module)
            p=c.parents.get(p)
    label='SOG.'+c.fresh('gen')
    states=[]
    def step(body,name=None):return c.fn('String',['gen','frame'],body,name=name)
    def jump(target):return [c.call(target,'gen','frame')]
    end=step([c.pure('String','"n"')])
    def after_flow(action, onward):
        f=c.fresh('flow')
        k=c.fn('String',[(f,'ServiceFlow',False),'gen','frame'],['match '+f+':','  case SFNormal{}:',*c.indent(jump(onward),4),'  case SFError{err}:','    '+c.pure('String','err'),'  case SFReturn{value}:','    '+c.pure('String','"n"'),'  case other:','    IO.die(String,1,"invalid generator continuation flow")'])
        return c.do('String',[(f,'ServiceFlow',action)],[c.call(k,f,'gen','frame')])
    def save_yield(value,next_state):
        state=len(states);states.append(next_state)
        return c.check(c.raw('gen_set:'+str(state),['gen']),'String',['gen','frame',value],lambda _:[c.pure('String',value)])
    def loop_iterator(expr,target,body,otherwise,after,break_target=None,continue_target=None,delegate=False):
        key='__so_'+c.fresh('geniter');sc.locals.add(key)
        loop='SOG.'+c.fresh('genloop')
        if delegate:
            success=lambda item:save_yield(item,loop)
        else:
            inner=sequence(body,loop,after,loop)
            assign=c.fn('ServiceFlow',['frame','item'],c.assign(target,'item',sc,['frame','item']))
            success=lambda item:after_flow(c.call(assign,'frame',item),inner)
        exhausted=sequence(otherwise,after,break_target,continue_target)
        def got(item):
            good=c.fn('String',[('bad','Bool',False),'gen','frame',item],['match bad:','  case True{}:','    '+c.pure('String',item),'  case False{}:',*c.indent(success(item),4)])
            k=c.fn('String',[('end','Bool',False),'gen','frame',item],['match end:','  case True{}:',*c.indent(jump(exhausted),4),'  case False{}:','    '+c.call(good,'Service.is_error('+item+')','gen','frame',item)])
            return [c.call(k,'Service.is_end('+item+')','gen','frame',item)]
        def poll(it):
            item=c.fresh('item');return c.do('String',[(item,'String',c.call('SOGenerator.next',it))],got(item))
        step(c.check(c.raw('get:'+key,['frame']),'String',['gen','frame'],poll),loop)
        return step(c.eval_nodes([expr],sc,'String',['gen','frame'],lambda v:c.check(c.raw('iter',v),'String',['gen','frame'],lambda it:c.check(c.raw('put:'+key,['frame',it]),'String',['gen','frame'],lambda _:jump(loop)))))
    def sequence(body,after,br=None,cont=None):
        for n in reversed(body):
            if isinstance(n,ast.Expr) and isinstance(n.value,ast.Yield):
                after=step(c.eval_nodes([n.value.value or const(None)],sc,'String',['gen','frame'],lambda v:save_yield(v[0],after)))
            elif isinstance(n,ast.Expr) and isinstance(n.value,ast.YieldFrom):
                after=loop_iterator(n.value.value,None,[],[],after,br,cont,delegate=True)
            elif isinstance(n,ast.Return):
                # Iteration-only return. Do not silently drop a non-None return.
                if n.value is not None and not (isinstance(n.value,ast.Constant) and n.value.value is None):c.fail(n,'generator return value requires StopIteration.value protocol',sc.module)
                after=end
            elif isinstance(n,ast.Break):
                if br is None:c.fail(n,'generator break outside loop',sc.module)
                after=br
            elif isinstance(n,ast.Continue):
                if cont is None:c.fail(n,'generator continue outside loop',sc.module)
                after=cont
            elif isinstance(n,ast.If):
                yes=sequence(n.body,after,br,cont);no=sequence(n.orelse,after,br,cont)
                after=step(c.eval_nodes([n.test],sc,'String',['gen','frame'],lambda v:c.truth(v[0],'String',['gen','frame'],jump(yes),jump(no))))
            elif isinstance(n,ast.For):
                after=loop_iterator(n.iter,n.target,n.body,n.orelse,after,br,cont)
            elif isinstance(n,ast.While):
                loop='SOG.'+c.fresh('genwhile');yes=sequence(n.body,loop,after,loop);no=sequence(n.orelse,after,br,cont)
                step(c.eval_nodes([n.test],sc,'String',['gen','frame'],lambda v:c.truth(v[0],'String',['gen','frame'],jump(yes),jump(no))),loop);after=loop
            else:
                if any(x in ys for x in ast.walk(n)):c.fail(n,'generator suspension statement not lowered',sc.module)
                action=c.stmt(n,sc);after=step(after_flow(c.call(action,'frame'),after))
        return after
    start=sequence(fn.body,end)
    # First execution uses -1; each subsequent state is the continuation of
    # precisely one yield site. It never replays an already executed prefix.
    def dispatch(i):
        if i==len(states):return jump(start)
        return c.check(c.raw('gen_state:'+str(i),['gen']),'String',['gen','frame'],lambda flag:c.truth(flag,'String',['gen','frame'],jump(states[i]),dispatch(i+1)))
    c.fn('String',['gen','frame'],dispatch(0),name=label)
    c.generator_targets.append(label)
    return label


def expression(c,n,sc):
    if sc.top:c.fail(n,'module generator expression requires declaration-order lexical frame',sc.module)
    if any(g.is_async for g in n.generators):c.fail(n,'asynchronous generator not linked',sc.module)
    if any(isinstance(x,ast.NamedExpr) for x in ast.walk(n)):c.fail(n,'generator named expression outer binding not linked',sc.module)
    c.generator_runtime=True
    # The first iterable is evaluated and iter() called in the enclosing
    # scope immediately, not when next() first enters the body.
    arg='_gen_outer_'+c.fresh('outer')
    body=[ast.Expr(value=ast.Yield(value=n.elt))]
    for i,g in reversed(list(enumerate(n.generators))):
        for cond in reversed(g.ifs):body=[ast.If(test=cond,body=body,orelse=[])]
        body=[ast.For(target=g.target,iter=mkname(arg) if i==0 else g.iter,body=body,orelse=[])]
    fn=ast.copy_location(ast.FunctionDef(name='_generator_expression',args=ast.arguments(posonlyargs=[],args=[ast.arg(arg=arg)],kwonlyargs=[],kw_defaults=[],defaults=[]),body=body,decorator_list=[]),n)
    ast.fix_missing_locations(fn)
    c.parents.update({child:parent for parent in ast.walk(fn) for child in ast.iter_child_nodes(parent)})
    label=c.label(sc.module,'@genexpr:'+c.fresh('genexpr'))
    c.compile_function(sc.module,'@genexpr',fn,outer=sc,label=label)
    return c.fn('String',['frame'],c.eval_nodes([n.generators[0].iter],sc,'String',['frame'],lambda v:c.check(c.raw('iter',v),'String',['frame'],lambda it:c.check(c.raw('module',['frame']),'String',['frame',it],lambda root:[c.call(label,root,'frame',it)]))))


def emit_runtime(c):
    if not enabled(c):return
    targets=c.generator_targets
    def choose(i):
        if i==len(targets):return ['IO.die(String,1,"unlinked generator continuation")']
        label=targets[i]
        yes=[c.call(label,'gen','frame')]
        return c.check(c.raw('gen_is:'+label,['gen']),'String',['gen','frame'],lambda flag:c.truth(flag,'String',['gen','frame'],yes,choose(i+1)))
    c.fn('String',['gen','frame'],choose(0),name='SOGenerator.resume')
    c.fn('String',['gen'],c.check(c.raw('gen_enter',['gen']),'String',['gen'],lambda flag:c.truth(flag,'String',['gen'],c.check(c.raw('gen_frame',['gen']),'String',['gen'],lambda frame:c.do('String',[('result','String',c.call('SOGenerator.resume','gen',frame))],['SOGenerator.release(Service.is_end(result),gen,result)'])),[c.pure('String','"n"')])),name='SOGenerator.advance')
    fallback=c.call('SOWs.iter_next','it') if c.has_websocket_domain() else 'Service.raw("next",it)'
    if c.has_websocket_domain():c.ws_runtime=True;c.callback_calls.update((1,2))
    c.fn('String',['it'],c.check(c.raw('is_generator',['it']),'String',['it'],lambda flag:c.truth(flag,'String',['it'],['SOGenerator.advance(it)'],[fallback])),name='SOGenerator.next')
    from pathlib import Path
    c.defs.append(Path(__file__).with_name('service_generators.bend').read_text(encoding='utf8'))
    # Arithmetic and truth use the same exact source object semantics.
    c.fn('String',['a','b'],[c.raw('add',['a','b'])],name='SOGenerator.add')


def consumer(c,n,sc,name):
    def E(body):return c.fn('String',['frame'],body)
    a=n.args
    if name in ('all','any','sum','list','tuple','set','dict','sorted') and len(a)>=1 and isinstance(a[0],ast.GeneratorExp):
        g=a[0]
        simple=len(g.generators)==1 and not g.generators[0].is_async and c.simple_unpack_target(g.generators[0].target) and not any(isinstance(x,(ast.GeneratorExp,ast.ListComp,ast.DictComp,ast.SetComp,ast.NamedExpr,ast.Lambda)) for x in ast.walk(g) if x is not g)
        if simple and (name!='sum' or len(a)==1 or len(a)==2 and isinstance(a[1],ast.Constant) and type(a[1].value) is int):return None
    if name=='iter' and len(a)==1:return E(c.eval_nodes(a,sc,'String',['frame'],lambda v:[c.raw('iter',v)]))
    if name=='next' and len(a) in (1,2):
        return E(c.eval_nodes(a if len(a)==2 else [a[0],const(None)],sc,'String',['frame'],lambda v:[c.call('SOGenerator.next_value',*v,'True{}' if len(a)==2 else 'False{}')]))
    if name in ('all','any') and len(a)==1:
        return E(c.eval_nodes(a,sc,'String',['frame'],lambda v:c.check(c.raw('iter',v),'String',[],lambda it:[c.call('SOGenerator.quantify',it,'True{}' if name=='all' else 'False{}')])))
    if name=='sum' and len(a) in (1,2):
        return E(c.eval_nodes(a if len(a)==2 else [a[0],const(0)],sc,'String',['frame'],lambda v:c.check(c.raw('iter',[v[0]]),'String',[v[1]],lambda it:[c.call('SOGenerator.sum_loop',it,v[1])])))
    if name in ('list','tuple','set','dict','sorted') and len(a)==1:
        # Preserve ordinary object conversion semantics, notably tuple identity
        # and dict copy. Only iterator/generator values need a Bend consumer.
        cmd={'list':'list_from','tuple':'tuple_from','set':'set_from','dict':'dictcopy','sorted':'sorted'}[name]
        return E(c.eval_nodes(a,sc,'String',['frame'],lambda v:c.check(c.raw('needs_iter_consume',v),'String',v,lambda flag:c.truth(flag,'String',v,c.check(c.call('SOGenerator.materialize',v[0]),'String',[],lambda material:[c.raw(cmd,[material])]),[c.raw(cmd,v)]))))
    return None
