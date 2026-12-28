"""Prepare and build an isolated, pinned native candidate; never replace Ollama DLLs."""
from pathlib import Path
import argparse, hashlib, json, shutil, subprocess, tarfile, urllib.request

REV="22089e2be17c78565b3a63f3d3a2285ff008f83e"
ARCHIVE_SHA="0a4d211664adace5ae3d9e91e0a557d3f4840833cd227011c28b888376dc7019"
HERE=Path(__file__).resolve().parent
def digest(p):
    with open(p,"rb") as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
        return h.hexdigest()
def run(*a,cwd=None):
    print("RUN",*map(str,a),flush=True)
    subprocess.run(list(map(str,a)),cwd=cwd,check=True)
def prepare(root,archive):
    if digest(archive)!=ARCHIVE_SHA: raise RuntimeError("pinned archive hash mismatch")
    src=root/"source"
    if src.exists(): raise RuntimeError("source already exists; use --resume or choose fresh work directory")
    src.mkdir()
    with tarfile.open(archive,"r:gz") as t:
        members=t.getmembers()
        prefix=f"llama.cpp-{REV}/"
        # Validate every entry; only regular files and directories, no links.
        for m in members:
            if m.name==prefix.rstrip("/") and m.isdir(): continue
            if not m.name.startswith(prefix): raise RuntimeError("unexpected archive root")
            rel=m.name[len(prefix):]
            p=Path(rel)
            if not rel or p.is_absolute() or ".." in p.parts or "\\" in rel or ":" in rel or not (m.isfile() or m.isdir()):
                raise RuntimeError(f"unsafe archive member {m.name}")
        for m in members:
            if m.name==prefix.rstrip("/"): continue
            dest=src/m.name[len(prefix):]
            if m.isdir(): dest.mkdir(parents=True,exist_ok=True)
            else:
                dest.parent.mkdir(parents=True,exist_ok=True)
                with t.extractfile(m) as f, dest.open("wb") as out: shutil.copyfileobj(f,out)
    hashes=json.loads((HERE/"source_hashes.json").read_text())
    for name,expected in hashes.items():
        if digest(src/name)!=expected["before"]: raise RuntimeError(f"source contract mismatch: {name}")
    run("git","apply","--check",HERE/"native.patch",cwd=src)
    run("git","apply",HERE/"native.patch",cwd=src)
    for name,expected in hashes.items():
        if digest(src/name)!=expected["after"]: raise RuntimeError(f"patched source mismatch: {name}")
    compat=HERE/"ollama_compat"
    for name,expected in json.loads((HERE/"compat_hashes.json").read_text()).items():
        if digest(compat/name)!=expected: raise RuntimeError(f"Ollama compat mismatch: {name}")
    shutil.copytree(compat,src/"nj-ollama-compat")
    hook=src/"nj-ollama-compat/001-llama-cpp-hooks.patch"
    run("git","apply","--check",hook,cwd=src)
    run("git","apply",hook,cwd=src)
    shutil.copyfile(HERE/"runner.cpp",src/"nj-native-runner.cpp")
    with (src/"CMakeLists.txt").open("ab") as f:
        f.write(b"\n"+(HERE/"runner.cmake").read_bytes())
    (root/"source-prepared.json").write_text(json.dumps(dict(revision=REV,archive_sha256=ARCHIVE_SHA,
        runner_sha256=digest(HERE/"runner.cpp"),cmake_sha256=digest(src/"CMakeLists.txt"),
        loader_sha256=digest(src/"src/llama-model-loader.cpp")),indent=2))
    return src
