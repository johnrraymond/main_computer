"""Single proof translation, kernel-verdict, native execution and audit gate."""
from __future__ import annotations

import argparse
from dataclasses import asdict
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import uuid

from . import native_execution as native
from .proof_system import ProofError, parse, emit, python_evidence, native_runner

VERSION = 'bend 2.0.40'
EXAMPLE = Path(__file__).with_name('proof_examples') / 'relay_invariants.py'
SCHEMA = 'py3-bend2.proof.v1'
# Nothing in this list is automatically proved by the example theorems.
SEH_OBLIGATIONS = ('whole_module_translation', 'authentication', 'admission',
    'lab_isolation', 'routing', 'fifo', 'aggregate_byte_accounting',
    'resource_reclamation', 'replay_resistance', 'native_effect_contracts',
    'concurrency_composition', 'deployment_binary_correspondence')


def digest(x):
    return hashlib.sha256(x.encode('utf-8') if isinstance(x,str) else x).hexdigest()


def canonical(x):
    return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=True)


def put(path, text):
    path.write_bytes(text.encode('utf-8'))


# WSL may send this launcher diagnostic to either output stream. Only this
# exact message is excluded from interpretation; raw diagnostics stay in reports.
_WSL_SESSION_WARNING = re.compile(
    r"wsl: Failed to start the systemd user session for '[^'\r\n]+'\. See journalctl for more details\."
)


def without_launcher_warning(text, *, wsl=False):
    if not wsl:
        return text
    return ''.join(line for line in text.splitlines(keepends=True)
                   if not _WSL_SESSION_WARNING.fullmatch(line.strip()))


def version_ready(pre, *, wsl=False):
    return pre.ready and without_launcher_warning(pre.detail,wsl=wsl).strip()==VERSION


def verdict(result, *, wsl=False):
    # Check-only success, unsafe exceptions, and arbitrary substrings never pass.
    stdout=without_launcher_warning(result.stdout,wsl=wsl)
    stderr=without_launcher_warning(result.stderr,wsl=wsl)
    if result.returncode == 0 and stdout.strip() == 'ALL PROOFS CHECK' and not stderr.strip():
        return 'KERNEL_VERIFIED'
    output = stdout+'\n'+stderr
    if result.returncode != 0 and 'BendTT infrastructure:' in output:
        return 'KERNEL_INFRASTRUCTURE_FAILURE'
    if result.returncode != 0 and 'SOME PROOFS FAIL' in output and re.search(r'expected|observed|TODO|open law|unfilled law|missing proof|unproven',output,re.I) and not re.search(r'kernel mismatch|out of fuel|not found|cannot find|lean.*(?:install|missing)|@unsafe|foreign effects',output,re.I):
        return 'PROOF_REJECTED'
    return 'CHECK_FAILED_OR_UNAVAILABLE'


def _run_verdict(path, bend, wsl, timeout):
    if wsl:
        return native._wsl('unset BENDTT\n'+native._RUN,bend,'--verdict',source=path.read_bytes(),timeout=timeout)
    env=dict(os.environ); env.pop('BENDTT',None)
    return subprocess.run([bend,str(path.resolve()),'--verdict'],capture_output=True,text=True,timeout=timeout,check=False,env=env)


_NATIVE = 'set -eu\n' + native._RESOLVE + r'''
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/probe.bend"
cd "$work"
"$compiler" "$work/probe.bend" -o "$work/probe" >&2
test -x "$work/probe"
printf 'PROOF_EXECUTABLE_SHA256=%s\n' "$(sha256sum "$work/probe" | cut -d ' ' -f 1)" >&2
"$work/probe"
'''


def _run_native(path, bend, wsl, timeout):
    if wsl:
        result = native._wsl(_NATIVE,bend,source=path.read_bytes(),timeout=timeout)
        found = re.findall(r'(?m)^PROOF_EXECUTABLE_SHA256=([0-9a-f]{64})\s*$',result.stderr)
        return result,found[0] if len(found)==1 else None
    with tempfile.TemporaryDirectory(prefix='bend-proof-') as tmp:
        p = Path(tmp)/'probe.bend'
        p.write_bytes(path.read_bytes())
        executable = Path(tmp)/'probe'
        build = subprocess.run([bend,str(p),'-o',str(executable)],capture_output=True,text=True,timeout=timeout,check=False)
        if build.returncode or not executable.is_file():
            return build,None
        h = digest(executable.read_bytes())
        result = subprocess.run([str(executable)],capture_output=True,text=True,timeout=timeout,check=False)
        return result,h


def outcome(result):
    return {'exit':result.returncode,'stdout':result.stdout[-16000:],'stderr':result.stderr[-16000:]}


