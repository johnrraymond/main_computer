"""Reconcile a completed FA05 campaign whose only failure was Chromium close.
No network access, wallet reads, process termination, or financial replay.
The original run and timestamp are retained; only separately witnessed late
browser cleanup can be attached to the existing acceptance envelope.
"""
from __future__ import annotations
import argparse
import contextlib
from collections import Counter
import copy
from datetime import datetime, timezone
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
from zipfile import ZipFile, BadZipFile

ROOT = Path(__file__).resolve().parents[1]
BASE = Path('runtime/reports/mcel-worker-live-functional')
PHASES = ('generation', 'onboarding', 'live')
MARKS = ('realExtension','testnetChain','walletConnected','hubMskVerified',
         'freshMskIssued','testnetMskValidated','wrongChainMskRefused',
         'hubOfferAccepted','hubSessionLive','captainCompleted','workerDelivered',
         'workOverrideCleared','workerWithdrawn','hubMskRevoked','revokedMskRefused',
         'destinationRestored','sellerPolicyRestored','withdrawalSustained')

class Refusal(ValueError): pass

def require(condition, code):
    if not condition: raise Refusal(code)

def sha(data): return hashlib.sha256(data).hexdigest()
def load(path):
    require(path.is_file() and not path.is_symlink(), 'local-evidence-missing-or-link')
    return json.loads(path.read_text(encoding='utf-8'))

def read_bundle(path):
    with ZipFile(path) as z:
        names=z.namelist()
        require(len(names)==len(set(names)) and len(names)<=20, 'bundle-members-invalid')
        require(sum(x.file_size for x in z.infolist())<=70*1024*1024, 'bundle-too-large')
        manifest=json.loads(z.read('manifest.json'))
        require(manifest.get('schema')=='mcel.worker.failure-bundle.v1' and
                manifest.get('gate')=='work-cycle' and manifest.get('status')=='UNVERIFIED' and
                manifest.get('stage')=='workerDelivered' and manifest.get('reason')=='browser-cleanup-unverified' and
                manifest.get('process')=='shutdown-browser-timeout' and manifest.get('missing')==[], 'wrong-failure-class')
        entries=manifest['files']; require(len(entries)==len(names)-1, 'bundle-manifest-incomplete')
        data={}
        for entry in entries:
            name=entry['path']
            require(name in names and name!='manifest.json' and name not in data, 'bundle-manifest-invalid')
            content=z.read(name)
            require(len(content)==entry['bytes'] and sha(content)==entry['sha256'], 'bundle-hash-mismatch')
            data[name]=content
        required={'evidence/live-gate-evidence.json','evidence/live-run-report.json','observations/effect-intent.json'}
        required.update('observations/'+p+s for p in PHASES for s in ('.jsonl','-supervisor.json'))
        require(required<=data.keys(), 'bundle-evidence-incomplete')
        return data

def journal_rows(data, phase):
    raw=data['observations/'+phase+'.jsonl']
    s=json.loads(data['observations/'+phase+'-supervisor.json'])
    require(raw.endswith(b'\n') and s.get('journal_sha256')==sha(raw) and
            s.get('validated_bytes')==len(raw) and s.get('partial_line') is False and
            s.get('phase')==phase and s.get('fault') is None and s.get('fixture_failure') is None, 'journal-invalid')
    rows=[json.loads(x) for x in raw.splitlines()]
    require(len(rows)==s.get('events') and dict(Counter(x['kind'] for x in rows))==s.get('counts') and all(x['v']==1 and x['seq']==i and
            (i==1 or x['ms']>=rows[i-2]['ms']) for i,x in enumerate(rows,1)), 'journal-sequence-invalid')
    require([x['seq'] for x in rows if x['kind']=='terminal']==[len(rows)], 'journal-terminal-invalid')
    require(rows[-1]['code']==s.get('terminal'), 'journal-terminal-mismatch')
    return rows,s