def verify_prepared(root):
    src=root/"source"
    receipt=json.loads((root/"source-prepared.json").read_text())
    if receipt["revision"]!=REV or receipt["runner_sha256"]!=digest(HERE/"runner.cpp") or receipt["runner_sha256"]!=digest(src/"nj-native-runner.cpp") or receipt["cmake_sha256"]!=digest(src/"CMakeLists.txt"):
        raise RuntimeError("source preparation receipt mismatch")
    for name,expected in json.loads((HERE/"source_hashes.json").read_text()).items():
        if digest(src/name)!=expected["after"]: raise RuntimeError(f"changed {name}")
    if receipt["loader_sha256"]!=digest(src/"src/llama-model-loader.cpp"):
        raise RuntimeError("Ollama loader changed")
    for name,expected in json.loads((HERE/"compat_hashes.json").read_text()).items():
        if digest(src/"nj-ollama-compat"/name)!=expected: raise RuntimeError(f"Ollama compat changed: {name}")
    return src
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--work-dir",type=Path,required=True)
    p.add_argument("--archive",type=Path,help="existing pinned GitHub tar.gz")
    p.add_argument("--fetch",action="store_true")
    p.add_argument("--resume",action="store_true")
    p.add_argument("--cpu-only",action="store_true")
    p.add_argument("--prepare-only",action="store_true")
    p.add_argument("--jobs",type=int,default=4)
    p.add_argument("--generator",default="Ninja")
    p.add_argument("--cmake-opt",action="append",default=[],help="extra -D option, repeatable; recorded in receipt")
    a=p.parse_args(); root=a.work_dir.resolve()
    if not 1<=a.jobs<=8: p.error("jobs must be 1..8")
    if a.resume and (a.archive or a.fetch): p.error("resume cannot fetch or replace source")
    for exe in ["git"]+([] if a.prepare_only else ["cmake"] + (["ninja"] if a.generator=="Ninja" else [])):
        if not shutil.which(exe): raise RuntimeError(f"Missing prerequisite in PATH: {exe}")
    root.mkdir(parents=True,exist_ok=True)
    minimum=2 if a.prepare_only else (4 if a.cpu_only else 12)
    if shutil.disk_usage(root).free<minimum*1024**3: raise RuntimeError(f"Require at least {minimum} GiB free; choose another drive")
    if a.resume: src=verify_prepared(root)
    else:
        if bool(a.archive)==bool(a.fetch): p.error("choose --archive or --fetch")
        archive=a.archive.resolve() if a.archive else root/"upstream.tar.gz"
        if a.fetch:
            if archive.exists(): raise RuntimeError("archive exists; use --archive")
            url=f"https://codeload.github.com/ggml-org/llama.cpp/tar.gz/{REV}"
            with urllib.request.urlopen(url,timeout=60) as response, archive.open("xb") as out:
                total=0
                while True:
                    block=response.read(1024*1024)
                    if not block: break
                    total+=len(block)
                    if total>64*1024**2: raise RuntimeError("archive size bound")
                    out.write(block)
        src=prepare(root,archive)
    if a.prepare_only: print("NATIVE SOURCE PREPARED",src); return
    build=root/("build-cpu" if a.cpu_only else "build-cuda")
    opts=["-DLLAMA_BUILD_COMMON=OFF","-DLLAMA_BUILD_TESTS=OFF","-DLLAMA_BUILD_TOOLS=OFF",
          "-DLLAMA_BUILD_EXAMPLES=OFF","-DLLAMA_BUILD_SERVER=OFF","-DLLAMA_BUILD_APP=OFF",
          "-DLLAMA_BUILD_MTMD=OFF","-DBUILD_SHARED_LIBS=OFF","-DCMAKE_BUILD_TYPE=Release",
          "-DGGML_CUDA="+("OFF" if a.cpu_only else "ON"),"-DGGML_CUDA_NCCL=OFF"]
    if not a.cpu_only: opts+=["-DCMAKE_CUDA_ARCHITECTURES=86"]
    opts+=a.cmake_opt
    run("cmake","-S",src,"-B",build,"-G",a.generator,*opts)
    run("cmake","--build",build,"--config","Release","--target","nj-native-runner","--parallel",a.jobs)
    hits=[x for x in build.rglob("nj-native-runner*") if x.is_file() and x.name in ("nj-native-runner","nj-native-runner.exe")]
    if len(hits)!=1: raise RuntimeError(f"ambiguous runner: {hits}")
    binary=hits[0]
    result=dict(revision=REV,archive_sha256=ARCHIVE_SHA,runner=str(binary),sha256=digest(binary),cuda=not a.cpu_only,cmake_opts=opts)
    (root/"build-receipt.json").write_text(json.dumps(result,indent=2))
    print("NATIVE BUILD COMPLETE",json.dumps(result),flush=True)
if __name__=="__main__": main()