def bundle_content(source):
    from .proof_records import prepare, finite_truth_book
    from .proof_operations import is_marker, Lowerer
    from .proof_linked import is_linked, LinkedLowerer
    linked = is_linked(source)
    operations = LinkedLowerer(source) if linked else Lowerer(source) if is_marker(source) else None
    if operations is not None:
        lowered, products = operations.lower(), None
    else:
        lowered, products = prepare(source)
    book = parse(lowered)
    samples,laws = python_evidence(lowered,book)
    body = emit(book)
    files = {'source.py':source,'semantic_ir.json':canonical(asdict(book))+'\n'}
    if products is not None:
        metadata=products.check_original(lowered,book,samples,laws)
        oracle,finite=finite_truth_book(book,samples)
        body+=oracle
        files.update({'projected.py':lowered,'product_mapping.json':canonical(metadata)+'\n',
                      'finite_correspondence.json':canonical(finite)+'\n'})
    if operations is not None:
        metadata=operations.check_original(book,samples,laws)
        oracle,finite=finite_truth_book(book,samples)
        body+=oracle
        files.update({'projected.py':lowered,'operational_mapping.json':canonical(metadata)+'\n',
                      'finite_correspondence.json':canonical(finite)+'\n'})
        if linked:
            files['linked_modules.json']=canonical(operations.linker.modules)+'\n'
    files.update({'PROOF.bend':body,'execution.bend':native_runner(body,samples)})
    return book,samples,laws,files


def make_bundle(source, folder):
    book,samples,laws,files=bundle_content(source)
    folder.mkdir(parents=True,exist_ok=False)
    for name,data in files.items():
        put(folder/name,data)
    return book,samples,laws,{name:digest(data) for name,data in files.items()}


def verify_bundle(folder, manifest):
    """Reconstruct all files, including product projections, from exact source."""
    source = (folder/'source.py').read_bytes().decode('utf-8')
    book,samples,laws,expected=bundle_content(source)
    if set(manifest) != set(expected):
        raise ProofError('manifest inventory mismatch')
    for name,content in expected.items():
        if (folder/name).read_bytes() != content.encode('utf-8') or manifest[name] != digest(content):
            raise ProofError('bundle mismatch: '+name)
    return book,samples,laws


def run_case(name, source, folder, *, bend, wsl, timeout, ready, expected='valid', retain_native=False):
    entry = {'name':name,'expectation':expected,'status':'BLOCKED','kernel':'NOT_RUN',
             'native_execution':'NOT_RUN','translation_semantic_proof':'NOT_ESTABLISHED'}
    try:
        book,samples,laws,manifest = make_bundle(source,folder)
        entry.update(files=manifest,python_samples=len(samples),laws=laws)
        if 'operational_mapping.json' in manifest:
            entry['operational_semantics']=json.loads((folder/'operational_mapping.json').read_text(encoding='utf-8'))
        if 'finite_correspondence.json' in manifest:
            finite=json.loads((folder/'finite_correspondence.json').read_text(encoding='utf-8'))
            entry['finite_correspondence']={'laws':len(finite),'vectors':sum(x['vectors'] for x in finite),'status':'NOT_RUN','scope':'PROJECTED_FUNCTIONS_WITH_ALL_BOOL_INPUTS'}
        verify_bundle(folder,manifest)
    except (ProofError,SyntaxError) as exc:
        entry.update(status='VERIFIED_REJECTION' if expected=='unsupported' else 'SOURCE_REJECTED',detail=str(exc))
        return entry
    except (RecursionError,TypeError,ValueError,OSError) as exc:
        entry.update(status='SOURCE_PROCESSING_FAILED',detail=str(exc)); return entry
    if expected=='unsupported':
        entry['status']='UNEXPECTED_ACCEPTANCE'; return entry
    if not ready:
        entry['status']='NATIVE_TOOLCHAIN_UNAVAILABLE'; return entry
    # False propositions are submitted to the real checker even when Python finds a counterexample.
    try:
        check = _run_verdict(folder/'PROOF.bend',bend,wsl,timeout)
        entry['kernel']=verdict(check,wsl=wsl)
        entry['checker']=outcome(check)
        verify_bundle(folder,manifest)
        if entry['kernel']=='KERNEL_INFRASTRUCTURE_FAILURE':
            diagnostics=check.stdout+'\n'+check.stderr
            entry['status']=('KERNEL_TOOLCHAIN_UNAVAILABLE' if 'the kernel did not build' in diagnostics else 'KERNEL_INFRASTRUCTURE_FAILURE'); return entry
        if expected=='false':
            entry['status']='VERIFIED_REJECTION' if entry['kernel']=='PROOF_REJECTED' and any(l['counterexamples'] for l in laws) else 'NEGATIVE_CONTROL_FAILED'
            return entry
        if entry['kernel']!='KERNEL_VERIFIED':
            entry['status']='PROOF_NOT_VERIFIED'; return entry
        if any(l['counterexamples'] or not l['nonvacuity_observed'] for l in laws):
            entry['status']='PYTHON_CONTRACT_FAILED_OR_VACUOUS'; return entry
        if retain_native:
            from .proof_artifact import run_retained
            result,binary_hash = run_retained(folder/'execution.bend',bend,wsl,timeout)
        else:
            result,binary_hash = _run_native(folder/'execution.bend',bend,wsl,timeout)
        entry['native_result']=outcome(result)
        entry['native_executable_sha256']=binary_hash
        entry['native_executable_retained']=False
        expected_output='\n'.join(str(v) for _,_,v,_ in samples)+'\n'
        entry['expected_output_sha256']=digest(expected_output)
        actual_output=without_launcher_warning(result.stdout,wsl=wsl).replace('\r\n','\n')
        entry['actual_output_sha256']=digest(actual_output)
        verify_bundle(folder,manifest)
        if result.returncode==0 and binary_hash and actual_output==expected_output:
            entry['native_execution']='VERIFIED'; entry['status']='VERIFIED_SUBSET'
            if 'finite_correspondence' in entry:
                entry['finite_correspondence']['status']='KERNEL_VERIFIED' if entry['finite_correspondence']['laws'] else 'NO_FINITE_FUNCTIONS'
            if retain_native:
                from .proof_artifact import bind
                entry['artifact']=bind(folder,entry,VERSION)
                entry['native_executable_retained']=True
        else:
            entry['native_execution']='FAILED'; entry['status']='NATIVE_DIFFERENTIAL_FAILED'
    except (OSError,subprocess.SubprocessError,ProofError) as exc:
        entry.update(status='TOOL_OR_INTEGRITY_FAILURE',detail=str(exc))
    return entry


