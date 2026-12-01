"""Compose host IO with the identity-heap compiler using explicit continuations.

This is an executable lowering path, not a proof of Python semantics. Host
operations have explicit adapters; unsupported exception/foreign semantics
are refused rather than silently interpreted or evaluated during compilation.
"""
from __future__ import annotations
import ast
import re

from .numeric import Compiler as HeapCompiler
from .effects import _READ_RUNTIME, _TEXT_RUNTIME, _ENV_RUNTIME
from .json_runtime import JSON_RUNTIME, JsonSource, _DUMPS
from .json_decode import DECODE_RUNTIME, IMPORTS, LOADS, is_json_call
from .declaration_order import reorder_bend_declarations
from .syntax import TranslationError
from . import native_scalar as scalar
from . import path_locals

PAIR = 'PyHeap & PyValue'
READ = '__pyhost_read_text'
ENV = '__pyhost_environment_size'
HOST = {'PyHost.read_text', 'PyHost.environment_size', 'PyHost.decode', 'PyHost.render'} | scalar.HOST_NAMES
_RESERVED = {READ, ENV, LOADS, _DUMPS, 'JsonValue', 'JsonDict', 'JsonList', scalar.FOREIGN, scalar.collections.OUTCOME_OK, scalar.collections.OUTCOME_PAYLOAD, path_locals.PATH_OK, path_locals.PATH_PAYLOAD}


def multiple_decodes(tree):
    aliases={a.asname or a.name for n in tree.body if isinstance(n,ast.Import) for a in n.names if a.name=='json'}
    return sum(is_json_call(n,aliases,'loads') for n in ast.walk(tree)) > 1


def helper_decode(tree):
    """Select common IO path for a single decode performed inside a helper.

    The legacy terminal-codec path remains untouched. A helper may do the
    same reviewed decode/render with a runtime input; unsupported parse
    domains remain fatal. Do not infer arbitrary JSON object semantics.
    """
    aliases={a.asname or a.name for n in tree.body if isinstance(n,ast.Import) for a in n.names if a.name=='json'}
    loads=[n for n in ast.walk(tree) if is_json_call(n,aliases,'loads')]
    if len(loads)!=1:return False
    for fn in tree.body:
        if not isinstance(fn,ast.FunctionDef) or fn.name=='main':continue
        body=fn.body
        if len(body)==1 and isinstance(body[0],ast.Return) and is_json_call(body[0].value,aliases,'dumps') and body[0].value.args==loads:
            return True
        if len(body)==2 and isinstance(body[0],ast.Assign) and len(body[0].targets)==1 and isinstance(body[0].targets[0],ast.Name) and body[0].value is loads[0] and isinstance(body[1],ast.Return) and is_json_call(body[1].value,aliases,'dumps'):
            args=body[1].value.args
            if len(args)==1 and isinstance(args[0],ast.Name) and args[0].id==body[0].targets[0].id:return True
    return False


def eligible(tree):
    """Select the common path for compound host programs, preserving legacy
    standalone lock lowering. JSON+IO never goes to a pure JSON backend."""
    imports = {a.name for n in tree.body if isinstance(n, ast.Import) for a in n.names}
    if 'json' in imports:
        return True
    return len([n for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))]) > 1 or any(
        isinstance(n, (ast.If, ast.For, ast.While)) for n in ast.walk(tree))


