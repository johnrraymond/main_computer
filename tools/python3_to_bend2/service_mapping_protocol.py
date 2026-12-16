"""Closed Mapping ABC protocol integration for direct backing-field delegates.

Only exact delegation is admitted: indexing, iteration and length must all
forward to the same field. The source constructor and other source methods
remain executable Bend. This is not a general ABC/metaclass implementation.
"""
import ast


def _same(node, source):
    return ast.dump(node, include_attributes=False) == ast.dump(ast.parse(source, mode='eval').body, include_attributes=False)


def prepare(c, mod, cls, scope):
    if len(cls.bases) != 1:
        return None
    base = cls.bases[0]
    if isinstance(base, ast.Subscript):
        base = base.value
    if c.lookup_binding(base, scope) not in (('foreign', 'typing', 'Mapping'), ('foreign', 'collections.abc', 'Mapping')):
        return None
    methods = {st.name: st for st in cls.body if isinstance(st, ast.FunctionDef)}
    slots = [st for st in cls.body if isinstance(st, ast.Assign) and any(isinstance(t, ast.Name) and t.id == '__slots__' for t in st.targets)]
    if len(slots) != 1 or len(slots[0].targets) != 1:
        c.fail(cls, 'delegated Mapping requires explicit slots', mod)
    try:
        names = ast.literal_eval(slots[0].value)
    except (ValueError, TypeError):
        c.fail(slots[0], 'delegated Mapping requires literal slots', mod)
    if (type(names) is not tuple or not names
        or any(type(x) is not str or len(x)>200 or not x.isascii() or not x.isidentifier() or x.startswith('__') for x in names) or len(set(names)) != len(names)):
        c.fail(slots[0], 'delegated Mapping requires ordinary unique slot names', mod)
    def expression(name, params):
        fn = methods.get(name)
        if fn is None:
            c.fail(cls, 'delegated Mapping missing ' + name, mod)
        args = fn.args
        if (fn.decorator_list or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg or args.defaults
            or [a.arg for a in args.args] != params or len(fn.body) != 1 or not isinstance(fn.body[0], ast.Return)):
            c.fail(fn, 'delegated Mapping requires direct ' + name + ' implementation', mod)
        return fn.body[0].value
    getter = methods.get('__getitem__')
    if not getter or len(getter.args.args) != 2:
        c.fail(cls, 'delegated Mapping requires a two-argument __getitem__', mod)
    key = getter.args.args[1].arg
    value = expression('__getitem__', ['self', key])
    if not (isinstance(value, ast.Subscript) and isinstance(value.value, ast.Attribute)
            and _same(value.value.value, 'self') and _same(value.slice, key)):
        c.fail(getter, 'Mapping indexing is not a direct backing-field delegation', mod)
    backing = value.value.attr
    if backing not in names:
        c.fail(getter, 'Mapping backing field must be a declared slot', mod)
    for method, builtin in (('__iter__', 'iter'), ('__len__', 'len')):
        expr = expression(method, ['self'])
        if c.lookup_binding(ast.Name(id=builtin, ctx=ast.Load()), scope) != ('builtin', builtin) or not _same(expr, f'{builtin}(self.{backing})'):
            c.fail(methods[method], 'Mapping protocols must delegate to the same field', mod)
    # Do not discard customized Mapping mixins or special methods. These
    # need a source protocol dispatcher, not direct native delegation.
    mixins = {'get', 'keys', 'values', 'items', '__contains__', '__eq__', '__ne__', '__bool__', '__setitem__', '__delitem__'}
    if key == 'self' or len(methods) != sum(isinstance(st, ast.FunctionDef) for st in cls.body):
        c.fail(cls, 'ambiguous Mapping protocol declaration', mod)
    if set(methods) & mixins:
        c.fail(cls, 'custom Mapping mixin not supported by backing delegation', mod)
    for name in ('__hash__','__repr__'):
        fn=methods.get(name)
        if fn is not None:
            args=fn.args
            if fn.decorator_list or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg or args.defaults or [a.arg for a in args.args]!=['self']:
                c.fail(fn,'invalid Mapping special-method signature',mod)
    for st in cls.body:
        if not (isinstance(st, ast.FunctionDef) or st is slots[0] or isinstance(st, ast.Expr) and isinstance(st.value, ast.Constant) and isinstance(st.value.value, str) or isinstance(st, ast.Pass)):
            c.fail(st, 'delegated Mapping class attributes not linked', mod)
    if set(names) & (set(methods) | mixins):
        c.fail(cls, 'Mapping slot shadows method', mod)
    ctor = methods.get('__init__')
    if ctor is None:
        c.fail(cls, 'delegated Mapping requires an explicit constructor', mod)
    # The backing must be assigned exactly once in the constructor, and
    # self must not escape while it is uninitialized. The runtime also
    # checks the backing kind and refuses rebinding after construction.
    writes = [n for n in ast.walk(ctor) if isinstance(n, ast.Attribute) and isinstance(n.ctx, ast.Store) and _same(n.value, 'self') and n.attr == backing]
    if len(writes) != 1 or not any(isinstance(st, ast.Assign) and st.targets == [writes[0]] for st in ctor.body):
        c.fail(ctor, 'Mapping requires one unconditional backing assignment', mod)
    for fn in methods.values():
        if fn is ctor:
            for n in ast.walk(fn):
                if isinstance(n, ast.Name) and n.id == 'self':
                    parent = c.parents.get(n)
                    if not isinstance(parent, ast.Attribute) or not isinstance(parent.ctx, ast.Store):
                        c.fail(n, 'Mapping constructor cannot observe or escape its uninitialized receiver', mod)
        elif any(isinstance(n, ast.Attribute) and n.attr == backing and _same(n.value, 'self') and not isinstance(n.ctx, ast.Load) for n in ast.walk(fn)):
            c.fail(fn, 'Mapping backing replacement outside constructor not linked', mod)
    return (backing, *[name for name in names if name != backing])


