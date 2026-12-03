"""Scoped B03C native binding witnesses; never connect to a resident database.

The SDK ABI fixture tests ordering, retry, and exception propagation. It is not
FoundationDB transactional refinement or proof of full Stable Hub semantics.
"""
from __future__ import annotations
import ast
import hashlib
import io
from pathlib import Path
import subprocess
import tarfile
from . import native_execution as native, value_module_gate as credit
from .build import compile_native, unpack_native
from .compiler_semantics_gate import RUN_ELF
from .service_objects import Compiler

STORE='main_computer/stable_hub_worker_sessions.py'
SDK_FIXTURE='tests/fixtures/python3_to_bend2/fdb_transaction_sdk_fixture.c'
EXPECTED_TRACE=['TX 1','COMMIT 1 1','ON_ERROR 1 1020','COMMIT 1 2','TX 2','TX 3','COMMIT 3 1','ON_ERROR 3 2000','TX 4']
PROBE='''
class Store:
    def __init__(self):
        import fdb
        fdb.api_version(740)
        import fdb.tuple
        self._fdb = fdb
        self.db = fdb.open(cluster_file="/disposable/sdk-fixture.cluster")
        self.local = threading.local()

    def run(self):
        trace = {"attempts": 0}
        @self._fdb.transactional
        def work(tr: Any) -> Any:
            _configure_fdb_transaction_safety(tr)
            trace["attempts"] += 1
            self.local.transaction = tr
            try:
                self.local.transaction[self._fdb.tuple.pack(("b03", 1))] = b"value"
                return 41 + trace["attempts"]
            finally:
                self.local.transaction = None
        result = work(self.db)
        assert result == 43
        assert trace["attempts"] == 2
        assert getattr(self.local, "transaction", None) is None
        @self._fdb.transactional
        def abort(tr: Any) -> Any:
            _configure_fdb_transaction_safety(tr)
            raise ValueError("application abort")
        try:
            abort(self.db)
            assert False
        except ValueError:
            pass
        @self._fdb.transactional
        def terminal(tr: Any) -> Any:
            _configure_fdb_transaction_safety(tr)
            tr[b"terminal"] = b"value"
            return 1
        rejected = False
        try:
            terminal(self.db)
        except Exception:
            rejected = True
        assert rejected
        @self._fdb.transactional
        def nested(active: Any) -> Any:
            active[b"nested"] = b"value"
            return 41
        tr = self.db.create_transaction()
        _configure_fdb_transaction_safety(tr)
        assert nested(tr) == 41

def main():
    store = Store()
    store.run()
    print("B03_FDB_CALLBACK_ABI_PASS")
'''

def sha(raw):return hashlib.sha256(raw).hexdigest()

def transaction_source(root):
    raw=(Path(root)/STORE).read_bytes();source=raw.decode('utf-8-sig');tree=ast.parse(source)
    fn=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='_configure_fdb_transaction_safety')
    constants=[]
    for name in ('STABLE_WORKER_SESSION_FDB_TRANSACTION_TIMEOUT_MS','STABLE_WORKER_SESSION_FDB_RETRY_LIMIT'):
        n=next(n for n in tree.body if isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id==name)
        constants.append(ast.get_source_segment(source,n))
    linked='\n'.join([*constants,ast.get_source_segment(source,fn)])
    return 'from __future__ import annotations\nfrom typing import Any\nimport os\nimport threading\n'+linked+'\n'+PROBE,sha(raw),sha(linked.encode())

def build(code,folder,args,row):
    raw=code.encode();(folder/'program.bend').write_bytes(raw);row['bend_sha256']=sha(raw)
    if args.source_only:return None
    result=compile_native(code,args.bend,args.wsl,args.timeout);(folder/'compiler.stderr.txt').write_text(result.stderr,encoding='utf8')
    binary,compiler,h=unpack_native(result);(folder/'program.bin').write_bytes(binary)
    row.update(binary_sha256=h,compiler_sha256=compiler);return binary

SDK_SCRIPT=r'''set -eu
shift
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cd "$work"
tar -xf -
test "$(sha256sum program.bin | cut -d ' ' -f 1)" = "$1"
test "$(sha256sum sdk.c | cut -d ' ' -f 1)" = "$2"
cc -std=c11 -shared -fPIC -pthread sdk.c -o libfdb_c.so
chmod 700 program.bin
unset MAIN_COMPUTER_STABLE_HUB_FDB_TIMEOUT_MS MAIN_COMPUTER_STABLE_HUB_FDB_RETRY_LIMIT
LD_LIBRARY_PATH="$work" ./program.bin
'''