class HostSource(ast.NodeTransformer):
    def __init__(self, tree, filename):
        self.tree, self.filename = tree, filename
        self.aliases = {}
        self.features = set()

    def fail(self, node, message):
        raise TranslationError('unified host: '+message, node, self.filename)

    def lower(self):
        scalar.collections.normalize(self.tree,self.fail)
        scalar.normalize_paths(self.tree,self.fail)
        for stmt in self.tree.body:
            if isinstance(stmt, ast.Import):
                for a in stmt.names:
                    if a.name in ('os', 'json') or a.name in scalar.MODULES:
                        key = a.asname or a.name
                        if key in self.aliases or key in _RESERVED or key in ('open','len','print'):
                            self.fail(stmt, 'ambiguous host import')
                        self.aliases[key] = a.name
        # The source pass only lowers lexical capabilities that cannot be
        # rebound, stored, reflected on or passed to another component.
        for n in ast.walk(self.tree):
            name = n.id if isinstance(n, ast.Name) else n.arg if isinstance(n, ast.arg) else n.name if isinstance(n,(ast.FunctionDef,ast.ClassDef)) else None
            if name in _RESERVED or (name and name.startswith(('pyhost_result_','__pyhost_arg_','__pyhost_queue_result_',path_locals.RESULT_PREFIX))):
                self.fail(n, 'reserved internal name')
            if name in self.aliases or name in ('open','len','print'):
                if not isinstance(n,ast.Name) or not isinstance(n.ctx,ast.Load):
                    self.fail(n, 'host binding shadowed')
            if isinstance(n,(ast.Global,ast.Nonlocal,ast.TryStar,ast.AsyncFunctionDef,ast.AsyncWith,ast.AsyncFor,ast.Await,ast.Yield,ast.YieldFrom)):
                self.fail(n,'host exception/suspension and shared global state require explicit outcome lowering')
            if isinstance(n,ast.FunctionDef) and n.name in ('__del__','__getattribute__','__getattr__','__setattr__'):
                self.fail(n,'implicit effectful protocol dispatch is not supported')
            if isinstance(n, (ast.Import, ast.ImportFrom)) and n not in self.tree.body:
                self.fail(n,'conditional or function-local imports need module initialization semantics')
            if isinstance(n,(ast.Import, ast.ImportFrom)):
                for a in n.names:
                    binding=a.asname or a.name.split('.')[0]
                    if binding in self.aliases and not (isinstance(n,ast.Import) and a.name==self.aliases[binding]):
                        self.fail(n,'host import binding collision')
                    if binding in ('open','len','print') or binding in _RESERVED or binding.startswith(('pyhost_result_','__pyhost_arg_','__pyhost_queue_result_',path_locals.RESULT_PREFIX)):
                        self.fail(n,'host builtin import collision')
            if isinstance(n,ast.ImportFrom) and n.module in ('os','json','threading','weakref','gc'):
                self.fail(n,'unsupported host import form')
            if isinstance(n,ast.Import) and any(a.name in ('threading','weakref','gc') for a in n.names):
                self.fail(n,'shared host concurrency/finalizer contracts not implemented')
            if isinstance(n,ast.Name) and n.id == 'print':
                self.fail(n,'interleaved output requires the host output ordering contract')
        path_locals.lower(self.tree,self.aliases,self.fail)
        path_locals.lower_missing_file(self.tree,self.aliases,self.fail,self.features)
        scalar.collections.lower(self.tree,self.aliases,self.fail,self.features)
        scalar.lower_argparse(self.tree,self.aliases,self.fail,self.features)
        body=[]
        for stmt in self.tree.body:
            if isinstance(stmt,ast.Import):
                stmt.names=[a for a in stmt.names if a.name not in ('os','json') and a.name not in scalar.MODULES]
                if not stmt.names: continue
            body.append(stmt)
        self.tree.body=body
        out=self.visit(self.tree)
        self.validate_exception_regions(out)
        if not self.features:
            self.fail(out,'no supported host operation found')
        return ast.unparse(ast.fix_missing_locations(out))

    def validate_exception_regions(self, tree):
        # Host adapters still abort on external failure. Only explicit Python
        # error regions that cannot reach those adapters may be caught.
        functions={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
        if any(isinstance(n,ast.Try) for n in ast.walk(tree)):
            builtin_errors={'ValueError','TypeError','KeyError','IndexError','RuntimeError','ZeroDivisionError','AssertionError','Exception','BaseException','StopIteration'}
            names=set(functions)|builtin_errors
            for n in ast.walk(tree):
                if (isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) and n.id in names or
                    isinstance(n,ast.arg) and n.arg in names or
                    isinstance(n,ast.ExceptHandler) and n.name in names or
                    isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef)) and n.name in names and functions.get(n.name) is not n):
                    self.fail(n,'shadowed exception-region callable needs dynamic binding')
        foreign={READ,ENV,LOADS,_DUMPS,scalar.FOREIGN,scalar.collections.OUTCOME_OK,scalar.collections.OUTCOME_PAYLOAD}
        effectful=set(foreign)
        def unknown_or_effectful(n):
            if not isinstance(n,ast.Call):return False
            return (not isinstance(n.func,ast.Name) or n.func.id in effectful or
                    n.func.id not in functions and n.func.id not in ('ValueError','TypeError','KeyError','IndexError','RuntimeError','ZeroDivisionError','AssertionError','Exception','BaseException','StopIteration'))
        changed=True
        while changed:
            changed=False
            for name,fn in functions.items():
                if name not in effectful and any(unknown_or_effectful(n) for n in ast.walk(fn)):
                    effectful.add(name);changed=True
        for n in ast.walk(tree):
            if isinstance(n,ast.Try) and any(unknown_or_effectful(x) for x in ast.walk(n)):
                self.fail(n,'general host exception unwinding remains unsupported for effects or dynamic calls')

    @staticmethod
    def call(name, args, node):
        return ast.copy_location(ast.Call(func=ast.Name(id=name,ctx=ast.Load()),args=args,keywords=[]),node)

    def visit_With(self,node):
        if len(node.items)!=1 or len(node.body)!=1:
            self.fail(node,'file region must contain exactly one complete read')
        item=node.items[0]; op=item.context_expr; body=node.body[0]
        if not (isinstance(op,ast.Call) and isinstance(op.func,ast.Name) and op.func.id=='open' and not op.keywords and len(op.args) in (1,2)
                and (len(op.args)==1 or isinstance(op.args[1],ast.Constant) and op.args[1].value=='r') and isinstance(item.optional_vars,ast.Name)
                and isinstance(body,(ast.Assign,ast.AnnAssign)) and isinstance(body.value,ast.Call)):
            self.fail(node,'only with open(path[, "r"]) as file: value = file.read() is supported')
        file=item.optional_vars.id; read=body.value
        if not (isinstance(read.func,ast.Attribute) and read.func.attr=='read' and isinstance(read.func.value,ast.Name) and read.func.value.id==file and not read.args and not read.keywords):
            self.fail(node,'file scope requires a complete read()')
        if sum(isinstance(n,ast.Name) and n.id==file for n in ast.walk(self.tree))!=2:
            self.fail(node,'file handle may not escape or be reused')
        targets=body.targets if isinstance(body,ast.Assign) else [body.target]
        if len(targets)!=1 or not isinstance(targets[0],ast.Name):
            self.fail(body,'file result must bind a local name')
        self.features.add('read')
        body.value=self.call(READ,[self.visit(op.args[0])],read)
        return body

    def visit_Attribute(self,node):
        if 'pathlib' in self.aliases.values():
            def emit(op,args,origin):
                self.features.add('scalar');return self.call(scalar.FOREIGN,[ast.Constant(op),*args],origin)
            lowered=scalar.path_terminal(node,self.aliases,self.visit,emit)
            if lowered is not None:return lowered
        return self.generic_visit(node)

    def visit_Call(self,node):
        if 'pathlib' in self.aliases.values():
            def emit(op,args,origin):
                self.features.add('scalar')
                if op in (35,36):self.features.add('path_io')
                return self.call(scalar.FOREIGN,[ast.Constant(op),*args],origin)
            lowered=scalar.path_terminal(node,self.aliases,self.visit,emit)
            if lowered is not None:return lowered
        if 'pathlib' in self.aliases.values() and isinstance(node.func,ast.Name) and node.func.id=='str' and len(node.args)==1 and not node.keywords:
            for n in ast.walk(self.tree):
                if (isinstance(n,ast.Name) and n.id=='str' and not isinstance(n.ctx,ast.Load)) or (isinstance(n,ast.arg) and n.arg=='str') or (isinstance(n,(ast.FunctionDef,ast.ClassDef,ast.ExceptHandler)) and n.name=='str') or (isinstance(n,(ast.Import,ast.ImportFrom)) and any((a.asname or a.name.split('.')[0])=='str' for a in n.names)):
                    self.fail(n,'Path conversion builtin shadowed')
            def emit(op,args,origin):
                self.features.add('scalar');return self.call(scalar.FOREIGN,[ast.Constant(op),*args],origin)
            lowered=scalar.path_chain(node.args[0],self.aliases,self.visit,emit)
            if lowered is not None:return lowered
        recognized=scalar.recognize(node,self.aliases)
        if recognized:
            op,args=recognized
            self.features.add('scalar')
            return self.call(scalar.FOREIGN,[ast.Constant(op),*[self.visit(a) for a in args]],node)
        fn=node.func
        if isinstance(fn,ast.Name) and fn.id=='len' and len(node.args)==1 and not node.keywords:
            arg=node.args[0]
            if isinstance(arg,ast.Attribute) and arg.attr=='environ' and isinstance(arg.value,ast.Name) and self.aliases.get(arg.value.id)=='os':
                self.features.add('environment');return self.call(ENV,[],node)
        if isinstance(fn,ast.Attribute) and isinstance(fn.value,ast.Name) and self.aliases.get(fn.value.id)=='json':
            if fn.attr=='loads':
                if len(node.args)!=1 or node.keywords:self.fail(node,'json.loads requires one positional string')
                self.features.add('decode');return self.call(LOADS,[self.visit(node.args[0])],node)
            if fn.attr=='dumps':
                if 'str' in self.aliases and any(k.arg=='default' for k in node.keywords):
                    self.fail(node,'shadowed JSON default callback')
                # Reuse the reviewed option validation, but let the heap
                # frontend process its argument in the normal expression path.
                class Options(JsonSource):
                    def expression(inner, value):return self.visit(value)
                lowered=Options(self.tree,self.filename).dumps(node)
                self.features.add('render');return lowered
            self.fail(node,'unbound JSON operation '+fn.attr)
        return self.generic_visit(node)

    def visit_Name(self,node):
        if node.id in self.aliases or node.id=='open':
            self.fail(node,'host module or function escapes reviewed operation')
        return node


