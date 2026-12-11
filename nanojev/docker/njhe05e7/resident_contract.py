"""Exact executable/ABI/public-plaintext identity, scoped to the fixed square chain."""
from pathlib import Path
import hashlib,json
GROUP=('square0','square1','square2','square3')
EXPECTED_E6={'warm_probe.py': '9b0484531eb8b6aa64bd934bc91f492161b40f98185769e569ff6b74a95c5c72', 'warm_evidence.py': 'a731aee952952773f2e59c6c07d44303e39fb1f65b6320be30258f77bec64f7c', 'cache_contract.py': '286d364f1858a3995c7b6e1de80209a796da23e6c38ae306359bad76a60c517c', 'cache_backend.py': '1fbbeea751085b3128c8a32443218d358fe3245613212f5f3b39fa0a518a2126', 'source_guard.py': 'fc39013927588ae072ff42eb48c9e2c7f39bc7dd13a60dc73fe7c8b2a789532f', 'host.py': '4f533f6f00c9b854d62a46f18470ad8ffcfde4d9f13024abe4cf227fe05a1ab6'}

def verify_e6(root):
    for name,want in EXPECTED_E6.items():
        if hashlib.sha256((Path(root)/name).read_text(encoding='utf-8').encode()).hexdigest()!=want:
            raise RuntimeError('E6_SOURCE_DRIFT:'+name)

def artifact_identity(root):
    root=Path(root); h=hashlib.sha256(); count=0
    for p in sorted(root.rglob('*')):
        if p.is_symlink(): raise RuntimeError('RESIDENT_ARTIFACT_SYMLINK')
        if not p.is_file(): continue
        rel=p.relative_to(root)
        # Evalkeys may be freshly randomized but refer to the exact same key object;
        # the compiled input manifest still binds every required evaluation key.
        if rel.parts[0]=='evalkeys': continue
        count+=1
        h.update(json.dumps([rel.as_posix(),p.stat().st_size]).encode()+b'\0')
        with p.open('rb') as stream:
            for b in iter(lambda:stream.read(1048576),b''): h.update(b)
    if not count: raise RuntimeError('EMPTY_EXECUTABLE_IDENTITY')
    return h.hexdigest()

def can_reuse(previous,current,old_signature,signature,old_artifact,artifact):
    return (previous in GROUP[:-1] and current==GROUP[GROUP.index(previous)+1]
            and bool(old_signature) and old_signature==signature
            and bool(old_artifact) and old_artifact==artifact)
