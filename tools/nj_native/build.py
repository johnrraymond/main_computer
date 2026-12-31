"""Prepare and build an isolated, pinned native candidate; never replace Ollama DLLs."""
from pathlib import Path
import argparse, hashlib, json, os, shutil, subprocess, sys, tarfile, urllib.request

REV="22089e2be17c78565b3a63f3d3a2285ff008f83e"
ARCHIVE_SHA="0a4d211664adace5ae3d9e91e0a557d3f4840833cd227011c28b888376dc7019"
HERE=Path(__file__).resolve().parent
def digest(p):
    with open(p,"rb") as f:
        h=hashlib.sha256()
        for block in iter(lambda:f.read(1024*1024),b""): h.update(block)
        return h.hexdigest()
def run(*a,cwd=None,env=None):
    print("RUN",*map(str,a),flush=True)
    subprocess.run(list(map(str,a)),cwd=cwd,check=True,env=env)
MSVC_REQUIRED="14.44"  # CUDA 13.0 rejects the 14.52 toolset; pin, never inherit ambient cl
def _program_files(env):
    roots=[]
    for key in ("ProgramFiles","ProgramFiles(x86)"):
        if env.get(key): roots.append(Path(env[key]))
    return roots or [Path(r"C:\Program Files"),Path(r"C:\Program Files (x86)")]
def find_msvc(env):
    """Return (vcvarsall, toolset, all_toolsets): a VS install carrying MSVC 14.44."""
    found=[]
    for pf in _program_files(env):
        vs=pf/"Microsoft Visual Studio"
        if not vs.is_dir(): continue
        for toolset in sorted(vs.glob("*/*/VC/Tools/MSVC/*")):
            if not toolset.is_dir(): continue
            found.append(toolset.name)
            if toolset.name.startswith(MSVC_REQUIRED):
                vcvars=toolset.parents[2]/"Auxiliary"/"Build"/"vcvarsall.bat"
                if vcvars.is_file(): return vcvars,toolset.name,found
    return None,None,found
def find_cuda(env):
    """Return CUDA toolkit root containing bin/nvcc.exe, preferring v13."""
    cands=[]
    if env.get("CUDA_PATH"): cands.append(Path(env["CUDA_PATH"]))
    for pf in _program_files(env):
        base=pf/"NVIDIA GPU Computing Toolkit"/"CUDA"
        if base.is_dir(): cands+=sorted(base.glob("v*"),reverse=True)
    for c in cands:
        if (c/"bin"/"nvcc.exe").is_file(): return c
    return None
def _prepend_path(env,*dirs):
    parts=[x for x in env.get("PATH","").split(os.pathsep) if x]
    seen={x.lower() for x in parts}
    for d in reversed([str(x) for x in dirs]):
        if d.lower() not in seen: parts.insert(0,d); seen.add(d.lower())
    env["PATH"]=os.pathsep.join(parts)
def vcvars_command(vcvars):
    """Verbatim cmd.exe command line that loads vcvarsall and dumps the env.

    Must stay a single string, never a list: subprocess.run(["cmd","/c",cmd])
    makes Python's list2cmdline wrap cmd in quotes and backslash-escape the
    inner quotes, and cmd.exe does not understand C-runtime \\" escaping, so
    it tried to execute '\\"C:\\Program Files\\...\\vcvarsall.bat\\"' literally
    (live failure 2026-12-30). A string argument is passed to CreateProcess
    verbatim on Windows, and `call` makes the quoted batch path (spaces and
    all) unambiguous to cmd's own parser.
    """
    if '"' in str(vcvars): raise RuntimeError(f"vcvarsall path contains a quote: {vcvars}")
    # >nul suppresses the vcvars banner (the proven live twiddle form,
    # 2026-12-30); the marker separates any remaining banner noise from
    # the `set` dump so banner lines can never masquerade as env vars.
    return (f'cmd /c call "{vcvars}" x64 -vcvars_ver={MSVC_REQUIRED} >nul '
            f'&& echo {ENV_MARKER} && set')
ENV_MARKER="__NJ_VCVARS_ENV_BEGIN__"
def parse_env_dump(text):
    """Parse a vcvars+`set` capture into an env dict, robustly.

    Live 2026-12-30: VCToolsVersion=14.44.35207 was present in a manual
    dump yet provision reported it unset. Defenses, each cheap: ignore
    everything before the marker (banner), tolerate CRLF/BOM/blank and
    banner lines without '=', strip key whitespace, match keys
    case-insensitively (Windows env names are case-insensitive and
    `set` casing is not guaranteed), last duplicate wins. A capture
    with no marker (tests, older form) parses whole.
    """
    if ENV_MARKER in text:
        text=text.rsplit(ENV_MARKER,1)[1]
    loaded={}
    for line in text.replace("\r\n","\n").replace("\r","\n").split("\n"):
        line=line.strip().lstrip("\ufeff")
        if "=" not in line: continue
        k,v=line.split("=",1); k=k.strip()
        if not k: continue
        # Canonical casing for keys later code reads by name; a dump
        # saying vctoolSversion must still land as VCToolsVersion.
        k={"vctoolsversion":"VCToolsVersion","vctoolsinstalldir":"VCToolsInstallDir",
           "path":"PATH"}.get(k.lower(),k)
        for old in [x for x in loaded if x.lower()==k.lower() and x!=k]:
            del loaded[old]
        loaded[k]=v.strip()
    return loaded
def _env_get(loaded,name):
    for k,v in loaded.items():
        if k.lower()==name.lower(): return v
    return ""
