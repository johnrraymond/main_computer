"""BIN03A: host-side compile-to-copy authority; never commit, push, sign or publish.

The native scope follows the incumbent SEH/SLH deployment discovery and
explicit compiler/proof inputs. The law/ELF pipelines remain the proof authority.
"""
from __future__ import annotations
import contextlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass

from .binaries import atomic_write, fingerprint, raw_manifest, sha, verify_blob
from .official_binaries import OfficialBinaries, REPOSITORY, REMOTE, PLATFORM, MAX_ASSET, MAX_EVIDENCE
from .service import RevisionError, fail

# These exact files are explanatory records, not inputs to the enrolled
# LAW-SEH/LAW-SLH campaigns. Do NOT exclude proof examples, JSON baselines,
# or arbitrary future Markdown files by extension.
INERT_DOCUMENTS = frozenset('tools/python3_to_bend2/'+p for p in (
    'ADVERSARIAL_LAWS.md','B03H-closure-audit.txt','EFFECT_LAWS.md','EXPORT.md',
    'patches/B03F-scope.txt','patches/B03IJK-scope.txt',
    'proof_examples/README.md','proof_examples/foundations/README.md',
    'proof_examples/operational_semantics.md'))

SCHEMA = 'mc.revision.binary-preparation.v1'
RECEIPT = 'mc.native-distribution.build.v1'
RUN_ID = re.compile(r'[0-9a-f]{32}\Z')
DIGEST = re.compile(r'[0-9a-f]{64}\Z')
OID = re.compile(r'(?:[0-9a-f]{40}|[0-9a-f]{64})\Z')
IMAGE = re.compile(r'sha256:[0-9a-f]{64}\Z')
# Never scope Git to an application tree, all tests, contracts or Docker.
# The compiler and its dedicated fixtures are shared by the two campaigns.
SCOPE = ('tools/python3_to_bend2', 'tests/fixtures/python3_to_bend2',
         'tools/hub_control/common/deployment.py', 'tools/seh_control/git_deployment.py',
         'tools/seh_lifetime_certify.py', 'tools/__init__.py',
         'deploy/py2bend/Dockerfile', 'deploy/py2bend/requirements-toolchain.txt',
         'deploy/py2bend/smoke.sh', 'pyproject.toml',
         'main_computer/config/hub_networks.json', 'main_computer/config/dev_contracts.json',
         'main_computer/config/test_contracts.json', 'main_computer/config/testnet_contracts.json',
         'main_computer/config/mainnet_contracts.json')


def native_source_scope(root, *, partition=False):
    """Use the same discovery and explicit proof inputs as the actual builds.

    Shared campaign scope (not a proof of a minimal per-ELF closure). Static
    deployment paths can be absent: the incumbent compiler records that state.
    Required source/proof inputs must be present and tracked. The Git gate and
    fingerprint use the *same* scope. No top-level repo-wide pathspecs.
    """
    from tools.python3_to_bend2 import coolify, proof_stable_hub as hub
    from tools.python3_to_bend2 import proof_current_seh as seh, proof_effects_lean as effects
    from tools.python3_to_bend2 import proof_adversarial_lean as adversarial
    from tools.python3_to_bend2.b03_acceptance import REFERENCE_TESTS
    root=Path(root)
    scope=set(SCOPE);required=set(required_source_paths())
    try:
        services=coolify.discover(root)
    except SyntaxError as exc:
        # A conflict in a discovered module can prevent AST discovery. Do not
        # fall back to a repository-wide commit command or bless invalid code.
        path=exc.filename
        if isinstance(path,str) and not PurePosixPath(path).is_absolute() and '..' not in PurePosixPath(path).parts:
            changes=git(root,'status','--porcelain=v1','-z','--untracked-files=all','--no-renames','--',':(literal)'+path)
            rows=[{'status':r[:2].decode('ascii'),'path':os.fsdecode(r[3:])} for r in changes.split(b'\0') if r]
            if rows and all(row['status'] in ('DD','AU','UD','UA','DU','AA','UU') for row in rows):
                raise PreparationSourceDirty(root,rows,required) from exc
        refuse('PREPARATION_SCOPE_DISCOVERY_FAILED','Invalid Python in native dependency discovery: '+str(exc))
    service_paths={}
    for service in services:
        if service.name not in ('stable_hub','seh'):continue
        service_paths[service.name]=set(service.modules)|set(service.required)|set(service.missing)
        scope.update(service_paths[service.name])
        required.update(service.modules)
        # Missing declared Python modules are never optional deployment files.
        required.update(p for p in service.missing if p not in service.required)
    proof_paths=set(seh.lifetime.REVIEWED)|set(seh.SPEC_PINS)|set(effects.FIXTURES)
    proof_paths.update(v[0] for v in adversarial.FAMILIES.values())
    proof_paths.update((hub.SPEC,hub.COVERAGE,hub.SYSTEMATIC))
    # B03 proof-only actually runs these reference suites. A successful
    # historical receipt that lists their names is not a content fingerprint.
    proof_paths.update(REFERENCE_TESTS)
    # The shared adversarial census actually reads these files. Enroll the
    # exact observed inventory (including new tracked census members).
    proof_paths.update(adversarial.inventory(root)['files'])
    # Read the proof's literal pin inventory, not arbitrary Python execution.
    # A deleted spec remains a required path and must not be staged as deletion.
    if (root/hub.SYSTEMATIC).is_file():
        spec=hub.literal_inventory(root/hub.SYSTEMATIC,['PROJECTIONS','CONTEXT_PINS','LIFECYCLE'])
        proof_paths.update(row[0] for row in spec['CONTEXT_PINS'])
    required.update(proof_paths)
    # All three are explicit Docker context files; the compiler fixture tree
    # may contain additional Python/C/Bend/Lean files used by regression gates.
    required.update(('deploy/py2bend/requirements-toolchain.txt','deploy/py2bend/smoke.sh',
                     'tools/hub_control/common/deployment.py','tools/seh_control/git_deployment.py',
                     'tools/seh_lifetime_certify.py'))
    # Both governing-law campaigns pin every immediate compiler source of
    # these types. An ignored/untracked compiler source cannot silently enter
    # the provenance envelope even if Git normally suppresses its status.
    compiler=root/'tools/python3_to_bend2'
    required.update(p.relative_to(root).as_posix() for p in compiler.glob('*')
                    if p.is_file() and p.suffix in ('.py','.lean','.bend','.c','.h','.js'))
    scope.update(rel for rel in required if not rel.startswith('tools/python3_to_bend2/'))
    for rel in scope:
        if (not isinstance(rel,str) or not rel or PurePosixPath(rel).is_absolute()
                or '..' in PurePosixPath(rel).parts or '\\' in rel or rel.startswith(':')
                or any(c in rel for c in '*?[') or ((root/rel).is_dir() and rel not in SCOPE)):
            refuse('PREPARATION_SCOPE_REFUSED','Unsafe native dependency path.')
    if partition:
        # The adversarial campaign touches both services. Keep every explicit
        # proof pin, compiler fixture and shared input in both target keys.
        # Only deployment-exclusive paths not used by those gates may separate.
        shared=set(SCOPE)|proof_paths
        # The adversarial gates execute real Python Hub/SEH modules. Retain
        # transitive imports of those proof roots, not just their direct pins.
        import ast
        index=coolify.module_index(root)
        queue=[p for p in proof_paths if p.endswith('.py') and p.startswith('main_computer/')]
        seen=set()
        while queue:
            rel=queue.pop()
            if rel in seen or not (root/rel).is_file():continue
            seen.add(rel);shared.add(rel)
            module=rel[:-3].replace('/','.').removesuffix('.__init__')
            package=module if rel.endswith('/__init__.py') else module.rpartition('.')[0]
            tree=ast.parse(coolify.read_python(root/rel),filename=rel)
            queue.extend(index[name] for name in coolify.imports(tree,package,index) if name in index)
        exclusive={}
        for name,other in (('seh','stable_hub'),('stable_hub','seh')):
            exclusive[name]=service_paths.get(name,set())-service_paths.get(other,set())-shared
        return tuple(sorted(scope)),required,exclusive
    return tuple(sorted(scope)),required