def controls(source):
    # New valid source, intentionally wrong theorem, intentionally wrong implementation,
    # and prohibited source constructs. The latter never reach Python execution.
    return [('positive',source,'valid'),
            ('false_law',source.replace('prove(not admit(authenticated, slot_available))','prove(admit(authenticated, slot_available))',1),'false'),
            ('mutated_implementation',source.replace('return authenticated and slot_available','return authenticated or slot_available',1),'false'),
            ('false_nat_law',source.replace('return n + 0','return n + 1',1),'false'),
            ('unbounded_recursion',source.replace('copy_count(n - 1)','copy_count(n)',1),'unsupported'),
            ('foreign_code',source+'\nimport os\n','unsupported'),
            ('signed_int',source.replace('n: Nat','n: int',1),'unsupported')]


def coverage_result(work, provenance, cases, ready):
    from .proof_system import parse
    valid={n:parse(source) for n,source,e in work if e=='valid'}
    mutations={n:parse(source) for n,source,e in work if e=='false'}
    accepted=[]; killed=[]; unresolved=[]
    for n,book in valid.items():
        case=cases.get(n,{})
        if (ready and case.get('status')=='VERIFIED_SUBSET' and case.get('kernel')=='KERNEL_VERIFIED'
                and case.get('native_execution')=='VERIFIED'
                and [l['name'] for l in case.get('laws',[])]==[l.name for l in book.laws]
                and all(not l['counterexamples'] and l['nonvacuity_observed'] for l in case['laws'])):
            accepted.extend(l.name for l in book.laws)
        else:
            unresolved.append(n)
    for n,book in mutations.items():
        case=cases.get(n,{})
        if (ready and case.get('status')=='VERIFIED_REJECTION' and case.get('kernel')=='PROOF_REJECTED'
                and [l['name'] for l in case.get('laws',[])]==[l.name for l in book.laws]
                and any(l['counterexamples'] for l in case['laws'])):
            killed.append(n)
        else:
            unresolved.append(n)
    expected_names=set(valid)|set(mutations)
    planned=provenance['coverage_laws']
    complete=(ready and set(cases)==expected_names and not unresolved and len(accepted)==planned
              and len(set(accepted))==planned and len(killed)==provenance['mutation_controls'])
    census=provenance['source_census']
    return {'gate':'VERIFIED_SOURCE_SUBSET' if complete else 'NOT_VERIFIED',
            'planned_laws':planned,'verified_laws':len(accepted),
            'planned_mutations':provenance['mutation_controls'],'kernel_killed_mutations':len(killed),
            'kernel_killed_cases':killed,'unresolved_cases':unresolved,
            'decision_families':provenance['decision_families'],
            'numeric_comparison_families':provenance['numeric_comparison_families'],
            'finite_cases':provenance['finite_cases'],'numeric_boundary_laws':provenance['numeric_boundary_laws'],
            'conditional_sites':sum(r['conditional_sites'] for r in census),
            'linked_conditional_sites':sum(r['covered_conditional_sites'] for r in census),
            'arbitrary_bug_detection':'NOT_ESTABLISHED','full_service_proof':'NOT_ESTABLISHED',
            'integrity_rejections_count_as_mutation_kills':False}


