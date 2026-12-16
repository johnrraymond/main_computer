"""Generate an exact new_patch bundle from the live compiler; never edit it in place.

The anchors are the reviewed SID02M1 service-object lowering regions. All other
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
PATCHES = [['                        if factory.args or len(factory.keywords)!=1 or '
  "factory.keywords[0].arg!='default_factory' or not isinstance(factory.keywords[0].value,ast.Name) or "
  "self.lookup_binding(factory.keywords[0].value,Scope(mod,top=True)) not in [('builtin',name) for name in "
  "('dict','list','set')]:self.fail(st,'only builtin container default factories reviewed',mod)\n"
  '                        '
  'defaults[name]=ast.Call(func=mkname(factory.keywords[0].value.id),args=[],keywords=[])',
  '                        if factory.args or len(factory.keywords)!=1 or '
  "factory.keywords[0].arg!='default_factory':self.fail(st,'only default_factory field configuration "
  "reviewed',mod)\n"
  '                        target=factory.keywords[0].value\n'
  '                        if isinstance(target,ast.Lambda):\n'
  '                            a=target.args\n'
  '                            if a.posonlyargs or a.args or a.kwonlyargs or a.vararg or '
  "a.kwarg:self.fail(target,'record factory lambda must accept no arguments',mod)\n"
  '                            if '
  'any(isinstance(x,(ast.NamedExpr,ast.Lambda,ast.Yield,ast.YieldFrom,ast.Await)) for x in '
  "ast.walk(target.body)):self.fail(target,'record factory lambda needs separate lexical execution',mod)\n"
  '                            body=copy.deepcopy(target.body)\n'
  '                            simple=False\n'
  '                        else:\n'
  '                            # Direct callable references are captured at declaration, not looked up in '
  'the caller.\n'
  '                            # The closed-world compiler disallows rebinding static '
  'imports/functions/classes.\n'
  '                            root=target\n'
  '                            while isinstance(root,ast.Attribute):root=root.value\n'
  '                            preceding=cls.body[:cls.body.index(st)]\n'
  '                            if isinstance(root,ast.Name) and any(isinstance(x,ast.AnnAssign) and '
  'isinstance(x.target,ast.Name) and x.target.id==root.id and x.target.id in defaults or '
  "isinstance(x,ast.FunctionDef) and x.name==root.id for x in preceding):self.fail(target,'class-local "
  "factory binding not linked',mod)\n"
  '                            ref=self.lookup_binding(target,Scope(mod,top=True))\n'
  '                            if not isinstance(target,(ast.Name,ast.Attribute)) or not ref or not (ref[0] '
  "in ('builtin','class','classmethod') or ref[0]=='foreign' and ref[2] is not None or "
  "ref[0]=='local_export' and ref[2] in "
  "self.modules[ref[1]].functions.keys()|self.modules[ref[1]].classes.keys()):self.fail(target,'record "
  "factory requires a statically linked callable or zero-argument lambda',mod)\n"
  '                            body=ast.Call(func=copy.deepcopy(target),args=[],keywords=[])\n'
  "                            simple=ref in [('builtin',k) for k in ('dict','list','set')]\n"
  '                        body=ast.copy_location(body,target)\n'
  '                        body._so_record_factory_module=mod.name\n'
  '                        body._so_record_factory_simple=simple\n'
  '                        defaults[name]=body'],
 ['    def expr(self,n,sc):\n        self.current=sc.module',
  '    def expr(self,n,sc):\n'
  "        if hasattr(n,'_so_record_factory_module'):\n"
  '            owner=self.modules[n._so_record_factory_module]\n'
  "            if sc.init and not n._so_record_factory_simple:self.fail(n,'non-container record factory "
  "during module initialization needs declaration-order linkage',owner)\n"
  "            # The native frame supplies the root store; lexical lookup belongs to the factory's defining "
  'module.\n'
  '            n=copy.deepcopy(n)\n'
  '            del n._so_record_factory_module\n'
  '            return self.expr(n,Scope(owner,top=True,init=sc.init))\n'
  '        self.current=sc.module'],
 ['                    # Dataclass defaults here are either captured immutable\n'
  '                    # declaration values or built-in container factories.\n'
  '                    # The latter are fresh and have no user effects.\n',
  '                    # Packed calls bind arguments before evaluating omitted factories.\n'],
 ['                        return self.bind_packed(sc,fn,pos,kw,caps,bound)\n'
  "                    return E(self.pack_call(n,sc,['frame'],None,make))",
  '                        return self.bind_packed_record(sc,fn,pos,kw,caps,bound)\n'
  "                    return E(self.pack_call(n,sc,['frame'],None,make))"],
 ['    def packed_user_call(self,node,sc,mod,name,fn,receiver):',
  '    def bind_packed_record(self,sc,fn,pos,kw,cap,invoke):\n'
  '        params=[x.arg for x in fn.args.args]\n'
  '        defaults=dict(zip(params[len(params)-len(fn.args.defaults):],fn.args.defaults))\n'
  "        deferred={k:v for k,v in defaults.items() if hasattr(v,'_so_record_factory_module')}\n"
  '        if not deferred:return self.bind_packed(sc,fn,pos,kw,cap,invoke)\n'
  '        # A fresh opaque marker is private to this call and cannot alias supplied values.\n'
  '        # Existing native call_bind validates the entire argument bag before any factory runs.\n'
  '        def with_marker(marker):\n'
  '            caps=[*cap,marker]\n'
  '            actions=[]\n'
  '            for name in params:\n'
  "                nodes=[const(name),const('A'),const(name in defaults)]\n"
  "                row=[self.call(self.expr(x,sc),'frame') for x in nodes]\n"
  "                row.append(self.pure('String',marker) if name in deferred else "
  "self.call(self.expr(defaults.get(name,const(None)),sc),'frame'))\n"
  "                helper=self.fn('String',caps,self.evals(row,'String',caps,lambda "
  "vs:[self.raw('tuple',vs)]))\n"
  '                actions.append(self.call(helper,*caps))\n'
  '            def descriptor(rows):\n'
  '                def unpack(bound):\n'
  '                    def collect(i,values):\n'
  '                        live=list(dict.fromkeys([*caps,bound,*values]))\n'
  '                        if i==len(params):\n'
  '                            actions=[]\n'
  '                            for name,value in zip(params,values):\n'
  '                                if name not in '
  "deferred:actions.append(self.pure('String',value));continue\n"
  "                                fcap=['frame',marker,value]\n"
  "                                factory=self.call(self.expr(deferred[name],sc),'frame')\n"
  '                                '
  "helper=self.fn('String',fcap,self.check(self.raw('is',[value,marker]),'String',fcap,lambda "
  "flag:self.truth(flag,'String',fcap,[factory],[self.pure('String',value)])))\n"
  '                                actions.append(self.call(helper,*fcap))\n'
  "                            return self.evals(actions,'String',live,invoke)\n"
  "                        return self.check(self.rawtext('integer',str(i)),'String',live,lambda "
  "index:self.check(self.raw('index',[bound,index]),'String',live,lambda "
  'value:collect(i+1,values+[value])))\n'
  '                    return collect(0,[])\n'
  "                return self.check(self.raw('tuple',rows),'String',caps,lambda "
  "desc:self.check(self.raw('call_bind',[pos,kw,desc]),'String',caps,unpack))\n"
  "            return self.evals(actions,'String',caps,descriptor)\n"
  "        return self.check(self.raw('object:builtins.object'),'String',cap,with_marker)\n"
  '\n'
  '    def packed_user_call(self,node,sc,mod,name,fn,receiver):']]


def transform(raw: bytes) -> bytes:
    source = raw.decode("utf-8")
    windows = "\r\n" in source
    if windows and "\n" in source.replace("\r\n", "") or "\r" in source.replace("\r\n", ""):
        raise ValueError("mixed or unsupported line endings; refusing to rewrite")
    text = source.replace("\r\n", "\n")
    for i, (old, new) in enumerate(PATCHES, 1):
        if text.count(old) != 1 or (new in text):
            raise ValueError(f"SID02M1 anchor {i} absent, ambiguous, or already applied; no compiler changes made")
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
    folder = root / "runtime/reports/python3_to_bend2/SID02M1" / (stamp + "-" + uuid.uuid4().hex[:12])
    folder.mkdir(parents=True, exist_ok=False)
    bundle = folder / "py2bend_SID02M1_live_compiler.zip"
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
        p.exit(2, f"SID02M1 blocked: {exc}\n")


if __name__ == "__main__":
    main()