@dataclass(frozen=True)
class Native:
    name: str
    law: str
    good: str
    memory: str
    cpus: str
    entry: str

REGISTRY = (
    Native('seh','law_seh','LAW_SEH_SCOPED_PASS_SUFFICIENCY_OPEN','8g','4','main_computer/seh/relay.py'),
    Native('slh','law_slh','LAW_SLH_CURRENT_ELF_SCOPED_GATES_PASS_SUFFICIENCY_OPEN','20g','2','main_computer/stable_hub.py'),
)


def refuse(code, detail):
    fail(code, detail, 409)


def git(root,*args,check=True):
    # Git configuration is local. No network operations are invoked by this module.
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0')
    p=subprocess.run(['git','-C',str(root),*args],capture_output=True,env=env,timeout=120)
    if check and p.returncode:
        refuse('PREPARATION_GIT_REFUSED',p.stderr.decode('utf-8','replace')[-1000:] or 'Git command failed.')
    return p.stdout if check else p


def json_read(path, maximum=MAX_EVIDENCE):
    with Path(path).open('rb') as f: raw=f.read(maximum+1)
    if len(raw)>maximum:refuse('PREPARATION_REPORT_TOO_LARGE','Report exceeds bounded read: '+Path(path).name)
    value=json.loads(raw)
    if not isinstance(value,dict):refuse('PREPARATION_INVALID_REPORT','Expected JSON object.')
    return value


def path_in(root, path):
    """Translate only the established guest /workspace mount to host paths."""
    root=Path(root).resolve();text=str(path).replace('\\','/')
    if text.startswith('/workspace/'):
        p=root/text[len('/workspace/'):]
    else:
        p=Path(path);p=p if p.is_absolute() else root/p
    p=p.resolve()
    if not p.is_relative_to(root):refuse('PREPARATION_PATH_REFUSED','Path escapes configured source root.')
    return p


def report_path(root, path):
    p=path_in(root,path)
    if not p.is_relative_to(Path(root).resolve()/'runtime/reports'):
        refuse('PREPARATION_PATH_REFUSED','Evidence is not beneath runtime/reports.')
    return p


# Same operator-only commit/push workflow as the Stable Hub and SEH harnesses.
class PreparationSourceDirty(RevisionError):
    def __init__(self, root, changes, required=None):
        self.root = str(root)
        self.changes = changes
        self.command = ''
        unsafe = [row for row in changes if row['status'] in ('DD','AU','UD','UA','DU','AA','UU')
                  or row['status'] in ('AD','DA') or row['path'].endswith('/')
                  or any(ord(c) < 32 for c in row['path'])
                  or row['path'] != row['path'].strip()]
        required = required_source_paths() if required is None else required
        missing = [row['path'] for row in changes if row['path'] in required and not (root/row['path']).is_file()]
        if unsafe or missing:
            guidance = ('Resolve unmerged/net-zero or unsupported path changes and restore missing required inputs before retrying. '
                        'No commit/push command is emitted for an unresolved source state.')
        else:
            from tools.hub_control.common.deployment import _render_git_commit_push_command, _powershell_single_quote
            # Status is NUL-delimited, not quoted. A literal pathspec is needed
            # when a legal filename would otherwise be interpreted as Git magic.
            paths = [dict(row, path=(':(literal)'+row['path'] if row['path'].startswith(':') or any(c in row['path'] for c in '*?[') else row['path'])) for row in changes]
            command = _render_git_commit_push_command(paths, commit_message='Update native binary build source')
            if command:
                self.command = f"Set-Location -LiteralPath {_powershell_single_quote(self.root)} -ErrorAction Stop; {command}"
            guidance = 'Review the listed paths, copy/paste BIN03A_GIT_COMMIT_PUSH_COMMAND, then rerun the harness. No commit or push was performed by the harness.'
        preview = ', '.join(row['status']+' '+row['path'] for row in changes[:12])
        if len(changes)>12:preview+=f', ... (+{len(changes)-12} more; full list in report)'
        super().__init__('PREPARATION_SOURCE_DIRTY', 'Commit or resolve changes in the native input envelope first: '+preview+'. '+guidance, 409)

    def payload(self):
        return {**super().payload(), 'repo_root':self.root, 'dirty_paths':self.changes,
                'commit_push_command':self.command}


def required_source_paths():
    return {'tools/python3_to_bend2/distribution_campaign.py','tools/python3_to_bend2/distribution_stage.py','tools/python3_to_bend2/docker_toolchain.py',
            'deploy/py2bend/Dockerfile',*(n.entry for n in REGISTRY),
            *('tools/python3_to_bend2/'+n.law+'.py' for n in REGISTRY)}


def require_clean_source(root, scope=None, required=None):
    # Disable renames so both paths of a rename appear independently. No
    # truncated previews or quoted filenames are used to construct commands.
    if scope is None:scope,required=native_source_scope(root)
    status = git(root,'status','--porcelain=v1','-z','--untracked-files=all','--no-renames','--',*scope)
    changes = []
    for raw in status.split(b'\0'):
        if not raw:continue
        if len(raw)<4 or raw[2:3]!=b' ':
            refuse('PREPARATION_GIT_REFUSED','Malformed Git status record; no commit command generated.')
        rel=os.fsdecode(raw[3:])
        if rel in INERT_DOCUMENTS and rel not in required:continue
        changes.append({'status':raw[:2].decode('ascii'), 'path':rel})
    if changes:raise PreparationSourceDirty(root,changes,required)