def main(argv=None):
    p=argparse.ArgumentParser(description='Translate executable Python and its laws, then demand a real BendTT kernel verdict.')
    p.add_argument('mode',nargs='?',choices=('smoke','check','verify','seh-guards','stateful','seh-stateful','seh','seh-coverage','seh-systematic','complete','operations','foundations','linked','transitions','services'),default='smoke')
    p.add_argument('--source',type=Path)
    p.add_argument('--transition-spec',type=Path,help='Declarative Boolean transition specification (JSON)')
    p.add_argument('--entry',type=Path,help='Entry source for static linked proof')
    p.add_argument('--root',type=Path,default=Path.cwd(),help='Repository or source root')
    p.add_argument('--require-services',action='store_true',help='Fail foundations unless production services are verified')
    p.add_argument('--bundle',type=Path,help='Existing case directory for verify; regenerates and rechecks the saved program')
    p.add_argument('--wsl',action='store_true')
    p.add_argument('--bend',default='bend')
    p.add_argument('--timeout',type=int,default=180)
    opt=p.parse_args(argv)
    if opt.timeout<=0 or (opt.mode in ('check','transitions') and opt.source is None) or (opt.mode=='verify' and opt.bundle is None) or (opt.mode not in ('check','transitions') and opt.source is not None) or (opt.mode=='transitions')!=(opt.transition_spec is not None):
        p.error('check requires --source; transitions requires --source and --transition-spec; verify requires --bundle; timeout must be positive')
    if (opt.mode=='linked')!=(opt.entry is not None) or opt.require_services and opt.mode!='foundations':
        p.error('linked requires --entry; --require-services applies only to foundations')
    # The app-owned file contains only laws. Checking it directly must invoke
    # the source linker, rather than accidentally checking detached declarations.
    if opt.mode=='check':
        from .proof_seh_highlevel import SPEC
        from .proof_seh_coverage import SPEC as COVERAGE_SPEC
        from .proof_seh_systematic import SPEC as SYSTEMATIC_SPEC
        if opt.source.resolve()==SPEC.resolve():
            opt.mode='seh'; opt.source=None
        elif opt.source.resolve()==COVERAGE_SPEC.resolve():
            opt.mode='seh-coverage'; opt.source=None
        elif opt.source.resolve()==SYSTEMATIC_SPEC.resolve():
            opt.mode='seh-systematic'; opt.source=None
    report_dir=Path('runtime/reports/python3_to_bend2_proof')/uuid.uuid4().hex[:16]
    report_dir.mkdir(parents=True,exist_ok=False)
    pre=native.preflight(opt.bend,wsl=opt.wsl)
    ready=version_ready(pre,wsl=opt.wsl)
    report={'schema':SCHEMA,'toolchain':pre.detail,'pinned_version':VERSION,'compiler_version_verified':ready,
            'proof_backend':'BendTT --verdict','proof_scope':'PURE_TYPED_BOOL_NAT_SUBSET',
            'translator_correctness':'NOT_PROVED','compiler_runtime_correctness':'TRUSTED_NOT_PROVED',
            'seh_proof_obligations':{k:'UNVERIFIED' for k in SEH_OBLIGATIONS},
            'seh_source_modified':False,'production_promotion':False,'cases':[]}
    try:
        if opt.mode=='smoke':
            work=controls(EXAMPLE.read_bytes().decode('utf-8'))
        elif opt.mode=='foundations':
            from .proof_foundations import inventory
            from .proof_services import service_readiness
            work, provenance=inventory()
            report['foundations_provenance']=provenance
            report['proof_scope']=provenance['scope']
            report['service_readiness']=service_readiness(opt.root)
        elif opt.mode=='linked':
            from .proof_linked import snapshot
            source=snapshot(opt.root,opt.entry)
            report['linked_source']={'root':str(opt.root.resolve()),'entry':str(opt.entry)}
            report['proof_scope']='STATIC_DECLARATIVE_MODULES_LOCAL_OBJECT_HEAP_AND_CANONICAL_INDUCTIVE_FOLD'
            work=[('linked_source',source,'valid')]
        elif opt.mode=='transitions':
            from .proof_transitions import load_spec, generate
            source,meta=generate(opt.source.read_bytes().decode('utf-8'),load_spec(opt.transition_spec))
            report['transition_source']={'source':str(opt.source.resolve()),'spec':str(opt.transition_spec.resolve()),'model':meta}
            report['proof_scope']=meta['scope']
            work=[('transition_source',source,'valid')]
        elif opt.mode=='services':
            from .proof_services import service_readiness
            report['service_readiness']=service_readiness(opt.root)
            report['proof_scope']='PRODUCTION_SERVICE_READINESS_AUDIT_ONLY'
            work=[]
        elif opt.mode=='operations':
            from .proof_operations import inventory
            work=inventory()
            report['proof_scope']='FINITE_LOCAL_HEAP_AND_EXPLICIT_CONTROL_ONLY'
        elif opt.mode in ('stateful','seh-stateful','seh','seh-coverage','seh-systematic','complete'):
            from .proof_stateful import inventory
            work, provenance=inventory(opt.mode)
            report['stateful_provenance']=provenance
            report['proof_scope']=('SOURCE_LINKED_BOOLEAN_POLICY_ONLY' if opt.mode=='seh' else
                                   'SOURCE_LINKED_FINITE_DECISION_OBSERVATIONS_ONLY' if opt.mode=='seh-coverage' else
                                   'SOURCE_LINKED_OBSERVATIONS_AND_FINITE_ARITHMETIC_RELATIONS' if opt.mode=='seh-systematic' else
                                   'PURE_PRODUCT_STATE_TRANSITIONS_AND_SCALAR_LAWS')
        elif opt.mode=='seh-guards':
            from .proof_seh import extract
            source,provenance=extract()
            report['source_provenance']=provenance
            work=[('seh_admission_predicate',source,'valid')]
        elif opt.mode=='check':
            work=[('source',opt.source.read_bytes().decode('utf-8'),'valid')]
        else:
            old=json.loads((opt.bundle.parent/'report.json').read_text(encoding='utf-8'))
            matches=[x for x in old['cases'] if x['name']==opt.bundle.name and 'files' in x]
            if len(matches)!=1 or old.get('schema')!=SCHEMA:
                raise ProofError('case manifest not found')
            verify_bundle(opt.bundle,matches[0]['files'])
            if matches[0].get('native_executable_retained'):
                from .proof_artifact import verify as verify_artifact
                verify_artifact(opt.bundle,matches[0]['artifact'],matches[0])
            if 'transition_source' in old:
                from .proof_transitions import load_spec, generate
                live=old['transition_source']
                source,meta=generate(Path(live['source']).read_bytes().decode('utf-8'),load_spec(live['spec']))
                if source.encode('utf-8')!=(opt.bundle/'source.py').read_bytes() or meta!=live['model']:
                    raise ProofError('live transition source or specification changed')
                report['transition_source']=live
            if 'linked_source' in old:
                from .proof_linked import snapshot
                live=old['linked_source']
                if snapshot(live['root'],live['entry']).encode('utf-8')!=(opt.bundle/'source.py').read_bytes():
                    raise ProofError('live linked source closure changed')
                report['linked_source']=live
            if 'foundations_provenance' in old:
                from .proof_foundations import inventory
                current,provenance=inventory()
                if provenance!=old['foundations_provenance'] or not any(n==opt.bundle.name and text.encode('utf-8')==(opt.bundle/'source.py').read_bytes() for n,text,_ in current):
                    raise ProofError('foundation fixture or transition specification changed')
                report['foundations_provenance']=provenance
            if 'stateful_provenance' in old:
                from .proof_stateful import inventory
                mode=old['stateful_provenance']['mode']
                original,provenance=inventory(mode)
                if provenance!=old['stateful_provenance'] or not any(n==opt.bundle.name and text.encode('utf-8')==(opt.bundle/'source.py').read_bytes() for n,text,_ in original):
                    raise ProofError('stateful source or runtime linkage changed')
                report['stateful_provenance']=provenance
                report['proof_scope']='PURE_PRODUCT_STATE_TRANSITIONS_AND_SCALAR_LAWS'
            if 'source_provenance' in old:
                from .proof_seh import extract
                regenerated, provenance=extract()
                if provenance!=old['source_provenance'] or regenerated.encode('utf-8')!=(opt.bundle/'source.py').read_bytes():
                    raise ProofError('source-linked obligation changed')
                report['source_provenance']=provenance
            report['replay_retains_native']=bool(matches[0].get('native_executable_retained'))
            work=[(opt.bundle.name if 'stateful_provenance' in old or 'foundations_provenance' in old else 'recheck',(opt.bundle/'source.py').read_bytes().decode('utf-8'),matches[0]['expectation'])]
        from .proof_operations import is_marker
        from .proof_linked import is_linked
        if opt.mode in ('check','verify') and any(is_linked(source) for _,source,_ in work):
            report['proof_scope']='STATIC_DECLARATIVE_MODULES_LOCAL_OBJECT_HEAP_AND_CANONICAL_INDUCTIVE_FOLD'
        elif opt.mode in ('check','verify') and any(is_marker(source) for _,source,_ in work):
            report['proof_scope']='FINITE_LOCAL_HEAP_AND_EXPLICIT_CONTROL_ONLY'
        for index,(name,source,expected) in enumerate(work,1):
            if opt.mode=='operations': print(f'PY_BEND_OPERATIONS_PROGRESS {index}/{len(work)}',flush=True)
            if opt.mode=='foundations': print(f'PY_BEND_FOUNDATIONS_PROGRESS {index}/{len(work)}',flush=True)
            print('PY_BEND_PROOF',name,'BEGIN',flush=True)
            case=run_case(name,source,report_dir/name,bend=opt.bend,wsl=opt.wsl,timeout=opt.timeout,ready=ready,expected=expected,**({'retain_native':True} if opt.mode in ('foundations','linked','transitions') or report.get('replay_retains_native') else {}))
            report['cases'].append(case)
            print('PY_BEND_PROOF',name,case['status'],case['kernel'],case['native_execution'],flush=True)
        ok=bool(report['cases']) and ready and all(x['status']==('VERIFIED_SUBSET' if x['expectation']=='valid' else 'VERIFIED_REJECTION') for x in report['cases'])
        if opt.mode in ('seh','seh-coverage','seh-systematic','complete'):
            # Re-extract after verification; a change to the reviewed source,
            # generated native candidate, or proof file invalidates this run.
            from .proof_seh_highlevel import link
            _,current=link()
            if current!=report['stateful_provenance']['high_level']:
                raise ProofError('SEH proof linkage changed during verification')
            report['seh_high_level_source_integrity']='PASS'
            high=[c for c in report['cases'] if c['name'].startswith('seh_high_level')]
            good=[c for c in high if c['expectation']=='valid' and c['status']=='VERIFIED_SUBSET']
            negative=[c for c in high if c['expectation']=='false' and c['status']=='VERIFIED_REJECTION']
            report['seh_high_level_verified_laws']=sum(len(c.get('laws',[])) for c in good)
            report['seh_high_level_negative_controls_verified']=len(negative)
            expected_inventory=report['stateful_provenance']['high_level']['law_inventory']
            high_ok=(ready and len(high)==4 and len(good)==1 and len(negative)==3
                     and [l['name'] for l in good[0]['laws']]==expected_inventory)
            report['seh_high_level_proof_gate']='VERIFIED_SOURCE_GUARDS' if high_ok else 'NOT_VERIFIED'
            ok=ok and high_ok
        if opt.mode in ('seh-coverage','seh-systematic','complete'):
            from .proof_seh_coverage import inventory as coverage_inventory
            current_work,current=coverage_inventory()
            if current!=report['stateful_provenance']['coverage']:
                raise ProofError('SEH coverage source or specification changed during verification')
            report['seh_coverage_source_integrity']='PASS'
            cases={c['name']:c for c in report['cases'] if c['name'].startswith('seh_cov_')}
            report['seh_coverage']=coverage_result(current_work,current,cases,ready)
            ok=ok and report['seh_coverage']['gate']=='VERIFIED_SOURCE_SUBSET'
        if opt.mode in ('seh-systematic','complete'):
            from .proof_seh_systematic import inventory as systematic_inventory, systematic_result
            current_work,current=systematic_inventory()
            if current!=report['stateful_provenance']['systematic']:
                raise ProofError('systematic source or specification changed during verification')
            cases={c['name']:c for c in report['cases'] if c['name'].startswith('seh_sys_')}
            report['seh_systematic']=systematic_result(current_work,current,cases,ready)
            ok=ok and report['seh_systematic']['gate']=='VERIFIED_PROJECTED_SUBSET'
        if opt.mode=='transitions':
            from .proof_transitions import load_spec, generate
            source,meta=generate(opt.source.read_bytes().decode('utf-8'),load_spec(opt.transition_spec))
            if source!=work[0][1] or meta!=report['transition_source']['model']:
                raise ProofError('live transition source or specification changed during verification')
            report['transition_gate']='VERIFIED_EXPLICIT_MODEL' if ok else 'NOT_VERIFIED'
        if opt.mode=='linked':
            from .proof_linked import snapshot
            if snapshot(opt.root,opt.entry)!=work[0][1]:
                raise ProofError('live linked source closure changed during verification')
        if opt.mode=='foundations':
            from .proof_foundations import inventory, mathematical_rejection
            current,provenance=inventory()
            if current!=work or provenance!=report['foundations_provenance']:
                raise ProofError('foundation source or specification changed during verification')
            from .proof_services import service_readiness
            if service_readiness(opt.root)!=report['service_readiness']:
                raise ProofError('production readiness source changed during verification')
            report['foundations_gate']='VERIFIED_COMPILER_FOUNDATION_SUBSET' if ok else 'NOT_VERIFIED'
            report['foundations_laws']=sum(len(c.get('laws',[])) for c in report['cases'] if c['status']=='VERIFIED_SUBSET')
            report['foundations_correspondence']=sum(c.get('finite_correspondence',{}).get('laws',0) for c in report['cases'] if c['status']=='VERIFIED_SUBSET')
            report['foundations_mutations']=sum(mathematical_rejection(c) for c in report['cases'])
            report['foundations_unresolved_mutations']=[c['name'] for c in report['cases'] if c['expectation']=='false' and not mathematical_rejection(c)]
            report['foundations_refusals']=sum(c['expectation']=='unsupported' and c['status']=='VERIFIED_REJECTION' for c in report['cases'])
            report['foundations_retained_artifacts']=sum(c['status']=='VERIFIED_SUBSET' and c.get('native_executable_retained',False) for c in report['cases'])
            verified={l['name'] for c in report['cases'] if c['status']=='VERIFIED_SUBSET' for l in c.get('laws',[]) if not l['counterexamples']}
            report['transition_invariant_results']=[{'name':t['name'],'base':t['base_law'],'closure':t['closure_law'],'status':'VERIFIED_EXPLICIT_MODEL' if {t['base_law'],t['closure_law']}<=verified else 'NOT_VERIFIED'} for t in provenance['transition_systems']]
            ok=ok and report['foundations_retained_artifacts']==2 and not report['foundations_unresolved_mutations']
            if not ok: report['foundations_gate']='NOT_VERIFIED'
            if opt.require_services: ok=ok and report['service_readiness']['gate']=='VERIFIED'
        report['gate']='VERIFIED_SUBSET' if ok else 'NOT_VERIFIED'
        if opt.mode=='operations':
            report['operational_gate']='VERIFIED_LOCAL_OPERATION_SUBSET' if ok else 'NOT_VERIFIED'
            report['operational_verified_laws']=sum(len(c.get('laws',[])) for c in report['cases'] if c['status']=='VERIFIED_SUBSET')
            report['operational_verified_correspondence_laws']=sum(c.get('finite_correspondence',{}).get('laws',0) for c in report['cases'] if c['status']=='VERIFIED_SUBSET')
            report['operational_verified_mutations']=sum(c['expectation']=='false' and c['status']=='VERIFIED_REJECTION' for c in report['cases'])
            report['operational_verified_refusals']=sum(c['expectation']=='unsupported' and c['status']=='VERIFIED_REJECTION' for c in report['cases'])
        if 'stateful_provenance' in report:
            report['stateful_verified_laws']=sum(len(c.get('laws',[])) for c in report['cases'] if c['status']=='VERIFIED_SUBSET')
            report['negative_controls_verified']=sum(c['status']=='VERIFIED_REJECTION' for c in report['cases'])
            report['finite_correspondence_verified_laws']=sum(c.get('finite_correspondence',{}).get('laws',0) for c in report['cases'] if c['status']=='VERIFIED_SUBSET')
            report['whole_service_proof']='NOT_ESTABLISHED'
            report['remaining_obligations']=['whole-module translation and semantic preservation','actual mutable ledger and queue refinement','aggregate accounting and ownership across concurrent effects','network and cryptographic effect contracts','native compiler and deployment correspondence']
    except (OSError,ValueError,KeyError,ProofError) as exc:
        report.update(gate='NOT_VERIFIED',detail=str(exc)); ok=False
    put(report_dir/'report.json',json.dumps(report,indent=2,sort_keys=True)+'\n')
    print('PY_BEND_PROOF_GATE',report['gate'])
    if opt.mode in ('stateful','seh-stateful','seh','seh-coverage','seh-systematic','complete'):
        print('PY_BEND_STATEFUL_GATE', 'VERIFIED_SUBSET' if ok else 'NOT_VERIFIED')
        print('PY_BEND_PROOF_LAWS',report.get('stateful_verified_laws',0))
        print('PY_BEND_FINITE_CORRESPONDENCE_LAWS',report.get('finite_correspondence_verified_laws',0))
        print('PY_BEND_NEGATIVE_CONTROLS',report.get('negative_controls_verified',0))
    if opt.mode in ('seh','seh-coverage','seh-systematic','complete'):
        print('SEH_HIGH_LEVEL_PROOF_GATE',report.get('seh_high_level_proof_gate','NOT_VERIFIED'))
        print('SEH_HIGH_LEVEL_PROOF_LAWS',report.get('seh_high_level_verified_laws',0))
        print('SEH_HIGH_LEVEL_NEGATIVE_CONTROLS',report.get('seh_high_level_negative_controls_verified',0))
    if opt.mode in ('seh-coverage','seh-systematic','complete'):
        c=report.get('seh_coverage',{})
        print('SEH_COVERAGE_GATE',c.get('gate','NOT_VERIFIED'))
        print('SEH_COVERAGE_LAWS',f"{c.get('verified_laws',0)}/{c.get('planned_laws',0)}")
        print('SEH_COVERAGE_SOURCE_MUTATIONS',f"{c.get('kernel_killed_mutations',0)}/{c.get('planned_mutations',0)}")
        print('SEH_COVERAGE_CONDITIONAL_SITES',f"{c.get('linked_conditional_sites',0)}/{c.get('conditional_sites',0)}")
        print('SEH_ARBITRARY_BUG_DETECTION NOT_ESTABLISHED')
    if opt.mode in ('seh-systematic','complete'):
        c=report.get('seh_systematic',{})
        print('SEH_SYSTEMATIC_GATE',c.get('gate','NOT_VERIFIED'))
        print('SEH_SYSTEMATIC_CONDITIONAL_SITES',f"{c.get('linked_conditional_sites',0)}/{c.get('conditional_sites',0)}")
        print('SEH_SYSTEMATIC_NEW_LAWS',f"{c.get('verified_laws',0)}/{c.get('planned_laws',0)}")
        print('SEH_SYSTEMATIC_MUTANTS',f"{c.get('kernel_rejected',0)}/{c.get('counterexample_candidates',0)}")
        print('SEH_SYSTEMATIC_UNSUPPORTED',c.get('unsupported',0))
        print('SEH_SYSTEMATIC_SURVIVORS',c.get('no_counterexample',0))
        print('SEH_SYSTEMATIC_CONCURRENCY NOT_PROVED')
    if opt.mode=='operations':
        print('PY_BEND_OPERATIONS_GATE',report.get('operational_gate','NOT_VERIFIED'))
        print('PY_BEND_OPERATIONS_LAWS',report.get('operational_verified_laws',0))
        print('PY_BEND_OPERATIONS_CORRESPONDENCE_LAWS',report.get('operational_verified_correspondence_laws',0))
        print('PY_BEND_OPERATIONS_MUTATIONS',report.get('operational_verified_mutations',0))
        print('PY_BEND_OPERATIONS_REFUSALS',report.get('operational_verified_refusals',0))
    if opt.mode=='transitions': print('PY_BEND_TRANSITION_GATE',report.get('transition_gate','NOT_VERIFIED'))
    if opt.mode=='foundations':
        print('PY_BEND_FOUNDATIONS_GATE',report.get('foundations_gate','NOT_VERIFIED'))
        print('PY_BEND_FOUNDATIONS_LAWS',report.get('foundations_laws',0))
        print('PY_BEND_FOUNDATIONS_CORRESPONDENCE',report.get('foundations_correspondence',0))
        print('PY_BEND_FOUNDATIONS_MUTATIONS',report.get('foundations_mutations',0))
        print('PY_BEND_FOUNDATIONS_REFUSALS',report.get('foundations_refusals',0))
        print('PY_BEND_FOUNDATIONS_ARTIFACTS',report.get('foundations_retained_artifacts',0))
        for item in report.get('transition_invariant_results',[]):
            print('PY_BEND_TRANSITION_MODEL',item['name'],item['status'])
    if opt.mode in ('services','foundations'):
        for name,item in report.get('service_readiness',{}).get('services',{}).items():
            print('PY_BEND_PRODUCTION_SERVICE',name,item['status'],item['module_count'],item['proof_link_attempt']['status'])
        print('PY_BEND_PRODUCTION_SERVICES_GATE',report.get('service_readiness',{}).get('gate','NOT_VERIFIED'))
    print('SEH_FORMAL_PROOF_GATE NOT_VERIFIED')
    if opt.mode in ('services','foundations'): print('STABLE_HUB_FORMAL_PROOF_GATE NOT_VERIFIED')
    print('REPORT',report_dir/'report.json')
    return 0 if ok else 2


if __name__=='__main__':
    raise SystemExit(main())
