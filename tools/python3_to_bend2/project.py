"""Static project linker shared by native translation and compilation.

Link source declarations (functions, classes, scalar constants and reviewed
imports), without importing/executing Python modules. Ordered scalar and
restricted shared-state initialization are supported; arbitrary initializer
effects and dynamic binding remain explicit unsupported semantics. The flattened AST
is the input to the ordinary heap/IO compiler, not a separate emulator.
"""
from __future__ import annotations

import ast
import copy
import hashlib
import operator
from dataclasses import dataclass, field
from pathlib import Path

from .syntax import TranslationError

PREFIX='pyproj_'
from .native_scalar import MODULES as SCALAR_MODULES, scalar_initializer_type
HOST={'json','os','threading','re','math','operator'} | SCALAR_MODULES
PASSTHROUGH={'typing','dataclasses'}


def digest(data):return hashlib.sha256(data).hexdigest()


def symbol(module,name):
    # An injective encoding avoids a.b_c vs a_b.c symbol collisions.
    return PREFIX+'m'+module.encode('utf-8').hex()+'_'+name


def docstring(node):
    return isinstance(node,ast.Expr) and isinstance(node.value,ast.Constant) and type(node.value.value) is str


def main_guard(node):
    """Exact Python script-entry idiom, not arbitrary module initialization."""
    return (isinstance(node,ast.If) and isinstance(node.test,ast.Compare)
            and isinstance(node.test.left,ast.Name) and node.test.left.id=='__name__'
            and len(node.test.ops)==1 and isinstance(node.test.ops[0],ast.Eq)
            and len(node.test.comparators)==1 and isinstance(node.test.comparators[0],ast.Constant)
            and node.test.comparators[0].value=='__main__' and not node.orelse
            and len(node.body)==1 and isinstance(node.body[0],ast.Expr)
            and isinstance(node.body[0].value,ast.Call)
            and isinstance(node.body[0].value.func,ast.Name) and node.body[0].value.func.id=='main'
            and not node.body[0].value.args and not node.body[0].value.keywords)


def literal(node, bindings=None):
    """Bounded, side-effect-free scalar evaluation; no arbitrary execution."""
    bindings = bindings or {}
    if isinstance(node, ast.Name):
        return copy.deepcopy(bindings.get(node.id))
    if isinstance(node, ast.Constant) and type(node.value) in (str,int,bool,type(None)):
        if type(node.value) is int and node.value.bit_length()>4096:return None
        if type(node.value) is str and len(node.value)>4096:return None
        return copy.deepcopy(node)
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub,ast.Invert)):
        v=literal(node.operand,bindings)
        if v is not None and type(v.value) is int:
            return ast.Constant({ast.UAdd:operator.pos,ast.USub:operator.neg,ast.Invert:operator.invert}[type(node.op)](v.value))
    if isinstance(node,ast.BinOp):
        a,b=literal(node.left,bindings),literal(node.right,bindings)
        if a is None or b is None:return None
        x,y=a.value,b.value
        if isinstance(node.op,ast.Add) and type(x) is type(y) is str:
            return ast.Constant(x+y) if len(x)+len(y)<=4096 else None
        if type(x) is not int or type(y) is not int:return None
        operations={ast.Add:operator.add,ast.Sub:operator.sub,ast.Mult:operator.mul,
                    ast.FloorDiv:operator.floordiv,ast.Mod:operator.mod,ast.Pow:operator.pow,
                    ast.LShift:operator.lshift,ast.RShift:operator.rshift,ast.BitAnd:operator.and_,
                    ast.BitOr:operator.or_,ast.BitXor:operator.xor}
        op=operations.get(type(node.op))
        if op is None:return None
        if isinstance(node.op,(ast.LShift,ast.RShift,ast.Pow)) and not 0<=y<=4096:return None
        if isinstance(node.op,ast.Pow) and x.bit_length()*y>4096:return None
        try:v=op(x,y)
        except (ArithmeticError,ValueError):return None
        return ast.Constant(v) if v.bit_length()<=4096 else None
    return None


@dataclass
class Module:
    name:str
    path:Path
    tree:ast.Module
    sha256:str
    declarations:dict=field(default_factory=dict)
    imports:dict=field(default_factory=dict)
    constants:dict=field(default_factory=dict)
    runtime_globals:dict=field(default_factory=dict)
    runtime_types:dict=field(default_factory=dict)
    passthrough:list=field(default_factory=list)


