"""Runtime local imports for the closed source deployment.

The linker enrolls source modules, not executable files supplied at runtime.
Function-local imports execute the enrolled initializer at the import site.
Dynamic import_module selects only an enrolled local module; arbitrary native
extension loading, import hooks, reload and import-path mutation are excluded.
"""
import ast
from .service_objects import Scope, const, mkname, FOREIGN_IMPORTS


def rows(c,mod,n):
    if isinstance(n,ast.Import):return [(a.name,None,a.asname or a.name.split('.')[0]) for a in n.names]
    base=n.module or ''
    if n.level:
        pkg=mod.name if mod.path.endswith('/__init__.py') else mod.name.rpartition('.')[0];parts=pkg.split('.') if pkg else []
        if n.level>len(parts):c.fail(n,'relative runtime import escapes package',mod)
        base='.'.join(parts[:len(parts)-n.level+1]+([base] if base else []))
    return [(base,a.name,a.asname or a.name) for a in n.names]


def scopes(mod):
    for name,fn in mod.functions.items():
        if name=='__getattr__' and mod.deferred_module_hook:continue
        yield fn
    for cls in (mod.classes,mod.classmethods,mod.properties):
        for methods in cls.values():yield from methods.values()


def prelink(c):
    # Discover function-local import dependencies before method dispatch is
    # constructed. No module initialization is moved to compilation time.
    done=set();c.lazy_modules=set();c.runtime_module_objects=False
    while True:
        pending=[m for m in c.modules.values() if m.name not in done]
        if not pending:break
        for mod in pending:
            done.add(mod.name)
            if mod.value_library:continue
            for fn in scopes(mod):
                for n in ast.walk(fn):
                    if isinstance(n,(ast.Import,ast.ImportFrom)):
                        for base,member,_ in rows(c,mod,n):
                            dep=c.local_module(base,mod,n)
                            if dep:
                                c.lazy_modules.add(dep.name)
                                if member and member not in dep.bindings and dep.path.endswith('/__init__.py'):
                                    child=c.local_module(base+'.'+member,mod,n)
                                    if child:c.lazy_modules.add(child.name)
                    if isinstance(n,ast.Call):
                        # Explicitly enrolled literal import_module requests
                        # plus variable-name selection from the closed registry.
                        ref=c.lookup_binding(n.func,Scope(mod,top=True))
                        if ref==('foreign','importlib','import_module'):
                            c.runtime_module_objects=True
                            if n.args and isinstance(n.args[0],ast.Constant) and type(n.args[0].value) is str and not n.args[0].value.startswith('.'):
                                dep=c.local_module(n.args[0].value,mod,n)
                                if dep:c.lazy_modules.add(dep.name)
    if c.runtime_module_objects:c.lazy_modules.update(c.modules)
    # A lazy import may first initialize parents and transitive dependencies.
    pending=list(c.lazy_modules)
    while pending:
        m=c.modules[pending.pop()]
        for name in [*m.parents,*[x[1] for x in m.initializers if x[0]=='import']]:
            if name not in c.lazy_modules:c.lazy_modules.add(name);pending.append(name)


def local_binding(c,mod,n):
    out=[]
    for base,member,alias in rows(c,mod,n):
        if alias=='*':c.fail(n,'star runtime imports not linked',mod)
        dep=c.modules.get(base)
        if dep is not None:
            if member is None:
                if '.' in base and alias==base.split('.')[0]:
                    if alias not in c.modules:c.fail(n,'implicit namespace runtime import requires explicit alias',mod)
                    binding=('local_namespace',alias,base)
                else:binding=('local_module',base)
            elif member in dep.functions or member in dep.classes:
                if member=='__getattr__' and dep.deferred_module_hook:c.fail(n,'runtime import hook not linked',mod)
                binding=('local_export',base,member)
            elif member in dep.errors:binding=('source_error',base,member)
            elif member in dep.imports and member not in dep.value_imports:binding=dep.imports[member]
            elif member in dep.bindings:binding=('value_import',base,member)
            elif base+'.'+member in c.modules:
                dep=c.modules[base+'.'+member];binding=('local_module',dep.name)
            else:c.fail(n,'runtime import unbound local export '+base+'.'+member,mod)
            out.append((alias,dep.name,binding));continue
        if base not in FOREIGN_IMPORTS or member and FOREIGN_IMPORTS[base] is not None and member not in FOREIGN_IMPORTS[base]:c.fail(n,'runtime foreign import unavailable: '+base+('.'+member if member else ''),mod)
        # Native bindings have no Python import-time code. The admitted
        # foreign APIs already have explicit native adapters.
        out.append((alias,None,('foreign',base,member)))
    return out


