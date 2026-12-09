"""Read-only RC05 gap inventory; never executes acceptance commands or approves release.

Reuses the release authority's semantic evidence and provenance validators.
Only new audit reports under runtime/reports/rc05a are written.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import uuid

ROOT = Path(__file__).resolve().parents[1]
BASE = Path('runtime/reports/rc05a')
SCHEMA = 'mc.rc05a.evidence-audit.v1'
CAMPAIGN = '44ae4674501e4503b8033677ec2efe37'
FRESH = 'b63ba14db9184886a35b9d1bd02d9de2'
RC01 = '97121d775bc74c19816e0a5cd2dace3d'
HEX32 = re.compile(r'[0-9a-f]{32}\Z')
HEX64 = re.compile(r'[0-9a-f]{64}\Z')
STAGES = ('create-fixtures','backup','modify-and-delete','restore','upgrade',
          'edit-after-upgrade','revert','reupgrade','remove-test-fixtures')
PATH_OPS = {'backup':'backup','restore':'restore','upgrade':'upgrade','revert':'revert','reupgrade':'upgrade'}
OWNERS = {'candidate-documents','document-drafts','documents','navigation-receipts','runtime-config','spreadsheets','workbooks'}
# Windows cold filesystem scans can exceed the default 120s scan budget.
# Keep identical scan scope and limits, and allow bounded cold-cache traversal.
SOURCE_SCAN_SECONDS = 300
SOURCE_PHASE_SECONDS = SOURCE_SCAN_SECONDS + 60
PHASES = {'source-before':SOURCE_PHASE_SECONDS,'functional':240,'applications':180,'local-receipts':120,'source-after':SOURCE_PHASE_SECONDS}


def stamp():
    return datetime.now(timezone.utc).isoformat()


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def ident(value):
    require(isinstance(value,str) and HEX32.fullmatch(value), 'INVALID_RUN_ID')
    return value


def safe_path(root, rel):
    root = root.resolve(strict=True)
    rel = Path(rel)
    require(not rel.is_absolute() and '..' not in rel.parts, 'AUDIT_PATH_OUTSIDE_ROOT')
    p = root
    for part in rel.parts:
        p = p / part
        if p.exists() or p.is_symlink():
            st = p.lstat()
            require(not p.is_symlink() and not (getattr(st,'st_file_attributes',0) & 0x400), 'AUDIT_LINK_REFUSED')
    return p


def read(root, rel):
    p = safe_path(root,rel)
    require(p.is_file(), 'REPORT_MISSING')
    require(p.stat().st_size <= 32*1024*1024, 'REPORT_SIZE_LIMIT')
    raw = p.read_bytes()
    row = json.loads(raw.decode('utf-8-sig'))
    require(isinstance(row,dict), 'REPORT_NOT_OBJECT')
    return row, {'path':Path(rel).as_posix(),'sha256':hashlib.sha256(raw).hexdigest()}


def sha_file(p):
    require(p.is_file() and p.stat().st_size <= 2*1024**3,'SETUP_MISSING_OR_TOO_LARGE')
    before = p.stat(); h=hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(1024*1024),b''):
            h.update(chunk)
    after=p.stat()
    require((before.st_size,before.st_mtime_ns)==(after.st_size,after.st_mtime_ns),'SETUP_CHANGED_DURING_HASH')
    return h.hexdigest()


def write(path,row):
    # Only called with a new audit directory, never a prior authority receipt.
    tmp=path.with_suffix('.partial')
    tmp.write_text(json.dumps(row,indent=2,sort_keys=True)+'\n',encoding='utf-8')
    tmp.replace(path)


def receipt_id(raw):
    # Recorded Windows absolute paths are locators only. Never follow them.
    parts=str(raw).replace('\\','/').split('/')
    require(len(parts)>=4 and parts[-3:-1]==['reports','setup-path-verification'] and parts[-1].endswith('.json'), 'PATH_RECEIPT_LOCATOR_INVALID')
    return ident(parts[-1][:-5])


def receipt(root, run, operation, setup_sha):
    row,ref=read(root,Path('runtime/reports/setup-path-verification')/(ident(run)+'.json'))
    require(row.get('schema')=='mc.setup-path-verification.v1' and row.get('run_id')==run and
            row.get('mode')=='debug' and row.get('operation')==operation and row.get('status')=='PASS' and
            type(row.get('setup_exit_code')) is int and row['setup_exit_code']==0 and
            row.get('setup_sha256')==setup_sha and row.get('financial_replay') is False and
            row.get('release_approval') is False and bool(row.get('setup_receipt')), 'SETUP_PATH_NOT_CLEAN_PASS')
    if operation!='backup':
        require(type(row.get('native_exit_code')) is int and row['native_exit_code']==0 and row.get('native_report'), 'NATIVE_VERIFICATION_NOT_PASS')
    if operation in ('install','upgrade'):
        require(row.get('migration_verified') is True and type(row.get('startup_exit_code')) is int and row['startup_exit_code']==0 and
                HEX64.fullmatch(str(row.get('manifest_sha256',''))), 'PACKAGE_VERIFICATION_MISSING')
    if operation=='upgrade':
        require(row.get('upgrade_state_verified') is True and bool(row.get('upgrade_journal')), 'UPGRADE_VERIFICATION_MISSING')
    if operation in ('backup','restore','revert'):
        require(bool(row.get('recovery_journal')) and len(row.get('recovery_reports',[]))==2,'RECOVERY_RECEIPTS_MISSING')
    return row,ref


def installer(root, campaign=CAMPAIGN, fresh=FRESH):
    row,ref=read(root,Path('runtime/reports/setup-functional')/ident(campaign)/'report.json')
    require(row.get('schema')=='mc.debug-setup-functional.v1' and row.get('scope')=='installed-debug-executable-paths' and
            row.get('mode')=='debug' and row.get('run_id')==campaign and row.get('status')=='PASS' and
            row.get('financial_replay') is False and row.get('release_approval') is False and
            row.get('recovered_restore_failure') is False and row.get('recovered_revert_failure') is False and
            row.get('distinct_builds_exercised') is True,'CAMPAIGN_NOT_CLEAN_PASS')
    stages=row['stages']
    require([r['name'] for r in stages]==list(STAGES) and all(r['status']=='PASS' for r in stages),'CAMPAIGN_STAGE_FAILURE_OR_MISSING')
    by={s['name']:s for s in stages}; a=row['initial_build']; b=row['final_build']; h=row['setup_sha256']
    require(HEX32.fullmatch(a) and HEX32.fullmatch(b) and a!=b and HEX64.fullmatch(h),'CAMPAIGN_IDENTITY_INVALID')
    original=by['create-fixtures']['result']; edited=by['edit-after-upgrade']['result']; latest={'documents':edited['document_sha256'],'spreadsheets':edited['spreadsheet_sha256']}
    require(set(original)==set(latest) and set(original)=={'documents','spreadsheets'} and
            all(HEX64.fullmatch(v) for v in [*original.values(),*latest.values()]) and
            all(original[k]!=latest[k] for k in original) and edited['spreadsheet_deleted'] is False and
            by['modify-and-delete']['result']['spreadsheet_deleted'] is True and
            by['restore']['result']['restored']==original and set(row['backup_owners'])==OWNERS and
            by['remove-test-fixtures']['result']['removed_only_campaign_files'] is True,'CAMPAIGN_FIXTURE_EVIDENCE_INVALID')
    expected={'backup':(a,a),'restore':(a,a),'upgrade':(a,b),'revert':(b,a),'reupgrade':(a,b)}
    refs={}; seen=set(); manifest=None
    for name,op in PATH_OPS.items():
        stage=by[name]; run=receipt_id(stage['path_report'])
        require(run not in seen,'DUPLICATE_SETUP_PATH_RECEIPT'); seen.add(run)
        p,r=receipt(root,run,op,h); refs[name]=r
        require((p.get('before_build'),p.get('after_build'))==expected[name], 'SETUP_PATH_BUILD_MISMATCH')
        if name in ('upgrade','revert','reupgrade'):
            require(stage['result']['fixtures']==(original if name=='upgrade' else latest) and
                    (stage['result']['before_build'],stage['result']['build'])==expected[name], 'CAMPAIGN_TRANSITION_EVIDENCE_INVALID')
        if name=='upgrade': manifest=p['manifest_sha256']
        if name=='reupgrade': require(p['manifest_sha256']==manifest,'REUPGRADE_MANIFEST_MISMATCH')
    require(fresh not in seen,'DUPLICATE_INSTALL_RECEIPT')
    p,r=receipt(root,fresh,'install',h);refs['install']=r
    require(p.get('after_build')==b and p.get('manifest_sha256')==manifest,'FRESH_INSTALL_PACKAGE_MISMATCH')
    actual=sha_file(safe_path(root,'release_reports/installer-nsis-experimental-v7/MainComputer-0.1.0-Setup.exe'))
    return {'status':'SCOPED_RECEIPTS_PASS' if actual==h else 'HISTORICAL_PACKAGE_CHANGED',
            'campaign':ref,'operation_receipts':refs,'tested_setup_sha256':h,'current_setup_sha256':actual,
            'tested_build':b,'tested_manifest_sha256':manifest,'all_five_operations_observed':True,
            'candidate_binding':'REQUIRED','limitation':'Checks recorded path receipts, not a new installation, archived native logs or full backup payload replay.'}


def domains(root):
    base=Path('runtime/reports/gateway-domain-acceptance'); folder=safe_path(root,base)
    modes=('dev','debug','safe')
    matrix={f'{a}-own-auth-and-backend' for a in modes}|{f'{a}-rejects-{b}' for a in modes for b in modes if a!=b}|{'disposable-session-cleanup'}
    isolated=matrix|{'debug-stop-peers-preserved','debug-restart-three-sessions-preserved'}
    candidates=[]
    if folder.is_dir():
        for i,p in enumerate(folder.iterdir()):
            require(i<256,'GATEWAY_REPORT_DIRECTORY_LIMIT')
            if p.suffix=='.json' and HEX32.fullmatch(p.stem):
                try:
                    row,ref=read(root,base/p.name)
                    if row.get('schema')=='mc.gateway-domain-acceptance.v1' and row.get('financial_replay') is False:
                        candidates.append((p.stat().st_mtime_ns,row,ref))
                except (OSError,ValueError,TypeError): continue
    out={}
    for scope in ('isolated-real-tls','live-read-only'):
        selected=sorted((x for x in candidates if x[1].get('scope')==scope),key=lambda x:x[0],reverse=True)
        if not selected:
            out[scope]={'status':'EVIDENCE_NOT_LOCATED'};continue
        _,row,ref=selected[0]; checks=row.get('checks',{})
        if not isinstance(checks,dict): checks={}
        required=isolated if scope=='isolated-real-tls' else matrix|{'primary-process-and-policy','debug-process-and-policy','safe-process-and-policy'}
        if scope=='live-read-only' and 'unleashed-own-auth-and-backend' in checks:
            required={k.replace('dev','unleashed') for k in required}
        good=row.get('status')=='PASS' and isinstance(checks,dict) and all(checks.get(k)=='PASS' for k in required)
        out[scope]={'status':'HISTORICAL_SCOPED_PASS' if good else 'LATEST_RECEIPT_NOT_PASS', 'evidence':ref,
                    'missing_or_failed_checks':sorted(k for k in required if checks.get(k)!='PASS') if isinstance(checks,dict) else sorted(required),
                    'candidate_binding':'REQUIRED'}
    return out


def local_receipts(root,campaign,fresh):
    out={}
    for key,fn in [('installer',lambda:installer(root,campaign,fresh)),('domains',lambda:domains(root)),
                   ('rc01',lambda:rc01(root)),('component_receipts',lambda:component_receipts(root))]:
        print('RC05A CHECK '+key,flush=True)
        try: out[key]=fn()
        except (OSError,ValueError,TypeError,KeyError,AttributeError) as e:
            out[key]={'status':'EVIDENCE_NOT_VERIFIED','error_class':type(e).__name__,
                      'reason':str(e) if isinstance(e,ValueError) and re.fullmatch('[A-Z0-9_]+',str(e)) else 'REPORT_OR_INPUT_UNAVAILABLE'}
    return out


def component_receipts(root):
    # This is a bounded locator, not a semantic admission validator. Keep
    # scope and observed status separate from the functional authority.
    specs = (
        ('gofer-outage', 'mcel_email_cm06_acceptance', r'[a-f0-9]{24}', 'report.json',
         'mcel.email.cm06-acceptance.v1', None),
        ('slh-integrated-stress', 'slh-seh-lab', r'[0-9]{8}-[0-9]{6}-[a-f0-9]{6}', 'report.json',
         'main-computer.slh-seh-lab.v2', 'stress-integrated'),
        ('slh-transport-soak', 'slh-seh-lab', r'[0-9]{8}-[0-9]{6}-[a-f0-9]{6}', 'report.json',
         'main-computer.slh-seh-lab.v2', 'diagnose-paid-transport'),
        ('slh-lab-exit', 'slh-seh-lab', r'[0-9]{8}-[0-9]{6}-[a-f0-9]{6}', 'exit-evidence/exit-report.json',
         'main-computer.slh-seh-laboratory-exit.v1', None),
    )
    out={}
    for key, name, pattern, filename, schema, mode in specs:
        base=Path('runtime/reports')/name; candidates=[]; seen=0
        folder=safe_path(root,base)
        if folder.is_dir():
            for p in folder.iterdir():
                seen+=1
                if seen>512:
                    out[key]={'status':'INVENTORY_LIMIT_REACHED','limit':512};break
                if not re.fullmatch(pattern,p.name):continue
                rel=base/p.name/filename
                try:
                    row,ref=read(root,rel)
                    if row.get('schema')!=schema or (mode is not None and row.get('mode')!=mode):continue
                    candidates.append((safe_path(root,rel).stat().st_mtime_ns,row,ref))
                except (OSError,ValueError,TypeError):continue
        if key in out:continue
        if not candidates:
            out[key]={'status':'EVIDENCE_NOT_LOCATED'};continue
        _,row,ref=max(candidates,key=lambda x:x[0])
        out[key]={'status':'LOCATED_NOT_ADMITTED','reported_status':row.get('status'),
                  'scope':row.get('scope',row.get('mode')), 'evidence':ref,
                  'limitations':row.get('coverage_limits',row.get('limitations',{})),
                  'candidate_binding':'REQUIRED'}
    return out


def rc01(root):
    row,ref=read(root,Path('runtime/reports/release-harness-acceptance')/RC01/'report.json')
    return {'status':row.get('status'),'full_harness_status':row.get('full_harness_status'),
            'evidence':ref,'source_digest':row.get('source_after'),'source_policy':row.get('source_after_witness',{}).get('policy'),
            'source_unchanged':row.get('source_unchanged'),'regression_passed':row.get('regression_passed'),
            'unimplemented_at_run':row.get('unimplemented',[])}


def phase(root,name,campaign,fresh):
    if name.startswith('source-'):
        from tools.release_harness_source import scan
        from tools.release_acceptance import source_identity
        return {'source':scan(root,progress=lambda s:print(s,flush=True),time_limit=SOURCE_SCAN_SECONDS), 'git':source_identity(root)}
    if name=='functional':
        from tools.release_acceptance import evaluate_functional
        row=evaluate_functional(root)
        require(row.get('schema')=='main-computer.functional-acceptance.v1' and isinstance(row.get('proof_revalidation_plan'),dict) and bool(row['proof_revalidation_plan']), 'FUNCTIONAL_PROVENANCE_PLANNER_UNAVAILABLE')
        return row
    if name=='applications':
        from tools.release_application_gate import audit
        return audit(root)
    if name=='local-receipts': return local_receipts(root,campaign,fresh)
    raise ValueError('UNKNOWN_PHASE')


def summarize(results):
    functional=results.get('functional',{}); plan=functional.get('proof_revalidation_plan',{})
    counts=dict(Counter(p.get('state','UNKNOWN') for p in plan.values()))
    missing=[]; changed=[]; provenance=[]; paths=set()
    for key,p in sorted(plan.items()):
        state=p.get('state','UNKNOWN'); blocking=p.get('blocking_paths',[]); paths.update(blocking)
        entry={'proof':key,'state':state,'criteria':p.get('criteria',[]),'blocking_paths':blocking, 'evidence':p.get('evidence')}
        if 'isolated_refresh_command' in p: entry['isolated_refresh_command']=p['isolated_refresh_command']
        if state=='EVIDENCE_MISSING_OR_INVALID': missing.append(entry)
        elif state=='HISTORICAL_VALID_CURRENT_SCOPE_UNVERIFIED' or blocking: changed.append(entry)
        else: provenance.append(entry)
    local=results.get('local-receipts',{}); before=results.get('source-before',{}); after=results.get('source-after',{})
    left=before.get('source',{}); right=after.get('source',{})
    unchanged=bool(left.get('digest')) and left.get('digest')==right.get('digest') and left.get('policy')==right.get('policy') and before.get('git')==after.get('git')
    prior=local.get('rc01',{}); prior['matches_current_scoped_source']=bool(left.get('digest')) and left.get('digest')==prior.get('source_digest') and left.get('policy')==prior.get('source_policy')
    return {'source_unchanged_during_audit':unchanged, 'source_witness':{'before':left,'after':right,'git_before':before.get('git'),'git_after':after.get('git')},'functional_status':functional.get('status','AUDIT_UNAVAILABLE'),
            'p0_passed':functional.get('p0_passed'),'p0_total':functional.get('p0_total'),
            'subgates_passed':functional.get('subgates_passed'),'subgates_total':functional.get('subgates_total'),
            'proof_state_counts':counts,'missing_or_invalid_proofs':missing,'historical_scope_unverified':changed,
            'provenance_or_binding_required':provenance,'changed_or_unclassified_dependency_paths':sorted(paths),
            'functional_gaps':[{'gate':g.get('gate'),'subgate':g.get('subgate'),'reason':g.get('reason'),'missing_proof_keys':g.get('missing_proof_keys',[])} for g in functional.get('remaining_gaps',[])],
            'application_authority':results.get('applications',{'status':'AUDIT_UNAVAILABLE'}),
            'local_receipts':local,'additional_scope_review':{
                'backend_outage':'INVENTORY_EXISTING_COMPONENT_REPORTS_BEFORE_NEW_TESTS',
                'mixed_workload_resource_stability':'NOT_ESTABLISHED_BY_THIS_INVENTORY',
                'large_scale_capacity':'P2_UNLESS_RELEASE_PROMISE_OR_P0_IMPACT',
                'simultaneous_dependency_failures':'NOT_NEW_MANDATORY_GATE_WITHOUT_CAUSAL_REQUIREMENT'}}


def run_phase(root,folder,name,campaign,fresh):
    print(f'RC05A BEGIN {name} deadline={PHASES[name]}s',flush=True); start=time.monotonic()
    args=[sys.executable,'-u','-B','-m','tools.rc05a_evidence_audit','--phase',name,'--run-id',folder.name,'--campaign',campaign,'--fresh',fresh]
    env={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','GIT_OPTIONAL_LOCKS':'0'}
    proc=subprocess.Popen(args,cwd=root,env=env)
    try:
        while True:
            remaining=PHASES[name]-(time.monotonic()-start)
            if remaining<=0: raise subprocess.TimeoutExpired(args,PHASES[name])
            try: code=proc.wait(timeout=min(10,remaining));break
            except subprocess.TimeoutExpired:
                print(f'RC05A WAIT {name} elapsed={time.monotonic()-start:.0f}s',flush=True)
        require(code==0,'PHASE_FAILED')
        row,_=read(root,folder.relative_to(root)/(name+'.json'))
        print(f'RC05A END {name} elapsed={time.monotonic()-start:.1f}s',flush=True)
        return row
    finally:
        if proc.poll() is None: proc.kill();proc.wait()


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--campaign',default=CAMPAIGN);p.add_argument('--fresh',default=FRESH)
    p.add_argument('--phase',choices=PHASES,help=argparse.SUPPRESS);p.add_argument('--run-id',help=argparse.SUPPRESS)
    a=p.parse_args(argv);ident(a.campaign);ident(a.fresh)
    if a.phase:
        folder=safe_path(ROOT,BASE/ident(a.run_id));require(folder.is_dir(),'AUDIT_RUN_MISSING')
        target=folder/(a.phase+'.json');require(not target.exists(),'AUDIT_PHASE_EXISTS')
        write(target,phase(ROOT,a.phase,a.campaign,a.fresh));return 0
    folder=safe_path(ROOT,BASE/uuid.uuid4().hex);folder.mkdir(parents=True,exist_ok=False)
    report={'schema':SCHEMA,'started_at':stamp(),'release_approval':False,'financial_replay':False,
            'live_tests_executed':False,'status':'RUNNING','phase_errors':{},'phase_reports':{},'campaign':a.campaign,'fresh':a.fresh}
    print('RC05A START read-only report='+str(folder/'report.json'),flush=True)
    results={};write(folder/'report.json',report)
    try:
        for name in PHASES:
            try:
                results[name]=run_phase(ROOT,folder,name,a.campaign,a.fresh)
                _,ref=read(ROOT,folder.relative_to(ROOT)/(name+'.json'))
                report['phase_reports'][name]=ref
            except (OSError,ValueError,subprocess.SubprocessError) as e:
                report['phase_errors'][name]=type(e).__name__;print('RC05A BLOCKED '+name+' '+type(e).__name__,flush=True)
            write(folder/'report.json',report)
    except KeyboardInterrupt:
        report['phase_errors']['interrupted']='KeyboardInterrupt'
    finally:
        report.update(summary=summarize(results),finished_at=stamp())
        report['status']='AUDIT_COMPLETE' if not report['phase_errors'] and report['summary']['source_unchanged_during_audit'] else 'AUDIT_INCOMPLETE'
        write(folder/'report.json',report)
        s=report['summary'];print(f"RC05A FUNCTIONAL {s['functional_status']} p0={s['p0_passed']}/{s['p0_total']} subgates={s['subgates_passed']}/{s['subgates_total']}",flush=True)
        print('RC05A PROOFS '+json.dumps(s['proof_state_counts'],sort_keys=True),flush=True)
        print('RC05A CHANGED_DEPENDENCIES '+str(len(s['changed_or_unclassified_dependency_paths'])),flush=True)
        print('RC05A APPLICATIONS '+str(s['application_authority'].get('status')),flush=True)
        print('RC05A INSTALLER '+str(s['local_receipts'].get('installer',{}).get('status')),flush=True)
        for scope,row in s['local_receipts'].get('domains',{}).items():
            if isinstance(row,dict):print('RC05A DOMAINS '+scope+' '+str(row.get('status')),flush=True)
        print('RC05A '+report['status']+' report='+str(folder/'report.json'),flush=True)
    return 0 if report['status']=='AUDIT_COMPLETE' else 2


if __name__=='__main__':
    raise SystemExit(main())
