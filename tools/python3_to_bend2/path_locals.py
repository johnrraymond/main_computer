"""Lower nonescaping, single-assignment local Path values to normalized text.

Only the reviewed terminal Path operations can observe this representation.
All other uses retain an explicit Path construction, which the host frontend
rejects. This is not a general Python Path object or identity implementation.
"""
import ast
from . import native_scalar as scalar


def lower(tree, aliases, fail):
    alias = next((a for a,m in aliases.items() if m=='pathlib'), None)
    if alias is None:
        return
    for fn in tree.body:
        if not isinstance(fn, ast.FunctionDef):
            continue
        # A lexical-only transform; no capture, comprehensions or reflection.
        if any(isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.Lambda,ast.Global,ast.Nonlocal,ast.comprehension)) and n is not fn for n in ast.walk(fn)):
            continue
        stores = {}
        for n in ast.walk(fn):
            key = n.id if isinstance(n,ast.Name) and isinstance(n.ctx,(ast.Store,ast.Del)) else n.arg if isinstance(n,ast.arg) else n.name if isinstance(n,ast.ExceptHandler) else None
            if key is not None: stores[key]=stores.get(key,0)+1
        known = {}
        def wrap(name, kind):
            return ast.Call(func=ast.Attribute(value=ast.Name(id=alias,ctx=ast.Load()),attr=kind,ctx=ast.Load()),args=[ast.Name(id=name,ctx=ast.Load())],keywords=[])
        class Rewrite(ast.NodeTransformer):
            def visit_Name(self,n):
                if isinstance(n.ctx,ast.Load) and n.id in known:
                    return ast.copy_location(wrap(n.id,known[n.id]),n)
                return n
        for i,stmt in enumerate(fn.body):
            stmt=Rewrite().visit(stmt)
            fn.body[i]=stmt
            if not (isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name)):
                continue
            name=stmt.targets[0].id
            if stores.get(name)!=1 or name in aliases:
                continue
            if any(isinstance(n,ast.Name) and n.id==name and isinstance(n.ctx,ast.Load) for old in fn.body[:i+1] for n in ast.walk(old)):
                continue
            value=stmt.value
            if scalar.path_chain(value,aliases,lambda x:x,lambda op,args,origin:True) is None:
                continue
            # `str` conversion must resolve to the builtin. HostSource also
            # checks this at lowering time, including import/exception aliases.
            known[name]='Path' if scalar.concrete_path(value,aliases) else 'PurePosixPath'
            stmt.value=ast.copy_location(ast.Call(func=ast.Name(id='str',ctx=ast.Load()),args=[value],keywords=[]),value)


PATH_OK='__pyhost_path_ok'
PATH_PAYLOAD='__pyhost_path_payload'
RESULT_PREFIX='__pyhost_path_result_'


def lower_missing_file(tree,aliases,fail,features):
    """Exact, local FileNotFoundError handling around a single path read.

    This is an explicit native outcome, not general host unwinding. Other
    errno values, unsupported encodings, and invalid text fail closed.
    """
    if 'pathlib' not in aliases.values():return
    def bound(n):
        return ((isinstance(n,ast.Name) and n.id=='FileNotFoundError' and not isinstance(n.ctx,ast.Load)) or
                (isinstance(n,ast.arg) and n.arg=='FileNotFoundError') or
                (isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef,ast.ExceptHandler)) and n.name=='FileNotFoundError') or
                (isinstance(n,(ast.Import,ast.ImportFrom)) and any((a.asname or a.name.split('.')[0])=='FileNotFoundError' for a in n.names)))
    shadowed=any(bound(n) for n in ast.walk(tree))
    class Rewrite(ast.NodeTransformer):
        counter=0
        def visit_Try(self,n):
            if len(n.body)!=1 or len(n.handlers)!=1 or n.finalbody:return self.generic_visit(n)
            body=n.body[0];h=n.handlers[0]
            if h.name or not isinstance(h.type,ast.Name) or h.type.id!='FileNotFoundError':return self.generic_visit(n)
            if shadowed:fail(h,'shadowed FileNotFoundError requires dynamic binding')
            if not (isinstance(body,ast.Return) and not n.orelse or isinstance(body,ast.Assign) and len(body.targets)==1 and isinstance(body.targets[0],ast.Name)):
                return self.generic_visit(n)
            value=body.value
            if not (isinstance(value,ast.Call) and isinstance(value.func,ast.Attribute) and value.func.attr=='read_text'):
                return self.generic_visit(n)
            def emit(op,args,origin):
                if op not in (25,26,27,28,34):raise ValueError('unreviewed path operation inside handler')
                return ast.copy_location(ast.Call(func=ast.Name(id=scalar.FOREIGN,ctx=ast.Load()),args=[ast.Constant(38 if op==34 else op),*args],keywords=[]),origin)
            def operand(a):
                if not isinstance(a,(ast.Constant,ast.Name)):
                    raise ValueError('path operand may itself throw inside handler')
                return a
            try:result=scalar.path_terminal(value,aliases,operand,emit)
            except ValueError:return self.generic_visit(n)
            if result is None:return self.generic_visit(n)
            features.update(('scalar','path_outcome'))
            self.counter+=1;name=RESULT_PREFIX+str(self.counter)
            def load():return ast.Name(id=name,ctx=ast.Load())
            def helper(fn):return ast.Call(func=ast.Name(id=fn,ctx=ast.Load()),args=[load()],keywords=[])
            assign=ast.Assign(targets=[ast.Name(id=name,ctx=ast.Store())],value=result)
            success=ast.Return(value=helper(PATH_PAYLOAD)) if isinstance(body,ast.Return) else ast.Assign(targets=body.targets,value=helper(PATH_PAYLOAD))
            def seq(stmts):
                out=[]
                for stmt in stmts:
                    node=self.visit(stmt);out.extend(node if isinstance(node,list) else [node])
                return out
            branch=ast.If(test=helper(PATH_OK),body=[success,*seq(n.orelse)],orelse=seq(h.body))
            return [ast.copy_location(assign,n),ast.copy_location(branch,n)]
    Rewrite().visit(tree)


OUTCOME_RUNTIME=r'''
def PyNative.path_outcome_ok(value: PyValue) -> PyValue:
  match value:
    case VStr{SCon{Chr{code},rest}}:
      VBool{U32.is_eq(code,49)}
    case _:
      VError{"invalid native path outcome"}

def PyNative.path_outcome_payload(value: PyValue) -> PyValue:
  match value:
    case VStr{SCon{Chr{code},rest}}:
      VStr{rest}
    case _:
      VError{"invalid native path outcome"}
'''