def scope_import(c,mod,fn,n,locals_,local_imports):
    parsed=local_binding(c,mod,n)
    parent=c.parents.get(n)
    block=next((v for _,v in ast.iter_fields(parent) if isinstance(v,list) and n in v),[]) if parent else []
    after={x for st in block[block.index(n)+1:] for x in ast.walk(st)} if n in block else set()
    # A guarded import dominates following statements when every handler
    # unconditionally raises and there is no finally/else path. On the
    # successful path the native import is statically linked.
    if (isinstance(parent,ast.Try) and parent.body==[n] and not parent.orelse and not parent.finalbody
            and parent.handlers and all(len(h.body)==1 and isinstance(h.body[0],ast.Raise) for h in parent.handlers)):
        grand=c.parents.get(parent)
        outer=next((v for _,v in ast.iter_fields(grand) if isinstance(v,list) and parent in v),[]) if grand else []
        if parent in outer:after.update(x for st in outer[outer.index(parent)+1:] for x in ast.walk(st))
    for alias,_,binding in parsed:
        if alias in locals_ or (alias in local_imports and local_imports[alias]!=binding) or any(isinstance(x,ast.Name) and x.id==alias and not isinstance(x.ctx,ast.Load) for x in ast.walk(fn)):
            c.fail(n,'runtime import must dominate its static alias uses without rebinding: '+alias,mod)
        if binding[0]=='value_import':locals_.add(alias)
        else:local_imports[alias]=binding
    c.runtime_import_nodes[n]=parsed


def statement(c,n,sc):
    parsed=c.runtime_import_nodes[n]
    def run(i):
        if i==len(parsed):return [c.pure('ServiceFlow','SFNormal{}')]
        alias,dep,binding=parsed[i]
        if dep is None:return run(i+1)
        onward=run(i+1)
        if binding[0]=='value_import':
            onward=c.check(c.raw('getg:'+binding[1]+'.'+binding[2],['frame']),'ServiceFlow',['frame'],lambda val:c.check(c.raw('put:'+alias,['frame',val]),'ServiceFlow',['frame'],lambda _:run(i+1)))
        return c.check(c.raw('global_root',['frame']),'ServiceFlow',['frame'],lambda root:c.flow_then(c.call(c.label(c.modules[dep],'@init'),root),['frame'],onward))
    return c.fn('ServiceFlow',['frame'],run(0))


def expression(c,n,sc):
    if sc.init or len(n.args)!=1 or n.keywords:c.fail(n,'import_module requires one absolute linked name at runtime',sc.module)
    c.runtime_module_objects=True
    return c.fn('String',['frame'],c.eval_nodes(n.args,sc,'String',['frame'],lambda v:[c.call('SOImport.load','frame',v[0])]))


def emit(c):
    if not c.runtime_module_objects:return
    modules=[m for m in c.modules.values() if not m.deferred_module_hook and not m.value_library]
    def branch(i):
        if i==len(modules):return [c.raw('import_missing',['name'])]
        mod=modules[i];flow=c.fresh('initflow')
        result=c.fn('String',[(flow,'ServiceFlow',False),'frame'],['match '+flow+':','  case SFNormal{}:','    '+c.raw('module_handle:'+mod.name,['frame']),'  case SFError{err}:','    '+c.pure('String','err'),'  case other:','    IO.die(String,1,"invalid module initialization flow")'])
        yes=c.check(c.raw('global_root',['frame']),'String',['frame'],lambda root:c.do('String',[(flow,'ServiceFlow',c.call(c.label(mod,'@init'),root))],[c.call(result,flow,'frame')]))
        return c.check(c.raw('import_name:'+mod.name,['name']),'String',['frame','name'],lambda flag:c.truth(flag,'String',['frame','name'],yes,branch(i+1)))
    c.fn('String',['frame','name'],branch(0),name='SOImport.load')