def source_snapshot(root, *, details=False):
    root=Path(root).resolve()
    if Path(os.fsdecode(git(root,'rev-parse','--show-toplevel').strip())).resolve()!=root:
        refuse('PREPARATION_SOURCE_ROOT','Use the actual Main Computer Git checkout.')
    head=git(root,'rev-parse','--verify','HEAD').decode().strip()
    if not OID.fullmatch(head):refuse('PREPARATION_SOURCE_REVISION','Missing committed source revision.')
    scope,required,exclusive=native_source_scope(root,partition=True)
    require_clean_source(root,scope,required)
    items={}
    for raw in git(root,'ls-files','--stage','-z','--',*scope).split(b'\0'):
        if not raw:continue
        meta,rel=raw.split(b'\t',1);mode,_,stage=meta.decode().split();rel=os.fsdecode(rel)
        if rel in INERT_DOCUMENTS and rel not in required:continue
        # Raw tracked bytes, not Git-normalized blobs: Docker sees these bytes.
        p=root/rel
        if stage!='0' or mode not in ('100644','100755') or p.is_symlink() or not p.is_file() or not p.resolve().is_relative_to(root):
            refuse('PREPARATION_UNSAFE_INPUT','Unsupported tracked build input: '+rel)
        items[rel]={'mode':mode,'sha256':fingerprint(p)[1]}
    if not required <= set(items):refuse('PREPARATION_SOURCE_MISSING','Missing tracked build inputs: '+', '.join(sorted(required-set(items))))
    # Recheck HEAD and status after hashing to refuse a moving source snapshot.
    if native_source_scope(root,partition=True)!=(scope,required,exclusive):
        refuse('PREPARATION_SOURCE_CHANGED','Native dependency scope changed during inventory.')
    require_clean_source(root,scope,required)
    if git(root,'rev-parse','--verify','HEAD').decode().strip()!=head:
        refuse('PREPARATION_SOURCE_CHANGED','Source changed during inventory.')
    result={'source_revision':head,'input_sha256':sha(raw_manifest(items)), 'input_count':len(items)}
    if details:
        targets={n.name:{p:v for p,v in items.items() if p not in exclusive['stable_hub' if n.name=='seh' else 'seh']} for n in REGISTRY}
        return result,targets
    return result


def certified_toolchain(root, *, provision=False):
    from tools.python3_to_bend2 import docker_toolchain as dt
    from types import SimpleNamespace
    root=Path(root).resolve()
    args=SimpleNamespace(docker='docker',image=dt.IMAGE,memory='8g',cpus=4,pids=1024)
    # The incumbent certificate also has to describe today's context recipe.
    with tempfile.TemporaryDirectory(prefix='mc-binary-context-') as tmp:
        context=dt.make_context(root,Path(tmp)/'context')
    def current():
        image=dt.certified_image(root,args.docker,args.image)
        pin=json_read(dt.pin_path(root,args.image));receipt=dt.pin_path(root,args.image).parent/pin['receipt']/'report.json'
        cert=json_read(receipt)
        if cert.get('context_sha256')!=context:refuse('PREPARATION_TOOLCHAIN_STALE','Certified toolchain context differs from current inputs.')
        return {'image_id':image,'context_sha256':sha(raw_manifest(context))}
    try:return current()
    except (RevisionError,dt.DockerError,OSError,ValueError,KeyError,subprocess.SubprocessError):
        if not provision:raise
        # Reuse Docker's provisioning lock, reviewed build and offline certification.
        if dt.build(root,args)!=0:refuse('PREPARATION_TOOLCHAIN_FAILED','Toolchain provisioning/certification failed.')
        return current()


def target_snapshot(snapshot,inputs):
    return {**snapshot,'input_sha256':sha(raw_manifest(inputs)), 'input_count':len(inputs)}

def build_key(native,snapshot,toolchain):
    return sha(raw_manifest({'schema':RECEIPT,'name':native.name,'law':native.law,
          'platform':PLATFORM,'profile':'without-temporal' if native.name=='slh' else 'isolated-seh',
          'memory':native.memory,'cpus':native.cpus,'input_sha256':snapshot['input_sha256'],**toolchain}))


def check_pins(root,pins,tracked):
    if not isinstance(pins,dict) or not pins:refuse('PREPARATION_EVIDENCE_REFUSED','Missing source pins in governing-law report.')
    for rel,digest in pins.items():
        if not isinstance(rel,str) or PurePosixPath(rel).is_absolute() or '..' in PurePosixPath(rel).parts or not isinstance(digest,str) or not DIGEST.fullmatch(digest):
            refuse('PREPARATION_EVIDENCE_REFUSED','Malformed source pin.')
        if rel not in tracked:
            refuse('PREPARATION_SCOPE_INCOMPLETE','Build receipt names an input outside the committed native scope: '+rel)
        if fingerprint(path_in(root,rel))[1]!=digest:
            refuse('PREPARATION_EVIDENCE_STALE','Source pin changed: '+rel)


def campaign_artifact(root,native,run_id,expected_image):
    if not RUN_ID.fullmatch(run_id):refuse('PREPARATION_EVIDENCE_REFUSED','Invalid run identity.')
    work=Path(root)/'runtime/reports/native-distribution/campaigns'/run_id
    campaign=json_read(report_path(root,work/'campaign.json'))
    if campaign.get('schema')=='mc.native-distribution.incremental.v1':
        from .native_incremental import validate_campaign
        binary,evidence,_=validate_campaign(root,native,run_id,expected_image)
        return binary,evidence
    if campaign!={'schema':'mc.native-distribution.campaign.v1','run_id':run_id,'name':native.name,'image_id':expected_image,
            'status':'PASS','law_status':native.good,'production_promotion':False}:
        refuse('PREPARATION_EVIDENCE_REFUSED','Full governing-law campaign did not pass for '+native.name)
    return law_artifact(root,native,work/'law/report.json',expected_image)


