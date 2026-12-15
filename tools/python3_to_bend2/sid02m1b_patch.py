"""Generate an exact new_patch bundle from the live compiler; never edit it in place.

The anchors are the reviewed SID02M1B declaration-value lowering regions. All other
bytes from the live compiler are retained, including subsequent capabilities.
"""
from __future__ import annotations

import argparse
import datetime
import difflib
import hashlib
import json
from pathlib import Path
import uuid
import zipfile

TARGET = "tools/python3_to_bend2/service_objects.py"
PATCHES = [['    def signature(self,n,mod):\n'
  "        if n.decorator_list:self.fail(n,'decorators not lowered',mod)\n"
  '        from .project import literal\n'
  '        def default(d):\n'
  '            if d is None:return None\n'
  '            # A module-level object() sentinel is a declaration-time identity,\n'
  '            # not a scalar literal or a newly allocated object at each call.\n'
  '            if isinstance(d,ast.Name):\n'
  '                for kind,stmt,_ in mod.initializers:\n'
  "                    if kind!='stmt' or not isinstance(stmt,(ast.Assign,ast.AnnAssign)):continue\n"
  '                    targets=stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]\n'
  '                    val=stmt.value\n'
  '                    if len(targets)==1 and isinstance(targets[0],ast.Name) and targets[0].id==d.id and '
  "isinstance(val,ast.Call) and isinstance(val.func,ast.Name) and val.func.id=='object' and not val.args and not "
  'val.keywords:\n'
  "                        key='__so_sentinel_default_'+self.fresh('d')\n"
  "                        mod.initializers.append(('snapshot',(mod.name,d.id,key),None))\n"
  "                        placeholder=const(None);placeholder._so_default_key=mod.name+'.'+key\n"
  '                        return ast.copy_location(placeholder,d)\n'
  '            folded=literal(d,mod.literal_defaults)\n'
  '            if folded is None and isinstance(d,ast.Constant) and (type(d.value) is float and '
  'math.isfinite(d.value) or type(d.value) is bytes and len(d.value)<=4096):folded=d\n'
  '            if folded is None or (type(folded.value) is int and '
  "len(str(abs(folded.value)))>SERVICE_MAX_INT_DIGITS):self.fail(d,'default must be immutable scalar "
  "literal',mod)\n"
  '            return ast.copy_location(folded,d)\n'
  '        n.args.defaults=[default(d) for d in n.args.defaults]\n'
  '        n.args.kw_defaults=[default(d) for d in n.args.kw_defaults]\n',
  '    def declaration_value(self,node,mod):\n'
  '        """Admit already bound native values and bounded scalar expressions.\n'
  '\n'
  '        Resolve names at the declaration frontier, not against the completed\n'
  '        module inventory. Imported values retain the existing import snapshot\n'
  '        semantics; qualified reads observe the exporting module at this point.\n'
  '        The expression itself is evaluated by the native initializer.\n'
  '        """\n'
  '        from .project import literal\n'
  '        sc=Scope(mod,top=True)\n'
  '        def initialized(owner,name):\n'
  '            for kind,stmt,_ in owner.initializers:\n'
  "                if kind=='snapshot' and stmt[2]==name:return True\n"
  "                if kind=='stmt' and isinstance(stmt,(ast.Assign,ast.AnnAssign)):\n"
  '                    targets=stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]\n'
  '                    if len(targets)==1 and isinstance(targets[0],ast.Name) and targets[0].id==name:return '
  'True\n'
  '            return False\n'
  '        if literal(node) is not None:return True\n'
  '        if isinstance(node,ast.Constant):\n'
  '            return type(node.value) is float and math.isfinite(node.value) or type(node.value) is bytes and '
  'len(node.value)<=4096\n'
  '        if isinstance(node,ast.Name):\n'
  '            return node.id in mod.bindings and self.lookup_binding(node,sc) is None and '
  'initialized(mod,node.id)\n'
  '        if isinstance(node,ast.Attribute):\n'
  '            ref=self.lookup_binding(node,sc)\n'
  "            return bool(ref and ref[0]=='local_export' and ref[1] not in self.loading and "
  'initialized(self.modules[ref[1]],ref[2]))\n'
  '        if isinstance(node,ast.UnaryOp) and isinstance(node.op,(ast.USub,ast.Invert)):\n'
  '            return self.declaration_value(node.operand,mod)\n'
  '        if isinstance(node,ast.BinOp) and (type(node.op) in BINOPS and not isinstance(node.op,ast.Div) or '
  'isinstance(node.op,ast.Pow)):\n'
  '            return self.declaration_value(node.left,mod) and self.declaration_value(node.right,mod)\n'
  '        return False\n'
  '\n'
  '    def declaration_class_scope(self,node,owner,member,mod):\n'
  '        # Class namespace values are not module globals. Until class namespace\n'
  '        # storage is linked, reject a reference shadowed by a prior member.\n'
  '        if not isinstance(owner,ast.ClassDef) or member not in owner.body:return\n'
  '        bound=set()\n'
  '        for st in owner.body[:owner.body.index(member)]:\n'
  '            if isinstance(st,(ast.FunctionDef,ast.ClassDef)):bound.add(st.name)\n'
  '            elif isinstance(st,ast.AnnAssign) and isinstance(st.target,ast.Name):bound.add(st.target.id)\n'
  '            elif isinstance(st,ast.Assign):bound.update(t.id for t in st.targets if isinstance(t,ast.Name))\n'
  '        if any(isinstance(x,ast.Name) and x.id in bound for x in ast.walk(node)):\n'
  "            self.fail(node,'class-local declaration value not linked',mod)\n"
  '\n'
  '    def signature(self,n,mod):\n'
  "        if n.decorator_list:self.fail(n,'decorators not lowered',mod)\n"
  '        from .project import literal\n'
  '        def default(d):\n'
  '            if d is None:return None\n'
  "            if hasattr(d,'_so_default_key'):return d  # inherited forwarding signature\n"
  '            self.declaration_class_scope(d,self.parents.get(n),n,mod)\n'
  '            # Preserve the existing closed single-module literal specialization\n'
  '            # only where no source global write can invalidate it. Linked\n'
  '            # modules must use ordered native capture for nonliteral values.\n'
  '            bindings={}\n'
  '            if not self.project_root:\n'
  '                names={x.id for x in ast.walk(d) if isinstance(x,ast.Name)}\n'
  '                if names and not any(isinstance(x,ast.Global) and names.intersection(x.names) for x in '
  'ast.walk(mod.tree)):\n'
  '                    bindings=mod.literal_defaults\n'
  '            folded=literal(d,bindings)\n'
  '            if folded is None and isinstance(d,ast.Constant) and (type(d.value) is float and '
  'math.isfinite(d.value) or type(d.value) is bytes and len(d.value)<=4096):folded=d\n'
  '            if folded is not None:\n'
  '                if type(folded.value) is int and '
  "len(str(abs(folded.value)))>SERVICE_MAX_INT_DIGITS:self.fail(d,'default exceeds immutable scalar literal "
  "domain',mod)\n"
  '                return ast.copy_location(folded,d)\n'
  "            if not self.declaration_value(d,mod):self.fail(d,'default must be immutable scalar literal or "
  "previously initialized declaration value',mod)\n"
  '            # Keep the existing sentinel ABI for the already admitted object()\n'
  '            # case. Other expressions use an ordinary native global capture.\n'
  "            prefix='__so_decl_default_'\n"
  '            if isinstance(d,ast.Name):\n'
  '                for kind,stmt,_ in mod.initializers:\n'
  "                    if kind!='stmt' or not isinstance(stmt,(ast.Assign,ast.AnnAssign)):continue\n"
  '                    targets=stmt.targets if isinstance(stmt,ast.Assign) else [stmt.target]\n'
  '                    val=stmt.value\n'
  '                    if len(targets)==1 and isinstance(targets[0],ast.Name) and targets[0].id==d.id and '
  "isinstance(val,ast.Call) and isinstance(val.func,ast.Name) and val.func.id=='object' and not val.args and not "
  'val.keywords:\n'
  "                        prefix='__so_sentinel_default_';break\n"
  "            key=prefix+self.fresh('d')\n"
  '            # Use the existing ordered statement initializer and global store.\n'
  '            # Never execute user Python during translation.\n'
  '            stmt=ast.copy_location(ast.Assign(targets=[mkname(key,True)],value=d),d)\n'
  "            mod.initializers.append(('stmt',stmt,None))\n"
  '            # Distinct placeholders are important for overload/dispatch\n'
  '            # signature comparisons that use ast.dump rather than custom attrs.\n'
  "            placeholder=const(mod.name+'.'+key);placeholder._so_default_key=mod.name+'.'+key\n"
  '            return ast.copy_location(placeholder,d)\n'
  '        n.args.defaults=[default(d) for d in n.args.defaults]\n'
  '        n.args.kw_defaults=[default(d) for d in n.args.kw_defaults]\n'],
 ['                    def allowed(x):\n'
  '                        if isinstance(x,ast.Constant):return True\n'
  '                        if isinstance(x,ast.Name):return x.id in mod.bindings\n'
  '                        if isinstance(x,ast.Tuple):return all(allowed(y) for y in x.elts)\n'
  '                        if isinstance(x,ast.Call):return '
  "self.lookup_binding(x.func,Scope(mod,top=True))==('foreign','pathlib','Path') and len(x.args)==1 and not "
  'x.keywords and allowed(x.args[0])\n'
  '                        from .project import literal\n'
  '                        return literal(x,mod.literal_defaults) is not None\n'
  "                    if not allowed(st.value):self.fail(st,'unsupported frozen record default expression',mod)\n"
  '                    from .project import literal\n'
  '                    folded=literal(st.value,mod.literal_defaults)\n'
  '                    value=folded if folded is not None else st.value\n',
  '                    self.declaration_class_scope(st.value,cls,st,mod)\n'
  '                    def allowed(x):\n'
  '                        if isinstance(x,ast.Tuple):return all(allowed(y) for y in x.elts)\n'
  '                        if isinstance(x,ast.Call):return '
  "self.lookup_binding(x.func,Scope(mod,top=True))==('foreign','pathlib','Path') and len(x.args)==1 and not "
  'x.keywords and allowed(x.args[0])\n'
  '                        return self.declaration_value(x,mod)\n'
  "                    if not allowed(st.value):self.fail(st,'unsupported frozen record default expression',mod)\n"
  '                    from .project import literal\n'
  '                    folded=literal(st.value)\n'
  '                    value=folded if folded is not None else st.value\n'],
 ["                    placeholder=const(None);placeholder._so_default_key=mod.name+'.'+key\n"
  '                    defaults[name]=placeholder;st.value=None',
  "                    placeholder=const(mod.name+'.'+key);placeholder._so_default_key=mod.name+'.'+key\n"
  '                    defaults[name]=placeholder;st.value=None']]

