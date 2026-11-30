"""Replay accepted SEH ledger evidence and kernel-check full-array composition.

This additive stage consumes the real verifier's artifacts; it does not grant
whole-service certification or replace the original verify-service command.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
THEOREMS = ('lookup_refines', 'first_some', 'scan_refines', 'pre_from_full',
            'post_to_full', 'selected_has_frame', 'effect_post', 'reachable_safe', 'history_refines_abstract')
AXIOMS = {'propext', 'Classical.choice', 'Quot.sound'}
SOURCE_SHA = '32cfaf8cefe444209e183b83c5cdd2678dd179e5cdd5ad241f7b24566c2eb799'
ABSTRACT_SHA = '1136bb81463b1353a408faafa1236da538cedc59b4635949bf3fac17aea837b8'
PIN = 'sha256:d9fe087b098c5295280a0245d7b653c3485f5a6efc9c034bb3c1854455757d93'
LIMITS = {'MAX_CLIENTS':64,'MAX_PENDING':16,'MAX_ADMIN':8,
          'MAX_STREAM_BYTES':2097152,'MAX_AGGREGATE_BYTES':8388608}
# The accepted harness inventory, taken from the actual successful report.
# A different input requires explicit review of the contract mapping.
CASES = {
 'initial':'0b27aa447d891a9cd9fdc5a1c7b0b09f48748204556bde676885b6667719025d',
 'lookup_step':'08bf0664664ae18d543f486bc7fdec8168d2370f3e0861923fd5fe0cf62a6a5a',
 'reserve_scan':'6ee92998d48770fec1412ffd8dc833666491f5b8ce86b543e7379683d62dad04',
 'reserve':'80dfe71b5feb2ae2ff61e99e88cff58db02b0115ff6d63efcce05a7d64f31f0e',
 'authenticate':'db7b059694296ee8fd0865d4698ab5a30dbb6d240e40d2833aff107cbfea39a9',
 'charge':'d2d33e26688ea9633b0deb29fa427afe05bc07ea53f9db164256fbbde87ca6b4',
 'uncharge':'5e8c38473f0bcd98eb84accd250d21397cccc7a1d9464527e5d0001a73b76dfd',
 'release':'162a7e88de90ba281953e16dc8acdfc8a8354d3afdee74884bfc4be15a9810c2',
}
COMMON = {'selected scalar fields exact','all selected ID bytes exact','refusal is unchanged',
          'exact total delta','selected slot valid','full admission capacity','full pending capacity',
          'full admin capacity','full byte capacity','exact aggregate conservation'}
REQUIRED = {
 'initial':{'zero initial record','zero initial total'},
 'lookup_step':{'lookup exact step or invalid length','lookup record unchanged'},
 'reserve_scan':{'scan base','scan exact pending','scan exact admin','scan first empty',
                 'scan prefix bounds','scan record unchanged'},
 **{n:COMMON|({n+' return exact'} if n in ('reserve','charge') else set())
    for n in ('reserve','authenticate','charge','uncharge','release')},
}
OPEN = [
 'C small-step semantics to cutpoint contracts (source-specific projection is reviewed, not mechanized)',
 'IO scheduler serialization and interleavings', 'ID uniqueness and session ownership',
 'payload/queue ownership and reclamation', 'authentication, routing and replay resistance',
 'foreign effects and cancellation', 'Python-to-native semantic refinement',
 'native executable semantics and whole-service composition',
]

class Refused(ValueError):
    pass


class LeanRefused(Refused):
    """Retain the complete checker diagnostic even when acceptance fails."""
    def __init__(self, message, code, stdout, stderr):
        super().__init__(message)
        self.diagnostic = {'exit': code, 'stdout': stdout, 'stderr': stderr}


def diagnostic_text(value):
    if isinstance(value, bytes):
        from .native_execution import _decode
        return _decode(value)
    return value or ''


def emit_diagnostics(diagnostic):
    # Windows PowerShell/WSL may disagree on console code pages. Preserve the
    # exact Unicode in the JSON and UTF-8 logs; use lossless ASCII escapes on
    # the console so no diagnostic is lost to an encoding error.
    for name in ('stdout', 'stderr'):
        print('SEH_COMPOSE LEAN_' + name.upper() + ' BEGIN', flush=True)
        print(diagnostic[name].encode('ascii', errors='backslashreplace').decode('ascii'), flush=True)
        print('SEH_COMPOSE LEAN_' + name.upper() + ' END', flush=True)


def require(condition, message):
    if not condition:
        raise Refused(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_bound(path, digest, *, text_output=False):
    data=path.read_bytes()
    if sha(data)!=digest and text_output:
        # subprocess text mode + Windows write_text may materialize CRLF.
        # Normalize only transport newlines, and still require the exact hash.
        data=data.replace(b'\r\n',b'\n')
    require(sha(data)==digest,'hash mismatch: '+str(path))
    return data


def verify_checker(raw, row, name):
    require(row['status']=='VERIFIED_LOCAL_C_OBLIGATION' and row['exit']==0 and
            row['prover_status']==['success'] and not row['failed_properties'] and
            not row['missing_required_properties'] and not row['rejection_reasons'],
            name+': recorded checker did not pass')
    require(row['source_sha256']==CASES[name], name+': wrong harness')
    require(sha(raw)==row['checker_output_sha256'],name+': checker transcript hash mismatch')
    events=json.loads(raw)
    require(isinstance(events,list) and all(isinstance(e,dict) for e in events),name+': invalid checker JSON')
    require([e['cProverStatus'] for e in events if 'cProverStatus' in e]==['success'],name+': checker verdict absent or failed')
    properties=[p for e in events for p in e.get('result',[])]
    require(properties and all(isinstance(p,dict) and p.get('status')=='SUCCESS' and
                               isinstance(p.get('description'),str) for p in properties),
            name+': failed or malformed property')
    descriptions={p['description'] for p in properties}
    require(REQUIRED[name]<=descriptions,name+': contract assertions missing')
    require(len(properties)==row['property_count'] and descriptions==set(row['property_descriptions']),
            name+': transcript and report disagree')
    return len(properties)


def call_sites(service):
    """Actual source boundary inventory; not a concurrency or ownership proof."""
    owner=None
    calls=[]
    for line_no,line in enumerate(service.splitlines(),1):
        declaration=re.match(r'^(?:@unsafe )?def ([\w.]+)\(',line)
        if declaration:
            owner=declaration[1]
            continue
        for match in re.finditer(r'ParityNative\.(reserve|auth|charge|uncharge|release)\(',line):
            calls.append({'function':owner,'operation':match[1],'line':line_no,'source':line.strip()})
    return calls


def regenerate(root, folder, report):
    from .production_policy import compile_candidate
    from .service_ledger_proof import ledger_source
    from .service_ledger_decomposition import generate_cases
    from .runnable_seh import SOURCE_PINS
    source=report['evidence']['SOURCE_INTEGRITY']
    require(source['status']=='VERIFIED_PINNED_CONTEXT' and source['source_pins']==SOURCE_PINS,
            'source pin inventory mismatch')
    for name,digest in SOURCE_PINS.items():
        read_bound(root/name,digest)
    with tempfile.TemporaryDirectory(prefix='seh-compose-') as work:
        candidate=Path(work)/'candidate'
        compile_candidate(root,candidate)
        limits,c=ledger_source(candidate)
        require(limits==LIMITS and sha(c.encode())==SOURCE_SHA,'regenerated ledger differs')
        rebuilt=generate_cases(limits,c)
        require(set(rebuilt)==set(CASES),'regenerated harness inventory differs')
        for name,code in rebuilt.items():
            require(sha(code.encode())==CASES[name],name+': regenerated harness differs')
        # The whole service is not certified by these checks; retain the
        # actual regenerated runtime hash for the scope we are composing.
        effect=sha((candidate/'parity_effects.c').read_bytes())
        require(effect==report['evidence']['RETAINED_BUILD_PROVENANCE']['regenerated_context_sha256']['parity_effects.c'],
                'regenerated effect context differs')
        service=(candidate/'service.bend').read_bytes()
        service_hash=sha(service)
        require(service_hash==report['evidence']['RETAINED_BUILD_PROVENANCE']['regenerated_context_sha256']['service.bend'],
                'regenerated service context differs')
        calls=call_sites(service.decode())
        require({c['operation'] for c in calls}=={'reserve','auth','charge','uncharge','release'},'incomplete ledger caller inventory')
    return {'effect_context_sha256':effect,'service_context_sha256':service_hash,
            'service_calls':calls,'service_calls_status':'INVENTORIED_NOT_PROVED'}


def check_evidence(report_path, root):
    report=json.loads(report_path.read_bytes())
    require(report['schema']=='py3-bend2.whole-service-evidence.v1' and report['service']=='seh', 'wrong report schema or service')
    require(report['source_integrity']=='PASS','source integrity not verified')
    ledger=report['ledger']; ev=report['evidence']; cbmc=ev['CONCRETE_C_LEDGER']
    require(ledger['limits']==LIMITS,'production capacity changed')
    require(ev['LEDGER_ARITHMETIC']['status']=='KERNEL_VERIFIED_ABSTRACT_LEDGER','abstract theorem not verified')
    require(cbmc['status']=='VERIFIED_CUTPOINTS_REVIEWED_COMPOSITION' and cbmc['not_run']==[] and
            set(cbmc['cases'])==set(CASES),'incomplete C verification')
    require(cbmc['backend']=='PINNED_DOCKER_CBMC' and cbmc['image_id']==PIN and
            cbmc['registry_digest']=='ghcr.io/diffblue/cbmc@'+PIN and
            cbmc['unwind_policy']['assertions_enabled'] is True and
            cbmc['unwind_policy']['bound']==83,'checker identity or unwinding policy differs')
    folder=report_path.parent/'ledger'
    require(ledger['files']['ledger.c']==SOURCE_SHA and ledger['files']['Ledger.lean']==ABSTRACT_SHA,'ledger input hashes differ')
    read_bound(folder/'ledger.c',SOURCE_SHA)
    abstract=read_bound(folder/'Ledger.lean',ABSTRACT_SHA)
    counts={}
    for name,digest in CASES.items():
        require(ledger['files']['cutpoint-'+name+'.c']==digest,name+': wrong report input hash')
        read_bound(folder/f'cutpoint-{name}.c',digest)
        read_bound(folder/f'cbmc-{name}.c',digest)
        row=cbmc['cases'][name]
        raw=read_bound(folder/f'cbmc-{name}.json',row['checker_output_sha256'],text_output=True)
        counts[name]=verify_checker(raw,row,name)
    context=regenerate(root,folder,report)
    return abstract, {'prior_report_sha256':sha(report_path.read_bytes()),
                      'prior_report':str(report_path),'c_source_sha256':SOURCE_SHA,
                      **context,'abstract_sha256':ABSTRACT_SHA,
                      'harness_sha256':CASES,'checker_image':PIN,
                      'properties':counts,'property_count':sum(counts.values()),
                      'artifact_identity_prior':ev['NATIVE_ARTIFACT_CORRESPONDENCE']['status'],
                      'scope':'retained CBMC evidence, regenerated source and contracts; not independently replayed SAT certificates'}


def check_lean(source, folder, *, wsl, timeout, lean='lean'):
    from .proof_gate import without_launcher_warning
    from .native_execution import _wsl
    # Use the same immutable Lean toolchain as the original verifier.
    if wsl:
        script=r'''set -eu
lean="$HOME/.elan/toolchains/leanprover--lean4---v4.34.0/bin/lean"
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT
cat > "$work/Composition.lean"
printf 'SEH_LEAN_VERSION='
"$lean" --version
"$lean" "$work/Composition.lean"
printf 'SEH_COMPOSITION_KERNEL_OK\n'
'''
        r=_wsl(script,lean,source=source,timeout=timeout)
        out=without_launcher_warning(r.stdout,wsl=True)
        err=without_launcher_warning(r.stderr,wsl=True)
    else:
        deadline=time.monotonic()+timeout
        v=subprocess.run([lean,'--version'],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=timeout)
        if v.returncode!=0 or v.stderr.strip() or not re.search(r'version 4\.34\.0(?:,|\s)',v.stdout):
            (folder/'lean.stdout.txt').write_text(v.stdout,encoding='utf-8')
            (folder/'lean.stderr.txt').write_text(v.stderr,encoding='utf-8')
            raise LeanRefused('Lean version check failed or version mismatch',v.returncode,v.stdout,v.stderr)
        remaining=deadline-time.monotonic()
        if remaining<=0: raise subprocess.TimeoutExpired(lean,timeout)
        r=subprocess.run([lean,str(folder/'Composition.lean')],capture_output=True,text=True,encoding="utf-8",errors="replace",timeout=remaining)
        out='SEH_LEAN_VERSION='+v.stdout+r.stdout+('SEH_COMPOSITION_KERNEL_OK\n' if r.returncode==0 else '')
        err=r.stderr
    (folder/'lean.stdout.txt').write_text(out,encoding='utf-8')
    (folder/'lean.stderr.txt').write_text(err,encoding='utf-8')
    try:
        return lean_verdict(r.returncode,out,err)
    except Refused as exc:
        raise LeanRefused(str(exc),r.returncode,out,err) from exc


def lean_verdict(code,stdout,stderr):
    require(code==0 and not stderr.strip() and 'SEH_COMPOSITION_KERNEL_OK' in stdout.splitlines(), 'Lean did not accept composition; see lean.stdout.txt / lean.stderr.txt')
    require(re.search(r'^SEH_LEAN_VERSION=Lean \(version 4\.34\.0(?:,|\s)',stdout,re.M),'unexpected Lean version')
    require(not re.search(r'\b(error|warning):|sorryAx',stdout,re.I),'Lean diagnostic or unproved theorem')
    records={}
    abstract=[]
    for line in stdout.splitlines():
        m=re.fullmatch(r"'SEHLedgerComposition\.(\w+)' (?:depends on axioms: \[(.*?)\]|does not depend on any axioms)",line.strip().rstrip('.'))
        old=re.fullmatch(r"'SEHLedger\.ledger_reachable_safe' (?:depends on axioms: \[(.*?)\]|does not depend on any axioms)",line.strip().rstrip('.'))
        if old:
            abstract.append(set(x.strip() for x in (old[1] or '').split(',') if x.strip()))
        if m:
            require(m[1] not in records,'duplicate theorem result')
            records[m[1]]=set(x.strip() for x in (m[2] or '').split(',') if x.strip())
    require(len(abstract)==1 and abstract[0]<=AXIOMS,'missing or invalid abstract theorem audit')
    require(set(records)==set(THEOREMS),'missing theorem dependency audit')
    require(all(a<=AXIOMS for a in records.values()),'unexpected axiom in composition')
    return {'status':'KERNEL_VERIFIED_CONTRACT_COMPOSITION','theorems':{n:sorted(a) for n,a in records.items()},'abstract_axioms':sorted(abstract[0])}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--project-root',type=Path,default=ROOT)
    p.add_argument('--report',type=Path,help='Accepted verify-service report; default newest successful ledger report')
    p.add_argument('--wsl',action='store_true')
    p.add_argument('--lean',default='lean')
    p.add_argument('--timeout',type=float,default=300)
    args=p.parse_args(argv);root=args.project_root.resolve()
    out=root/'runtime/reports/python3_to_bend2_ledger_composition'/str(time.time_ns())
    out.mkdir(parents=True,exist_ok=False)
    result={'schema':'py3-bend2.ledger-composition.v1','gate':'NOT_VERIFIED','production_promotion':False,
            'whole_service':'NOT_ESTABLISHED','remaining_obligations':OPEN,
            'semantic_scope':'full-array safety of modeled selected-record effects; arbitrary stuttering allowed; actual C execution not mechanically mapped to model'}
    try:
        require(args.timeout>0,'timeout must be positive')
        reports=[args.report.resolve()] if args.report else sorted(
            (root/'runtime/reports/python3_to_bend2_service_verification').glob('*/report.json'),
            key=lambda x:x.stat().st_mtime_ns,reverse=True)
        selected=None
        for report in reports:
            if args.report or json.loads(report.read_bytes()).get('evidence',{}).get('CONCRETE_C_LEDGER',{}).get('status')=='VERIFIED_CUTPOINTS_REVIEWED_COMPOSITION':
                selected=report;break
        require(selected is not None,'no accepted C ledger report found; run verify-service first')
        print('SEH_COMPOSE EVIDENCE BEGIN',selected,flush=True)
        abstract,evidence=check_evidence(selected,root)
        result['evidence']=evidence
        print('SEH_COMPOSE EVIDENCE VERIFIED_RETAINED',evidence['property_count'],flush=True)
        # The old proof is hash-pinned and remains unchanged on disk. Append
        # the new theorem to it after removing only the redundant import.
        # Both are kernel checked in one invocation; the new theorem refers
        # directly to SEHLedger.LedgerState and SEHLedger.ledgerSafe.
        template=Path(__file__).with_name('LedgerComposition.lean').read_bytes()
        require(template.startswith(b'import Lean\n') or template.startswith(b'import Lean\r\n'),
                'unexpected composition import prelude')
        new=abstract+b'\n'+template.split(b'\n',1)[1]
        (out/'Ledger.lean').write_bytes(abstract)
        (out/'Composition.lean').write_bytes(new)
        result['composition_sha256']=sha(new)
        print('SEH_COMPOSE LEAN BEGIN',flush=True)
        result['kernel']=check_lean(new,out,wsl=args.wsl,timeout=args.timeout,lean=args.lean)
        result['status']='KERNEL_VERIFIED_CONTRACT_COMPOSITION'
    except LeanRefused as exc:
        result.update(status='NOT_ESTABLISHED',error=str(exc),lean_diagnostic=exc.diagnostic)
        print('SEH_COMPOSE ERROR',exc,flush=True)
        emit_diagnostics(exc.diagnostic)
    except subprocess.TimeoutExpired as exc:
        diagnostic={'exit':None,'stdout':diagnostic_text(exc.stdout),'stderr':diagnostic_text(exc.stderr)}
        (out/'lean.stdout.txt').write_text(diagnostic['stdout'],encoding='utf-8')
        (out/'lean.stderr.txt').write_text(diagnostic['stderr'],encoding='utf-8')
        result.update(status='NOT_ESTABLISHED',error=str(exc),lean_diagnostic=diagnostic)
        print('SEH_COMPOSE ERROR',exc,flush=True)
        emit_diagnostics(diagnostic)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ImportError, RuntimeError) as exc:
        result.update(status='NOT_ESTABLISHED',error=str(exc))
        print('SEH_COMPOSE ERROR',exc,flush=True)
    (out/'report.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    print('SEH_COMPOSE',result['status'],flush=True)
    print('SEH_FORMAL_PROOF_GATE NOT_VERIFIED',flush=True)
    print('REPORT',out/'report.json',flush=True)
    return 0 if result['status']=='KERNEL_VERIFIED_CONTRACT_COMPOSITION' else 2


if __name__=='__main__':
    raise SystemExit(main())