HOST_RUNTIME=r'''
def PyHost.read_text(h: PyHeap, path: PyValue) -> IO(PyHeap & PyValue):
  match path:
    case VStr{text}:
      do IO<PyHeap & PyValue>:
        file : File <- IO.try(File, File.open(text, "r"))
        result : String <- PyEffects.read_text(file)
        return (h, VStr{result})
    case _:
      IO.die(PyHeap & PyValue, 1, "TypeError: file path must be text")

def PyHost.environment_size(h: PyHeap) -> IO(PyHeap & PyValue):
  do IO<PyHeap & PyValue>:
    n : PyInt <- PyEffects.environment_size()
    return (h, VInt{n})

def PyHost.require(pair: PyHeap & PyValue) -> IO(PyHeap & PyValue):
  (h, value) = pair
  PyHost.require_value(h, value)

def PyHost.require_value(h: PyHeap, value: PyValue) -> IO(PyHeap & PyValue):
  match value:
    case VError{message}:
      IO.die(PyHeap & PyValue, 1, message)
    case other:
      IO.pure(PyHeap & PyValue, (h, other))

def PyHost.decode(h: PyHeap, text: PyValue) -> IO(PyHeap & PyValue):
  PyHost.require(PyJSON.decode(h, text))

def PyHost.render(+h: PyHeap, value: PyValue, sorted: Bool, ascii_only: Bool, comma: String, colon: String) -> IO(PyHeap & PyValue):
  PyHost.require((h, PyJSON.render(h, value, sorted, ascii_only, comma, colon)))
'''