def prepare_dict(c, mod, cls, scope):
    """Native dict storage with explicit source sequence-delegated iteration.

    Preserve dict's underlying keys separately from the subclass's iteration
    contract. In particular, iteration may expose duplicate names or a length
    unlike the number of stored entries. Never derive one from the other.
    """
    if len(cls.bases)!=1:return None
    base=cls.bases[0]
    if isinstance(base,ast.Subscript):base=base.value
    if c.lookup_binding(base,scope)!=('builtin','dict'):return None
    methods={st.name:st for st in cls.body if isinstance(st,ast.FunctionDef)}
    slots=[st for st in cls.body if isinstance(st,ast.Assign) and len(st.targets)==1 and isinstance(st.targets[0],ast.Name) and st.targets[0].id=='__slots__']
    if len(slots)!=1:c.fail(cls,'dict subclass requires explicit slots',mod)
    try:names=ast.literal_eval(slots[0].value)
    except (ValueError,TypeError):c.fail(cls,'dict subclass requires literal slots',mod)
    if type(names) is not tuple or not names or any(type(x) is not str or not x.isascii() or not x.isidentifier() or x.startswith('__') or len(x)>200 for x in names) or len(set(names))!=len(names):c.fail(cls,'dict subclass requires unique ordinary slots',mod)
    reserved={'get','keys','values','items','update','pop','popitem','clear','setdefault','copy','fromkeys'}
    if set(methods)&reserved or set(names)&(set(methods)|reserved):c.fail(cls,'custom dict mixins not linked',mod)
    if any(name.startswith('__') and name not in ('__init__','__iter__','__len__') for name in methods):c.fail(cls,'custom dict special method not linked',mod)
    for st in cls.body:
        if not (isinstance(st,ast.FunctionDef) or st is slots[0] or isinstance(st,ast.Expr) and isinstance(st.value,ast.Constant) and type(st.value.value) is str or isinstance(st,ast.Pass)):c.fail(st,'dict subclass executable class body not linked',mod)
    def delegation(name,builtin):
        fn=methods.get(name)
        if fn is None:c.fail(cls,'dict subclass must define '+name,mod)
        args=fn.args
        if fn.decorator_list or args.posonlyargs or args.kwonlyargs or args.vararg or args.kwarg or args.defaults or [a.arg for a in args.args]!=['self'] or len(fn.body)!=1 or not isinstance(fn.body[0],ast.Return):c.fail(fn,'dict subclass requires direct sequence delegation',mod)
        expr=fn.body[0].value
        if not isinstance(expr,ast.Call) or c.lookup_binding(expr.func,scope)!=('builtin',builtin) or len(expr.args)!=1 or expr.keywords or not isinstance(expr.args[0],ast.Attribute) or not _same(expr.args[0].value,'self') or expr.args[0].attr not in names:c.fail(fn,'dict subclass requires direct sequence delegation',mod)
        return expr.args[0].attr
    iteration=delegation('__iter__','iter')
    if delegation('__len__','len')!=iteration:c.fail(cls,'dict iteration and length must use same declared slot',mod)
    ctor=methods.get('__init__')
    if ctor is None:c.fail(cls,'dict subclass requires explicit initializer',mod)
    # Only direct zero-argument super().__init__ calls are linked. The base
    # storage already exists before source initialization, as in CPython.
    for fn in methods.values():
        for n in ast.walk(fn):
            if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='super':
                parent=c.parents.get(n)
                if fn is not ctor or not isinstance(parent,ast.Attribute) or parent.attr!='__init__' or n.args or n.keywords:c.fail(n,'dict subclass super protocol not linked',mod)
    return (iteration,*[name for name in names if name!=iteration])