def verify_bundle(data):
    e=json.loads(data['evidence/live-gate-evidence.json']); report=json.loads(data['evidence/live-run-report.json'])
    intent=json.loads(data['observations/effect-intent.json']); run=intent.get('run_id')
    require(isinstance(run,str) and re.fullmatch('[a-f0-9]{32}',run) and intent.get('gate')=='work-cycle' and
            intent.get('status')=='LIVE_EFFECTS_POSSIBLE' and intent.get('schema')=='mcel.fa12.supervision.v1', 'effect-intent-invalid')
    for phase in PHASES[:2]:
        rows,s=journal_rows(data,phase)
        require(s.get('status')=='PASS' and s.get('terminal')=='completed' and s.get('reason')=='exited-0', 'preparation-not-proven')
        if phase=='onboarding': require(s.get('selected_extension_observed') is True and 'metamask' in s['coverage'], 'onboarding-not-observed')
    rows,s=journal_rows(data,'live')
    require(s.get('status')=='UNVERIFIED' and s.get('reason')=='shutdown-browser-timeout' and
            s.get('shutdown_failure')=='shutdown-browser-timeout' and s.get('terminal')=='failed' and
            s.get('cdp') is True and s.get('selected_extension_observed') is True and
            set(s.get('coverage',[]))=={'metamask','wallet','worker'}, 'not-cleanup-only-failure')
    require(e.get('schema')=='mcel.worker.native-live-evidence.v1' and e.get('stage')=='workerDelivered' and
            e.get('gate')=='work-cycle' and e.get('network')=='testnet' and e.get('surface')=='native-mcel' and
            e.get('ok') is True and e.get('cleanupOk') is False and e.get('errorClass') is None and
            e.get('marketplaceCampaign')=='FA05-v1' and e.get('campaignCleanup')=='VERIFIED' and
            e.get('gatewayAuthenticated') is True and e.get('gatewaySessionRevoked') is True and
            e.get('campaignPaidSubmissionAttempted') is True and e.get('campaignSpendAttempted') is True and
            all(e.get('proofs',{}).get(k) is True for k in MARKS), 'functional-postconditions-incomplete')
    require(report.get('gates',{}).get('work-cycle',{}).get('reason')=='browser-cleanup-unverified' and
            report['gates']['work-cycle'].get('status')=='UNVERIFIED', 'report-not-matching-failure')
    def events(kind,surface,code): return [x for x in rows if (x['kind'],x['surface'],x['code'])==(kind,surface,code)]
    order=[]
    for mark in MARKS:
        r=events('checkpoint','worker',mark)
        require(len(r)==1 and r[0]['data'].get('verified') is True,'checkpoint-missing-or-duplicate')
        order.append(r[0]['seq'])
    require(order==sorted(order),'checkpoint-order-invalid')
    paid=events('risk','harness','captain-paid-submission'); completed=events('ledger','hub','captain-completed'); delivered=events('ledger','worker','delivery-correlated')
    require(len(paid)==len(completed)==len(delivered)==1,'paid-operation-ambiguous')
    c=completed[0]['data']; d=delivered[0]['data']
    require(c.get('status')=='completed' and d.get('matched') is True and
            all(isinstance(c.get(k),str) and re.fullmatch('[a-f0-9]{24}',c[k]) and c[k]==d.get(k) for k in ('request','session')) and
            paid[0]['seq']<completed[0]['seq']<delivered[0]['seq']<order[-1], 'delivery-correlation-invalid')
    stop=events('checkpoint','harness','shutdown-confirmed'); timeout=events('fault','harness','shutdown-step-failed'); revoke=events('checkpoint','gateway','revocation')
    require(len(stop)==len(timeout)==len(revoke)==1 and stop[0]['data']=={'operation':'observer'} and
            timeout[0]['data']=={'operation':'browser','reason':'timeout'} and revoke[0]['data']=={'verified':True} and
            order[-1]<stop[0]['seq']<timeout[0]['seq']<revoke[0]['seq']<rows[-1]['seq'], 'shutdown-or-revocation-not-proven')
    return run,e,report,{'events':len(rows),'assertions':len(order),'request':c['request'],'session':c['session']}