# Work on the *internal* heap emitter format, not arbitrary user Bend code.
# Its pair-normalization pass already evaluates calls exactly once. Lift the
# explicit generated continuations to IO, including recursive branch helpers.
_DECL=re.compile(r'(?m)^(?:(?:@unsafe )?def ([\w.]+)\(|type ([\w.]+) is Data:)')
_CALL=re.compile(r'^([\w.]+)\(')
_STRING=re.compile(r'"(?:\\.|[^"\\])*"')
_TOKEN=re.compile(r'(?<![\w.])([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)\s*\(')


def calls(text):return set(_TOKEN.findall(_STRING.sub('""',text)))


def split_args(text):
    stack=[]; pieces=[]; start=0; quote=False; escaped=False
    for i,c in enumerate(text):
        if quote:
            if escaped:escaped=False
            elif c=='\\':escaped=True
            elif c=='"':quote=False
        elif c=='"':quote=True
        elif c in '([{':stack.append(c)
        elif c in ')]}':
            if not stack or '([{'.index(stack.pop())!=')]}'.index(c):raise ValueError('unbalanced generated call')
        elif c==',' and not stack:
            pieces.append(text[start:i].strip());start=i+1
    if stack or quote:raise ValueError('unbalanced generated call')
    if text.strip():pieces.append(text[start:].strip())
    return pieces