def law_artifact(root,native,lawpath,expected_image,*,coverage=None):
    lawpath=report_path(root,lawpath);law=json_read(lawpath);work=lawpath.parent
    if (law.get('status')!=native.good or law.get('source_integrity')!='PASS'
            or law.get('production_promotion') is not False or law.get('blockers')!=[]):
        refuse('PREPARATION_EVIDENCE_REFUSED','Full governing-law campaign did not pass for '+native.name+': '+str(law.get('status'))+'; stage statuses: '+json.dumps({k:v.get('status') for k,v in law.get('stages',{}).items() if isinstance(v,dict)}))
    def pins(value):
        check_pins(root,value,tracked)
        if coverage is not None:
            for rel,digest in value.items():
                if rel in coverage and coverage[rel]!=digest:refuse('PREPARATION_EVIDENCE_MISMATCH','Conflicting historical source pins: '+rel)
            coverage.update(value)
    scope,_=native_source_scope(root)
    tracked={os.fsdecode(raw) for raw in git(root,'ls-files','-z','--',*scope).split(b'\0') if raw}
    pins(law.get('input_sha256'))
    if native.name=='seh':
        nativepath=report_path(root,work/'native/report.json');row=json_read(nativepath)
        if law['stages']['native']['status']!='B01_B02_SCOPED_NATIVE_PASS' or row.get('status')!='B01_B02_SCOPED_NATIVE_PASS' or row.get('source_integrity')!='PASS' or row.get('production_promotion') is not False:
            refuse('PREPARATION_EVIDENCE_REFUSED','SEH actual native acceptance did not pass.')
        # LAW-SEH stores a compact stage summary, not a copy of B01/B02.
        # Bind that summary to the exact nested receipt; do not require JSON
        # equality between fundamentally different schemas.
        summary=law['stages']['native']
        if law.get('schema')=='py2bend.law-seh.v1':
            for stage,wanted in {'new_laws':'SCOPED_LAWS_PASS','current_seh':'SEH_CURRENT_SCOPED_LAWS_VERIFIED','adversarial':'LEAN_ADVERSARIAL_LAWS_SCOPED_OK','python_wire':'PASS','native':'B01_B02_SCOPED_NATIVE_PASS'}.items():
                summary_stage=law.get('stages',{}).get(stage,{})
                path=report_path(root,work/stage/'report.json')
                if summary_stage.get('status')!=wanted or summary_stage.get('expected')!=wanted or not summary_stage.get('report') or report_path(root,summary_stage['report'])!=path or json_read(path).get('status')!=wanted:
                    refuse('PREPARATION_EVIDENCE_REFUSED','SEH law stage missing or not passed: '+stage)
        if 'report' in summary and (not summary['report'] or report_path(root,summary['report'])!=nativepath):
            refuse('PREPARATION_EVIDENCE_REFUSED','SEH native stage report path differs.')
        if 'expected' in summary and summary['expected']!='B01_B02_SCOPED_NATIVE_PASS':
            refuse('PREPARATION_EVIDENCE_REFUSED','SEH native stage expectation differs.')
        if coverage is not None and summary.get('schema') and summary!=row:
            refuse('PREPARATION_EVIDENCE_REFUSED','SEH embedded native receipt differs.')
        entry=row['stages']['actual_seh_service_entry']
        if entry.get('status')!='SERVICE_ENTRY_NATIVE_BUILT_NOT_CERTIFIED' or entry.get('binary_file')!='program.bin':refuse('PREPARATION_EVIDENCE_REFUSED','SEH service ELF absent.')
        pins(row['deployment_namespace']['original_sha256'])
        binary=report_path(root,work/'native/actual_seh/program.bin');expected=entry['binary_sha256']
        public_stages={'actual_seh_service_entry':{'status':entry['status'],'binary_sha256':expected}}
    else:
        n=law['stages']['native'];detail=n['details'];good='FULL_ELF_BUILT_SCOPED_GATES_PASS_NOT_SERVICE_CERTIFIED'
        if n.get('status')!=good or n.get('exit')!=0 or detail.get('status')!=good or detail.get('blockers')!=[]:
            refuse('PREPARATION_EVIDENCE_REFUSED','SLH full current-source ELF acceptance did not pass.')
        v9path=report_path(root,n['report_path']);v9=json_read(v9path)
        if v9!=detail:refuse('PREPARATION_EVIDENCE_REFUSED','SLH compiler receipt drift.')
        nativepath=report_path(root,v9['full_build_report']);row=json_read(nativepath)
        if row.get('status')!=good or row.get('source_integrity')!='PASS' or row.get('production_promotion') is not False or row.get('blockers')!=[]:
            refuse('PREPARATION_EVIDENCE_REFUSED','SLH full build receipt is not admitted.')
        target=report_path(root,v9['target_run']);emitted=json_read(target/'report.json');entry=emitted['actual_entry']
        if law['stages'].get('current_source')!=emitted:refuse('PREPARATION_EVIDENCE_REFUSED','SLH law report and current-source emission receipt differ.')
        if emitted.get('status')!='SERVICE_ENTRY_EMITTED_NOT_CERTIFIED' or emitted.get('source_integrity')!='PASS' or entry.get('profile')!='STABLE_HUB_WITHOUT_TEMPORAL' or entry.get('entry_abi')!='service-none-return-v1':
            refuse('PREPARATION_EVIDENCE_REFUSED','SLH current-source emission profile invalid.')
        pins(entry.get('source_sha256'))
        if coverage is not None:
            # B03V6 re-runs the source-law and adversarial gates. The former
            # records static deployment hashes absent from the outer law report.
            # Only enroll explicitly recorded, non-null SHA-256 pins for paths
            # within today's tracked scope; a census is NOT an ELF dependency proof.
            source_laws=row.get('stages',{}).get('SOURCE_LAWS',{})
            if source_laws.get('status')=='B03_SCOPED_SOURCE_LAWS_VERIFIED' and source_laws.get('stages',{}).get('source_integrity',{}).get('status')=='PASS':
                audit=source_laws.get('stages',{}).get('source_audit',{})
                if audit.get('status')=='STATIC_CLOSURE_INVENTORIED':
                    extra={k:v for k,v in audit.get('source_sha256',{}).items() if k in tracked and v is not None}
                    if extra:pins(extra)
                extra={k:v for k,v in source_laws.get('proof_provenance',{}).get('input_sha256',{}).items() if k in tracked and v is not None}
                if extra:pins(extra)
            adversarial=row.get('stages',{}).get('ADVERSARIAL_LAWS',{})
            if adversarial.get('status')=='LEAN_ADVERSARIAL_LAWS_SCOPED_OK' and adversarial.get('source_integrity')=='PASS' and adversarial.get('kernel_certified') is True:
                extra={k:v for k,v in adversarial.get('inventory',{}).get('files',{}).items() if k in tracked and v is not None}
                if extra:pins(extra)
            fdb=row.get('stages',{}).get('FDB_CALLBACK_NATIVE',{})
            if fdb.get('status')=='PASS' and fdb.get('fixture_sha256'):
                from tools.python3_to_bend2.b03_native_bindings import SDK_FIXTURE
                pins({SDK_FIXTURE:fdb['fixture_sha256']})
        if (entry.get('bend_sha256')!=v9.get('target_source_sha256') or row.get('input_sha256')!=entry['bend_sha256'] or row.get('source_sha256')!=entry['source_sha256'] or fingerprint(target/'actual_hub/program.bend')[1]!=entry['bend_sha256']):
            refuse('PREPARATION_EVIDENCE_REFUSED','SLH target source and full build differ.')
        full=row['stages']['FULL_BINARY'];linked=full['linked'];guard=row['stages']['ACTUAL_BINARY_ENTRY_GUARD']
        if full.get('status')!='COMPLETE_ELF_BUILT_NOT_CERTIFIED' or guard.get('status')!='PASS' or guard.get('binary_sha256')!=linked['sha256']:
            refuse('PREPARATION_EVIDENCE_REFUSED','SLH executable entry guard failed.')
        binary=report_path(root,nativepath.parent/'full/linked.bin');expected=linked['sha256']
        if report_path(root,linked['file'])!=binary:refuse('PREPARATION_EVIDENCE_REFUSED','SLH linked ELF path mismatch.')
        public_stages={'FULL_BINARY':{'status':full['status'],'linked':{'sha256':expected}},'ACTUAL_BINARY_ENTRY_GUARD':{'status':'PASS','scope':guard.get('scope')}}
    size,digest=fingerprint(binary)
    if not 0<size<=MAX_ASSET or digest!=expected:refuse('PREPARATION_EVIDENCE_MISMATCH','Native ELF differs from receipt or exceeds release size limit.')
    verify_blob(binary,{'size':size,'blob_sha256':digest,'platform':PLATFORM})
    # Share only whitelisted receipt fields; raw reports may contain paths/logs.
    public={'schema':'mc.native-distribution.evidence.v1','name':native.name,'status':row['status'],
        'production_promotion':False,'admission':'scoped-native-testing-only','law_status':law['status'],
        'law_report_sha256':fingerprint(lawpath)[1],'native_report_sha256':fingerprint(nativepath)[1],
        'image_id':expected_image,'stages':public_stages,'blob_sha256':digest,'size':size}
    return binary,public


