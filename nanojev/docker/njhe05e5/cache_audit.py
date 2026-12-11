"""Read-only audit of the installed compiler and stage lifecycle.

No cross-key reuse: compiled code and key-bound encoded inputs are distinct.
This inventory records exact source identities and candidate boundaries for a
subsequent reviewed cache patch, not a speculative cache implementation.
"""
import ast, hashlib
from pathlib import Path

def cache_audit(docker,control):
    names={'compile_one','finish','begin','checkpoint','refresh','sym','pt','__init__'}; files=[]
    for sub,filename in [('njhe05','encrypted.py'),('njhe05a','probe.py'),('njhe05c','probe_arithmetic.py'),('njhe05d','probe_scale.py'),('njhe05e4','speed_probe.py')]:
        p=docker/sub/filename
        if not p.is_file(): continue
        s=p.read_text(encoding='utf-8'); tree=ast.parse(s); rows=[]
        for node in ast.walk(tree):
            if isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)) and node.name in names:
                body=ast.get_source_segment(s,node); rows.append(dict(name=node.name,line=node.lineno,sha256=hashlib.sha256(body.encode()).hexdigest(),source=body))
        files.append(dict(path=str(p.relative_to(docker)),sha256=hashlib.sha256(s.encode()).hexdigest(),functions=rows))
    return dict(status='INVENTORY_ONLY_CACHE_NOT_ENABLED',files=files,observed_control_compile_seconds=[r['timing']['compile_seconds'] for r in control],observed_control_public_encoding_seconds=[r['timing']['public_encoding_and_evalkeys_seconds'] for r in control],observed_control_worker_load_seconds=[r['timing']['worker_load_seconds'] for r in control],required_key_parts=['compiler commit and source hashes','canonical circuit and input/output ABI','levels and scales','GPU architecture and register profile','toolchain and runtime ABI','public weight/constant hashes for encoded plaintext cache','key identity and parameter set for evaluation keys'],reason='No reuse until canonical circuit and key binding are qualified; no cache hit or warm timing claimed.')