def classify_processes(rows, lock_pid):
    # Conservative workstation check: any Chrome/Chromium process, including
    # helpers without command lines, prevents certification. Edge is unaffected.
    # Never print process arguments or terminate a process.
    blocking=[]
    # Windows venv launchers can remain as a parent python.exe process with
    # the same command line. Exempt only this invocation's verified ancestry.
    by_pid={p.get('ProcessId'):p for p in rows}
    ancestors=set(); parent=by_pid.get(os.getpid(),{}).get('ParentProcessId')
    while type(parent) is int and parent>0 and parent not in ancestors and parent!=os.getpid():
        ancestors.add(parent);parent=by_pid.get(parent,{}).get('ParentProcessId')
    for p in rows:
        name=str(p.get('Name','')).casefold(); pid=p.get('ProcessId'); cmd=p.get('CommandLine')
        if pid in (os.getpid(),): continue
        if pid==lock_pid: blocking.append('original-supervisor-pid-present'); continue
        if name in ('chrome.exe','chromium.exe','chrome-headless-shell.exe','headless_shell.exe','headless-shell.exe','chrome_crashpad_handler.exe'):
            blocking.append('chromium-process-present'); continue
        if name in ('node.exe','python.exe','pythonw.exe','py.exe'):
            if not isinstance(cmd,str) or not cmd: blocking.append('process-command-line-unavailable');continue
            if pid in ancestors and name in ('python.exe','pythonw.exe','py.exe') and 'fa12_reconcile_completed' in cmd.casefold(): continue
            if any(x in cmd.casefold() for x in ('mcel_live_acceptance.mjs','native_acceptance.mjs','mcel_worker_live_functional_acceptance','fa10_acceptance','fa12_harness_preflight','worker_browser_acceptance','fa12_reconcile_completed')):
                blocking.append('acceptance-process-present')
    return blocking

def windows_processes():
    require(os.name=='nt','windows-process-witness-required')
    cmd='[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false); Get-CimInstance Win32_Process -ErrorAction Stop | Select-Object Name,ProcessId,ParentProcessId,CommandLine | ConvertTo-Json -Compress'
    result=subprocess.run(['powershell.exe','-NoProfile','-NonInteractive','-Command',cmd],capture_output=True,timeout=25,check=False)
    require(result.returncode==0,'process-inventory-failed')
    rows=json.loads(result.stdout.decode('utf-8-sig'))
    require(isinstance(rows,list) and len(rows)>0 and all(isinstance(x,dict) and type(x.get('ProcessId')) is int and x.get('Name') for x in rows),'process-inventory-invalid')
    return rows

def check_local(root,data,run,e,report):
    from tools import mcel_worker_live_functional_acceptance as live
    from tools.worker_live_failure_bundle import _sanitized_json
    from tools.fa12_supervisor import Journal
    base=root/BASE; folder=base/'fa12'/run; lock=base/'fa12'/'active'
    require(not folder.is_symlink() and not lock.is_symlink(),'run-or-lock-link')
    detail=base/'live-work-cycle-evidence.json'; envelope=base/'report.json'
    original=load(detail); current=load(envelope)
    require(_sanitized_json(original)==e and _sanitized_json(current)==report,'local-original-receipts-differ')
    require(isinstance(current.get('source_fingerprint'),str) and re.fullmatch('[a-f0-9]{64}',current['source_fingerprint']), 'original-source-fingerprint-invalid')
    require(not (base/'live-worker-offer-policy-recovery.json').exists(),'seller-recovery-pending')
    l=load(lock/'attempt.json'); r=load(folder/'attempt-result.json'); pointer=load(base/'live-work-cycle-observation.json')
    require(l.get('schema')==r.get('schema')=='mcel.fa12.supervision.v1' and
            Path(pointer.get('folder','')).resolve()==folder.resolve() and
            l.get('run_id')==r.get('run_id')==pointer.get('run_id')==run and l.get('gate')==r.get('gate')=='work-cycle' and
            r.get('status')=='RECONCILIATION_REQUIRED' and pointer.get('safe_to_rerun') is False and type(l.get('pid')) is int and l['pid']>0,'local-quarantine-not-matching')
    for phase in PHASES:
        for suffix in ('.jsonl','-supervisor.json'):
            name=phase+suffix; p=folder/name
            require(p.is_file() and not p.is_symlink() and p.read_bytes()==data['observations/'+name],'local-journal-mismatch')
        with contextlib.redirect_stdout(io.StringIO()):
            j=Journal(folder/(phase+'.jsonl'));j.poll()
        supervisor=json.loads(data['observations/'+phase+'-supervisor.json'])
        require(not j.pending and not j.fault and all(j.summary().get(k)==supervisor.get(k) for k in ('events','counts','terminal','coverage','current_coverage','cdp','fault','shutdown_failure','selected_extension_observed')),'local-journal-invalid')
    require((folder/'effect-intent.json').read_bytes()==data['observations/effect-intent.json'],'local-effect-intent-mismatch')
    # In-memory historical projection only. Never write a synthetic PASS over
    # the original report or claim source equivalence.
    derived=copy.deepcopy(original);derived['cleanupOk']=True
    ok,why=live.verify_evidence(derived,'work-cycle',require_canonical=True,historical=True)
    require(ok,why);require(live.verify_marketplace_campaign(derived,historical=True),'original-marketplace-witness-invalid')
    requester=load(base/'live-requester-enforcement-evidence.json')
    require(current.get('gates',{}).get('requester-enforcement',{}).get('status')=='PASS' and
            live.verify_evidence(requester,'requester-enforcement',require_canonical=True,historical=True)[0],'requester-evidence-no-longer-current')
    return folder,lock,l,detail,envelope,original,current,derived