def lift_io(source):
    matches=list(_DECL.finditer(source)); blocks={}
    for i,m in enumerate(matches):
        key=m.group(1) or m.group(2)
        if key in blocks:raise ValueError('duplicate generated definition '+key)
        blocks[key]=source[m.start():matches[i+1].start() if i+1<len(matches) else len(source)].strip()
    generated={name for name,body in blocks.items() if re.fullmatch(r'py(?:3|5)_\w+|py_pair_cont_\d+',name) and body.splitlines()[0].endswith(' -> '+PAIR+':')}
    effects=set(HOST)
    while True:
        more={name for name in generated-effects if calls(blocks[name].partition('\n')[2]) & effects}
        if not more:break
        effects.update(more)
    # No callback, implicit runtime dispatcher or other unlifted function can
    # call an effectful definition as though it returned a pure pair.
    for name,body in blocks.items():
        if name not in generated and name not in HOST and name!='main' and calls(body.partition('\n')[2]) & effects:
            raise ValueError('effect reaches unlifted runtime definition '+name)
    counter=0
    def lower_expr(expr, statements, *, tail=False):
        nonlocal counter
        needed=calls(expr)&effects
        if not needed:return (expr,False)
        match=_CALL.match(expr)
        if not match or not expr.endswith(')'):
            raise ValueError('effect in non-call continuation expression '+expr)
        name=match[1]; args=split_args(expr[match.end():-1]); replaced=[]
        for arg in args:
            v,e=lower_expr(arg,statements)
            if e:raise AssertionError('non-tail expression not bound')
            replaced.append(v)
        rewritten=name+'('+', '.join(replaced)+')'
        if name not in effects:return rewritten,False
        if tail:return rewritten,True
        counter+=1; var=f'pyhost_result_{counter}'
        statements.append(f'{var} : {PAIR} <- {rewritten}')
        return var,False
    for name in sorted(generated & effects):
        lines=blocks[name].splitlines(); out=[lines[0].removesuffix(PAIR+':')+'IO('+PAIR+'):']
        for line in lines[1:]:
            raw=line.strip(); indent=line[:len(line)-len(line.lstrip())]
            if not raw or raw.startswith(('match ','case ')) or ' = ' in raw:
                if calls(raw)&effects:raise ValueError('effect before continuation boundary: '+raw)
                out.append(line);continue
            statements=[]; expr,monadic=lower_expr(raw,statements,tail=True)
            if not monadic:expr=f'IO.pure({PAIR}, {expr})'
            if statements:out.extend([indent+f'do IO<{PAIR}>:',*[indent+'  '+s for s in statements],indent+'  '+expr])
            else:out.append(indent+expr)
        blocks[name]='\n'.join(out)
    if 'py3_main' in effects:
        main=blocks['main']; m=re.fullmatch(r'def main\(\) -> IO\(Unit\):\n  PyHeap.finish_io\(py3_main\(PyHeap.empty\(\)\), (True\{\}|False\{\})\)',main)
        if not m:raise ValueError('unknown heap entry shape')
        blocks['main']=f'def main() -> IO(Unit):\n  do IO<Unit>:\n    result : {PAIR} <- py3_main(PyHeap.empty())\n    PyHeap.finish_io(result, {m[1]})'
    return reorder_bend_declarations(source[:matches[0].start()]+'\n\n'+'\n\n'.join(blocks.values())+'\n')