def provision_build_env(env=None,need_cuda=True,_platform=None,_capture=None):
    """Self-provision MSVC 14.44 + CUDA for cmake; fail clearly before any partial work.

    Ambient shells are a confound: a bare terminal has no cl at all, and a
    default vcvars loads MSVC 14.52, which CUDA 13.0 rejects. Locate both
    toolchains explicitly, pin the toolset, verify what actually loaded.
    """
    env=dict(os.environ if env is None else env)
    if (_platform or sys.platform)!="win32": return env
    vcvars,toolset,found=find_msvc(env)
    if vcvars is None:
        raise RuntimeError(
            f"MSVC {MSVC_REQUIRED} toolset not found under Microsoft Visual Studio "
            f"(toolsets present: {found or 'none'}). Install the MSVC v143 "
            f"{MSVC_REQUIRED} toolset in Visual Studio Installer; CUDA 13.0 "
            "rejects newer toolsets such as 14.52, so ambient cl is not used.")
    cmd=vcvars_command(vcvars)
    print("RUN",cmd,flush=True)
    if _capture is None:
        out=subprocess.run(cmd,capture_output=True,text=True,errors="replace",env=env)
        if out.returncode!=0:
            raise RuntimeError(f"vcvarsall failed ({out.returncode}): {(out.stdout+out.stderr)[-2000:]}")
        text=out.stdout
    else:
        text=_capture(cmd,env)
    loaded=parse_env_dump(text)
    version=_env_get(loaded,"VCToolsVersion")
    if not version.startswith(MSVC_REQUIRED):
        # Fallback proof: VCToolsInstallDir pointing into the required
        # toolset tree is the same fact from the same dump (both were
        # present live). Accept it, and record the version explicitly.
        install=_env_get(loaded,"VCToolsInstallDir").replace("/","\\")
        marker="\\MSVC\\"+MSVC_REQUIRED
        if marker in install:
            version=install.split(marker,1)[1].strip("\\").split("\\")[0]
            version=MSVC_REQUIRED+("."+version if version and not version.startswith(".") else version)
            loaded["VCToolsVersion"]=version
    if not version.startswith(MSVC_REQUIRED):
        seen=sorted(k for k in loaded if k.lower().startswith(("vc","visualstudio","windowssdk")))
        tail=" | ".join(text.splitlines()[-5:])
        raise RuntimeError(f"vcvars loaded VCToolsVersion={version or 'unset'}, "
                           f"required {MSVC_REQUIRED} (toolset dir {toolset}); refusing to build. "
                           f"VC-related keys seen: {seen or 'none'}; capture tail: {tail[-500:]}")
    env.update(loaded)
    print(f"PROVISIONED MSVC {version} via {vcvars}",flush=True)
    if need_cuda:
        cuda=find_cuda(env)
        if cuda is None:
            raise RuntimeError("CUDA toolkit with bin\\nvcc.exe not found under "
                               "NVIDIA GPU Computing Toolkit\\CUDA and CUDA_PATH is unset/invalid; "
                               "install CUDA 13.0 or set CUDA_PATH to its root")
        env["CUDA_PATH"]=str(cuda); env["CUDAToolkit_ROOT"]=str(cuda)
        _prepend_path(env,cuda/"bin",cuda/"bin"/"x64")
        print(f"PROVISIONED CUDA {cuda}",flush=True)
    return env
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
    run("git","-c","core.autocrlf=false","apply","--check",HERE/"native.patch",cwd=src)
    run("git","-c","core.autocrlf=false","apply",HERE/"native.patch",cwd=src)
    for name,expected in hashes.items():
        if digest(src/name)!=expected["after"]: raise RuntimeError(f"patched source mismatch: {name}")
    compat=HERE/"ollama_compat"
    for name,expected in json.loads((HERE/"compat_hashes.json").read_text()).items():
        if digest(compat/name)!=expected: raise RuntimeError(f"Ollama compat mismatch: {name}")
    shutil.copytree(compat,src/"nj-ollama-compat")
    hook=src/"nj-ollama-compat/001-llama-cpp-hooks.patch"
    run("git","-c","core.autocrlf=false","apply","--check",hook,cwd=src)
    run("git","-c","core.autocrlf=false","apply",hook,cwd=src)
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
    if receipt["revision"]!=REV or receipt["cmake_sha256"]!=digest(src/"CMakeLists.txt"):
        raise RuntimeError("source preparation receipt mismatch")
    if receipt["runner_sha256"]!=digest(HERE/"runner.cpp"):
        # Runner-only update: refresh the copied runner and receipt; the
        # prepared engine source is untouched, so resume rebuilds one file.
        shutil.copyfile(HERE/"runner.cpp",src/"nj-native-runner.cpp")
        receipt["runner_sha256"]=digest(HERE/"runner.cpp")
        (root/"source-prepared.json").write_text(json.dumps(receipt,indent=2))
        print("RUNNER UPDATED (runner-only rebuild)",flush=True)
    elif receipt["runner_sha256"]!=digest(src/"nj-native-runner.cpp"):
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
    build_env=None if a.prepare_only else provision_build_env(need_cuda=not a.cpu_only)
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
    run("cmake","-S",src,"-B",build,"-G",a.generator,*opts,env=build_env)
    run("cmake","--build",build,"--config","Release","--target","nj-native-runner","--parallel",a.jobs,env=build_env)
    hits=[x for x in build.rglob("nj-native-runner*") if x.is_file() and x.name in ("nj-native-runner","nj-native-runner.exe")]
    if len(hits)!=1: raise RuntimeError(f"ambiguous runner: {hits}")
    binary=hits[0]
    result=dict(revision=REV,archive_sha256=ARCHIVE_SHA,runner=str(binary),sha256=digest(binary),cuda=not a.cpu_only,cmake_opts=opts)
    (root/"build-receipt.json").write_text(json.dumps(result,indent=2))
    print("NATIVE BUILD COMPLETE",json.dumps(result),flush=True)
if __name__=="__main__": main()