def attribute(c,name,value,cap,fallback):
    if not c.runtime_module_objects:return fallback
    mods=[m for m in c.modules.values() if not m.value_library and not m.deferred_module_hook and (name in m.bindings or name=='__name__')]
    def branch(i):
        if i==len(mods):return fallback
        m=mods[i]
        if name=='__name__':yes=[c.rawtext('text',m.name)]
        elif name in m.functions:
            fn=m.functions[name];label=c.label(m,'@import_callable:'+name)
            if label not in c.callback_targets:
                c.register_callback(label,fn,Scope(m))
                args=['arg'+str(i) for i in range(len(c.params(fn)[0]))]
                c.fn('String',['module','parent',*args],[c.call(c.label(m,name),'module',*args)],name=label)
            yes=[c.raw('module_callback:'+label,[value])]
        elif name in m.classes or name in m.errors or name in m.imports and name not in m.value_imports:
            yes=c.check(c.rawtext('text','module descriptor not linked'),'String',[],lambda msg:[c.raw('error:AttributeError',[msg])])
        else:yes=[c.raw('getg:'+m.name+'.'+name,['frame'])]
        return c.check(c.raw('module_is:'+m.name,[value]),'String',cap,lambda flag:c.truth(flag,'String',cap,yes,branch(i+1)))
    return branch(0)


def initializer(c,mod,body):
    """Preserve the existing partial initialization marker; remove failed
    module globals and marker before propagating an initialization exception.
    Only startup and synchronous runtime module initialization are admitted."""
    if mod.name not in getattr(c,'lazy_modules',set()):return [c.call(body,'frame')]
    f=c.fresh('importflow')
    bad=c.check(c.raw('module_init_failed:'+mod.name,['frame']),'ServiceFlow',['err'],lambda _:[c.pure('ServiceFlow','SFError{err}')])
    finish=c.fn('ServiceFlow',[(f,'ServiceFlow',False),'frame'],['match '+f+':','  case SFError{err}:',*c.indent(bad,4),'  case other:','    '+c.pure('ServiceFlow','other')])
    return c.do('ServiceFlow',[(f,'ServiceFlow',c.call(body,'frame'))],[c.call(finish,f,'frame')])


def module_call(c,n,sc):
    import copy
    from .service_objects import METHODS
    from .syntax import TranslationError
    # Evaluate the receiver exactly once before resolving either callable.
    tmp='__so_'+c.fresh('import_receiver');sc.locals.add(tmp)
    target=ast.copy_location(ast.Attribute(value=mkname(tmp),attr=n.func.attr,ctx=ast.Load()),n.func)
    call=copy.copy(n);call.func=target;call._so_no_module_dispatch=True
    yes=c.callback_call(call,sc,target)
    try:no=c.call_expr(call,sc)
    except TranslationError:
        if n.func.attr in METHODS or c.method_rows(n.func.attr):raise
        no=c.fn('String',['frame'],c.check(c.rawtext('text','unsupported non-module receiver'),'String',[],lambda msg:[c.raw('error:AttributeError',[msg])]))
    return c.fn('String',['frame'],c.eval_nodes([n.func.value],sc,'String',['frame'],lambda v:c.check(c.raw('put:'+tmp,['frame',v[0]]),'String',['frame',v[0]],lambda _:c.check(c.raw('is_module',[v[0]]),'String',['frame'],lambda flag:c.truth(flag,'String',['frame'],[c.call(yes,'frame')],[c.call(no,'frame')])))))