def asset_record(row,evidence):
    raw=raw_manifest({**evidence,'source_revision':row['source_revision'],'input_sha256':row['input_sha256'],
        'build_key':row['build_key'],'docker_report_sha256':row['docker_report_sha256']})
    record={'source_revision':row['source_revision'],'build_key':row['build_key'],'blob_sha256':evidence['blob_sha256'],
        'size':evidence['size'],'platform':PLATFORM,'evidence_sha256':sha(raw),'evidence_size':len(raw),
        'admission':'scoped-native-testing-only'}
    return record,raw


def docker_receipt(root,native,run_id,image):
    path=Path(root)/'runtime/reports/native-distribution/campaigns'/run_id/'campaign.json'
    if path.is_file() and json_read(path).get('schema')=='mc.native-distribution.incremental.v1':
        from .native_incremental import validate_campaign
        return validate_campaign(root,native,run_id,image)[2]
    expected=['--name',native.name,'--run-id',run_id]
    matching=[]
    for p in (Path(root)/'runtime/reports/py2bend_docker').glob('run-*/report.json'):
        try:r=json_read(p,4*1024**2)
        except (OSError,ValueError,RevisionError):continue
        if r.get('module')=='distribution_campaign' and r.get('arguments')==expected:matching.append((p,r))
    if len(matching)!=1:refuse('PREPARATION_DOCKER_RECEIPT','Expected exactly one corresponding Docker campaign receipt.')
    p,r=matching[0]
    if r.get('status')!='COMMAND_PASS' or r.get('image_id')!=image or r.get('guest',{}).get('exit_code')!=0 or r.get('production_promotion') is not False:
        refuse('PREPARATION_DOCKER_RECEIPT','Docker campaign did not pass with the selected certified image.')
    return fingerprint(p)[1]


# A historical run must be tied to a successful Docker execution, not a
# plausible filename or mtime. The guest prints the exact law report path.
# Do not invent provenance for WSL/source-only/partial campaigns.
def legacy_docker_receipt(root,native,lawpath,image):
    guest='/workspace/'+lawpath.relative_to(root).as_posix()
    matches=[]
    for p in (root/'runtime/reports/py2bend_docker').glob('run-*/report.json'):
        try:
            r=json_read(p,4*1024**2)
            if (r.get('module')!=native.law or r.get('arguments')!=[] or r.get('image_id')!=image
                    or r.get('status')!='COMMAND_PASS' or r.get('production_promotion') is not False):continue
            g=r.get('guest',{});state=r.get('container_state',{})
            if (g.get('module')!=native.law or g.get('args')!=[] or g.get('image_id')!=image or g.get('status')!='COMMAND_EXITED'
                    or g.get('exit_code')!=0 or state.get('ExitCode')!=0 or state.get('OOMKilled') is not False):continue
            # Stream console, no loading multi-GB compiler logs into memory.
            prefix='LAW_'+native.name.upper()+' SUMMARY '
            with (p.parent/'console.log').open(encoding='utf-8',errors='replace') as f:
                found=False
                for line in f:
                    if line.startswith(prefix):
                        summary=json.loads(line[len(prefix):]);found |= summary.get('report')==guest and summary.get('status')==native.good and summary.get('blockers')==[]
            if found:matches.append(p)
        except (OSError,ValueError,TypeError,RevisionError):continue
    if len(matches)!=1:refuse('PREPARATION_LEGACY_DOCKER_UNBOUND','Need one successful same-image Docker run linked by exact law summary path.')
    return fingerprint(matches[0])[1]


class LegacyCoverageIncomplete(RevisionError):
    def __init__(self,missing):
        self.missing=missing
        super().__init__('PREPARATION_LEGACY_COVERAGE_INCOMPLETE','Retained report lacks current input fingerprints: '+', '.join(missing),409)


def legacy_artifact(root,native,lawpath,inputs,toolchain):
    root=Path(root);lawpath=report_path(root,lawpath)
    coverage={};binary,evidence=law_artifact(root,native,lawpath,toolchain['image_id'],coverage=coverage)
    docker_hash=legacy_docker_receipt(root,native,lawpath,toolchain['image_id'])
    # Certified image identity binds its context files. Only the adapter
    # introduced after the old direct campaign is exempt: it is not executed
    # in that historical campaign, and full law/native evidence is rechecked.
    # Everything else must have actual retained source pins. In particular
    # do not fill missing fingerprints with today's bytes.
    context={'deploy/py2bend/Dockerfile','deploy/py2bend/requirements-toolchain.txt','deploy/py2bend/smoke.sh'}
    adapter={'tools/python3_to_bend2/distribution_campaign.py'}
    missing=sorted(set(inputs)-set(coverage)-context-adapter)
    if missing:
        raise LegacyCoverageIncomplete(missing)
    for rel in set(coverage)&set(inputs):
        if coverage[rel]!=inputs[rel]['sha256']:refuse('PREPARATION_EVIDENCE_STALE','Source pin differs: '+rel)
    return binary,{**evidence,'provenance':'retained-law-and-docker-source-equivalence'},docker_hash


def launch(root,native,run_id,*,allow_slh_rebuild=False):
    from .native_incremental import complete
    return complete(root,native,run_id,allow_slh_rebuild=allow_slh_rebuild)