class UnifiedCompiler(HeapCompiler):
    def __init__(self,tree,source_name='<input>',**kwargs):
        self.host=HostSource(tree,source_name); source=self.host.lower()
        super().__init__(source,source_name,**kwargs)

    def json_tree(self,node,env,heap,lines,*,nested=False):
        # Only fresh literal containers constructed for this render. Do not
        # admit arbitrary mutable heap objects, cycles or object repr fallback.
        if isinstance(node,ast.Dict):
            heap,ref=self.pair(f'PyHeap.new_dict({heap})',lines)
            for k,v in zip(node.keys,node.values):
                if k is None:self.fail('JSON dictionary unpacking not lowered',node)
                heap,key,kt=self.expr(k,env,heap,lines)
                if kt!='str':self.fail('JSON dictionary key must be str',k)
                heap,value,vt=self.json_tree(v,env,heap,lines,nested=True)
                heap=self.modify(f'PyHeap.dict_set({heap}, {ref}, {key}, {value})',lines)
            return heap,ref,'JsonDict'
        if isinstance(node,ast.List):
            items=[]
            for n in node.elts:
                heap,value,vt=self.json_tree(n,env,heap,lines,nested=True);items.append(value)
            literal='['+', '.join(items)+']' if items else 'Nil{}'
            heap,ref=self.pair(f'PyHeap.new_list({heap}, {literal})',lines)
            return heap,ref,'JsonList'
        heap,value,typ=self.expr(node,env,heap,lines)
        if typ not in ('str','int','bool','None') and not (typ=='JsonValue' and not nested):
            self.fail('host JSON rendering requires decoded JSON, fresh JSON literals or scalars',node)
        return heap,value,typ

    def expr(self,node,env,heap,lines):
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in (path_locals.PATH_OK,path_locals.PATH_PAYLOAD):
            heap,value,typ=self.expr(node.args[0],env,heap,lines)
            if typ!='str':self.fail('invalid path outcome',node)
            is_ok=node.func.id==path_locals.PATH_OK
            return heap,self.bind(f'PyNative.path_outcome_{"ok" if is_ok else "payload"}({value})',lines),'bool' if is_ok else 'str'
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in (scalar.collections.OUTCOME_OK,scalar.collections.OUTCOME_PAYLOAD):
            heap,value,typ=self.expr(node.args[0],env,heap,lines)
            if typ!='str':self.fail('invalid collection outcome',node)
            is_ok=node.func.id==scalar.collections.OUTCOME_OK
            return heap,self.bind(f'PyNative.collection_{"outcome_ok" if is_ok else "outcome_payload"}({value})',lines),'bool' if is_ok else 'str'
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id==scalar.FOREIGN:
            op=node.args[0].value
            typ,arity=scalar.OPS[op]; args=[]
            for i,a in enumerate(node.args[1:]):
                heap,val,kind=self.expr(a,env,heap,lines)
                if kind != ('int' if op in (4,11,12) or (op==10 and i==1) else 'str'):self.fail('native scalar argument type mismatch',a)
                args.append(val)
            if op in (2,3):expression=f'PyHost.scalar_clock({heap}, {op})'
            elif op==4:expression=f'PyHost.scalar_nonce({heap}, {args[0]})'
            elif op in (11,12):expression=f'PyHost.collection_new({heap}, {op}, {args[0]})'
            elif op in (13,14,20):expression=f'PyHost.collection_mutate({heap}, {op}, {args[0]}, '+(args[1] if len(args)==2 else 'VStr{""}')+')'
            elif op==21:expression=f'PyHost.collection_try_put({heap}, {args[0]}, {args[1]})'
            elif op==17:expression=f'PyHost.collection_count({heap}, {args[0]})'
            elif op in (18,19):expression=f'PyHost.collection_query({heap}, {op}, {args[0]})'
            elif op==35:expression=f'PyHost.path_bool({heap}, {args[0]})'
            elif op==36:expression=f'PyHost.path_write({heap}, {args[0]}, {args[1]})'
            elif op==10:expression=f'PyHost.scalar_arg_int({heap}, {args[0]}, {args[1]})'
            else:
                while len(args)<2:args.append('VStr{""}')
                expression=f'PyHost.scalar_text({heap}, {op}, {args[0]}, {args[1]})'
            heap,val=self.pair(expression,lines);return heap,val,typ
        if isinstance(node,ast.Call) and isinstance(node.func,ast.Name) and node.func.id in (READ,ENV,LOADS,_DUMPS):
            name=node.func.id
            if name==ENV:
                heap,val=self.pair(f'PyHost.environment_size({heap})',lines);return heap,val,'int'
            if name in (READ,LOADS):
                heap,arg,typ=self.expr(node.args[0],env,heap,lines)
                if typ!='str':self.fail('host text input must be str',node)
                method='read_text' if name==READ else 'decode'
                heap,val=self.pair(f'PyHost.{method}({heap}, {arg})',lines)
                return heap,val,'str' if name==READ else 'JsonValue'
            value,sort,ascii_flag,comma,colon=node.args
            heap,arg,typ=self.json_tree(value,env,heap,lines)
            flags=lambda v:'True{}' if v.value else 'False{}'
            heap,val=self.pair(f'PyHost.render({heap}, {arg}, {flags(sort)}, {flags(ascii_flag)}, "{comma.value}", "{colon.value}")',lines)
            return heap,val,'str'
        return super().expr(node,env,heap,lines)

    def compile(self):
        source=super().compile()
        runtime=[]
        features=self.host.features
        if features&{'read','environment'}:runtime.append(_READ_RUNTIME)
        if 'read' in features:runtime.append(_TEXT_RUNTIME)
        if 'environment' in features:runtime.append(_ENV_RUNTIME)
        if 'render' in features:runtime.append(JSON_RUNTIME)
        if 'scalar' in features:runtime.extend([scalar.INT_PARSE,scalar.RUNTIME])
        if 'collection' in features:runtime.append(scalar.COLLECTION_RUNTIME)
        if 'path_io' in features:runtime.append(scalar.PATH_RUNTIME)
        if 'path_outcome' in features:runtime.append(path_locals.OUTCOME_RUNTIME)
        if 'decode' in features:
            source=source.replace('import Base\n','import Base\n'+IMPORTS,1)
            runtime.append(DECODE_RUNTIME)
        # Include only adapters with available dependencies.
        selected={'PyHost.read_text':'read','PyHost.environment_size':'environment','PyHost.decode':'decode','PyHost.render':'render'}
        for block in re.split(r'(?m)(?=^def )',HOST_RUNTIME):
            if not block.strip():continue
            name=_DECL.match(block).group(1)
            if (name in selected and selected[name] in features) or (name.startswith('PyHost.require') and features&{'decode','render'}):runtime.append(block)
        try:return lift_io(source+'\n'+'\n'.join(runtime))
        except ValueError as exc:raise TranslationError(str(exc),source=self.source_name) from exc