class ProjectLinker:
    def __init__(self,root,entry):
        self.root=Path(root).resolve();entry=Path(entry)
        self.entry=(entry if entry.is_absolute() else self.root/entry).resolve()
        self.modules={};self.order=[];self.active=[];self.initializers={};self.host_imports={}
        if not self.entry.is_relative_to(self.root) or self.entry.suffix!='.py' or not self.entry.is_file():
            raise TranslationError('entry must be a Python file inside project root',source=str(entry))
        self.entry_name='.'.join(self.entry.relative_to(self.root).with_suffix('').parts)
        if self.entry.name=='__init__.py':raise TranslationError('package entry requires explicit module',source=str(entry))

    def fail(self,m,n,msg):raise TranslationError('project link: '+msg,n,str(m.path))

    def locate(self,name):
        if not name or not all(p.isidentifier() for p in name.split('.')):
            raise TranslationError('invalid module name '+name,source=str(self.entry))
        base=self.root.joinpath(*name.split('.'))
        package=base/'__init__.py'
        path=(package if package.is_file() else base.with_suffix('.py')).resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            raise TranslationError('unbound local or foreign module '+name,source=str(self.entry))
        return path

    def packages(self,path):
        # Python initializes outer packages before their children. A package
        # already active may import its own child; explicit cyclic exports
        # remain rejected by load(). Never discard executable initializers.
        parent=path.parent.parent if path.name=='__init__.py' else path.parent
        ancestors=[]
        while parent!=self.root:
            if not parent.is_relative_to(self.root):
                raise TranslationError('package outside project',source=str(parent))
            if (parent/'__init__.py').exists():ancestors.append(parent)
            parent=parent.parent
        for parent in reversed(ancestors):
            name='.'.join(parent.relative_to(self.root).parts)
            if name in self.active:continue
            try:self.load(name)
            except TranslationError as exc:
                raise TranslationError('package initialization: '+exc.message,source=exc.source) from exc

    def put(self,m,name,value,node):
        if name in m.declarations or name in m.constants or name in m.runtime_globals or name in m.imports or name.startswith(PREFIX):self.fail(m,node,'duplicate or reserved module binding '+name)
        m.imports[name]=value

    def load(self,name):
        if name in self.active:raise TranslationError('cyclic module initialization: '+' -> '.join(self.active+[name]),source=str(self.entry))
        if name in self.modules:return self.modules[name]
        path=self.locate(name);self.packages(path)
        if name in self.modules:return self.modules[name]
        data=path.read_bytes()
        tree=ast.parse(data,filename=str(path));m=Module(name,path,tree,digest(data));self.modules[name]=m;self.active.append(name)
        mutable={x for n in ast.walk(tree) if isinstance(n,ast.Global) for x in n.names}
        try:
            for n in tree.body:
                if isinstance(n,(ast.FunctionDef,ast.ClassDef)):
                    if n.name in m.declarations or n.name in m.constants or n.name in m.runtime_globals or n.name in m.imports or n.name.startswith(PREFIX):self.fail(m,n,'duplicate or reserved declaration')
                    m.declarations[n.name]=n
                elif (isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name)) or (isinstance(n,ast.AnnAssign) and isinstance(n.target,ast.Name) and n.value is not None):
                    key=(n.targets[0] if isinstance(n,ast.Assign) else n.target).id
                    if key in m.declarations or key in m.constants or key in m.runtime_globals or key in m.imports or key.startswith(PREFIX):self.fail(m,n,'duplicate or reserved constant')
                    if isinstance(n,ast.AnnAssign) and not (isinstance(n.annotation,ast.Name) and n.annotation.id in ('int','str','bool')):
                        self.fail(m,n,'module annotation needs executable annotation state')
                    bound=dict(m.constants)
                    for alias,binding in m.imports.items():
                        if binding[0]=='export':
                            ref=self.reference(self.modules[binding[1]],binding[2],n)
                            if isinstance(ref,ast.Constant):bound[alias]=ref
                    value=literal(n.value,bound)
                    if value is not None and key not in mutable:
                        m.constants[key]=value
                    else:
                        # Preserve execution order. Only typed scalar host
                        # calls or the existing ordered scalar/list subset
                        # may enter module storage; no arbitrary import-time
                        # evaluation, source import or effect elision.
                        allowed=(ast.Constant,ast.Name,ast.Load,ast.List,ast.BinOp,ast.Add,ast.Sub,ast.Mult,ast.UnaryOp,ast.UAdd,ast.USub)
                        simple=value is not None or all(isinstance(x,allowed) and (not isinstance(x,ast.Name) or x.id in set(bound)|set(m.runtime_globals)) for x in ast.walk(n.value))
                        if value is None:
                            class Init(ast.NodeTransformer):
                                def visit_Name(inner,x):
                                    if x.id in bound:return copy.deepcopy(bound[x.id])
                                    if x.id in m.runtime_globals:return ast.copy_location(ast.Name(id=self.target(m,x.id),ctx=ast.Load()),x)
                                    if x.id in m.imports and m.imports[x.id][0] in ('host','host_member'):
                                        return ast.copy_location(self.reference(m,x.id,x),x)
                                    return x
                            value=Init().visit(copy.deepcopy(n.value))
                        types={self.target(m,k):t for k,t in m.runtime_types.items()}
                        aliases={alias:mod for mod,alias in self.host_imports.items()}
                        def kind(x):
                            if isinstance(x,ast.Constant) and type(x.value) in (str,int,bool):return type(x.value).__name__
                            if isinstance(x,ast.Name):return types.get(x.id)
                            if isinstance(x,ast.BinOp) and isinstance(x.op,(ast.Add,ast.Sub,ast.Mult)):
                                a,b=kind(x.left),kind(x.right)
                                if a==b=='int' or a==b=='str' and isinstance(x.op,ast.Add):return a
                            if isinstance(x,ast.UnaryOp) and isinstance(x.op,(ast.UAdd,ast.USub)) and kind(x.operand)=='int':return 'int'
                            return scalar_initializer_type(x,aliases,kind)
                        typ=kind(value)
                        if not simple and (typ is None or 'str' in set(m.declarations)|set(m.constants)|set(m.runtime_globals)|set(m.imports)):
                            self.fail(m,n,'module initializer requires unsupported executable expression')
                        if typ is not None:m.runtime_types[key]=typ
                        m.runtime_globals[key]=value
                elif isinstance(n,ast.Import):
                    for a in n.names:
                        if a.name in HOST:
                            # A local module with the same name is not a host
                            # binding; never silently substitute a stdlib API.
                            if (self.root/(a.name+'.py')).exists() or (self.root/a.name/'__init__.py').exists():self.fail(m,n,'ambiguous host module '+a.name)
                            key=PREFIX+'host_'+a.name
                            self.host_imports[a.name]=key;self.put(m,a.asname or a.name,('host',key),n)
                        else:
                            if '.' in a.name and not a.asname:self.fail(m,n,'dotted module import requires explicit alias')
                            self.load(a.name);self.put(m,a.asname or a.name,('module',a.name),n)
                elif isinstance(n,ast.ImportFrom):
                    if n.module=='__future__' and not n.level and all(a.name=='annotations' and a.asname is None for a in n.names):continue
                    if n.module in ('collections','queue','pathlib') and not n.level:
                        if (self.root/(n.module+'.py')).exists() or (self.root/n.module/'__init__.py').exists():self.fail(m,n,'ambiguous host module '+n.module)
                        alias=PREFIX+'host_'+n.module
                        self.host_imports[n.module]=alias
                        for a in n.names:
                            if a.name not in {'collections':('deque',),'queue':('Queue',),'pathlib':('Path','PurePosixPath')}[n.module]:self.fail(m,n,'unbound native host member '+a.name)
                            self.put(m,a.asname or a.name,('host_member',alias,a.name),n)
                        continue
                    if n.module in PASSTHROUGH and not n.level:
                        if (self.root/(n.module+'.py')).exists() or (self.root/n.module/'__init__.py').exists():self.fail(m,n,'ambiguous annotation module '+n.module)
                        if any(a.asname or a.name=='*' for a in n.names):self.fail(m,n,'annotation imports must use canonical names')
                        for a in n.names:self.put(m,a.name,('annotation',a.name),n)
                        m.passthrough.append(n);continue
                    if n.level:
                        parts=name.split('.') if m.path.name=='__init__.py' else name.split('.')[:-1]
                        if n.level>len(parts):self.fail(m,n,'relative import escapes project package')
                        target='.'.join(parts[:len(parts)-n.level+1]+([n.module] if n.module else []))
                    else:target=n.module or ''
                    dep=self.load(target)
                    for a in n.names:
                        if a.name in dep.runtime_globals:self.fail(m,n,'from-import of mutable module state needs snapshot binding semantics')
                        if a.name not in dep.declarations and a.name not in dep.constants and a.name not in dep.imports:self.fail(m,n,'unbound export '+target+'.'+a.name)
                        self.put(m,a.asname or a.name,('export',target,a.name),n)
                elif main_guard(n) and n is tree.body[-1]:
                    if name==self.entry_name and not isinstance(m.declarations.get('main'),ast.FunctionDef):self.fail(m,n,'entry guard requires an existing main')
                    if '__name__' in m.declarations or '__name__' in m.constants or '__name__' in m.imports:self.fail(m,n,'shadowed module name in entry guard')
                    continue
                elif docstring(n) or isinstance(n,ast.Pass):continue
                else:self.fail(m,n,'runtime module initialization not lowered: '+type(n).__name__)
            self.order.append(name);return m
        finally:self.active.pop()

    def target(self,m,name):return 'main' if m.name==self.entry_name and name=='main' else symbol(m.name,name)

    def reference(self,m,name,node):
        if name in m.constants:return copy.deepcopy(m.constants[name])
        if name in m.runtime_globals:return ast.Name(id=self.target(m,name),ctx=ast.Load())
        if name in m.declarations:return ast.Name(id=self.target(m,name),ctx=ast.Load())
        binding=m.imports.get(name)
        if binding:
            if binding[0] in ('host','annotation'):return ast.Name(id=binding[1],ctx=ast.Load())
            if binding[0]=='host_member':return ast.Attribute(value=ast.Name(id=binding[1],ctx=ast.Load()),attr=binding[2],ctx=ast.Load())
            if binding[0]=='export':return self.reference(self.modules[binding[1]],binding[2],node)
            self.fail(m,node,'module object escapes static symbol resolution')
        return None

    def flatten(self):
        root=self.load(self.entry_name)
        if not isinstance(root.declarations.get('main'),ast.FunctionDef):self.fail(root,root.tree,'entry must define main()')
        out=[];seen=set()
        for module in self.order:
            m=self.modules[module]
            for stmt in m.passthrough:
                key=ast.unparse(stmt)
                if key not in seen:out.append(copy.deepcopy(stmt));seen.add(key)
        for module,alias in sorted(self.host_imports.items()):out.append(ast.Import(names=[ast.alias(name=module,asname=alias)]))
        if any(m.runtime_globals for m in self.modules.values()):
            if set(self.host_imports)-{'os','pathlib','hashlib'} or any(m.passthrough for m in self.modules.values()) or any(isinstance(n,ast.ClassDef) for m in self.modules.values() for n in m.declarations.values()):
                self.fail(root,root.tree,'runtime module state with foreign imports or classes needs shared initialization/effect lowering')
            for module in self.order:
                m=self.modules[module]
                for name,value in m.runtime_globals.items():
                    out.append(ast.Assign(targets=[ast.Name(id=self.target(m,name),ctx=ast.Store())],value=copy.deepcopy(value)))
        for module in self.order:
            m=self.modules[module]
            for name,n in m.declarations.items():
                out.append(self.rewrite(m,n))
        flat=ast.fix_missing_locations(ast.Module(body=out,type_ignores=[]))
        return ast.unparse(flat)+'\n'

    def rewrite(self,m,node):
        linker=self; module_names=set(m.constants)|set(m.runtime_globals)|set(m.imports)|set(m.declarations)
        # Reject compiler-reserved identifiers in original input, including
        # locals/args that might otherwise capture a generated symbol.
        for n in ast.walk(node):
            name=n.id if isinstance(n,ast.Name) else n.arg if isinstance(n,ast.arg) else n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef)) else ''
            if name.startswith(PREFIX):self.fail(m,n,'reserved project symbol')
        class Rewrite(ast.NodeTransformer):
            locals=frozenset()
            globals=frozenset()
            def visit_Global(self,n):
                if set(n.names)-set(m.runtime_globals):linker.fail(m,n,'global needs runtime module storage')
                return ast.copy_location(ast.Global(names=[linker.target(m,x) for x in n.names]),n)
            def visit_Name(self,n):
                if n.id in ('__name__','__package__','__file__','__spec__','__builtins__'):
                    linker.fail(m,n,'runtime module metadata is not lowered')
                if n.id in self.globals and n.id in m.runtime_globals:
                    return ast.copy_location(ast.Name(id=linker.target(m,n.id),ctx=n.ctx),n)
                if not isinstance(n.ctx,ast.Load) or n.id in self.locals:return n
                target=linker.reference(m,n.id,n)
                return ast.copy_location(target,n) if target is not None else n
            def visit_Attribute(self,n):
                if isinstance(n.value,ast.Name) and n.value.id not in self.locals:
                    binding=m.imports.get(n.value.id)
                    if binding and binding[0]=='module':
                        dep=linker.modules[binding[1]]
                        if not isinstance(n.ctx,ast.Load):linker.fail(m,n,'module attribute mutation not lowered')
                        if n.attr not in dep.declarations and n.attr not in dep.constants and n.attr not in dep.runtime_globals and n.attr not in dep.imports:linker.fail(m,n,'unbound module attribute '+n.attr)
                        return ast.copy_location(linker.reference(dep,n.attr,n),n)
                return self.generic_visit(n)
            def visit_FunctionDef(self,n):
                previous=self.locals; previous_globals=self.globals
                # Defaults/decorators and annotations belong to the enclosing
                # namespace, not the function's local parameter namespace.
                if n is not root_node and not isinstance(root_node,ast.ClassDef):linker.fail(m,n,'nested lexical scope needs closure linker')
                if n.decorator_list:linker.fail(m,n,'definition-time decorators need module initialization')
                if any(d is not None and literal(d) is None for d in [*n.args.defaults,*n.args.kw_defaults]):linker.fail(m,n,'definition-time default needs ordered immutable value')
                n.args.defaults=[literal(d) for d in n.args.defaults]
                n.args.kw_defaults=[literal(d) if d is not None else None for d in n.args.kw_defaults]
                n.args=self.visit(n.args);n.returns=self.visit(n.returns) if n.returns is not None else None
                locals_={a.arg for a in ast.walk(n.args) if isinstance(a,ast.arg)}
                for sub in ast.walk(n):
                    if isinstance(sub,(ast.Nonlocal,ast.Import,ast.ImportFrom,ast.Lambda,ast.AsyncFunctionDef)) or isinstance(sub,(ast.FunctionDef,ast.ClassDef)) and sub is not n:
                        linker.fail(m,sub,'dynamic lexical or import scope not lowered')
                    if isinstance(sub,ast.Name) and isinstance(sub.ctx,(ast.Store,ast.Del)):locals_.add(sub.id)
                    if isinstance(sub,ast.ExceptHandler) and sub.name:locals_.add(sub.name)
                    if isinstance(sub,ast.comprehension) and any(isinstance(x,ast.Name) and x.id in module_names for x in ast.walk(sub.target)):
                        linker.fail(m,sub,'comprehension shadows a module binding')
                # Renaming builtin host references must not resolve shadowed
                # function locals. The ordinary frontend checks local types.
                self.globals=frozenset(x for sub in ast.walk(n) if isinstance(sub,ast.Global) for x in sub.names)
                self.locals=frozenset(locals_-self.globals)
                n.body=[self.visit(s) for s in n.body];self.locals=previous;self.globals=previous_globals
                return n
            def visit_ClassDef(self,n):
                if n is not root_node:linker.fail(m,n,'nested classes require lexical class runtime')
                for item in n.body:
                    if not isinstance(item,ast.FunctionDef) and not docstring(item) and not isinstance(item,ast.Pass) and not (isinstance(item,ast.AnnAssign) and isinstance(item.target,ast.Name) and item.value is None):
                        linker.fail(m,item,'class initialization requires executable class state')
                return self.generic_visit(n)
        root_node=copy.deepcopy(node)
        result=Rewrite().visit(root_node);result.name=self.target(m,node.name);return result

    def fingerprints(self):
        return dict(sorted({**self.initializers,**{m.path.relative_to(self.root).as_posix():m.sha256 for m in self.modules.values()}}.items()))

    def check_unchanged(self):
        for rel,h in self.fingerprints().items():
            if digest((self.root/rel).read_bytes())!=h:raise TranslationError('project source changed during build',source=rel)