def transform(raw: bytes) -> bytes:
    source = raw.decode("utf-8")
    windows = "\r\n" in source
    if windows and "\n" in source.replace("\r\n", "") or "\r" in source.replace("\r\n", ""):
        raise ValueError("mixed or unsupported line endings; refusing to rewrite")
    text = source.replace("\r\n", "\n")
    for i, (old, new) in enumerate(PATCHES, 1):
        if text.count(old) != 1 or (new in text):
            raise ValueError(f"SID02M1B anchor {i} absent, ambiguous, or already applied; no compiler changes made")
        text = text.replace(old, new, 1)
    compile(text, TARGET, "exec")
    return (text.replace("\n", "\r\n") if windows else text).encode("utf-8")


def generate(root: Path) -> Path:
    root = root.resolve()
    target = (root / TARGET).resolve(strict=True)
    if not target.is_relative_to(root) or not target.is_file():
        raise ValueError("compiler path outside repository or not a regular file")
    original = target.read_bytes()
    updated = transform(original)
    digest = hashlib.sha256(updated).hexdigest()
    diff = "".join(difflib.unified_diff(original.decode("utf-8").splitlines(keepends=True),
        updated.decode("utf-8").splitlines(keepends=True), fromfile="a/" + TARGET, tofile="b/" + TARGET, lineterm="\n"))
    manifest = {"format": 1, "changes": [{"path": TARGET, "operation": "modify", "sha256": digest}]}
    stamp = datetime.datetime.now(datetime.timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    folder = root / "runtime/reports/python3_to_bend2/SID02M1B" / (stamp + "-" + uuid.uuid4().hex[:12])
    folder.mkdir(parents=True, exist_ok=False)
    bundle = folder / "py2bend_SID02M1B_live_compiler.zip"
    with zipfile.ZipFile(bundle, "x", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("manifest.json", json.dumps(manifest, indent=2) + "\n")
        z.writestr("reference.patch", diff)
        z.writestr("files/" + TARGET, updated)
    (folder / "report.json").write_text(json.dumps({"status": "PATCH_GENERATED_NOT_APPLIED", "target": TARGET,
        "before_sha256": hashlib.sha256(original).hexdigest(), "after_sha256": digest,
        "reviewed_anchors": len(PATCHES), "bundle": str(bundle)}, indent=2) + "\n", encoding="utf-8")
    return bundle


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    a = p.parse_args()
    try:
        print(generate(a.root))
    except (OSError, ValueError, SyntaxError) as exc:
        p.exit(2, f"SID02M1B blocked: {exc}\n")


if __name__ == "__main__":
    main()
