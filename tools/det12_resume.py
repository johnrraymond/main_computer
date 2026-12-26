"""Append-only completed-trial journal with immutable run identity."""
import hashlib
import json
import os
from pathlib import Path


def digest(data):
    return hashlib.sha256(json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()


def atomic_json(path,data):
    tmp=path.with_suffix(path.suffix+".tmp")
    with tmp.open("w",encoding="utf-8") as f:
        json.dump(data,f,allow_nan=False,sort_keys=True);f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)


def key(r):
    return (r["capture_id"],r["trial"],r["attack"],r["policy"])


def open_journal(out,settings,records,resume,runtime=None):
    manifest=out/"manifest.json"; trace=out/"trials.jsonl"
    identity=dict(schema="DET12B-1",settings={k:v for k,v in settings.items() if k not in ("resume","output")},
                  dataset_sha256=digest(records),runtime=runtime)
    # Normalize JSON tuples/keys to compare exactly across process starts.
    identity=json.loads(json.dumps(identity,allow_nan=False))
    if resume:
        if not manifest.exists() or json.loads(manifest.read_text(encoding="utf-8"))!=identity:
            raise RuntimeError("resume manifest mismatch; use identical settings, data and runtime")
        if not trace.exists(): trace.touch()
    else:
        if manifest.exists() or trace.exists(): raise FileExistsError("run exists; use --resume with identical settings")
        atomic_json(manifest,identity)
        trace.touch(exist_ok=False)
    rows=[];seen=set();good=0
    with trace.open("rb") as f:
        while raw:=f.readline():
            try: row=json.loads(raw)
            except (ValueError,UnicodeError):
                if f.read(1): raise RuntimeError("corrupt nonfinal trial record")
                break
            k=key(row)
            if k in seen: raise RuntimeError("duplicate completed trial")
            rows.append(row);seen.add(k);good=f.tell()
    if trace.stat().st_size!=good:
        with trace.open("r+b") as f: f.truncate(good)
    if good:
        with trace.open("rb+") as f:
            f.seek(-1,2)
            if f.read(1)!=b"\n": f.write(b"\n")
    return trace,rows,{key(r):r for r in rows}


def reference_path(out,cid):
    return out/("reference-"+hashlib.sha256(cid.encode()).hexdigest()[:20]+".json")