def preserve(path, content):
    with path.open('xb') as f:
        f.write(content);f.flush();os.fsync(f.fileno())

def reconcile(bundle, *, apply=False, root=ROOT):
    from tools.fa12_supervisor import save
    data=read_bundle(bundle);run,e,report,summary=verify_bundle(data)
    print('FA12 RECOVERY BUNDLE VERIFIED',run,'events='+str(summary['events']),'assertions='+str(summary['assertions']),flush=True)
    folder,lock,l,detail,envelope,original,current,derived=check_local(root,data,run,e,report)
    for _ in range(2):
        blockers=classify_processes(windows_processes(),l['pid'])
        require(not blockers,blockers[0] if blockers else 'process-witness-failed')
        time.sleep(.5)
    print('FA12 RECOVERY PROCESS WITNESS PASS (no Chromium or acceptance processes)',flush=True)
    if not apply:
        print('FA12 RECOVERY READY; no receipts changed',flush=True);return
    # No original report is rewritten. Store separate, content-bound recovery
    # evidence and commit the witness last. The functional evaluator revalidates
    # all archived material; the candidate evaluator never admits this shortcut.
    archive=folder/'late-cleanup-recovery-v2'
    if archive.exists():
        recovered=validate_recovery(root, archive)
        require(recovered is not None,'existing-recovery-invalid')
        print('FA12 RECOVERY ALREADY VERIFIED; no financial replay',flush=True);return
    orig_detail=detail.read_bytes();orig_report=envelope.read_bytes()
    require(json.loads(orig_detail)==original and json.loads(orig_report)==current and load(lock/'attempt.json')==l,'receipt-changed-before-commit')
    bundle_bytes=bundle.read_bytes()
    import tempfile
    staging=Path(tempfile.mkdtemp(prefix='.late-cleanup-',dir=folder))
    try:
        preserve(staging/'original-live-work-cycle-evidence.json',orig_detail)
        preserve(staging/'original-live-run-report.json',orig_report)
        preserve(staging/'original-failure-bundle.zip',bundle_bytes)
        require(read_bundle(staging/'original-failure-bundle.zip')==data,'bundle-changed-before-commit')
        witness={'schema':'mcel.fa12.late-cleanup-recovery.v2','run_id':run,'verified_at':datetime.now(timezone.utc).isoformat(),
                 'original_verified_at':original['verifiedAt'],'original_source_fingerprint':current['source_fingerprint'],
                 'original_detail_sha256':sha(orig_detail),'original_report_sha256':sha(orig_report),
                 'original_bundle_sha256':sha(bundle_bytes),'original_journal_sha256':sha(data['observations/live.jsonl']),
                 'original_cleanup_ok':False,'original_shutdown':'shutdown-browser-timeout',
                 'late_process_absence_verified':True,'process_witness_samples':2,
                 'gateway_revocation_verified_in_original':True,'financial_replay':False,**summary}
        save(staging/'recovery.json',witness)
        require(load(lock/'attempt.json')==l and detail.read_bytes()==orig_detail and envelope.read_bytes()==orig_report,'receipt-changed-before-commit')
        staging.rename(archive)
    finally:
        if staging.exists():
            import shutil
            shutil.rmtree(staging)
    require(validate_recovery(root,archive) is not None,'recovery-postflight-invalid')
    print('FA12 RECOVERY APPLIED; original evidence preserved; historical scope only; quarantine retained; no financial replay',flush=True)


