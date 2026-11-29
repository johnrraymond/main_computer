"""Static project linker shared by native translation and compilation.

Link source declarations (functions, classes, scalar constants and reviewed
imports), without importing/executing Python modules. Module initialization
and dynamic binding remain explicit unsupported semantics. The flattened AST
is the input to the ordinary heap/IO compiler, not a separate emulator.
"""
from __future__ import annotations

import ast
import copy
import hashlib
from dataclasses import dataclass, field
from pathlib import Path

from .syntax import TranslationError

PREFIX='pyproj_'
from .native_scalar import MODULES as SCALAR_MODULES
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


def literal(node):
    if isinstance(node,ast.Constant) and type(node.value) in (str,int,bool,type(None)):
        return copy.deepcopy(node)
    if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.UAdd,ast.USub)) and isinstance(node.operand,ast.Constant) and type(node.operand.value) is int:
        return ast.Constant(ast.literal_eval(node))
    if isinstance(node,ast.BinOp) and isinstance(node.op,(ast.Add,ast.Sub,ast.Mult)):
        a,b=literal(node.left),literal(node.right)
        if a is not None and b is not None and type(a.value) is int and type(b.value) is int:
            if max(a.value.bit_length(),b.value.bit_length())>4096:return None
            if isinstance(node.op,ast.Add):v=a.value+b.value
            elif isinstance(node.op,ast.Sub):v=a.value-b.value
            else:v=a.value*b.value
            if v.bit_length()<=4096:return ast.Constant(v)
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
        path=self.root.joinpath(*name.split('.')).with_suffix('.py').resolve()
        if not path.is_relative_to(self.root) or not path.is_file():
            raise TranslationError('unbound local or foreign module '+name,source=str(self.entry))
        return path

    def packages(self,path):
        parent=path.parent
        while parent!=self.root:
            init=parent/'__init__.py'
            if init.exists():
                if not init.resolve().is_relative_to(self.root):raise TranslationError('package initializer outside project',source=str(init))
                data=init.read_bytes()
                if any(not docstring(n) and not isinstance(n,ast.Pass) for n in ast.parse(data,filename=str(init)).body):
                    raise TranslationError('package initialization requires executable module state',source=str(init))
                self.initializers[init.relative_to(self.root).as_posix()]=digest(data)
            parent=parent.parent

    def put(self,m,name,value,node):
        if name in m.declarations or name in m.constants or name in m.imports or name.startswith(PREFIX):self.fail(m,node,'duplicate or reserved module binding '+name)
        m.imports[name]=value

    def load(self,name):
        if name in self.active:raise TranslationError('cyclic module initialization: '+' -> '.join(self.active+[name]),source=str(self.entry))
        if name in self.modules:return self.modules[name]
        path=self.locate(name);self.packages(path);data=path.read_bytes()
        tree=ast.parse(data,filename=str(path));m=Module(name,path,tree,digest(data));self.modules[name]=m;self.active.append(name)
        try:
            for n in tree.body:
                if isinstance(n,(ast.FunctionDef,ast.ClassDef)):
                    if n.name in m.declarations or n.name in m.constants or n.name in m.imports or n.name.startswith(PREFIX):self.fail(m,n,'duplicate or reserved declaration')
                    m.declarations[n.name]=n
                elif isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name):
                    key=n.targets[0].id;value=literal(n.value)
                    if value is None:self.fail(m,n,'module initializer is not an immutable scalar literal')
                    if key in m.declarations or key in m.constants or key in m.imports or key.startswith(PREFIX):self.fail(m,n,'duplicate or reserved constant')
                    m.constants[key]=value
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
                    if n.module in ('collections','queue') and not n.level:
                        if (self.root/(n.module+'.py')).exists() or (self.root/n.module/'__init__.py').exists():self.fail(m,n,'ambiguous host module '+n.module)
                        alias=PREFIX+'host_'+n.module
                        self.host_imports[n.module]=alias
                        for a in n.names:
                            if a.name!=('deque' if n.module=='collections' else 'Queue'):self.fail(m,n,'unbound native collection member '+a.name)
                            self.put(m,a.asname or a.name,('host_member',alias,a.name),n)
                        continue
                    if n.module in PASSTHROUGH and not n.level:
                        if (self.root/(n.module+'.py')).exists() or (self.root/n.module/'__init__.py').exists():self.fail(m,n,'ambiguous annotation module '+n.module)
                        if any(a.asname or a.name=='*' for a in n.names):self.fail(m,n,'annotation imports must use canonical names')
                        for a in n.names:self.put(m,a.name,('annotation',a.name),n)
                        m.passthrough.append(n);continue
                    if n.level:
                        parts=name.split('.')[:-1]
                        if n.level>len(parts):self.fail(m,n,'relative import escapes project package')
                        target='.'.join(parts[:len(parts)-n.level+1]+([n.module] if n.module else []))
                    else:target=n.module or ''
                    dep=self.load(target)
                    for a in n.names:
                        if a.name not in dep.declarations and a.name not in dep.constants:self.fail(m,n,'unbound export '+target+'.'+a.name)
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
        for module in self.order:
            m=self.modules[module]
            for name,n in m.declarations.items():
                out.append(self.rewrite(m,n))
        flat=ast.fix_missing_locations(ast.Module(body=out,type_ignores=[]))
        return ast.unparse(flat)+'\n'

    def rewrite(self,m,node):
        linker=self; module_names=set(m.constants)|set(m.imports)|set(m.declarations)
        # Reject compiler-reserved identifiers in original input, including
        # locals/args that might otherwise capture a generated symbol.
        for n in ast.walk(node):
            name=n.id if isinstance(n,ast.Name) else n.arg if isinstance(n,ast.arg) else n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef)) else ''
            if name.startswith(PREFIX):self.fail(m,n,'reserved project symbol')
        class Rewrite(ast.NodeTransformer):
            locals=frozenset()
            def visit_Name(self,n):
                if n.id in ('__name__','__package__','__file__','__spec__','__builtins__'):
                    linker.fail(m,n,'runtime module metadata is not lowered')
                if not isinstance(n.ctx,ast.Load) or n.id in self.locals:return n
                target=linker.reference(m,n.id,n)
                return ast.copy_location(target,n) if target is not None else n
            def visit_Attribute(self,n):
                if isinstance(n.value,ast.Name) and n.value.id not in self.locals:
                    binding=m.imports.get(n.value.id)
                    if binding and binding[0]=='module':
                        dep=linker.modules[binding[1]]
                        if not isinstance(n.ctx,ast.Load):linker.fail(m,n,'module attribute mutation not lowered')
                        if n.attr not in dep.declarations and n.attr not in dep.constants:linker.fail(m,n,'unbound module attribute '+n.attr)
                        return ast.copy_location(linker.reference(dep,n.attr,n),n)
                return self.generic_visit(n)
            def visit_FunctionDef(self,n):
                previous=self.locals
                # Defaults/decorators and annotations belong to the enclosing
                # namespace, not the function's local parameter namespace.
                if n is not root_node and not isinstance(root_node,ast.ClassDef):linker.fail(m,n,'nested lexical scope needs closure linker')
                if n.args.defaults or n.args.kw_defaults or n.decorator_list:linker.fail(m,n,'definition-time defaults/decorators need module initialization')
                n.args=self.visit(n.args);n.returns=self.visit(n.returns) if n.returns is not None else None
                locals_={a.arg for a in ast.walk(n.args) if isinstance(a,ast.arg)}
                for sub in ast.walk(n):
                    if isinstance(sub,(ast.Global,ast.Nonlocal,ast.Import,ast.ImportFrom,ast.Lambda,ast.AsyncFunctionDef)) or isinstance(sub,(ast.FunctionDef,ast.ClassDef)) and sub is not n:
                        linker.fail(m,sub,'dynamic lexical or import scope not lowered')
                    if isinstance(sub,ast.Name) and isinstance(sub.ctx,(ast.Store,ast.Del)):locals_.add(sub.id)
                    if isinstance(sub,ast.ExceptHandler) and sub.name:locals_.add(sub.name)
                    if isinstance(sub,ast.comprehension) and any(isinstance(x,ast.Name) and x.id in module_names for x in ast.walk(sub.target)):
                        linker.fail(m,sub,'comprehension shadows a module binding')
                # Renaming builtin host references must not resolve shadowed
                # function locals. The ordinary frontend checks local types.
                self.locals=frozenset(locals_)
                n.body=[self.visit(s) for s in n.body];self.locals=previous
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