def transaction_gate(root,folder,args):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);root=Path(root)
    source,h,linked=transaction_source(root);fixture=(root/SDK_FIXTURE).read_bytes()
    row={'scope':'INJECTED_SDK_ABI_ACTUAL_SAFETY_ROUTINE_NOT_LIVE_FDB','source_sha256':h,'linked_slice_sha256':linked,'sdk_fixture_sha256':sha(fixture),'status':'FDB_CALLBACK_SOURCE_EMITTED_NOT_VERIFIED'}
    (folder/'probe.py').write_text(source,encoding='utf8')
    code=Compiler(source,'probe.py').compile(service_entry=True)
    binary=build(code,folder,args,row)
    if binary is not None:
        stream=io.BytesIO()
        with tarfile.open(fileobj=stream,mode='w') as t:
            for name,data in [('program.bin',binary),('sdk.c',fixture)]:
                info=tarfile.TarInfo(name);info.size=len(data);info.mode=0o600;t.addfile(info,io.BytesIO(data))
        if args.wsl:proc=native._wsl(SDK_SCRIPT,args.bend,sha(binary),sha(fixture),source=stream.getvalue(),timeout=args.timeout)
        else:
            proc=subprocess.run(['sh','-c',SDK_SCRIPT,'b03',args.bend,sha(binary),sha(fixture)],input=stream.getvalue(),capture_output=True,timeout=args.timeout)
            proc=subprocess.CompletedProcess(proc.args,proc.returncode,native._decode(proc.stdout),native._decode(proc.stderr))
        row.update(exit=proc.returncode,stdout=proc.stdout,stderr=proc.stderr)
        row['status']='FDB_CALLBACK_NATIVE_SDK_FIXTURE_PASS' if proc.returncode==0 and proc.stdout.strip()=='B03_FDB_CALLBACK_ABI_PASS' and proc.stderr.splitlines()==EXPECTED_TRACE else 'FDB_CALLBACK_NATIVE_SDK_FIXTURE_FAILED'
    if sha((root/STORE).read_bytes())!=h or sha((root/SDK_FIXTURE).read_bytes())!=row['sdk_fixture_sha256']:row['status']='INPUT_CHANGED'
    return row


def credit_gate(root,folder,args):
    folder=Path(folder);folder.mkdir(parents=True,exist_ok=True);root=Path(root);raw=(root/credit.CREDIT).read_bytes()
    # The existing immutable library supports container values internally; the
    # service ABI currently admits scalar input/output only. Do not hide that.
    cases=[c for c in credit.credit_cases() if all(type(x) in (int,str,bool,type(None)) for x in c[1])]
    path=folder/'credit_units.py';path.write_bytes(raw)
    source='from credit_units import '+', '.join(sorted({c[0] for c in cases}))+'\n'
    row={'scope':'ACTUAL_CLOSED_CREDIT_MODULE_SERVICE_SCALAR_ABI','source_sha256':sha(raw),'cases':len(cases),'excluded_non_scalar_cases':len(credit.credit_cases())-len(cases),'status':'CREDIT_SERVICE_ABI_EMITTED_NOT_VERIFIED','native_matches':0}
    row['oracle']=credit.expected_lines(path,cases,folder,args.timeout)
    code=Compiler(source,'probe.py',project_root=folder).compile(cases=cases)
    binary=build(code,folder,args,row)
    if binary is not None:
        if args.wsl:proc=native._wsl(RUN_ELF,args.bend,sha(binary),source=binary,timeout=args.timeout)
        else:
            elf=folder/'program.bin';elf.chmod(0o700);proc=subprocess.run([str(elf.resolve())],cwd=folder,capture_output=True,encoding='utf8',timeout=args.timeout)
        actual=proc.stdout.splitlines();row.update(exit=proc.returncode,actual=actual,stderr=proc.stderr,native_matches=sum(credit.match(a,b) for a,b in zip(row['oracle'],actual)))
        row['status']='CREDIT_SERVICE_ABI_NATIVE_PASS' if proc.returncode==0 and not proc.stderr and len(actual)==len(cases)==row['native_matches'] else 'CREDIT_SERVICE_ABI_NATIVE_FAILED'
    if (root/credit.CREDIT).read_bytes()!=raw:row['status']='INPUT_CHANGED'
    return row