def validate_recovery(root, archive):
    """Revalidate the durable late-cleanup witness, not a rewritten PASS flag."""
    from tools import mcel_worker_live_functional_acceptance as live
    from tools.worker_live_failure_bundle import _sanitized_json
    try:
        require(archive.parent.parent.resolve()==(root/BASE/'fa12').resolve() and not archive.is_symlink() and not archive.parent.is_symlink(),'archive-path-invalid')
        w=load(archive/'recovery.json'); original=load(archive/'original-live-work-cycle-evidence.json'); report=load(archive/'original-live-run-report.json')
        bundle=archive/'original-failure-bundle.zip'
        require(bundle.is_file() and not bundle.is_symlink(),'recovery-bundle-missing')
        data=read_bundle(bundle);run,e,r,summary=verify_bundle(data)
        require(run==archive.parent.name==w.get('run_id') and w.get('schema')=='mcel.fa12.late-cleanup-recovery.v2' and
                w.get('original_detail_sha256')==sha((archive/'original-live-work-cycle-evidence.json').read_bytes()) and
                w.get('original_report_sha256')==sha((archive/'original-live-run-report.json').read_bytes()) and
                w.get('original_bundle_sha256')==sha(bundle.read_bytes()) and
                w.get('original_journal_sha256')==sha(data['observations/live.jsonl']) and
                _sanitized_json(original)==e and _sanitized_json(report)==r and
                w.get('original_source_fingerprint')==report.get('source_fingerprint') and
                isinstance(report.get('source_fingerprint'),str) and re.fullmatch('[a-f0-9]{64}',report['source_fingerprint']) and
                w.get('original_verified_at')==original.get('verifiedAt') and
                w.get('original_cleanup_ok') is False and w.get('original_shutdown')=='shutdown-browser-timeout' and
                w.get('late_process_absence_verified') is True and w.get('process_witness_samples')==2 and
                w.get('gateway_revocation_verified_in_original') is True and w.get('financial_replay') is False and
                all(w.get(k)==v for k,v in summary.items()),'recovery-witness-invalid')
        verified=datetime.fromisoformat(w['original_verified_at'].replace('Z','+00:00'))
        recovered=datetime.fromisoformat(w['verified_at'].replace('Z','+00:00'))
        require(verified.tzinfo is not None and recovered.tzinfo is not None and verified<=recovered<=datetime.now(timezone.utc),'recovery-time-invalid')
        require(report.get('schema')==live.SCHEMA and report.get('target')==live.DEFAULT_URL and report.get('network')=='testnet' and report.get('surface')=='native-mcel' and report.get('action')=='run' and report['gates']['work-cycle'].get('evidence')=='live-work-cycle-evidence.json','original-browser-envelope-invalid')
        for phase in PHASES:
            for suffix in ('.jsonl','-supervisor.json'):
                name=phase+suffix; p=archive.parent/name
                require(p.is_file() and not p.is_symlink() and p.read_bytes()==data['observations/'+name],'local-journal-mismatch')
        derived=copy.deepcopy(original);derived['cleanupOk']=True
        require(live.verify_marketplace_campaign(derived,historical=True),'original-marketplace-witness-invalid')
        return {'path':(archive/'recovery.json').relative_to(root).as_posix(),
                'sha256':sha((archive/'recovery.json').read_bytes()),
                'detail_path':(archive/'original-live-work-cycle-evidence.json').relative_to(root).as_posix(),
                'detail_sha256':w['original_detail_sha256'], 'original_report_sha256':w['original_report_sha256'],
                'original_bundle_sha256':w['original_bundle_sha256'], 'source_fingerprint':w['original_source_fingerprint'],
                'source_provenance':'ORIGINAL_RUN_HASH_ONLY','matches_current_source':w['original_source_fingerprint']==live.fingerprint(),
                'verified_at':w['original_verified_at'],'late_cleanup_verified_at':w['verified_at'],
                'disposition':'HISTORICAL_SCOPED_ONLY','limitation':'Original completed marketplace operation; late process absence verified separately. No candidate equivalence or current readiness claim.'}
    except (OSError, ValueError, TypeError, KeyError, AttributeError, BadZipFile, RuntimeError):
        return None

def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--bundle',required=True,type=Path);p.add_argument('--apply',action='store_true');a=p.parse_args(argv)
    try:reconcile(a.bundle,apply=a.apply);return 0
    except Refusal as exc:print('FA12 RECOVERY BLOCKED',str(exc),flush=True);return 2
    except Exception as exc:print('FA12 RECOVERY BLOCKED',type(exc).__name__,flush=True);return 2
if __name__=='__main__':sys.exit(main())
