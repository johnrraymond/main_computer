"""Strict process-local cache admission. No external cache lookup."""
import hashlib,json,shutil
from pathlib import Path
import numpy as np

def require(ok,why):
    if not ok: raise RuntimeError(why)

def tree_digest(path):
    path=Path(path); h=hashlib.sha256()
    require(path.exists(),'ARTIFACT_MISSING')
    entries=[path] if path.is_file() else sorted(path.rglob('*'))
    for f in entries:
        require(not f.is_symlink(),'ARTIFACT_SYMLINK')
        if not f.is_file(): continue
        label=f.name if path.is_file() else f.relative_to(path).as_posix()
        h.update(json.dumps([label,f.stat().st_size],separators=(',',':')).encode()+b'\0')
        with f.open('rb') as stream:
            for block in iter(lambda:stream.read(1024*1024),b''): h.update(block)
    return h.hexdigest()

def stage_signature(name,inputs,levels,constants,boot,scale,main,bootstrap):
    c=[]
    for k,(v,s) in constants.items():
        a=np.ascontiguousarray(v); c.append([k,str(a.dtype),list(a.shape),hashlib.sha256(a.tobytes()).hexdigest(),float(s).hex()])
    return hashlib.sha256(json.dumps([name,inputs,levels,c,boot,float(scale).hex(),main,bootstrap],separators=(',',':')).encode()).hexdigest()

class SessionCache:
    def __init__(self,root,identity,key,context):
        self.root=Path(root); self.root.mkdir(); self.identity=identity; self.key=key; self.context=context; self.entries={}; self.bytes=0
    def check_context(self,key,context):
        require(key is self.key and context is self.context,'CACHE_KEY_CONTEXT_CHANGED')
    def has(self,name): return name in self.entries
    def lookup(self,name,signature):
        p,s,d=self.entries[name]; require(s==signature,'CACHE_STAGE_SIGNATURE_MISMATCH:'+name); require(tree_digest(p)==d,'CACHE_ARTIFACT_MUTATION:'+name); return p
    def commit(self,name,signature,source):
        require(name not in self.entries and name.isidentifier(),'CACHE_DUPLICATE_OR_INVALID_STAGE')
        source=Path(source); d=tree_digest(source); p=self.root/name; shutil.copytree(source,p)
        require(tree_digest(p)==d,'CACHE_SNAPSHOT_MISMATCH:'+name)
        self.entries[name]=(p,signature,d); self.bytes+=sum(f.stat().st_size for f in p.rglob('*') if f.is_file()); return p