@contextlib.contextmanager
def preparation_lock(root):
    """One preparation writer. OS lock is released on process exit/crash."""
    path=Path(root)/'runtime/reports/native-distribution/preparation.lock';path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a+b') as f:
        f.seek(0,os.SEEK_END)
        if f.tell()==0:f.write(b'0');f.flush()
        f.seek(0)
        try:
            if os.name=='nt':
                import msvcrt
                msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:refuse('PREPARATION_BUSY','Another preparation is running.')
        try:yield
        finally:
            f.seek(0)
            if os.name=='nt':msvcrt.locking(f.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(f.fileno(),fcntl.LOCK_UN)


class Preparation:
    def __init__(self,root,*,policy=None):
        self.root=Path(root).resolve();self.reports=self.root/'runtime/reports/native-distribution'
        self.repo=self.root.parent/'mc_binaries'
        self.policy=policy or OfficialBinaries(self.root/'runtime/revision-service')

    def manual(self):
        with self.policy.transaction() as db:self.policy.manual(db)

    def cache(self,native,key):return self.reports/'cache'/native.name/(key+'.json')

    def cached(self,native,snapshot,toolchain,inputs=None):
        key=build_key(native,snapshot,toolchain);path=self.cache(native,key)
        if not path.is_file():return None
        try:
            row=json_read(path,1024*1024)
            if row.get('schema')!=RECEIPT or row.get('name')!=native.name or row.get('build_key')!=key or row.get('input_sha256')!=snapshot['input_sha256'] or row.get('toolchain')!=toolchain or not OID.fullmatch(row.get('source_revision','')):return None
            if git(self.root,'cat-file','-t',row['source_revision'],check=False).stdout.strip()!=b'commit':return None
            if row.get('origin')=='legacy':
                if inputs is None:return None
                binary,evidence,docker_hash=legacy_artifact(self.root,native,row['law_report'],inputs,toolchain)
            else:
                campaign=json_read(self.reports/'campaigns'/row['run_id']/'campaign.json')
                if campaign.get('schema')=='mc.native-distribution.incremental.v1':
                    from .native_incremental import validate_campaign
                    binary,evidence,docker_hash=validate_campaign(self.root,native,row['run_id'],toolchain['image_id'],expected_toolchain=toolchain)
                else:
                    binary,evidence=campaign_artifact(self.root,native,row['run_id'],toolchain['image_id'])
                    docker_hash=docker_receipt(self.root,native,row['run_id'],toolchain['image_id'])
            if docker_hash!=row['docker_report_sha256'] or evidence!=row['evidence']:return None
            return row,binary,evidence
        except (OSError,ValueError,KeyError,TypeError,RevisionError):return None

    def candidates(self,native,snapshot,inputs,toolchain):
        diagnostics=[];adoptable=None
        legacy=sorted((self.root/'runtime/reports'/('law-'+native.name)).glob('run-*/report.json'),key=lambda p:p.stat().st_mtime,reverse=True)
        for path in legacy:
            rel=path.relative_to(self.root).as_posix()
            try:
                binary,evidence,docker_hash=legacy_artifact(self.root,native,path,inputs,toolchain)
                row={'schema':RECEIPT,'name':native.name,'build_key':build_key(native,snapshot,toolchain),
                     'input_sha256':snapshot['input_sha256'],'source_revision':snapshot['source_revision'],
                     'toolchain':toolchain,'origin':'legacy','law_report':rel,'evidence':evidence,'docker_report_sha256':docker_hash}
                # source_revision is the equivalent current committed source,
                # not an assertion that the historical run recorded that HEAD.
                diagnostics.append({'report':rel,'status':'ADOPTABLE','blob_sha256':evidence['blob_sha256']})
                if adoptable is None:adoptable=(row,binary,evidence)
            except (OSError,ValueError,KeyError,TypeError,RevisionError) as exc:
                diagnostics.append({'report':rel,'status':'NOT_ADOPTABLE','code':getattr(exc,'code',type(exc).__name__),'reason':str(exc),**({'missing_fingerprints':exc.missing,'executable_equivalence':'NOT_YET_ASSESSED'} if isinstance(exc,LegacyCoverageIncomplete) else {})})
        return adoptable,diagnostics

    def inventory(self):
        snapshot,targets=source_snapshot(self.root,details=True)
        try:toolchain=certified_toolchain(self.root)
        except Exception as exc:
            return {'status':'TOOLCHAIN_NOT_READY',**snapshot,'detail':str(exc),'artifacts':{n.name:'NEEDS_TOOLCHAIN' for n in REGISTRY}}
        artifacts={}
        for n in REGISTRY:
            inputs=targets[n.name];target=target_snapshot(snapshot,inputs)
            hit=self.cached(n,target,toolchain,inputs)
            candidate,diagnostics=(None,[]) if hit else self.candidates(n,target,inputs,toolchain)
            row=hit or candidate
            artifacts[n.name]={'state':'CURRENT' if hit else 'ADOPTABLE' if candidate else 'NEEDS_BUILD',
                'legacy_candidates':diagnostics,'input_count':len(inputs),'input_sha256':target['input_sha256'],
                'build_key':build_key(n,target,toolchain)}
            if row:artifacts[n.name].update(source_revision=row[0]['source_revision'],blob_sha256=row[2]['blob_sha256'])
        return {'status':'INVENTORIED',**snapshot,'toolchain':toolchain,'artifacts':artifacts,'destination':str(self.repo),
                'planned_campaigns':[n for n,r in artifacts.items() if r['state']=='NEEDS_BUILD']}

    def audit_retained(self):
        # Separate non-compiling diagnostic operation. No cache receipts or
        # prepared pointers are written by this operation.
        from .native_retained_audit import audit
        return audit(self)

    def check_repo(self,*,create=False):
        if self.repo.is_symlink() or self.repo.resolve()!=self.repo:refuse('PREPARATION_REPO_REFUSED','Sibling repository must not be a symlink or junction.')
        if not self.repo.exists():
            if not create:refuse('PREPARATION_REPO_MISSING','Sibling mc_binaries repository does not exist.')
            self.repo.mkdir()
        if not self.repo.is_dir():refuse('PREPARATION_REPO_REFUSED','Sibling path is not a directory.')
        if not (self.repo/'.git').exists():
            if not create or any(self.repo.iterdir()):refuse('PREPARATION_REPO_REFUSED','Refusing to initialize a nonempty or unrecognized sibling directory.')
            git(self.repo,'init','-b','main')
            git(self.repo,'remote','add','origin',REMOTE+'.git')
            # Payloads are release assets, not ordinary Git objects. Keep only
            # metadata tracked in the second phase. No git add/commit here.
            (self.repo/'.gitignore').write_text('/prepared/*/seh-linux-x86_64\n/prepared/*/slh-linux-x86_64\n/.prepare-*\n',encoding='utf-8')
        if Path(os.fsdecode(git(self.repo,'rev-parse','--show-toplevel').strip())).resolve()!=self.repo:
            refuse('PREPARATION_REPO_REFUSED','Sibling is not an independent Git root.')
        for args in (('remote','get-url','--all','origin'),('remote','get-url','--push','--all','origin')):
            urls=git(self.repo,*args).decode().splitlines()
            allowed={REMOTE,REMOTE+'.git','git@github.com:'+REPOSITORY+'.git','ssh://git@github.com/'+REPOSITORY+'.git'}
            if len(urls)!=1 or urls[0] not in allowed:refuse('PREPARATION_ORIGIN_REFUSED','mc_binaries origin differs from the official coded remote.')
        return self.repo

    def verified_stage(self,digest):
        if not isinstance(digest,str) or not DIGEST.fullmatch(digest):refuse('PREPARATION_POINTER_REFUSED','Invalid prepared distribution identity.')
        folder=self.repo/'prepared'/digest
        if folder.resolve()!=folder or not folder.is_dir():refuse('PREPARATION_PATH_REFUSED','Prepared directory missing or redirected.')
        p=folder/'manifest.json';m=json_read(p,65536)
        if p.is_symlink() or sha(raw_manifest(m))!=digest or p.read_bytes()!=raw_manifest(m) or m.get('schema')!=SCHEMA or m.get('repository')!=REPOSITORY or set(m.get('artifacts',{}))!={n.name for n in REGISTRY}:
            refuse('PREPARATION_MANIFEST_REFUSED','Draft manifest integrity or identity invalid.')
        for n in REGISTRY:
            row=m['artifacts'][n.name];binary=folder/(n.name+'-linux-x86_64');evidence=folder/(n.name+'-verification.json')
            if binary.is_symlink() or evidence.is_symlink():refuse('PREPARATION_PATH_REFUSED','Prepared asset is a symlink.')
            verify_blob(binary,row)
            if fingerprint(evidence)!=(row['evidence_size'],row['evidence_sha256']):refuse('PREPARATION_EVIDENCE_MISMATCH','Prepared evidence bytes changed.')
        return m,folder

    def verify(self):
        self.check_repo();pointer=self.repo/'prepared.json'
        if pointer.is_symlink():refuse('PREPARATION_POINTER_REFUSED','Prepared pointer is a symlink.')
        marker=json_read(pointer,65536)
        if set(marker)!={'schema','digest'} or marker['schema']!=SCHEMA:refuse('PREPARATION_POINTER_REFUSED','Invalid prepared pointer schema.')
        m,folder=self.verified_stage(marker['digest'])
        snapshot,targets=source_snapshot(self.root,details=True);toolchain=certified_toolchain(self.root)
        if set(m)!={'schema','repository','channel','admission','source_revision','input_sha256','input_count','toolchain','artifacts'} or m.get('channel')!='safe-mode' or m.get('admission')!='scoped-native-testing-only' or any(m.get(k)!=snapshot[k] for k in ('input_sha256','input_count')) or not OID.fullmatch(m.get('source_revision','')) or git(self.root,'cat-file','-t',m['source_revision'],check=False).stdout.strip()!=b'commit' or m.get('toolchain')!=toolchain:
            refuse('PREPARATION_STALE','Prepared distribution no longer matches current source and toolchain.')
        for native in REGISTRY:
            inputs=targets[native.name];hit=self.cached(native,target_snapshot(snapshot,inputs),toolchain,inputs);row=m['artifacts'][native.name]
            if not hit or row!=asset_record(hit[0],hit[2])[0]:
                refuse('PREPARATION_STALE','Build evidence is no longer current: '+native.name)
        return {'status':'PREPARED_NOT_PUBLISHED','digest':marker['digest'],'directory':str(folder),'manifest':m}

    def prepare(self, *, no_build=False, allow_slh_rebuild=False):
        self.manual()
        with preparation_lock(self.root):
            self.manual();snapshot,targets=source_snapshot(self.root,details=True)
            toolchain=certified_toolchain(self.root,provision=not no_build)
            if source_snapshot(self.root)!=snapshot:refuse('PREPARATION_SOURCE_CHANGED','Source changed during toolchain provisioning.')
            if not IMAGE.fullmatch(toolchain['image_id']):refuse('PREPARATION_TOOLCHAIN_REFUSED','Invalid certified image identity.')
            hits={};actions={};plans={};stage_work={}
            for native in REGISTRY:
                self.manual();inputs=targets[native.name];target=target_snapshot(snapshot,inputs)
                hit=self.cached(native,target,toolchain,inputs)
                if hit:actions[native.name]='REUSED_CURRENT'
                else:
                    hit,diagnostics=self.candidates(native,target,inputs,toolchain)
                    if hit:actions[native.name]='ADOPTED_LEGACY'
                plans[native.name]=hit
            pending=[n.name for n in REGISTRY if plans[n.name] is None]
            print('BIN03A PLAN',json.dumps({'reuse_or_adopt':actions,'campaigns_required':pending}),flush=True)
            if no_build and pending:
                refuse('PREPARATION_BUILD_REQUIRED','No-build preparation refused; run audit-retained for executable-equivalence and retained stage diagnostics. Required: '+', '.join(pending))
            self.check_repo(create=True)
            for native in REGISTRY:
                self.manual();inputs=targets[native.name];target=target_snapshot(snapshot,inputs);hit=plans[native.name]
                if hit and actions[native.name]=='ADOPTED_LEGACY':
                    if source_snapshot(self.root)!=snapshot:refuse('PREPARATION_SOURCE_CHANGED','Source changed during adoption.')
                    atomic_write(self.cache(native,hit[0]['build_key']),raw_manifest(hit[0]))
                if not hit:
                    run_id=uuid.uuid4().hex
                    if allow_slh_rebuild:launch(self.root,native,run_id,allow_slh_rebuild=True)
                    else:launch(self.root,native,run_id)
                    campaign=json_read(self.reports/'campaigns'/run_id/'campaign.json')
                    if campaign.get('schema')=='mc.native-distribution.incremental.v1':
                        from .native_incremental import validate_campaign
                        binary,evidence,docker_hash=validate_campaign(self.root,native,run_id,toolchain['image_id'],expected_toolchain=toolchain)
                    else:
                        binary,evidence=campaign_artifact(self.root,native,run_id,toolchain['image_id'])
                        docker_hash=docker_receipt(self.root,native,run_id,toolchain['image_id'])
                    if source_snapshot(self.root)!=snapshot or certified_toolchain(self.root)!=toolchain:
                        refuse('PREPARATION_SOURCE_CHANGED','Source or toolchain changed during build; no staging.')
                    key=build_key(native,target,toolchain);row={'schema':RECEIPT,'name':native.name,'build_key':key,
                        'input_sha256':target['input_sha256'],'source_revision':snapshot['source_revision'],
                        'toolchain':toolchain,'run_id':run_id,'evidence':evidence,'docker_report_sha256':docker_hash}
                    atomic_write(self.cache(native,key),raw_manifest(row));hit=(row,binary,evidence)
                    actions[native.name]='RETAINED_ELF_ADMITTED' if evidence.get('native_stage')=='slh_retain' else 'BUILT'
                    if campaign.get('schema')=='mc.native-distribution.incremental.v1':stage_work[native.name]=campaign['actions']
                hits[native.name]=hit;print('BIN03A',native.name,actions[native.name],flush=True)
            draft={'schema':SCHEMA,'repository':REPOSITORY,'channel':'safe-mode','admission':'scoped-native-testing-only',
                   **snapshot,'toolchain':toolchain,'artifacts':{}}
            payloads={}
            for native in REGISTRY:
                row,binary,evidence=hits[native.name];rec,e=asset_record(row,evidence)
                draft['artifacts'][native.name]=rec
                payloads[native.name+'-linux-x86_64']=(binary,rec['size'],rec['blob_sha256'])
                payloads[native.name+'-verification.json']=(e,rec['evidence_size'],rec['evidence_sha256'])
            # Preserve identical prepared revision across unrelated HEAD changes.
            # The immutable manifest keeps its original equivalent source commit.
            pointer=self.repo/'prepared.json'
            try:
                if pointer.is_symlink():refuse('PREPARATION_POINTER_REFUSED','Prepared pointer is a symlink.')
                old_marker=json_read(pointer,65536)
                old_digest=old_marker['digest']
                if not DIGEST.fullmatch(old_digest):raise ValueError('invalid digest')
                old_path=self.repo/'prepared'/old_digest/'manifest.json'
                if old_path.resolve()!=old_path:raise ValueError('redirected manifest')
                old=json_read(old_path,65536)
                old_head=old.get('source_revision','')
                if sha(raw_manifest(old))==old_digest and OID.fullmatch(old_head) and git(self.root,'cat-file','-t',old_head,check=False).stdout.strip()==b'commit' and {**draft,'source_revision':old_head}==old:
                    draft=old
            except (FileNotFoundError,ValueError,KeyError,TypeError):pass
            raw=raw_manifest(draft);digest=sha(raw)
            dest=self.repo/'prepared'/digest
            if dest.parent.is_symlink() or dest.parent.resolve()!=dest.parent:refuse('PREPARATION_PATH_REFUSED','Prepared root is redirected.')
            dest.parent.mkdir(exist_ok=True)
            if dest.is_symlink() or dest.resolve()!=dest:refuse('PREPARATION_PATH_REFUSED','Prepared directory redirected.')
            ignore=dest.parent/'.gitignore'
            if ignore.is_symlink():refuse('PREPARATION_PATH_REFUSED','Prepared ignore file is redirected.')
            if not ignore.exists():atomic_write(ignore,b'/*/seh-linux-x86_64\n/*/slh-linux-x86_64\n')
            for native in REGISTRY:
                rel=(dest/(native.name+'-linux-x86_64')).relative_to(self.repo).as_posix()
                if git(self.repo,'ls-files','--',rel).strip() or git(self.repo,'check-ignore','--no-index','--',rel,check=False).returncode!=0:
                    refuse('PREPARATION_GIT_PAYLOAD_POLICY','Executable is tracked or not ignored: '+rel)
            copied=[];restored=[]
            def write_asset(folder,name,value,size,digest):
                path=folder/name
                if path.is_symlink():refuse('PREPARATION_PATH_REFUSED','Prepared asset is redirected.')
                if path.is_file() and fingerprint(path)==(size,digest):return
                # Repair a missing/corrupt managed payload only from the independently
                # validated build cache, without modifying any good bytes.
                existed=path.exists()
                from .binaries import temporary
                with temporary(folder) as tmp:
                    if isinstance(value,bytes):tmp.write_bytes(value)
                    else:shutil.copyfile(value,tmp)
                    if fingerprint(tmp)!=(size,digest):refuse('PREPARATION_EVIDENCE_MISMATCH','Copy bytes changed: '+name)
                    os.replace(tmp,path)
                if name.endswith('-linux-x86_64'):copied.append(name)
                if existed:restored.append(name)
            if not dest.exists():
                with tempfile.TemporaryDirectory(dir=self.repo,prefix='.prepare-') as temp:
                    folder=Path(temp)/'payload';folder.mkdir()
                    for name,(value,size,h) in payloads.items():write_asset(folder,name,value,size,h)
                    atomic_write(folder/'manifest.json',raw);folder.rename(dest)
            else:
                # Refuse damaged manifest rather than guessing which revision this is.
                manifest_path=dest/'manifest.json'
                if manifest_path.is_symlink() or manifest_path.read_bytes()!=raw:refuse('PREPARATION_MANIFEST_REFUSED','Existing manifest differs from its identity.')
                for name,(value,size,h) in payloads.items():write_asset(dest,name,value,size,h)
            self.verified_stage(digest)
            if source_snapshot(self.root)!=snapshot or certified_toolchain(self.root)!=toolchain:
                refuse('PREPARATION_SOURCE_CHANGED','Source or toolchain changed during staging.')
            with self.policy.transaction() as db:
                self.policy.manual(db);self.check_repo();pointer=self.repo/'prepared.json';marker=raw_manifest({'schema':SCHEMA,'digest':digest})
                if pointer.is_symlink():refuse('PREPARATION_POINTER_REFUSED','Prepared pointer is a symlink.')
                if not pointer.is_file() or pointer.read_bytes()!=marker:atomic_write(pointer,marker)
            result={'status':'PREPARED_NOT_PUBLISHED','digest':digest,'directory':str(dest),'actions':actions,'manifest':draft,'work':{'campaigns_executed':sum(v in ('BUILT','RETAINED_ELF_ADMITTED') for v in actions.values()),'stage_actions':stage_work,'native_build_stages_executed':sum(a.get(k)=='EXECUTED' for a in stage_work.values() for k in ('seh_native','slh_build')),'slh_full_elf_build_executed':stage_work.get('slh',{}).get('slh_build')=='EXECUTED','proof_stages_executed':sum(action=='EXECUTED' for a in stage_work.values() for stage,action in a.items() if stage in ('seh_new_laws','seh_current','adversarial','slh_new_laws','slh_source_laws')),'binaries_copied':len(copied),'copied':copied,'restored':restored}}
            atomic_write(self.reports/'latest.json',raw_manifest(result));return result


def preparation_observation(root):
    """Bounded local observation only; not a live freshness or service claim."""
    command='python -m tools.native_distribution prepare'
    verify_command='python -m tools.native_distribution verify'
    result={'status':'NOT_PREPARED','command':command,'verify_command':verify_command,'publication':'BIN03B_PENDING'}
    if root is None:return result
    root=Path(root).resolve();result['destination']=str(root.parent/'mc_binaries')
    path=root/'runtime/reports/native-distribution/latest.json'
    try:
        prior=json_read(path,65536)
        if prior.get('status')=='PREPARED_NOT_PUBLISHED' and DIGEST.fullmatch(prior.get('digest','')):
            result.update(status='LAST_PREPARATION_RECORDED_REVERIFY_BEFORE_PUBLISH',digest=prior['digest'],actions=prior.get('actions',{}))
    except (OSError,ValueError,TypeError,RevisionError):pass
    return result
